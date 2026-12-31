"""Un secret nommé est refusé, quel que soit le modèle du tour.

La vision d'OBSIA-UI (Q9) exclut qu'un modèle distant obtienne plus sans carte
qu'un modèle local. Depuis les trois niveaux (P3, 2026-12-27), la règle est la
même pour tous : au niveau le plus large, un secret est refusé d'office, au
tour de l'agent de la conversation comme à celui d'un membre.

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
    session = SimpleNamespace(agent="batisseur", fournisseur="openai_compat", niveau="autonome")
    tour = SimpleNamespace(agent="visionnaire", instruction="lis la clé")
    demande = {"toolCall": {"kind": "read", "title": "Lire"},
               "options": [{"optionId": "o", "kind": "allow_once"}]}

    vrai_classer, vrai_prevenir = permissions.classer, module_sessions.ntfy.prevenir
    permissions.classer = lambda *a, **k: ("secret", "« ~/.ssh/id » est un secret : clé.")
    module_sessions.ntfy.prevenir = lambda *a, **k: None
    juger = module_sessions.SessionsMixin._demander_permission
    fake._juger_demande = module_sessions.SessionsMixin._juger_demande.__get__(fake)
    try:
        for qui in ("visionnaire", "batisseur"):
            tour.agent = qui
            for niveau in ("prudent", "confiance", "autonome", "dangereux"):
                session.niveau = niveau
                juger(fake, session, tour, demande)
                verifier(f"tour de {qui}, session {niveau} : le secret est refusé",
                         statuts[-1:] == ["hors_zone"], f"{statuts[-1:]}")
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
