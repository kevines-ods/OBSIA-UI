"""Chaque appel au pupitre des sous-agents respecte sa signature (2026-11-18).

Constat : `gestionnaire/agents.py` appelait `pupitre.demander_commande(...)`
sans `racine`, argument requis depuis ace9480 — toute commande d'un sous-agent
plantait sur un `TypeError`, que le pont ACP rendait au modèle comme un refus
humain. Les tests du pupitre l'appelaient directement, avec le bon argument :
l'appel du gestionnaire n'était éprouvé par personne.

Cette épreuve lit chaque appel `….pupitre.<méthode>(…)` du paquet
`obsia_ui/gestionnaire/` et le lie à la signature réelle de la méthode
(`inspect.Signature.bind`) : un argument requis absent, ou un nom inconnu, la
fait tomber — sans lancer de sous-agent.

Usage : python3 tests/test_appels_du_pupitre.py
"""
import ast
import inspect
import os
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui.sous_agents import Pupitre  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def appels_du_pupitre(chemin):
    arbre = ast.parse(open(chemin, encoding="utf-8").read(), chemin)
    for noeud in ast.walk(arbre):
        if (isinstance(noeud, ast.Call) and isinstance(noeud.func, ast.Attribute)
                and isinstance(noeud.func.value, ast.Attribute) and noeud.func.value.attr == "pupitre"):
            yield noeud


dossier = os.path.join(RACINE, "obsia_ui", "gestionnaire")
vus = 0
for nom in sorted(os.listdir(dossier)):
    if not nom.endswith(".py"):
        continue
    chemin = os.path.join(dossier, nom)
    for appel in appels_du_pupitre(chemin):
        methode = getattr(Pupitre, appel.func.attr, None)
        lieu = f"{nom}:{appel.lineno} pupitre.{appel.func.attr}"
        if methode is None or not callable(methode):
            verifier(f"{lieu} : la méthode existe", False)
            continue
        if any(isinstance(a, ast.Starred) for a in appel.args) or any(k.arg is None for k in appel.keywords):
            continue  # *args / **kwargs : non liable statiquement
        signature = inspect.signature(methode)
        try:
            signature.bind(None, *[object()] * len(appel.args), **{k.arg: object() for k in appel.keywords})
            ok, detail = True, ""
        except TypeError as exc:
            ok, detail = False, str(exc)
        verifier(f"{lieu} respecte la signature", ok, detail)
        vus += 1

verifier("au moins les appels demander_commande et demander_ecriture sont lus", vus >= 2, f"{vus} appel(s)")
print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
