"""Ce qu'un agent peut faire répéter chaque minute (« vérifie jusqu'à », US-141) : une
commande qui ne fait que lire.

Une liste blanche : ce qui n'est pas reconnu est refusé, une variable ou un script compris.
Ce n'est pas un mur : la commande passe aussi par l'accord et les murs d'une commande
ordinaire. Elle évite qu'un effet se répète mille fois. Rien n'est lancé ici.
"""
from __future__ import annotations

import re

from . import actions_importantes, lecture_distante

REFUS = ("Refusé : une vérification répétée ne peut que lire, et je ne reconnais pas celle-ci comme une simple lecture. "
         "Permis : test, grep, cat, pgrep, systemctl is-active, docker inspect, curl en GET, gh (pr, run, issue, release, "
         "repo : view, list, checks ; api en GET), git (log, merge-base, ls-remote…), une lecture par ssh, enchaînés par |, && "
         "ou ||, avec « ! » ou « timeout N » devant. Ni script, ni variable, ni $(…), ni écriture. Exemple : "
         "gh pr view 12 --json state -q .state | grep -qx MERGED. Rien n'est lancé.")

_URL = re.compile(r"https?://\S+")
#: Entières : une option longue abrégée n'y est pas. Vrai : elle prend une valeur.
_CURL = {**dict.fromkeys(("--fail", "--silent", "--show-error", "--location", "--head", "--insecure", "--compressed",
                          "--include", "--ipv4", "--ipv6"), False),
         **dict.fromkeys(("-m", "--max-time", "--connect-timeout", "-H", "--header", "-A", "--user-agent", "-w",
                          "--write-out", "-o", "--output"), True)}
_CURL_COURTES = re.compile(r"-[fsSLIki46]+")
_GH = {"pr": {"view", "list", "checks", "status", "diff"}, "run": {"view", "list"}, "issue": {"view", "list", "status"},
       "release": {"view", "list"}, "repo": {"view", "list"}, "workflow": {"view", "list"}}
#: Ni `-w` ni `--web` : l'une ouvre un navigateur, l'autre l'abrège.
_GH_OPTIONS = {**dict.fromkeys(("--comments", "--exit-status", "--log", "--log-failed", "--required", "--name-only"), False),
               **dict.fromkeys(("-R", "--repo", "--json", "-q", "--jq", "-t", "--template", "-L", "--limit", "-s", "--state",
                                "-b", "--branch", "-B", "--base", "-H", "--head", "-c", "--commit", "--workflow", "--job",
                                "--attempt", "--event", "--status", "--author", "--label", "--search"), True)}
_GH_API = {"--paginate": False, "--slurp": False, "-i": False, "--include": False,
           "-q": True, "--jq": True, "-t": True, "--template": True, "-H": True, "--header": True}
#: Ni `status`, ni `diff`, ni `describe` : ils peuvent réécrire l'index du dépôt.
_GIT = {"log", "show", "rev-parse", "rev-list", "merge-base", "ls-remote", "ls-files", "cat-file"}
#: Écrire un fichier ou lancer un programme, abréviations comprises.
_GIT_AGIT = ("--ou", "--ext", "--exe", "--up", "-O")


def _lire_options(textes, connues) -> tuple[list, list] | None:
    """`(valeurs par option, arguments)`, ou `None` si une option n'est pas connue."""
    valeurs, arguments, k = [], [], 0
    while k < len(textes):
        texte = textes[k]
        k += 1
        if not texte.startswith("-"):
            arguments.append(texte)
            continue
        nom, egal, valeur = texte.partition("=") if texte.startswith("--") else (texte, "", "")
        if nom not in connues or (egal and not connues[nom]):
            return None
        if connues[nom] and not egal:
            if k >= len(textes):
                return None
            valeur, k = textes[k], k + 1
        valeurs.append((nom, valeur))
    return valeurs, arguments


def _curl(reste) -> bool:
    vu = _lire_options([t for t in reste if not _CURL_COURTES.fullmatch(t)], _CURL)
    if vu is None:
        return False
    for nom, valeur in vu[0]:
        if nom in ("-o", "--output"):
            if valeur != "/dev/null":
                return False
        elif valeur.startswith("@") or "%output" in valeur:  # un fichier lu, ou écrit
            return False
    return bool(vu[1]) and all(_URL.fullmatch(a) for a in vu[1])


def _gh(reste) -> bool:
    if reste[:1] == ["api"]:
        vu = _lire_options(reste[1:], _GH_API)
        return vu is not None and len(vu[1]) == 1
    return len(reste) > 1 and reste[1] in _GH.get(reste[0], ()) and _lire_options(reste[2:], _GH_OPTIONS) is not None


def _git(reste) -> bool:
    if reste[:1] == ["-C"]:
        reste = reste[2:]
    return bool(reste) and reste[0] in _GIT and not any(t.startswith(_GIT_AGIT) or "::" in t for t in reste[1:])


def _lit(mots) -> bool:
    """Les lectures d'ici, en plus de celles d'une autre machine (`lecture_distante`)."""
    textes = [m.texte for m in mots]
    if textes[0] == "!":
        mots = mots[1:]
    elif textes[0] == "timeout" and len(textes) > 1 and re.fullmatch(r"\d+[smh]?", textes[1]):
        mots = mots[2:]
    elif textes[0] == "ssh":
        vu = lecture_distante.destination(mots[1:])
        return vu is not None and lecture_distante.lit_seulement(vu[2], _decouper, _service) is not None
    else:
        juge = {"curl": _curl, "gh": _gh, "git": _git}.get(textes[0])
        return juge is not None and juge(textes[1:])
    return bool(mots) and (lecture_distante.commande_lit([m.texte for m in mots], _service) or _lit(mots))


def _decouper(texte: str):
    return actions_importantes._Lecteur(texte, {})


_service = actions_importantes._Juge._service_lit


def sans_effet(commande: str) -> bool:
    if len(commande) > actions_importantes.LONGUEUR:
        return False
    return lecture_distante.lit_seulement(commande, _decouper, _service, aussi=_lit) is not None
