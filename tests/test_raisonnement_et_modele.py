"""Vérification de la Phase 24, tranche E1 (docs/PLAN.md) : le modèle en cours
(nom + fournisseur) se lit sous le bouton « Envoyer » (US-65).

Côté serveur, la tranche E1 a besoin que `GET /sessions` renvoie le
`fournisseur` de chaque session — la page l'affiche sous « Envoyer ».

  1. GET /sessions renvoie `fournisseur` pour chaque session de la liste.
  2. La valeur est correcte (celle de la session créée).
  3. Falsifiabilité : si le serveur retirait `fournisseur` de la liste,
     le test 1 tomberait.

Usage : python3 tests/test_raisonnement_et_modele.py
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
description: Agent de test pour la phase 24 E1.
read_only: false
---

# assistant de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase24e1-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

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
        # Créer deux sessions avec des fournisseurs distincts.
        code, s1 = requete(
            "POST", f"{base}/sessions", jeton,
            {"agent": "assistant", "fournisseur": "openai_compat", "modele": "lfm2.5"},
        )
        code, s2 = requete(
            "POST", f"{base}/sessions", jeton,
            {"agent": "assistant", "fournisseur": "openai_compat", "modele": "llama3"},
        )

        # --- 1. GET /sessions renvoie `fournisseur` pour chaque session ------
        code, rep = requete("GET", f"{base}/sessions", jeton)
        sessions = rep.get("sessions", [])
        verifier(
            "1. GET /sessions renvoie `fournisseur` pour chaque session (US-65)",
            code == 200 and len(sessions) >= 2
            and all("fournisseur" in s for s in sessions),
            f"reçu {code}, {len(sessions)} sessions, "
            f"clés={sorted(sessions[0].keys()) if sessions else []}",
        )

        # --- 2. la valeur est correcte ---------------------------------------
        par_id = {s["id"]: s for s in sessions}
        verifier(
            "2. le fournisseur de chaque session est correct dans la liste",
            par_id.get(s1["id"], {}).get("fournisseur") == "openai_compat"
            and par_id.get(s2["id"], {}).get("fournisseur") == "openai_compat",
            f"s1={par_id.get(s1['id'], {}).get('fournisseur')!r}, "
            f"s2={par_id.get(s2['id'], {}).get('fournisseur')!r}",
        )

        # --- 3. GET /sessions renvoie aussi `modele` (US-65, relecture #88) --
        # La zone sous « Envoyer » affiche le modèle : sans `modele` dans la
        # liste, elle afficherait « (modèle non encore choisi) » à jamais.
        verifier(
            "3. GET /sessions renvoie `modele` pour chaque session (US-65)",
            all("modele" in s for s in sessions)
            and par_id.get(s1["id"], {}).get("modele") == "lfm2.5"
            and par_id.get(s2["id"], {}).get("modele") == "llama3",
            f"s1={par_id.get(s1['id'], {}).get('modele')!r}, "
            f"s2={par_id.get(s2['id'], {}).get('modele')!r}",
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
