#!/usr/bin/env python3
"""Phase 5 — piloter un agent en ligne de commande par ACP.

Critères d'acceptation, écrits **avant** le code (`construction-dune-tranche`).

  US-31  confier une demande à un agent déjà installé et voir son résultat
         revenir comme un tour ;
  US-32  voir lesquels sont installés et lesquels manquent — et ne pas
         lancer un agent absent ;
  US-33  sans aucun agent installé, l'interface reste utilisable et une
         demande passe par le chemin direct.

Le protocole ACP n'est pas inventé : il a été **relevé sur `opencode acp`**
le 2026-10-15 (sondes décrites dans `docs/ACP.md`). Le faux agent de ce
fichier parle exactement ce protocole-là.

Bibliothèque standard seule, comme le reste du dépôt.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import http.client

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ICI = os.path.dirname(os.path.abspath(__file__))
ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps: dict | None = None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))
    except (urllib.error.URLError, ConnectionError, http.client.HTTPException):
        # Route inconnue : le serveur ferme la connexion au lieu de répondre.
        # On le dit par un code 0 plutôt que par une trace : une suite rouge
        # doit échouer proprement et montrer ses autres critères.
        return 0, {}


def attendre_n_tours_termines(base, id_session, jeton, n, delai=8.0):
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) >= n and all(t["termine"] for t in etat["tours"]):
            return etat
        time.sleep(0.1)
    raise TimeoutError(f"moins de {n} tours terminés après {delai}s")


AGENT_ASSISTANT = """---
name: assistant
description: agent de test
read_only: false
---

Tu es l'assistant de test.
"""


def fabriquer_binaire(prefixe: str, noms: list[str]) -> str:
    """Crée un dossier de binaires contenant, pour chaque nom demandé, un
    lanceur qui exécute le faux agent ACP. Le shebang est absolu : un
    lanceur doit démarrer même quand le PATH est réduit à ce seul dossier."""
    dossier = tempfile.mkdtemp(prefix=prefixe)

    for nom in noms:
        chemin = os.path.join(dossier, nom)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(
                f"#!{sys.executable}\n"
                "import sys, runpy\n"
                f"sys.path.insert(0, {ICI!r})\n"
                "import fake_agent_acp\n"
                "fake_agent_acp.main()\n"
            )
        os.chmod(chemin, 0o755)
    return dossier


def main() -> int:
    dossier = tempfile.mkdtemp(prefix="obsia-ui-phase5-")

    # un agent du coffre, pour porter le tour
    dossier_agents = os.path.join(dossier, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents, exist_ok=True)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_ASSISTANT)

    from tests import fake_ollama  # noqa: E402  (après le sys.path)

    serveur_ollama, port_ollama = fake_ollama.demarrer()

    chemin_avec = fabriquer_binaire("bin-avec-", ["claude", "opencode"])
    chemin_sans = tempfile.mkdtemp(prefix="bin-sans-")

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier
    os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port_ollama}"
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier, "data")
    os.environ["PATH"] = chemin_avec

    from obsia_ui import config, server  # noqa: E402

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- 1. l'interface nomme les trois agents, présents ou manquants -----
    code, corps = requete("GET", f"{base}/agents-cli", jeton)
    noms = [a["nom"] for a in corps.get("agents", [])] if code == 200 else []
    verifier("GET /agents-cli répond 200", code == 200, code)
    verifier(
        "les trois agents de ligne de commande sont nommés, dans l'ordre claude, opencode, vibe",
        noms == ["claude", "opencode", "vibe"],
        noms,
    )
    presents = {a["nom"]: a["present"] for a in corps.get("agents", [])}
    verifier(
        "installés : claude et opencode ; manquant : vibe (US-32)",
        presents.get("claude") is True and presents.get("opencode") is True
        and presents.get("vibe") is False,
        presents,
    )
    chemins = {a["nom"]: a["chemin"] for a in corps.get("agents", [])}
    verifier(
        "un agent présent est nommé par son chemin, un agent manquant n'en a pas",
        chemins.get("opencode", "").endswith("opencode") and chemins.get("vibe") is None,
        chemins,
    )

    # --- 2. un tour confié à un agent CLI revient comme un tour (US-31) ---
    _, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
    )
    id_session = session["id"]
    requete("POST", f"{base}/sessions/{id_session}/tours", jeton,
            {"instruction": "dis bonjour"})
    etat = attendre_n_tours_termines(base, id_session, jeton, 1)
    tour = etat["tours"][0]

    verifier(
        "un agent de ligne de commande lancé en sous-processus rend son résultat COMME UN TOUR",
        tour["termine"] and tour["erreur"] is None and tour["reponse"] == "Bonjour, c'est le faux agent.",
        {"termine": tour["termine"], "erreur": tour["erreur"], "reponse": tour["reponse"]},
    )
    verifier(
        "le raisonnement de l'agent (agent_thought_chunk) arrive comme RAISONNEMENT, pas comme réponse",
        tour["raisonnement"] == "Je réfléchis à la demande.",
        tour["raisonnement"],
    )

    # --- 3. un agent absent n'est jamais lancé (US-32) -------------------
    _, session_absente = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "vibe"},
    )
    id_absente = session_absente["id"]
    requete("POST", f"{base}/sessions/{id_absente}/tours", jeton,
            {"instruction": "dis bonjour"})
    etat_absente = attendre_n_tours_termines(base, id_absente, jeton, 1)
    tour_absent = etat_absente["tours"][0]
    verifier(
        "demander un agent absent échoue PROPREMENT, en nommant l'agent manquant",
        tour_absent["termine"] and tour_absent["erreur"] is not None
        and "vibe" in tour_absent["erreur"],
        tour_absent["erreur"],
    )

    # --- 4. sans aucun agent installé, l'interface reste utilisable (US-33)
    os.environ["PATH"] = chemin_sans
    code_sans, corps_sans = requete("GET", f"{base}/agents-cli", jeton)
    presents_sans = {a["nom"]: a["present"] for a in corps_sans.get("agents", [])}
    verifier(
        "sans aucun agent installé, les trois sont dits manquants (US-33)",
        code_sans == 200 and not any(presents_sans.values()),
        presents_sans,
    )

    _, session_directe = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-phase5-chemin-direct"},
    )
    id_directe = session_directe["id"]
    requete("POST", f"{base}/sessions/{id_directe}/tours", jeton,
            {"instruction": "dis bonjour sans agent"})
    etat_directe = attendre_n_tours_termines(base, id_directe, jeton, 1)
    verifier(
        "sans agent installé, une demande aboutit quand même par le chemin direct (US-33)",
        etat_directe["tours"][0]["termine"] and etat_directe["tours"][0]["erreur"] is None,
        etat_directe["tours"][0]["erreur"],
    )

    serveur_ollama.shutdown()
    for d in (dossier, chemin_avec, chemin_sans):
        shutil.rmtree(d, ignore_errors=True)

    print()
    if ECHECS:
        print(f"ÉCHEC — {len(ECHECS)} critère(s) non satisfait(s) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("OK — tous les critères de la phase 5 sont satisfaits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
