"""MCP pour modèles directs — tranche 3 : le client MCP et la carte des outils.

Ce que ce fichier prouve, et rien de plus :

- l'interface parle MCP à un serveur **stdio** et à un serveur **http** :
  initialisation, liste des outils, appel ;
- la **carte** remise au modèle est factuelle — nom, description, schéma tels
  que le serveur les publie —, préfixée du serveur pour qu'aucun nom n'en
  cache un autre, et retraduisible en (serveur, outil) ;
- un serveur muet, mort ou en erreur est **nommé**, jamais attendu sans fin.

Ce qu'il ne prouve pas : la décision d'un appel ni son branchement dans la
boucle du harnais (tranche 4). Bibliothèque standard seule.
"""
import json
import os
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import client_mcp  # noqa: E402

FAUX = os.path.join(RACINE, "tests", "faux_serveur_mcp.py")
echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


def stdio(mode="normal"):
    return {"type": "stdio", "command": sys.executable, "args": [FAUX, mode]}


# --- stdio ------------------------------------------------------------------
with client_mcp.ouvrir("faux", stdio(), confinement=client_mcp.HORS_BAC) as client:
    outils = client.outils()
    verifier("stdio : les deux outils publiés sont listés",
             [o["name"] for o in outils] == ["lire_note", "envoyer"], f"{outils}")
    rendu = client.appeler("lire_note", {"nom": "x"})
    verifier("stdio : un appel rend le texte du serveur",
             rendu == 'lire_note {"nom": "x"}', f"{rendu!r}")

for mode, attendu in (("muet", "ne répond pas"), ("meurt", "s'est arrêté (code 3) — cle API absente"),
                      ("meurt_lentement", "s'est arrêté (code 3) — cle API absente")):
    try:
        with client_mcp.ouvrir("faux", stdio(mode), delai=1.5, confinement=client_mcp.HORS_BAC) as client:
            client.outils()
        nomme = False
        message = "aucune erreur"
    except client_mcp.McpInjoignable as exc:
        message = str(exc)
        nomme = "faux" in message and attendu in message
    verifier(f"stdio {mode} : erreur qui nomme le serveur et dit « {attendu} »", nomme, message)

with client_mcp.ouvrir("faux", stdio("erreur"), confinement=client_mcp.HORS_BAC) as client:
    rendu = client.appeler("envoyer", {"texte": "t"})
verifier("stdio : une erreur du serveur revient comme texte d'erreur, pas comme exception",
         rendu.startswith("Erreur") and "panne simulée" in rendu, f"{rendu!r}")

try:
    client_mcp.ouvrir("absent", {"type": "stdio", "command": "commande-qui-n-existe-pas"}, confinement=client_mcp.HORS_BAC)
    nomme = False
except client_mcp.McpInjoignable as exc:
    nomme = "absent" in str(exc)
verifier("stdio : une commande absente est nommée", nomme)

os.environ["OBSIA_SECRET_DE_TEST"] = "ne-doit-pas-sortir"
lancement = stdio("env")
lancement["env"] = {"CLE_DU_GABARIT": "v"}
with client_mcp.ouvrir("faux", lancement, confinement=client_mcp.HORS_BAC) as client:
    noms = client.appeler("lire_note", {}).split()
verifier("stdio : l'environnement de l'interface ne passe pas au serveur",
         "OBSIA_SECRET_DE_TEST" not in noms, f"{noms}")
verifier("stdio : l'env du gabarit et PATH passent", "CLE_DU_GABARIT" in noms and "PATH" in noms, f"{noms}")

try:
    with client_mcp.ouvrir("faux", stdio("geant"), delai=10, confinement=client_mcp.HORS_BAC) as client:
        client.appeler("lire_note", {})
    borne, message = False, "aucune erreur"
except client_mcp.McpInjoignable as exc:
    message = str(exc)
    borne = "faux" in message and "trop longue" in message
verifier("stdio : une réponse géante est refusée en nommant le serveur", borne, message)

# --- http -------------------------------------------------------------------
recues = []


class Faux(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        recues.append((dict(self.headers), corps))
        if "id" not in corps:
            self.send_response(202)
            self.end_headers()
            return
        m = corps["method"]
        if m == "initialize":
            res = {"protocolVersion": "2025-06-18", "capabilities": {}}
        elif m == "tools/list":
            res = {"tools": [{"name": "chercher", "description": "Cherche.",
                              "inputSchema": {"type": "object"}}]}
        else:
            res = {"content": [{"type": "text", "text": "trouvé"}]}
        donnees = json.dumps({"jsonrpc": "2.0", "id": corps["id"], "result": res})
        sse = m == "tools/call"  # réponse en flux SSE, comme le permet le transport
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if sse else "application/json")
        if m == "initialize":
            self.send_header("Mcp-Session-Id", "session-42")
        self.end_headers()
        self.wfile.write((f"event: message\ndata: {donnees}\n\n" if sse else donnees).encode())


serveur = ThreadingHTTPServer(("127.0.0.1", 0), Faux)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{serveur.server_address[1]}/mcp"
with client_mcp.ouvrir("web", {"type": "http", "url": url,
                               "headers": {"Authorization": "Bearer t"}}) as client:
    verifier("http : l'outil publié est listé", [o["name"] for o in client.outils()] == ["chercher"])
    verifier("http : un appel en réponse SSE rend son texte", client.appeler("chercher", {}) == "trouvé")
verifier("http : les en-têtes du gabarit partent", all(h.get("Authorization") == "Bearer t" for h, _ in recues))
verifier("http : l'identifiant de session est renvoyé après l'initialisation",
         all(h.get("Mcp-Session-Id") == "session-42" for h, c in recues[1:]), f"{[h.get('Mcp-Session-Id') for h, _ in recues]}")
serveur.shutdown()


class Geant(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"x" * 5_000_000)


geant = ThreadingHTTPServer(("127.0.0.1", 0), Geant)
threading.Thread(target=geant.serve_forever, daemon=True).start()
try:
    client_mcp.ouvrir("lourd", {"type": "http", "url": f"http://127.0.0.1:{geant.server_address[1]}/"})
    message = "aucune erreur"
except client_mcp.McpInjoignable as exc:
    message = str(exc)
verifier("http : une réponse géante est refusée en nommant le serveur",
         "lourd" in message and "trop longue" in message, message)
geant.shutdown()

# --- un message d'erreur ne porte jamais le chemin de l'URL ---------------
# Revue #272 : le chemin peut porter une clé propre à une conversation
# (l'outil de l'interface sert /mcp-interface/<clé>) — une panne ne la rend
# pas à l'écran, ni dans un journal. Le message dit l'adresse (hôte:port),
# rien de plus, pour tout serveur.
secret = socket.socket()
secret.bind(("127.0.0.1", 0))
secret_port = secret.getsockname()[1]
secret.close()  # personne n'écoute : la connexion échoue
try:
    client_mcp.ouvrir("secret", {"type": "http",
                                 "url": f"http://127.0.0.1:{secret_port}/mcp-interface/cle-a-ne-jamais-afficher"})
    message = "aucune erreur"
except client_mcp.McpInjoignable as exc:
    message = str(exc)
verifier("http : une panne dit l'adresse (hôte:port), jamais le chemin de l'URL",
         f"127.0.0.1:{secret_port}" in message and "cle-a-ne-jamais-afficher" not in message,
         message)

# --- la carte ---------------------------------------------------------------
carte = client_mcp.carte({"faux": [{"name": "lire_note", "description": "Lit une note.",
                                    "inputSchema": {"type": "object"}}],
                          "web": [{"name": "lire_note"}]})
noms = [o["function"]["name"] for o in carte]
verifier("carte : un nom par serveur et outil, sans collision", noms == ["faux__lire_note", "web__lire_note"], f"{noms}")
verifier("carte : description et schéma tels que publiés",
         carte[0]["function"]["description"] == "Lit une note."
         and carte[0]["function"]["parameters"] == {"type": "object"})
verifier("carte : un outil sans schéma reçoit un objet vide, pas rien",
         carte[1]["function"]["parameters"] == {"type": "object", "properties": {}})
verifier("carte : le nom se retraduit en (serveur, outil)",
         client_mcp.dechiffrer("web__lire_note") == ("web", "lire_note")
         and client_mcp.dechiffrer("lire") is None)

print(f"\n{'Tranche 3 MCP : tout passe' if not echecs else f'{echecs} échec(s).'}")
sys.exit(1 if echecs else 0)
