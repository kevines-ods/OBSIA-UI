"""Tranche 1, point C — le serveur démarre sans segno ; seul le QR le réclame.

`import segno` vivait au niveau du module `obsia_ui/gestionnaire/agents.py` :
une machine sans la dépendance — elle n'est pas dans la bibliothèque standard,
et c'est la seule du dépôt — ne pouvait pas **démarrer** l'interface, alors que
segno ne sert qu'au QR code de la route d'appairage.

Ce fichier fait tourner le vrai serveur **sans segno** (caché par un bloqueur
d'import dans l'interpréteur enfant), puis **avec** :

- sans segno, le serveur démarre et une route ordinaire répond (`/agents`,
  200) : la dépendance ne tient pas le reste en otage ;
- sans segno, `GET /appairage` répond en nommant la dépendance manquante
  (503), au lieu du 500 du filet ou d'une connexion morte ;
- avec segno, la même route rend bien un QR (200, une donnée SVG) : le
  comportement d'avant la tranche ne bouge pas.

Rouge sur `main` avant le correctif : l'import de segno manque et l'enfant
meurt avant d'avoir ouvert sa prise — le serveur ne démarre pas du tout.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
ECHECS = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


#: Le serveur de l'enfant, écrit comme celui des autres suites de routes :
#: coffre minimal, port libre, jeton d'un caractère. `sys.argv[3]` dit si
#: segno doit être caché à l'import.
ENFANT = r'''
import contextlib, io, os, sys, threading, urllib.error, urllib.request

if sys.argv[3] == "cacher":
    class SansSegno:
        def find_spec(self, nom, *args, **kwargs):
            if nom == "segno" or nom.startswith("segno."):
                raise ModuleNotFoundError("segno absent (c'est ce que le test eprouve)")
            return None
    sys.meta_path.insert(0, SansSegno())

sys.path.insert(0, sys.argv[1])
root = sys.argv[2]

coffre = os.path.join(root, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(root, "donnees"),
                   "OBSIA_UI_TERMINAL": ""})

from obsia_ui import config, server

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % srv.server_address[1]

def prendre(chemin):
    try:
        with urllib.request.urlopen(base + chemin, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()

print("AGENTS %d" % prendre("/agents?token=j")[0])
statut, corps = prendre("/appairage?token=j")
print("APPAIRAGE %d %s" % (statut, corps.strip()))
'''


def mesurer(segno: str) -> dict:
    racine = tempfile.mkdtemp(prefix="obsia-sans-segno-")
    try:
        proc = subprocess.run(
            [sys.executable, "-c", ENFANT, RACINE, racine, segno],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60,
        )
    finally:
        shutil.rmtree(racine, ignore_errors=True)
    if proc.returncode != 0:
        lignes = [l for l in proc.stderr.strip().splitlines() if l]
        faute = lignes[-1] if lignes else ""
        return {"erreur": f"l'enfant est mort avant de répondre (code {proc.returncode}) : {faute}"}
    sortie: dict[str, str] = {}
    for ligne in proc.stdout.splitlines():
        morceaux = ligne.split(" ", 1)
        if len(morceaux) == 2:
            sortie[morceaux[0]] = morceaux[1]
    return sortie


# 1) Sans segno : le serveur démarre et une route ordinaire répond.
sans = mesurer("cacher")
verifier(
    "sans segno, le serveur démarre et une route ordinaire répond (200)",
    sans.get("AGENTS") == "200",
    sans.get("erreur", f"AGENTS={sans.get('AGENTS', 'muet')}"),
)

# 2) Sans segno : la route qui a besoin de segno le dit, elle ne rend pas au
#    filet ni une connexion morte.
appairage = sans.get("APPAIRAGE", "")
statut = appairage.split(" ")[0] if appairage else ""
verifier(
    "sans segno, /appairage rend 503 en nommant la dépendance",
    statut == "503" and "segno" in appairage,
    appairage[:200] or "aucune réponse de la route d'appairage",
)

# 3) Avec segno : la route d'appairage rend bien un QR, comme avant.
avec = mesurer("laisser")
appairage = avec.get("APPAIRAGE", "")
verifier(
    "avec segno, /appairage rend 200 et une donnée de QR",
    appairage.startswith("200") and "data:image/svg" in appairage,
    appairage[:200] or avec.get("erreur", "aucune réponse de la route d'appairage"),
)

if ECHECS:
    print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
elif not ECHECS:
    print("\nAppairage sans segno : tout est vert.")
sys.exit(1 if ECHECS else 0)
