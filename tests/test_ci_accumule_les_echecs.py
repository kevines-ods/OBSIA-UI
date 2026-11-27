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

    # ---- sockets mortes (2026-11-16) : le XDG d'une suite est jetable.
    # Le mécanisme donne à chaque suite un `$XDG_RUNTIME_DIR` temporaire, 0700,
    # jamais sous le coffre, supprimé après — même quand `timeout` tue la
    # suite sous SIGTERM (le cas qui laissait des sockets mortes dans le vrai
    # tmpfs). L'étape tourne ici avec le VRAI XDG : un XDG non isolé se verrait.
    vrai_xdg = os.environ.get("XDG_RUNTIME_DIR") or ""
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
                    "r = relais.Relais(os.path.join(" + repr(tmp) + ", 'donnees'), ports_de_l_interface=())\n"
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
    else:
        verifier(
            "sockets mortes : pas de XDG réel ici, l'épreuve du tmpfs saute", True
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
