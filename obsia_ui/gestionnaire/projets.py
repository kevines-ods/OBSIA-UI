"""La configuration d'un projet : lecture, réglage de l'équipe, et la version
sur laquelle un carnet du projet s'ouvre (O1 ; US-111, US-112).

Méthodes du gestionnaire : une classe par domaine, assemblée dans
`Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from .. import chantiers, configuration_projets, vault, versions as module_versions


class ProjetsMixin:
    """La configuration d'un projet"""

    def _get_configuration_projet(self, chemin: str, morceaux: list[str]) -> None:
        self._rendre_configuration(parse_qs(urlparse(self.path).query).get("projet", [""])[0])

    def _post_configuration_projet(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """Règle la version d'un agent de l'équipe : {projet, agent, version},
        version vide pour le retirer."""
        corps = corps or {}
        projet, agent, choisie = corps.get("projet"), corps.get("agent"), corps.get("version")
        if not self._projet_connu(projet):
            return
        if not isinstance(agent, str) or not agent or not isinstance(choisie, str):
            self._json(400, {"erreur": "Attendu : un projet, un agent et une version (vide pour retirer)."})
            return
        try:
            if choisie:
                _, refus = self._version_de_l_equipe(agent, choisie, self._agents_declares())
                if refus:
                    self._json(400, {"erreur": refus})
                    return
            configuration_projets.Registre(self.deps.config.dossier_donnees).regler(projet, agent, choisie)
        except (configuration_projets.ConfigurationIllisible, module_versions.VersionsIllisibles,
                vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        except OSError:
            self._json(503, {"erreur": "La configuration du projet ne s'écrit pas."})
            return
        self._rendre_configuration(projet)

    def _projet_connu(self, projet: object) -> bool:
        """Vrai si `projet` est un projet du coffre ; sinon le 404 est rendu."""
        if isinstance(projet, str) and projet in chantiers.projets(self.deps.config.chemin_coffre):
            return True
        self._json(404, {"erreur": f"Projet inconnu : {projet!r}. Il a peut-être été renommé ou déplacé."})
        return False

    def _agents_declares(self) -> list[str]:
        return [a.nom for a in vault.lister_agents(self.deps.config.chemin_coffre)]

    def _rendre_configuration(self, projet: str) -> None:
        """L'équipe du projet, agent par agent : la version réglée, son état
        (`reglee`, `hors_equipe`, `indisponible` et sa raison) et celle sur
        laquelle un carnet s'ouvrira (`effective`). Un agent réglé que le coffre
        ne déclare plus reste listé, pour qu'on puisse le retirer."""
        if not self._projet_connu(projet):
            return
        try:
            equipe = configuration_projets.Registre(self.deps.config.dossier_donnees).equipe(projet)
            declares = self._agents_declares()
            membres = []
            for agent in declares + sorted(set(equipe) - set(declares)):
                reglee = equipe.get(agent, "")
                version, refus = self._version_de_l_equipe(agent, reglee, declares) if reglee else (None, "")
                if version is None and agent in declares:
                    version = self._version_pour_agent(agent)
                membres.append({
                    "agent": agent, "version": reglee,
                    "etat": "indisponible" if refus else "reglee" if reglee else "hors_equipe",
                    "raison": refus,
                    "effective": {"id": version["id"], "nom": version["nom"]} if version else None,
                })
        except (configuration_projets.ConfigurationIllisible, module_versions.VersionsIllisibles,
                vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        self._json(200, {"projet": projet, "equipe": membres})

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
