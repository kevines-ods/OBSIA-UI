"""Les zones d'écriture du §2 de VAULT-CONTRACT.md — appliquées ici côté
serveur, jamais laissées à la confiance du modèle.

Point central de cette tranche (1b) : la fuite qu'AIo a connue venait de
droits posés sur l'agent, partagé entre sessions, plutôt que sur la
session elle-même. Ici, les zones se recalculent à partir de
`session.agent` à chaque vérification — rien n'est mis en cache sur un
objet partagé entre sessions.
"""

from __future__ import annotations

import os


class HorsZone(Exception):
    """Le chemin demandé sort des zones que le §2 autorise pour cet agent."""


def zones_autorisees(chemin_coffre: str, nom_agent: str) -> list[str]:
    """Chemins absolus et résolus (realpath) des deux zones directes du §2 —
    `brouillon/` (sans restriction) et `mémoire/<nom_agent>/` (jamais un
    autre agent). `IA/skills/` (créateur-de-skill) n'entre pas dans le
    périmètre de cette tranche.
    """
    racine_obsia = os.path.join(chemin_coffre, "OBSIA")
    return [
        os.path.realpath(os.path.join(racine_obsia, "brouillon")),
        os.path.realpath(os.path.join(racine_obsia, "mémoire", nom_agent)),
    ]


def resoudre_chemin_ecriture(chemin_coffre: str, nom_agent: str, chemin_relatif: str) -> str:
    """Résout `chemin_relatif` (donné par le modèle, donc jamais fiable tel
    quel) en chemin absolu, et lève HorsZone s'il tombe hors des zones
    autorisées — traversée de répertoire (`../`) comprise, puisque
    realpath() la résout avant la comparaison.
    """
    racine_obsia = os.path.join(chemin_coffre, "OBSIA")
    candidat = os.path.realpath(os.path.join(racine_obsia, chemin_relatif))
    autorisees = zones_autorisees(chemin_coffre, nom_agent)
    for zone in autorisees:
        if candidat == zone or candidat.startswith(zone + os.sep):
            return candidat
    raise HorsZone(
        f"« {chemin_relatif} » sort des zones autorisées pour l'agent "
        f"« {nom_agent} » (brouillon/, mémoire/{nom_agent}/)."
    )
