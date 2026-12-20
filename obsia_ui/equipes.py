"""Les équipes du coffre — enregistrées une fois, rappelées d'un geste (phase 8).

Une équipe est une **composition nommée** : des agents, le fournisseur et le
modèle de chacun, leur rôle, et un ordre explicite — tournée vers un chantier.
Elle vit **dans le coffre**, sous `PROJETS/OBSIA-UI/documents/équipes/`, un
fichier par équipe. `documents/` est une zone d'écriture que le contrat autorise,
et le sous-dossier `équipes/` y met la frontière : on ne confond pas une équipe
avec une note quelconque du projet. L'interface ne fait que la lire : elle
n'offre aucun formulaire de création et n'écrit jamais ce fichier (US-8, décision
du cadrage). C'est ce qui la fait survivre à l'interface (critère 5) et ce qui
laisse le coffre lisible à la main (critère 8).

Le fichier est du Markdown à frontmatter du coffre (VAULT-CONTRACT.md §5) — le
même format que les carnets, lu par la même fonction que le reste du coffre
(`vault.lire_frontmatter`) ::

    ---
    nom: Revue de code
    chantier: PROJETS/OBSIA-UI/carnets/2026-10-16-OBSIA-UI-phase8-les-equipes.md
    agents:
      - contradicteur | acp | claude | relire le changement
      - batisseur | openai_compat | qwen3 | corriger
    ---

    Une équipe pour relire un changement avant de le fusionner.

Chaque ligne d'`agents:` est `agent | fournisseur | modèle | rôle` — le triplet
du bloc de délégation (`delegation.py`, `agent`/`fournisseur`/`modele`), plus le
rôle — ou `version:<nom> | rôle` : la version d'agent nommée apporte alors
l'agent, l'outil, le modèle, ses MCP et ses outils, et l'équipe ne dit plus que
qui fait quoi. Ce module ne connaît pas les versions : il rend le nom, que le
rappel résout (`gestionnaire/sessions.py`). **L'ordre des lignes est l'ordre de
l'équipe** : c'est lui qui décide qui parle en premier, et il ne se lit nulle
part ailleurs.

Une équipe se désigne **par son `nom:`**, parce que c'est ce que la liste montre
et que l'interface n'a pas à connaître les chemins du coffre. Ce nom doit donc
être **unique** : deux fichiers qui le partagent rendent la seconde équipe
inatteignable, et on ne choisit pas à la place de l'auteur du coffre — on refuse
(`EquipeAmbigue`) en nommant les fichiers, pour qu'il sache lequel renommer.

Comme pour les chantiers, rien n'est mis en cache : la liste est relue à chaque
appel, si bien qu'une équipe écrite par le fil apparaît sans rien relancer
(cadrage : « ce qu'un agent vient d'écrire se montre »).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

from . import vault

#: Où vivent les équipes, sous la racine du coffre. Un fichier par équipe.
#:
#: Sous `documents/`, et non dans un dossier de premier rang : le contrat range
#: `PROJETS/<projet>/` en quatre zones — ` — résumé`, `carnets/`, `documents/`,
#: `code/` (VAULT-CONTRACT.md §7.3) — et un dossier `équipes/` posé à côté
#: n'existerait dans aucune. Le sous-dossier garde la frontière explicite : on ne
#: lit pas tout `documents/` en espérant y reconnaître une équipe.
DOSSIER_EQUIPES = os.path.join("PROJETS", "OBSIA-UI", "documents", "équipes")

#: Ce qui sépare les champs d'une ligne d'agent.
SEPARATEUR = "|"

#: Une ligne d'agent doit porter au moins ces trois-là ; le rôle peut manquer.
CHAMPS_OBLIGATOIRES = 3

#: Ce qui ouvre une ligne qui nomme sa version d'agent : `version:<nom> | rôle`,
#: lu sans casse, espaces permis avant `:`. Lu à la lettre, `Version:x | rôle`
#: retombait dans l'ancienne forme, où ses deux champs la faisaient disparaître
#: sans bruit (relecture de la PR #267).
PREFIXE_VERSION = re.compile(r"version\s*:", re.IGNORECASE)


@dataclass(frozen=True)
class AgentEquipe:
    """Un agent d'une équipe : le triplet d'une délégation, plus son rôle.

    Une ligne `version:<nom>` n'a que `version` et `role` : l'agent, le
    fournisseur et le modèle restent vides jusqu'à ce que le rappel les lise
    dans la version.
    """

    agent: str
    fournisseur: str
    modele: str
    role: str
    version: str = ""


@dataclass(frozen=True)
class Equipe:
    """Une équipe du coffre, telle que son fichier la décrit."""

    nom: str  # le champ `nom:` du fichier
    chantier: str  # le carnet du chantier visé, en chemin RELATIF au coffre
    agents: tuple[AgentEquipe, ...]  # dans l'ordre du fichier — l'ordre de l'équipe
    fichier: str  # le fichier d'équipe, en chemin RELATIF — son identifiant


class EquipeAmbigue(Exception):
    """Plusieurs fichiers d'équipe portent le même `nom:`.

    On ne choisit pas à la place de l'auteur du coffre. Rendre la première par
    ordre alphabétique ferait rappeler **une composition en croyant en rappeler
    une autre** — et sans rien dire, ce qui est le pire des deux mondes : le geste
    réussit, la réponse est propre, l'équipe est fausse. Le coffre est tenu à la
    main : un doublon de nom y est une faute de frappe, et le seul service à lui
    rendre est de la nommer, avec les fichiers en cause pour qu'on sache lequel
    renommer.
    """

    def __init__(self, nom: str, fichiers: list[str]) -> None:
        self.nom = nom
        self.fichiers = sorted(fichiers)
        liste = " et ".join(f"« {f} »" for f in self.fichiers)
        super().__init__(
            f"{len(self.fichiers)} équipes portent le nom « {nom} » : {liste}. "
            "Le `nom:` d'une équipe doit être unique dans le coffre — "
            "renomme l'un de ces fichiers."
        )


def _lire_agent(ligne: str) -> AgentEquipe | None:
    """Un agent, tel qu'une ligne `agent | fournisseur | modèle | rôle` ou
    `version:<nom> | rôle` le décrit.

    None n'est pas une erreur : une ligne vide, un séparateur oublié ou un champ
    vide sont autant de façons d'écrire une ligne qui ne désigne personne.
    """
    champs = [champ.strip() for champ in ligne.split(SEPARATEUR)]
    prefixe = PREFIXE_VERSION.match(champs[0])
    if prefixe:
        # Le nom tel que le registre l'écrit : espaces resserrés (versions._nom).
        version = " ".join(champs[0][prefixe.end():].split())
        if not version:
            return None
        role = SEPARATEUR.join(champs[1:]).strip()
        return AgentEquipe(agent="", fournisseur="", modele="", role=role, version=version)
    if len(champs) < CHAMPS_OBLIGATOIRES:
        return None
    agent, fournisseur, modele = champs[0], champs[1], champs[2]
    if not agent or not fournisseur or not modele:
        return None
    # Le rôle est le reste : il peut contenir le séparateur, lui.
    role = SEPARATEUR.join(champs[CHAMPS_OBLIGATOIRES:]).strip()
    return AgentEquipe(agent=agent, fournisseur=fournisseur, modele=modele, role=role)


def lire_equipe(chemin_coffre: str, chemin_fichier: str) -> Equipe | None:
    """L'équipe que ce fichier décrit, ou None si ce n'en est pas une.

    None n'est pas une erreur : le dossier des équipes peut contenir des notes qui
    ne sont pas des équipes — brouillons, sommaire — et une équipe peut être
    inachevée. Autant de fichiers qui ne désignent aucune équipe à rappeler.
    """
    try:
        with open(chemin_fichier, "r", encoding="utf-8") as f:
            entete, _ = vault.lire_frontmatter(f.read())
    except (OSError, ValueError):
        return None

    nom = str(entete.get("nom", "")).strip()
    if not nom:
        return None

    brut = entete.get("agents", [])
    if not isinstance(brut, list):
        return None
    agents = tuple(a for a in (_lire_agent(str(ligne)) for ligne in brut) if a is not None)
    if not agents:
        return None

    chemin_fichier = os.path.abspath(chemin_fichier)
    return Equipe(
        nom=nom,
        # `chantier: ""` se lit `""` (le frontmatter garde les guillemets) :
        # sans les retirer, toutes les équipes « sans chantier » partageraient
        # un faux carnet, et une conversation par carnet (M3) les confondrait.
        chantier=str(entete.get("chantier", "")).strip().strip('"').strip("'").strip(),
        agents=agents,
        fichier=os.path.relpath(chemin_fichier, os.path.abspath(chemin_coffre)),
    )


def lister_equipes(chemin_coffre: str) -> list[Equipe]:
    """Les équipes du coffre, par ordre de nom.

    Un dossier absent rend une liste vide : le coffre n'a simplement pas encore
    d'équipe, ce n'est pas une panne.
    """
    dossier = os.path.join(chemin_coffre, DOSSIER_EQUIPES)
    try:
        fichiers = sorted(os.listdir(dossier))
    except OSError:
        return []

    equipes = []
    for nom_fichier in fichiers:
        if not nom_fichier.endswith(".md"):
            continue
        equipe = lire_equipe(chemin_coffre, os.path.join(dossier, nom_fichier))
        if equipe is not None:
            equipes.append(equipe)
    return sorted(equipes, key=lambda e: e.nom)


def resoudre(chemin_coffre: str, identifiant: str) -> Equipe | None:
    """L'équipe que `identifiant` désigne, **parmi celles du coffre**.

    Aucun chemin n'est accepté : `identifiant` est le nom tel que la liste l'a
    présenté, et il est comparé à l'identique. Un nom qui n'est pas une équipe du
    coffre ne résout rien — l'interface ne peut donc rappeler que ce que le coffre
    lui a présenté, et jamais une composition qu'une requête inventerait.

    Lève `EquipeAmbigue` si plusieurs fichiers portent ce nom : renvoyer la
    première ferait rappeler la mauvaise équipe **sans le dire**, ce qui est pire
    qu'un refus.
    """
    candidates = [e for e in lister_equipes(chemin_coffre) if e.nom == identifiant]
    if not candidates:
        return None
    if len(candidates) > 1:
        raise EquipeAmbigue(identifiant, [e.fichier for e in candidates])
    return candidates[0]
