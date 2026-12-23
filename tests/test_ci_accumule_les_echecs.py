#!/usr/bin/env python3
"""La CI lance **toutes** les suites, et les échecs s'accumulent.

`verifier.yml` appelait ses ~85 suites dans un seul `run:` exécuté par `bash -e` :
la première en échec arrêtait le bloc. Sur `main`, c'est la 23e
(`test_mode_simple_retire.py`, Chromium sans port DevTools) — donc les suites
déclarées après, dont `test_reveil_sous_agent.py` et
`test_file_sous_agents_page.py`, n'ont **jamais** tourné en CI, et leur vert
n'existait que sur ma machine. Un contrôle qu'on croit tenu n'est pas un contrôle.

Ce script éprouve les deux moitiés du correctif :

- la **liste** — chaque invocation de suite du workflow passe par `lancer`, le
  mécanisme est sourcé, et `bilan` est la dernière commande ;
- le **mécanisme** — `tests/accumuler_les_echecs.sh` est sourcé pour de vrai,
  avec de fausses suites : celle du milieu échoue, les trois doivent avoir
  tourné, le bilan doit nommer la seule fautive et l'étape doit échouer.

Un mécanisme qui avale un échec serait exactement le défaut qu'on corrige : il se
rejoue ici plutôt qu'il ne se relit.

Usage : python3 tests/test_ci_accumule_les_echecs.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(RACINE, ".github", "workflows", "verifier.yml")
MECANISME = os.path.join(RACINE, "tests", "accumuler_les_echecs.sh")

ECHECS: list[str] = []

#: Ce qui, dans le bloc, est une invocation de suite : c'est ce qui doit passer
#: par `lancer`. Les deux `py_compile` restent des portes d'entrée (on n'éprouve
#: pas un arbre qui ne compile pas) et ne sont donc pas visées.
SUITE = re.compile(r"(python3 tests/|node tests/)")

#: **Liste blanche** des lignes du bloc. Compter les suites au motif
#: `python3 tests/…` serait fail-open : une suite écrite `python3 -B tests/x.py`
#: ou `bash tests/x.sh` sans `lancer` passerait inaperçue et, sous `-e`,
#: tronquerait l'accumulation en silence — le défaut qu'on corrige, par une autre
#: porte (relecture #132, point 1). Ici, ce qui n'est pas prévu est refusé.
AUTORISEE = [
    re.compile(r"^lancer \S.*$"),
    re.compile(r"^source tests/accumuler_les_echecs\.sh$"),
    re.compile(r"^python3 -m py_compile \S+$"),
    re.compile(r"^find \S.*py_compile.*$"),
    re.compile(r"^bilan$"),
]


def lire(chemin: str) -> str:
    """Le fichier sans ses commentaires de ligne (même règle que
    test_ci_complete.py) : une ligne commentée ne s'exécute pas."""
    lignes = []
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            if ligne.lstrip().startswith("#"):
                continue
            lignes.append(ligne)
    return "".join(lignes)


def verifier(nom: str, condition: bool, detail: object = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def lire_si_present(chemin: str) -> str:
    """Un rouge doit se lire, pas planter : si le mécanisme n'a rien écrit, le
    critère dit [ÉCHEC] au lieu de lever."""
    if not os.path.isfile(chemin):
        return ""
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def lancer_mecanisme(
    repertoire: str,
    commandes: list[str],
    resume: str | None,
    environnement_extra: dict | None = None,
) -> subprocess.CompletedProcess:
    """Joue une étape réduite : les commandes données, puis `bilan`, sous le
    même shell que GitHub (`bash -eo pipefail`)."""
    script = os.path.join(repertoire, "etape.sh")
    with open(script, "w", encoding="utf-8") as f:
        f.write("set -eo pipefail\n")
        f.write(f'source "{MECANISME}"\n')
        for commande in commandes:
            f.write(f"lancer {commande}\n")
        f.write("bilan\n")
    environnement = dict(os.environ)
    # La CI pose PARALLELE sur l'étape des suites : hérité, il ferait tourner en
    # parallèle les épreuves du mode séquentiel. Chaque épreuve dit le sien.
    environnement.pop("PARALLELE", None)
    if resume is None:
        environnement.pop("GITHUB_STEP_SUMMARY", None)
    else:
        environnement["GITHUB_STEP_SUMMARY"] = resume
    environnement.update(environnement_extra or {})
    return subprocess.run(
        ["bash", script], cwd=repertoire, text=True, capture_output=True, env=environnement
    )


def fausse_suite(repertoire: str, nom: str, sortie: int, secondes: int = 0) -> str:
    """Une suite qui laisse une trace de son passage, puis rend son code."""
    marqueur = os.path.join(repertoire, "passages.txt")
    chemin = os.path.join(repertoire, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n")
        if secondes:
            f.write(f"sleep {secondes}\n")
        f.write(f'echo "{nom}" >> "{marqueur}"\n')
        f.write(f"exit {sortie}\n")
    return nom


def bloc_des_suites(contenu: str) -> list[str]:
    """Les lignes du `run: |` qui enchaîne les suites — et lui seul.

    Le fichier porte d'autres étapes (le plancher du diff, le nom des règles,
    dans un autre job) : elles ne sont pas ce bloc et ne doivent pas être
    jugées avec lui. La fin du bloc se lit à l'indentation, comme YAML la lit.
    """
    lignes = contenu.splitlines()
    debut = next(
        (
            i
            for i, ligne in enumerate(lignes)
            if ligne.strip().startswith("- name: Les suites")
        ),
        None,
    )
    if debut is None:
        return []
    i = debut
    while i < len(lignes) and not lignes[i].strip().startswith("run:"):
        i += 1
    if i >= len(lignes):
        return []
    retrait = len(lignes[i]) - len(lignes[i].lstrip())
    bloc = []
    for ligne in lignes[i + 1 :]:
        if ligne.strip() and (len(ligne) - len(ligne.lstrip())) <= retrait:
            break
        bloc.append(ligne)
    return [ligne.strip() for ligne in bloc if ligne.strip()]


def main() -> int:
    workflow = lire(WORKFLOW)
    bloc = bloc_des_suites(workflow)

    # ---- la liste -------------------------------------------------------
    mecanisme = lire(MECANISME) if os.path.isfile(MECANISME) else ""
    verifier(
        "le mécanisme existe et définit lancer et bilan",
        bool(re.search(r"^lancer\(\)", mecanisme, re.M))
        and bool(re.search(r"^bilan\(\)", mecanisme, re.M)),
        os.path.relpath(MECANISME, RACINE),
    )

    lignes_suites = [l for l in bloc if SUITE.search(l)]
    hors_mecanisme = [l for l in lignes_suites if not l.startswith("lancer ")]
    verifier(
        "le bloc des suites a été trouvé dans le workflow",
        bool(bloc),
        f"{len(bloc)} commande(s) dans le bloc",
    )
    verifier(
        "aucune ligne du bloc n'échappe à la liste blanche (lancer, source, py_compile, bilan)",
        bool(bloc) and not [l for l in bloc if not any(a.match(l) for a in AUTORISEE)],
        [l for l in bloc if not any(a.match(l) for a in AUTORISEE)][:3],
    )
    verifier(
        "chaque invocation de suite passe par lancer — aucune n'arrête le bloc",
        bool(lignes_suites) and not hors_mecanisme,
        f"{len(lignes_suites)} suite(s) lancée(s), {len(hors_mecanisme)} hors mécanisme"
        + (f" : {hors_mecanisme[:3]}" if hors_mecanisme else ""),
    )

    verifier(
        "le bloc source le mécanisme",
        "source tests/accumuler_les_echecs.sh" in bloc,
    )

    verifier(
        "bilan est la dernière commande du bloc — c'est lui qui fait échouer l'étape",
        bool(bloc) and bloc[-1] == "bilan",
        bloc[-1] if bloc else "(bloc vide)",
    )

    apres_bilan = (
        [l for l in bloc[bloc.index("bilan") + 1 :] if SUITE.search(l)]
        if "bilan" in bloc
        else lignes_suites
    )
    verifier(
        "aucune suite n'est lancée après bilan (elle ne compterait pas)",
        not apres_bilan,
        apres_bilan[:3],
    )

    # ---- la CI en parallèle (tranche du 2026-12-22) ---------------------
    # Une PR lançait deux CI de 55 min (`push` et `pull_request`), et la
    # couverture rejouait toutes les suites après elles, dans le même job.
    verifier(
        "push ne déclenche que sur main — une PR ne lance qu'une CI",
        bool(re.search(r"^  push:\n    branches: \[main\]$", workflow, re.M)),
    )
    verifier(
        "les suites tournent 4 à la fois (PARALLELE: 4 sur l'étape des suites)",
        bool(re.search(r"^ +PARALLELE: \"?4\"?$", workflow, re.M)),
    )
    verifier(
        "la couverture n'est plus dans le bloc des suites",
        bool(bloc) and not [l for l in bloc if "mesurer_couverture" in l],
    )
    verifier(
        "la couverture est un job à part, qui mesure 4 scripts à la fois",
        bool(re.search(r"^  couverture:$", workflow, re.M))
        and "python3 tests/mesurer_couverture.py --parallele 4" in workflow,
    )

    # ---- le mécanisme, joué pour de vrai --------------------------------
    with tempfile.TemporaryDirectory() as tmp:
        a = fausse_suite(tmp, "premiere.sh", 0)
        b = fausse_suite(tmp, "deuxieme.sh", 7)
        c = fausse_suite(tmp, "troisieme.sh", 0)
        resume = os.path.join(tmp, "resume.md")
        essai = lancer_mecanisme(tmp, [f"sh ./{a}", f"sh ./{b}", f"sh ./{c}"], resume)

        passages = lire_si_present(os.path.join(tmp, "passages.txt")).split()

        verifier(
            "une suite en échec n'empêche pas les suivantes de tourner",
            passages == [a, b, c],
            f"passages : {passages}",
        )
        verifier(
            "l'étape échoue quand une suite a échoué — et le dit",
            essai.returncode != 0 and "3 suite(s) lancée(s), 1 en échec" in essai.stdout,
            f"code {essai.returncode}",
        )
        bilan_ecrit = essai.stdout.split("en échec :")[-1]
        verifier(
            "le bilan compte les suites lancées et nomme la fautive, elle seule",
            "3 suite(s) lancée(s), 1 en échec" in essai.stdout
            and b in bilan_ecrit
            and a not in bilan_ecrit
            and c not in bilan_ecrit,
            essai.stdout.strip().splitlines()[-1] if essai.stdout.strip() else "(rien)",
        )
        verifier(
            "le code de sortie de la suite est dit, pas seulement son nom",
            "code 7" in essai.stdout,
        )
        verifier(
            "un groupe repliable par suite — le journal reste lisible",
            essai.stdout.count("::group::") == 3
            and essai.stdout.count("::endgroup::") == 3,
            f"{essai.stdout.count('::group::')} groupe(s) pour 3 suites",
        )
        verifier(
            "l'étiquette d'une suite est son nom de fichier, sans son chemin",
            f"::group::{b}" in essai.stdout,
            f"attendu ::group::{b}",
        )

        tableau = lire_si_present(resume)
        verifier(
            "la liste des suites en échec est écrite dans le résumé d'étape",
            b in tableau and a not in tableau,
            tableau.strip().replace("\n", " | "),
        )

    with tempfile.TemporaryDirectory() as tmp:
        a = fausse_suite(tmp, "premiere.sh", 0)
        b = fausse_suite(tmp, "deuxieme.sh", 0)
        essai = lancer_mecanisme(tmp, [f"sh ./{a}", f"sh ./{b}"], None)
        verifier(
            "tout vert : le bilan le dit et l'étape réussit",
            essai.returncode == 0 and "Toutes les suites ont réussi" in essai.stdout,
            f"code {essai.returncode}",
        )
        verifier(
            "et il compte les suites lancées — « 0 en échec » ne suffit pas s'il n'en a lancé aucune",
            "2 lancée(s)" in essai.stdout,
            essai.stdout.strip().splitlines()[-1] if essai.stdout.strip() else "(rien)",
        )

    # L'étiquette est le script, pas le dernier mot : `mesurer_couverture.py
    # --parallele 4` s'est d'abord appelé « 4 » dans le bilan (CI de la #355).
    with tempfile.TemporaryDirectory() as tmp:
        option = fausse_suite(tmp, "avec_option.sh", 5)
        for mode in ({}, {"PARALLELE": "4"}):
            essai = lancer_mecanisme(tmp, [f"sh ./{option} --parallele 4"], None, mode)
            verifier(
                "une suite lancée avec des options garde le nom de son script"
                + (" (en parallèle)" if mode else ""),
                f"::group::{option}" in essai.stdout
                and f"en échec : {option}" in essai.stdout,
                essai.stdout.strip().splitlines()[-1] if essai.stdout.strip() else "(rien)",
            )

    # Une suite qui pend ne doit pas manger les six heures du job : elle est
    # coupée, comptée en échec, et la suivante tourne.
    with tempfile.TemporaryDirectory() as tmp:
        lente = fausse_suite(tmp, "lente.sh", 0, secondes=5)
        apres = fausse_suite(tmp, "apres.sh", 0)
        essai = lancer_mecanisme(
            tmp, [f"sh ./{lente}", f"sh ./{apres}"], None, {"DELAI_SUITE": "1"}
        )
        passages = lire_si_present(os.path.join(tmp, "passages.txt")).split()
        verifier(
            "une suite qui pend est coupée, dite telle quelle, et la suivante tourne",
            essai.returncode != 0
            and "a dépassé le délai de 1s" in essai.stdout
            and passages == [apres],
            f"passages : {passages}",
        )

    # ---- le mécanisme en parallèle (PARALLELE > 1) -------------------------
    parallele = {"PARALLELE": "4"}
    with tempfile.TemporaryDirectory() as tmp:
        a = fausse_suite(tmp, "premiere.sh", 0)
        b = fausse_suite(tmp, "deuxieme.sh", 7)
        c = fausse_suite(tmp, "troisieme.sh", 0)
        resume = os.path.join(tmp, "resume.md")
        essai = lancer_mecanisme(
            tmp, [f"sh ./{a}", f"sh ./{b}", f"sh ./{c}"], resume, parallele
        )
        passages = lire_si_present(os.path.join(tmp, "passages.txt")).split()
        bilan_ecrit = essai.stdout.split("en échec :")[-1]
        verifier(
            "en parallèle, une suite en échec n'empêche pas les autres de tourner",
            sorted(passages) == sorted([a, b, c]),
            f"passages : {passages}",
        )
        verifier(
            "en parallèle, le bilan compte, nomme la seule fautive, et l'étape échoue",
            essai.returncode != 0
            and "3 suite(s) lancée(s), 1 en échec" in essai.stdout
            and b in bilan_ecrit and a not in bilan_ecrit and c not in bilan_ecrit,
            essai.stdout.strip().splitlines()[-1] if essai.stdout.strip() else "(rien)",
        )
        verifier(
            "en parallèle, le code de sortie est dit et chaque suite a son groupe",
            "code 7" in essai.stdout
            and essai.stdout.count("::group::") == 3
            and essai.stdout.count("::endgroup::") == 3
            and f"::group::{b}" in essai.stdout,
            f"{essai.stdout.count('::group::')} groupe(s)",
        )
        verifier(
            "en parallèle, la fautive est écrite dans le résumé d'étape",
            b in lire_si_present(resume) and a not in lire_si_present(resume),
        )

    # Au plus PARALLELE à la fois, et vraiment plusieurs à la fois : chaque
    # fausse suite se compte présente pendant une seconde.
    with tempfile.TemporaryDirectory() as tmp:
        en_cours = os.path.join(tmp, "en_cours")
        os.makedirs(en_cours)
        compte = os.path.join(tmp, "compte.txt")
        noms = []
        for i in range(6):
            nom = f"s{i}.sh"
            with open(os.path.join(tmp, nom), "w", encoding="utf-8") as f:
                f.write(
                    "#!/bin/sh\n"
                    f'touch "{en_cours}/{nom}"\n'
                    f'ls "{en_cours}" | wc -l >> "{compte}"\n'
                    "sleep 1\n"
                    f'ls "{en_cours}" | wc -l >> "{compte}"\n'
                    f'rm "{en_cours}/{nom}"\n'
                )
            noms.append(f"sh ./{nom}")
        essai = lancer_mecanisme(tmp, noms, None, {"PARALLELE": "2"})
        releves = [int(n) for n in lire_si_present(compte).split()]
        verifier(
            "PARALLELE=2 : jamais plus de 2 suites à la fois, et 2 atteintes",
            essai.returncode == 0 and releves and max(releves) == 2,
            f"présences relevées : {releves}",
        )
        verifier(
            "et les 6 lancées sont toutes comptées",
            "6 lancée(s)" in essai.stdout,
            essai.stdout.strip().splitlines()[-1] if essai.stdout.strip() else "(rien)",
        )

    # La sortie d'une suite n'est jamais mêlée à celle d'une autre : chaque
    # groupe ne contient que les lignes de sa suite.
    with tempfile.TemporaryDirectory() as tmp:
        noms = []
        for lettre in "xyz":
            nom = f"bavarde_{lettre}.sh"
            with open(os.path.join(tmp, nom), "w", encoding="utf-8") as f:
                f.write(
                    "#!/bin/sh\n"
                    "i=0\n"
                    'while [ $i -lt 200 ]; do echo "ligne-' + lettre + ' $i"; i=$((i+1)); done\n'
                )
            noms.append(f"sh ./{nom}")
        essai = lancer_mecanisme(tmp, noms, None, parallele)
        melees = []
        courant = None
        vues = {l: 0 for l in "xyz"}
        for ligne in essai.stdout.splitlines():
            if ligne.startswith("::group::"):
                courant = ligne[len("::group::bavarde_")][0]
            elif ligne.startswith("::endgroup::"):
                courant = None
            elif ligne.startswith("ligne-"):
                vues[ligne[6]] += 1
                if ligne[6] != courant:
                    melees.append(ligne)
        verifier(
            "en parallèle, chaque groupe ne porte que la sortie entière de sa suite",
            not melees and all(n == 200 for n in vues.values()),
            f"mêlées : {melees[:3]} ; lignes vues : {vues}",
        )

    # Une suite qui pend est coupée sans retenir les autres ; et `bilan`
    # attend la plus lente avant de juger.
    with tempfile.TemporaryDirectory() as tmp:
        lente = fausse_suite(tmp, "lente.sh", 0, secondes=5)
        apres = fausse_suite(tmp, "apres.sh", 0)
        essai = lancer_mecanisme(
            tmp, [f"sh ./{lente}", f"sh ./{apres}"], None,
            {"DELAI_SUITE": "1", **parallele},
        )
        passages = lire_si_present(os.path.join(tmp, "passages.txt")).split()
        verifier(
            "en parallèle, une suite qui pend est coupée au délai et dite telle quelle",
            essai.returncode != 0
            and "lente.sh a dépassé le délai de 1s" in essai.stdout
            and passages == [apres],
            f"passages : {passages}",
        )
    with tempfile.TemporaryDirectory() as tmp:
        vite = fausse_suite(tmp, "vite.sh", 0)
        tardive = fausse_suite(tmp, "tardive.sh", 3, secondes=2)
        essai = lancer_mecanisme(
            tmp, [f"sh ./{tardive}", f"sh ./{vite}"], None, parallele
        )
        passages = lire_si_present(os.path.join(tmp, "passages.txt")).split()
        verifier(
            "bilan attend la plus lente : son échec compte, même finie en dernier",
            essai.returncode != 0
            and sorted(passages) == sorted([vite, tardive])
            and "2 suite(s) lancée(s), 1 en échec" in essai.stdout
            and tardive in essai.stdout.split("en échec :")[-1],
            essai.stdout.strip().splitlines()[-1] if essai.stdout.strip() else "(rien)",
        )

    # Chaque suite garde son XDG jetable à elle, même lancée en même temps.
    with tempfile.TemporaryDirectory() as tmp:
        vus = os.path.join(tmp, "xdg.txt")
        noms = []
        for i in range(3):
            nom = f"xdg{i}.sh"
            with open(os.path.join(tmp, nom), "w", encoding="utf-8") as f:
                f.write(f'#!/bin/sh\necho "$XDG_RUNTIME_DIR" >> "{vus}"\nsleep 1\n')
            noms.append(f"sh ./{nom}")
        prive = os.path.join(tmp, "xdg-reel")
        os.makedirs(prive, mode=0o700)
        essai = lancer_mecanisme(
            tmp, noms, None, {"XDG_RUNTIME_DIR": prive, **parallele}
        )
        dossiers = lire_si_present(vus).split()
        verifier(
            "en parallèle, chaque suite a son propre XDG jetable, retiré après",
            essai.returncode == 0
            and len(dossiers) == 3 and len(set(dossiers)) == 3
            and prive not in dossiers
            and not any(os.path.exists(d) for d in dossiers),
            f"XDG vus : {dossiers}",
        )

    # ---- sockets mortes (2026-11-16) : le XDG d'une suite est jetable.
    # Le mécanisme donne à chaque suite un `$XDG_RUNTIME_DIR` temporaire, 0700,
    # jamais sous le coffre, supprimé après — même quand `timeout` tue la
    # suite sous SIGTERM (le cas qui laissait des sockets mortes dans le vrai
    # tmpfs). L'étape tourne ici avec le VRAI XDG : un XDG non isolé se verrait.
    # Le « vrai » XDG est un dossier privé à cette suite, pas celui de
    # l'utilisateur : partagé, ce dernier se remplissait des relais des suites
    # voisines lancées en même temps, et le contrôle « obsia-bac ne gagne
    # rien » tombait sans que le mécanisme y soit pour rien (tranche CI du
    # 2026-12-22). L'épreuve reste la même : un XDG non isolé s'y verrait.
    with tempfile.TemporaryDirectory() as xdg_prive:
        os.chmod(xdg_prive, 0o700)
        _sockets_mortes(xdg_prive)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


def _sockets_mortes(vrai_xdg: str) -> None:
    if vrai_xdg:
        obsia_bac = os.path.join(vrai_xdg, "obsia-bac")
        avant_vrai = set(os.listdir(obsia_bac)) if os.path.isdir(obsia_bac) else set()
        with tempfile.TemporaryDirectory() as tmp:
            coffre = os.path.join(tmp, "coffre")
            os.makedirs(coffre)
            signature = os.path.join(tmp, "xdg-vu.txt")
            tueur = os.path.join(tmp, "tueur.py")
            # La fausse suite : elle démarre un relais (socket sous le XDG
            # qu'on lui donne), rend la main de son état, puis pend — `timeout`
            # la tue sous SIGTERM, son atexit ne court pas.
            with open(tueur, "w", encoding="utf-8") as f:
                f.write(
                    "import os, sys, time\n"
                    "sys.path.insert(0, " + repr(RACINE) + ")\n"
                    "xdg = os.environ.get('XDG_RUNTIME_DIR', '')\n"
                    "with open(" + repr(signature) + ", 'w') as f:\n"
                    "    f.write(xdg + ' ' + oct(os.stat(xdg).st_mode)[-3:])\n"
                    "os.makedirs(os.path.join(" + repr(tmp) + ", 'donnees'))\n"
                    "from obsia_ui import relais\n"
                    "r = relais.Relais(os.path.join(" + repr(tmp) + ", 'donnees'))\n"
                    "r.demarrer()\n"
                    "time.sleep(600)\n"
                )
            # TMPDIR au cœur du coffre : mktemp ne doit pas y suivre (jamais
            # un XDG sous le coffre, revue #205).
            tmpdir_coffre = os.path.join(coffre, "tmp")
            os.makedirs(tmpdir_coffre)
            essai = lancer_mecanisme(
                tmp, [f"python3 {tueur}"], None,
                {"DELAI_SUITE": "3",
                 "XDG_RUNTIME_DIR": vrai_xdg,
                 "OBSIA_VAULT_PATH": coffre,
                 "TMPDIR": tmpdir_coffre},
            )
            # avant l'échange, replacer un XDG réel cohérent pour les étapes suivantes
            passe = lire_si_present(signature).split()
            verifier(
                "la suite tuée tournait sous un XDG temporaire, pas le vrai",
                len(passe) >= 2 and passe[0] != vrai_xdg and os.path.isabs(passe[0]),
                lire_si_present(signature) or "(rien écrit : suite morte trop tôt ?)",
            )
            verifier(
                "le XDG temporaire était en 0700",
                len(passe) >= 2 and passe[1] == "700",
                lire_si_present(signature),
            )
            verifier(
                "le XDG temporaire ne vit jamais sous le coffre (TMPDIR y vit)",
                len(passe) >= 2
                and os.path.commonpath([os.path.abspath(passe[0]),
                                        os.path.abspath(coffre)])
                != os.path.abspath(coffre),
                lire_si_present(signature),
            )
            verifier(
                "le XDG temporaire part après la suite tuée — la socket morte avec",
                len(passe) >= 2 and not os.path.exists(passe[0]),
                passe[0] if passe else "?",
            )
        apres_vrai = set(os.listdir(obsia_bac)) if os.path.isdir(obsia_bac) else set()
        verifier(
            "le vrai obsia-bac ne gagne rien d'une suite tuée par timeout",
            apres_vrai == avant_vrai,
            f"+{sorted(apres_vrai - avant_vrai)[:3]}",
        )
        verifier(
            "une suite coupée au délai est dite dépassée — et l'étape échoue",
            essai.returncode != 0 and "a dépassé le délai de 3s" in essai.stdout,
            f"code {essai.returncode}",
        )


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
