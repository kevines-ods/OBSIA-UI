"""T3 de la carte réseau — la carte rejouée dans la page servie.

Le harnais rejoue `static/app.html` sans réseau. Ce que cette suite prouve :

  1. la carte nomme destination, pont et outil, avec ses deux boutons ;
  2. le clic ne porte que le tour, la carte et le mot ;
  3. après l'accord, elle dit « autorisée une fois » et perd ses boutons ;
  4. un 409 « expirée » relit quand même : la carte dit « expirée » (D5) ;
  5. T4 : la carte d'un sous-agent se nomme « le sous-agent <nom> demande hôte:port ».

La loi (accord, expiration) est celle du serveur : `tests/test_carte_reseau.py`.

Usage : python3 tests/test_carte_reseau_page.py
"""

import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
SCENARIO = "carte réseau"
ATTENDUS = [
    "la carte réseau nomme la destination, le pont et l'outil",
    "la carte d'un sous-agent dit « le sous-agent <nom> demande hôte:port »",
    "elle propose « Autoriser une fois » et « Refuser » pour chaque carte",
    "le clic part sur sa route, avec le tour, la carte et le mot seulement",
    "après l'accord, la carte dit « autorisée une fois » sans bouton",
    "un 409 « expirée » relit quand même : la carte dit « expirée » sans bouton",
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
    print("\nT3 — la carte réseau dans la page : tout passe.")
    return 0

if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
