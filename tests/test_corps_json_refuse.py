"""Tranche 1, point B — un corps JSON mal formé rend 400, jamais 500.

`_corps_json` (`obsia_ui/gestionnaire/socle.py`) lisait `Content-Length` sans
les garde-fous de `_corps_brut` : une longueur illisible (« abc ») levait un
`ValueError` que le filet transformait en **500**, un JSON qui n'est pas un
objet (`[1,2]`) explosait plus loin dans la route, et rien ne plafonnait ce que
le serveur acceptait de lire.

Ce fichier éprouve les quatre bords contre un vrai serveur :

- `Content-Length: abc` → 400 « illisible », pas un 500 du filet ;
- une longueur déclarée au-delà du plafond (`TAILLE_MAX_JSON`, 1 Mo) → 400
  rendu **sans lire le corps** : le serveur refuse avant d'avaler ce qu'on
  s'apprête à jeter — même garde qu'`_corps_brut` pour la voix ;
- un JSON décodé qui n'est pas un objet (`[1,2]`) → 400 ;
- un objet JSON normal continue sa route (`/sessions` crée la conversation,
  201 comme toujours) : le garde ne doublonne pas les corps valides.

Rouge sur `main` avant le correctif : « abc » rend 500, `[1,2]` rend 500, et la
longueur au-delà du plafond n'est pas refusée avant lecture.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-corps-json-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"),
                   "OBSIA_UI_TERMINAL": ""})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
HOTE, PORT = srv.server_address[0], srv.server_address[1]
BASE = f"http://{HOTE}:{PORT}"


def requete_brute(chemin: str, jeton: str, longueur: str, corps: bytes, delai: float = 5.0):
    """Une requête écrite entête par entête : `http.client` ne sait pas mentir
    sur `Content-Length`, c'est pourtant ce que ce test demande."""
    avec = socket.create_connection((HOTE, PORT), timeout=delai)
    lignes = [f"POST {chemin}?token={jeton} HTTP/1.1", f"Host: {HOTE}:{PORT}",
              "Content-Type: application/json", f"Content-Length: {longueur}", "Connection: close"]
    avec.sendall(("\r\n".join(lignes) + "\r\n\r\n").encode() + corps)
    morceaux = []
    try:
        avec.settimeout(delai)
        while True:
            lu = avec.recv(65536)
            if not lu:
                break
            morceaux.append(lu)
    except TimeoutError:
        return None, b""
    finally:
        avec.close()
    brut = b"".join(morceaux)
    premiere = brut.split(b"\r\n", 1)[0].decode("utf-8", "replace")
    statut = int(premiere.split(" ")[1]) if len(premiere.split(" ")) > 1 else 0
    return statut, brut


# 1) `Content-Length: abc` — la faute du client, pas une panne du serveur.
statut, _ = requete_brute("/sessions", "j", "abc", b"{}")
verifier("une longueur illisible rend 400", statut == 400, f"statut {statut}")

# 1bis) Une longueur négative ne doit **pas partir en lecture** — même garde
#    que `_corps_brut` (`<= 0`, pas `== 0`) : un `read()` avec une taille
#    négative lit « tout jusqu'à la fin » et la connexion attendrait. Le corps
#    est vide, la conversation se crée (201).
statut, _ = requete_brute("/sessions", "j", "-5", b"{}")
verifier("une longueur négative ne part jamais en lecture", statut == 201, f"statut {statut}")



# 2) Longueur déclarée au-delà du plafond : refusée **avant lecture** — au-delà
#    quelques octets sont envoyés, le reste n'arrive jamais : si le serveur
#    lisait d'abord (le comportement d'avant la tranche), il attendrait des
#    octets qui ne viennent pas, et le délai du client expirerait (`None`).
from obsia_ui.gestionnaire import commun  # noqa: E402
verifier(
    "le plafond du corps JSON existe (TAILLE_MAX_JSON)",
    hasattr(commun, "TAILLE_MAX_JSON"),
    "obsia_ui/gestionnaire/commun.py ne définit pas TAILLE_MAX_JSON",
)
TAILLE_MAX_JSON = getattr(commun, "TAILLE_MAX_JSON", 0)
si_plafond = str(TAILLE_MAX_JSON + 1) if TAILLE_MAX_JSON else "1048577"
statut, _ = requete_brute("/sessions", "j", si_plafond, b'{"instruction": "r", ')
verifier("une longueur au-delà du plafond rend 400 sans lire le corps", statut == 400, f"statut {statut}")

# 3) Un JSON décodé qui n'est pas un objet : la route attend un dictionnaire.
req = urllib.request.Request(f"{BASE}/sessions?token=j", data=b"[1,2]", method="POST")
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        statut, corps = r.status, r.read()
except urllib.error.HTTPError as exc:
    statut, corps = exc.code, exc.read()
verifier("un JSON qui n'est pas un objet rend 400", statut == 400, f"statut {statut} — {corps[:120]}")

# 4) Un objet JSON normal continue sa route : la conversation se crée.
req = urllib.request.Request(f"{BASE}/sessions?token=j", data=b"{}", method="POST")
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        statut, corps = r.status, r.read()
except urllib.error.HTTPError as exc:
    statut, corps = exc.code, exc.read()
verifier("un objet JSON normal crée toujours la conversation (201)", statut == 201, f"statut {statut} — {corps[:120]}")

if ECHECS:
    print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
elif not ECHECS:
    print("\nCorps JSON mal formé : tout est vert.")
sys.exit(1 if ECHECS else 0)
