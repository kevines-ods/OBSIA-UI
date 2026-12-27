"""Un secret lu sur une autre machine sans être écrit en toutes lettres (US-133).

`actions_importantes` reconnaît un secret à son chemin. Là-bas, une lecture peut en
atteindre un sans le nommer : un joker (`cat /etc/shad*`), une recherche récursive
(`grep -r mot /etc`), un `cd` avant un nom court (`cd /root/.ssh; cat config`). Ce
module rend ces chemins tels que l'autre machine les lira, et dit s'ils peuvent
tomber sur un secret. Il n'ouvre rien : ce que porte l'autre machine est inconnu.
"""
from __future__ import annotations

import fnmatch
import posixpath
import re

from . import permissions

#: Celles qui montrent le contenu des fichiers qu'on leur nomme.
_MONTRENT = {"cat", "head", "tail", "grep", "egrep", "fgrep", "zcat", "cut", "nl", "tac", "jq", "diff", "cmp", "sed",
             "awk", "sort", "uniq"}
_GREP = {"grep", "egrep", "fgrep"}
#: Leur premier argument est un motif ou un programme, pas un fichier.
_MOTIF_D_ABORD = _GREP | {"sed", "awk", "jq"}
_RECURSIF = re.compile(r"-[A-Za-z]*[rR][A-Za-z]*|--(dereference-)?recursive|(-d|--directories=)recurse")
_MOTIF_EN_OPTION = re.compile(r"(?:-[A-Za-z]*?e|--regexp=?)(.*)", re.DOTALL)
#: Le plus long chemin qu'un système ouvre.
CHEMIN = 4096
_JOKER = re.compile(r"[*?\[]")
_FICHIERS = ("/etc/shadow", "/etc/gshadow", "/etc/sudoers", "/etc/environment")
#: Lire `/proc` ou `/sys` d'une autre machine est courant ; `environ` a sa règle.
_RACINES = [chemin.strip("/").split("/") for chemin in (*_FICHIERS, *permissions._RACINES_SECRETES)
            if chemin not in ("/proc", "/sys", "/dev")]
_MAISON = re.compile(r"~|/|/root|/home(/[^/]+)?")
_NOMS = (*permissions._CACHES_SECRETS, *permissions._NOMS_SECRETS, "shadow", "gshadow", "credentials", "id_rsa", "id_dsa",
         "id_ecdsa", "id_ed25519", ".env")


def _atteint(chemin: str, recursif: bool, identifiants) -> bool:
    """Un joker ou une recherche récursive peut-il tomber sur un secret ?"""
    parties = [p for p in chemin.split("/") if p]
    if chemin.startswith("/"):
        for racine in _RACINES:
            if (recursif or len(parties) >= len(racine)) and all(map(fnmatch.fnmatchcase, racine, parties)):
                return True
    if recursif and _MAISON.fullmatch(chemin):
        return True
    # Deux caractères connus avant le joker : `*` ou `a*` couvrirait n'importe quel nom.
    return any(_JOKER.search(p) and (p.startswith(".") or _JOKER.search(p).start() > 1)
               and any(fnmatch.fnmatchcase(nom, p) for nom in (*_NOMS, *identifiants)) for p in parties)


def _fichiers(nom: str, textes) -> tuple[list[str], bool]:
    """Les fichiers nommés, et si la lecture descend dans les dossiers."""
    recursif = nom in _GREP | {"diff"} and (any(_RECURSIF.fullmatch(t) for t in textes) or "recurse" in textes)
    fichiers, motif, k = [], nom in _MOTIF_D_ABORD, 0
    while k < len(textes):
        texte = textes[k]
        k += 1
        option = _MOTIF_EN_OPTION.fullmatch(texte) if nom in _GREP else None
        if option:  # `-e mot`, ou `-emot`
            motif, k = False, k + (not option.group(1))
        elif texte.startswith("-") or texte.isdigit() or texte == "recurse":
            continue
        elif motif:
            motif = False
        else:
            fichiers.append(texte)
    if recursif and nom in _GREP and not fichiers:
        fichiers = ["."]
    return fichiers, recursif


def chemins(lues, identifiants=()):
    """`(chemin écrit, chemin là-bas, atteint un secret sans le nommer)` pour chaque
    fichier que ces commandes montrent. `lues` : `(mots, fichiers lus)`, dans l'ordre."""
    dossier, vus = "~", set()
    for mots, lus in lues:
        nom, textes = mots[0].texte, [m.texte for m in mots[1:]]
        if nom == "cd":
            cible = next((t for t in textes if not t.startswith("-")), "~")
            suivant = posixpath.normpath(posixpath.join(dossier, cible)) if cible[:1] != "~" else cible
            # Aucun système n'ouvre un chemin plus long : ce `cd` échouera.
            dossier = suivant if len(suivant) <= CHEMIN else dossier
            continue
        fichiers, recursif = _fichiers(nom, textes) if nom in _MONTRENT else ([], False)
        for ecrit in [*fichiers, *(m.texte for m in lus)]:
            cle = (dossier, ecrit, recursif)
            if cle in vus or len(ecrit) > CHEMIN:
                continue
            vus.add(cle)
            entier = ecrit if ecrit[:1] == "~" else posixpath.normpath(posixpath.join(dossier, ecrit))
            yield ecrit, entier, _atteint(entier, recursif, identifiants)
