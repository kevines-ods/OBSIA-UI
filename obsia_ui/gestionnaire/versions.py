"""Les versions d'agent : lecture, réglages, renommage, suppression,
réinitialisation et changement de version d'une session.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from .. import chantiers, etats, memoire
from .. import boucle as module_boucle, favoris as module_favoris, mcp, mcp_propres, efforts as module_efforts, sous_agents, versions as module_versions, vault
from ..session import FilOccupe, TourNonRelayable
from .commun import MCP_GRISE_DIRECT, _mcp_de_version_detail, _outils_connus

class VersionsMixin:
    """Les versions d'agent : lecture, réglages, renommage, suppression,"""

    def _get_versions(self, chemin: str, morceaux: list[str]) -> None:
        # Les versions d'agents (tranche E), chacune dite **orpheline**
        # quand son agent de base a quitté le coffre : relu à chaque
        # appel, jamais supprimée en silence.
        try:
            declares = [a.nom for a in vault.lister_agents(self.deps.config.chemin_coffre)]
            liste = self.deps.registre_versions.lister()
        except (vault.CoffreIntrouvable, vault.FicheIllisible, module_versions.VersionsIllisibles) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        try:
            self._json(200, {
                "versions": [self._version_json(v, declares) for v in liste],
                "agents": declares,
                "outils": _outils_connus(self.deps),
                "defaut": self.deps.registre_versions.defaut(),
                "defauts_agents": self.deps.registre_versions.defauts_agents(),
            })
        except mcp.McpIllisible as exc:
            self._json(500, {"erreur": str(exc)})
        return

    def _post_versions(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        try:
            self._versions(morceaux[1:], corps)
        except module_versions.VersionsIllisibles as exc:
            self._json(500, {"erreur": str(exc)})

    def _post_version(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._changer_version(morceaux[1], corps)

    def _post_reinitialisation(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._reinitialiser(morceaux[1], corps)

    def _post_nom(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._renommer(morceaux[1], corps)

    def _post_suppression(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self.deps.pupitre.arreter_session(morceaux[1])
        self._supprimer(morceaux[1])

    def _versions(self, suite: list[str], corps: dict) -> None:
        """Créer, renommer, supprimer une version d'agent (tranche E). Aucun
        de ces gestes n'ouvre un fichier du coffre : seulement
        `versions.json`, au dossier de données (critère 16)."""
        if not suite:
            agent = corps.get("agent")
            try:
                if not isinstance(agent, str):
                    raise vault.AgentIntrouvable("Une version reprend un agent du coffre : choisissez-le dans la liste.")
                vault.lire_agent(self.deps.config.chemin_coffre, agent)
            except vault.AgentIntrouvable as exc:
                self._json(400, {"erreur": f"{exc} Une version ne crée pas de rôle : elle reprend un agent que le coffre déclare."})
                return
            except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                self._json(500, {"erreur": str(exc)})
                return
            outil = self._outil_valide(corps.get("outil"))
            if not outil:
                self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {corps.get('outil')} »."})
                return
            try:
                # Décision 2026-11-14 : plus de case « peut écrire » — le
                # niveau est le seul réglage de permission, et Dangereux son
                # mot écrit (le même que les sessions).
                cree = self.deps.registre_versions.creer(corps.get("nom"), agent, outil, corps.get("modele"),
                                               corps.get("niveau"), corps.get("catalogue"),
                                               confirmation=corps.get("confirmation"),
                                               outils_harnais=corps.get("outils_harnais"),
                                               acces_distant=corps.get("acces_distant"))
            except module_versions.VersionInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            self._json(201, cree)
            return
        if suite == ["defaut"]:
            choisie = corps.get("version")
            if isinstance(choisie, str) and choisie:
                v = self.deps.registre_versions.obtenir(choisie)
                if v is not None and v.get("catalogue") == "sous-agent":
                    self._json(400, {"erreur": (
                        f"« {v['nom']} » est une version de sous-agent : elle ne peut pas "
                        "être la version par défaut, qui ouvre des conversations.")})
                    return
            if not isinstance(choisie, str) or not self.deps.registre_versions.fixer_defaut(choisie):
                self._json(400, {"erreur": "Version inconnue : choisissez-en une de la liste, ou aucune."})
                return
            self._json(200, {"defaut": self.deps.registre_versions.defaut()})
            return
        if suite == ["defaut-agent"]:
            # Le défaut propre à un agent (2026-12-10) : sa version de départ,
            # devant la version par défaut commune.
            agent, choisie = corps.get("agent"), corps.get("version")
            if not isinstance(agent, str) or not agent or not isinstance(choisie, str):
                self._json(400, {"erreur": "Attendu : un agent et une version (vide pour retirer)."})
                return
            # Ce que la page ne propose pas, le serveur le refuse aussi
            # (relecture 2026-12-10) : une version sans outil sur cette
            # machine, ou dont l'agent a quitté le coffre.
            v = self.deps.registre_versions.obtenir(choisie) if choisie else None
            if v is not None and not self._outil_valide(v["outil"]):
                self._json(400, {"erreur": f"L'outil de « {v['nom']} » n'est plus disponible : elle ne peut pas être une version de départ."})
                return
            if v is not None:
                try:
                    declares = [a.nom for a in vault.lister_agents(self.deps.config.chemin_coffre)]
                except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                    self._json(500, {"erreur": str(exc)})
                    return
                if v["agent"] not in declares:
                    self._json(400, {"erreur": f"L'agent « {v['agent']} » n'est plus déclaré par le coffre : « {v['nom']} » ne peut pas être sa version de départ."})
                    return
            try:
                defauts = self.deps.registre_versions.fixer_defaut_agent(agent, choisie)
            except module_versions.VersionInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            self._json(200, {"defauts_agents": defauts})
            return
        if len(suite) != 2:
            self._json(404, {"erreur": "route inconnue"})
            return
        identifiant, geste = suite
        if geste == "mcp":
            self._regler_mcp(identifiant, corps.get("mcp"))
            return
        if geste == "effort":
            self._regler_effort(identifiant, corps.get("effort"))
            return
        if geste == "suppression":
            if self.deps.registre_versions.supprimer(identifiant):
                self._json(200, {"supprime": identifiant})
            else:
                self._json(404, {"erreur": "version introuvable"})
            return
        if geste == "renommage":
            try:
                renommee = self.deps.registre_versions.renommer(identifiant, corps.get("nom"))
            except module_versions.VersionInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            if renommee is None:
                self._json(404, {"erreur": "version introuvable"})
            else:
                self._json(200, renommee)
            return
        if geste == "edition":
            # Phase 24, tranche E2 (US-66) : le formulaire d'édition envoie
            # les cinq champs en une écriture. L'agent et l'outil sont
            # vérifiés ici, comme à la création — jamais pris tels quels.
            agent = corps.get("agent")
            try:
                if not isinstance(agent, str):
                    raise vault.AgentIntrouvable("Une version reprend un agent du coffre : choisissez-le dans la liste.")
                vault.lire_agent(self.deps.config.chemin_coffre, agent)
            except vault.AgentIntrouvable as exc:
                self._json(400, {"erreur": f"{exc} Une version ne crée pas de rôle : elle reprend un agent que le coffre déclare."})
                return
            except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                self._json(500, {"erreur": str(exc)})
                return
            outil = self._outil_valide(corps.get("outil"))
            if not outil:
                self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {corps.get('outil')} »."})
                return
            try:
                editee = self.deps.registre_versions.editer(identifiant, corps.get("nom"), agent, outil,
                                                  corps.get("modele"), corps.get("niveau"),
                                                  corps.get("catalogue"),
                                                  confirmation=corps.get("confirmation"),
                                                  outils_harnais=corps.get("outils_harnais"),
                                               acces_distant=corps.get("acces_distant"))
            except module_versions.VersionInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            if editee is None:
                self._json(404, {"erreur": "version introuvable"})
            else:
                self._json(200, editee)
            return
        self._json(404, {"erreur": "route inconnue"})

    def _version_json(self, v: dict, declares: list[str]) -> dict:
        """Une version telle que le module Agents la montre (phase 21) :
        ce qu'elle propose, ce qui est grisé et pourquoi, ce qui est tombé.
        Les disparitions constatées ici sont **rangées** : la coche s'efface
        et l'avis reste, jusqu'à ce que l'utilisateur recoche."""
        orpheline = v["agent"] not in declares
        acp = v["outil"].startswith(module_versions.PREFIXE_ACP)
        # Retour du 2026-11-17 : toute version reçoit ses MCP — ACP, ou direct
        # (l'interface en est alors cliente, sans case à cocher d'abord).
        recoit_mcp = True
        proposes = []
        # 2026-11-18 : un MCP coché mais à régler (valeur d'exemple au
        # gabarit) se dit ici, à l'écran Agents — pas seulement au premier
        # tour d'une session, où on le découvrait trop tard.
        a_regler = {}
        if recoit_mcp and not orpheline:
            _, disparus, a_regler = _mcp_de_version_detail(self.deps.config, v)
            if disparus:
                self.deps.registre_versions.noter_disparus(v["id"], disparus)
                v = self.deps.registre_versions.obtenir(v["id"]) or v
            proposes = self._mcp_proposes(v["agent"], v.get("catalogue"), v["outil"], v.get("outils_harnais") is True)
        # 2026-11-16 : un sous-agent ne lance pas de sous-agent — les interdits
        # ne se lisent plus sur la version, ni cochés au lancement. Une version
        # qui les portait avant la règle les voit dits ici, une fois, au lieu
        # de disparaître en silence.
        interdits_lus = []
        if v.get("catalogue") == "sous-agent":
            interdits_lus = [{"nom": m, "raison": sous_agents.raison_interdit_au_sous_agent(m)}
                             for m in v.get("mcp", []) if m in sous_agents.INTERDITS_SOUS_AGENT]
            v = {**v, "mcp": sous_agents.sans_interdits(v.get("mcp", []))}
        agent_cli = v["outil"][len(module_versions.PREFIXE_ACP):] if acp else ""
        # Un outil disparu (Ollama retiré, pont désinstallé) : la version ne
        # peut plus tourner, et le panneau le dit (relecture PR #98).
        outil_disparu = not self._outil_valide(v["outil"])
        niveaux = module_efforts.niveaux(v["outil"], agent_cli, v.get("modele", ""), self.deps.efforts_exposes)
        if outil_disparu:
            raison = "l'outil de cette version n'est plus disponible"
            niveaux = {n: ({"possible": True, "raison": ""} if n == "normal" else {"possible": False, "raison": raison})
                       for n in ("aucun", "faible", "normal", "eleve")}
        # Cadrage 2026-11-06 : une version de sous-agent porte son statut
        # `lancable` (même juge que l'enum de proposer_sous_agent), pour que la
        # page « Sous-agents » dise pourquoi elle n'est pas proposée.
        lancable, lancable_raison = sous_agents.lancable(v)
        return {
            **v,
            "lancable": lancable if v.get("catalogue") == "sous-agent" else None,
            "lancable_raison": lancable_raison if v.get("catalogue") == "sous-agent" else "",
            # Bac selon le niveau (2026-11-16) : la page « Sous-agents » dit,
            # par version, qui part dans le bac — et par quel réseau.
            "au_bac": (sous_agents.declenche_le_bac(v)
                       if v.get("catalogue") == "sous-agent" else None),
            "orpheline": orpheline,
            "outil_disparu": outil_disparu,
            "mcp_proposes": proposes,
            "mcp_interdits": interdits_lus,
            "mcp_a_regler": [{"nom": n, "raison": r} for n, r in a_regler.items()],
            # Chantier MCP pour modèles directs (T4) : une version directe
            # aux outils du harnais reçoit ses MCP, l'interface en est cliente.
            "mcp_grise": "" if recoit_mcp else MCP_GRISE_DIRECT,
            "mcp_avertissement": mcp_propres.avertissement(agent_cli) if acp else "",
            "effort_niveaux": niveaux,
        }

    def _mcp_proposes(self, agent: str, catalogue: str | None = None,
                      outil: str = "", outils_harnais: bool = False) -> list[dict]:
        """Les MCP que l'agent `agent` déclare, chacun dit cochable ou non.
        Pour une version de sous-agent (`catalogue == "sous-agent"`), les MCP
        interdits viennent grisés, avec leur raison (liste unique dans
        `sous_agents`)."""
        interdits = sous_agents.INTERDITS_SOUS_AGENT if catalogue == "sous-agent" else ()
        # 2026-11-18 : un MCP réservé sans shell vient grisé sur une version
        # qui a un shell ; `reserve_sans_shell` laisse le formulaire le griser
        # aussi quand on coche « outils du harnais » sans enregistrer.
        acp = outil.startswith(module_versions.PREFIXE_ACP)
        avec_shell = acp or outils_harnais
        serveurs = {s.nom: s for s in mcp.lister(self.deps.config.chemin_coffre, self.deps.config.dossier_donnees)}
        proposes = []
        for nom in vault.lire_agent(self.deps.config.chemin_coffre, agent).mcp:
            s = serveurs.get(nom)
            if nom in interdits:
                proposes.append({
                    "nom": nom,
                    "configurable": False,
                    "raison": sous_agents.raison_interdit_au_sous_agent(nom),
                })
                continue
            if avec_shell and nom in module_versions.RESERVES_SANS_SHELL:
                proposes.append({
                    "nom": nom,
                    "configurable": False,
                    "reserve_sans_shell": True,
                    "raison": module_versions.raison_reserve_sans_shell(nom, acp),
                })
                continue
            proposes.append({
                "nom": nom,
                "reserve_sans_shell": nom in module_versions.RESERVES_SANS_SHELL,
                "configurable": bool(s and s.configurable),
                "raison": "" if s and s.configurable else (
                    f"aucune entrée dans {mcp.GABARIT}" if s else f"aucune fiche dans {mcp.DOSSIER_FICHES}/"),
            })
        return proposes

    def _get_mcp_proposes(self, chemin: str, morceaux: list[str]) -> None:
        """Les MCP proposés pour un couple agent × outil **pas encore
        enregistré** : le formulaire les montre dès la création, et les
        recharge quand l'agent ou l'outil change (retour du 2026-11-14)."""
        requete = parse_qs(urlparse(self.path).query)
        agent = requete.get("agent", [""])[0]
        outil = self._outil_valide(requete.get("outil", [""])[0])
        catalogue = requete.get("catalogue", [""])[0]
        if not outil:
            self._json(400, {"erreur": "Outil inconnu sur cette machine."})
            return
        try:
            proposes = self._mcp_proposes(agent, catalogue, outil)
        except vault.AgentIntrouvable as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except (vault.CoffreIntrouvable, vault.FicheIllisible, mcp.McpIllisible) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        self._json(200, {"mcp_proposes": proposes, "mcp_grise": ""})

    def _version_pour_agent(self, agent: str) -> dict | None:
        """La version de départ d'une conversation de l'agent `agent`
        (US-81) : la version de départ propre à cet agent (2026-12-10), sinon
        la version par défaut si elle est de cet agent, sinon la
        première de cet agent **dans l'ordre de création** (celui du
        registre) ; seules comptent celles dont l'outil est disponible sur
        cette machine."""
        candidates = [v for v in self.deps.registre_versions.lister()
                      if v["agent"] == agent and self._outil_valide(v["outil"])
                      and v.get("catalogue") != "sous-agent"]
        propre = self.deps.registre_versions.defauts_agents().get(agent)
        defaut = self.deps.registre_versions.defaut()
        return (next((v for v in candidates if v["id"] == propre), None)
                or next((v for v in candidates if v["id"] == defaut), None)
                or (candidates[0] if candidates else None))

    def _version_du_membre(self, session, agent: str) -> dict | None:
        """La version que la ligne d'équipe `version:<nom>` de `agent` nomme,
        ou None (hors équipe, ligne de l'ancienne forme, version disparue
        depuis le rappel). En équipe, la ligne l'emporte sur la version
        devinée et sur l'outil d'un ticket (Q1, tranche 3)."""
        ligne = next((a for a in (session.equipe or {}).get("agents", [])
                      if a.get("agent") == agent and a.get("version_id")), None)
        return self.deps.registre_versions.obtenir(ligne["version_id"]) if ligne else None

    def _changer_version(self, id_session: str, corps: dict) -> None:
        """Change la version d'une conversation ouverte (US-78, phase 27),
        parmi celles **du même agent**, tous outils confondus (US-82 : la
        règle « même outil » d'US-78 ne laissait rien à choisir). Le fil
        reste ; ce que la nouvelle version en reçoit, c'est `reprise` qui le
        décide (US-83)."""
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        version = self._version_pour(session, corps)
        if version is None:
            return
        reprise = (corps or {}).get("reprise", "vierge")
        if reprise not in ("vierge", "continuer"):
            self._json(400, {"erreur": "« reprise » vaut « vierge » ou « continuer »."})
            return
        fournisseur, modele, modele_outil = module_versions.vers_session(version)
        try:
            self.deps.magasin.changer_version(session, version, fournisseur, modele, modele_outil, reprise=reprise)
        except FilOccupe as exc:
            self._json(409, {"erreur": str(exc)})
            return
        self._apres_changement_de_moteur(id_session, session, fournisseur, reprise, "changement de version")

    def _version_pour(self, session, corps: dict) -> dict | None:
        """La version d'agent que `corps` désigne pour cette conversation, ou
        None, le refus déjà rendu : équipe, version inconnue, de sous-agent,
        d'un autre agent ou dont l'outil a disparu (US-78, US-82)."""
        if session.equipe:
            self._json(400, {"erreur": "Une équipe rappelée garde sa composition : sa version ne se change pas ici."})
            return None
        identifiant = (corps or {}).get("version")
        version = self.deps.registre_versions.obtenir(identifiant) if isinstance(identifiant, str) else None
        if version is None:
            self._json(400, {"erreur": "Version d'agent inconnue : elle a peut-être été supprimée du panneau Agents."})
            return None
        if version.get("catalogue") == "sous-agent":
            self._json(400, {"erreur": (
                f"La version « {version['nom']} » est une version de sous-agent : elle ne peut pas "
                "ouvrir de conversation. Choisissez une version d'agent.")})
            return None
        if version["agent"] != session.agent:
            self._json(400, {"erreur": (
                f"La version « {version['nom']} » est celle de l'agent « {version['agent']} », pas de "
                f"« {session.agent} » : ouvrez une nouvelle conversation pour changer d'agent.")})
            return None
        if not self._outil_valide(version["outil"]):
            self._json(400, {"erreur": (
                f"La version « {version['nom']} » vise un outil qui n'est plus disponible sur "
                f"cette machine (« {version['outil']} »).")})
            return None
        return version

    def _post_relais(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._relayer(morceaux[1], corps)

    def _relayer(self, id_session: str, corps: dict) -> None:
        """Relaie une conversation après un tour en erreur (quotas et relais,
        R1, US-95, US-96) : vers une version du même agent — la même comprise —,
        dans une session d'agent neuve. La reprise s'écrit maintenant, au clic :
        transcription du fil et carnet lié relus à ce moment ; elle part avec
        le message suivant. Rien ne part d'ici : le geste est celui de la
        personne, le tour aussi."""
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        version = self._version_pour(session, corps)
        if version is None:
            return
        tour_vise = (corps or {}).get("tour")
        if not isinstance(tour_vise, str) or not tour_vise:
            self._json(400, {"erreur": "Le tour coupé manque : envoyez {\"version\", \"tour\"}."})
            return
        # Un relais en attente (son tour a échoué à son tour) se remplace : la
        # transcription repart du même point, le carnet est relu maintenant.
        depuis = session.relais_depuis if session.relais_en_attente else session.debut_contexte
        bloc, avec_carnet = chantiers.carnet_de_relais(self.deps.config.chemin_coffre, session.chantier)
        texte, transmis, total = memoire.reprise_de_relais(session.tours[depuis:], session.agent, bloc)
        avis = (f"Relais vers « {version['nom']} » : {transmis} échange{'s' if transmis > 1 else ''} sur {total} "
                "transmis (transcription, sans le raisonnement), "
                + (f"avec le carnet `{session.chantier}`." if avec_carnet
                   else "sans carnet en cours lié."))
        fournisseur, modele, modele_outil = module_versions.vers_session(version)
        try:
            self.deps.magasin.relayer(session, version, fournisseur, modele, modele_outil,
                                      tour_vise, depuis, texte, avis)
        except FilOccupe as exc:
            self._json(409, {"erreur": str(exc)})
            return
        except TourNonRelayable as exc:
            self._json(409, {"erreur": str(exc)})
            return
        # Session d'agent neuve, même sur la même version : l'avis du relais
        # tient lieu d'avis de session neuve.
        self.deps.reserve.oublier(id_session)
        self._json(200, self._session_json(session))

    def _post_modele(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._changer_modele(morceaux[1], corps)

    def _changer_modele(self, id_session: str, corps: dict) -> None:
        """Change le seul moteur d'une conversation — outil et modèle — en
        gardant sa version et sa configuration (cadrage des versions d'agent,
        2026-12-09). Mêmes refus et même reprise qu'un changement de version ;
        en plus, un MCP réservé sans shell coché sur la version refuse un
        moteur qui donnerait un terminal."""
        corps = corps or {}
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        if session.equipe:
            self._json(400, {"erreur": "Une équipe rappelée garde sa composition : son modèle ne se change pas ici."})
            return
        outil = self._outil_valide(corps.get("outil"))
        if not outil:
            self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {corps.get('outil')} »."})
            return
        try:
            modele = module_favoris.valider_modele(corps.get("modele", ""))
        except module_favoris.FavoriInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        reprise = corps.get("reprise", "vierge")
        if reprise not in ("vierge", "continuer"):
            self._json(400, {"erreur": "« reprise » vaut « vierge » ou « continuer »."})
            return
        version = (self.deps.registre_versions.obtenir(session.version_id)
                   if session.version_id else None)
        if version is not None:
            reserves = module_versions.reserves_coches(dict(version, outil=outil))
            if reserves:
                pourquoi = ("un pont ACP porte le terminal de son harnais"
                            if outil.startswith(module_versions.PREFIXE_ACP)
                            else "« outils du harnais » donne un terminal")
                self._json(400, {"erreur": (
                    f"« {reserves[0]} » est réservé à une session sans shell, et la version "
                    f"« {version['nom']} » le coche ; ce modèle en ouvrirait un ({pourquoi}). "
                    "Choisissez un modèle sans terminal, ou une autre version.")})
                return
        fournisseur, modele_session, modele_outil = module_versions.vers_session({"outil": outil, "modele": modele})
        try:
            self.deps.magasin.changer_modele(session, fournisseur, modele_session, modele_outil, reprise=reprise)
        except FilOccupe as exc:
            self._json(409, {"erreur": str(exc)})
            return
        self._apres_changement_de_moteur(id_session, session, fournisseur, reprise, "changement de modèle")

    def _apres_changement_de_moteur(self, id_session: str, session, fournisseur: str,
                                    reprise: str, geste: str) -> None:
        if reprise == "vierge" and session.tours:
            # Même un pont dont le réglage ne change pas repart à neuf. Sans
            # fil, rien n'a existé : pas d'avis « session neuve » (FAIBLE 6).
            self.deps.reserve.oublier(id_session, raison=f"un contexte vierge a été demandé au {geste}")
        elif reprise == "continuer" and fournisseur == "acp":
            # Le pont repart toujours, pour recevoir la transcription : un pont
            # encore vivant n'aurait pas vu les tours d'une autre version
            # (relecture PR #101, FAIBLE 1). L'avis de reprise tient lieu
            # d'avis de session neuve.
            self.deps.reserve.oublier(id_session)
        elif fournisseur != "acp":
            # Vers un moteur direct, l'ancien pont ne servira plus : il ne
            # reste pas en réserve jusqu'à son expiration (relecture M1, n° 7).
            self.deps.reserve.oublier(id_session)
        self._json(200, self._session_json(session))

    def _renommer(self, id_session: str, corps: dict) -> None:
        """Renomme une conversation (US-40, phase 18) — dans l'état de
        l'interface seulement, jamais dans le coffre (critère 16)."""
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        if not isinstance(corps.get("nom"), str):
            self._json(400, {"erreur": "le nom manque : envoyez {\"nom\": \"…\"}"})
            return
        try:
            nom = self.deps.magasin.renommer(session, corps["nom"])
        except ValueError as exc:
            self._json(400, {"erreur": str(exc)})
            return
        self._json(200, {"nom": nom})

    def _supprimer(self, id_session: str) -> None:
        """Supprime une conversation du dossier de données (US-41, phase 18).
        409 tant qu'un tour tourne, avec la raison, comme « repartir à zéro »."""
        try:
            trouvee = self.deps.magasin.supprimer(id_session)
        except FilOccupe as exc:
            self._json(409, {"erreur": str(exc)})
            return
        if not trouvee:
            self._json(404, {"erreur": "session introuvable"})
            return
        self.deps.reserve.oublier(id_session)  # phase 23 : son pont ne lui survit pas
        module_boucle.bilans(self.deps.config.dossier_donnees).purger(id_session)  # M1b-4
        module_boucle.REGISTRE.oublier(id_session)
        try:  # M2 : un « lu » orphelin ne gêne personne, une suppression faite ne répond pas 500
            etats.lus(self.deps.config.dossier_donnees).oublier(id_session)
        except OSError:
            pass
        self._json(200, {"supprimee": id_session})

    def _reinitialiser(self, id_session: str, corps: dict | None = None) -> None:
        """Vide le fil **sans** fermer la session (US-27, phase 12, critère 11).

        Ce que ça ne touche pas compte autant que ce que ça touche : la session,
        son agent, son chantier et ses droits restent — même entrée du magasin,
        même identifiant — et le tour suivant part de là comme avant. Seul `tours`
        repart à vide, et avec lui ce que la jauge comptait.

        Le refus (409) quand un tour tourne n'est pas une timidité : vider le fil
        sous une réponse en train de s'écrire la perdrait sans un mot (cf.
        `session.FilOccupe`). L'écran lit la raison dans `erreur` et l'affiche.
        """
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        # M1b-4 : la remise à zéro clôt la boucle ouverte. Avec `{accord,
        # empreinte}`, le bilan en attente s'écrit au carnet (accord vrai,
        # preview vu) ou se purge (accord faux) **avant** la remise à zéro ;
        # sans `accord`, il reste en attente. Rien de tout cela sous un tour vivant.
        corps = corps or {}
        if self.deps.magasin.tours_en_vol(session.id):
            try:
                self.deps.magasin.reinitialiser(session)  # lève FilOccupe : le refus garde sa raison
            except FilOccupe as exc:
                self._json(409, {"erreur": str(exc)})
                return
        self._clore_pour_reinitialiser(session)
        bilan_issue = None
        if "accord" in corps:
            bilan = module_boucle.bilans(self.deps.config.dossier_donnees).obtenir(session.id)
            if bilan is not None:
                code, rendu = self._appliquer_bilan(session, bilan, "ecrire" if corps.get("accord") is True else "refuser",
                                                    corps.get("empreinte"), corps.get("empreinte_texte"))
                if code != 200:
                    self._json(code, rendu)
                    return
                bilan_issue = rendu["bilan"]
        try:
            retires = self.deps.magasin.reinitialiser(session)
        except FilOccupe as exc:
            self._json(409, {"erreur": str(exc)})
            return
        # Phase 23 : repartir à zéro vide aussi la session de l'agent —
        # sinon il garderait en tête ce que l'écran vient d'effacer.
        self.deps.reserve.oublier(id_session, raison="la conversation a été remise à zéro")
        self._json(200, {"tours_retires": retires, "bilan": bilan_issue})
