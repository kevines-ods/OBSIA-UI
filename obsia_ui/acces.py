"""Les accès aux dossiers du coffre, par groupe d'agents.

`acces.json`, au dossier de données de l'interface, jamais dans le coffre : un agent qui
écrit dans le coffre ne change pas ses propres droits. Une règle porte sur un dossier et
vaut pour ce qu'il contient ; la plus proche l'emporte, mais rien ne se rouvre sous un
dossier caché.

    {"regles": {"PERSONNELS/Homelab": {"defaut": "cache", "obsia-admin": "ecrit", "inode": 123}}}

Un groupe est un utilisateur Linux (`isolation.UTILISATEURS`) ; `defaut` vaut pour tous
les autres, donc aussi pour un groupe à venir. `inode` identifie le dossier : un autre mis
à sa place ne passe pas pour lui. Ce module range et relit ; le lanceur, en
root, juge chaque règle à chaque départ et refuse l'agent si l'une ne tient pas.

Un modèle direct tourne sous le compte de l'interface : aucun utilisateur Linux ne le
borne. `Murs` lui applique les mêmes règles, à ce que l'interface lit, écrit ou lance.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from typing import Callable

FICHIER = "acces.json"
NIVEAUX = ("ecrit", "lit", "cache")
#: À la racine du coffre : l'historique et les anciennes copies rendraient une note réservée.
INVISIBLES = (".git", ".stversions")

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


def _sous(chemin: str, parent: str) -> bool:
    return chemin == parent or chemin.startswith(parent.rstrip(os.sep) + os.sep)


class Murs:
    """Les règles vues par un modèle direct. `niveaux` : chemin absolu → son niveau ;
    `reserves` : les chemins cachés à au moins un groupe."""

    def __init__(self, coffre: str, niveaux: dict[str, str], reserves: frozenset[str]) -> None:
        self.coffre, self.niveaux, self._reserves = coffre, niveaux, reserves
        self.caches = [c for c, n in niveaux.items() if n == "cache"]
        if self.caches:
            self.caches += [os.path.join(coffre, nom) for nom in INVISIBLES]

    def refus(self, chemin: str, ecriture: bool = False) -> str:
        """Pourquoi ce chemin est fermé, ou vide."""
        reel = os.path.realpath(chemin)
        if any(_sous(reel, c) for c in self.caches):
            return "ce chemin est réservé à d'autres agents par les accès aux dossiers."
        if ecriture and self._niveau(reel) != "ecrit":
            return "ce chemin est en lecture seule d'après les accès aux dossiers."
        return ""

    def _niveau(self, chemin: str) -> str:
        """Celui de la règle la plus proche ; sans règle, rien n'est resserré."""
        proche = max((c for c in self.niveaux if _sous(chemin, c)), key=len, default="")
        return self.niveaux.get(proche, "ecrit")

    def reserve(self, chemin: str) -> bool:
        """Caché à quelqu'un : son contenu ne se recopie pas ailleurs dans le coffre."""
        reel = os.path.realpath(chemin)
        return any(_sous(reel, c) for c in self._reserves)

    def resserrer(self, ecritures: list[str]) -> list[str]:
        """Les montages bwrap à poser juste après ceux qui ouvrent `ecritures`, **avant** toute
        lecture seule : remonter un dossier rouvrirait ce qui est déjà fermé dessous."""
        ouverts = [os.path.realpath(e) for e in ecritures]
        # Un dossier monté ne se renomme pas : sans cela, déplacer le parent d'une règle
        # sortirait la note de son mur.
        chemins = {p for c in self.niveaux for p in (c, *_parents(c, self.coffre))}
        argv: list[str] = []
        for chemin in sorted({c for c in chemins if any(_sous(c, e) for e in ouverts)} | set(ouverts), key=len):
            choisi = self._niveau(chemin)
            if choisi == "lit":
                argv += ["--ro-bind", chemin, chemin]
            # Un fichier monté ne se remplace plus : seulement s'il se rouvre sous une lecture.
            elif choisi == "ecrit" and (os.path.isdir(chemin) or self._niveau(os.path.dirname(chemin)) == "lit"):
                argv += ["--bind", chemin, chemin]
        return argv

    def cacher(self, vus: list[str], ouverts: tuple[str, ...] = ()) -> list[str]:
        """Les montages bwrap à poser en dernier, sur ce que le bac montre (`vus`).
        `ouverts` : ce qu'une déclaration nomme ; seul le `.git` du coffre s'ouvre ainsi,
        pour un écrivain qui commite, sauf si une règle le lui cache."""
        argv: list[str] = []
        for chemin in self.caches:
            nomme = (chemin in ouverts and chemin == os.path.join(self.coffre, ".git")
                     and self.niveaux.get(chemin) != "cache")
            visible = any(_sous(chemin, v) or _sous(v, chemin) for v in vus)
            if not visible or nomme or not os.path.exists(chemin):
                continue
            if os.path.isdir(chemin):
                argv += ["--perms", "0000", "--tmpfs", chemin, "--remount-ro", chemin]
            else:
                argv += ["--ro-bind", "/dev/null", chemin]
        return argv


def _parents(chemin: str, coffre: str) -> list[str]:
    """Les dossiers entre le coffre et ce chemin, sans l'un ni l'autre."""
    trouves = []
    while (chemin := os.path.dirname(chemin)) != coffre:
        trouves.append(chemin)
    return trouves


def pour_direct(dossier_donnees: str, coffre: str, utilisateur: str, distant: bool) -> Murs:
    """Les murs d'un modèle direct, dont l'agent serait `utilisateur` s'il était isolé.
    `distant` : ce qu'il lit part chez un fournisseur en ligne, il n'a donc jamais plus que
    le `defaut`. Lève `AccesIllisibles` si une règle ne tient plus : tout se ferme."""
    racine = os.path.realpath(coffre)
    niveaux: dict[str, str] = {}
    reserves = set()
    for chemin, regle in lire(dossier_donnees).items():
        absolu = os.path.join(racine, chemin)
        try:
            tient = (absolu != racine and _sous(absolu, racine) and os.path.realpath(absolu) == absolu
                     and all(n in NIVEAUX for c, n in regle.items() if c != "inode"))
            etat = os.stat(absolu)
            if os.path.isdir(absolu):
                tient = tient and regle.get("inode") == etat.st_ino
            choisi = regle.get(utilisateur, regle["defaut"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            tient = False
        if not tient:
            raise AccesIllisibles(f"La règle d'accès « {chemin} » ne tient plus (dossier renommé, "
                                  "remplacé ou règle mal formée) : la personne doit la corriger.")
        if distant:
            choisi = max(choisi, regle["defaut"], key=NIVEAUX.index)
        niveaux[absolu] = choisi
        if "cache" in regle.values():
            reserves.add(absolu)
    return Murs(racine, niveaux, frozenset(reserves))
