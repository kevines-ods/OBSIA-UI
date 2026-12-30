#!/usr/bin/env python3
"""Vérification de la Phase 3 (docs/PLAN.md) : le fil des tours précédents
d'une session longue. Uniquement l'écran change — le modèle de données
existe depuis la Phase 1 (session.py, liste ordonnée de tours) ; ce test
vérifie que rien n'a bougé côté données, et qu'une session à un seul tour
se comporte encore exactement comme en Phase 1 (US-9, critère de
non-régression).

Usage : python3 tests/test_fil_des_tours.py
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
from obsia_ui.session import MagasinDeSessions  # noqa: E402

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


def attendre_permissions(base, id_session, jeton, n, delai=10.0):
    """Attend que les `n` premiers tours portent chacun leur demande de
    permission. Depuis la phase 6, un tour qui veut écrire **attend** une
    décision : il ne « termine » donc plus tout seul, et attendre la fin des
    tours ne dirait plus rien de l'état intermédiaire qu'on veut éprouver."""
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) >= n and all(t["permission"] for t in etat["tours"][:n]):
            return etat
        time.sleep(0.1)
    raise TimeoutError(f"moins de {n} demandes de permission après {delai}s")


def attendre_statut_permission(base, id_session, jeton, indice, attendu, delai=5.0):
    """Attend que le tour `indice` porte le statut `attendu`, puis rend l'état lu.

    Le POST de décision rend 200 **avant** que le fil du tour n'ait enregistré
    le nouveau statut : `decider_permission` ne fait que réveiller l'attente,
    c'est le tour qui reprend qui écrit « acceptee » (session.py, après
    `decidee.wait`). Un GET immédiat peut donc légitimement lire encore
    « en_attente » — et tomber rouge au hasard quand la machine est chargée :
    vu en intégration continue sur le commit 4bd8bde, run 39127238826, où la
    ligne suivante relisait bien « acceptee » après redémarrage.

    Un délai **borné** : si le statut ne bascule pas, on rend le dernier état lu
    et la vérification tombe en échec avec ce qu'elle a vu, au lieu d'attendre
    indéfiniment.
    """
    fin = time.time() + delai
    _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
    while time.time() < fin:
        if etat["tours"][indice]["permission"]["statut"] == attendu:
            return etat
        time.sleep(0.02)
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
    return etat


def attendre_fichier(chemin: str, delai: float = 5.0) -> bool:
    """Attend qu'un fichier apparaisse — l'écriture est faite par **l'agent**,
    après la décision : la réponse du serveur arrive avant le fichier."""
    fin = time.time() + delai
    while time.time() < fin:
        if os.path.isfile(chemin):
            return True
        time.sleep(0.05)
    return False


def fabriquer_binaire_permission(prefixe: str, cible: str) -> str:
    """Un `opencode` de test qui demande la permission d'écrire `cible`, et
    l'écrit lui-même si on la lui accorde (la forme relevée dans docs/ACP.md).
    C'est l'agent qui écrit : l'interface, elle, n'ouvre aucun fichier."""
    dossier = tempfile.mkdtemp(prefix=prefixe)
    chemin = os.path.join(dossier, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "os.environ['FAKE_ACP_PANNE'] = 'permission'\n"
            f"os.environ['FAKE_ACP_CIBLE'] = {cible!r}\n"
            "os.environ['FAKE_ACP_CONTENU'] = 'note écrite par l\\'agent'\n"
            f"sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la Phase 3.
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase3-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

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

    # --- non-régression : une session à un seul tour, comme en Phase 1 ----
    _, session_simple = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"},
    )
    requete("POST", f"{base}/sessions/{session_simple['id']}/tours", jeton, {"instruction": "une seule question"})
    etat_simple = attendre_n_tours_termines(base, session_simple["id"], jeton, 1)
    verifier(
        "une session à un seul tour se comporte exactement comme en Phase 1",
        len(etat_simple["tours"]) == 1
        and etat_simple["tours"][0]["reponse"] == "J'ai trouvé la note et je la complète.",
        etat_simple["tours"],
    )

    # --- le fil : plusieurs tours, dans l'ordre, sur la même session ------
    # Depuis la phase 6, un tour qui veut écrire passe par une **demande** :
    # l'agent demande, l'écran tranche, l'agent agit. Ces deux tours exercent
    # donc chacun sa propre demande — et le point de la phase 3 reste le même :
    # la décision prise sur l'un ne doit pas toucher l'autre.
    cible_note = os.path.join(dossier_temp, "OBSIA", "mémoire", "assistant", "note-de-test.md")
    os.makedirs(os.path.dirname(cible_note), exist_ok=True)
    chemin_path_initial = os.environ.get("PATH", "")
    os.environ["PATH"] = fabriquer_binaire_permission("bin-phase3-", cible_note)

    _, session_longue = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
    )
    id_longue = session_longue["id"]
    requete("POST", f"{base}/sessions/{id_longue}/tours", jeton, {"instruction": "première étape"})
    etat_premier = attendre_permissions(base, id_longue, jeton, 1)
    # Phase 23 : un tour à la fois par conversation. Le second message attend
    # la fin du premier — sa demande est tranchée d'abord, puis le second part.
    code, _ = requete("POST", f"{base}/sessions/{id_longue}/tours", jeton, {"instruction": "trop tôt"})
    verifier("un second message pendant le premier est refusé (409, phase 23)", code == 409, f"reçu {code}")
    id_demande_0 = etat_premier["tours"][0]["permission"]["id"]
    code, _ = requete(
        "POST", f"{base}/sessions/{id_longue}/permission", jeton,
        {"id": id_demande_0, "accepte": True},
    )
    verifier("la décision ciblée sur la demande du tour 0 réussit (200)", code == 200, f"reçu {code}")
    attendre_n_tours_termines(base, id_longue, jeton, 1, delai=10.0)
    requete("POST", f"{base}/sessions/{id_longue}/tours", jeton, {"instruction": "seconde étape"})
    etat_longue = attendre_permissions(base, id_longue, jeton, 2)

    verifier(
        "les deux tours coexistent, dans l'ordre de lancement",
        len(etat_longue["tours"]) == 2
        and etat_longue["tours"][0]["instruction"] == "première étape"
        and etat_longue["tours"][1]["instruction"] == "seconde étape",
        [t["instruction"] for t in etat_longue["tours"]],
    )
    verifier(
        "chaque tour porte sa propre demande de permission, indépendamment de l'autre",
        etat_longue["tours"][0]["permission"]["statut"] == "acceptee"
        and etat_longue["tours"][1]["permission"]["statut"] == "en_attente"
        and etat_longue["tours"][0]["permission"]["id"]
        != etat_longue["tours"][1]["permission"]["id"],
        [t["permission"]["statut"] for t in etat_longue["tours"]],
    )

    # --- la demande du premier tour, acceptée, n'a pas touché celle du second ---
    etat_apres = attendre_statut_permission(base, id_longue, jeton, 0, "acceptee")
    verifier(
        "la demande du tour 0 est acceptée, celle du tour 1 reste en attente — "
        "aucune interférence entre tours",
        etat_apres["tours"][0]["permission"]["statut"] == "acceptee"
        and etat_apres["tours"][1]["permission"]["statut"] == "en_attente",
        [t["permission"]["statut"] for t in etat_apres["tours"]],
    )

    verifier(
        "le fichier du tour accepté a bien été écrit — par l'agent, sur son propre accord",
        attendre_fichier(cible_note),
    )

    # --- persistance : le fil complet survit à un redémarrage -------------
    srv.shutdown()
    srv.server_close()
    time.sleep(0.2)
    srv2 = server.construire_serveur(config.charger())
    port2 = srv2.server_address[1]
    base2 = f"http://127.0.0.1:{port2}"
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    time.sleep(0.2)

    code, etat_relu = requete("GET", f"{base2}/sessions/{id_longue}", jeton)
    verifier(
        "le fil complet (2 tours, sort des demandes compris) survit au redémarrage — "
        "la demande en attente y est dite abandonnée (phase 23)",
        code == 200
        and len(etat_relu["tours"]) == 2
        and etat_relu["tours"][0]["permission"]["statut"] == "acceptee"
        and etat_relu["tours"][1]["permission"]["statut"] == "abandonnee",
        [t["permission"]["statut"] for t in etat_relu["tours"]] if code == 200 else code,
    )

    os.environ["PATH"] = chemin_path_initial
    srv2.shutdown()
    srv2.server_close()
    serveur_ollama.shutdown()

    # --- la fin du tour part même quand l'enregistrement échoue -----------
    # `terminer_tour` écrivait le document sur le disque **avant** de publier
    # `tour_termine`. Une écriture qui échoue — dossier de données plein,
    # montage qui hoquette, chemin remplacé par autre chose — faisait donc
    # sauter la publication : l'abonné SSE attendait sans fin, et l'exception
    # mourait dans un fil de travail qui est un démon, donc sans témoin. C'est
    # le symptôme même que cette tranche ferme ; il ne doit pas rentrer par la
    # porte de l'écriture.
    #
    # L'échec est provoqué **pour de vrai**, sans toucher au code éprouvé : le
    # document attendu est remplacé par un **dossier**, et `os.replace` refuse
    # d'écraser un dossier par un fichier. Un dossier de données en lecture
    # seule aurait suffi sur un poste ordinaire, mais pas sous `root` : ce
    # montage-là ne dépend pas de qui exécute la suite.
    dossier_magasin = tempfile.mkdtemp(prefix="obsia-fin-de-tour-")
    magasin = MagasinDeSessions(dossier_magasin)
    session_magasin = magasin.creer("assistant", "openai_compat", "test-model")
    tour_magasin = magasin.demarrer_tour(session_magasin, "une question")
    file_fin = magasin.abonner(session_magasin.id)
    chemin_document = magasin._chemin(session_magasin.id)
    os.remove(chemin_document)
    os.mkdir(chemin_document)

    levee = None
    try:
        magasin.terminer_tour(
            session_magasin, tour_magasin,
            erreur="L'agent de test a répondu une erreur.",
        )
    except Exception as exc:  # noqa: BLE001 — c'est précisément ce qu'on interdit
        levee = exc
    verifier(
        "un enregistrement impossible ne fait pas lever la fin du tour",
        levee is None,
        repr(levee),
    )

    evenements = []
    while not file_fin.empty():
        evenements.append(file_fin.get_nowait())
    fins = [e for e in evenements if e.get("type") == "tour_termine"]
    erreur_publiee = fins[0].get("erreur") if len(fins) == 1 else None
    verifier(
        "l'événement tour_termine part quand même, et dit ce qui n'a pas pu être écrit",
        len(fins) == 1
        and isinstance(erreur_publiee, str)
        and "enregistré" in erreur_publiee,
        evenements,
    )
    verifier(
        "les deux erreurs sont dites, celle de l'agent d'abord, celle de l'écriture ensuite",
        isinstance(erreur_publiee, str)
        and "L'agent de test a répondu une erreur." in erreur_publiee
        and erreur_publiee.index("L'agent de test") < erreur_publiee.index("pas pu être enregistré"),
        erreur_publiee,
    )
    erreur_relue = magasin.obtenir(session_magasin.id).tours[0].erreur
    verifier(
        "le tour gardé en mémoire porte la même erreur que l'événement publié",
        erreur_relue == erreur_publiee,
        erreur_relue,
    )

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
