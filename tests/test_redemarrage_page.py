"""Tranche U2 — le bouton Redémarrer, rejoué dans la page.

Le harnais rejoue `static/app.html` sans réseau (`tests/harnais_page.mjs`,
scénario « redémarrer »). Ce que cette suite prouve :

  1. le bouton est offert quand une voie existe, et la voie est dite ;
  2. le clic part en POST, la confirmation dans le corps (le serveur la revérifie) ;
  3. pendant la coupure, la page dit « Redémarrage… » ;
  4. elle se reconnecte, puis réaffiche la section ;
  5. sans voie, le bouton est grisé et la raison dite en clair ;
  6. sans dépôt Git, la section n'offre que le redémarrage.

La détection et la garde sont la loi du serveur : `tests/test_redemarrage.py`.

Usage : python3 tests/test_redemarrage_page.py
"""

import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
SCENARIO = "redémarrer"
ATTENDUS = [
    "le bouton Redémarrer est offert quand une voie existe, avec la voie",
    "le clic part en POST, avec la confirmation dans le corps",
    "pendant la coupure, la page dit « Redémarrage… »",
    "elle se reconnecte, puis réaffiche la section",
    "sans voie, le bouton est grisé et la raison dite en clair",
    "sans dépôt Git, la section n'offre que le redémarrage",
    "un lanceur en échec : la raison est dite, sans essais à n'en plus finir",
    "une unité étrangère : bouton grisé, la raison dite",
]
ECHECS = []


def verifier(libelle, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}"
          + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(libelle)


def main() -> int:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if not node:
        return 1
    sortie = subprocess.run(
        [node, os.path.join(ICI, "harnais_page.mjs"), PAGE],
        capture_output=True, text=True, timeout=180, cwd=RACINE,
    )
    brut = sortie.stdout
    debut = brut.find("{")
    rapport = json.loads(brut[debut:]) if debut >= 0 else {}
    du_scenario = [v for v in rapport.get("verifications", []) if v.get("scenario") == SCENARIO]
    verifier(
        f"le harnais rejoue le scénario « {SCENARIO} »",
        len(du_scenario) >= len(ATTENDUS),
        f"{len(du_scenario)} vérification(s) trouvée(s) : {sortie.stderr.strip()[-300:]}",
    )
    tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
    reussies = {v["nom"] for v in du_scenario if v.get("ok")}
    for nom in ATTENDUS:
        verifier(nom, nom in reussies, " ; ".join(tombees))
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else (issue or 0))
