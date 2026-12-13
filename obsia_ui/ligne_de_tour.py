"""M2-1 — la ligne de tour d'une boucle d'équipe, écrite au carnet par le serveur.

Seconde exception au preview (OBSIA #267, noyau §7.4, `contrat-coffre-parent`) :
à chaque tour, une ligne physique et une seule à la fin du carnet du chantier,
preview **avec** l'écriture, à condition qu'elle soit annulable. Ce module fait
chacun des gestes que l'annexe exige ; `tests/test_ligne_de_tour.py` les prouve,
et l'exception n'est en vigueur que tant que cette suite est verte.

Tout refus lève `LigneRefusee` et se consigne au journal de `_MAINTENANCE/` ;
l'appelant arrête la boucle (sans ligne, pas de tour suivant).
"""

from __future__ import annotations

import os
import re
import subprocess

from . import ecritures, garde_des_secrets
from .sous_agents import STATUTS_FINAUX

#: Longueur maximale d'une ligne de tour (`contrat-coffre-parent`).
LIGNE_DE_TOUR_MAX = 200
#: La marque d'un commit de ligne de tour : il se reconnaît dans l'historique.
MARQUE = "obsia-ui : ligne de tour"
#: Le verrou du serveur, dans le dossier Git du dépôt de données — distinct du
#: verrou d'écriture des agents, qu'il ne prend jamais.
NOM_VERROU = "obsia-ui-ligne-de-tour.lock"

_NOM = re.compile(r"^[a-z0-9][a-z0-9-]*$")
#: Formes de secret reconnues (garde avant l'ajout). Les champs sont déjà bornés ;
#: cette garde ferme la porte à un nom d'agent qui en porterait un. La liste est
#: celle de `garde_des_secrets`, partagée avec l'archivage du courrier : une seule
#: liste, donc un seul endroit où oublier une forme.
_SECRETS = tuple(motif for motif, _ in garde_des_secrets.FORMES)


class LigneRefusee(Exception):
    """La ligne n'a pas été écrite (ou a été défaite) ; la boucle doit s'arrêter."""


def formater(tour, membre, statut, compteur, equipe) -> str:
    """La ligne `- tour N | membre | statut | compteur C`, bornée ; refus hors bornes."""
    if not isinstance(tour, int) or isinstance(tour, bool) or tour < 1:
        raise LigneRefusee(f"numéro de tour invalide : {tour!r}")
    if not isinstance(membre, str) or not _NOM.match(membre) or membre not in equipe:
        raise LigneRefusee(f"membre hors de l'équipe déclarée : {membre!r}")
    if statut not in STATUTS_FINAUX:
        raise LigneRefusee(f"statut hors du vocabulaire STATUTS_FINAUX : {statut!r}")
    if not isinstance(compteur, int) or isinstance(compteur, bool) or compteur < 0:
        raise LigneRefusee(f"compteur invalide : {compteur!r}")
    ligne = f"- tour {tour} | {membre} | {statut} | compteur {compteur}"
    if len(ligne) > LIGNE_DE_TOUR_MAX:
        raise LigneRefusee(f"ligne de {len(ligne)} caractères, au-delà de {LIGNE_DE_TOUR_MAX}")
    for motif in _SECRETS:
        if motif.search(ligne):
            raise LigneRefusee("forme de secret reconnue dans la ligne")
    return ligne


def _git(coffre: str, *args: str) -> subprocess.CompletedProcess:
    # Git écrit les chemins en UTF-8 (`core.quotePath=false`) : on les lit
    # ainsi, quelle que soit la locale du service (relecture #263).
    return subprocess.run(["git", "-C", coffre, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30)


def _noms(coffre: str, *args: str) -> list[str]:
    """Les chemins que liste `git <args> --name-only`, tels quels : séparés par
    NUL (`-z`), jamais cités — un carnet du coffre a souvent espaces et accents."""
    return [n for n in _git(coffre, "-c", "core.quotePath=false", *args, "--name-only", "-z").stdout.split("\0") if n]


def _commit_conforme(coffre: str, sha: str, relatif: str, ligne: str, derniere: str | None) -> bool:
    """Ce commit ne porte que le carnet, et n'y ajoute que la ligne."""
    noms = _noms(coffre, "show", "--format=", sha)
    if noms != [relatif]:
        return False
    return _ajout_seul(_git(coffre, "show", "--format=", "-U0", sha).stdout, ligne, derniere)


def _ajout_seul(diff: str, ligne: str, derniere: str | None = None) -> bool:
    """Le diff n'ajoute que la ligne. `derniere` : la dernière ligne d'un carnet
    qui ne finissait pas par un saut de ligne — Git la montre réécrite, à
    l'identique, avec son saut de ligne : c'est le seul retrait admis."""
    lignes = diff.splitlines()
    ajouts = [l for l in lignes if l.startswith("+") and not l.startswith("+++")]
    retraits = [l for l in lignes if l.startswith("-") and not l.startswith("---")]
    if derniere is None:
        return ajouts == ["+" + ligne] and not retraits
    return ajouts == ["+" + derniere, "+" + ligne] and retraits == ["-" + derniere]


def _apres_commit(racine: str) -> None:
    """Point d'accroche des tests : ce qui peut arriver entre le commit et sa vérification."""


def inscrire(coffre: str, carnet: str, ligne: str, precedente: str | None) -> str:
    """Ajoute `ligne` à la fin du carnet et la commite seule ; rend le commit.

    `precedente` : la ligne du tour précédent, à retrouver à l'identique dans la
    version commitée du carnet (None au premier tour). Lève `LigneRefusee`.
    """
    try:
        return _inscrire(coffre, carnet, ligne, precedente)
    except LigneRefusee as exc:
        _consigner(coffre, f"boucle d'équipe : ligne de tour refusée ({carnet}) — {exc}")
        raise


def _inscrire(coffre: str, carnet: str, ligne: str, precedente: str | None) -> str:
    relatif, zone = ecritures.chemin_lisible(coffre, carnet)
    if zone == "hors coffre":
        raise LigneRefusee("le carnet est hors du coffre")
    racine = os.path.realpath(coffre)
    absolu = os.path.join(racine, relatif)
    sommet = _git(racine, "rev-parse", "--show-toplevel")
    if sommet.returncode != 0 or os.path.realpath(sommet.stdout.strip()) != racine:
        raise LigneRefusee("le coffre n'est pas la racine d'un dépôt Git")
    # POSIX seulement : le verrou du serveur ne tourne pas sous Windows. Les
    # appelants ne rattrapent que `LigneRefusee` : le refus passe par elle.
    try:
        import fcntl
    except ImportError:  # Windows
        raise LigneRefusee("verrou indisponible sous Windows")
    dossier_git = _git(racine, "rev-parse", "--absolute-git-dir").stdout.strip()
    with open(os.path.join(dossier_git, NOM_VERROU), "a+") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        try:
            return _sous_verrou(racine, relatif, absolu, ligne, precedente)
        finally:
            fcntl.flock(verrou, fcntl.LOCK_UN)


def _sous_verrou(racine: str, relatif: str, absolu: str, ligne: str, precedente: str | None) -> str:
    if _git(racine, "status", "--porcelain", "--", relatif).stdout.strip():
        raise LigneRefusee("le carnet a des modifications non commitées (un registre ou un bilan "
                           "non commité se lit au journal de _MAINTENANCE/)")
    commite = _git(racine, "show", f"HEAD:{relatif}")
    if commite.returncode != 0:
        raise LigneRefusee("le carnet n'est pas suivi par le dépôt de données")
    if precedente is not None and precedente not in commite.stdout.splitlines():
        raise LigneRefusee("la ligne du tour précédent n'est plus dans le carnet commité")
    avant = ecritures.lire(absolu)
    if avant is None:
        raise LigneRefusee("carnet introuvable")
    ecritures.copie_datee(racine, absolu)
    separateur = "" if avant.endswith("\n") or not avant else "\n"
    derniere = avant.rsplit("\n", 1)[-1] if separateur else None
    with open(absolu, "a", encoding="utf-8") as f:
        f.write(f"{separateur}{ligne}\n")

    def retablir():
        # Ne retirer la ligne que si le fichier est exactement ce que nous avons
        # écrit : un autre écrivain a pu ajouter entre-temps, son texte reste.
        _git(racine, "restore", "--staged", "--", relatif)
        if ecritures.lire(absolu) != f"{avant}{separateur}{ligne}\n":
            raise LigneRefusee("le carnet a changé pendant l'ajout : la ligne n'est ni commitée "
                               "ni retirée, à vérifier à la main")
        with open(absolu, "w", encoding="utf-8") as f:
            f.write(avant)

    ajout = _git(racine, "add", "--", relatif)
    indexes = _noms(racine, "diff", "--cached")
    if ajout.returncode != 0 or indexes != [relatif] or not _ajout_seul(
            _git(racine, "diff", "--cached", "-U0", "--", relatif).stdout, ligne, derniere):
        retablir()
        raise LigneRefusee("l'index porterait autre chose que la ligne : rien n'est commité")
    message = f"{MARQUE} — {relatif}\n\n{ligne}\n"
    avant_head = _git(racine, "rev-parse", "HEAD").stdout.strip()
    if _git(racine, "commit", "-q", "-m", message).returncode != 0:
        retablir()
        raise LigneRefusee("le dépôt de données a refusé le commit")
    _apres_commit(racine)
    sha = _git(racine, "rev-parse", "HEAD").stdout.strip()
    # Le commit à vérifier — et, au besoin, à défaire — doit être le nôtre :
    # si un autre écrivain a commité entre-temps, on s'arrête sans rien toucher.
    if _git(racine, "rev-parse", f"{sha}^").stdout.strip() != avant_head or not _git(
            racine, "log", "-1", "--format=%s", sha).stdout.startswith(MARQUE):
        raise LigneRefusee("un autre écrivain a commité pendant l'ajout : vérification impossible, "
                           "rien n'est défait")
    if not _commit_conforme(racine, sha, relatif, ligne, derniere):
        # Défaire, c'est `git revert` de ce seul commit — jamais reset, jamais
        # réécriture d'histoire. Si le revert ne s'applique pas, on s'arrête.
        if _git(racine, "revert", "--no-edit", sha).returncode != 0:
            _git(racine, "revert", "--abort")
            raise LigneRefusee(f"commit {sha[:12]} non conforme, revert impossible : dépôt laissé tel quel")
        raise LigneRefusee(f"commit {sha[:12]} non conforme : défait par git revert")
    _consigner(racine, f"boucle d'équipe : ligne de tour {ligne.split('|')[0].replace('- tour', '').strip()} "
                       f"écrite au carnet {relatif} (commit {sha[:12]})")
    return sha


def _consigner(coffre: str, texte: str) -> None:
    try:
        ecritures.journaliser(coffre, texte)
    except OSError:
        ecritures.avertir(f"journal injoignable : {texte}")


def commiter_carnet(coffre: str, carnet: str, objet: str, attendu: str | None = None) -> str:
    """Commite le seul carnet après une écriture avec preview (registre, bilan),
    sous le verrou du serveur, pour que la ligne de tour suivante le trouve
    propre. Coffre hors dépôt Git : rien à faire (""). Lève `LigneRefusee` si
    le commit échoue — l'écriture, elle, a eu son preview et reste."""
    racine = os.path.realpath(coffre)
    sommet = _git(racine, "rev-parse", "--show-toplevel")
    if sommet.returncode != 0 or os.path.realpath(sommet.stdout.strip()) != racine:
        return ""
    relatif, _ = ecritures.chemin_lisible(coffre, carnet)
    # POSIX seulement : le verrou du serveur ne tourne pas sous Windows. Les
    # appelants ne rattrapent que `LigneRefusee` : le refus passe par elle.
    try:
        import fcntl
    except ImportError:  # Windows
        raise LigneRefusee("verrou indisponible sous Windows")
    dossier_git = _git(racine, "rev-parse", "--absolute-git-dir").stdout.strip()
    with open(os.path.join(dossier_git, NOM_VERROU), "a+") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        try:
            # On ne commite que le texte montré au preview : si le fichier a
            # bougé depuis l'écriture, rien n'est commité.
            if attendu is not None and ecritures.lire(os.path.join(racine, relatif)) != attendu:
                raise LigneRefusee("le carnet a changé depuis l'écriture : non commité")
            # `commit -- <carnet>` ne prend que ce chemin, quoi que l'index porte d'autre.
            fait = _git(racine, "commit", "-q", "-m", f"obsia-ui : {objet} — {relatif}", "--", relatif)
            if fait.returncode != 0:
                raise LigneRefusee(f"commit du carnet refusé : {fait.stderr.strip() or fait.stdout.strip()}")
            return _git(racine, "rev-parse", "HEAD").stdout.strip()
        finally:
            fcntl.flock(verrou, fcntl.LOCK_UN)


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


def commiter_ecriture(coffre: str, chemins: list[str], message: str,
                      cible: str | None = None, attendu: str | bytes | None = None) -> str:
    """Commite une écriture de l'outil `ecrire` dans le dépôt de données — le
    fichier et ses témoins, eux seuls (2026-12-11) : le bac du terminal ne voit
    le dépôt du coffre qu'en lecture, l'agent ne peut pas committer lui-même.
    Sous le verrou du serveur, comme `commiter_carnet`. Coffre hors dépôt Git :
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


TITRE_REGISTRE = "## Registre de la boucle d'équipe"
TITRE_BILAN = "## Bilan de la boucle d'équipe"


def lecture_de_boucle(texte: str, registres_avant: int) -> dict:
    """M2-3 : ce que le carnet garde d'une boucle commencée au registre numéro
    `registres_avant` (0 = le premier du carnet) — ses blocs de registre, ses
    remises (registres hors reprise, moins un), son dernier plan, ses lignes de
    tour, et si un bilan l'a close."""
    positions = []
    debut = texte.find(TITRE_REGISTRE)
    while debut >= 0:
        positions.append(debut)
        debut = texte.find(TITRE_REGISTRE, debut + 1)
    if len(positions) <= registres_avant:
        return {"blocs": 0, "remises": 0, "plan": "", "lignes": [], "bilan": False}
    morceau = texte[positions[registres_avant]:]
    blocs = positions[registres_avant:]
    entetes = [texte[p:texte.find("\n", p)] for p in blocs]
    dernier = texte[blocs[-1]:]
    corps = dernier.split("\n", 1)[1] if "\n" in dernier else ""
    plan = corps.split("Revue du plan :", 1)[0]
    lignes_plan = plan.strip().splitlines()
    if lignes_plan and lignes_plan[0].startswith("Demande :"):
        lignes_plan = lignes_plan[1:]  # la demande, une seule ligne en tête du bloc
    plan = "\n".join(lignes_plan).strip()
    return {
        "blocs": len(blocs),
        "remises": max(0, sum(1 for e in entetes if "(reprise)" not in e) - 1),
        "plan": plan,
        "lignes": [l for l in morceau.splitlines() if l.startswith("- tour ")],
        "bilan": TITRE_BILAN in morceau,
    }


def lignes_depuis_registre(texte: str) -> list[str]:
    """Les lignes de tour du carnet depuis le dernier registre de boucle."""
    debut = texte.rfind("## Registre de la boucle d'équipe")
    morceau = texte[debut:] if debut >= 0 else ""
    return [l for l in morceau.splitlines() if l.startswith("- tour ")]
