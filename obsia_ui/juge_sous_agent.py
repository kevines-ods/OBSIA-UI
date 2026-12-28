"""Le jugement d'une commande de sous-agent : sans carte, avec carte, ou refusée.

À part du gestionnaire, dont chaque domaine ne porte qu'un mixin
(`tests/test_domaines_gestionnaire.py`).
"""
from __future__ import annotations

from typing import NamedTuple

from . import actions_importantes, niveaux as module_niveaux


class JugementDeCommande(NamedTuple):
    """Ce que l'interface décide d'une commande de sous-agent, et ce que sa carte dit."""
    verdict: str
    motif: str = ""
    consequences: tuple = ()
    a_ouvrir: frozenset = frozenset()


def commande_du_sous_agent(commande: str, *, niveau: str, lecture_seule: bool, dossier: str,
                           worktrees, ouvertes) -> JugementDeCommande:
    """La même liste d'actions importantes que la conversation (P3, US-126).

    `dossier` est le dossier de travail jetable : à lui, comme ses `worktrees`. Le
    coffre n'est pas une zone d'écriture d'un sous-agent (O2). `ouvertes` : les
    machines dont la personne a ouvert la consultation pendant **ce** lancement."""
    if not commande.strip():
        return JugementDeCommande(module_niveaux.DEMANDER, "l'agent ne montre pas la commande qu'il veut lancer")
    chez_lui = [*worktrees, dossier]
    try:
        jugement = actions_importantes.examiner(commande, dossier=dossier, zones=chez_lui, worktrees=chez_lui)
    except Exception:  # noqa: BLE001 — comme en conversation : ce qui ne se juge pas est refusé
        return JugementDeCommande(module_niveaux.REFUSER)
    neuves = {m: nom for m, nom in jugement.machines.items() if m not in ouvertes}
    verdict = module_niveaux.decider(niveau, "commande", lecture_seule=lecture_seule,
                                     important=jugement.importante is not None or bool(neuves))
    if verdict == module_niveaux.ACCORDER:
        return JugementDeCommande(verdict)
    if jugement.importante is not None:
        return JugementDeCommande(verdict, jugement.importante[1].replace("elle ", "la commande ", 1),
                                  tuple(actions_importantes.consequences(jugement)))
    if lecture_seule:
        return JugementDeCommande(verdict, "cet agent est en lecture seule : chacune de ses commandes attend votre accord")
    if neuves:
        return JugementDeCommande(verdict, actions_importantes.raison_d_acces(neuves.values()), (), frozenset(neuves))
    return JugementDeCommande(verdict)
