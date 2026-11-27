"""L'arbitre des destinations hors liste (tranches 2 et 3 de la carte réseau,
`docs/CADRAGE-identite-session-relais.md`).

Le relais connaît une identité « session/agent » par la socket qui reçoit la
connexion ; quand la destination n'est pas dans la liste du pont, il demande
ici. Le verdict suit le niveau de la conversation (décision de l'utilisateur,
2026-11-26) :

- Dangereux : accordé, consigné par le relais ;
- Autonome sous le cran « sorties assumées » : accordé (D4 bis) ;
- Confiance et Autonome : une **carte réseau** posée à la personne (tranche 3,
  D3-D5) — le relais répond aussitôt 403 « carte posée » ; l'accord « une
  fois » vaut ce tour et le suivant, 30 minutes au plus ;
- Prudent : refusé, avec une raison que le modèle lit ;
- un sous-agent (`sa-…`, T4, D9) : le verdict suit **son** niveau, inscrit
  au magasin à son lancement — Prudent refusé, Confiance et Autonome une
  carte dans la conversation parente, Dangereux accordé ; une identité sa-
  inconnue du magasin, ou le pont `admin`, est refusée.

Le verdict ne bloque jamais : il rend tout de suite (D3).
"""
from __future__ import annotations

import re
from typing import Callable

from . import niveaux

ACCORDE, REFUSE, CARTE_POSEE = "accorde", "refuse", "carte_posee"

#: Les niveaux où une destination hors liste devient une carte (décision de
#: l'utilisateur, 2026-11-26).
NIVEAUX_A_CARTE = ("confiance", "autonome")


def outil_du_pont(pont: str) -> str:
    """Ce que la carte nomme comme demandeur : le pont le sait, pas l'outil
    exact — un serveur MCP, ou les commandes de l'agent (relecture de #293)."""
    if pont.startswith("mcp:"):
        return f"le serveur MCP « {pont[4:]} »"
    return "les commandes de l'agent" + (" (accès distant)" if pont == "admin" else "")


def identite(id_session: str, agent: str, sous_agent: bool = False, jeton: str = "") -> str:
    """L'identité d'une socket : `session/agent`, l'agent du tour — normalisée
    au format que le relais accepte (relecture de #292 : une fiche nommée
    « Mon Agent » rendait toutes les commandes de la conversation impossibles)."""
    propre = re.sub(r"[^a-z0-9:._-]+", "-", (agent or "principal").lower()).strip("-._:")
    propre = (propre or "principal")[:57]
    # Le préfixe `sa-` est réservé aux sous-agents : un agent principal nommé
    # « SA Truc » ne doit pas être refusé partout comme sous-agent.
    if sous_agent:
        propre = propre if propre.startswith("sa-") else "sa-" + propre
        # D9 bis : une identité **par lancement** — deux sous-agents de la même
        # version ne partagent ni carte, ni accord, ni ligne de journal. Le
        # jeton survit à la coupe : c'est la version qui se raccourcit.
        jeton = re.sub(r"[^a-z0-9]+", "", (jeton or "").lower())[:12]
        if jeton:
            return f"{id_session}/{propre[:59 - len(jeton)].rstrip('-._:')}-{jeton}"
    elif propre.startswith("sa-"):
        propre = "ag-" + propre
    return f"{id_session}/{propre[:60]}"


def _par_carte(magasin, session, qui_agent: str, pont: str, hote: str, port: int,
               nom: str = "") -> tuple[str, str]:
    """La carte réseau (D3-D5 ; D9 pour un sous-agent) : le verdict qu'elle rend."""
    destination = f"{hote}:{port}"
    etat, _ = magasin.carte_reseau(session, qui_agent, pont, destination, outil_du_pont(pont))
    if etat == "autorisee":
        return ACCORDE, ""
    if etat == "refusee":
        return REFUSE, (f"la personne a refusé {destination} pour ce pont — "
                        "continue sans cette destination")
    if etat == "sans_tour":
        if nom:
            return REFUSE, (f"la conversation qui a lancé le sous-agent « {nom} » n'a plus de "
                            "tour en cours : aucune carte ne peut être posée à la personne")
        return REFUSE, (f"aucun tour en cours pour l'agent « {qui_agent} » dans cette "
                        "conversation : aucune carte ne peut être posée à la personne")
    deja = "déjà posée" if etat == "deja_posee" else "posée"
    return CARTE_POSEE, (f"une carte est {deja} à la personne pour {destination} ; "
                         "continue sans cette destination, et relance quand elle "
                         "aura répondu — au besoin au message suivant")


def _sous_agent(magasin, qui: str, id_session: str, agent: str, pont: str,
                hote: str, port: int) -> tuple[str, str]:
    """D9 / D9 bis : le niveau lu est celui du sous-agent, inscrit à son lancement."""
    if pont == "admin":
        return REFUSE, ("le pont « admin » reste fermé à tout sous-agent : le travail "
                        "distant passe par le courrier à l'administrateur")
    lire = getattr(magasin, "sous_agent_reseau", None)
    inscrit = lire(qui) if lire is not None else None
    if not inscrit:
        return REFUSE, "sous-agent inconnu de l'interface (non lancé, ou déjà terminé)"
    session = magasin.obtenir(id_session)
    if session is None:
        return REFUSE, "conversation inconnue de l'interface"
    niveau = inscrit.get("niveau", "prudent")
    if niveau == "dangereux":
        return ACCORDE, ""
    if niveau in NIVEAUX_A_CARTE and hasattr(magasin, "carte_reseau"):
        return _par_carte(magasin, session, agent, pont, hote, port,
                          nom=inscrit.get("nom") or agent)
    return REFUSE, (f"hors de la liste blanche du pont « {pont} », et le niveau « {niveau} » "
                    "du sous-agent ne l'ouvre pas")


def fabriquer(magasin) -> Callable[[str, str, str, int], tuple[str, str]]:
    def arbitre(qui: str, pont: str, hote: str, port: int) -> tuple[str, str]:
        id_session, _, agent = qui.partition("/")
        if agent.startswith("sa-"):
            return _sous_agent(magasin, qui, id_session, agent, pont, hote, port)
        session = magasin.obtenir(id_session)
        if session is None:
            return REFUSE, "conversation inconnue de l'interface"
        niveau = getattr(session, "niveau", "prudent")
        if niveau == "dangereux":
            return ACCORDE, ""
        if niveau == "autonome" and niveaux.sorties_assumees_en_vigueur(
                getattr(session, "sorties_assumees", "")):
            return ACCORDE, ""
        if niveau in NIVEAUX_A_CARTE and hasattr(magasin, "carte_reseau"):
            return _par_carte(magasin, session, agent, pont, hote, port)
        return REFUSE, (f"hors de la liste blanche du pont « {pont} », et le niveau « {niveau} » "
                        "de cette conversation ne l'ouvre pas — demande à la personne "
                        "d'autoriser cette destination")
    return arbitre
