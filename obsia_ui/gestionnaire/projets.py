"""La configuration d'un projet : lecture, réglage de l'équipe et des versions
de sous-agent (O3), et la version sur laquelle un carnet du projet s'ouvre
(O1 ; US-111, US-112).

Méthodes du gestionnaire : une classe par domaine, assemblée dans
`Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import traceback
from urllib.parse import parse_qs, urlparse

from .. import chantiers, configuration_projets, orchestrateur, orchestration, reinitialisation, sous_agents, vault, versions as module_versions
from . import commun


def _membres(reglees: dict[str, str], declares: list[str], juger) -> list[dict]:
    """Une ligne par agent déclaré, puis par agent réglé que le coffre ne
    déclare plus. `juger(agent, reglee)` rend la version qui servira, et ce qui
    empêche la version réglée de servir."""
    membres = []
    for agent in declares + sorted(set(reglees) - set(declares)):
        reglee = reglees.get(agent, "")
        version, refus = juger(agent, reglee)
        membres.append({
            "agent": agent, "version": reglee,
            "etat": "indisponible" if refus else "reglee" if reglee else "hors_equipe",
            "raison": refus,
            "effective": {"id": version["id"], "nom": version["nom"]} if version else None,
        })
    return membres


def _version_de_sous_agent(agent: str, reglee: str, declares: list[str],
                           catalogue: list[dict]) -> tuple[dict | None, str]:
    """La version sur laquelle `agent` se propose en sous-agent, et ce qui
    empêche `reglee` de servir."""
    if agent not in declares:
        return None, f"L'agent « {agent} » n'est plus déclaré par le coffre."
    return sous_agents.version_proposee(agent, reglee, catalogue)


class ProjetsMixin:
    """La configuration d'un projet"""

    def _get_configuration_projet(self, chemin: str, morceaux: list[str]) -> None:
        self._rendre_configuration(parse_qs(urlparse(self.path).query).get("projet", [""])[0])

    def _post_configuration_projet(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """Règle la version d'un agent : {projet, agent, version, catalogue},
        version vide pour le retirer. `catalogue` : « agent » (l'équipe, par
        défaut) ou « sous-agent ». Ou un ou plusieurs réglages simples
        (`configuration_projets.REGLAGES` : le seuil, l'orchestrateur), nuls
        pour les retirer : tous valables, ou aucun n'est écrit."""
        corps = corps or {}
        projet, agent, choisie = corps.get("projet"), corps.get("agent"), corps.get("version")
        if not self._projet_connu(projet):
            return
        champs = {c: corps[c] for c in configuration_projets.REGLAGES if c in corps}
        if champs:
            self._regler_champs(projet, champs)
            return
        if not isinstance(agent, str) or not agent or not isinstance(choisie, str):
            self._json(400, {"erreur": "Attendu : un projet, un agent et une version (vide pour retirer)."})
            return
        catalogue = corps.get("catalogue", "agent")
        if not isinstance(catalogue, str) or catalogue not in configuration_projets.CHAMPS:
            self._json(400, {"erreur": "Catalogue inconnu : « agent » ou « sous-agent »."})
            return
        try:
            if choisie:
                declares = self._agents_declares()
                if catalogue == "agent":
                    _, refus = self._version_de_l_equipe(agent, choisie, declares)
                else:
                    _, refus = _version_de_sous_agent(agent, choisie, declares, self._catalogue_sous_agents())
                if refus:
                    self._json(400, {"erreur": refus})
                    return
            configuration_projets.Registre(self.deps.config.dossier_donnees).regler(projet, agent, choisie, catalogue)
        except (configuration_projets.ConfigurationIllisible, module_versions.VersionsIllisibles,
                vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        except OSError:
            self._json(503, {"erreur": "La configuration du projet ne s'écrit pas."})
            return
        self._rendre_configuration(projet)

    def _get_orchestration(self, chemin: str, morceaux: list[str]) -> None:
        self._json(200, orchestration.Interrupteur(self.deps.config.dossier_donnees).etat())

    def _post_orchestration(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """Allume ou éteint l'orchestration de tous les projets : {active}."""
        active = (corps or {}).get("active")
        if not isinstance(active, bool):
            self._json(400, {"erreur": "Attendu : « active », vrai ou faux."})
            return
        interrupteur = orchestration.Interrupteur(self.deps.config.dossier_donnees)
        try:
            interrupteur.regler(active)
        except OSError:
            self._json(503, {"erreur": "Le réglage de l'orchestration ne s'écrit pas."})
            return
        self._json(200, interrupteur.etat())

    def _fournisseurs_de_l_orchestrateur(self) -> list[dict]:
        """Les fournisseurs directs seulement : un agent en ligne de commande
        (ACP) a ses propres outils, et ne sait pas rendre une forme imposée."""
        return [{**o, "en_ligne": not commun.modele_local(self.deps.config, o["id"])}
                for o in commun._outils_connus(self.deps) if not o["id"].startswith(module_versions.PREFIXE_ACP)]

    def _get_orchestrateur(self, chemin: str, morceaux: list[str]) -> None:
        self._json(200, self._vue_orchestrateur())

    def _vue_orchestrateur(self) -> dict:
        """La page du module : modèle, projets suivis, file, messages à valider, journal."""
        guetteur = self.deps.orchestrateur
        moteur = guetteur.interrupteur.moteur()
        outils = self._fournisseurs_de_l_orchestrateur()
        connu = next((o for o in outils if o["id"] == moteur["outil"]), None)
        try:
            suivis, illisible = guetteur.projets.suivis(), ""
        except configuration_projets.ConfigurationIllisible as exc:
            suivis, illisible = {}, str(exc)
        try:
            file, file_erreur = guetteur.file_d_attente(suivis), ""
        except Exception:
            # La file lit le coffre et les conversations : sa panne ne doit pas
            # fermer l'accès au modèle ni au journal.
            traceback.print_exc()
            file, file_erreur = [], "La file d'attente ne se lit pas."
        return {
            **guetteur.interrupteur.etat(),
            "moteur": {**moteur, "raison": "Ce fournisseur n'est plus enregistré : choisissez-en un autre."
                       if moteur["outil"] and connu is None else ""},
            "accords": guetteur.interrupteur.accords(),
            "outils": outils, "en_cours": guetteur.en_cours,
            "projets": [{"projet": p, **{c: r[c] for c in ("niveau", "priorite", "carnets_actifs_max")}}
                        for p, r in sorted(suivis.items(), key=lambda pr: (-pr[1]["priorite"], pr[0].casefold()))],
            "projets_erreur": illisible,
            "file": file, "file_erreur": file_erreur, "file_max": orchestrateur.FILE_MAX,
            "messages": guetteur.messages.lire(),
            "journal": guetteur.journal.lire()[:-51:-1],
        }

    def _post_orchestrateur(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """Choisit le modèle de l'orchestrateur : {outil, modele} ; un outil vide
        n'en laisse aucun, et plus aucun cycle ne part. Ou règle ses accords
        permanents : {accords}."""
        if "accords" in (corps or {}):
            accords = orchestration.accords_valides(corps["accords"])
            if accords is None:
                self._json(400, {"erreur": f"{orchestration.ACCORDS_MAX} accords au plus, un par ligne, "
                                           f"de {orchestration.ACCORD_MAX} caractères au plus."})
                return
            try:
                self.deps.orchestrateur.interrupteur.regler_accords(accords)
            except OSError:
                self._json(503, {"erreur": "Les accords ne s'écrivent pas."})
                return
            self._get_orchestrateur(chemin, morceaux)
            return
        outil, modele = (corps or {}).get("outil"), (corps or {}).get("modele", "")
        if not isinstance(outil, str) or not isinstance(modele, str):
            self._json(400, {"erreur": "Attendu : un fournisseur et un modèle."})
            return
        modele = modele.strip() if outil else ""
        if outil and outil not in [o["id"] for o in self._fournisseurs_de_l_orchestrateur()]:
            self._json(400, {"erreur": "Ce fournisseur ne peut pas faire tourner l'orchestrateur : il en faut un du panneau Fournisseurs."})
            return
        if outil and not 0 < len(modele) <= orchestration.MODELE_MAX:
            self._json(400, {"erreur": "Choisissez un modèle."})
            return
        try:
            self.deps.orchestrateur.interrupteur.regler_moteur(outil, modele)
        except OSError:
            self._json(503, {"erreur": "Le modèle de l'orchestrateur ne s'écrit pas."})
            return
        self._get_orchestrateur(chemin, morceaux)

    def _regler_champs(self, projet: str, champs: dict) -> None:
        for champ, valeur in champs.items():
            raison = configuration_projets.refus(champ, valeur)
            if raison:
                self._json(400, {"erreur": raison})
                return
        try:
            configuration_projets.Registre(self.deps.config.dossier_donnees).regler_champs(projet, champs)
        except configuration_projets.ConfigurationIllisible as exc:
            self._json(500, {"erreur": str(exc)})
            return
        except OSError:
            self._json(503, {"erreur": "La configuration du projet ne s'écrit pas."})
            return
        self._rendre_configuration(projet)

    def _seuil_du_projet(self, session) -> int | None:
        """Le seuil qui vaut pour cette conversation. Sans carnet, orchestration
        éteinte (O4a), ou si la configuration ne se lit pas : aucun — rien ne se
        réinitialise au hasard."""
        if not session.chantier or not orchestration.Interrupteur(self.deps.config.dossier_donnees).active():
            return None
        try:
            return configuration_projets.Registre(self.deps.config.dossier_donnees).seuil(commun.projet_de(session))
        except configuration_projets.ConfigurationIllisible:
            return None

    def _noter_seuil(self, session, tour) -> None:
        """À chaque compte rapporté pendant un tour : retient l'instant où le
        seuil est franchi, l'oublie s'il ne l'est plus."""
        if tour.agent in ("", session.agent):
            self.deps.magasin.noter_seuil(
                session, reinitialisation.depasse(tour.tokens, tour.fenetre, self._seuil_du_projet(session)))

    def _reinitialiser_au_carnet(self, session, tour) -> None:
        """O3b : la dernière chose d'un tour réussi, tant qu'il est encore en
        vol — aucun autre message ne peut partir entre la coupure et la
        fermeture de l'ancienne session. Ne lève jamais."""
        try:
            if tour.agent not in ("", session.agent) or not session.seuil_franchi:
                return
            if not reinitialisation.depasse(tour.tokens, tour.fenetre, self._seuil_du_projet(session)):
                return
            coffre = self.deps.config.chemin_coffre
            sha = reinitialisation.commit_d_etape(coffre, session.chantier, session.seuil_franchi)
            if not sha:
                return
            bloc, en_cours = chantiers.carnet_de_relais(coffre, session.chantier)
            if en_cours and self.deps.magasin.repartir_au_carnet(
                    session, tour, reinitialisation.reprise(bloc), reinitialisation.AVIS,
                    f"Contexte réinitialisé après le commit {sha[:8]} du carnet."):
                self.deps.reserve.oublier(session.id, raison=reinitialisation.RAISON)
        except Exception:  # noqa: BLE001 — une réinitialisation manquée ne tue jamais un tour
            traceback.print_exc()

    def _projet_connu(self, projet: object) -> bool:
        """Vrai si `projet` est un projet du coffre ; sinon le 404 est rendu."""
        if isinstance(projet, str) and projet in chantiers.projets(self.deps.config.chemin_coffre):
            return True
        self._json(404, {"erreur": f"Projet inconnu : {projet!r}. Il a peut-être été renommé ou déplacé."})
        return False

    def _agents_declares(self) -> list[str]:
        return [a.nom for a in vault.lister_agents(self.deps.config.chemin_coffre)]

    def _rendre_configuration(self, projet: str) -> None:
        """L'équipe du projet et ses versions de sous-agent, agent par agent :
        la version réglée, son état (`reglee`, `hors_equipe`, `indisponible` et
        sa raison) et celle qui servira vraiment (`effective`). Un agent réglé
        que le coffre ne déclare plus reste listé, pour qu'on puisse le retirer."""
        if not self._projet_connu(projet):
            return
        try:
            registre = configuration_projets.Registre(self.deps.config.dossier_donnees)
            declares = self._agents_declares()
            catalogue = self._catalogue_sous_agents()

            def de_l_equipe(agent: str, reglee: str) -> tuple[dict | None, str]:
                version, refus = self._version_de_l_equipe(agent, reglee, declares) if reglee else (None, "")
                if version is None and agent in declares:
                    version = self._version_pour_agent(agent)
                return version, refus

            def en_sous_agent(agent: str, reglee: str) -> tuple[dict | None, str]:
                return _version_de_sous_agent(agent, reglee, declares, catalogue)

            configuration = {
                "projet": projet,
                "equipe": _membres(registre.equipe(projet), declares, de_l_equipe),
                **registre.reglages(projet),
                "orchestration_active": orchestration.Interrupteur(self.deps.config.dossier_donnees).active(),
                "sous_agents": _membres(registre.versions(projet, "sous-agent"), declares, en_sous_agent),
            }
        except (configuration_projets.ConfigurationIllisible, module_versions.VersionsIllisibles,
                vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        self._json(200, configuration)

    def _catalogue_sous_agents(self) -> list[dict]:
        """Les versions de sous-agent, avec le verdict de `lancable` : le même
        que celui de la carte."""
        catalogue = []
        for v in self.deps.registre_versions.lister():
            if v.get("catalogue") == "sous-agent":
                ok, raison = sous_agents.lancable(v)
                catalogue.append({"id": v["id"], "nom": v["nom"], "agent": v["agent"], "lancable": ok, "raison": raison})
        return catalogue

    def _version_de_l_equipe(self, agent: str, identifiant: str, declares: list[str]) -> tuple[dict | None, str]:
        """La version `identifiant` si l'équipe peut la donner à `agent`, ou
        None et la raison. Jugée au réglage **et** à chaque usage : une version
        change ou disparaît après coup."""
        if agent not in declares:
            return None, f"L'agent « {agent} » n'est plus déclaré par le coffre."
        version = self.deps.registre_versions.obtenir(identifiant)
        if version is None:
            return None, f"La version réglée pour « {agent} » est inconnue : elle a peut-être été supprimée du panneau Agents."
        if version.get("catalogue") == "sous-agent":
            return None, f"La version « {version['nom']} » est une version de sous-agent : elle n'ouvre pas de conversation."
        if version["agent"] != agent:
            return None, f"La version « {version['nom']} » est de l'agent « {version['agent']} », pas de « {agent} »."
        if not self._outil_valide(version["outil"]):
            return None, f"L'outil de la version « {version['nom']} » n'est plus disponible sur cette machine."
        return version, ""

    def _version_du_carnet(self, agent: str, carnet: str) -> tuple[dict | None, dict]:
        """La version sur laquelle `carnet` s'ouvre avec `agent`, et son
        origine : celle de l'équipe du projet, sinon la version de départ de
        l'agent — avec la raison, que la réponse porte. Une configuration
        illisible n'empêche pas d'ouvrir un carnet : elle se dit."""
        projet = chantiers.projet_du_carnet(carnet)
        try:
            reglee = configuration_projets.Registre(self.deps.config.dossier_donnees).equipe(projet).get(agent, "")
            raison = "" if reglee else f"« {agent} » n'est pas dans l'équipe du projet « {projet} »."
        except configuration_projets.ConfigurationIllisible as exc:
            reglee, raison = "", str(exc)
        if reglee:
            # L'appelant a déjà lu la fiche de l'agent : il est déclaré.
            version, raison = self._version_de_l_equipe(agent, reglee, [agent])
            if version is not None:
                return version, {"source": "equipe", "raison": ""}
        version = self._version_pour_agent(agent)
        return version, {"source": "defaut" if version else "aucune", "raison": raison,
                         "version": version["nom"] if version else ""}
