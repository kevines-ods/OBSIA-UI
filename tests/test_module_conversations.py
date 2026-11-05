"""Vérification de la Phase 24, tranche E3 (docs/PLAN.md) : le module
Conversations liste le réel (US-68).

Côté serveur, la tranche E3 a besoin que `GET /sessions` renvoie le
`chantier` de chaque session — la page filtre les sessions sans chantier
pour la section « Sessions », et groupe les autres par chantier pour la
section « Chantiers en cours ».

  1. GET /sessions renvoie `chantier` pour chaque session de la liste.
  2. La valeur est correcte : vide pour une session sans chantier, le
     carnet pour une session créée depuis un chantier.
  3. Falsifiabilité : si le serveur retirait `chantier` de la liste,
     le test 1 tomberait.

Usage : python3 tests/test_module_conversations.py
"""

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


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 24 E3.
read_only: false
---

# assistant de test
"""

CARNET = """---
projet: alpha
agent: assistant
statut: en cours
---

# Carnet — alpha

Corps de carnet, sans importance pour la vérification.
"""


def fabriquer_coffre(dossier_temp: str) -> str:
    """Un coffre avec un agent et un chantier en cours (alpha)."""
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)
    dossier_carnets = os.path.join(dossier_temp, "0-PROJETS", "alpha", "carnets")
    os.makedirs(dossier_carnets)
    chemin_carnet = os.path.join(dossier_carnets, "2026-10-25-alpha.md")
    with open(chemin_carnet, "w", encoding="utf-8") as f:
        f.write(CARNET)
    return os.path.relpath(chemin_carnet, dossier_temp)


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase24e3-")
    carnet = fabriquer_coffre(dossier_temp)

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    try:
        # Créer une session sans chantier et une session depuis le chantier.
        code, s_sans = requete(
            "POST", f"{base}/sessions", jeton,
            {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"},
        )
        code, s_chantier = requete(
            "POST", f"{base}/sessions", jeton,
            {"chantier": carnet, "fournisseur": "openai_compat", "modele": "test-model"},
        )

        # --- 1. GET /sessions renvoie `chantier` pour chaque session --------
        code, rep = requete("GET", f"{base}/sessions", jeton)
        sessions = rep.get("sessions", [])
        verifier(
            "1. GET /sessions renvoie `chantier` pour chaque session (US-68)",
            code == 200 and len(sessions) >= 2
            and all("chantier" in s for s in sessions),
            f"reçu {code}, {len(sessions)} sessions, "
            f"clés={sorted(sessions[0].keys()) if sessions else []}",
        )

        # --- 2. la valeur est correcte ---------------------------------------
        par_id = {s["id"]: s for s in sessions}
        verifier(
            "2. `chantier` vaut le carnet pour une session de chantier, vide sinon",
            par_id.get(s_sans["id"], {}).get("chantier") == ""
            and par_id.get(s_chantier["id"], {}).get("chantier") == carnet,
            f"sans={par_id.get(s_sans['id'], {}).get('chantier')!r}, "
            f"chantier={par_id.get(s_chantier['id'], {}).get('chantier')!r}, "
            f"attendu={carnet!r}",
        )

    finally:
        srv.shutdown()
        srv.server_close()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
