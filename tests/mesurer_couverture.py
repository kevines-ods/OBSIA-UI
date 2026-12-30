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

Le seuil n'est **pas** recopié ici : il est lu dans le tableau de `CONSTRAINTS.md`,
sur la ligne qui nomme cette commande — celle-là même que `garde_plancher.py`
protège contre un desserrement. Un chiffre en deux exemplaires, c'est un chiffre
qu'on peut baisser d'un côté sans que l'autre s'en aperçoive. S'il est illisible,
la commande refuse de mesurer plutôt que d'en inventer un.

Usage :
    python3 tests/mesurer_couverture.py
    python3 tests/mesurer_couverture.py --seuil 85      # décision explicite, ponctuelle
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import contextlib
import glob
import json
import os
import re
import runpy
import subprocess
import sys
import threading
import time
import trace

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CIBLE = os.path.join(RACINE, "obsia_ui")
CONSTRAINTS = os.path.join(RACINE, "CONSTRAINTS.md")
# Le seuil est écrit à un seul endroit : le tableau de `CONSTRAINTS.md`. Le
# recopier ici — un `SEUIL_DEFAUT = 87.0` — rendait invisible le geste qui
# consiste à le baisser pour passer au vert : le tableau continuait d'annoncer 87,
# la commande acceptait 84, et rien ne comparait les deux. Ce que le garde
# protège, c'est la ligne du tableau ; c'est donc elle qu'il faut lire.
#
# Et on la lit par son **comparateur**, pas par sa position. Chercher le premier
# chiffre de la ligne faisait dépendre le seuil de l'ordre des mots : écrire
# « **≤ 3** zones encore sans test et **≥ 87 %** des instructions » dans la même
# cellule faisait tomber le seuil tenu de 87 % à 3 %, la commande annonçant
# « OK : au-dessus du seuil ». Le « 3 » de `python3`, dans la colonne « Vérifié
# par », ne porte rien : seul un nombre annoncé par un comparateur porte la règle.
# La discipline « premier chiffre », elle, n'était écrite nulle part.
#
# Le **sens** du comparateur compte aussi, pas seulement le nombre : cette
# commande compare une couverture à un **minimum** — elle écrit « au-dessus du
# seuil ». Une ligne qui annoncerait « **≤ 3 %** des instructions » ne porte donc
# pas un plancher à 3 % : elle est refusée, la lire comme un plancher serait
# inventer une règle que personne n'a écrite.
#
# Les deux lecteurs de ce tableau ne lisent pas de la même façon, et l'écart
# penche **dans les deux sens** — les deux cas mesurés le 2026-10-15. Le garde
# apparie les lignes **rang par rang** (même nombre de valeurs, même position) et
# lit le sens (`sens_du_seuil`) pour savoir si un changement desserre ou resserre :
# l'ordre **compte** pour lui. Cette commande-ci, non — elle prend **le nombre du
# comparateur**, où qu'il soit dans la ligne, et c'est ce qui ferme le trou
# silencieux. Elle exige de plus un **minimum** (« ≥ »), un plafond n'étant pas un
# plancher : retourner le comparateur (`≥ 87 %` → `≤ 87 %`, chiffre et rang
# intacts) laisse le garde **muet** — il rend « propre » — tandis que cette
# commande **refuse** la ligne. À l'inverse, insérer un nombre avant le seuil la
# laisse indifférente là où le garde crie au seuil desserré — ce faux constat se
# **conteste** — et pas ici : le garde vit dans OBSIA, servi à cette CI par
# le dépôt public `kevines-ods/OBSIA` ; en tracer une exception ici ne serait que le
# premier des mauvais leviers, le suivant étant d'éteindre le travail
# `plancher`. L'exception que le garde conseille alors apparie sur (règle,
# fichier) et ferait taire **tous** les « seuil-desserre » de ce fichier.
_SEUIL = re.compile(r"([≥≤])[\s*]*(\d+(?:[.,]\d+)?)")


class SeuilIntrouvable(Exception):
    """Le seuil tenu pour cette commande n'est pas lisible dans `CONSTRAINTS.md`."""


def seuil_du_tableau(chemin: str, commande: str) -> float:
    """Le seuil tenu, lu dans le tableau de `CONSTRAINTS.md`.

    La ligne est reconnue par le nom de cette commande — ce que la colonne
    « Vérifié par » du tableau écrit déjà. C'est la même ligne que le garde
    protège, lue autrement que lui. Le nombre qui porte la règle est celui
    qu'annonce un comparateur, quel que soit son rang dans la ligne : celle-ci en
    porte d'autres — le « 3 » de `python3` — qui ne portent rien. Ce comparateur
    doit dire un **minimum** (« ≥ 87 % ») : cette commande compare une couverture
    à un plancher, et un « ≤ » n'y serait pas un plancher plus bas, mais une
    autre règle (le gras entre l'opérateur et le nombre, lui, est toléré :
    `≥ **87 %**` se lit comme `≥ 87 %`). Une ligne qui annonce deux comparateurs
    est refusée : on ne devine pas lequel gouverne.
    """
    if not os.path.isfile(chemin):
        raise SeuilIntrouvable(f"{os.path.relpath(chemin, RACINE)} est absent")

    with open(chemin, encoding="utf-8") as fichier:
        lignes = [
            ligne
            for ligne in fichier
            if ligne.startswith("|") and ("≥" in ligne or "≤" in ligne) and commande in ligne
        ]

    relatif = os.path.relpath(chemin, RACINE)
    if not lignes:
        raise SeuilIntrouvable(f"aucune ligne du tableau de {relatif} ne porte « {commande} »")
    if len(lignes) > 1:
        raise SeuilIntrouvable(
            f"{len(lignes)} lignes du tableau de {relatif} portent « {commande} » : "
            "laquelle porte le seuil ?"
        )

    seuils = _SEUIL.findall(lignes[0])
    if not seuils:
        raise SeuilIntrouvable(
            f"la ligne de « {commande} » n'annonce aucun seuil après un « ≥ » ou un « ≤ »"
        )
    if len(seuils) > 1:
        ecrits = " », « ".join(f"{sens} {ecrit}" for sens, ecrit in seuils)
        raise SeuilIntrouvable(
            f"{len(seuils)} seuils (« {ecrits} ») sur la ligne de « {commande} » : "
            "lequel porte la règle ?"
        )
    sens, ecrit = seuils[0]
    if sens != "≥":
        raise SeuilIntrouvable(
            f"la ligne de « {commande} » annonce « {sens} {ecrit} » : ce n'est pas un "
            "minimum, et cette commande compare une couverture à un plancher"
        )
    return float(ecrit.replace(",", "."))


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
    # Le script doit se croire lancé comme le README le demande — `python3
    # tests/test_X.py` — et non avec les options de cette commande : une suite
    # qui lit `sys.argv` (les `unittest.main()`, par exemple) recevait
    # `--traceur` et sortait en 2, ce qui rendait la mesure impossible pour
    # tout le dépôt. `runpy` ne touche pas à `sys.argv` ; c'est donc à nous de
    # le poser. Mais ce `sys.argv` a effacé la trace de ce qui a relancé la
    # suite : elle ne voit plus `--traceur`. Le marqueur d'environnement
    # `OBSIA_UI_TRACEUR` dit alors ce que `sys.argv` ne peut plus dire — posé
    # ici, retiré après ; les suites qui s'en soucient l'acceptent comme
    # `--traceur` (voir `test_nom_des_regles.py`).
    sys.argv = [os.path.abspath(script)]
    os.environ["OBSIA_UI_TRACEUR"] = "1"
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
        os.environ.pop("OBSIA_UI_TRACEUR", None)
        sys.settrace(None)
        threading.settrace(None)

    # Un fil de requête encore vivant continue de tracer pendant qu'on lit les
    # comptes, et le dictionnaire change alors de taille sous l'itération
    # (`RuntimeError: dictionary changed size during iteration`) : vu une fois sur
    # la mesure du plancher. On relit un petit nombre de fois **en le disant** —
    # un silence ferait passer une mesure douteuse pour une mesure sûre — et
    # au-delà on laisse l'erreur remonter plutôt que de rendre un chiffre faux.
    comptes: dict[tuple[str, int], int] | None = None
    derniere: RuntimeError | None = None
    for essai in range(5):
        try:
            comptes = dict(traceur.results().counts.items())
            break
        except RuntimeError as erreur:
            derniere = erreur
            print(f"comptes instables, relecture {essai + 1}/5", file=sys.stderr)
            time.sleep(0.2)
    if comptes is None:
        raise derniere  # type: ignore[misc]

    lignes: dict[str, set[int]] = {}
    for (chemin, numero), compte in comptes.items():
        absolu = os.path.abspath(chemin)
        if compte > 0 and absolu.startswith(CIBLE + os.sep):
            lignes.setdefault(absolu, set()).add(numero)
    # Le code de sortie du script remonte au parent : c'est lui qui décide si la
    # suite est verte. L'avaler ici ferait afficher « OK » sur une suite rouge,
    # c'est-à-dire un vert faux au seul endroit où le chiffre est produit.
    print(json.dumps({chemin: sorted(ls) for chemin, ls in lignes.items()}))
    return code_sortie


def tracer(script: str) -> subprocess.CompletedProcess:
    """Un script de tests, dans son processus, sous le traceur."""
    return subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--traceur", script],
        capture_output=True,
        text=True,
        cwd=RACINE,
    )


def executer_la_suite(
    parallele: int = 1,
) -> tuple[list[str], dict[str, set[int]], dict[str, str], list[str]]:
    """Fait tourner chaque script de tests dans son processus, sous le traceur.

    `parallele` scripts à la fois (tranche CI du 2026-12-22) : chacun reste dans
    son processus, seul leur lancement se chevauche. Les résultats sont relus
    dans l'ordre des scripts, pas dans celui où ils finissent : la sortie et la
    liste des échecs ne dépendent pas de qui a gagné la course.
    """
    scripts = sorted(glob.glob(os.path.join(RACINE, "tests", "test_*.py")))
    executees: dict[str, set[int]] = {}
    sorties: dict[str, str] = {}
    en_echec: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=parallele) as pool:
        resultats = list(pool.map(tracer, scripts))
    for script, resultat in zip(scripts, resultats):
        nom = os.path.basename(script)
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
    """Une masse nulle n'a pas de pourcentage : c'est un refus, pas un 100 %."""
    if not instructions:
        raise ValueError("aucune instruction mesurée : il n'y a pas de pourcentage à rendre")
    return nombre(100 * couvertes / instructions)


def nombre(valeur: float) -> str:
    return f"{valeur:.1f}".replace(".", ",")


def _au_moins_un(texte: str) -> int:
    """Un nombre de scripts à la fois : 0 n'en lancerait aucun."""
    valeur = int(texte)
    if valeur < 1:
        raise argparse.ArgumentTypeError("au moins 1")
    return valeur


def main() -> int:
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("--seuil", type=float, default=None,
                           help="couverture minimale acceptée, en %% (défaut : le "
                                "tableau de CONSTRAINTS.md, sur la ligne qui nomme "
                                "cette commande)")
    analyseur.add_argument("--parallele", type=_au_moins_un, default=1, metavar="N",
                           help="scripts mesurés à la fois (défaut : 1, l'un après "
                                "l'autre)")
    analyseur.add_argument("--traceur", metavar="SCRIPT",
                           help="interne : exécuter un script de test sous le traceur")
    options = analyseur.parse_args()

    if options.traceur:
        return mesurer_un_script(options.traceur)

    if options.seuil is None:
        try:
            seuil = seuil_du_tableau(CONSTRAINTS, os.path.basename(__file__))
        except SeuilIntrouvable as erreur:
            print(f"ÉCHEC : le seuil est introuvable — {erreur}.")
            print("Un chiffre qu'on ne peut pas lire ne protège rien : on refuse de "
                  "mesurer sans lui plutôt que d'en inventer un.")
            return 1
        origine = os.path.relpath(CONSTRAINTS, RACINE)
        du_tableau = seuil
        tableau_illisible = None
    else:
        seuil = options.seuil
        origine = "donné par --seuil"
        try:
            du_tableau = seuil_du_tableau(CONSTRAINTS, os.path.basename(__file__))
            tableau_illisible = None
        except SeuilIntrouvable as erreur:
            du_tableau = None
            tableau_illisible = str(erreur)

    scripts, executees, sorties, en_echec = executer_la_suite(options.parallele)

    print(f"Couverture — {os.path.relpath(CIBLE, RACINE)}/")
    print(f"(suite : {len(scripts)} scripts, lancés comme le README le demande)")
    print(f"Seuil : {nombre(seuil)} %  ({origine})")
    # Un seuil donné à la main peut légitimement contredire le tableau — mais il ne
    # le fait jamais en silence : c'est la seule baisse qui n'apparaîtrait dans
    # aucun diff, le garde ne regardant que les lignes de `CONSTRAINTS.md`.
    if du_tableau is not None and du_tableau != seuil:
        ecart = seuil - du_tableau
        print(f"        le tableau porte {nombre(du_tableau)} % : celui-ci est "
              f"{nombre(abs(ecart))} point(s) "
              f"{'plus bas' if ecart < 0 else 'plus haut'}.")
    elif tableau_illisible is not None:
        print(f"        et le tableau n'est pas lisible pour comparer — {tableau_illisible}.")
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

    # Les deux refus passent **avant** l'affichage : dans les deux cas, un chiffre
    # affiché serait faux, et « 100 % » le plus beau des chiffres faux.
    if en_echec:
        print(f"Suite en échec ({', '.join(en_echec)}) — la couverture ne dit rien tant "
              "que ces scripts ne passent pas :")
        for nom in en_echec:
            print(f"--- sortie de {nom} " + "-" * 30)
            print(sorties.get(nom, "").rstrip())
        return 1

    if not scripts or not detail:
        print(f"ÉCHEC : rien à mesurer — {len(scripts)} script(s) de test pour "
              f"{total_instructions} instruction(s) sous "
              f"{os.path.relpath(CIBLE, RACINE)}/.")
        print("Moins on mesure, plus le chiffre est beau : une masse vide vaudrait "
              "100 %. Le paquet a-t-il changé de nom ou d'emplacement ?")
        return 1

    for nom, couvertes, instructions in detail:
        print(f"  {pourcentage(couvertes, instructions):>5} %  "
              f"{couvertes:>4}/{instructions:<4}  {nom}")

    print()
    total = 100 * total_couvertes / total_instructions
    print(f"Total : {pourcentage(total_couvertes, total_instructions)} % des instructions "
          f"({total_couvertes}/{total_instructions})")

    if total < seuil:
        print()
        print(f"ÉCHEC : {pourcentage(total_couvertes, total_instructions)} % < "
              f"{nombre(seuil)} % — on couvre, ou on écrit "
              "l'exception dans CONSTRAINTS.md.")
        return 1

    print("OK : au-dessus du seuil.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

