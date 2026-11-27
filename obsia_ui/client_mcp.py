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
import hashlib
import json
import os
import re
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
    **principale** de son relais (celle du pont s'en déduit), le coffre —
    masqué sauf déclaration — et les chemins qu'aucune déclaration n'ouvre
    en écriture (le dépôt produit, d'où vient le gabarit des déclarations ;
    le dossier de données de l'interface)."""
    socket_relais: str
    coffre: str = ""
    proteges: tuple = ()
    #: Tranche 2 de la carte réseau : l'identité « session/agent » de la socket
    #: du pont ; vide, le pont nu d'avant.
    identite: str = ""


class DeclarationRefusee(Exception):
    """Une déclaration `bac` qu'on ne monte pas — la raison la nomme."""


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
#: La marque qu'une entrée met dans ses arguments là où il faut l'adresse du
#: relais (2026-11-26) : un programme qui ignore `HTTPS_PROXY` — Chromium,
#: qui ne passe par un proxy que sur option — la reçoit dans le bac, sans que
#: la configuration écrive le port du transféreur. Hors bac, elle reste telle
#: quelle. Exemple, pour joindre l'appli du poste en construction :
#: `--chromeArg=--proxy-server={relais}`, `--chromeArg=--proxy-bypass-list=<-loopback>`
#: et `"reseau": ["127.0.0.1:5173"]`.
MARQUE_RELAIS = "{relais}"
#: Le cache npm **propre au serveur** (relecture de #278) : un cache partagé
#: (`~/.npm`) laissé en écriture serait du code qu'un `npx` lancé hors bac
#: exécuterait plus tard avec tous les droits.
DOSSIER_CACHES = os.path.join("~", ".cache", "obsia-ui", "mcp")


def pont(nom: str) -> str:
    """Le pont qu'un serveur nomme au relais."""
    return f"mcp:{nom}"


def _sous(chemin: str, parent: str) -> bool:
    return bool(parent) and (chemin == parent or chemin.startswith(parent.rstrip(os.sep) + os.sep))


def declaration(lancement: dict, maison: str = "", coffre: str = "") -> dict:
    """La déclaration `bac` d'une entrée, lue strictement ; lève
    `DeclarationRefusee` en nommant le chemin fautif. Règles (relectures de
    #278) :

    - tout chemin : absolu après `~`, **existant**, **sans lien** sur le
      chemin ; ni `/`, ni la maison ou un de ses parents, ni un parent du
      coffre (il démasquerait tout le coffre) ;
    - écriture : **rien sous la maison** (chaque serveur a son cache, posé
      par l'interface) ; dans le coffre, ni sa racine, ni un dossier caché
      de premier niveau (`.claude`, `.githooks`, `.opencode`… : ce qu'un
      programme hors bac exécute ou lit comme consigne) — sauf `.git`, dont
      `config` et `hooks` restent protégés —, ni `OBSIA`, ni un fichier de
      premier niveau (`CLAUDE.md`, `AGENTS.md`, `opencode.json`…)."""
    maison = os.path.realpath(maison or os.path.expanduser("~"))
    coffre = os.path.realpath(coffre) if coffre else ""
    brute = lancement.get("bac") if isinstance(lancement.get("bac"), dict) else {}

    def chemins(cle):
        valeurs = brute.get(cle) if isinstance(brute.get(cle), list) else []
        rendus = []
        for brut in (v for v in valeurs if isinstance(v, str) and v.strip()):
            chemin = os.path.expanduser(brut.strip())
            if not os.path.isabs(chemin):
                raise DeclarationRefusee(f"« {brut} » ({cle}) n'est pas un chemin absolu")
            chemin = os.path.normpath(chemin)
            if not os.path.exists(chemin):
                raise DeclarationRefusee(f"« {brut} » ({cle}) n'existe pas")
            if os.path.realpath(chemin) != chemin:
                raise DeclarationRefusee(f"« {brut} » ({cle}) passe par un lien symbolique")
            if chemin == os.sep or _sous(maison, chemin):
                raise DeclarationRefusee(f"« {brut} » ({cle}) ouvrirait la racine ou toute la maison")
            if coffre and chemin != coffre and _sous(coffre, chemin):
                raise DeclarationRefusee(f"« {brut} » ({cle}) contient le coffre et le démasquerait")
            if cle == "ecriture":
                if _sous(chemin, maison):
                    raise DeclarationRefusee(f"« {brut} » : rien ne s'écrit sous la maison — chaque "
                                             "serveur a son cache, posé par l'interface")
                if coffre and _sous(chemin, coffre):
                    relatif = os.path.relpath(chemin, coffre)
                    premier = relatif.split(os.sep)[0]
                    if chemin == coffre:
                        raise DeclarationRefusee(f"« {brut} » : la racine du coffre ne s'ouvre pas en "
                                                 "écriture — nommer ses dossiers")
                    if (premier.startswith(".") and premier != ".git") or premier == "OBSIA":
                        raise DeclarationRefusee(f"« {brut} » : « {premier} » ne s'ouvre pas en écriture "
                                                 "(exécuté ou lu comme consigne hors du bac)")
                    if os.sep not in relatif and not os.path.isdir(chemin):
                        raise DeclarationRefusee(f"« {brut} » : un fichier de la racine du coffre ne "
                                                 "s'ouvre pas en écriture")
            rendus.append(chemin)
        return rendus

    reseau = brute.get("reseau") if isinstance(brute.get("reseau"), list) else []
    return {"ecriture": chemins("ecriture"), "lecture": chemins("lecture"),
            "reseau": [v for v in reseau if isinstance(v, str) and v.strip()]}


#: Profondeur de la recherche des dépôts git sous une écriture déclarée
#: (`0-PROJETS/<projet>/code/.git` : 3) ; ce qu'on ne descend jamais.
PROFONDEUR_DEPOTS = 5
_SANS_DESCENTE = {"node_modules", ".venv", "venv", "__pycache__", ".git", ".cache"}


def git_imbriques(ecritures: list[str], profondeur: int = PROFONDEUR_DEPOTS) -> list[str]:
    """Ce qui, dans les dépôts git trouvés sous une écriture déclarée, fait
    exécuter un programme à git : `.git/hooks`, `.git/config` — et un `.git`
    **fichier** (worktree), qui dirait à git où chercher les deux. Rendus en
    lecture seule dans le bac (relecture n°3 de #278, décision de
    l'utilisateur) : le serveur écrit le code, pas ce que git exécute. Les liens
    ne se suivent pas ; un dépôt créé plus tard est vu au lancement suivant."""
    trouves: list[str] = []
    for racine in ecritures:
        if not os.path.isdir(racine):
            continue
        base = racine.rstrip(os.sep).count(os.sep)
        for dossier, sous, fichiers in os.walk(racine, followlinks=False):
            if ".git" in sous:
                for cible in ("hooks", "config"):
                    chemin = os.path.join(dossier, ".git", cible)
                    if os.path.lexists(chemin):
                        trouves.append(chemin)
            if ".git" in fichiers:
                trouves.append(os.path.join(dossier, ".git"))
            if dossier.count(os.sep) - base >= profondeur:
                sous[:] = []
            else:
                sous[:] = [d for d in sous if d not in _SANS_DESCENTE]
    return trouves


def argv_du_bac(bwrap: str, nom: str, decl: dict, socket_pont: str,
                maison: str, coffre: str = "", proteges=(), cache: str = "") -> list[str]:
    """`bwrap` + murs + transféreur. Tout en lecture seule ; `$HOME`, `/run`,
    `/tmp` **et le coffre** jetables ; puis, dans cet ordre : l'écriture
    déclarée, la lecture déclarée (une lecture sous une écriture reste en
    lecture), les chemins protégés remis en lecture seule par-dessus ; puis
    le dossier des sockets du relais masqué (`relais.masque_des_sockets`) et
    la socket **du pont** seule montée par-dessus, en dernier. Le dossier de
    session (`relais.masque_de_session`) est masqué **avant** les zones : une
    zone déclarée dessous reste visible."""
    from . import relais as module_relais
    argv = [bwrap, "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--new-session",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--tmpfs", "/run"]
    if maison and os.path.isdir(maison):
        argv += ["--tmpfs", maison]
    if coffre and os.path.isdir(coffre):
        argv += ["--tmpfs", coffre]
    session = module_relais.masque_de_session(socket_pont)
    if session:
        argv += ["--tmpfs", session]
    if cache:
        argv += ["--bind", cache, cache]
    for chemin in decl["ecriture"]:
        argv += ["--bind", chemin, chemin]
    for chemin in decl["lecture"]:
        argv += ["--ro-bind-try", chemin, chemin]
    for chemin in proteges:
        visible = any(_sous(chemin, d) or _sous(d, chemin)
                      for d in decl["ecriture"] + decl["lecture"])
        if chemin and os.path.exists(chemin) and visible:
            argv += ["--ro-bind", chemin, chemin]
    masque = module_relais.masque_des_sockets(socket_pont)
    argv += ["--unshare-net"] + (["--tmpfs", masque] if masque else []) + [
        "--ro-bind", socket_pont, socket_pont]
    python = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else "python3"
    return argv + [python, "-c", module_relais.SOURCE_TRANSFEREUR.format(python=python),
                   socket_pont, nom, pont(nom), str(PORT_TRANSFEREUR)]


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
            try:
                argv = self._dans_le_bac(nom, lancement, argv, env, confinement)
            except BaseException:
                # Relecture de #292 : un bac qui ne se construit pas (cache non
                # inscriptible, déclaration refusée, RefusBac) rend sa place
                # et sa déclaration — sans `fermer()`, rien d'autre ne le ferait.
                if getattr(self, "_pont_declare", ""):
                    from . import relais as module_relais
                    module_relais.retirer_pont(self._pont_declare)
                    self._pont_declare = ""
                self._rendre_place()
                raise
        try:
            self._proc = subprocess.Popen(
                argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env=env, text=True, encoding="utf-8", errors="replace", bufsize=1)
        except OSError as exc:
            if getattr(self, "_pont_declare", ""):
                from . import relais as module_relais
                module_relais.retirer_pont(self._pont_declare)
            self._rendre_place()
            raise McpInjoignable(f"{nom} : impossible de lancer « {argv[0]} » ({exc}).") from exc
        self._lignes: queue.Queue = queue.Queue()
        self._erreurs: collections.deque = collections.deque(maxlen=LIGNES_ERREUR)
        threading.Thread(target=self._lire, daemon=True).start()
        self._fil_erreurs = threading.Thread(target=self._lire_erreurs, daemon=True)
        self._fil_erreurs.start()

    def _dans_le_bac(self, nom: str, lancement: dict, argv: list, env: dict,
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
        maison = os.path.realpath(os.path.expanduser("~"))
        coffre = os.path.realpath(confinement.coffre) if confinement.coffre else ""
        try:
            decl = declaration(lancement, maison, coffre)
        except DeclarationRefusee as exc:
            raise McpInjoignable(f"{nom} : déclaration « bac » refusée — {exc}.") from exc
        socket_pont = module_relais.socket_du_pont(confinement.socket_relais, pont(nom),
                                                   identite=confinement.identite)
        if socket_pont and confinement.identite:
            self._place_relais = (confinement.socket_relais, pont(nom), confinement.identite)
        if not socket_pont:
            raise McpInjoignable(f"{nom} : le relais n'a pas ouvert la socket de son pont — "
                                 "le serveur ne part pas.")
        # Le cache se nomme par empreinte : un nom « .. » ne remonte nulle part,
        # deux noms voisins ne partagent rien (relecture de #278).
        empreinte = hashlib.sha256(nom.encode("utf-8")).hexdigest()[:16]
        cache = os.path.join(os.path.expanduser(DOSSIER_CACHES), empreinte)
        try:
            os.makedirs(os.path.join(cache, "npm"), exist_ok=True)
        except OSError as exc:
            raise McpInjoignable(f"{nom} : son cache ne se crée pas ({exc.strerror or exc}).") from exc
        env.update(ENV_PROXY)
        env["npm_config_cache"] = os.path.join(cache, "npm")
        proteges = tuple(os.path.realpath(p) for p in confinement.proteges if p)
        # Revalidée au dernier moment : la fenêtre entre contrôle et montage
        # se réduit à l'appel de bwrap (relecture de #278).
        try:
            decl = declaration(lancement, maison, coffre)
        except DeclarationRefusee as exc:
            raise McpInjoignable(f"{nom} : déclaration « bac » refusée — {exc}.") from exc
        proteges += tuple(git_imbriques(decl["ecriture"]))
        # Le pont se déclare tard ; ce qui échoue ensuite (argv_du_bac, Popen)
        # le retire, avec la place sur la socket d'identité (relecture de #292).
        module_relais.declarer_pont(pont(nom), decl["reseau"])
        self._pont_declare = pont(nom)
        argv = [a.replace(MARQUE_RELAIS, ENV_PROXY["HTTP_PROXY"]) for a in argv]
        return argv_du_bac(bwrap, nom, decl, socket_pont, maison, coffre=coffre,
                           proteges=proteges, cache=cache) + argv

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

    def _rendre_place(self) -> None:
        """Rend la place de détenteur prise sur la socket d'identité (D1 bis)."""
        place, self._place_relais = getattr(self, "_place_relais", None), None
        if place:
            from . import relais as module_relais
            module_relais.liberer_pont(*place)

    def fermer(self) -> None:
        self._rendre_place()
        pont_tenu, self._pont_declare = getattr(self, "_pont_declare", ""), ""
        if pont_tenu:
            from . import relais as module_relais
            module_relais.retirer_pont(pont_tenu)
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
