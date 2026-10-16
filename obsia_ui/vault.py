"""Lecture du coffre OBSIA — agents uniquement pour cette tranche.

Ne dépend d'aucune bibliothèque YAML (cf. docs/STACK.md, aucune dépendance) :
le frontmatter d'un agent suit un format volontairement simple, documenté au
§5 de VAULT-CONTRACT.md — clé: valeur, listes en «- élément» — et c'est ce
format précis, pas du YAML général, qu'on lit ici.

Les skills et le MCP ne sont pas chargés ici : le chargement est paresseux,
à la demande du modèle (docs/PLAN.md, décision structurante « Accès au
coffre »). Cette tranche ne les expose pas encore.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


class CoffreIntrouvable(Exception):
    pass


class AgentIntrouvable(Exception):
    pass


@dataclass(frozen=True)
class Agent:
    nom: str
    description: str
    read_only: bool
    skills: list[str] = field(default_factory=list)
    corps: str = ""  # le reste du fichier après le frontmatter — le prompt de base


def _dossier_agents(chemin_coffre: str) -> str:
    dossier = os.path.join(chemin_coffre, "OBSIA", "IA", "agents")
    if not os.path.isdir(dossier):
        raise CoffreIntrouvable(
            f"'{dossier}' n'existe pas — vérifier OBSIA_VAULT_PATH : il doit "
            "pointer vers le dossier qui CONTIENT OBSIA/, pas vers OBSIA/ "
            "lui-même."
        )
    return dossier


def lire_frontmatter(texte: str) -> tuple[dict, str]:
    """Découpe '---\\n...\\n---\\ncorps' en (champs, corps).

    Ne comprend que ce que le §5 du contrat autorise : clé: valeur sur une
    ligne, ou une liste de '- élément' sous une clé sans valeur.

    Publique, et non plus privée : les carnets du coffre se lisent ailleurs que
    par les agents (`chantiers.py`, phase 7), et la façon de lire une note du
    coffre ne se réécrit pas une deuxième fois.
    """
    lignes = texte.splitlines()
    if not lignes or lignes[0].strip() != "---":
        raise ValueError("frontmatter absent ou mal formé (pas de '---' initial)")

    fin = None
    for i in range(1, len(lignes)):
        if lignes[i].strip() == "---":
            fin = i
            break
    if fin is None:
        raise ValueError("frontmatter jamais refermé (pas de second '---')")

    champs: dict = {}
    cle_liste_courante = None
    for ligne in lignes[1:fin]:
        if not ligne.strip():
            continue
        if ligne.lstrip().startswith("- "):
            if cle_liste_courante is None:
                raise ValueError(f"élément de liste sans clé précédente : {ligne!r}")
            champs[cle_liste_courante].append(ligne.lstrip()[2:].strip())
            continue
        if ":" not in ligne:
            raise ValueError(f"ligne de frontmatter incompréhensible : {ligne!r}")
        cle, _, valeur = ligne.partition(":")
        cle = cle.strip()
        valeur = valeur.strip()
        if valeur == "":
            champs[cle] = []
            cle_liste_courante = cle
        else:
            champs[cle] = valeur
            cle_liste_courante = None

    corps = "\n".join(lignes[fin + 1 :]).strip("\n")
    return champs, corps


def lister_agents(chemin_coffre: str) -> list[Agent]:
    """Un agent par fichier de IA/agents/*.md — reflète exactement le coffre
    (US-5) : rien n'est mis en cache au-delà de l'appel courant.
    """
    dossier = _dossier_agents(chemin_coffre)
    agents = []
    for nom_fichier in sorted(os.listdir(dossier)):
        if not nom_fichier.endswith(".md"):
            continue
        chemin = os.path.join(dossier, nom_fichier)
        with open(chemin, "r", encoding="utf-8") as f:
            champs, corps = lire_frontmatter(f.read())
        agents.append(
            Agent(
                nom=champs["name"],
                description=champs["description"],
                read_only=champs["read_only"] == "true",
                skills=champs.get("skills", []),
                corps=corps,
            )
        )
    return agents


def lire_agent(chemin_coffre: str, nom: str) -> Agent:
    for agent in lister_agents(chemin_coffre):
        if agent.nom == nom:
            return agent
    raise AgentIntrouvable(f"agent '{nom}' absent de IA/agents/ dans le coffre")
