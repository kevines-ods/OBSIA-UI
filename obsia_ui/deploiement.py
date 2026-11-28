"""Le mode et « Mettre à jour » (cadrage du menu « Mise à jour », M2 et M3, U3).

Le mode est un **réglage du déployeur**, pas de l'interface :
`OBSIA_UI_MISE_A_JOUR=auto|manuel` dans le fichier de réglages du service.
« Mettre à jour » dépose une **demande** que le déployeur consomme ; il
tourne dans sa propre unité (son environnement, son cgroup), hors du
processus de l'interface, qui mourra au redémarrage.

**Le déployeur et l'interface lisent les mêmes chemins** : l'interface lit
l'environnement de l'unité du déployeur (`systemctl --user show -p
Environment`), variable par variable, déséchappé — rien ne se devine. Un
geste dont une supposition échoue est grisé, avec sa raison.
"""

from __future__ import annotations

import os
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
import time

NOM_PAR_DEFAUT = "obsia-ui-deploiement"
#: Le clone qui porte ce paquet : la commande d'installation du timer y vit.
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: Les raisons qui se règlent en (ré)installant le timer : la page affiche la commande.
RAISONS_INSTALLATION = ("timer-absent", "trace-absente", "donnees-absentes", "reglages-divergents")
#: Les raisons qui tiennent au fichier de réglages : les seules qui grisent le mode.
RAISONS_FICHIER = ("reglages-inconnus", "reglages-divergents", "reglages-illisibles", "secret-non-migre")
FICHIER_DEMANDE = "demande-de-mise-a-jour"
MODES = ("auto", "manuel")
DELAI_SYSTEMCTL = 10
#: La fin de la trace qu'on relit pour trouver la ligne d'une demande.
OCTETS_DE_TRACE = 256 * 1024
#: Un identifiant de demande : ce que l'interface tire, rien d'autre.
FORME_IDENTIFIANT = re.compile(r"^[0-9a-f]{12}$")

_AFFECTATION = re.compile(r"^\s*(?:export\s+)?OBSIA_UI_MISE_A_JOUR=")
_LECTURE_MODE = re.compile(r"""^\s*(?:export\s+)?OBSIA_UI_MISE_A_JOUR=["']?([^"'\s]*)""")
_SECRET = re.compile(r"^\s*(?:export\s+)?OBSIA_UI_TOKEN=\S", re.M)


class RefusMode(Exception):
    """Le mode ne s'écrit pas : `code` nommé, que la page traduit."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code


def lire_mode(fichier: str) -> str | None:
    """Le mode que le déployeur lira : la dernière affectation, `auto` si
    aucune ; `None` si le fichier ne se lit pas. Une autre valeur est rendue
    telle quelle (le déployeur la traite comme manuel, la page le dit)."""
    try:
        with open(fichier, encoding="utf-8") as f:
            valeurs = [m.group(1) for l in f if (m := _LECTURE_MODE.match(l))]
    except OSError:
        return None
    return (valeurs[-1] if valeurs else "") or "auto"


def porte_un_secret(fichier: str) -> bool:
    try:
        with open(fichier, encoding="utf-8") as f:
            return bool(_SECRET.search(f.read()))
    except OSError:
        return False


def ecrire_mode(fichier: str, mode: str) -> tuple[str | None, str | None]:
    """Écrit le mode, une seule ligne changée, de façon atomique sur la cible
    **résolue** (jamais sur un lien) : copie datée en 0600 à côté, fichier
    temporaire dans le même dossier, `rename`, relecture de contrôle. Rend
    (copie, commande de restauration à faire à la main) — ou (None, None) si
    le fichier dit déjà ce mode : rien n'est copié ni écrit."""
    if mode not in MODES:
        raise RefusMode("mode-inconnu", mode)
    cible = os.path.realpath(fichier)
    try:
        with open(cible, encoding="utf-8") as f:
            contenu = f.read()
        droits = os.stat(cible).st_mode & 0o777
    except OSError as exc:
        raise RefusMode("reglages-illisibles", str(exc)) from exc
    if _SECRET.search(contenu):
        # Une copie dupliquerait le secret : rien n'est écrit, ni copie ni fichier.
        raise RefusMode("secret-non-migre")
    if lire_mode(cible) == mode:
        return None, None
    dossier = os.path.dirname(cible)
    base = f"{cible}.avant-mode-{time.strftime('%Y%m%d-%H%M%S')}"
    copie, rang = base, 1
    while True:  # deux changements dans la même seconde : jamais une copie écrasée
        try:
            fd = os.open(copie, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            break
        except FileExistsError:
            rang += 1
            copie = f"{base}-{rang}"
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(contenu)
    lignes = contenu.splitlines(keepends=True)
    nouvelle = f"OBSIA_UI_MISE_A_JOUR={mode}\n"
    remplacees = [nouvelle if _AFFECTATION.match(l) else l for l in lignes]
    if remplacees == lignes:
        if lignes and not lignes[-1].endswith("\n"):
            remplacees[-1] += "\n"
        remplacees.append(nouvelle)
    fd, temporaire = tempfile.mkstemp(dir=dossier, prefix=".obsia-mode-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("".join(remplacees))
            f.flush()
            os.fchmod(f.fileno(), droits)
            os.fsync(f.fileno())
        os.replace(temporaire, cible)
    except OSError as exc:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise RefusMode("ecriture-impossible", str(exc)) from exc
    if lire_mode(cible) != mode:
        raise RefusMode("relecture", f"{cible} ne dit pas {mode} après l'écriture")
    return copie, f"cp -p {shlex.quote(copie)} {shlex.quote(cible)}"


def environnement_systemctl(environ: dict) -> dict:
    """Ce que `systemctl --user` doit voir, et aucun secret."""
    env = {c: environ[c] for c in ("PATH", "HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if c in environ}
    env["LC_ALL"] = "C"
    return env


class Deploiement:
    """L'unité du déployeur, vue de l'interface. `systemctl` est résolu au
    démarrage ; l'état, lui, se relit à chaque lecture (un timer installé
    après le lancement de l'interface se voit)."""

    def __init__(self, systemctl: str | None = None, unite: str | None = None,
                 environ: dict | None = None) -> None:
        self.environ = dict(os.environ if environ is None else environ)
        self.systemctl = systemctl if systemctl is not None else shutil.which("systemctl")
        self.systemctl = os.path.abspath(self.systemctl) if self.systemctl else None
        self.unite = unite or self.environ.get("OBSIA_UI_DEPLOIEMENT") or NOM_PAR_DEFAUT

    def _show(self, propriete: str, nom: str) -> str | None:
        try:
            r = subprocess.run([self.systemctl, "--user", "show", "-p", propriete, "--value", nom],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=DELAI_SYSTEMCTL, env=environnement_systemctl(os.environ))
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    def environnement_unite(self) -> dict:
        """L'environnement de l'unité du déployeur, déséchappé par shlex : une
        valeur entre guillemets peut porter une espace."""
        brut = self._show("Environment", f"{self.unite}.service") or ""
        try:
            mots = shlex.split(brut)
        except ValueError:
            return {}
        return dict(m.split("=", 1) for m in mots if "=" in m)

    def _reglages_du_deployeur(self, env: dict) -> str | None:
        """Le fichier que le déployeur résoudra, avec ses replis : OBSIA_UI_ENV,
        sinon le .env de son clone, sinon ~/.config/obsia-ui/.env."""
        if env.get("OBSIA_UI_ENV"):
            return env["OBSIA_UI_ENV"]
        depot = env.get("OBSIA_UI_DEPOT") or self._show("WorkingDirectory", f"{self.unite}.service") or ""
        xdg = os.path.join(env.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"),
                           "obsia-ui", ".env")
        local = os.path.join(depot, ".env") if depot else ""
        if local and os.path.isfile(local) and os.path.isfile(xdg):
            return None  # le déployeur refuse de choisir : rien n'est comparable
        return local if local and os.path.isfile(local) else xdg

    def contexte(self) -> dict:
        """Ce que les gestes emploient, avec les raisons de les griser."""
        mien = self.environ.get("OBSIA_UI_ENV", "")
        if not self.systemctl or not os.access(self.systemctl, os.X_OK):
            # Sans systemctl, le fichier du déployeur ne se compare pas : le
            # mode n'est pas proposé (on ne saurait pas qu'il sera lu).
            return {"raisons": ["systemctl-introuvable"] + ([] if mien and os.path.isfile(mien) else ["reglages-inconnus"]),
                    "reglages": None}
        raisons = []
        if self._show("LoadState", f"{self.unite}.timer") != "loaded":
            raisons.append("timer-absent")
        env = self.environnement_unite()
        if not env.get("OBSIA_UI_TRACE"):
            raisons.append("trace-absente")
        if not env.get("OBSIA_UI_DATA"):
            raisons.append("donnees-absentes")
        if not mien or not os.path.isfile(mien):
            raisons.append("reglages-inconnus")
        else:
            sien = self._reglages_du_deployeur(env)
            if not sien or os.path.realpath(sien) != os.path.realpath(mien):
                raisons.append("reglages-divergents")
        return {"raisons": raisons, "reglages": mien or None, "trace": env.get("OBSIA_UI_TRACE"),
                "donnees": env.get("OBSIA_UI_DATA")}

    def etat(self) -> dict:
        ctx = self.contexte()
        raisons = ctx["raisons"]
        reglages = ctx.get("reglages")
        mode = lire_mode(reglages) if reglages else None
        # Le mode ne dépend que du fichier de réglages : un déployeur grisé
        # (timer, trace, données) n'empêche pas de le choisir d'avance.
        raisons_mode = [r for r in raisons if r in RAISONS_FICHIER]
        if not reglages and not raisons_mode:
            raisons_mode.append("reglages-inconnus")
        if reglages and os.path.isfile(reglages) and not os.access(reglages, os.R_OK):
            raisons_mode.append("reglages-illisibles")
        elif reglages and porte_un_secret(reglages):
            raisons_mode.append("secret-non-migre")
        installer = any(r in RAISONS_INSTALLATION for r in raisons)
        return {"disponible": not raisons, "raisons": raisons, "unite": self.unite, "mode": mode,
                "mode_modifiable": not raisons_mode, "raisons_mode": raisons_mode,
                "commande_installation": (os.path.join(RACINE, "deploiement", "deployer.sh") + " installer-timer"
                                          if installer else None)}

    def demander(self) -> str:
        """Dépose une demande (identifiant, date) de façon atomique dans les
        données du déployeur, puis lance son unité sans attendre. Rend
        l'identifiant. Si le lancement échoue, la demande reste : le prochain
        passage du timer la servira."""
        ctx = self.contexte()
        dossier = ctx["donnees"]
        os.makedirs(dossier, exist_ok=True)
        identifiant = secrets.token_hex(6)
        fd, temporaire = tempfile.mkstemp(dir=dossier, prefix=".demande-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"id={identifiant}\ndate={time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n")
        os.chmod(temporaire, 0o600)
        os.replace(temporaire, os.path.join(dossier, FICHIER_DEMANDE))
        subprocess.Popen([self.systemctl, "--user", "start", "--no-block", f"{self.unite}.service"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=environnement_systemctl(os.environ), start_new_session=True)
        return identifiant

    def ligne_de_trace(self, identifiant: str) -> str | None:
        """La dernière ligne de la trace qui porte **cet** identifiant."""
        trace = self.contexte().get("trace")
        if not trace or not FORME_IDENTIFIANT.match(identifiant):
            return None
        try:
            with open(trace, "rb") as f:
                f.seek(max(0, os.path.getsize(trace) - OCTETS_DE_TRACE))
                texte = f.read().decode("utf-8", errors="replace")
        except OSError:
            return None
        marque = f" demande {identifiant} : "
        trouvees = [l for l in texte.splitlines() if marque in l]
        return trouvees[-1] if trouvees else None
