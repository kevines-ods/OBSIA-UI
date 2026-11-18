"""Le tiroir des modules se pose sur la dernière colonne (2026-11-18).

Retour de l'utilisateur : en « trois colonnes, fil au centre », ouvrir un
module de Configuration coupait le fil en deux (de 2/4 à 1/4 de l'écran) alors
que la colonne de droite était libre. Désormais, sur grand écran, s'il existe
une colonne après celle du fil, le tiroir la recouvre et le fil garde sa
largeur ; sinon (deux colonnes), le tiroir partage la colonne du fil, comme
avant. Mesuré dans Chromium.

Usage : python3 tests/test_tiroir_derniere_colonne.py [fichier de capture]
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


coffre = tempfile.mkdtemp(prefix="obsia-tiroir-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-tiroir-donnees-")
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
        sortie = subprocess.run([node, os.path.join(ICI, "tiroir_colonne.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j"] + sys.argv[1:2],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        t = m.get("trois-fil-centre", {})
        a, o = t.get("avant") or {}, t.get("ouvert") or {}
        verifier("trois colonnes : le module ouvert est visible", o.get("agentsVisible") is True, str(o))
        verifier("trois colonnes : le fil garde sa largeur, tiroir ouvert",
                 (a.get("fil") or {}).get("l") and abs((o.get("fil") or {}).get("l", 0) - a["fil"]["l"]) <= 2,
                 f"avant {a.get('fil')} · ouvert {o.get('fil')}")
        d, ti = o.get("derniere") or {}, o.get("tiroir") or {}
        verifier("trois colonnes : le tiroir recouvre la dernière colonne",
                 bool(ti) and abs(ti.get("x", -99) - d.get("x", 0)) <= 2 and abs(ti.get("l", 0) - d.get("l", 0)) <= 2,
                 f"tiroir {ti} · dernière colonne {d}")
        deux = m.get("deux-fil-large", {})
        verifier("deux colonnes : le tiroir reste dans la colonne du fil, comme avant",
                 (deux.get("ouvert") or {}).get("parent") == "module-fil" and (deux.get("ouvert") or {}).get("agentsVisible") is True,
                 str(deux.get("ouvert")))
finally:
    srv.shutdown()
print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
