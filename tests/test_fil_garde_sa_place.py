"""Le fil garde sa place quand la disposition change (2026-11-20).

Retour de l'utilisateur : la conversation d'un chantier qui a sa propre
disposition se rouvrait au tout début. Le fil était rendu et descendu en bas,
puis `appliquerDisposition` détachait et rattachait les modules, le fil
compris — et un élément détaché perd son défilement. Désormais le fil revient
en bas s'il y était, et garde sa position s'il avait été remonté pour relire.
Mesuré dans Chromium.

Usage : python3 tests/test_fil_garde_sa_place.py
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


coffre = tempfile.mkdtemp(prefix="obsia-fil-place-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-fil-place-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
from obsia_ui import config, server  # noqa: E402
try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "fil_garde_sa_place.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        a, b, r = m.get("en-bas-avant") or {}, m.get("en-bas-apres") or {}, m.get("remonte-apres") or {}
        verifier("le fil défile et part du bas", a.get("max", 0) > 400 and abs(a.get("haut", -1) - a["max"]) <= 8, str(a))
        verifier("en bas avant le changement de disposition, en bas après",
                 b.get("max", 0) > 400 and abs(b.get("haut", -1) - b["max"]) <= 8, str(b))
        verifier("remonté pour relire, il garde sa position", abs(r.get("haut", -1) - 200) <= 8, str(r))
finally:
    srv.shutdown()
print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
