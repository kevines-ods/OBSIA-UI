"""Le pont `admin` (2026-11-24, décision de l'utilisateur) — ssh par le relais.

Une version cochée « accès distant » (`versions._acces_distant`) lance ssh,
scp et rsync vers les machines du homelab depuis le bac du harnais. Depuis le
2026-12-27 (P2), la case n'ôte plus les cartes : une par machine consultée, une par
modification, comme pour tout agent (`lecture_distante`). Ce module tient ce qui rend cela possible sans rien ouvrir d'autre :

- **un agent ssh propre à l'interface** (`ssh-agent -a`), démarré à la première
  commande qui en a besoin et arrêté avec elle, même tuée net ; chargé des clés que `~/.ssh/config` nomme (`IdentityFile`). Le bac reçoit sa
  socket, jamais les fichiers de clés : le modèle *utilise* les clés, il ne
  les *lit* pas ;
- **la liste du pont `admin`** : les `HostName` (et `Port`) de `~/.ssh/config`,
  déclarée au relais (`relais.declarer_pont`) — une machine absente est
  refusée et consignée ;
- **un dossier ssh pour le bac** : une configuration qui pose `ProxyCommand`
  vers le transféreur du relais (`127.0.0.1:3128` dans le netns du bac), puis
  inclut la vraie configuration ; `known_hosts` et les clés **publiques**
  (pour que ssh choisisse la bonne clé de l'agent).

Limite assumée (décision n°4) : une fois la session ouverte, ce qui s'exécute
sur la machine distante n'est pas inspecté ; le journal du relais dit quelle
machine a été jointe, et quand. Bibliothèque standard seule.
"""
from __future__ import annotations

import contextlib
import glob
import os
import secrets
import shutil
import signal
import subprocess
import threading
import time
from typing import Optional

from . import relais as module_relais

PONT = "admin"
CONFIG_SSH = os.path.expanduser("~/.ssh/config")

#: Le client de proxy, exécuté par ssh dans le bac : un tunnel CONNECT vers le
#: transféreur du relais, puis la copie des octets dans les deux sens.
SOURCE_PROXY = """import os, select, socket, sys
hote, port = sys.argv[1], sys.argv[2]
s = socket.create_connection(("127.0.0.1", 3128))
s.sendall(("CONNECT %s:%s HTTP/1.1\\r\\nHost: %s:%s\\r\\n\\r\\n" % (hote, port, hote, port)).encode())
tete = b""
while b"\\r\\n\\r\\n" not in tete:
    bout = s.recv(1)
    if not bout:
        sys.exit("relais : connexion fermée")
    tete += bout
if b" 200" not in tete.split(b"\\r\\n", 1)[0]:
    sys.exit("relais : " + tete.split(b"\\r\\n", 1)[0].decode(errors="replace") + " (machine hors liste du pont admin ?)")
entree, sortie = sys.stdin.buffer.raw, sys.stdout.buffer.raw
while True:
    pret, _, _ = select.select([s, entree], [], [])
    if s in pret:
        bout = s.recv(65536)
        if not bout:
            break
        sortie.write(bout)
    if entree in pret:
        bout = os.read(entree.fileno(), 65536)
        if not bout:
            s.shutdown(socket.SHUT_WR)
            entree = None
            pret = []
            while True:
                bout = s.recv(65536)
                if not bout:
                    sys.exit(0)
                sortie.write(bout)
        s.sendall(bout)
"""


def lire_config(chemin: str) -> list[dict]:
    """Les blocs `Host` d'une configuration ssh : alias, `HostName`, `Port`,
    `IdentityFile` (premier niveau seulement ; `Include` n'est pas suivi)."""
    blocs: list[dict] = []
    courant: Optional[dict] = None
    try:
        lignes = open(chemin, encoding="utf-8").read().splitlines()
    except OSError:
        return []
    for ligne in lignes:
        mots = ligne.strip().split(None, 1)
        if len(mots) != 2 or mots[0].startswith("#"):
            continue
        cle, valeur = mots[0].lower(), mots[1].strip()
        if cle == "host":
            courant = {"alias": valeur, "hostname": "", "port": "22", "cles": []}
            blocs.append(courant)
        elif courant is not None and cle == "hostname":
            courant["hostname"] = valeur
        elif courant is not None and cle == "port":
            courant["port"] = valeur
        elif courant is not None and cle == "identityfile":
            courant["cles"].append(os.path.expanduser(valeur))
    return blocs


def liste_du_pont(blocs: list[dict]) -> list[str]:
    """`hôte:port` des machines nommées — sans motif (`*`, `?`) : la liste du
    relais est une égalité exacte."""
    liste = []
    for b in blocs:
        hote = b["hostname"] or b["alias"]
        if any(c in hote for c in "*?% ") or not b["port"].isdigit():
            continue
        entree = f"{hote}:{b['port']}"
        if entree not in liste:
            liste.append(entree)
    return liste


class AgentAdmin:
    """L'agent ssh de l'interface et le dossier ssh du bac. `demarrer` est
    idempotent ; sans `ssh-agent` ou sans configuration, `disponible` est faux
    et le pont `admin` ne s'ouvre pas (les commandes ssh retombent sur les
    règles ordinaires : carte, et pas de sortie)."""

    def __init__(self, dossier: str, config_ssh: str = "") -> None:
        self.dossier = os.path.abspath(dossier)
        self.config_ssh = config_ssh or CONFIG_SSH
        #: Seule dans son dossier, que le bac monte : une socket montée par inode serait
        #: morte pour une commande longue dès que l'agent est relancé.
        self.socket = os.path.join(self.dossier, "agent", "agent.sock")
        #: Le nom que l'agent en cours a posé, et qu'il efface en mourant. Tué net, un
        #: serveur laisse le sien vivre quelques secondes : sous un nom commun, il
        #: emporterait la prise de son remplaçant.
        self._sienne = ""
        self.dossier_bac = os.path.join(self.dossier, "bac")
        self._pid = 0
        self._lien: Optional[subprocess.Popen] = None
        self.raison = ""
        #: Les clés publiques **effectivement chargées** au démarrage
        #: (relecture n°3) : une clé à phrase de passe qui ne se charge pas
        #: ne fait pas relancer l'agent à chaque commande.
        self._chargees: set = set()
        #: Deux tours en parallèle ne relancent pas l'agent ensemble.
        self._verrou = threading.RLock()

    @property
    def disponible(self) -> bool:
        return bool(self._pid) and os.path.exists(self._sienne) and os.path.exists(self.socket)

    def demarrer(self) -> None:
        with self._verrou:
            self._demarrer()

    def _demarrer(self) -> None:
        if self.disponible:
            return
        agent, ajout = shutil.which("ssh-agent"), shutil.which("ssh-add")
        blocs = lire_config(self.config_ssh)
        if not (agent and ajout):
            self.raison = "ssh-agent absent"
            return
        if not blocs:
            self.raison = f"aucune machine dans {self.config_ssh}"
            return
        os.makedirs(self.dossier, mode=0o700, exist_ok=True)
        os.chmod(self.dossier, 0o700)
        os.makedirs(os.path.dirname(self.socket), mode=0o700, exist_ok=True)
        self._couper()  # sa socket a pu disparaître sans lui
        for restant in glob.glob(os.path.join(glob.escape(self.dossier), "agent-*.sock")):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(restant)
        self._sienne = os.path.join(self.dossier, f"agent-{secrets.token_hex(4)}.sock")
        # L'agent vit autant que sa commande, et elle autant que ce tube : le serveur
        # tué, le tube se ferme et l'agent s'arrête, sans garder les clés.
        self._lien = subprocess.Popen(
            [agent, "-a", self._sienne, "/bin/sh", "-c", 'echo "$SSH_AGENT_PID"; exec cat >/dev/null'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            start_new_session=True)
        with self._lien.stdout as dit:
            pid = dit.readline().strip()
        self._pid = int(pid) if pid.isdigit() else 0
        if not self._pid:
            self._couper()
            self.raison = "ssh-agent n'a pas démarré"
            return
        os.link(self._sienne, self.socket)
        cles = []
        for b in blocs:
            cles += [c for c in b["cles"] if os.path.isfile(c) and c not in cles]
        env = {"SSH_AUTH_SOCK": self.socket, "PATH": os.environ.get("PATH", "")}
        for cle in cles:
            # Une clé à phrase de passe ne se charge pas sans elle : dite, pas attendue.
            subprocess.run([ajout, cle], env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=10)
        try:
            liste = subprocess.run([ajout, "-L"], env=env, capture_output=True, text=True, timeout=5)
            self._chargees = {" ".join(l.split()[:2]) for l in liste.stdout.splitlines() if l.strip()}
        except subprocess.TimeoutExpired:
            self._chargees = set()
        self._preparer_bac(blocs)
        module_relais.declarer_pont(PONT, liste_du_pont(blocs))

    def _preparer_bac(self, blocs: list[dict]) -> None:
        os.makedirs(self.dossier_bac, mode=0o700, exist_ok=True)
        proxy = os.path.join(self.dossier_bac, "proxy.py")
        with open(proxy, "w", encoding="utf-8") as f:
            f.write(SOURCE_PROXY)
        config = os.path.join(self.dossier_bac, "config")
        # La première valeur l'emporte en ssh : ProxyCommand avant tout.
        # La vraie configuration se monte sur ce point, dans le bac : le
        # chemin d'origine (`~/.ssh/config`) y est occupé par celle-ci.
        reelle = os.path.join(self.dossier_bac, "config.reelle")
        open(reelle, "a").close()
        with open(config, "w", encoding="utf-8") as f:
            # Rien ne sort hors du relais : ni agent transféré, ni
            # redirection, ni commande locale (relecture de #280).
            f.write("Host *\n"
                    f"  ProxyCommand /usr/bin/python3 {proxy} %h %p\n"
                    "  BatchMode yes\n"
                    "  ForwardAgent no\n"
                    "  ClearAllForwardings yes\n"
                    "  PermitLocalCommand no\n"
                    f"Include {reelle}\n")
        os.chmod(config, 0o600)

    def recharger_si_vide(self) -> None:
        """Un processus du bac peut vider l'agent, y glisser une autre clé ou
        le verrouiller (relectures de #280). Avant chaque commande d'une
        version « accès distant », les clés publiques de l'agent sont
        comparées à celles attendues ; au moindre écart, l'agent est **relancé**
        (pas complété) — le pont ne meurt pas pour toutes les sessions."""
        with self._verrou:
            ajout = shutil.which("ssh-add")
            if not (ajout and self.disponible and self._chargees):
                return
            env = {"SSH_AUTH_SOCK": self.socket, "PATH": os.environ.get("PATH", "")}
            # Borné (relecture n°4) : un agent saturé depuis le bac ne garde
            # pas le verrou — le dépassement vaut un écart, donc une relance.
            try:
                sortie = subprocess.run([ajout, "-L"], env=env, capture_output=True,
                                        text=True, timeout=5)
                presentes = {" ".join(l.split()[:2]) for l in sortie.stdout.splitlines() if l.strip()}
                if sortie.returncode == 0 and presentes == self._chargees:
                    return
            except subprocess.TimeoutExpired:
                pass
            self._couper()
            module_relais.retirer_pont(PONT)  # `demarrer` le redéclare : compté une fois
            self._demarrer()

    def montages(self, maison: str) -> list[str]:
        """Les murs bwrap à ajouter au bac d'une version « accès distant » :
        le dossier ssh préparé, la vraie configuration et `known_hosts` en
        lecture, les clés **publiques** à leur place, le dossier de la socket de l'agent."""
        ssh_maison = os.path.join(maison, ".ssh")
        murs = []
        # Dans le bac, root apparaît sous un autre propriétaire : ssh refuse
        # alors les fichiers inclus de /etc/ssh/ssh_config.d (« Bad owner or
        # permissions », mesuré) — on les masque, la vraie configuration de
        # l'utilisateur suffit.
        if os.path.isdir("/etc/ssh/ssh_config.d"):
            murs += ["--tmpfs", "/etc/ssh/ssh_config.d"]
        murs += ["--ro-bind", self.dossier_bac, self.dossier_bac,
                "--ro-bind", os.path.join(self.dossier_bac, "config"), os.path.join(ssh_maison, "config"),
                "--ro-bind", self.config_ssh, os.path.join(self.dossier_bac, "config.reelle"),
                "--ro-bind", os.path.dirname(self.socket), os.path.dirname(self.socket)]
        connus = os.path.join(ssh_maison, "known_hosts")
        if os.path.isfile(connus):
            murs += ["--ro-bind", connus, connus]
        for b in lire_config(self.config_ssh):
            for cle in b["cles"]:
                publique = cle + ".pub"
                if os.path.isfile(publique) and publique not in murs:
                    murs += ["--ro-bind", publique, publique]
        return murs

    def _couper(self) -> None:
        """Arrête l'agent, attend sa fin et retire la prise."""
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.socket)
        pid, self._pid = self._pid, 0
        lien, self._lien = self._lien, None
        with contextlib.suppress(OSError):
            if pid:
                os.kill(pid, signal.SIGTERM)
        if lien is not None:
            with contextlib.suppress(OSError):
                lien.stdin.close()
            try:
                lien.wait(timeout=2)
            except subprocess.TimeoutExpired:
                lien.kill()
                lien.wait()
        limite = time.monotonic() + 2
        while pid and time.monotonic() < limite:
            try:
                os.kill(pid, 0)
            except OSError:
                return
            time.sleep(0.02)

    def arreter(self) -> None:
        with self._verrou:
            self._couper()
            module_relais.retirer_pont(PONT)


#: L'agent de l'instance, préparé par `construire_serveur` ; `None` sans serveur.
_AGENT: Optional[AgentAdmin] = None


def demarrer(dossier: str, config_ssh: str = "") -> AgentAdmin:
    """Prépare l'agent sans charger aucune clé : `agent` le lance au premier besoin."""
    global _AGENT
    _AGENT = AgentAdmin(dossier, config_ssh)
    return _AGENT


def agent() -> Optional[AgentAdmin]:
    """L'agent, lancé s'il ne l'est pas ; `None` s'il ne peut pas l'être."""
    tenu = _AGENT
    if tenu is None:
        return None
    tenu.demarrer()
    return tenu if tenu.disponible else None


def arreter() -> None:
    global _AGENT
    if _AGENT is not None:
        _AGENT.arreter()
    _AGENT = None
