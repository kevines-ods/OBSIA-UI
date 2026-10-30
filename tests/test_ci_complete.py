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
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def main() -> int:
    workflow = lire(os.path.join(RACINE, ".github", "workflows", "verifier.yml"))
    fautes = []

    for chemin in sorted(glob.glob(os.path.join(ICI, "test_*.py"))):
        nom = os.path.basename(chemin)
        if f"python3 tests/{nom}" not in workflow:
            fautes.append(f"{nom} n'est pas appelée par verifier.yml")

    sources = {c: lire(c) for c in glob.glob(os.path.join(ICI, "*.py")) + glob.glob(os.path.join(ICI, "*.mjs"))}
    for chemin in sorted(glob.glob(os.path.join(ICI, "*.mjs"))):
        nom = os.path.basename(chemin)
        if nom in HORS_SUITE:
            continue
        base = nom[: -len(".mjs")]
        utilise = base in workflow or any(base in texte for c, texte in sources.items() if c != chemin)
        if not utilise:
            fautes.append(f"{nom} n'est utilisé par aucune suite ni par verifier.yml")

    for faute in fautes:
        print(f"ÉCHEC : {faute}")
    if not fautes:
        print("OK : toutes les suites sont appelées par la CI.")
    return 1 if fautes else 0


if __name__ == "__main__":
    sys.exit(main())
