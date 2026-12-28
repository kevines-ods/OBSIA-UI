"""La réinitialisation programmée (O3b ; US-114, US-115).

Un projet règle un seuil, en part de la fenêtre du modèle. Une fois le seuil
franchi, le premier commit du carnet de la conversation qui porte « Étape en
cours » fait repartir l'agent, à la fin de son tour, dans une session neuve qui
ne reçoit que le bloc carnet. Un agent qui ne commite pas n'est jamais
réinitialisé.

Ce module juge et relit ; il n'agit pas. Le geste est au magasin
(`session.repartir_au_carnet`), l'ordre au gestionnaire.
"""

from __future__ import annotations

from . import chantiers
from .ligne_de_tour import _git

#: Pourquoi la session de l'agent est neuve : sans elle, la réserve croirait à un
#: redémarrage de l'interface.
RAISON = "le contexte a été réinitialisé après un commit du carnet"
AVIS = "L'agent n'a reçu que l'étape en cours de son carnet et ce message."


def depasse(tokens: int | None, fenetre: int | None, seuil: int | None) -> bool:
    """Le contexte a-t-il atteint `seuil` pour cent de la fenêtre ? Un compte ou
    une fenêtre que le fournisseur ne rapporte pas ne dépasse jamais."""
    return bool(tokens and fenetre and seuil) and tokens * 100 >= seuil * fenetre


def commit_d_etape(coffre: str, carnet: str, depuis: float) -> str:
    """Le dernier commit du carnet, s'il est postérieur à `depuis` et porte une
    étape en cours ; sinon "". Git date à la seconde : un commit de la seconde
    même du franchissement ne compte pas, le suivant comptera."""
    dernier = _git(coffre, "log", "-1", "--format=%H %ct", "--", f":(literal){carnet}")
    if dernier.returncode != 0 or not dernier.stdout.strip():
        return ""
    sha, date = dernier.stdout.split()
    if int(date) <= int(depuis):
        return ""
    contenu = _git(coffre, "show", f"{sha}:./{carnet}")
    if contenu.returncode != 0 or chantiers.etape_en_cours(contenu.stdout)[1] not in ("ligne", "section"):
        return ""
    return sha


def reprise(bloc: str) -> str:
    """Ce que la session neuve reçoit avant le message suivant : le bloc carnet,
    et rien du fil."""
    return ("[Reprise de conversation] Ton contexte a été réinitialisé après le commit de ton carnet : "
            "tu repars de lui, sans la transcription des échanges précédents.\n\n"
            + bloc + "\n\n[Fin de la reprise — nouveau message ci-dessous]\n\n")
