"""Le rattachement automatique d'une conversation à son carnet (M4, US-105).

Une conversation **sans carnet** dont un tour crée un carnet en cours, attribué
à l'agent de la conversation, est rattachée à ce carnet à la fin du tour. Le
rattachement ne vaut qu'une fois : une conversation rattachée ne change jamais
de carnet (cadrage, « Le rattachement ne vaut qu'une fois »).

Il n'est **jamais deviné** (décision structurante du chantier) : deux carnets
apparus dans le même tour, ou une autre conversation sans carnet du même agent
qui travaillait en même temps, et l'on ne sait plus quel carnet est le sien —
aucun rattachement, et la ligne du fil dit pourquoi.

« Apparu pendant ce tour » se lit par différence : les carnets en cours relevés
au départ du tour, contre ceux relevés à sa fin. Un carnet créé puis supprimé
dans le tour, illisible, clos ou sans `agent:` n'est pas en cours
(`chantiers.lire_chantier`) : il n'apparaît pas.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from . import chantiers


@dataclass
class Fenetre:
    """Un tour d'une conversation sans carnet : ce qu'il a vu au départ, et
    quand il a couru — c'est ce qui dit si deux conversations du même agent
    ont pu créer le même carnet."""

    session: str
    agent: str
    avant: frozenset
    # M5 : la conversation est née d'un projet — seul un carnet de ce projet
    # la rattache. Vide pour une conversation née de rien.
    projet: str = ""
    debut: float = field(default_factory=time.monotonic)
    fin: float | None = None


class Fenetres:
    """Les tours en cours, et ceux finis qui recouvrent encore un tour en cours."""

    def __init__(self) -> None:
        self._verrou = threading.Lock()
        self._toutes: list[Fenetre] = []

    def ouvrir(self, chemin_coffre: str, session: str, agent: str, projet: str = "") -> Fenetre:
        fenetre = Fenetre(session, agent, carnets_en_cours(chemin_coffre), projet)
        with self._verrou:
            self._toutes.append(fenetre)
        return fenetre

    def fermer(self, fenetre: Fenetre) -> bool:
        """Clôt la fenêtre ; rend vrai si une autre conversation sans carnet du
        même agent a couru en même temps."""
        with self._verrou:
            fenetre.fin = time.monotonic()
            voisine = any(
                f is not fenetre and f.agent == fenetre.agent and f.session != fenetre.session
                and f.debut < fenetre.fin and (f.fin is None or f.fin > fenetre.debut)
                for f in self._toutes
            )
            # Une fenêtre finie ne sert plus quand aucune fenêtre ouverte n'a
            # commencé avant sa fin.
            ouvertes = [f.debut for f in self._toutes if f.fin is None]
            plus_ancienne = min(ouvertes) if ouvertes else float("inf")
            self._toutes = [f for f in self._toutes if f.fin is None or f.fin > plus_ancienne]
        return voisine


def carnets_en_cours(chemin_coffre: str) -> frozenset:
    return frozenset(c.carnet for c in chantiers.carnets_en_cours(chemin_coffre))


def decider(chemin_coffre: str, fenetre: Fenetre, voisine: bool, pris: set) -> dict | None:
    """Ce que la fin du tour décide : `None` (rien à dire), un rattachement
    `{carnet, projet, titre}`, ou un refus `{refus, carnets}`."""
    nouveaux = [c for c in chantiers.carnets_en_cours(chemin_coffre)
                if c.carnet not in fenetre.avant and c.agent == fenetre.agent and c.carnet not in pris
                and (not fenetre.projet or chantiers.projet_du_carnet(c.carnet) == fenetre.projet)]
    if not nouveaux:
        return None
    noms = sorted(c.carnet for c in nouveaux)
    if voisine:
        return {"refus": (f"Une autre conversation de {fenetre.agent} sans carnet travaillait en "
                          "même temps : on ne sait pas laquelle a créé ce carnet. Aucun "
                          "rattachement — ouvrez sa conversation depuis le menu."),
                "carnets": noms}
    if len(nouveaux) > 1:
        return {"refus": ("Plusieurs carnets créés pendant ce tour : on ne devine pas lequel "
                          "est celui de la conversation. Aucun rattachement — ouvrez la "
                          "conversation du carnet voulu depuis le menu."),
                "carnets": noms}
    chantier = nouveaux[0]
    return {"carnet": chantier.carnet, "projet": chantier.nom, "titre": chantier.titre}


#: Les fenêtres du service.
FENETRES = Fenetres()
