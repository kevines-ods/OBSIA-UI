"""Cadrage des versions d'agent (2026-12-09), tranche M1 : changer le seul
modèle d'une conversation ouverte, en gardant sa version et sa configuration.

`POST /sessions/<id>/modele` `{outil, modele, reprise}` :
  1. le tour suivant part sur le nouveau modèle, la version reste, la
     session se dit `moteur_libre` ; revenir au moteur de la version l'efface ;
  2. « continuer » transmet le fil, « vierge » repart de zéro ;
  3. choisir une version abandonne le modèle choisi à la volée ;
  4. refus dits : outil inconnu, reprise, nom de modèle sur deux lignes,
     conversation inconnue (404), équipe rappelée, tour en vol (409) ;
  5. une version qui coche un MCP réservé sans shell (gmail) refuse un moteur
     qui donnerait un terminal (pont ACP), et accepte un moteur direct ;
  6. au tour, rien de réservé sans shell ne part vers un pont : moteur changé
     à la volée (A) ou version éditée après l'ouverture (B) ; `moteur_libre`
     se calcule contre la version telle qu'elle est.

Usage : python3 tests/test_changer_de_modele.py
"""
import contextlib
import io
import json
import os
import shutil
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
racine = tempfile.mkdtemp(prefix="obsia-modele-")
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
# Un faux pont « opencode » sur le PATH (tests/fake_agent_acp.py) : il consigne
# ce qu'il reçoit, dont les serveurs MCP de `session/new` (relecture M1, n° 2).
binaires = os.path.join(racine, "bin")
os.makedirs(binaires)
JOURNAL_PONT = os.path.join(racine, "journal-pont")
with open(os.path.join(binaires, "opencode"), "w") as f:
    f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_JOURNAL'] = {JOURNAL_PONT!r}\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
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


def tour_au_pont(id_session):
    """Un tour sur le faux pont : les MCP qu'il a reçus, et les avis du tour."""
    with contextlib.suppress(FileNotFoundError):
        os.unlink(JOURNAL_PONT)
    etat = tour(id_session, "salut")
    recus = set()
    with contextlib.suppress(FileNotFoundError), open(JOURNAL_PONT, encoding="utf-8") as f:
        for ligne in f:
            if ligne.strip():
                message = json.loads(ligne)
                for serveur in message.get("mcpServers") or (message.get("params") or {}).get("mcpServers") or []:
                    recus.add(serveur.get("name"))
    dernier = (etat.get("tours") or [{}])[-1]
    return sorted(recus), dernier.get("avis") or [], dernier.get("erreur")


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
    _, vb = appel("POST", "/versions", {"nom": "assistant (b)", "agent": "assistant", "outil": "openai_compat",
                                        "modele": "modele-b", "niveau": "prudent", "catalogue": "agent"})
    _, s = appel("POST", "/sessions", {"version": va["id"]})
    tour(s["id"], "premier")
    verifier("le premier tour part sur le modèle de la version", RECUS[-1].get("model") == "modele-a",
             str(RECUS[-1].get("model")))

    # -- 1. et 2. continuer : nouveau modèle, même version, fil transmis -------
    code, r = appel("POST", f"/sessions/{s['id']}/modele",
                    {"outil": "openai_compat", "modele": "modele-b", "reprise": "continuer"})
    verifier("changer de modèle répond 200, la version reste, le moteur est libre",
             code == 200 and r.get("modele") == "modele-b" and r.get("version_id") == va["id"]
             and r.get("moteur_libre") is True, f"{code} {r.get('erreur') or (r.get('modele'), r.get('version_id'), r.get('moteur_libre'))}")
    etat = tour(s["id"], "second")
    verifier("le tour suivant part sur le nouveau modèle", RECUS[-1].get("model") == "modele-b",
             str(RECUS[-1].get("model")))
    roles = [m["role"] for m in RECUS[-1].get("messages", [])]
    verifier("« continuer » transmet le fil au nouveau modèle", roles == ["system", "user", "assistant", "user"], str(roles))
    verifier("le fil reste : deux tours", len(etat.get("tours", [])) == 2, str(len(etat.get("tours", []))))

    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": "modele-a"})
    verifier("revenir au moteur de la version efface « moteur libre »",
             code == 200 and r.get("moteur_libre") is False and r.get("modele") == "modele-a", f"{code} {r.get('moteur_libre')}")

    # -- 2. vierge : rien ne part du fil ---------------------------------------
    code, r = appel("POST", f"/sessions/{s['id']}/modele",
                    {"outil": "openai_compat", "modele": "modele-b", "reprise": "vierge"})
    verifier("« vierge » est accepté et commence le contexte au changement",
             code == 200 and r.get("debut_contexte") == 2, f"{code} {r.get('debut_contexte')}")
    tour(s["id"], "troisième")
    roles = [m["role"] for m in RECUS[-1].get("messages", [])]
    verifier("après « vierge », le modèle ne reçoit que la consigne et la demande", roles == ["system", "user"], str(roles))

    # -- 3. une version reprend tout -------------------------------------------
    code, r = appel("POST", f"/sessions/{s['id']}/version", {"version": vb["id"], "reprise": "continuer"})
    verifier("choisir une version abandonne le modèle choisi à la volée",
             code == 200 and r.get("moteur_libre") is False and r.get("version_id") == vb["id"], f"{code} {r.get('moteur_libre')}")
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": "modele-a"})
    verifier("le même modèle que la version d'origine devient libre sur une autre version",
             code == 200 and r.get("moteur_libre") is True, f"{code} {r.get('moteur_libre')}")

    # -- 4. les refus -----------------------------------------------------------
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "inconnu", "modele": "x"})
    verifier("un outil inconnu est refusé en le nommant", code == 400 and "inconnu" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": "x", "reprise": "peut-être"})
    verifier("une reprise inconnue est refusée", code == 400 and "reprise" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": "a\nb"})
    verifier("un nom de modèle sur deux lignes est refusé", code == 400, f"{code} {r}")
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": 3})
    verifier("un nom de modèle qui n'est pas du texte est refusé", code == 400, f"{code} {r}")
    code, r = appel("POST", "/sessions/inexistante/modele", {"outil": "openai_compat", "modele": "x"})
    verifier("une conversation inconnue répond 404", code == 404, f"{code}")
    _, se = appel("POST", "/sessions", {"equipe": "Équipe essai"})
    code, r = appel("POST", f"/sessions/{se['id']}/modele", {"outil": "openai_compat", "modele": "modele-b"})
    verifier("une équipe rappelée refuse le changement de modèle",
             code == 400 and "équipe" in r.get("erreur", "").lower(), f"{code} {r}")
    PORTE.clear()
    deja = len(RECUS)
    appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "lent"})
    # Le tour est en vol dès que le faux service a reçu sa requête (relecture M1, n° 9).
    for _ in range(200):
        if len(RECUS) > deja:
            break
        time.sleep(0.05)
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": "modele-b"})
    PORTE.set()
    verifier("pendant un tour, le changement est refusé (409), avec son propre message",
             code == 409 and "le modèle ne change pas" in r.get("erreur", ""), f"{code} {r}")
    tour(s["id"], "après le tour lent")

    # -- 5. gmail, réservé sans shell -------------------------------------------
    _, vg = appel("POST", "/versions", {"nom": "assistant (gmail)", "agent": "assistant", "outil": "openai_compat",
                                        "modele": "modele-a", "niveau": "prudent", "catalogue": "agent",
                                        "outils_harnais": False})
    code, r = appel("POST", f"/versions/{vg['id']}/mcp", {"mcp": ["gmail"]})
    verifier("le décor : gmail coché sur une version directe sans shell", code == 200, f"{code} {r}")
    _, sg = appel("POST", "/sessions", {"version": vg["id"]})
    code, r = appel("POST", f"/sessions/{sg['id']}/modele", {"outil": "acp:opencode", "modele": "m"})
    verifier("un moteur qui ouvrirait un terminal est refusé, en nommant gmail et la version",
             code == 400 and "gmail" in r.get("erreur", "") and "assistant (gmail)" in r.get("erreur", ""),
             f"{code} {r}")
    _, relu = appel("GET", f"/sessions/{sg['id']}")
    verifier("après le refus, rien n'a changé", relu.get("fournisseur") == "openai_compat"
             and relu.get("moteur_libre") is False, str((relu.get("fournisseur"), relu.get("moteur_libre"))))
    code, r = appel("POST", f"/sessions/{sg['id']}/modele", {"outil": "openai_compat", "modele": "modele-b"})
    verifier("un moteur direct reste accepté sur cette version", code == 200 and r.get("modele") == "modele-b", f"{code} {r}")
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "acp:opencode", "modele": "m"})
    verifier("sans MCP réservé, un pont ACP est accepté (agent du pont et modèle rangés à part)",
             code == 200 and r.get("fournisseur") == "acp" and r.get("modele") == "opencode"
             and r.get("modele_outil") == "m", f"{code} {r.get('erreur') or (r.get('fournisseur'), r.get('modele'), r.get('modele_outil'))}")

    # -- conversation sans version ------------------------------------------------
    _, sans = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "modele-a"})
    code, r = appel("POST", f"/sessions/{sans['id']}/modele", {"outil": "openai_compat", "modele": "modele-b"})
    verifier("une conversation sans version change de modèle, sans se dire libre",
             code == 200 and r.get("modele") == "modele-b" and r.get("moteur_libre") is False, f"{code} {r}")

    # -- 6. au tour, vers un pont : jamais gmail (relecture M1, n° 1 et 2) -----------
    # A : moteur passé sur le pont, gmail coché sur la version après coup.
    _, vd = appel("POST", "/versions", {"nom": "assistant (directe)", "agent": "assistant", "outil": "openai_compat",
                                        "modele": "modele-a", "niveau": "prudent", "catalogue": "agent"})
    _, sa = appel("POST", "/sessions", {"version": vd["id"]})
    code, _ = appel("POST", f"/sessions/{sa['id']}/modele", {"outil": "acp:opencode", "modele": ""})
    code_coche, _ = appel("POST", f"/versions/{vd['id']}/mcp", {"mcp": ["gmail"]})
    recus, avis, erreur = tour_au_pont(sa["id"])
    verifier("A : moteur sur le pont puis gmail coché — gmail ne part pas, et le tour le dit",
             code == 200 and code_coche == 200 and erreur is None and "gmail" not in recus
             and any("gmail" in a and "pont ACP" in a for a in avis), f"{code} {code_coche} {recus} {avis} {erreur}")
    _, vrelue = appel("GET", "/versions")
    verifier("A : la coche de la version reste",
             next(v for v in vrelue["versions"] if v["id"] == vd["id"]).get("mcp") == ["gmail"], str(vrelue)[:200])
    # B : session ouverte sur une version de pont, version éditée en directe,
    # puis gmail coché — la session, elle, est restée sur le pont.
    _, vp = appel("POST", "/versions", {"nom": "assistant (pont)", "agent": "assistant", "outil": "acp:opencode",
                                        "modele": "", "niveau": "prudent", "catalogue": "agent"})
    _, sb = appel("POST", "/sessions", {"version": vp["id"]})
    tour_au_pont(sb["id"])
    code_ed, r_ed = appel("POST", f"/versions/{vp['id']}/edition", {"nom": "assistant (pont)", "agent": "assistant",
                                                                    "outil": "openai_compat", "modele": "modele-a"})
    code_coche, _ = appel("POST", f"/versions/{vp['id']}/mcp", {"mcp": ["gmail"]})
    _, etat_b = appel("GET", f"/sessions/{sb['id']}")
    verifier("B : la version éditée, la session se dit sur un autre moteur que sa version (calculé, pas rangé)",
             code_ed == 200 and etat_b.get("fournisseur") == "acp" and etat_b.get("moteur_libre") is True,
             f"{code_ed} {r_ed if code_ed != 200 else ''} {etat_b.get('fournisseur')} {etat_b.get('moteur_libre')}")
    recus, avis, erreur = tour_au_pont(sb["id"])
    verifier("B : version éditée en directe puis gmail coché — gmail ne part toujours pas au pont",
             code_coche == 200 and erreur is None and "gmail" not in recus and any("gmail" in a for a in avis),
             f"{code_coche} {recus} {avis} {erreur}")
    code, r = appel("POST", f"/sessions/{s['id']}/modele", {"outil": "openai_compat", "modele": "a\tb"})
    verifier("un nom de modèle avec un caractère de contrôle est refusé (relecture M1, n° 8)", code == 400, f"{code} {r}")
finally:
    srv.shutdown()
    srv.server_close()
    capteur.shutdown()
    shutil.rmtree(racine, ignore_errors=True)
    DECOR.retirer()

sys.exit(1 if echecs else 0)
