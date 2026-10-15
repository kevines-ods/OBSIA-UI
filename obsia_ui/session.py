"""Le modèle de session — décidé à la porte 6 (docs/PLAN.md) : une session
est une suite ORDONNÉE de tours, jamais un état unique qui s'écraserait.
Cette tranche (1a) n'affiche que le dernier tour, mais le stocke déjà en
liste : la tranche 3 du plan (le fil des tours précédents) n'aura qu'un
écran à ajouter, pas ce modèle à réécrire.

Persistance : un fichier JSON par session (pas de base de données, cf.
docs/STACK.md), écrit après chaque tour terminé — suffisant pour survivre à
un redémarrage du service, pas conçu pour rejouer un historique entre
sessions différentes (hors périmètre du cadrage).
"""

from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field


@dataclass
class Tour:
    instruction: str
    agent: str = ""  # agent qui EXÉCUTE ce tour — le sien pour un tour normal,
    # celui du délégataire pour un tour né d'une délégation (Phase 4, US-10) ;
    # jamais mis en cache ailleurs que sur le tour lui-même, pour la même
    # raison qu'au §2 (permissions.py) : la zone d'écriture se recalcule
    # toujours à partir de CE champ, jamais de celui de la session.
    reponse: str = ""
    raisonnement: str | None = None  # None = ce modèle n'en fournit pas (US-8)
    horodatage: float = field(default_factory=time.time)
    termine: bool = False
    erreur: str | None = None  # message distinct si le modèle est injoignable (US-7)
    action: dict | None = None
    # statut de l'action : "en_attente" | "validee" | "refusee" | "hors_zone"
    # posée par le SERVEUR (permissions.py), jamais par simple confiance au modèle
    delegation: dict | None = None
    # statut de la délégation : "acceptee" (l'agent existe, un tour a été
    # lancé pour elle) | "agent_inconnu" (refusée d'office, aucun tour créé —
    # aucun rôle n'est inventé, VAULT-CONTRACT.md §1)


@dataclass
class Session:
    id: str
    agent: str
    fournisseur: str
    modele: str
    tours: list[Tour] = field(default_factory=list)

    def vers_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def depuis_dict(d: dict) -> "Session":
        tours = [Tour(**t) for t in d.get("tours", [])]
        return Session(
            id=d["id"],
            agent=d["agent"],
            fournisseur=d["fournisseur"],
            modele=d["modele"],
            tours=tours,
        )


class MagasinDeSessions:
    """Garde les sessions en mémoire (accès concurrent depuis plusieurs
    appareils, US-2/US-11) et les persiste sur disque après chaque tour.
    """

    def __init__(self, dossier_donnees: str):
        self.dossier_donnees = dossier_donnees
        os.makedirs(dossier_donnees, exist_ok=True)
        self._sessions: dict[str, Session] = {}
        self._abonnes: dict[str, list[queue.Queue]] = {}
        self._verrou = threading.Lock()

    def _chemin(self, id_session: str) -> str:
        return os.path.join(self.dossier_donnees, f"{id_session}.json")

    def creer(self, agent: str, fournisseur: str, modele: str) -> Session:
        session = Session(
            id=uuid.uuid4().hex, agent=agent, fournisseur=fournisseur, modele=modele
        )
        with self._verrou:
            self._sessions[session.id] = session
        self._sauvegarder(session)
        return session

    def obtenir(self, id_session: str) -> Session | None:
        with self._verrou:
            if id_session in self._sessions:
                return self._sessions[id_session]
        # pas encore en mémoire : tenter de la relire (survit à un redémarrage)
        chemin = self._chemin(id_session)
        if not os.path.isfile(chemin):
            return None
        with open(chemin, "r", encoding="utf-8") as f:
            session = Session.depuis_dict(json.load(f))
        with self._verrou:
            self._sessions[session.id] = session
        return session

    def lister(self) -> list[Session]:
        with self._verrou:
            return list(self._sessions.values())

    def _sauvegarder(self, session: Session) -> None:
        chemin = self._chemin(session.id)
        # Un temporaire **à nom unique par écriture**, et non `chemin + ".tmp"`.
        # Deux fils — ou deux processus — qui enregistrent la même session se
        # disputaient ce même fichier : le premier `os.replace` l'emportait, le
        # second le cherchait en vain (`FileNotFoundError`), et rien n'empêchait
        # leurs deux écritures de s'entrelacer dans le même temporaire avant
        # cela. `mkstemp` donne à chaque écriture un nom que personne d'autre ne
        # vise — ce qu'un verrou tenu pendant l'écriture ne ferait pas pour deux
        # processus.
        #
        # Le temporaire naît dans le **dossier de destination** : `os.replace`
        # n'est atomique qu'à l'intérieur d'un même système de fichiers.
        descripteur, temporaire = tempfile.mkstemp(
            dir=self.dossier_donnees, prefix=f"{session.id}.", suffix=".tmp"
        )
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump(session.vers_dict(), f, ensure_ascii=False, indent=2)
            os.replace(temporaire, chemin)  # atomique : jamais de fichier à moitié écrit
        except BaseException:
            # Un temporaire ne doit pas survivre à une écriture avortée : ce
            # serait un fichier de plus, invisible, dans le dossier des sessions.
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise

    def demarrer_tour(self, session: Session, instruction: str, agent: str | None = None) -> Tour:
        """`agent` par défaut à celui de la session (un tour lancé par
        l'utilisateur) ; explicite pour un tour né d'une délégation (Phase 4)
        — c'est ce champ, jamais celui de la session, qui décide ensuite des
        zones d'écriture et du prompt de base utilisés pour CE tour.
        """
        tour = Tour(instruction=instruction, agent=agent or session.agent)
        with self._verrou:
            session.tours.append(tour)
        self._publier(session.id, {"type": "tour_demarre", "tour": asdict(tour)})
        return tour

    def ajouter_raisonnement(self, session: Session, tour: Tour, morceau: str) -> None:
        with self._verrou:
            tour.raisonnement = (tour.raisonnement or "") + morceau
        self._publier(
            session.id, {"type": "raisonnement", "morceau": morceau}
        )

    def ajouter_reponse(self, session: Session, tour: Tour, morceau: str) -> None:
        with self._verrou:
            tour.reponse += morceau
        self._publier(session.id, {"type": "reponse", "morceau": morceau})

    def finaliser_reponse(self, session: Session, tour: Tour, texte_final: str) -> None:
        """Remplace la réponse accumulée par sa version nettoyée du bloc
        ```action (obsia_ui/actions.py) — appelé une fois le tour terminé,
        jamais pendant le direct (cf. commentaire dans server.py).
        """
        with self._verrou:
            tour.reponse = texte_final

    def terminer_tour(self, session: Session, tour: Tour, erreur: str | None = None) -> None:
        with self._verrou:
            tour.termine = True
            tour.erreur = erreur
        try:
            self._sauvegarder(session)
        except Exception as exc:  # noqa: BLE001 — volontairement large, cf. ci-dessous
            # L'enregistrement peut échouer sans que ce soit une panne de
            # l'agent : dossier de données plein, montage qui hoquette, chemin
            # remplacé par autre chose. Cet échec ne doit **pas** sauter la
            # publication qui suit : un abonné SSE qui n'entend jamais
            # `tour_termine` attend sans fin, et l'exception, levée ici dans un
            # fil de travail qui est un démon, tuait ce fil **en silence** —
            # exactement le symptôme que cette tranche vient de fermer. Il ne
            # rentre pas par la porte de l'écriture.
            #
            # La publication a donc lieu quand même, et l'échec **voyage dans
            # l'événement** : l'utilisateur lit ce qui n'a pas pu être gardé au
            # lieu d'un silence, et le tour reste terminé côté interface — la
            # prochaine écriture réussie remet le document d'aplomb.
            #
            # Seul `terminer_tour` est protégé de la sorte, et c'est
            # délibéré : les autres écritures (proposer_action, decider_action,
            # proposer_delegation) sont appelées dans le chemin d'une requête,
            # où lever est la bonne réponse — il y a quelqu'un pour la lire.
            # Ici, la seule chose qui compte est que la fin du tour **parvienne**
            # à qui l'attend.
            erreur = self._echec_d_enregistrement(erreur, exc)
            with self._verrou:
                tour.erreur = erreur
        self._publier(
            session.id, {"type": "tour_termine", "erreur": erreur}
        )

    @staticmethod
    def _echec_d_enregistrement(erreur: str | None, exc: Exception) -> str:
        """Le message d'un tour terminé quand c'est **l'écriture** qui a échoué.
        L'erreur de l'agent, quand il y en avait une, n'est pas écrasée : les
        deux sont dites, dans l'ordre où elles sont arrivées.
        """
        detail = (
            "Le document de la session n'a pas pu être enregistré après la fin "
            f"du tour ({type(exc).__name__} : {exc}). Le tour est bien terminé "
            "côté interface ; c'est l'écriture sur le disque qui a échoué."
        )
        return f"{erreur}\n{detail}" if erreur else detail

    def proposer_action(self, session: Session, tour: Tour, action: dict, statut: str) -> None:
        """`statut` est déjà tranché par l'appelant (permissions.py) avant
        d'arriver ici : "en_attente" (dans les zones) ou "hors_zone" (refusée
        d'office, jamais montrée comme validable — cf. décision produit du
        cadrage).
        """
        with self._verrou:
            tour.action = {**action, "statut": statut}
        self._sauvegarder(session)
        self._publier(session.id, {"type": "action_proposee", "action": tour.action})

    def proposer_delegation(self, session: Session, tour: Tour, delegation: dict, statut: str) -> None:
        """`statut` est déjà tranché par l'appelant (server.py) avant
        d'arriver ici : "acceptee" (l'agent visé existe dans le coffre) ou
        "agent_inconnu" (refusée d'office — aucun tour n'est créé pour elle).
        """
        with self._verrou:
            tour.delegation = {**delegation, "statut": statut}
        self._sauvegarder(session)
        self._publier(session.id, {"type": "delegation_proposee", "delegation": tour.delegation})

    def decider_action(self, session: Session, tour: Tour, validee: bool) -> None:
        with self._verrou:
            if tour.action is None or tour.action.get("statut") != "en_attente":
                raise ValueError("aucune action en attente sur ce tour")
            tour.action["statut"] = "validee" if validee else "refusee"
        self._sauvegarder(session)
        self._publier(session.id, {"type": "action_decidee", "action": tour.action})

    # --- diffusion en direct (SSE) ---------------------------------------

    def abonner(self, id_session: str) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._verrou:
            self._abonnes.setdefault(id_session, []).append(q)
        return q

    def desabonner(self, id_session: str, q: queue.Queue) -> None:
        with self._verrou:
            abonnes = self._abonnes.get(id_session, [])
            if q in abonnes:
                abonnes.remove(q)

    def _publier(self, id_session: str, evenement: dict) -> None:
        with self._verrou:
            abonnes = list(self._abonnes.get(id_session, []))
        for q in abonnes:
            q.put(evenement)
