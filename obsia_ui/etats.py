"""L'état d'une conversation dans le menu (M2 du menu Conversations, US-101 à
US-103) et le « lu », rangé au serveur.

**Un symbole, le plus urgent** (cadrage, « Le menu Conversations ») : une
conversation ne montre qu'un état, dans l'ordre de `ETATS`. L'état se calcule
à chaque lecture, d'après ce que la session porte déjà — cartes, tours en vol,
boucle, bilan — : rien de neuf n'est rangé dans la session, et un état ne peut
pas rester figé quand sa cause est partie.

**« Lu » vit au serveur** : propre au navigateur, il signalerait au téléphone
ce qu'on a lu au PC (US-102). Il retient, par conversation, le dernier tour
fini qu'un écran a montré ; un tour fini après lui est une nouvelle réponse.
"""

from __future__ import annotations

import json
import os
import threading
import time

#: Du plus urgent au repos : c'est l'ordre dans lequel un état l'emporte.
ETATS = ("attend", "echec", "travaille", "nouvelle", "repos")

#: Les phases de boucle (`boucle.py`) où le plan attend la personne, et celles
#: où la boucle travaille entre deux tours.
_PHASES_QUI_ATTENDENT = ("revue", "suspendue")
_PHASES_QUI_TRAVAILLENT = ("plan", "en_cours")


def _attend(tour) -> bool:
    """Une carte de ce tour attend une décision de la personne. Les cartes
    réseau n'en sont pas : leur statut rangé survit au délai et au redémarrage,
    seul le magasin sait si elles se tranchent encore (`carte_reseau`)."""
    if isinstance(tour.permission, dict) and tour.permission.get("statut") == "en_attente":
        return True
    if isinstance(tour.sous_agent, dict) and tour.sous_agent.get("statut") == "proposee":
        return True
    return isinstance(tour.courrier, dict) and tour.courrier.get("statut") == "en_attente"


def _sous_agent_travaille(tour) -> bool:
    return isinstance(tour.sous_agent, dict) and tour.sous_agent.get("statut") in ("en_file", "en_cours")


def dernier_tour_fini(session, ids_en_vol: set[str]):
    """Le dernier tour de la conversation, s'il ne tourne plus ; sinon None."""
    if not session.tours:
        return None
    tour = session.tours[-1]
    return None if tour.id in ids_en_vol or not tour.termine else tour


def etat_de_conversation(session, ids_en_vol: set[str], *, lu: str = "", bilan: bool = False,
                         phase_boucle: str | None = None, carte_reseau: bool = False) -> str:
    """L'état le plus urgent de la conversation, parmi `ETATS`.

    `lu` est l'identifiant du dernier tour qu'un écran a montré. Un échec lu
    ne s'affiche plus : le fil le dit, le menu n'a plus à le crier.
    `carte_reseau` dit qu'une carte réseau se tranche encore
    (`Magasin.carte_reseau_attend`).
    """
    if bilan or carte_reseau or phase_boucle in _PHASES_QUI_ATTENDENT or any(_attend(t) for t in session.tours):
        return "attend"
    fini = dernier_tour_fini(session, ids_en_vol)
    non_lu = fini is not None and fini.id != lu
    if non_lu and (fini.erreur or fini.limite) and not fini.arrete:
        return "echec"
    if ids_en_vol or phase_boucle in _PHASES_QUI_TRAVAILLENT or any(_sous_agent_travaille(t) for t in session.tours):
        return "travaille"
    return "nouvelle" if non_lu else "repos"


class Lus:
    """Le dernier tour lu de chaque conversation, dans `lus.json` (hors coffre)."""

    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, "lus.json")
        self.verrou = threading.Lock()

    def _lire(self) -> dict:
        """Un fichier illisible est mis de côté, jamais écrasé en silence : au
        pire, des conversations redeviennent « nouvelles ». Une erreur de
        lecture (droits, disque) ne dit rien du contenu : elle remonte, et le
        fichier reste en place (relecture #349, n° 2)."""
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {}
        except ValueError:
            donnees = None
        if isinstance(donnees, dict):
            return donnees
        try:
            os.replace(self.chemin, f"{self.chemin}.illisible-{int(time.time())}")
        except OSError:
            pass
        return {}

    def _ecrire(self, donnees: dict) -> None:
        os.makedirs(os.path.dirname(self.chemin) or ".", exist_ok=True)
        temporaire = f"{self.chemin}.tmp"
        with open(temporaire, "w", encoding="utf-8") as f:
            json.dump(donnees, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaire, self.chemin)

    def tous(self) -> dict:
        """Les « lu » rangés ; rien si le fichier ne se lit pas — le menu
        montre alors des « nouvelle » de trop, il ne tombe pas."""
        with self.verrou:
            try:
                donnees = self._lire()
            except OSError:
                return {}
            return {k: v for k, v in donnees.items() if isinstance(v, str)}

    def marquer(self, session, id_tour: str) -> str:
        """Marque lu `id_tour` et rend le tour lu retenu. Un tour plus ancien
        que celui déjà lu ne fait pas reculer le « lu » : l'écran resté en
        retard ne rend pas « nouvelle » ce qu'un autre a déjà montré."""
        ids = [t.id for t in session.tours]
        with self.verrou:
            donnees = self._lire()
            actuel = donnees.get(session.id)
            if actuel in ids and ids.index(actuel) >= ids.index(id_tour):
                return actuel
            donnees[session.id] = id_tour
            self._ecrire(donnees)
            return id_tour

    def oublier(self, id_session: str) -> None:
        with self.verrou:
            donnees = self._lire()
            if donnees.pop(id_session, None) is not None:
                self._ecrire(donnees)


_LUS: dict[str, Lus] = {}
_VERROU_LUS = threading.Lock()


def lus(dossier_donnees: str) -> Lus:
    """Le registre du « lu » de ce dossier de données (un seul par processus)."""
    cle = os.path.abspath(dossier_donnees)
    with _VERROU_LUS:
        if cle not in _LUS:
            _LUS[cle] = Lus(cle)
        return _LUS[cle]
