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

Donc les noms sont **lus dans la source du garde** — sa table `LIBELLES`, **en
entier** : elle en porte dix, dont sept ne commencent pas par `seuil-` — et jamais
écrits ici, y compris dans les corpus d'essai de ce fichier, qui se construisent à
partir d'eux. Le contrôle ne cherche d'ailleurs **aucun préfixe** : il cherche des
mots composés, et les confronte à la table entière.

Ce qui décide qu'un jeton est une faute n'est donc pas sa syllabe de tête, mais sa
**ressemblance** avec un nom de la source — et cette ressemblance est mesurée. Un
mot en `seuil-` qui appartient à autre chose n'est pas une faute : dans le coffre,
`seuil-comparateur` est un nom de branche et `seuil-collision` un mot d'un autre
outil ; une règle qui les relèverait serait à éteindre. La ressemblance décide, et
elle se mesure : les fautes d'une seule édition sur les dix noms sont à 0,9091 ou
plus — sauf **une**, une transposition de `seuil-desserre`, à 0,8571, qui passe
donc sous le seuil et que ce contrôle ne voit pas (résidu connu, consigné au coffre)
— tandis que le mot non fautif le plus ressemblant est à 0,6667 ici (`text-align`,
`seuil-comparateur`) et 0,7368 dans le coffre (`est-elle`). Le seuil est posé entre
les deux, et sous toutes les fautes sauf cette transposition.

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

LETTRE = "a-zà-öø-ÿ"

# Un nom de constat est un mot composé. Les accents font partie du jeton, sans quoi
# un nom dont la dernière lettre est accentuée serait relevé **tronqué** : vu quand
# même, mais mal nommé.
#
# Le préfixe seul (`seuil-`) n'est pas un jeton : il n'a rien après son tiret. C'est
# ce qui empêche ce fichier de se dénoncer lui-même — il est dans l'arbre qu'il
# balaie et y écrit ses propres motifs. Constaté le 2026-10-15 en le lançant sans
# tube : `tests/test_nom_des_regles.py:44` et `:58`, « seuil- », rc=1.
JETON = re.compile(rf"[{LETTRE}][{LETTRE}0-9]*(?:-[{LETTRE}0-9]+)+")

# Ce qui sépare une faute d'un mot ordinaire, mesuré le 2026-10-15 en confrontant la
# table entière aux 299 mots composés distincts (hors les dix noms) que cet arbre
# portait alors — 300 depuis, ce commentaire ayant lui-même ajouté un mot à l'arbre
# qu'il décrit : un compte d'arbre vieillit dès le commit qui le cite. Puis au coffre :
# les fautes d'une seule édition sur les dix noms vont de **0,9091**
# à **0,9787**, et **une seule** passe sous le seuil — une transposition de
# `seuil-desserre`, à **0,8571**, donc muette (résidu connu, non corrigé ici). Le mot non
# fautif le plus ressemblant est à **0,6667** ici (`text-align`, `seuil-comparateur`),
# **0,7368** dans le coffre (`est-elle`). Le seuil est posé entre le dernier et les
# fautes, sauf cette transposition.
#
# Deux mesures, deux recettes — une seule phrase pour les deux les confondrait, et
# c'est le défaut que ce lot corrige ailleurs :
#   * le mot NON fautif le plus ressemblant se mesure en confrontant la table entière
#     à chaque mot composé du dépôt — `difflib.SequenceMatcher(None, jeton, nom).ratio()`,
#     maximum sur les dix noms ;
#   * la borne des fautes (0,9091 … 0,9787, et l'exception à 0,8571) se mesure en
#     ÉNUMÉRANT les fautes d'une seule édition des dix noms, puis en les appariant une
#     à une : ces fautes ne sont écrites nulle part dans cet arbre — c'est la règle de
#     ce fichier —, un balayage du dépôt ne les produirait donc jamais.
SEUIL_DE_RESEMBLANCE = 0.90

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: object = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def noms_des_regles(texte_source: str) -> set:
    """Les noms de constats, lus dans la table `LIBELLES` de la source.

    La table **entière**, sans filtrer sur le début du nom. Ce lecteur n'a pas
    toujours fait ça : le 2026-10-15, il ne lisait que les noms en `seuil-…`, soit
    **trois sur dix** — une coquille sur `test-supprime`, que `CONSTRAINTS.md`
    cite, n'était vue par rien.
    """
    if "LIBELLES = {" not in texte_source:
        return set()
    bloc = texte_source.split("LIBELLES = {", 1)[1]
    fin = bloc.find("\n}")
    if fin == -1:
        return set()
    return set(re.findall(r'^\s*"([a-z0-9-]+)"\s*:', bloc[:fin], re.M))


def plus_proche(jeton: str, noms: list) -> tuple:
    """Le nom le plus ressemblant, et à quel point — la mesure qui décide."""
    if not noms:
        return "(aucun)", 0.0
    ressemblances = [
        (difflib.SequenceMatcher(None, jeton, nom).ratio(), nom) for nom in noms
    ]
    ressemblance, nom = max(ressemblances)
    return nom, ressemblance


def constats(textes: dict, noms: set) -> list:
    """Les jetons qui ressemblent à un nom de la source sans en être un.

    Un jeton qui ne ressemble à rien n'est pas une faute de nom : c'est un autre
    mot composé (`plancher-qualite`, `text-align`), et le relever serait du bruit —
    un rouge permanent s'éteint au lieu d'être lu.
    """
    trouves = []
    for fichier, texte in sorted(textes.items()):
        for numero, ligne in enumerate(texte.splitlines(), 1):
            for jeton in JETON.findall(ligne):
                if jeton in noms:
                    continue
                nom, ressemblance = plus_proche(jeton, sorted(noms))
                if ressemblance >= SEUIL_DE_RESEMBLANCE:
                    trouves.append(
                        (fichier, numero, jeton, nom, round(ressemblance, 3))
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
        # En CI, la règle est toujours posée par le travail « plancher » : son
        # absence veut dire que ce contrôle a été déplacé ailleurs, et un saut
        # y serait un vert à chaque PR. Sauf quand la suite est relancée pour la
        # mesure de couverture : elle mesure, elle ne pose aucune règle, et
        # c'est au travail « plancher » de dire si elle est posée. Deux marques
        # équivalentes : `--traceur` en `sys.argv` — le lancement direct, éprouvé
        # par `test_plancher_couverture.py` — ou le marqueur d'environnement
        # `OBSIA_UI_TRACEUR` posé par `mesurer_couverture.py` : celle-ci remplace
        # `sys.argv` par le chemin du script, comme le README le demande, et la
        # suite ne verrait plus `--traceur` sans lui.
        if "--traceur" in sys.argv or os.environ.get("OBSIA_UI_TRACEUR"):
            print("       Relancée par la mesure de couverture : ce n'est pas elle qui la pose.")
            return 0
        return 1 if os.environ.get("CI") else 0

    with open(SOURCE, encoding="utf-8") as f:
        source = f.read()

    noms = noms_des_regles(source)
    noms_tries = sorted(noms)
    verifier(
        "les noms des règles se lisent dans la source du garde",
        len(noms) >= 1,
        f"{len(noms)} nom(s) : {', '.join(noms_tries)}",
    )
    if not noms:
        print(
            "\nRien à confronter : la table `LIBELLES` de la source est absente ou\n"
            "illisible. Un contrôle qui ne lit rien ne prouve rien : il échoue au\n"
            "lieu de passer."
        )
        return 1

    # Le contrôle se sait refuser. Les corpus d'essai se construisent à partir des
    # noms lus — c'est la même discipline que celle qu'il fait respecter.
    juste = "\n".join(ligne_d_exception(n) for n in noms_tries)
    verifier(
        "un corpus écrit avec les noms lus dans la source passe",
        constats({"juste.md": juste}, noms) == [],
        f"{len(noms_tries)} ligne(s), une par nom lu",
    )

    # Les fautes sont dérivées d'un **témoin dérivé lui aussi** : le premier nom
    # hors de la portée de l'ancien lecteur — celui qui ne lisait que les noms en
    # `seuil-…`, trois sur dix. Une coquille sur ce nom-là n'était vue par rien.
    temoin = next((n for n in noms_tries if not n.startswith("seuil-")), noms_tries[0])
    variantes = {
        "accentué à la fin": temoin[:-1] + chr(0xE9),
        "avec une lettre de trop": temoin + "r",
        "avec une lettre en moins": temoin[:-1],
    }
    for quoi, variante in variantes.items():
        trouve = constats({"faux.md": ligne_d_exception(variante)}, noms)
        verifier(
            f"un nom {quoi} est refusé, avec le jeton fautif et sa ligne"
            f" — témoin « {temoin} », hors de la portée de l'ancien lecteur",
            len(trouve) == 1 and trouve[0][0] == "faux.md" and trouve[0][1] == 1,
            trouve,
        )

    # La borne, vérifiée pour elle-même : le préfixe seul n'est pas un jeton. C'est
    # la forme que ce fichier écrit — son propre motif de recherche — et le contrôle
    # ne doit pas s'y arrêter, sinon il ne peut pas tourner dans l'arbre où il vit.
    verifier(
        "un préfixe seul (`seuil-`) n'est pas un jeton, donc pas un nom",
        constats({"motif.md": 'JETON = re.compile(r"seuil-[a-z-]*")'}, noms) == [],
        "fragment de motif, pas un nom",
    )

    # Et l'autre bord : ce qui n'est pas une faute de nom ne doit pas être relevé.
    # Ces quatre-là sont mesurés — `seuil-comparateur` et `seuil-collision` dans le
    # coffre, `text-align` et `plancher-qualite` dans cet arbre — et le plus proche
    # d'un nom est à 0,6667 : sous le seuil, à bonne distance.
    verifier(
        "un mot composé qui n'est pas une faute de nom n'est pas relevé",
        constats(
            {
                "autre.md": "branche seuil-comparateur ; seuil-collision ;"
                " text-align: center ; plancher-qualite"
            },
            noms,
        )
        == [],
        "aucun — tous sous le seuil de ressemblance",
    )

    textes = fichiers_suivis()
    verifier("les fichiers suivis se lisent", bool(textes), f"{len(textes)} lu(s)")

    lignes_avec_un_nom = [
        (f, i)
        for f, t in textes.items()
        for i, ligne in enumerate(t.splitlines(), 1)
        if set(JETON.findall(ligne)) & noms
    ]
    verifier(
        "l'arbre cite le nom des règles — un contrôle qui ne lit rien ne prouve rien",
        len(lignes_avec_un_nom) >= 1,
        f"{len(lignes_avec_un_nom)} ligne(s) en portent",
    )

    mauvais = constats(textes, noms)
    verifier(
        "aucun jeton de l'arbre ne ressemble à un nom des règles sans en être un",
        mauvais == [],
        "aucun écart"
        if not mauvais
        else "; ".join(
            f"{f}:{l} « {j} » (ressemblance {r} avec « {p} »)" for f, l, j, p, r in mauvais
        ),
    )

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
