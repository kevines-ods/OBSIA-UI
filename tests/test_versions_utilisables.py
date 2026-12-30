"""Phase 27, US-81 à US-83 : des versions d'agent utilisables.

  US-81 : une conversation ouverte depuis un chantier part sur une version de
          l'agent du carnet (la version par défaut si elle est de cet agent,
          sinon la première de cet agent) ; sans version, comme avant.
  US-82 : le changement de version accepte toutes les versions de l'agent,
          tous outils (direct ↔ ACP) ; jamais celle d'un autre agent.
  US-83 : « vierge » — le direct ne reçoit plus le fil d'avant, le pont repart
          à neuf ; « continuer » — le direct garde l'historique, le pont qui
          repart reçoit la transcription du fil (sans le raisonnement), et le
          fil le dit.

Un faux service compatible OpenAI retient le modèle et les messages reçus ; un
faux opencode (tests/fake_agent_acp.py) écrit chaque texte de prompt reçu.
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

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


RECUS = []


class Capteur(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "modele-a"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        RECUS.append(corps)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        morceau = {"choices": [{"delta": {"reasoning_content": "RAISONNEMENT-SECRET ", "content": f"réponse {len(RECUS)}"}}]}
        self.wfile.write(f"data: {json.dumps(morceau)}\n\ndata: [DONE]\n\n".encode())


racine = tempfile.mkdtemp(prefix="obsia-versions-")
coffre = os.path.join(racine, "coffre")
donnees = os.path.join(racine, "donnees")
binaires = os.path.join(racine, "bin")
evenements = os.path.join(racine, "evenements.jsonl")
#: Présent, le faux opencode meurt à son lancement (FAKE_ACP_PANNE=crash).
panne = os.path.join(racine, "panne")
for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), donnees, binaires):
    os.makedirs(d, exist_ok=True)
for nom in ("batisseur", "assistant", "administrateur"):
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: un agent\nread_only: true\nmcp: []\n---\n\nBonjour.\n")
for projet, agent in (("alpha", "batisseur"), ("beta", "assistant"), ("gamma", "administrateur")):
    chemin = os.path.join(coffre, "PROJETS", projet, "carnets")
    os.makedirs(chemin)
    with open(os.path.join(chemin, f"2026-10-28-{projet}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nprojet: {projet}\nagent: {agent}\nstatut: en cours\n---\n\n# Carnet\n")
with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_MODELES'] = 'oc/a'\n"
            f"if os.path.exists({panne!r}): os.environ['FAKE_ACP_PANNE'] = 'crash'\n"
            f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(os.path.join(binaires, "opencode"), 0o755)

capteur = ThreadingHTTPServer(("127.0.0.1", 0), Capteur)
threading.Thread(target=capteur.serve_forever, daemon=True).start()
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
                   "PATH": binaires + os.pathsep + "/usr/bin:/bin",
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{capteur.server_address[1]}",
                   "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def tour(id_session, texte):
    avant = len(appel("GET", f"/sessions/{id_session}")[1].get("tours", []))
    appel("POST", f"/sessions/{id_session}/tours", {"instruction": texte})
    for _ in range(400):
        tours = appel("GET", f"/sessions/{id_session}")[1].get("tours", [])
        if len(tours) > avant and tours[-1].get("termine"):
            return tours[-1]
        time.sleep(0.05)
    return {}


def prompts_acp():
    try:
        with open(evenements, encoding="utf-8") as f:
            return [json.loads(l)["texte"] for l in f if '"session/prompt"' in l]
    except FileNotFoundError:
        return []


def carnet(projet):
    return f"PROJETS/{projet}/carnets/2026-10-28-{projet}.md"


try:
    _, b_direct = appel("POST", "/versions", {"nom": "bâtisseur (local)", "agent": "batisseur", "outil": "openai_compat", "modele": "modele-a"})
    _, b_acp = appel("POST", "/versions", {"nom": "bâtisseur (opencode)", "agent": "batisseur", "outil": "acp:opencode", "modele": "oc/a"})
    _, a_acp = appel("POST", "/versions", {"nom": "assistant (opencode)", "agent": "assistant", "outil": "acp:opencode", "modele": "oc/a"})
    _, a_direct = appel("POST", "/versions", {"nom": "assistant (local)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-a"})
    verifier("les quatre versions se créent", all(v.get("id") for v in (b_direct, b_acp, a_acp, a_direct)))
    appel("POST", "/versions/defaut", {"version": a_direct["id"]})

    # --- US-81 ---------------------------------------------------------------
    _, s1 = appel("POST", "/sessions", {"chantier": carnet("alpha")})
    verifier("US-81 : un chantier de batisseur part sur la première version de batisseur",
             s1.get("version_id") == b_direct["id"] and s1.get("modele") == "modele-a", str({k: s1.get(k) for k in ("version", "modele")}))
    _, s2 = appel("POST", "/sessions", {"chantier": carnet("beta")})
    verifier("US-81 : un chantier d'assistant part sur la version par défaut, qui est d'assistant",
             s2.get("version_id") == a_direct["id"], str(s2.get("version")))
    _, s3 = appel("POST", "/sessions", {"chantier": carnet("gamma")})
    verifier("US-81 : un agent sans version part comme avant, sans version", not s3.get("version_id") and s3.get("agent") == "administrateur", str(s3))

    # --- US-82 ---------------------------------------------------------------
    sid = s1["id"]
    tour(sid, "Q1 direct")
    tour(sid, "Q2 direct")
    code, r = appel("POST", f"/sessions/{sid}/version", {"version": a_acp["id"]})
    verifier("US-82 : la version d'un autre agent reste refusée", code == 400, f"{code}")

    # --- US-83 « continuer » : direct → ACP ---------------------------------
    code, r = appel("POST", f"/sessions/{sid}/version", {"version": b_acp["id"], "reprise": "continuer"})
    verifier("US-82 : changer d'outil (direct → ACP) est accepté", code == 200 and r.get("fournisseur") == "acp", f"{code} {r.get('erreur')}")
    t = tour(sid, "Q3 acp")
    texte = (prompts_acp() or [""])[-1]
    verifier("US-83 continuer : le pont reçoit la transcription des échanges précédents, puis le message",
             "Q1 direct" in texte and "réponse 1" in texte and "Q2 direct" in texte and texte.rstrip().endswith("Q3 acp") and "Q4" not in texte, texte[:300])
    verifier("US-83 : la transcription ne porte pas le raisonnement", "RAISONNEMENT-SECRET" not in texte)
    verifier("US-83 : le fil dit la reprise", any("Reprise : 2 échanges sur 2" in a for a in t.get("avis", [])), str(t.get("avis")))
    tour(sid, "Q4 acp")
    verifier("US-83 : la transcription ne part qu'une fois", (prompts_acp() or [""])[-1].strip() == "Q4 acp", (prompts_acp() or [""])[-1][:200])

    # --- US-83 « continuer » : ACP → direct ---------------------------------
    code, _ = appel("POST", f"/sessions/{sid}/version", {"version": b_direct["id"], "reprise": "continuer"})
    tour(sid, "Q5 direct")
    contenus = [m["content"] for m in RECUS[-1].get("messages", []) if m["role"] == "user"]
    verifier("US-83 continuer vers le direct : tout le fil repart en historique", contenus[:1] == ["Q1 direct"] and contenus[-1] == "Q5 direct" and "Q3 acp" in contenus, str(contenus))

    # --- US-83 « vierge » ----------------------------------------------------
    code, _ = appel("POST", f"/sessions/{sid}/version", {"version": b_direct["id"], "reprise": "vierge"})
    tour(sid, "Q6 direct")
    contenus = [m["content"] for m in RECUS[-1].get("messages", []) if m["role"] == "user"]
    verifier("US-83 vierge vers le direct : plus rien du fil d'avant", contenus == ["Q6 direct"], str(contenus))
    code, _ = appel("POST", f"/sessions/{sid}/version", {"version": b_acp["id"], "reprise": "vierge"})
    t = tour(sid, "Q7 acp")
    verifier("US-83 vierge vers le pont : le message part seul, et le fil dit la session neuve",
             # (une session neuve reçoit d'abord la fiche de l'agent, ici « Bonjour. »)
             (prompts_acp() or [""])[-1].endswith("Q7 acp") and "Reprise" not in (prompts_acp() or [""])[-1]
             and "Q6" not in (prompts_acp() or [""])[-1]
             and any("Session neuve" in a for a in t.get("avis", [])), str(t.get("avis")))
    _, etat = appel("GET", f"/sessions/{sid}")
    verifier("le fil, lui, garde tous ses tours", len(etat.get("tours", [])) == 7, str(len(etat.get("tours", []))))
    code, r = appel("POST", f"/sessions/{sid}/version", {"version": b_direct["id"], "reprise": "peut-être"})
    verifier("une reprise inconnue est refusée", code == 400, f"{code}")

    # --- relecture PR #101 ---------------------------------------------------
    # BLOQUANT : vierge, puis « vider le fil » → l'historique repart du début.
    appel("POST", f"/sessions/{sid}/version", {"version": b_direct["id"], "reprise": "vierge"})
    appel("POST", f"/sessions/{sid}/reinitialisation", {})
    tour(sid, "R1")
    tour(sid, "R2")
    contenus = [m["content"] for m in RECUS[-1].get("messages", []) if m["role"] == "user"]
    verifier("après un contexte vierge puis un fil vidé, l'historique repart du début", contenus == ["R1", "R2"], str(contenus))

    # FAIBLE 5 : la jauge compte depuis le contexte vierge.
    tour(sid, "R3")
    _, etat = appel("GET", f"/sessions/{sid}")
    plein = (etat.get("usage_contexte") or {})
    appel("POST", f"/sessions/{sid}/version", {"version": b_direct["id"], "reprise": "vierge"})
    _, etat = appel("GET", f"/sessions/{sid}")
    vide = (etat.get("usage_contexte") or {})
    cle = next((k for k, v in plein.items() if isinstance(v, (int, float)) and v), None)
    verifier("après un contexte vierge, la jauge ne compte plus le fil d'avant",
             cle is not None and vide.get(cle, 0) < plein[cle], f"{plein} → {vide}")

    # FAIBLE 1 : retour sur la même version ACP, « continuer » → le pont repart
    # et voit les tours faits ailleurs.
    _, s5 = appel("POST", "/sessions", {"version": b_acp["id"]})
    tour(s5["id"], "A1 acp")
    appel("POST", f"/sessions/{s5['id']}/version", {"version": b_direct["id"], "reprise": "continuer"})
    tour(s5["id"], "D1 direct")
    appel("POST", f"/sessions/{s5['id']}/version", {"version": b_acp["id"], "reprise": "continuer"})
    t = tour(s5["id"], "A2 acp")
    texte = (prompts_acp() or [""])[-1]
    verifier("retour sur la même version ACP en continuant : le pont reçoit les tours faits ailleurs",
             "D1 direct" in texte and texte.rstrip().endswith("A2 acp")
             and any(a.startswith("Reprise") for a in t.get("avis", [])), texte[:200])

    # Vérification PR #101 : un pont qui meurt pendant la reprise ne la perd pas.
    _, s7 = appel("POST", "/sessions", {"version": b_direct["id"]})
    tour(s7["id"], "P1 direct")
    appel("POST", f"/sessions/{s7['id']}/version", {"version": b_acp["id"], "reprise": "continuer"})
    open(panne, "w").close()
    t = tour(s7["id"], "P2 acp")
    os.unlink(panne)
    _, etat7 = appel("GET", f"/sessions/{s7['id']}")
    verifier("un pont qui meurt au tour de reprise : tour en erreur, aucun avis « Reprise », reprise gardée",
             t.get("erreur") and not any(a.startswith("Reprise") for a in t.get("avis", [])) and etat7.get("reprise_en_attente") is True,
             f"{t.get('erreur')} {t.get('avis')} {etat7.get('reprise_en_attente')}")
    t = tour(s7["id"], "P3 acp")
    texte = (prompts_acp() or [""])[-1]
    verifier("le renvoi transmet la transcription, et le fil le dit alors",
             "P1 direct" in texte and texte.rstrip().endswith("P3 acp") and any(a.startswith("Reprise") for a in t.get("avis", [])),
             texte[:200])

    # Vérification PR #101 : vider le fil solde aussi une reprise en attente.
    appel("POST", f"/sessions/{s7['id']}/version", {"version": b_direct["id"], "reprise": "continuer"})
    appel("POST", f"/sessions/{s7['id']}/version", {"version": b_acp["id"], "reprise": "continuer"})
    appel("POST", f"/sessions/{s7['id']}/reinitialisation", {})
    _, etat7 = appel("GET", f"/sessions/{s7['id']}")
    t = tour(s7["id"], "Neuf")
    verifier("vider le fil solde une reprise en attente : rien n'est annoncé au premier tour",
             etat7.get("reprise_en_attente") is False and not any(a.startswith("Reprise") for a in t.get("avis", [])), f"{etat7.get('reprise_en_attente')} {t.get('avis')}")

    # FAIBLE 6 : une conversation qui n'a jamais parlé n'annonce pas de session neuve.
    _, s6 = appel("POST", "/sessions", {"version": b_direct["id"]})
    appel("POST", f"/sessions/{s6['id']}/version", {"version": b_acp["id"], "reprise": "vierge"})
    t = tour(s6["id"], "Premier")
    verifier("sans fil, un contexte vierge n'ajoute pas d'avis « session neuve »",
             not any("contexte vierge" in a for a in t.get("avis", [])), str(t.get("avis")))

    # FAIBLE 4 : la coupe garde la question, le début de la réponse, et le dit.
    from obsia_ui import memoire

    class T:
        def __init__(self, i, r):
            self.instruction, self.reponse, self.termine, self.erreur, self.agent = i, r, True, None, ""
    courant = T("maintenant", "")
    texte, transmis, total = memoire.transcription([T("QUESTION-LONGUE", "D" + "x" * 20000 + "F"), courant], courant, "batisseur", budget=1000)
    verifier("un échange trop long garde sa question et le début de sa réponse, coupe dite",
             "QUESTION-LONGUE" in texte and "Dx" in texte and "xF" not in texte and "tronquée" in texte and "partielle" in texte
             and len(texte) < 1600, f"{len(texte)} {texte[:120]!r}")
    texte, transmis, total = memoire.transcription([T("vieux", "a" * 900), T("récent", "b" * 300), courant], courant, "batisseur", budget=1000)
    borne, _, _ = memoire.transcription([T("Q" * 5000, "R" * 5000), courant], courant, "batisseur", budget=1000)
    verifier("une question plus longue que le budget est coupée aussi : la transcription reste bornée",
             len(borne) < 1800 and "question tronquée" in borne, str(len(borne)))
    verifier("au-delà du budget, les échanges les plus anciens tombent, et c'est dit",
             transmis == 1 and total == 2 and "récent" in texte and "vieux" not in texte and "dernier échange sur 2" in texte, texte[:160])
finally:
    srv.shutdown()
    srv.server_close()
    capteur.shutdown()
    shutil.rmtree(racine, ignore_errors=True)

sys.exit(1 if echecs else 0)
