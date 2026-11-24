"""MCP des modèles directs dans le bac (2026-11-24, décision de l'utilisateur).

Un serveur MCP **stdio** ouvert pour un modèle direct tournait avec tous les
droits de l'interface et un réseau libre. Ce fichier prouve, sur un vrai bac
(bwrap) et un vrai relais :

  1. sans confinement, sans relais vivant : le serveur ne part pas, et le dit ;
  2. rien de déclaré : bac fermé — aucune écriture, aucune sortie réseau ;
  3. ce qui est déclaré revient : écriture sur le chemin nommé, lecture d'un
     fichier caché de `$HOME`, sortie vers l'adresse listée — et rien d'autre
     (une adresse non listée : 503, consignée sous le pont `mcp:<nom>`) ;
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
    r["sockets_run"] = [p for p in glob.glob("/run/**", recursive=True)
                        if os.path.exists(p) and __import__("stat").S_ISSOCK(os.stat(p).st_mode)]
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

base = os.path.realpath(tempfile.mkdtemp(prefix="obsia-mcp-bac-", dir=os.path.expanduser("~")))
# Le script hors de la maison : `$HOME` est masqué dans le bac.
dehors = os.path.realpath(tempfile.mkdtemp(prefix="obsia-mcp-bac-", dir="/var/tmp"))
script = os.path.join(dehors, "serveur.py")
open(script, "w").write(SERVEUR)
declare = os.path.join(base, "declare")
ailleurs = os.path.join(base, "ailleurs")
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

donnees = os.path.join(base, "donnees")
le_relais = relais.Relais(donnees)
le_relais.demarrer()
conf = client_mcp.Confinement(le_relais.chemin)
ARGS = {"declare": declare, "ailleurs": ailleurs, "cache": cache,
        "permis": f"127.0.0.1:{port_permis}", "refuse": "exemple.invalid:443"}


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
         "503" in r["permis"] and "503" in r["refuse"] and r["direct"] == "coupe", r)

# 3. déclaré
r = sonder("ouvert", lancement({"ecriture": [declare], "lecture": [cache],
                                 "reseau": [f"127.0.0.1:{port_permis}"]}))
verifier("déclaré : écriture sur le chemin nommé", r["ecrit_declare"] == "ecrit", r)
verifier("déclaré : pas d'écriture ailleurs", r["ecrit_ailleurs"] != "ecrit"
         and not os.path.exists(os.path.join(ailleurs, "t.txt")), r)
verifier("déclaré : le fichier nommé en lecture se lit", r["lecture_cachee"] == "lu-dans-le-bac", r)
verifier("déclaré : l'adresse listée passe par le relais", " 200" in r["permis"], r)
verifier("déclaré : une adresse non listée est refusée (503)", "503" in r["refuse"], r)
verifier("déclaré : une sortie directe reste coupée", r["direct"] == "coupe", r)
time.sleep(0.3)
journal = open(le_relais.journal, encoding="utf-8").read() if os.path.exists(le_relais.journal) else ""
verifier("le refus est consigné, sous le nom du serveur",
         '"sous_agent": "ouvert"' in journal and "exemple.invalid" in journal and "hors_liste" in journal,
         journal[-400:])

# 4. masques
verifier("~/.ssh invisible dans le bac", r["ssh"] is False, r)
verifier("aucune socket de l'hôte sous /run, sauf celle du relais",
         all(p == le_relais.chemin for p in r["sockets_run"]), r["sockets_run"])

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
