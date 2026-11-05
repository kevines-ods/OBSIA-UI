#!/usr/bin/env python3
"""Phase 9 — une équipe au travail : chaque agent, son état, son modèle.

Critères d'acceptation de `docs/PLAN.md`, écrits **avant** le code
(`construction-dune-tranche`) :

  1. « Chaque agent de l'équipe est visible avec son état. »
  2. « Chacun reste sur **son** modèle (US-10). »
  3. « Un agent absent du coffre est **nommé comme manquant**, et l'équipe ne
     démarre pas incomplète en silence (US-19). »

Ce que ce fichier éprouve, et pourquoi :

  * la **présence** d'un agent doit venir du coffre, **relue à chaque appel** —
    pas de la session, pas d'un cache. La suite le prouve en retirant un agent du
    coffre **sans redémarrer le serveur ni recréer la session** : le rendu suivant
    le dit manquant. C'est la seule façon d'être vrai : un agent peut disparaître
    pendant qu'une session est ouverte, et une équipe qui ne le dirait pas
    travaillerait tronquée en silence (US-19) ;
  * cette présence doit arriver par **tous** les chemins qui envoient une session
    — la lecture `GET /sessions/<id>` que l'interface utilise, le `201` du rappel,
    et l'instantané du flux `SSE`. La tranche précédente a montré le prix d'un
    chemin oublié : la même règle doit valoir pour l'état, pas seulement pour le
    refus ;
  * **l'état à l'écran** (qui travaille, qui a fini, qui a échoué, qui est au
    repos, qui manque) n'est pas une phrase du code : c'est ce qui **arrive** à la
    page. Il est donc éprouvé par `tests/harnais_page.mjs`, qui exécute la page
    réellement servie et dont la suite exige les scénarios de la phase 9 ;
  * le **socle** du routage (US-10) n'est pas rouvert : la phase 9 rend visible
    que chaque agent travaille sur le modèle de **son** ligne d'équipe. La suite
    compare la composition affichée au fichier de l'équipe, agent par agent, et
    vérifie que le modèle de la session est bien celui du premier agent — une
    composition ne peut pas être un décor.
  * les deux défauts qu'a relevés la **relecture** de cette tranche y ont leur
    test, écrit **avant** le correctif : un nom d'agent qui sortirait de son
    attribut — le nom vient d'un fichier du coffre, et un attribut ne s'échappe
    pas comme du texte —, et un fichier d'agent illisible **hors équipe** qui
    faisait tomber la réponse au lieu de la donner. Le premier est éprouvé sur la
    page servie, le second sur `GET /sessions/<id>` **et** sur le flux `SSE`, pour
    les deux formes de fichier cassé — frontmatter jamais refermé (`ValueError`),
    champ `name` absent (`KeyError`).

Ce que ce fichier ne prouve **pas**, et qui est dit ici plutôt que sous-entendu :

  * qu'un agent se mette **réellement** au travail tout seul. La phase 9 affiche
    le travail ; elle ne change pas qui le déclenche. Un agent d'équipe qui n'a
    jamais reçu de tour est affiché « au repos » — c'est exactement ce qu'il est,
    et le taire serait l'habiller ;
  * le rendu **visuel** (couleurs, place, contraste). Le harnais lit le document
    simulé, pas une image : Chromium l'a montré à la main, ce fichier ne le
    remplace pas ;
  * qu'un fichier d'agent illisible soit **nommé comme tel** à l'écran. L'écran
    n'a que cinq états et dit « manque au coffre » : il ne distingue pas
    « absent » de « mal formé ». Ce fichier épingle la lecture de session et le
    flux, pas la nuance du vocabulaire. Les deux autres chemins qui se taisaient
    alors — lancer un tour (`_demarrer_tour`) et lister les agents — sont
    épinglés depuis par `test_coffre_illisible.py`, qui exige d'eux une réponse
    et le **nom du fichier fautif**.

Bibliothèque standard seule, comme le reste du dépôt — plus `node` pour la moitié
« page », et son absence **fait échouer** au lieu de sauter.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Les scénarios du harnais qui portent ce que ce fichier exige. Exigés
#: **nommément** : le harnais en porte d'autres (le refus montré), et retirer un
#: scénario d'équipe doit faire tomber ce test-là, pas ressembler à un silence.
SCENARIOS_ATTENDUS = [
    "équipe — chacun son état",
    "équipe — personne ne manque",
    "équipe — l'état suit le travail",
    "équipe — un nom ne sort pas de son attribut",
]

#: Les vérifications que la moitié « page » doit rapporter. Elles sont listées
#: pour que leur disparition se voie : un écran qui cesserait de dire « au repos »
#: ou « manque au coffre » doit faire tomber une suite.
VERIFICATIONS_ATTENDUES = [
    "l'équipe affiche chaque agent, un par ligne",
    "cinq agents, cinq états différents — pas cinq lignes qui se ressemblent",
    "celui qui travaille est dit qui travaille",
    "et il est dit sur **son** modèle (US-10)",
    "celui qui a fini est dit qui a fini",
    "celui qui a échoué est dit qui a échoué",
    "celui à qui rien n'a été confié est dit au repos",
    "celui qui a disparu du coffre depuis le rappel est dit manquant",
    "et l'écran le **nomme** au lieu de laisser croire l'équipe entière (US-19)",
    "aucun des agents présents n'est dit manquant — pas de fausse alerte",
    "chacun est affiché avec **son** modèle, pas celui du premier",
    "un nom d'agent ne referme pas l'attribut qui le porte",
    "la suite du nom n'est donc pas devenue du balisage",
    "et le nom reste lisible à l'écran — on ne cache pas le problème en l'effaçant",
]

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


def instantane_du_flux(base: str, id_session: str, jeton: str) -> dict:
    """Le premier morceau du flux SSE : l'état que voit un appareil qui arrive.

    C'est le troisième chemin par lequel une session part vers l'écran, et celui
    qu'on oublie — celui qui prend un `vers_dict()` et rien d'autre.
    """
    req = urllib.request.Request(
        f"{base}/sessions/{id_session}/events",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    with urllib.request.urlopen(req, timeout=5) as rep:
        for _ in range(20):
            ligne = rep.readline().decode("utf-8").strip()
            if ligne.startswith("data: "):
                return json.loads(ligne[len("data: "):])
    return {}


def requete_tolerante(methode: str, url: str, jeton: str, corps: dict | None = None):
    """Comme `requete`, mais **rapporte l'absence de réponse** au lieu de la
    laisser remonter.

    Une connexion tombée sans réponse (`RemoteDisconnected`) est un défaut de
    l'interface, pas une panne du harnais : elle doit donc se lire dans le
    rapport de la suite — « telle chose a reçu `None` » — et non faire mourir le
    test sur un traceback, ce qui ne dirait ni quoi, ni où. Rend
    `(code, corps, panne)` ; `panne` vaut `None` quand la réponse est venue.
    """
    try:
        code, lu = requete(methode, url, jeton, corps)
        return code, lu, None
    except Exception as exc:  # RemoteDisconnected, URLError, délai dépassé…
        return None, {}, f"{type(exc).__name__}: {exc}"


def instantane_tolerant(base: str, id_session: str, jeton: str) -> tuple[dict, str | None]:
    """Le même instantané, mais qui **dit** la panne au lieu de la lever : sur le
    flux, une erreur du serveur tombe après l'en-tête, donc elle ne se voit que
    comme un flux qui s'arrête — exactement ce qu'on veut pouvoir nommer."""
    try:
        return instantane_du_flux(base, id_session, jeton), None
    except Exception as exc:
        return {}, f"{type(exc).__name__}: {exc}"


AGENT = """---
schema: 1
kind: agent
name: {nom}
description: Agent de test pour la phase 9.
read_only: false
---

# {nom}

Corps minimal, tient lieu de prompt système pour cette vérification.
"""

CARNET = """---
agent: batisseur
projet: OBSIA-UI
statut: en cours
---

# Carnet — le chantier que l'équipe vise

Corps de carnet, sans importance pour la vérification.
"""

EQUIPE = """---
nom: Revue de code
chantier: {carnet}
agents:
  - contradicteur | acp | claude | relire le changement
  - batisseur | openai_compat | qwen3 | corriger ce que la relecture a trouvé
---

Une équipe pour relire un changement avant de le fusionner : d'abord la
relecture adverse, puis la correction.
"""

CARN = os.path.join("0-PROJETS", "OBSIA-UI", "carnets",
                    "2026-10-16-OBSIA-UI-phase9-l-equipe-au-travail.md")
DOSSIER_EQUIPES = os.path.join("0-PROJETS", "OBSIA-UI", "documents", "équipes")
DOSSIER_AGENTS = os.path.join("OBSIA", "IA", "agents")


def fabriquer_coffre() -> str:
    coffre = tempfile.mkdtemp(prefix="obsia-ui-phase9-")

    for nom in ("CLAUDE.md", "AGENTS.md"):
        with open(os.path.join(coffre, nom), "w", encoding="utf-8") as f:
            f.write(f"# {nom}\n\nCorps minimal, pour cette vérification.\n")

    dossier_agents = os.path.join(coffre, DOSSIER_AGENTS)
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur", "contradicteur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))

    dossier_carnets = os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "carnets")
    os.makedirs(dossier_carnets)
    with open(os.path.join(coffre, CARN), "w", encoding="utf-8") as f:
        f.write(CARNET)

    dossier_equipes = os.path.join(coffre, DOSSIER_EQUIPES)
    os.makedirs(dossier_equipes)
    with open(os.path.join(dossier_equipes, "revue-de-code.md"), "w", encoding="utf-8") as f:
        f.write(EQUIPE.format(carnet=CARN))
    return coffre


def moitie_page() -> None:
    """La moitié « écran » : la page servie exécutée sous `node`."""
    print("\n--- l'écran : la page réellement servie, exécutée sous node\n")
    if shutil.which("node") is None:
        # Un contrôle qui se saute se lit comme un vert : ici, pas de `node`,
        # pas de preuve, donc échec — et le message dit quoi installer.
        verifier(
            "la page est exécutée sous node",
            False,
            "`node` est absent : la moitié « écran » de cette suite ne peut pas "
            "être prouvée. Installez node (il n'est demandé que par la "
            "vérification, pas par le produit).",
        )
        return

    acheve = subprocess.run(
        ["node", HARNAIS, PAGE], capture_output=True, text=True, timeout=180, check=False,
    )
    if acheve.returncode != 0:
        verifier("le harnais rend un rapport", False, acheve.stderr.strip()[-400:])
        return

    rapport = json.loads(acheve.stdout)
    verifications = rapport["verifications"]
    par_nom = {v["nom"]: v for v in verifications}

    manquants = [s for s in SCENARIOS_ATTENDUS if s not in rapport["scenarios"]]
    verifier(
        "les scénarios de la phase 9 sont tous là",
        not manquants,
        f"manquants : {', '.join(manquants)}" if manquants
        else f"{len(SCENARIOS_ATTENDUS)} scénarios exigés présents",
    )
    absentes = [n for n in VERIFICATIONS_ATTENDUES if n not in par_nom]
    verifier(
        "les vérifications de l'équipe au travail sont toutes là",
        not absentes,
        f"absentes : {' | '.join(absentes)}" if absentes else f"{len(VERIFICATIONS_ATTENDUES)} vérifications présentes",
    )

    tombees = [v for v in verifications if not v["ok"]]
    verifier(
        "aucune vérification ne tombe sur la page",
        not tombees,
        " | ".join(f"{v['scenario']} / {v['nom']} ({v['detail']})" for v in tombees) or "aucune",
    )

    print("\n  ce que la page dit, scénario par scénario :")
    for scene in SCENARIOS_ATTENDUS:
        print(f"  · {scene}")
        for v in verifications:
            if v["scenario"] == scene:
                print(f"      [{'OK' if v['ok'] else 'ÉCHEC'}] {v['nom']} — {v['detail']}")


def main() -> int:
    coffre = fabriquer_coffre()
    chemin_agent = os.path.join(coffre, DOSSIER_AGENTS, "batisseur.md")

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = coffre
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(coffre, "data")

    from obsia_ui import config, server

    jeton = "jeton-de-test"

    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- US-19, le rappel : déjà livré en phase 8, on le tient -----------
    code, session = requete("POST", f"{base}/sessions", jeton, {"equipe": "Revue de code"})
    verifier("rappeler l'équipe crée une session (201)", code == 201, f"reçu {code}")
    id_session = session.get("id")

    # --- critère 3 : chaque agent que la session utilise, et sa présence --
    presence = session.get("presence_agents")
    verifier(
        "le 201 du rappel dit la présence de chaque agent que la session utilise",
        isinstance(presence, dict) and set(presence) == {"contradicteur", "batisseur"}
        and set(presence.values()) == {"present"},
        f"présence : {presence}",
    )

    code, lu = requete("GET", f"{base}/sessions/{id_session}", jeton)
    verifier(
        "la lecture de la session dit la même chose que le rappel — une seule forme",
        code == 200 and bool(lu.get("presence_agents")) and lu.get("presence_agents") == presence,
        f"reçu {code} · {lu.get('presence_agents')}",
    )

    # --- critère 2 : la composition affichée EST la règle de routage -----
    session_lue = lu
    verifier(
        "US-10 : la session travaille sur le modèle du **premier** agent de l'équipe",
        session_lue.get("agent") == "contradicteur" and session_lue.get("modele") == "claude",
        f"agent {session_lue.get('agent')!r} · modèle {session_lue.get('modele')!r}",
    )
    verifier(
        "US-10 : et chaque agent affiché porte le modèle de **sa** ligne du fichier",
        [a["agent"] for a in session_lue.get("equipe", {}).get("agents", [])] == ["contradicteur", "batisseur"]
        and [a["modele"] for a in session_lue.get("equipe", {}).get("agents", [])] == ["claude", "qwen3"],
        f"composition : {[a['modele'] for a in session_lue.get('equipe', {}).get('agents', [])]}",
    )

    # --- le vivant : un agent retiré du coffre, sans rien redémarrer -----
    os.remove(chemin_agent)
    code, apres = requete("GET", f"{base}/sessions/{id_session}", jeton)
    verifier(
        "un agent retiré du coffre est dit **manquant**, sans redémarrer ni recréer la session",
        code == 200 and apres.get("presence_agents", {}).get("batisseur") == "manquant",
        f"présence : {apres.get('presence_agents')}",
    )
    verifier(
        "US-19 : et il est **nommé** — la clé du manquant est son nom, pas un drapeau anonyme",
        "batisseur" in (apres.get("presence_agents") or {}),
        f"clé présente : {'batisseur' in (apres.get('presence_agents') or {})}",
    )
    verifier(
        "l'agent resté dans le coffre n'est pas emporté par la disparition de l'autre",
        apres.get("presence_agents", {}).get("contradicteur") == "present",
        f"contradicteur : {apres.get('presence_agents', {}).get('contradicteur')!r}",
    )
    verifier(
        "la composition de la session, elle, ne se réécrit pas toute seule",
        [a["agent"] for a in apres.get("equipe", {}).get("agents", [])] == ["contradicteur", "batisseur"],
        f"composition : {[a['agent'] for a in apres.get('equipe', {}).get('agents', [])]}",
    )

    # --- le troisième chemin : l'instantané du flux SSE ------------------
    instantane = instantane_du_flux(base, id_session, jeton)
    verifier(
        "l'instantané du flux dit la même présence que la lecture — aucun chemin oublié",
        bool(instantane.get("presence_agents"))
        and instantane.get("presence_agents") == apres.get("presence_agents"),
        f"instantané : {instantane.get('presence_agents')} · lecture : {apres.get('presence_agents')}",
    )

    # --- US-19, le tour : une équipe tronquée ne démarre pas en silence --
    os.remove(os.path.join(coffre, DOSSIER_AGENTS, "contradicteur.md"))
    code, refus = requete("POST", f"{base}/sessions/{id_session}/tours", jeton,
                          {"instruction": "tu peux y aller"})
    verifier(
        "US-19 : un tour demandé sur un agent disparu est refusé en le nommant",
        code == 400 and "contradicteur" in json.dumps(refus, ensure_ascii=False),
        f"reçu {code} · {refus}",
    )

    # --- un agent seul, hors équipe, est suivi de la même façon ----------
    code, seul = requete("POST", f"{base}/sessions", jeton, {"agent": "assistant"})
    verifier(
        "un agent hors équipe est suivi de la même façon — une règle, pas un cas",
        code == 201 and (seul.get("presence_agents") or {}).get("assistant") == "present",
        f"reçu {code} · {seul.get('presence_agents')}",
    )

    # --- un fichier d'agent illisible ne doit pas emporter la réponse -----
    # Constat « à corriger » de la relecture de la PR #34. `lister_agents` lit
    # **tout** le dossier d'agents : un seul fichier mal formé — frontmatter
    # jamais refermé, champ `name` absent — faisait lever `ValueError`/`KeyError`
    # dans `lire_agent`, que `_presence_des_agents` n'attrapait pas. `do_GET`
    # n'a aucun rattrapage général : la connexion tombait **sans réponse**,
    # `GET /sessions/<id>` comme le flux SSE.
    #
    # Le fichier fautif est posé **hors de l'équipe** de la session : c'est le
    # cas que la relecture a relevé, et le plus vicieux — la session n'a rien
    # fait de mal, c'est un autre fichier du coffre qui est cassé, et un agent
    # parfaitement présent se met à répondre de travers.
    dossier_agents = os.path.join(coffre, DOSSIER_AGENTS)
    for nom in ("batisseur", "contradicteur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))

    fichier_casse = os.path.join(dossier_agents, "casse.md")
    MALFORMES = {
        "frontmatter jamais refermé": (
            "---\nschema: 1\nkind: agent\nname: casse\n"
            "description: le frontmatter s'ouvre et ne se referme jamais\n"
        ),
        "champ `name` absent": (
            "---\nschema: 1\nkind: agent\ndescription: il n'y a pas de nom, "
            "donc pas d'agent\nread_only: false\n---\n\ncorps\n"
        ),
    }
    for quoi, contenu in MALFORMES.items():
        with open(fichier_casse, "w", encoding="utf-8") as f:
            f.write(contenu)

        code, lu_casse, panne = requete_tolerante("GET", f"{base}/sessions/{id_session}", jeton)
        verifier(
            f"un fichier d'agent illisible **hors équipe** ({quoi}) ne coupe pas "
            "la lecture de session",
            code == 200 and isinstance(lu_casse.get("presence_agents"), dict),
            f"reçu {code!r} · panne : {panne or 'aucune'}",
        )
        verifier(
            f"... et les agents de la session y sont quand même tous nommés ({quoi})",
            code == 200
            and set(lu_casse.get("presence_agents") or {}) == {"contradicteur", "batisseur"},
            f"présence : {lu_casse.get('presence_agents')}",
        )
        verifier(
            f"... et tant que le dossier ne se lit plus, le coffre ne garantit "
            f"plus personne : aucun n'est dit présent ({quoi})",
            code == 200
            and set((lu_casse.get("presence_agents") or {}).values()) == {"manquant"},
            f"présence : {lu_casse.get('presence_agents')}",
        )

        instantane_casse, panne_flux = instantane_tolerant(base, id_session, jeton)
        verifier(
            f"... et le flux dit exactement la même chose que la lecture ({quoi})",
            bool(instantane_casse.get("presence_agents"))
            and instantane_casse.get("presence_agents") == lu_casse.get("presence_agents"),
            f"instantané : {instantane_casse.get('presence_agents')} · "
            f"panne : {panne_flux or 'aucune'}",
        )

        os.remove(fichier_casse)

    moitie_page()

    shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
