"""Un redémarrage ne fait plus perdre un tour en silence (2026-11-19).

Retour de l'utilisateur : la fusion d'une PR a redémarré le service en plein
tour, coupé et jamais repris ; et la page restée ouverte tournait encore sur
l'ancien code. Ce fichier éprouve, côté serveur :

  1. `GET /occupation`, sans jeton, ne dit qu'un booléen : faux au repos,
     vrai dès qu'un tour n'est pas terminé (le déployeur s'en sert pour
     attendre — son cas vit dans tests/test_deploiement.py) ;
  2. chaque réponse JSON porte `X-Obsia-Version`, l'empreinte du code servi ;
  3. un tour relu non terminé après un redémarrage est marqué `interrompu` ;

et côté page (harnais, `scenarioRedemarrage`) le bouton « Reprendre » et le
bandeau « nouvelle version ».

Usage : python3 tests/test_redemarrage_sans_perte.py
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
import urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


coffre = tempfile.mkdtemp(prefix="obsia-redemarrage-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-redemarrage-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
from obsia_ui import config, server  # noqa: E402
from obsia_ui.session import Session, Tour  # noqa: E402
try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def lire(chemin):
    with urllib.request.urlopen(base + chemin, timeout=5) as r:
        return r.status, json.load(r), r.headers.get("X-Obsia-Version")


try:
    st, corps, version = lire("/occupation")
    verifier("/occupation répond sans jeton, au repos : occupé faux",
             st == 200 and corps == {"occupe": False}, f"{st} {corps}")
    verifier("la réponse porte la version du code servi", bool(version) and len(version) == 12, repr(version))
    magasin = srv.dependances.magasin
    session = magasin.creer("assistant", "openai_compat", "m")
    tour = Tour(instruction="travaille")
    tour.termine = False
    session.tours.append(tour)
    st, corps, _ = lire("/occupation")
    verifier("un tour en cours : occupé vrai, et rien d'autre n'est dit", corps == {"occupe": True}, str(corps))
    tour.termine = True
    st, corps, _ = lire("/occupation")
    verifier("le tour fini : occupé redevient faux", corps == {"occupe": False}, str(corps))

    relu = Session.depuis_dict({"id": "x" * 32, "agent": "assistant", "fournisseur": "f", "modele": "m",
                                "tours": [{"instruction": "travaille", "termine": False}]})
    verifier("un tour relu non terminé après redémarrage est marqué interrompu",
             relu.tours[0].termine is True and relu.tours[0].interrompu is True, str(relu.tours[0]))
finally:
    srv.shutdown()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

# -- la page ---------------------------------------------------------------
node = shutil.which("node")
verifier("node est là (requis pour le harnais de page)", bool(node))
if node:
    proc = subprocess.run([node, os.path.join(RACINE, "tests", "harnais_page.mjs"),
                           os.path.join(RACINE, "obsia_ui", "static", "app.html")],
                          capture_output=True, text=True, timeout=180, cwd=RACINE)
    rapport = json.loads(proc.stdout) if proc.returncode == 0 else {"verifications": []}
    siennes = [v for v in rapport["verifications"] if v["scenario"] == "redémarrage"]
    verifier("le harnais a rejoué le scénario « redémarrage »", len(siennes) >= 4, f"{len(siennes)} vérification(s) ; {proc.stderr[-300:]}")
    for v in siennes:
        verifier(f"page — {v['nom']}", v["ok"], v["detail"])

print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
