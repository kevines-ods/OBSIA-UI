"""De quoi retrouver une commande longue après un redémarrage de l'interface (US-139).

Un fichier par commande, dans le dossier de données : écrit avant qu'elle parte, effacé
quand son réveil est remis. Il dit où la commande tourne et qui l'attend ; ni résultat, ni
décision, ni constat : le résultat vit dans ses propres fichiers, le reste au fil.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading

from . import isolation

DOSSIER = "commandes-longues"
_TEXTES = ("carte", "session", "tour", "identifiant", "texte", "poste", "pont", "identite", "arret")
#: `muette` : la personne a arrêté la conversation depuis, elle ne se réveille pas.
#: `limite` : l'échéance, à l'horloge monotone de ce démarrage du poste ; 0 si elle manque.
#: `ci` : une surveillance de CI, sans commande ; sa carte dit quoi suivre et jusqu'à quand.
CHAMPS = (*_TEXTES, "isolee", "muette", "ci", "limite")
_NOM = re.compile(r"[0-9a-f]{32}\.json")
_VERROU = threading.Lock()


def _chemin(dossier_donnees: str, carte: str) -> str:
    return os.path.join(dossier_donnees, DOSSIER, f"{carte}.json")


def demarrage_du_poste() -> str:
    """Change à chaque démarrage de la machine ; vide si elle ne le dit pas."""
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def prendre(dossier_donnees: str):
    """Le droit de suivre les commandes de ces données, à rendre par `close()` ; `None` si une
    autre interface le tient. Il tombe avec le processus, même tué net."""
    dossier = os.path.join(dossier_donnees, DOSSIER)
    os.makedirs(dossier, mode=0o700, exist_ok=True)
    verrou = open(os.path.join(dossier, "verrou"), "w", encoding="utf-8")
    try:
        import fcntl
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass  # Windows : aucune commande longue n'y part
    except BlockingIOError:
        verrou.close()
        return None
    except OSError as exc:  # un disque sans verrou : ne rien suivre perdrait tous les réveils
        print(f"commandes longues : pas de verrou sur ce disque ({type(exc).__name__}), elles se suivent quand même",
              file=sys.stderr)
    return verrou


def _ecrire(dossier_donnees: str, etat: dict) -> None:
    dossier = os.path.join(dossier_donnees, DOSSIER)
    os.makedirs(dossier, mode=0o700, exist_ok=True)
    descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".etat-")  # 0600
    try:
        with os.fdopen(descripteur, "w", encoding="utf-8") as f:
            json.dump(etat, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaire, _chemin(dossier_donnees, etat["carte"]))
    except BaseException:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise


def garder(dossier_donnees: str, **etat) -> None:
    with _VERROU:
        _ecrire(dossier_donnees, {**dict.fromkeys(_TEXTES, ""), "isolee": False, "muette": False, "ci": False, "limite": 0.0,
                                  "poste": demarrage_du_poste(), **etat})


def _lire(chemin: str, instance: str) -> dict:
    with open(chemin, encoding="utf-8") as f:
        etat = json.load(f)
    if isinstance(etat, dict):
        etat.setdefault("limite", 0.0)  # écrit avant RG4 : sa commande tourne peut-être encore
        etat.setdefault("ci", False)  # … ou avant RG6
    if not isinstance(etat, dict) or set(etat) != set(CHAMPS) or any(not isinstance(etat[c], str) for c in _TEXTES) \
            or any(not isinstance(etat[c], bool) for c in ("isolee", "muette", "ci")) \
            or type(etat["limite"]) not in (int, float) or not 0 <= etat["limite"] < 1e12:
        raise ValueError("champs inattendus")
    # Le nom de l'unité à arrêter et des fichiers à lire en sort.
    if not re.fullmatch(rf"{instance}[0-9a-f]{{16}}", etat["identifiant"]) \
            or os.path.basename(chemin) != f"{etat['carte']}.json" or not re.fullmatch(r"[0-9a-f]{32}", etat["session"]):
        raise ValueError("identifiant invalide")
    return etat


def lire_tout(dossier_donnees: str) -> list[dict]:
    """Les états lisibles. Un autre se dit et s'efface : il ne retrouvera jamais rien."""
    dossier, instance, etats = os.path.join(dossier_donnees, DOSSIER), isolation._instance(dossier_donnees), []
    with _VERROU:
        for nom in sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []:
            chemin = os.path.join(dossier, nom)
            if nom.startswith(".etat-"):
                os.unlink(chemin)  # une écriture coupée net
            elif _NOM.fullmatch(nom):
                try:
                    etats.append(_lire(chemin, instance))
                except (OSError, ValueError) as exc:
                    print(f"commandes longues : état illisible, écarté ({nom} : {type(exc).__name__})", file=sys.stderr)
                    if os.path.isfile(chemin):
                        os.unlink(chemin)
    return etats


def marquer(dossier_donnees: str, carte: str, **champs) -> None:
    """Complète un état encore gardé ; rien s'il est déjà parti."""
    with _VERROU:
        try:
            etat = _lire(_chemin(dossier_donnees, carte), isolation._instance(dossier_donnees))
        except (OSError, ValueError):
            return
        _ecrire(dossier_donnees, {**etat, **champs})


def taire(dossier_donnees: str, session: str) -> None:
    """La personne arrête la conversation : ses commandes en route ne la réveilleront pas."""
    for etat in lire_tout(dossier_donnees):
        if etat["session"] == session:
            marquer(dossier_donnees, etat["carte"], muette=True)


def oublier(dossier_donnees: str, carte: str) -> None:
    with _VERROU:
        if os.path.exists(_chemin(dossier_donnees, carte)):
            os.unlink(_chemin(dossier_donnees, carte))
