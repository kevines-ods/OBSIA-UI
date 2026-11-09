"""La file des demandes déposées par un canal sans écran (T4-2, 2026-11-08).

Une demande est une instruction dictée — « clone tel dépôt sur la VM » — qui
ouvre une session et y poste le premier tour. Ce module tient la file, et rien
d'autre : il ne crée pas de session, il ne fait tourner aucun agent, il n'écrit
pas dans le coffre. La file vit dans le dossier de données de l'interface
(`demandes.json`), comme les sessions ; le journal des demandes déposées à côté
(`demandes-journal.jsonl`).

Trois règles, et elles sont le sujet :

  1. **L'état se déduit de la session, il ne se stocke pas.** Une demande ne
     dit que ce qui a été demandé ; ce qu'il en advient se lit dans le fil
     (`etat`). Deux copies d'un même état divergeraient à la première panne.
  2. **Une phrase répétée n'ouvre pas deux sessions.** La dictée répète :
     même instruction et même origine dans la fenêtre → la même demande.
  3. **Le niveau a un plafond, et c'est le serveur qui le pose** (`plafonner`) :
     une demande ne dépasse jamais `autonome`, quelle que soit son origine —
     Dangereux exige une confirmation écrite, que cette route n'a pas.
  4. **La file et le journal sont bornés** (T4-5) : passé `RETENTION_JOURS` une
     demande n'est plus lue, et disparaît du fichier à la première écriture —
     sauf si une session vivante la retient (en attente ou en cours). Le
     journal se purge de la même façon. Une lecture n'écrit jamais.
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
#: Rétention de la file et du journal (décision du carnet T4) : passé ce
#: délai, une demande n'est plus lue et s'efface du fichier à l'écriture.
RETENTION_JOURS = 30
RETENTION_SECONDES = RETENTION_JOURS * 24 * 3600
#: Le journal des demandes déposées : une ligne JSON par demande.
JOURNAL = "demandes-journal.jsonl"
#: Le plus haut niveau qu'une demande puisse obtenir (décision du 2026-11-08).
PLAFOND = "autonome"
#: L'origine des canaux vocaux : sans niveau demandé, elle part au plafond.
ORIGINE_VOIX = "voix"
#: Les origines que le gestionnaire accepte — vocabulaire fermé, il ne se
#: devine pas. Une origine nouvelle s'ajoute ici, et la route la refuse par
#: `origine_inconnue` tant qu'elle n'y est pas : pas de chute silencieuse.
ORIGINES = (ORIGINE_VOIX, "ecran")
ETATS = ("lancee", "attend_accord", "terminee", "refusee", "echouee")
#: Les états dont on ne revient pas : une demande peut alors quitter la file.
ETATS_TERMINAUX = ("terminee", "refusee", "echouee")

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
    pas passer toutes deux le contrôle d'idempotence.

    `sessions` est le magasin de sessions, et il ne sert qu'à la purge : lui
    seul sait si le travail d'une demande hors fenêtre est fini. Sans lui, la
    purge s'en tient à la fenêtre.
    """

    def __init__(self, dossier_donnees: str, sessions=None) -> None:
        self._chemin = os.path.join(dossier_donnees, "demandes.json")
        self.verrou = threading.RLock()
        self._sessions = sessions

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
        # La file porte les consignes : elle n'appartient qu'à son propriétaire
        # (0600), comme le journal.
        descripteur = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descripteur, "w", encoding="utf-8") as f:
            os.fchmod(descripteur, 0o600)
            json.dump(demandes, f, ensure_ascii=False, indent=1)
        os.replace(provisoire, self._chemin)

    def _vit_encore(self, demande: dict) -> bool:
        """Le travail de la demande n'est-il pas fini ? Hors fenêtre, on ne
        purge que ce qui est terminal : une session vivante qui attend un accord
        ou qui tourne encore retient sa demande. Une session disparue ne retient
        rien — sinon la file n'aurait plus de borne du tout."""
        if self._sessions is None:
            return False
        try:
            session = self._sessions.obtenir(demande["session"])
        except (OSError, ValueError, KeyError, TypeError):
            # Une session qu'on ne sait pas relire — fichier abîmé, tour écrit
            # par une autre version du code — ne vaut pas un 500 définitif sur
            # la file : invérifiable vaut pas vivante, et la file reste bornée.
            return False
        return session is not None and etat(session) not in ETATS_TERMINAUX

    def _gardees(self, demandes: list[dict]) -> list[dict]:
        """Les demandes encore dans la rétention. Un horodatage dans le futur —
        écart d'horloge négatif — est gardé : la rétention ne regarde que le
        passé."""
        limite = horloge() - RETENTION_SECONDES
        return [d for d in demandes if d["cree_le"] > limite or self._vit_encore(d)]

    def recente(self, instruction: str, origine: str, agent: str, niveau: str,
                base: list[dict] | None = None) -> dict | None:
        """La demande identique déposée dans la fenêtre, s'il y en a une.

        L'identité d'une demande, c'est la phrase, l'origine, le rôle et le
        niveau retenu (décision de Kev du 2026-11-08) : la même phrase dictée
        à deux rôles, ou demandée à deux niveaux, fait deux demandes. Un
        horodatage dans le futur — écart d'horloge négatif — n'absorbe rien :
        la fenêtre ne regarde que le passé.

        `base` est la liste déjà lue (`lister`) : un POST qui contrôle puis
        dépose ne relit pas la file pour ça.
        """
        maintenant = horloge()
        with self.verrou:
            for d in reversed(base if base is not None else self.lister()):
                ecart = maintenant - d["cree_le"]
                if (d["instruction"] == instruction and d["origine"] == origine
                        and d["agent"] == agent and d["niveau"] == niveau
                        and 0 <= ecart < FENETRE_IDEMPOTENCE):
                    return d
        return None

    def ajouter(self, session: str, instruction: str, agent: str, niveau: str, origine: str,
                base: list[dict] | None = None) -> dict:
        """Dépose la demande et **purge en écrivant** : les demandes hors
        rétention ne survivent pas à cette écriture, quel que soit `base`."""
        demande = {"id": uuid.uuid4().hex[:12], "session": session, "instruction": instruction,
                   "agent": agent, "niveau": niveau, "origine": origine, "cree_le": horloge()}
        with self.verrou:
            demandes = self._gardees(base if base is not None else self._lire())
            demandes.append(demande)
            self._ecrire(demandes)
        return demande

    def lister(self) -> list[dict]:
        """Les demandes encore dans la rétention — une lecture, aucun écrit."""
        with self.verrou:
            return self._gardees(self._lire())

    def obtenir(self, identifiant: str) -> dict | None:
        return next((d for d in self.lister() if d["id"] == identifiant), None)


class Journal:
    """Le journal des demandes déposées, dans le dossier de données : une ligne
    JSON par demande — l'instant, la consigne, l'origine, le rôle, le niveau
    retenu et les identifiants de la demande et de la session. Il ne dit jamais
    l'état, qui se déduit de la session, et ne garde que `RETENTION_JOURS` :
    c'est l'écriture qui purge.

    Une ligne illisible n'est pas datable : on la recopie telle quelle plutôt
    que de détruire ce qu'on ne sait pas lire.
    """

    def __init__(self, dossier_donnees: str) -> None:
        self._chemin = os.path.join(dossier_donnees, JOURNAL)
        self.verrou = threading.Lock()

    def _lignes(self) -> list[str]:
        # `splitlines()` coupe aussi sur U+2028, U+2029 et U+0085, que
        # `ensure_ascii=False` laisse passer dans une consigne : une seule
        # demande se relirait alors en morceaux. On ne coupe que sur le saut
        # de ligne qu'on a écrit.
        try:
            with open(self._chemin, encoding="utf-8") as f:
                return [ligne for ligne in f.read().split("\n") if ligne.strip()]
        except FileNotFoundError:
            return []

    @staticmethod
    def _garder(ligne: str, limite: float) -> bool:
        try:
            return json.loads(ligne)["instant"] > limite
        except (ValueError, KeyError, TypeError):
            return True

    def noter(self, demande: dict) -> None:
        """Note une demande déposée, et purge les lignes hors rétention."""
        self._deposer({"demande": demande["id"], "session": demande["session"],
                       "instant": demande["cree_le"], "instruction": demande["instruction"],
                       "agent": demande["agent"], "niveau": demande["niveau"],
                       "origine": demande["origine"]})

    def noter_alerte(self, genre: str, detail: str) -> None:
        """Note une alerte (T4-3) — une notification qui n'est pas partie, par
        exemple. Même fichier, même rétention, mêmes droits. `genre` dit qui a
        échoué, `detail` ce qui a échoué : ni jeton, ni adresse, jamais."""
        self._deposer({"instant": horloge(), "alerte": genre, "detail": detail})

    def _deposer(self, ligne: dict) -> None:
        texte = json.dumps(ligne, ensure_ascii=False)
        with self.verrou:
            limite = horloge() - RETENTION_SECONDES
            gardees = [l for l in self._lignes() if self._garder(l, limite)]
            os.makedirs(os.path.dirname(self._chemin), exist_ok=True)
            provisoire = self._chemin + ".tmp"
            # Le journal porte les consignes : il n'appartient qu'à son
            # propriétaire (0600), y compris si un provisoire traîne.
            descripteur = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                os.fchmod(descripteur, 0o600)
                f.write("".join(l + "\n" for l in gardees + [texte]))
            os.replace(provisoire, self._chemin)
