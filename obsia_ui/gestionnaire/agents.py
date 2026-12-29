"""Les agents de la machine, les fournisseurs, leurs efforts, les niveaux
et la délégation à un sous-agent.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import os
import secrets
from typing import Optional

from .. import arbitre_reseau, agents_cli, bac as module_bac, cache_npm, configuration_projets, harnais, isolation, juge_sous_agent, relais as module_relais, demandes as module_demandes, efforts as module_efforts, favoris as module_favoris, fournisseurs as module_fournisseurs, mcp_propres, niveaux as module_niveaux, permissions, relectures_pr, secrets as module_secrets, versions as module_versions, sous_agents, vault
from ..config import adresse_d_appairage
from ..providers.acp import AcpProvider
from ..providers.base import FournisseurInjoignable, FournisseurMalConfigure
from ..session import ElevationRefusee, FilOccupe
from . import commun
from .commun import _outils_connus


def tous_dans(chemins, dossier: str) -> bool:
    """Vrai si **tous** les chemins, liens résolus, restent dans ce dossier. Une
    demande sans chemin reste sans droit."""
    if not dossier or not chemins:
        return False
    murs = os.path.realpath(dossier)
    for chemin in chemins:
        try:
            absolu = os.path.realpath(str(chemin))
        except (TypeError, ValueError, OSError):
            return False
        if absolu != murs and not absolu.startswith(murs + os.sep):
            return False
    return True


#: O2 — la raison d'un refus d'écriture dans le coffre.
REFUS_COFFRE = ("un sous-agent n'écrit pas dans le coffre : il rend ses constats dans "
                "son compte rendu, et l'agent qui l'a proposé les consigne.")


def ecrit_dans_le_coffre(racine: str, demande: dict) -> bool:
    """Vrai si la demande écrit dans le coffre, `EN-VRAC/` compris (O2).

    Le genre est une prétention du modèle : une « lecture » qui porte un contenu
    est une écriture (`porte_une_ecriture`). **La lecture reste libre.** Limite :
    une commande n'est pas jugée ici — hors bac, la carte la montre à la personne ;
    dans le bac, le coffre est en lecture seule.
    """
    genre = str((demande.get("toolCall") or {}).get("kind") or "")
    if genre not in sous_agents.GENRES_D_ECRITURE and not (
            genre in sous_agents.GENRES_DE_LECTURE and permissions.porte_une_ecriture(demande)):
        return False
    return any(tous_dans([os.path.join(racine, str(chemin))], racine)
               for chemin in permissions.chemins_demandes(demande))


def worktrees_ouverts(config, nom_agent: str, projet: str = "", utilisateur: str = "") -> list[str]:
    """Les worktrees à annoncer au sous-agent : ceux où le juge le laisse écrire.
    Aucun sous un utilisateur isolé, qui n'atteint pas ceux de l'interface."""
    if utilisateur:
        return []
    return [w for w in permissions.worktrees_de(
                config.chemin_coffre, nom_agent, config.dossier_worktrees, commun.noms_des_agents(config), projet)
            if not tous_dans([w], config.chemin_coffre)]


def juge_la_demande(config, nom_agent: str, niveau: str, demande: dict, projet: str = "") -> tuple:
    """Ce que ce **niveau** de sous-agent accorde — avec le même juge que la
    boucle principale (décision du 2026-11-14 : le niveau remplace la case
    « peut écrire »).

    T3a. Le rappel du sous-agent n'accordait que « dans le coffre » : `OBSIA/`,
    le contrat et l'index des agents compris. Un agent n'y écrit pas (§7.3), et
    la règle ne peut pas rester la bonne volonté du modèle : `AGENTS.md` est
    chargé, mais un contrat qu'on peut ignorer n'est pas une barrière.

    Ici on réutilise `permissions.classer` — celle qui décide pour la boucle
    principale — pour que les deux voies ne puissent pas diverger : mêmes zones,
    mêmes secrets, mêmes refus. Ce qui change d'une voie à l'autre est seulement
    **quelles catégories ce niveau accepte** (claude, lançable depuis la mesure
    du 2026-11-14, demande avant d'écrire, de commander et de lire hors dossier,
    et respecte le refus — les niveaux s'appliquent en répondant à ses demandes) :

    - prudent : lire dans le coffre ;
    - confiance : et écrire dans les worktrees de son agent (l'écriture est ensuite **validée**
      par la carte, `Pupitre.demander_ecriture`) ;
    - autonome : et les commandes (`GENRES_DE_COMMANDE`), que
      `commande_du_sous_agent` juge ensuite : une action importante a sa carte ;
      les écritures y sont **libres pour la personne** (décision 2026-11-15)
      mais toujours jugées : ce que `classer` accepte passe, le reste est refusé.

    Lire hors du coffre suit le même tableau que la conversation ; écrire hors
    zone reste refusé à tout niveau (O2 : un sous-agent n'écrit que chez lui).

    Rend `(accordé, raison)`. La raison ne traverse pas ACP (le pont ne porte
    qu'un refus, sans texte) : elle sert au journal et aux cartes.

    Ce que cette fonction **ne** garantit pas, et qu'il faut dire plutôt que
    laisser croire : elle ne juge que les demandes que le pont pose. Sur
    opencode, la barrière `write`/`edit`/`shell` à `ask` (voir
    `sous_agents.barriere_opencode_depuis_niveau`) fait qu'une écriture ou une
    commande en pose une ; sur claude, tout se demande (mesuré 2026-11-14). Un
    outil MCP, lui, n'est pas jugé ici (la mesure n'a pas pu établir qu'il
    passe par ce rappel) : aucun MCP n'est donc transmis au sous-agent.
    """
    outil = demande.get("toolCall") if isinstance(demande.get("toolCall"), dict) else {}
    genre = str(outil.get("kind") or "")
    # Le genre d'abord : une commande (`execute`) qui nomme un fichier se
    # classerait « écriture en zone » alors que le niveau peut ne pas accorder
    # le terminal — l'accorder ici élargirait ce que le niveau refuse.
    niveau = module_niveaux.normaliser(niveau)
    genres = list(sous_agents.GENRES_DE_LECTURE)
    if niveau in ("confiance", "autonome"):
        genres += sous_agents.GENRES_D_ECRITURE
    if niveau == "autonome":
        genres += sous_agents.GENRES_DE_COMMANDE
    if genre not in genres:
        return False, (f"le genre « {genre or 'inconnu'} » n'est pas accordé à un "
                       f"sous-agent de niveau {niveau}.")
    chemins = permissions.chemins_demandes(demande)
    noms_agents = commun.noms_des_agents(config)
    try:
        categorie, raison = permissions.classer(
            config.chemin_coffre, nom_agent, niveau == "prudent",
            config.dossier_worktrees, chemins, genre,
            ecrit=permissions.porte_une_ecriture(demande),
            noms_agents=noms_agents,
            interdits=[config.dossier_donnees],
            projet=projet,
        )
    except Exception:
        # Un juge qui lève n'accorde rien : le doute ne s'écrit pas.
        return False, "la demande n'a pas pu être jugée : refusée par précaution."
    # Après `classer` : un chemin relatif garde son motif, au lieu de passer pour le coffre.
    if categorie == "refus":
        return False, raison
    if ecrit_dans_le_coffre(config.chemin_coffre, demande):
        return False, REFUS_COFFRE
    if genre in sous_agents.GENRES_DE_COMMANDE:
        return categorie in ("commande", "ecriture_zone", "lecture_coffre"), raison
    if categorie == "ecriture_zone":
        return True, raison
    # Prudent lit le coffre sans carte : c'est tout ce qu'il fait, et la carte de
    # lancement l'a dit.
    return (categorie == "lecture_coffre" or categorie == "lecture_hors_coffre" and module_niveaux.decider(
        niveau, categorie, lecture_seule=False) == module_niveaux.ACCORDER), raison


def _version_du_projet(config, projet: str, agent: str, versions: list[dict]) -> tuple[Optional[dict], str, bool]:
    """La version sur laquelle proposer `agent` dans ce projet (O3), la
    phrase que la carte en dit — sans version, la raison du refus —, et si
    c'est bien celle que la personne a réglée. Une
    configuration illisible n'empêche pas de proposer : elle se dit."""
    # Comme la page du projet : un agent parti du coffre ne se propose pas.
    try:
        declares = [a.nom for a in vault.lister_agents(config.chemin_coffre)]
    except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
        return None, f"Les agents du coffre ne se lisent pas : {exc}", False
    if agent not in declares:
        return None, f"L'agent « {agent} » n'est pas déclaré par le coffre.", False
    reglee = refus = ""
    try:
        if projet:
            reglee = configuration_projets.Registre(config.dossier_donnees).versions(projet, "sous-agent").get(agent, "")
    except configuration_projets.ConfigurationIllisible as exc:
        refus = str(exc)
    version, inutilisable = sous_agents.version_proposee(agent, reglee, versions)
    refus = refus or inutilisable
    if version is None:
        return None, f"« {agent} » n'a aucune version lançable en sous-agent. {refus}".rstrip(), False
    if reglee and not refus:
        return version, f"Version proposée : celle réglée pour « {agent} » dans ce projet.", True
    return version, "Version proposée : celle par défaut. " + (refus or (
        f"Aucune n'est réglée pour « {agent} » dans ce projet." if projet
        else "Cette conversation n'a pas de projet.")), False


class AgentsMixin:
    """Les agents de la machine, les fournisseurs, leurs efforts, les niveaux"""

    def _get_agents(self, chemin: str, morceaux: list[str]) -> None:
        try:
            agents = vault.lister_agents(self.deps.config.chemin_coffre)
        except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            # Un coffre illisible n'est pas un coffre sans agents :
            # répondre « aucun agent » ferait proposer à l'écran un
            # travail que le serveur ne saurait pas faire, et personne
            # n'irait voir le fichier qui bloque. La réponse le nomme.
            self._json(500, {"erreur": str(exc)})
            return
        self._json(
            200,
            {"agents": [{"nom": a.nom, "description": a.description} for a in agents]},
        )
        return

    def _get_agents_cli(self, chemin: str, morceaux: list[str]) -> None:
        # relu à chaque appel : un agent installé ou retiré pendant que
        # le service tourne doit se voir sans rien relancer (US-32)
        self._json(
            200,
            {"agents": [a.vers_dict() for a in agents_cli.detecter()]},
        )
        return

    def _get_appairage(self, chemin: str, morceaux: list[str]) -> None:
        # Importé ici, pas au-dessus : segno ne sert qu'au QR de cette route, et
        # une machine sans lui doit quand même pouvoir **démarrer** l'interface
        # (CONSTRAINTS : c'est une absence contournée, pas un échec armé).
        # Absent : la route le dit au lieu de rendre au filet (500) ou au
        # silence. Seule dépendance hors bibliothèque standard — docs/STACK.md.
        try:
            import segno
        except ImportError as exc:
            self._json(503, {"code": "segno_absent", "erreur": str(exc)})
            return
        url = adresse_d_appairage(self.deps.config)
        qr = segno.make(url)
        self._json(200, {"url": url, "qr_data_uri": qr.svg_data_uri(scale=4)})
        return

    def _get_fournisseurs(self, chemin: str, morceaux: list[str]) -> None:
        try:
            liste = self.deps.registre_fournisseurs.lister(*self.deps.env_fournisseurs)
        except module_fournisseurs.FournisseursIllisibles as exc:
            self._json(500, {"erreur": str(exc)})
            return
        self._json(200, {"fournisseurs": liste, "avertissement": self.deps.registre_fournisseurs.avertissement_droits()})
        return

    def _get_favoris(self, chemin: str, morceaux: list[str]) -> None:
        """Les modèles favoris (cadrage des versions d'agent, 2026-12-09) :
        chacun dit le nom de son outil et s'il est encore disponible sur cette
        machine — un favori dont l'outil a disparu reste, grisé, sans un mot
        perdu."""
        try:
            favoris = module_favoris.Registre(self.deps.config.dossier_donnees).lister()
        except module_favoris.FavorisIllisibles as exc:
            self._json(500, {"erreur": str(exc)})
            return
        outils = _outils_connus(self.deps)
        noms = {o["id"]: o["nom"] for o in outils}
        self._json(200, {
            "favoris": [{**f, "nom_outil": noms.get(f["outil"], f["outil"]), "disponible": f["outil"] in noms}
                        for f in favoris],
            "outils": outils,
            # La même liste que `reserves_coches` : la page grise ce que le
            # serveur refuserait, version orpheline comprise (relecture M2, n° 6).
            "reserves_sans_shell": list(module_versions.RESERVES_SANS_SHELL),
        })

    def _post_favoris(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """Ajouter (`/favoris`) ou retirer (`/favoris/retrait`) un favori."""
        corps = corps or {}
        registre = module_favoris.Registre(self.deps.config.dossier_donnees)
        try:
            if morceaux[1:] == ["retrait"]:
                registre.retirer(corps.get("outil"), corps.get("modele", ""))
                self._get_favoris(chemin, morceaux)
                return
            outil = self._outil_valide(corps.get("outil"))
            if not outil:
                self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {corps.get('outil')} »."})
                return
            registre.ajouter(outil, corps.get("modele", ""))
        except module_favoris.FavoriInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except module_favoris.FavorisIllisibles as exc:
            self._json(500, {"erreur": str(exc)})
            return
        self._get_favoris(chemin, morceaux)

    def _post_fournisseurs(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._fournisseurs(morceaux[1:], corps)

    def _fournisseurs(self, suite: list[str], corps: dict) -> None:
        """Enregistrer, éprouver, effacer la clé, supprimer (tranche D).
        Aucune réponse ne porte la clé : seulement son état (`public`)."""
        try:
            self._fournisseurs_geste(suite, corps)
        except module_secrets.SecretsIndisponibles as exc:
            # La raison est faite pour l'écran et ne porte jamais une valeur :
            # le service n'a pas reçu son fichier, ou sops manque.
            self._json(409, {"code": "secrets_indisponibles", "erreur": str(exc)})
        except module_fournisseurs.FournisseursIllisibles as exc:
            self._json(500, {"erreur": str(exc)})

    def _fournisseurs_geste(self, suite: list[str], corps: dict) -> None:
        env = self.deps.env_fournisseurs
        if not suite:
            try:
                cree = self.deps.registre_fournisseurs.enregistrer(corps.get("nom"), corps.get("adresse"), corps.get("cle"))
            except module_fournisseurs.FournisseurInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            self._json(201, self.deps.registre_fournisseurs.public(cree, *env))
            return
        if len(suite) != 2:
            self._json(404, {"erreur": "route inconnue"})
            return
        identifiant, geste = suite
        if geste == "suppression":
            if self.deps.registre_fournisseurs.supprimer(identifiant):
                self._json(200, {"supprime": identifiant})
            else:
                self._json(404, {"erreur": "fournisseur introuvable"})
            return
        if geste == "effacement-cle":
            efface = self.deps.registre_fournisseurs.effacer_cle(identifiant)
            if efface is None:
                self._json(404, {"erreur": "fournisseur introuvable"})
            else:
                self._json(200, self.deps.registre_fournisseurs.public(efface, *env))
            return
        if geste == "epreuve":
            enregistre = self.deps.registre_fournisseurs.obtenir(identifiant)
            if enregistre is None:
                self._json(404, {"erreur": "fournisseur introuvable"})
                return
            try:
                modeles = commun._construire_fournisseur(self.deps.config, module_fournisseurs.PREFIXE + identifiant, "").modeles()
            except (FournisseurInjoignable, FournisseurMalConfigure) as exc:
                self._json(200, {"repond": False, "erreur": f"« {enregistre['nom']} » : {exc}"})
                return
            self._json(200, {"repond": True, "modeles": modeles})
            return
        self._json(404, {"erreur": "route inconnue"})

    def _regler_effort(self, identifiant: str, effort) -> None:
        """L'effort d'une version (US-58), refusé au réglage s'il ne peut
        pas être tenu — jamais un réglage qui ne fait rien en silence."""
        version = self.deps.registre_versions.obtenir(identifiant)
        if version is None:
            self._json(404, {"erreur": "version introuvable"})
            return
        if effort not in module_efforts.NIVEAUX:
            self._json(400, {"erreur": "L'effort se règle sur aucun, faible, normal ou élevé."})
            return
        acp = version["outil"].startswith(module_versions.PREFIXE_ACP)
        agent_cli = version["outil"][len(module_versions.PREFIXE_ACP):] if acp else ""
        niveau = module_efforts.niveaux(version["outil"], agent_cli, version.get("modele", ""), self.deps.efforts_exposes)[effort]
        if not niveau["possible"]:
            self._json(400, {"erreur": f"Effort impossible sur cette version : {niveau['raison']}."})
            return
        self._json(200, self.deps.registre_versions.regler_effort(identifiant, effort))

    def _post_niveau(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._regler_niveau(morceaux[1], corps)

    def _regler_niveau(self, id_session: str, corps: dict) -> None:
        """Règle le niveau d'autorisation d'une session. Une session dictée ne
        s'élève pas : 409 `elevation_refusee`. Le domaine reste seul juge
        (`ElevationRefusee`, `ValueError`)."""
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        niveau = corps.get("niveau") if isinstance(corps, dict) else None
        if not isinstance(niveau, str):
            self._json(400, {"erreur": "le niveau manque : envoyez {\"niveau\": \"…\"}"})
            return
        if self.deps.magasin.elevation_refusee(session, niveau):
            self._json(409, {"erreur": (
                "À la voix, une session ne s'élève pas : demandez le niveau à l'écran."),
                "code": "elevation_refusee"})
            return
        try:
            regle = self.deps.magasin.regler_niveau(session, niveau)
        except ElevationRefusee as refus:
            self._json(409, {"erreur": str(refus), "code": "elevation_refusee"})
            return
        except ValueError as exc:
            self._json(400, {"erreur": str(exc)})
            return
        self._json(200, {"niveau": regle})

    def _appel_sous_agent(self, session, arguments: dict, tour=None) -> tuple[str, bool]:
        """`tour` (R3) : le tour qui porte la carte — par défaut le tour en vol
        de l'agent ; celui d'affichage d'une relance, sinon."""
        tache = arguments.get("tache")
        if not isinstance(tache, str) or not tache.strip():
            return "« tache » est obligatoire : elle doit dire tout ce que le sous-agent doit faire.", True
        chemins = arguments.get("chemins")
        absolus, faute = sous_agents.chemins_valides(self.deps.config.chemin_coffre, chemins)
        if faute:
            return faute, True
        tour = tour or next((t for t in reversed(session.tours)
                             if not t.termine and t.agent in ("", session.agent)), None)
        if tour is None:
            return "aucun tour en cours dans cette conversation.", True
        # Relecture #82, R2 (deuxième passe) : lire `tour.sous_agent` puis
        # le poser étaient deux gestes séparés — deux appels simultanés
        # (un `Promise.all` dans `execute`) lisaient tous deux « rien en
        # cours » avant que l'un ait publié, et passaient tous les deux.
        # `reserver_sous_agent` fait les deux sous le même verrou.
        if not self.deps.magasin.reserver_sous_agent(tour):
            return "une proposition de sous-agent est déjà en cours pour ce tour : tranche-la avant d'en proposer une autre.", True

        # Relecture #82, C2 : la réservation qui précède n'avait aucun
        # chemin de libération — une exception entre elle et la carte
        # publiée (p. ex. `data/versions.json` illisible) laissait
        # `tour.sous_agent` bloqué sur « en_file » pour toujours : plus
        # aucune proposition n'était possible sur ce tour, sans carte à
        # trancher pour s'en sortir.
        try:
            # Relecture #82, R3 (deuxième passe) : un calcul depuis
            # `permission: elevated` a été essayé et retiré — le noyau
            # réserve `elevated` à « touche un système externe », pas à
            # « écrit » : la fiche `obsidian`, en `normal`, écrit et
            # supprime sans limite ; `searxng`, en `elevated`, ne fait que
            # lire. Rien dans les fiches MCP ne dit aujourd'hui si un
            # serveur écrit — la carte ne l'invente pas, elle liste les
            # MCP et le dit sans détour.
            versions = []
            for v in self.deps.registre_versions.lister():
                # Cadrage 2026-11-06 : même filtre que l'enum de l'outil —
                # seules les versions du catalogue « sous-agent » sont
                # proposées, lancables ou non (une version « agent » n'apparaît
                # même pas sur la carte).
                if v.get("catalogue") != "sous-agent":
                    continue
                ok, raison = sous_agents.lancable(v)
                # 2026-11-16 : la carte ne montre jamais les MCP interdits à un
                # sous-agent (liste unique dans sous_agents) — et le lancement
                # n'en transmet aucun de toute façon (`serveurs = []`).
                mcp_coches = sous_agents.sans_interdits(v.get("mcp", []))
                au_bac = sous_agents.declenche_le_bac(v)
                versions.append({
                    "id": v["id"], "nom": v["nom"], "agent": v["agent"], "outil": v["outil"],
                    "mcp": mcp_coches,
                    # Décision 2026-11-14 : le niveau est le seul réglage de
                    # permission d'un sous-agent — pas de case « peut écrire ».
                    "niveau": module_niveaux.normaliser(v.get("niveau")),
                    # Bac selon le niveau (2026-11-16) : la carte dit, par
                    # version, qui part dans le bac — et donc par quel réseau.
                    "bac": au_bac,
                    "reseau": "relais" if au_bac else "direct",
                    # Isolation (2026-12-25) : l'utilisateur Linux est celui de
                    # la fiche du sous-agent, jamais celui de l'agent qui propose.
                    "utilisateur_linux": ("" if sous_agents.est_direct(v)
                                          else isolation.utilisateur_affiche(v["agent"])),
                    "lancable": ok, "raison": raison,
                })
        except Exception:
            self.deps.magasin.liberer_sous_agent(tour)
            raise
        demandee = arguments.get("version")
        proposee = next((v for v in versions if demandee in (v["nom"], v["id"])), None)
        # T5, lot 2 (2026-11-05) : le schéma de l'outil énumère désormais les
        # versions lançables. Le serveur tient la même barre de son côté — un
        # nom inconnu, ou une version que `lancable` refuse, rend une erreur qui
        # dit quoi proposer, au lieu d'ouvrir une carte sans choix présélectionné.
        if isinstance(demandee, str) and demandee.strip():
            lancables = [v for v in versions if v["lancable"]]
            noms = ", ".join(f"« {v['nom']} »" for v in lancables) or "aucune"
            if proposee is None:
                self.deps.magasin.liberer_sous_agent(tour)
                return (f"« {demandee} » n'est pas une version d'agent connue. "
                        f"Versions lançables : {noms}."), True
            if not proposee["lancable"]:
                self.deps.magasin.liberer_sous_agent(tour)
                return (f"« {proposee['nom']} » ne peut pas être lancée en sous-agent "
                        f"({proposee['raison']}). Versions lançables : {noms}."), True
        nomme = arguments.get("agent")
        origine, reglee = "", False
        if not (isinstance(demandee, str) and demandee.strip()) and isinstance(nomme, str) and nomme.strip():
            try:
                proposee, origine, reglee = _version_du_projet(self.deps.config, commun.projet_de(session), nomme.strip(), versions)
            except Exception:
                self.deps.magasin.liberer_sous_agent(tour)
                raise
            if proposee is None:
                self.deps.magasin.liberer_sous_agent(tour)
                agents = ", ".join(dict.fromkeys(f"« {v['agent']} »" for v in versions if v["lancable"])) or "aucun"
                return f"{origine} Agents lançables : {agents}.", True
        elif arguments.get("relecture_pr") and proposee and proposee["agent"] == relectures_pr.AGENT:
            # Décision du 2026-12-28 : une relecture de PR part avec la version
            # réglée dans le menu, pas avec celle que l'agent a nommée.
            try:
                du_projet, phrase, reglee = _version_du_projet(
                    self.deps.config, commun.projet_de(session), relectures_pr.AGENT, versions)
            except Exception:
                self.deps.magasin.liberer_sous_agent(tour)
                raise
            if reglee:
                proposee, origine = du_projet, phrase
        carte = {
            "appelant": session.agent,
            "tache": tache.strip(),
            "chemins": list(chemins or []),
            "version_id": proposee["id"] if proposee else "",
            "versions": versions,
        }
        if origine:
            carte["origine_version"] = origine
        # P5 (US-129) : l'agent annonce une PR, l'interface vérifie. `juger` ne
        # lève pas : au moindre doute, la carte ordinaire, avec sa raison.
        relecture = None
        if arguments.get("relecture_pr"):  # vide ou nul : un modèle remplit parfois un champ facultatif
            relecture = relectures_pr.juger(self.deps.config, session.niveau, proposee, arguments["relecture_pr"], reglee)
            carte["relecture"] = relecture.publique()

        def lancer(dossier: str, version_id: str, demande: Optional[dict] = None):
            version = self.deps.registre_versions.obtenir(version_id) if version_id else None
            if version is None:
                raise ValueError("aucune version choisie sur la carte")
            if version.get("catalogue") != "sous-agent":
                raise ValueError("une version d'agent ne se lance pas en sous-agent")
            ok, raison = sous_agents.lancable(version)
            if not ok:
                raise ValueError(raison)
            if relecture is not None and version["agent"] == relectures_pr.AGENT:
                relectures_pr.noter_depart_valide(self.deps.config, relecture)
            # Décision 2026-11-14 : le **niveau** de la version est le seul
            # réglage de permission — la carte l'affiche, la version fait foi.
            niveau = module_niveaux.normaliser(version.get("niveau"))
            # Bac selon le niveau (correction de cap, 2026-11-16) : prudent et
            # vibe partent dans le bac ; claude/opencode en confiance ou
            # autonome, hors bac — worktrees de l'agent, réseau direct.
            au_bac = sous_agents.declenche_le_bac(version)
            lue = vault.lire_agent(self.deps.config.chemin_coffre, version["agent"])
            fiche, lecture_seule = lue.corps, lue.read_only
            _, nom_cli, modele_outil = module_versions.vers_session(version)
            # Aucun MCP de la version n'est transmis au sous-agent : le juge ne
            # voit pas leurs appels (la mesure sur opencode n'a pas pu établir
            # qu'ils passent par le rappel), et plusieurs savent écrire
            # (`ecrivain-du-coffre`, `git-hub`, `nextcloud`). Les rouvrir
            # demande la validation de T3b, pas un défaut implicite.
            serveurs = []
            coffre_reel = os.path.realpath(self.deps.config.chemin_coffre)
            projet = commun.projet_de(session)
            utilisateur = "" if sous_agents.est_direct(version) else isolation.utilisateur_de(version["agent"])
            if utilisateur:
                isolation.exiger(utilisateur, coffre_reel)
                # Le dossier reçu vit dans la session de l'interface, fermée aux
                # autres comptes : le sien naît dans le dossier de rencontre.
                dossier = isolation.dossier_de_travail(utilisateur, self.deps.config.dossier_donnees)
                if demande is not None:
                    demande.setdefault("a_la_fin", []).append(
                        lambda: isolation.ranger(dossier, utilisateur))
            #: Les machines ouvertes à la consultation pendant ce lancement, et lui seul.
            ouvertes: set[str] = set()

            def juge(permission: dict) -> bool:
                """Le juge du **niveau**, le même que la boucle principale.

                Décision 2026-11-14 (mesures ACP de la veille) : claude
                lançable — il demande avant d'écrire, de commander et de lire
                hors dossier, et respecte le refus ; opencode demande ce que sa
                barrière met à `ask` ; vibe est lançable depuis le bac
                (2026-11-15) : « ask » posé et vérifié à l'ouverture, sa
                demande recoupée avec la notification `tool_call`. Le terminal
                n'est jamais accordé en prudent ni confiance ; les écritures
                se valident sur la carte en confiance et sont **libres** en
                autonome — sans carte, mais jugées (décision 2026-11-15, après
                revue : opencode garde l'écriture en `ask`, sinon il ne
                demande plus et le juge ne tourne pas) ; en autonome, une commande
                ne se valide que si elle porte une action importante, comme en
                conversation (2026-12-27). Et le bac borne ceux
                qui y partent (correction de cap, 2026-11-16) : dans le bac,
                aucun fichier ne s'écrit par une demande (O2) ; hors bac (claude et
                opencode au-delà de prudent), `juge_la_demande` suffit : les
                worktrees de l'agent, jamais le coffre.
                """
                accorde, _ = juge_la_demande(self.deps.config, version["agent"], niveau, permission, projet)
                if not accorde:
                    return False
                genre = ((permission.get("toolCall") or {}).get("kind")
                         if isinstance(permission, dict) else "")
                if genre in sous_agents.GENRES_D_ECRITURE and au_bac:
                    # O2 : le coffre est en lecture seule dans le bac, et les
                    # worktrees n'y sont pas inscriptibles. Une écriture n'arrive
                    # pas à la carte : elle échouerait de toute façon.
                    return False
                if genre in sous_agents.GENRES_DE_LECTURE and sous_agents.est_direct(version):
                    # Relecture #286 : un modèle direct lit par le serveur, pas
                    # depuis le bac — seul ce juge le borne. Il ne
                    # lit qu'où les murs du bac laisseraient lire : coffre et
                    # worktrees, comme les sous-agents dans le bac.
                    chemins = permissions.chemins_demandes(permission)
                    zones = commun.zones_de_lecture(self.deps.config, version["agent"], projet)
                    if not chemins or not all(
                        any(tous_dans([c], z) for z in zones) for c in chemins
                    ):
                        return False
                if genre in sous_agents.GENRES_DE_COMMANDE:
                    # Sans carte vivante (appel direct, test), personne ne
                    # peut valider : pas de commande.
                    if demande is None:
                        return False
                    j = juge_sous_agent.commande_du_sous_agent(
                        permissions.commande_entiere(permission), niveau=niveau,
                        lecture_seule=lecture_seule, dossier=dossier, ouvertes=ouvertes,
                        worktrees=permissions.worktrees_de(
                            self.deps.config.chemin_coffre, version["agent"], self.deps.config.dossier_worktrees,
                            commun.noms_des_agents(self.deps.config), projet))
                    if j.verdict != module_niveaux.DEMANDER:
                        return j.verdict == module_niveaux.ACCORDER
                    # `racine` manquait (2026-11-18) : toute commande d'un
                    # sous-agent plantait — tests/test_appels_du_pupitre.py.
                    accord = self.deps.pupitre.demander_commande(
                        demande, permission, racine=coffre_reel, agent=version["agent"],
                        delai=self.deps.config.delai_ecriture, motif=j.motif, consequences=j.consequences)
                    if accord:
                        ouvertes.update(j.a_ouvrir)
                    return accord
                if genre in sous_agents.GENRES_D_ECRITURE and (niveau == "confiance" or lecture_seule):
                    # T3b : être dans une zone ne suffit pas — la personne voit
                    # l'écriture et tranche. (Décision 2026-11-15 : en autonome,
                    # l'écriture est **libre** — pas de carte ; seules les
                    # commandes se valident. `juge_la_demande` ci-dessus garde
                    # les bornes : zones, secrets, dossier de données.)
                    if demande is None:
                        return False
                    return self.deps.pupitre.demander_ecriture(
                        demande, permission,
                        juger=lambda d: juge_la_demande(
                            self.deps.config, version["agent"], niveau, d, projet)[0],
                        racine=coffre_reel,
                        agent=version["agent"],
                        delai=self.deps.config.delai_ecriture)
                return True

            if sous_agents.est_direct(version):
                # Modèle direct en sous-agent (2026-11-25, décisions de
                # l'utilisateur) : tous les modèles directs, locaux compris ;
                # aucune écriture de fichier (O2), commandes dans le bac sous
                # le pont `direct` ; plafond de 25 appels d'outils. Le même
                # `juge` que les ponts : le harnais pose ses demandes sous la
                # forme ACP. La version ne pose pas le pont `admin` ici —
                # un sous-agent ne reçoit pas l'accès distant.
                fournisseur_direct, modele_direct, _ = module_versions.vers_session(version)
                try:
                    modele_sous = commun._construire_fournisseur(
                        self.deps.config, fournisseur_direct, modele_direct,
                        effort=version.get("effort", "normal"))
                except (FournisseurMalConfigure, FournisseurInjoignable) as exc:
                    raise ValueError(str(exc)) from exc
                prompt, instruction = sous_agents.consigne(
                    fiche, session.agent, tache.strip(), absolus, self.deps.config.chemin_coffre, niveau,
                    au_bac=True,
                    contrat=(sous_agents.contrat_de_poche(coffre_reel)
                             if niveau != "prudent" else ""))
                # T4 (D9 bis) : une identité **par lancement**
                # (`sa-<version>-<jeton>`), et son niveau et son nom inscrits
                # au magasin, où l'arbitre les lit. Le retrait est confié à la
                # fin de l'exécution (`a_la_fin`, lu dans le `finally` du
                # pupitre) : erreur et arrêt compris. Sans demande, rien
                # d'inscrit — l'identité inconnue est refusée.
                identite_sa = arbitre_reseau.identite(
                    session.id, str(version.get("id") or version.get("agent") or ""),
                    sous_agent=True, jeton=secrets.token_hex(3))
                if demande is not None:
                    self.deps.magasin.inscrire_sous_agent_reseau(
                        identite_sa, niveau, str(version.get("nom") or version.get("agent") or ""))
                    demande.setdefault("a_la_fin", []).append(
                        lambda: self.deps.magasin.retirer_sous_agent_reseau(identite_sa))
                terminal = harnais.ContexteTerminal(
                    # Relecture de #292 : le sous-agent a son identité (`sa-…`)
                    # — le journal du relais dit de quelle conversation il sort.
                    identite_relais=identite_sa,
                    # O2 : le dossier de travail, jeté à la fin — pas le coffre.
                    dossier=dossier,
                    zones=commun.zones_de_lecture(self.deps.config, version["agent"], projet),
                    socket_relais=module_relais.chemin_socket(self.deps.config.dossier_donnees),
                    murs=lambda: commun.murs_direct(self.deps.config, version["agent"], fournisseur_direct))
                return (harnais.SousAgentDirect(
                            modele_sous, juge, self.deps.config.chemin_coffre, terminal,
                            agent=version["agent"],
                            masquer=not commun.modele_local(self.deps.config, fournisseur_direct)),
                        prompt, instruction)

            # Cache npm permanent (2026-11-16) : le pont claude pris à la
            # demande rapatriait ~127 Mo de registry.npmjs.org à chaque
            # départ (mesuré 2026-11-15). Le cache vit sous le dossier de
            # données — hors coffre —, est préchauffé ici, hors bac, puis
            # monté en lecture seule. Préchauffage défaillant : raison
            # claire, pas de départ sur une promesse. Un pont **installé**
            # n'est pas un paquet npx : rien à précharger.
            cache_pont = ""
            argv_pont = None
            if version.get("outil") == "acp:claude" and not utilisateur:
                cache_pont = cache_npm.chemin(self.deps.config.dossier_donnees)
                try:
                    pont_claude = agents_cli.trouver("claude")
                    a_la_demande = pont_claude.mode_pont == "à la demande"
                except agents_cli.AgentInconnu:
                    a_la_demande = True  # pont absent : le repli npx serait pris
                if a_la_demande:
                    chaudi, raison_cache = cache_npm.prechauffer(
                        self.deps.config.dossier_donnees)
                    if not chaudi:
                        raise ValueError(raison_cache)
                    # Le départ lance le binaire extrait, jamais npx : mesuré
                    # (2026-11-16), npx revalide son packument au registre à
                    # chaque lancement — le binaire extrait ne le joint plus.
                    pont_extrait = cache_npm.binaire(self.deps.config.dossier_donnees)
                    if not pont_extrait:
                        raise ValueError(
                            "le pont claude n'est pas dans le cache préchauffé "
                            "— le sous-agent ne part pas. Retentez : le "
                            "préchauffage le posera.")
                    argv_pont = [pont_extrait]

            environnement = mcp_propres.coupure(nom_cli, self.deps.config.chemin_coffre)
            # Réseau du bac (2026-11-15, relais en mode journal) : le bac
            # ferme le réseau, tout sort par le relais — le pont reçoit ses
            # adresses de proxy, son bruit coupé (claude), et le nom de la
            # version, qui devient l'étiquette du journal. Hors bac
            # (correction de cap, 2026-11-16) : réseau direct, aucun proxy —
            # le relais ne consignerait rien, il n'est pas sur le chemin.
            if au_bac:
                environnement = module_relais.environnement(
                    version.get("outil", ""), version.get("nom", ""),
                    cache_npm=cache_pont) | dict(environnement)
                # Décision du 2026-11-18 : sans la clé d'abonnement, le pont
                # vibe en bac ne peut rien joindre (le bac ne monte rien de
                # `~/.vibe`). Plutôt que de laisser partir un échec bavard,
                # la carte dit où la ranger — mot pour mot, sans la clé.
                # Isolé, vibe lit la clé de **son** utilisateur, de l'autre côté.
                if (version.get("outil", "").strip().lower() == "acp:vibe" and not utilisateur
                        and not environnement.get("MISTRAL_API_KEY")):
                    raise ValueError(module_relais.MESSAGE_CLE_VIBE)
            # La barrière du niveau (opencode) : prudent trace le deny mesuré
            # en B0, confiance ouvre l'écriture à `ask`, autonome y ajoute le
            # shell à `ask` — tout reste jugé (O2).
            environnement = sous_agents.barriere_opencode_depuis_niveau(environnement, niveau)
            if niveau != "prudent":
                # Dès qu'un droit dépasse la lecture, le sous-agent charge le
                # contrat du coffre : il écrit **dans ses règles**, pas à côté.
                # Ligne A2 : pas l'`AGENTS.md` du coffre (≈ 8 Ko, et sa Méthode
                # fait lire le noyau entier) mais le **contrat de poche**, ce
                # qui protège l'acte d'écrire, engendré à chaque départ depuis
                # le noyau (`generer_prompt.py --poche`). Il porte le nom
                # `AGENTS.md` parce que c'est ce fichier qu'opencode charge
                # (mesuré en B0). Sans contrat, pas de droit : le sous-agent
                # ne part pas plutôt que d'écrire sans règle.
                contrat = sous_agents.contrat_de_poche(coffre_reel)
                with open(os.path.join(dossier, "AGENTS.md"), "w", encoding="utf-8") as f:
                    f.write(contrat)
                if utilisateur:
                    os.chmod(f.name, 0o644)  # lisible de l'autre compte, quel que soit l'umask

            isolement = None
            if utilisateur:
                murs = None
                if au_bac:
                    prise = module_relais.socket_du_pont_isole(
                        module_relais.chemin_socket(self.deps.config.dossier_donnees),
                        version.get("outil", ""), utilisateur)
                    if not prise:
                        raise ValueError(module_relais.REFUS_RELAIS)
                    murs = {"prise": os.path.basename(prise),
                            "etiquette": module_relais.etiquette_de_lancement(version.get("nom", ""))}
                isolement = isolation.Lancement(
                    utilisateur, nom_cli, dossier, self.deps.config.dossier_donnees, bac=murs)

            fournisseur_sous = AcpProvider(
                nom_cli,
                isolement=isolement,
                dossier_travail=dossier,
                demander_permission=juge,
                serveurs_mcp=serveurs,
                modele_outil=modele_outil,
                environnement=environnement,
                effort=version.get("effort", "normal"),
                # Personne ne clique derrière ce rappel : seul un accord valable
                # pour cette demande est accepté, sinon c'est un refus.
                une_seule_fois=True,
                # T1 : le profil de version, sans quoi ce pont ne saurait pas
                # reconnaître une délégation native — un sous-agent opencode qui
                # délègue lui-même resterait muet (relecture adverse, #129).
                outil=version.get("outil", ""),
                # Le silence toléré (`OBSIA_UI_DELAI_REPONSE`), le même que
                # celui de la session qui délègue.
                delai_reponse=self.deps.config.delai_reponse,
                # Bac à sable (2026-11-15) : les murs autour du pont — coffre
                # en lecture seule, le dossier de travail seul inscriptible,
                # `$HOME` jetable, `/proc` isolé. Réseau fermé, tout sort par
                # le relais ; pour vibe, « ask » posé et vérifié dès l'ouverture.
                # S4b : la socket du relais **de cette instance** — jamais
                # recalculée dans le bac, c'est elle qui sait la sienne.
                # Correction de cap (2026-11-16) : ces murs ne concernent que
                # les versions qui partent dans le bac — hors bac, `None` :
                # pas de bwrap, réseau direct, worktrees de l'agent.
                bac=({"racine": coffre_reel,
                      "outil": version.get("outil", ""),
                      "etiquete": module_relais.etiquette_de_lancement(version.get("nom", "")),
                      "cache_npm": cache_pont,
                      "socket": module_relais.chemin_socket(
                          self.deps.config.dossier_donnees)}
                     if au_bac and not utilisateur else None),
                # Le binaire extrait du cache, pas l'interpréteur à la demande
                argv_pont=argv_pont,
                imposer_mode="ask" if version.get("outil") == "acp:vibe" else "",
            )
            prompt, instruction = sous_agents.consigne(
                fiche, session.agent, tache.strip(), absolus, self.deps.config.chemin_coffre, niveau,
                au_bac=au_bac,
                worktrees=worktrees_ouverts(self.deps.config, version["agent"], projet, utilisateur))
            return fournisseur_sous, prompt, instruction

        texte = self.deps.pupitre.proposer(
            session.id, lambda c: self.deps.magasin.poser_sous_agent(session, tour, c), carte,
            lancer, reveiller=self._reveiller_sur_sous_agent,
            sans_carte=relecture is not None and relecture.sans_carte)
        return texte, False

    def _relancer_sous_agent(self, id_session: str, id_carte: str, corps: dict) -> None:
        """R3 (US-98) : relance d'un clic, sur une autre version, le ticket d'un
        sous-agent tombé sur sa limite. Le clic est la décision : un tour
        d'affichage au nom de la personne porte une carte neuve, validée,
        reconstruite depuis l'ancienne (tâche, chemins) — pas depuis un lanceur
        gardé en mémoire, si bien qu'elle se relance aussi après un redémarrage.
        Elle compte comme un nouveau sous-agent : file, carte et réveil."""
        version_id = corps.get("version")
        if not isinstance(version_id, str) or not version_id:
            self._json(400, {"erreur": "« version » attendue : celle qui reprend le ticket"})
            return
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "conversation introuvable"})
            return
        version = self.deps.registre_versions.obtenir(version_id)
        if version is None or version.get("catalogue") != "sous-agent" or not sous_agents.lancable(version)[0]:
            self._json(409, {"erreur": "cette version ne peut pas reprendre le ticket en sous-agent"})
            return
        # Relecture de R3 (F1) : la version se refuse avant la réservation — une
        # marque publiée puis retirée ferait refuser à tort le clic d'un autre écran.
        visee = next((t.sous_agent for t in session.tours if isinstance(t.sous_agent, dict)
                      and t.sous_agent.get("id") == id_carte), None) or {}
        if version_id == visee.get("version_id"):
            self._json(409, {"erreur": "cette version est celle qui a atteint sa limite : choisissez-en une autre"})
            return
        ancien = self.deps.magasin.reserver_relance(session, id_carte)
        if ancien is None:
            self._json(409, {"erreur": "cette carte n'est pas un sous-agent à sa limite, ou elle est déjà relancée"})
            return
        carte = ancien.sous_agent
        # Relecture de R3 (F4) : la ligne au nom de la personne nomme la tâche,
        # elle ne la recopie pas — la carte neuve la porte entière.
        tache = sous_agents._une_ligne(carte.get("tache"))
        court = tache if len(tache) <= 80 else tache[:80] + "…"
        texte = f"Relancer le sous-agent « {court} » avec {version.get('nom', '')}"
        try:
            tour = self.deps.magasin.demarrer_tour(
                session, texte, affichage={"qui": "vous", "texte": texte}, seul=True)
        except FilOccupe as exc:
            self.deps.magasin.liberer_relance(session, ancien)
            self._json(409, {"erreur": str(exc)})
            return
        try:
            reponse, refus = self._appel_sous_agent(
                session, {"tache": carte.get("tache", ""), "chemins": carte.get("chemins") or [],
                          "version": version_id}, tour=tour)
            nouvelle = tour.sous_agent if isinstance(tour.sous_agent, dict) else {}
            if refus or not nouvelle.get("id"):
                raise ValueError(reponse)
            # Tranchée **avant** de partir : un sous-agent qui finit avant que
            # la validation rende la main trouvait sa carte non tranchée, le
            # plafond des réveils l'arrêtait, et son compte rendu ne revenait
            # jamais (course vue en CI parallèle, 2026-12-22).
            self._personne_a_agi(session.id, nouvelle["id"])
            self.deps.pupitre.decider(session.id, nouvelle["id"], "valider", version_id)
        except Exception as exc:  # noqa: BLE001 — le tour se clôt, la carte retrouve son bouton
            self.deps.magasin.terminer_tour(session, tour, erreur=f"relance impossible : {exc}")
            self.deps.magasin.liberer_relance(session, ancien)
            self._json(409, {"erreur": f"relance impossible : {exc}"})
            return
        self.deps.magasin.terminer_tour(session, tour)
        self._json(200, {"ok": True, "sous_agent": nouvelle["id"]})

    def _post_sous_agent(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        try:
            if len(morceaux) == 5 and morceaux[4] == "relance":
                # R3 : la relance répond elle-même — elle a ses propres refus.
                self._relancer_sous_agent(morceaux[1], morceaux[3], corps)
                return
            # T2b (relecture #131, point 2) : un clic sur une carte est un acte
            # de la personne — la carte est tranchée, son compte rendu est la
            # suite d'un clic et ne comptera pas dans le plafond des réveils.
            # Tranchée **avant** d'agir : un sous-agent qui finit avant que le
            # clic rende la main trouvait sa carte non tranchée, le plafond
            # l'arrêtait, et son compte rendu ne revenait jamais (course vue en
            # CI parallèle, 2026-12-22, d'abord sur la relance).
            geste_sur_carte = (len(morceaux) == 5 and morceaux[4] == "arret") or (
                len(morceaux) == 4 and corps.get("decision") in ("valider", "refuser"))
            if geste_sur_carte:
                self._personne_a_agi(morceaux[1], morceaux[3])
            if len(morceaux) == 5 and morceaux[4] == "arret":
                self.deps.pupitre.arreter(morceaux[1], morceaux[3])
            elif len(morceaux) == 6 and morceaux[4] == "ecritures":
                # T3b : la personne tranche une écriture proposée. Un booléen et
                # rien d'autre — un « oui » en chaîne n'est pas un accord.
                accorde = corps.get("accorde")
                if not isinstance(accorde, bool):
                    self._json(400, {"erreur": "« accorde » attendu : true ou false"})
                    return
                self.deps.pupitre.repondre_ecriture(
                    morceaux[1], morceaux[3], morceaux[5], accorde)
                self._json(200, {"ok": True})
                return
            elif len(morceaux) == 4 and corps.get("decision") in ("valider", "refuser"):
                version = corps.get("version")
                # Décision 2026-11-14 : plus de choix « peut écrire » sur la
                # carte — le niveau de la version choisie est le réglage.
                self.deps.pupitre.decider(morceaux[1], morceaux[3], corps["decision"],
                                version if isinstance(version, str) and version else None)
            else:
                self._json(400, {"erreur": "décision attendue : « valider » ou « refuser »"})
                return
        except ValueError as exc:
            self._json(409, {"erreur": str(exc)})
            return
        self._json(200, {"ok": True})
