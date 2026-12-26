"""L'outil `commiter` : un agent isolé enregistre ses notes, l'interface commite.

Sous son utilisateur Linux, un agent ne peut pas écrire dans `.git` : il nomme des
fichiers et un message, l'interface juge et commite sous son propre compte. Ce
compte lit plus que l'agent : un fichier est donc lu ici, sans suivre aucun lien,
puis donné à git par son contenu. Git n'ouvre jamais lui-même un chemin que
l'agent pourrait échanger contre un lien.

Le commit se prépare dans un index à part, passe par le crochet du dépôt (garde des
secrets, carnets), et la branche n'avance que si personne ne l'a bougée entre-temps.
"""

from __future__ import annotations

import errno
import os
import stat
import subprocess
import tempfile
import unicodedata

from . import garde_des_secrets
from .ligne_de_tour import NOM_VERROU

#: Le serveur MCP montré à l'agent, et sa seule fonction.
NOM_SERVEUR = "coffre-commiter"
NOM_FONCTION = "commiter"

#: Les seuls dossiers du coffre où un agent écrit.
DOSSIERS_OUVERTS = ("PROJETS", "MEMOIRES", "SAVOIRS", "PERSONNELS", "DOCUMENTS",
                    "EN-VRAC", "_MAINTENANCE")
#: Fermés dans ces dossiers : une consigne, une commande ou un message signé d'un
#: autre y serait suivi plus tard par un autre compte.
CHEMINS_FERMES = (("PROJETS", "tâches-planifiées"), ("PROJETS", "skills-personnels"),
                  ("_MAINTENANCE", "courrier"), ("MEMOIRES", "courrier"))
#: Refusés à toute profondeur, comme tout nom caché (`.git`, `.claude`…).
NOMS_REFUSES = ("claude.md", "agents.md", "opencode.json")

CHEMINS_MAX = 50
TAILLE_MAX = 20 * 1024 * 1024
MESSAGE_MAX = 2000
ESSAIS = 3

DESCRIPTION = (
    "Enregistrer (commiter) dans le dépôt du coffre des notes que tu as écrites, "
    "déplacées ou retirées. Nomme chaque fichier, jamais un dossier ; pour un "
    "déplacement, l'ancien chemin et le nouveau. Seuls ces fichiers sont commités. "
    "C'est la seule voie : `git commit` t'est refusé."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "chemins": {"type": "array", "items": {"type": "string"}, "minItems": 1,
                    "maxItems": CHEMINS_MAX,
                    "description": "fichiers, relatifs à la racine du coffre"},
        "message": {"type": "string", "description": "ce que ce commit change, en une phrase"},
    },
    "required": ["chemins", "message"],
}


class Refus(Exception):
    """Rien n'est commité ; le texte dit pourquoi, à l'agent."""


# ------------------------------------------------------------------ le jugement

def _plie(nom: str) -> str:
    """Deux écritures d'un même nom (casse, accents décomposés) se valent."""
    return unicodedata.normalize("NFC", nom).casefold()


def juger_chemin(coffre: str, chemin: object) -> str:
    """Le chemin relatif au coffre, ou `Refus`. Ne lit pas le disque."""
    if not isinstance(chemin, str) or not chemin.strip():
        raise Refus("un chemin est vide ou n'est pas un texte")
    if any(ord(c) < 32 for c in chemin):
        raise Refus("un chemin porte un caractère de contrôle")
    try:
        chemin.encode("utf-8")
    except UnicodeEncodeError:
        raise Refus("un chemin est mal encodé : renomme ce fichier") from None
    relatif = chemin
    if os.path.isabs(chemin):
        for racine in (coffre, os.path.realpath(coffre)):
            if chemin.startswith(racine.rstrip(os.sep) + os.sep):
                relatif = chemin[len(racine.rstrip(os.sep)) + 1:]
                break
        else:
            raise Refus(f"« {chemin} » est hors du coffre")
    morceaux = relatif.split("/")
    if any(m in ("", ".", "..") for m in morceaux):
        raise Refus(f"« {relatif} » : écris le chemin sans « . », « .. » ni barre en trop")
    if morceaux[0] not in DOSSIERS_OUVERTS or len(morceaux) < 2:
        raise Refus(f"« {relatif} » est hors des dossiers ouverts ({', '.join(DOSSIERS_OUVERTS)})")
    plies = [_plie(m) for m in morceaux]
    for morceau, plie in zip(morceaux, plies):
        if plie.startswith(".") or plie in NOMS_REFUSES:
            raise Refus(f"« {relatif} » : le nom « {morceau} » est réservé")
    for ferme in CHEMINS_FERMES:
        if plies[:len(ferme)] == [_plie(m) for m in ferme]:
            raise Refus(f"« {'/'.join(ferme)}/ » t'est fermé : propose le changement dans EN-VRAC/")
    if morceaux[0] == "PROJETS" and "code" in plies[1:-1]:
        raise Refus(f"« {relatif} » est sous un dossier `code/` : c'est un autre dépôt")
    return relatif


def _lire(coffre: str, relatif: str) -> bytes | None:
    """Le contenu du fichier, chaque dossier ouvert depuis le précédent ; `None`
    s'il n'existe pas. Un lien, même interne au coffre, est refusé."""
    *dossiers, nom = relatif.split("/")
    dossier = os.open(coffre, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for morceau in dossiers:
            suivant = os.open(morceau, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dossier)
            os.close(dossier)
            dossier = suivant
            # Un dépôt imbriqué, quel que soit son nom : pas la mémoire du coffre.
            try:
                os.stat(".git", dir_fd=dossier, follow_symlinks=False)
            except FileNotFoundError:
                continue
            raise Refus(f"« {relatif} » est dans un autre dépôt git")
        # O_NONBLOCK : un tube nommé ne bloque pas le serveur.
        fichier = os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dossier)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise Refus(f"« {relatif} » est un lien, ou passe par un lien") from None
        if exc.errno == errno.EACCES:
            raise Refus(f"« {relatif} » est fermé à l'interface : rends-le lisible (chmod g+r,o+r)") from None
        raise Refus(f"« {relatif} » ne se lit pas ({exc.strerror})") from None
    finally:
        os.close(dossier)
    etat = os.fstat(fichier)
    if not stat.S_ISREG(etat.st_mode) or etat.st_nlink > 1:
        os.close(fichier)
        raise Refus(f"« {relatif} » a plusieurs liens durs : recopie-le" if stat.S_ISREG(etat.st_mode)
                    else f"« {relatif} » n'est pas un fichier : nomme chaque fichier")
    with os.fdopen(fichier, "rb") as f:
        contenu = f.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise Refus(f"« {relatif} » dépasse {TAILLE_MAX // 1024 // 1024} Mo")
    return contenu


def _juger_message(message: object) -> str:
    if not isinstance(message, str) or not message.strip():
        raise Refus("le message est vide")
    message = message.strip()
    if len(message) > MESSAGE_MAX or "\0" in message:
        raise Refus(f"le message dépasse {MESSAGE_MAX} caractères, ou porte un octet nul")
    forme = garde_des_secrets.forme_reconnue(message)
    if forme:
        raise Refus(f"le message porte une forme de secret ({forme})")
    return message


# -------------------------------------------------------------------- le commit

def _git(racine: str, *args: str, entree: bytes | None = None, index: str = "") -> subprocess.CompletedProcess:
    # Un chemin est un nom, jamais un motif (`*`, `:(top)`).
    environnement = {**os.environ, "GIT_LITERAL_PATHSPECS": "1"}
    if index:
        environnement["GIT_INDEX_FILE"] = index
    return subprocess.run(["git", "-C", racine, *args], input=entree, capture_output=True,
                          timeout=120, env=environnement, stdin=None if entree is not None else subprocess.DEVNULL)


def _dit(rendu: subprocess.CompletedProcess, racine: str) -> str:
    """Ce que git ou le crochet a répondu, sans le chemin de la machine."""
    texte = (rendu.stderr or rendu.stdout).decode("utf-8", "replace").strip()
    return texte.replace(racine + os.sep, "")[-1500:] or "sans message"


def _exiger(rendu: subprocess.CompletedProcess, racine: str, quoi: str) -> str:
    if rendu.returncode != 0:
        raise Refus(f"{quoi} : {_dit(rendu, racine)}")
    return rendu.stdout.decode("utf-8", "replace").strip()


def commiter(coffre: str, chemins: object, message: object, agent: str) -> str:
    """Commite ces fichiers, eux seuls, et rend ce qui a été fait. Lève `Refus`."""
    if not isinstance(chemins, list) or not chemins:
        raise Refus("`chemins` est une liste d'au moins un fichier")
    if len(chemins) > CHEMINS_MAX:
        raise Refus(f"plus de {CHEMINS_MAX} fichiers : fais plusieurs commits")
    relatifs = list(dict.fromkeys(juger_chemin(coffre, c) for c in chemins))
    texte = f"{_juger_message(message)}\n\nOBSIA-UI-Agent: {agent}\n"
    racine = os.path.realpath(coffre)
    sommet = _git(racine, "rev-parse", "--show-toplevel")
    if sommet.returncode != 0 or os.path.realpath(sommet.stdout.decode().strip()) != racine:
        raise Refus("le coffre n'est pas un dépôt git")
    try:
        import fcntl
    except ImportError:  # Windows
        raise Refus("verrou indisponible sous Windows") from None
    dossier_git = _exiger(_git(racine, "rev-parse", "--absolute-git-dir"), racine, "dépôt illisible")
    with open(os.path.join(dossier_git, NOM_VERROU), "a+") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix="obsia-ui-commiter-", dir=dossier_git) as atelier:
            for _ in range(ESSAIS):
                rendu = _un_essai(racine, dossier_git, os.path.join(atelier, "index"), relatifs, texte)
                if rendu:
                    return rendu
    raise Refus("d'autres commits arrivent sans cesse : réessaie dans un instant")


def _un_essai(racine: str, dossier_git: str, index: str, relatifs: list[str], message: str) -> str:
    """Un commit sur la tête du moment ; vide si elle a bougé avant la fin."""
    if any(os.path.exists(os.path.join(dossier_git, n)) for n in
           ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")):
        raise Refus("une fusion ou une reprise est en cours dans le coffre")
    branche = _exiger(_git(racine, "symbolic-ref", "-q", "HEAD"), racine, "le coffre n'est sur aucune branche")
    tete = _exiger(_git(racine, "rev-parse", "--verify", "HEAD"), racine, "le dépôt n'a aucun commit")
    # Déjà indexé par quelqu'un d'autre : ni l'emporter, ni le désindexer.
    if _git(racine, "diff", "--cached", "--quiet", "--", *relatifs).returncode != 0:
        raise Refus("un de ces fichiers est déjà indexé par un autre écrivain")
    _exiger(_git(racine, "read-tree", tete, index=index), racine, "index impossible à préparer")
    suivis = {}
    listes = _git(racine, "ls-tree", "-z", tete, "--", *relatifs)
    for entree in listes.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if entree:
            infos, nom = entree.split("\t", 1)
            suivis[nom] = infos.split()[0]
    retires = []
    for relatif in relatifs:
        contenu = _lire(racine, relatif)
        if contenu is None:
            if not suivis.get(relatif, "").startswith("100"):
                raise Refus(f"« {relatif} » n'existe pas")
            retires.append(relatif)
            _exiger(_git(racine, "update-index", "--force-remove", "--", relatif, index=index),
                    racine, f"« {relatif} » ne se retire pas")
            continue
        objet = _exiger(_git(racine, "hash-object", "-w", "--stdin", entree=contenu),
                        racine, f"« {relatif} » ne s'enregistre pas")
        mode = "100755" if suivis.get(relatif) == "100755" else "100644"
        _exiger(_git(racine, "update-index", "--add", "--cacheinfo", f"{mode},{objet},{relatif}", index=index),
                racine, f"« {relatif} » ne s'ajoute pas")
    changes = _exiger(_git(racine, "diff", "--cached", "--name-only", "--no-renames", "-z", tete, index=index),
                      racine, "le changement ne se lit pas")
    portes = [n for n in changes.split("\0") if n]
    if not portes:
        raise Refus("rien à commiter : ces fichiers sont déjà enregistrés tels quels")
    _exiger(_git(racine, "hook", "run", "--ignore-missing", "pre-commit", index=index),
            racine, "le dépôt refuse ce commit")
    arbre = _exiger(_git(racine, "write-tree", index=index), racine, "le commit ne se prépare pas")
    sha = _exiger(_git(racine, "commit-tree", arbre, "-p", tete, entree=message.encode("utf-8")),
                  racine, "le commit ne se crée pas")
    if _git(racine, "update-ref", "-m", "commit: outil commiter", branche, sha, tete).returncode != 0:
        if _git(racine, "rev-parse", "HEAD").stdout.decode().strip() != tete:
            return ""                       # la tête a bougé : on recommence dessus
        raise Refus("la branche du coffre ne peut pas avancer pour l'instant")
    # L'index du coffre suit pour ces seuls fichiers, sinon ils paraîtraient défaits.
    suite = _git(racine, "reset", "-q", "--", *relatifs)
    _git(racine, "hook", "run", "--ignore-missing", "post-commit")
    rendu = f"Commité ({sha[:12]}) : {', '.join(portes)}."
    if retires:
        rendu += f" Retirés du coffre : {', '.join(retires)}."
    if suite.returncode != 0:
        rendu += " L'index du coffre n'a pas suivi : dis-le à la personne."
    return rendu
