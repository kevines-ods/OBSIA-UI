"""Une note écrite par un compte reste modifiable par l'autre (I3a, 2026-12-29).

Un agent isolé et la personne écrivent dans le même coffre sous deux comptes. Les
droits hérités du dossier suffisent pour un fichier créé sur place, pas pour un
fichier écrit à part puis renommé, ni déplacé depuis `/tmp` : il garde ses droits
étroits, et l'autre compte, Obsidian ou Syncthing ne le lisent plus.

`ouvrir` donne à chaque fichier et dossier **du compte qui l'exécute** les droits que
son dossier promet à ce qu'on y crée. Il ajoute, il ne retire jamais. L'interface
l'emploie pour les fichiers de la personne ; le lanceur, sous l'utilisateur de
l'agent, pour les siens. `poser` et `retirer` servent à l'installation.

Chaque entrée s'ouvre depuis son dossier déjà ouvert, sans suivre de lien : un nom
échangé pendant le parcours ne mène pas ailleurs. Installé seul, ce fichier n'importe
rien de l'interface. Bibliothèque standard, Linux.
"""
from __future__ import annotations

import os
import stat
import struct
import sys
from typing import Callable, Iterator

DOSSIERS_OUVERTS = ("PROJETS", "MEMOIRES", "SAVOIRS", "PERSONNELS", "DOCUMENTS", "EN-VRAC", "_MAINTENANCE")
#: Les murs du lanceur : rien n'y est ouvert à un autre compte.
CHEMINS_FERMES = {"PROJETS/tâches-planifiées", "PROJETS/skills-personnels", "_MAINTENANCE/courrier", "MEMOIRES/courrier"}
NOMS_FERMES = {".git", ".githooks", ".obsidian", ".claude", ".opencode", ".vibe", ".aionrs", ".stignore",
               ".stfolder", ".stversions", "agents.md", "claude.md", "opencode.json"}

ACCES, DEFAUT = "system.posix_acl_access", "system.posix_acl_default"
#: Les genres d'entrée d'`acl(5)` ; seuls 2 et 8 portent un identifiant.
MOI, UTILISATEUR, GROUPE_DU_FICHIER, GROUPE, MASQUE, AUTRES = 1, 2, 4, 8, 16, 32
SANS_NOM = 0xFFFFFFFF
Acl = dict[tuple[int, int], int]


def lire(fd: int, attribut: str) -> Acl:
    """Les entrées, `{(genre, identifiant): droits}` ; vide s'il n'y en a pas."""
    try:
        brut = os.getxattr(fd, attribut)
    except OSError:
        return {}
    return {(genre, qui): droits for genre, droits, qui in struct.iter_unpack("<HHI", brut[4:])}


def ecrire(fd: int, attribut: str, acl: Acl) -> None:
    os.setxattr(fd, attribut, struct.pack("<I", 2) + b"".join(
        struct.pack("<HHI", genre, droits, qui) for (genre, qui), droits in sorted(acl.items())))


def _du_mode(mode: int) -> Acl:
    return {(MOI, SANS_NOM): mode >> 6 & 7, (GROUPE_DU_FICHIER, SANS_NOM): mode >> 3 & 7, (AUTRES, SANS_NOM): mode & 7}


def _joindre(actuelle: Acl, promise: Acl) -> Acl:
    """L'union des deux. Une ACL étendue exige un masque."""
    jointe = dict(actuelle)
    for cle, droits in promise.items():
        jointe[cle] = jointe.get(cle, 0) | droits
    if any(genre in (UTILISATEUR, GROUPE) for genre, _ in jointe):
        jointe.setdefault((MASQUE, SANS_NOM), jointe[GROUPE_DU_FICHIER, SANS_NOM])
    return jointe


def _parcourir(coffre: str) -> Iterator[tuple[int, int, os.stat_result]]:
    """`(dossier ouvert, entrée ouverte, état)` pour ce qui n'est pas derrière un mur,
    chaque dossier avant son contenu. Une entrée illisible est passée."""
    def ouvrir(nom: str, parent: int) -> int:
        return os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=parent)

    def descendre(dossier: int, chemin: str) -> Iterator[tuple[int, int, os.stat_result]]:
        for nom in os.listdir(dossier):
            sous = f"{chemin}/{nom}"
            if nom.casefold() in NOMS_FERMES or sous in CHEMINS_FERMES \
                    or (chemin.split("/")[0] == "PROJETS" and nom.casefold() == "code"):
                continue
            try:
                # Un lien, un tube ou une prise ne s'ouvre pas : rien à y faire.
                if not stat.S_IFMT(os.lstat(nom, dir_fd=dossier).st_mode) in (stat.S_IFREG, stat.S_IFDIR):
                    continue
                entree = ouvrir(nom, dossier)
            except OSError:
                continue
            try:
                etat = os.fstat(entree)
                if stat.S_ISREG(etat.st_mode) or stat.S_ISDIR(etat.st_mode):
                    yield dossier, entree, etat
                if stat.S_ISDIR(etat.st_mode):
                    yield from descendre(entree, sous)
            except OSError:
                continue
            finally:
                os.close(entree)

    racine = os.open(coffre, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for nom in DOSSIERS_OUVERTS:
            try:
                haut = ouvrir(nom, racine)
            except OSError:
                continue
            try:
                if stat.S_ISDIR(os.fstat(haut).st_mode):
                    yield racine, haut, os.fstat(haut)
                    yield from descendre(haut, nom)
            finally:
                os.close(haut)
    finally:
        os.close(racine)


def _changer(entree: int, attribut: str, avant: Acl, apres: Acl) -> int:
    if apres == avant:
        return 0
    try:
        ecrire(entree, attribut, apres)
    except OSError:  # derrière un mur monté en lecture seule, ou disque plein
        return 0
    return 1


def ouvrir(coffre: str, aussi_prives: bool = True) -> int:
    """Donne à ce qui appartient à ce compte les droits promis par son dossier ; rend
    le nombre d'entrées changées. Sans `aussi_prives`, un fichier que son compte s'est
    réservé (mode 600) le reste."""
    changees = 0
    for parent, entree, etat in _parcourir(coffre):
        promise = lire(parent, DEFAUT)
        if etat.st_uid != os.geteuid() or not promise or not (aussi_prives or etat.st_mode & 0o077):
            continue
        dossier = stat.S_ISDIR(etat.st_mode)
        actuelle = lire(entree, ACCES) or _du_mode(etat.st_mode)
        # Comme à la création : pas d'exécution sur un fichier qui n'en a pas.
        borne = 7 if dossier or etat.st_mode & 0o100 else 6
        promise_ici = {cle: droits & borne if cle[0] in (GROUPE_DU_FICHIER, MASQUE, AUTRES) else droits
                       for cle, droits in promise.items() if cle[0] != MOI}
        changees += _changer(entree, ACCES, actuelle, _joindre(actuelle, promise_ici))
        if dossier:
            heritee = lire(entree, DEFAUT)
            changees += _changer(entree, DEFAUT, heritee, _joindre(heritee, promise))
    return changees


def _partout(coffre: str, geste: Callable[[Acl, os.stat_result], Acl]) -> int:
    changees = 0
    for _, entree, etat in _parcourir(coffre):
        if etat.st_uid != os.geteuid():
            continue
        actuelle = lire(entree, ACCES) or _du_mode(etat.st_mode)
        changees += _changer(entree, ACCES, actuelle, geste(actuelle, etat))
        if stat.S_ISDIR(etat.st_mode):
            heritee = lire(entree, DEFAUT)
            changees += _changer(entree, DEFAUT, heritee, geste(heritee or _du_mode(etat.st_mode), etat))
    return changees


def poser(coffre: str, comptes: list[int]) -> int:
    """Ouvre l'écriture à ces comptes, sur ce qui existe et ce qui sera créé. Ce que
    ce compte s'est réservé (mode 600) n'est pas touché."""
    def geste(acl: Acl, etat: os.stat_result) -> Acl:
        if not etat.st_mode & 0o077:
            return acl
        droits = 7 if stat.S_ISDIR(etat.st_mode) or etat.st_mode & 0o100 else 6
        return _joindre(acl, {**{(UTILISATEUR, c): droits for c in comptes}, (MASQUE, SANS_NOM): droits})
    return _partout(coffre, geste)


def retirer(coffre: str, comptes: list[int]) -> int:
    """Retire les droits nommés de ces comptes."""
    return _partout(coffre, lambda acl, _: {cle: d for cle, d in acl.items()
                                            if not (cle[0] == UTILISATEUR and cle[1] in comptes)})


def main(args: list[str]) -> int:
    if args[:1] == ["ouvrir"] and len(args) == 2:
        ouvrir(args[1])
    elif args[:1] == ["poser"] and len(args) > 2:
        print(poser(args[1], [int(a) for a in args[2:]]))
    elif args[:1] == ["retirer"] and len(args) > 2:
        print(retirer(args[1], [int(a) for a in args[2:]]))
    else:
        sys.stderr.write("ouverture : ouvrir <coffre> | poser <coffre> <compte>… | retirer <coffre> <compte>…\n")
        return 64
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
