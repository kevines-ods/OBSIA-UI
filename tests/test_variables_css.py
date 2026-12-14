"""Les variables CSS (2026-12-14) : `--space-1` était citée sept fois sans
jamais être définie. Une déclaration qui cite une variable inexistante sans
repli devient invalide en entier — la marge ou l'écart visé vaut 0, sans
erreur nulle part. Ce que cette suite prouve :

  1. toute `var(--x)` sans repli, citée par la page (feuille, gabarit,
     scripts), est définie quelque part — en CSS (`--x:`) ou par un script
     (`setProperty('--x', …)`) ;
  2. l'échelle d'espacement est complète : `--space-1` vaut 4px.
"""
import glob
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
STATIQUE = os.path.join(os.path.dirname(ICI), "obsia_ui", "static")

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


fichiers = sorted(glob.glob(os.path.join(STATIQUE, "*.css"))
                  + glob.glob(os.path.join(STATIQUE, "*.html"))
                  + glob.glob(os.path.join(STATIQUE, "*.js")))
textes = {os.path.basename(f): open(f, encoding="utf-8").read() for f in fichiers}

definies = set()
for texte in textes.values():
    definies |= set(re.findall(r"(--[\w-]+)\s*:", texte))
    definies |= set(re.findall(r"setProperty\(\s*['\"](--[\w-]+)['\"]", texte))

manquantes = {}
for nom, texte in textes.items():
    for variable in re.findall(r"var\(\s*(--[\w-]+)\s*\)", texte):
        if variable not in definies:
            manquantes.setdefault(variable, set()).add(nom)

verifier("des variables sont citées et définies", len(definies) > 10, str(len(definies)))
verifier("toute variable citée sans repli est définie", not manquantes,
         "; ".join(f"{v} ({', '.join(sorted(n))})" for v, n in sorted(manquantes.items())))

racine = re.search(r":root\s*\{([^}]*)\}", textes.get("app.css", ""))
espace_1 = re.search(r"--space-1\s*:\s*([^;]+);", racine.group(1)) if racine else None
verifier("--space-1 vaut 4px dans :root", bool(espace_1) and espace_1.group(1).strip() == "4px",
         espace_1.group(1) if espace_1 else "absente")

sys.exit(1 if echecs else 0)
