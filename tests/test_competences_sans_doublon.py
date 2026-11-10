"""Ligne D2 (plan d'économie de contexte) : pas de doublon fiche / liste.

Un skill que la fiche de l'agent nomme déjà (`nom` entre accents graves) est
listé par son nom seul : la fiche dit quand le charger. Les autres gardent
leur description, pour que l'agent puisse choisir.

  1. Skill nommé dans la fiche : nom seul, sans description.
  2. Skill non nommé : nom + description.
  3. Un nom qui n'apparaît que comme fragment d'un autre (`recherche` dans
     `recherche-avancee`) ne compte pas comme nommé.
  4. L'en-tête « Tes compétences » reste (ordre du cache de préfixe).

Usage : python3 tests/test_competences_sans_doublon.py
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


def skill(dossier, nom, description):
    with open(os.path.join(dossier, f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nschema: 1\nkind: skill\nname: {nom}\ndescription: {description}\n---\n\n# {nom}\n")


def main():
    from obsia_ui import memoire, vault

    coffre = tempfile.mkdtemp(prefix="obsia-d2-")
    skills = os.path.join(coffre, "OBSIA", "IA", "skills")
    os.makedirs(skills)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    skill(skills, "voie-rapide", "Juger si un petit outil peut sauter les portes.")
    skill(skills, "recherche", "Choisir où chercher avant de chercher.")
    skill(skills, "recherche-avancee", "Chercher plus loin.")
    agent = vault.Agent(
        nom="essai", description="d", read_only=False,
        skills=["voie-rapide", "recherche", "recherche-avancee"],
        corps="# essai\n\nPetit outil : `voie-rapide`. Pour creuser : `recherche-avancee`.\n",
    )
    message = memoire._composer(coffre, agent)
    lignes = message[message.find("Tes compétences"):].split("\n")

    verifier("1. skill nommé : nom seul", "- voie-rapide" in lignes, repr(lignes))
    verifier("2. skill non nommé : description gardée",
             "- recherche — Choisir où chercher avant de chercher." in lignes, repr(lignes))
    verifier("3. fragment d'un autre nom : pas nommé",
             "- recherche-avancee" in lignes and "- recherche" not in lignes,
             repr(lignes))
    verifier("4. en-tête gardé", "Tes compétences" in message)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s)")
        sys.exit(1)
    print("\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
