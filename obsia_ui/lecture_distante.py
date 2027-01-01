"""Consulter une autre machine (P2 des permissions en trois niveaux, US-133).

Une carte d'accès par machine et par conversation, puis les lectures passent ;
chaque modification garde la sienne. Ce module dit ce qui est une **simple
lecture** : un `ssh` nu dont la commande distante n'enchaîne que des commandes
de cette liste, avec des options qui ne savent ni écrire ni lancer autre chose.

C'est une liste blanche : tout ce qui n'est pas reconnu compte comme une
modification, donc une carte. `sudo`, `scp` et `rsync` n'en sont pas.

Il ne lance rien et n'ouvre que `~/.ssh/config`, pour reconnaître une même
machine sous deux noms.
"""
from __future__ import annotations

import fnmatch
import re

from . import secrets_distants, ssh_admin

#: Lue à chaque jugement ; remplaçable par les épreuves.
CONFIG_SSH = ssh_admin.CONFIG_SSH

_HOTE = re.compile(r"(?:[A-Za-z0-9._-]+@)?([A-Za-z0-9_][A-Za-z0-9._:-]*)")
_OPTIONS_SSH = re.compile(r"-[tTvqCnx46]+")
#: Les seuls réglages `-o` admis : aucun ne lance de programme ni ne relaie.
_REGLAGE_SSH = re.compile(r"(ConnectTimeout|ServerAliveInterval|ServerAliveCountMax)=\d+|BatchMode=(yes|no)"
                          r"|LogLevel=[A-Z0-9]+", re.IGNORECASE)

#: Ni option qui écrive, ni option qui lance : leurs arguments sont libres.
_LIBRES = {"cat", "head", "tail", "wc", "ls", "stat", "df", "du", "free", "uptime", "uname", "whoami", "id", "pwd",
           "echo", "printf", "lsblk", "lscpu", "lsusb", "lspci", "ps", "pgrep", "grep", "egrep", "fgrep", "zcat", "cut",
           "tr", "nl", "tac", "basename", "dirname", "readlink", "realpath", "md5sum", "sha256sum", "which", "test", "[",
           "true", "cd", "nproc", "vmstat", "iostat", "findmnt", "getent", "jq", "diff", "cmp", "sleep", "pveversion"}
#: Celles dont la première partie dit si elles lisent.
_SOUS_COMMANDES = {"zpool": {"status", "list", "get", "iostat"}, "zfs": {"list", "get"},
                   "pvesm": {"status", "list"}, "pvecm": {"status", "nodes"}}
#: Les options admises, quand d'autres écrivent ou lancent. Entières : une option
#: longue abrégée (`--outp`) n'y est pas.
_OPTIONS = {
    "sort": re.compile(r"-[bdfghiMnRrsuVcCz]*([kt].*)?"),
    "uniq": re.compile(r"-[cdiuDz]+"),
    "hostname": re.compile(r"-[IfsdiA]+"),
    "ss": re.compile(r"-[tulnparHsemo460wx]+"),
    "dmesg": re.compile(r"-[THxkuLPw]+|--(since|until|level)=.*"),
    "journalctl": re.compile(r"-[^-].*|--(since|until|no-pager|unit|user-unit|lines|output|priority|boot|grep|reverse|follow|"
                             r"user|system|dmesg|disk-usage|list-boots|identifier|no-hostname|utc|quiet|all|catalog|full)(=.*)?"),
    "dpkg": re.compile(r"-[lLsS]"),
    "sed": re.compile(r"-[nErz]+"),
    "awk": re.compile(r"-[Fv].*"),
}
_SED = re.compile(r"(\d+|\$)(,(\d+|\$))?p|s([/|#,])((?!\4).)*\4((?!\4).)*\4[gi0-9]*")
_AWK_AGIT = re.compile(r"system|getline|close|fflush|[|>@]")
_IP_OBJETS = {"a", "addr", "address", "l", "link", "r", "route", "ru", "rule", "n", "neigh", "neighbour"}
_FIND_AGIT = ("-delete", "-exec", "-ok", "-fprint", "-fls", "-files0-from")
_OPTIONS_AVANT = {"--user", "--system", "--no-pager", "--no-legend", "--all", "-a", "--failed"}
_FICHIER_COMPOSE = {"-f", "-p", "--file", "--project-name"}
_COQUILLES = ("bash", "sh")
#: Au-delà, un shell dans un shell ne se lit plus.
PROFONDEUR = 3
_SERVICES = ("systemctl", "docker", "podman", "kubectl", "tailscale", "virsh", "qm", "pct", "pvesh")


# --- la ligne ssh ------------------------------------------------------------

def destination(mots) -> tuple[str, str, str] | None:
    """`(hôte, port, commande distante)` d'un `ssh` nu, ou `None`.

    Rien que bash développe ici (accolade, joker, variable) : la ligne lue ne
    serait pas celle que ssh reçoit. Rien non plus qui lance un programme local,
    relaie ou transfère l'agent."""
    if any(m.opaque or m.developpe for m in mots):
        return None
    textes, k, port = [m.texte for m in mots], 0, ""
    while k < len(textes) and textes[k].startswith("-"):
        option, valeur = textes[k][:2], textes[k][2:]
        k += 1
        if option in ("-p", "-l", "-o"):
            if not valeur:
                if k >= len(textes):
                    return None
                valeur, k = textes[k], k + 1
            if option == "-p":
                if not valeur.isdigit():
                    return None
                port = port or valeur  # comme ssh : le premier gagne
            elif option == "-o" and not _REGLAGE_SSH.fullmatch(valeur):
                return None
        elif not _OPTIONS_SSH.fullmatch(option + valeur):
            return None
    # ssh relit des options juste après la machine : `ssh h -oProxyCommand=…`.
    if k + 1 >= len(textes) or textes[k + 1].startswith("-"):
        return None
    hote = _HOTE.fullmatch(textes[k])
    return (hote.group(1), port, " ".join(textes[k + 1:])) if hote else None


def machine(hote: str, port: str, blocs) -> str:
    """Le nom qui identifie la machine : son adresse dans la configuration ssh,
    avec le port s'il n'est pas 22. Un nom inconnu reste lui-même."""
    adresse = ""
    for bloc in blocs:
        motifs = bloc["alias"].split()
        if not any(fnmatch.fnmatchcase(hote, m) for m in motifs) \
                or any(m.startswith("!") and fnmatch.fnmatchcase(hote, m[1:]) for m in motifs):
            continue
        adresse = adresse or bloc["hostname"].replace("%h", hote)
        if not port and bloc["port"] != "22":
            port = bloc["port"]
    nom = (adresse or hote).lower().rstrip(".")
    return nom if port in ("", "22") else f"{nom}:{port}"


def blocs() -> list[dict]:
    return ssh_admin.lire_config(CONFIG_SSH)


# --- la commande distante ----------------------------------------------------

def _options_admises(nom: str, textes) -> bool:
    return all(_OPTIONS[nom].fullmatch(t) for t in textes if t.startswith("-") and len(t) > 1)


def _date(textes) -> bool:
    k = 0
    while k < len(textes):
        t = textes[k]
        if t in ("-d", "-r"):
            k += 1
        elif not re.fullmatch(r"\+.*|-u|-R|-I[a-z]*|--(date|iso-8601)=.*|--iso-8601", t, re.DOTALL):
            return False
        k += 1
    return True


def _awk(textes) -> bool:
    k = 0
    while k < len(textes) and textes[k].startswith("-"):
        if not _OPTIONS["awk"].fullmatch(textes[k]):
            return False
        k += 2 if len(textes[k]) == 2 else 1
    return k < len(textes) and not _AWK_AGIT.search(textes[k])


def _ip(textes) -> bool:
    k = 0
    while k < len(textes) and re.fullmatch(r"-(br|brief|c|4|6|s|j|d|o|p)", textes[k]):
        k += 1
    suite = textes[k:]
    return bool(suite) and suite[0] in _IP_OBJETS and (len(suite) == 1 or suite[1] in ("show", "list", "ls", "get"))


def _service(nom: str, textes, est_une_lecture) -> bool:
    """Les services que `actions_importantes` sait déjà lire, en plus strict : une
    option inconnue avant la sous-commande pourrait en cacher une autre."""
    k = 0
    if nom in ("docker", "podman") and textes[:1] == ["compose"]:
        k = 1
        while k + 1 < len(textes) and textes[k] in _FICHIER_COMPOSE:
            k += 2
    while k < len(textes) and textes[k] in _OPTIONS_AVANT:
        k += 1
    if k >= len(textes):
        return "--failed" in textes
    if textes[k].startswith("-") or "build" in textes or any("secret" in t for t in textes if nom == "kubectl"):
        return False
    return est_une_lecture(nom, textes)


def commande_lit(textes, est_une_lecture) -> bool:
    nom, reste = textes[0], textes[1:]
    positionnels = [t for t in reste if not t.startswith("-")]
    if nom in _LIBRES:
        return True
    if nom in _SOUS_COMMANDES:
        return bool(reste) and reste[0] in _SOUS_COMMANDES[nom]
    if nom in _SERVICES:
        return _service(nom, reste, est_une_lecture)
    if nom == "find":
        return not any(t.startswith(_FIND_AGIT) for t in reste)
    if nom == "awk":
        return _awk(reste)
    if nom == "date":
        return _date(reste)
    if nom == "ip":
        return _ip(reste)
    if nom == "top":
        return any(re.fullmatch(r"-[cH]*b[cH]*(n\d*)?", t) for t in reste) \
            and all(re.fullmatch(r"-[bcH]*(n\d*)?|\d+", t) for t in reste)
    if nom == "crontab":
        return reste == ["-l"]
    if nom == "mount":
        return not reste
    if nom not in _OPTIONS or not _options_admises(nom, reste):
        return False
    if nom == "sed":
        return bool(positionnels) and bool(_SED.fullmatch(positionnels[0]))
    if nom == "uniq":  # le second fichier est celui qu'elle écrit
        return len(positionnels) < 2
    return nom != "hostname" or not positionnels


def lit_seulement(texte: str, decouper, est_une_lecture, entree: str | None = None, profondeur: int = 0,
                  coquille: secrets_distants.Coquille | None = None, aussi=lambda mots: False):
    """Les commandes `(mots, fichiers lus, shell)` d'un texte distant si toutes ne font que
    lire, sinon `None`. `decouper` rend un lecteur du texte (`actions_importantes`) ;
    `est_une_lecture(nom, textes)` juge un service ; `entree` est ce que le premier
    shell reçoit (`bash -s <<'E'`) ; `aussi(mots)` admet d'autres lectures que cette liste."""
    if profondeur > PROFONDEUR:
        return None
    lecteur, lues, commandes = decouper(texte), [], []
    lecteur.coquille = coquille
    for commande in lecteur.commandes():
        # Une variable, une accolade, un joker en tête : ce qui se lit ici n'est pas ce
        # que la machine lancera.
        if commande.entrees or lecteur.heredocs or not commande.mots \
                or any(m.opaque or "{" in m.developpe or "$" in m.developpe
                       or (m.developpe and m.texte[:1] in ("*", "?", "["))
                       for m in [*commande.mots, *commande.lus, *commande.ecrits]) \
                or any(m.texte != "/dev/null" for m in commande.ecrits):
            return None
        commandes.append(commande)
    # Une substitution, ou ce que le découpage a sauté.
    if lecteur.substitutions or lecteur.saute or not commandes:
        return None
    # Une entrée ne se lit que si un shell, seul, la reçoit.
    if entree is not None and (len(commandes) > 1 or commandes[0].lus
                               or commandes[0].mots[0].texte not in _COQUILLES):
        return None
    for commande in commandes:
        textes = [m.texte for m in commande.mots]
        if textes[0] in _COQUILLES:
            if len(textes) == 3 and textes[1] in ("-c", "-lc") and entree is None:
                interne = textes[2]
            elif textes[1:] in ([], ["-s"]) and entree is not None:
                interne = entree
            else:
                return None
            # Ce shell part du dossier du sien, et n'y change rien.
            dedans = lit_seulement(interne, decouper, est_une_lecture, None, profondeur + 1,
                                   secrets_distants.Coquille(commande.coquille), aussi)
            if dedans is None:
                return None
            lues += dedans
            continue
        if not commande_lit(textes, est_une_lecture) and not aussi(commande.mots):
            return None
        lues.append((commande.mots, commande.lus, commande.coquille))
    return lues
