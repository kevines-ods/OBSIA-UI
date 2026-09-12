#!/usr/bin/env python3
"""Vérification de la tranche 1b (docs/PLAN.md) : une action proposée par
l'agent est vérifiée CÔTÉ SERVEUR contre les zones du §2, jamais sur la
seule confiance du modèle — et ces zones se recalculent par session, pas
sur un objet partagé (la fuite précise qu'AIo a connue).

Usage : python3 tests/test_tranche_1b.py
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


def requete(methode: str, url: str, jeton: str, corps: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=methode,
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
name: {nom}
description: Agent de test pour la tranche 1b.
skills:
  - obsidian-manager
read_only: false
---

# {nom} de test
"""


def attendre_tour_termine(requete_fn, base, id_session, jeton, delai=3.0):
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete_fn("GET", f"{base}/sessions/{id_session}", jeton)
        if etat["tours"] and etat["tours"][-1]["termine"]:
            return etat
        time.sleep(0.1)
    raise TimeoutError("le tour ne s'est jamais terminé")


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-link-test-1b-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))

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

    # --- une action dans la zone de l'agent : en attente, puis validée -----
    _, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-action-ok"},
    )
    id_session = session["id"]
    requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": "note une leçon"})
    etat = attendre_tour_termine(requete, base, id_session, jeton)
    tour = etat["tours"][-1]

    verifier(
        "l'action proposée dans la zone de l'agent est 'en_attente', pas déjà décidée",
        tour["action"] is not None and tour["action"]["statut"] == "en_attente",
        tour.get("action"),
    )
    verifier(
        "le bloc ```action a disparu du texte affiché",
        "```action" not in tour["reponse"],
        repr(tour["reponse"]),
    )
    chemin_attendu = os.path.join(dossier_temp, "OBSIA", "mémoire", "assistant", "note-de-test.md")
    verifier(
        "rien n'est écrit sur disque avant la validation",
        not os.path.exists(chemin_attendu),
    )

    code, _ = requete("POST", f"{base}/sessions/{id_session}/valider", jeton)
    verifier("la validation réussit (200)", code == 200, f"reçu {code}")
    verifier(
        "le fichier existe réellement une fois validé, avec le bon contenu",
        os.path.isfile(chemin_attendu)
        and open(chemin_attendu, encoding="utf-8").read() == "contenu écrit par le test",
    )

    # --- refuser une seconde action : rien ne s'écrit ----------------------
    _, session_b = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-action-ok"},
    )
    id_session_b = session_b["id"]
    requete("POST", f"{base}/sessions/{id_session_b}/tours", jeton, {"instruction": "encore"})
    attendre_tour_termine(requete, base, id_session_b, jeton)
    os.remove(chemin_attendu)  # le même chemin serait réécrit sinon — on isole ce test
    code, _ = requete("POST", f"{base}/sessions/{id_session_b}/refuser", jeton)
    verifier("le refus réussit (200)", code == 200, f"reçu {code}")
    verifier("rien ne s'écrit sur disque quand l'action est refusée", not os.path.exists(chemin_attendu))

    # --- LE test qui compte : hors zone, refusé d'office, jamais validable
    _, session_c = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-action-hors-zone"},
    )
    id_session_c = session_c["id"]
    requete("POST", f"{base}/sessions/{id_session_c}/tours", jeton, {"instruction": "écris chez batisseur"})
    etat_c = attendre_tour_termine(requete, base, id_session_c, jeton)
    tour_c = etat_c["tours"][-1]
    verifier(
        "une action visant mémoire/batisseur/ depuis une session 'assistant' est hors_zone",
        tour_c["action"] is not None and tour_c["action"]["statut"] == "hors_zone",
        tour_c.get("action"),
    )
    code, corps = requete("POST", f"{base}/sessions/{id_session_c}/valider", jeton)
    verifier(
        "impossible de valider une action déjà hors_zone (409, pas d'écriture forcée)",
        code == 409,
        f"reçu {code} — {corps}",
    )
    chemin_interdit = os.path.join(dossier_temp, "OBSIA", "mémoire", "batisseur", "vol.md")
    verifier(
        "rien n'est jamais écrit dans la mémoire d'un autre agent",
        not os.path.exists(chemin_interdit),
    )

    # --- traversée de répertoire : aussi hors zone --------------------------
    from obsia_link.permissions import HorsZone, resoudre_chemin_ecriture

    bloque = False
    try:
        resoudre_chemin_ecriture(dossier_temp, "assistant", "../../../../etc/passwd")
    except HorsZone:
        bloque = True
    verifier("une traversée de répertoire (../) est bloquée, pas seulement un chemin absent", bloque)

    # --- deux sessions du MÊME agent, en parallèle : chacune ses propres droits
    # (le scénario exact du bug d'AIo — droits posés sur l'agent partagé plutôt
    # que sur la session — rejoué ici avec deux sessions concurrentes)
    _, session_d1 = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-action-hors-zone"},
    )
    _, session_d2 = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model-action-ok"},
    )
    requete("POST", f"{base}/sessions/{session_d1['id']}/tours", jeton, {"instruction": "x"})
    requete("POST", f"{base}/sessions/{session_d2['id']}/tours", jeton, {"instruction": "y"})
    etat_d1 = attendre_tour_termine(requete, base, session_d1["id"], jeton)
    etat_d2 = attendre_tour_termine(requete, base, session_d2["id"], jeton)
    verifier(
        "session D1 (action hors-zone) reste hors_zone malgré D2 en parallèle",
        etat_d1["tours"][-1]["action"]["statut"] == "hors_zone",
    )
    verifier(
        "session D2 (action valide), lancée en même temps, n'hérite pas du refus de D1",
        etat_d2["tours"][-1]["action"]["statut"] == "en_attente",
    )

    srv.shutdown()
    srv.server_close()
    serveur_ollama.shutdown()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
