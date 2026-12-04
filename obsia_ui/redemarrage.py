"""Redémarrer l'interface (cadrage du menu « Mise à jour », M3, tranche U2).

L'interface trouve comment elle a été lancée, **au démarrage**, et ne devine
rien :

1. une **unité utilisateur** : le cgroup du processus (`/proc/self/cgroup`)
   est sous `user@<uid>.service/`, son dernier segment finit en `.service`, et
   le `ControlGroup` que `systemctl --user show` donne de cette unité est ce
   même cgroup. Le `MainPID` ne sert pas : c'est `sops exec-env`, le python en
   est un enfant (mesuré le 2026-11-27). Le geste : `systemctl --user restart
   --no-block <unité>` — systemd met le travail en file et le fait lui-même,
   hors du processus qui va mourir ;
2. sinon, `lancer-obsia-ui.sh` à côté du clone, lancé dans sa propre session ;
3. sinon, rien : le bouton est grisé, et la raison est dite.

`systemctl` est résolu en chemin absolu au démarrage, comme `git` en U1.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field

#: Le clone qui porte ce paquet — celui que U1 lit (`mise_a_jour`).
RACINE_PAR_DEFAUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOM_LANCEUR = "lancer-obsia-ui.sh"
DELAI_SYSTEMCTL = 5
#: L'instant où ce processus a chargé le module : sa « naissance », lue par la page.
DEMARRE_A = time.time()

#: Les raisons d'un bouton grisé, nommées comme les refus de U1.
RAISON_CGROUP_ILLISIBLE = "cgroup-illisible"
RAISON_PAS_UNE_UNITE = "pas-une-unite-utilisateur"
RAISON_SYSTEMCTL_INTROUVABLE = "systemctl-introuvable"
RAISON_CGROUP_DIFFERENT = "cgroup-ne-correspond-pas"
RAISON_LANCEUR_INTROUVABLE = "lanceur-introuvable"
#: Windows : ni cgroup ni systemd — pas de voie de redémarrage ici.
RAISON_PAS_POSIX = "pas-un-systeme-posix"
#: Rien ne prouve que l'unité où vit le processus sert ce clone (l'hôte d'une équipe, par
#: exemple) : on ne la relance pas, et on ne se rabat pas sur le lanceur.
RAISON_UNITE_ETRANGERE = "unite-etrangere"

#: Ce que le lanceur reçoit : de quoi tourner et ses réglages, jamais un
#: secret (il relit les siens par sops). Liste blanche, pas liste noire.
ENV_LANCEUR = ("PATH", "HOME", "XDG_RUNTIME_DIR", "LANG")
ENV_LANCEUR_OBSIA = ("OBSIA_UI_ENV", "OBSIA_UI_UNIT", "OBSIA_UI_SOPS", "OBSIA_UI_VENV",
                     "OBSIA_UI_TRACE", "OBSIA_UI_DATA", "OBSIA_UI_VERROU")
#: La sortie d'un lanceur, gardée dans le dossier de données pour dire un échec.
FICHIER_SORTIE = "redemarrage-sortie.log"


@dataclass
class Lanceur:
    """Comment redémarrer : `voie` vaut `unite`, `lanceur` ou `None` (grisé)."""

    voie: str | None
    commande: list[str] = field(default_factory=list)
    unite: str | None = None
    #: Pourquoi l'unité n'a pas été retenue (même quand le lanceur l'est), ou
    #: pourquoi rien ne l'a été.
    raisons: list[str] = field(default_factory=list)
    #: Le dernier redémarrage en échec : code de sortie et dernière ligne.
    echec: str | None = None

    def etat(self) -> dict:
        return {"disponible": self.voie is not None, "voie": self.voie,
                "unite": self.unite, "raisons": list(self.raisons), "echec": self.echec}


def lire_cgroup(chemin: str) -> str | None:
    """Le cgroup v2 (ligne `0::<chemin>`) du processus ; `None` sinon."""
    try:
        with open(chemin, encoding="utf-8") as f:
            for ligne in f:
                if ligne.startswith("0::"):
                    return ligne[3:].strip() or None
    except OSError:
        return None
    return None


def unite_du_cgroup(cgroup: str, uid: int) -> str | None:
    """L'unité utilisateur qui porte ce cgroup, ou `None` : le cgroup doit
    passer par `user@<uid>.service/` et finir par un segment `.service`.
    Une `session-N.scope` (un terminal) ou une unité système ne comptent pas."""
    marque = f"/user@{uid}.service/"
    if marque not in cgroup:
        return None
    dernier = cgroup.rstrip("/").rsplit("/", 1)[-1]
    return dernier if dernier.endswith(".service") else None


def environnement_systemctl(environ: dict) -> dict:
    """Ce que `systemctl --user` doit voir pour joindre le gestionnaire de
    l'utilisateur, et rien d'autre : aucun secret, aucune clé `OBSIA_UI_*`."""
    gardees = ("PATH", "HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
    env = {c: environ[c] for c in gardees if c in environ}
    env["LC_ALL"] = "C"
    return env


def lire_proprietes(sortie: str) -> dict:
    """`Clé=valeur` par ligne, telles que `systemctl show` les rend."""
    return dict(l.split("=", 1) for l in sortie.splitlines() if "=" in l)


def _chemin_execstart(valeur: str) -> str:
    """Le `path=` du premier ExecStart (`{ path=/x ; argv[]=… }`)."""
    for morceau in valeur.split(";"):
        morceau = morceau.strip().lstrip("{").strip()
        if morceau.startswith("path="):
            return morceau[5:].strip()
    return ""


def unite_porte_le_clone(proprietes: dict, unite: str, clone: str, environ: dict) -> bool:
    """Vrai si l'unité est **prouvée** servir ce clone : (a) son ExecStart
    lance `<clone>/lancer-obsia-ui.sh`, ou (b) `OBSIA_UI_UNIT` est déclaré
    et c'est son nom. Le WorkingDirectory ne prouve rien : un hôte étranger
    peut travailler dans le dépôt. Un nom déclaré différent refuse."""
    declaree = environ.get("OBSIA_UI_UNIT", "")
    if declaree:
        return declaree.removesuffix(".service") == unite.removesuffix(".service")
    execute = _chemin_execstart(proprietes.get("ExecStart", ""))
    return bool(execute) and os.path.realpath(execute) == os.path.join(os.path.realpath(clone), NOM_LANCEUR)


def detecter(proc_cgroup: str = "/proc/self/cgroup", systemctl: str | None = None,
             clone: str = RACINE_PAR_DEFAUT, uid: int | None = None) -> Lanceur:
    """La voie de redémarrage de ce processus, établie une fois."""
    if uid is None and not hasattr(os, "getuid"):
        # Windows : ni cgroup ni uid — la voie de redémarrage s'éteint nommée,
        # le serveur démarre quand même.
        return Lanceur(None, [], None, [RAISON_PAS_POSIX])
    uid = os.getuid() if uid is None else uid
    systemctl = systemctl if systemctl is not None else shutil.which("systemctl")
    systemctl = os.path.abspath(systemctl) if systemctl else None
    raisons: list[str] = []

    cgroup = lire_cgroup(proc_cgroup)
    unite = unite_du_cgroup(cgroup, uid) if cgroup else None
    if cgroup is None:
        raisons.append(RAISON_CGROUP_ILLISIBLE)
    elif unite is None:
        raisons.append(RAISON_PAS_UNE_UNITE)
    elif not systemctl or not os.access(systemctl, os.X_OK):
        raisons.append(RAISON_SYSTEMCTL_INTROUVABLE)
    else:
        try:
            r = subprocess.run([systemctl, "--user", "show", "-p", "ControlGroup", "-p", "WorkingDirectory",
                                "-p", "ExecStart", unite],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=DELAI_SYSTEMCTL, env=environnement_systemctl(os.environ))
            proprietes = lire_proprietes(r.stdout) if r.returncode == 0 else {}
        except (OSError, subprocess.TimeoutExpired):
            proprietes = {}
        if proprietes.get("ControlGroup") == cgroup:
            if not unite_porte_le_clone(proprietes, unite, clone, os.environ):
                # L'unité où je vis ne sert pas OBSIA-UI : ni elle, ni le lanceur.
                return Lanceur(None, [], None, [RAISON_UNITE_ETRANGERE])
            return Lanceur("unite", [systemctl, "--user", "restart", "--no-block", unite], unite, raisons)
        raisons.append(RAISON_CGROUP_DIFFERENT)

    lanceur = os.path.join(clone, NOM_LANCEUR)
    if os.path.isfile(lanceur) and os.access(lanceur, os.X_OK):
        return Lanceur("lanceur", [lanceur], None, raisons)
    raisons.append(RAISON_LANCEUR_INTROUVABLE)
    return Lanceur(None, [], None, raisons)


def environnement_lanceur(environ: dict) -> dict:
    """Liste blanche : PATH, HOME, XDG_RUNTIME_DIR, LANG et LC_*, et les
    réglages `OBSIA_UI_*` du lanceur. Aucun secret venu de sops."""
    return {c: v for c, v in environ.items()
            if c in ENV_LANCEUR or c.startswith("LC_") or c in ENV_LANCEUR_OBSIA}


def lancer(lanceur: Lanceur, dossier: str | None = None, noter=None) -> None:
    """Lance le redémarrage, **détaché** : sa propre session, sans les
    tubes du serveur (sa sortie va dans un fichier du dossier de données, pas
    dans un tube qu'un serveur mort casserait). Par l'unité, systemd fait le
    travail (`--no-block` ne fait que le mettre en file) ; par le lanceur, la
    nouvelle session lui survit à l'arrêt du serveur qu'il relance.

    Un fil attend la commande : si elle sort en échec alors que ce processus
    vit encore, le code et la dernière ligne sont retenus (`lanceur.echec`),
    passés à `noter` (le journal) et rendus à la page."""
    if not lanceur.commande:
        return
    lanceur.echec = None
    env = (environnement_systemctl(os.environ) if lanceur.voie == "unite"
           else environnement_lanceur(os.environ))
    sortie_chemin = os.path.join(dossier, FICHIER_SORTIE) if dossier else os.devnull
    try:
        if dossier:
            os.makedirs(dossier, exist_ok=True)
            # 0600 dès la création : la sortie d'un lanceur peut porter un secret.
            fd = os.open(sortie_chemin, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.fchmod(fd, 0o600)
            sortie = os.fdopen(fd, "wb")
        else:
            sortie = open(os.devnull, "wb")
        with sortie:
            proc = subprocess.Popen(lanceur.commande, stdin=subprocess.DEVNULL, stdout=sortie,
                                    stderr=subprocess.STDOUT, start_new_session=True, close_fds=True,
                                    cwd=os.path.dirname(lanceur.commande[0]) if lanceur.voie == "lanceur" else None,
                                    env=env)
    except OSError as exc:
        # Ni sortie ni commande : un échec dit, pas un fil qui meurt en silence.
        lanceur.echec = f"redémarrage non lancé : sortie {sortie_chemin} impossible à ouvrir ({type(exc).__name__})"
        if noter:
            noter(lanceur.echec)
        return

    def attendre():
        code = proc.wait()
        if code == 0:
            return
        # Le code et le chemin, jamais le contenu : la sortie peut porter un
        # secret, elle se lit sur la machine, pas dans la page.
        lanceur.echec = f"sortie en échec (code {code}) — voir {sortie_chemin}"
        if noter:
            noter(lanceur.echec)

    import threading
    threading.Thread(target=attendre, daemon=True).start()
