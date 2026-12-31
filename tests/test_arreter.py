"""Phase 29, US-86 — arrêter le tour en cours.

Un agent qui réfléchit sans fin ne s'arrêtait qu'au délai. Ce que cette suite
prouve, sur des faux agents qui bouclent jusqu'à ce qu'on les arrête :

  1. ACP : « arrêter » envoie `session/cancel` ; le tour revient aussitôt, clos,
     **arrêté** (pas en erreur), son raisonnement gardé ; le pont reste vivant et
     la conversation reprend un tour tout de suite, dans la même session.
  2. Direct (compatible OpenAI) : le flux est coupé **et le serveur de modèles
     cesse d'écrire** — un écran qui se tait ne suffit pas (réserve du
     visionnaire, 2026-10-29).
  3. Une demande de permission en attente est refusée par l'arrêt : rien n'est
     écrit.
  4. Arrêter sans tour en cours est refusé (409), en le disant.
  5. Un pont qui ignore `session/cancel` est fermé au bout du délai d'arrêt :
     le tour revient arrêté, pas en erreur.

Usage : python3 tests/test_arreter.py
"""

import contextlib
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

# Bac à sable (2026-11-15) : ces pipelines pilotent de **faux ponts système**
# depuis des dossiers que le vrai bac ne monterait pas. Le bac est prouvé en
# vrai dans `test_bac_sous_agents.py` (murs réels : EROFS hors dossier ouvert,
# ENOENT hors bac, écriture dans le dossier ouvert ; vibe « ask » posé et
# vérifié). Ici ce qui se mesure est le juge, la carte et la file — les murs
# sont neutralisés pour que le faux pont n'ait pas à vivre dans un coffre. Le
# juge, lui, garde sa zone : le dossier ouvert de la version.
from obsia_ui import bac as _bac

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})
sys.path.insert(0, ICI)

ECHECS = []
JOURNAL = io.StringIO()


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def vivant(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return f.read().split()[2] != "Z"
    except OSError:
        return False


def main():
    import fake_openai

    racine = tempfile.mkdtemp(prefix="obsia-29-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    cible = os.path.join(coffre, "OBSIA", "brouillon", "ecrit-par-l-agent.md")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), os.path.dirname(cible), donnees, binaires):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: false\n---\n\nBonjour.\n")
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    serveur_modeles, port_modeles = fake_openai.demarrer()
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_modeles}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server

    with contextlib.redirect_stderr(JOURNAL):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier(sid):
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        return tours[-1] if tours else {}

    def attendre(condition, delai=10.0):
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if condition():
                return True
            time.sleep(0.05)
        return False

    def lus():
        try:
            with open(evenements, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    def lancer_en_boucle(sid, texte="Réfléchis."):
        """Lance un tour **neuf** (refusé s'il en tourne un) et attend qu'il boucle."""
        st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        return st in (200, 201, 202) and attendre(
            lambda: dernier(sid).get("instruction") == texte and "encore" in (dernier(sid).get("raisonnement") or ""))

    try:
        # -- 1. ACP ------------------------------------------------------------
        os.environ["FAKE_ACP_PANNE"] = "boucle"
        _, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        verifier("ACP : l'agent boucle (le raisonnement arrive et ne finit pas)", lancer_en_boucle(s["id"]))
        verifier("ACP : le tour tourne encore une seconde plus tard", not (time.sleep(1) or dernier(s["id"]).get("termine")))
        t0 = time.monotonic()
        st, r = appel("POST", f"/sessions/{s['id']}/arret", {})
        verifier("ACP : l'arrêt est accepté", st == 200, f"{st} {r}")
        fini = attendre(lambda: dernier(s["id"]).get("termine"), 5)
        duree = time.monotonic() - t0
        t = dernier(s["id"])
        verifier("ACP : le tour revient aussitôt (moins de 2 s)", fini and duree < 2, f"{duree:.2f} s")
        verifier("ACP : le tour est marqué arrêté, pas en erreur", t.get("arrete") is True and not t.get("erreur"), f"{t}")
        verifier("ACP : le raisonnement déjà produit est gardé", "encore" in (t.get("raisonnement") or ""))
        verifier("ACP : c'est `session/cancel` qui a arrêté l'agent",
                 any(e["nature"] == "session/cancel" for e in lus()), f"{[e['nature'] for e in lus()]}")
        pids = sorted({e["pid"] for e in lus()})
        # Au-delà du délai d'arrêt : la minuterie de secours ne doit pas tuer
        # un pont qui a obéi (relecture PR #105, constat 3).
        time.sleep(5.5)
        verifier("ACP : le pont n'est pas tué, même après le délai d'arrêt", len(pids) == 1 and vivant(pids[0]), f"{pids}")
        verifier("ACP : la conversation reprend aussitôt, dans la même session",
                 lancer_en_boucle(s["id"], "Encore.") and sorted({e["pid"] for e in lus()}) == pids
                 and [e["nature"] for e in lus()].count("session/new") == 1, f"{[e['nature'] for e in lus()]}")
        appel("POST", f"/sessions/{s['id']}/arret", {})
        attendre(lambda: dernier(s["id"]).get("termine"), 5)
        time.sleep(5.5)
        verifier("ACP : après le second arrêt et son délai, le même pont vit toujours",
                 vivant(pids[0]) if pids else False, f"{pids}")

        # -- 1 bis. un tour délégué qui boucle ---------------------------------
        _, dl = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat",
                                            "modele": "test-model-delegation-boucle"})
        appel("POST", f"/sessions/{dl['id']}/tours", {"instruction": "Délègue."})
        delegue = lambda: next((t for t in appel("GET", f"/sessions/{dl['id']}")[1].get("tours", [])
                                if t.get("instruction") == "sous-tâche qui boucle"), {})
        verifier("délégation : le tour délégué boucle", attendre(lambda: "encore" in (delegue().get("raisonnement") or "")))
        st, r = appel("POST", f"/sessions/{dl['id']}/arret", {})
        fini = attendre(lambda: delegue().get("termine"), 5)
        tours = appel("GET", f"/sessions/{dl['id']}")[1].get("tours", [])
        verifier("délégation : l'arrêt atteint le tour délégué, arrêté sans erreur",
                 st == 200 and fini and delegue().get("arrete") is True and not delegue().get("erreur"), f"{st} {r} {delegue()}")
        verifier("délégation : plus aucun tour en cours dans la conversation",
                 all(t.get("termine") for t in tours), f"{tours}")
        os.environ.pop("FAKE_ACP_PANNE")

        # -- 2. direct ---------------------------------------------------------
        _, d = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "boucle"})
        verifier("direct : le modèle boucle", lancer_en_boucle(d["id"]))
        st, r = appel("POST", f"/sessions/{d['id']}/arret", {})
        verifier("direct : l'arrêt est accepté", st == 200, f"{st} {r}")
        fini = attendre(lambda: dernier(d["id"]).get("termine"), 5)
        t = dernier(d["id"])
        verifier("direct : le tour revient, marqué arrêté, pas en erreur",
                 fini and t.get("arrete") is True and not t.get("erreur"), f"{t}")
        verifier("direct : un tour arrêté n'est pas dit muet", not dernier(d["id"]).get("avis"), f"{dernier(d['id'])}")
        verifier("direct : le serveur de modèles a cessé d'écrire (connexion coupée)",
                 fake_openai.COUPE.wait(5))

        # -- 3. permission en attente ------------------------------------------
        os.environ.update({"FAKE_ACP_PANNE": "permission", "FAKE_ACP_CIBLE": cible})
        _, p = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        appel("POST", f"/sessions/{p['id']}/tours", {"instruction": "Écris."})
        attendue = attendre(lambda: (dernier(p["id"]).get("permission") or {}).get("statut") == "en_attente")
        os.environ.pop("FAKE_ACP_PANNE"); os.environ.pop("FAKE_ACP_CIBLE")
        verifier("permission : le tour attend une décision", attendue, f"{dernier(p['id'])}")
        st, _ = appel("POST", f"/sessions/{p['id']}/arret", {})
        fini = attendre(lambda: dernier(p["id"]).get("termine"), 5)
        t = dernier(p["id"])
        verifier("permission : l'arrêt la refuse, et le tour revient arrêté",
                 st == 200 and fini and (t.get("permission") or {}).get("statut") == "refusee" and t.get("arrete") is True,
                 f"{st} {t}")
        verifier("permission : rien n'est écrit", not os.path.exists(cible))

        # -- 4. rien à arrêter -------------------------------------------------
        # `termine` s'écrit dans le document avant que le fil du tour ne se
        # retire des arrêtables (son `finally`) : juste après, un arrêt peut
        # encore trouver ce fil et répondre 200. On attend qu'il soit parti.
        dernier_arret = {}
        def plus_rien_a_arreter():
            dernier_arret["st"], dernier_arret["r"] = appel("POST", f"/sessions/{p['id']}/arret", {})
            return dernier_arret["st"] == 409
        attendre(plus_rien_a_arreter, 5)
        st, r = dernier_arret["st"], dernier_arret["r"]
        verifier("sans tour en cours, l'arrêt est refusé (409) en le disant", st == 409 and r.get("erreur"), f"{st} {r}")
        st, _ = appel("POST", "/sessions/inconnue/arret", {})
        verifier("une conversation inconnue : 404", st == 404, f"{st}")

        # -- 5. un pont sourd à l'annulation -----------------------------------
        os.environ["FAKE_ACP_PANNE"] = "sourde"
        _, z = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        lancer_en_boucle(z["id"])
        os.environ.pop("FAKE_ACP_PANNE")
        t0 = time.monotonic()
        appel("POST", f"/sessions/{z['id']}/arret", {})
        fini = attendre(lambda: dernier(z["id"]).get("termine"), 10)
        duree = time.monotonic() - t0
        t = dernier(z["id"])
        verifier("pont sourd : fermé au délai d'arrêt (≈ 5 s), le tour revient arrêté sans erreur",
                 fini and 4 < duree < 8 and t.get("arrete") is True and not t.get("erreur"), f"{duree:.1f} s {t.get('erreur')!r}")
    finally:
        srv.shutdown()
        srv.server_close()
        serveur_modeles.shutdown()
        shutil.rmtree(racine, ignore_errors=True)

    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
