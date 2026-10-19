"""Ce qu'un fournisseur direct reçoit pour qu'un agent soit utilisable (phase 18,
tranche MÉMOIRE, US-46).

Avant cette tranche, Ollama et les API compatibles OpenAI ne recevaient que la
fiche de l'agent et le **dernier message** : un agent qui oublie tout à chaque
tour, et qui ne sait rien d'OBSIA. Les agents ACP, eux, chargent leur cerveau
depuis la racine du coffre et gardent leur conversation : rien ici ne les
concerne.

Deux choses, donc :

- **Le message système** : la fiche de l'agent, puis un **contexte OBSIA
  compact** — les règles du contrat (titre et première phrase de chaque
  section) et la liste des compétences de l'agent, une ligne chacune. Jamais le
  contrat ni les index entiers : ils pèsent environ 61 000 caractères, trop
  pour un modèle local. Ce contexte est **relu dans le coffre à chaque envoi**,
  jamais figé dans l'interface : une compétence modifiée se voit au tour
  suivant (condition posée par le contrôle de cap du 2026-10-19).
- **L'historique** : les tours précédents de la session, en messages
  `user`/`assistant` alternés.
"""

from __future__ import annotations

import os
from typing import Iterable

from . import vault

#: Les fournisseurs qui ne gardent pas la conversation : c'est à l'interface de
#: la leur renvoyer.
DIRECTS = ("ollama", "openai_compat")

#: Une première phrase plus longue est coupée : le contexte doit rester compact.
PHRASE_MAX = 240
#: Une description de compétence plus longue est coupée, pour la même raison.
DESCRIPTION_MAX = 200


def _couper(texte: str, borne: int) -> str:
    texte = " ".join(texte.split())
    return texte if len(texte) <= borne else texte[: borne - 1].rstrip() + "…"


def _premiere_phrase(lignes: list[str]) -> str:
    for ligne in lignes:
        propre = ligne.strip().lstrip("-*>").strip()
        if not propre or propre.startswith(("|", "```", "#")):
            continue
        fin = propre.find(". ")
        return _couper(propre if fin == -1 else propre[: fin + 1], PHRASE_MAX)
    return ""


def regles_du_contrat(chemin_coffre: str) -> list[str]:
    """« titre : première phrase », une par section `## ` du contrat."""
    chemin = os.path.join(chemin_coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md")
    try:
        with open(chemin, encoding="utf-8") as f:
            lignes = f.read().splitlines()
    except OSError:
        return []
    regles, titre, corps = [], None, []
    for ligne in lignes + ["## "]:
        if ligne.startswith("## "):
            if titre:
                phrase = _premiere_phrase(corps)
                regles.append(f"{titre} : {phrase}" if phrase else titre)
            titre, corps = ligne[3:].strip(), []
        elif titre is not None:
            corps.append(ligne)
    return regles


def _description_de_competence(chemin_coffre: str, nom: str) -> str:
    dossier = os.path.join(chemin_coffre, "OBSIA", "IA", "skills")
    for chemin in (os.path.join(dossier, f"{nom}.md"), os.path.join(dossier, nom, f"{nom}.md")):
        try:
            with open(chemin, encoding="utf-8") as f:
                champs, _ = vault.lire_frontmatter(f.read())
        except (OSError, ValueError):
            continue
        description = champs.get("description")
        if isinstance(description, str) and description:
            return _couper(description, DESCRIPTION_MAX)
    return "(fiche introuvable dans le coffre)"


def prompt_systeme(chemin_coffre: str, agent: vault.Agent) -> str:
    """La fiche de l'agent, puis le contexte OBSIA compact — relu maintenant."""
    parties = [agent.corps.strip(), "---", "Contexte OBSIA, relu dans le coffre pour ce message (un résumé : le texte entier fait foi)."]
    regles = regles_du_contrat(chemin_coffre)
    if regles:
        parties.append("Règles du contrat (OBSIA/IA/system/VAULT-CONTRACT.md) :\n" + "\n".join(f"- {r}" for r in regles))
    if agent.skills:
        lignes = [f"- {nom} — {_description_de_competence(chemin_coffre, nom)}" for nom in agent.skills]
        parties.append("Tes compétences (procédure complète dans OBSIA/IA/skills/) :\n" + "\n".join(lignes))
    return "\n\n".join(p for p in parties if p)


def historique(tours: Iterable, courant, agent: str) -> list[dict]:
    """Les tours précédents de cet agent, en messages alternés.

    Ne repartent que les tours **aboutis** — terminés, sans erreur, avec une
    réponse : un tour en échec n'a rien dit au modèle, le lui faire croire le
    tromperait. Les tours d'un autre agent (délégation) ne repartent pas :
    c'est sa conversation, pas celle-ci.
    """
    messages = []
    for tour in tours:
        if tour is courant:
            break
        if not tour.termine or tour.erreur or not tour.reponse:
            continue
        if tour.agent and tour.agent != agent:
            continue
        messages.append({"role": "user", "content": tour.instruction})
        messages.append({"role": "assistant", "content": tour.reponse})
    return messages
