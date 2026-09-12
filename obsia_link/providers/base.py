"""Contrat commun à tout fournisseur de modèle. Ollama est le premier
(cette tranche) ; un second fournisseur API arrive à la Phase 2 du plan,
sans toucher au reste — c'est tout l'intérêt de ce contrat étroit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Literal


class FournisseurInjoignable(Exception):
    """Le modèle est arrêté ou injoignable — message distinct exigé (US-7),
    nommant le modèle en cause. Ne jamais confondre avec une panne de
    l'outil lui-même.
    """


class FournisseurMalConfigure(Exception):
    """Une information nécessaire (clé, URL) manque — levée AVANT toute
    tentative de connexion (Phase 2, docs/PLAN.md) : ne jamais confondre
    « je n'ai pas essayé » avec « j'ai essayé et ça a échoué ».
    """


@dataclass(frozen=True)
class Morceau:
    type: Literal["raisonnement", "reponse"]
    texte: str


class Fournisseur:
    def repondre(self, prompt_systeme: str, instruction: str) -> Iterator[Morceau]:
        """Doit lever FournisseurInjoignable si le modèle ne répond pas —
        jamais laisser une exception réseau brute remonter telle quelle.
        """
        raise NotImplementedError
