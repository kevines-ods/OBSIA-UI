"""Étape 1 du plan optimisation : mesurer le contexte en tokens réels.

`contexte.py` comptait des caractères ; cette suite vérifie le compte de tokens
renvoyé par le fournisseur : champ `tokens` par tour, remonté par ACP
(`usage_update`) et par les fournisseurs compatibles OpenAI
(`stream_options.include_usage`), agrégé par `contexte.usage` (par session et
par agent — une session d'équipe porte un tour par agent).

  1. `contexte.usage` : `tokens` = None sans aucun rapport, dernier niveau rapporté sinon,
     `tokens_par_agent` détaillé par agent.
  2. Fournisseur direct (faux serveur) : `stream_options.include_usage` envoyé,
     le `usage` du chunk final alimente `usage_contexte.tokens`.
  3. ACP (faux pont) : un `usage_update` renseigne `tour.tokens`.
  4. Session d'avant le champ `tokens` : `tokens` vaut None, aucune erreur.

Usage : python3 tests/test_usage_tokens.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


AGENT = """---
schema: 1
kind: agent
name: assistant
description: un agent
read_only: false
---

# assistant de test
"""


def verifier_contexte():
    from obsia_ui import contexte
    import types

    t1 = types.SimpleNamespace(instruction="a", reponse="b", agent="assistant", tokens=100)
    t2 = types.SimpleNamespace(instruction="c", reponse="d", agent="visionnaire", tokens=250)
    t3 = types.SimpleNamespace(instruction="e", reponse="f", agent="assistant", tokens=None)
    u = contexte.usage("corps", [t1, t2, t3])
    # Définition retenue (relecture PR #153) : used/prompt_tokens représente le
    # contexte accumulé ENTIER — on garde le dernier rapporté (niveau), on ne
    # somme pas (sommer ferait croire à une consommation cumulée 10x fausse).
    verifier("usage : tokens = dernier niveau rapporté (pas une somme)", u.get("tokens") == 250, f"{u}")
    verifier("usage : tokens_par_agent = dernier niveau par agent",
             u.get("tokens_par_agent") == {"assistant": 100, "visionnaire": 250}, f"{u}")
    verifier("usage : tours_sans_tokens dit combien de tours ne rapportent pas",
             u.get("tours_sans_tokens") == 1, f"{u}")
    verifier("usage : tokens = None quand aucun tour ne rapporte",
             contexte.usage("corps", [t3]).get("tokens") is None)
    # Jauge en tokens (2026-12-04) : la fenêtre est celle que le fournisseur
    # rapporte au dernier tour qui la donne ; aucune, None.
    t4 = types.SimpleNamespace(instruction="g", reponse="h", agent="assistant", tokens=300, fenetre=200000)
    verifier("usage : fenetre = dernière fenêtre rapportée",
             contexte.usage("corps", [t4, t3]).get("fenetre") == 200000, f"{contexte.usage('corps', [t4, t3])}")
    verifier("usage : fenetre = None quand aucun tour ne la rapporte",
             contexte.usage("corps", [t1, t3]).get("fenetre") is None)
    # Indépendante par version (Kev, 2026-12-06) : seuls comptent les tours
    # de la version courante ; une autre version garde ses propres chiffres.
    va = types.SimpleNamespace(instruction="i", reponse="j", agent="assistant", tokens=900, fenetre=200000, version_id="claude")
    vb = types.SimpleNamespace(instruction="k", reponse="l", agent="assistant", tokens=50, fenetre=32768, version_id="qwen")
    u_b = contexte.usage("corps", [va, vb, va], version_id="qwen")
    verifier("usage : tokens et fenêtre de la seule version courante",
             u_b.get("tokens") == 50 and u_b.get("fenetre") == 32768, f"{u_b}")
    u_a = contexte.usage("corps", [va, vb], version_id="claude")
    verifier("usage : l'autre version garde les siens",
             u_a.get("tokens") == 900 and u_a.get("fenetre") == 200000, f"{u_a}")
    verifier("usage : une version sans tour rapporté n'emprunte pas les chiffres d'une autre",
             contexte.usage("corps", [va], version_id="qwen").get("tokens") is None)
    verifier("usage : un tour sans champ tokens ne casse pas (migration)",
             contexte.usage("corps", [types.SimpleNamespace(instruction="x", reponse="y", agent="a")]).get("tokens") is None)


def verifier_direct():
    """Fournisseur direct : include_usage demandé, usage du chunk final compté."""
    import fake_openai
    racine = tempfile.mkdtemp(prefix="obsia-tokens-direct-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w") as f:
        f.write(AGENT)
    serveur_openai, port = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st, s = requete("POST", f"{base}/sessions", "j",
                        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"})
        verifier("session directe créée", st == 201, f"HTTP {st}")
        requete("POST", f"{base}/sessions/{s['id']}/tours", "j", {"instruction": "Bonjour."})
        for _ in range(200):
            _, etat = requete("GET", f"{base}/sessions/{s['id']}", "j")
            tours = etat.get("tours", [])
            if tours and tours[-1].get("termine"):
                break
            time.sleep(0.05)
        usage = etat.get("usage_contexte", {})
        verifier("le client demande stream_options.include_usage",
                 (fake_openai.DERNIER_CORPS.get("stream_options") or {}).get("include_usage") is True,
                 f"{fake_openai.DERNIER_CORPS.get('stream_options')}")
        verifier("l'usage renvoyé par le fournisseur alimente usage_contexte.tokens",
                 isinstance(usage.get("tokens"), int) and usage["tokens"] > 0, f"{usage}")
        verifier("API compatible : la fenêtre vient de /props (n_ctx), pas de total_tokens",
                 usage.get("fenetre") == 32768, f"{usage}")
        verifier("usage_contexte garde le compte de caractères",
                 isinstance(usage.get("caracteres"), int), f"{usage}")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)


def verifier_garde_du_swap():
    """La fenêtre ne se lit pas au prix d'un swap : un modèle que llama-swap
    ne dit pas prêt (`/running`) n'est pas interrogé."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from obsia_ui.providers.openai_compat import OpenAICompatProvider
    vus = []

    class Muet(BaseHTTPRequestHandler):
        def do_GET(self):
            vus.append(self.path)
            corps = json.dumps({"running": [{"model": "autre", "state": "ready"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Muet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        fournisseur = OpenAICompatProvider.__new__(OpenAICompatProvider)
        fournisseur.base_url = f"http://127.0.0.1:{srv.server_address[1]}/v1"
        fournisseur.modele, fournisseur.cle_api = "pas-charge", ""
        verifier("fenêtre : un modèle non prêt n'est pas interrogé (aucun swap)",
                 fournisseur.fenetre() is None and vus == ["/running"], f"{vus}")
    finally:
        srv.shutdown()
        srv.server_close()


def verifier_acp():
    """ACP : un usage_update du pont renseigne tour.tokens."""
    import fake_agent_acp
    racine = tempfile.mkdtemp(prefix="obsia-tokens-acp-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    os.makedirs(binaires)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w") as f:
        f.write(AGENT)
    with open(os.path.join(binaires, "opencode"), "w") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\n"
                f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_USAGE'] = '4321'\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + os.environ.get("PATH", ""),
    })
    from obsia_ui import config, server
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st, v = requete("POST", f"{base}/versions", "j", {
            "nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        st, s = requete("POST", f"{base}/sessions", "j", {"version": v["id"]})
        requete("POST", f"{base}/sessions/{s['id']}/tours", "j", {"instruction": "Bonjour."})
        etat = {}
        for _ in range(200):
            _, etat = requete("GET", f"{base}/sessions/{s['id']}", "j")
            tours = etat.get("tours", [])
            if tours and tours[-1].get("termine"):
                break
            time.sleep(0.05)
        usage = etat.get("usage_contexte", {})
        verifier("ACP : un usage_update renseigne usage_contexte.tokens",
                 usage.get("tokens") == 1200, f"{usage}")
        verifier("ACP : la taille du contexte (size) devient usage_contexte.fenetre",
                 usage.get("fenetre") == 200000, f"{usage}")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        os.environ.clear()
        os.environ.update(avant)


def main():
    blocs = (
        ("contexte.usage", verifier_contexte),
        ("fournisseur direct", verifier_direct),
        ("garde du swap", verifier_garde_du_swap),
        ("ACP", verifier_acp),
    )
    for nom, bloc in blocs:
        try:
            bloc()
        except Exception as erreur:
            verifier(nom, False, f"{type(erreur).__name__}: {erreur}")
    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
