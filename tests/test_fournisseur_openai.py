#!/usr/bin/env python3
"""Vérification de la Phase 2 (docs/PLAN.md) : un fournisseur direct
compatible OpenAI, sélectionnable à la création d'une session (Ollama, le
premier, est retiré depuis la phase 27 et refusé), sans modification de code — et une clé absente produit un message distinct
AVANT toute tentative de connexion.

Usage : python3 tests/test_fournisseur_openai.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import fake_openai  # noqa: E402

ECHECS = []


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


def attendre_tour_termine(base, id_session, jeton, delai=3.0):
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if etat["tours"] and etat["tours"][-1]["termine"]:
            return etat
        time.sleep(0.1)
    raise TimeoutError("le tour ne s'est jamais terminé")


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la Phase 2.
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase2-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

    serveur_openai, port_openai = fake_openai.demarrer()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")
    os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{port_openai}"
    os.environ["OBSIA_UI_OPENAI_API_KEY"] = "bonne-cle"

    from obsia_ui import config, server
    from obsia_ui.session import MagasinDeSessions

    # US-80 : une conversation enregistrée sur Ollama avant la phase 27, telle
    # qu'elle est sur le disque — l'API ne sait plus en créer.
    session_ollama = {"id": MagasinDeSessions(os.environ["OBSIA_UI_DATA"]).creer("assistant", "ollama", "test-model").id}
    # Une équipe dont une ligne vise encore Ollama, et une version enregistrée
    # sur Ollama avant la phase 27 (relecture PR #98).
    dossier_equipes = os.path.join(dossier_temp, "0-PROJETS", "OBSIA-UI", "documents", "équipes")
    os.makedirs(dossier_equipes)
    with open(os.path.join(dossier_equipes, "vieille-equipe.md"), "w", encoding="utf-8") as f:
        f.write("---\nnom: Vieille équipe\nagents:\n  - assistant | ollama | qwen3 | corriger\n---\n\nUne équipe.\n")
    from obsia_ui import versions as module_versions
    version_ollama = module_versions.Registre(os.environ["OBSIA_UI_DATA"]).creer(
        "assistant (ollama)", "assistant", "ollama", "qwen3", niveau="prudent")

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- basculer de fournisseur ne demande qu'un choix à la création -----
    code_eq, refus_eq = requete("POST", f"{base}/sessions", jeton, {"equipe": "Vieille équipe"})
    verifier("une équipe dont une ligne vise Ollama est refusée à la création, en nommant la ligne (US-80)",
             code_eq == 400 and "Ollama" in (refus_eq or {}).get("erreur", "") and "assistant" in (refus_eq or {}).get("erreur", ""),
             f"{code_eq} {refus_eq}")
    _, liste = requete("GET", f"{base}/versions", jeton)
    vo = next((v for v in (liste or {}).get("versions", []) if v.get("id") == version_ollama["id"]), {})
    niveaux = vo.get("effort_niveaux", {})
    verifier("une version sur Ollama est dite « outil disparu », et seul l'effort normal reste",
             vo.get("outil_disparu") is True and niveaux.get("normal", {}).get("possible")
             and not any(niveaux.get(n, {}).get("possible") for n in ("aucun", "faible", "eleve")), str(vo)[:300])
    code_neuve, refus = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model"},
    )
    verifier("une session neuve sur Ollama est refusée, et le refus le dit (US-80)",
             code_neuve == 400 and "Ollama n'est plus pris en charge" in (refus or {}).get("erreur", ""), str(refus))
    _, session_api = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "gpt-test"},
    )
    requete("POST", f"{base}/sessions/{session_ollama['id']}/tours", jeton, {"instruction": "x"})
    requete("POST", f"{base}/sessions/{session_api['id']}/tours", jeton, {"instruction": "y"})

    etat_ollama = attendre_tour_termine(base, session_ollama["id"], jeton)
    etat_api = attendre_tour_termine(base, session_api["id"], jeton)

    # US-80 (phase 27) : Ollama est retiré. Une conversation qui l'avait le
    # dit, sans tenter de connexion et sans planter.
    erreur_ollama = etat_ollama["tours"][-1]["erreur"] or ""
    verifier(
        "une session Ollama d'avant la phase 27 dit qu'Ollama n'est plus pris en charge (US-80)",
        "Ollama n'est plus pris en charge" in erreur_ollama and not etat_ollama["tours"][-1]["reponse"],
        erreur_ollama,
    )
    verifier(
        "la session API compatible OpenAI répond via le second fournisseur",
        etat_api["tours"][-1]["reponse"] == "Réponse de l'API compatible OpenAI.",
        etat_api["tours"][-1]["reponse"],
    )
    verifier(
        "le raisonnement de l'API compatible OpenAI est séparé de la réponse (US-8)",
        etat_api["tours"][-1]["raisonnement"] == "Je réfléchis un instant… ",
        etat_api["tours"][-1]["raisonnement"],
    )
    verifier("aucune erreur sur le fournisseur correctement configuré",
              etat_api["tours"][-1]["erreur"] is None)

    # --- la clé n'apparaît nulle part dans le dépôt ------------------------
    import subprocess
    resultat = subprocess.run(
        ["grep", "-rn", "bonne-cle", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))],
        capture_output=True, text=True,
    )
    lignes_hors_tests = [
        l for l in resultat.stdout.splitlines()
        if "/tests/" not in l and "/.git/" not in l
    ]
    verifier(
        "la clé API n'apparaît dans aucun fichier du dépôt hors des tests eux-mêmes",
        lignes_hors_tests == [],
        lignes_hors_tests,
    )

    # --- clé absente : message distinct, AVANT toute tentative de connexion
    del os.environ["OBSIA_UI_OPENAI_API_KEY"]
    cfg_sans_cle = config.charger()
    from obsia_ui.providers.base import FournisseurMalConfigure
    from obsia_ui.providers.openai_compat import OpenAICompatProvider

    leve = False
    message = ""
    try:
        OpenAICompatProvider(cfg_sans_cle.openai_base_url, cfg_sans_cle.openai_cle_api, "gpt-test")
    except FournisseurMalConfigure as exc:
        leve = True
        message = str(exc)
    verifier("une clé absente lève FournisseurMalConfigure, pas une erreur réseau", leve, message)

    # bout en bout, via un second serveur démarré SANS clé dès le départ
    # (la config se charge une fois au démarrage — modifier l'environnement
    # après coup n'affecte pas un processus déjà lancé, à dessein). On
    # éteint le faux serveur AVANT de lancer le tour, pour prouver qu'aucune
    # tentative de connexion n'a lieu : si le client essayait quand même,
    # le tour resterait bloqué au lieu de se terminer en erreur.
    serveur_openai.shutdown()
    os.environ["OBSIA_UI_PORT"] = "0"
    srv2 = server.construire_serveur(config.charger())
    port2 = srv2.server_address[1]
    base2 = f"http://127.0.0.1:{port2}"
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    time.sleep(0.2)

    _, session_sans_cle = requete(
        "POST", f"{base2}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "gpt-test"},
    )
    requete("POST", f"{base2}/sessions/{session_sans_cle['id']}/tours", jeton, {"instruction": "z"})
    etat_sans_cle = attendre_tour_termine(base2, session_sans_cle["id"], jeton)
    verifier(
        "sans clé, le tour se termine en erreur de configuration, distincte d'une panne réseau",
        etat_sans_cle["tours"][-1]["erreur"] is not None
        and "clé" in etat_sans_cle["tours"][-1]["erreur"],
        etat_sans_cle["tours"][-1]["erreur"],
    )

    srv2.shutdown()
    srv2.server_close()
    srv.shutdown()
    srv.server_close()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
