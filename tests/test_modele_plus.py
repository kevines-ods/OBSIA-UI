"""Cadrage des versions d'agent (2026-12-09), tranche M2b : la ligne
« Modèle » du « + » d'une conversation, dans Chromium au téléphone.

  1. repliée sous son titre « Modèle : <courant> » ; dépliée, les favoris,
     cibles de 44 px au doigt ;
  2. sur un fil vide, choisir change le modèle tout de suite ; le titre suit,
     et dit que la version garde ses réglages ;
  3. sur un fil non vide, la question de reprise nomme le modèle ; Continuer
     change, le focus revient au titre « Modèle » ; un modèle choisi puis une
     version : c'est la version annoncée qui part ;
  4. une version qui coche gmail grise le pont (raison dite), et le toucher
     ne change rien ;
  5. cachée pour une équipe ; sans favori, un lien ouvre Fournisseurs.

Usage : python3 tests/test_modele_plus.py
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
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

import secrets_de_test  # noqa: E402

DECOR = secrets_de_test.pose()

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


RECUS = []
PORTE = threading.Event()
PORTE.set()


class Capteur(BaseHTTPRequestHandler):
    """Un faux service compatible OpenAI qui retient le modèle demandé."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "modele-a"}, {"id": "modele-b"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        RECUS.append(corps)
        PORTE.wait(timeout=20)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        morceau = {"choices": [{"delta": {"content": f"réponse de {corps.get('model')}"}}]}
        self.wfile.write(f"data: {json.dumps(morceau)}\n\ndata: [DONE]\n\n".encode())


AGENT = "---\nname: assistant\ndescription: un agent\nread_only: true\nmcp:\n  - gmail\n---\n\nBonjour.\n"
racine = tempfile.mkdtemp(prefix="obsia-modele-plus-")
coffre = os.path.join(racine, "coffre")
donnees = os.path.join(racine, "donnees")
fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
os.makedirs(fiches)
os.makedirs(donnees)
dossier_equipes = os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes")
os.makedirs(dossier_equipes)
with open(os.path.join(dossier_equipes, "equipe-essai.md"), "w", encoding="utf-8") as f:
    f.write("---\nnom: Équipe essai\nagents:\n  - assistant | openai_compat | modele-a | faire\n---\n\nUne équipe.\n")
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write(AGENT)
with open(os.path.join(fiches, "gmail.md"), "w", encoding="utf-8") as f:
    f.write("---\nkind: mcp\nname: gmail\ndescription: gmail.\ntransport: stdio\npermission: elevated\n---\n\n# gmail\n")
with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
    json.dump({"mcpServers": {"gmail": {"type": "stdio", "command": "python3", "args": ["-m", "gmail"]}}}, f)
# Un faux « opencode » sur le PATH : « acp:opencode » devient un outil connu,
# jamais lancé ici (aucun tour ne part vers lui).
binaires = os.path.join(racine, "bin")
os.makedirs(binaires)
with open(os.path.join(binaires, "opencode"), "w") as f:
    f.write("#!/bin/sh\n")
os.chmod(os.path.join(binaires, "opencode"), 0o755)

capteur = ThreadingHTTPServer(("127.0.0.1", 0), Capteur)
threading.Thread(target=capteur.serve_forever, daemon=True).start()
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
                   "PATH": binaires + os.pathsep + os.environ.get("PATH", ""),
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{capteur.server_address[1]}",
                   "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
    # Le serveur relit les outils à chaque appel : le faux opencode reste trouvable.
    os.environ["PATH"] = binaires + os.pathsep + avant.get("PATH", "")
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def tour(id_session, texte):
    appel("POST", f"/sessions/{id_session}/tours", {"instruction": texte})
    for _ in range(200):
        _, etat = appel("GET", f"/sessions/{id_session}")
        if etat.get("tours") and etat["tours"][-1].get("termine"):
            return etat
        time.sleep(0.05)
    return etat


try:
    _, va = appel("POST", "/versions", {"nom": "assistant (a)", "agent": "assistant", "outil": "openai_compat",
                                        "modele": "modele-a", "niveau": "prudent", "catalogue": "agent"})
    _, vg = appel("POST", "/versions", {"nom": "assistant (gmail)", "agent": "assistant", "outil": "openai_compat",
                                        "modele": "modele-a", "niveau": "prudent", "catalogue": "agent"})
    appel("POST", f"/versions/{vg['id']}/mcp", {"mcp": ["gmail"]})
    for outil, modele in (("openai_compat", "modele-a"), ("openai_compat", "modele-b"), ("acp:opencode", "")):
        code, r = appel("POST", "/favoris", {"outil": outil, "modele": modele})
        verifier(f"le décor : favori {outil} {modele or '(défaut)'}", code == 200, f"{code} {r}")
    _, s = appel("POST", "/sessions", {"version": va["id"]})
    tour(s["id"], "premier")
    _, sv = appel("POST", "/sessions", {"version": va["id"]})
    _, sg = appel("POST", "/sessions", {"version": vg["id"]})
    _, se = appel("POST", "/sessions", {"equipe": "Équipe essai"})
    _, sm = appel("POST", "/sessions", {"version": va["id"]})
    tour(sm["id"], "premier")
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "modele_plus.mjs"), f"{base}/?token=j",
                                 s["id"], sg["id"], se["id"], sv["id"], sm["id"], vg["id"]],
                                capture_output=True, text=True, timeout=300)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        g = lambda k: m.get(k, {})
        r_, d = g("replie"), g("deplie")
        verifier("1. la ligne est là, repliée, et dit le modèle courant",
                 r_.get("cache") is False and r_.get("titre") == "Modèle : modele-a ▾" and r_.get("deplie") == "false"
                 and r_.get("listeCachee") is True, str(r_))
        verifier("1. dépliée : les trois favoris, le courant coché",
                 [(i["modele"], i["choisi"]) for i in d.get("items", [])] == [("modele-a", "true"), ("modele-b", "false"), ("", "false")],
                 str(d.get("items")))
        verifier("1. au doigt, chaque favori et le titre font au moins 44 px de haut (relecture M2, n° 9)",
                 bool(d.get("items")) and all(i["haut"] >= 44 for i in d["items"]) and d.get("hautTitre", 0) >= 44,
                 str(([i["haut"] for i in d.get("items", [])], d.get("hautTitre"))))
        vc = g("vide-change")
        _, etat_v = appel("GET", f"/sessions/{sv['id']}")
        verifier("2. fil vide : pas de question, le modèle change tout de suite",
                 vc.get("question") is None and etat_v.get("modele") == "modele-b" and etat_v.get("version_id") == va["id"],
                 str((vc.get("question"), etat_v.get("modele"), vc.get("refus"))))
        verifier("2. le titre suit et dit que la version garde ses réglages",
                 vc.get("titre") == "Modèle : modele-b ▾" and vc.get("libre") is True, str(vc))
        q, c = g("question"), g("continue")
        verifier("3. fil non vide : la question nomme le modèle, focus sur Continuer",
                 "« modele-b »" in (q.get("question") or "") and q.get("focus") == "reprise-continuer", str(q))
        _, etat_s = appel("GET", f"/sessions/{s['id']}")
        # Relecture M2, n° 8 : le focus revient au titre « Modèle » (et non plus
        # au conteneur), d'où les flèches repartent.
        verifier("3. Continuer change le modèle, la version reste, le focus revient au titre « Modèle »",
                 etat_s.get("modele") == "modele-b" and etat_s.get("version_id") == va["id"]
                 and c.get("question") is None and c.get("focus") == "titre-modeles-session", str((etat_s.get("modele"), c)))
        mq, ml = g("melee-question"), g("melee")
        _, etat_m = appel("GET", f"/sessions/{sm['id']}")
        verifier("3 bis. modèle choisi puis version : la question annonce la version (relecture M2, n° 1)",
                 "« assistant (gmail) »" in (mq.get("question") or ""), str(mq.get("question")))
        verifier("3 bis. Continuer change la version annoncée, pas le modèle resté en attente",
                 etat_m.get("version_id") == vg["id"] and etat_m.get("modele") == "modele-a",
                 str((etat_m.get("version_id"), etat_m.get("modele"), ml.get("refus"))))
        gm = g("gmail")
        pont = next((i for i in gm.get("items", []) if i["outil"] == "acp:opencode"), {})
        _, etat_g = appel("GET", f"/sessions/{sg['id']}")
        verifier("4. gmail coché : le pont est grisé, avec la raison",
                 pont.get("grise") is True and "gmail" in (pont.get("raison") or ""), str(pont))
        direct = next((i for i in gm.get("items", []) if i["modele"] == "modele-b"), {})
        verifier("4. un modèle direct, lui, reste choisissable (relecture M2, n° 4)",
                 bool(direct) and direct.get("grise") is False, str(direct))
        verifier("4. le toucher sur le pont grisé ne change rien",
                 etat_g.get("fournisseur") == "openai_compat" and gm.get("question") is None, str((etat_g.get("fournisseur"), gm.get("question"))))
        verifier("5. une équipe n'a pas de ligne « Modèle »", g("equipe").get("cache") is True, str(g("equipe")))
        verifier("5. sans favori, la ligne le dit et propose d'en choisir, lien de 44 px au moins",
                 g("sans-favori").get("sansFavori") is True and g("sans-favori").get("hautLien", 0) >= 44, str(g("sans-favori")))
        verifier("5. le lien ouvre le panneau Fournisseurs", g("vers-fournisseurs").get("fournisseursVu") is True, str(g("vers-fournisseurs")))
finally:
    srv.shutdown()
    srv.server_close()
    capteur.shutdown()
    shutil.rmtree(racine, ignore_errors=True)
    DECOR.retirer()

sys.exit(1 if echecs else 0)
