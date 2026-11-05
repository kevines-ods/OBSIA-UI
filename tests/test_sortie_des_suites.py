"""Aucune suite ne peut afficher [ÉCHEC] et sortir avec le code 0.

Constat (relecture #132, sur main) : `tests/test_coque_grand_ecran.py` faisait
`if not verifier(...): return` depuis `main()` **avant** le `if ECHECS:
sys.exit(1)` de la fin. Quand Chromium manquait, la suite affichait `[ÉCHEC]`,
puis sortait en 0 — la CI la comptait pour verte, et le décompte de la PR #132
était faux d'au moins une.

Une vingtaine de suites de page avaient la même forme, et `sys.exit(main())`
n'arrange rien : un `return` nu rend `None`, donc 0 — et une fonction sans
`return` du tout rend `None` elle aussi.

Ce que cette suite exige, pour **toutes** les suites `tests/test_*.py` :

  1. La région de sortie du fichier est son bloc `if __name__ == "__main__":`
     s'il existe, sinon ses instructions de premier niveau (style script, la
     sortie est la dernière instruction du module).
  2. Cette région contient au moins une sortie (`sys.exit(...)`, `exit(...)`,
     `raise SystemExit(...)`) : un fichier sans sortie sort en 0 quoi qu'il
     arrive, donc il échoue ici (fail-closed) au lieu de se taire.
  3. Par AST, **l'argument** de chaque sortie référence le nom de la liste
     d'échecs (`ECHECS` ou `echecs`). La sous-chaîne « ECHECS » imprimée ne vaut
     pas preuve : `print("ECHECS", …)` puis `sys.exit(issue or 0)` sort en 0.
  4. Une exemption n'est accordée qu'à une suite qui ne tient pas de liste
     d'échecs à elle : `unittest` rend son propre code. L'exemption est
     **vérifiée** (le fichier importe `unittest` et fonde sa sortie sur
     `wasSuccessful`), pour qu'une exemption périmée devienne rouge.
  5. Pour de vrai, `test_coque_grand_ecran.py` lancé sans navigateur affiche
     `[ÉCHEC]` **et** sort non nul ; avec son navigateur, il sort en 0 (la
     correction ne rend pas tout rouge). Sans navigateur sur la machine, ce
     dernier critère se dit `[SAUTÉ]` avec son motif, il ne se tait pas.

Usage : python3 tests/test_sortie_des_suites.py
"""

import ast
import glob
import os
import shutil
import subprocess
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TEST = os.path.dirname(os.path.abspath(__file__))
ECHECS = []

#: Les noms sous lesquels une suite tient sa liste d'échecs. L'argument d'une
#: sortie doit en citer un : c'est la seule preuve syntaxique que le code de
#: sortie dépend des échecs.
LISTES = ("ECHECS", "echecs")

#: Les binaires essayés par `tests/chromium.mjs`, dans le même ordre.
NAVIGATEURS = ("chromium-browser", "chromium", "google-chrome")

#: Une suite `unittest` rend son propre code : elle ne tient pas de `ECHECS`.
EXEMPTEES = {"test_nouveau_jeton.py"}


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def saut(nom, motif):
    print(f"[SAUTÉ] {nom} — {motif}")


def nom_appele(noeud):
    """Le nom d'une fonction appelée : `exit` pour `sys.exit(...)`."""
    if isinstance(noeud, ast.Attribute):
        return noeud.attr
    if isinstance(noeud, ast.Name):
        return noeud.id
    return ""


def sorties_de(instructions):
    """Les sorties exécutées par ces instructions : (texte, argument ou None).

    On ne descend pas dans les `def` : un `sys.exit` rangé dans une fonction
    jamais appelée ne fait pas sortir le fichier.
    """
    trouvees = []

    def parcourir(noeuds):
        for noeud in noeuds:
            if isinstance(noeud, ast.Call) and nom_appele(noeud.func) in ("exit", "SystemExit"):
                trouvees.append((ast.unparse(noeud), noeud.args[0] if noeud.args else None))
            elif (isinstance(noeud, ast.Raise) and isinstance(noeud.exc, ast.Call)
                  and nom_appele(noeud.exc.func) == "SystemExit"):
                trouvees.append((ast.unparse(noeud), noeud.exc.args[0] if noeud.exc.args else None))
            if isinstance(noeud, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            parcourir(list(ast.iter_child_nodes(noeud)))

    parcourir(list(instructions))
    return trouvees


def reference_les_echecs(argument):
    """Vrai si l'expression de sortie cite la liste d'échecs (`ECHECS`)."""
    if argument is None:
        return False
    return any(isinstance(noeud, ast.Name) and noeud.id in LISTES for noeud in ast.walk(argument))


def region_de_sortie(arbre):
    """(ce qu'on regarde, les instructions qui s'exécutent au lancement)."""
    for noeud in arbre.body:
        if isinstance(noeud, ast.If) and "__main__" in ast.dump(noeud.test):
            return "bloc __main__", noeud.body
    return "instructions du module (aucun bloc __main__)", arbre.body


def faute(nom, source):
    """Ce qui cloche dans cette source, en une phrase ; "" si elle est propre."""
    try:
        arbre = ast.parse(source)
    except SyntaxError as erreur:
        return f"{nom} ne se lit pas ({erreur.msg})"
    ou, instructions = region_de_sortie(arbre)
    sorties = sorties_de(instructions)
    if not sorties:
        return f"{ou} : aucune sortie — le fichier sort en 0 quoi qu'il arrive"
    muettes = [texte for texte, argument in sorties if not reference_les_echecs(argument)]
    if muettes:
        return f"{ou} : sort sans que le code dépende de {' ou '.join(LISTES)} → " + " ; ".join(muettes)
    return ""


def exemption_valable(chemin):
    """Une exemption ne tient que si `unittest` décide vraiment du code de sortie."""
    with open(chemin, encoding="utf-8") as fichier:
        source = fichier.read()
    if "import unittest" not in source and "from unittest" not in source:
        return "n'importe pas unittest"
    if "wasSuccessful" not in source:
        return "ne fonde pas sa sortie sur wasSuccessful"
    return ""


# ---- 1. la règle, sur les suites du dépôt ------------------------------------
fautives = {}
for chemin in sorted(glob.glob(os.path.join(TEST, "test_*.py"))):
    nom = os.path.basename(chemin)
    if nom in EXEMPTEES:
        motif = exemption_valable(chemin)
        verifier(f"{nom} : l'exemption est justifiée (unittest décide du code)", not motif,
                 motif or "unittest rend son propre code")
        continue
    with open(chemin, encoding="utf-8") as fichier:
        defaut = faute(nom, fichier.read())
    if defaut:
        fautives[nom] = defaut

verifier(
    "chaque suite sort par un code qui dépend de sa liste d'échecs "
    "(bloc __main__, ou instructions du module pour une suite script)",
    not fautives,
    f"{len(fautives)} suite(s) :\n  " + "\n  ".join(f"{nom} — {defaut}"
                                                   for nom, defaut in sorted(fautives.items()))
    if fautives else "",
)


# ---- 2. la règle attrape-t-elle vraiment ? (cas du Contradicteur) ------------
CAS_FAUTIFS = {
    "un « ECHECS » imprimé ne vaut pas preuve":
        'ECHECS = []\nif __name__ == "__main__":\n'
        '    print("ECHECS", len(ECHECS))\n    issue = 0\n    sys.exit(issue or 0)\n',
    "`sys.exit(main())` ne dit rien des échecs":
        'if __name__ == "__main__":\n    sys.exit(main())\n',
    "`raise SystemExit(main())` non plus":
        'if __name__ == "__main__":\n    raise SystemExit(main())\n',
    "une sortie gardée ne cite pas la liste":
        'ECHECS = []\nif __name__ == "__main__":\n    if ECHECS:\n        sys.exit(1)\n',
    "une suite script sans sortie sort en 0":
        'ECHECS = []\nprint(len(ECHECS))\n',
    "une sortie nue sort en 0":
        'ECHECS = []\nif __name__ == "__main__":\n    sys.exit()\n',
    "un `sys.exit` rangé dans une fonction jamais appelée ne fait pas sortir":
        'ECHECS = []\ndef bilan():\n    sys.exit(1 if ECHECS else 0)\nprint("fini")\n',
}
CAS_PROPRES = {
    "la forme commune (bloc __main__)":
        'ECHECS = []\nif __name__ == "__main__":\n'
        '    issue = main()\n    sys.exit(1 if ECHECS else (issue or 0))\n',
    "la forme script (dernière instruction du module)":
        'echecs = []\nprint(len(echecs))\nsys.exit(1 if echecs else 0)\n',
    "une sortie qui rend le nombre d'échecs":
        'echecs = []\nif __name__ == "__main__":\n    sys.exit(len(echecs))\n',
}
attrapes = {cas: faute("essai.py", source) for cas, source in CAS_FAUTIFS.items()}
rates = [cas for cas, defaut in attrapes.items() if not defaut]
verifier("la règle attrape les sorties qui ne dépendent pas des échecs", not rates,
         f"{len(attrapes) - len(rates)}/{len(CAS_FAUTIFS)} cas" + (f" · ratés : {rates}" if rates else ""))
laisses = {cas: faute("essai.py", source) for cas, source in CAS_PROPRES.items()}
faux_positifs = {cas: defaut for cas, defaut in laisses.items() if defaut}
verifier("… et laisse passer les formes correctes", not faux_positifs, str(faux_positifs) if faux_positifs else
         f"{len(CAS_PROPRES)} cas")


# ---- 3. pour de vrai : le cas nommé par la relecture -------------------------
environnement = {**os.environ, "CHROMIUM": "/inexistant/chromium"}
essai = subprocess.run(
    [sys.executable, os.path.join(TEST, "test_coque_grand_ecran.py")],
    capture_output=True, text=True, timeout=300, env=environnement,
)
rouge = [ligne for ligne in essai.stdout.splitlines() if "[ÉCHEC]" in ligne]
verifier(
    "sans navigateur, test_coque_grand_ecran.py affiche bien un [ÉCHEC]",
    bool(rouge),
    "" if rouge else (essai.stderr.strip().splitlines() or ["rien"])[-1][:200],
)
verifier(
    "… et sort avec un code non nul (0 avant cette tranche : la CI la croyait verte)",
    essai.returncode != 0,
    f"code {essai.returncode}",
)


# ---- 4. et la correction ne rend pas tout rouge ------------------------------
# Le binaire est cherché comme `tests/chromium.mjs` le fait : `CHROMIUM`, puis
# les noms usuels dans le PATH. Un critère qui ne tourne pas doit le dire.
binaire = os.environ.get("CHROMIUM") or next(
    (trouve for trouve in (shutil.which(nom) for nom in NAVIGATEURS) if trouve), "")
if binaire:
    reussite = subprocess.run(
        [sys.executable, os.path.join(TEST, "test_coque_grand_ecran.py")],
        capture_output=True, text=True, timeout=300,
    )
    verifier(
        "avec son navigateur, la même suite sort en 0",
        reussite.returncode == 0,
        f"{binaire} · code {reussite.returncode}",
    )
else:
    saut("avec son navigateur, la même suite sort en 0",
         "aucun Chromium trouvé (CHROMIUM=<chemin> pour le désigner) : rien n'est prouvé ici")

if len(ECHECS) == 1:
    print("\n1 échec.")
elif ECHECS:
    print(f"\n{len(ECHECS)} échecs.")
else:
    print("\nToutes les suites rendent un code qui suit leurs échecs.")
sys.exit(1 if ECHECS else 0)
