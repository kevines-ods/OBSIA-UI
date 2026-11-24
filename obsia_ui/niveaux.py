"""Les niveaux d'autorisation d'une session (2026-10-31).

Pour chaque catégorie de demande (`permissions.classer`), le niveau dit s'il
faut **accorder** d'office, **demander** à l'utilisateur ou **refuser**. Ce
module ne lit rien et n'écrit rien : c'est le tableau, et lui seul.

Deux bornes qu'aucun niveau ne franchit :
- un **secret nommé** n'est jamais accordé d'office, et ne se demande qu'au
  niveau Dangereux avec un modèle local — branche aujourd'hui inatteignable :
  seuls les agents ACP demandent, et ils comptent comme distants ; elle sert
  le jour où un modèle local agira lui-même — le contrat du coffre (§4) veut qu'un secret
  ne sorte pas de la machine ;
- un agent en **lecture seule** n'obtient d'office que la lecture : tout le
  reste se demande, au mieux.

**Ce que vaut Autonome** (décision de l'utilisateur, 2026-10-31) : les
commandes passent sans question. Une commande n'a pas de chemin à juger —
`cat ~/.ssh/…` passe comme `git status` : à partir d'Autonome, l'agent a la
main sur la machine, dans les limites de l'utilisateur qui fait tourner le
serveur. La borne des secrets ne vaut que pour les chemins nommés.
"""

from __future__ import annotations

import ipaddress
import os
import shlex
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from . import masquage, permissions

NIVEAUX = ("prudent", "confiance", "autonome", "dangereux")
PAR_DEFAUT = "prudent"

ACCORDER, DEMANDER, REFUSER = "accorder", "demander", "refuser"

# Outils MCP d'un modèle direct (2026-11-16) : la classe vient de la fiche ;
# effet externe et non déclaré se demandent à tous les niveaux, Dangereux compris.
_TABLEAU = {
    #               lecture_coffre lecture_hors ecriture_zone ecriture_hors commande autre
    "prudent":   {"lecture_coffre": DEMANDER, "lecture_hors_coffre": DEMANDER,
                  "ecriture_zone": DEMANDER, "ecriture_hors_zone": REFUSER,
                  "commande": DEMANDER, "autre": DEMANDER,
                  "mcp_lecture": DEMANDER, "mcp_ecriture_locale": DEMANDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
    "confiance": {"lecture_coffre": ACCORDER, "lecture_hors_coffre": DEMANDER,
                  "ecriture_zone": DEMANDER, "ecriture_hors_zone": REFUSER,
                  "commande": DEMANDER, "autre": DEMANDER,
                  "mcp_lecture": ACCORDER, "mcp_ecriture_locale": DEMANDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
    "autonome":  {"lecture_coffre": ACCORDER, "lecture_hors_coffre": DEMANDER,
                  "ecriture_zone": ACCORDER, "ecriture_hors_zone": DEMANDER,
                  "commande": ACCORDER, "autre": DEMANDER,
                  "mcp_lecture": ACCORDER, "mcp_ecriture_locale": ACCORDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
    "dangereux": {"lecture_coffre": ACCORDER, "lecture_hors_coffre": ACCORDER,
                  "ecriture_zone": ACCORDER, "ecriture_hors_zone": ACCORDER,
                  "commande": ACCORDER, "autre": ACCORDER,
                  "mcp_lecture": ACCORDER, "mcp_ecriture_locale": ACCORDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
}

_LECTURES = ("lecture_coffre", "lecture_hors_coffre", "mcp_lecture")


def normaliser(niveau) -> str:
    """Un niveau connu, ou le niveau par défaut."""
    return niveau if niveau in NIVEAUX else PAR_DEFAUT

def est_une_elevation(ancien, nouveau) -> bool:
    """`nouveau` monte-t-il au-dessus de `ancien` ?

    Dangereux compte toujours comme une élévation : il s'atteint par un mot
    écrit, jamais depuis un canal qui se déclare (T4-4). Un niveau inconnu
    n'est pas une élévation — c'est `regler_niveau` qui le refuse.
    """
    if nouveau == "dangereux":
        return True
    if nouveau not in NIVEAUX:
        return False
    return NIVEAUX.index(nouveau) > NIVEAUX.index(normaliser(ancien))


# Liste blanche des commandes qu'un modèle **distant** fait lancer par le
# harnais sans carte, au niveau où le tableau les accorde (autonome) —
# décision de Kev, 2026-11-20, resserrée après relecture adverse (#256).
# **Liste unique** du dépôt. Pas de SSH (il exécute n'importe quoi ailleurs),
# pas de tests (un modèle qui écrit peut piéger un conftest ou une suite) :
# ils restent demandés. Chaque argument est contrôlé, pas seulement la
# sous-commande ; la configuration de git qui exécute (hooks, diff externe,
# pager…) est neutralisée à l'exécution (`harnais.ENV_GIT_SANS_EXECUTION`).
# Le masquage s'applique toujours à la sortie.
COMMANDES_SANS_CARTE = ("ls", "pwd", "cd")
#: Sans argument du tout, ou (`echo`) sans rien que bash développe — N1 du
#: chantier « autonome sans cartes inutiles », 2026-11-20.
COMMANDES_SANS_ARGUMENT = ("whoami", "hostname")
#: Les seules redirections permises sans carte : l'erreur jetée ou rendue à la
#: sortie, un mot entier chacune. Toute autre (`>`, `1>`, `&>`, `2>/tmp/x`)
#: écrit ou lit ailleurs : demandée.
_REDIRECTIONS_PERMISES = re.compile(r"(?<!\S)(2>\s*/dev/null|2>&1)(?=[\s;&|]|$)")
#: Sous-commandes git et les options qu'elles acceptent sans carte. Un
#: argument qui ne commence pas par « - » est un chemin ou une révision ;
#: pour push/pull/fetch, seuls `origin` et un nom de branche simple.
GIT_SANS_CARTE = {
    "status": {"-s", "--short", "-b", "--branch"},
    "diff": {"--stat", "--cached", "--staged", "--name-only", "--name-status"},
    "log": {"--oneline", "--stat", "--graph", "--decorate"},
    "show": {"--stat", "--name-only"},
    "add": {"-A", "--all", "-u"},
    "commit": {"-m", "-a"},
    "push": {"-u", "--set-upstream"},
    "pull": {"--ff-only"},
    "fetch": {"--prune"},
}
_DISTANTS = ("push", "pull", "fetch")
_BRANCHE = re.compile(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")
_SEPARATEURS = re.compile(r"&&|\|\||;|\||\n")
#: Redirection, substitution, et tout caractère de contrôle (dont \r).
_INTERDITS_DANS_UNE_COMMANDE = re.compile(r"[<>`\x00-\x09\x0b-\x1f\x7f]|\$\(")


#: git en lecture (N1, 2026-11-20) : une liste d'options permises, pas
#: d'interdits — une liste d'interdits ne voit ni ce que bash développe
#: (`--out{put,}=x`), ni les abréviations que git accepte (`--textc`),
#: relecture adverse de #266. Ni `--output`, ni `--no-index`, ni `-O`, ni
#: `--ext-diff`/`--textconv`, ni la signature (`--show-signature`, `%G` des
#: formats lancent gpg). Une option à valeur s'écrit `--opt=valeur`.
_GIT_LECTURES = ("log", "diff", "show")
_GIT_LECTURE_SEULES = {
    "--oneline", "--stat", "--shortstat", "--numstat", "--compact-summary", "--summary",
    "--name-only", "--name-status", "--raw", "--graph", "--decorate", "--no-decorate",
    "--all", "--reverse", "--merges", "--no-merges", "--first-parent", "--follow",
    "--abbrev-commit", "--no-abbrev-commit", "--patch", "--no-patch", "--cached", "--staged",
    "--merge-base", "--no-renames", "--find-renames", "--relative", "--left-right",
    "--cherry-pick", "--word-diff", "--color-words", "--no-color", "--ignore-all-space",
    "--ignore-space-change", "--ignore-blank-lines", "--minimal", "--check", "--exit-code",
    "--quiet", "--regexp-ignore-case", "--all-match", "--full-history", "--no-notes",
    "-p", "-u", "-s", "-w", "-b", "-i", "-M", "-r", "-t"}
_GIT_LECTURE_A_VALEUR = re.compile(
    r"--(format|pretty|date|since|until|after|before|author|committer|grep|max-count|skip|"
    r"decorate|abbrev|unified|diff-filter|color|word-diff|stat|find-renames)=.*")
#: Les options courtes suivies d'un nombre ou d'un motif, collé ou séparé.
_GIT_LECTURE_COURTES_A_VALEUR = {"-n": r"\d+", "-U": r"\d+", "-S": r"[^-].*", "-G": r"[^-].*"}


def _mot_git_inerte(mot_brut: str) -> bool:
    """Bash rend ce mot tel quel : ni variable, ni accolade, ni glob, ni
    échappement hors apostrophes, ni `~` en tête ou après `=`/`:` — `HEAD~3`
    reste permis, `~/x` non."""
    for seg in _SEGMENTS.findall(mot_brut):
        if seg.startswith("'"):
            continue
        if re.search(r"[$\\]" if seg.startswith('"') else r"[*?\[\]{}$\\]", seg):
            return False
    return not re.search(r"(^|[=:])~", mot_brut)


def _chemin_git_permis(chemin: str) -> bool:
    """Un chemin donné à git : relatif, dans le dépôt, sans caché ni nom
    secret. Jamais absolu : `git diff` sur un chemin hors du dépôt passe en
    `--no-index` sans qu'on le lui demande et lit n'importe quel fichier."""
    # Ni `:` ni `(` : `:(top).npmrc` (pathspec magique) ou `:0:.npmrc`
    # (étape de l'index) nomment un autre fichier que celui qu'on lit.
    return (bool(chemin) and not chemin.startswith("/") and not re.search(r"[:(]", chemin)
            and _chemin_confine(chemin))


def _lecture_git_permise(mots_bruts: list[str], args: list[str]) -> bool:
    if len(mots_bruts) != len(args) or not all(_mot_git_inerte(m) for m in mots_bruts):
        return False
    i = 0
    apres_tirets = False
    while i < len(args):
        a = args[i]
        i += 1
        if apres_tirets:
            if not _chemin_git_permis(a):
                return False
            continue
        if a == "--":
            apres_tirets = True
            continue
        if a.startswith("-"):
            if a in _GIT_LECTURE_SEULES or re.fullmatch(r"-\d+", a):
                continue
            if _GIT_LECTURE_A_VALEUR.fullmatch(a):
                if "%G" in a:
                    return False
                continue
            court, reste = a[:2], a[2:]
            if court in _GIT_LECTURE_COURTES_A_VALEUR:
                valeur = reste
                if not valeur:
                    if i >= len(args):
                        return False
                    valeur, i = args[i], i + 1
                if re.fullmatch(_GIT_LECTURE_COURTES_A_VALEUR[court], valeur):
                    continue
            return False
        # Une révision ou un chemin. `rev:chemin` nomme un fichier de
        # l'historique : son chemin se contrôle comme un autre.
        if "(" in a:
            return False
        chemin = a.split(":", 1)[1] if ":" in a else a
        if a.startswith(":") and chemin:
            chemin = ":"  # `:chemin`, `:0:chemin` : l'index, toujours demandé
        if not _chemin_git_permis(chemin):
            return False
    return True


def _arguments_git_permis(sous: str, args: list[str]) -> bool:
    options = GIT_SANS_CARTE[sous]
    i = 0
    positionnels = []
    while i < len(args):
        a = args[i]
        if re.fullmatch(r"-n?[0-9]+", a) and sous == "log":
            i += 1
            continue
        if a.startswith("-"):
            if a not in options:
                return False
            if a == "-m":  # le message du commit : un seul argument, libre
                i += 2
                continue
            i += 1
            continue
        positionnels.append(a)
        i += 1
    if sous in _DISTANTS:
        # Jamais une adresse ou un chemin de dépôt : `origin` et une branche.
        if positionnels and positionnels[0] != "origin":
            return False
        return all(_BRANCHE.fullmatch(p) and ":" not in p for p in positionnels[1:])
    if sous == "add":
        # Un fichier caché ou une clé ajoutés partiraient au prochain push.
        # `-A` et `.` restent permis : ils suivent le `.gitignore`.
        return all(_chemin_git_permis(p) for p in positionnels)
    return all(not p.startswith("-") for p in positionnels)


#: Les lectures qu'un modèle distant lance sans carte en autonome, confinées
#: au dossier de travail (décision de Kev, 2026-11-20) : ce qu'elles lisent
#: part chez le fournisseur du modèle, comme avec l'outil `lire`. Limites
#: assumées : un lien symbolique du dossier qui pointe dehors est suivi par
#: `cat`, `head`, `wc` et `grep` ; `find` montre les noms des fichiers cachés.
#: `grep -r` passe aussi (2026-11-20) : `exclusions_du_grep` lui fait sauter
#: cachés et clés ; `-R`, qui suit les liens, reste demandé.
LECTURES_SANS_CARTE = ("cat", "head", "wc", "grep", "find")
_DRAPEAUX = {"cat": "AbeEnsTtuv", "wc": "clmwL", "head": "qv", "grep": "iInEFGPwvxclLhHoqsTZzr"}
#: Options suivies d'une valeur : un nombre, ou un motif libre (`-e`).
_OPTIONS_A_VALEUR = {"head": {"-n": "nombre", "-c": "nombre"},
                     "grep": {"-e": "motif", "-m": "nombre", "-A": "nombre", "-B": "nombre",
                              "-C": "nombre"}}
_OPTIONS_LONGUES = {"head": re.compile(r"--(lines|bytes)=\d+|--(quiet|verbose)"),
                    "grep": re.compile(r"--color=(never|auto)|--(ignore-case|line-number|count|"
                                       r"files-with-matches|word-regexp|invert-match|fixed-strings|"
                                       r"extended-regexp|no-filename|with-filename|only-matching|recursive)"
                                       # Pas `--include` : grep retient le dernier motif qui
                                       # correspond, il rouvrirait ce que le harnais exclut.
                                       r"|--(exclude|exclude-dir)=.+")}
#: L'expression de `find` : prédicats suivis d'une valeur, puis ceux sans.
#: Rien qui exécute (`-exec`, `-ok`), écrive (`-delete`, `-fprint`) ou lise
#: un autre chemin (`-newer`, `-L`).
_FIND_A_VALEUR = {"-name", "-iname", "-path", "-ipath", "-wholename", "-type", "-maxdepth",
                  "-mindepth", "-size", "-mtime", "-mmin"}
_FIND_SEULS = {"-print", "-prune", "-empty", "-not", "!", "-o", "-a", "-or", "-and", "(", ")",
               "-true", "-false", "-depth"}
_SEGMENTS = re.compile(r"'[^']*'|\"[^\"]*\"|[^'\"]+")
#: Les mots d'un morceau tels qu'écrits, guillemets compris : ce que bash
#: verra avant de développer.
_MOTS_BRUTS = re.compile(r"(?:'[^']*'|\"[^\"]*\"|[^\s'\"])+")


def _rien_a_developper(morceau: str) -> bool:
    """Bash ne développe rien dans ce morceau : hors apostrophes, ni glob, ni
    variable, ni `~`, ni échappement — sans quoi le texte lu ne serait pas ce
    que bash lance (`cat *` lirait un `.key`, `grep $X` des fichiers). Seuls
    `\\(`, `\\)` et `\\;` de `find` s'échappent."""
    for seg in _SEGMENTS.findall(morceau):
        if seg.startswith("'"):
            continue
        if seg.startswith('"'):
            interdits = r"[$\\]"
        else:
            seg = re.sub(r"\\[()]", "", seg)
            interdits = r"[*?\[\]{}~$\\]"
        if re.search(interdits, seg):
            return False
    return True


def _dans_une_zone(chemin: str, zones) -> bool:
    """Un chemin absolu qui, liens résolus, tombe dans une zone (le coffre, le
    dossier des worktrees), et dont la part sous la zone n'a ni élément caché
    ni nom secret. Résoudre avant de comparer : un lien du coffre qui pointe
    dehors en sortirait, et `coffre-bis` n'est pas `coffre`."""
    reel = os.path.realpath(chemin)
    for zone in zones or ():
        racine = os.path.realpath(zone)
        if reel == racine or reel.startswith(racine + os.sep):
            reste = os.path.relpath(reel, racine)
            return reste == "." or _chemin_confine(reste)
    return False


def _chemin_confine(chemin: str, zones=()) -> bool:
    """Un chemin relatif qui reste dans le dossier de travail, ou un chemin
    absolu dans une zone (N1) ; sans élément caché ni nom de fichier secret
    (`permissions`, la même liste que `lire`)."""
    if chemin and chemin.startswith("/"):
        return _dans_une_zone(chemin, zones)
    if not chemin or chemin.startswith(("~", "-")):
        return False
    parties = [p for p in chemin.split("/") if p not in ("", ".")]
    if any(p == ".." or p.startswith(".") for p in parties):
        return False
    nom = parties[-1].lower() if parties else ""
    return not (nom in permissions._NOMS_SECRETS or nom.startswith(permissions._PREFIXES_SECRETS)
                or nom.endswith(permissions._SUFFIXES_SECRETS))


def _lecture_permise(tete: str, args: list[str], zones=()) -> bool:
    if tete == "find":
        i = 0
        while i < len(args) and not args[i].startswith("-") and args[i] not in ("(", "!"):
            if not _chemin_confine(args[i], zones):
                return False
            i += 1
        while i < len(args):
            if args[i] in _FIND_A_VALEUR and i + 1 < len(args):
                i += 2
            elif args[i] in _FIND_SEULS:
                i += 1
            else:
                return False
        return True
    a_valeur, longues = _OPTIONS_A_VALEUR.get(tete, {}), _OPTIONS_LONGUES.get(tete)
    positionnels, motif_donne, i = [], False, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            positionnels += args[i + 1:]
            break
        if a in a_valeur:
            if i + 1 >= len(args) or (a_valeur[a] == "nombre" and not args[i + 1].isdigit()):
                return False
            motif_donne = motif_donne or a == "-e"
            i += 2
            continue
        if (tete == "head" and re.fullmatch(r"-\d+", a)) or \
                (tete == "grep" and re.fullmatch(r"-[ABCm]\d+", a)):
            pass
        elif longues and longues.fullmatch(a):
            pass
        elif a.startswith("-") and len(a) > 1:
            if not all(c in _DRAPEAUX[tete] for c in a[1:]):
                return False
        else:
            positionnels.append(a)
        i += 1
    if tete == "grep" and not motif_donne:
        positionnels = positionnels[1:]  # le motif, libre
    return all(_chemin_confine(p, zones) for p in positionnels)


def _morceau_permis(morceau: str, zones=()) -> bool:
    try:
        mots = shlex.split(morceau)
    except ValueError:
        return False
    if not mots or "=" in mots[0]:
        return False
    # Le nom de la commande s'écrit tel quel : `'grep'` ou `g'i't` seraient
    # lus `grep` et `git` ici, mais pas par la réécriture du grep ni par la
    # garde de git du harnais, qui lisent le texte (seconde relecture de #266).
    if _MOTS_BRUTS.findall(morceau)[:1] != mots[:1]:
        return False
    tete = mots[0]
    # `ls` et `echo` aussi (N1) : `ls ~` listait la maison, `echo $X` rendait
    # une variable de l'environnement.
    if tete in (*LECTURES_SANS_CARTE, "cd", "ls", "echo") and not _rien_a_developper(morceau):
        return False
    if tete in LECTURES_SANS_CARTE:
        return _lecture_permise(tete, mots[1:], zones)
    if tete == "cd":
        # Confiné, sans quoi `cd /ailleurs && cat x` lirait hors du dossier ;
        # un argument, sans quoi `cd` seul mènerait au dossier personnel.
        return len(mots) == 2 and _chemin_confine(mots[1], zones)
    if tete == "echo":
        return True
    if tete in COMMANDES_SANS_ARGUMENT:
        return len(mots) == 1
    if tete in COMMANDES_SANS_CARTE:
        options_ok = all(not m.startswith("-") or re.fullmatch(r"-[a-zA-Z]+", m) for m in mots[1:])
        # Les noms que `ls` montre partent aussi chez le fournisseur : ses
        # chemins sont bornés comme ceux des lectures (N1).
        chemins = [m for m in mots[1:] if not m.startswith("-")]
        return options_ok and all(_chemin_confine(c, zones) for c in chemins)
    if tete == "git" and len(mots) >= 2 and mots[1] in _GIT_LECTURES:
        return _lecture_git_permise(_MOTS_BRUTS.findall(morceau)[2:], mots[2:])
    if tete == "git" and len(mots) >= 2 and mots[1] in GIT_SANS_CARTE:
        # Ce que bash développerait (`git add *`) choisit des fichiers que
        # personne n'a nommés (troisième relecture de #266).
        bruts = _MOTS_BRUTS.findall(morceau)
        return (len(bruts) == len(mots) and all(_mot_git_inerte(m) for m in bruts)
                and _arguments_git_permis(mots[1], mots[2:]))
    return False


def _sans_casse(motif: str) -> str:
    """Le motif de grep, insensible à la casse comme `_chemin_confine` :
    `*.key` devient `*.[kK][eE][yY]`, sans quoi `Server.KEY` serait lu."""
    return "".join(f"[{c.lower()}{c.upper()}]" if c.isalpha() else c for c in motif)


#: Ce que tout grep récursif d'une commande de la liste blanche saute : les
#: cachés (`.env`, `.git/`) et les noms secrets de `permissions`. `.[!/]*` et
#: non `.*` : grep applique l'exclusion aux chemins de la ligne de commande
#: aussi, et `.*` sauterait `.`, `.?*` sauterait `./src`.
_EXCLUSIONS_DU_GREP = " ".join(
    ["--exclude='.[!/]*'", "--exclude-dir='.[!/]*'"]
    + [f"--exclude='{_sans_casse(n)}'" for n in permissions._NOMS_SECRETS]
    + [f"--exclude='{_sans_casse(p)}*'" for p in permissions._PREFIXES_SECRETS]
    + [f"--exclude='*{_sans_casse(s)}'" for s in permissions._SUFFIXES_SECRETS])


def exclusions_du_grep(commande: str, zones=()) -> str:
    """La commande que le harnais lance : chaque `grep -r` y reçoit
    `_EXCLUSIONS_DU_GREP`, sans quoi il lirait `.env`, `.git/` et les clés
    du dossier. Seule une commande de la liste blanche est touchée : ailleurs
    le découpage, qui ignore les apostrophes, ne serait pas sûr."""
    if not commande_sans_carte(commande, zones):
        return commande
    parties = re.split(f"({_SEPARATEURS.pattern})", str(commande))
    for i in range(0, len(parties), 2):
        # Les redirections permises se lisent comme rien, où qu'elles soient :
        # `2>&1 grep -r` reste un grep récursif (relecture adverse de #266).
        mots = shlex.split(_REDIRECTIONS_PERMISES.sub(" ", parties[i]))
        if mots and mots[0] == "grep" and any(
                m == "--recursive" or (re.fullmatch(r"-[a-zA-Z]+", m) and "r" in m) for m in mots[1:]):
            parties[i] = re.sub(r"(?<!\S)grep(?=\s)", "grep " + _EXCLUSIONS_DU_GREP, parties[i], count=1)
    return "".join(parties)


def commande_sans_carte(commande: str, zones=()) -> bool:
    """Vrai si **chaque** morceau d'une commande (séparée par `;`, `&&`, `||`,
    `|` ou une fin de ligne) est sur la liste blanche, arguments compris. Un
    `&` seul (arrière-plan), une redirection, une substitution (`$(…)`, accent
    grave) ou un caractère de contrôle : non — la commande peut alors lancer
    autre chose que ce qu'elle montre."""
    # `2>/dev/null` et `2>&1` se lisent comme rien (N1) : ils n'écrivent ni
    # ne lisent ailleurs. Le harnais lance la commande telle quelle.
    texte = _REDIRECTIONS_PERMISES.sub(" ", str(commande or "")).strip()
    if not texte or _INTERDITS_DANS_UNE_COMMANDE.search(texte):
        return False
    # Une commande qui porte elle-même un secret reconnu (`echo sk-…`) se
    # demande : le masquage de la sortie ne couvre pas la commande, que le
    # fil et le fournisseur reçoivent telle quelle.
    if masquage.masquer(texte)[1]:
        return False
    if "&" in texte.replace("&&", ""):
        return False
    morceaux = [m.strip() for m in _SEPARATEURS.split(texte)]
    # git après un `cd` tourne dans un autre dépôt, dont la configuration
    # (filtres, textconv) n'a pas été contrôlée par le harnais : demandé.
    tetes = {(_MOTS_BRUTS.findall(m) or [""])[0] for m in morceaux}
    if "cd" in tetes and "git" in tetes:
        return False
    return all(m and _morceau_permis(m, zones) for m in morceaux)


#: Les commandes qui ouvrent un accès à une autre machine : demandées même à
#: un modèle **local** en autonome (décision de Kev, 2026-11-20). Liste unique.
COMMANDES_ACCES_DISTANT = ("ssh", "scp", "sftp", "rsync", "sshfs", "mosh",
                           "autossh", "sshuttle", "pssh", "ansible")
#: Le mot, suivi ou non d'un tiret (`ssh-copy-id`, `ansible-playbook`) ; et la
#: configuration qui fait lancer ssh à git (`core.sshCommand`, `GIT_SSH…`).
_ACCES_DISTANT = re.compile(r"(?<![\w.-])(" + "|".join(COMMANDES_ACCES_DISTANT) + r")(?![\w.])"
                            r"|(?i:sshcommand|\bgit_ssh)")


#: Pont `admin` : ce qu'une version « accès distant » lance sans carte. Une
#: **liste blanche** stricte (relecture de #280) — tout le reste se demande.
COMMANDES_ADMIN = ("ssh", "scp", "rsync")
#: Options admises, par commande : `{option: prend une valeur}`. Rien de ce
#: qui fait lancer un programme local (`-o`, `-F`, `-I`, `-S`, `-e`), ne
#: transfère l'agent (`-A`) ou ne fait sortir hors de la liste (`-J`, `-W`,
#: `-L`, `-R`, `-D`).
_OPTIONS_ADMIN = {
    "ssh": {"-p": True, "-l": True, "-t": False, "-T": False, "-v": False, "-q": False,
            "-C": False, "-4": False, "-6": False, "-n": False, "-x": False},
    "scp": {"-P": True, "-r": False, "-p": False, "-q": False, "-v": False, "-C": False,
            "-4": False, "-6": False},
    "rsync": {"-a": False, "-r": False, "-v": False, "-z": False, "-l": False, "-p": False,
              "-t": False, "-g": False, "-o": False, "-D": False, "-h": False, "-P": False,
              "-n": False, "-q": False, "-c": False, "-u": False, "-H": False,
              "--archive": False, "--verbose": False, "--compress": False, "--progress": False,
              "--partial": False, "--dry-run": False, "--checksum": False, "--update": False,
              "--human-readable": False, "--exclude": True, "--include": True},
}


def _chemin_local_sur(mot: str) -> bool:
    """Un chemin local d'un `scp`/`rsync` : relatif au dossier de travail,
    sans remonter (`..`) — les règles ordinaires jugent le reste."""
    return bool(mot) and not mot.startswith(("/", "~", "-")) and ".." not in mot.split("/")


def ssh_simple(commande: str, destinations=()) -> bool:
    """Vrai si la commande est un `ssh`/`scp`/`rsync` **nu** (ni chemin, ni
    `./ssh`), écrite — hors guillemets simples — avec les seuls caractères
    `[A-Za-z0-9 _.,:/@=+%-]` (rien que bash développe ou interprète : ni
    `"`, ni `~`, ni joker, ni accolade, ni `$`…), aux seules
    options admises, et dont la machine est l'une des `destinations` (alias
    ou hôte de `~/.ssh/config`). Pour `scp`/`rsync` : au moins un côté
    distant listé, les chemins locaux dans le dossier de travail.

    Une commande distante entre guillemets simples (`ssh h 'a; b'`) part sur
    la machine distante : la limite assumée du pont (décision n°4). Refusés à
    tort, mais sûrs (carte) : `scp h:~/f .`, `ssh h "df -h"`, un joker
    distant — les écrire entre guillemets simples."""
    # Ce que bash développe avant ssh — accolades, jokers, `~`, `$`… — ne se
    # filtre pas par liste noire (relecture n°3 de #280 : `{-oX,}` devenait
    # une option). Liste **blanche** : hors guillemets simples bien formés,
    # rien que des lettres, chiffres, espaces et `_.,:/@=+%-`.
    hors_simples = re.sub(r"'[^'\n]*'", "", commande)
    if not re.fullmatch(r"[A-Za-z0-9 _.,:/@=+%-]*", hors_simples):
        return False
    try:
        mots = shlex.split(commande)
    except ValueError:
        return False
    if not mots or mots[0] not in COMMANDES_ADMIN:
        return False
    outil, permises = mots[0], _OPTIONS_ADMIN[mots[0]]
    destinations = {d for d in destinations if d}
    arguments, attend = [], False
    for mot in mots[1:]:
        if attend:
            attend = False
            continue
        if arguments and outil == "ssh":
            # OpenSSH relance la lecture des options juste après la
            # destination (`ssh h -oProxyCommand=… cmd`, mesuré par `ssh -G`,
            # relecture n°2 de #280) ; elle s'arrête au premier mot qui n'en
            # est pas une. Le mot qui suit la destination ne commence donc
            # jamais par « - » ; ensuite, c'est la commande distante (n°4).
            if len(arguments) == 1 and mot.startswith("-"):
                return False
            arguments.append(mot)
            continue
        if mot.startswith("-"):
            nom = mot.split("=", 1)[0]
            if nom in permises:
                attend = permises[nom] and "=" not in mot
                continue
            # Un groupe d'options courtes (`-av`) : chaque lettre admise, sans valeur.
            if not nom.startswith("--") and all(f"-{c}" in permises and not permises[f"-{c}"]
                                                for c in nom[1:]):
                continue
            return False
        arguments.append(mot)
    if attend or not arguments:
        return False

    def hote(mot):
        return mot.split("@", 1)[-1]
    if outil == "ssh":
        return hote(arguments[0]) in destinations
    distants = [a for a in arguments if ":" in a]
    locaux = [a for a in arguments if ":" not in a]
    return (bool(distants) and all(hote(a.split(":", 1)[0]) in destinations for a in distants)
            and all(_chemin_local_sur(a) for a in locaux))


def acces_distant(commande: str) -> bool:
    """Vrai si l'une des `COMMANDES_ACCES_DISTANT` paraît comme un mot, n'importe
    où dans la commande (`bash -c "ssh …"`, `/usr/bin/ssh`, `env ssh` compris),
    ou si git est réglé pour lancer ssh. Détection **lexicale**, limites
    assumées (relecture de #259) :
    - faux positifs : le mot en argument (`git commit -m "fix ssh"`,
      `grep ssh`) pose une carte pour rien — préféré à une détection par
      position, que `bash -c` contourne ;
    - lui échappent : le mot recollé ou fabriqué (`s''sh`, `${S}h`, un glob,
      `base64 -d | sh`, `$(…)`), un outil qui lance ssh sans le nommer, git sur
      un dépôt distant en `git@hote:` ;
    - hors décision : `nc`, `curl`, `socat`… joignent aussi une autre machine,
      et le terminal du harnais n'est pas coupé du réseau."""
    return bool(_ACCES_DISTANT.search(str(commande or "")))


def decider(niveau: str, categorie: str, *, lecture_seule: bool, modele_local: bool,
            harnais: bool = False, commande: str = "", git_executant: bool = False,
            zones=(), sorties_assumees: bool = False, acces_admin: bool = False,
            destinations=()) -> str:
    """`accorder`, `demander` ou `refuser` pour cette catégorie à ce niveau.

    `harnais` (H4, décision de l'utilisateur 2026-11-15) : une commande qu'un
    modèle **distant** fait lancer par le harnais d'outils se demande toujours,
    sauf en Dangereux — le masquage ne reconnaît pas tout ce qu'une commande
    peut sortir. Un modèle **local** se voit demander les seules commandes
    d'accès à une autre machine (`acces_distant`, décision du 2026-11-20).
    `sorties_assumees` (2026-11-22) : le cran du même nom — posé sur une
    session Autonome par son mot écrit, valable en vigueur 2 heures — lit le
    tableau **Dangereux** : plus aucune carte ne se pose, hors ce qui se
    refuse toujours (les secrets ; le refus), ce qui se demande même en
    Dangereux (un MCP non déclaré ou à effet externe) et la lecture seule
    d'un agent, qui n'obtient toujours pas d'écriture d'office.
    `git_executant` : le dépôt déclare un filtre git qui exécute — pas de
    liste blanche, mais la commande reste lue pour l'accès distant.
    `zones` (N1) : où un chemin absolu d'une lecture sans carte peut tomber.
    Les agents ACP ne passent pas par là : rien ne change pour eux."""
    niveau = normaliser(niveau)
    cran = sorties_assumees and niveau == "autonome"
    if categorie == "refus":
        return REFUSER
    if categorie == "secret":
        return DEMANDER if niveau == "dangereux" and modele_local else REFUSER
    verdict = _TABLEAU["dangereux" if cran else niveau].get(categorie, DEMANDER)
    if lecture_seule and verdict == ACCORDER and categorie not in _LECTURES:
        return DEMANDER
    # Pont `admin` (2026-11-24, décision de l'utilisateur) : la version cochée
    # « accès distant » lance ssh/scp/rsync **sans carte** là où ses commandes
    # passent sans carte (Autonome) — une commande simple, rien d'enchaîné.
    # `acces_admin` vient de la version du tour, jamais de la demande.
    if acces_admin and harnais and categorie == "commande" and verdict == ACCORDER \
            and ssh_simple(commande, destinations):
        return ACCORDER
    if not cran:
        if harnais and categorie == "commande" and not modele_local and niveau != "dangereux" \
                and verdict == ACCORDER and (git_executant or not commande_sans_carte(commande, zones)):
            return DEMANDER
        if harnais and categorie == "commande" and modele_local and niveau != "dangereux" \
                and verdict == ACCORDER and acces_distant(commande):
            return DEMANDER
    return verdict


#: Le mot qui pose une session Autonome au cran « sorties assumées » : plus
#: aucune carte pendant deux heures, l'utilisateur ayant assumé que les
#: sorties partent chez le fournisseur. Les secrets restent refusés.
NOM_SORTIES_ASSUMEES = "sorties assumées"
CONFIRMATION_SORTIES_ASSUMEES = "sorties assumées"
#: Combien de secondes durent le cran.
DUREE_SORTIES_ASSUMEES = 2 * 3600

#: L'horloge du cran, remplaçable par les tests.
horloge = time.time


def expiration_des_sorties_assumees(maintenant: float | None = None) -> str:
    """L'échéance ISO (UTC) du cran posé à cet instant : deux heures plus tard."""
    t = horloge() if maintenant is None else maintenant
    return datetime.fromtimestamp(t + DUREE_SORTIES_ASSUMEES, timezone.utc).isoformat()


def sorties_assumees_en_vigueur(expiration, maintenant: float | None = None) -> bool:
    """Le cran dont c'est l'échéance vit-il encore ? Une échéance illisible ou
    vide ne vaut pas un cran : dans le doute, la carte se pose."""
    try:
        moment = datetime.fromisoformat(str(expiration or ""))
    except (TypeError, ValueError):
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment > datetime.fromtimestamp(horloge() if maintenant is None else maintenant,
                                            timezone.utc)


#: Le mot qu'il faut écrire pour passer une session en Dangereux.
CONFIRMATION_DANGEREUX = "dangereux"

_TAILNET = ipaddress.ip_network("100.64.0.0/10")


def adresse_locale(url: str) -> bool:
    """Le modèle derrière cette adresse tourne-t-il sur la machine ou le
    réseau privé ? Boucle, IP privée ou tailnet : oui. Un **nom** d'hôte
    (hors `localhost`) ne se juge pas sans le résoudre, et une adresse
    publique est distante : non. Dans le doute, distant — un secret ne doit
    pas sortir de la machine (§4 du contrat)."""
    try:
        hote = urlparse(url or "").hostname or ""
    except ValueError:
        return False
    if hote == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(hote)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or (ip.version == 4 and ip in _TAILNET)
