"""Phase 27, US-84 : le fil est un dialogue en bulles — le message envoyé
s'affiche à gauche, au bord du fil, et la réponse de l'agent à droite,
décalée — au bureau ; au téléphone (moins de 900 px, DESIGN §1 bis), le fil
s'inverse : vos messages à droite, l'agent en pleine largeur ; et la consigne de langue du raisonnement part aux modèles (dans le
message système d'un fournisseur direct, en tête du premier message d'une
session de pont ACP, une seule fois)."""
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
import urllib.request

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

import fake_openai  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


racine = tempfile.mkdtemp(prefix="obsia-us84-")
coffre, donnees, binaires = (os.path.join(racine, d) for d in ("coffre", "donnees", "bin"))
evenements = os.path.join(racine, "evenements.jsonl")
for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), donnees, binaires):
    os.makedirs(d, exist_ok=True)
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\nmcp: []\n---\n\nBonjour.\n")
with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_MODELES'] = 'oc/a'\n"
            f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(os.path.join(binaires, "opencode"), 0o755)

serveur_modeles, port_modeles = fake_openai.demarrer()
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
                   # Le reste du PATH est gardé : `node` vit sous
                   # /opt/hostedtoolcache en CI, et le réduire à /usr/bin:/bin le
                   # rendait introuvable (relecture #132, point 2).
                   "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_modeles}",
                   "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, memoire, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=30) as r:
        return json.load(r)


def tour(sid, texte):
    avant = len(appel("GET", f"/sessions/{sid}").get("tours", []))
    appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
    for _ in range(400):
        tours = appel("GET", f"/sessions/{sid}").get("tours", [])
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


try:
    # --- la consigne de langue ------------------------------------------------
    s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"})
    tour(s["id"], "Bonjour, où en est le relais ?")
    systeme = next((m["content"] for m in fake_openai.DERNIER_CORPS.get("messages", []) if m["role"] == "system"), "")
    verifier("direct : le message système porte la consigne de langue du raisonnement", memoire.CONSIGNE_LANGUE in systeme)
    # Diagnostic reasoning_extraction (carnet 2026-11-06) : la consigne ne doit
    # plus nommer la « réflexion interne » du modèle — formulation qui déclenche
    # probablement le filtre d'Anthropic — tout en gardant l'intention (français).
    verifier("la consigne ne nomme plus la « réflexion interne » du modèle (filtre reasoning_extraction)",
             "réflexion interne" not in memoire.CONSIGNE_LANGUE.lower(),
             memoire.CONSIGNE_LANGUE)
    verifier("le mot « interne » seul est aussi absent de la consigne",
             "interne" not in memoire.CONSIGNE_LANGUE.lower(),
             memoire.CONSIGNE_LANGUE)
    verifier("la consigne garde l'intention : tout en français, raisonnement compris",
             "français" in memoire.CONSIGNE_LANGUE.lower()
             and "raisonnement" in memoire.CONSIGNE_LANGUE.lower(),
             memoire.CONSIGNE_LANGUE)

    v = appel("POST", "/versions", {"nom": "assistant (opencode)", "agent": "assistant", "outil": "acp:opencode", "modele": "oc/a"})
    sa = appel("POST", "/sessions", {"version": v["id"]})
    tour(sa["id"], "Premier message")
    tour(sa["id"], "Second message")
    p = prompts_acp()
    verifier("ACP : la consigne part en tête du premier message de la session, une seule fois",
             len(p) >= 2 and memoire.CONSIGNE_LANGUE in p[-2] and memoire.CONSIGNE_LANGUE not in p[-1], str([x[:60] for x in p[-2:]]))

    # --- les bulles, dans Chromium ---------------------------------------------
    tour(s["id"], "Et le journal ?")
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    for largeur in (1280, 390):
        if not node:
            break
        sortie = subprocess.run([node, os.path.join(ICI, "phase27_us84.mjs"), f"{base}/?token=j", s["id"], str(largeur)],
                                capture_output=True, text=True, timeout=240)
        o = next((json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{")), {})
        vous, agent, fil = o.get("vous", []), o.get("agent", []), o.get("fil", {})
        verifier(f"{largeur} : chaque message envoyé a sa bulle, avec son texte et « Vous · heure »",
                 [b["texte"] for b in vous] == ["Bonjour, où en est le relais ?", "Et le journal ?"]
                 and all(b["qui"].startswith("Vous · ") for b in vous), str(vous)[:300])
        if largeur >= 900:
            verifier(f"{largeur} : vos bulles sont au bord gauche du fil",
                     vous and all(abs(b["g"] - fil.get("g", -99)) <= 2 for b in vous), f"{fil} {vous[:1]}")
            verifier(f"{largeur} : les bulles de l'agent sont à droite, décalées du bord, et nommées",
                     agent and all(b["d"] < fil.get("d", 0) - 4 and b["g"] > fil.get("g", 0) + 20 for b in agent)
                     and all("assistant" in b["qui"].lower() for b in agent), f"{fil} {agent[:1]}")
        else:
            # DESIGN §1 bis (tranché le 2026-12-08) : au téléphone, le fil
            # s'inverse — vos bulles au bord droit, l'agent en pleine largeur.
            verifier(f"{largeur} : vos bulles sont au bord droit du fil, décalées du bord gauche",
                     vous and all(abs(b["d"] - fil.get("d", -99)) <= 2 and b["g"] > fil.get("g", 0) + 20 for b in vous), f"{fil} {vous[:1]}")
            verifier(f"{largeur} : les bulles de l'agent prennent toute la largeur du fil, et sont nommées",
                     agent and all(abs(b["g"] - fil.get("g", -99)) <= 2 and abs(b["d"] - fil.get("d", -99)) <= 2 for b in agent)
                     and all("assistant" in b["qui"].lower() for b in agent), f"{fil} {agent[:1]}")
            hv = o.get("horsVous") or {}
            verifier(f"{largeur} : la consigne d'un tour délégué et un compte rendu suivent l'agent, pas vous (calés à gauche)",
                     all(hv.get(k) and abs(hv[k]["g"] - fil.get("g", -99)) <= 2 for k in ("delegue", "reveil")), f"{fil} {hv}")
        verifier(f"{largeur} : la bulle de l'agent suit votre message",
                 len(agent) == 2 and agent[0]["h"] > vous[0]["h"] and vous[1]["h"] > agent[0]["h"], "")
        verifier(f"{largeur} : aucun défilement horizontal", o.get("largeurPage", 9999) <= largeur, str(o.get("largeurPage")))
        e = o.get("echappe", {})
        verifier(f"{largeur} : un message envoyé s'affiche tel quel, sans être interprété",
                 e.get("texte") == "a < b & c <b>gras</b>" and e.get("balise") is False, str(e))
        d = o.get("delegue", {})
        verifier(f"{largeur} : un tour délégué n'a pas de bulle « Vous » ; sa consigne est dite de l'agent délégant",
                 d.get("vous") is False and d.get("demande", "").startswith("assistant a demandé à aide") and d.get("texte") == "compte les fichiers", str(d))
        verifier(f"{largeur} : chaque bulle est un groupe nommé (qui parle)",
                 o.get("groupes", [])[:2] == ["Vous", "assistant"], str(o.get("groupes", [])[:4]))
finally:
    srv.shutdown()
    srv.server_close()
    serveur_modeles.shutdown()
    shutil.rmtree(racine, ignore_errors=True)

sys.exit(1 if echecs else 0)
