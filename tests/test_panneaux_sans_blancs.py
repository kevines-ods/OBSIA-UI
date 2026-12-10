"""Les panneaux sans lignes vides (2026-12-10) : au téléphone, aucun panneau
n'affiche l'indentation de son gabarit HTML comme des lignes vides — le vide
vu sous « Options » de Nouvelle session, puis dans Fournisseurs et Voix au tour
des écrans (Chromium)."""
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
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-blancs-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-blancs-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "PROJETS/alpha/carnets/2026-12-10-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: Alpha\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"

try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "panneaux_sans_blancs.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=300)
        m = {x["panneau"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        # Les panneaux où le vide a été vu doivent avoir été ouverts : sinon la
        # mesure, à zéro, ne prouverait rien.
        for nom in ("nouvelle-session", "fournisseurs", "voix-reglages"):
            verifier(f"{nom} : le panneau s'est ouvert pour la mesure", m.get(nom, {}).get("ouvert") is True, str(m.get(nom)))
        e = m.get("fournisseurs", {}).get("ecart")
        verifier("Fournisseurs : les favoris et les fournisseurs enregistrés restent séparés", e is not None and 12 <= e <= 48, str(e))
        for nom, x in sorted(m.items()):
            if x.get("ouvert"):
                verifier(f"{nom} : aucune ligne vide venue du gabarit", x.get("blanc", 999) < 4, str(x))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
