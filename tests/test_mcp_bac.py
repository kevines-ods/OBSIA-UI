"""MCP des modèles directs dans le bac (2026-11-24, décision de l'utilisateur).

Un serveur MCP **stdio** ouvert pour un modèle direct tournait avec tous les
droits de l'interface et un réseau libre. Ce fichier prouve, sur un vrai bac
(bwrap) et un vrai relais :

  1. sans confinement, sans relais vivant : le serveur ne part pas, et le dit ;
  2. rien de déclaré : bac fermé — aucune écriture, aucune sortie réseau ;
  3. ce qui est déclaré revient : écriture sur le chemin nommé, lecture d'un
     fichier caché de `$HOME`, sortie vers l'adresse listée — et rien d'autre
     (une adresse non listée : 403 qui se nomme, consignée sous le pont `mcp:<nom>`) ;
  4. `$HOME` et `/run` restent masqués (aucune socket de l'hôte) ;
  5. la déclaration ne part jamais dans la forme ACP.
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

from obsia_ui import client_mcp, mcp, relais  # noqa: E402

ECHECS = []


def verifier(libelle, condition, detail=""):
    if condition:
        print(f"OK    {libelle}")
    else:
        ECHECS.append(libelle)
        print(f"ÉCHEC {libelle} — {detail}")


# Un serveur MCP minimal dont l'outil « sonde » rend ce que le bac permet.
SERVEUR = r'''
import json, os, socket, sys, glob
def sonde(a):
    r = {}
    for nom, chemin in (("ecrit_declare", a["declare"]), ("ecrit_ailleurs", a["ailleurs"])):
        try:
            open(os.path.join(chemin, "t.txt"), "w").write("x"); r[nom] = "ecrit"
        except OSError as e:
            r[nom] = type(e).__name__
    try:
        r["lecture_cachee"] = open(a["cache"]).read().strip()
    except OSError as e:
        r["lecture_cachee"] = type(e).__name__
    r["ssh"] = os.path.exists(os.path.expanduser("~/.ssh"))
    # /run, et le dossier réel du relais : le lanceur des suites le met sous
    # /tmp (XDG_RUNTIME_DIR jetable), où /run en dur ne voyait rien.
    vues = set()
    for racine in ("/run", a["dossier_relais"]):
        vues.update(p for p in glob.glob(os.path.join(racine, "**"), recursive=True)
                    if os.path.exists(p) and __import__("stat").S_ISSOCK(os.stat(p).st_mode))
    r["sockets_run"] = sorted(vues)
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=2); r["direct"] = "joint"
    except OSError:
        r["direct"] = "coupe"
    for nom, cible in (("permis", a["permis"]), ("refuse", a["refuse"])):
        try:
            s = socket.create_connection(("127.0.0.1", 3128), timeout=5)
            s.sendall(f"CONNECT {cible} HTTP/1.1\r\nHost: {cible}\r\n\r\n".encode())
            r[nom] = s.recv(200).decode(errors="replace").split("\r\n")[0]
        except OSError as e:
            r[nom] = type(e).__name__
    r["plus_ecrit"] = {}
    for chemin in a.get("ecrire_plus", []):
        try:
            open(os.path.join(chemin, "t.txt"), "w").write("x"); r["plus_ecrit"][chemin] = "ecrit"
        except OSError as e:
            r["plus_ecrit"][chemin] = type(e).__name__
    r["fichiers"] = {}
    for chemin in a.get("ecrire_fichiers", []):
        try:
            open(chemin, "a").write("#"); r["fichiers"][chemin] = "ecrit"
        except OSError as e:
            r["fichiers"][chemin] = type(e).__name__
    r["plus_lu"] = {}
    for chemin in a.get("lire_plus", []):
        try:
            r["plus_lu"][chemin] = open(chemin).read().strip()
        except OSError as e:
            r["plus_lu"][chemin] = type(e).__name__
    cache = os.environ.get("npm_config_cache", "")
    try:
        open(os.path.join(cache, "t.txt"), "w").write("x"); r["cache"] = cache
    except OSError as e:
        r["cache"] = "KO " + cache
    r["usurpe"] = []
    for p in sorted(set(glob.glob("/home/**/*.sock", recursive=True) + glob.glob("/run/**/*.sock", recursive=True)
                        + glob.glob(os.path.join(a["dossier_relais"], "*.sock")))):
        try:
            s = socket.socket(socket.AF_UNIX); s.connect(p)
            s.sendall(b"X-Obsia-Sous-Agent-Pont: acp:claude\r\nCONNECT " + a["usurpe"].encode() + b" HTTP/1.1\r\n\r\n")
            r["usurpe"].append(s.recv(40).decode(errors="replace").split("\r")[0])
        except OSError as e:
            r["usurpe"].append(type(e).__name__)
    return r
for ligne in sys.stdin:
    m = json.loads(ligne)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        res = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "sonde"}}
    elif m["method"] == "tools/call":
        res = {"content": [{"type": "text", "text": json.dumps(sonde(m["params"]["arguments"]))}]}
    else:
        res = {}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}), flush=True)
'''

# Le script hors de la maison : `$HOME` est masqué dans le bac.
dehors = os.path.realpath(tempfile.mkdtemp(prefix="obsia-mcp-bac-", dir="/var/tmp"))
script = os.path.join(dehors, "serveur.py")
base = os.path.realpath(tempfile.mkdtemp(prefix="obsia-mcp-bac-", dir=os.path.expanduser("~")))
open(script, "w").write(SERVEUR)
# Rien ne s'écrit sous la maison : les dossiers d'écriture vivent dehors.
declare = os.path.join(dehors, "declare")
ailleurs = os.path.join(dehors, "ailleurs")
os.makedirs(declare)
os.makedirs(ailleurs)
# Un fichier « caché » de la maison : masqué sauf déclaration en lecture.
cache = os.path.join(base, "identifiants.txt")
open(cache, "w").write("lu-dans-le-bac")

# Une cible joignable par le relais (hors bac), et une qui ne l'est pas.
ecoute = socket.socket()
ecoute.bind(("127.0.0.1", 0))
ecoute.listen(4)
port_permis = ecoute.getsockname()[1]
threading.Thread(target=lambda: [ecoute.accept() for _ in range(4)], daemon=True).start()

# Une cible réservée au pont acp:claude (fichier de liste) : un serveur MCP
# qui se dirait « acp:claude » ne doit pas l'atteindre.
ecoute_claude = socket.socket()
ecoute_claude.bind(("127.0.0.1", 0))
ecoute_claude.listen(4)
port_claude = ecoute_claude.getsockname()[1]
threading.Thread(target=lambda: [ecoute_claude.accept() for _ in range(8)], daemon=True).start()
donnees = os.path.join(base, "donnees")
os.makedirs(donnees)
with open(os.path.join(donnees, relais.LISTE_BLANCHE_NOM), "w") as f:
    json.dump({"acp:claude": [f"127.0.0.1:{port_claude}"]}, f)
le_relais = relais.Relais(donnees, ports_de_l_interface=())
le_relais.demarrer()
conf = client_mcp.Confinement(le_relais.chemin)
ARGS = {"declare": declare, "ailleurs": ailleurs, "cache": cache,
        "permis": f"127.0.0.1:{port_permis}", "refuse": "exemple.invalid:443",
        "usurpe": f"127.0.0.1:{port_claude}", "dossier_relais": os.path.dirname(le_relais.chemin)}


def lancement(bac=None):
    entree = {"type": "stdio", "command": "/usr/bin/python3", "args": [script]}
    if bac is not None:
        entree["bac"] = bac
    return entree


def sonder(nom, entree):
    with client_mcp.ouvrir(nom, entree, confinement=conf, delai=20) as client:
        rep = client.requete("tools/call", {"name": "sonde", "arguments": ARGS})
    return json.loads(rep["content"][0]["text"])


# 1. fail-closed
for libelle, kwargs in (("sans confinement", {}),
                        ("confinement vide", {"confinement": client_mcp.Confinement("")})):
    try:
        client_mcp.ouvrir("sonde", lancement(), **kwargs).fermer()
        verifier(f"{libelle} : le serveur ne part pas", False, "il est parti")
    except client_mcp.McpInjoignable as exc:
        verifier(f"{libelle} : le serveur ne part pas, et le dit", "bac" in str(exc), str(exc))

# 2. rien de déclaré : fermé
r = sonder("ferme", lancement())
verifier("non déclaré : aucune écriture", r["ecrit_declare"] != "ecrit" and r["ecrit_ailleurs"] != "ecrit", r)
verifier("non déclaré : fichier de la maison invisible", r["lecture_cachee"] != "lu-dans-le-bac", r)
verifier("non déclaré : aucune sortie, même vers une cible joignable",
         "403" in r["permis"] and "403" in r["refuse"] and r["direct"] == "coupe", r)

# 3. déclaré
r = sonder("ouvert", lancement({"ecriture": [declare], "lecture": [cache],
                                 "reseau": [f"127.0.0.1:{port_permis}"]}))
verifier("déclaré : écriture sur le chemin nommé", r["ecrit_declare"] == "ecrit", r)
verifier("déclaré : pas d'écriture ailleurs", r["ecrit_ailleurs"] != "ecrit"
         and not os.path.exists(os.path.join(ailleurs, "t.txt")), r)
verifier("déclaré : le fichier nommé en lecture se lit", r["lecture_cachee"] == "lu-dans-le-bac", r)
verifier("déclaré : l'adresse listée passe par le relais", " 200" in r["permis"], r)
verifier("déclaré : une adresse non listée est refusée (403)", "403" in r["refuse"], r)
verifier("déclaré : une sortie directe reste coupée", r["direct"] == "coupe", r)
time.sleep(0.3)
journal = open(le_relais.journal, encoding="utf-8").read() if os.path.exists(le_relais.journal) else ""
verifier("le refus est consigné, sous le nom du serveur",
         '"sous_agent": "ouvert"' in journal and "exemple.invalid" in journal and "hors_liste" in journal,
         journal[-400:])

# 3 bis. relecture de #278
verifier("pont authentifié : se dire « acp:claude » depuis le bac ne donne rien",
         r["usurpe"] and all("200" not in x for x in r["usurpe"]), r["usurpe"])
import hashlib  # noqa: E402
verifier("le cache npm est propre au serveur (par empreinte), et inscriptible",
         r["cache"].endswith(os.path.join("mcp", hashlib.sha256(b"ouvert").hexdigest()[:16], "npm")),
         r["cache"])
verifier("le pont déclaré part avec le serveur fermé",
         client_mcp.pont("ouvert") not in relais._PONTS_DECLARES, list(relais._PONTS_DECLARES))

# Un faux coffre : masqué sauf déclaration ; un dossier protégé reste en
# lecture seule même sous un coffre déclaré en écriture.
coffre = os.path.realpath(tempfile.mkdtemp(prefix="obsia-mcp-coffre-", dir="/var/tmp"))
protege = os.path.join(coffre, "OBSIA")
note = os.path.join(coffre, "0-PERSONNELS")
for d in (protege, note):
    os.makedirs(d)
open(os.path.join(note, "secret.md"), "w").write("privé")
conf_coffre = client_mcp.Confinement(le_relais.chemin, coffre=coffre, proteges=(protege,))


def sonder_coffre(nom, bac, plus):
    with client_mcp.ouvrir(nom, lancement(bac), confinement=conf_coffre, delai=20) as client:
        rep = client.requete("tools/call", {"name": "sonde", "arguments": {**ARGS, **plus}})
    return json.loads(rep["content"][0]["text"])


r = sonder_coffre("coffre-ferme", {}, {"lire_plus": [os.path.join(note, "secret.md")]})
verifier("coffre masqué sans déclaration : une note ne se lit pas",
         r["plus_lu"][os.path.join(note, "secret.md")] != "privé", r["plus_lu"])
projets = os.path.join(coffre, "0-PROJETS")
git_conf = os.path.join(coffre, ".git", "hooks")
for d in (projets, git_conf):
    os.makedirs(d)
conf_coffre = client_mcp.Confinement(le_relais.chemin, coffre=coffre,
                                     proteges=(protege, git_conf))
r = sonder_coffre("coffre-ouvert", {"ecriture": [projets, os.path.join(coffre, ".git")],
                                    "lecture": [protege]},
                  {"ecrire_plus": [projets, os.path.join(coffre, ".git"), git_conf, protege]})
verifier("un dossier du coffre déclaré en écriture s'écrit",
         r["plus_ecrit"][projets] == "ecrit", r["plus_ecrit"])
verifier("`.git` déclaré s'écrit (un écrivain commite)…",
         r["plus_ecrit"][os.path.join(coffre, ".git")] == "ecrit", r["plus_ecrit"])
verifier("… mais ses hooks restent en lecture seule",
         r["plus_ecrit"][git_conf] != "ecrit", r["plus_ecrit"])
verifier("le dépôt protégé, rendu lisible, reste en lecture seule",
         r["plus_ecrit"][protege] != "ecrit" and not os.path.exists(os.path.join(protege, "t.txt")),
         r["plus_ecrit"])
# Dépôts git imbriqués (décision de l'utilisateur, 2026-11-24) : le code
# s'écrit, ce que git exécute (hooks, config, `.git` de worktree) non.
depot = os.path.join(projets, "p", "code")
os.makedirs(os.path.join(depot, ".git", "hooks"))
open(os.path.join(depot, ".git", "config"), "w").write("[core]\n")
open(os.path.join(depot, "app.py"), "w").write("")
arbre = os.path.join(projets, "q", "worktree")
os.makedirs(arbre)
open(os.path.join(arbre, ".git"), "w").write("gitdir: /ailleurs\n")
r = sonder_coffre("depots", {"ecriture": [projets]},
                  {"ecrire_plus": [depot, os.path.join(depot, ".git", "hooks")],
                   "ecrire_fichiers": [os.path.join(depot, "app.py"),
                                       os.path.join(depot, ".git", "config"),
                                       os.path.join(arbre, ".git")]})
verifier("dépôt imbriqué : le code s'écrit",
         r["plus_ecrit"][depot] == "ecrit" and r["fichiers"][os.path.join(depot, "app.py")] == "ecrit",
         (r["plus_ecrit"], r["fichiers"]))
verifier("dépôt imbriqué : .git/hooks en lecture seule",
         r["plus_ecrit"][os.path.join(depot, ".git", "hooks")] != "ecrit", r["plus_ecrit"])
verifier("dépôt imbriqué : .git/config en lecture seule",
         r["fichiers"][os.path.join(depot, ".git", "config")] != "ecrit"
         and open(os.path.join(depot, ".git", "config")).read() == "[core]\n", r["fichiers"])
verifier("worktree imbriqué : son fichier .git en lecture seule",
         r["fichiers"][os.path.join(arbre, ".git")] != "ecrit", r["fichiers"])

r = sonder_coffre("lecture-sous-ecriture", {"ecriture": [projets, note], "lecture": [note]},
                  {"ecrire_plus": [note]})
verifier("une lecture déclarée sous une écriture reste en lecture",
         r["plus_ecrit"][note] != "ecrit", r["plus_ecrit"])

# Déclarations refusées, la raison dite.
lien = os.path.join(coffre, "lien")
os.symlink(os.path.expanduser("~"), lien)
os.makedirs(os.path.join(coffre, ".claude"))
open(os.path.join(coffre, "CLAUDE.md"), "w").write("consignes")
for libelle, bac in (("la racine du coffre en écriture", {"ecriture": [coffre]}),
                     ("un dossier caché du coffre (.claude)", {"ecriture": [os.path.join(coffre, ".claude")]}),
                     ("un fichier de la racine du coffre", {"ecriture": [os.path.join(coffre, "CLAUDE.md")]}),
                     ("le dépôt produit en écriture", {"ecriture": [protege]}),
                     ("une écriture sous la maison", {"ecriture": [base]}),
                     ("un parent du coffre", {"lecture": [os.path.dirname(coffre)]}),
                     ("une lecture absente", {"lecture": [os.path.join(coffre, "absent")]}),
                     ("la racine", {"ecriture": ["/"]}),
                     ("toute la maison", {"lecture": ["~"]}),
                     ("un chemin relatif", {"lecture": ["conf"]}),
                     ("un lien symbolique", {"lecture": [lien]}),
                     ("le cache npm partagé", {"ecriture": ["~/.npm"]}),
                     ("une écriture absente", {"ecriture": [os.path.join(coffre, "absent")]})):
    try:
        client_mcp.ouvrir("refuse", lancement(bac), confinement=conf_coffre).fermer()
        verifier(f"déclaration refusée : {libelle}", False, "le serveur est parti")
    except client_mcp.McpInjoignable as exc:
        verifier(f"déclaration refusée : {libelle}, la raison dite", "refusée" in str(exc), str(exc))
shutil.rmtree(coffre, ignore_errors=True)

# 4. masques
verifier("~/.ssh invisible dans le bac", r["ssh"] is False, r)
# Depuis la socket par pont (2026-11-24), c'est celle du pont du serveur sondé
# qui est montée — jamais la principale (relais.py, en-tête).
socket_sondee = relais.chemin_du_pont(le_relais.chemin, client_mcp.pont("lecture-sous-ecriture"))
# La liste exacte : vide (rien de monté) ou plus longue sont des échecs.
verifier("une seule socket visible (/run et dossier du relais) : celle du pont du serveur",
         r["sockets_run"] == [socket_sondee], r["sockets_run"])
verifier("… et la socket principale du relais n'est pas montée",
         le_relais.chemin not in r["sockets_run"], r["sockets_run"])

# 5. la déclaration reste chez nous
acp = mcp.traduire(lancement({"ecriture": ["/x"]}), "sonde")
verifier("la déclaration `bac` ne part pas dans la forme ACP", "bac" not in acp and "/x" not in json.dumps(acp), acp)

# relais mort
le_relais.arreter()
try:
    client_mcp.ouvrir("sonde", lancement(), confinement=conf).fermer()
    verifier("relais mort : le serveur ne part pas", False, "il est parti")
except client_mcp.McpInjoignable as exc:
    verifier("relais mort : le serveur ne part pas, et le dit", "relais" in str(exc), str(exc))

shutil.rmtree(base, ignore_errors=True)
shutil.rmtree(dehors, ignore_errors=True)
print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
