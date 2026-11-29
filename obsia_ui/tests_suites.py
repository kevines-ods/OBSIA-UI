"""« Tests » (cadrage du menu de l'interface, miroir du déployeur).

Le lancement des suites vit dans sa propre unité systemd, `obsia-ui-tests`,
posée par `deploiement/tester.sh installer-timer`. L'interface ne tourne jamais
les suites elle-même : elle lit l'état de l'unité (`systemctl --user show`),
elle montre la commande d'installation quand l'unité ou ses chemins manquent,
et « Lancer les tests » dépose une **demande** (identifiant atomique) dans le
dossier de données de l'unité, puis lance l'unité — qui consomme la demande,
tourne les suites et trace le verdict sous la forme « demande <id> : … ».

**L'interface et l'unité lisent les mêmes chemins** : l'interface lit
l'environnement de l'unité (`systemctl --user show -p Environment`), variable
par variable, déséchappé — rien ne se devine. Un geste dont une supposition
échoue est grisé, avec sa raison.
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

NOM_PAR_DEFAUT = "obsia-ui-tests"
#: Le clone qui porte ce paquet : la commande d'installation du timer y vit.
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: Les raisons qui se règlent en (ré)installant le timer : la page affiche la commande.
RAISONS_INSTALLATION = ("service-absent", "clone-absent", "trace-absente", "donnees-absentes")
FICHIER_DEMANDE = "demande-de-tests"
DELAI_SYSTEMCTL = 10
#: La fin de la trace qu'on relit pour trouver la ligne d'une demande.
OCTETS_DE_TRACE = 256 * 1024
#: Un identifiant de demande : ce que l'interface tire, rien d'autre.
FORME_IDENTIFIANT = re.compile(r"^[0-9a-f]{12}$")


def environnement_systemctl(environ: dict) -> dict:
    """Ce que `systemctl --user` doit voir, et aucun secret."""
    env = {c: environ[c] for c in ("PATH", "HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if c in environ}
    env["LC_ALL"] = "C"
    return env


class Tests:
    """L'unité des suites de tests, vue de l'interface. `systemctl` est résolu au
    démarrage ; l'état, lui, se relit à chaque lecture (un timer installé après
    le lancement de l'interface se voit)."""

    def __init__(self, systemctl: str | None = None, unite: str | None = None,
                 environ: dict | None = None) -> None:
        self.environ = dict(os.environ if environ is None else environ)
        self.systemctl = systemctl if systemctl is not None else shutil.which("systemctl")
        self.systemctl = os.path.abspath(self.systemctl) if self.systemctl else None
        self.unite = unite or self.environ.get("OBSIA_UI_TESTS") or NOM_PAR_DEFAUT

    def _show(self, propriete: str, nom: str) -> str | None:
        try:
            r = subprocess.run([self.systemctl, "--user", "show", "-p", propriete, "--value", nom],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=DELAI_SYSTEMCTL, env=environnement_systemctl(os.environ))
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    def environnement_unite(self) -> dict:
        """L'environnement de l'unité des tests, déséchappé par shlex : une
        valeur entre guillemets peut porter une espace."""
        brut = self._show("Environment", f"{self.unite}.service") or ""
        try:
            mots = shlex.split(brut)
        except ValueError:
            return {}
        return dict(m.split("=", 1) for m in mots if "=" in m)

    def contexte(self) -> dict:
        """Ce que les gestes emploient, avec les raisons de les griser."""
        if not self.systemctl or not os.access(self.systemctl, os.X_OK):
            return {"raisons": ["systemctl-introuvable"]}
        raisons = []
        if self._show("LoadState", f"{self.unite}.service") != "loaded":
            raisons.append("service-absent")
        env = self.environnement_unite()
        if not env.get("OBSIA_UI_CLONE_TESTS"):
            raisons.append("clone-absent")
        if not env.get("OBSIA_UI_TRACE_TESTS"):
            raisons.append("trace-absente")
        if not env.get("OBSIA_UI_DATA_TESTS"):
            raisons.append("donnees-absentes")
        return {"raisons": raisons, "clone": env.get("OBSIA_UI_CLONE_TESTS"),
                "trace": env.get("OBSIA_UI_TRACE_TESTS"), "donnees": env.get("OBSIA_UI_DATA_TESTS"),
                "secrets_commun": env.get("OBSIA_UI_SECRETS_COMMUN")}

    def etat(self) -> dict:
        ctx = self.contexte()
        raisons = ctx["raisons"]
        installer = any(r in RAISONS_INSTALLATION for r in raisons)
        return {"disponible": not raisons, "raisons": raisons, "unite": self.unite,
                "commande_installation": (os.path.join(RACINE, "deploiement", "tester.sh") + " installer-timer"
                                          if installer else None),
                "clone": ctx.get("clone"), "trace": ctx.get("trace"),
                "automatique": self._automatique(), "dernier_passage": self.dernier_passage()}

    def _automatique(self) -> bool:
        """Le timer est-il activé et actif (les suites se relancent seules) ?"""
        if not self.systemctl:
            return False
        return (self._show("UnitFileState", f"{self.unite}.timer") == "enabled"
                and self._show("ActiveState", f"{self.unite}.timer") == "active")

    def dernier_passage(self) -> str | None:
        """La dernière ligne de la trace qui rend un verdict (sans demande),
        pour l'afficher sans attendre : « testé … », « échec … » ou
        « passage sauté … »."""
        trace = self.contexte().get("trace")
        if not trace:
            return None
        try:
            with open(trace, "rb") as f:
                f.seek(max(0, os.path.getsize(trace) - OCTETS_DE_TRACE))
                texte = f.read().decode("utf-8", errors="replace")
        except OSError:
            return None
        trouvees = [l for l in texte.splitlines() if any(m in l for m in (" testé ", " échec ", " passage sauté "))]
        return trouvees[-1] if trouvees else None

    def demander(self) -> str:
        """Dépose une demande (identifiant, date) de façon atomique dans les
        données de l'unité, puis lance l'unité sans attendre. Rend
        l'identifiant. Si le lancement échoue, la demande reste : le prochain
        passage du timer la servira."""
        ctx = self.contexte()
        dossier = ctx["donnees"]
        os.makedirs(dossier, exist_ok=True)
        identifiant = secrets.token_hex(6)
        fd, temporaire = tempfile.mkstemp(dir=dossier, prefix=".demande-tests-")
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
