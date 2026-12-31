"""Pont `admin` (2026-11-24, décision de l'utilisateur) : ssh par le relais.

Ce que ce fichier prouve :

  1. la règle : depuis P2, la case n'ôte plus les cartes ; aucune option qui
     fasse lancer un programme local ne passe pour une consultation ;
  2. la case : une version directe la prend, un pont ACP jamais ; l'édition
     sans la case la garde ;
  3. l'agent : démarré avec les clés de la configuration ssh, la liste du pont
     `admin` vient des `HostName:Port` ;
  4. le bac réel : ssh sort par le relais vers une machine listée (le faux
     serveur reçoit la bannière du client), une machine hors liste est
     refusée ; la clé privée reste illisible, l'agent répond ;
  5. sans la case, le bac ne reçoit ni l'agent ni le pont `admin` ;
  6. aucune clé n'est chargée tant qu'aucune commande n'en a besoin, et l'agent
     meurt avec le serveur, même tué net, sans emporter la prise de son remplaçant ;
  7. un bac déjà lancé retrouve l'agent relancé.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import actions_importantes, harnais, niveaux, relais, ssh_admin, versions  # noqa: E402

ECHECS = []


def verifier(libelle, condition, detail=""):
    if condition:
        print(f"OK    {libelle}")
    else:
        ECHECS.append(libelle)
        print(f"ÉCHEC {libelle} — {detail}")


# 1. la règle ------------------------------------------------------------------
# Depuis P2 (2026-12-27), la case n'ôte plus les cartes : la règle est celle de tout
# agent, éprouvée par `test_une_autre_machine.py`. Restent ici les tours qui
# obtenaient une exécution locale (relectures de #280) : jamais une consultation.
def consulte(commande):
    j = actions_importantes.examiner(commande, dossier="/tmp/x")
    return j.importante is None and bool(j.machines)


def juger(commande, niveau="autonome"):
    return niveaux.decider(niveau, "commande", lecture_seule=False,
                           important=actions_importantes.juger(commande, dossier="/tmp/x") is not None)


for commande in ("ssh serveur uptime", "ssh -p 2222 root@serveur true", "ssh serveur 'df -h; free'"):
    verifier(f"une lecture se consulte — {commande}", consulte(commande))
    verifier(f"… et demande sa carte d'accès — {commande}", juger(commande) == niveaux.DEMANDER)
for commande in ("ssh -t serveur htop", "scp fichier.txt nas:/tmp/", "rsync -av dossier/ nas:/sauve/", "scp nas:/x ./y",
                 "ssh serveur \\'; id; echo \\'", 'ssh serveur \\"; id; echo \\"',
                 "./ssh serveur", "/srv/x/ssh serveur", "ssh -A serveur", "ssh -J serveur autre",
                 "ssh -L 8080:x:80 serveur", "ssh -D 1080 serveur", "ssh -W x:22 serveur",
                 "ssh -I lib.so serveur", "ssh -o X=y serveur",
                 "rsync -a --delete vide/ ./", "rsync -a vide/ ./", "scp /etc/passwd nas:/tmp",
                 "scp ../x nas:/tmp", "scp f autre:/tmp", "rsync -avze x a nas:/b",
                 "ssh serveur; rm -rf x", "cd x && ssh serveur", "ssh serveur | tee f",
                 "ssh serveur > f", 'ssh serveur "$(id)"', "ssh serveur `id`", "curl -d a=1 http://x",
                 # Relecture n°2 : OpenSSH relit les options après la destination.
                 "ssh serveur -oProxyCommand=id true",
                 "ssh serveur -oPermitLocalCommand=yes -oLocalCommand=id true",
                 "ssh serveur -A uptime", "ssh serveur -J x true", "ssh serveur -- true",
                 # Relecture n°3 : bash développe accolades et jokers avant ssh.
                 "ssh nas {'-oProxyCommand=touch /tmp/x',} hostname",
                 "ssh nas {-oProxyCommand=id,}", "rsync -a {'--rsh=sh -c id',} nas:x .",
                 "scp {'-oProxyCommand=id',} nas:x .", "scp * nas:/tmp", "scp ~/x nas:/tmp"):
    verifier(f"pas une consultation, et une carte à chaque fois : « {commande} »",
             not consulte(commande) and juger(commande) == niveaux.DEMANDER, juger(commande))
verifier("en Confiance : ssh se demande", juger("ssh serveur uptime", niveau="confiance") == niveaux.DEMANDER)

# 2. la case -------------------------------------------------------------------
donnees_versions = tempfile.mkdtemp(prefix="obsia-versions-")
registre = versions.Registre(donnees_versions)
directe = registre.creer("admin directe", "administrateur", "openai_compat", "m", "autonome",
                         acces_distant=True)
verifier("une version directe prend la case", directe.get("acces_distant") is True, directe)
acp = registre.creer("admin acp", "administrateur", "acp:claude", "", acces_distant=True)
verifier("un pont ACP ne la prend jamais", acp.get("acces_distant") is False, acp)
editee = registre.editer(directe["id"], "admin directe", "administrateur", "openai_compat", "m")
verifier("l'édition sans la case la garde", editee.get("acces_distant") is True, editee)
editee = registre.editer(directe["id"], "admin directe", "administrateur", "openai_compat", "m",
                         acces_distant=False)
verifier("… et la décocher la retire", editee.get("acces_distant") is False, editee)

# 3. l'agent -------------------------------------------------------------------
# Les clés vivent sous la maison (masquée dans le bac), comme les vraies.
maison_essai = os.path.realpath(tempfile.mkdtemp(prefix="obsia-admin-", dir=os.path.expanduser("~")))
cle = os.path.join(maison_essai, "id_essai")
subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", cle], check=True)

ecoute = socket.socket()
ecoute.bind(("127.0.0.1", 0))
ecoute.listen(4)
port_serveur = ecoute.getsockname()[1]
banniere = []


def faux_sshd():
    try:
        c, _ = ecoute.accept()
        c.settimeout(5)
        c.sendall(b"SSH-2.0-FauxServeur\r\n")
        banniere.append(c.recv(200))
        c.close()
    except OSError:
        pass


threading.Thread(target=faux_sshd, daemon=True).start()
# Une seconde clé, à phrase de passe : elle ne se charge pas sans terminal,
# et ne doit pas faire relancer l'agent à chaque commande (relecture n°3).
cle_protegee = os.path.join(maison_essai, "id_protegee")
subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "phrase-de-passe", "-f", cle_protegee], check=True)
config = os.path.join(maison_essai, "config")
with open(config, "w") as f:
    f.write(f"Host essai\n  HostName 127.0.0.1\n  Port {port_serveur}\n  IdentityFile {cle}\n"
            "  StrictHostKeyChecking no\n  UserKnownHostsFile /dev/null\n"
            f"Host *.joker\n  HostName %h\nHost protegee\n  HostName 10.9.9.9\n  IdentityFile {cle_protegee}\n")
os.chmod(config, 0o600)
blocs = ssh_admin.lire_config(config)
verifier("la liste du pont vient des HostName:Port, sans motif",
         ssh_admin.liste_du_pont(blocs) == [f"127.0.0.1:{port_serveur}", "10.9.9.9:22"],
         ssh_admin.liste_du_pont(blocs))

XDG = os.environ.get("XDG_RUNTIME_DIR") or tempfile.mkdtemp()
le_relais = relais.Relais(os.path.join(maison_essai, "donnees"))
le_relais.demarrer()
agent = ssh_admin.demarrer(os.path.join(os.path.dirname(le_relais.chemin), "admin"), config_ssh=config)
verifier("au démarrage du serveur, aucune clé n'est chargée",
         not agent._pid and not os.path.exists(agent.socket) and "admin" not in relais._PONTS_DECLARES)
verifier("l'agent démarre au premier besoin", ssh_admin.agent() is not None, agent.raison)
verifier("le pont admin est déclaré au relais",
         relais._PONTS_DECLARES.get("admin") == [f"127.0.0.1:{port_serveur}", "10.9.9.9:22"],
         relais._PONTS_DECLARES.get("admin"))

# 4. le bac réel -----------------------------------------------------------------
dossier = os.path.realpath(tempfile.mkdtemp(prefix="obsia-admin-travail-", dir="/var/tmp"))


def lancer(commande, acces=True):
    contexte = harnais.ContexteTerminal(dossier=dossier, socket_relais=le_relais.chemin,
                                        acces_distant=acces, delai=30, silence=30)
    return harnais.executer({"id": "c", "nom": "terminal", "arguments": json.dumps({"commande": commande})},
                            lambda d: True, dossier, terminal=contexte)


r = lancer("ssh -o ConnectTimeout=8 essai true; echo FIN")
time.sleep(0.3)
verifier("ssh sort par le relais vers la machine listée (bannière du client reçue)",
         banniere and banniere[0].startswith(b"SSH-2.0-OpenSSH"), (banniere, r[-300:]))
r = lancer("ssh -o ConnectTimeout=5 -o HostName=192.0.2.1 essai true 2>&1; echo FIN")
verifier("une machine hors liste est refusée par le relais (403)", "403" in r, r[-300:])
pid_avant = agent._pid
lancer("true")
lancer("true")
verifier("une clé à phrase de passe non chargée ne fait pas relancer l'agent",
         agent._pid == pid_avant, (pid_avant, agent._pid))
r = lancer(f"test -r {cle} && echo LISIBLE || echo ILLISIBLE; ssh-add -l | wc -l")
verifier("la clé privée reste illisible dans le bac", "ILLISIBLE" in r, r)
verifier("… et l'agent répond (une clé)", r.strip().splitlines()[-1].strip() == "1", r)
journal = open(le_relais.journal, encoding="utf-8").read() if os.path.exists(le_relais.journal) else ""
verifier("la connexion ssh est consignée au journal du relais",
         f'"port": {port_serveur}' in journal, journal[-300:])

publique = " ".join(open(cle + ".pub").read().split()[:2])
r = lancer("ssh-add -D >/dev/null 2>&1; ssh-keygen -q -t ed25519 -N '' -f jetable "
           "&& ssh-add jetable >/dev/null 2>&1; rm -f jetable jetable.pub; ssh-add -L | wc -l")
r2 = lancer("ssh-add -L")
verifier("une clé jetable glissée dans l'agent : l'agent est relancé avec les seules clés attendues",
         publique in r2 and len([l for l in r2.splitlines() if l.startswith("ssh-")]) == 1, (r, r2))
r = lancer("ssh-add -D >/dev/null 2>&1; ssh-add -l | wc -l")
r2 = lancer("ssh-add -l | wc -l")
verifier("un agent vidé depuis le bac se recharge avant la commande suivante",
         r2.strip().splitlines()[-1].strip() == "1", (r, r2))
with open(os.path.join(maison_essai, "donnees", relais.LISTE_BLANCHE_NOM)) as f:
    liste_fichier = json.load(f)
verifier("le pont admin garde la liste direct",
         relais.autorise_pont({**relais.avec_ponts_declares(liste_fichier),
                               "admin": relais._PONTS_DECLARES["admin"] + liste_fichier["direct"]},
                              "admin", "github.com", 443))
config_bac = open(os.path.join(agent.dossier_bac, "config")).read()
verifier("la configuration du bac coupe agent transféré, redirections et commande locale",
         all(l in config_bac for l in ("ForwardAgent no", "ClearAllForwardings yes", "PermitLocalCommand no")),
         config_bac)

# 7. l'agent relancé pendant une commande -----------------------------------------
rendu = []
fil = threading.Thread(target=lambda: rendu.append(lancer(
    "ssh-add -L; touch pret; while [ -e pret ]; do sleep 0.1; done; echo APRES; ssh-add -L 2>&1")))
fil.start()
temoin, limite = os.path.join(dossier, "pret"), time.monotonic() + 15
while not os.path.exists(temoin) and time.monotonic() < limite:
    time.sleep(0.05)
ssh_admin.arreter()
agent = ssh_admin.demarrer(agent.dossier, config_ssh=config)
ssh_admin.agent()
os.unlink(temoin)
fil.join(30)
verifier("un bac déjà lancé retrouve l'agent relancé, avec la même clé",
         rendu and all(publique in m for m in rendu[0].split("APRES")) and "APRES" in rendu[0], rendu)
verifier("… et son dossier ne porte que la prise", os.listdir(os.path.dirname(agent.socket)) == [os.path.basename(agent.socket)]
         and os.path.dirname(agent.socket) != agent.dossier, agent.socket)

# 5. sans la case ----------------------------------------------------------------
ssh_admin.arreter()
agent = ssh_admin.demarrer(agent.dossier, config_ssh=config)
r = lancer("echo AGENT=${SSH_AUTH_SOCK:-aucun}", acces=False)
verifier("sans la case : pas d'agent dans le bac", "AGENT=aucun" in r, r)
verifier("… et aucune clé chargée pour autant", not agent._pid and not os.path.exists(agent.socket))

# 6. l'agent ne survit pas à son serveur -----------------------------------------
prog = ("import sys, time; sys.path.insert(0, sys.argv[1])\n"
        "from obsia_ui import ssh_admin\n"
        "ssh_admin.demarrer(sys.argv[2], config_ssh=sys.argv[3])\n"
        "a = ssh_admin.agent(); print(a._pid, a.socket, flush=True); time.sleep(60)\n")
serveur = subprocess.Popen([sys.executable, "-c", prog, RACINE, os.path.join(maison_essai, "tue"), config],
                           stdout=subprocess.PIPE, text=True)
pid, prise = serveur.stdout.readline().split()


def en_vie():
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False


verifier("un serveur a son agent", en_vie() and os.path.exists(prise))
serveur.kill()
serveur.wait()
# Relancé aussitôt : l'ancien agent vit encore quelques secondes.
suivant = ssh_admin.AgentAdmin(os.path.join(maison_essai, "tue"), config)
suivant.demarrer()
verifier("(le cas est bien posé : l'ancien agent vit encore)", en_vie() and suivant._pid != int(pid))
limite = time.monotonic() + 20  # ssh-agent regarde si son parent vit toutes les 10 s
while en_vie() and time.monotonic() < limite:
    time.sleep(0.2)
verifier("serveur tué net : son agent s'arrête", not en_vie())
time.sleep(0.2)
r = subprocess.run(["ssh-add", "-L"], env={**os.environ, "SSH_AUTH_SOCK": prise}, capture_output=True, text=True)
verifier("… sans emporter la prise de son remplaçant, au même endroit", suivant.socket == prise and publique in r.stdout, r)
suivant.arreter()
verifier("… qui ne laisse aucune socket en partant",
         not [n for _, _, noms in os.walk(suivant.dossier) for n in noms if n.endswith(".sock")])
if en_vie():
    os.kill(int(pid), 15)
ssh_admin.agent()
pid = agent._pid

ssh_admin.arreter()
verifier("à l'arrêt, le pont admin est retiré", "admin" not in relais._PONTS_DECLARES)
verifier("… et l'agent s'arrête aussitôt", not en_vie() and not os.path.exists(agent.socket))
le_relais.arreter()
shutil.rmtree(maison_essai, ignore_errors=True)
shutil.rmtree(dossier, ignore_errors=True)
shutil.rmtree(donnees_versions, ignore_errors=True)
print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
