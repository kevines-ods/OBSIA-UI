"""Phase 17 — les deux modes (US-35, US-36, critères 3 et 15).

Ce que cette suite prouve, et qu'aucune relecture du code ne prouverait :

  1. **La bascule ne perd rien** (critère 15) : un seul geste change le décor,
     et la session, le fil et l'agent restent exactement ceux d'avant — aucun
     appel réseau, aucun rechargement, aucun tour rejoué.
  2. **On rouvre dans le mode quitté et le fil avec** (US-36) : le mode et
     l'identifiant du fil sont rangés sur l'appareil, et une réouverture rend le
     fil mémorisé, **pas** le premier de la liste. C'est le seul cas qui
     distingue vraiment les deux.
  3. **Le mode simple ne choisit pas de chantier et ne le nomme jamais**
     (US-35) : la ligne du chantier n'est pas rendue du tout, et un premier fil
     part du coffre sur `assistant`, sans chantier — le serveur le confirme.
  4. **La largeur ne déborde plus à 390 px.** Le débordement mesuré le
     2026-10-17 (554 px de contenu pour 390 de vue) venait de la rangée en
     style en ligne de la barre supérieure, qui ne se repliait pas, et de la
     colonne de `main` qui prenait son `min-content`. La preuve **de
     comportement** est la mesure au navigateur, consignée dans le carnet ;
     ce que cette suite garde, c'est que les deux règles qui la portent ne
     disparaissent pas en silence, et que le style en ligne ne revient pas.

`node` est requis, et son absence **échoue** au lieu d'être sautée : un contrôle
qui se saute se lit comme un vert.

Bibliothèque standard seule, comme le reste du dépôt.

Usage : python3 tests/test_phase17_modes.py
"""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Le scénario du harnais qui porte ce que ce fichier exige de la page rejouée.
SCENARIO = "les deux modes"

AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 17.
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def lire_page():
    with open(PAGE, encoding="utf-8") as fichier:
        return fichier.read()


# --------------------------------------------------------------------------
# 1. La page rejouée : le harnais porte les trois premiers points.
# --------------------------------------------------------------------------
def controler_la_page():
    try:
        proc = subprocess.run(
            ["node", HARNAIS, PAGE], capture_output=True, text=True, timeout=180, cwd=RACINE
        )
    except FileNotFoundError:
        verifier("le harnais peut tourner", False, "`node` est introuvable")
        return
    if proc.returncode != 0:
        verifier(
            "le harnais exécute la page",
            False,
            f"node a rendu {proc.returncode} : {proc.stderr.strip()[:800]}",
        )
        return
    try:
        rapport = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        verifier("le harnais rend un rapport lisible", False, f"{exc} — sortie : {proc.stdout[:400]}")
        return

    verifier(
        "le scénario des deux modes est bien dans le harnais",
        SCENARIO in rapport["scenarios"],
        f"scénarios rejoués : {len(rapport['scenarios'])}",
    )
    siennes = [v for v in rapport["verifications"] if v["scenario"] == SCENARIO]
    verifier(
        "le harnais a bien rejoué la page pour ce scénario",
        len(siennes) >= 12,
        f"{len(siennes)} vérification(s)",
    )
    for v in siennes:
        verifier(v["nom"], v["ok"], v["detail"])


# --------------------------------------------------------------------------
# 2. La largeur : les deux règles qui empêchent le débordement, et le style en
#    ligne qui l'avait causé. C'est un garde-fou, pas une mesure — la mesure est
#    au carnet, faite dans le navigateur à 390 px.
# --------------------------------------------------------------------------
def controler_la_largeur(html):
    verifier(
        "la colonne de `main` est bornée, pas laissée au `min-content`",
        re.search(r"main\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)", html) is not None,
        "aucune règle `grid-template-columns: minmax(0, 1fr)` sur `main`",
    )
    verifier(
        "la rangée d'actions de la barre supérieure se replie",
        re.search(r"\.topbar-actions\s*\{[^}]*flex-wrap:\s*wrap", html) is not None,
        "aucune règle `flex-wrap: wrap` sur `.topbar-actions`",
    )
    # Ce qu'on garde est la **cause** du débordement : la rangée de boutons de la
    # barre supérieure portait son `display:flex` en style en ligne, hors de
    # portée de toute requête média, et `nowrap` implicite. On ne reproche pas
    # aux autres panneaux leur style en ligne (celui de `#chantiers` se replie
    # déjà) : c'est cette rangée seule que la dette nomme.
    verifier(
        "la barre supérieure n'a plus de style en ligne",
        '<div class="topbar-actions">' in html,
        "la rangée d'actions porte encore des attributs (dont un style en ligne)",
    )
    verifier(
        "la rangée d'actions porte bien sa classe",
        'class="topbar-actions"' in html,
        "la classe `topbar-actions` est absente du balisage",
    )


# --------------------------------------------------------------------------
# 3. La bascule, dans la barre d'état : deux options, et l'état vrai porté par
#    `aria-pressed` — ce que lit le CSS et ce qu'annonce un lecteur d'écran.
# --------------------------------------------------------------------------
def controler_la_bascule(html):
    # Depuis la phase 19 (retour n°11), la bascule vit dans la section
    # « Contexte » de Configuration, atteignable dans les deux modes.
    section = html.split('<div id="contexte"', 1)[-1].split("</div>\n  </div>", 1)[0] if '<div id="contexte"' in html else ""
    verifier(
        "la bascule vit dans la section Contexte",
        'id="mode-complet"' in section and 'id="mode-simple"' in section,
        "les deux options sont absentes de la section Contexte",
    )
    verifier(
        "la bascule offre exactement les deux modes",
        re.search(r'id="mode-complet"[^>]*aria-pressed="(true|false)"', html) is not None
        and re.search(r'id="mode-simple"[^>]*aria-pressed="(true|false)"', html) is not None,
        "l'état des deux options n'est pas annoncé au premier rendu",
    )
    verifier(
        "en mode simple, la liste des sessions et les chantiers sont masqués",
        all(
            re.search(r'body\[data-mode="simple"\][^{]*#%s' % ident, html) is not None
            for ident in ("selecteur-sessions", "bouton-chantiers", "chantiers", "bouton-equipes")
        ),
        "une commande du décor reste visible en mode simple",
    )


# --------------------------------------------------------------------------
# 4. Le serveur : un premier fil en mode simple part du coffre, sur
#    `assistant`, sans chantier (US-35). C'est le serveur qui le dit, pas la page.
# --------------------------------------------------------------------------
def config_de(**remplacements):
    from obsia_ui import config

    # Un coffre minimal : le serveur refuse de créer un fil si l'index d'agents
    # n'existe pas, et c'est bien ainsi — le test doit ressembler au vrai coffre.
    coffre = tempfile.mkdtemp(prefix="obsia-modes-coffre-")
    dossier_agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as fichier:
        fichier.write(AGENT_MD)

    base = {
        "OBSIA_UI_TOKEN": "jeton-modes",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_DATA": tempfile.mkdtemp(prefix="obsia-modes-donnees-"),
    }
    base.update(remplacements)
    anciens = {cle: os.environ.get(cle) for cle in base}
    os.environ.update({cle: str(valeur) for cle, valeur in base.items()})
    try:
        return config.charger()
    finally:
        for cle, valeur in anciens.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur


def requete(port, methode, chemin, corps=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    entetes = {"Content-Type": "application/json"} if corps is not None else {}
    conn.request(methode, f"{chemin}?token=jeton-modes", body=corps, headers=entetes)
    reponse = conn.getresponse()
    lu = reponse.read()
    statut = reponse.status
    conn.close()
    try:
        return statut, json.loads(lu.decode("utf-8")) if lu else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return statut, {"_brut": lu.decode("utf-8", "replace")}


def controler_le_serveur():
    from obsia_ui import server

    cfg = config_de()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    try:
        statut, session = requete(port, "POST", "/sessions", json.dumps({}).encode("utf-8"))
        verifier(
            "un fil sans choix part du coffre sur `assistant`",
            statut == 201 and session.get("agent") == "assistant",
            f"{statut} {session.get('agent')!r}",
        )
        verifier(
            "et il n'a pas de chantier",
            not session.get("chantier"),
            f"chantier={session.get('chantier')!r}",
        )
        statut, charge = requete(port, "GET", f"/sessions/{session.get('id')}")
        verifier(
            "le fil neuf se relit, tours vides",
            statut == 200 and charge.get("tours") == [],
            f"{statut} tours={charge.get('tours')!r}",
        )
    finally:
        srv.shutdown()
        srv.server_close()


def main():
    html = lire_page()
    controler_la_page()
    controler_la_largeur(html)
    controler_la_bascule(html)
    controler_le_serveur()

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nPhase 17 : tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
