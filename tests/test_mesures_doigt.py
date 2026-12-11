"""DESIGN §1 bis, étape 2 (2026-12-09) : les mesures au doigt — sous un pointeur
grossier, aucune cible visible sous 44 × 44 px, aucun champ sous 16 px (iOS
zoomerait), et le cadre d'un contrôle libellé au trait franc dès le repos ; à la
souris, le cadre reste au filet (Chromium)."""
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


coffre = tempfile.mkdtemp(prefix="obsia-doigt-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-doigt-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "PROJETS/alpha/carnets/2026-12-08-alpha.md"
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
        sortie = subprocess.run([node, os.path.join(ICI, "mesures_doigt.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        ecrans = ["fil", "agents", "fournisseurs", "voix-reglages", "contexte", "conversations"]
        verifier("le doigt est bien émulé (pointer: coarse)", m.get("doigt:fil", {}).get("grossier") is True, str(m.get("doigt:fil")))
        for e in ecrans:
            x = m.get(f"doigt:{e}", {})
            verifier(f"au doigt, {e} : aucune cible sous 44 × 44 px", bool(x) and x.get("petites") == [], str(x.get("petites")))
            verifier(f"au doigt, {e} : aucun champ sous 16 px", bool(x) and x.get("champs") == [], str(x.get("champs")))
            verifier(f"au doigt, {e} : la page ne défile pas en largeur", x.get("largeurPage", 9999) <= 390, str(x.get("largeurPage")))
        d, s = m.get("doigt:fil", {}), m.get("souris:fil", {})
        verifier("au doigt, un contrôle libellé porte le trait franc dès le repos (#5E6A8F)",
                 d.get("cadreEnvoyerPlus") == "rgb(94, 106, 143)", str(d.get("cadreEnvoyerPlus")))
        verifier("au doigt, un volet garde son marqueur ▶ et ses 44 px (relecture 2026-12-09)",
                 d.get("marqueur", {}).get("affichage") == "list-item" and d.get("marqueur", {}).get("hauteur", 0) >= 44,
                 str(d.get("marqueur")))
        verifier("à la souris, il garde le filet au repos", s.get("grossier") is False and s.get("cadreEnvoyerPlus") not in (None, "rgb(94, 106, 143)"),
                 str(s))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
