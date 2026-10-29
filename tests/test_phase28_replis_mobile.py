"""Phase 28 : un pli ouvert (raisonnement, sous-agent fini) le reste quand le
fil se redessine ; la carte d'un sous-agent tient dans un écran de téléphone
(Chromium)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-p28-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-p28-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "0-PROJETS/alpha/carnets/2026-10-28-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: Voix et dictée\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")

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


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "phase28_replis_mobile.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        for largeur in (1280, 390):
            c = m.get(f"{largeur}:carte", {})
            verifier(f"{largeur} : la carte du sous-agent est rendue", c.get("carte") is True, str(c))
            verifier(f"{largeur} : la carte ne dépasse pas l'écran", (c.get("droite") or 9999) <= largeur, str(c))
            verifier(f"{largeur} : aucun défilement horizontal", c.get("largeurPage", 9999) <= largeur, str(c))
        o, r, f = m.get("ouverts", {}), m.get("redessine", {}), m.get("referme", {})
        verifier("les deux plis s'ouvrent d'un clic", o.get("raisonnementOuvert") and o.get("sousAgentOuvert"), str(o))
        verifier("le raisonnement ouvert le reste après un nouveau rendu", r.get("raisonnementOuvert") is True, str(r))
        verifier("le sous-agent fini ouvert le reste après un nouveau rendu", r.get("sousAgentOuvert") is True, str(r))
        verifier("un pli refermé le reste après un nouveau rendu", f.get("raisonnementOuvert") is False, str(f))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
