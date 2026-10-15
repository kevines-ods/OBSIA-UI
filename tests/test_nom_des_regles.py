#!/usr/bin/env python3
"""Le nom des règles du garde, confronté à sa source.

Le garde du plancher (`IA/skills/plancher-qualite/scripts/garde_plancher.py`, dans
le dépôt OBSIA, lu ici à sa source par la CI) nomme ses constats, et les textes de
ce dépôt recopient ces noms : un constat se cite pour dire quoi faire d'une
exception, et l'endroit qui l'enseigne est celui que l'on copie. Une coquille dans
une de ces copies n'est vue par rien — le garde ne dit pas « cette règle n'existe
pas », et une exception mal nommée ne fait pas taire le constat visé. Ces
occurrences vivent surtout dans `CONSTRAINTS.md`, dont celle qui apprend à tracer
une exception.

Donc les noms sont **lus dans la source du garde**, jamais écrits ici — y compris
dans les corpus d'essai de ce fichier, qui se construisent à partir d'eux — et
chaque occurrence de l'arbre leur est confrontée. Le contrôle se sait refuser :
trois variantes fautives, dérivées d'un nom lu, sont refusées.

Quand la règle n'est pas posée (`.regle/`, hors CI), le contrôle le **dit** et
passe : il n'a rien à confronter. Ce qui ne doit jamais arriver, c'est qu'il
paraisse vert en n'ayant rien regardé — d'où le compte de ce qu'il a lu.

Usage : python3 tests/test_nom_des_regles.py
"""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# La règle, posée par la CI dans `.regle/` (voir `.github/workflows/verifier.yml`,
# travail « plancher »). Hors CI ce dossier n'existe pas : on ne le fabrique pas.
SOURCE = os.path.join(
    RACINE, ".regle", "IA", "skills", "plancher-qualite", "scripts", "garde_plancher.py"
)

# Ce qu'on cherche : un nom de constat, tel qu'il s'écrit dans une phrase. Le
# caractère accentué n'en fait pas partie — c'est justement l'écart le plus
# fréquent, et il doit être vu.
#
# Un nom se **termine par une lettre** : le préfixe seul (`seuil-`) est un
# fragment de motif, pas un nom. Cette borne n'est pas un confort — sans elle le
# contrôle se dénonce lui-même, puisque ce fichier est dans l'arbre qu'il balaie
# et y écrit ce préfixe deux fois (son propre motif). Constaté en le lançant :
# `tests/test_nom_des_regles.py:44` et `:58`, « seuil- ».
JETON = re.compile(r"seuil-[a-z-]*[a-z]")

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: object = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def noms_des_regles(texte_source: str) -> set:
    """Les noms de règles annoncés par la source du garde."""
    return set(re.findall(r'"(seuil-[^"]*)"', texte_source))


def constats(textes: dict, noms: set) -> list:
    """Les jetons de règle absents de `noms`, fichier par fichier, avec la ligne."""
    trouves = []
    for fichier, texte in sorted(textes.items()):
        for numero, ligne in enumerate(texte.splitlines(), 1):
            for jeton in JETON.findall(ligne):
                if jeton not in noms:
                    proche = difflib.get_close_matches(jeton, sorted(noms), n=1)
                    trouves.append(
                        (fichier, numero, jeton, proche[0] if proche else "(aucun)")
                    )
    return trouves


def fichiers_suivis() -> dict:
    """Les fichiers suivis par git et leur texte — binaires et non-suivis écartés."""
    try:
        brut = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=RACINE,
            capture_output=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return {}
    textes = {}
    for chemin in brut.decode("utf-8").split("\0"):
        if not chemin:
            continue
        try:
            with open(os.path.join(RACINE, chemin), encoding="utf-8") as f:
                textes[chemin] = f.read()
        except (OSError, UnicodeDecodeError):
            continue
    return textes


def ligne_d_exception(nom: str) -> str:
    """Une ligne d'exception, de la forme que `CONSTRAINTS.md` décrit."""
    return f"| E | {nom} | CONSTRAINTS.md | faux positif, à contester |"


def main() -> int:
    if not os.path.exists(SOURCE):
        print(
            "[SAUT] la règle n'est pas posée ({} ) : il n'y a rien à confronter.\n"
            "       La CI la pose — voir `verifier.yml`, travail « plancher ».".format(
                os.path.relpath(SOURCE, RACINE)
            )
        )
        return 0

    with open(SOURCE, encoding="utf-8") as f:
        source = f.read()

    noms = noms_des_regles(source)
    verifier(
        "les noms de règles se lisent dans la source du garde",
        len(noms) >= 1,
        f"{len(noms)} nom(s) : {', '.join(sorted(noms))}",
    )
    if not noms:
        print("\nRien à confronter : la source ne nomme aucune règle.")
        return 1

    # Le contrôle se sait refuser. Les corpus d'essai se construisent à partir des
    # noms lus — c'est la même discipline que celle qu'il fait respecter — et les
    # trois variantes fautives sont celles qui arrivent vraiment : l'accent mis à
    # la place de la dernière lettre, la lettre de trop, la lettre en moins.
    noms_tries = sorted(noms)
    juste = "\n".join(ligne_d_exception(n) for n in noms_tries)
    verifier(
        "un corpus écrit avec les noms lus dans la source passe",
        constats({"juste.md": juste}, noms) == [],
        juste.splitlines()[0],
    )
    premier = noms_tries[0]
    variantes = {
        "accentué à la fin": premier[:-1] + chr(0xE9),
        "avec une lettre de trop": premier + "r",
        "avec une lettre en moins": premier[:-1],
    }
    for quoi, variante in variantes.items():
        trouve = constats({"faux.md": ligne_d_exception(variante)}, noms)
        verifier(
            f"un nom {quoi} est refusé, avec le jeton fautif et sa ligne",
            len(trouve) == 1 and trouve[0][0] == "faux.md" and trouve[0][1] == 1,
            trouve,
        )

    # La borne de fin, vérifiée pour elle-même : le préfixe seul n'est pas un nom.
    # C'est la forme que ce fichier écrit — son propre motif de recherche — et le
    # contrôle ne doit pas s'y arrêter, sinon il ne peut pas tourner dans l'arbre
    # où il vit. Ce critère le tient : sans la borne, il tombe.
    verifier(
        "un préfixe seul (`seuil-`) n'est pas un nom, et n'est pas relevé",
        constats({"motif.md": 'JETON = re.compile(r"seuil-[a-z-]*")'}, noms) == [],
        "fragment de motif, pas un nom",
    )

    textes = fichiers_suivis()
    verifier("les fichiers suivis se lisent", bool(textes), f"{len(textes)} lu(s)")

    lus = [
        (f, i)
        for f, t in textes.items()
        for i, ligne in enumerate(t.splitlines(), 1)
        if JETON.search(ligne)
    ]
    verifier(
        "l'arbre cite le nom des règles — un contrôle qui ne lit rien ne prouve rien",
        len(lus) >= 1,
        f"{len(lus)} ligne(s) en portent",
    )

    mauvais = constats(textes, noms)
    verifier(
        "chaque nom de règle cité dans l'arbre est celui de la source",
        mauvais == [],
        "aucun écart"
        if not mauvais
        else "; ".join(
            f"{f}:{l} « {j} » (voulais-tu « {p} » ?)" for f, l, j, p in mauvais
        ),
    )

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
