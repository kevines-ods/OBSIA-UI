"""Bornes de taille des sorties d'outils — résultats MCP et comptes rendus de
sous-agent.

Deux limites, lues dans l'environnement à l'usage (pas au démarrage) :

- ``OBSIA_UI_LIMITE_MCP`` — taille maximale d'un **résultat MCP** (défaut
  16 000 caractères). Le résultat est le texte que le modèle intègre à son
  contexte : au-delà de la borne, il dévore la fenêtre de la conversation.
- ``OBSIA_UI_LIMITE_SOUS_AGENT`` — taille maximale d'un **compte rendu de
  sous-agent** rendu au parent (défaut 8 000 caractères).

Les deux bornes partagent une seule coupe, pour que l'agent et l'écran voient
toujours la même version tronquée :

- **tête 3/4 + queue 1/4** de la borne, et entre les deux une mention du nombre
  de caractères tronqués et de l'indice d'action (``note``).
- **sous la borne : inchangé.** Une coupe, c'est une perte ; on ne coupe pas
  pour couper.

La coupe est faite au **point unique** qui alimente les deux destinataires
(``OutilsMcp.executer`` pour le résultat MCP, la carte ``compte_rendu`` pour le
compte rendu) — jamais d'un seul côté, jamais en silence.
"""

from __future__ import annotations

import os

#: Taille maximale par défaut d'un résultat MCP (caractères).
LIMITE_MCP_DEFAUT = 16_000
#: Taille maximale par défaut d'un compte rendu de sous-agent (caractères).
LIMITE_SOUS_AGENT_DEFAUT = 8_000

_VAR_MCP = "OBSIA_UI_LIMITE_MCP"
_VAR_SOUS_AGENT = "OBSIA_UI_LIMITE_SOUS_AGENT"


def _limite(var: str, defaut: int) -> int:
    """Litre une borne : la valeur de l'environnement, sinon le défaut.

    Une valeur vide, nulle, négative ou illisible retombe sur le défaut — une
    borne mal réglée ne doit pas couper tout net ni, à l'inverse, laisser passer
    tout.
    """
    brut = os.environ.get(var, "").strip()
    if not brut:
        return defaut
    try:
        valeur = int(brut)
    except ValueError:
        return defaut
    return valeur if valeur > 0 else defaut


def limite_mcp() -> int:
    """La borne d'un résultat MCP, lue de ``OBSIA_UI_LIMITE_MCP``."""
    return _limite(_VAR_MCP, LIMITE_MCP_DEFAUT)


def limite_sous_agent() -> int:
    """La borne d'un compte rendu de sous-agent, lue de ``OBSIA_UI_LIMITE_SOUS_AGENT``."""
    return _limite(_VAR_SOUS_AGENT, LIMITE_SOUS_AGENT_DEFAUT)


def tronquer(texte: str, limite: int, note: str) -> str:
    """Borne la taille de ``texte`` à ``limite`` caractères.

    Sous la borne, le texte est renvoyé **inchangé** (une coupe, c'est une
    perte). Au-delà : **tête 3/4 + queue 1/4** de la borne, avec entre les
    deux une mention du nombre de caractères tronqués et de l'indice d'action
    ``note`` (ex. « relancer l'outil avec un filtre ou relire la source »).

    La tête garde le début (le plus informatif d'un résultat), la queue garde
    la fin (conclusion, chiffres) ; la mention dit combien a disparu et quoi
    faire pour le récupérer.
    """
    if len(texte) <= limite:
        return texte
    tete = limite * 3 // 4
    queue = limite - tete
    tronques = len(texte) - tete - queue
    return f"{texte[:tete]}\n… {tronques} car. tronqués — {note} …\n{texte[-queue:]}"
