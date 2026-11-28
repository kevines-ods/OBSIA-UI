"""Tranche U3 — le mode et « Mettre à jour », rejoués dans la page.

Le harnais rejoue `static/app.html` sans réseau (`tests/harnais_page.mjs`,
scénario « mettre à jour ») : le mode actuel et l'autre offert, le POST et sa
confirmation, la restauration affichée, « Mettre à jour », « demande
enregistrée, en attente », puis la ligne de trace qui porte son identifiant ;
les gestes grisés avec leur raison. La loi est celle du serveur et du
déployeur : `tests/test_mise_a_jour_deploiement.py`,
`tests/test_deploiement_demande.py`.

Usage : python3 tests/test_mettre_a_jour_page.py
"""

import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
SCENARIO = "mettre à jour"
ATTENDUS = [
    "le mode actuel est dit, et seul l'autre mode est offert",
    "changer de mode part en POST, la confirmation et le mode dans le corps",
    "après le changement, la commande de restauration est affichée",
    "Mettre à jour part en POST, avec sa confirmation",
    "l'écran dit « demande enregistrée, en attente » pendant le suivi",
    "puis il affiche la ligne de trace qui porte son identifiant — un retour arrière compris",
    "après le verdict, la section se relit (le commit servi) et le verdict reste affiché",
    "sans timer, les deux gestes sont grisés, et la raison est dite",
    "une raison qui se règle en réinstallant le timer affiche la commande",
    "le suivi d'une demande dure au moins 15 min (plus qu'un passage du timer)",
    "au-delà, l'écran dit que le verdict s'affichera à la prochaine ouverture",
    "un secret non migré grise le mode seul, et dit de le migrer",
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
