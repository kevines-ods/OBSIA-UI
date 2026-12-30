"""Phase 27, US-85 : le menu déroulant des conversations a quitté la barre du
haut ; l'étiquette dit le projet, suivi du nom de la conversation s'il en dit
plus ; un projet qui a plusieurs conversations les range sous lui dans le
panneau — depuis M3 (US-104), une par carnet, sur la ligne de son carnet — et
chacune s'ouvre d'un clic (Chromium)."""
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


coffre = tempfile.mkdtemp(prefix="obsia-us85-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-us85-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
# M3 : une conversation par carnet — trois carnets du même projet.
carnets = [f"PROJETS/alpha/carnets/2026-10-28-alpha-{i}.md" for i in (1, 2, 3)]
os.makedirs(os.path.join(coffre, "PROJETS", "alpha", "carnets"))
for i, carnet in enumerate(carnets, 1):
    with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
        f.write(f"---\ntitre: Carnet {i}\nprojet: Voix et dictée\nagent: assistant\nstatut: en cours\n---\n\n# Carnet {i}\n")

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
    premiere = appel("POST", "/sessions", {"chantier": carnets[0]})
    seconde = appel("POST", "/sessions", {"chantier": carnets[1]})
    appel("POST", f"/sessions/{premiere['id']}/nom", {"nom": "Relais 415"})
    troisieme = appel("POST", "/sessions", {"chantier": carnets[2]})
    sans = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "phase27_us85.mjs"), f"{base}/?token=j", premiere["id"], sans["id"], seconde["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        o, ap = m.get("1280:ouverture", {}), m.get("ouverte", {})
        verifier("la barre du haut n'a plus de menu des conversations", o.get("menu") is False, str(o))
        ids = sorted(d["id"] for d in o.get("depliees", []))
        verifier("le projet à plusieurs conversations les range sous lui, une par carnet",
                 ids == sorted([premiere["id"], seconde["id"], troisieme["id"]])
                 and sorted(d["nom"] for d in o.get("depliees", [])) == ["Carnet 1", "Carnet 2", "Carnet 3"], str(o.get("depliees")))
        for largeur in (1280, 390):
            g = m.get(f"{largeur}:ouverture", {})
            verifier(f"{largeur} : les carnets et leurs conversations sont en retrait sous leur projet",
                     (g.get("retrait") or 0) >= 14, str(g.get("retrait")))
            verifier(f"{largeur} : aucun défilement horizontal", g.get("largeurPage", 9999) <= largeur, str(g.get("largeurPage")))
        verifier("un clic sur la ligne d'un carnet ouvre sa conversation, et elle est marquée",
                 ap.get("courante") == premiere["id"] and any(d["id"] == premiere["id"] and d["courant"] for d in ap.get("depliees", [])), str(ap))
        verifier("l'étiquette dit le projet, puis le nom de la conversation qui en dit plus",
                 ap.get("visible") and ap.get("etiquette") == "Voix et dictée · Relais 415", str(ap.get("etiquette")))
        sc = m.get("sans-chantier", {})
        verifier("une conversation sans projet ni nom choisi n'affiche pas de nom automatique",
                 sc.get("courante") == sans["id"] and sc.get("visible") is False, str(sc))
        sp = m.get("supprimee", {})
        verifier("la corbeille d'une ligne de carnet supprime sa conversation, pas la plus récente",
                 seconde["id"] not in sp.get("sessions", []) and troisieme["id"] in sp.get("sessions", []) and premiere["id"] in sp.get("sessions", []),
                 str(sp.get("sessions")))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
