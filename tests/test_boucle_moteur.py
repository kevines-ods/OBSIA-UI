"""M1b-2a (boucle d'équipe) : le moteur — que faire après la réponse du gestionnaire.

Pur, sans HTTP ni session : une réponse de gestionnaire, le schéma chargé,
l'équipe déclarée et l'état de la boucle donnent **une** décision. Le
branchement dans `sessions.py` vient avec la revue du plan (M1b-3).

  1. `demande_satisfaite` vrai : finir.
  2. Sinon : un ticket vers `prochain_membre` avec `consigne`, un tour de plus.
  3. Registre illisible ou invalide : une seconde demande, puis arrêt.
  4. Membre hors de l'équipe, ou le gestionnaire lui-même : idem.
  5. Consigne vide : idem.
  6. Une réponse valide après une seconde demande remet la seconde demande à zéro.
  7. Limite de tours atteinte : arrêt, cause dite, aucun ticket.
  8. Schéma inutilisable : arrêt tout de suite (le modèle n'y est pour rien).
  9. Le compteur de blocage suit le registre à chaque réponse valide.

Usage : python3 tests/test_boucle_moteur.py
"""

import json
import os
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import boucle  # noqa: E402
from tests.test_registre_de_progression import SCHEMA  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


EQUIPE = ["assistant", "batisseur", "contradicteur"]
GESTIONNAIRE = "assistant"


def reponse(satisfaite=False, membre="batisseur", consigne="écrire le test", progres=True, en_boucle=False):
    return "```json\n" + json.dumps({
        "demande_satisfaite": {"reason": "r", "answer": satisfaite},
        "en_boucle": {"reason": "r", "answer": en_boucle},
        "progres": {"reason": "r", "answer": progres},
        "prochain_membre": {"reason": "r", "answer": membre},
        "consigne": {"reason": "r", "answer": consigne},
    }) + "\n```"


def decider(texte, etat=None, limite=10, schema=SCHEMA):
    return boucle.decider(texte, schema, EQUIPE, GESTIONNAIRE, etat or boucle.Etat(), limite)


def main() -> int:
    # 1. finir
    d = decider(reponse(satisfaite=True))
    verifier("1. demande satisfaite : finir", d.action == boucle.FINIR and d.membre is None, repr(d))

    # 2. ticket
    d = decider(reponse())
    verifier("2. ticket vers le membre", d.action == boucle.TICKET and d.membre == "batisseur", repr(d))
    verifier("2. consigne transmise", d.consigne == "écrire le test")
    verifier("2. un tour de plus", d.etat.tours == 1)

    # 3. invalide : seconde demande puis arrêt
    d1 = decider("je pense avoir fini")
    verifier("3. invalide : seconde demande", d1.action == boucle.REDEMANDER and d1.cause, repr(d1))
    d2 = decider("toujours pas de JSON", d1.etat)
    verifier("3. invalide deux fois : arrêt", d2.action == boucle.ARRETER and d2.cause, repr(d2))
    verifier("3. aucun tour consommé", d2.etat.tours == 0)

    # 4. membre refusé
    for nom, membre in (("hors équipe", "visionnaire"), ("le gestionnaire lui-même", GESTIONNAIRE)):
        d1 = decider(reponse(membre=membre))
        verifier(f"4. {nom} : seconde demande", d1.action == boucle.REDEMANDER and membre in d1.cause, repr(d1))
        d2 = decider(reponse(membre=membre), d1.etat)
        verifier(f"4. {nom} deux fois : arrêt", d2.action == boucle.ARRETER, repr(d2))

    # 5. consigne vide
    d = decider(reponse(consigne="   "))
    verifier("5. consigne vide : seconde demande", d.action == boucle.REDEMANDER, repr(d))

    # 6. remise à zéro de la seconde demande
    d1 = decider("pas de JSON")
    d2 = decider(reponse(), d1.etat)
    verifier("6. valide après seconde demande : ticket", d2.action == boucle.TICKET, repr(d2))
    d3 = decider("encore raté", d2.etat)
    verifier("6. une nouvelle erreur a de nouveau droit à sa seconde demande", d3.action == boucle.REDEMANDER, repr(d3))

    # 7. limite
    d = decider(reponse(), boucle.Etat(tours=10), limite=10)
    verifier("7. limite atteinte : arrêt", d.action == boucle.ARRETER and "10" in d.cause, repr(d))
    d = decider(reponse(), boucle.Etat(tours=9), limite=10)
    verifier("7. dixième tour encore permis", d.action == boucle.TICKET and d.etat.tours == 10, repr(d))
    d = decider(reponse(satisfaite=True), boucle.Etat(tours=10), limite=10)
    verifier("7. finir reste possible à la limite", d.action == boucle.FINIR, repr(d))

    # 8. schéma inutilisable
    casse = dict(SCHEMA, maxProperties=5)
    d = decider(reponse(), schema=casse)
    verifier("8. schéma inutilisable : arrêt immédiat", d.action == boucle.ARRETER and "maxProperties" in d.cause, repr(d))

    # 9. compteur
    d = decider(reponse(progres=False), boucle.Etat(compteur=1))
    verifier("9. pas de progrès : compteur 1 → 2", d.etat.compteur == 2, repr(d.etat))
    d = decider(reponse(), boucle.Etat(compteur=1))
    verifier("9. progrès : compteur 1 → 0", d.etat.compteur == 0, repr(d.etat))

    d = decider(reponse(progres=False, membre="inconnu"), boucle.Etat(compteur=1))
    verifier("9. faute après registre valide : le compteur monte quand même (1 → 2)",
             d.action == boucle.REDEMANDER and d.etat.compteur == 2, repr(d))

    # 10. la limite passe avant le choix du membre
    d = decider(reponse(membre="inconnu"), boucle.Etat(tours=10), limite=10)
    verifier("10. limite atteinte + membre inconnu : arrêt pour la limite, pas de seconde demande",
             d.action == boucle.ARRETER and "limite" in d.cause, repr(d))

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
