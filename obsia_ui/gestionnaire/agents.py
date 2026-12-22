"""Les agents de la machine, les fournisseurs, leurs efforts, les niveaux
et la délégation à un sous-agent.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import os
import secrets

from .. import arbitre_reseau, agents_cli, bac as module_bac, cache_npm, harnais, relais as module_relais, demandes as module_demandes, efforts as module_efforts, favoris as module_favoris, fournisseurs as module_fournisseurs, mcp_propres, niveaux as module_niveaux, permissions, secrets as module_secrets, versions as module_versions, sous_agents, vault
from ..config import adresse_d_appairage
from ..providers.acp import AcpProvider
from ..providers.base import FournisseurInjoignable, FournisseurMalConfigure
from ..session import ElevationRefusee, FilOccupe
from . import commun
from .commun import _outils_connus


def est_dans_le_bac(chemins, bac: str) -> bool:
    """Vrai si **tous** les chemins d'une demande d'écriture restent dans le
    dossier ouvert du sous-agent. Bac à sable (2026-11-15, option A validée) :
    la zone d'écriture de la voie sous-agent EST ce dossier — pas l'habituel
    `EN-VRAC/` entier. Le juge et les murs de `bac.commande` disent la même
    chose : ce que l'un refuse, l'autre n'aura pas de toute façon (lecture
    seule), et personne ne se voit accorder ce que la machine ne laissera pas
    faire. Une demande sans chemin reste sans droit.
    """
    if not bac or not chemins:
        return False
    murs = os.path.realpath(bac)
    for chemin in chemins or ():
        try:
            absolu = os.path.realpath(str(chemin))
        except (TypeError, ValueError, OSError):
            return False
        if absolu != murs and not absolu.startswith(murs + os.sep):
            return False
    return True


def interdite_a_cette_voie(racine: str, chemins) -> bool:
    """Vrai si un chemin d'**écriture** tombe dans une zone qu'un délégué n'écrit pas.

    `PROJETS/` est une zone d'écriture du contrat, mais pour la boucle
    principale seulement : là, chaque écriture passe par Kev. Dans la voie
    déléguée personne ne valide, donc l'accorder reviendrait à écrire sans
    témoin. Même raison pour `OBSIA/brouillon/`, et pour les deux surfaces
    propres à la personne — `MEMOIRES/préférences/` et
    `PERSONNELS/profil-utilisateur.md` — que tous les agents partagent.

    **La lecture reste libre** : c'est l'écriture qui est refusée, et fermer la
    lecture des carnets et des plans priverait le délégué de ce dont il a besoin
    pour travailler. L'appelant ne consulte donc cette fonction que pour les
    genres d'écriture.
    """
    for interdit in ("PROJETS", "OBSIA/brouillon",
                     "MEMOIRES/préférences", "PERSONNELS/profil-utilisateur.md"):
        cible = os.path.realpath(os.path.join(racine, interdit))
        for chemin in chemins or ():
            texte = str(chemin)
            absolu = os.path.realpath(texte if os.path.isabs(texte)
                                      else os.path.join(racine, texte))
            if absolu == cible or absolu.startswith(cible + os.sep):
                return True
    return False


def juge_la_demande(config, nom_agent: str, niveau: str, demande: dict) -> tuple:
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
    - confiance : et écrire dans une zone (l'écriture est ensuite **validée**
      par la carte, `Pupitre.demander_ecriture`) ;
    - autonome : et les commandes (`GENRES_DE_COMMANDE`), validées sur la carte
      (`Pupitre.demander_commande`) — les écritures, elles, y sont **libres
      pour la personne** (plus de carte d'écriture, décision 2026-11-15) mais
      toujours jugées sans carte : ce que `classer` accepte passe, le reste
      est refusé ;
    - dangereux : tout, sans validation — le niveau, confirmé par son mot écrit.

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
    if niveau in ("confiance", "autonome", "dangereux"):
        genres += sous_agents.GENRES_D_ECRITURE
    if niveau in ("autonome", "dangereux"):
        genres += sous_agents.GENRES_DE_COMMANDE
    if genre not in genres:
        return False, (f"le genre « {genre or 'inconnu'} » n'est pas accordé à un "
                       f"sous-agent de niveau {niveau}.")
    chemins = permissions.chemins_demandes(demande)
    if genre in sous_agents.GENRES_D_ECRITURE and interdite_a_cette_voie(
        config.chemin_coffre, chemins
    ):
        return False, ("PROJETS/, OBSIA/brouillon/, MEMOIRES/préférences/ et "
                       "PERSONNELS/profil-utilisateur.md ne sont pas accordés en "
                       "écriture à un sous-agent : dans la boucle principale, Kev "
                       "valide chaque écriture ; ici personne ne le fait (ce sera T3b).")
    try:
        noms_agents = [a.nom for a in vault.lister_agents(config.chemin_coffre)]
    except Exception:
        noms_agents = None
    try:
        categorie, raison = permissions.classer(
            config.chemin_coffre, nom_agent, niveau == "prudent",
            config.dossier_worktrees, chemins, genre,
            ecrit=permissions.porte_une_ecriture(demande),
            noms_agents=noms_agents,
            interdits=[config.dossier_donnees],
        )
    except Exception:
        # Un juge qui lève n'accorde rien : le doute ne s'écrit pas.
        return False, "la demande n'a pas pu être jugée : refusée par précaution."
    accordees = ["lecture_coffre"]
    if niveau in ("confiance", "autonome", "dangereux"):
        accordees += ["ecriture_zone", "commande"] if False else ["ecriture_zone"]
    if genre in sous_agents.GENRES_DE_COMMANDE:
        # Une commande validée (autonome) ou accordée d'office (dangereux) :
        # la classe dit « commande » quand elle ne nomme pas de fichier.
        return (niveau in ("autonome", "dangereux")
                and categorie in ("commande", "ecriture_zone", "lecture_coffre")), raison
    accordees += ["lecture_hors_coffre", "ecriture_hors_zone"] if niveau == "dangereux" else []
    return categorie in accordees, raison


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
        """Règle le niveau d'autorisation d'une session.

        L'ordre compte : si le canal refuse l'élévation (session d'origine
        `voix`, Dangereux compris), la réponse est 409 `elevation_refusee`
        **avant** l'invitation à écrire « dangereux » — on n'invite pas à
        confirmer ce qui n'ouvrira rien. Vient ensuite la confirmation écrite
        de Dangereux (`"confirmation": "dangereux"`, exacte), puis le domaine,
        qui reste seul juge (`ElevationRefusee`, `ValueError`)."""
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
        if niveau == "dangereux" and corps.get("confirmation") != module_niveaux.CONFIRMATION_DANGEREUX:
            self._json(400, {"erreur": (
                "Le niveau Dangereux se confirme en écrivant « dangereux » : il accorde d'office "
                "la lecture et l'écriture hors du coffre.")})
            return
        # Le mot du cran se juge ici comme le domaine le juge : casse et
        # espaces comprises — c'est la même définition, pas deux.
        if niveau == module_niveaux.NOM_SORTIES_ASSUMEES and " ".join(
                str(corps.get("confirmation") or "").split()).lower() \
                != module_niveaux.CONFIRMATION_SORTIES_ASSUMEES:
            self._json(400, {"erreur": (
                "Le cran « sorties assumées » se confirme en écrivant « sorties assumées » : "
                "pendant deux heures, plus aucune carte ne se posera — écritures, commandes et accès "
                "à une autre machine compris — et les sorties partiront chez le fournisseur du modèle. "
                "Seuls les secrets restent refusés ou masqués.")})
            return
        # Même ordre que Dangereux : le canal tranche avant le mot écrit. Le
        # cran n'est pas un niveau (`est_une_elevation` ne le voit pas), la
        # route le dit elle-même — le domaine jugerait pareil.
        if niveau == module_niveaux.NOM_SORTIES_ASSUMEES and session.origine == "voix":
            self._json(409, {"erreur": (
                "À la voix, une session ne s'élève pas : demandez le cran « sorties assumées » à l'écran."),
                "code": "elevation_refusee"})
            return
        try:
            regle = self.deps.magasin.regler_niveau(session, niveau, confirmation=corps.get("confirmation"))
        except ElevationRefusee as refus:
            self._json(409, {"erreur": str(refus), "code": "elevation_refusee"})
            return
        except ValueError as exc:
            self._json(400, {"erreur": str(exc)})
            return
        if niveau == module_niveaux.NOM_SORTIES_ASSUMEES:
            self._json(200, {"niveau": "autonome", "sorties_assumees": session.sorties_assumees})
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
        carte = {
            "appelant": session.agent,
            "tache": tache.strip(),
            "chemins": list(chemins or []),
            "version_id": proposee["id"] if proposee else "",
            "versions": versions,
        }
        def lancer(dossier: str, version_id: str, demande: Optional[dict] = None):
            version = self.deps.registre_versions.obtenir(version_id) if version_id else None
            if version is None:
                raise ValueError("aucune version choisie sur la carte")
            if version.get("catalogue") != "sous-agent":
                raise ValueError("une version d'agent ne se lance pas en sous-agent")
            ok, raison = sous_agents.lancable(version)
            if not ok:
                raise ValueError(raison)
            # Décision 2026-11-14 : le **niveau** de la version est le seul
            # réglage de permission — la carte l'affiche, la version fait foi.
            niveau = module_niveaux.normaliser(version.get("niveau"))
            # Bac selon le niveau (correction de cap, 2026-11-16) : prudent et
            # vibe partent dans le bac ; claude/opencode en confiance, autonome
            # ou dangereux, hors bac — zones habituelles, réseau direct.
            au_bac = sous_agents.declenche_le_bac(version)
            fiche = vault.lire_agent(self.deps.config.chemin_coffre, version["agent"]).corps
            _, nom_cli, modele_outil = module_versions.vers_session(version)
            # Aucun MCP de la version n'est transmis au sous-agent : le juge ne
            # voit pas leurs appels (la mesure sur opencode n'a pas pu établir
            # qu'ils passent par le rappel), et plusieurs savent écrire
            # (`ecrivain-du-coffre`, `git-hub`, `nextcloud`). Les rouvrir
            # demande la validation de T3b, pas un défaut implicite.
            serveurs = []
            coffre_reel = os.path.realpath(self.deps.config.chemin_coffre)
            # Bac à sable (2026-11-15) : le dossier ouvert de cette version —
            # créé s'il manque, au nom assaini, **sans lien symbolique sur
            # le chemin** (revue #205 : un lien préexistant, le sous-agent ne
            # part pas, la carte dit pourquoi). C'est la zone d'écriture de la
            # voie sous-agent (option A validée) : le juge et les murs de
            # `module_bac.commande` disent la même chose, du même chemin vérifié.
            ouvert = module_bac.dossier_ouvert(coffre_reel, version["nom"])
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
                demande plus et le juge ne tourne pas) ; les commandes dès
                autonome ; Dangereux ne valide plus rien. Et le bac borne ceux
                qui y partent (correction de cap, 2026-11-16) : dans le bac,
                la zone d'écriture de la voie sous-agent est le dossier ouvert
                de la version — rien d'autre, `est_dans_le_bac` le dit à
                l'identique des murs ; hors bac (claude et opencode au-delà
                de prudent), le juge des zones habituelles suffit —
                `juge_la_demande` seul, qui porte `interdite_a_cette_voie`.
                """
                accorde, _ = juge_la_demande(self.deps.config, version["agent"], niveau, permission)
                if not accorde:
                    return False
                genre = ((permission.get("toolCall") or {}).get("kind")
                         if isinstance(permission, dict) else "")
                if genre in sous_agents.GENRES_D_ECRITURE and au_bac:
                    # Dans le bac, la zone d'écriture de la voie sous-agent
                    # EST le dossier ouvert de la version (option A validée) :
                    # une écriture ailleurs n'arrive jamais à la carte — elle
                    # échouerait de toute façon en lecture seule dans le bac.
                    if not est_dans_le_bac(permissions.chemins_demandes(permission), ouvert):
                        return False
                if genre in sous_agents.GENRES_DE_LECTURE and sous_agents.est_direct(version):
                    # Relecture #286 : un modèle direct lit par le serveur, pas
                    # depuis le bac — seul ce juge le borne. Même Dangereux ne
                    # lit qu'où les murs du bac laisseraient lire : coffre et
                    # worktrees, comme les sous-agents dans le bac.
                    chemins = permissions.chemins_demandes(permission)
                    zones = commun.zones_de_lecture(self.deps.config)
                    if not chemins or not all(
                        any(est_dans_le_bac([c], z) for z in zones) for c in chemins
                    ):
                        return False
                if genre in sous_agents.GENRES_DE_COMMANDE:
                    if niveau == "dangereux":
                        return True
                    # Sans carte vivante (appel direct, test), personne ne
                    # peut valider : pas de commande.
                    if demande is None:
                        return False
                    # `racine` manquait (2026-11-18) : toute commande d'un
                    # sous-agent plantait — tests/test_appels_du_pupitre.py.
                    return self.deps.pupitre.demander_commande(
                        demande, permission, racine=coffre_reel, agent=version["agent"],
                        delai=self.deps.config.delai_ecriture)
                if genre in sous_agents.GENRES_D_ECRITURE and niveau == "confiance":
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
                            self.deps.config, version["agent"], niveau, d)[0],
                        racine=coffre_reel,
                        agent=version["agent"],
                        delai=self.deps.config.delai_ecriture)
                return True

            if sous_agents.est_direct(version):
                # Modèle direct en sous-agent (2026-11-25, décisions de
                # l'utilisateur) : tous les modèles directs, locaux compris ;
                # écriture au seul dossier ouvert, commandes dans le bac sous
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
                    dossier_ouvert=(os.path.relpath(ouvert, coffre_reel)
                                    if niveau != "prudent" else ""),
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
                    dossier=ouvert,
                    zones=commun.zones_de_lecture(self.deps.config),
                    socket_relais=module_relais.chemin_socket(self.deps.config.dossier_donnees))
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
            if version.get("outil") == "acp:claude":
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
                if (version.get("outil", "").strip().lower() == "acp:vibe"
                        and not environnement.get("MISTRAL_API_KEY")):
                    raise ValueError(module_relais.MESSAGE_CLE_VIBE)
            # La barrière du niveau (opencode) : prudent trace le deny mesuré
            # en B0, confiance ouvre l'écriture à `ask`, autonome y ajoute le
            # shell, dangereux met tout à `allow`.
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

            fournisseur_sous = AcpProvider(
                nom_cli,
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
                # en lecture seule, le dossier de la version seul inscriptible,
                # `$HOME` jetable, `/proc` isolé. Réseau fermé, tout sort par
                # le relais ; pour vibe, « ask » posé et vérifié dès l'ouverture.
                # S4b : la socket du relais **de cette instance** — jamais
                # recalculée dans le bac, c'est elle qui sait la sienne.
                # Correction de cap (2026-11-16) : ces murs ne concernent que
                # les versions qui partent dans le bac — hors bac, `None` :
                # pas de bwrap, réseau direct, zones habituelles du juge.
                bac=({"racine": coffre_reel, "ouvert": ouvert,
                      "outil": version.get("outil", ""),
                      "etiquete": version.get("nom", ""),
                      "cache_npm": cache_pont,
                      "socket": module_relais.chemin_socket(
                          self.deps.config.dossier_donnees)}
                     if au_bac else None),
                # Le binaire extrait du cache, pas l'interpréteur à la demande
                argv_pont=argv_pont,
                imposer_mode="ask" if version.get("outil") == "acp:vibe" else "",
            )
            # Dans le bac, la consigne donne le dossier ouvert : c'est le seul
            # inscriptible. Hors bac (2026-11-16), les zones permises ne se
            # résument pas à un dossier — le droit se lit dans le niveau.
            prompt, instruction = sous_agents.consigne(
                fiche, session.agent, tache.strip(), absolus, self.deps.config.chemin_coffre, niveau,
                dossier_ouvert=(os.path.relpath(ouvert, coffre_reel)
                                if au_bac and niveau != "prudent" else ""))
            return fournisseur_sous, prompt, instruction

        texte = self.deps.pupitre.proposer(
            session.id, lambda c: self.deps.magasin.poser_sous_agent(session, tour, c), carte,
            lancer, reveiller=self._reveiller_sur_sous_agent)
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
