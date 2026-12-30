"""Le fil garde sa place quand la disposition change (2026-11-20).

Retour de l'utilisateur : la conversation d'un chantier qui a sa propre
disposition se rouvrait au tout début. Le fil était rendu et descendu en bas,
puis `appliquerDisposition` détachait et rattachait les modules, le fil
compris — et un élément détaché perd son défilement. Désormais le fil revient
en bas s'il y était, et garde sa position s'il avait été remonté pour relire.
Mesuré dans Chromium.

2026-12-19 (retour de l'utilisateur) : en passant d'une conversation à l'autre
par le menu, le fil s'ouvrait à la position laissée dans la précédente — souvent
tout en haut. Chaque conversation s'ouvre désormais sur son dernier message,
au bureau et au téléphone.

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

import fake_openai

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)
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
serveur_openai, port_openai = fake_openai.demarrer()
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_openai}",
                   "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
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
        for largeur in ("bureau", "telephone"):
            for cle, quoi in (("a-ouverte", "une conversation ouverte depuis le menu"),
                              ("b-apres-a-remontee", "la suivante, après avoir remonté la précédente"),
                              ("retour-sur-a", "le retour sur la première, après avoir remonté la seconde")):
                x = m.get(f"{largeur}-{cle}") or {}
                verifier(f"{largeur} : {quoi} s'ouvre sur son dernier message",
                         x.get("max", 0) > 400 and abs(x.get("haut", -1) - x["max"]) <= 8, str(x))
finally:
    srv.shutdown()
    serveur_openai.shutdown()
print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
