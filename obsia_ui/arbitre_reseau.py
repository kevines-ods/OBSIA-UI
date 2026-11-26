"""L'arbitre des destinations hors liste (tranche 2 de la carte réseau,
`docs/CADRAGE-identite-session-relais.md`).

Le relais connaît une identité « session/agent » par la socket qui reçoit la
connexion ; quand la destination n'est pas dans la liste du pont, il demande
ici. Le verdict suit le niveau de la conversation (décision de l'utilisateur,
2026-11-26) :

- Dangereux : accordé, consigné par le relais ;
- Autonome sous le cran « sorties assumées » : accordé (D4 bis) ;
- sinon : refusé, avec une raison que le modèle lit (la carte réseau des
  niveaux Confiance et Autonome viendra en tranche 3) ;
- un sous-agent (`sa-…`) : jamais d'accord d'office (D8).

Le verdict ne bloque jamais : il rend tout de suite (D3).
"""
from __future__ import annotations

import re
from typing import Callable

from . import niveaux

ACCORDE, REFUSE = "accorde", "refuse"


def identite(id_session: str, agent: str, sous_agent: bool = False) -> str:
    """L'identité d'une socket : `session/agent`, l'agent du tour — normalisée
    au format que le relais accepte (relecture de #292 : une fiche nommée
    « Mon Agent » rendait toutes les commandes de la conversation impossibles)."""
    propre = re.sub(r"[^a-z0-9:._-]+", "-", (agent or "principal").lower()).strip("-._:")
    propre = (propre or "principal")[:57]
    # Le préfixe `sa-` est réservé aux sous-agents : un agent principal nommé
    # « SA Truc » ne doit pas être refusé partout comme sous-agent.
    if sous_agent:
        propre = propre if propre.startswith("sa-") else "sa-" + propre
    elif propre.startswith("sa-"):
        propre = "ag-" + propre
    return f"{id_session}/{propre[:60]}"


def fabriquer(magasin) -> Callable[[str, str, str, int], tuple[str, str]]:
    def arbitre(qui: str, pont: str, hote: str, port: int) -> tuple[str, str]:
        id_session, _, agent = qui.partition("/")
        if agent.startswith("sa-"):
            return REFUSE, ("un sous-agent ne sort pas hors de la liste blanche de son pont, "
                            "quel que soit le niveau de la conversation")
        session = magasin.obtenir(id_session)
        if session is None:
            return REFUSE, "conversation inconnue de l'interface"
        niveau = getattr(session, "niveau", "prudent")
        if niveau == "dangereux":
            return ACCORDE, ""
        if niveau == "autonome" and niveaux.sorties_assumees_en_vigueur(
                getattr(session, "sorties_assumees", "")):
            return ACCORDE, ""
        return REFUSE, (f"hors de la liste blanche du pont « {pont} », et le niveau « {niveau} » "
                        "de cette conversation ne l'ouvre pas — demande à la personne "
                        "d'autoriser cette destination")
    return arbitre
