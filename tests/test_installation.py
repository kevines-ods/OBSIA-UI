"""DESIGN §1 bis, étape 4 (2026-12-09) : l'application s'installe — manifeste
lu sans erreur, servi sans jeton, qui n'en porte aucun ; sans jeton, la page le
dit et propose d'appairer l'appareil (l'application installée sur iPhone ne
partage pas la mémoire de Safari) ; d'un lien collé, elle ne garde que le jeton
et recharge sa propre racine (Chromium)."""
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


coffre = tempfile.mkdtemp(prefix="obsia-installation-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-installation-donnees-")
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
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "installation.mjs"), base, "j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        ne, ts, lc = (m.get(k, {}) for k in ("neuf", "texte-sans-jeton", "lien-colle"))
        verifier("la page déclare son manifeste et l'icône d'iOS",
                 ne.get("manifeste") == "/manifeste.webmanifest" and ne.get("pomme") == "/apple-touch-icon.png", str(ne))
        verifier("le navigateur lit le manifeste sans erreur",
                 ne.get("erreursManifeste") == [] and str(ne.get("urlManifeste", "")).endswith("/manifeste.webmanifest"), str(ne))
        # Sur 127.0.0.1, contexte sûr : Chromium dit si l'application s'installe
        # (manifeste, icônes 192 et 512, start_url). Sur une adresse http du
        # réseau privé, Android n'en fera qu'un raccourci (DESIGN §1 bis).
        verifier("Chromium juge l'application installable", ne.get("installable") == [], str(ne.get("installable")))
        verifier("sans jeton, la page propose d'appairer l'appareil", ne.get("panneau") is True and not ne.get("stocke"), str(ne))
        verifier("un texte sans jeton est refusé, avec la raison, sans rien ranger",
                 ts.get("panneau") is True and bool(ts.get("aide")) and not ts.get("stocke"), str(ts))
        verifier("d'un lien collé, seul le jeton est gardé ; la page recharge sa racine",
                 lc.get("stocke") == "j" and lc.get("adresse") == "/", str(lc))
        verifier("appairée, la page cache le panneau et ne montre plus de refus",
                 lc.get("panneau") is False and lc.get("refus") is None, str(lc))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
