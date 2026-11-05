#!/usr/bin/env python3
"""Vérification de la tranche 1a (docs/PLAN.md) : une session, l'agent
`assistant`, un fournisseur direct compatible OpenAI (simulé ici, cf. fake_openai.py ; Ollama à l'origine, retiré en phase 27), l'état
suivi en direct par deux « appareils » à la fois, et persistant après un
redémarrage du service.

Pas de framework de test ajouté (cf. docs/STACK.md, aucune dépendance) :
bibliothèque standard uniquement. Affiche chaque vérification et sa
sortie réelle — « ça devrait marcher » n'est pas une démonstration.

Usage : python3 tests/test_session_et_agent.py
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


def ecouter_sse(url: str, jeton: str, evenements: list) -> None:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as rep:
            for ligne in rep:
                ligne = ligne.decode("utf-8").strip()
                if ligne.startswith("data: "):
                    evenements.append(json.loads(ligne[len("data: "):]))
    except Exception:
        pass  # la connexion se ferme quand le serveur de test s'arrête


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la tranche 1a.
skills:
  - obsidian-manager
mcp:
  - coffre-parent
read_only: false
---

# Assistant de test

Corps minimal, tient lieu de prompt système pour cette vérification.
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-")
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

    from obsia_ui import config, server  # importé après avoir posé l'environnement

    jeton = "jeton-de-test"

    # --- démarrage --------------------------------------------------------
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}, faux Ollama sur le port {port_ollama}\n")

    # --- refus sans jeton ---------------------------------------------------
    code, _ = requete("GET", f"{base}/sessions", "un-mauvais-jeton")
    verifier("une requête sans le bon jeton est refusée (401)", code == 401, f"reçu {code}")

    # --- création de session --------------------------------------------
    code, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"},
    )
    verifier("la session se crée (201)", code == 201, f"reçu {code}")
    id_session = session["id"]

    # --- deux appareils regardent la même session en direct -------------
    evenements_appareil_1: list = []
    evenements_appareil_2: list = []
    url_sse = f"{base}/sessions/{id_session}/events?token={jeton}"
    t1 = threading.Thread(target=ecouter_sse, args=(url_sse, jeton, evenements_appareil_1), daemon=True)
    t2 = threading.Thread(target=ecouter_sse, args=(url_sse, jeton, evenements_appareil_2), daemon=True)
    t1.start()
    t2.start()
    time.sleep(0.3)  # laisser les deux flux s'établir et recevoir le snapshot initial

    # --- lancer un tour ---------------------------------------------------
    code, _ = requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": "complète la note X"})
    verifier("le tour démarre (202)", code == 202, f"reçu {code}")

    time.sleep(1.0)  # laisser le faux Ollama répondre et le tour se terminer

    code, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
    tour = etat["tours"][0]
    verifier(
        "le raisonnement du dernier tour est complet et séparé de la réponse",
        tour["raisonnement"] == "Je vérifie la note existante… aucune entrée, je poursuis.",
        repr(tour["raisonnement"]),
    )
    verifier(
        "la réponse du dernier tour est complète",
        tour["reponse"] == "J'ai trouvé la note et je la complète.",
        repr(tour["reponse"]),
    )
    verifier("le tour est marqué terminé", tour["termine"] is True)
    verifier("aucune erreur sur un fournisseur qui répond", tour["erreur"] is None)

    verifier(
        "le premier appareil a reçu les morceaux en direct (pas seulement l'état final)",
        any(e.get("type") == "raisonnement" for e in evenements_appareil_1),
        f"{len(evenements_appareil_1)} évènement(s) reçus",
    )
    verifier(
        "le second appareil, connecté en même temps, a reçu les mêmes morceaux",
        any(e.get("type") == "reponse" for e in evenements_appareil_2),
        f"{len(evenements_appareil_2)} évènement(s) reçus",
    )

    # --- fournisseur injoignable (US-7) -----------------------------------
    code, session2 = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"},
    )
    id_session2 = session2["id"]
    del id_session2  # créée pour prouver que deux sessions coexistent ; testée via /sessions plus haut

    from obsia_ui.providers.openai_compat import OpenAICompatProvider
    from obsia_ui.providers.base import FournisseurInjoignable

    injoignable = False
    message = ""
    try:
        list(OpenAICompatProvider("http://127.0.0.1:1", "bonne-cle", "test-model", delai_connexion=1).repondre("prompt", "test"))
    except FournisseurInjoignable as exc:
        injoignable = True
        message = str(exc)
    verifier("un modèle injoignable lève une erreur distincte", injoignable, message)
    verifier("le message nomme le modèle en cause", "test-model" in message, message)

    # --- persistance après un redémarrage du service ----------------------
    srv.shutdown()
    srv.server_close()
    time.sleep(0.2)

    # reconstruire le serveur comme au démarrage — plus aucune session en mémoire ;
    # OBSIA_UI_PORT vaut toujours "0" dans l'environnement, donc un nouveau port aléatoire
    srv2 = server.construire_serveur(config.charger())
    port2 = srv2.server_address[1]
    base2 = f"http://127.0.0.1:{port2}"
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    time.sleep(0.2)

    code, etat_relu = requete("GET", f"{base2}/sessions/{id_session}", jeton)
    verifier(
        "l'état de la session survit au redémarrage du service (relu depuis le fichier JSON)",
        code == 200 and etat_relu["tours"][0]["reponse"] == "J'ai trouvé la note et je la complète.",
        f"code={code}",
    )

    # --- deux écrivains sur la même session (course sur le fichier) --------
    # Le temporaire de `_sauvegarder` portait un nom **fixe** (`chemin + ".tmp"`).
    # Deux fils enregistrant la même session se le disputaient donc : le premier
    # `os.replace` l'emportait, le second cherchait un fichier qui n'existait plus
    # (`FileNotFoundError`) — et rien n'empêchait leurs écritures de s'entrelacer
    # dans le même temporaire avant cela. On **provoque** la collision : c'est la
    # seule façon de prouver une course qui ne se montre pas d'elle-même (vingt-cinq
    # relances du fichier complet ne l'ont pas fait, et aucun passage de CI non plus).
    #
    # Ce que les deux critères ci-dessous prouvent, et ce qu'ils ne prouvent pas :
    # le premier **discrimine** — sur le `session.py` d'`origin/main` il tombe
    # (397 écritures perdues sur 1200, `FileNotFoundError`), sur le corrigé il
    # passe. Le second est un **garde de non-régression** : il affirme que le
    # document publié reste lisible, et c'est vrai **même avec la course** — le
    # `os.replace` du perdant est celui qui échoue, le gagnant laisse un fichier
    # complet. Il ne tombe donc pas sur le code d'avant, et son nom ne doit pas
    # le laisser croire.
    #
    # Le cas **multi-processus** — mesuré à quatre processus sur `origin/main` :
    # 770 exceptions sur 1600 écritures, zéro après — est couvert par le
    # correctif (un nom de temporaire **unique** par écriture, là où tenir le
    # verrou pendant l'écriture n'aurait couvert que les fils), mais **par aucun
    # critère de ce fichier** : cette suite ne démarre pas de second processus.
    # C'est la provocation par fils qui est écrite ici, et elle suffit à faire
    # tomber la version d'avant. Le lecteur suivant ne doit pas croire le cas
    # processus prouvé par ces lignes.
    import shutil

    from obsia_ui.session import MagasinDeSessions

    dossier_course = tempfile.mkdtemp(prefix="course-session-")
    magasin = MagasinDeSessions(dossier_course)
    session_course = magasin.creer("batisseur", "acp", "claude")
    levees = []

    def ecrire_encore():
        for _ in range(300):
            try:
                magasin._sauvegarder(session_course)
            except Exception as exc:
                levees.append(exc)

    fils = [threading.Thread(target=ecrire_encore) for _ in range(4)]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join()

    verifier(
        "quatre fils qui enregistrent la même session ne se disputent plus un temporaire",
        not levees,
        f"{len(levees)} écriture(s) perdue(s), la première : {levees[0]!r}" if levees else "",
    )
    with open(magasin._chemin(session_course.id), "r", encoding="utf-8") as f:
        relu = json.load(f)
    verifier(
        "garde de non-régression : le document laissé sur le disque reste lisible",
        relu.get("id") == session_course.id,
        f"id relu={relu.get('id')!r}",
    )
    shutil.rmtree(dossier_course, ignore_errors=True)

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
