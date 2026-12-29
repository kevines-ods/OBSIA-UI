"""Les actions importantes : ce qui, en Autonome, demande encore une carte (P1, 2026-12-27).

La liste est celle du cadrage (« Les permissions en trois niveaux ») : supprimer
hors du worktree ou sans retour possible, forcer un push, fusionner ou publier,
agir sur une autre machine ou un service, écrire hors zone, envoyer à
l'extérieur. S'y ajoute ce qui touche un secret : le lire, ou l'écrire en clair
dans la commande, que le fil et le fournisseur reçoivent telle quelle.

`juger` lit la commande comme bash la découpe (guillemets, enchaînements,
substitutions, heredocs, enveloppes comme `env` ou `bash -c`) et rend le type et
la raison, ou `None`. Rien n'est lancé.

Ce n'est pas un mur : une commande non reconnue passe, c'est la règle. Un script,
un alias, `python -c`, `echo … | sh` ou un push nu depuis la branche principale
ne se voient pas. Ce que l'agent peut atteindre se borne ailleurs (bac,
utilisateur Linux, accès par dossier).
"""

from __future__ import annotations

import fnmatch
import os
import re
import tempfile
from dataclasses import dataclass, field
from urllib.parse import urlparse

from . import lecture_distante, masquage, permissions, secrets_distants

SUPPRESSION, PUSH_FORCE, PUBLICATION = "suppression", "push_force", "publication"
AUTRE_MACHINE, HORS_ZONE, ENVOI = "autre_machine", "hors_zone", "envoi"
SECRET, ILLISIBLE = "secret", "illisible"

#: Au-delà, une commande imbriquée ne se lit plus : elle se demande.
PROFONDEUR = 12
#: Au-delà, en caractères, une commande ne se lit plus : elle se demande.
LONGUEUR = 200_000
#: Combien de liens posés par une même commande se suivent ; au-delà, elle se demande.
LIENS = 50
#: Au-delà, en caractères, un `mktemp` ne se situe plus : ce qu'il rend est inconnu.
MKTEMP = 500
#: Combien de raisons la carte montre au plus.
RAISONS = 3
#: Où se cherche un secret écrit en clair, en caractères. Par tranches de 2000 qui
#: se recouvrent : `masquage` ralentit au carré sur un long mot sans espace.
_SECRET_CHERCHE = 20_000
#: Ce qui peut arriver si la personne accepte, par type : la carte le dit sous la raison.
CONSEQUENCES = {
    SUPPRESSION: "Ce qui est supprimé peut être perdu pour de bon.",
    PUSH_FORCE: "L'historique en ligne est remplacé : du travail peut être perdu.",
    PUBLICATION: "Le résultat sera visible par d'autres, ou entrera dans la version principale.",
    AUTRE_MACHINE: "Un service ou une machine peut changer ou s'arrêter.",
    HORS_ZONE: "Un fichier hors du dossier de travail de l'agent sera modifié.",
    ENVOI: "Des données partent hors de cette machine.",
    SECRET: "Un mot de passe ou une clé peut s'afficher dans le fil et partir chez le fournisseur du modèle.",
    ILLISIBLE: "Je n'ai pas pu tout vérifier : ouvrez la commande avant d'accepter.",
}
#: Tient la place d'une valeur inconnue dans un texte à relire (`sh -c "cd $D/a"`) :
#: sans elle, `$D/a` se relirait `/a`. Aucune vraie commande ne porte ce caractère.
_INCONNU = "\x00"
BRANCHES_PRINCIPALES = ("main", "master")
#: Les dossiers jetables : ceux du système, et celui où les agents rangent leurs essais
#: (accord de l'utilisateur, 2026-12-27). Y écrire et y supprimer est toujours libre.
BROUILLONS = ("/tmp", "/var/tmp", tempfile.gettempdir(), os.path.expanduser("~/.cache/obsia-essais"))


class _TropImbriquee(Exception):
    """La commande dépasse `PROFONDEUR` niveaux."""


@dataclass
class _Mot:
    texte: str
    #: Une partie dépend de l'exécution (variable inconnue, substitution).
    opaque: bool = False
    #: Pour un mot opaque : ce qui est connu avant sa première partie inconnue.
    debut: str = ""
    #: Ce que bash développerait encore dans ce mot, hors guillemets : `{`, `*`, `?`, `[`, `$'`.
    developpe: str = ""
    #: Le même texte, `_INCONNU` à la place de chaque partie inconnue.
    marque: str = ""
    #: Porte une valeur déjà inconnue du shell qui lance ce texte.
    herite: bool = False

    def a_relire(self) -> str:
        return self.marque or (self.debut + _INCONNU + self.texte.removeprefix(self.debut) if self.opaque else self.texte)


class _Entree(str):
    """Ce qu'une commande reçoit en entrée ; `sur` : bash n'y développe rien ici."""
    sur = False


def _entree(texte: str, sur: bool) -> _Entree:
    entree = _Entree(texte)
    entree.sur = sur
    return entree


#: Ce que bash garde tel quel, où qu'il soit dans un mot.
_ORDINAIRES = re.compile(r"[A-Za-z0-9_./,:@%+-]*")


@dataclass
class _Commande:
    mots: list = field(default_factory=list)
    ecrits: list = field(default_factory=list)   # cibles de `>`, `>>`, `&>`…
    lus: list = field(default_factory=list)      # cibles de `<`
    entrees: list = field(default_factory=list)  # heredocs et `<<<`
    #: Le sous-shell `( … )` où elle tourne ; `None` : le shell lui-même.
    coquille: secrets_distants.Coquille | None = None


# --- lire la commande --------------------------------------------------------

def _fin_de_substitution(s: str, i: int) -> int:
    """L'indice de la parenthèse qui ferme celle ouverte juste avant `i`."""
    profondeur, n = 1, len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            i += 1
        elif c == "'":
            fin = s.find("'", i + 1)
            i = n if fin < 0 else fin
        elif c == '"':
            i += 1
            while i < n and s[i] != '"':
                i += 2 if s[i] == "\\" else 1
        elif c == "(":
            profondeur += 1
        elif c == ")":
            profondeur -= 1
            if not profondeur:
                return i
        i += 1
    return n


def _fin_du_backtick(s: str, i: int) -> int:
    while i < len(s) and s[i] != "`":
        i += 2 if s[i] == "\\" else 1
    return min(i, len(s))


_NOM = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_AFFECTATION = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")


class _Lecteur:
    """Découpe un texte en commandes simples, dans l'ordre. Les substitutions
    rencontrées s'ajoutent à `substitutions`, à juger à leur tour."""

    def __init__(self, texte: str, variables: dict):
        self.s, self.i, self.n = texte, 0, len(texte)
        self.variables = variables
        self.substitutions: list[str] = []
        #: Un `((` resté ouvert jusqu'au bout : inutile de chercher la fin des suivants.
        self.calcul_ouvert = False
        #: Une partie a été sautée sans être lue : `((…))`, `[[…]]`.
        self.saute = False
        #: Le shell qui lance ce texte, s'il est lui-même dans un autre.
        self.coquille: secrets_distants.Coquille | None = None
        self.heredocs: list = []  # (commande, délimiteur, développé, tabulations)

    def _dollar(self) -> _Mot:
        """Ce qui suit un `$` ; avance après lui."""
        s, i = self.s, self.i + 1
        if s.startswith("((", i):
            self.i = min(_fin_de_substitution(s, i + 1) + 1, self.n)
            return _Mot("", True)
        if s.startswith("(", i):
            fin = _fin_de_substitution(s, i + 1)
            self.i = min(fin + 1, self.n)
            return self._substituer(s[i + 1:fin])
        if s.startswith("{", i):
            fin = s.find("}", i)
            fin = self.n if fin < 0 else fin
            nom, self.i = s[i + 1:fin], min(fin + 1, self.n)
        else:
            trouve = _NOM.match(s, i)
            if not trouve:
                # `$!`, `$?`, `$1` : un caractère, inconnu ; un `$` seul reste lui.
                special = i < self.n and s[i] in "!?$#@*-0123456789"
                self.i = i + 1 if special else i
                return _Mot("", True) if special else _Mot("$", developpe="$")
            nom, self.i = trouve.group(), trouve.end()
        return self.variables.get(nom) or _Mot("", True)

    def _substituer(self, texte: str) -> _Mot:
        """Une substitution : à juger à son tour. `mktemp` rend un chemin neuf, qui se situe."""
        self.substitutions.append(texte)
        if BROUILLONS and len(texte) <= MKTEMP and re.match(r"\s*mktemp(\s|$)", texte):
            return self._mktemp(texte) or _Mot("", True)
        return _Mot("", True)

    def _mktemp(self, texte: str) -> _Mot | None:
        """Le chemin que rend ce `mktemp`, ses X tels quels ; `None` s'il ne se sait
        pas, ou si `mktemp` échouerait : la variable serait vide, et `$D/*` la racine."""
        commandes = list(_Lecteur(texte, self.variables).commandes())
        if len(commandes) != 1 or any(m.opaque or m.developpe for m in commandes[0].mots):
            return None
        mots, modeles = [m.texte for m in commandes[0].mots[1:]], []
        dossier, temporaire, suffixe = None, False, ""
        while mots:
            mot = mots.pop(0)
            if groupe := re.fullmatch(r"-[dqut]*(p?)(.*)", mot):
                if not groupe[1] and groupe[2]:
                    if mot.startswith("--tmpdir"):
                        dossier, temporaire = mot.partition("=")[2] or dossier, True
                    elif mot.startswith("--suffix="):
                        suffixe = mot.partition("=")[2]
                    elif mot not in ("--directory", "--quiet", "--dry-run"):
                        return None
                elif groupe[1]:
                    dossier = groupe[2] or (mots.pop(0) if mots else "")
                temporaire = temporaire or bool(re.match(r"-[dqu]*t", mot))
            else:
                modeles.append(mot)
        if len(modeles) > 1 or (modeles and "XXX" not in modeles[0]):
            return None
        nom = (modeles[0] if modeles else "mktemp") + suffixe
        # Ce que `mktemp` refuse : une barre dans le suffixe, ou dans un modèle à ranger ailleurs.
        if "/" in suffixe or ("/" in nom and temporaire) or (dossier and os.path.isabs(nom)):
            return None
        if dossier is None and (temporaire or not modeles):
            defaut = self.variables.get("TMPDIR", _Mot(BROUILLONS[0]))
            if defaut is None or defaut.opaque:
                return None
            dossier = defaut.texte or BROUILLONS[0]
        chemin = os.path.join(dossier or "", nom)
        # Un chemin relatif dépend du dossier courant, que cette lecture ne connaît pas.
        return _Mot(chemin) if os.path.isabs(chemin) and os.path.isdir(os.path.dirname(chemin)) else None

    def _mot(self) -> _Mot:
        s, morceaux, debut, developpe = self.s, [], self.i, ""

        def developper() -> None:
            nonlocal developpe
            valeur = self._developper()
            developpe += valeur.developpe
            morceaux.append(valeur.a_relire())
        while self.i < self.n:
            c = s[self.i]
            if c in " \t\n;|&()<>":
                break
            if c == "\\":
                if self.i + 1 < self.n and s[self.i + 1] != "\n":
                    morceaux.append(s[self.i + 1])
                self.i += 2
            elif c == "'":
                fin = s.find("'", self.i + 1)
                fin = self.n if fin < 0 else fin
                morceaux.append(s[self.i + 1:fin])
                self.i = fin + 1
            elif c == '"':
                self.i += 1
                while self.i < self.n and s[self.i] != '"':
                    if s[self.i] == "\\" and self.i + 1 < self.n:
                        suivant = s[self.i + 1]
                        morceaux.append("" if suivant == "\n" else suivant if suivant in '$`"\\' else "\\" + suivant)
                        self.i += 2
                    elif s[self.i] in "$`":
                        developper()
                    else:
                        fin = self.i + 1  # toujours un caractère : une barre finale n'en protège aucun
                        while fin < self.n and s[fin] not in '"\\$`':
                            fin += 1
                        morceaux.append(s[self.i:fin])
                        self.i = fin
                self.i += 1
            elif c in "$`":
                developper()
            elif c == "~" and (self.i == debut or _AFFECTATION.fullmatch(s[debut:self.i])):
                self.i += 1
                if self.i >= self.n or s[self.i] in "/ \t\n;|&()<>":
                    morceaux.append(os.path.expanduser("~"))
                else:
                    morceaux.append("~")
            else:
                if c in "{*?[" and c not in developpe:
                    developpe += c
                # Une suite de caractères ordinaires se prend d'un bloc.
                fin = _ORDINAIRES.match(s, self.i + 1).end()
                morceaux.append(s[self.i:fin])
                self.i = fin
        self.i = min(self.i, self.n)
        marque = "".join(morceaux)
        if _INCONNU not in marque:
            return _Mot(marque, developpe=developpe)
        return _Mot(marque.replace(_INCONNU, ""), True, marque.partition(_INCONNU)[0], developpe, marque,
                    herite=_INCONNU in s[debut:self.i])

    def _developper(self) -> _Mot:
        if self.s[self.i] == "$":
            return self._dollar()
        fin = _fin_du_backtick(self.s, self.i + 1)
        texte = self.s[self.i + 1:fin].replace("\\`", "`")
        self.i = min(fin + 1, self.n)
        return self._substituer(texte)

    def _blancs(self) -> None:
        while self.i < self.n:
            if self.s[self.i] in " \t":
                self.i += 1
            elif self.s.startswith("\\\n", self.i):
                self.i += 2
            else:
                return

    def _corps_des_heredocs(self) -> None:
        """Après une fin de ligne : les corps annoncés, dans l'ordre."""
        for commande, delimiteur, developpe, tabulations in self.heredocs:
            lignes = []
            while self.i < self.n:
                fin = self.s.find("\n", self.i)
                fin = self.n if fin < 0 else fin
                ligne, self.i = self.s[self.i:fin], min(fin + 1, self.n)
                ligne = ligne.lstrip("\t") if tabulations else ligne
                if ligne.replace(_INCONNU, "") == delimiteur:
                    break
                lignes.append(ligne)
            corps = "\n".join(lignes)
            commande.entrees.append(_entree(corps, not developpe or not re.search(r"[$`\\]", corps)))
            if developpe and ("$(" in corps or "`" in corps):
                interne = _Lecteur(corps, self.variables)
                while interne.i < interne.n:
                    if corps[interne.i] == "\\":
                        interne.i += 2
                    elif corps[interne.i] in "$`":
                        interne._developper()
                    else:
                        interne.i += 1
                self.substitutions += interne.substitutions
        self.heredocs = []

    def _redirection(self, commande: _Commande) -> None:
        s = self.s
        operateur = re.compile(r"&>>|&>|<<<|<<-|<<|<>|>>|>\||>&|<&|>|<").match(s, self.i).group()
        self.i += len(operateur)
        if operateur in (">", "<") and s.startswith("(", self.i):  # `<(…)`, `>(…)`
            fin = _fin_de_substitution(s, self.i + 1)
            self.substitutions.append(s[self.i + 1:fin])
            self.i = min(fin + 1, self.n)
            commande.mots.append(_Mot("", True))
            return
        self._blancs()
        debut = self.i
        mot = self._mot()
        if operateur in ("<<", "<<-"):
            brut = s[debut:self.i]
            self.heredocs.append((commande, mot.texte, not re.search(r"['\"\\]", brut), operateur == "<<-"))
        elif operateur == "<<<":
            commande.entrees.append(_entree(mot.a_relire(), not (mot.opaque or mot.developpe)))
        elif operateur in (">&", "<&") and re.fullmatch(r"\d*-?", mot.texte):
            return
        elif operateur == "<":
            commande.lus.append(mot)
        else:
            commande.ecrits.append(mot)

    def commandes(self):
        s, coquille = self.s, self.coquille
        commande = _Commande(coquille=coquille)
        while self.i < self.n:
            self._blancs()
            if self.i >= self.n:
                break
            c = s[self.i]
            if c == "#":
                fin = s.find("\n", self.i)
                self.i = self.n if fin < 0 else fin
            elif c in ";|()\n" or (c == "&" and not s.startswith("&>", self.i)):
                if c == "(" and s.startswith("((", self.i) and not commande.mots and not self.calcul_ouvert:
                    fin = _fin_de_substitution(s, self.i + 1)
                    if fin < self.n:  # `((i > 5))` : un calcul, pas une commande
                        self.i, self.saute = fin + 1, True
                        continue
                    self.calcul_ouvert = True
                self.i += 1
                if commande.mots or commande.ecrits or commande.lus:
                    if c == "\n":
                        self._corps_des_heredocs()
                    elif self.heredocs:
                        # Le corps n'arrive qu'à la fin de la ligne : on l'y lit maintenant.
                        ici = self.i
                        fin = s.find("\n", ici)
                        if fin >= 0:
                            self.i = fin + 1
                            self._corps_des_heredocs()
                            s = self.s = s[:ici] + s[ici:fin] + "\n" + s[self.i:]
                            self.n, self.i = len(s), ici
                    yield commande
                    commande = _Commande()
                if c == "(":
                    coquille = secrets_distants.Coquille(coquille)
                elif c == ")" and coquille is not self.coquille:
                    coquille = coquille.parent
                commande.coquille = coquille
            elif c in "<>" or c == "&":
                self._redirection(commande)
            else:
                debut = self.i
                mot = self._mot()
                if self.i == debut:  # rien n'avance : on saute le caractère
                    self.i += 1
                    continue
                if mot.texte == "[[" and not commande.mots:
                    fin = s.find("]]", self.i)
                    self.i, self.saute = self.n if fin < 0 else fin + 2, True
                    continue
                if self.i < self.n and s[self.i] in "<>" and s[debut:self.i].isdigit():
                    continue  # `2>` : un numéro, pas un argument
                commande.mots.append(mot)
        if commande.mots or commande.ecrits or commande.lus:
            self._corps_des_heredocs()
            yield commande


# --- juger -------------------------------------------------------------------

_MOTS_CLES = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "time", "fi", "done", "esac"}
#: Les commandes qui en lancent une autre, et leurs options à valeur.
_ENVELOPPES = {
    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"}, "command": set(), "builtin": set(), "exec": {"-a"},
    "nohup": set(), "setsid": set(), "nice": {"-n"}, "ionice": {"-c", "-n"}, "stdbuf": {"-i", "-o", "-e"},
    "timeout": {"-k", "-s", "--kill-after", "--signal"},
    "xargs": {"-n", "-I", "-P", "-d", "-L", "-a", "-s", "-E", "--max-args", "--max-procs", "--delimiter"},
}
_COQUILLES = {"bash", "sh", "zsh", "dash", "ksh"}
_MACHINES = {"ssh", "scp", "sftp", "rsync", "sshfs", "mosh", "autossh", "sshuttle", "pssh"}
_ENVOIS = {"nc", "ncat", "netcat", "socat", "telnet", "ftp", "mail", "mailx", "sendmail", "msmtp", "mutt", "swaks",
           "rclone", "s3cmd", "gsutil", "aws"}
_ARRETS = {"reboot", "shutdown", "poweroff", "halt", "pkill", "killall"}
_LECTEURS = {"cat", "head", "tail", "less", "more", "cp", "mv", "base64", "xxd", "od", "hexdump", "strings", "grep",
             "sed", "awk", "sort", "tac", "nl", "cut", "source", ".", "tee", "dd", "diff"}
#: Ce qui porte des identifiants, au-delà des noms de `permissions`.
_FICHIERS_D_IDENTIFIANTS = {".netrc", ".npmrc", ".pypirc", ".pgpass", ".my.cnf", ".git-credentials", ".vault-token",
                            ".credentials.json", ".dockercfg"}
#: Du code, pas un fichier de valeurs, malgré un nom que `permissions` tient pour secret.
_CODE_NOMME_SECRETS = re.compile(r"secrets\.(py|js|mjs|ts)")
_DOSSIERS_D_IDENTIFIANTS = (".config/gh", ".config/sops", ".config/age", ".config/gcloud", ".config/rclone")
#: Par commande qui pilote des services : ce qui ne fait que lire.
_LECTURES_DE_SERVICE = {
    "systemctl": {"status", "show", "cat", "help", "get-default", "list-*", "is-*"},
    "docker": {"ps", "logs", "inspect", "images", "version", "info", "stats", "top", "port", "diff", "history",
               "search", "events", "build", "ls", "config", "df"},
    "kubectl": {"get", "describe", "logs", "version", "explain", "top", "diff"},
    "tailscale": {"status", "ip", "ping", "version", "netcheck", "whois"},
    "virsh": {"list", "dominfo", "domstate", "dumpxml"},
    "qm": {"list", "status", "config"}, "pct": {"list", "status", "config"}, "pvesh": {"get", "ls"},
}
_LECTURES_DE_SERVICE["podman"] = _LECTURES_DE_SERVICE["docker"]
_GROUPES_DOCKER = {"compose", "container", "image", "network", "volume", "system", "context", "buildx"}
_OPTIONS_DE_SERVICE = {"-n", "-p", "-t", "-f", "-c", "-H", "-M", "--host", "--namespace", "--context", "--file",
                       "--project-name", "--lines", "--property", "--type", "--state"}
_GH_IMPORTANT = {
    "pr": {"merge", "close"}, "issue": {"close", "delete", "transfer"},
    "release": {"create", "edit", "delete", "upload", "delete-asset"},
    "repo": {"create", "delete", "edit", "rename", "archive", "unarchive", "sync", "deploy-key"},
    "workflow": {"run", "enable", "disable"}, "run": {"delete", "cancel"},
    "secret": {"set", "delete"}, "variable": {"set", "delete"}, "ssh-key": {"add", "delete"},
}
_PUBLICATIONS = {("npm", "publish"), ("yarn", "publish"), ("pnpm", "publish"), ("twine", "upload"),
                 ("cargo", "publish"), ("poetry", "publish"), ("uv", "publish"), ("docker", "push"), ("podman", "push"),
                 ("gem", "push")}
_LOCAUX = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
#: Les options courtes de curl qui prennent une valeur.
_CURL_A_VALEUR = set("XdFToHAbceCrmwxYyzKEtPQDu")
_CURL_DONNEES = ("--data", "--json", "--form", "--upload-file", "--url-query")

#: Ces lectures montrent un nom ou une taille, jamais le contenu.
_NOMMENT_SANS_LIRE = {"ls", "stat", "find", "echo", "printf", "df", "du", "test", "[", "cd", "readlink", "realpath",
                      "basename", "dirname", "which", "ps", "pgrep"}
_RAISON_IRREVERSIBLE = "elle efface du travail sans retour possible"


def _options_et_arguments(mots, a_valeur=()):
    """`(options, arguments)` : les mots en `-…` (valeur jointe à part), le reste."""
    options, arguments, i = [], [], 0
    while i < len(mots):
        texte = mots[i].texte
        if texte == "--":
            arguments += mots[i + 1:]
            break
        if texte.startswith("-") and len(texte) > 1:
            options.append(texte)
            if texte in a_valeur:
                i += 1
        else:
            arguments.append(mots[i])
        i += 1
    return options, arguments


def _courte(options, lettre: str) -> bool:
    """L'option courte `lettre`, seule ou dans un groupe (`-uf`)."""
    return any(re.fullmatch(r"-[A-Za-z]+", o) and lettre in o for o in options)


def _sous(chemin: str, racine: str) -> bool:
    return chemin.startswith(racine.rstrip(os.sep) + os.sep)


class _Juge:
    def __init__(self, dossier: str, zones, worktrees):
        self.dossier = dossier or None
        self.zones = [os.path.realpath(z) for z in zones if z]
        self.worktrees = [os.path.realpath(w) for w in worktrees if w]
        self.brouillons = {os.path.realpath(d) for d in BROUILLONS}
        self.variables = {"HOME": _Mot(os.path.expanduser("~"))}
        self.trouves: list[tuple[str, str]] = []
        #: Tous les types, même au-delà des raisons gardées : une exception s'y compare (P6).
        self.types: dict = {}
        #: Les liens que la commande pose : ils n'existent pas encore, rien ne les résout.
        #: Chacun avec ce qu'il vise, ou `None` si cela ne se sait pas.
        self.liens: list[tuple[str, str | None]] = []
        self._mots_lus: set[tuple] = set()
        #: Ce que la commande a déjà ôté : le disque le montre encore.
        self.otes: set[str] = set()
        #: Les machines que la commande ne fait que consulter : identité → nom écrit.
        self.machines: dict[str, str] = {}
        self._ssh_vus: dict[tuple, bool] = {}
        self._blocs_ssh: list | None = None
        self.pile: list[str | None] = []  # les dossiers laissés par `pushd`

    def noter(self, genre: str, raison: str) -> None:
        self.types[genre] = True
        if (genre, raison) not in self.trouves and len(self.trouves) < 20:
            self.trouves.append((genre, raison))

    # -- les chemins

    def _absolu(self, mot: _Mot) -> str | None:
        if mot.opaque or "\x00" in mot.texte:
            return None
        if os.path.isabs(mot.texte):
            return mot.texte
        return os.path.join(self.dossier, mot.texte) if self.dossier else None

    def _par_un_lien_neuf(self, chemin: str) -> bool:
        return any(_sous(os.path.normpath(chemin), lien) for lien, _ in self.liens)

    def _lus(self, chemin: str) -> list[str]:
        """Les chemins qu'une lecture de `chemin` peut atteindre : lui, puis à travers les liens."""
        chemin = os.path.normpath(chemin)
        lus = [chemin]
        for lien, vise in self.liens:
            if vise is not None and (chemin == lien or _sous(chemin, lien)):
                lus.append(os.path.normpath(vise + chemin[len(lien):]))
        return lus + [os.path.realpath(c) for c in lus]

    def supprimer(self, mot: _Mot, montre: str = "") -> None:
        montre = montre or mot.texte
        if mot.opaque and mot.debut.rsplit(os.sep, 1)[-1]:
            # `/tmp/essai-$1` : le début suffit à situer la cible, s'il nomme quelque chose.
            mot = _Mot(mot.debut)
        elif mot.opaque and mot.debut.endswith(os.sep):
            mot = _Mot(mot.debut.rstrip(os.sep))
        chemin = self._absolu(mot)
        if chemin is None or self._par_un_lien_neuf(chemin):
            self.noter(SUPPRESSION, "elle supprime des fichiers que je ne peux pas situer")
            return
        self.otes.add(os.path.normpath(chemin))
        # Un lien se supprime lui-même : seul son dossier se résout.
        nu = chemin.rstrip(os.sep) or os.sep
        tete, nom = os.path.split(nu)
        reel = os.path.realpath(nu) if nom in ("", ".", "..") else os.path.join(os.path.realpath(tete), nom)
        for w in self.worktrees:
            if _sous(reel, w) and os.path.relpath(reel, w).split(os.sep)[0] != ".git":
                return
        if any(_sous(reel, b) for b in self.brouillons) and not any(
                w == reel or _sous(w, reel) or _sous(reel, w) for w in self.worktrees):
            return
        self.noter(SUPPRESSION, f"elle supprime « {montre} », hors du dossier de travail de l'agent")

    def ecrire(self, mot: _Mot) -> None:
        chemin = self._absolu(mot)
        if chemin is None:
            return
        if self._par_un_lien_neuf(chemin):
            self.noter(HORS_ZONE, f"elle écrit dans « {mot.texte} » par un lien qu'elle vient de poser")
            return
        reel = os.path.realpath(chemin)
        if chemin in ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty") or chemin.startswith("/dev/fd/"):
            return
        if not any(reel == z or _sous(reel, z) for z in [*self.zones, *self.worktrees, *self.brouillons]):
            self.noter(HORS_ZONE, f"elle écrit dans « {mot.texte} », hors de la zone de l'agent")

    def lire(self, mot: _Mot) -> None:
        """Un fichier de secret lu par une commande."""
        # Le même mot, du même dossier et avec les mêmes liens : déjà jugé.
        cle = (mot.texte, mot.opaque, self.dossier, len(self.liens))
        if cle in self._mots_lus:
            return
        self._mots_lus.add(cle)
        texte = mot.texte.split("=", 1)[1] if re.match(r"(if|--[a-z-]+)=", mot.texte) else mot.texte
        if not texte or len(texte) > 4096 or texte.startswith("-"):
            return
        parties = [p for p in texte.split("/") if p]
        nom = parties[-1].lower() if parties else ""
        cache = any(p in permissions._CACHES_SECRETS and p != ".git" for p in parties)
        # Le jeton de push peut vivre dans l'adresse du dépôt distant.
        cache = cache or (nom in ("config", "credentials") and ".git" in parties)
        # Plus étroit que l'outil `lire`, qui refuse tout élément caché : par une
        # commande, `~/.config/systemd` ou `~/.claude` se consultent couramment.
        chemin = self._absolu(mot if texte == mot.texte else _Mot(texte, mot.opaque))
        lus = self._lus(chemin) if chemin is not None else []
        for lu in lus:
            elements = lu.split(os.sep)
            cache = cache or elements[-1] in _FICHIERS_D_IDENTIFIANTS \
                or any(e in permissions._CACHES_SECRETS and e != ".git" for e in elements) \
                or (elements[-1] in ("config", "credentials") and ".git" in elements) \
                or any(f"{os.sep}{d}{os.sep}" in lu + os.sep for d in _DOSSIERS_D_IDENTIFIANTS) \
                or any(_sous(lu, r) for r in permissions._RACINES_SECRETES if r not in ("/proc", "/sys", "/dev"))
        if not cache and lus and self._est_du_code(chemin, lus):
            return
        nomme = "/" in texte or nom.startswith((".", "id_")) or "." in nom
        # Le nom d'arrivée compte aussi quand un lien mène ailleurs.
        noms = [nom] * nomme + [os.path.basename(lu).lower() for lu in lus if os.path.basename(lu).lower() != nom]
        if cache or any(n in permissions._NOMS_SECRETS or n.startswith(permissions._PREFIXES_SECRETS)
                        or n.endswith(permissions._SUFFIXES_SECRETS) for n in noms):
            self.noter(SECRET, f"elle peut lire un secret : « {mot.texte} »")

    def _est_du_code(self, chemin: str, lus: list[str]) -> bool:
        """`secrets.py` dans un worktree : un module qui parle de secrets. Ailleurs, ce nom
        porte souvent de vrais mots de passe, tenus hors de git donc absents d'un worktree."""
        nu = os.path.normpath(chemin)
        return not any(nu == lien or _sous(nu, lien) for lien, _ in self.liens) and all(
            _CODE_NOMME_SECRETS.fullmatch(os.path.basename(lu)) and any(_sous(os.path.realpath(lu), w) for w in self.worktrees)
            for lu in lus)

    # -- les textes et les commandes

    def texte(self, texte: str, profondeur: int = 0) -> None:
        if profondeur > PROFONDEUR:
            raise _TropImbriquee
        lecteur = _Lecteur(texte, self.variables)
        for commande in lecteur.commandes():
            self.commande(commande, profondeur)
            for interne in lecteur.substitutions:
                self.texte(interne, profondeur + 1)
            lecteur.substitutions = []
        for interne in lecteur.substitutions:
            self.texte(interne, profondeur + 1)

    def commande(self, commande: _Commande, profondeur: int) -> None:
        for mot in commande.ecrits:
            self.ecrire(mot)
        for mot in commande.lus:
            self.lire(mot)
        self.mots(commande.mots, commande.entrees, profondeur)

    def mots(self, mots, entrees, profondeur: int, par_xargs: bool = False) -> None:
        if profondeur > PROFONDEUR:
            raise _TropImbriquee
        mots = list(mots)
        while mots and (mots[0].herite and not _AFFECTATION.match(mots[0].texte)
                        or mots[0].texte in _MOTS_CLES and not mots[0].opaque):
            # `sh -c "$X git push -f"` : `$X` peut être vide, la suite se juge quand même.
            premier = mots.pop(0)
            if premier.herite and premier.texte:
                mots.insert(0, _Mot(premier.texte))
        affectations = []
        while mots and _AFFECTATION.match(mots[0].texte):
            affectations.append(mots.pop(0))
        for mot in affectations:
            nom, valeur = mot.texte.split("=", 1)
            if nom.upper().startswith("GIT_SSH"):
                self.noter(AUTRE_MACHINE, "elle change la façon dont git se connecte à une autre machine")
            if not mots:
                connu = mot.debut.split("=", 1)[-1] if mot.opaque else ""
                self.variables[nom.rstrip("+")] = None if nom.endswith("+") else _Mot(
                    valeur, mot.opaque, connu, marque=mot.marque.partition("=")[2])
        if not mots or mots[0].opaque:
            return
        nom, reste = os.path.basename(mots[0].texte), mots[1:]
        if nom in ("for", "select"):
            if reste:
                self.variables[reste[0].texte] = None
            return
        if nom in ("export", "local", "declare", "readonly"):
            self.mots([m for m in reste if _AFFECTATION.match(m.texte)], [], profondeur + 1)
            return
        if nom in ("cd", "pushd"):
            _, cibles = _options_et_arguments(reste)
            if nom == "pushd":
                self.pile.append(self.dossier)
            if not cibles:
                self.dossier = os.path.expanduser("~") if not reste else None
            else:
                self.dossier = self._absolu(cibles[0])
            return
        if nom == "popd":
            self.dossier = self.pile.pop() if self.pile else None
            return
        if nom in _ENVELOPPES:
            self._enveloppe(nom, reste, entrees, profondeur)
            return
        if nom in _COQUILLES:
            for k, mot in enumerate(reste):
                if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", mot.texte) and k + 1 < len(reste):
                    self.texte(reste[k + 1].a_relire(), profondeur + 1)
                    return
                if not mot.texte.startswith("-"):
                    return  # un script : ce qu'il fait ne se lit pas
            for entree in entrees:
                self.texte(entree, profondeur + 1)
            return
        if nom == "eval":
            self.texte(" ".join(m.a_relire() for m in reste), profondeur + 1)
            return
        if nom in _LECTEURS or (nom == "git" and any(m.texte == "add" for m in reste[:3])):
            for mot in reste:
                self.lire(mot)
        if mots[0].texte in ("ssh", "/usr/bin/ssh") and not (affectations or par_xargs) and self._consulte(reste, entrees):
            return
        if nom.startswith("ansible") or nom in _MACHINES or re.match(r"ssh-(copy-id|keyscan)$", nom):
            self.noter(AUTRE_MACHINE, f"elle agit sur une autre machine{self._machine_nommee(nom, reste)}")
            return
        if nom in ("sudo", "su", "doas", "pkexec"):
            self.noter(AUTRE_MACHINE, "elle demande les droits d'administration")
            return
        if nom in _ENVOIS:
            if not any(m.texte in _LOCAUX for m in reste):
                self.noter(ENVOI, f"elle envoie des données à l'extérieur, avec « {nom} »")
            return
        methode = getattr(self, "_c_" + nom.replace("-", "_").replace(".", "_"), None)
        if methode is not None:
            methode(reste, par_xargs) if nom in ("rm", "rmdir", "unlink", "shred") else methode(reste)
        elif nom == "find":
            self._find(reste, profondeur)
        elif nom in _LECTURES_DE_SERVICE:
            self._service(nom, reste)
        elif nom in _ARRETS:
            self.noter(AUTRE_MACHINE, f"elle arrête la machine ou un programme, avec « {nom} »")
        elif reste and (nom, reste[0].texte) in _PUBLICATIONS:
            self.noter(PUBLICATION, f"elle publie, avec « {nom} {reste[0].texte} »")

    def _enveloppe(self, nom, reste, entrees, profondeur) -> None:
        a_valeur, k, avant, reste = _ENVELOPPES[nom], 0, self.dossier, list(reste)
        decoupes = 0
        while k < len(reste) and reste[k].texte.startswith("-") and len(reste[k].texte) > 1:
            mot = reste[k]
            k += 1
            if mot.texte == "--":
                break
            option, colle, valeur = mot.texte, "", None
            if option.startswith("--"):
                option, colle, texte = option.partition("=")
                valeur = _Mot(texte, mot.opaque) if colle else None
            else:  # `-iC/etc` : des lettres groupées, la valeur collée à la dernière
                for j, lettre in enumerate(option[1:], 1):
                    if "-" + lettre in a_valeur:
                        colle = mot.texte[j + 1:]
                        # `-C$D` : la valeur inconnue ne laisse aucun texte derrière la lettre.
                        valeur = _Mot(colle, mot.opaque) if colle or mot.opaque else None
                        option = "-" + lettre
                        break
            if option not in a_valeur:
                continue
            if valeur is None:
                valeur = reste[k] if k < len(reste) else _Mot("", True)
                k += 1
            if nom == "env" and option in ("-C", "--chdir"):
                self.dossier = self._absolu(valeur)
            elif nom == "env" and option in ("-S", "--split-string"):
                # Ses mots prennent la place de l'option, devant ceux qui suivent.
                # Sans les variables : une valeur qui se nomme elle-même se relirait sans fin.
                decoupes += 1
                if decoupes > PROFONDEUR:
                    raise _TropImbriquee
                lus = [m for c in _Lecteur(valeur.texte, {}).commandes() for m in c.mots]
                reste, k = lus + reste[k:], 0
        if nom == "timeout":
            k += 1
        self.mots(reste[k:], entrees, profondeur + 1, par_xargs=nom == "xargs")
        if nom == "env":  # le dossier d'`env` ne vaut que pour ce qu'il lance
            self.dossier = avant

    # -- une autre machine

    @staticmethod
    def _machine_nommee(nom, reste) -> str:
        """`, « pve »` quand la commande nomme sa machine sans détour, sinon rien :
        une machine devinée tromperait la personne."""
        noms = []
        if nom == "ssh":
            vu = lecture_distante.destination(reste)
            noms = [vu[0]] if vu else []
        elif nom in ("scp", "rsync"):
            for m in reste:
                trouve = None if m.opaque else re.fullmatch(r"(?:[\w.-]+@)?([A-Za-z0-9][\w.-]*):(?!//).*", m.texte)
                if trouve and trouve.group(1) not in noms:
                    noms.append(trouve.group(1))
        return ", " + " et ".join(f"« {n} »" for n in noms) if noms else ""

    def _consulte(self, reste, entrees) -> bool:
        """Ce `ssh` ne fait-il que lire ? Si oui, sa machine est notée, à ouvrir par
        une carte d'accès ; un secret lu là-bas garde sa propre carte."""
        vu = lecture_distante.destination(reste)
        if vu is None:
            return False
        hote, port, texte = vu
        if len(entrees) > 1 or not all(e.sur for e in entrees):
            return False
        vu = (*vu, *entrees)
        if vu in self._ssh_vus:
            return self._ssh_vus[vu]
        lues = lecture_distante.lit_seulement(texte, lambda t: _Lecteur(t, {}), self._service_lit, *entrees)
        self._ssh_vus[vu] = lues is not None
        if lues is None:
            return False
        # Un chemin de là-bas : rien ne s'y rapporte au dossier d'ici.
        regardes = {mot.texte: mot.texte for mots, lus, _ in lues
                    for mot in [*(mots[1:] if mots[0].texte not in _NOMMENT_SANS_LIRE else []), *lus]}
        atteints = set()
        for ecrit, entier, atteint in secrets_distants.chemins(lues, _FICHIERS_D_IDENTIFIANTS):
            regardes.setdefault(entier, ecrit)
            if atteint:
                atteints.add(entier)
        for chemin, ecrit in regardes.items():
            ailleurs = _Juge("", (), ())
            ailleurs.lire(_Mot(chemin))
            if ailleurs.trouves or chemin in atteints or re.search(r"/proc/.*environ", chemin):
                self.noter(SECRET, f"elle peut lire un secret de « {hote} » : « {ecrit} »")
        if self._blocs_ssh is None:
            self._blocs_ssh = lecture_distante.blocs()
        self.machines.setdefault(lecture_distante.machine(hote, port, self._blocs_ssh), hote)
        return True

    @staticmethod
    def _service_lit(nom, textes) -> bool:
        juge = _Juge("", (), ())
        juge._service(nom, [_Mot(t) for t in textes])
        return not juge.trouves

    # -- supprimer

    def _c_rm(self, reste, par_xargs=False) -> None:
        _, cibles = _options_et_arguments(reste)
        for mot in cibles:
            self.supprimer(mot)
        if par_xargs:
            self.noter(SUPPRESSION, "elle supprime des fichiers que je ne peux pas situer")

    _c_rmdir = _c_unlink = _c_rm

    def _c_shred(self, reste, par_xargs=False) -> None:
        self.noter(SUPPRESSION, "elle efface des fichiers sans retour possible")

    def _find(self, reste, profondeur) -> None:
        racines = []
        for mot in reste:
            if mot.texte.startswith("-") or mot.texte in ("(", "!"):
                break
            racines.append(mot)
        for racine in racines or [_Mot(".")]:
            dedans = _Mot(os.path.join(racine.texte, "x"), racine.opaque)
            for k, mot in enumerate(reste):
                if mot.texte == "-delete":
                    self.supprimer(dedans, racine.texte)
                elif mot.texte in ("-exec", "-execdir", "-ok", "-okdir"):
                    lancee = []
                    for m in reste[k + 1:]:
                        if m.texte in (";", "+"):
                            break
                        lancee.append(dedans if m.texte == "{}" else m)
                    self.mots(lancee, [], profondeur + 1)

    # -- git et GitHub

    def _c_git(self, reste) -> None:
        k, avant = 0, self.dossier
        while k < len(reste) and reste[k].texte.startswith("-"):
            if reste[k].texte == "-C" and k + 1 < len(reste):
                self.dossier = self._absolu(reste[k + 1])
            if reste[k].texte == "-c" and k + 1 < len(reste) and "sshcommand" in reste[k + 1].texte.lower():
                self.noter(AUTRE_MACHINE, "elle change la façon dont git se connecte à une autre machine")
            k += 2 if reste[k].texte in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
        ici, self.dossier = self.dossier, avant
        if k >= len(reste):
            return
        sous, suite = reste[k].texte, reste[k + 1:]
        options, arguments = _options_et_arguments(suite, ("-m", "-o", "--push-option", "--repo", "--receive-pack"))
        textes = [m.texte for m in arguments]
        premier = textes[0] if textes else ""
        if sous == "push":
            self._push(options, textes)
            return
        if sous == "rm" and "--cached" not in options:
            self.dossier = ici
            for mot in arguments:
                self.supprimer(mot)
            self.dossier = avant
            return
        if sous == "config" and len(textes) > 1 and any("sshcommand" in t.lower() for t in textes[:2]):
            self.noter(AUTRE_MACHINE, "elle change la façon dont git se connecte à une autre machine")
        efface = (
            (sous == "reset" and "--hard" in options)
            or (sous == "clean" and (_courte(options, "f") or "--force" in options) and not _courte(options, "n"))
            or (sous == "checkout" and ("." in textes or any(m.texte == "--" for m in suite)
                                        or _courte(options, "f") or "--force" in options))
            or (sous == "restore" and not ("--staged" in options or _courte(options, "S"))
                or sous == "restore" and ("--worktree" in options or _courte(options, "W")))
            or (sous == "switch" and ("--discard-changes" in options or "--force" in options or _courte(options, "f")))
            or (sous == "stash" and premier in ("drop", "clear"))
            or (sous == "branch" and (_courte(options, "D") or ("--delete" in options and "--force" in options)))
            or (sous == "worktree" and premier == "remove" and ("--force" in options or _courte(options, "f")))
            or (sous == "update-ref" and _courte(options, "d"))
            or (sous == "reflog" and premier in ("expire", "delete"))
            or sous in ("filter-branch", "filter-repo"))
        if efface:
            self.noter(SUPPRESSION, f"{_RAISON_IRREVERSIBLE}, avec « git {sous} »")

    def _push(self, options, textes) -> None:
        references = textes[1:]
        if any(o.startswith("--force") or o == "--mirror" for o in options) or _courte(options, "f") \
                or any(r.startswith("+") for r in references):
            self.noter(PUSH_FORCE, "elle remplace l'historique en ligne d'une branche (push forcé)")
        if "--delete" in options or "--prune" in options or _courte(options, "d") \
                or any(re.match(r"\+?:.", r) for r in references):
            self.noter(SUPPRESSION, "elle supprime une branche en ligne")
        if "--tags" in options or "--all" in options or any("refs/tags/" in r for r in references):
            self.noter(PUBLICATION, "elle publie des étiquettes ou toutes les branches")
        for reference in references:
            cible = reference.lstrip("+").rsplit(":", 1)[-1].removeprefix("refs/heads/")
            if cible in BRANCHES_PRINCIPALES:
                self.noter(PUBLICATION, f"elle pousse sur la branche principale « {cible} »")

    def _c_gh(self, reste) -> None:
        options, arguments = _options_et_arguments(
            reste, ("-R", "--repo", "-X", "--method", "-f", "-F", "--field", "--raw-field", "-H", "--header",
                    "-q", "--jq", "--input", "-t", "--title", "-b", "--body"))
        textes = [m.texte for m in arguments]
        groupe, action = (textes + ["", ""])[:2]
        if groupe == "gist" and action in ("create", "edit", "delete"):
            self.noter(ENVOI, "elle publie un extrait sur GitHub")
        elif action in _GH_IMPORTANT.get(groupe, ()):
            self.noter(PUBLICATION, f"elle fusionne, publie ou change le dépôt sur GitHub, avec « gh {groupe} {action} »")
        elif groupe == "api":
            bruts = [m.texte for m in reste]
            methode = ""
            for k, texte in enumerate(bruts):
                if texte in ("-X", "--method") and k + 1 < len(bruts):
                    methode = bruts[k + 1]
                elif re.match(r"-X.|--method=", texte):
                    methode = re.sub(r"^(-X|--method=)", "", texte)
            champs = any(re.match(r"(-f|-F|--field|--raw-field|--input)", t) for t in bruts)
            en_fichier = any(t.startswith("--input") or "=@" in t for t in bruts)
            # Une requête dont même le début dépend de l'exécution : rien ne dit qu'elle ne fait que lire.
            en_fichier = en_fichier or any(
                m.opaque and re.fullmatch(r"(-f|-F|--field=|--raw-field=)?query=\s*", m.debut) for m in reste)
            if action == "graphql" and not en_fichier and not any("mutation" in t for t in bruts):
                return
            if methode.upper() not in ("", "GET", "HEAD") or (champs and not methode):
                self.noter(PUBLICATION, "elle modifie quelque chose sur GitHub")

    # -- services

    def _service(self, nom, reste) -> None:
        if reste and (nom, reste[0].texte) in _PUBLICATIONS:
            self.noter(PUBLICATION, f"elle publie, avec « {nom} push »")
            return
        options, arguments = _options_et_arguments(reste, _OPTIONS_DE_SERVICE)
        textes = [m.texte for m in arguments]
        if nom in ("docker", "podman") and textes and textes[0] in _GROUPES_DOCKER:
            textes = textes[1:]
        ailleurs = nom == "systemctl" and any(o.startswith(("-H", "--host")) for o in options)
        if not textes and not ailleurs:
            return
        if ailleurs or not any(fnmatch.fnmatchcase(textes[0], m) for m in _LECTURES_DE_SERVICE[nom]):
            self.noter(AUTRE_MACHINE, f"elle agit sur un service, avec « {' '.join([nom, *textes[:1]])} »")

    def _c_service(self, reste) -> None:
        if len(reste) > 1 and reste[1].texte != "status":
            self.noter(AUTRE_MACHINE, f"elle agit sur le service « {reste[0].texte} »")

    def _c_crontab(self, reste) -> None:
        if not any(m.texte == "-l" for m in reste):
            self.noter(AUTRE_MACHINE, "elle change les tâches planifiées")

    def _c_kill(self, reste) -> None:
        # `kill $!`, `kill -0` : le programme que la commande vient de lancer, ou une simple question.
        if any(m.texte == "-0" for m in reste):
            return
        if any(re.fullmatch(r"\d+", m.texte) and not m.opaque for m in reste):
            self.noter(AUTRE_MACHINE, "elle arrête un programme")

    # -- le réseau

    def _vers_l_exterieur(self, mots) -> bool:
        adresses = [m for m in mots if m.opaque or "." in m.texte or ":" in m.texte or m.texte in _LOCAUX]
        for mot in adresses:
            url = mot.texte if "://" in mot.texte else "http://" + mot.texte
            try:
                hote = urlparse(url).hostname
            except ValueError:
                return True
            if mot.opaque and not hote or hote not in _LOCAUX:
                return True
        return not adresses

    def _fichier_envoye(self, valeur: _Mot) -> bool:
        """La donnée vient-elle d'un fichier (`@nom`, `champ@nom`) ou d'une valeur inconnue ?"""
        _, arobase, nom = valeur.texte.partition("@")
        if arobase and nom:
            self.lire(_Mot(nom, valeur.opaque))
        return bool(arobase) or valeur.opaque

    def _c_curl(self, reste) -> None:
        donnees, methode, en_get, adresses, k = False, "", False, [], 0
        # `-G` met les données dans l'adresse : un paramètre écrit là se lit, un fichier non.
        fichier = False
        while k < len(reste):
            mot, texte = reste[k], reste[k].texte
            k += 1
            if texte.startswith("--"):
                nom, _, valeur = texte.partition("=")
                suivant = _Mot(valeur) if valeur else (reste[k] if k < len(reste) else _Mot(""))
                if nom.startswith(_CURL_DONNEES):
                    donnees, k = True, k + (not valeur)
                    fichier |= nom.startswith(("--form", "--upload-file")) or self._fichier_envoye(suivant)
                elif nom == "--request":
                    methode, k = suivant.texte, k + (not valeur)
                elif nom == "--output":
                    self.ecrire(suivant)
                    k += not valeur
                elif nom == "--url":
                    adresses.append(suivant)
                    k += not valeur
                elif nom == "--get":
                    en_get = True
                elif nom in ("--header", "--user", "--max-time", "--connect-timeout", "--retry", "--cookie",
                             "--user-agent", "--write-out", "--proxy", "--config", "--cacert", "--unix-socket"):
                    k += not valeur
                continue
            if not texte.startswith("-") or len(texte) < 2:
                adresses.append(mot)
                continue
            for j, lettre in enumerate(texte[1:], 1):
                if lettre == "G":
                    en_get = True
                if lettre in _CURL_A_VALEUR:
                    if texte[j + 1:]:
                        valeur = _Mot(texte[j + 1:], mot.opaque)
                    else:
                        valeur, k = (reste[k] if k < len(reste) else _Mot("")), k + 1
                    if lettre in "dFT":
                        donnees = True
                        if lettre == "T":
                            self.lire(valeur)
                        fichier |= lettre in "FT" or self._fichier_envoye(valeur)
                    elif lettre == "X":
                        methode = valeur.texte
                    elif lettre == "o":
                        self.ecrire(valeur)
                    break
        envoie = (donnees and (fichier or not en_get)) or methode.upper() not in ("", "GET", "HEAD", "OPTIONS")
        if envoie and self._vers_l_exterieur(adresses):
            self.noter(ENVOI, "elle envoie des données à l'extérieur")

    def _c_wget(self, reste) -> None:
        _, adresses = _options_et_arguments(reste, ("-O", "-P", "-o"))
        for k, mot in enumerate(reste[:-1]):
            if mot.texte in ("-O", "-P", "-o"):
                self.ecrire(reste[k + 1])
        if any(re.match(r"--(post|body|method)", m.texte) for m in reste) and self._vers_l_exterieur(adresses):
            self.noter(ENVOI, "elle envoie des données à l'extérieur")

    # -- écrire

    def _c_tee(self, reste) -> None:
        for mot in _options_et_arguments(reste)[1]:
            self.ecrire(mot)

    def _c_touch(self, reste) -> None:
        for mot in _options_et_arguments(reste, ("-d", "-r", "-t", "-m", "-s"))[1]:
            self.ecrire(mot)

    _c_mkdir = _c_truncate = _c_touch

    def _c_cp(self, reste, deplace=False) -> _Mot | None:
        """Juge la copie ; rend le dossier donné par `-t`, s'il y en a un."""
        cible = None
        for k, mot in enumerate(reste):
            if mot.texte == "-t" and k + 1 < len(reste):
                cible = reste[k + 1]
            elif mot.texte.startswith("--target-directory="):
                cible = _Mot(mot.texte.split("=", 1)[1], mot.opaque)
        _, arguments = _options_et_arguments(reste, ("-t", "-m", "-o", "-g", "-S"))
        par_option = cible
        if cible is None and len(arguments) > 1:
            cible = arguments.pop()
        if cible is not None:
            self.ecrire(cible)
        if deplace:
            for mot in arguments:
                self.ecrire(mot)
                self.otes.add(os.path.normpath(self._absolu(mot) or os.sep))
        return par_option

    _c_install = _c_cp

    def _c_ln(self, reste) -> None:
        dossier = self._c_cp(reste)
        options, sources = _options_et_arguments(reste, ("-t", "-S"))
        if not sources:
            return
        cible = dossier or (sources.pop() if len(sources) > 1 else _Mot("."))
        chemin = self._absolu(cible)
        if chemin is None:
            return
        nu = os.path.normpath(chemin)
        fichier = _courte(options, "T") or "--no-target-directory" in options \
            or ((_courte(options, "n") or "--no-dereference" in options) and os.path.islink(nu))
        dedans = dossier is not None or len(sources) > 1 or (
            os.path.isdir(nu) and nu not in self.otes and not fichier)
        symbolique = _courte(options, "s") or "--symbolic" in options
        for source in sources:
            lien = os.path.normpath(os.path.join(nu, os.path.basename(source.texte.rstrip(os.sep)))) if dedans else nu
            # Un lien symbolique se lit depuis son propre dossier, un lien dur depuis l'endroit courant.
            vise = self._absolu(source)
            if vise is not None and symbolique:
                vise = os.path.join(os.path.dirname(lien), source.texte)
            if (lien, vise) in self.liens:
                continue
            if len(self.liens) >= LIENS:
                self.noter(ILLISIBLE, "elle pose trop de liens pour que je la suive")
                return
            self.liens.append((lien, vise))

    def _c_mv(self, reste) -> None:
        self._c_cp(reste, deplace=True)

    def _c_sed(self, reste) -> None:
        if not any(re.match(r"-[nErsuz]*i|--in-place", m.texte) for m in reste):
            return
        script = any(m.texte in ("-e", "-f") for m in reste)
        _, arguments = _options_et_arguments(reste, ("-e", "-f", "-l"))
        for mot in arguments if script else arguments[1:]:
            self.ecrire(mot)

    def _c_chmod(self, reste) -> None:
        for mot in _options_et_arguments(reste)[1][1:]:
            self.ecrire(mot)

    _c_chown = _c_chgrp = _c_chmod

    def _c_dd(self, reste) -> None:
        for mot in reste:
            if mot.texte.startswith("of="):
                self.ecrire(_Mot(mot.texte[3:], mot.opaque))


@dataclass
class Jugement:
    #: `(type, raison)` d'une action qui se demande à chaque fois, ou `None`.
    importante: tuple[str, str] | None = None
    #: Les machines seulement consultées, identité → nom : une carte d'accès chacune,
    #: une fois par conversation.
    machines: dict = field(default_factory=dict)
    #: Tous les types reconnus, dans l'ordre : chacun a sa conséquence sur la carte.
    types: tuple = ()


def consequences(jugement: Jugement) -> list[str]:
    """Ce que la carte annonce si la personne accepte, une phrase par type."""
    return [CONSEQUENCES[t] for t in jugement.types if t in CONSEQUENCES]


def raison_d_acces(noms) -> str:
    """Ce que la carte d'accès dit, et ce que l'accord ouvre."""
    cites = " et ".join(f"« {n} »" for n in noms)
    return (f"première consultation de {cites} dans cette conversation. Accepter ouvre les lectures "
            "suivantes ; chaque modification aura sa carte.")


def juger(commande: str, **contexte) -> tuple[str, str] | None:
    """`examiner`, pour qui ne tient pas d'accord d'accès : consulter une autre
    machine y compte comme une action importante."""
    jugement = examiner(commande, **contexte)
    if jugement.importante is None and jugement.machines:
        return AUTRE_MACHINE, raison_d_acces(jugement.machines.values())
    return jugement.importante


def examiner(commande: str, *, dossier: str = "", zones=(), worktrees=()) -> Jugement:
    """L'action importante que porte la commande, et les machines qu'elle consulte.

    `dossier` : là où elle part. `zones` : où l'agent écrit. `worktrees` : où il
    supprime librement, avec le dossier temporaire du système. Plusieurs actions :
    le type de la première, et les raisons jointes (`RAISONS` au plus)."""
    if len(str(commande or "")) > LONGUEUR:
        return Jugement((ILLISIBLE, "elle est trop longue pour que je la lise"), types=(ILLISIBLE,))
    juge = _Juge(dossier, zones, worktrees)
    try:
        juge.texte(str(commande or ""))
    except (_TropImbriquee, RecursionError):
        juge.noter(ILLISIBLE, "elle est trop imbriquée pour que je la lise")
    debut = str(commande or "")[:_SECRET_CHERCHE]
    # Pas le « jeton isolé », qui se devine à l'entropie : du code ordinaire y ressemble.
    if any(re.search(r"\[masqué : (?!jeton isolé)", masquage.masquer(debut[i:i + 2000])[0])
           for i in range(0, len(debut), 1800)):
        juge.noter(SECRET, "elle porte un secret en clair")
    if not juge.trouves:
        return Jugement(None, juge.machines)
    raisons = [r for _, r in juge.trouves[:RAISONS]]
    if tues := len(juge.trouves) - len(raisons):
        raisons.append(f"et {tues} autre{'s' if tues > 1 else ''} raison{'s' if tues > 1 else ''}, à lire dans la commande")
    return Jugement((juge.trouves[0][0], " ; ".join(raisons)), juge.machines,
                    tuple(juge.types))
