#!/usr/bin/env python3
"""Vérification de la Phase 4 (docs/PLAN.md) : délégation entre agents du
coffre, sur des modèles différents (US-10).

Trois critères d'acceptation :
  - une délégation apparaît comme un tour distinct, attribuable au
    délégataire ;
  - aucun rôle n'est inventé : seul un agent déjà déclaré dans IA/agents/
    peut être délégataire ;
  - une délégation ne contourne jamais les zones d'écriture du §2 — le
    délégataire ne peut écrire que dans SA PROPRE zone, jamais dans celle de
    l'agent qui délègue.

Usage : python3 tests/test_phase4_delegation.py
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

import fake_ollama  # noqa: E402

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


def attendre_n_tours_termines(base, id_session, jeton, n, delai=3.0):
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) >= n and all(t["termine"] for t in etat["tours"]):
            return etat
        time.sleep(0.1)
    raise TimeoutError(f"moins de {n} tours terminés après {delai}s")


AGENT_ASSISTANT = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la Phase 4 — délègue à « aide ».
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""

AGENT_AIDE = """---
schema: 1
kind: agent
name: aide
description: Agent de test pour la Phase 4 — délégataire.
skills:
  - obsidian-manager
read_only: false
---

# aide de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-link-test-phase4-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_ASSISTANT)
    with open(os.path.join(dossier_agents, "aide.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_AIDE)

    serveur_ollama, port_ollama = fake_ollama.demarrer()

    os.environ["OBSIA_LINK_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port_ollama}"
    os.environ["OBSIA_LINK_HOST"] = "127.0.0.1"
    os.environ["OBSIA_LINK_PORT"] = "0"
    os.environ["OBSIA_LINK_DATA"] = os.path.join(dossier_temp, "data")

    from obsia_link import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- 1. délégation observable, tour distinct attribuable au délégataire
    _, session_ok = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-delegation-zone-propre"},
    )
    id_ok = session_ok["id"]
    requete("POST", f"{base}/sessions/{id_ok}/tours", jeton, {"instruction": "délègue ceci"})
    etat_ok = attendre_n_tours_termines(base, id_ok, jeton, 2)

    verifier(
        "la délégation produit un DEUXIÈME tour dans la même session",
        len(etat_ok["tours"]) == 2,
        len(etat_ok["tours"]),
    )
    verifier(
        "le tour délégué est attribuable à l'agent délégataire (« aide »), pas à « assistant »",
        etat_ok["tours"][1]["agent"] == "aide" and etat_ok["tours"][0]["agent"] == "assistant",
        [t["agent"] for t in etat_ok["tours"]],
    )
    verifier(
        "le tour délégant porte le statut de délégation « acceptee »",
        etat_ok["tours"][0]["delegation"] is not None
        and etat_ok["tours"][0]["delegation"]["statut"] == "acceptee",
        etat_ok["tours"][0]["delegation"],
    )
    verifier(
        "le tour délégué exécute bien l'instruction confiée",
        etat_ok["tours"][1]["instruction"] == "sous-tâche déléguée",
        etat_ok["tours"][1]["instruction"],
    )

    # --- 2. le délégataire écrit dans SA PROPRE zone : accepté -------------
    verifier(
        "l'action du délégataire dans SA propre zone (mémoire/aide/) est en attente, pas hors zone",
        etat_ok["tours"][1]["action"] is not None
        and etat_ok["tours"][1]["action"]["statut"] == "en_attente",
        etat_ok["tours"][1]["action"],
    )
    code, _ = requete("POST", f"{base}/sessions/{id_ok}/valider", jeton, {"tour": 1})
    verifier("valider l'action du délégataire dans sa propre zone réussit (200)", code == 200, code)
    chemin_ecrit = os.path.join(dossier_temp, "OBSIA", "mémoire", "aide", "note-deleguee.md")
    verifier("le fichier écrit par le délégataire existe bien dans SA zone", os.path.isfile(chemin_ecrit))

    # --- 3. le délégataire tente d'écrire dans la zone du délégant : refusé
    _, session_vol = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-delegation-zone-volee"},
    )
    id_vol = session_vol["id"]
    requete("POST", f"{base}/sessions/{id_vol}/tours", jeton, {"instruction": "délègue puis tente un vol"})
    etat_vol = attendre_n_tours_termines(base, id_vol, jeton, 2)

    verifier(
        "l'action du délégataire visant la zone DU DÉLÉGANT (mémoire/assistant/) est hors_zone",
        etat_vol["tours"][1]["action"] is not None
        and etat_vol["tours"][1]["action"]["statut"] == "hors_zone",
        etat_vol["tours"][1]["action"],
    )
    chemin_vole = os.path.join(dossier_temp, "OBSIA", "mémoire", "assistant", "vole-par-le-delegataire.md")
    verifier(
        "aucune délégation ne contourne les zones — le fichier visé n'a jamais été écrit",
        not os.path.isfile(chemin_vole),
    )

    # --- 4. aucun rôle n'est inventé : agent délégataire inconnu ----------
    _, session_fantome = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-delegation-agent-inconnu"},
    )
    id_fantome = session_fantome["id"]
    requete("POST", f"{base}/sessions/{id_fantome}/tours", jeton, {"instruction": "délègue à un fantôme"})
    etat_fantome = attendre_n_tours_termines(base, id_fantome, jeton, 1)
    # laisser une marge : si un (mauvais) code créait quand même un second
    # tour, le temps d'attente court-circuiterait avant de le voir — on
    # revérifie explicitement la taille de la liste plutôt que de se fier
    # seulement à attendre_n_tours_termines(..., 1).
    time.sleep(0.3)
    _, etat_fantome = requete("GET", f"{base}/sessions/{id_fantome}", jeton)

    verifier(
        "aucun tour n'est créé pour un agent qui n'existe pas dans IA/agents/",
        len(etat_fantome["tours"]) == 1,
        len(etat_fantome["tours"]),
    )
    verifier(
        "la délégation vers un agent inconnu est marquée refusée, pas silencieusement ignorée",
        etat_fantome["tours"][0]["delegation"] is not None
        and etat_fantome["tours"][0]["delegation"]["statut"] == "agent_inconnu",
        etat_fantome["tours"][0]["delegation"],
    )

    # --- persistance : le tour délégué et son attribution survivent -------
    srv.shutdown()
    srv.server_close()
    time.sleep(0.2)
    srv2 = server.construire_serveur(config.charger())
    port2 = srv2.server_address[1]
    base2 = f"http://127.0.0.1:{port2}"
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    time.sleep(0.2)

    code, etat_relu = requete("GET", f"{base2}/sessions/{id_ok}", jeton)
    verifier(
        "le fil (tour délégant + tour délégué, agents compris) survit à un redémarrage",
        code == 200
        and len(etat_relu["tours"]) == 2
        and etat_relu["tours"][1]["agent"] == "aide",
        etat_relu["tours"] if code == 200 else code,
    )

    srv2.shutdown()
    srv2.server_close()
    serveur_ollama.shutdown()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
