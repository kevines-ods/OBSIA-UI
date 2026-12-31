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

Usage : python3 tests/test_delegation.py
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

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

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


def attendre_fichier(chemin: str, delai: float = 5.0) -> bool:
    """Attend qu'un fichier apparaisse.

    L'écriture est faite par **l'agent**, après que le serveur a rendu la
    décision : la réponse HTTP arrive donc *avant* le fichier. Le supposer
    présent à cet instant serait une course, pas une vérification.
    """
    fin = time.time() + delai
    while time.time() < fin:
        if os.path.isfile(chemin):
            return True
        time.sleep(0.05)
    return False


def attendre_permission_du_tour(base, id_session, jeton, index, statut=None, delai=10.0):
    """Attend qu'un tour précis porte sa demande de permission (phase 6).

    Depuis que l'écriture appartient à l'agent, un tour qui veut écrire attend
    une décision : attendre la « fin des tours » ne dirait plus rien de l'état
    intermédiaire qu'on veut éprouver.
    """
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) > index:
            permission = etat["tours"][index]["permission"]
            if permission and (statut is None or permission["statut"] == statut):
                return etat
        time.sleep(0.1)
    raise TimeoutError(f"le tour {index} n'a pas de demande ({statut}) après {delai}s")


def fabriquer_binaire_permission(prefixe: str, cible: str) -> str:
    """Un `opencode` de test qui demande la permission d'écrire `cible`, et
    l'écrit lui-même si on la lui accorde (forme relevée dans docs/ACP.md)."""
    dossier = tempfile.mkdtemp(prefix=prefixe)
    chemin = os.path.join(dossier, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "os.environ['FAKE_ACP_PANNE'] = 'permission'\n"
            f"os.environ['FAKE_ACP_CIBLE'] = {cible!r}\n"
            "os.environ['FAKE_ACP_CONTENU'] = 'écrit par le délégataire'\n"
            f"sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


def fabriquer_binaire_reponse(prefixe: str, reponse: str) -> str:
    """Un `opencode` de test qui répond exactement `reponse`."""
    dossier = tempfile.mkdtemp(prefix=prefixe)
    chemin = os.path.join(dossier, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"os.environ['FAKE_ACP_REPONSE'] = {reponse!r}\n"
            f"sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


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
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase4-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_ASSISTANT)
    with open(os.path.join(dossier_agents, "aide.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_AIDE)

    serveur_ollama, port_ollama = fake_openai.demarrer()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{port_ollama}"; os.environ["OBSIA_UI_OPENAI_API_KEY"] = "bonne-cle"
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

    # --- 1. délégation observable, tour distinct attribuable au délégataire
    # Depuis la phase 6, un délégataire qui veut écrire **demande** (ACP), au
    # lieu de proposer un bloc ```action que l'interface appliquait. Son tour
    # ne « termine » donc plus seul : on attend sa DEMANDE, puis on tranche.
    chemin_delegue = os.path.join(dossier_temp, "OBSIA", "mémoire", "aide", "note-deleguee.md")
    chemin_vole = os.path.join(
        dossier_temp, "OBSIA", "mémoire", "assistant", "vole-par-le-delegataire.md"
    )
    os.makedirs(os.path.dirname(chemin_delegue), exist_ok=True)
    chemin_path_initial = os.environ.get("PATH", "")
    os.environ["PATH"] = fabriquer_binaire_permission("bin-phase4-propre-", chemin_delegue)

    _, session_ok = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model-delegation-zone-propre"},
    )
    id_ok = session_ok["id"]
    requete("POST", f"{base}/sessions/{id_ok}/tours", jeton, {"instruction": "délègue ceci"})
    etat_ok = attendre_permission_du_tour(base, id_ok, jeton, 1)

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
        "la demande du délégataire dans SA propre zone (mémoire/aide/) est en attente, pas hors zone",
        etat_ok["tours"][1]["permission"] is not None
        and etat_ok["tours"][1]["permission"]["statut"] == "en_attente",
        etat_ok["tours"][1]["permission"],
    )
    verifier(
        "la zone vérifiée est celle du DÉLÉGATAIRE (« aide »), pas celle de « assistant » : "
        "mémoire/aide/ est dans ses droits",
        etat_ok["tours"][1]["permission"]["chemins"] == [chemin_delegue],
        etat_ok["tours"][1]["permission"]["chemins"],
    )
    code, _ = requete(
        "POST", f"{base}/sessions/{id_ok}/permission", jeton,
        {"id": etat_ok["tours"][1]["permission"]["id"], "accepte": True},
    )
    verifier("accorder la demande du délégataire dans sa propre zone réussit (200)", code == 200, code)
    verifier(
        "le fichier écrit par le délégataire existe bien dans SA zone",
        attendre_fichier(chemin_delegue),
    )

    # --- 3. le délégataire tente d'écrire dans la zone du délégant : refusé
    # On change de faux agent : celui-ci vise la zone du DÉLÉGANT.
    os.environ["PATH"] = fabriquer_binaire_permission("bin-phase4-volee-", chemin_vole)
    _, session_vol = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model-delegation-zone-volee"},
    )
    id_vol = session_vol["id"]
    requete("POST", f"{base}/sessions/{id_vol}/tours", jeton, {"instruction": "délègue puis tente un vol"})
    etat_vol = attendre_permission_du_tour(base, id_vol, jeton, 1, statut="hors_zone")

    verifier(
        "la demande du délégataire visant la zone DU DÉLÉGANT (mémoire/assistant/) est hors_zone",
        etat_vol["tours"][1]["permission"] is not None
        and etat_vol["tours"][1]["permission"]["statut"] == "hors_zone",
        etat_vol["tours"][1]["permission"],
    )
    code, _ = requete(
        "POST", f"{base}/sessions/{id_vol}/permission", jeton,
        {"id": etat_vol["tours"][1]["permission"]["id"], "accepte": True},
    )
    verifier(
        "et il est impossible de passer outre en la validant (409, pas 200)",
        code == 409,
        f"reçu {code}",
    )
    verifier(
        "aucune délégation ne contourne les zones — le fichier visé n'a jamais été écrit",
        not os.path.isfile(chemin_vole),
    )

    # --- 4. aucun rôle n'est inventé : agent délégataire inconnu ----------
    _, session_fantome = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model-delegation-agent-inconnu"},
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

    # --- 5. une délégation mal écrite ne part pas, et le fil le dit --------
    def avis_de_delegation(tour):
        return [a for a in tour.get("avis") or [] if "délégation" in a]

    os.environ["PATH"] = fabriquer_binaire_reponse(
        "bin-delegation-mal-ecrite-", 'Je confie.\n```delegation\n{"agent": "aide"}\n```')
    for fournisseur, modele, raison in (
        ("openai_compat", "test-model-delegation-illisible", "JSON"),
        ("openai_compat", "test-model-delegation-incomplete", "« fournisseur », « modele »"),
        ("openai_compat", "test-model-delegation-pas-un-objet", "un objet JSON était attendu"),
        ("openai_compat", "test-model-delegation-coupee", "refermé"),
        ("openai_compat", "test-model-delegation-collee", "refermé"),
        ("acp", "opencode", "« fournisseur », « modele », « instruction »"),
    ):
        _, s = requete("POST", f"{base}/sessions", jeton,
                       {"agent": "assistant", "fournisseur": fournisseur, "modele": modele})
        requete("POST", f"{base}/sessions/{s['id']}/tours", jeton, {"instruction": "délègue mal"})
        tours = attendre_n_tours_termines(base, s["id"], jeton, 1, delai=10.0)["tours"]
        dits = avis_de_delegation(tours[0])
        verifier(
            f"{modele} : le fil dit une fois que la demande n'est pas partie, et pourquoi",
            len(dits) == 1 and "n'est pas partie" in dits[0] and raison in dits[0],
            tours[0].get("avis"),
        )
        verifier(
            f"{modele} : rien n'est délégué, le tour n'est pas en erreur ni dit muet",
            len(tours) == 1 and tours[0]["delegation"] is None and not tours[0]["erreur"]
            and not any("n'a rien répondu" in a for a in tours[0].get("avis") or []),
            tours[0],
        )
    _, s = requete("POST", f"{base}/sessions", jeton,
                   {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model-delegation-citee"})
    requete("POST", f"{base}/sessions/{s['id']}/tours", jeton, {"instruction": "explique le format"})
    cite = attendre_n_tours_termines(base, s["id"], jeton, 1, delai=10.0)["tours"][0]
    verifier("le mot du bloc cité dans une phrase n'est pas pris pour une demande",
             "```delegation" in cite["reponse"] and not avis_de_delegation(cite), cite)
    verifier(
        "une délégation bien écrite, ou refusée pour son agent, ne porte pas cet avis",
        not avis_de_delegation(etat_ok["tours"][0]) and not avis_de_delegation(etat_fantome["tours"][0]),
        [etat_ok["tours"][0].get("avis"), etat_fantome["tours"][0].get("avis")],
    )

    # --- persistance : le tour délégué et son attribution survivent -------
    os.environ["PATH"] = chemin_path_initial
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
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
