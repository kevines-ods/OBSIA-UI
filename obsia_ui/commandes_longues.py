"""Les commandes longues, lancées par l'interface à la demande d'un agent (US-137).

Chacune vit dans sa propre unité systemd : elle survit à l'interface. Son journal et son
résultat s'écrivent dans deux fichiers, que l'interface relit. Un agent isolé passe par le
lanceur (`isolation.lancer_commande`), les autres par `systemd-run --user`, derrière les
murs que l'appelant donne. Rien ici ne décide si la commande a le droit de partir.
"""

from __future__ import annotations

import glob
import json
import math
import os
import re
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass

from . import isolation, masquage

#: Sur disque, et pas au dossier personnel : SELinux refuse à systemd les fichiers de
#: `~/.cache` et `~/.local/share` (éprouvé le 2026-12-30).
DOSSIER = f"/var/tmp/obsia-ui-{os.getuid() if hasattr(os, 'getuid') else 'sans-uid'}"  # Windows s'importe
SYSTEMD_RUN = ["/usr/bin/systemd-run", "--user"]
SYSTEMCTL = ["/usr/bin/systemctl", "--user"]
#: L'unité d'un agent isolé vit chez le gestionnaire de la machine ; la lire ne demande aucun droit.
SYSTEMCTL_ISOLE = ["/usr/bin/systemctl"]
DEPART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "depart_commande.py")
#: Ce que le réveil porte du journal, en caractères : sa fin.
FIN_MAX = 8_000
#: Un journal plus gros remplirait le disque : la commande s'arrête.
JOURNAL_MAX = 512 * 1024 * 1024
DELAI_ARRET = 20.0
#: Sans une ligne de plus au journal pendant ce temps, l'agent est prévenu ; elle continue (US-140).
SILENCE = 1800.0
#: Les deux signaux d'`attendre`. Le second est aussi la raison de l'arrêt.
MUETTE = "muette"
ECHEANCE = "elle n'avait pas fini dans le délai prévu"
#: Au-delà, systemd ne répond plus : on ne sait plus rien de la commande.
DELAI_MUET = 60.0
#: Une commande retrouvée n'a plus de processus à suivre : chaque pas interroge systemd.
PAS_REPRISE = 2.0
#: Tout compte lit les arguments d'un processus ; son environnement, lui seul.
_BASH = ["/bin/bash", "-c", 'eval "unset OBSIA_COMMANDE; $OBSIA_COMMANDE"']


class RefusCommande(Exception):
    """La commande n'est pas partie."""


@dataclass
class CommandeLongue:
    identifiant: str
    #: Le client de lancement ; `None` pour une commande retrouvée après un redémarrage.
    processus: subprocess.Popen | None = None
    isolee: bool = False
    #: Pourquoi l'interface l'arrête ; vide tant que personne ne l'a demandé.
    arret: str = ""
    #: Depuis quand systemd ne répond plus ; 0 s'il répond.
    muet_depuis: float = 0.0
    #: Quand l'arrêter, à l'horloge monotone : changer l'heure du poste n'y fait rien, et elle
    #: est la même pour l'interface suivante, jusqu'au redémarrage du poste.
    limite: float = math.inf
    #: Sa dernière sortie connue, à la même horloge ; 0 : le début de l'attente.
    derniere_sortie: float = 0.0
    #: L'agent a déjà été prévenu de son silence.
    signalee: bool = False

    @property
    def journal(self) -> str:
        return os.path.join(DOSSIER, f"{self.identifiant}.journal")

    @property
    def resultat(self) -> str:
        return os.path.join(DOSSIER, f"{self.identifiant}.resultat")


def unite(identifiant: str) -> str:
    return f"obsia-commande-{identifiant}.service"


def dossier() -> str:
    """Le dossier des journaux, créé au besoin. `/var/tmp` est à tous : un autre compte a pu
    prendre le nom avant nous, et lirait tout."""
    try:
        os.mkdir(DOSSIER, 0o700)
    except FileExistsError:
        pass
    except OSError as exc:
        raise RefusCommande(f"Le dossier des journaux ne se crée pas ({type(exc).__name__}).") from exc
    etat = os.lstat(DOSSIER)
    if not stat.S_ISDIR(etat.st_mode) or etat.st_uid != os.getuid() or stat.S_IMODE(etat.st_mode) & 0o077:
        raise RefusCommande(f"Le dossier des journaux ({DOSSIER}) n'est pas à l'interface seule : la commande ne part pas.")
    return DOSSIER


def masque() -> list[str]:
    """Ce qui cache les journaux à un bac qui voit le disque : ils sont à d'autres
    conversations. Le dossier se crée ici : né plus tard, le bac le verrait."""
    try:
        return ["--tmpfs", dossier()]
    except RefusCommande:
        return []  # pas à nous : aucun journal n'y naît


def _creer(chemin: str) -> int:
    return os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)


def lancer(commande: str, travail: str, dossier_donnees: str, env: dict[str, str],
           murs: list[str] | None = None, utilisateur: str = "", identifiant: str = "") -> CommandeLongue:
    """Lance et rend la main. `utilisateur` : l'agent isolé, qui a ses propres murs et son
    propre environnement ; sinon `murs` précède la commande. Une commande très longue peut
    faire attendre l'écriture de son texte : jamais depuis le fil d'une requête."""
    dossier()
    longue = CommandeLongue(identifiant or isolation._identifiant(dossier_donnees), isolee=bool(utilisateur))
    journal, resultat = longue.journal, longue.resultat
    try:
        with os.fdopen(_creer(journal), "wb") as j, os.fdopen(_creer(resultat), "wb") as r:
            if utilisateur:
                longue.processus = isolation.lancer_commande(utilisateur, commande, travail, dossier_donnees, j, r,
                                                             longue.identifiant)
            else:
                longue.processus = _lancer_ici(longue.identifiant, commande, travail, env, murs or [], j, r)
    except (OSError, isolation.RefusIsolation) as exc:
        for chemin in (journal, resultat):
            if os.path.exists(chemin):
                os.unlink(chemin)
        raison = str(exc) if isinstance(exc, isolation.RefusIsolation) else type(exc).__name__
        raise RefusCommande(f"La commande ne part pas : {raison}") from exc
    return longue


def _lancer_ici(identifiant, commande, travail, env, murs, journal, resultat) -> subprocess.Popen:
    processus = subprocess.Popen(
        [*SYSTEMD_RUN, "--quiet", "--pipe", "--wait", "--collect", "--service-type=exec",
         f"--unit={unite(identifiant)}", "--property=KillMode=control-group", "--property=TimeoutStopSec=3",
         "--property=SendSIGKILL=yes", "--property=MemoryMax=4G", "--property=TasksMax=1024",
         "--", sys.executable, "-I", DEPART],
        stdin=subprocess.PIPE, stdout=journal, stderr=resultat,
        # Rien des secrets du service ; de quoi joindre le gestionnaire de l'utilisateur.
        env={k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")})
    try:
        processus.stdin.write(json.dumps({"argv": [*murs, *_BASH], "dossier": travail,
                                          "env": {**env, "OBSIA_COMMANDE": commande}}).encode() + b"\n")
        processus.stdin.close()
    except OSError:
        pass  # refusée avant d'avoir lu : la raison est dans le résultat
    return processus


def terminee(commande: CommandeLongue) -> bool:
    """L'unité est finie. Le client de lancement ne suffit pas à le dire : systemd l'arrête
    avec le service de l'interface, pendant que la commande continue."""
    if commande.processus is not None and commande.processus.poll() is None:
        return False
    if _code(_resultat(commande)) is not None:
        return True
    try:
        etat = subprocess.run([*(SYSTEMCTL_ISOLE if commande.isolee else SYSTEMCTL), "show", "-p", "ActiveState",
                               "--value", unite(commande.identifiant)], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        etat = ""
    if etat:
        commande.muet_depuis = 0.0
        return etat in ("inactive", "failed")
    commande.muet_depuis = commande.muet_depuis or time.monotonic()
    return time.monotonic() - commande.muet_depuis > DELAI_MUET


def arreter(commande: CommandeLongue, raison: str = "arrêtée par la personne") -> bool:
    """Arrête l'unité entière. Retenté : systemd peut ne pas encore la connaître."""
    if terminee(commande):
        return True
    commande.arret = commande.arret or raison
    limite = time.monotonic() + DELAI_ARRET
    while time.monotonic() < limite:
        if commande.isolee:
            isolation.arreter_commande(commande.identifiant)
        else:
            try:
                subprocess.run([*SYSTEMCTL, "stop", unite(commande.identifiant)], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=DELAI_ARRET)
            except (OSError, subprocess.SubprocessError):
                pass  # retenté jusqu'à la limite
        essai = time.monotonic() + 0.3
        while time.monotonic() < essai:
            if terminee(commande):
                return True
            time.sleep(0.05)
    return False


def arreter_les_restantes(dossier_donnees: str, garder: frozenset[str] = frozenset()) -> int:
    """Au démarrage : les commandes de **cette** interface que plus personne ne suit
    (celles des agents isolés : `isolation.arreter_les_restants`), et leurs fichiers.
    `garder` : les identifiants que l'interface va suivre de nouveau."""
    instance, arretees = isolation._instance(dossier_donnees), 0
    try:
        sortie = subprocess.run([*SYSTEMCTL, "list-units", "--plain", "--no-legend", "--all",
                                 f"obsia-commande-{instance}*.service"],
                                capture_output=True, text=True, timeout=10).stdout
        for identifiant in set(re.findall(rf"obsia-commande-({instance}[0-9a-f]{{16}})\.service", sortie)) - garder:
            nom = unite(identifiant)
            arretees += subprocess.run([*SYSTEMCTL, "stop", nom], stdin=subprocess.DEVNULL, capture_output=True,
                                       timeout=DELAI_ARRET).returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass  # sans systemd, rien n'a pu être lancé
    for chemin in glob.glob(os.path.join(glob.escape(DOSSIER), f"{instance}*")):
        if os.path.isfile(chemin) and os.path.basename(chemin).partition(".")[0] not in garder:
            os.unlink(chemin)
    return arretees


def attendre(commande: CommandeLongue, pas: float = 1.0, signaler: Callable[[str], None] = lambda _: None) -> dict:
    """Attend la fin, puis rend l'issue. Un journal sans fin ou l'échéance arrêtent la
    commande, et l'arrêt se retente tant qu'il n'a pas abouti. `signaler` reçoit `MUETTE`,
    une fois au plus, et `ECHEANCE`, avant l'arrêt."""
    def dire(signal: str) -> None:
        try:
            signaler(signal)
        except Exception as exc:  # noqa: BLE001 — la commande tourne : son suivi ne se perd pas pour un avis
            print(f"commandes longues : signal « {signal} » non transmis ({type(exc).__name__})", file=sys.stderr)

    taille = _taille(commande)
    commande.derniere_sortie = commande.derniere_sortie or time.monotonic()
    while not terminee(commande):
        avant, taille, maintenant = taille, _taille(commande), time.monotonic()
        if taille != avant:
            commande.derniere_sortie = maintenant
        if taille > JOURNAL_MAX:
            arreter(commande, f"journal de plus de {JOURNAL_MAX // 1024 // 1024} Mo")
        elif maintenant >= commande.limite:
            if not commande.arret:
                dire(ECHEANCE)
            arreter(commande, ECHEANCE)
        elif not commande.signalee and maintenant - commande.derniere_sortie >= SILENCE:
            commande.signalee = True
            dire(MUETTE)
        time.sleep(pas)
    return issue(commande)


def _taille(commande: CommandeLongue) -> int:
    try:
        return os.path.getsize(commande.journal)
    except OSError:
        return 0


def silence_avant_reprise(commande: CommandeLongue) -> float:
    """Depuis combien de secondes le journal n'a pas bougé, pour une commande retrouvée :
    l'interface n'était pas là pour le voir."""
    try:
        return max(0.0, time.time() - os.path.getmtime(commande.journal))
    except OSError:
        return 0.0


def _resultat(commande: CommandeLongue) -> str:
    try:
        with open(commande.resultat, encoding="utf-8", errors="replace") as f:
            return f.read(20_000)
    except FileNotFoundError:
        return ""  # le ménage du système, pendant une longue coupure


def _code(brut: str) -> int | None:
    """Le code, s'il est écrit exactement. `sudo` peut avertir sur les lignes d'avant."""
    try:
        valeur = json.loads(brut.rsplit("\n", 1)[-1])
    except ValueError:
        return None
    if not isinstance(valeur, dict) or set(valeur) != {"code"} or type(valeur["code"]) is not int:
        return None
    return valeur["code"] if 0 <= valeur["code"] <= 255 else None


def issue(commande: CommandeLongue) -> dict:
    """`{etat, code, raison, fin}`. `finie` : elle a rendu son code, même si l'arrêt venait
    d'être demandé ; `arretee` ; `echeance` ; `non_partie` ; `interrompue` : tuée, personne ne l'a voulu."""
    brut = _resultat(commande)
    code = _code(brut)
    if code is not None:
        etat, raison = "finie", ""
    elif commande.arret:
        etat, raison = "echeance" if commande.arret == ECHEANCE else "arretee", commande.arret
    elif brut.strip():
        etat, raison = "non_partie", masquage.masquer(brut.strip()[-500:])[0]
    else:
        etat, raison = "interrompue", "systemd ne répond plus, son suivi est perdu" if commande.muet_depuis else ""
    return {"etat": etat, "code": code, "raison": raison, "fin": fin_du_journal(commande)}


def fin_du_journal(commande: CommandeLongue) -> str:
    """La fin du journal, secrets masqués avant la coupe : une coupe au milieu d'un jeton le
    rendrait méconnaissable."""
    marge = 4 * FIN_MAX
    if not os.path.exists(commande.journal):
        return ""
    with open(commande.journal, "rb") as f:
        taille = f.seek(0, os.SEEK_END)
        f.seek(max(0, taille - 2 * marge))
        texte = masquage.masquer(f.read().decode("utf-8", errors="replace"))[0]
    if taille <= FIN_MAX or len(texte) <= FIN_MAX:
        return texte
    return f"[… tronqué : la fin d'un journal de {taille} octets]\n{texte[-FIN_MAX:]}"


def oublier(commande: CommandeLongue) -> None:
    for chemin in (commande.journal, commande.resultat):
        if os.path.exists(chemin):
            os.unlink(chemin)
