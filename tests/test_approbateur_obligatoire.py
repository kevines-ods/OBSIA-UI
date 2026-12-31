"""Le fichier qui désigne l'approbateur obligatoire de chaque pull request.

GitHub lit `.github/CODEOWNERS` avant tout autre emplacement, et **la dernière
ligne qui correspond l'emporte** : une ligne ajoutée plus bas, même sans
propriétaire, retirerait un dossier à l'approbation. D'où une seule règle, pour
tout le dépôt, et ce contrôle qui refuse toute autre ligne active.

Le fichier ne bloque rien seul : il faut aussi, sur GitHub, exiger
l'approbation du propriétaire du code dans la règle de `main`.
"""
import os
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

with open(os.path.join(RACINE, ".github", "CODEOWNERS"), encoding="utf-8") as f:
    actives = [ligne.split() for ligne in f
               if ligne.strip() and not ligne.lstrip().startswith("#")]

ECHECS = []
if actives != [["*", "@kevines-ods"]]:
    ECHECS.append(f"une seule règle attendue, `* @kevines-ods` ; lu : {actives}")

if __name__ == "__main__":
    for faute in ECHECS:
        print(f"[ÉCHEC] {faute}")
    if not ECHECS:
        print("[OK ] tout le dépôt demande l'approbation de @kevines-ods")
    sys.exit(1 if ECHECS else 0)
