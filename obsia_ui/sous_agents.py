"""Les sous-agents à contexte minimal (phase 22, tranche B1 ; US-60, 62, 63).

L'interface **sert** l'outil MCP `proposer_sous_agent` que déclare la fiche
`OBSIA/IA/MCP/proposer-un-sous-agent.md` : le pont d'un agent l'appelle par
HTTP (mesuré en B0 sur opencode, par `execute`), l'appel reste en attente,
l'interface montre une **carte**, et rien ne part sans un clic.

Ce que ce module tient, et rien de plus :

- **qui appelle** : l'adresse transmise au pont porte une clé propre à la
  conversation, tirée au hasard et gardée en mémoire — un redémarrage en
  change, ce qui est voulu, puisque les ponts aussi sont relancés ;
- **un seul sous-agent à la fois**, toutes conversations confondues : une
  seconde proposition attend (`en_file`) la fin de la première ;
- **la réponse revient toujours** : compte rendu, « refusé par l'utilisateur »,
  « arrêté par l'utilisateur », « délai dépassé » — l'appel n'est jamais
  laissé pendant ;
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
#: Le temps laissé au sous-agent, réglable par `OBSIA_UI_DELAI_SOUS_AGENT`.
DELAI_TRAVAIL = 600.0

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
    "minimal. Il ne part qu'après validation ; la réponse est son compte rendu, "
    "ou « refusé par l'utilisateur », « arrêté par l'utilisateur », « délai "
    "dépassé ». La tâche doit tout dire : il ne voit pas la conversation. "
    "Selon la version choisie, le sous-agent est en lecture seule ou a le droit "
    "d'écrire des fichiers (jamais de shell) : la carte le dit à l'utilisateur "
    "avant qu'il valide."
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


def delai_travail() -> float:
    try:
        return float(os.environ.get("OBSIA_UI_DELAI_SOUS_AGENT", "") or DELAI_TRAVAIL)
    except ValueError:
        return DELAI_TRAVAIL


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
        self._place = threading.Lock()  # un seul sous-agent à la fois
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
    def occupe_pour(self, id_session: str) -> bool:
        with self._verrou:
            return any(d["session"] == id_session for d in self._demandes.values())

    def ouvrir(self, id_session: str) -> dict:
        identifiant = uuid.uuid4().hex[:12]
        demande = {
            "id": identifiant, "session": id_session, "decidee": threading.Event(),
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
        """Tient un appel de bout en bout et rend le texte de la réponse.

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

        try:
            poser_carte({**carte, "statut": "en_file"})
            attente = DELAI_DECISION + delai_travail()
            if not self._prendre_place(demande, attente):
                if demande["arret"].is_set():
                    poser_carte({**carte, "statut": "arrete", "compte_rendu": ARRETE})
                    return ARRETE
                poser_carte({**carte, "statut": "expiree", "compte_rendu": DEPASSE})
                return f"{DEPASSE} : un autre sous-agent occupait la place."
            try:
                poser_carte({**carte, "statut": "proposee"})
                if not demande["decidee"].wait(DELAI_DECISION):
                    poser_carte({**carte, "statut": "expiree", "compte_rendu": DEPASSE})
                    return f"{DEPASSE} : personne n'a tranché la proposition, rien n'a été lancé."
                if demande["arret"].is_set() or demande["decision"] != "valider":
                    poser_carte({**carte, "statut": "refusee", "compte_rendu": REFUSE})
                    return REFUSE
                version_id = demande["version"] or carte.get("version_id") or ""
                carte["version_id"] = version_id
                return self._executer(demande, carte, version_id, poser_carte, lancer)
            finally:
                self._place.release()
        finally:
            self.fermer(demande)

    def _prendre_place(self, demande: dict, attente: float) -> bool:
        pas = 0.2
        ecoule = 0.0
        while ecoule < attente:
            if demande["arret"].is_set():
                return False
            if self._place.acquire(timeout=pas):
                return True
            ecoule += pas
        return False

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
            fil.join(delai_travail())
            if demande["arret"].is_set():
                fournisseur.fermer()
                fil.join(5)
                poser_carte({**carte, "statut": "arrete", "compte_rendu": ARRETE})
                return ARRETE
            if fil.is_alive():
                fournisseur.fermer()
                fil.join(5)
                poser_carte({**carte, "statut": "expiree", "compte_rendu": DEPASSE})
                return f"{DEPASSE} : le sous-agent n'a rien rendu à temps, il a été coupé."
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
