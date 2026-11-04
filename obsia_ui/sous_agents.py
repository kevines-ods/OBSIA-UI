"""Les sous-agents à contexte minimal (phase 22, tranche B1 ; US-60, 62, 63).

L'interface **sert** l'outil MCP `proposer_sous_agent` que déclare la fiche
`OBSIA/IA/MCP/proposer-un-sous-agent.md` : le pont d'un agent l'appelle par
HTTP (mesuré en B0 sur opencode, par `execute`), l'interface montre une
**carte**, et rien ne part sans un clic.

Ce que ce module tient, et rien de plus :

- **qui appelle** : l'adresse transmise au pont porte une clé propre à la
  conversation, tirée au hasard et gardée en mémoire — un redémarrage en
  change, ce qui est voulu, puisque les ponts aussi sont relancés ;
- **l'appel ne bloque plus** (T2) : il rend un accusé et la main tout de suite ;
  la décision, la place et le travail vivent dans un fil de fond. Le compte
  rendu, lui, s'affiche **sur la carte** — pas dans la réponse de l'outil, qui
  est partie depuis longtemps. Un sous-agent peut donc finir après son tour ;
- **une file**, toutes conversations confondues : une proposition validée
  attend son tour avec son **rang** affiché, et part sans nouveau clic ;
- **il dure** : le plafond de fond est de 4 h (`OBSIA_UI_PLAFOND_SOUS_AGENT`),
  pas 600 s — un téléchargement long ne doit plus être coupé. Un sous-agent qui
  boucle est borné par ce plafond, et par « Arrêter » à chaque étape ;
- **le contexte minimal** : un dossier de travail vide hors du coffre (aucun
  `CLAUDE.md` ni `AGENTS.md` n'y remonte), la fiche de l'agent de la version,
  une ligne de rôle, la tâche et les chemins ;
- **la lecture seule** : sur opencode, `write`, `edit` et `shell` à `deny` par
  `OPENCODE_CONFIG_CONTENT` — c'est **elle** la barrière mesurée en B0, et la
  seule qui compte. Le rappel de permission n'accorde que lire dans le coffre,
  mais mesuré en B0, opencode ne demande jamais pour écrire : ce rappel ne
  borne rien par lui-même (relecture #82, R4, deuxième passe) — ni l'écriture
  d'un MCP gardé (B0), ni une lecture hors du coffre, **et cette dernière a
  plus d'une porte** : par un MCP, par l'espace natif d'opencode (`execute`,
  resté exposé — décision du 2026-10-23), mais aussi, plus directement, par
  ses outils natifs `read` et `grep` sur un chemin absolu qu'on ne lui a pas
  donné — la même question que « lit-il les chemins absolus qu'on lui donne »
  (non vérifiée, B1), posée dans l'autre sens : s'il lit ceux-là, rien ne dit
  qu'il ne lit pas les autres. Une seule mesure tranche les deux ; tant
  qu'elle manque, c'est un risque assumé, pas une borne. Sur les autres
  ponts, rien n'est mesuré : leurs versions sont montrées, pas lançables.

L'écriture du sous-agent (case de la version) et son suivi en direct sont la
tranche B2.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import tempfile
import threading
import uuid
from typing import Callable, Optional

NOM_OUTIL_MCP = "proposer-un-sous-agent"
NOM_FONCTION = "proposer_sous_agent"

#: Le temps laissé à l'utilisateur pour trancher la carte.
DELAI_DECISION = 180.0
#: Le plafond du travail de fond, réglable par `OBSIA_UI_PLAFOND_SOUS_AGENT`.
#: Il **remplace** les 600 s de `DELAI_TRAVAIL` : sa valeur borne un sous-agent
#: qui boucle, pas le confort d'un appel qui attend. Un téléchargement long doit
#: pouvoir passer ; l'utilisateur garde « Arrêter » à chaque étape.
PLAFOND_FOND = 4 * 3600.0

#: Ce que l'outil rend à l'agent : un accusé, jamais le compte rendu. Un appel
#: qui ne répond qu'à la fin du travail *est* le blocage qu'on a retiré.
ACCUSE = (
    "proposition posée à l'utilisateur ; rien ne part sans sa validation. "
    "Son compte rendu s'affichera dans la conversation, pas dans cet appel : "
    "ne tiens pas la tâche pour faite."
)

REFUSE = "refusé par l'utilisateur"
ARRETE = "arrêté par l'utilisateur"
DEPASSE = "délai dépassé"

#: Les genres de demande qu'un sous-agent en lecture peut se voir accorder.
GENRES_DE_LECTURE = ("read", "search")
#: Les genres qu'un sous-agent **avec le droit d'écrire** (case de la version,
#: tranche B2) peut se voir accorder en plus — jamais `shell` : écrire un
#: fichier n'est pas exécuter une commande.
GENRES_D_ECRITURE = ("edit", "write", "move")

DESCRIPTION_OUTIL = (
    "Proposer à l'utilisateur de confier une tâche à un sous-agent à contexte "
    "minimal. Il ne part qu'après validation. L'appel rend **tout de suite** un "
    "accusé : il ne rend pas le compte rendu, qui s'affichera dans la "
    "conversation quand le sous-agent aura fini — ne tiens pas la tâche pour "
    "faite avant de le lire. Le sous-agent peut être mis en file derrière un "
    "autre, et durer longtemps. La tâche doit tout dire : il ne voit pas la "
    "conversation. Selon la version choisie, le sous-agent est en lecture seule "
    "ou a le droit d'écrire des fichiers (jamais de shell) : la carte le dit à "
    "l'utilisateur avant qu'il valide."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "tache": {"type": "string", "description": "ce que le sous-agent doit faire, auto-suffisant"},
        "chemins": {"type": "array", "items": {"type": "string"},
                    "description": "fichiers ou dossiers à traiter, relatifs à la racine du coffre"},
        "version": {"type": "string", "description": "la version d'agent proposée (nom)"},
    },
    "required": ["tache"],
}


def plafond_fond() -> float:
    """Le plafond d'un travail de fond : 4 h, réglable par l'environnement.

    `OBSIA_UI_DELAI_SOUS_AGENT` (600 s) **n'est plus lu** : c'était le délai de
    l'appel bloquant. Un réglage resté à 600 s ne doit pas recouper un travail
    de fond parti pour durer. Une valeur absurde (zéro, négative, illisible)
    retombe sur le défaut plutôt que de couper tout net.
    """
    brut = (os.environ.get("OBSIA_UI_PLAFOND_SOUS_AGENT") or "").strip()
    try:
        valeur = float(brut)
    except ValueError:
        return PLAFOND_FOND
    return valeur if valeur > 0 else PLAFOND_FOND


def lancable(version: dict) -> tuple[bool, str]:
    """La lecture seule n'est mesurée que sur opencode (B0)."""
    if version.get("outil") == "acp:opencode":
        return True, ""
    return False, "lecture seule non mesurée pour cet outil : pas de lancement en sous-agent"


def _permission_opencode(environnement: dict[str, str], permission: dict) -> dict[str, str]:
    try:
        contenu = json.loads(environnement.get("OPENCODE_CONFIG_CONTENT") or "{}")
    except ValueError:
        contenu = {}
    contenu["permission"] = permission
    return {**environnement, "OPENCODE_CONFIG_CONTENT": json.dumps(contenu, ensure_ascii=False)}


def barriere_opencode(environnement: dict[str, str]) -> dict[str, str]:
    """Ajoute `write`, `edit`, `shell` à `deny` à la configuration en ligne
    d'opencode, en gardant la coupure de ses MCP propres (phase 21)."""
    return _permission_opencode(environnement, {"write": "deny", "edit": "deny", "shell": "deny"})


def barriere_ecriture_opencode(environnement: dict[str, str]) -> dict[str, str]:
    """Tranche B2 : le droit d'écrire lève `write`/`edit`, **garde `shell`
    à `deny`** — la barrière mesurée en B0, et la seule qui compte."""
    return _permission_opencode(environnement, {"write": "allow", "edit": "allow", "shell": "deny"})


def chemins_valides(coffre: str, chemins) -> tuple[list[str], str]:
    """`(absolus, erreur)` — chaque chemin doit rester sous la racine du coffre."""
    if chemins is None:
        return [], ""
    if not isinstance(chemins, list) or not all(isinstance(c, str) for c in chemins):
        return [], "« chemins » doit être une liste de chemins."
    racine = os.path.realpath(coffre)
    absolus = []
    for chemin in chemins:
        absolu = os.path.realpath(os.path.join(racine, chemin))
        if absolu != racine and not absolu.startswith(racine + os.sep):
            return [], f"chemin hors du coffre : {chemin}"
        absolus.append(absolu)
    return absolus, ""


def consigne(fiche: str, appelant: str, tache: str, absolus: list[str], coffre: str,
             ecrire: bool = False) -> tuple[str, str]:
    """`(prompt_systeme, instruction)` du sous-agent : rien d'autre ne part.

    `ecrire` (tranche B2) : la version porte le droit d'écrire — le sous-agent
    charge alors le contrat du coffre et écrit **dans ses règles**."""
    if ecrire:
        role = (
            f"Tu es un sous-agent lancé depuis OBSIA-UI par l'agent « {appelant} », avec "
            f"le droit d'écrire des fichiers (jamais de shell) : le contrat de la racine "
            f"du coffre s'applique à toi, il est chargé dans ton dossier de travail. "
            f"Tu ne vois pas sa conversation. Fais ce que demande la tâche, puis rends un "
            f"compte rendu bref et sourcé."
        )
    else:
        role = (
            f"Tu es un sous-agent lancé depuis OBSIA-UI par l'agent « {appelant} », en "
            f"lecture seule : tu ne peux rien écrire. Tu ne vois pas sa conversation. Lis "
            f"ce que demande la tâche, puis rends un compte rendu bref et sourcé."
        )
    lignes = [role, "", f"Tâche : {tache}"]
    if absolus:
        lignes += ["", f"Chemins à {'lire' if not ecrire else 'traiter'} (racine du coffre : {coffre}) :"]
        lignes += [f"- {c}" for c in absolus]
    return fiche, "\n".join(lignes)


class Pupitre:
    """Les sous-agents de l'interface : clés, cartes en attente, file à une place."""

    def __init__(self):
        self._verrou = threading.Lock()
        self._cles: dict[str, str] = {}  # clé → session
        self._par_session: dict[str, str] = {}
        self._file: list[dict] = []  # les demandes validées qui attendent leur tour
        self._courant: Optional[dict] = None  # celle qui a la place, ou None
        self._demandes: dict[str, dict] = {}  # id de carte → état vivant
        self.port = 0
        self.hote = "127.0.0.1"
        self.jeton = ""
        self.ferme = False

    # ------------------------------------------------------------ adresse
    def cle_de(self, id_session: str) -> str:
        with self._verrou:
            cle = self._par_session.get(id_session)
            if cle is None:
                cle = secrets.token_urlsafe(18)
                self._par_session[id_session] = cle
                self._cles[cle] = id_session
            return cle

    def session_de(self, cle: str) -> Optional[str]:
        with self._verrou:
            return self._cles.get(cle)

    def entree_mcp(self, id_session: str) -> dict:
        """L'entrée `mcpServers` (forme ACP) de l'outil pour cette conversation."""
        hote = self.hote if self.hote not in ("", "0.0.0.0", "::") else "127.0.0.1"
        return {
            "name": NOM_OUTIL_MCP,
            "type": "http",
            "url": f"http://{hote}:{self.port}/mcp-interface/{self.cle_de(id_session)}",
            "headers": [{"name": "Authorization", "value": f"Bearer {self.jeton}"}],
        }

    # ------------------------------------------------------------ attente
    # `occupe_pour` (vrai tant qu'une carte vivait pour cette session) a été
    # retiré en T2 (relecture #130) : son seul lecteur était la tolérance de
    # silence du pont ACP, qui n'a plus lieu d'être maintenant que l'appel rend
    # un accusé au lieu d'attendre la décision.

    def ouvrir(self, id_session: str) -> dict:
        identifiant = uuid.uuid4().hex[:12]
        demande = {
            "id": identifiant, "session": id_session, "decidee": threading.Event(),
            "place": threading.Event(), "carte": None, "poser": None,
            "decision": None, "version": None, "arret": threading.Event(), "fournisseur": None,
        }
        with self._verrou:
            self._demandes[identifiant] = demande
        return demande

    def fermer(self, demande: dict) -> None:
        with self._verrou:
            self._demandes.pop(demande["id"], None)

    def decider(self, id_session: str, identifiant: str, decision: str, version: Optional[str]) -> None:
        with self._verrou:
            demande = self._demandes.get(identifiant)
            if demande is None or demande["session"] != id_session:
                raise ValueError("aucune proposition de sous-agent en attente ici")
            if demande["decidee"].is_set():
                raise ValueError("cette proposition est déjà tranchée")
            demande["decision"], demande["version"] = decision, version
        demande["decidee"].set()

    def arreter(self, id_session: str, identifiant: str) -> None:
        with self._verrou:
            demande = self._demandes.get(identifiant)
            if demande is None or demande["session"] != id_session:
                raise ValueError("aucun sous-agent en cours ici")
        self._couper(demande)

    def arreter_session(self, id_session: str) -> None:
        with self._verrou:
            demandes = [d for d in self._demandes.values() if d["session"] == id_session]
        for demande in demandes:
            self._couper(demande)

    def tout_arreter(self) -> None:
        self.ferme = True
        with self._verrou:
            demandes = list(self._demandes.values())
        for demande in demandes:
            self._couper(demande)

    @staticmethod
    def _couper(demande: dict) -> None:
        demande["arret"].set()
        demande["decidee"].set()
        fournisseur = demande.get("fournisseur")
        if fournisseur is not None:
            fournisseur.fermer()

    # ------------------------------------------------------------ déroulé
    def proposer(
        self,
        id_session: str,
        poser_carte: Callable[[dict], None],
        carte: dict,
        lancer: Callable[[dict, str], "object"],
    ) -> str:
        """Pose la carte et rend la main **tout de suite**.

        Ce qui attend — la décision de l'utilisateur, la place dans la file,
        le travail lui-même — vit dans un fil de fond (T2). Un appel qui ne
        répond qu'à la fin du travail *est* le blocage qu'on a retiré : la
        carte est désormais le seul canal du compte rendu, et l'agent reçoit
        `ACCUSE`.

        `poser_carte` publie l'état de la carte ; `lancer(demande, version_id)`
        rend le fournisseur du sous-agent, prêt à `repondre`, et le prompt.
        """
        demande = self.ouvrir(id_session)
        carte = {**carte, "id": demande["id"]}
        publier = poser_carte

        def poser_carte(etat: dict) -> None:
            # Interface arrêtée : ce qui reste du fil ne réécrit plus rien —
            # la relecture dira « interrompu ».
            if not self.ferme:
                publier(etat)

        # La carte se montre **avant** la place : on n'attend plus la place pour
        # décider. La demande garde de quoi publier son rang toute seule.
        demande["carte"], demande["poser"] = carte, poser_carte
        poser_carte({**carte, "statut": "proposee"})
        threading.Thread(
            target=self._derouler, args=(demande, carte, poser_carte, lancer), daemon=True,
        ).start()
        return ACCUSE

    def _derouler(self, demande: dict, carte: dict, poser_carte, lancer) -> None:
        """La suite de la proposition, hors de l'appel : décision, file, travail."""
        try:
            if not demande["decidee"].wait(DELAI_DECISION):
                poser_carte({**carte, "statut": "expiree", "compte_rendu":
                             f"{DEPASSE} : personne n'a tranché la proposition, rien n'a été lancé."})
                return
            if demande["arret"].is_set():
                poser_carte({**carte, "statut": "arrete", "compte_rendu": ARRETE})
                return
            if demande["decision"] != "valider":
                poser_carte({**carte, "statut": "refusee", "compte_rendu": REFUSE})
                return
            version_id = demande["version"] or carte.get("version_id") or ""
            carte["version_id"] = version_id
            if not self._prendre_place(demande):
                poser_carte({**carte, "statut": "arrete", "compte_rendu": ARRETE})
                return
            try:
                # Arrêté juste après avoir pris la place : on ne lance pas un
                # sous-agent pour l'arrêter aussitôt, et la place se rend.
                if demande["arret"].is_set():
                    poser_carte({**carte, "statut": "arrete", "compte_rendu": ARRETE})
                    return
                self._executer(demande, carte, version_id, poser_carte, lancer)
            finally:
                self._rendre_place()
        except Exception as exc:  # noqa: BLE001 — un fil de fond ne doit pas mourir en silence
            # Sans ce filet, une exception ici laisserait une carte « en cours »
            # pour toujours, personne pour la voir. L'appel, lui, est déjà parti.
            poser_carte({**carte, "statut": "erreur", "compte_rendu": f"erreur : {exc}"})
        finally:
            self.fermer(demande)

    def _prendre_place(self, demande: dict) -> bool:
        """Son tour dans la file, dans l'ordre où l'on a validé.

        L'attente n'est bornée par rien : l'utilisateur voit son rang et
        « Arrêter » l'en retire. Ce qui ne bloque plus, c'est l'appel.
        """
        with self._verrou:
            self._file.append(demande)
        self._avancer()
        while True:
            if demande["arret"].is_set():
                # Relecture #130 (bloquant) : `_avancer` a pu donner la place à
                # cette demande **avant** que l'arrêt ne tombe — l'arrêt arrive
                # pendant que ce fil dort sur `place`. La retirer de la file ne
                # suffit alors pas : elle n'y est plus. Sans rendre la place,
                # `_courant` restait sur une demande terminée, et plus rien
                # n'était servi — carte figée sur son rang, sans message,
                # jusqu'au redémarrage. La fenêtre est étroite, l'effet définitif.
                with self._verrou:
                    if demande in self._file:
                        self._file.remove(demande)
                    if self._courant is demande:
                        self._courant = None
                self._avancer()
                return False
            if self._courant is demande:
                return True
            demande["place"].wait(0.2)

    def _rendre_place(self) -> None:
        with self._verrou:
            self._courant = None
        self._avancer()

    def _avancer(self) -> None:
        """Donne la place au premier de la file, et republie les rangs."""
        with self._verrou:
            while self._courant is None and self._file:
                suivant = self._file.pop(0)
                if suivant["arret"].is_set():
                    continue
                self._courant = suivant
                suivant["place"].set()
            annonces = [(d, self._rang(d)) for d in self._file]
        self._annoncer_la_file(annonces)

    def _rang(self, demande: dict) -> int:
        """La place courante compte pour 1 : la première de la file est 2e."""
        return (2 if self._courant is not None else 1) + self._file.index(demande)

    def _annoncer_la_file(self, annonces: list) -> None:
        # Publication hors du verrou : `poser_carte` écrit dans le magasin et
        # pousse un événement — jamais sous notre verrou.
        for demande, rang in annonces:
            poser, carte = demande.get("poser"), demande.get("carte")
            if poser is None or carte is None or demande["arret"].is_set():
                continue
            poser({**carte, "statut": "en_file", "rang": rang})

    def _executer(self, demande, carte, version_id, poser_carte, lancer) -> str:
        try:
            # Même motif que C2 (relecture #82) : si `TMPDIR` est plein ou
            # non inscriptible, cette exception sortirait avant toute carte
            # terminale — ce `try` la publie plutôt que de la laisser
            # bloquer la carte sur « proposee » pour toujours.
            dossier = tempfile.mkdtemp(prefix="obsia-sous-agent-")
        except OSError as exc:
            poser_carte({**carte, "statut": "erreur", "compte_rendu": str(exc)})
            return f"le sous-agent n'a pas pu partir : {exc}"
        resultat: dict = {"texte": "", "erreur": None}
        try:
            try:
                fournisseur, prompt_systeme, instruction = lancer(dossier, version_id)
            except Exception as exc:  # noqa: BLE001 — la réponse doit revenir
                poser_carte({**carte, "statut": "erreur", "compte_rendu": str(exc)})
                return f"le sous-agent n'a pas pu partir : {exc}"
            demande["fournisseur"] = fournisseur
            # Tranche B2 : le suivi en direct — la carte publie les outils
            # appelés et la consommation au fur et à mesure (état `en_cours`,
            # liste `evenements`), pas seulement à la fin.
            evenements: list[dict] = []
            poser_carte({**carte, "statut": "en_cours", "evenements": evenements})

            def travailler():
                try:
                    for morceau in fournisseur.repondre(prompt_systeme, instruction):
                        if morceau.type == "outil" and morceau.donnees is not None:
                            # Une mise à jour porte le même `toolCallId` : elle
                            # remplace l'événement de l'appel, pas un doublon.
                            # Sans identifiant, pas de fusion — deux appels sans
                            # `toolCallId` ne doivent pas se fondre en une ligne.
                            identifiant = morceau.donnees.get("id")
                            existant = next((e for e in evenements
                                             if e.get("genre") == "outil" and e.get("id") == identifiant), None) \
                                if identifiant is not None else None
                            evenement = {"genre": "outil", **{k: v for k, v in morceau.donnees.items() if v is not None}}
                            if existant is not None:
                                existant.update(evenement)
                            else:
                                evenements.append(evenement)
                            poser_carte({**carte, "statut": "en_cours", "evenements": list(evenements)})
                        elif morceau.type == "usage" and morceau.donnees is not None:
                            evenements.append({"genre": "usage", **{k: v for k, v in morceau.donnees.items() if v is not None}})
                            poser_carte({**carte, "statut": "en_cours", "evenements": list(evenements)})
                        elif morceau.type == "reponse":
                            resultat["texte"] += morceau.texte
                except Exception as exc:  # noqa: BLE001
                    resultat["erreur"] = str(exc)

            fil = threading.Thread(target=travailler, daemon=True)
            fil.start()
            fil.join(plafond_fond())
            if demande["arret"].is_set():
                fournisseur.fermer()
                fil.join(5)
                poser_carte({**carte, "statut": "arrete", "compte_rendu": ARRETE})
                return ARRETE
            if fil.is_alive():
                fournisseur.fermer()
                fil.join(5)
                poser_carte({**carte, "statut": "expiree", "compte_rendu": DEPASSE})
                return f"{DEPASSE} : le sous-agent n'a rien rendu dans le plafond de fond ({plafond_fond():.0f} s), il a été coupé."
            if resultat["erreur"]:
                poser_carte({**carte, "statut": "erreur", "compte_rendu": resultat["erreur"]})
                return f"le sous-agent a échoué : {resultat['erreur']}"
            texte = resultat["texte"].strip() or "(le sous-agent n'a rien rendu)"
            poser_carte({**carte, "statut": "termine", "compte_rendu": texte})
            return texte
        finally:
            shutil.rmtree(dossier, ignore_errors=True)


def reponse_mcp(identifiant, resultat: dict) -> dict:
    return {"jsonrpc": "2.0", "id": identifiant, "result": resultat}


def erreur_mcp(identifiant, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": identifiant, "error": {"code": code, "message": message}}


def texte_mcp(texte: str, erreur: bool = False) -> dict:
    return {"content": [{"type": "text", "text": texte}], "isError": erreur}
