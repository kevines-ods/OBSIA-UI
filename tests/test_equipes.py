#!/usr/bin/env python3
"""Phase 8 — les équipes : enregistrer et rappeler d'un geste.

Critères d'acceptation, écrits **avant** le code (`construction-dune-tranche`).

  US-6  une équipe s'enregistre — ses agents, le modèle de chacun, leur rôle et
        leur ordre — une fois pour toutes ;
  US-7  une équipe se rappelle d'un geste, et se rappelle **telle qu'enregistrée** ;
  US-8  une équipe se relit et se corrige **dans le coffre** : le fichier est la
        source, l'interface n'en est qu'une lectrice.

Ce que ce fichier éprouve, et pourquoi :

  * la composition vit dans le **coffre**, un fichier par équipe, sous
    `PROJETS/OBSIA-UI/documents/équipes/` — donc elle survit à la disparition de
    l'interface (critère 5). La suite le montre en effaçant les données locales et
    en relisant ;
  * le fichier reste du Markdown à frontmatter, lisible et corrigeable **à la
    main** (critère 8) : la suite le lit sans passer par le code ;
  * « rappeler » range les **mêmes agents, sur les mêmes modèles, dans le même
    ordre, sur le même chantier** (critère 4) : la suite compare le rappel au
    fichier, agent par agent, dans l'ordre ;
  * **aucun formulaire de création**, et l'interface **n'écrit jamais** dans le
    coffre : le cadrage est catégorique. La suite vérifie qu'aucune route
    n'écrit d'équipe, qu'aucun `<form>` n'existe dans la page, et qu'un rappel ne
    touche pas le fichier (contenu et date de modification inchangés).

Ce que ce fichier ne prouve **pas**, et qui est dit ici plutôt que sous-entendu :

  * qu'un agent **écrive** réellement une équipe « par le fil ». Ce geste-là
    n'appartient pas à ce logiciel : il appartient au coffre et à son contrat
    (§7.3 du VAULT-CONTRACT), qui dit où un agent a le droit d'écrire — ici
    `documents/`, une zone autorisée, avec le sous-dossier `équipes/` par-dessus.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


AGENT = """---
schema: 1
kind: agent
name: {nom}
description: Agent de test pour la phase 8.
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

#: Une équipe telle qu'un agent l'écrirait « par le fil » : le frontmatter du
#: coffre, tel quel. L'ordre des lignes `agents:` **est** l'ordre de l'équipe.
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

#: Un fichier du dossier des équipes qui n'est **pas** une équipe (pas de
#: frontmatter). Il ne doit ni apparaître, ni faire tomber la lecture.
PAS_UNE_EQUIPE = """# Notes en vrac

Ceci n'est pas une équipe.
"""


CARN = os.path.join("PROJETS", "OBSIA-UI", "carnets",
                    "2026-10-16-OBSIA-UI-phase8-les-equipes.md")

#: Où le coffre range les équipes. Écrit ici en clair, et non repris de
#: `equipes.DOSSIER_EQUIPES` : c'est la décision qui est gelée, pas sa constante.
#: `documents/` est une zone d'écriture autorisée par le contrat §7.3 ; le
#: sous-dossier `équipes/` dit ce qu'on y trouve. Déplacer les équipes doit faire
#: échouer cette suite, sinon elle ne fixe rien.
DOSSIER_EQUIPES = os.path.join("PROJETS", "OBSIA-UI", "documents", "équipes")


def fabriquer_coffre() -> str:
    """Un coffre de test : une équipe valide, une qui n'en est pas une."""
    coffre = tempfile.mkdtemp(prefix="obsia-ui-phase8-")

    for nom in ("CLAUDE.md", "AGENTS.md"):
        with open(os.path.join(coffre, nom), "w", encoding="utf-8") as f:
            f.write(f"# {nom}\n\nCorps minimal, pour cette vérification.\n")

    dossier_agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur", "contradicteur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))

    # le chantier que l'équipe vise — un carnet « en cours » du coffre
    dossier_carnets = os.path.join(coffre, "PROJETS", "OBSIA-UI", "carnets")
    os.makedirs(dossier_carnets)
    with open(os.path.join(coffre, CARN), "w", encoding="utf-8") as f:
        f.write(CARNET)

    dossier_equipes = os.path.join(coffre, DOSSIER_EQUIPES)
    os.makedirs(dossier_equipes)
    with open(os.path.join(dossier_equipes, "revue-de-code.md"), "w", encoding="utf-8") as f:
        f.write(EQUIPE.format(carnet=CARN))
    with open(os.path.join(dossier_equipes, "notes-en-vrac.md"), "w", encoding="utf-8") as f:
        f.write(PAS_UNE_EQUIPE)
    return coffre


def main() -> int:
    coffre = fabriquer_coffre()
    chemin_equipe = os.path.join(coffre, DOSSIER_EQUIPES, "revue-de-code.md")

    data_locale = os.path.join(coffre, "data")
    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = coffre
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = data_locale

    from obsia_ui import config, equipes, server

    jeton = "jeton-de-test"

    # --- lecture du coffre, sans serveur --------------------------------
    lues = equipes.lister_equipes(coffre)
    verifier(
        "US-6 : l'équipe enregistrée dans le coffre est lue",
        [e.nom for e in lues] == ["Revue de code"],
        f"lues : {[e.nom for e in lues]}",
    )
    verifier(
        "un fichier du dossier qui n'est pas une équipe est ignoré, sans faire tomber la lecture",
        len(lues) == 1,
        f"{len(lues)} équipe(s) lue(s)",
    )
    equipe = lues[0] if lues else None

    verifier(
        "US-6 : l'équipe porte le chantier qu'elle vise",
        equipe is not None and equipe.chantier == CARN,
        f"chantier : {equipe.chantier if equipe else None!r}",
    )
    ordre = [a.agent for a in equipe.agents] if equipe else []
    verifier(
        "US-6 : l'ordre enregistré est l'ordre lu, et il est explicite",
        ordre == ["contradicteur", "batisseur"],
        f"ordre lu : {ordre}",
    )
    verifier(
        "US-6 : chaque agent a son fournisseur, son modèle et son rôle",
        equipe is not None
        and equipe.agents[0].fournisseur == "acp"
        and equipe.agents[0].modele == "claude"
        and equipe.agents[0].role == "relire le changement"
        and equipe.agents[1].fournisseur == "openai_compat"
        and equipe.agents[1].modele == "qwen3",
        f"premier agent : {equipe.agents[0] if equipe else None}",
    )
    verifier(
        "US-6 : une équipe se retrouve par son nom, et rien d'autre",
        equipes.resoudre(coffre, "Revue de code") is not None
        and equipes.resoudre(coffre, "équipe inventée") is None,
        "resoudre('Revue de code') ok, resoudre('équipe inventée') → None",
    )

    # --- le serveur ------------------------------------------------------
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    code, _ = requete("GET", f"{base}/equipes", "un-mauvais-jeton")
    verifier("les équipes ne se lisent pas sans le jeton (401)", code == 401, f"reçu {code}")

    code, charge = requete("GET", f"{base}/equipes", jeton)
    verifier("GET /equipes répond 200", code == 200, f"reçu {code}")
    presentes = charge.get("equipes", [])
    verifier(
        "US-8 : la liste présentée est celle du coffre, relue à chaque appel",
        [e["nom"] for e in presentes] == ["Revue de code"],
        f"présentées : {[e['nom'] for e in presentes]}",
    )
    verifier(
        "US-6 : chaque équipe présentée annonce son chantier et ses agents, dans l'ordre",
        bool(presentes)
        and presentes[0].get("chantier") == CARN
        and [a["agent"] for a in presentes[0].get("agents", [])] == ["contradicteur", "batisseur"],
        f"présentée : {presentes[0] if presentes else None}",
    )

    # --- rappeler une équipe : un geste ---------------------------------
    avant = os.stat(chemin_equipe)
    contenu_avant = open(chemin_equipe, encoding="utf-8").read()

    code, session = requete("POST", f"{base}/sessions", jeton, {"equipe": "Revue de code"})
    verifier("rappeler une équipe crée une session (201)", code == 201, f"reçu {code}")

    compose = session.get("equipe") or {}
    rappeles = compose.get("agents", [])
    verifier(
        "critère 4 : le rappel range les mêmes agents, dans le même ordre",
        [a.get("agent") for a in rappeles] == ["contradicteur", "batisseur"],
        f"rangés : {[a.get('agent') for a in rappeles]}",
    )
    verifier(
        "critère 4 : le rappel remet chaque agent sur son modèle, et son rôle",
        len(rappeles) == 2
        and rappeles[0].get("fournisseur") == "acp"
        and rappeles[0].get("modele") == "claude"
        and rappeles[0].get("role") == "relire le changement"
        and rappeles[1].get("fournisseur") == "openai_compat"
        and rappeles[1].get("modele") == "qwen3",
        f"rangés : {rappeles}",
    )
    verifier(
        "critère 4 : le rappel ramène l'équipe sur le chantier qu'elle vise",
        session.get("chantier") == CARN,
        f"chantier de la session : {session.get('chantier')!r}",
    )
    verifier(
        "le fil s'ouvre sur le premier agent de l'équipe, avec son modèle",
        session.get("agent") == "contradicteur"
        and session.get("fournisseur") == "acp"
        and session.get("modele") == "claude",
        f"session : agent={session.get('agent')!r} "
        f"fournisseur={session.get('fournisseur')!r} modèle={session.get('modele')!r}",
    )

    # M3 (US-104) : une conversation par carnet — un rappel sur le carnet de
    # l'équipe amène à la conversation qui y est déjà ; chaque rappel qui doit
    # en ranger une neuve libère d'abord le carnet.
    def liberer():
        _, toutes = requete("GET", f"{base}/sessions", jeton)
        for s in toutes.get("sessions", []):
            if s.get("chantier") == CARN:
                requete("POST", f"{base}/sessions/{s['id']}/suppression", jeton, {})

    # rappeler deux fois : la même composition, celle du fichier
    liberer()
    code, session2 = requete("POST", f"{base}/sessions", jeton, {"equipe": "Revue de code"})
    verifier(
        "critère 4 : rappeler deux fois range exactement la même composition",
        code == 201 and (session2.get("equipe") or {}).get("agents") == rappeles,
        f"deuxième rappel : {(session2.get('equipe') or {}).get('agents')}",
    )

    # l'équipe fait foi : ce qui est enregistré est ce qui est rangé
    liberer()
    code, session3 = requete(
        "POST", f"{base}/sessions", jeton,
        {"equipe": "Revue de code", "agent": "assistant", "modele": "autre",
         "chantier": "PROJETS/inventé/carnets/faux.md"},
    )
    verifier(
        "l'équipe rangée est celle qu'on rappelle, pas ce qu'une requête propose",
        code == 201
        and session3.get("agent") == "contradicteur"
        and session3.get("chantier") == CARN,
        f"session : agent={session3.get('agent')!r} chantier={session3.get('chantier')!r}",
    )

    code, _ = requete("POST", f"{base}/sessions", jeton, {"equipe": "équipe inventée"})
    verifier(
        "une équipe qui n'est pas dans le coffre ne se rappelle pas (400)",
        code == 400,
        f"reçu {code}",
    )

    # --- une équipe qui nomme un agent absent du coffre ------------------
    # Constat de la relecture : le rappel d'une équipe ne vérifiait pas ses
    # agents. Une équipe enregistrée nommant un agent qui n'existe plus créait
    # une session 201, qui mourait plus loin **sans réponse HTTP** — l'écran ne
    # montrait rien et personne ne savait pourquoi. Le chemin manuel, lui,
    # vérifie l'agent. Rappeler une équipe doit refuser tout de suite, et dire
    # lequel des agents est en cause — c'est ce qu'il faut corriger, dans le
    # fichier.
    chemin_fantome = os.path.join(coffre, DOSSIER_EQUIPES, "avec-fantome.md")
    with open(chemin_fantome, "w", encoding="utf-8") as f:
        f.write(
            EQUIPE.format(carnet=CARN)
            .replace("nom: Revue de code", "nom: Équipe avec fantôme")
            .replace("batisseur | openai_compat | qwen3", "agent-fantome | openai_compat | qwen3")
        )

    _, sessions_avant = requete("GET", f"{base}/sessions", jeton)
    code, charge = requete("POST", f"{base}/sessions", jeton, {"equipe": "Équipe avec fantôme"})
    verifier(
        "un agent absent du coffre fait refuser le rappel (400), "
        "au lieu de créer une session qui meurt plus tard",
        code == 400,
        f"reçu {code} : {charge}",
    )
    verifier(
        "le refus nomme l'agent fautif, pour qu'on sache quoi corriger dans le fichier",
        "agent-fantome" in json.dumps(charge, ensure_ascii=False),
        f"réponse : {charge}",
    )
    _, sessions_apres = requete("GET", f"{base}/sessions", jeton)
    verifier(
        "un rappel refusé ne laisse aucune session derrière lui",
        len(sessions_apres.get("sessions", [])) == len(sessions_avant.get("sessions", [])),
        f"{len(sessions_avant.get('sessions', []))} session(s) avant, "
        f"{len(sessions_apres.get('sessions', []))} après",
    )
    os.remove(chemin_fantome)

    # --- deux fichiers d'équipe qui portent le même nom ------------------
    # Point « à discuter » de la relecture, tranché par l'humain. `resoudre`
    # renvoyait la première par ordre alphabétique de fichier : la seconde équipe
    # était **inatteignable**, et rien ne le disait — on rappelait une composition
    # en croyant en rappeler une autre, ce qui est pire qu'une erreur. Le coffre
    # est tenu à la main : un doublon de nom y est une faute de frappe, et le seul
    # service à lui rendre est de la **nommer**, pas de choisir en silence.
    chemin_doublon = os.path.join(coffre, DOSSIER_EQUIPES, "revue-de-code-bis.md")
    with open(chemin_doublon, "w", encoding="utf-8") as f:
        f.write(
            EQUIPE.format(carnet=CARN).replace(
                "  - contradicteur | acp | claude | relire le changement",
                # un agent qui **existe** : le seul motif de refus doit être
                # l'ambiguïté du nom, pas un agent manquant.
                "  - assistant | acp | claude | écrire la note et la relier",
            )
        )

    # D'abord le module, qui porte la règle : il rend les deux fichiers en cause.
    leve = None
    try:
        equipes.resoudre(coffre, "Revue de code")
    except equipes.EquipeAmbigue as exc:
        leve = exc
    verifier(
        "resoudre refuse un nom porté par deux fichiers, et rend les deux en cause",
        leve is not None
        and sorted(os.path.basename(f) for f in leve.fichiers)
        == ["revue-de-code-bis.md", "revue-de-code.md"],
        f"levé : {leve!r}",
    )

    _, sessions_avant_doublon = requete("GET", f"{base}/sessions", jeton)
    code, charge = requete("POST", f"{base}/sessions", jeton, {"equipe": "Revue de code"})
    verifier(
        "deux fichiers au même nom font refuser le rappel (400), au lieu de "
        "renvoyer en silence la première par ordre alphabétique",
        code == 400,
        f"reçu {code} : {charge}",
    )
    message = json.dumps(charge, ensure_ascii=False)
    verifier(
        "le refus nomme les deux fichiers en cause, pour qu'on sache lequel renommer",
        "revue-de-code.md" in message and "revue-de-code-bis.md" in message,
        f"réponse : {message}",
    )
    _, sessions_apres_doublon = requete("GET", f"{base}/sessions", jeton)
    verifier(
        "un rappel ambigu ne laisse aucune session derrière lui",
        len(sessions_apres_doublon.get("sessions", []))
        == len(sessions_avant_doublon.get("sessions", [])),
        f"{len(sessions_avant_doublon.get('sessions', []))} avant, "
        f"{len(sessions_apres_doublon.get('sessions', []))} après",
    )
    os.remove(chemin_doublon)

    # Le doublon parti, le même rappel repasse : c'est bien l'ambiguïté qui
    # bloquait, et non le nom lui-même.
    liberer()
    code, _ = requete("POST", f"{base}/sessions", jeton, {"equipe": "Revue de code"})
    verifier(
        "le doublon retiré, le même nom se rappelle de nouveau (201)",
        code == 201,
        f"reçu {code}",
    )

    # --- un agent qui disparaît du coffre avant le premier tour ----------
    # L'agent de la session n'est plus dans le coffre au moment où on parle. Le
    # client doit recevoir un 400 lisible — pas une connexion qui se ferme sans
    # réponse, ce qui est exactement ce que faisait une exception non attrapée.
    code, session_tard = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "claude"},
    )
    verifier(
        "une session ordinaire se crée, pour éprouver la disparition de son agent",
        code == 201, f"reçu {code} : {session_tard}",
    )
    chemin_agent = os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md")
    contenu_agent = open(chemin_agent, encoding="utf-8").read()
    os.remove(chemin_agent)
    try:
        code, charge = requete(
            "POST", f"{base}/sessions/{session_tard['id']}/tours", jeton,
            {"instruction": "bonjour"},
        )
    except Exception as exc:  # connexion fermée sans réponse : c'est le défaut visé
        code, charge = None, f"{type(exc).__name__} : {exc}"
    verifier(
        "un agent disparu du coffre rend un 400 lisible, "
        "pas une connexion coupée sans réponse",
        code == 400,
        f"reçu {code!r} : {charge}",
    )
    with open(chemin_agent, "w", encoding="utf-8") as f:
        f.write(contenu_agent)

    # --- l'interface ne touche pas au coffre ----------------------------
    apres = os.stat(chemin_equipe)
    verifier(
        "l'interface n'écrit jamais dans le coffre : le fichier d'équipe est intact",
        open(chemin_equipe, encoding="utf-8").read() == contenu_avant
        and apres.st_mtime_ns == avant.st_mtime_ns,
        f"mtime avant={avant.st_mtime_ns} après={apres.st_mtime_ns}",
    )

    # Le contrôle le plus direct : la route qui écrirait une équipe n'existe pas.
    code, _ = requete("POST", f"{base}/equipes", jeton, {"nom": "équipe inventée"})
    verifier(
        "aucune route n'écrit d'équipe : POST /equipes n'existe pas (404)",
        code == 404,
        f"reçu {code}",
    )

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from page_source import lire_page
    page = lire_page()
    verifier(
        # Remplace « aucun <form> » : la page d'appairage (DESIGN §1 bis, étape 4,
        # 2026-12-09) porte le seul formulaire, celui où l'on colle un lien
        # d'appairage ; aucun autre, et rien pour créer une équipe.
        "aucun formulaire de création dans la page : le seul est celui de l'appairage",
        page.lower().count("<form") == 1 and '<form id="form-appairage"' in page,
        "un seul <form>, form-appairage, dans obsia_ui/static/app.html",
    )
    verifier(
        "la page rappelle les équipes du coffre (GET /equipes)",
        "/equipes" in page,
        "GET /equipes présent dans obsia_ui/static/app.html",
    )
    verifier(
        "critère 4 : l'écran montre l'équipe rappelée, il ne fait pas que la recevoir",
        "rendreComposition" in page and "Équipe rappelée" in page,
        "obsia_ui/static/app.html rend la composition portée par la session",
    )
    # Un rappel refusé doit se **dire**. Le serveur rend 400 et la raison ; si
    # l'écran l'avalait, on cliquerait sans rien comprendre en croyant l'équipe
    # rappelée — le silence est pire qu'une erreur. Le panneau reste ouvert,
    # pour qu'on corrige le fichier et qu'on réessaie.
    #
    # Depuis la tranche « un refus se dit à l'écran » (2026-10-16), le rappel
    # d'équipe n'a plus de zone de refus à lui : il passe par la zone commune,
    # la même que **tous** les autres gestes (dix, tels que le harnais les
    # relève dans la page — le compte n'est pas ici, il se lit dans
    # `tests/test_refus_http.py`). La vérification ci-dessous dit donc ce qui
    # est local à cette phase — la page porte ce mécanisme — et le comportement
    # lui-même (le refus affiché, le panneau qui reste ouvert, le champ
    # d'instruction qui survit) est éprouvé en **exécutant la page** :
    # `tests/test_refus_http.py`. L'intention n'a pas bougé, la preuve est plus
    # forte, et l'ancienne chaîne ne survivait pas au fait qu'il n'y a plus qu'un
    # seul endroit où un refus s'annonce.
    verifier(
        "un rappel refusé s'affiche à l'écran, avec la raison venue du serveur",
        'id="refus"' in page and "annoncerRefus" in page,
        "obsia_ui/static/app.html porte la zone de refus commune ; "
        "le comportement est éprouvé par tests/test_refus_http.py",
    )

    # --- critère 5 : l'interface disparaît, les équipes restent ---------
    # On efface tout ce que l'interface garde sur l'appareil — c'est ce qu'on
    # perd en la supprimant — puis on relit : si les équipes étaient de son côté,
    # elles auraient disparu avec elle.
    shutil.rmtree(data_locale, ignore_errors=True)
    relues = equipes.lister_equipes(coffre)
    verifier(
        "critère 5 : les équipes survivent à la disparition de l'interface",
        [e.nom for e in relues] == ["Revue de code"],
        f"relues après effacement des données locales : {[e.nom for e in relues]}",
    )

    # --- critère 8 : le coffre reste lisible à la main ------------------
    brut = open(chemin_equipe, encoding="utf-8").read()
    verifier(
        "critère 8 : une équipe se lit et se corrige à la main, sans l'interface",
        brut.startswith("---")
        and "nom: Revue de code" in brut
        and "contradicteur | acp | claude | relire le changement" in brut,
        "le fichier est du Markdown à frontmatter, lisible tel quel",
    )

    print()
    if ECHECS:
        print(f"ÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("Tous les critères de la phase 8 sont vérifiés.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
