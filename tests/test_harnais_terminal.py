"""Harnais d'outils — tranche H4 : le terminal (2026-11-15).

Ce que cette suite prouve, pour l'outil « terminal » :

  1. une commande par appel, lancée dans le dossier donné ; sa sortie et son
     code reviennent au modèle, bornés, la troncature dite ;
  2. la demande a la forme d'une commande ACP (`execute`) et passe par la
     décision ; refusée, rien ne tourne ; `sudo` est refusé sans question ;
  3. l'environnement est épuré : aucun secret du service ne passe ;
  4. l'arrêt (bouton ou tour annulé), le silence prolongé et le garde-fou total tuent la commande **et ses
     enfants**, et le modèle l'apprend ;
  5. la sortie se suit pendant que la commande tourne ;
  6. la règle des niveaux : une commande d'un modèle distant, venue du
     harnais, se demande toujours sauf en Dangereux — les agents ACP ne
     changent pas ;
  7. le réseau (PR n°2 du relais, 2026-11-24) : coupé dans le bac, tout ce
     qui sort passe par le relais sous le pont `direct` — hors liste refusé
     et consigné ; sans relais vivant, aucune commande ne se lance.
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import harnais, niveaux, relais  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


dossier = os.path.realpath(tempfile.mkdtemp(prefix="obsia-terminal-"))
demandes = []
# Le relais de l'épreuve : un dossier de données jetable, sa propre socket.
DONNEES = os.path.realpath(tempfile.mkdtemp(prefix="obsia-terminal-donnees-"))
le_relais = relais.Relais(DONNEES)
le_relais.demarrer()


def accorder(d):
    demandes.append(d)
    return True


def lancer(commande, decision=accorder, arret=None, delai=30.0, silence=30.0, suivi=None,
           socket_relais=None):
    contexte = harnais.ContexteTerminal(dossier=dossier, arret=arret or threading.Event(),
                                        delai=delai, silence=silence, suivi=suivi or (lambda etat: None),
                                        socket_relais=le_relais.chemin if socket_relais is None
                                        else socket_relais)
    return harnais.executer({"id": "c", "nom": "terminal", "arguments": json.dumps({"commande": commande})},
                            decision, dossier, terminal=contexte)


verifier("l'outil « terminal » est offert", any(o["function"]["name"] == "terminal" for o in harnais.OUTILS))

r = lancer("pwd; echo bonjour; exit 3")
verifier("la sortie et le code reviennent", dossier in r and "bonjour" in r and "code de sortie 3" in r.lower(), r)
d = demandes[-1]
verifier("la demande est une commande ACP", d["toolCall"]["kind"] == "execute"
         and d["toolCall"]["rawInput"] == {"command": "pwd; echo bonjour; exit 3"}, d)
verifier("… marquée comme venant du harnais", d.get("harnais") is True, d)

r = lancer("touch refuse.txt", decision=lambda d: False)
verifier("refusée : rien ne tourne", r.startswith("Refusé") and not os.path.exists(os.path.join(dossier, "refuse.txt")), r)
demandes.clear()
for c in ("sudo ls", "ls && sudo rm -rf /tmp/x", "echo; sudo -i"):
    r = lancer(c)
    verifier(f"sudo refusé sans question : {c}", r.startswith("Refusé") and not demandes, r)
r = lancer("echo sudoku")
verifier("… un mot qui commence par sudo passe", "sudoku" in r, r)
demandes.clear()
r = lancer("   ")
verifier("une commande vide : erreur, aucune question", r.startswith("Erreur") and not demandes, r)

os.environ["OBSIA_UI_TOKEN"] = "jeton-du-service"
os.environ["CLE_SECRETE_DU_SERVICE"] = "ne-doit-pas-sortir"
r = lancer("env")
verifier("l'environnement est épuré", "jeton-du-service" not in r and "ne-doit-pas-sortir" not in r and "PATH=" in r, r[:300])

# Revue #212 : la commande tourne dans un bac — le service et son
# environnement sont invisibles, rien ne s'élève, rien ne s'échappe.
import subprocess  # noqa: E402
temoin = subprocess.Popen(["sleep", "60"], env={**os.environ, "SECRET_DU_TEMOIN": "valeur-du-temoin"})
r = lancer(f"cat /proc/{temoin.pid}/environ | tr '\\0' '\\n' | grep SECRET_DU_TEMOIN; echo vu")
temoin.kill()
verifier("le bac cache les processus du service (et leur environnement)", "valeur-du-temoin" not in r, r[:300])
r = lancer("s\\udo -n true; echo code=$?")
verifier("sudo déguisé ne s'élève pas (no_new_privs)", "code=0" not in r, r[:300])
ailleurs = os.path.realpath(tempfile.mkdtemp(prefix="obsia-ailleurs-"))
r = lancer(f"touch {ailleurs}/x; touch ici.txt; echo fini")
verifier("le bac n'écrit que dans le dossier de travail",
         not os.path.exists(os.path.join(ailleurs, "x")) and os.path.exists(os.path.join(dossier, "ici.txt")), r[:300])
# 2026-11-20 : un `grep -r` de la liste blanche saute cachés et clés ; la
# demande montre la commande du modèle, telle qu'il l'a écrite.
for nom in (".env", "serveur.key", "src/a.txt"):
    os.makedirs(os.path.join(dossier, os.path.dirname(nom)), exist_ok=True)
    with open(os.path.join(dossier, nom), "w") as f:
        f.write("TEMOIN_GREP\n")
r = lancer("grep -rl TEMOIN_GREP .")
verifier("grep -r dans le bac : seul le fichier ordinaire est lu",
         "src/a.txt" in r and ".env" not in r and "serveur.key" not in r, r[:300])
verifier("… la demande porte la commande du modèle",
         demandes[-1]["toolCall"]["rawInput"] == {"command": "grep -rl TEMOIN_GREP ."}, demandes[-1])
arret2 = threading.Event()
threading.Timer(1.5, arret2.set).start()
r = lancer("setsid sleep 1001.25 & sleep 30", arret=arret2)
time.sleep(1)
restants = [l for l in os.popen("ps -eo args").read().splitlines() if l.strip() == "sleep 1001.25"]
verifier("un processus détaché (setsid) meurt avec le bac", not restants, restants)

r = lancer("seq 1 200000")
verifier("une sortie énorme est bornée, la troncature dite",
         len(r) < harnais.LIMITE_SORTIE + 500 and "tronqué" in r and "200000" in r, len(r))

arret = threading.Event()
threading.Timer(1.0, arret.set).start()
debut = time.time()
r = lancer("sleep 30.75 & wait", arret=arret)
duree = time.time() - debut
time.sleep(0.5)
enfants = [l for l in os.popen("ps -eo args").read().splitlines() if l.strip() == "sleep 30.75"]
verifier("l'arrêt tue la commande vite, et le modèle l'apprend", duree < 6 and "arrêtée" in r, (duree, r))
verifier("… ses enfants aussi", not enfants, enfants)

debut = time.time()
r = lancer("sleep 30", silence=1.0)
verifier("une commande muette trop longtemps est tuée, et le dit", time.time() - debut < 6 and "silence" in r, r)
r = lancer("for i in 1 2 3 4 5; do echo $i; sleep 0.5; done", silence=1.0)
verifier("une commande qui parle dépasse le délai de silence sans être tuée", "Code de sortie 0" in r and "5" in r, r)
debut = time.time()
r = lancer("while true; do echo x; sleep 0.2; done", delai=1.0)
verifier("le garde-fou total tue même une commande bavarde", time.time() - debut < 6 and "garde-fou" in r, r[:120])

vus = []
r = lancer("for i in 1 2 3; do echo ligne$i; sleep 0.4; done", suivi=lambda etat: vus.append(dict(etat)))
verifier("la sortie se suit pendant que la commande tourne",
         any(e.get("en_cours") and "ligne1" in e.get("sortie", "") for e in vus) and vus[-1].get("en_cours") is False,
         vus[-3:])

# 6. la règle
for niveau in ("prudent", "confiance"):
    verifier(f"{niveau} : demandée",
             niveaux.decider(niveau, "commande", lecture_seule=False) == niveaux.DEMANDER)
verifier("autonome : accordée, modèle en ligne ou local (2026-12-27)",
         niveaux.decider("autonome", "commande", lecture_seule=False) == niveaux.ACCORDER)

# 7. le réseau
# /proc/net/dev, pas /sys/class/net : /sys est remonté de l'hôte et montre
# ses interfaces même dans un netns neuf (mesuré : ens18, tailscale0).
r = lancer("echo INTERFACES $(cut -d: -f1 /proc/net/dev | tail -n +3 | tr -d ' ') FIN")
interfaces = r.split("INTERFACES", 1)[-1].split("FIN", 1)[0].split()
verifier("réseau coupé : il ne reste que lo dans le bac", interfaces == ["lo"], r)
# `[ -S ]`, pas `find -type s` : une socket remontée seule par le bac est posée
# sur un fichier vide, et `find` se fie à ce type-là — il ne la voit pas (mesuré).
SOCKETS_DE_RUN = ("echo SOCKETS $(find /run ! -type d 2>/dev/null"
                  " | while read -r f; do [ -S \"$f\" ] && echo \"$f\"; done | sort -u) FIN")
r = lancer(SOCKETS_DE_RUN)
sockets = r.split("SOCKETS", 1)[-1].split("FIN", 1)[0].split()
# Le relais de l'épreuve vit sous /run quand rien ne détourne XDG_RUNTIME_DIR :
# le bac n'en voit que la socket de son pont, jamais la principale.
verifier("aucune socket de l'hôte sous /run, sauf celle du pont (tailscaled, resolved, D-Bus)",
         "FIN" in r and len(sockets) <= 1
         and all(s.startswith(os.path.join(os.path.dirname(le_relais.chemin), "pont-")) for s in sockets), r)
# En service, la socket du relais vit sous /run/user/<uid>/obsia-bac/, que les
# masques du bac recouvrent ; le relais de l'épreuve est ailleurs et ne le
# verrait pas. Un relais posé là, au chemin de service, prouve que la socket de
# son pont est remontée **après** les masques. Deux sockets témoins, l'une dans
# son dossier de session, l'autre à côté, prouvent qu'elle est la seule.
run_user = f"/run/user/{os.getuid()}"
if os.path.isdir(run_user) and os.access(run_user, os.W_OK):
    session_run = tempfile.mkdtemp(prefix="obsia-essai-", dir=run_user)
    a_cote = tempfile.mkdtemp(prefix="obsia-essai-", dir=run_user)
    donnees_run = os.path.join(DONNEES, "run")
    relais_run = relais.Relais(donnees_run, chemin=os.path.join(
        session_run, "obsia-bac", relais.empreinte(donnees_run), "relais.sock"))
    temoins = []
    try:
        for ou in (session_run, a_cote):
            temoins.append(socket.socket(socket.AF_UNIX))
            temoins[-1].bind(os.path.join(ou, "temoin.sock"))
        relais_run.demarrer()
        r = lancer(SOCKETS_DE_RUN + "; python3 -c \"import socket; s=socket.create_connection(('127.0.0.1',3128));"
                   " s.sendall(b'CONNECT exemple.invalid:443 HTTP/1.1\\r\\n\\r\\n'); print(s.makefile().readline())\"",
                   socket_relais=relais_run.chemin)
    finally:
        relais_run.arreter()
        for t in temoins:
            t.close()
        shutil.rmtree(session_run, ignore_errors=True)
        shutil.rmtree(a_cote, ignore_errors=True)
    vues = r.split("SOCKETS", 1)[-1].split("FIN", 1)[0].split()
    verifier("relais sous /run/user : joignable après le masque", "403" in r, r)
    verifier("… et sa socket de pont est la seule visible sous /run",
             len(vues) == 1 and os.path.dirname(vues[0]) == os.path.dirname(relais_run.chemin)
             and os.path.basename(vues[0]).startswith("pont-"), vues)
else:
    print(f"[-- ] non mesuré : {run_user} absent ou non inscriptible")
    verifier("en CI, le relais sous /run/user est toujours éprouvé", os.environ.get("CI") != "true", run_user)
r = lancer("env | grep -i '^https_proxy=' | sort")
verifier("le proxy du transféreur est posé", "http://127.0.0.1:3128" in r, r)
r = lancer("(exec 3<>/dev/tcp/1.1.1.1/443) 2>&1 && echo JOINT || echo COUPE")
verifier("une sortie directe, sans proxy, n'aboutit pas", "COUPE" in r and "JOINT" not in r, r)
avant = os.path.getsize(le_relais.journal) if os.path.exists(le_relais.journal) else 0
r = lancer("printf 'CONNECT exemple.invalid:443 HTTP/1.1\\r\\nHost: exemple.invalid:443\\r\\n\\r\\n'"
           " | python3 -c \"import socket,sys; s=socket.create_connection(('127.0.0.1',3128));"
           " s.sendall(sys.stdin.buffer.read()); print(s.recv(200).decode())\"")
verifier("hors liste du pont direct : 403 par le relais (refus qui se nomme)", "403" in r, r)
time.sleep(0.3)
consigne = open(le_relais.journal, encoding="utf-8").read()[avant:] if os.path.exists(le_relais.journal) else ""
verifier("… consigné sous le pont direct, refus hors_liste",
         "exemple.invalid" in consigne and "hors_liste" in consigne, consigne)
# Pont authentifié (2026-11-24, mesuré avant correction : 200) : une
# connexion du bac à la socket du relais qui se dit « acp:claude » ne prend
# pas la liste claude.
usurpe = os.path.join(dossier, "usurpe.py")
# Sous l'épreuve, XDG_RUNTIME_DIR est détourné vers /tmp (harnais jetable) :
# la socket du relais vit donc à côté de `le_relais.chemin`, pas sous /run ni
# /home. On cherche son dossier plutôt que de deviner des chemins système.
open(usurpe, "w").write("import socket, glob, os\n"
    f"base = os.path.dirname({le_relais.chemin!r})\n"
    "for p in glob.glob(base + '/*.sock'):\n"
    "    s = socket.socket(socket.AF_UNIX); s.connect(p)\n"
    "    s.sendall(b'X-Obsia-Sous-Agent-Pont: acp:claude\\r\\nCONNECT api.anthropic.com:443 HTTP/1.1\\r\\n\\r\\n')\n"
    "    print('REPONSE', s.recv(40).decode().split(chr(13))[0])\n")
r = lancer("python3 usurpe.py")
os.remove(usurpe)
verifier("pont authentifié : se dire « acp:claude » depuis le bac ne donne pas sa liste",
         "REPONSE" in r and "200" not in r and "403" in r, r)
verifier("la liste du pont direct est celle tranchée, mot pour mot",
         relais.LISTE_BLANCHE_DEFAUT["direct"] == [
             "github.com:443", "api.github.com:443", "codeload.github.com:443",
             "registry.npmjs.org:443", "pypi.org:443", "files.pythonhosted.org:443"])
verifier("aucun fichier de l'interface n'est écrit dans le dossier de travail",
         not os.path.exists(os.path.join(dossier, "relais-transfereur.py")))
r = lancer("touch sans-relais.txt", socket_relais="")
verifier("sans socket du relais : aucune commande ne se lance",
         r.startswith("Erreur") and "relais" in r and not os.path.exists(os.path.join(dossier, "sans-relais.txt")), r)
le_relais.arreter()
r = lancer("touch relais-mort.txt")
verifier("relais mort : aucune commande ne se lance",
         r.startswith("Erreur") and not os.path.exists(os.path.join(dossier, "relais-mort.txt")), r)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
