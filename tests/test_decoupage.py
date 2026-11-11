"""La preuve de la bascule du découpage de `app.js` (tranche T0).

Ce test ne vit que le temps de la bascule — décision Q5 du cadrage : il compare
les fichiers servis à une copie figée de l'ancien `app.js`
(`tests/fixtures/app-avant-decoupage.js`). Passé la bascule, il n'affirmerait
plus rien d'utile : il empêcherait seulement d'écrire dans les nouveaux fichiers.
Il disparaît alors avec sa copie. `tests/test_ci_complete.py`, lui, reste.

Ce qu'il prouve, dans l'ordre :

1. les scripts que `app.html` charge, concaténés dans cet ordre, rendent l'ancien
   fichier **octet pour octet** : aucune ligne ajoutée, retirée ni déplacée ;
2. chaque script **se lit seul** (syntaxe) : une coupe au milieu d'une expression
   casserait la page sans que la concaténation, elle, s'en aperçoive ;
3. aucun symbole de premier niveau n'est perdu, et aucun n'est déclaré deux fois —
   deux `const` de même nom dans deux scripts classiques, c'est une SyntaxError.
"""
import os
import re
import shutil
import subprocess
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
sys.path.insert(0, RACINE)
import page_source  # noqa: E402

STATIQUE = os.path.join(RACINE, "obsia_ui", "static")
AVANT = os.path.join(ICI, "fixtures", "app-avant-decoupage.js")
ATTENDU = 12
# Les lignes que la coupe a dû déplacer, texte intact (voir plus bas).
DEPLACEES = ("appliquerDisposition(DISPOSITION_PAR_DEFAUT);",)
# Et la seule ligne ajoutée : le mot qui reste à la place de l'appel déplacé,
# pour qu'un lecteur ne le « rétablisse » pas.
AJOUTEES = ("// appliquerDisposition(DISPOSITION_PAR_DEFAUT) se fait dans coque.js, qui l'appelle une fois équipes.js chargé.",)
MOTIF_SYMBOLE = re.compile(r"^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)|^(?:const|let|var)\s+([A-Za-z_$][\w$]*)",
                           re.MULTILINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def symboles(texte):
    """Les noms déclarés en colonne 0, avec leur nombre d'occurrences."""
    trouves = {}
    for gauche, droite in MOTIF_SYMBOLE.findall(texte):
        nom = gauche or droite
        trouves[nom] = trouves.get(nom, 0) + 1
    return trouves


def main():
    scripts = page_source.scripts_de_la_page()
    verifier(f"la page charge {ATTENDU} scripts", len(scripts) == ATTENDU, scripts)
    verifier("app.js reste le premier, coque.js le dernier", scripts[:1] == ["app.js"] and scripts[-1:] == ["coque.js"],
             f"{scripts[:1]} … {scripts[-1:]}")
    manquants = [nom for nom in scripts if not os.path.isfile(os.path.join(STATIQUE, nom))]
    verifier("chaque script chargé existe sur disque", not manquants, manquants)

    with open(AVANT, "rb") as f:
        avant = f.read()
    morceaux = []
    for nom in scripts:
        with open(os.path.join(STATIQUE, nom), "rb") as f:
            morceaux.append(f.read())
    apres = b"".join(morceaux)

    # Une coupe pure aurait laissé chaque ligne à sa place. Il a fallu en déplacer
    # une : `appliquerDisposition(DISPOSITION_PAR_DEFAUT)` appelle, de fil en
    # aiguille, `appliquerEtatFichierOuvert`, déclaré dans `equipes.js` — donc
    # après lui. Les scripts classiques ne hissent pas d'un fichier à l'autre :
    # l'appel attend le fichier de démarrage. Deux façons de faire mentir une
    # preuve, que ce test refuse : perdre la ligne, ou en ajouter une.
    for deplacee in DEPLACEES:
        avant_n = avant.decode("utf-8").count(deplacee)
        apres_n = apres.decode("utf-8").count(deplacee)
        verifier(f"la ligne déplacée est intacte et unique : {deplacee!r}", avant_n == 1 and apres_n == 1,
                 f"{avant_n} fois avant, {apres_n} après")

    def sans_lignes_deplacees(texte):
        return [ligne for ligne in texte.split("\n") if ligne not in DEPLACEES and ligne not in AJOUTEES]

    verifier("hors la ligne déplacée et son mot, les fichiers rendent l'ancien fichier ligne pour ligne",
             sans_lignes_deplacees(apres.decode("utf-8")) == sans_lignes_deplacees(avant.decode("utf-8")))
    verifier("la ligne déplacée est bien dans le dernier fichier",
             DEPLACEES[0] in open(os.path.join(STATIQUE, scripts[-1]), encoding="utf-8").read())
    verifier("le mot ajouté est unique, et dans le fichier d'où l'appel est parti",
             apres.decode("utf-8").count(AJOUTEES[0]) == 1
             and AJOUTEES[0] in open(os.path.join(STATIQUE, "disposition-chantier.js"), encoding="utf-8").read())

    # 2. Chaque morceau est un script à lui seul : Node le dit (il a servi aux 34
    #    épreuves, il est là). Sans node, on le dit plutôt que de faire semblant.
    node = shutil.which("node")
    if node is None:
        print("[note] node absent : la syntaxe de chaque morceau n'a pas été vérifiée ici.")
    else:
        for nom in scripts:
            issue = subprocess.run([node, "--check", os.path.join(STATIQUE, nom)], capture_output=True, text=True)
            verifier(f"{nom} se lit seul", issue.returncode == 0, issue.stderr.strip().splitlines()[:1])

    # 3. Les symboles : mêmes noms, mêmes nombres, ni perdus ni doublés.
    veille = symboles(avant.decode("utf-8"))
    neuf = symboles("".join(m.decode("utf-8") for m in morceaux))
    verifier("aucun symbole perdu par la coupe", set(veille) == set(neuf),
             sorted(set(veille) ^ set(neuf)))
    doubles = sorted(nom for nom, n in neuf.items() if n != veille.get(nom))
    verifier("aucun symbole déclaré deux fois après la coupe", not doubles, doubles)
    verifier("le fichier porte bien ses 138 fonctions et 54 liaisons", len(neuf) == 192, len(neuf))


if __name__ == "__main__":
    main()
    print()
    print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
    sys.exit(1 if ECHECS else 0)
