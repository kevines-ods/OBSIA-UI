"""Étape 2 du plan optimisation : cache de préfixe — ordre du message système.

Ordre visé (plan §4 étape 2) : **contrat, puis fiche, puis contexte OBSIA
stable, et en dernier ce qui change**. Le message système doit être un préfixe
stable d'un tour à l'autre pour que le cache de préfixe du fournisseur touche.

  1. `memoire._composer` : les règles du contrat viennent AVANT la fiche de
     l'agent, le contexte OBSIA ensuite, les compétences en dernier — figé.
  2. Le message système est identique d'un tour à l'autre (préfixe stable).
  3. Le prompt système part entier comme message « system » à chaque tour.

Usage : python3 tests/test_cache_prefixe.py
"""

import os
import sys
import tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


CONTRAT = """# Contrat de test

## 1. Vocabulaire

Terme à ne pas confondre.

## 2. Écriture

Règle d'écriture du test.
"""

AGENT = """---
schema: 1
kind: agent
name: assistant
description: agent de test
read_only: false
skills: [recherche]
---

# assistant de test

Corps de la fiche.
"""

SKILL = """---
schema: 1
kind: skill
name: recherche
description: chercher une information
---

# recherche
"""


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-prefixe-")
    for rel, contenu in [
        ("OBSIA/IA/system/VAULT-CONTRACT.md", CONTRAT),
        ("OBSIA/IA/agents/assistant.md", AGENT),
        ("OBSIA/IA/skills/recherche.md", SKILL),
    ]:
        chemin = os.path.join(coffre, rel)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(contenu)
    return coffre


def main():
    from obsia_ui import memoire, vault

    coffre = fabriquer_coffre()
    agent = vault.lire_agent(coffre, "assistant")
    message = memoire._composer(coffre, agent)

    i_contrat = message.find("Règles du contrat")
    i_fiche = message.find("Corps de la fiche.")
    i_contexte = message.find("Contexte OBSIA")
    i_skills = message.find("Tes compétences")
    verifier("le contrat vient avant la fiche de l'agent",
             0 <= i_contrat < i_fiche, f"contrat={i_contrat} fiche={i_fiche}")
    verifier("la fiche vient avant le contexte OBSIA",
             0 <= i_fiche < i_contexte, f"fiche={i_fiche} contexte={i_contexte}")
    verifier("le contexte OBSIA vient avant les compétences",
             0 <= i_contexte < i_skills, f"contexte={i_contexte} skills={i_skills}")
    verifier("toutes les parties sont présentes",
             all(i >= 0 for i in (i_contrat, i_fiche, i_contexte, i_skills)),
             f"{i_contrat},{i_fiche},{i_contexte},{i_skills}")

    # Préfixe partagé : deux agents différents partagent au moins le bloc des
    # deux consignes en tête (os.path.commonprefix sur les messages composés).
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "contradicteur.md"), "w", encoding="utf-8") as f:
        f.write(AGENT.replace("assistant", "contradicteur").replace("Corps de la fiche.", "Autre fiche."))
    autre = vault.lire_agent(coffre, "contradicteur")
    m1, m2 = memoire._composer(coffre, agent), memoire._composer(coffre, autre)
    prefixe = os.path.commonprefix([m1, m2])
    bloc_consignes = memoire.CONSIGNE_SANS_OUTILS + "\n\n" + memoire.CONSIGNE_LANGUE
    verifier("le préfixe partagé entre deux agents couvre le bloc des deux consignes en tête",
             prefixe.startswith(bloc_consignes) and m1 != m2, f"préfixe={len(prefixe)} mots, bloc={len(bloc_consignes)}")

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
