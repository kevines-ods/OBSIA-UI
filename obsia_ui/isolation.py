"""Un agent, un utilisateur Linux (2026-12-25) — facultatif, sous Linux.

Sans réglage, claude, vibe et opencode tournent sous le compte de l'interface.
`OBSIA_UI_ISOLATION` nomme les utilisateurs mis en service (virgules) : un agent
rattaché à l'un d'eux part sous cet utilisateur, et c'est le système qui borne ce
qu'il lit et écrit.

- L'interface ne lance rien elle-même : un **lanceur** installé par
  l'administrateur de la machine (`deploiement/isolation/`), seul programme que
  sa règle `sudo` autorise, démarre chaque agent dans son unité systemd.
- Ce que l'agent reçoit (sa connexion, les barrières de son harness) part sur la
  **première ligne** de l'entrée, jamais sur la ligne de commande ni dans l'unité.
- L'arrêt passe par systemd : toute l'unité tombe, processus détachés compris.
- Fail-closed : réglée mais inutilisable, l'isolation refuse le départ. Jamais un
  repli sous le compte de l'interface.

Bibliothèque standard uniquement.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import BinaryIO, Optional

from . import acces, ouverture, pieces_jointes
from .providers.base import FournisseurMalConfigure

REGLAGE = "OBSIA_UI_ISOLATION"

#: Qui tourne sous quel utilisateur. Un agent absent ne démarre pas quand
#: l'isolation est réglée : ses droits ne seraient ceux de personne.
UTILISATEURS = {
    "administrateur": "obsia-admin",
    "batisseur": "obsia-code",
    "codeur": "obsia-code",
    "assistant": "obsia-notes",
    "visionnaire": "obsia-notes",
    "depanneur-accompagne": "obsia-notes",
    "contradicteur": "obsia-lecture",
}

#: Les dossiers du coffre fermés en écriture, les mêmes que ceux du lanceur : il refuse
#: un agent qui écrit s'il en manque un, car un dossier absent ne se ferme pas.
DOSSIERS_FERMES = ("PROJETS/tâches-planifiées", "PROJETS/skills-personnels", "_MAINTENANCE/courrier", "MEMOIRES/courrier")

#: Ce que pose `deploiement/isolation/installer.sh`.
LANCEUR = "/usr/local/libexec/obsia-ui/lanceur"
CONFIGURATION = "/etc/obsia-ui/isolation.json"
RENCONTRE = "/run/obsia-agents"
#: Comment l'interface appelle le lanceur ; `-n` : jamais de mot de passe attendu.
APPEL = ["/usr/bin/sudo", "-n", LANCEUR]

#: Les seules variables transmises à l'agent isolé, par harness. Le reste (chemins,
#: dossier personnel, langue) est construit de l'autre côté ; la connexion de
#: l'interface à un fournisseur ne passe jamais.
TRANSMISES = {
    "claude": frozenset({"CLAUDE_CODE_OAUTH_TOKEN"}),
    "vibe": frozenset({"VIBE_ENABLE_SUBAGENTS"}),
    "opencode": frozenset({"OPENCODE_CONFIG_CONTENT"}),
}
_SECRET_MCP = re.compile(r"OBSIA_MCP_SECRET_[0-9]+")

DELAI_ENTREE_FERMEE = 2.0
DELAI_ARRET = 20.0


class RefusIsolation(FournisseurMalConfigure):
    """L'agent ne part pas : l'isolation réglée ne peut pas être tenue."""


def actifs() -> frozenset[str]:
    """Les utilisateurs mis en service. Un nom inconnu refuse tout : une faute de
    frappe laisserait un agent sous le compte de l'interface sans le dire."""
    noms = frozenset(n.strip() for n in os.environ.get(REGLAGE, "").split(",") if n.strip())
    inconnus = noms - set(UTILISATEURS.values())
    if inconnus:
        raise RefusIsolation(
            f"{REGLAGE} nomme un utilisateur inconnu : {', '.join(sorted(inconnus))}. "
            f"Connus : {', '.join(sorted(set(UTILISATEURS.values())))}.")
    return noms


def utilisateur_de(agent: str) -> str:
    """L'utilisateur Linux de cet agent, ou vide s'il part sous le compte de
    l'interface (isolation non réglée, ou son utilisateur pas encore en service)."""
    en_service = actifs()
    if not en_service:
        return ""
    utilisateur = UTILISATEURS.get(agent)
    if utilisateur is None:  # un nom vide aussi : jamais un départ sans savoir pour qui
        raise RefusIsolation(
            f"L'agent « {agent} » n'est rattaché à aucun utilisateur Linux : il ne démarre pas "
            f"tant que l'isolation est réglée ({REGLAGE}).")
    return utilisateur if utilisateur in en_service else ""


def utilisateur_affiche(agent: str) -> str:
    """Pour l'écran : ne lève jamais, le refus se dit au lancement."""
    try:
        return utilisateur_de(agent)
    except RefusIsolation:
        return ""


def exiger(utilisateur: str, coffre: str) -> None:
    """L'installation peut-elle porter cet utilisateur, sur ce coffre ?"""
    suite = " L'agent ne part pas sous le compte de l'interface à la place."
    try:
        with open(CONFIGURATION, encoding="utf-8") as f:
            pose = json.load(f)
        installes, coffre_pose = list(pose["utilisateurs"]), str(pose["coffre"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RefusIsolation(
            f"L'isolation est réglée pour « {utilisateur} », mais elle n'est pas installée "
            f"({CONFIGURATION} : {type(exc).__name__}).{suite}") from exc
    if not os.access(LANCEUR, os.X_OK):
        raise RefusIsolation(f"Le lanceur des agents isolés est absent ({LANCEUR}).{suite}")
    if utilisateur not in installes:
        raise RefusIsolation(f"L'utilisateur « {utilisateur} » n'est pas installé.{suite}")
    if os.path.realpath(coffre) != os.path.realpath(coffre_pose):
        raise RefusIsolation(f"Le lanceur a été installé pour un autre coffre.{suite}")
    if not os.path.isdir(os.path.join(RENCONTRE, utilisateur)):
        raise RefusIsolation(f"Le dossier de rencontre de « {utilisateur} » manque sous {RENCONTRE}.{suite}")
    if utilisateur != "obsia-lecture":
        for ferme in DOSSIERS_FERMES:
            try:
                os.makedirs(os.path.join(coffre, ferme), exist_ok=True)
            except OSError as exc:
                raise RefusIsolation(f"« {ferme} » manque dans le coffre et ne se crée pas "
                                     f"({type(exc).__name__}).{suite}") from exc


def juger_acces(regles: dict) -> None:
    """Le lanceur installé accepterait-il ces règles ? Lève `ValueError` avec sa raison."""
    try:
        r = subprocess.run([*APPEL, "juger", json.dumps(regles, ensure_ascii=False)], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=DELAI_ARRET)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"Le lanceur des agents isolés ne répond pas ({type(exc).__name__}).") from exc
    if r.returncode:
        raise ValueError(r.stderr.strip()[-400:] or f"Le lanceur a refusé ces règles (code {r.returncode}).")


def nom_du_jeton_claude(utilisateur: str) -> str:
    """La variable du service qui porte la connexion de claude de cet utilisateur.
    `OBSIA_UI_*` : aucun agent ne la reçoit sous ce nom."""
    return "OBSIA_UI_JETON_CLAUDE_" + utilisateur.upper().replace("-", "_")


# ------------------------------------------------------- le dossier de travail

def dossier_de_travail(utilisateur: str, dossier_donnees: str = "") -> str:
    """Le dossier d'un sous-agent isolé : à l'interface, ouvert à son seul
    utilisateur. Le parent porte le setgid : le groupe s'hérite. Son nom porte
    l'instance, qui le retrouve après un arrêt brutal."""
    parent = os.path.join(RENCONTRE, utilisateur)
    dossier = tempfile.mkdtemp(prefix=f"travail-{_instance(dossier_donnees)}_", dir=parent)
    os.chmod(dossier, 0o770)
    if os.stat(dossier).st_gid != os.stat(parent).st_gid:
        os.rmdir(dossier)
        raise RefusIsolation(f"Le dossier de rencontre de « {utilisateur} » est mal réglé (groupe).")
    return dossier


def ranger(dossier: str, utilisateur: str) -> None:
    """Jette le dossier de travail. Ce que l'agent y a créé lui appartient : le
    ménage se fait alors sous son utilisateur."""
    shutil.rmtree(dossier, ignore_errors=True)
    if not os.path.isdir(dossier):
        return
    try:
        subprocess.run([*APPEL, "lancer", utilisateur, "menage", os.path.basename(dossier),
                        _identifiant(""), "{}"], input=b"{}\n", capture_output=True, timeout=DELAI_ARRET)
    except (OSError, subprocess.SubprocessError):
        pass
    shutil.rmtree(dossier, ignore_errors=True)


# ------------------------------------------------------------- les notes ouvertes

def _sans_lever(quoi: str, geste) -> None:
    """Un droit qui ne s'ouvre pas ne coupe pas la réponse : il se dit au journal."""
    try:
        geste()
    except (OSError, subprocess.SubprocessError, RefusIsolation) as exc:
        print(f"isolation : ouvrir {quoi} a échoué ({type(exc).__name__}).", file=sys.stderr)


def ouvrir_ses_notes(utilisateur: str, dossier_donnees: str) -> None:
    """Rend modifiable par la personne ce que cet utilisateur a écrit dans le coffre. Le
    lanceur le fait sous lui, derrière les mêmes murs : lui seul peut changer ses droits."""
    def geste() -> None:
        subprocess.run([*APPEL, "lancer", utilisateur, "ouvrir", "coffre", _identifiant(dossier_donnees),
                        json.dumps(acces.lire(dossier_donnees), ensure_ascii=False)],
                       input=b"{}\n", capture_output=True, timeout=DELAI_ARRET, check=True)
    try:
        _sans_lever(f"les notes de « {utilisateur} »", geste)
    except acces.AccesIllisibles as exc:
        print(f"isolation : {exc}", file=sys.stderr)


# -------------------------------------------------------------- le lancement

def _instance(dossier_donnees: str) -> str:
    """Deux interfaces sur la machine ne s'arrêtent pas leurs agents."""
    return hashlib.sha256(os.path.realpath(dossier_donnees).encode()).hexdigest()[:8] if dossier_donnees else "0" * 8


def _identifiant(dossier_donnees: str) -> str:
    return _instance(dossier_donnees) + secrets.token_hex(8)


class Lancement:
    """Ce qu'il faut pour lancer **un** agent isolé, puis l'arrêter."""

    def __init__(self, utilisateur: str, harness: str, dossier: str, dossier_donnees: str = "",
                 bac: Optional[dict] = None, conversation: str = "") -> None:
        self.utilisateur, self.harness, self.dossier = utilisateur, harness, dossier
        self.bac = bac
        self.identifiant = _identifiant(dossier_donnees)
        self.dossier_donnees = dossier_donnees
        #: La conversation servie, tour délégué compris ; vide pour un sous-agent, lancé à part.
        self.conversation = conversation
        #: Ses copies de pièces jointes. Nom au hasard : l'identifiant, lui, se lit dans la
        #: liste des unités, et un autre agent du même utilisateur ouvrirait le dossier.
        self._pieces = os.path.join(RENCONTRE, utilisateur, f"pieces-{_identifiant(dossier_donnees)}")
        self._acces()  # un refus se dit tout de suite

    def _acces(self) -> dict:
        """Relus à chaque départ : une conversation ouverte relance son agent plus tard."""
        try:
            return acces.lire(self.dossier_donnees)
        except acces.AccesIllisibles as exc:
            raise RefusIsolation(f"{exc} L'agent ne part pas.") from exc

    @property
    def argv(self) -> list[str]:
        parent = os.path.join(RENCONTRE, self.utilisateur)
        dossier = os.path.basename(self.dossier) if os.path.dirname(self.dossier) == parent else "coffre"
        programme = self.harness + ("-bac" if self.bac else "")
        return [*APPEL, "lancer", self.utilisateur, programme, dossier, self.identifiant,
                json.dumps(self._acces(), ensure_ascii=False)]

    def premiere_ligne(self, environnement: dict[str, str]) -> str:
        """Ce qui part avant le premier message, en une ligne."""
        permises = TRANSMISES.get(self.harness, frozenset())
        variables = {k: v for k, v in environnement.items()
                     if k in permises or _SECRET_MCP.fullmatch(k)}
        if self.harness == "claude":
            variables.pop("CLAUDE_CODE_OAUTH_TOKEN", None)  # celui de l'interface, s'il existe
            nom = nom_du_jeton_claude(self.utilisateur)
            jeton = os.environ.get(nom, "").strip()
            if not jeton:
                raise RefusIsolation(
                    f"claude n'a pas de connexion pour « {self.utilisateur} » : {nom} est absente du "
                    "fichier de secrets. L'agent ne part pas avec celle de l'interface.")
            variables["CLAUDE_CODE_OAUTH_TOKEN"] = jeton
        return json.dumps({"variables": variables, **(self.bac or {})}) + "\n"

    @property
    def _ecrit(self) -> bool:
        """Un sous-agent, dans son dossier de travail, n'écrit pas dans le coffre."""
        return self.utilisateur != "obsia-lecture" and os.path.dirname(self.dossier) != os.path.join(
            RENCONTRE, self.utilisateur)

    def avant_le_tour(self) -> None:
        """Ce que la personne a écrit trop fermé s'ouvre à l'agent (`ouverture`)."""
        if self._ecrit:
            _sans_lever("tes notes à l'agent", lambda: ouverture.ouvrir(self.dossier, aussi_prives=False))

    def apres_le_tour(self) -> None:
        """Et ce que l'agent a écrit, à la personne."""
        if self._ecrit:
            ouvrir_ses_notes(self.utilisateur, self.dossier_donnees)

    def remettre_les_pieces(self, texte: str) -> str:
        """`texte`, où chaque pièce jointe de **cette** conversation est remplacée par une
        copie que l'agent peut lire : l'original est chez l'interface, qui lui est fermée.
        Une pièce qui ne se copie pas garde son chemin, et l'agent dira ne pas la lire."""
        if not self.conversation:
            return texte
        origine = pieces_jointes.dossier_hors_chantier(self.dossier_donnees, self.conversation)

        def remettre(m: re.Match) -> str:
            copie = os.path.join(self._pieces, m[1])
            _sans_lever("une pièce jointe à l'agent", lambda: self._copier(m[0], copie))
            return copie if os.path.isfile(copie) else m[0]
        # Les noms sont ceux d'`assainir` : ni espace ni barre, et une extension au bout.
        return re.sub(re.escape(origine + os.sep) + r"([A-Za-z0-9_-][A-Za-z0-9._-]*\.[a-z]+)", remettre, texte)

    def _copier(self, source: str, copie: str) -> None:
        if os.path.exists(copie):
            return
        # Ce seul utilisateur lit, par le groupe hérité du dossier de rencontre (setgid). La
        # copie y naît donc, puis se déplace : dans `_pieces`, Linux a retiré ce bit, car
        # l'interface n'est pas membre du groupe.
        os.makedirs(self._pieces, exist_ok=True)
        os.chmod(self._pieces, 0o750)
        provisoire = f"{self._pieces}.partiel"
        try:
            shutil.copyfile(source, provisoire)
            os.chmod(provisoire, 0o640)
            if os.stat(provisoire).st_gid != os.stat(os.path.dirname(provisoire)).st_gid:
                raise RefusIsolation(f"Le dossier de rencontre de « {self.utilisateur} » est mal réglé (groupe).")
            os.replace(provisoire, copie)
        finally:
            if os.path.exists(provisoire):
                os.unlink(provisoire)

    def reprendre_les_pieces(self) -> None:
        shutil.rmtree(self._pieces, ignore_errors=True)

    def arreter(self, processus: subprocess.Popen) -> None:
        """Fermer l'entrée, attendre un peu, puis arrêter l'unité entière. Le
        lanceur tourne sous un autre compte : `kill` serait refusé."""
        try:
            if processus.stdin and not processus.stdin.closed:
                processus.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            processus.wait(timeout=DELAI_ENTREE_FERMEE)
        except subprocess.TimeoutExpired:
            pass
        else:
            return
        # Retenté : au premier essai, systemd peut ne pas encore connaître l'unité.
        limite = time.monotonic() + DELAI_ARRET
        while time.monotonic() < limite:
            arreter_unite(self.identifiant)
            try:
                processus.wait(timeout=DELAI_ENTREE_FERMEE)
                return
            except subprocess.TimeoutExpired:
                continue
        print(f"isolation : l'agent {self.identifiant} ne s'est pas arrêté", file=sys.stderr)


#: Où naît ce que systemd reçoit ; SELinux lui refuse le dossier personnel.
JOURNAUX = "/var/tmp/"


def _pour_systemd(fichier: BinaryIO) -> bool:
    import fcntl  # absent de Windows, où ce module s'importe quand même
    ajout = fcntl.fcntl(fichier, fcntl.F_GETFL) & (os.O_ACCMODE | os.O_APPEND) == os.O_WRONLY | os.O_APPEND
    return ajout and os.readlink(f"/proc/self/fd/{fichier.fileno()}").startswith(os.path.join(os.path.realpath(JOURNAUX), ""))


def lancer_commande(utilisateur: str, commande: str, dossier: str, dossier_donnees: str,
                    journal: BinaryIO, resultat: BinaryIO, identifiant: str) -> subprocess.Popen:
    """Une commande longue, sous l'utilisateur de son agent et derrière les mêmes murs. Elle
    écrit elle-même dans les deux fichiers : elle survit à l'interface. `resultat` porte
    `{"code": n}` à la fin, la raison si elle n'est pas partie, rien si elle est arrêtée ou
    tuée (mémoire, signal) : seul qui a demandé l'arrêt peut dire lequel des deux.
    Les deux naissent sous `/var/tmp`, ouverts en **ajout seul** : SELinux refuse les autres à
    systemd, qui y perd son bus. Plus aucune unité ne part alors sur la machine."""
    if not (_pour_systemd(journal) and _pour_systemd(resultat)):
        raise RefusIsolation(f"Le journal d'une commande s'ouvre en ajout seul, sous {JOURNAUX}. La commande ne part pas.")
    try:
        regles = acces.lire(dossier_donnees)
    except acces.AccesIllisibles as exc:
        raise RefusIsolation(f"{exc} La commande ne part pas.") from exc
    processus = subprocess.Popen([*APPEL, "lancer", utilisateur, "commande", "coffre", identifiant,
                                  json.dumps(regles, ensure_ascii=False)],
                                 stdin=subprocess.PIPE, stdout=journal, stderr=resultat,
                                 # Rien du serveur : ses secrets vivent dans son environnement.
                                 env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    try:
        processus.stdin.write(json.dumps({"commande": commande, "dossier": dossier}).encode() + b"\n")
        processus.stdin.close()
    except OSError:
        pass  # refusée avant d'avoir lu : la raison est dans `resultat`
    return processus


def arreter_commande(identifiant: str) -> bool:
    return arreter_unite(identifiant, "arreter-commande")


def arreter_unite(identifiant: str, ordre: str = "arreter") -> bool:
    try:
        return subprocess.run([*APPEL, ordre, identifiant], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=DELAI_ARRET).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def arreter_les_restants(dossier_donnees: str, garder: frozenset[str] = frozenset()) -> int:
    """Au démarrage : les agents qu'une interface tuée net a laissés, et leurs
    dossiers de travail. Seulement ceux de **cette** instance. `garder` : les commandes
    longues que l'interface suit de nouveau."""
    if not os.environ.get(REGLAGE, "").strip():
        return 0
    instance = _instance(dossier_donnees)
    try:
        sortie = subprocess.run(
            ["systemctl", "list-units", "--plain", "--no-legend", "--all",
             f"obsia-agent-{instance}*.service", f"obsia-commande-{instance}*.service"],
            capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    motif = re.compile(rf"obsia-(agent|commande)-({instance}[0-9a-f]{{16}})\.service")
    arretes = sum(arreter_unite(i) if sorte == "agent" else arreter_commande(i)
                  for sorte, i in motif.findall(sortie)
                  if sorte == "agent" or i not in garder)
    for utilisateur in actifs():
        for dossier in glob.glob(os.path.join(
                RENCONTRE, utilisateur, f"travail-{_instance(dossier_donnees)}_*")):
            ranger(dossier, utilisateur)
        for dossier in glob.glob(os.path.join(RENCONTRE, utilisateur, f"pieces-{_instance(dossier_donnees)}*")):
            if dossier.endswith(".partiel"):
                os.unlink(dossier)
            else:
                shutil.rmtree(dossier, ignore_errors=True)
        # Tuée net, l'interface n'a pas rendu ce que l'agent venait d'écrire.
        if utilisateur != "obsia-lecture":
            ouvrir_ses_notes(utilisateur, dossier_donnees)
    return arretes


# ---------------------------------------------------------- la prise du relais

def dossier_des_prises(utilisateur: str) -> str:
    """Où le relais ouvre la prise d'un pont pour cet utilisateur ; vide si le
    nom n'est pas en service ou si le dossier n'est pas celui attendu."""
    if utilisateur not in UTILISATEURS.values():
        return ""
    dossier = os.path.join(RENCONTRE, utilisateur)
    try:
        etat = os.stat(dossier)
    except OSError:
        return ""
    # À l'interface, et sans écriture pour les autres : personne d'autre n'y pose
    # une prise à la place du relais.
    if etat.st_uid != os.getuid() or etat.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        return ""
    return dossier
