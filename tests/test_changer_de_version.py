"""Phase 27, US-78 : changer la version d'une conversation ouverte, parmi
celles du même agent (tous outils depuis US-82). Le fil reste ; le tour suivant part
sur le nouveau modèle ; changer d'agent, d'outil, ou une équipe, est refusé
en le disant. La page (Chromium) propose le choix et le suit."""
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

# Depuis la règle §4, une clé de fournisseur s'écrit dans le fichier chiffré du
# service : ce décor pose un faux sops et le témoin dans un dossier temporaire.
DECOR = secrets_de_test.pose()

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


RECUS = []
#: Fermée, le faux service retient sa réponse : un tour reste en vol.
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


AGENT = "---\nname: {nom}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n"
coffre = tempfile.mkdtemp(prefix="obsia-us78-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-us78-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
dossier_equipes = os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes")
os.makedirs(dossier_equipes)
with open(os.path.join(dossier_equipes, "equipe-essai.md"), "w", encoding="utf-8") as f:
    f.write("---\nnom: Équipe essai\nagents:\n  - assistant | openai_compat | modele-a | faire\n---\n\nUne équipe.\n")
for nom in ("assistant", "batisseur"):
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(AGENT.format(nom=nom))

capteur = ThreadingHTTPServer(("127.0.0.1", 0), Capteur)
threading.Thread(target=capteur.serve_forever, daemon=True).start()
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{capteur.server_address[1]}",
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
    _, va = appel("POST", "/versions", {"nom": "assistant (a)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-a"})
    _, vb = appel("POST", "/versions", {"nom": "assistant (b)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-b"})
    # Un autre outil, toujours disponible (pas un pont ACP, absent de la CI) :
    # un fournisseur enregistré au panneau.
    _, enregistre = appel("POST", "/fournisseurs", {"nom": "Relais", "adresse": base, "cle": "une-cle-assez-longue"})
    _, vautre_outil = appel("POST", "/versions", {"nom": "assistant (relais)", "agent": "assistant",
                                                  "outil": "enregistre:" + enregistre["id"], "modele": "modele-a"})
    _, vautre = appel("POST", "/versions", {"nom": "batisseur (a)", "agent": "batisseur", "outil": "openai_compat", "modele": "modele-a"})
    _, s = appel("POST", "/sessions", {"version": va["id"]})
    tour(s["id"], "premier")
    verifier("le premier tour part sur le modèle de la version de départ", RECUS[-1].get("model") == "modele-a", str(RECUS[-1].get("model")))

    code, r = appel("POST", f"/sessions/{s['id']}/version", {"version": vb["id"], "reprise": "continuer"})
    verifier("changer pour une version du même agent et du même outil répond 200",
             code == 200 and r.get("version") == "assistant (b)" and r.get("modele") == "modele-b", f"{code} {r.get('erreur') or r.get('version')}")
    etat = tour(s["id"], "second")
    verifier("le tour suivant part sur le nouveau modèle", RECUS[-1].get("model") == "modele-b", str(RECUS[-1].get("model")))
    verifier("le fil reste : les deux tours sont là", len(etat.get("tours", [])) == 2, str(len(etat.get("tours", []))))
    roles = [m["role"] for m in RECUS[-1].get("messages", [])]
    verifier("le nouveau modèle reçoit l'historique du fil", roles == ["system", "user", "assistant", "user"], str(roles))

    # US-82 : changer d'outil est accepté (la règle « même outil » d'US-78 est levée).
    code, r = appel("POST", f"/sessions/{s['id']}/version", {"version": vautre_outil["id"]})
    verifier("changer d'outil est accepté (US-82)", code == 200 and r.get("fournisseur", "").startswith("enregistre:"), f"{code} {r.get('erreur')}")
    appel("POST", f"/sessions/{s['id']}/version", {"version": vb["id"]})
    code, r = appel("POST", f"/sessions/{s['id']}/version", {"version": vautre["id"]})
    verifier("changer d'agent est refusé, en le nommant", code == 400 and "batisseur" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", f"/sessions/{s['id']}/version", {"version": "inconnue"})
    verifier("une version inconnue est refusée", code == 400, f"{code} {r}")
    code, r = appel("POST", "/sessions/inexistante/version", {"version": va["id"]})
    verifier("une conversation inconnue répond 404", code == 404, f"{code}")

    # Un tour en vol : le changement attend, et le refus le dit (409).
    PORTE.clear()
    appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "lent"})
    time.sleep(0.3)
    code, r = appel("POST", f"/sessions/{s['id']}/version", {"version": va["id"]})
    PORTE.set()
    verifier("pendant un tour, le changement est refusé (409), avec son propre message",
             code == 409 and "la version ne change pas" in r.get("erreur", ""), f"{code} {r}")
    tour(s["id"], "après le tour lent")

    # Une équipe garde sa composition.
    _, se = appel("POST", "/sessions", {"equipe": "Équipe essai"})
    code, r = appel("POST", f"/sessions/{se['id']}/version", {"version": vb["id"]})
    verifier("une conversation d'équipe refuse le changement de version", code == 400 and "équipe" in r.get("erreur", "").lower(), f"{code} {r}")

    # La règle « même outil » tient à ce que vers_session range l'agent d'un
    # pont dans `modele` (relecture PR #99, remarque 1).
    from obsia_ui import versions as module_versions
    verifier("vers_session d'un pont ACP range l'agent dans modele, le modèle dans modele_outil",
             module_versions.vers_session({"outil": "acp:claude", "modele": "opus"}) == ("acp", "claude", "opus"))

    _, relu = appel("GET", f"/sessions/{s['id']}")
    verifier("la version choisie est rangée dans la session", relu.get("version_id") == vb["id"], str(relu.get("version_id")))

    # Une conversation sans version, ouverte sur l'outil : le choix la rattache.
    _, sans = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "modele-a"})
    code, r = appel("POST", f"/sessions/{sans['id']}/version", {"version": vb["id"]})
    verifier("une conversation sans version peut prendre une version du même outil", code == 200 and r.get("modele") == "modele-b", f"{code}")

    # --- la page -------------------------------------------------------------
    _, page_s = appel("POST", "/sessions", {"version": va["id"]})
    _, nue = appel("POST", "/sessions", {"agent": "batisseur", "fournisseur": "openai_compat", "modele": "modele-a"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "phase27_us78.mjs"), f"{base}/?token=j", page_s["id"], vb["id"], se["id"], s["id"], va["id"], nue["id"], vautre["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        av, ap = m.get("avant", {}), m.get("apres", {})
        ids = [o[0] for o in av.get("versions", []) if o[0]]
        verifier("le menu « + » groupe par agent et propose toutes les versions de l'agent, tous outils (US-82)",
                 av.get("vu") and "assistant" in av.get("groupes", []) and "batisseur" in av.get("groupes", [])
                 and ids == [va["id"], vb["id"], vautre_outil["id"], vautre["id"]]
                 and any(o[0] == va["id"] and o[2] for o in av.get("versions", [])), str(av))
        verifier("choisir une version la fait suivre : version cochée, et le nom du modèle n'est plus affiché",
                 ap.get("modeleAffiche") is False and any(o[0] == vb["id"] and o[2] for o in ap.get("versions", [])), str(ap))
        verifier("sur une conversation d'équipe, le choix de version est caché", m.get("equipe", {}).get("vu") is False, str(m.get("equipe")))
        verifier("US-81 : une conversation sans version dit comment en créer une",
                 "créez-en une au panneau Agents" in m.get("sans-version", {}).get("texte", ""), m.get("sans-version", {}).get("texte", "")[:200])
        rd = m.get("reprise-demandee", {}).get("panneau") or {}
        verifier("US-83 : sur un fil non vide, la page demande « continuer ou vierge », focus sur Continuer",
                 rd.get("vu") and "reprend" in rd.get("question", "") and rd.get("focus") == "reprise-continuer", str(rd))
        _, apres = appel("GET", f"/sessions/{s['id']}")
        ra = m.get("reprise-annulee", {})
        verifier("« Annuler » ferme la question et rend le focus au menu des versions",
                 ra.get("panneau") is False and ra.get("focus") == "menu-versions-session", str(ra))
        re_ = m.get("reprise-echap", {})
        verifier("Échap ferme la question, rend le focus, et ne remonte pas (les tiroirs restent)",
                 re_.get("panneau") is False and re_.get("focus") == "menu-versions-session" and re_.get("remonte") == 0, str(re_))
        rq = m.get("reprise-quittee", {})
        verifier("changer de conversation pendant la question la referme",
                 rq.get("ouvert") is True and rq.get("panneau") is False, str(rq))
        verifier("US-83 : « Continuer » change la version et ferme la question",
                 m.get("reprise-continuee", {}).get("panneau") is False and apres.get("version_id") == va["id"], str(m.get("reprise-continuee")))
        geo = m.get("sous-menu-geometrie", {})
        verifier("PR #323 : un agent déplié montre ses versions en dessous, en retrait, sur toute la largeur",
                 geo.get("dessous") is True and geo.get("retrait") is True and geo.get("pleineLargeur") is True, str(geo))
        rg = m.get("rerendu-garde-deplies", {})
        verifier("relecture : un re-rendu ne replie pas le groupe ouvert et garde le focus sur la version",
                 rg.get("deplie") is True and bool(rg.get("focus")), str(rg))
        ec = m.get("echec-changement", {})
        verifier("relecture : un échec pendant le changement affiche l'erreur et remet la demande à zéro",
                 ec.get("vu") is True and ec.get("versionDemandee") is None and ec.get("sessionDemandee") is None, str(ec))
        aa = m.get("autre-agent", {})
        verifier("2026-12-06 : une version d'un autre agent dans le « + » ouvre une session neuve et l'écran bascule",
                 aa.get("bascule") is True and aa.get("agent") == "batisseur" and aa.get("version") == "batisseur (a)", str(aa))
        verifier("la session de l'autre agent existe côté serveur",
                 any(x.get("agent") == "batisseur" and x.get("version") == "batisseur (a)"
                     for x in appel("GET", "/sessions")[1].get("sessions", [])), str(appel("GET", "/sessions")[1]))
finally:
    srv.shutdown()
    srv.server_close()
    capteur.shutdown()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)
    DECOR.retirer()

sys.exit(1 if echecs else 0)
