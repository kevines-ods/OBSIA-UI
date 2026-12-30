"""Les commits du serveur dans le dépôt de données du coffre.

Le bac du terminal ne voit le dépôt du coffre qu'en lecture : ce que l'outil
`ecrire` ou une pièce jointe y dépose, c'est le serveur qui le commite, sous son
propre verrou, chemins limités à l'écriture (`commiter_ecriture`).

*Ce module portait aussi la ligne de tour de la boucle d'équipe (M2-1, seconde
exception au preview du §7.4). La boucle est retirée (O0, 2026-12-22) ; le nom
du module reste celui de son premier usage.*
"""

from __future__ import annotations

import os
import subprocess

from . import ecritures

#: Le verrou du serveur, dans le dossier Git du dépôt de données — distinct du
#: verrou d'écriture des agents, qu'il ne prend jamais.
NOM_VERROU = "obsia-ui-ligne-de-tour.lock"


class LigneRefusee(Exception):
    """Le commit n'a pas été fait (ou a été défait) ; l'écriture, elle, reste."""


def _git(coffre: str, *args: str) -> subprocess.CompletedProcess:
    # Git écrit les chemins en UTF-8 (`core.quotePath=false`) : on les lit
    # ainsi, quelle que soit la locale du service (relecture #263).
    return subprocess.run(["git", "-C", coffre, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30)


def _contenu(chemin: str, comme: str | bytes) -> str | bytes | None:
    """Le contenu d'un fichier, en octets si l'attendu en est (une pièce jointe
    binaire, 2026-12-13), en texte sinon."""
    if isinstance(comme, bytes):
        try:
            with open(chemin, "rb") as f:
                return f.read()
        except OSError:
            return None
    return ecritures.lire(chemin)


def est_commite(coffre: str, chemin: str) -> bool:
    """Le dernier commit porte-t-il exactement ce fichier ?"""
    racine = os.path.realpath(coffre)
    relatif = os.path.relpath(os.path.realpath(chemin), racine)
    return (_git(racine, "cat-file", "-e", f"HEAD:{relatif}").returncode == 0
            and _git(racine, "diff", "--quiet", "HEAD", "--", f":(literal){relatif}").returncode == 0)


def commiter_ecriture(coffre: str, chemins: list[str], message: str,
                      cible: str | None = None, attendu: str | bytes | None = None) -> str:
    """Commite une écriture de l'outil `ecrire` dans le dépôt de données — le
    fichier et ses témoins, eux seuls (2026-12-11) : le bac du terminal ne voit
    le dépôt du coffre qu'en lecture, l'agent ne peut pas committer lui-même.
    Sous le verrou du serveur. Coffre hors dépôt Git :
    rien à faire (""). Lève `LigneRefusee` si le commit échoue ; l'index est
    alors rendu tel qu'il était pour ces chemins, et l'écriture reste."""
    racine = os.path.realpath(coffre)
    sommet = _git(racine, "rev-parse", "--show-toplevel")
    if sommet.returncode != 0 or os.path.realpath(sommet.stdout.strip()) != racine:
        return ""
    relatifs = [os.path.relpath(os.path.realpath(c), racine) for c in chemins if c]
    try:
        import fcntl
    except ImportError:  # Windows
        raise LigneRefusee("verrou indisponible sous Windows")
    dossier_git = _git(racine, "rev-parse", "--absolute-git-dir").stdout.strip()
    with open(os.path.join(dossier_git, NOM_VERROU), "a+") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        try:
            # On ne commite que le texte accordé : si le fichier a bougé
            # depuis l'écriture, rien n'est commité.
            if cible and attendu is not None and _contenu(cible, attendu) != attendu:
                raise LigneRefusee("le fichier a changé depuis l'écriture")
            # Un de ces chemins déjà indexé par quelqu'un d'autre : ni l'emporter,
            # ni le désindexer en cas d'échec (relecture #326, n° 2).
            if _git(racine, "diff", "--cached", "--quiet", "--", *relatifs).returncode != 0:
                raise LigneRefusee("un de ces fichiers est déjà indexé par un autre écrivain")
            ajout = _git(racine, "add", "--", *relatifs)
            # `commit -- <chemins>` ne prend que ces chemins, quoi que l'index porte d'autre.
            fait = _git(racine, "commit", "-q", "-m", message, "--", *relatifs) if ajout.returncode == 0 else ajout
            if fait.returncode != 0:
                _git(racine, "reset", "-q", "--", *relatifs)
                raise LigneRefusee(fait.stderr.strip() or fait.stdout.strip() or "le dépôt de données a refusé le commit")
            sha = _git(racine, "rev-parse", "HEAD").stdout.strip()
            # Le commit prend le disque au moment du commit, pas celui du
            # contrôle : s'il porte autre chose que le contenu accordé, il est
            # défait par `git revert` — jamais reset (relecture #326, n° 1).
            if cible and attendu is not None:
                objet = f"{sha}:{os.path.relpath(os.path.realpath(cible), racine)}"
                commite = (subprocess.run(["git", "-C", racine, "show", objet], capture_output=True, timeout=30).stdout
                           if isinstance(attendu, bytes) else _git(racine, "show", objet).stdout)
                if commite != attendu:
                    # `revert` remet aussi le disque en l'état d'avant : la
                    # version de l'autre écrivain et les témoins disparaîtraient.
                    # Le disque est gardé, puis rendu : seul l'historique est défait.
                    disque = {}
                    for relatif in relatifs:
                        with open(os.path.join(racine, relatif), "rb") as f:
                            disque[relatif] = f.read()
                    defait = _git(racine, "revert", "--no-edit", sha).returncode == 0
                    if not defait:
                        _git(racine, "revert", "--abort")
                    for relatif, octets in disque.items():
                        with open(os.path.join(racine, relatif), "wb") as f:
                            f.write(octets)
                    if not defait:
                        raise LigneRefusee(f"commit {sha[:12]} différent du contenu accordé, revert impossible")
                    raise LigneRefusee(f"le fichier a changé pendant le commit : {sha[:12]} défait par git revert")
            return sha
        finally:
            fcntl.flock(verrou, fcntl.LOCK_UN)




