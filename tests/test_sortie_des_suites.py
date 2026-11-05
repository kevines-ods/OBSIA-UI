"""Aucune suite ne peut afficher [ÉCHEC] et sortir avec le code 0.

Constat (relecture #132, sur main) : `tests/test_coque_grand_ecran.py` faisait
`if not verifier(...): return` depuis `main()` **avant** le `if ECHECS:
sys.exit(1)` de la fin. Quand Chromium manquait, la suite affichait `[ÉCHEC]`,
puis sortait en 0 — la CI la comptait pour verte, et le décompte de la PR #132
était faux d'au moins une.

Une vingtaine de suites de page avaient la même forme, et `sys.exit(main())`
n'arrange rien : un `return` nu rend `None`, donc 0.

Ce que cette suite exige :
  1. Statiquement, chaque `if __name__ == "__main__":` sort par un code qui
     dépend des échecs (`ECHECS`) — la forme `main()` / `sys.exit(main())`
     seule est refusée.
  2. Pour de vrai, `test_coque_grand_ecran.py` lancé sans navigateur affiche
     `[ÉCHEC]` **et** sort non nul.
  3. Une suite qui réussit sort toujours en 0 (la correction ne doit pas
     rendre tout rouge).

Usage : python3 tests/test_sortie_des_suites.py
"""

import ast
import glob
import os
import subprocess
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TEST = os.path.dirname(os.path.abspath(__file__))
ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


# Les suites de `unittest` rendent leur propre code : elles ne comptent pas
# d'échecs dans une liste `ECHECS`, c'est unittest qui décide.
EXEMPTEES = {"test_nouveau_jeton.py"}


def bloc_principal(chemin):
    arbre = ast.parse(open(chemin).read())
    for noeud in arbre.body:
        if isinstance(noeud, ast.If) and "__main__" in ast.dump(noeud.test):
            return arbre, [ligne for ligne in (ast.unparse(n) for n in noeud.body)]
    return arbre, None


def main_rend_none_parfois(arbre):
    """Vrai si `main()` contient un `return` nu : il rend alors `None`, donc 0.

    C'est le trou exact : `if not verifier(...): return` sortait de main() avant
    le `sys.exit(1)` du bilan, et `sys.exit(None)` vaut 0.
    """
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.FunctionDef) and noeud.name == "main":
            for dedans in ast.walk(noeud):
                if isinstance(dedans, ast.Return) and dedans.value is None:
                    return True
    return False


def formules_fautives(chemin):
    """Les lignes du bloc principal qui sortent sans regarder `ECHECS`."""
    arbre, lignes = bloc_principal(chemin)
    if lignes is None:
        return []
    texte = " ".join(lignes)
    if "ECHECS" in texte:
        return []
    # `sys.exit(main())` est sûr **si** main() ne peut pas rendre None : un
    # `return` nu y ferait sortir en 0 après un [ÉCHEC].
    if lignes == ["sys.exit(main())"] and not main_rend_none_parfois(arbre):
        return []
    return lignes


fautives = {}
for chemin in sorted(glob.glob(os.path.join(TEST, "test_*.py"))):
    nom = os.path.basename(chemin)
    if nom in EXEMPTEES:
        continue
    lignes = formules_fautives(chemin)
    if lignes:
        fautives[nom] = " ; ".join(lignes)

verifier(
    "aucune suite ne sort de son bloc principal sans regarder ECHECS "
    "(un `return` tôt après un [ÉCHEC] sortait en 0)",
    not fautives,
    f"{len(fautives)} suite(s) : " + ", ".join(sorted(fautives)) if fautives else "",
)


# ---- pour de vrai : le cas nommé par la relecture ---------------------------
environnement = {**os.environ, "CHROMIUM": "/inexistant/chromium"}
essai = subprocess.run(
    [sys.executable, os.path.join(TEST, "test_coque_grand_ecran.py")],
    capture_output=True, text=True, timeout=300, env=environnement,
)
verifier(
    "sans navigateur, test_coque_grand_ecran.py affiche bien un [ÉCHEC]",
    "[ÉCHEC]" in essai.stdout,
    essai.stdout.strip().splitlines()[-1][:120] if essai.stdout.strip() else essai.stderr[-200:],
)
verifier(
    "… et sort avec un code non nul (0 avant cette tranche : la CI la croyait verte)",
    essai.returncode != 0,
    f"code {essai.returncode}",
)


# ---- et la correction ne rend pas tout rouge -------------------------------
propre = os.environ.get("CHROMIUM") or ""
if propre:
    reussite = subprocess.run(
        [sys.executable, os.path.join(TEST, "test_coque_grand_ecran.py")],
        capture_output=True, text=True, timeout=300,
    )
    verifier(
        "avec son navigateur, la même suite sort en 0",
        reussite.returncode == 0,
        f"code {reussite.returncode}",
    )

if ECHECS:
    print(f"\n{len(ECHECS)} échec(s).")
    sys.exit(1)
print("\nToutes les suites rendent un code qui suit leurs échecs.")
