"""Aucune suite n'est oubliée par la CI (analyse extérieure du 2026-10-29, P3).

`.github/workflows/verifier.yml` appelle les suites une par une, dans un ordre
commenté. Une suite ajoutée et oubliée dans cette liste ne tournerait jamais,
et rien ne le dirait : ce contrôle le dit.

  1. chaque `tests/test_*.py` est appelé par le workflow ;
  2. chaque `tests/*.mjs` est utilisé par une suite, par le workflow ou par un
     autre `.mjs` — sauf les outils hors suite, nommés ci-dessous avec leur
     raison.
"""
import glob
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)

#: Des outils, pas des épreuves : ils ne tournent pas en continu.
HORS_SUITE = {
    "captures_coque.mjs": "régénère les captures de docs/design/ ; lancé à la main",
}


def lire(chemin: str) -> str:
    """Le fichier sans ses commentaires de ligne : une suite commentée ou
    seulement citée en commentaire ne tourne pas, elle ne compte pas."""
    marque = "//" if chemin.endswith(".mjs") else "#"
    lignes = []
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            if ligne.lstrip().startswith(marque):
                continue
            lignes.append(ligne.split(" " + marque, 1)[0])
    return "".join(lignes)


ECHECS = []


def main() -> int:
    workflow = lire(os.path.join(RACINE, ".github", "workflows", "verifier.yml"))
    with open(os.path.join(RACINE, "README.md"), encoding="utf-8") as f:
        readme = f.read()

    # Une suite rangée dans un sous-dossier échapperait à la liste : elle se dit.
    for chemin in sorted(glob.glob(os.path.join(ICI, "**", "test_*.py"), recursive=True)):
        if os.path.dirname(chemin) != ICI:
            ECHECS.append(f"{os.path.relpath(chemin, RACINE)} est hors de tests/ : ni appelée ni contrôlée")
    for chemin in sorted(glob.glob(os.path.join(ICI, "test_*.py"))):
        nom = os.path.basename(chemin)
        if f"python3 tests/{nom}" not in workflow:
            ECHECS.append(f"{nom} n'est pas appelée par verifier.yml")
        if f"python3 tests/{nom}" not in readme:
            ECHECS.append(f"{nom} n'est pas dans la liste du README.md (CONSTRAINTS.md la donne comme porte)")

    soi = os.path.abspath(__file__)
    sources = {
        c: lire(c)
        for c in glob.glob(os.path.join(ICI, "*.py")) + glob.glob(os.path.join(ICI, "*.mjs"))
        if os.path.abspath(c) != soi
    }
    for chemin in sorted(glob.glob(os.path.join(ICI, "*.mjs"))):
        nom = os.path.basename(chemin)
        if nom in HORS_SUITE:
            continue
        # Le nom avec son extension : `phase24e2_orpheline.mjs` ne vaut pas
        # usage de `phase24e2.mjs`.
        utilise = nom in workflow or any(nom in texte for c, texte in sources.items() if c != chemin)
        if not utilise:
            ECHECS.append(f"{nom} n'est utilisé par aucune suite ni par verifier.yml")

    for faute in ECHECS:
        print(f"ÉCHEC : {faute}")
    if not ECHECS:
        print("OK : toutes les suites sont appelées par la CI.")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
