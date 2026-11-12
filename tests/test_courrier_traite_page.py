"""T3b — la carte du courrier reçu et le geste « Traiter », rejoués dans la page.

Le harnais rejoue `static/app.html` sans réseau. Ce que cette suite prouve, et
pas seulement affirme :

  1. la carte nomme le message reçu ;
  2. elle propose « Traiter » — un seul bouton pour ce message ;
  3. elle dit où le message ira, sans faire semblant d'y être déjà ;
  4. elle ne fait pas de panneau du courrier (Q4 tient) ;
  5. le clic part sur sa propre route, une seule fois ;
  6. il ne porte que le tour et le nom : la page n'écrit rien ;
  7. après le geste, la carte dit « Traité » et ne repropose plus le bouton.

La marque et le rangement sont la loi du serveur : c'est
`tests/test_courrier_traite.py` qui les éprouve.

Usage : python3 tests/test_courrier_traite_page.py
"""

import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
SCENARIO = "courrier traité"
ATTENDUS = [
    "la carte du message reçu nomme le message",
    "elle propose « Traiter », un seul bouton pour ce message",
    "elle dit où le message ira, sans faire semblant d'y être déjà",
    "et elle ne fait pas de panneau du courrier (Q4 tient)",
    "le clic « Traiter » part sur sa propre route, et une fois",
    "et il ne porte que le tour et le nom — la page ne décide rien",
    "après le geste, la carte dit « Traité » et ne repropose plus le bouton",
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

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}).")
        return 1
    print("\nT3b — la carte du courrier reçu : tout passe.")
    return 0

if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
