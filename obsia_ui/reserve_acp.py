"""Une session d'agent par conversation (phase 23).

Mesuré le 2026-10-23 : un processus ACP par tour ne gardait **rien** du tour
précédent, et chaque message repayait tout le bloc fixe du harness. La réserve
garde, pour chaque conversation, **le** fournisseur ACP de son agent, vivant
d'un tour à l'autre.

Ce qu'elle tient :

- un réglage qui change (version, modèle, MCP, effort) relance la session au
  tour suivant — jamais pendant un tour, puisque le serveur n'en laisse tourner
  qu'un par conversation ;
- un agent arrêté, une inactivité au-delà du délai, un redémarrage de
  l'interface : le tour suivant repart d'une session neuve, **et le dit** ;
- un tour en cours n'est jamais « inactif » ;
- supprimer une conversation, repartir à zéro, arrêter l'interface : le pont
  est refermé.

La mémoire durable vit dans OBSIA (les carnets). Depuis la phase 30 (US-87),
une session neuve **subie** reprend le fil : son premier message porte la
transcription brute des échanges, et c'est dit ; une remise à zéro voulue ne
transmet rien, et l'agent repart alors sans le contexte des tours précédents.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from .garde_memoire import MemoireSaturee

#: Délai d'inactivité par défaut, en secondes (`OBSIA_UI_INACTIVITE_ACP`).
INACTIVITE_DEFAUT = 30 * 60


#: La fin de l'avis quand rien n'est repris — retirée quand le fil l'est (US-87).
SANS_CONTEXTE = (" L'agent repart sans le contexte des tours précédents — la mémoire "
                 "durable, elle, reste dans OBSIA.")


def avis_session_neuve(raison: str) -> str:
    return f"Session neuve : {raison}.{SANS_CONTEXTE}"


class Reserve:
    def __init__(self, inactivite: float = INACTIVITE_DEFAUT):
        self.inactivite = inactivite
        self._entrees: dict[str, dict] = {}
        self._raisons: dict[str, str] = {}
        #: Phase 30 (US-87) : les conversations dont la session neuve doit
        #: reprendre le fil — toute fermeture **subie** (pont arrêté,
        #: inactivité, redémarrage, réglage changé), jamais une remise à zéro
        #: voulue (`oublier`).
        self._reprises: set[str] = set()
        self._subies: set[str] = set()
        self._verrou = threading.Lock()
        self._fin = threading.Event()
        #: La garde mémoire (`garde_memoire.Garde`), posée par le serveur.
        self.garde = None
        threading.Thread(target=self._veiller, daemon=True).start()

    def prendre(self, id_session: str, signature: str, fabriquer: Callable, a_deja_parle: bool):
        """`(fournisseur, avis)` du tour qui commence ; `avis` est `None`
        quand la session continue."""
        with self._verrou:
            # Tranche 2 « mémoire du service » : service saturé, aucune session
            # neuve — refusée avant de toucher à l'état, une session qui
            # continue passe.
            existante = self._entrees.get(id_session)
            neuve = (existante is None or existante["signature"] != signature
                     or not existante["fournisseur"].vivant)
            if neuve and self.garde is not None and self.garde.saturee():
                raise MemoireSaturee(self.garde.message_de_refus())
            entree = self._entrees.pop(id_session, None)
            raison = None
            if entree is not None and entree["signature"] != signature:
                raison = "un réglage de la conversation a changé (version, modèle, MCP ou effort)"
            elif entree is not None and not entree["fournisseur"].vivant:
                raison = "l'agent s'était arrêté"
            elif entree is None:
                subie = id_session in self._subies
                self._subies.discard(id_session)
                raison = self._raisons.pop(id_session, None)
                if raison is None and a_deja_parle:
                    raison, subie = "l'interface a redémarré", True
                if raison and subie:
                    self._reprises.add(id_session)
            if raison and entree is not None:
                self._reprises.add(id_session)
                entree["fournisseur"].fermer()
                entree = None
        if entree is None:
            fournisseur = fabriquer()
            fournisseur.persistante = True
            entree = {"signature": signature, "fournisseur": fournisseur}
        entree["occupee"] = True
        entree["dernier"] = time.monotonic()
        # Un jeton par prise : seul le tour qui a pris l'entrée peut la rendre —
        # un tour ancien qui finit tard ne libère pas celle d'un tour récent.
        entree["jeton"] = jeton = object()
        with self._verrou:
            self._entrees[id_session] = entree
        return entree["fournisseur"], (avis_session_neuve(raison) if raison else None), jeton

    def fil_a_reprendre(self, id_session: str) -> bool:
        """Phase 30 (US-87) : vrai, **une fois**, si la session que vient de
        rendre `prendre` est neuve pour une raison subie — le fil doit alors
        partir avec le message."""
        with self._verrou:
            if id_session in self._reprises:
                self._reprises.discard(id_session)
                return True
            return False

    def rearmer(self, id_session: str) -> None:
        """Le tour qui devait reprendre le fil a échoué avant de l'envoyer :
        le suivant le reprendra."""
        with self._verrou:
            self._reprises.add(id_session)

    def rendre(self, id_session: str, jeton: object = None) -> None:
        with self._verrou:
            entree = self._entrees.get(id_session)
            if entree is not None and (jeton is None or entree.get("jeton") is jeton):
                entree["occupee"] = False
                entree["dernier"] = time.monotonic()

    def oublier(self, id_session: str, raison: str = "") -> None:
        with self._verrou:
            entree = self._entrees.pop(id_session, None)
            if raison:
                self._raisons[id_session] = raison
            self._subies.discard(id_session)
            self._reprises.discard(id_session)
        if entree is not None:
            entree["fournisseur"].fermer()

    def sessions(self) -> list[dict]:
        """Les sessions gardées, pour le relevé mémoire : identifiant, pid du
        pont, occupée ou non, secondes d'inactivité."""
        maintenant = time.monotonic()
        with self._verrou:
            return [{"id": sid, "pid": getattr(e["fournisseur"], "pid", 0) or 0,
                     "occupee": bool(e.get("occupee")),
                     "inactif_s": 0 if e.get("occupee") else int(maintenant - e.get("dernier", maintenant))}
                    for sid, e in self._entrees.items()]

    def fermer_inactives(self, raison: str) -> list[str]:
        """Ferme toutes les sessions qui ne portent pas de tour — une
        fermeture subie, comme l'inactivité : le tour suivant le dit et reprend
        le fil. Rend leurs identifiants."""
        with self._verrou:
            ids = [sid for sid, e in self._entrees.items() if not e.get("occupee")]
            entrees = [self._entrees.pop(sid) for sid in ids]
            for sid in ids:
                self._raisons[sid] = raison
                self._subies.add(sid)
        for entree in entrees:
            entree["fournisseur"].fermer()
        return ids

    def tout_fermer(self) -> None:
        self._fin.set()
        with self._verrou:
            entrees, self._entrees = list(self._entrees.values()), {}
        for entree in entrees:
            entree["fournisseur"].fermer()

    def _veiller(self) -> None:
        pas = max(0.2, min(5.0, self.inactivite / 3))
        while not self._fin.wait(pas):
            maintenant = time.monotonic()
            with self._verrou:
                endormies = [
                    sid for sid, e in self._entrees.items()
                    if not e.get("occupee") and maintenant - e["dernier"] > self.inactivite
                ]
            minutes = self.inactivite / 60
            duree = f"{minutes:g} min" if minutes >= 1 else f"{self.inactivite:g} s"
            for sid in endormies:
                # Revérifié sous le verrou : un tour a pu la reprendre entre-temps,
                # et un tour en cours n'est jamais « inactif ».
                with self._verrou:
                    e = self._entrees.get(sid)
                    if e is None or e.get("occupee") or time.monotonic() - e["dernier"] <= self.inactivite:
                        continue
                    self._entrees.pop(sid)
                    self._raisons[sid] = f"l'agent était inactif depuis plus de {duree}"
                    self._subies.add(sid)
                e["fournisseur"].fermer()
