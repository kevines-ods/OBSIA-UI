"""DESIGN §5 (2026-12-08) : le signal « travail en cours » — trois points qui
ondulent sur 1,4 s dans la bulle d'un tour pas fini, avant la réponse puis à sa
suite ; rien sur un tour fini ou arrêté ; immobiles quand l'appareil demande
moins de mouvement ; le « … » reste dans le texte (Chromium)."""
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


coffre = tempfile.mkdtemp(prefix="obsia-points-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-points-donnees-")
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


def appel(methode, chemin, corps=None):
    import urllib.request
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    session = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "points_travail.mjs"), f"{base}/?token=j", session["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        b = m.get("normal", {}).get("parBulle", [])
        verifier("quatre bulles d'agent rendues", len(b) == 4, str(b))
        if len(b) == 4:
            fini, arrete, ecrit, reflechit = b
            verifier("un tour fini ne porte pas de points", fini is None, str(fini))
            verifier("un tour arrêté ne porte pas de points", arrete is None, str(arrete))
            verifier("pendant l'écriture, les points suivent la réponse et le disent",
                     bool(ecrit) and ecrit["dit"] == "L'agent écrit" and ecrit["texte"] == "L'agent écrit…", str(ecrit))
            # Remplace « role=status » (relecture 2026-12-09) : recréée à chaque
            # morceau du flux, la région vivante répétait l'annonce. Les points
            # se taisent, le texte caché dit l'état.
            verifier("ni région vivante ni point lu par le lecteur d'écran",
                     bool(ecrit) and ecrit["role"] is None and ecrit["cache"], str(ecrit))
            verifier("avant la réponse, les points disent que l'agent réfléchit",
                     bool(reflechit) and reflechit["dit"] == "L'agent réfléchit", str(reflechit))
            verifier("le « … » reste dans le texte", bool(reflechit) and reflechit["texte"] == "L'agent réfléchit…", str(reflechit))
            verifier("les points ondulent, sur 1,4 s", bool(reflechit) and reflechit["anime"] == "points-onde" and reflechit["duree"] == "1.4s", str(reflechit))
        o = m.get("redessin", {}).get("opacites", [])
        verifier("redessinés toutes les 80 ms, les points ondulent encore",
                 len(o) >= 10 and max(o) > 0.8 and min(o) < 0.6, str(o))
        r = m.get("reduit", {}).get("parBulle", [])
        verifier("moins de mouvement demandé : les points restent, immobiles",
                 len(r) == 4 and bool(r[3]) and r[3]["anime"] == "none", str(r))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
