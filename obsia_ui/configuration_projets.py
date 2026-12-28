"""La configuration de chaque projet (O1 ; US-111, US-112).

Un objet par projet, clé = nom du dossier du projet sous `PROJETS/`. Deux
champs, tous deux agent → identifiant de version : `equipe` (les conversations)
et `versions_sous_agents` (O3 : la version proposée quand un agent délègue sans
en nommer une). Et `seuil_reinitialisation`
(O3b) : une part de la fenêtre du modèle, de 1 à 100, ou absent. Les champs des
tranches suivantes s'y ajouteront, et ceux qu'on
ne connaît pas se gardent.
Rangé dans `configuration-projets.json`, au dossier de données de l'interface —
jamais dans le coffre.

Ce module range et relit. Si une version réglée est encore utilisable, c'est le
gestionnaire qui le juge à chaque usage : une version supprimée ne vide pas
l'équipe en silence.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

FICHIER = "configuration-projets.json"
#: Le champ qui range les versions de chaque catalogue (cf. `versions.CATALOGUES`).
CHAMPS = {"agent": "equipe", "sous-agent": "versions_sous_agents"}
CHAMP_SEUIL = "seuil_reinitialisation"

_VERROU = threading.Lock()


def seuil_valide(valeur: object) -> bool:
    return isinstance(valeur, int) and not isinstance(valeur, bool) and 1 <= valeur <= 100


class ConfigurationIllisible(Exception):
    """Le fichier existe mais ne se lit pas : rien ne s'écrit par-dessus."""


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)

    def _lire(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise ConfigurationIllisible(
                f"La configuration des projets est illisible : {FICHIER} ne se lit pas "
                f"({type(exc).__name__}). Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.") from exc
        projets = donnees.get("projets") if isinstance(donnees, dict) else None
        if not isinstance(projets, dict):
            raise ConfigurationIllisible(
                f"La configuration des projets est illisible : {FICHIER} n'a pas la forme attendue. "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.")
        return projets

    def _ecrire(self, projets: dict) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".configuration-projets-")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"projets": projets}, f, ensure_ascii=False, indent=2)
                # Sur le disque avant le remplacement : une coupure ne laisse
                # pas un fichier vide.
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporaire, self.chemin)
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise

    @staticmethod
    def _versions(projets: dict, projet: str, champ: str) -> dict[str, str]:
        objet = projets.get(projet)
        reglees = objet.get(champ) if isinstance(objet, dict) else None
        if not isinstance(reglees, dict):
            return {}
        return {a: v for a, v in reglees.items() if a and isinstance(v, str) and v}

    def equipe(self, projet: str) -> dict[str, str]:
        """L'équipe du projet, agent → version ; une entrée incohérente écrite
        à la main est ignorée."""
        return self.versions(projet, "agent")

    def versions(self, projet: str, catalogue: str) -> dict[str, str]:
        """Les versions réglées pour ce catalogue, agent → version."""
        with _VERROU:
            return self._versions(self._lire(), projet, CHAMPS[catalogue])

    def regler(self, projet: str, agent: str, version: str, catalogue: str = "agent") -> None:
        """Règle la version d'**un** agent (vide : le retire). Un agent à la
        fois, relu sous verrou : deux appareils qui règlent deux agents ne
        s'effacent pas."""
        champ = CHAMPS[catalogue]
        with _VERROU:
            projets = self._lire()
            reglees = self._versions(projets, projet, champ)
            if version:
                reglees[agent] = version
            else:
                reglees.pop(agent, None)
            objet = projets.get(projet)
            projets[projet] = {**(objet if isinstance(objet, dict) else {}), champ: reglees}
            self._ecrire(projets)

    def seuil(self, projet: str) -> int | None:
        """Le seuil de réinitialisation du projet, en pour cent ; `None` sans
        réglage, ou si la valeur écrite à la main n'en est pas un."""
        with _VERROU:
            objet = self._lire().get(projet)
        valeur = objet.get(CHAMP_SEUIL) if isinstance(objet, dict) else None
        return valeur if seuil_valide(valeur) else None

    def regler_seuil(self, projet: str, valeur: int | None) -> None:
        with _VERROU:
            projets = self._lire()
            objet = projets.get(projet)
            objet = dict(objet) if isinstance(objet, dict) else {}
            objet.pop(CHAMP_SEUIL, None)
            if valeur is not None:
                objet[CHAMP_SEUIL] = valeur
            projets[projet] = objet
            self._ecrire(projets)
