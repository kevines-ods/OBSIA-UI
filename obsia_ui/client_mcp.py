"""Client MCP pour les modèles directs (chantier « MCP pour modèles directs », T3).

Cadrage amendé le 2026-11-16 : pour un **modèle direct**, l'interface est
cliente des seuls serveurs déclarés et cochés pour la version ; pour un agent
ACP, rien ne change (l'agent reste le client). Ce module ne décide rien : il
ouvre un serveur, liste ses outils, appelle l'un d'eux. La décision d'un appel
vit dans `niveaux.decider`, selon la classe que la fiche déclare (`mcp.classe_outil`).

Deux transports, ceux du gabarit `mcp.example.json` :

- **stdio** — JSON-RPC, un message par ligne, sur l'entrée et la sortie du
  processus ; sa sortie d'erreur est lue à part et **citée** quand il échoue
  (un serveur qui meurt en s'expliquant ne doit pas se lire « muet ») ;
- **http** — POST JSON-RPC ; la réponse est du JSON ou un flux SSE, et
  l'identifiant `Mcp-Session-Id` rendu à l'initialisation repart ensuite.

La **carte** est ce que le modèle voit : nom, description et schéma tels que le
serveur les publie, le nom préfixé du serveur (`serveur__outil`) pour qu'aucun
outil n'en cache un autre. Bibliothèque standard seule.
"""
from __future__ import annotations

from dataclasses import dataclass

import collections
import json
import os
import shutil
import queue
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request

#: Version du protocole annoncée à l'initialisation.
VERSION_PROTOCOLE = "2025-06-18"
#: Attente d'une réponse, en secondes : un serveur muet est nommé, pas attendu.
DELAI = 30.0
#: Séparateur entre serveur et outil dans un nom de la carte.
SEPARATEUR = "__"
#: Taille maximale d'une réponse, en caractères : un serveur tiers ne vide pas
#: la mémoire de l'interface (revue #222).
LIMITE_REPONSE = 4_000_000
#: Seules variables de l'interface transmises à un serveur stdio — et au bac du
#: harnais, qui la reprend d'ici (`harnais._ENV_PERMIS`) : ses jetons ne sortent pas.
#: Ce dont le serveur a besoin vient de son entrée du gabarit (`env`).
ENV_PERMIS = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "SHELL",
              "TMPDIR", "TZ")
#: Lignes de sortie d'erreur gardées pour expliquer un échec.
LIGNES_ERREUR = 20


class McpInjoignable(Exception):
    """Un serveur qu'on n'a pas pu ouvrir ou qui a cessé de répondre — nommé."""


#: Le bac d'un serveur stdio (2026-11-24, décision de l'utilisateur) : il
#: tournait avec tous les droits de l'interface et un réseau libre. Il part
#: désormais sous bwrap, réseau coupé, `$HOME` et `/run` masqués, tout en
#: lecture seule — sauf ce que **son entrée** déclare sous `bac` :
#:
#:     "bac": {"ecriture": ["/srv/mon-coffre"], "lecture": ["~/.config/x"],
#:             "reseau": ["api.github.com:443"]}
#:
#: Rien de déclaré : bac fermé — ni écriture, ni réseau. Ce qui sort passe
#: par le relais sous le pont `mcp:<nom>`, dont la liste est `reseau`.
@dataclass
class Confinement:
    """Ce que l'instance sait et qu'un serveur ne recalcule pas : la socket
    de **son** relais."""
    socket_relais: str


#: Épreuve seulement : un serveur hors bac. Le serveur ne l'emploie jamais —
#: sans `Confinement`, un serveur stdio ne part pas.
HORS_BAC = "hors-bac"
PORT_TRANSFEREUR = 3128
#: Ce que les outils lisent pour joindre le relais ; node ne lit `HTTPS_PROXY`
#: qu'avec `NODE_USE_ENV_PROXY` (node ≥ 24).
ENV_PROXY = {cle: f"http://127.0.0.1:{PORT_TRANSFEREUR}"
             for cle in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
ENV_PROXY.update({"NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1",
                  "NODE_USE_ENV_PROXY": "1"})


def pont(nom: str) -> str:
    """Le pont qu'un serveur nomme au relais."""
    return f"mcp:{nom}"


def declaration(lancement: dict) -> dict:
    """La déclaration `bac` d'une entrée, lue strictement : des listes de
    chaînes, `~` développé ; tout le reste vaut rien (bac fermé)."""
    brute = lancement.get("bac") if isinstance(lancement.get("bac"), dict) else {}
    def liste(cle, chemins=True):
        valeurs = brute.get(cle) if isinstance(brute.get(cle), list) else []
        valeurs = [v for v in valeurs if isinstance(v, str) and v.strip()]
        return [os.path.expanduser(v) for v in valeurs] if chemins else valeurs
    return {"ecriture": liste("ecriture"), "lecture": liste("lecture"),
            "reseau": liste("reseau", chemins=False)}


def argv_du_bac(bwrap: str, nom: str, decl: dict, socket_relais: str,
                maison: str) -> list[str]:
    """`bwrap` + murs + transféreur du relais. Tout en lecture seule ; `$HOME`,
    `/run` et `/tmp` jetables ; ce qui est déclaré revient (lecture, puis
    écriture) **après** les masques ; la socket du relais en dernier."""
    from . import relais as module_relais
    argv = [bwrap, "--die-with-parent", "--unshare-pid", "--new-session",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--tmpfs", "/run"]
    if maison and os.path.isdir(maison):
        argv += ["--tmpfs", maison]
    for chemin in decl["lecture"]:
        argv += ["--ro-bind-try", chemin, chemin]
    for chemin in decl["ecriture"]:
        if os.path.isdir(chemin) or os.path.isfile(chemin):
            argv += ["--bind", chemin, chemin]
    argv += ["--unshare-net", "--ro-bind", socket_relais, socket_relais]
    python = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else "python3"
    return argv + [python, "-c", module_relais.SOURCE_TRANSFEREUR.format(python=python),
                   socket_relais, nom, pont(nom), str(PORT_TRANSFEREUR)]


def ouvrir(nom: str, lancement: dict, delai: float = DELAI,
           confinement: "Confinement | str | None" = None) -> "Client":
    """Ouvre le serveur et l'initialise ; lève `McpInjoignable` en le nommant.
    Un serveur stdio exige un `Confinement` (ou `HORS_BAC`, épreuve seule)."""
    genre = (lancement.get("type") or "stdio").lower()
    client = ClientStdio(nom, lancement, delai, confinement) if genre == "stdio" else \
        ClientHttp(nom, lancement, delai) if genre in ("http", "sse") else None
    if client is None:
        raise McpInjoignable(f"{nom} : transport « {genre} » inconnu.")
    try:
        client.requete("initialize", {
            "protocolVersion": VERSION_PROTOCOLE, "capabilities": {},
            "clientInfo": {"name": "obsia-ui", "version": "1"}})
        client.notifier("notifications/initialized")
    except BaseException:
        client.fermer()
        raise
    return client


class Client:
    def __init__(self, nom: str, delai: float):
        self.nom = nom
        self.delai = delai
        self._suivant = 0

    def _ident(self) -> int:
        self._suivant += 1
        return self._suivant

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()

    def outils(self) -> list[dict]:
        """Les outils publiés, tels quels (`name`, `description`, `inputSchema`)."""
        return list((self.requete("tools/list", {}) or {}).get("tools") or [])

    def appeler(self, outil: str, arguments: dict) -> str:
        """Le texte que rend l'outil. Une erreur du serveur revient en texte
        (« Erreur : … ») : le modèle doit la lire, le tour ne s'arrête pas."""
        try:
            resultat = self.requete("tools/call", {"name": outil, "arguments": arguments})
        except _ErreurRpc as exc:
            return f"Erreur : {self.nom}/{outil} : {exc}"
        textes = [c.get("text", "") for c in (resultat or {}).get("content") or []
                  if c.get("type") == "text"]
        texte = "\n".join(textes) if textes else json.dumps(resultat, ensure_ascii=False)
        return f"Erreur : {texte}" if (resultat or {}).get("isError") else texte

    def requete(self, methode: str, params: dict):
        raise NotImplementedError

    def notifier(self, methode: str) -> None:
        raise NotImplementedError

    def fermer(self) -> None:
        pass


class _ErreurRpc(Exception):
    """Une erreur JSON-RPC rendue par le serveur : il répond, il refuse."""


def _resultat(nom: str, message: dict):
    if "error" in message:
        erreur = message["error"] or {}
        raise _ErreurRpc(erreur.get("message") or json.dumps(erreur, ensure_ascii=False))
    return message.get("result")


_TROP_LONGUE = object()


class ClientStdio(Client):
    def __init__(self, nom: str, lancement: dict, delai: float,
                 confinement: "Confinement | str | None" = None):
        super().__init__(nom, delai)
        env = {k: v for k, v in os.environ.items() if k in ENV_PERMIS}
        env.update({k: str(v) for k, v in (lancement.get("env") or {}).items()})
        argv = [lancement.get("command", "")] + [str(a) for a in lancement.get("args") or []]
        if confinement != HORS_BAC:
            argv = self._dans_le_bac(nom, lancement, argv, env, confinement)
        try:
            self._proc = subprocess.Popen(
                argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=env, text=True, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as exc:
            raise McpInjoignable(f"{nom} : impossible de lancer « {argv[0]} » ({exc}).") from exc
        self._lignes: queue.Queue = queue.Queue()
        self._erreurs: collections.deque = collections.deque(maxlen=LIGNES_ERREUR)
        threading.Thread(target=self._lire, daemon=True).start()
        self._fil_erreurs = threading.Thread(target=self._lire_erreurs, daemon=True)
        self._fil_erreurs.start()

    @staticmethod
    def _dans_le_bac(nom: str, lancement: dict, argv: list, env: dict,
                     confinement) -> list:
        """Fail-closed : ni confinement, ni bwrap, ni relais vivant — le
        serveur ne part pas, et l'échec le dit."""
        from . import relais as module_relais
        if not isinstance(confinement, Confinement) or not confinement.socket_relais:
            raise McpInjoignable(f"{nom} : aucun bac fourni — un serveur stdio ne part pas hors bac.")
        bwrap = shutil.which("bwrap")
        if not bwrap:
            raise McpInjoignable(f"{nom} : le bac à sable (bubblewrap) manque — le serveur ne part pas.")
        if not module_relais.vivant(confinement.socket_relais):
            raise McpInjoignable(f"{nom} : le relais réseau de l'interface est absent — le serveur ne part pas.")
        decl = declaration(lancement)
        module_relais.declarer_pont(pont(nom), decl["reseau"])
        env.update(ENV_PROXY)
        return argv_du_bac(bwrap, nom, decl, confinement.socket_relais,
                           os.path.expanduser("~")) + argv

    def _lire(self):
        while True:
            ligne = self._proc.stdout.readline(LIMITE_REPONSE + 1)
            if not ligne:
                break
            if len(ligne) > LIMITE_REPONSE:
                self._lignes.put(_TROP_LONGUE)
                self._proc.kill()
                break
            self._lignes.put(ligne)
        self._lignes.put(None)

    def _lire_erreurs(self):
        for ligne in self._proc.stderr:
            self._erreurs.append(ligne.rstrip())

    def _ecrire(self, message: dict) -> None:
        try:
            self._proc.stdin.write(json.dumps(message) + "\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise McpInjoignable(self._arret()) from exc

    def _arret(self) -> str:
        self._proc.poll()
        if self._proc.returncode is not None:
            self._fil_erreurs.join(timeout=1)  # sa dernière ligne explique l'arrêt
        dernieres = " | ".join(self._erreurs)
        return (f"{self.nom} : le serveur s'est arrêté (code {self._proc.returncode})"
                + (f" — {dernieres}" if dernieres else "") + ".")

    def notifier(self, methode: str) -> None:
        self._ecrire({"jsonrpc": "2.0", "method": methode})

    def requete(self, methode: str, params: dict):
        ident = self._ident()
        self._ecrire({"jsonrpc": "2.0", "id": ident, "method": methode, "params": params})
        while True:
            try:
                ligne = self._lignes.get(timeout=self.delai)
            except queue.Empty:
                raise McpInjoignable(
                    f"{self.nom} : le serveur ne répond pas à « {methode} » "
                    f"après {self.delai:g} s.") from None
            if ligne is _TROP_LONGUE:
                raise McpInjoignable(f"{self.nom} : réponse trop longue à « {methode} » "
                                     f"(plus de {LIMITE_REPONSE} caractères) — serveur arrêté.")
            if ligne is None:
                try:
                    self._proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
                raise McpInjoignable(self._arret())
            try:
                message = json.loads(ligne)
            except ValueError:
                continue  # une ligne de journal égarée sur la sortie
            if message.get("id") == ident and "method" not in message:
                return _resultat(self.nom, message)
            # Une demande du serveur (sampling, roots…) : on ne la sert pas.
            if "method" in message and "id" in message:
                self._ecrire({"jsonrpc": "2.0", "id": message["id"],
                              "error": {"code": -32601, "message": "non pris en charge"}})

    def fermer(self) -> None:
        if self._proc.poll() is None:
            try:
                self._proc.stdin.close()
                self._proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                self._proc.kill()
                self._proc.wait()


class ClientHttp(Client):
    def __init__(self, nom: str, lancement: dict, delai: float):
        super().__init__(nom, delai)
        self._url = lancement.get("url", "")
        #: L'adresse seule (hôte:port) — un message d'erreur ne dit **jamais**
        #: le chemin de l'URL : il peut porter une clé propre à une
        #: conversation (l'outil de l'interface sert `/mcp-interface/<clé>`,
        #: relecture #272). Une panne ne rend pas la clé à l'écran, ni à un
        #: journal — pour tout serveur, pas seulement celui-là.
        self._adresse = urllib.parse.urlparse(self._url).netloc or "adresse inconnue"
        self._entetes = {k: str(v) for k, v in (lancement.get("headers") or {}).items()}
        self._session = None

    def _poster(self, message: dict):
        entetes = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", **self._entetes}
        if self._session:
            entetes["Mcp-Session-Id"] = self._session
        demande = urllib.request.Request(self._url, data=json.dumps(message).encode(),
                                         headers=entetes, method="POST")
        try:
            reponse = urllib.request.urlopen(demande, timeout=self.delai)
        except urllib.error.HTTPError as exc:
            raise McpInjoignable(f"{self.nom} : le serveur répond {exc.code} à « "
                                 f"{message.get('method')} ».") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise McpInjoignable(f"{self.nom} : le serveur ne répond pas à "
                                 f"{self._adresse} ({exc}).") from exc
        with reponse:
            self._session = reponse.headers.get("Mcp-Session-Id") or self._session
            corps = reponse.read(LIMITE_REPONSE + 1)
            if len(corps) > LIMITE_REPONSE:
                raise McpInjoignable(f"{self.nom} : réponse trop longue à « "
                                     f"{message.get('method')} » (plus de {LIMITE_REPONSE} octets).")
            return reponse.headers.get("Content-Type", ""), corps.decode("utf-8", "replace")

    def notifier(self, methode: str) -> None:
        self._poster({"jsonrpc": "2.0", "method": methode})

    def requete(self, methode: str, params: dict):
        ident = self._ident()
        genre, corps = self._poster({"jsonrpc": "2.0", "id": ident, "method": methode,
                                     "params": params})
        messages = []
        if "text/event-stream" in genre:
            for ligne in corps.splitlines():
                if ligne.startswith("data:"):
                    try:
                        messages.append(json.loads(ligne[5:].strip()))
                    except ValueError:
                        continue
        else:
            try:
                messages.append(json.loads(corps))
            except ValueError as exc:
                raise McpInjoignable(f"{self.nom} : réponse illisible à « {methode} ».") from exc
        for message in messages:
            if isinstance(message, dict) and message.get("id") == ident:
                return _resultat(self.nom, message)
        raise McpInjoignable(f"{self.nom} : aucune réponse à « {methode} » dans le flux.")


def carte(outils_par_serveur: dict[str, list[dict]]) -> list[dict]:
    """La carte factuelle remise au modèle, au format des outils du harnais."""
    resultat = []
    for serveur, outils in outils_par_serveur.items():
        for outil in outils:
            resultat.append({"type": "function", "function": {
                "name": f"{serveur}{SEPARATEUR}{outil.get('name', '')}",
                "description": outil.get("description", ""),
                "parameters": outil.get("inputSchema") or {"type": "object", "properties": {}},
            }})
    return resultat


def dechiffrer(nom: str) -> tuple[str, str] | None:
    """`serveur__outil` → (serveur, outil) ; None pour un outil natif."""
    serveur, sep, outil = nom.partition(SEPARATEUR)
    return (serveur, outil) if sep and serveur and outil else None
