"""Le prompt d'un fournisseur direct porte les blocs d'autorité du contrat.

Le 16 novembre 2026, le banc des 7 pièges a donné 17/35 au prompt qui ne servait
que « titre + première phrase de chaque section » (les moignons s'arrêtent au
milieu d'une phrase, et la zone d'écriture du §2 n'y figure pas), contre 35/35
à l'`AGENTS.md` généré qui porte les blocs entiers. Le prompt sert donc les
blocs balisés du noyau, tels quels.

  1. Les trois blocs attendus sortent, dans l'ordre, texte compris.
  2. Les repères HTML ne partent pas au modèle.
  3. Le prompt système les embarque, et pas la forme en moignons.
  4. Un contrat sans repères retombe sur « titre : première phrase », sans casser.

Usage : python3 tests/test_blocs_du_contrat.py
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


CONTRAT_BALISE = """# Contrat du coffre

## 1. Vocabulaire

Un agent décide. Le reste est détaillé.

<!-- regle-ecriture: debut -->
- L'écriture directe se limite à : `0-EN-VRAC/`, `0-PROJETS/<projet>/`.
- Tout le reste par patch revu.
<!-- regle-ecriture: fin -->

<!-- regle-secrets: debut -->
- Un secret ne se recopie jamais dans une réponse.
<!-- regle-secrets: fin -->

<!-- charte-concision: debut -->
- Écrire le résultat, pas le chemin.
<!-- charte-concision: fin -->

## 2. Écriture

Le coffre est en lecture seule pour les agents dont `read_only: true`.
"""

CONTRAT_MUET = """# Contrat du coffre

## 1. Vocabulaire

Un agent décide. Le reste est détaillé.

## 2. Écriture

Le coffre est en lecture seule pour les agents dont `read_only: true`.
"""


def coffre(contrat, prefixe):
    racine = tempfile.mkdtemp(prefix=prefixe)
    ia = os.path.join(racine, "OBSIA", "IA")
    os.makedirs(os.path.join(ia, "system"))
    os.makedirs(os.path.join(ia, "agents"))
    os.makedirs(os.path.join(ia, "skills"))
    with open(os.path.join(ia, "agents", "administrateur.md"), "w", encoding="utf-8") as f:
        f.write("---\nschema: 1\nkind: agent\nname: administrateur\n"
                "description: administrer\nread_only: false\nskills: []\n---\n\nTu administres le parc.\n")
    with open(os.path.join(ia, "system", "VAULT-CONTRACT.md"), "w", encoding="utf-8") as f:
        f.write(contrat)
    return racine


def main():
    from obsia_ui import memoire, vault

    balise = coffre(CONTRAT_BALISE, "obsia-blocs-")
    blocs = memoire.blocs_du_contrat(balise)
    titres = [titre for titre, _ in blocs]
    verifier("les trois blocs sortent, dans l'ordre",
             titres == ["Écriture dans le coffre", "Secrets", "Concision"], str(titres))
    verifier("le texte du bloc est complet",
             "- L'écriture directe se limite à" in blocs[0][1]
             and "Tout le reste par patch revu." in blocs[0][1])
    verifier("les repères HTML ne partent pas",
             all("<!--" not in texte for _, texte in blocs))

    prompt = memoire.prompt_systeme(balise, vault.lire_agent(balise, "administrateur"))
    verifier("le prompt système embarque les blocs",
             "### Écriture dans le coffre" in prompt
             and "L'écriture directe se limite à" in prompt
             and "Écrire le résultat, pas le chemin." in prompt)
    verifier("le prompt ne sert pas les moignons",
             "Vocabulaire : " not in prompt and "- 1. Vocabulaire" not in prompt)
    verifier("la fiche de l'agent reste entière", "Tu administres le parc." in prompt)

    muet = coffre(CONTRAT_MUET, "obsia-muets-")
    repli = memoire.regles_du_contrat(muet)
    verifier("contrat sans repères : repli en moignons",
             memoire.blocs_du_contrat(muet) == []
             and any("lecture seule" in r for r in repli), str(repli))
    prompt_muet = memoire.prompt_systeme(muet, vault.lire_agent(muet, "administrateur"))
    verifier("contrat sans repères : le prompt tient debout",
             "Règles du contrat" in prompt_muet and "lecture seule" in prompt_muet)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : " + ", ".join(ECHECS))
        return 1
    print("Tous les contrôles passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
