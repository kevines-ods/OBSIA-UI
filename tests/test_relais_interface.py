"""Deux correctifs du relais, repris de la PR #289.

  1. HTTP simple : toute requête absolue part en forme origine, chemin vide
     compris (`GET http://h:81` ou `GET http://h:81/` partait telle quelle, et
     un serveur local rendait 404) ; la connexion se ferme après la réponse,
     sans quoi la requête suivante d'un client honnête partirait brute ;
  2. l'interface elle-même ne se joint jamais par le relais, même déclarée en
     liste ou accordée par l'arbitre : le relais tourne hors du bac, sa boucle
     locale est celle du poste. Jugé sur l'adresse réellement jointe, pas sur
     le nom demandé ; un autre service du poste sur le même port se joint.

Usage : python3 tests/test_relais_interface.py
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-interface-")
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
COFFRE = os.path.join(FAUX_XDG, "coffre")
DONNEES = os.path.join(FAUX_XDG, "donnees")
os.makedirs(os.path.join(COFFRE, "OBSIA"))
os.makedirs(DONNEES)
os.environ.update(OBSIA_UI_TOKEN="jeton-de-test", OBSIA_VAULT_PATH=COFFRE,
                  OBSIA_UI_HOST="127.0.0.1", OBSIA_UI_PORT="0", OBSIA_UI_DATA=DONNEES)

from obsia_ui import relais  # noqa: E402
from obsia_ui.config import charger  # noqa: E402
from obsia_ui.server import construire_serveur  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


def par_le_relais(chemin: str, tete: str) -> str:
    """La tête part par la socket du pont ; la réponse, jusqu'à la fermeture."""
    recu = b""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
        c.settimeout(6)
        c.connect(chemin)
        c.sendall(tete.encode())
        try:
            while len(recu) < 20000:
                bout = c.recv(4000)
                if not bout:
                    break
                recu += bout
                if recu.startswith(b"HTTP/1.1 200 Connection established"):
                    break
        except OSError as exc:
            recu += f"[{type(exc).__name__}]".encode()
    return recu.decode("utf-8", "replace")


def refus_consignes() -> list:
    """Les lignes entières du journal : la dernière peut être en cours d'écriture."""
    with open(os.path.join(DONNEES, "relais-journal.jsonl"), encoding="utf-8") as f:
        lignes = [json.loads(ligne) for ligne in f if ligne.endswith("\n")]
    return [ligne for ligne in lignes if ligne.get("refus") == "interface"]


# ------------------------------------------------ 1. la forme de la requête
for brute, attendue in (
        ("GET http://h:81 HTTP/1.1", "GET / HTTP/1.1"),
        ("GET http://h:81/ HTTP/1.1", "GET / HTTP/1.1"),
        ("GET http://h:81/a/b?x=1 HTTP/1.1", "GET /a/b?x=1 HTTP/1.1"),
        ("GET http://h:81//a HTTP/1.1", "GET //a HTTP/1.1"),
        ("GET http://h:81?x=1 HTTP/1.1", "GET /?x=1 HTTP/1.1"),
        ("GET http://h:81?u=http://z/y HTTP/1.1", "GET /?u=http://z/y HTTP/1.1")):
    hote, port, tete = relais.Relais._decortiquer(brute, [brute, "Host: h:81"])
    premiere = (tete or b"").decode().split("\r\n")[0]
    verifier(f"« {brute} » part en forme origine",
             (hote, port, premiere) == ("h", 81, attendue), (hote, port, premiere))

brute = "GET http://h:81/ HTTP/1.1"
_, _, tete = relais.Relais._decortiquer(
    brute, [brute, "Host: h:81", "Proxy-Connection: keep-alive", "connection: keep-alive", "Keep-Alive: 300"])
entetes = tete.decode().split("\r\n\r\n")[0].split("\r\n")[1:]
verifier("une seule requête par connexion : « Connection: close », et lui seul",
         entetes == ["Host: h:81", "Connection: close"], entetes)


# ------------------------------------------------ 2. l'adresse jointe
class Jointe:
    def __init__(self, la_bas, ici):
        self._la_bas, self._ici = la_bas, ici

    def getpeername(self):
        return self._la_bas

    def getsockname(self):
        return self._ici


PRIVEE = ("192.0.2.7", 81)
for libelle, ecoute, la_bas, ici, attendu in (
        ("son adresse exacte", PRIVEE, PRIVEE, ("192.0.2.7", 5), True),
        ("la même, vue en IPv6", ("127.0.0.1", 81), ("::ffff:127.0.0.1", 81, 0, 0), ("::1", 5, 0, 0), True),
        ("un autre service du poste, même port", PRIVEE, ("127.0.0.1", 81), ("127.0.0.1", 5), False),
        ("l'inverse aussi", ("127.0.0.1", 81), PRIVEE, ("192.0.2.7", 5), False),
        ("un autre port à son adresse", PRIVEE, ("192.0.2.7", 82), ("192.0.2.7", 5), False),
        ("écoute partout, par la boucle", ("0.0.0.0", 81), ("127.0.0.2", 81), ("127.0.0.1", 5), True),
        ("écoute partout, par la boucle IPv6", ("::", 81), ("::1", 81, 0, 0), ("::1", 5, 0, 0), True),
        ("écoute partout, par son adresse privée", ("0.0.0.0", 81), PRIVEE, ("192.0.2.7", 5), True),
        ("écoute partout, mais une autre machine", ("0.0.0.0", 81), ("192.0.2.9", 81), ("192.0.2.7", 5), False)):
    verifier(f"{libelle} : {'interface' if attendu else 'pas l’interface'}",
             relais.joint_l_interface(Jointe(la_bas, ici), ecoute) is attendu)


# ------------------------------------------- 3. bout en bout, vraie interface
class Appli(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # garde la connexion, sauf demande contraire
    recues = []

    def do_GET(self):
        self.recues.append(self.path)
        corps = b"appli-du-poste"
        self.send_response(200)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


appli = ThreadingHTTPServer(("127.0.0.1", 0), Appli)
threading.Thread(target=appli.serve_forever, daemon=True).start()
port_appli = appli.server_address[1]
interface = construire_serveur(charger())
threading.Thread(target=interface.serve_forever, daemon=True).start()
port_ui = interface.server_address[1]

try:
    formes = ("127.0.0.1", "localhost", "0.0.0.0", "2130706433")
    with open(os.path.join(DONNEES, relais.LISTE_BLANCHE_NOM), "w", encoding="utf-8") as f:
        json.dump({"direct": [f"127.0.0.1:{port_appli}"] + [f"{h}:{port_ui}" for h in formes]}, f)
    pont = relais.socket_du_pont(relais.chemin_socket(DONNEES), "direct")

    rep = par_le_relais(pont, f"GET http://127.0.0.1:{port_appli} HTTP/1.1\r\nHost: x\r\n\r\n")
    verifier("une autre appli du poste, déclarée, se joint, chemin vide compris",
             "appli-du-poste" in rep and Appli.recues == ["/"], (rep, Appli.recues))
    verifier("… et la connexion se ferme après sa réponse", "[TimeoutError]" not in rep, rep)

    for forme in formes:
        rep = par_le_relais(pont, f"GET http://{forme}:{port_ui}/ HTTP/1.1\r\nHost: x\r\n\r\n")
        verifier(f"l'interface, déclarée sous « {forme} », est refusée",
                 rep.startswith("HTTP/1.1 403") and "X-Obsia-Refus: interface" in rep, rep[:200])
    rep = par_le_relais(pont, f"CONNECT 127.0.0.1:{port_ui} HTTP/1.1\r\n\r\n")
    verifier("… par un tunnel aussi", rep.startswith("HTTP/1.1 403"), rep[:200])
    verifier("le refus se nomme et dit que ce n'est pas une panne",
             "l'interface elle-même" in rep and "pas une panne réseau" in rep, rep)
    # Le relais consigne après avoir fermé la connexion : la dernière ligne
    # peut suivre la réponse. On attend le compte, puis un court répit pour
    # qu'une ligne en trop ait le temps de paraître.
    refus = refus_consignes()
    fin = time.monotonic() + 10
    while len(refus) < len(formes) + 1 and time.monotonic() < fin:
        time.sleep(0.05)
        refus = refus_consignes()
    time.sleep(0.3)
    refus = refus_consignes()
    verifier("chaque refus se consigne une fois", len(refus) == len(formes) + 1, refus)
finally:
    interface.shutdown()
    interface.server_close()
    appli.shutdown()
    appli.server_close()
    shutil.rmtree(FAUX_XDG, ignore_errors=True)

print("\nTout réussit." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
