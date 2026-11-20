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
import shlex
import re
from urllib.parse import urlparse

from . import permissions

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


def _chemin_confine(chemin: str) -> bool:
    """Un chemin relatif qui reste dans le dossier de travail, sans élément
    caché ni nom de fichier secret (`permissions`, la même liste que `lire`)."""
    if not chemin or chemin.startswith(("/", "~", "-")):
        return False
    parties = [p for p in chemin.split("/") if p not in ("", ".")]
    if any(p == ".." or p.startswith(".") for p in parties):
        return False
    nom = parties[-1].lower() if parties else ""
    return not (nom in permissions._NOMS_SECRETS or nom.startswith(permissions._PREFIXES_SECRETS)
                or nom.endswith(permissions._SUFFIXES_SECRETS))


def _lecture_permise(tete: str, args: list[str]) -> bool:
    if tete == "find":
        i = 0
        while i < len(args) and not args[i].startswith("-") and args[i] not in ("(", "!"):
            if not _chemin_confine(args[i]):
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
    return all(_chemin_confine(p) for p in positionnels)


def _morceau_permis(morceau: str) -> bool:
    try:
        mots = shlex.split(morceau)
    except ValueError:
        return False
    if not mots or "=" in mots[0]:
        return False
    tete = mots[0]
    if (tete in LECTURES_SANS_CARTE or tete == "cd") and not _rien_a_developper(morceau):
        return False
    if tete in LECTURES_SANS_CARTE:
        return _lecture_permise(tete, mots[1:])
    if tete == "cd":
        # Confiné, sans quoi `cd /ailleurs && cat x` lirait hors du dossier ;
        # un argument, sans quoi `cd` seul mènerait au dossier personnel.
        return len(mots) == 2 and _chemin_confine(mots[1])
    if tete in COMMANDES_SANS_CARTE:
        return all(not m.startswith("-") or re.fullmatch(r"-[a-zA-Z]+", m) for m in mots[1:])
    if tete == "git" and len(mots) >= 2 and mots[1] in GIT_SANS_CARTE:
        return _arguments_git_permis(mots[1], mots[2:])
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


def exclusions_du_grep(commande: str) -> str:
    """La commande que le harnais lance : chaque `grep -r` y reçoit
    `_EXCLUSIONS_DU_GREP`, sans quoi il lirait `.env`, `.git/` et les clés
    du dossier. Seule une commande de la liste blanche est touchée : ailleurs
    le découpage, qui ignore les apostrophes, ne serait pas sûr."""
    if not commande_sans_carte(commande):
        return commande
    parties = re.split(f"({_SEPARATEURS.pattern})", str(commande))
    for i in range(0, len(parties), 2):
        mots = shlex.split(parties[i])
        if mots and mots[0] == "grep" and any(
                m == "--recursive" or (re.fullmatch(r"-[a-zA-Z]+", m) and "r" in m) for m in mots[1:]):
            parties[i] = re.sub(r"grep", "grep " + _EXCLUSIONS_DU_GREP, parties[i], count=1)
    return "".join(parties)


def commande_sans_carte(commande: str) -> bool:
    """Vrai si **chaque** morceau d'une commande (séparée par `;`, `&&`, `||`,
    `|` ou une fin de ligne) est sur la liste blanche, arguments compris. Un
    `&` seul (arrière-plan), une redirection, une substitution (`$(…)`, accent
    grave) ou un caractère de contrôle : non — la commande peut alors lancer
    autre chose que ce qu'elle montre."""
    texte = str(commande or "").strip()
    if not texte or _INTERDITS_DANS_UNE_COMMANDE.search(texte):
        return False
    if "&" in texte.replace("&&", ""):
        return False
    morceaux = [m.strip() for m in _SEPARATEURS.split(texte)]
    return all(m and _morceau_permis(m) for m in morceaux)


#: Les commandes qui ouvrent un accès à une autre machine : demandées même à
#: un modèle **local** en autonome (décision de Kev, 2026-11-20). Liste unique.
COMMANDES_ACCES_DISTANT = ("ssh", "scp", "sftp", "rsync", "sshfs", "mosh",
                           "autossh", "sshuttle", "pssh", "ansible")
#: Le mot, suivi ou non d'un tiret (`ssh-copy-id`, `ansible-playbook`) ; et la
#: configuration qui fait lancer ssh à git (`core.sshCommand`, `GIT_SSH…`).
_ACCES_DISTANT = re.compile(r"(?<![\w.-])(" + "|".join(COMMANDES_ACCES_DISTANT) + r")(?![\w.])"
                            r"|(?i:sshcommand|\bgit_ssh)")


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
            harnais: bool = False, commande: str = "", git_executant: bool = False) -> str:
    """`accorder`, `demander` ou `refuser` pour cette catégorie à ce niveau.

    `harnais` (H4, décision de l'utilisateur 2026-11-15) : une commande qu'un
    modèle **distant** fait lancer par le harnais d'outils se demande toujours,
    sauf en Dangereux — le masquage ne reconnaît pas tout ce qu'une commande
    peut sortir. Un modèle **local** se voit demander les seules commandes
    d'accès à une autre machine (`acces_distant`, décision du 2026-11-20).
    `git_executant` : le dépôt déclare un filtre git qui exécute — pas de
    liste blanche, mais la commande reste lue pour l'accès distant.
    Les agents ACP ne passent pas par là : rien ne change pour eux."""
    niveau = normaliser(niveau)
    if categorie == "refus":
        return REFUSER
    if categorie == "secret":
        return DEMANDER if niveau == "dangereux" and modele_local else REFUSER
    verdict = _TABLEAU[niveau].get(categorie, DEMANDER)
    if lecture_seule and verdict == ACCORDER and categorie not in _LECTURES:
        return DEMANDER
    if harnais and categorie == "commande" and not modele_local and niveau != "dangereux" \
            and verdict == ACCORDER and (git_executant or not commande_sans_carte(commande)):
        return DEMANDER
    if harnais and categorie == "commande" and modele_local and niveau != "dangereux" \
            and verdict == ACCORDER and acces_distant(commande):
        return DEMANDER
    return verdict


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
