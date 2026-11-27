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
from dataclasses import dataclass, field

#: Le clone qui porte ce paquet — celui que U1 lit (`mise_a_jour`).
RACINE_PAR_DEFAUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOM_LANCEUR = "lancer-obsia-ui.sh"
DELAI_SYSTEMCTL = 5

#: Les raisons d'un bouton grisé, nommées comme les refus de U1.
RAISON_CGROUP_ILLISIBLE = "cgroup-illisible"
RAISON_PAS_UNE_UNITE = "pas-une-unite-utilisateur"
RAISON_SYSTEMCTL_INTROUVABLE = "systemctl-introuvable"
RAISON_CGROUP_DIFFERENT = "cgroup-ne-correspond-pas"
RAISON_LANCEUR_INTROUVABLE = "lanceur-introuvable"


@dataclass
class Lanceur:
    """Comment redémarrer : `voie` vaut `unite`, `lanceur` ou `None` (grisé)."""

    voie: str | None
    commande: list[str] = field(default_factory=list)
    unite: str | None = None
    #: Pourquoi l'unité n'a pas été retenue (même quand le lanceur l'est), ou
    #: pourquoi rien ne l'a été.
    raisons: list[str] = field(default_factory=list)

    def etat(self) -> dict:
        return {"disponible": self.voie is not None, "voie": self.voie,
                "unite": self.unite, "raisons": list(self.raisons)}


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


def detecter(proc_cgroup: str = "/proc/self/cgroup", systemctl: str | None = None,
             clone: str = RACINE_PAR_DEFAUT, uid: int | None = None) -> Lanceur:
    """La voie de redémarrage de ce processus, établie une fois."""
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
            r = subprocess.run([systemctl, "--user", "show", "-p", "ControlGroup", "--value", unite],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=DELAI_SYSTEMCTL, env=environnement_systemctl(os.environ))
            declare = r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            declare = ""
        if declare == cgroup:
            return Lanceur("unite", [systemctl, "--user", "restart", "--no-block", unite], unite, raisons)
        raisons.append(RAISON_CGROUP_DIFFERENT)

    lanceur = os.path.join(clone, NOM_LANCEUR)
    if os.path.isfile(lanceur) and os.access(lanceur, os.X_OK):
        return Lanceur("lanceur", [lanceur], None, raisons)
    raisons.append(RAISON_LANCEUR_INTROUVABLE)
    return Lanceur(None, [], None, raisons)


def lancer(lanceur: Lanceur) -> None:
    """Lance le redémarrage, **détaché** : sa propre session, sans les
    tubes du serveur. Par l'unité, systemd fait le travail (`--no-block` ne
    fait que le mettre en file) ; par le lanceur, la nouvelle session lui
    survit à l'arrêt du serveur qu'il relance."""
    if not lanceur.commande:
        return
    # Le lanceur relit lui-même ses secrets (sops) : il ne reçoit pas le jeton.
    env = (environnement_systemctl(os.environ) if lanceur.voie == "unite"
           else {c: v for c, v in os.environ.items() if c != "OBSIA_UI_TOKEN"})
    subprocess.Popen(lanceur.commande, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True,
                     cwd=os.path.dirname(lanceur.commande[0]) if lanceur.voie == "lanceur" else None,
                     env=env)
