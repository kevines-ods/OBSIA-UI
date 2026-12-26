"""Les accès aux dossiers du coffre, par groupe d'agents.

`acces.json`, au dossier de données de l'interface, jamais dans le coffre : un agent qui
écrit dans le coffre ne change pas ses propres droits. Une règle porte sur un dossier et
vaut pour ce qu'il contient ; la plus proche l'emporte.

    {"regles": {"PERSONNELS/Homelab": {"defaut": "cache", "obsia-admin": "ecrit", "inode": 123}}}

Un groupe est un utilisateur Linux (`isolation.UTILISATEURS`) ; `defaut` vaut pour tous
les autres, donc aussi pour un groupe à venir. `inode` identifie le dossier : un autre mis
à sa place ne passe pas pour lui. Ce module range et relit ; le lanceur, en
root, juge chaque règle à chaque départ et refuse l'agent si l'une ne tient pas.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from typing import Callable

FICHIER = "acces.json"
NIVEAUX = ("ecrit", "lit", "cache")

_VERROU = threading.Lock()


class AccesIllisibles(Exception):
    """Le fichier existe mais ne se lit pas : ni départ, ni écriture par-dessus."""


def lire(dossier_donnees: str) -> dict[str, dict[str, str]]:
    """Les règles ; aucune si le fichier n'existe pas."""
    if not dossier_donnees:
        raise AccesIllisibles("Les accès aux dossiers sont introuvables : le dossier de données n'est pas réglé.")
    try:
        with open(os.path.join(dossier_donnees, FICHIER), encoding="utf-8") as f:
            donnees = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise AccesIllisibles(f"Les accès aux dossiers sont illisibles ({FICHIER} : {type(exc).__name__}).") from exc
    regles = donnees.get("regles") if isinstance(donnees, dict) else None
    if not isinstance(regles, dict):
        raise AccesIllisibles(f"Les accès aux dossiers sont illisibles ({FICHIER} n'a pas la forme attendue).")
    return regles


def regler(dossier_donnees: str, coffre: str, chemin: str, niveaux: dict[str, str],
           juger: Callable[[dict], None]) -> None:
    """Pose la règle d'un dossier ; vide, elle la retire. `juger` lève si la liste ne tient
    pas : une règle refusée au départ empêcherait tous les agents isolés de partir."""
    if niveaux and ("defaut" not in niveaux or any(n not in NIVEAUX for n in niveaux.values())):
        raise ValueError(f"Attendu : un défaut, et des niveaux parmi {', '.join(NIVEAUX)}.")
    with _VERROU:
        regles = lire(dossier_donnees)
        if niveaux:
            regles[chemin] = {c: n for c, n in niveaux.items() if c != "inode"}
            if os.path.isdir(os.path.join(coffre, chemin)):
                regles[chemin]["inode"] = os.stat(os.path.join(coffre, chemin)).st_ino
            juger(regles)
        else:
            regles.pop(chemin, None)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier_donnees, prefix=".acces-")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"regles": regles}, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporaire, os.path.join(dossier_donnees, FICHIER))
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise
