#!/usr/bin/env python3
"""Vérification du contrôle de couverture lui-même (`tests/mesurer_couverture.py`).

Un contrôle qu'on n'a pas vu refuser n'est pas un contrôle. Celui-ci a rendu un
« OK » sur une suite rouge : `mesurer_un_script` attrapait `SystemExit`, écrivait
le code de sortie du script fautif **sur la sortie d'erreur** puis rentrait 0 —
le parent ne voyait donc jamais d'échec, et le chiffre vert portait sur des tests
qui ne passaient pas. C'est la seule commande d'où ce chiffre sort.

Ce script éprouve la commande entière, sur un dépôt jetable : elle doit refuser
une suite rouge, accepter une suite verte, et refuser un seuil non tenu.

Usage : python3 tests/test_plancher_couverture.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESUREUR = os.path.join(RACINE, "tests", "mesurer_couverture.py")

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: object = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


PAQUET = """VALEUR = 1

def lire():
    return VALEUR

def jamais_appelee():
    return 0
"""

TEST_QUI_PASSE = """#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obsia_link import valeur

print("[OK ] le paquet de test se lit :", valeur.lire())
"""

TEST_QUI_ECHOUE = """#!/usr/bin/env python3
import sys

print("[ÉCHEC] script d'essai : la suite est rouge exprès")
sys.exit(1)
"""


def monter_depot_jetable() -> str:
    """Un dépôt minuscule : un paquet à moitié couvert, la commande, un test vert."""
    depot = tempfile.mkdtemp(prefix="obsia-plancher-couverture-")
    os.makedirs(os.path.join(depot, "obsia_link"))
    os.makedirs(os.path.join(depot, "tests"))
    with open(os.path.join(depot, "obsia_link", "valeur.py"), "w", encoding="utf-8") as f:
        f.write(PAQUET)
    shutil.copy(MESUREUR, os.path.join(depot, "tests", "mesurer_couverture.py"))
    with open(os.path.join(depot, "tests", "test_qui_passe.py"), "w", encoding="utf-8") as f:
        f.write(TEST_QUI_PASSE)
    return depot


def lancer(depot: str, *options: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, os.path.join(depot, "tests", "mesurer_couverture.py"), *options],
        capture_output=True, text=True, cwd=depot,
    )


def main() -> int:
    depot = monter_depot_jetable()
    # Le paquet de test n'est couvert qu'à 80 % : c'est le seuil qui sert de
    # repère dans les trois essais ci-dessous.
    chemin_echec = os.path.join(depot, "tests", "test_qui_echoue.py")

    # --- 1. une suite verte passe, et le total s'affiche
    vert = lancer(depot, "--seuil", "80")
    verifier("une suite verte sort en 0", vert.returncode == 0, vert.returncode)
    verifier(
        "une suite verte affiche le total et se déclare au-dessus du seuil",
        "Total :" in vert.stdout and "OK : au-dessus du seuil." in vert.stdout,
        vert.stdout.strip().splitlines()[-1] if vert.stdout.strip() else "",
    )

    # --- 2. un seuil non tenu est refusé
    seuil = lancer(depot, "--seuil", "95")
    verifier(
        "un seuil non tenu fait sortir en 1 en nommant la sortie",
        seuil.returncode == 1 and "ÉCHEC" in seuil.stdout and "exception" in seuil.stdout,
        seuil.returncode,
    )

    # --- 3. la régression : une suite ROUGE ne doit jamais rendre un vert
    with open(chemin_echec, "w", encoding="utf-8") as f:
        f.write(TEST_QUI_ECHOUE)
    rouge = lancer(depot, "--seuil", "80")
    verifier(
        "une suite rouge fait sortir la commande en 1 — c'est le défaut qui a été trouvé",
        rouge.returncode == 1,
        rouge.returncode,
    )
    verifier(
        "le script fautif est nommé, et sa sortie remontée",
        "test_qui_echoue.py" in rouge.stdout and "Suite en échec" in rouge.stdout,
        "Suite en échec" in rouge.stdout,
    )
    verifier(
        "la couverture n'est pas proclamée « au-dessus du seuil » sur une suite rouge",
        "OK : au-dessus du seuil." not in rouge.stdout,
    )

    shutil.rmtree(depot, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
