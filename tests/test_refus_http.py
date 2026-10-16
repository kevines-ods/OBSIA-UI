#!/usr/bin/env python3
"""Un refus du serveur se dit à l'écran — sur **tous** les chemins.

Ce fichier n'appartient à aucune phase du plan : il répare un défaut dans du code
que le plan déclare déjà livré (`docs/PLAN.md`, phase 1 : « un modèle injoignable
produit un message distinct nommant le modèle en cause » et « l'absence de session
active affiche l'état vide prévu »). Voir le carnet
`2026-10-16-OBSIA-UI-refus-http.md` du coffre.

Ce que ce fichier prouve :

  * un statut HTTP non-2xx ne peut plus passer pour un résultat. `appel` lève, et
    le corps d'un refus n'est **jamais** traité comme une réponse ;
  * **on ne perd plus ce qu'on a tapé** : le champ d'instruction ne se vide qu'après
    un envoi accepté — le scénario rapporté (agent disparu, tour refusé en 400) est
    rejoué tel quel, et l'instruction survit au refus ;
  * la raison du refus **atteint l'écran**, pour **chaque geste** de l'interface —
    y compris les dix gestes simulés ici un par un, serveur qui refuse ;
  * « Aucune session en cours » ne sert plus à deux situations différentes : elle
    ne s'affiche que lorsqu'il n'y a réellement aucune session ;
  * un réseau injoignable se dit, et n'est pas confondu avec « aucune session ».

Comment : la page **réellement servie** est exécutée sous `node`
(`tests/harnais_refus_http.mjs`), son `<script>` extrait du fichier, dans un DOM
simulé et avec un `fetch` simulé. Rien n'est recopié de `app.html` : si la page
change, le test suit — et s'il tombe, c'est la page qui a changé de comportement.

Ce que ce fichier ne prouve **pas**, et qui est dit ici plutôt que sous-entendu :

  * que le refus est *joli*, lisible pour un lecteur d'écran ou visible sans
    couleur : le CSS n'est pas évalué ici, et une capture d'écran ne se rejoue pas.
    C'est la démonstration dans Chromium qui le montre, sur le vrai serveur ;
  * qu'aucun chemin ne lève d'exception inattendue **en dehors** des gestes listés.
    La liste est confrontée à celle que la page porte réellement, pour qu'un geste
    ajouté demain se voie — mais un appel `appel(...)` posé dans une fonction que
    personne n'appelle n'est vu par personne.

`node` est requis, et son absence **échoue** au lieu d'être sautée : un contrôle
qui se saute se lit comme un vert, et ce test est le seul qui regarde l'écran.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_refus_http.mjs")

#: Les gestes de l'interface, tels que la page les porte. Cette liste est
#: confrontée à celle que le harnais relève **dans la page réelle** : un geste
#: ajouté sans être ajouté ici fait tomber le test au lieu de passer inaperçu.
GESTES_ATTENDUS = [
    "bouton-appairer:click",
    "bouton-chantiers:click",
    "bouton-creer:click",
    "bouton-equipes:click",
    "bouton-lancer:click",
    "bouton-nouvelle:click",
    "chantiers:click",
    "equipes:click",
    "selecteur-sessions:change",
    "tache:click",
]

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def main() -> int:
    page = open(PAGE, encoding="utf-8").read()

    # --- la zone de refus vit dans la page, pas dans le panneau -------------
    # `rendreTache` remplace `#tache` entièrement : un refus écrit là-dedans
    # disparaîtrait au premier rendu, c'est-à-dire avant d'avoir été lu.
    i_refus = page.find('id="refus"')
    i_tache = page.find('id="tache"')
    verifier(
        "la zone de refus est écrite dans la page, hors du panneau que `rendreTache` remplace",
        i_refus != -1 and i_tache != -1 and i_refus < i_tache and "<div id=\"tache\"></div>" in page,
        f"#refus à l'index {i_refus}, #tache à l'index {i_tache}, #tache vide dans la source",
    )
    verifier(
        "il n'y a qu'un seul endroit où un refus s'annonce",
        'id="refus-equipe"' not in page,
        "aucune zone de refus propre à un panneau : le même mécanisme sert tous les gestes",
    )

    # --- la page réellement servie est exécutée ----------------------------
    node = shutil.which("node")
    if node is None:
        verifier("node est présent pour exécuter la page", False, "node introuvable : `node --version` doit répondre")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    proc = subprocess.run(
        [node, HARNAIS, PAGE], capture_output=True, text=True, timeout=180, cwd=RACINE,
    )
    if proc.returncode != 0:
        verifier("le harnais exécute la page", False, f"node a rendu {proc.returncode} : {proc.stderr.strip()[:800]}")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    try:
        rapport = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        verifier("le harnais rend un rapport lisible", False, f"{exc} — sortie : {proc.stdout[:400]}")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    verifier(
        "la liste des gestes éprouvés est celle que la page porte",
        rapport["gestes"] == GESTES_ATTENDUS,
        f"relevés : {', '.join(rapport['gestes'])}",
    )
    verifier(
        "le harnais a bien rejoué la page",
        len(rapport["verifications"]) >= 20,
        f"{len(rapport['verifications'])} vérifications rapportées",
    )

    for v in rapport["verifications"]:
        verifier(v["nom"], v["ok"], v["detail"])

    print()
    if ECHECS:
        print(f"ÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("Un refus du serveur se dit à l'écran, sur tous les chemins éprouvés.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
