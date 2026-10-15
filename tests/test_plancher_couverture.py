#!/usr/bin/env python3
"""Vérification du contrôle de couverture lui-même (`tests/mesurer_couverture.py`).

Un contrôle qu'on n'a pas vu refuser n'est pas un contrôle. Celui-ci a rendu un
« OK » sur une suite rouge : `mesurer_un_script` attrapait `SystemExit`, écrivait
le code de sortie du script fautif **sur la sortie d'erreur** puis rentrait 0 —
le parent ne voyait donc jamais d'échec, et le chiffre vert portait sur des tests
qui ne passaient pas. C'est la seule commande d'où ce chiffre sort.

Ce script éprouve la commande entière, sur des dépôts jetables : elle doit refuser
une suite rouge, accepter une suite verte, refuser un seuil non tenu — et refuser
les deux façons de perdre le plancher **sans que le plancher le dise** :

- un seuil recopié dans la commande : on baisse la copie, le tableau continue
  d'annoncer 87 %, et rien ne les compare. Le seuil est donc **lu** dans le
  tableau de `CONSTRAINTS.md`, et un tableau illisible est un refus ;
- une mesure sur du vide : le paquet change de nom, le glob ne rend rien, et une
  masse nulle vaut 100 %. C'est un refus aussi.

Usage : python3 tests/test_plancher_couverture.py
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESUREUR = os.path.join(RACINE, "tests", "mesurer_couverture.py")

ECHECS: list[str] = []

# Le tableau du dépôt jetable : même forme que `CONSTRAINTS.md`, et la ligne de la
# couverture nomme la commande, comme là-bas — c'est par ce nom qu'elle se trouve.
TABLEAU = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≥ {seuil} %** des instructions | `python3 tests/mesurer_couverture.py` | fin de tranche |
| Dépendances | **≤ 1** paquet tiers | `requirements.txt`, lu en revue | chaque revue |
"""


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

TEST_SANS_PAQUET = """#!/usr/bin/env python3
print("[OK ] ce test ne lit rien : il n'y a aucun paquet à mesurer ici")
"""


def ecrire_constraints(depot: str, seuil: int) -> None:
    """Écrit le tableau du dépôt jetable — un seul exemplaire du seuil, comme ici."""
    with open(os.path.join(depot, "CONSTRAINTS.md"), "w", encoding="utf-8") as f:
        f.write(TABLEAU.format(seuil=seuil))


def monter_depot_jetable() -> str:
    """Un dépôt minuscule : un paquet couvert à 80 %, la commande, un test vert."""
    depot = tempfile.mkdtemp(prefix="obsia-plancher-couverture-")
    os.makedirs(os.path.join(depot, "obsia_link"))
    os.makedirs(os.path.join(depot, "tests"))
    with open(os.path.join(depot, "obsia_link", "valeur.py"), "w", encoding="utf-8") as f:
        f.write(PAQUET)
    shutil.copy(MESUREUR, os.path.join(depot, "tests", "mesurer_couverture.py"))
    with open(os.path.join(depot, "tests", "test_qui_passe.py"), "w", encoding="utf-8") as f:
        f.write(TEST_QUI_PASSE)
    ecrire_constraints(depot, 80)
    return depot


def monter_depot_vide() -> str:
    """Un dépôt sans rien à mesurer : aucun paquet, mais un test qui passe."""
    depot = tempfile.mkdtemp(prefix="obsia-plancher-couverture-vide-")
    os.makedirs(os.path.join(depot, "tests"))
    shutil.copy(MESUREUR, os.path.join(depot, "tests", "mesurer_couverture.py"))
    with open(os.path.join(depot, "tests", "test_sans_paquet.py"), "w", encoding="utf-8") as f:
        f.write(TEST_SANS_PAQUET)
    ecrire_constraints(depot, 80)
    return depot


def scripts_du_workflow() -> set[str]:
    """Les scripts de test que la CI lance, lus dans le workflow."""
    chemin = os.path.join(RACINE, ".github", "workflows", "verifier.yml")
    with open(chemin, encoding="utf-8") as fichier:
        return set(re.findall(r"(test_[A-Za-z0-9_]+\.py)", fichier.read()))


def lancer(depot: str, *options: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, os.path.join(depot, "tests", "mesurer_couverture.py"), *options],
        capture_output=True, text=True, cwd=depot,
    )


def main() -> int:
    depot = monter_depot_jetable()
    chemin_echec = os.path.join(depot, "tests", "test_qui_echoue.py")

    # --- 1. une suite verte passe, et le total s'affiche
    vert = lancer(depot)
    verifier("une suite verte sort en 0", vert.returncode == 0, vert.returncode)
    verifier(
        "le repère du dépôt jetable est bien 80 % — 4 instructions exécutées sur 5. "
        "Si ce chiffre change, c'est le dépôt d'essai qu'il faut relire, pas le seuil",
        "Total : 80,0 % des instructions (4/5)" in vert.stdout,
        vert.stdout.strip().splitlines()[-1] if vert.stdout.strip() else "",
    )
    verifier(
        "le seuil est lu dans le tableau de CONSTRAINTS.md, et la commande dit d'où il vient",
        "Seuil : 80,0 %" in vert.stdout and "CONSTRAINTS.md" in vert.stdout,
        "Seuil : 80,0 %  (CONSTRAINTS.md)",
    )
    verifier(
        "et la suite verte se déclare au-dessus du seuil",
        "OK : au-dessus du seuil." in vert.stdout,
    )

    # --- 2. le seuil vient du fichier, pas d'un défaut recopié dans la commande
    ecrire_constraints(depot, 75)
    libre = lancer(depot)
    verifier(
        "un tableau à 75 % accepte la même suite : c'est lui qui décide, pas un défaut "
        "enfoui dans la commande",
        libre.returncode == 0 and "Seuil : 75,0 %" in libre.stdout,
        libre.returncode,
    )
    ecrire_constraints(depot, 85)
    serre = lancer(depot)
    verifier(
        "un tableau à 85 % refuse la même suite — l'autre sens du même lien",
        serre.returncode == 1 and "Seuil : 85,0 %" in serre.stdout and "ÉCHEC" in serre.stdout,
        serre.returncode,
    )
    ecrire_constraints(depot, 80)

    # --- 3. sans tableau lisible, on refuse au lieu d'inventer un seuil
    os.remove(os.path.join(depot, "CONSTRAINTS.md"))
    sans_tableau = lancer(depot)
    verifier(
        "sans CONSTRAINTS.md, la commande refuse de mesurer au lieu d'inventer un seuil",
        sans_tableau.returncode == 1 and "introuvable" in sans_tableau.stdout,
        sans_tableau.returncode,
    )
    ecrire_constraints(depot, 80)

    # --- 4. un seuil donné à la main reste une décision explicite
    seuil = lancer(depot, "--seuil", "95")
    verifier(
        "un seuil non tenu fait sortir en 1 en nommant l'exception",
        seuil.returncode == 1 and "ÉCHEC" in seuil.stdout and "exception" in seuil.stdout,
        seuil.returncode,
    )

    # --- 5. la régression : une suite ROUGE ne doit jamais rendre un vert
    with open(chemin_echec, "w", encoding="utf-8") as f:
        f.write(TEST_QUI_ECHOUE)
    rouge = lancer(depot)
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

    # --- 6. rien à mesurer n'est pas un beau 100 %
    vide = monter_depot_vide()
    rien = lancer(vide)
    verifier(
        "sans paquet à mesurer, la commande refuse — elle n'annonce pas 100 %",
        rien.returncode == 1 and "rien à mesurer" in rien.stdout,
        rien.returncode,
    )
    verifier(
        "et elle n'affiche aucun total : moins on mesure, plus le chiffre serait beau",
        "100,0 %" not in rien.stdout and "Total :" not in rien.stdout,
        rien.stdout.strip().splitlines()[-1] if rien.stdout.strip() else "",
    )

    # --- 7. la liste des tests n'est plus écrite à deux endroits
    du_glob = {
        os.path.basename(chemin)
        for chemin in glob.glob(os.path.join(RACINE, "tests", "test_*.py"))
    }
    du_workflow = scripts_du_workflow()
    verifier(
        "les scripts lancés par la CI et ceux pris par la couverture sont les mêmes",
        du_glob == du_workflow,
        f"CI seule : {sorted(du_workflow - du_glob)} ; "
        f"couverture seule : {sorted(du_glob - du_workflow)}",
    )

    shutil.rmtree(depot, ignore_errors=True)
    shutil.rmtree(vide, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
