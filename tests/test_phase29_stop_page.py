"""Phase 29, US-86 : le bouton « Arrêter » de la page (Chromium) — un carré à
côté d'« Envoyer », sur la même ligne à 1280 comme à 390 px (vérification de
mise en page, pas une promesse de support mobile) ; inactif au repos, actif
pendant un tour ; un appui arrête le tour, que le fil dit « arrêté »."""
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
import fake_openai  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-p29-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-p29-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
modeles, port_modeles = fake_openai.demarrer()

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_modeles}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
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
    session = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "boucle"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "phase29_stop.mjs"), f"{base}/?token=j", session["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        for largeur in (1280, 390):
            c = m.get(f"{largeur}:repos", {})
            verifier(f"{largeur} : un carré d'au moins 44 px, nommé « Arrêter le tour en cours »",
                     c.get("carre") and c.get("nom") == "Arrêter le tour en cours", str(c))
            verifier(f"{largeur} : sur la ligne d'« Envoyer », à sa droite, dans l'écran",
                     c.get("memeLigne") and c.get("aDroite") and c.get("dansEcran"), str(c))
            verifier(f"{largeur} : aucun défilement horizontal", c.get("largeurPage", 9999) <= largeur, str(c))
            verifier(f"{largeur} : inactif au repos", c.get("actif") is False, str(c))
        e, a = m.get("en-cours", {}), m.get("arrete", {})
        verifier("actif pendant un tour qui tourne", e.get("actif") is True and e.get("termine") is False, str(e))
        verifier("un appui arrête le tour, et le bouton redevient inactif",
                 a.get("termine") is True and a.get("actif") is False, str(a))
        verifier("le fil dit « arrêté », le raisonnement produit reste", a.get("mention") and a.get("raisonnement", 0) > 0, str(a))
finally:
    srv.shutdown()
    srv.server_close()
    modeles.shutdown()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
