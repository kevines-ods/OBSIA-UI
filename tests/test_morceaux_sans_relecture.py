"""Tranche 1 du 2026-11-12 — le direct n'attend plus la relecture complète.

Chaque fragment de réponse (`{"type":"reponse","morceau":…}`) et de raisonnement
était traité comme n'importe quel événement du flux : la page relisait **toute**
la conversation (`GET /sessions/<id>`) puis redessinait tous les tours. Le serveur
pousse pourtant le fragment lui-même — le relire pour l'apprendre, c'est échanger
l'état entier de la conversation **par fragment**.

Ce que ce fichier exige du scénario « morceaux sans relecture » du harnais
(`tests/harnais_page.mjs`), critère par critère :

- la réponse s'affiche morceau après morceau, **pendant** le direct ;
- aucun `GET /sessions/<id>` et aucun octet de relecture pendant le direct :
  la mesure compte les lectures et les octets entre l'ouverture et la fin du
  fragment — c'est la preuve avant/après de la tranche ;
- la fin du tour (`tour_termine`) relit la conversation — la présence des
  agents, le niveau et l'usage restent relus quand ils peuvent avoir bougé ;
- le filet se range à la fin du tour (le scénario « filet pendant un tour »
  couvre déjà l'armement) ;
- un fragment sans tour en cours replie sur la relecture complète : le tour
  déjà terminé, la conversation changée ou l'état jamais relu ne font pas
  perdre le fragment.

Rouge sur `main` avant le correctif : chaque fragment y déclenche un `GET`, donc
« sans une seule relecture » échoue (7 lectures contre 1 attendues).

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

#: Les critères que chaque scénario doit porter, par leur nom exact : vider un
#: critère de sa vérification ne passe pas, un critère renommé non plus. Le
#: second scénario est la course du filet sur un morceau (suite de la tranche,
#: relecture adverse, axe 1) : une relecture partie avant un morceau et
#: revenue après ne doit pas écraser le fragment déjà affiché.
ATTENDUS = {
    "morceaux sans relecture": [
        "la réponse s'affiche morceau après morceau",
        "les morceaux du direct s'affichent sans une seule relecture",
        "les morceaux n'échangent aucun octet de relecture",
        "la fin du tour relit la conversation",
        "le filet se range à la fin du tour",
        "un morceau sans tour en cours replie sur la relecture",
    ],
    "course du filet sur un morceau": [
        "la relecture du filet est retenue en route",
        "le fragment du direct s'affiche pendant qu'elle dort",
        "la relecture lente, revenue après le fragment, ne l'écrase plus",
    ],
}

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

    for scenario, attendus in ATTENDUS.items():
        siennes = [v for v in rapport["verifications"] if v["scenario"] == scenario]
        verifier(
            f"le harnais a rejoué le scénario « {scenario} »",
            len(siennes) >= len(attendus),
            f"{len(siennes)} vérification(s), {len(attendus)} attendue(s)",
        )
        for v in siennes:
            verifier(f"{scenario} — {v['nom']}", v["ok"], v["detail"])
        for attendu in attendus:
            present = any(v["nom"] == attendu for v in siennes)
            verifier(
                f"le scénario « {scenario} » porte son critère « {attendu} »",
                present,
                "critère absent du scénario" if not present else "",
            )

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nMorceaux du direct sans relecture : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
