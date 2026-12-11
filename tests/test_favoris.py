"""Cadrage des versions d'agent (2026-12-09), décision 2 : les modèles favoris,
la liste courte que le « + » propose pour changer de modèle.

Serveur : `GET /favoris`, `POST /favoris` {outil, modele}, `POST /favoris/retrait` :
  1. ajouter, sans doublon ; refuser un outil inconnu, un nom sur deux lignes ;
  2. au plus 20 favoris, le 21e refusé en le disant ;
  3. un favori dont l'outil a disparu reste, dit « non disponible » ;
  4. un `favoris.json` illisible se dit (500) et n'est pas écrasé ;
  5. le fichier ne porte que des noms (aucune clé).
Page (Chromium, 390 px) : la section est en tête du panneau Fournisseurs ;
l'outil suggère ses modèles ; ajouter puis retirer, bouton au nom accessible.

Usage : python3 tests/test_favoris.py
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
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


class Modeles(BaseHTTPRequestHandler):
    """Un faux service compatible OpenAI qui annonce deux modèles."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "modele-a"}, {"id": "modele-b"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


racine = tempfile.mkdtemp(prefix="obsia-favoris-")
coffre = os.path.join(racine, "coffre")
donnees = os.path.join(racine, "donnees")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
os.makedirs(donnees)
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")

service = ThreadingHTTPServer(("127.0.0.1", 0), Modeles)
threading.Thread(target=service.serve_forever, daemon=True).start()
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{service.server_address[1]}",
                   "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
FICHIER = os.path.join(donnees, "favoris.json")


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


try:
    # -- 1. ajouter, sans doublon -------------------------------------------------
    code, r = appel("GET", "/favoris")
    verifier("sans fichier, aucun favori, et les outils de la machine sont dits",
             code == 200 and r.get("favoris") == [] and any(o["id"] == "openai_compat" for o in r.get("outils", [])), f"{code} {r}")
    verifier("la liste des MCP réservés sans shell est donnée à la page (relecture M2, n° 6)",
             r.get("reserves_sans_shell") == ["gmail"], str(r.get("reserves_sans_shell")))
    code, r = appel("POST", "/favoris", {"outil": "openai_compat", "modele": " modele-a "})
    verifier("ajouter un favori le rend, nom nettoyé, outil nommé, disponible",
             code == 200 and r.get("favoris") == [{"outil": "openai_compat", "modele": "modele-a",
                                                   "nom_outil": "API compatible OpenAI", "disponible": True}], f"{code} {r}")
    code, r = appel("POST", "/favoris", {"outil": "openai_compat", "modele": "modele-a"})
    verifier("le même favori ne s'ajoute pas deux fois", code == 200 and len(r.get("favoris", [])) == 1, f"{code} {r}")
    code, r = appel("POST", "/favoris", {"outil": "openai_compat"})
    verifier("un modèle vide vaut « le défaut de l'outil »", code == 200 and len(r.get("favoris", [])) == 2, f"{code} {r}")
    code, r = appel("POST", "/favoris", {"outil": "acp:inexistant", "modele": "x"})
    verifier("un outil inconnu est refusé en le nommant", code == 400 and "acp:inexistant" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", "/favoris", {"outil": "openai_compat", "modele": "a\nb"})
    verifier("un nom de modèle sur deux lignes est refusé", code == 400, f"{code} {r}")
    code, r = appel("POST", "/favoris", {"outil": "openai_compat", "modele": ["x"]})
    verifier("un nom de modèle qui n'est pas du texte est refusé", code == 400, f"{code} {r}")

    # -- retirer -----------------------------------------------------------------------
    code, r = appel("POST", "/favoris/retrait", {"outil": "openai_compat", "modele": ""})
    verifier("retirer un favori le retire seul", code == 200 and [f["modele"] for f in r.get("favoris", [])] == ["modele-a"], f"{code} {r}")
    code, r = appel("POST", "/favoris/retrait", {"outil": "openai_compat", "modele": "absent"})
    verifier("retirer un favori absent ne change rien", code == 200 and len(r.get("favoris", [])) == 1, f"{code} {r}")

    # -- 2. borné ----------------------------------------------------------------------
    for i in range(19):
        appel("POST", "/favoris", {"outil": "openai_compat", "modele": f"m{i}"})
    code, r = appel("POST", "/favoris", {"outil": "openai_compat", "modele": "un-de-trop"})
    verifier("le 21e favori est refusé, en disant la limite", code == 400 and "20" in r.get("erreur", ""), f"{code} {r}")
    for i in range(19):
        appel("POST", "/favoris/retrait", {"outil": "openai_compat", "modele": f"m{i}"})

    # -- 5. que des noms -----------------------------------------------------------------
    with open(FICHIER, encoding="utf-8") as f:
        brut = f.read()
    verifier("le fichier ne porte que des noms : aucune clé ni adresse", "bonne-cle" not in brut and "127.0.0.1" not in brut, brut)

    # -- 3. un outil disparu -----------------------------------------------------------
    donnees_json = json.loads(brut)
    donnees_json["favoris"].append({"outil": "acp:parti", "modele": "m"})
    with open(FICHIER, "w", encoding="utf-8") as f:
        json.dump(donnees_json, f)
    code, r = appel("GET", "/favoris")
    parti = next((f for f in r.get("favoris", []) if f["outil"] == "acp:parti"), {})
    verifier("un favori dont l'outil a disparu reste, dit non disponible", parti.get("disponible") is False, str(r))
    appel("POST", "/favoris/retrait", {"outil": "acp:parti", "modele": "m"})

    # -- 4. illisible ----------------------------------------------------------------------
    with open(FICHIER, encoding="utf-8") as f:
        sain = f.read()
    with open(FICHIER, "w", encoding="utf-8") as f:
        f.write("{pas du json")
    code, r = appel("GET", "/favoris")
    verifier("un fichier illisible se dit (500)", code == 500 and "favoris.json" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", "/favoris", {"outil": "openai_compat", "modele": "z"})
    with open(FICHIER, encoding="utf-8") as f:
        apres = f.read()
    verifier("et n'est pas écrasé par un ajout", code == 500 and apres == "{pas du json", f"{code} {apres[:40]}")
    with open(FICHIER, "w", encoding="utf-8") as f:
        f.write(sain)

    # -- la page ---------------------------------------------------------------------------
    appel("POST", "/favoris/retrait", {"outil": "openai_compat", "modele": "modele-a"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "favoris.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        o, a, rt = m.get("ouvert", {}), m.get("ajoute", {}), m.get("retire", {})
        verifier("les favoris sont en tête du panneau Fournisseurs, vides et le disant",
                 o.get("vu") and o.get("enTete") and o.get("vide"), str(o))
        verifier("le choix d'outil liste les outils de la machine", "openai_compat" in o.get("outils", []), str(o.get("outils")))
        verifier("l'outil choisi suggère ses modèles", a.get("suggestions") == ["modele-a", "modele-b"], str(a.get("suggestions")))
        verifier("ajouter montre le favori, avec un bouton Retirer au nom accessible",
                 a.get("noms") == ["modele-b"] and a.get("boutons") == ["Retirer modele-b · API compatible OpenAI des favoris"],
                 str((a.get("noms"), a.get("boutons"), a.get("refus"))))
        verifier("retirer le fait disparaître", rt.get("noms") == [] and rt.get("vide"), str(rt))
        _, r = appel("GET", "/favoris")
        verifier("et le serveur l'a bien retiré", r.get("favoris") == [], str(r))
finally:
    srv.shutdown()
    srv.server_close()
    service.shutdown()
    shutil.rmtree(racine, ignore_errors=True)

sys.exit(1 if echecs else 0)
