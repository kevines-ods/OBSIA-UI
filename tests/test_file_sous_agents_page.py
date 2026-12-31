"""T2 — la file des sous-agents, rejouée dans le harnais de page.

Depuis que l'appel ne bloque plus (T2), un sous-agent peut finir **après** son
tour : son compte rendu doit s'afficher quand même. Et une carte en file doit
dire **son rang** — sans quoi une attente longue se lirait comme une panne.

Ce que cette suite prouve, et pas seulement affirme :

  1. une carte « en file » dit son rang (« 2e dans la file ») ;
  2. et elle nomme la tâche qui attend ;
  3. un sous-agent qui finit après son tour affiche quand même son compte rendu.

Usage : python3 tests/test_file_sous_agents_page.py
"""

import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
SCENARIO = "file des sous-agents"
#: P5 (US-129) : le même harnais, déjà rejoué ici, porte le scénario voisin.
SCENARIO_RELECTURE = "relecture d'une PR"
ATTENDUS_RELECTURE = 6
#: Réveil général (US-138) : de même pour la carte d'une commande longue.
SCENARIO_COMMANDE = "commande longue"
ATTENDUS_COMMANDE = 12
ATTENDUS = [
    "une carte en file dit son rang",
    "et elle nomme la tâche qui attend",
    "un sous-agent qui finit après son tour affiche quand même son compte rendu",
]


ECHECS = []


def verifier(libelle, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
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
        f"{len(du_scenario)} vérification(s) trouvée(s) : {sortie.stderr.strip()[-200:]}",
    )
    tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
    reussies = {v["nom"] for v in du_scenario if v.get("ok")}
    for nom in ATTENDUS:
        verifier(nom, nom in reussies, " ; ".join(tombees))

    for scenario, attendus in ((SCENARIO_RELECTURE, ATTENDUS_RELECTURE), (SCENARIO_COMMANDE, ATTENDUS_COMMANDE)):
        trouvees = [v for v in rapport.get("verifications", []) if v.get("scenario") == scenario]
        verifier(f"le harnais rejoue le scénario « {scenario} »", len(trouvees) == attendus,
                 f"{len(trouvees)} vérification(s) trouvée(s)")
        for v in trouvees:
            verifier(v["nom"], bool(v.get("ok")), str(v.get("detail", "")))

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}).")
        return 1
    print("\nT2 — la file des sous-agents : tout passe.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
