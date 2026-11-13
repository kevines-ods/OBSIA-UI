"""Tranche 1bis — les deux GET /disposition ne se croisent plus (gardés).

Au démarrage et au rechargement, la page lance DEUX chargements : le défaut
global (`chargerDisposition`, appelé au script) et la copie propre de la
conversation ouverte (`chargerDispositionPourSession`, appelé de chaque
relecture — dont la sienne retombe sur le global sans conversation). Rien ne
rendait caduque le premier Quand le second était parti : la réponse revenue en
retour écrasait l'état déjà appliqué, bouton coché compris — c'est le défaut
qu'épingle `test_menu_apparence_page.py` (critères 5 et 11), une passe sur
trois sous `--traceur`.

Ce fichier exige du scénario « course des deux dispositions » du harnais
(`tests/harnais_page.mjs`) qu'il produise la divergence **de façon
déterministe** — réponse globale retenue en vol, copie propre rendue aussitôt,
réponse globale relibérée après — et non en espérant un timing :

- la copie propre de la conversation s'affiche pendant que la réponse globale
  dort : le chargement le plus récent a bien été appliqué ;
- la réponse globale, revenue après, s'applique dans une page qui a déjà
  chargé la copie : elle doit être jetée — ni application, ni marquage ;
- au démarrage, un seul chargement global même quand une conversation s'ouvre
  aussitôt : le chargement de la conversation en est un autre, pas une relance
  du global.

Rouge sur `main` avant le correctif : le bouton coché bascule vers la
disposition globale périmée quand sa réponse revient.

`node` est requis, et son absence **échoue** au lieu d'être sautée.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Les critères que le scénario doit porter, par leur nom exact : vider un
#: critère de sa vérification ne passe pas, un critère renommé non plus.
ATTENDUS = [
    "la copie propre de la conversation s'affiche pendant que la réponse globale dort",
    "la réponse globale, revenue après, ne l'écrase plus",
    "au démarrage, un seul chargement global même quand une conversation s'ouvre aussitôt",
]

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def main() -> int:
    node = shutil.which("node")
    if node is None:
        verifier("node est présent pour exécuter la page", False, "node introuvable : `node --version` doit répondre")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    proc = subprocess.run([node, HARNAIS, PAGE], capture_output=True, text=True, timeout=180, cwd=RACINE)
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

    siennes = [v for v in rapport["verifications"] if v["scenario"] == "course des deux dispositions"]
    verifier(
        "le harnais a rejoué le scénario « course des deux dispositions »",
        len(siennes) >= len(ATTENDUS),
        f"{len(siennes)} vérification(s), {len(ATTENDUS)} attendue(s)",
    )
    for v in siennes:
        verifier(f"course des deux dispositions — {v['nom']}", v["ok"], v["detail"])

    for attendu in ATTENDUS:
        present = any(v["nom"] == attendu for v in siennes)
        verifier(
            f"le scénario porte son critère « {attendu} »",
            present,
            "critère absent du scénario" if not present else "",
        )

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nCourse des deux dispositions : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
