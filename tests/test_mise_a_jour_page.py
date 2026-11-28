"""Tranche U1 — la section « Mise à jour », rejouée dans la page.

Le harnais rejoue `static/app.html` sans réseau (`tests/harnais_page.mjs`,
scénario « mise à jour »). Ce que cette suite prouve :

  1. le menu Configuration porte l'entrée « Mise à jour », qui lit l'état ;
  2. la section nomme le clone et le commit en service ;
  3. elle dit « version locale modifiée » et « redémarrage nécessaire » ;
  4. la disponibilité, et un contrôle jamais fait ;
  5. les fusions : numéro et titre échappé, ou le sujet tel quel ;
  6. pas d'autres gestes que le mode, Mettre à jour (U3) et Redémarrer (U2) ;
  7. les refus nommés se disent en clair.

La lecture de Git est la loi du serveur : `tests/test_mise_a_jour.py`
l'éprouve sur de vrais dépôts.

Usage : python3 tests/test_mise_a_jour_page.py
"""

import json
import os
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
SCENARIO = "mise à jour"
ATTENDUS = [
    "le menu Configuration porte l'entrée « Mise à jour »",
    "l'entrée lit l'état sur le serveur",
    "le clone est nommé, avec son chemin",
    "le commit en service est montré",
    "« version locale modifiée » est dit",
    "« redémarrage nécessaire » est dit",
    "la disponibilité dit le nombre de commits et un contrôle jamais fait",
    "une fusion de PR montre son numéro et son titre, échappé",
    "une fusion sans numéro montre son sujet tel quel",
    "la section n'offre que ses gestes : le mode, Mettre à jour, Redémarrer",
    "un refus nommé se dit en clair",
    "une branche sans suivi se dit, le reste reste lisible",
    "des fusions illisibles se disent, jamais « 0 dernières fusions »",
    "une lecture interrompue dit sa limite",
    "un arbre et un commit non lus se disent « non lus », jamais « modifiée » ni « redémarrage »",
    "un seul en-tête de panneau : les fusions ont un sous-titre de section",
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
