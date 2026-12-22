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
- un seuil lu par sa **place** dans la ligne : la commande prenait le premier
  chiffre venu, si bien qu'écrire « **≤ 3** zones encore sans test et **≥ 87 %**
  des instructions » dans la même cellule faisait tomber le seuil tenu de 87 % à
  3 %, la suite verte passant au-dessus. Le seuil se lit donc sur son
  **comparateur**, et **vers le haut seulement** : une ligne qui en annonce deux,
  ou un « ≤ » — un plafond n'est pas un plancher — est un refus ;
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
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESUREUR = os.path.join(RACINE, "tests", "mesurer_couverture.py")

# La commande elle-même, importée : le contrôle de lisibilité du tableau doit lire
# le **vrai** `CONSTRAINTS.md` avec le **vrai** lecteur, pas une copie.
sys.path.insert(0, os.path.join(RACINE, "tests"))
import mesurer_couverture  # noqa: E402  (après RACINE, exprès)

ECHECS: list[str] = []

# Le tableau du dépôt jetable : même forme que `CONSTRAINTS.md`, et la ligne de la
# couverture nomme la commande, comme là-bas — c'est par ce nom qu'elle se trouve.
TABLEAU = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≥ {seuil} %** des instructions | `python3 tests/mesurer_couverture.py` | fin de tranche |
| Dépendances | **≤ 1** paquet tiers | `requirements.txt`, lu en revue | chaque revue |
"""

# Un second tableau qui nomme la commande **deux fois** : sans refus, c'est la
# première ligne du fichier qui déciderait du seuil, en silence.
#
# La ligne est ajoutée **après** le tableau, pas dedans : le lecteur ne retient que
# les lignes préfixées d'un `|`, l'emplacement du doublon lui est donc indifférent,
# et ce contrôle éprouve le refus, pas la mise en page. Il faudrait la déplacer
# dans le tableau le jour où la lecture exigerait d'être sous un en-tête.
TABLEAU_DEUXIEME_LIGNE = (
    "| Couverture (doublon) | **≥ 90 %** des instructions "
    "| `python3 tests/mesurer_couverture.py` | fin de tranche |\n"
)

# Un tableau bien formé, mais dont aucune ligne ne nomme la commande.
TABLEAU_SANS_LA_LIGNE = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≥ 80 %** des instructions | le script de couverture | fin de tranche |
| Dépendances | **≤ 1** paquet tiers | `requirements.txt` | chaque revue |
"""

# Trois tableaux qui annoncent tous le même 87 %, autrement. Tant que le lecteur
# prenait le **premier** chiffre de la ligne — et `python3` en porte un — les trois
# se lisaient « 3 % » et laissaient passer la suite verte du dépôt jetable.
TABLEAU_RANG = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **3** zones encore sans test, et **≥ 87 %** des instructions | `python3 tests/mesurer_couverture.py` | fin de tranche |
"""

TABLEAU_DEUX_SEUILS = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≤ 3** zones encore sans test, et **≥ 87 %** des instructions | `python3 tests/mesurer_couverture.py` | fin de tranche |
"""

TABLEAU_COMPARATEUR_SANS_NOMBRE = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≥** le plancher annoncé plus haut | `python3 tests/mesurer_couverture.py` | fin de tranche |
"""

TABLEAU_PLAFOND = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≤ 3 %** d'instructions non couvertes | `python3 tests/mesurer_couverture.py` | fin de tranche |
"""

# Celle-ci n'est pas une preuve mais une **garde de non-régression** : elle tient
# sur les deux lecteurs, et elle échouerait si le nombre devait de nouveau toucher
# le comparateur à la lettre. Le gras entre les deux refuse-t-il la ligne ? Non :
# c'est une mise en forme, pas une ambiguïté.
TABLEAU_GRAS_ENTRE = """# Plancher de qualité — dépôt jetable

| Dimension | Règle tenue | Vérifié par | Quand |
| --- | --- | --- | --- |
| Couverture | **≥** **87 %** des instructions | `python3 tests/mesurer_couverture.py` | fin de tranche |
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

from obsia_ui import valeur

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


def ecrire_tableau(depot: str, texte: str) -> None:
    """Écrit un tableau sur mesure — pour les lignes tordues, écrites à la main."""
    with open(os.path.join(depot, "CONSTRAINTS.md"), "w", encoding="utf-8") as f:
        f.write(texte)


def monter_depot_jetable() -> str:
    """Un dépôt minuscule : un paquet couvert à 80 %, la commande, un test vert."""
    depot = tempfile.mkdtemp(prefix="obsia-plancher-couverture-")
    os.makedirs(os.path.join(depot, "obsia_ui"))
    os.makedirs(os.path.join(depot, "tests"))
    with open(os.path.join(depot, "obsia_ui", "valeur.py"), "w", encoding="utf-8") as f:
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


def scripts_du_texte(texte: str) -> set[str]:
    """Les scripts de test qu'un workflow **lance**.

    Deux pièges, tous deux éprouvés sur un texte synthétique : une ligne
    commentée garde le nom du script — « la CI les lance » serait alors faux
    alors qu'elle ne les lance plus, la forme même du défaut que ce contrôle
    existe pour empêcher — et une simple **mention** n'est pas un lancement :
    `py_compile`, `echo`, ou un nom cité après un `#` de fin de ligne
    compteraient à tort. On n'accepte donc qu'un appel `python3 tests/test_….py`.
    """
    actives = [
        ligne for ligne in texte.splitlines() if not ligne.lstrip().startswith("#")
    ]
    return {
        os.path.basename(chemin)
        for chemin in re.findall(
            r"python3\s+(tests/test_[A-Za-z0-9_]+\.py)", "\n".join(actives)
        )
    }


def scripts_du_workflow() -> set[str]:
    """Les scripts de test que la CI lance **vraiment**, lus dans le workflow."""
    chemin = os.path.join(RACINE, ".github", "workflows", "verifier.yml")
    with open(chemin, encoding="utf-8") as fichier:
        return scripts_du_texte(fichier.read())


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

    # --- 3 bis. deux lignes porteraient le nom de la commande : laquelle décide ?
    with open(os.path.join(depot, "CONSTRAINTS.md"), "w", encoding="utf-8") as f:
        f.write(TABLEAU.format(seuil=80) + TABLEAU_DEUXIEME_LIGNE)
    double = lancer(depot)
    verifier(
        "deux lignes porteraient le nom de la commande : elle refuse, plutôt que de "
        "laisser la première venue décider du seuil",
        double.returncode == 1 and "laquelle porte le seuil" in double.stdout,
        double.returncode,
    )

    # --- 3 ter. plus aucune ligne au nom de la commande
    with open(os.path.join(depot, "CONSTRAINTS.md"), "w", encoding="utf-8") as f:
        f.write(TABLEAU_SANS_LA_LIGNE)
    orpheline = lancer(depot)
    verifier(
        "aucune ligne du tableau ne nomme la commande : elle refuse aussi",
        orpheline.returncode == 1 and "ne porte" in orpheline.stdout,
        orpheline.returncode,
    )
    ecrire_constraints(depot, 80)

    # --- 3 quater. le seuil se lit sur son comparateur, pas à sa place
    #
    # Le repère du dépôt jetable est 80 % : les trois tableaux ci-dessous disent
    # donc 87 %, et chacun doit faire sortir la commande en 1. Tant qu'elle prenait
    # le premier chiffre de la ligne, les trois se lisaient « 3 % » — le « 3 » de
    # `python3` suffisait — et elle rendait « OK : au-dessus du seuil ».
    ecrire_tableau(depot, TABLEAU_RANG)
    apres_un_autre_nombre = lancer(depot)
    verifier(
        "un nombre écrit avant le seuil, dans la même cellule, ne prend pas sa place : "
        "c'est le chiffre annoncé par le comparateur qui est lu",
        apres_un_autre_nombre.returncode == 1
        and "Seuil : 87,0 %" in apres_un_autre_nombre.stdout
        and "OK : au-dessus du seuil." not in apres_un_autre_nombre.stdout,
        next(
            (l for l in apres_un_autre_nombre.stdout.splitlines() if "Seuil" in l),
            "aucun seuil annoncé",
        ),
    )

    ecrire_tableau(depot, TABLEAU_DEUX_SEUILS)
    deux_seuils = lancer(depot)
    verifier(
        "deux seuils sur la ligne de la commande : elle refuse, plutôt que de laisser "
        "le premier venu gouverner",
        deux_seuils.returncode == 1 and "lequel porte la règle" in deux_seuils.stdout,
        deux_seuils.returncode,
    )

    ecrire_tableau(depot, TABLEAU_COMPARATEUR_SANS_NOMBRE)
    sans_nombre = lancer(depot)
    verifier(
        "un comparateur qui n'annonce aucun nombre ne donne pas de seuil : elle refuse "
        "aussi, plutôt que d'en inventer un",
        sans_nombre.returncode == 1 and "aucun seuil" in sans_nombre.stdout,
        sans_nombre.returncode,
    )

    ecrire_tableau(depot, TABLEAU_PLAFOND)
    plafond = lancer(depot)
    verifier(
        "un « ≤ » sur la ligne de la commande n'est pas un plancher plus bas : elle "
        "refuse, plutôt que de lire un plafond comme un minimum",
        plafond.returncode == 1
        and "ce n'est pas un minimum" in plafond.stdout
        and "OK : au-dessus du seuil." not in plafond.stdout,
        plafond.returncode,
    )

    # Celle-ci ne compte pas avec les preuves : elle tient sur les deux lecteurs,
    # c'est une garde de non-régression — le gras entre l'opérateur et le nombre
    # est une mise en forme, pas une ambiguïté, et il ne doit pas faire refuser.
    ecrire_tableau(depot, TABLEAU_GRAS_ENTRE)
    gras = lancer(depot)
    verifier(
        "un gras entre le comparateur et son nombre ne change pas le seuil lu, et ne "
        "fait pas refuser la ligne",
        gras.returncode == 1 and "Seuil : 87,0 %" in gras.stdout,
        next((l for l in gras.stdout.splitlines() if "Seuil" in l), "aucun seuil annoncé"),
    )
    ecrire_constraints(depot, 80)

    # --- 4. un seuil donné à la main reste une décision explicite, et bruyante
    seuil = lancer(depot, "--seuil", "95")
    verifier(
        "un seuil non tenu fait sortir en 1 en nommant l'exception",
        seuil.returncode == 1 and "ÉCHEC" in seuil.stdout and "exception" in seuil.stdout,
        seuil.returncode,
    )
    verifier(
        "et l'écart avec le tableau est imprimé : c'est la seule baisse qu'aucun diff "
        "ne montre, elle ne peut pas être muette",
        "le tableau porte 80,0 %" in seuil.stdout and "15,0 point" in seuil.stdout,
        next((l for l in seuil.stdout.splitlines() if "tableau porte" in l), "absent"),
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
    verifier(
        "et un script commenté dans le workflow ne compte pas comme lancé : il garde son "
        "nom alors que la CI ne le lance plus — la forme même du défaut que ce contrôle "
        "existe pour empêcher",
        scripts_du_texte(
            "      python3 tests/test_actif.py\n"
            "      # python3 tests/test_desactive.py   # instable, à réactiver\n"
            "# python3 tests/test_desactive_aussi.py\n"
        )
        == {"test_actif.py"},
        "ligne commentée = non lancé",
    )
    verifier(
        "et une simple mention n'est pas un lancement : `py_compile`, `echo`, ou un nom "
        "cité après un `#` de fin de ligne compteraient à tort si l'on cherchait le nom "
        "au lieu de l'appel",
        scripts_du_texte(
            "      python3 tests/test_actif.py\n"
            "      python3 -m py_compile tests/test_compile.py\n"
            "      echo tests/test_cite.py\n"
            "      python3 tests/test_actif.py  # et pas tests/test_apres_diese.py\n"
        )
        == {"test_actif.py"},
        "mention ≠ lancement",
    )

    # --- 8. le tableau RÉEL reste lisible par le lecteur de la commande
    #
    # Limite, écrite ici pour qu'on ne la lise pas comme un cliquet : cette
    # vérification borne « illisible » et « absurde » — aucune ligne au nom de la
    # commande, plusieurs lignes, valeur hors de 0–100 — elle ne borne **pas**
    # « baissé ». Un tableau bien formé à 1 % la passe comme il passe la commande :
    # le seuil n'a pas de cliquet, seule la revue le voit descendre. Ce contrôle
    # supprime la découverte *tardive* d'un tableau cassé, pas la valeur basse.
    try:
        reelle = mesurer_couverture.seuil_du_tableau(
            mesurer_couverture.CONSTRAINTS,
            os.path.basename(mesurer_couverture.__file__),
        )
        lisible = f"{mesurer_couverture.nombre(reelle)} %"
    except mesurer_couverture.SeuilIntrouvable as erreur:
        reelle = None
        lisible = str(erreur)
    verifier(
        "le vrai CONSTRAINTS.md reste lisible par la commande — la valeur n'est pas "
        "écrite ici, on vérifie seulement qu'elle se lit",
        reelle is not None and 0 < reelle <= 100,
        lisible,
    )

    # --- 9. les suites que la mesure relance s'y prêtent
    #
    # `mesurer_couverture.py` relance chaque suite avec `--traceur <chemin>`.
    # Deux d'entre elles ne s'y prêtaient pas, et la couverture ne rendait donc
    # rien du tout en CI (mesuré le 2026-11-05) : `test_adresse_appairage.py`
    # passait l'argument à `unittest.main()`, qui le refusait comme inconnu, et
    # `test_nom_des_regles.py` sortait en 1 parce qu'en CI la règle du plancher
    # est supposée posée — or, sous le traceur, aucune règle n'est posée.
    for suite in ("test_adresse_appairage.py", "test_nom_des_regles.py"):
        trace = subprocess.run(
            [sys.executable, os.path.join(RACINE, "tests", suite), "--traceur", os.devnull],
            capture_output=True, text=True, timeout=300, cwd=RACINE,
            env={**os.environ, "CI": "1"},
        )
        verifier(
            f"{suite} se laisse relancer sous le traceur de la couverture",
            trace.returncode == 0,
            f"code {trace.returncode} — {(trace.stdout + trace.stderr).strip()[-200:]}",
        )

    # --- 10. le marqueur OBSIA_UI_TRACEUR est gardé
    #
    # `mesurer_un_script` efface `sys.argv` avant de relancer la suite : le
    # marqueur d'environnement dit alors ce que `--traceur` disait, et les
    # suites qui s'en soucient l'acceptent à sa place. Aucune épreuve ne le
    # gardait (relecture #306, mineur 3). Tout se joue en SOUS-PROCESSUS, comme
    # `executer_la_suite` : un appel imbriqué remplacerait le traceur de la
    # mesure qui, elle-même, relance cette suite — et couperait sa trace en
    # sortant (relecture de la tranche B). Un conducteur rapporte le code de
    # sortie de la suite factice ET l'état du marqueur après coup, dans un
    # fichier : rien ne se lit sur la sortie du sous-processus.
    env_sans_marqueur = {k: v for k, v in os.environ.items() if k != "OBSIA_UI_TRACEUR"}
    with tempfile.TemporaryDirectory() as dossier_marqueur:
        suite_marqueur = os.path.join(dossier_marqueur, "suite_marqueur.py")
        with open(suite_marqueur, "w", encoding="utf-8") as f:
            f.write("import os, sys\n"
                    "sys.exit(0 if os.environ.get('OBSIA_UI_TRACEUR') == '1' else 3)\n")
        suite_echoue = os.path.join(dossier_marqueur, "suite_echoue.py")
        with open(suite_echoue, "w", encoding="utf-8") as f:
            f.write("import sys\nsys.exit(1)\n")
        suite_leve = os.path.join(dossier_marqueur, "suite_leve.py")
        with open(suite_leve, "w", encoding="utf-8") as f:
            f.write("raise RuntimeError('épreuve : la suite lève')\n")
        conducteur = os.path.join(dossier_marqueur, "conducteur.py")
        with open(conducteur, "w", encoding="utf-8") as f:
            f.write("import os, sys\n"
                    "suite, releve, chemin_tests = sys.argv[1:4]\n"
                    "sys.path.insert(0, chemin_tests)\n"
                    "import mesurer_couverture\n"
                    "code = 0\n"
                    "try:\n"
                    "    code = mesurer_couverture.mesurer_un_script(suite)\n"
                    "except BaseException:\n"
                    "    code = -1\n"
                    "with open(releve, 'w') as sortie:\n"
                    "    sortie.write(f\"CODE={code} MARQUEUR={1 if os.environ.get('OBSIA_UI_TRACEUR') else 0}\\n\")\n")
        releve = os.path.join(dossier_marqueur, "releve.txt")

        def mesurer_au_loin(suite):
            subprocess.run([sys.executable, conducteur, suite, releve, os.path.join(RACINE, "tests")],
                           capture_output=True, text=True, timeout=300, cwd=RACINE,
                           env=env_sans_marqueur, check=True)
            with open(releve, encoding="utf-8") as f:
                return f.read().strip()

        # Un seul lancement par suite : le détail d'un échec doit parler du
        # passage qui a échoué, pas d'un second passage (relecture).
        releve_marqueur = mesurer_au_loin(suite_marqueur)
        verifier("sous la mesure, le marqueur OBSIA_UI_TRACEUR est posé puis retiré",
                 releve_marqueur == "CODE=0 MARQUEUR=0",
                 releve_marqueur)
        releve_echec = mesurer_au_loin(suite_echoue)
        verifier("le marqueur part même quand la suite mesurée échoue",
                 releve_echec == "CODE=1 MARQUEUR=0",
                 releve_echec)
        releve_leve = mesurer_au_loin(suite_leve)
        verifier("le marqueur part même quand la suite mesurée lève (chemin de l'exception)",
                 releve_leve == "CODE=-1 MARQUEUR=0",
                 releve_leve)
    # La voie du marqueur, éprouvée sur une vraie suite : `test_nom_des_regles`
    # ne passe sous CI que si `--traceur` est dans `sys.argv` ou si le marqueur
    # est posé — or la mesure efface `sys.argv`, c'est donc lui qui tient la
    # voie. Les deux lancements partent d'un environnement explicite d'où le
    # marqueur est retiré, pour ne pas hériter du nôtre. Ils supposent que la
    # règle n'est PAS posée dans ce dépôt : si `.regle/` existe, la suite passe
    # la confrontation réelle et sort en 0 sans le marqueur — l'épreuve serait
    # un faux rouge. Elle se saute en le disant (relecture de la tranche B, m3).
    regles = os.path.join(RACINE, "tests", "test_nom_des_regles.py")
    if os.path.exists(os.path.join(RACINE, ".regle")):
        print("[SAUT] la voie du marqueur : `.regle/` est posée — test_nom_des_regles "
              "passe sans le marqueur, l'épreuve ne dirait rien ici.")
    else:
        r = subprocess.run([sys.executable, regles], capture_output=True, text=True,
                           timeout=300, cwd=RACINE,
                           env={**env_sans_marqueur, "CI": "1", "OBSIA_UI_TRACEUR": "1"})
        verifier("sans --traceur, le marqueur OBSIA_UI_TRACEUR tient la voie — test_nom_des_regles vert, message dit",
                 r.returncode == 0 and "Relancée par la mesure de couverture" in r.stdout + r.stderr,
                 f"code {r.returncode} — {(r.stdout + r.stderr).strip()[-200:]}")
        r = subprocess.run([sys.executable, regles], capture_output=True, text=True,
                           timeout=300, cwd=RACINE, env={**env_sans_marqueur, "CI": "1"})
        verifier("sans le marqueur ni --traceur, la même suite échoue — c'est bien lui qui tient la voie",
                 r.returncode == 1,
                 f"code {r.returncode} — {(r.stdout + r.stderr).strip()[-200:]}")

    # --- la mesure en parallèle (tranche CI du 2026-12-22) : 4 scripts à la
    # fois, le même chiffre et les mêmes refus qu'enchaînés.
    lent = os.path.join(tempfile.mkdtemp(prefix="obsia-plancher-parallele-"))
    os.makedirs(os.path.join(lent, "obsia_ui"))
    os.makedirs(os.path.join(lent, "tests"))
    with open(os.path.join(lent, "obsia_ui", "valeur.py"), "w", encoding="utf-8") as f:
        f.write(PAQUET)
    shutil.copy(MESUREUR, os.path.join(lent, "tests", "mesurer_couverture.py"))
    ecrire_constraints(lent, 80)
    for i in range(4):
        # Le dernier seul appelle `jamais_appelee` : les lignes de chaque
        # processus doivent s'additionner pour faire 100 %.
        appel = "valeur.jamais_appelee()" if i == 3 else "valeur.lire()"
        with open(os.path.join(lent, "tests", f"test_lent_{i}.py"), "w", encoding="utf-8") as f:
            f.write(
                "import os, sys, time\n"
                "sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))\n"
                "from obsia_ui import valeur\n"
                f"{appel}\n"
                "time.sleep(1.5)\n"
            )
    debut = time.monotonic()
    enchaine = lancer(lent)
    duree_enchainee = time.monotonic() - debut
    debut = time.monotonic()
    parallele = lancer(lent, "--parallele", "4")
    duree_parallele = time.monotonic() - debut
    total = [l for l in parallele.stdout.splitlines() if l.startswith("Total :")]
    verifier(
        "--parallele 4 : même total qu'enchaînée, lignes de tous les processus réunies",
        parallele.returncode == 0
        and "Total : 100,0 % des instructions (5/5)" in parallele.stdout
        and total == [l for l in enchaine.stdout.splitlines() if l.startswith("Total :")],
        f"parallèle : {total} ; enchaînée : code {enchaine.returncode}",
    )
    verifier(
        "--parallele 4 : les 4 scripts tournent vraiment en même temps",
        parallele.returncode == 0 and duree_parallele < duree_enchainee - 2.5,
        f"{duree_parallele:.1f} s en parallèle contre {duree_enchainee:.1f} s enchaînée",
    )
    with open(os.path.join(lent, "tests", "test_qui_echoue.py"), "w", encoding="utf-8") as f:
        f.write(TEST_QUI_ECHOUE)
    rouge = lancer(lent, "--parallele", "4")
    verifier(
        "--parallele 4 : une suite rouge refuse le chiffre, est nommée, et sa sortie se lit",
        rouge.returncode == 1
        and "Suite en échec (test_qui_echoue.py)" in rouge.stdout
        and "--- sortie de test_qui_echoue.py" in rouge.stdout
        and "Total :" not in rouge.stdout,
        rouge.stdout.strip().splitlines()[0] if rouge.stdout.strip() else "(rien)",
    )
    zero = lancer(lent, "--parallele", "0")
    verifier(
        "--parallele 0 est refusé — aucune suite ne tournerait",
        zero.returncode == 2,
        f"code {zero.returncode}",
    )
    shutil.rmtree(lent, ignore_errors=True)

    shutil.rmtree(depot, ignore_errors=True)
    shutil.rmtree(vide, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
