"""L'outil `commiter` : un agent isolé enregistre ses notes, l'interface commite.

Sous son utilisateur Linux, un agent ne peut pas écrire dans `.git` : il nomme des
fichiers et un message, l'interface juge et commite sous son propre compte. Ce
compte lit plus que l'agent, et l'agent lit `.git` : un fichier est donc lu ici, sans
suivre aucun lien, seulement si l'agent peut le lire lui-même, puis donné à git par
son contenu. Git n'ouvre jamais lui-même un chemin que l'agent pourrait échanger
contre un lien. Les crochets du dépôt, eux, lisent le disque : ce qu'ils écrivent va
au journal du service, jamais à l'agent.

Le commit se prépare dans un index à part, passe par le crochet du dépôt (garde des
secrets, carnets), et la branche n'avance que si personne ne l'a bougée entre-temps.
"""

from __future__ import annotations

import errno
import os
import re
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
from typing import NamedTuple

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
#: Secondes d'attente d'un autre écrivain avant de rendre la main.
ATTENTE_VERROU = 30.0
#: Ce que la garde des secrets du dépôt écrit en refusant.
REFUS_SECRET = "valeur à forme de secret"
SIGNATURE = "OBSIA-UI-Agent:"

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


class Lecteur(NamedTuple):
    """Le compte Linux de l'agent."""
    uid: int
    groupes: frozenset[int]


def lecteur_de(utilisateur: str) -> Lecteur:
    """Le compte de cet utilisateur ; `Refus` s'il n'existe pas ici."""
    try:
        import pwd
        compte = pwd.getpwnam(utilisateur)
    except (ImportError, KeyError):
        raise Refus(f"l'utilisateur « {utilisateur} » n'existe pas sur cette machine") from None
    return Lecteur(compte.pw_uid, frozenset(os.getgrouplist(utilisateur, compte.pw_gid)))


def _permet(ouvert: int, lecteur: Lecteur, droit: int) -> bool:
    """Le système donnerait-il ce droit (4 lire, 1 traverser) à ce compte ? Jugé sur
    l'objet déjà ouvert, ACL comprises, dans l'ordre d'`acl(5)`."""
    etat = os.fstat(ouvert)
    mode = etat.st_mode
    try:
        brut = os.getxattr(ouvert, "system.posix_acl_access")
    except OSError as exc:
        if exc.errno not in (errno.ENODATA, errno.ENOTSUP):
            return False
        brut = b""
    # (genre, droits, identifiant) : 2 un utilisateur, 4 le groupe du fichier,
    # 8 un groupe, 16 le masque. Sans ACL, le mode dit tout.
    entrees = list(struct.iter_unpack("<HHI", brut[4:])) or [(4, mode >> 3 & 7, 0)]
    masque = next((d for genre, d, _ in entrees if genre == 16), 7)
    if lecteur.uid == etat.st_uid:
        return bool(mode >> 6 & droit)
    for genre, droits, identifiant in entrees:
        if genre == 2 and identifiant == lecteur.uid:
            return bool(droits & masque & droit)
    groupes = [d for genre, d, identifiant in entrees
               if (genre == 4 and etat.st_gid in lecteur.groupes)
               or (genre == 8 and identifiant in lecteur.groupes)]
    if groupes:
        return any(d & masque & droit for d in groupes)
    return bool(mode & droit)


def _lire(coffre: str, relatif: str, lecteur: Lecteur) -> bytes | None:
    """Le contenu du fichier, chaque dossier ouvert depuis le précédent ; `None`
    s'il n'existe pas. Un lien, même interne au coffre, est refusé, comme ce que
    l'agent ne peut pas lire lui-même."""
    ferme = f"« {relatif} » t'est fermé en lecture : demande à la personne de le commiter"
    *dossiers, nom = relatif.split("/")
    dossier = os.open(coffre, os.O_RDONLY | os.O_DIRECTORY)
    try:
        if not _permet(dossier, lecteur, 1):
            raise Refus(ferme)
        for morceau in dossiers:
            suivant = os.open(morceau, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dossier)
            os.close(dossier)
            dossier = suivant
            if not _permet(dossier, lecteur, 1):
                raise Refus(ferme)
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
    if not _permet(fichier, lecteur, 4):
        os.close(fichier)
        raise Refus(ferme)
    with os.fdopen(fichier, "rb") as f:
        contenu = f.read(TAILLE_MAX + 1)
    if len(contenu) > TAILLE_MAX:
        raise Refus(f"« {relatif} » dépasse {TAILLE_MAX // 1024 // 1024} Mo")
    return contenu


def _juger_message(message: object) -> str:
    if not isinstance(message, str) or not message.strip():
        raise Refus("le message est vide")
    message = message.strip()
    if len(message) > MESSAGE_MAX:
        raise Refus(f"le message dépasse {MESSAGE_MAX} caractères")
    if any(unicodedata.category(c) in ("Cc", "Cs") and c not in "\n\t" for c in message):
        raise Refus("le message porte un caractère de contrôle")
    if re.search(rf"^\s*{SIGNATURE}", message, re.IGNORECASE | re.MULTILINE):
        raise Refus(f"« {SIGNATURE} » est posé par l'interface : retire-le du message")
    forme = garde_des_secrets.forme_reconnue(message)
    if forme:
        raise Refus(f"le message porte une forme de secret ({forme})")
    return message


# -------------------------------------------------------------------- le commit

def _git(racine: str, *args: str, entree: bytes | None = None, index: str = "") -> subprocess.CompletedProcess:
    # Un chemin est un nom, jamais un motif (`*`, `:(top)`). `check-ignore` refuse ce
    # réglage ; avec `--no-index`, il ne lit que des noms, et aucun ne commence par `:`.
    environnement = {**os.environ, "GIT_LITERAL_PATHSPECS": "0" if args[0] == "check-ignore" else "1"}
    if index:
        environnement["GIT_INDEX_FILE"] = index
    return subprocess.run(["git", "-C", racine, *args], input=entree, capture_output=True,
                          timeout=120, env=environnement, stdin=None if entree is not None else subprocess.DEVNULL)


def _dit(rendu: subprocess.CompletedProcess, racine: str) -> str:
    """Ce que git a répondu, sans le chemin de la machine."""
    texte = (rendu.stderr or rendu.stdout).decode("utf-8", "replace").strip()
    return texte.replace(racine + os.sep, "")[-1500:] or "sans message"


def _exiger(rendu: subprocess.CompletedProcess, racine: str, quoi: str) -> str:
    if rendu.returncode != 0:
        raise Refus(f"{quoi} : {_dit(rendu, racine)}")
    return rendu.stdout.decode("utf-8", "replace").strip()


def _juger_par_le_crochet(racine: str, index: str, portes: list[str]) -> None:
    """Le crochet d'avant-commit du dépôt. Il lit le disque sous le compte de
    l'interface, donc à travers un lien posé par l'agent : sa réponse n'est pas
    rendue, seulement la cause et les fichiers de ce commit qu'il nomme."""
    rendu = _git(racine, "hook", "run", "--ignore-missing", "pre-commit", index=index)
    if rendu.returncode == 0:
        return
    texte = (rendu.stdout + rendu.stderr).decode("utf-8", "replace")
    print(f"commiter : refus du crochet du coffre\n{texte[-4000:]}", file=sys.stderr)
    # En tête de ligne seulement : la suite cite ce que le crochet a lu.
    lignes = [ligne.lstrip(" ✗") for ligne in texte.splitlines()]
    nommes = [n for n in portes if any(ligne.startswith(n) for ligne in lignes)]
    cause = ("une valeur a la forme d'un secret, retire-la" if REFUS_SECRET in texte else
             "ses contrôles ne passent pas (carnet : nom, `agent:`, `projet:`, `statut:`)" if nommes else
             "la cause n'est pas reconnue")
    raise Refus(f"le dépôt refuse ce commit : {cause}. "
                + (f"En cause : {', '.join(nommes)}" if nommes else
                   "Aucun de tes fichiers n'est nommé : dis-le à la personne, le détail est au journal du service"))


def _prendre(verrou) -> None:
    """Le verrou des écrivains du coffre, sans attendre indéfiniment."""
    import fcntl
    limite = time.monotonic() + ATTENTE_VERROU
    while True:
        try:
            return fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= limite:
                raise Refus("un autre écrivain tient le coffre : réessaie dans un instant") from None
            time.sleep(0.05)


def commiter(coffre: str, chemins: object, message: object, agent: str, lecteur: Lecteur) -> str:
    """Commite ces fichiers, eux seuls, et rend ce qui a été fait. Lève `Refus`."""
    if not isinstance(chemins, list) or not chemins:
        raise Refus("`chemins` est une liste d'au moins un fichier")
    if len(chemins) > CHEMINS_MAX:
        raise Refus(f"plus de {CHEMINS_MAX} fichiers : fais plusieurs commits")
    relatifs = list(dict.fromkeys(juger_chemin(coffre, c) for c in chemins))
    texte = f"{_juger_message(message)}\n\n{SIGNATURE} {agent}\n"
    racine = os.path.realpath(coffre)
    sommet = _git(racine, "rev-parse", "--show-toplevel")
    if sommet.returncode != 0 or os.path.realpath(sommet.stdout.decode().strip()) != racine:
        raise Refus("le coffre n'est pas un dépôt git")
    try:
        import fcntl  # noqa: F401
    except ImportError:  # Windows
        raise Refus("verrou indisponible sous Windows") from None
    dossier_git = _exiger(_git(racine, "rev-parse", "--absolute-git-dir"), racine, "dépôt illisible")
    with open(os.path.join(dossier_git, NOM_VERROU), "a+") as verrou:
        _prendre(verrou)
        with tempfile.TemporaryDirectory(prefix="obsia-ui-commiter-", dir=dossier_git,
                                         ignore_cleanup_errors=True) as atelier:
            for _ in range(ESSAIS):
                rendu = _un_essai(racine, dossier_git, os.path.join(atelier, "index"), relatifs, texte, lecteur)
                if rendu:
                    break
            else:
                raise Refus("d'autres commits arrivent sans cesse : réessaie dans un instant")
    # Hors du verrou : ce crochet pousse vers le distant.
    _apres(racine, "hook", "run", "--ignore-missing", "post-commit")
    return rendu


def _apres(racine: str, *args: str) -> bool:
    """Une suite du commit. Il est fait : une panne ici ne doit pas le dire refusé."""
    try:
        return _git(racine, *args).returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"commiter : {args[0]} après le commit, {type(exc).__name__}", file=sys.stderr)
        return False


def _un_essai(racine: str, dossier_git: str, index: str, relatifs: list[str], message: str,
              lecteur: Lecteur) -> str:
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
        contenu = _lire(racine, relatif, lecteur)
        if contenu is None:
            if not suivis.get(relatif, "").startswith("100"):
                raise Refus(f"« {relatif} » n'existe pas")
            retires.append(relatif)
            _exiger(_git(racine, "update-index", "--force-remove", "--", relatif, index=index),
                    racine, f"« {relatif} » ne se retire pas")
            continue
        # `--no-index` : sans lui, un nom à joker se compare aux fichiers suivis, et
        # passe pour l'un d'eux. 0 : ignoré ; 1 : non ; le reste : git n'a pas jugé.
        if relatif not in suivis:
            juge = _git(racine, "check-ignore", "-q", "--no-index", "--", relatif).returncode
            if juge != 1:
                raise Refus(f"« {relatif} » est ignoré par le dépôt" if juge == 0 else
                            f"git n'a pas pu dire si « {relatif} » est ignoré : réessaie")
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
    arbre = _exiger(_git(racine, "write-tree", index=index), racine, "le commit ne se prépare pas")
    _juger_par_le_crochet(racine, index, portes)
    # Ce qu'un crochet ajouterait viendrait du disque, donc peut-être d'un lien.
    if _exiger(_git(racine, "write-tree", index=index), racine, "le commit ne se relit pas") != arbre:
        raise Refus("le crochet du dépôt a changé le commit : dis-le à la personne")
    sha = _exiger(_git(racine, "commit-tree", arbre, "-p", tete, entree=message.encode("utf-8")),
                  racine, "le commit ne se crée pas")
    if _git(racine, "update-ref", "-m", "commit: outil commiter", branche, sha, tete).returncode != 0:
        if _git(racine, "rev-parse", "HEAD").stdout.decode().strip() != tete:
            return ""                       # la tête a bougé : on recommence dessus
        raise Refus("la branche du coffre ne peut pas avancer pour l'instant")
    # L'index du coffre suit pour ces seuls fichiers, sinon ils paraîtraient défaits.
    suivi = _apres(racine, "reset", "-q", "--", *relatifs)
    rendu = f"Commité ({sha[:12]}) : {', '.join(portes)}."
    if retires:
        rendu += f" Retirés du coffre : {', '.join(retires)}."
    if not suivi:
        rendu += " L'index du coffre n'a pas suivi : dis-le à la personne."
    return rendu
