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
_UTILISATEUR = re.compile(r"^~([a-z_][a-z0-9_-]*)")
_FICHIERS = ("/etc/shadow", "/etc/gshadow", "/etc/sudoers", "/etc/environment")
#: Lire `/proc` ou `/sys` d'une autre machine est courant ; `environ` a sa règle.
_RACINES = [chemin.strip("/").split("/") for chemin in (*_FICHIERS, *permissions._RACINES_SECRETES)
            if chemin not in ("/proc", "/sys", "/dev")]
_MAISON = re.compile(r"~|/|/root|/home(/[^/]+)?")
_NOMS = (*permissions._CACHES_SECRETS, *permissions._NOMS_SECRETS, "shadow", "gshadow", "credentials", "id_rsa", "id_dsa",
         "id_ecdsa", "id_ed25519", ".env", "secrets.yml", "credstore")


def _atteint(chemin: str, recursif: bool, identifiants) -> bool:
    """Un joker ou une recherche récursive peut-il tomber sur un secret ?"""
    parties = [p for p in chemin.split("/") if p]
    if chemin.startswith("/"):
        for racine in _RACINES:
            if (recursif or len(parties) >= len(racine)) and all(map(fnmatch.fnmatchcase, racine, parties)):
                return True
    if recursif and _MAISON.fullmatch(chemin):
        return True
    # `server.*` peut être `server.key` ; les journaux tournés (`syslog.*`) n'en sont pas.
    extension = parties[-1].rpartition(".") if parties else ("", "", "")
    if extension[1] and _JOKER.search(extension[2]) and not chemin.startswith("/var/log/") \
            and any(fnmatch.fnmatchcase(suffixe, "." + extension[2]) for suffixe in permissions._SUFFIXES_SECRETS):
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


class Coquille:
    """Un shell dans un autre (`( … )`, `bash -c`) : il part du dossier de son parent, et
    ses `cd` n'en sortent pas."""
    def __init__(self, parent: Coquille | None = None):
        self.parent = parent


def _dossiers(coquille, connus) -> list[str]:
    """`[dossier, dossier d'avant]` de ce shell, hérité du premier parent connu."""
    neufs = []
    while coquille not in connus:
        neufs.append(coquille)
        coquille = coquille.parent if coquille else None
    for neuf in reversed(neufs):
        connus[neuf] = list(connus[coquille])
    return connus[neufs[0] if neufs else coquille]


def _maison(chemin: str) -> str:
    """`~root/x` : le dossier d'un utilisateur, tel qu'il est d'ordinaire."""
    return _UTILISATEUR.sub(lambda m: "/root" if m[1] == "root" else f"/home/{m[1]}", chemin)


def chemins(lues, identifiants=()):
    """`(chemin écrit, chemin là-bas, atteint un secret sans le nommer)` pour chaque
    fichier que ces commandes montrent. `lues` : `(mots, fichiers lus, shell)`, dans l'ordre."""
    connus: dict = {None: ["~", "~"]}
    vus = set()
    for mots, lus, coquille in lues:
        nom, textes = mots[0].texte, [m.texte for m in mots[1:]]
        ici = _dossiers(coquille, connus)
        if nom == "cd":
            cible = _maison(next((t for t in textes if t == "-" or not t.startswith("-")), "~"))
            suivant = ici[1] if cible in ("-", "~-") else posixpath.normpath(posixpath.join(ici[0], cible))
            if cible[:1] == "~" and cible != "~-":
                suivant = cible
            # Aucun système n'ouvre un chemin plus long : ce `cd` échouera.
            if len(suivant) <= CHEMIN:
                ici[:] = suivant, ici[0]
            continue
        if nom == "getent" and {"shadow", "gshadow"} & set(textes[:1]):
            yield " ".join([nom, *textes]), "/etc/shadow", True
        fichiers, recursif = _fichiers(nom, textes) if nom in _MONTRENT else ([], False)
        for ecrit in [*fichiers, *(m.texte for m in lus)]:
            cle = (ici[0], ecrit, recursif)
            if cle in vus or len(ecrit) > CHEMIN:
                continue
            vus.add(cle)
            la_bas = _maison(ecrit)
            entier = la_bas if la_bas[:1] == "~" else posixpath.normpath(posixpath.join(ici[0], la_bas))
            yield ecrit, entier, _atteint(entier, recursif, identifiants)
