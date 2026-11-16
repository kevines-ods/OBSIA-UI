"""Les niveaux d'autorisation d'une session (2026-10-31).

Pour chaque catégorie de demande (`permissions.classer`), le niveau dit s'il
faut **accorder** d'office, **demander** à l'utilisateur ou **refuser**. Ce
module ne lit rien et n'écrit rien : c'est le tableau, et lui seul.

Deux bornes qu'aucun niveau ne franchit :
- un **secret nommé** n'est jamais accordé d'office, et ne se demande qu'au
  niveau Dangereux avec un modèle local — branche aujourd'hui inatteignable :
  seuls les agents ACP demandent, et ils comptent comme distants ; elle sert
  le jour où un modèle local agira lui-même — le contrat du coffre (§4) veut qu'un secret
  ne sorte pas de la machine ;
- un agent en **lecture seule** n'obtient d'office que la lecture : tout le
  reste se demande, au mieux.

**Ce que vaut Autonome** (décision de l'utilisateur, 2026-10-31) : les
commandes passent sans question. Une commande n'a pas de chemin à juger —
`cat ~/.ssh/…` passe comme `git status` : à partir d'Autonome, l'agent a la
main sur la machine, dans les limites de l'utilisateur qui fait tourner le
serveur. La borne des secrets ne vaut que pour les chemins nommés.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

NIVEAUX = ("prudent", "confiance", "autonome", "dangereux")
PAR_DEFAUT = "prudent"

ACCORDER, DEMANDER, REFUSER = "accorder", "demander", "refuser"

# Outils MCP d'un modèle direct (2026-11-16) : la classe vient de la fiche ;
# effet externe et non déclaré se demandent à tous les niveaux, Dangereux compris.
_TABLEAU = {
    #               lecture_coffre lecture_hors ecriture_zone ecriture_hors commande autre
    "prudent":   {"lecture_coffre": DEMANDER, "lecture_hors_coffre": DEMANDER,
                  "ecriture_zone": DEMANDER, "ecriture_hors_zone": REFUSER,
                  "commande": DEMANDER, "autre": DEMANDER,
                  "mcp_lecture": DEMANDER, "mcp_ecriture_locale": DEMANDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
    "confiance": {"lecture_coffre": ACCORDER, "lecture_hors_coffre": DEMANDER,
                  "ecriture_zone": DEMANDER, "ecriture_hors_zone": REFUSER,
                  "commande": DEMANDER, "autre": DEMANDER,
                  "mcp_lecture": ACCORDER, "mcp_ecriture_locale": DEMANDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
    "autonome":  {"lecture_coffre": ACCORDER, "lecture_hors_coffre": DEMANDER,
                  "ecriture_zone": ACCORDER, "ecriture_hors_zone": DEMANDER,
                  "commande": ACCORDER, "autre": DEMANDER,
                  "mcp_lecture": ACCORDER, "mcp_ecriture_locale": ACCORDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
    "dangereux": {"lecture_coffre": ACCORDER, "lecture_hors_coffre": ACCORDER,
                  "ecriture_zone": ACCORDER, "ecriture_hors_zone": ACCORDER,
                  "commande": ACCORDER, "autre": ACCORDER,
                  "mcp_lecture": ACCORDER, "mcp_ecriture_locale": ACCORDER,
                  "mcp_effet_externe": DEMANDER, "mcp_non_declare": DEMANDER},
}

_LECTURES = ("lecture_coffre", "lecture_hors_coffre", "mcp_lecture")


def normaliser(niveau) -> str:
    """Un niveau connu, ou le niveau par défaut."""
    return niveau if niveau in NIVEAUX else PAR_DEFAUT

def est_une_elevation(ancien, nouveau) -> bool:
    """`nouveau` monte-t-il au-dessus de `ancien` ?

    Dangereux compte toujours comme une élévation : il s'atteint par un mot
    écrit, jamais depuis un canal qui se déclare (T4-4). Un niveau inconnu
    n'est pas une élévation — c'est `regler_niveau` qui le refuse.
    """
    if nouveau == "dangereux":
        return True
    if nouveau not in NIVEAUX:
        return False
    return NIVEAUX.index(nouveau) > NIVEAUX.index(normaliser(ancien))


def decider(niveau: str, categorie: str, *, lecture_seule: bool, modele_local: bool,
            harnais: bool = False) -> str:
    """`accorder`, `demander` ou `refuser` pour cette catégorie à ce niveau.

    `harnais` (H4, décision de l'utilisateur 2026-11-15) : une commande qu'un
    modèle **distant** fait lancer par le harnais d'outils se demande toujours,
    sauf en Dangereux — le masquage ne reconnaît pas tout ce qu'une commande
    peut sortir. Les agents ACP ne passent pas par là : rien ne change pour eux."""
    niveau = normaliser(niveau)
    if categorie == "refus":
        return REFUSER
    if categorie == "secret":
        return DEMANDER if niveau == "dangereux" and modele_local else REFUSER
    verdict = _TABLEAU[niveau].get(categorie, DEMANDER)
    if lecture_seule and verdict == ACCORDER and categorie not in _LECTURES:
        return DEMANDER
    if harnais and categorie == "commande" and not modele_local and niveau != "dangereux" \
            and verdict == ACCORDER:
        return DEMANDER
    return verdict


#: Le mot qu'il faut écrire pour passer une session en Dangereux.
CONFIRMATION_DANGEREUX = "dangereux"

_TAILNET = ipaddress.ip_network("100.64.0.0/10")


def adresse_locale(url: str) -> bool:
    """Le modèle derrière cette adresse tourne-t-il sur la machine ou le
    réseau privé ? Boucle, IP privée ou tailnet : oui. Un **nom** d'hôte
    (hors `localhost`) ne se juge pas sans le résoudre, et une adresse
    publique est distante : non. Dans le doute, distant — un secret ne doit
    pas sortir de la machine (§4 du contrat)."""
    try:
        hote = urlparse(url or "").hostname or ""
    except ValueError:
        return False
    if hote == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(hote)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or (ip.version == 4 and ip in _TAILNET)
