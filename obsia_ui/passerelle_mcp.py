"""La passerelle MCP des agents ACP (PR n°3a, 2026-11-25).

Un agent ACP lançait lui-même les MCP cochés sur sa version, avec ses droits,
et l'interface ne voyait aucun de leurs appels. Par la passerelle, c'est
**l'interface** qui les ouvre — chacun dans son bac, selon sa déclaration du
gabarit (`client_mcp.Confinement`), comme pour un modèle direct — et qui les
sert à l'agent en http, un serveur par adresse :

    /mcp-passerelle/<clé de la conversation>/<serveur>

Chaque appel d'outil passe par le **même juge** que le harnais des modèles
directs : la classe vient de la fiche (`mcp.classe_outil`), jamais de l'agent,
et le niveau de la session tranche. Hors d'un tour, aucun juge n'est armé :
l'appel est refusé.

Les serveurs s'ouvrent **à la première demande** et restent ouverts tant que
le pont de la conversation vit ; `fermer` (pont refermé) ne retire que les
processus — la conversation garde sa clé et ses serveurs, rouverts au besoin.
`oublier` (conversation supprimée) retire tout.

Déploiement progressif : seuls les ponts de `PONTS` passent par ici
(décision du 2026-11-25 : vibe d'abord). La PR n°3b remplace cette liste par
la case « dans le bac » de la version.
"""
from __future__ import annotations

import queue
import secrets
import threading
from typing import Callable, Optional

from . import client_mcp, harnais, mcp as module_mcp

#: Les ponts dont les MCP passent par la passerelle — **liste unique**.
PONTS = ("acp:vibe",)

#: Le segment de route.
ROUTE = "mcp-passerelle"

#: Ce que lit un agent qui appelle hors d'un tour.
HORS_TOUR = "aucun tour en cours dans cette conversation : l'appel n'est pas jugé, donc refusé"


def par_la_passerelle(version: Optional[dict]) -> bool:
    """Vrai si les MCP de cette version passent par la passerelle."""
    return bool(version) and str(version.get("outil") or "") in PONTS


def _signature(serveur) -> tuple:
    return (serveur.nom, repr(serveur.lancement), repr(serveur.classes))


class _Conversation:
    def __init__(self, cle: str):
        self.cle = cle
        self.serveurs: dict = {}          # nom → ServeurMcp
        self.ouvrir: Optional[Callable] = None
        self.clients: dict = {}           # nom → client ouvert
        self.decider: Optional[Callable] = None
        self.jeton_juge: object = None
        self.verrou = threading.Lock()      # l'état ci-dessus
        self.ouverture = threading.Lock()   # une ouverture de serveur à la fois
        self.files: dict = {}               # nom → verrou : un client stdio ne
                                            # sert qu'une requête à la fois

    def file(self, nom: str) -> threading.Lock:
        with self.verrou:
            return self.files.setdefault(nom, threading.Lock())


class Passerelle:
    def __init__(self):
        self._verrou = threading.Lock()
        self._par_session: dict[str, _Conversation] = {}
        self._par_cle: dict[str, str] = {}
        self.hote = "127.0.0.1"
        self.port = 0
        self.jeton = ""
        self._file_ouvertures: Optional[queue.Queue] = None

    # ------------------------------------------------------------ inscription
    def inscrire(self, id_session: str, serveurs: list, ouvrir: Callable) -> None:
        """Les serveurs de la conversation et la façon de les ouvrir
        (`ouvrir(serveur) -> client`). Un serveur dont l'entrée a changé est
        refermé ; il se rouvrira à la demande."""
        with self._verrou:
            conv = self._par_session.get(id_session)
            if conv is None:
                cle = secrets.token_urlsafe(18)
                conv = self._par_session[id_session] = _Conversation(cle)
                self._par_cle[cle] = id_session
        a_fermer = []
        with conv.verrou:
            nouveaux = {s.nom: s for s in serveurs}
            for nom, client in list(conv.clients.items()):
                ancien = conv.serveurs.get(nom)
                if nom not in nouveaux or ancien is None or _signature(ancien) != _signature(nouveaux[nom]):
                    a_fermer.append(conv.clients.pop(nom))
            conv.serveurs, conv.ouvrir = nouveaux, ouvrir
        for client in a_fermer:
            client.fermer()

    def entrees(self, id_session: str) -> list[dict]:
        """Les entrées `mcpServers` (forme ACP, http) de la conversation."""
        with self._verrou:
            conv = self._par_session.get(id_session)
        if conv is None:
            return []
        hote = self.hote if self.hote not in ("", "0.0.0.0", "::") else "127.0.0.1"
        return [{
            "name": nom, "type": "http",
            "url": f"http://{hote}:{self.port}/{ROUTE}/{conv.cle}/{nom}",
            "headers": [{"name": "Authorization", "value": f"Bearer {self.jeton}"}],
        } for nom in sorted(conv.serveurs)]

    # ------------------------------------------------------------------- juge
    def armer(self, id_session: str, decider: Callable) -> object:
        """Le juge du tour qui commence ; rend le jeton qui le désarmera."""
        with self._verrou:
            conv = self._par_session.get(id_session)
        if conv is None:
            return None
        jeton = object()
        with conv.verrou:
            conv.decider, conv.jeton_juge = decider, jeton
        return jeton

    def desarmer(self, id_session: str, jeton: object) -> None:
        """Retire le juge — seulement s'il est encore celui de ce tour."""
        with self._verrou:
            conv = self._par_session.get(id_session)
        if conv is None or jeton is None:
            return
        with conv.verrou:
            if conv.jeton_juge is jeton:
                conv.decider, conv.jeton_juge = None, None

    # -------------------------------------------------------------- fermeture
    def fermer(self, id_session: str) -> None:
        """Le pont s'est refermé : ses serveurs s'arrêtent, la clé reste."""
        with self._verrou:
            conv = self._par_session.get(id_session)
        if conv is None:
            return
        with conv.verrou:
            clients, conv.clients = list(conv.clients.values()), {}
        for client in clients:
            client.fermer()

    def oublier(self, id_session: str) -> None:
        """La conversation est supprimée : clé et serveurs disparaissent."""
        self.fermer(id_session)
        with self._verrou:
            conv = self._par_session.pop(id_session, None)
            if conv is not None:
                self._par_cle.pop(conv.cle, None)

    def tout_fermer(self) -> None:
        with self._verrou:
            sessions = list(self._par_session)
        for id_session in sessions:
            self.fermer(id_session)

    # ---------------------------------------------------------------- service
    def _ouvrir_depuis_le_fil(self, ouvrir: Callable, serveur):
        """Ouvre le serveur depuis **le fil de la passerelle**, jamais depuis
        celui de la requête. Mesuré le 2026-11-25 : `bwrap --die-with-parent`
        lie la vie du bac au **fil** qui l'a lancé — ouvert par le fil d'une
        requête http, le serveur était tué (code -9) dès la réponse rendue."""
        with self._verrou:
            if self._file_ouvertures is None:
                self._file_ouvertures = queue.Queue()
                threading.Thread(target=self._ouvrir_en_boucle, daemon=True,
                                 name="passerelle-mcp").start()
        fait = threading.Event()
        issue: dict = {}
        self._file_ouvertures.put((ouvrir, serveur, issue, fait))
        fait.wait()
        if "erreur" in issue:
            raise issue["erreur"]
        return issue["client"]

    def _ouvrir_en_boucle(self) -> None:
        while True:
            ouvrir, serveur, issue, fait = self._file_ouvertures.get()
            try:
                issue["client"] = ouvrir(serveur)
            except client_mcp.McpInjoignable as exc:
                issue["erreur"] = exc
            except Exception as exc:  # noqa: BLE001 — le fil ne meurt pas
                issue["erreur"] = client_mcp.McpInjoignable(f"{serveur.nom} : {exc}")
            fait.set()

    def _client(self, conv: _Conversation, nom: str):
        """Le client ouvert du serveur, ouvert ici s'il ne l'est pas. Une
        ouverture à la fois ; le juge, lui, s'arme sans l'attendre."""
        with conv.ouverture:
            with conv.verrou:
                client = conv.clients.get(nom)
                serveur, ouvrir = conv.serveurs.get(nom), conv.ouvrir
            if client is not None:
                return client
            if serveur is None or ouvrir is None:
                raise client_mcp.McpInjoignable(f"{nom} : serveur inconnu de cette conversation.")
            client = self._ouvrir_depuis_le_fil(ouvrir, serveur)
            with conv.verrou:
                conv.clients[nom] = client
            return client

    def traiter(self, cle: str, nom: str, corps: dict) -> Optional[dict]:
        """La réponse JSON-RPC à `corps`, ou None pour une notification."""
        identifiant = corps.get("id") if isinstance(corps, dict) else None
        if identifiant is None:
            return None
        with self._verrou:
            id_session = self._par_cle.get(cle)
            conv = self._par_session.get(id_session) if id_session else None
        if conv is None:
            return _erreur(identifiant, -32001, "conversation inconnue de la passerelle")
        if nom not in conv.serveurs:
            return _erreur(identifiant, -32001, f"« {nom} » n'est pas un MCP de cette conversation")
        methode = corps.get("method")
        params = corps.get("params") if isinstance(corps.get("params"), dict) else {}
        if methode == "initialize":
            return _reponse(identifiant, {
                "protocolVersion": params.get("protocolVersion") or client_mcp.VERSION_PROTOCOLE,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": f"obsia-ui/{nom}", "version": "1"},
            })
        if methode == "ping":
            return _reponse(identifiant, {})
        if methode not in ("tools/list", "tools/call"):
            return _erreur(identifiant, -32601, f"« {methode} » n'est pas servie")
        if methode == "tools/call":
            with conv.verrou:
                hors_tour = conv.decider is None
            if hors_tour:
                # Refusé avant d'ouvrir : hors d'un tour, rien ne démarre.
                outil = params.get("name")
                return _reponse(identifiant, _texte(f"Refusé : l'outil « {nom} · {outil} » — {HORS_TOUR}.", True))
        client = None
        try:
            client = self._client(conv, nom)
            if methode == "tools/list":
                with conv.file(nom):
                    return _reponse(identifiant, {"tools": client.outils()})
            return _reponse(identifiant, self._appeler(conv, nom, client, params))
        except client_mcp.McpInjoignable as exc:
            # Un serveur mort se rouvrira à la demande suivante.
            if client is not None:
                with conv.verrou:
                    if conv.clients.get(nom) is client:
                        conv.clients.pop(nom, None)
                client.fermer()
            return _erreur(identifiant, -32002, str(exc))

    def _appeler(self, conv: _Conversation, nom: str, client, params: dict) -> dict:
        outil = params.get("name")
        valeurs = params.get("arguments") if params.get("arguments") is not None else {}
        if not isinstance(outil, str) or not outil:
            return _texte("Erreur : nom d'outil manquant.", True)
        if not isinstance(valeurs, dict):
            return _texte("Erreur : les arguments doivent être un objet JSON.", True)
        with conv.verrou:
            decider, serveur = conv.decider, conv.serveurs[nom]
        if decider is None:
            return _texte(f"Refusé : l'outil « {nom} · {outil} » — {HORS_TOUR}.", True)
        categorie = module_mcp.classe_outil(serveur, outil)
        demande = {
            "toolCall": {"kind": "other", "title": f"MCP {nom} · {outil}", "rawInput": valeurs},
            "options": harnais._OPTIONS,
            "harnais": True,
        }
        verdict = decider(demande, categorie)
        if verdict is not True:
            return _texte(harnais._refus(demande, verdict, f"l'outil « {nom} · {outil} »"), True)
        # Le juge peut attendre la personne : la file ne se prend qu'après.
        with conv.file(nom):
            texte = client.appeler(outil, valeurs)
        return _texte(texte, texte.startswith("Erreur"))


def _reponse(identifiant, resultat: dict) -> dict:
    return {"jsonrpc": "2.0", "id": identifiant, "result": resultat}


def _erreur(identifiant, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": identifiant, "error": {"code": code, "message": message}}


def _texte(texte: str, erreur: bool = False) -> dict:
    return {"content": [{"type": "text", "text": texte}], "isError": erreur}
