"""La file des demandes déposées par un canal sans écran (T4-2, 2026-11-08).

Une demande est une instruction dictée — « clone tel dépôt sur la VM » — qui
ouvre une session et y poste le premier tour. Ce module tient la file, et rien
d'autre : il ne crée pas de session, il ne fait tourner aucun agent, il n'écrit
pas dans le coffre. La file vit dans le dossier de données de l'interface
(`demandes.json`), comme les sessions.

Trois règles, et elles sont le sujet :

  1. **L'état se déduit de la session, il ne se stocke pas.** Une demande ne
     dit que ce qui a été demandé ; ce qu'il en advient se lit dans le fil
     (`etat`). Deux copies d'un même état divergeraient à la première panne.
  2. **Une phrase répétée n'ouvre pas deux sessions.** La dictée répète :
     même instruction et même origine dans la fenêtre → la même demande.
  3. **Le niveau a un plafond, et c'est le serveur qui le pose** (`plafonner`) :
     une demande ne dépasse jamais `autonome`, quelle que soit son origine —
     Dangereux exige une confirmation écrite, que cette route n'a pas.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid

from . import niveaux as module_niveaux

#: Même instruction, même origine, dans cette fenêtre (secondes) : la même demande.
FENETRE_IDEMPOTENCE = 10.0
#: Le plus haut niveau qu'une demande puisse obtenir (décision du 2026-11-08).
PLAFOND = "autonome"
#: L'origine des canaux vocaux : sans niveau demandé, elle part au plafond.
ORIGINE_VOIX = "voix"
#: Les origines que le gestionnaire accepte — vocabulaire fermé, il ne se
#: devine pas. Une origine nouvelle s'ajoute ici, et la route la refuse par
#: `origine_inconnue` tant qu'elle n'y est pas : pas de chute silencieuse.
ORIGINES = (ORIGINE_VOIX, "ecran")
ETATS = ("lancee", "attend_accord", "terminee", "refusee", "echouee")

#: L'horloge de la fenêtre, remplaçable par les tests.
horloge = time.time


def plafonner(niveau: str | None, origine: str) -> str:
    """Le niveau d'une session née d'une demande. `niveau` est déjà connu
    (`niveaux.NIVEAUX`) ou absent."""
    if niveau is None:
        return PLAFOND if origine == ORIGINE_VOIX else module_niveaux.PAR_DEFAUT
    rang = module_niveaux.NIVEAUX.index
    return niveau if rang(niveau) <= rang(PLAFOND) else PLAFOND


def etat(session) -> str:
    """Où en est la demande, lu dans sa session (`None` : elle a disparu)."""
    if session is None:
        return "echouee"
    tours = session.tours
    if any(isinstance(t.permission, dict) and t.permission.get("statut") == "en_attente" for t in tours):
        return "attend_accord"
    if not tours or any(not t.termine for t in tours):
        return "lancee"
    if any(isinstance(t.permission, dict) and t.permission.get("statut") in ("refusee", "hors_zone")
           for t in tours):
        return "refusee"
    if tours[-1].erreur and not tours[-1].arrete:
        return "echouee"
    return "terminee"


def dernier_message(session) -> str:
    """La dernière parole de l'agent, ou la chaîne vide."""
    if session is None:
        return ""
    return next((t.reponse for t in reversed(session.tours) if t.reponse), "")


def accord_en_attente(session) -> dict | None:
    """La demande d'agir qui attend un geste à l'écran — ce qu'il faut pour la
    nommer, jamais de quoi l'accorder ici."""
    if session is None:
        return None
    for t in reversed(session.tours):
        p = t.permission
        if isinstance(p, dict) and p.get("statut") == "en_attente":
            return {k: p.get(k) for k in ("id", "titre", "genre", "chemins")}
    return None


class File:
    """La file, sur disque. `verrou` se tient autour du couple « chercher une
    demande récente, sinon en créer une » : deux phrases simultanées ne doivent
    pas passer toutes deux le contrôle d'idempotence."""

    def __init__(self, dossier_donnees: str) -> None:
        self._chemin = os.path.join(dossier_donnees, "demandes.json")
        self.verrou = threading.RLock()

    def _lire(self) -> list[dict]:
        try:
            with open(self._chemin, encoding="utf-8") as f:
                contenu = json.load(f)
        except FileNotFoundError:
            return []
        return contenu if isinstance(contenu, list) else []

    def _ecrire(self, demandes: list[dict]) -> None:
        os.makedirs(os.path.dirname(self._chemin), exist_ok=True)
        provisoire = self._chemin + ".tmp"
        with open(provisoire, "w", encoding="utf-8") as f:
            json.dump(demandes, f, ensure_ascii=False, indent=1)
        os.replace(provisoire, self._chemin)

    def recente(self, instruction: str, origine: str, agent: str, niveau: str) -> dict | None:
        """La demande identique déposée dans la fenêtre, s'il y en a une.

        L'identité d'une demande, c'est la phrase, l'origine, le rôle et le
        niveau retenu (décision de Kev du 2026-11-08) : la même phrase dictée
        à deux rôles, ou demandée à deux niveaux, fait deux demandes. Un
        horodatage dans le futur — écart d'horloge négatif — n'absorbe rien :
        la fenêtre ne regarde que le passé.
        """
        maintenant = horloge()
        with self.verrou:
            for d in reversed(self._lire()):
                ecart = maintenant - d["cree_le"]
                if (d["instruction"] == instruction and d["origine"] == origine
                        and d["agent"] == agent and d["niveau"] == niveau
                        and 0 <= ecart < FENETRE_IDEMPOTENCE):
                    return d
        return None

    def ajouter(self, session: str, instruction: str, agent: str, niveau: str, origine: str) -> dict:
        demande = {"id": uuid.uuid4().hex[:12], "session": session, "instruction": instruction,
                   "agent": agent, "niveau": niveau, "origine": origine, "cree_le": horloge()}
        with self.verrou:
            demandes = self._lire()
            demandes.append(demande)
            self._ecrire(demandes)
        return demande

    def lister(self) -> list[dict]:
        with self.verrou:
            return self._lire()

    def obtenir(self, identifiant: str) -> dict | None:
        return next((d for d in self.lister() if d["id"] == identifiant), None)
