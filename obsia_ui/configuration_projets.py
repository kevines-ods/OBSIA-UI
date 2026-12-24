"""La configuration de chaque projet (O1 ; US-111, US-112).

Un objet par projet, clé = nom du dossier du projet sous `PROJETS/`. Un seul
champ aujourd'hui, `equipe` (agent → identifiant de version) ; les champs des
tranches suivantes s'y ajouteront, et ceux qu'on ne connaît pas se gardent.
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

_VERROU = threading.Lock()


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
    def _equipe(projets: dict, projet: str) -> dict[str, str]:
        objet = projets.get(projet)
        equipe = objet.get("equipe") if isinstance(objet, dict) else None
        if not isinstance(equipe, dict):
            return {}
        return {a: v for a, v in equipe.items() if a and isinstance(v, str) and v}

    def equipe(self, projet: str) -> dict[str, str]:
        """L'équipe du projet, agent → version ; une entrée incohérente écrite
        à la main est ignorée."""
        with _VERROU:
            return self._equipe(self._lire(), projet)

    def regler(self, projet: str, agent: str, version: str) -> None:
        """Règle la version d'**un** agent (vide : le retire). Un agent à la
        fois, relu sous verrou : deux appareils qui règlent deux agents ne
        s'effacent pas."""
        with _VERROU:
            projets = self._lire()
            equipe = self._equipe(projets, projet)
            if version:
                equipe[agent] = version
            else:
                equipe.pop(agent, None)
            objet = projets.get(projet)
            projets[projet] = {**(objet if isinstance(objet, dict) else {}), "equipe": equipe}
            self._ecrire(projets)
