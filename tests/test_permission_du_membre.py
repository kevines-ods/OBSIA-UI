"""Un membre se juge sur son modèle, pas sur celui de la session (relecture de cap, PR #268).

Dans une équipe, la session porte le fournisseur et le niveau du gestionnaire ;
un membre parle par son propre fournisseur. Si la porte des permissions jugeait
« local ou distant » sur la session, un membre sur pont ACP (distant) d'une
session au gestionnaire local serait tenu pour local : en Dangereux, un secret
nommé lui serait demandé au lieu d'être refusé — plus sans carte à un modèle
distant qu'à un modèle local, ce que la vision d'OBSIA-UI (Q9) exclut.

  1. Session locale en Dangereux, tour d'un membre ACP : un secret est refusé.
  2. Même session, tour local : le secret se demande (la porte distingue bien).
  3. Sans fournisseur de tour, la porte juge sur la session, comme avant.

Usage : python3 tests/test_permission_du_membre.py
"""

import os
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def main():
    from obsia_ui import permissions
    from obsia_ui.gestionnaire import sessions as module_sessions

    racine = tempfile.mkdtemp(prefix="obsia-permission-membre-")
    statuts = []

    def demander_permission(session, tour, permission, statut, delai=None):
        statuts.append(statut)
        return None

    fake = SimpleNamespace(deps=SimpleNamespace(
        config=SimpleNamespace(
            chemin_coffre=os.path.join(racine, "coffre"),
            dossier_worktrees=os.path.join(racine, "worktrees"),
            dossier_donnees=os.path.join(racine, "donnees"),
            openai_base_url="http://127.0.0.1:1/v1",
            delai_permission=0,
        ),
        magasin=SimpleNamespace(demander_permission=demander_permission),
        journal_demandes=None,
    ))
    session = SimpleNamespace(agent="batisseur", fournisseur="openai_compat", niveau="dangereux")
    tour = SimpleNamespace(agent="visionnaire", instruction="lis la clé")
    demande = {"toolCall": {"kind": "read", "title": "Lire"},
               "options": [{"optionId": "o", "kind": "allow_once"}]}

    vrai_classer, vrai_prevenir = permissions.classer, module_sessions.ntfy.prevenir
    permissions.classer = lambda *a, **k: ("secret", "« ~/.ssh/id » est un secret : clé.")
    module_sessions.ntfy.prevenir = lambda *a, **k: None
    juger = module_sessions.SessionsMixin._demander_permission
    try:
        try:
            juger(fake, session, tour, demande, fournisseur="acp")
        except TypeError as exc:
            statuts.append(f"TypeError : {exc}")
        verifier("membre ACP, session locale en Dangereux : le secret est refusé",
                 statuts[-1:] == ["hors_zone"], f"{statuts[-1:]}")
        try:
            juger(fake, session, tour, demande, fournisseur="openai_compat")
        except TypeError as exc:
            statuts.append(f"TypeError : {exc}")
        verifier("tour local, même session : le secret se demande",
                 statuts[-1:] == ["en_attente"], f"{statuts[-1:]}")
        juger(fake, session, tour, demande)
        verifier("sans fournisseur de tour, la session juge, comme avant",
                 statuts[-1:] == ["en_attente"], f"{statuts[-1:]}")
    finally:
        permissions.classer, module_sessions.ntfy.prevenir = vrai_classer, vrai_prevenir

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
