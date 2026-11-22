"""Tranche 4b-a (équipe par tickets) : le champ `compte_rendu_attendu`.

Champ FACULTATIF du bloc ```delegation``` (décision de Kev, 2026-11-07) :
l'attente de compte rendu sort du texte d'`instruction`. Le bloc publié la
garde à part ; le tour délégué la reçoit, réinjectée juste avant
`demarrer_tour`.

  1. Le bloc extrait porte le champ séparé, `instruction` sans l'attente.
  2. L'instruction reçue par `demarrer_tour` contient l'attente ; le bloc
     publié par `proposer_delegation` garde `instruction` sans elle.
  3. Bloc à 4 clés (sans le champ) : toujours accepté, un tour délégué est
     créé, instruction inchangée.
  4. Champ non-chaîne : aucune réinjection.

Usage : python3 tests/test_compte_rendu_attendu.py
"""

import os
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


class FauxMagasin:
    def __init__(self):
        self.publies = []
        self.instructions = []

    def proposer_delegation(self, session, tour, delegation, statut):
        self.publies.append((dict(delegation), statut))

    def demarrer_tour(self, session, instruction, agent=None):
        self.instructions.append(instruction)
        return object()


class FausseConfig:
    chemin_coffre = "/inexistant"


class FaussesDeps:
    def __init__(self):
        self.magasin = FauxMagasin()
        self.config = FausseConfig()


class FauxGestionnaire:
    def __init__(self):
        self.deps = FaussesDeps()

    def _executer_tour(self, *args, **kwargs):
        pass

    def _version_du_membre(self, session, agent):
        return None


def deleguer(bloc):
    from obsia_ui import vault
    from obsia_ui.gestionnaire.sessions import SessionsMixin

    lire = vault.lire_agent
    vault.lire_agent = lambda chemin, nom: object()
    try:
        g = FauxGestionnaire()
        SessionsMixin._traiter_delegation(g, object(), object(), bloc)
    finally:
        vault.lire_agent = lire
    return g.deps.magasin


def main():
    from obsia_ui.delegation import extraire_delegation

    texte = (
        "Je confie.\n```delegation\n"
        '{"agent": "visionnaire", "fournisseur": "openai_compat", "modele": "m",\n'
        ' "instruction": "Relis le plan.", "compte_rendu_attendu": "verdict en une ligne"}\n'
        "```"
    )
    _, bloc = extraire_delegation(texte)
    verifier("1. bloc extrait avec le champ séparé",
             bloc is not None and bloc.get("compte_rendu_attendu") == "verdict en une ligne"
             and "verdict" not in bloc["instruction"], repr(bloc))

    magasin = deleguer(bloc)
    recue = magasin.instructions[0] if magasin.instructions else ""
    verifier("2a. demarrer_tour reçoit l'attente",
             "Relis le plan." in recue and "verdict en une ligne" in recue, repr(recue))
    publie = magasin.publies[0][0] if magasin.publies else {}
    verifier("2b. bloc publié : instruction sans l'attente",
             publie.get("instruction") == "Relis le plan."
             and publie.get("compte_rendu_attendu") == "verdict en une ligne", repr(publie))

    bloc4 = {"agent": "visionnaire", "fournisseur": "openai_compat", "modele": "m",
             "instruction": "Relis le plan."}
    _, extrait4 = extraire_delegation("```delegation\n" + __import__("json").dumps(bloc4) + "\n```")
    verifier("3a. bloc à 4 clés accepté", extrait4 == bloc4, repr(extrait4))
    magasin = deleguer(bloc4)
    verifier("3b. bloc à 4 clés : un tour, instruction inchangée",
             magasin.instructions == ["Relis le plan."], repr(magasin.instructions))

    magasin = deleguer(dict(bloc4, compte_rendu_attendu=["liste"]))
    verifier("4. champ non-chaîne : aucune réinjection",
             magasin.instructions == ["Relis le plan."], repr(magasin.instructions))

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s)")
        sys.exit(1)
    print("\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
