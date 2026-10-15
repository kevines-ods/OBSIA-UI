#!/usr/bin/env python3
"""Couverture des tests d'OBSIA-UI, sans dépendance ajoutée.

Aucun outil de couverture n'est installé dans ce dépôt, et la pile en refuse un de
plus (cf. `docs/STACK.md`) : ce script n'utilise que la bibliothèque standard.
`trace` donne les lignes réellement exécutées, `ast` celles qui portent une
instruction ; la couverture est l'intersection des deux.

Chaque script de `tests/` tourne dans **son propre processus**, exactement comme
le `README.md` le demande, et sous le traceur. Sa sortie est conservée : si un
script échoue, la sienne s'affiche — un bon pourcentage sur une suite rouge ne
voudrait rien dire.

Usage :
    python3 tests/mesurer_couverture.py
    python3 tests/mesurer_couverture.py --seuil 85
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import glob
import json
import os
import runpy
import subprocess
import sys
import threading
import trace

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CIBLE = os.path.join(RACINE, "obsia_link")
# Le seuil est le dernier relevé, pas un objectif : c'est ce qui existe, et on ne
# le laisse pas descendre. Il se relève dans le même commit que la mesure qui
# monte — sinon « ça ne descend pas » ne serait vrai que jusqu'à 13 points sous
# la réalité.
SEUIL_DEFAUT = 87.0


def lignes_instructions(chemin: str) -> set[int]:
    """Les lignes qui portent une instruction — les docstrings ne comptent pas."""
    with open(chemin, encoding="utf-8") as fichier:
        arbre = ast.parse(fichier.read())
    lignes: set[int] = set()
    for noeud in ast.walk(arbre):
        if not isinstance(noeud, ast.stmt):
            continue
        if (
            isinstance(noeud, ast.Expr)
            and isinstance(noeud.value, ast.Constant)
            and isinstance(noeud.value.value, str)
        ):
            continue  # une docstring n'est pas une instruction
        lignes.add(noeud.lineno)
    return lignes


def mesurer_un_script(script: str) -> int:
    """Mode traceur : exécute un script de test sous `trace`, rend ses lignes.

    Appelé dans un processus à part, un par script de test. La sortie du script
    part sur la sortie d'erreur — l'appelant la garde — et c'est le JSON des
    lignes exécutées, sur la sortie standard, qui remonte.
    """
    traceur = trace.Trace(count=1, trace=0)
    # Le fil principal porte les imports et le corps du test ; les fils, le
    # serveur qui répond. Les deux doivent passer par le traceur, sinon la
    # moitié du paquet ressort à zéro sans que rien ne le signale.
    threading.settrace(traceur.globaltrace)
    sys.settrace(traceur.globaltrace)
    code_sortie = 0
    try:
        with contextlib.redirect_stdout(sys.stderr):
            runpy.run_path(script, run_name="__main__")
    except SystemExit as sortie:
        code_sortie = 0 if sortie.code is None else (
            sortie.code if isinstance(sortie.code, int) else 1
        )
        if code_sortie:
            print(f"le script sort en {code_sortie}", file=sys.stderr)
    except BaseException as erreur:
        print(f"{type(erreur).__name__} : {erreur}", file=sys.stderr)
        raise
    finally:
        sys.settrace(None)
        threading.settrace(None)

    lignes: dict[str, set[int]] = {}
    for (chemin, numero), compte in traceur.results().counts.items():
        absolu = os.path.abspath(chemin)
        if compte > 0 and absolu.startswith(CIBLE + os.sep):
            lignes.setdefault(absolu, set()).add(numero)
    # Le code de sortie du script remonte au parent : c'est lui qui décide si la
    # suite est verte. L'avaler ici ferait afficher « OK » sur une suite rouge,
    # c'est-à-dire un vert faux au seul endroit où le chiffre est produit.
    print(json.dumps({chemin: sorted(ls) for chemin, ls in lignes.items()}))
    return code_sortie


def executer_la_suite() -> tuple[list[str], dict[str, set[int]], dict[str, str], list[str]]:
    """Fait tourner chaque script de tests dans son processus, sous le traceur."""
    scripts = sorted(glob.glob(os.path.join(RACINE, "tests", "test_*.py")))
    executees: dict[str, set[int]] = {}
    sorties: dict[str, str] = {}
    en_echec: list[str] = []
    for script in scripts:
        nom = os.path.basename(script)
        resultat = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--traceur", script],
            capture_output=True,
            text=True,
            cwd=RACINE,
        )
        sorties[nom] = resultat.stderr
        if resultat.returncode != 0:
            en_echec.append(nom)
        try:
            releve = json.loads(resultat.stdout)
        except json.JSONDecodeError:
            if nom not in en_echec:
                en_echec.append(nom)
            sorties[nom] += resultat.stdout
            continue
        for chemin, lignes in releve.items():
            executees.setdefault(chemin, set()).update(lignes)
    return scripts, executees, sorties, en_echec


def pourcentage(couvertes: int, instructions: int) -> str:
    valeur = 100 * couvertes / instructions if instructions else 100.0
    return nombre(valeur)


def nombre(valeur: float) -> str:
    return f"{valeur:.1f}".replace(".", ",")


def main() -> int:
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("--seuil", type=float, default=SEUIL_DEFAUT,
                           help=f"couverture minimale acceptée, en %% (défaut : {SEUIL_DEFAUT})")
    analyseur.add_argument("--traceur", metavar="SCRIPT",
                           help="interne : exécuter un script de test sous le traceur")
    options = analyseur.parse_args()

    if options.traceur:
        return mesurer_un_script(options.traceur)

    scripts, executees, sorties, en_echec = executer_la_suite()

    print(f"Couverture — {os.path.relpath(CIBLE, RACINE)}/")
    print(f"(suite : {len(scripts)} scripts, lancés comme le README le demande)")
    print()

    total_couvertes = 0
    total_instructions = 0
    detail: list[tuple[str, int, int]] = []
    for chemin in sorted(glob.glob(os.path.join(CIBLE, "**", "*.py"), recursive=True)):
        instructions = lignes_instructions(chemin)
        if not instructions:
            continue
        couvertes = instructions & executees.get(os.path.abspath(chemin), set())
        total_couvertes += len(couvertes)
        total_instructions += len(instructions)
        detail.append((os.path.relpath(chemin, RACINE), len(couvertes), len(instructions)))

    for nom, couvertes, instructions in detail:
        print(f"  {pourcentage(couvertes, instructions):>5} %  "
              f"{couvertes:>4}/{instructions:<4}  {nom}")

    print()
    total = 100 * total_couvertes / total_instructions if total_instructions else 100.0
    print(f"Total : {pourcentage(total_couvertes, total_instructions)} % des instructions "
          f"({total_couvertes}/{total_instructions})")
    print(f"Seuil : {nombre(options.seuil)} %")

    if en_echec:
        print()
        print(f"Suite en échec ({', '.join(en_echec)}) — la couverture ne dit rien tant "
              "que ces scripts ne passent pas :")
        for nom in en_echec:
            print(f"--- sortie de {nom} " + "-" * 30)
            print(sorties.get(nom, "").rstrip())
        return 1

    if total < options.seuil:
        print()
        print(f"ÉCHEC : {pourcentage(total_couvertes, total_instructions)} % < "
              f"{nombre(options.seuil)} % — on couvre, ou on écrit "
              "l'exception dans CONSTRAINTS.md.")
        return 1

    print("OK : au-dessus du seuil.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

