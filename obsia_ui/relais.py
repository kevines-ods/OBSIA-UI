"""Le relais réseau des sous-agents (2026-11-15, tranche A1) — mode journal.

Le bac des sous-agents (`obsia_ui.bac`) ferme le réseau (`--unshare-net`) :
il ne reste que `lo`. Ce qui sort passe par **ce relais**, qui vit sous
l'utilisateur, hors du bac :

- une socket unix en `0600` sous `$XDG_RUNTIME_DIR/obsia-bac/relais.sock`,
  jamais un port TCP sur la machine ;
- la socket est montée dans le bac, où un transféreur TCP→unix écoute
  `127.0.0.1:3128` (netns du bac — invisible ailleurs) et porte tout vers
  elle ; `SOURCE_TRANSFEREUR` en est le source, embarqué : le bac n'a pas
  le dépôt sous les yeux ;
- les ponts reçoivent `HTTP_PROXY`/`HTTPS_PROXY` (`NODE_USE_ENV_PROXY=1`
  pour claude, avec son bruit mesuré : télémétrie, mise à jour, rapports
  d'erreur coupés) : c'est à eux de s'y tenir — la mesure dit qui le fait.

**Mode journal** (décision de l'utilisateur, option A de l'Administrateur) :
le relais **laisse tout passer** et consigne une ligne par connexion —
horodatage, version du sous-agent, hôte, port, octets montants/descendants,
durée. Rien d'autre : **aucune valeur d'en-tête, aucun contenu, aucune
URL** — le tunnel TLS est opaque, et le journal ne sait pas lire dedans.
Il vit dans le dossier de données d'OBSIA-UI, jamais dans le coffre ni
dans le dépôt.

Le `CONNECT hôte:port` des tunnels TLS n'est pas intercepté : le relais
compose le numéro et recopie les octets. Le HTTP simple (requête absolue —
les modèles locaux en HTTP, notamment) est réécrite en forme origine et
relais mot pour mot. Les modèles locaux passent par là comme le reste.

Fil de l'interface (`construire_serveur` le démarre, l'arrête avec elle) :
`demarrer` est idempotent — socket vivante, rien à faire ; morte, on la
rebâtit. Relais absent : `vivant` répond faux et le bac refuse le départ
(`bac.RefusBac`, raison affichée) — fail-closed, comme le reste.

Bibliothèque standard uniquement. Mesuré le 2026-11-15 : le bac sans
réseau ne joint rien hors de lui (y compris sa propre machine), la même
sonne à travers le relais joint, et le journal en dit les octets.
"""

from __future__ import annotations

import json
import os
import socket
import threading
import time
from typing import Optional

#: L'adresse du transféreur **dans le bac** — le seul point de sortie que
#: les ponts connaissent. Boucle locale du netns du bac : invisible ailleurs.
PROXY = "127.0.0.1:3128"

#: L'étiquette que le transféreur place en tête de chaque flux, pour que le
#: journal dise **quelle version** a pris cette ligne. Le nom d'une version,
#: jamais un secret.
ETIQUETTE = "X-Obsia-Sous-Agent"

#: Trop grand pour une tête HTTP honnête : la lecture s'arrête là.
TETE_MAX = 64 * 1024

#: Refus opposé au départ d'un sous-agent sans relais vivant — le texte
#: part sur la carte, mot pour mot.
REFUS_RELAIS = ("relais réseau absent : le bac ferme le réseau, et sans lui "
                "le sous-agent n'a nulle part où aller — il ne part pas")

#: Le transféreur TCP→unix qui vit dans le bac : `{python}`, `{socket}`,
#: `{etiquette}` sont les trous. Un process : fils du transféreur pour
#: l'écoute, puis `execvp` le pont — il est remplacé, l'écoute survit
#: (`--die-with-parent` la referme avec le bac). Les octets ne se lisent
#: pas : ils se recopient, et l'étiquette part devant la tête HTTP.
SOURCE_TRANSFEREUR = """#!{python}
import os, socket, sys, threading

SOCKET, ETIQUETTE, PORT = sys.argv[1], sys.argv[2], int(sys.argv[3])


def ecouter():
    serveur = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    serveur.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    serveur.bind(("127.0.0.1", PORT))
    serveur.listen(16)
    while True:
        try:
            client, _ = serveur.accept()
        except OSError:
            return
        threading.Thread(target=relayer, args=(client,), daemon=True).start()


def relayer(client):
    relais = None
    try:
        relais = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        relais.connect(SOCKET)
        relais.sendall(("X-Obsia-Sous-Agent: " + ETIQUETTE + "\\r\\n").encode("utf-8", "replace"))

        def un_sens(source, destinataire, automatique):
            while True:
                try:
                    bout = source.recv(65536)
                except OSError:
                    return
                if not bout:
                    try:
                        destinataire.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                    return
                try:
                    destinataire.sendall(bout)
                except OSError:
                    return

        fils = [threading.Thread(target=un_sens, args=(client, relais, True), daemon=True),
                threading.Thread(target=un_sens, args=(relais, client, True), daemon=True)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
    except OSError:
        pass
    finally:
        for f in (client, relais):
            if f is not None:
                try:
                    f.close()
                except OSError:
                    pass


if os.fork() == 0:
    ecouter()
    os._exit(0)
os.execvp(sys.argv[4], sys.argv[4:])
"""


def chemin_socket() -> str:
    """La socket du relais, sous `$XDG_RUNTIME_DIR` — tmpfs par utilisateur,
    jamais dans le coffre ni dans la maison remontée."""
    base = os.environ.get("XDG_RUNTIME_DIR") or ""
    return os.path.join(base, "obsia-bac", "relais.sock")


def vivant(chemin: str = "") -> bool:
    """Le relais répond-il sur sa socket ? Une `connect()` nue, rien d'autre —
    le relais ferme cette poignée vide sans la consigner."""
    cible = chemin or chemin_socket()
    essai = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        essai.connect(cible)
        return True
    except OSError:
        return False
    finally:
        essai.close()


def environnement(outil: str, sous_agent: str = "") -> dict[str, str]:
    """Ce que les ponts du bac reçoivent pour parler au relais : proxy sur le
    transféreur (son adresse n'existe que dans le bac) et, pour claude, le
    bruit coupé que l'Administrateur a conseillé. `sous_agent` : le nom de la
    version, pour le journal — un nom, jamais un secret."""
    env = {
        "HTTP_PROXY": f"http://{PROXY}", "HTTPS_PROXY": f"http://{PROXY}",
        "http_proxy": f"http://{PROXY}", "https_proxy": f"http://{PROXY}",
        # La boucle locale du bac seulement : opencode s'y parle à lui-même
        # (mesuré : sans elle, son serveur interne devient injoignable). Dans
        # le netns du bac, rien d'autre n'y vit — pas d'échappatoire.
        "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
        "OBSIA_SOUS_AGENT": sous_agent,
        # Le cache de npx : `~/.npm` est monté en lecture dans le bac et le
        # pont « à la demande » de claude écrit dedans (mesuré 2026-11-15 :
        # EROFS). Le cache vit dans le `$HOME` jetable du bac — même chemin
        # dedans et dehors.
        "npm_config_cache": os.path.join(os.environ.get("HOME") or "~", ".npm-cache"),
    }
    nom = (outil or "").strip().lower()
    if nom == "acp:claude":
        env.update({
            "NODE_USE_ENV_PROXY": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_TELEMETRY": "1",
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_ERROR_REPORTING": "1",
        })
    return env


class Relais:
    """La socket et le journal. Un fil de l'interface, un fil par connexion,
    et une seule ligne de journal par connexion — jamais le contenu."""

    def __init__(self, dossier_donnees: str, chemin: str = "") -> None:
        self.chemin = chemin or chemin_socket()
        self.journal = os.path.join(os.path.abspath(dossier_donnees),
                                    "relais-journal.jsonl")
        self._verrou = threading.Lock()
        self._stop = threading.Event()
        self._serveur: Optional[socket.socket] = None

    def demarrer(self) -> None:
        """Idempotent : socket vivante, on ne touche à rien — une deuxième
        interface sur la même machine partage le premier relais. Morte ou
        absente : on la rebâtit (un restant de socket ne répond plus)."""
        if vivant(self.chemin):
            return
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        os.makedirs(os.path.dirname(self.journal), exist_ok=True)
        try:
            os.chmod(dossier, 0o700)
        except OSError:
            pass
        if os.path.lexists(self.chemin):
            os.unlink(self.chemin)
        serveur = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        serveur.bind(self.chemin)
        os.chmod(self.chemin, 0o600)
        serveur.listen(16)
        serveur.settimeout(0.2)
        self._serveur = serveur
        self._stop.clear()
        threading.Thread(target=self._ecouter, daemon=True,
                        name="relais-bac").start()

    def arreter(self) -> None:
        """Refermé avec l'interface ; la socket part avec."""
        self._stop.set()
        if self._serveur is not None:
            try:
                self._serveur.close()
            except OSError:
                pass
        if os.path.lexists(self.chemin):
            try:
                os.unlink(self.chemin)
            except OSError:
                pass

    # -------------------------------------------------------------- écoute
    def _ecouter(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._serveur.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            threading.Thread(target=self._servir, args=(conn,), daemon=True).start()

    def _servir(self, client: socket.socket) -> None:
        """Une connexion : lire la tête, joindre la cible, recopier — et
        consigner une ligne, la seule."""
        debut = time.monotonic()
        sous_agent, hote, port = "", "", 0
        compte = {"montants": 0, "descendants": 0}
        cible: Optional[socket.socket] = None
        try:
            tete, reste = self._la_tete(client)
            if not tete:
                return  # la sonde de vie du bac, ou rien : on ne consigne pas
            sous_agent, lignes = self._l_etiquette(tete)
            hote, port, a_ecrire = self._decortiquer(lignes[0].strip(), lignes)
            if not hote:
                client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                return
            cible = socket.create_connection((hote, port), timeout=15)
            cible.settimeout(None)
            client.settimeout(None)
            if a_ecrire is not None:
                # HTTP simple : la tête réécrite part, suivie du tampon lu
                cible.sendall(a_ecrire)
                compte["montants"] += len(a_ecrire)
                if reste:
                    cible.sendall(reste)
                    compte["montants"] += len(reste)
                    reste = b""
            else:
                # CONNECT : on acquiesce, la tête ne part pas
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if reste:
                    # l'acquit peut suivre d'un premier paquet du tunnel
                    cible.sendall(reste)
                    compte["montants"] += len(reste)
                    reste = b""
            self._tuyau(client, cible, compte)
        except OSError:
            pass
        finally:
            for ferme in (client, cible):
                if ferme is not None:
                    try:
                        ferme.close()
                    except OSError:
                        pass
        self._consigner(sous_agent, hote, port, compte["montants"],
                        compte["descendants"],
                        int((time.monotonic() - debut) * 1000))

    # -------------------------------------------------------------- tuyaux
    @staticmethod
    def _la_tete(client: socket.socket) -> tuple[bytes, bytes]:
        """La tête (jusqu'à la ligne vide) et ce qui la suit déjà dans le
        tampon — un tunnel TLS peut y coller son premier paquet."""
        morceau = b""
        client.settimeout(15)
        while b"\r\n\r\n" not in morceau and len(morceau) < TETE_MAX:
            try:
                bout = client.recv(65536)
            except OSError:
                return b"", b""
            if not bout:
                break
            morceau += bout
        tete, sep, reste = morceau.partition(b"\r\n\r\n")
        return (tete + sep, reste) if sep else (b"", b"")

    @staticmethod
    def _l_etiquette(tete: bytes) -> tuple[str, list[str]]:
        """L'étiquette posée par le transféreur, et la tête sans elle."""
        lignes = tete.decode("latin-1", "replace").split("\r\n")
        sous_agent = ""
        autres: list[str] = []
        for ligne in lignes:
            if ligne.lower().startswith(ETIQUETTE.lower() + ":"):
                sous_agent = ligne.split(":", 1)[1].strip()[:80]
            else:
                autres.append(ligne)
        return sous_agent, autres

    @staticmethod
    def _decortiquer(requete: str, lignes: list[str]) -> tuple[str, int, Optional[bytes]]:
        """La cible de deux formes : `CONNECT hôte:port` (tunnel — rien à
        écrire, la tête ne part pas) ou `VERBE http://hôte:port/chemin` (HTTP
        simple, réécrit en forme origine). Le reste de la tête part tel quel,
        jamais l'étiquette."""
        morceaux = requete.split()
        if len(morceaux) >= 2 and morceaux[0].upper() == "CONNECT":
            cible = morceaux[1]
            if ":" in cible:
                hote, brut = cible.rsplit(":", 1)
                try:
                    return hote, int(brut), None
                except ValueError:
                    return "", 0, None
            return cible, 443, None
        if len(morceaux) >= 2 and "://" in morceaux[1]:
            schema, reste = morceaux[1].split("://", 1)
            autorite, _, chemin = reste.partition("/")
            port = 443 if schema.lower() == "https" else 80
            hote = autorite
            if ":" in autorite:
                hote, brut = autorite.rsplit(":", 1)
                try:
                    port = int(brut)
                except ValueError:
                    return "", 0, None
            protocol = morceaux[2] if len(morceaux) > 2 else "HTTP/1.1"
            premiere = f"{morceaux[0]} /{chemin} {protocol}" if chemin else requete
            tete = "\r\n".join([premiere]
                               + [l for l in lignes[1:] if l.strip()]) + "\r\n\r\n"
            return hote, port, tete.encode("latin-1", "replace")
        return "", 0, None

    @staticmethod
    def _tuyau(client: socket.socket, cible: socket.socket,
               compte: dict) -> None:
        """La tuyauterie bidirectionnelle, un fil par sens ; chaque fil compte
        ses octets **en passant, sans les garder** — le journal veut le total,
        pas la matière. Un sens qui meurt referme l'autre en écriture ; la
        connexion finit. Le compte part de ce qui a déjà été envoyé (tête,
        reliquat de tampon) : il se **cumule**, il ne repart pas de zéro."""
        compte.setdefault("montants", 0)
        compte.setdefault("descendants", 0)

        def un_sens(source: socket.socket, destinataire: socket.socket,
                    cle: str) -> None:
            while True:
                try:
                    bout = source.recv(65536)
                except OSError:
                    return
                if not bout:
                    try:
                        destinataire.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                    return
                try:
                    destinataire.sendall(bout)
                except OSError:
                    return
                compte[cle] += len(bout)

        fils = [threading.Thread(target=un_sens,
                                 args=(client, cible, "montants"), daemon=True),
                threading.Thread(target=un_sens,
                                 args=(cible, client, "descendants"), daemon=True)]
        for fil in fils:
            fil.start()
        for fil in fils:
            fil.join()

    # -------------------------------------------------------------- journal
    def _consigner(self, sous_agent: str, hote: str, port: int,
                   montants: int, descendants: int, duree_ms: int) -> None:
        """Une ligne, une connexion : horodatage, version, hôte, port, octets,
        durée — rien d'autre. Jamais une valeur d'en-tête, jamais un contenu,
        jamais une URL : le journal ne sait pas ce qui s'est dit."""
        if not hote:
            return  # rien de consigné sans cible : le vide de la sonde de vie
        ligne = json.dumps({
            "horodatage": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "sous_agent": sous_agent, "hote": hote, "port": port,
            "octets_montants": montants, "octets_descendants": descendants,
            "duree_ms": duree_ms,
        }, ensure_ascii=False)
        with self._verrou:
            with open(self.journal, "a", encoding="utf-8") as f:
                f.write(ligne + "\n")
