"""Le relais réseau des sous-agents (2026-11-15, tranche A1) — mode journal.

Le bac des sous-agents (`obsia_ui.bac`) ferme le réseau (`--unshare-net`) :
il ne reste que `lo`. Ce qui sort passe par **ce relais**, qui vit sous
l'utilisateur, hors du bac :

- une socket unix en `0600` sous `$XDG_RUNTIME_DIR/obsia-bac/`, à
  l'empreinte du dossier de données de **son instance** (S4b : une seconde
  interface — un serveur de test, notamment — ne peut plus détourner la
  socket du vrai service) ; jamais un port TCP sur la machine ;
- **une socket par pont** (2026-11-24) : l'interface demande à la socket
  principale celle d'un pont (`socket_du_pont`), et c'est **elle seule** qui
  est montée dans le bac — le pont se lit à la socket, jamais à un en-tête
  posé dans le bac ; la socket principale ne donne accès à aucune liste ;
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

import hashlib
import ipaddress
import json
import os
import selectors
import re
import shutil
import secrets
import socket
import threading
import time
from typing import Optional

from . import isolation

#: L'adresse du transféreur **dans le bac** — le seul point de sortie que
#: les ponts connaissent. Boucle locale du netns du bac : invisible ailleurs.
PROXY = "127.0.0.1:3128"

#: L'étiquette que le transféreur place en tête de chaque flux, pour que le
#: journal dise **quelle version** a pris cette ligne. Le nom d'une version,
#: jamais un secret.
ETIQUETTE = "X-Obsia-Sous-Agent"

#: Le lancement, à la fin de l'étiquette d'un sous-agent (2026-12-29) : deux
#: sous-agents de la même version travaillent en même temps dans deux
#: conversations, et le plafond de connexions vaut pour chacun. Il ne sert qu'à
#: compter : le journal garde le nom de la version, sans lui.
LANCEMENT = re.compile(r" #[0-9a-f]{8}$")


def etiquette_de_lancement(version: str) -> str:
    """L'étiquette d'**un** départ de cette version."""
    return f"{version} #{secrets.token_hex(4)}"

#: S6 (2026-11-22, liste validée par l'utilisateur) : le **pont** que le
#: transféreur nomme à côté de l'étiquette — c'est lui que la liste blanche
#: regarde, pas la version. Un nom d'outil (`acp:claude`, `acp:vibe`,
#: `acp:opencode`, `local`), jamais un secret.
ETIQUETTE_PONT = "X-Obsia-Sous-Agent-Pont"

#: Le fichier de la liste blanche, dans le dossier de données : lisible et
#: modifiable, jamais codé en dur dispersé. Le relais l'écrit s'il manque
#: (les listes validées du 2026-11-22) et le relit quand il change — sans
#: relancer l'interface, une liste se resserre ou s'ouvre.
LISTE_BLANCHE_NOM = "relais-liste-blanche.json"

#: Les listes validées (2026-11-22) — le contenu posé quand le fichier
#: manque. Télémétrie bloquée **avec** tout le reste : `*.sentry.io`,
#: `mcp-proxy.anthropic.com`, `http-intake.logs.*.datadoghq.com`,
#: `experiments.mistral.services` n'y figurent pas, et l'absence suffit à
#: les refuser. « Tout le reste » aussi : la correspondance est **exacte**,
#: `hôte:port` contre `hôte:port` — ni suffixe (`evil-api.anthropic.com`
#: ne passe pas pour `api.anthropic.com`), ni préfixe.
LISTE_BLANCHE_DEFAUT = {
    "acp:claude": ["api.anthropic.com:443", "platform.claude.com:443",
                   "registry.npmjs.org:443",
                   "github.com:443", "api.github.com:443",
                   "codeload.github.com:443"],
    "acp:vibe": ["api.mistral.ai:443", "chat.mistral.ai:443",
                 "console.mistral.ai:443",
                 "github.com:443", "api.github.com:443",
                 "codeload.github.com:443"],
    "acp:opencode": ["opencode.ai:443", "models.opencode.ai:443",
                     "github.com:443", "api.github.com:443",
                     "codeload.github.com:443"],
    "local": ["100.64.0.6:8090"],
    # PR n°2 (2026-11-24, liste tranchée par l'utilisateur) : les commandes
    # du harnais des modèles directs — git, npm, pip ; rien d'autre.
    "direct": ["github.com:443", "api.github.com:443",
               "codeload.github.com:443", "registry.npmjs.org:443",
               "pypi.org:443", "files.pythonhosted.org:443"],
}

#: Les ajouts au défaut, pour un fichier écrit **avant** eux (#275) : le
#: relais relit le fichier tel quel, donc un hôte ajouté au défaut
#: n'atteindrait jamais une machine déjà déployée. Chaque ajout s'applique
#: **une fois**, noté sous `_migrations` dans le fichier : un hôte retiré
#: à la main ensuite n'est pas remis, et un pont absent du fichier n'est pas
#: recréé — sauf par la migration qui **introduit** ce pont (troisième champ
#: vrai) : elle le crée s'il manque. On ajoute, on ne retire rien.
MIGRATIONS = (
    ("2026-11-24-github-acp", {
        pont: ["github.com:443", "api.github.com:443",
               "codeload.github.com:443"]
        for pont in ("acp:claude", "acp:vibe", "acp:opencode")}, False),
    ("2026-11-24-pont-direct", {"direct": LISTE_BLANCHE_DEFAUT["direct"]}, True),
)
CLE_MIGRATIONS = "_migrations"


def liste_blanche(dossier_donnees: str) -> dict:
    """La liste blanche par pont, du fichier de données — écrite avec les
    listes validées s'il manque, relue telle quelle sinon. Un fichier
    illisible ou vide de sens ne ferme pas tout en silence : il vaut les
    listes validées, et le fichier est récrit lisible. Format : un objet
    `{"<pont>": ["hôte:port", …]}`."""
    import json as _json
    chemin = os.path.join(os.path.abspath(dossier_donnees), LISTE_BLANCHE_NOM)
    try:
        with open(chemin, encoding="utf-8") as f:
            contenu = _json.load(f)
    except (OSError, ValueError):
        contenu = None
    a_ecrire = False
    if not isinstance(contenu, dict) or not all(
            isinstance(v, list) and all(isinstance(e, str) for e in v)
            for v in contenu.values()):
        contenu = {p: list(h) for p, h in LISTE_BLANCHE_DEFAUT.items()}
        contenu[CLE_MIGRATIONS] = [nom for nom, _, _ in MIGRATIONS]
        a_ecrire = True
    faites = contenu.setdefault(CLE_MIGRATIONS, [])
    for nom, ajouts, introduit in MIGRATIONS:
        if nom in faites:
            continue
        for pont, hotes in ajouts.items():
            if introduit and pont not in contenu:
                contenu[pont] = []
            if pont in contenu:
                contenu[pont] += [h for h in hotes if h not in contenu[pont]]
        faites.append(nom)
        a_ecrire = True
    if a_ecrire:
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as f:
            _json.dump(contenu, f, ensure_ascii=False, indent=2)
            f.write("\n")
    # `_migrations` est un registre, pas un pont : aucun pont ne s'y lit.
    return {p: [e for e in h if isinstance(e, str)]
            for p, h in contenu.items() if not p.startswith("_")}


#: Les ponts **déclarés** par le code plutôt que par le fichier (2026-11-24) :
#: un serveur MCP stdio porte sa liste dans son entrée (`bac.reseau`), source
#: unique — elle n'est pas recopiée dans le fichier. Le fichier garde la main
#: sur ses propres ponts : une déclaration ne remplace jamais une ligne écrite.
_PONTS_DECLARES: dict[str, list[str]] = {}


#: Combien de serveurs ouverts tiennent chaque pont déclaré (relecture de
#: #278) : la liste part avec le dernier — un serveur retiré de la
#: configuration ne garde pas la sienne.
_TENUES: dict[str, int] = {}
_VERROU_DECLARES = threading.Lock()


def declarer_pont(pont: str, liste: list[str]) -> None:
    """Pose (ou repose) la liste d'un pont déclaré par le code, et compte
    qui la tient ; `retirer_pont` la rend."""
    with _VERROU_DECLARES:
        _PONTS_DECLARES[pont] = [e for e in liste if isinstance(e, str)]
        _TENUES[pont] = _TENUES.get(pont, 0) + 1


def retirer_pont(pont: str) -> None:
    """Le serveur qui tenait ce pont se ferme : au dernier, la liste part."""
    with _VERROU_DECLARES:
        reste = _TENUES.get(pont, 0) - 1
        if reste > 0:
            _TENUES[pont] = reste
        else:
            _TENUES.pop(pont, None)
            _PONTS_DECLARES.pop(pont, None)


def avec_ponts_declares(la_liste: dict) -> dict:
    return {**_PONTS_DECLARES, **la_liste}


def autorise_pont(la_liste: dict, pont: str, hote: str, port: int) -> bool:
    """`True` si ET le pont est connu de la liste, ET `hôte:port` s'y trouve
    **exactement** — la comparaison est une égalité de chaînes, jamais un
    suffixe ni une sous-chaîne (mesuré : `evil-api.anthropic.com` ne doit
    pas passer pour `api.anthropic.com`). Pont inconnu, ligne absente :
    refus — fail-closed."""
    cible = f"{hote}:{port}"
    return (isinstance(la_liste.get(pont), list)
            and cible in la_liste[pont])


def _ip(adresse: str):
    ip = ipaddress.ip_address(adresse.split("%")[0])
    return getattr(ip, "ipv4_mapped", None) or ip


def joint_l_interface(cible: socket.socket, ecoute: "Optional[tuple]") -> bool:
    """`True` si cette connexion mène à l'interface elle-même, qui écoute
    `ecoute` (adresse, port). Le relais tourne hors du bac : il joint tout ce
    que le poste joint. Se juge sur l'adresse **jointe**, pas sur le nom
    demandé : un nom du fichier hosts, `0.0.0.0` ou `2130706433` y mènent aussi.

    Un autre service du poste, sur le même port mais une autre adresse, n'est
    pas l'interface. Si elle écoute partout, toute adresse du poste y mène."""
    if ecoute is None:
        return False
    la_bas = cible.getpeername()
    if la_bas[1] != ecoute[1]:
        return False
    jointe, la_sienne = _ip(la_bas[0]), _ip(ecoute[0])
    if la_sienne.is_unspecified:
        return jointe.is_loopback or jointe == _ip(cible.getsockname()[0])
    return jointe == la_sienne


#: Les bornes du relais (revue #208) : un sous-agent hostile ne doit pas
#: pouvoir faire tomber l'interface — ni saturer ses descripteurs, ni
#: remplir son disque. Valeurs mesurées pour un interface qui ne tourne
#: qu'un ou deux sous-agents à la fois.
PLAFOND_CONNEXIONS = 64
#: Combien un seul sous-agent peut tenir à la fois — les siennes comptent
#: double : c'est lui qui a tout intérêt à ouvrir sans fin. Par lancement
#: (`LANCEMENT`, ou l'identité de la prise), non par version. L'étiquette se
#: pose dans le bac : un sous-agent hostile peut en changer, et c'est
#: `PLAFOND_CONNEXIONS` qui le borne.
PLAFOND_PAR_ETIQUETTE = 16
#: Trop grand pour une tête HTTP honnête (quelques Ko, pas 64).
TETE_MAX = 8 * 1024
#: Un nom DNS complet, jamais 64 Ko (RFC 1035 : 253 en présentation).
HOTE_MAX = 253
#: Le temps de lire la tête : une connexion qui n'enverra jamais rien ne
#: garde pas sa place bien longtemps.
DELAI_LA_TETE = 15.0
#: Le temps de joindre la cible, **résolution DNS comprise** —
#: `socket.create_connection` couvre les deux.
DELAI_CONNEXION = 15.0
#: Un tunnel établi qui ne dit plus rien : quelques minutes et il ferme
#: (une heure de silence ne va pas s'écrire tout seul).
DELAI_INACTIVITE = 300.0
#: Un tunnel ne vit pas plus d'une heure, même bavard.
DUREE_MAX_TUNNEL = 3600.0
#: Le journal tourne : quelques Mo par file, quelques files gardées.
TAILLE_JOURNAL = 4 * 1024 * 1024
TOURS_DE_JOURNAL = 3

#: Refus opposé au départ d'un sous-agent sans relais vivant — le texte
#: part sur la carte, mot pour mot.
REFUS_RELAIS = ("relais réseau absent : le bac ferme le réseau, et sans lui "
                "le sous-agent n'a nulle part où aller — il ne part pas")

#: Refus opposé au départ d'un **vibe** en bac sans la clé d'abonnement —
#: le texte part sur la carte, mot pour mot. Décision du 2026-11-18 : le bac
#: monte un `$HOME` jetable et rien de `~/.vibe` (mesuré 2026-11-15), donc le
#: pont ne voit pas la clé de `vibe --setup` ; le service la lit dans
#: `~/.vibe/.env` à chaque départ et la passe au processus. La clé ne se
#: recopie **jamais** — pas ici, pas dans un journal, pas sur la carte.
MESSAGE_CLE_VIBE = (
    "la clé d'abonnement de vibe manque : ~/.vibe/.env ne porte pas "
    "MISTRAL_API_KEY, et le bac ne monte pas ~/.vibe — le pont vibe ne peut "
    "pas joindre l'abonnement. Relancez « vibe --setup » sur la machine "
    "(connexion par navigateur, plan chat), puis retentez le départ.")


def cle_de_vibe(maison: str = "") -> tuple[str, str]:
    """La clé d'abonnement de vibe, lue dans `~/.vibe/.env` — (valeur, message).

    Décision du 2026-11-18 : au départ de vibe **dans le bac**, le service lit
    la clé (rangée par `vibe --setup`, plan chat) et la passe au processus — le
    bac ne monte justement rien de `~/.vibe`. Lecture à chaque départ, pas de
    copie : une nouvelle connexion vibe est prise d'office. La valeur ne sort
    jamais d'ici — ni dans le message, ni dans le journal. Fichier absent ou
    variable absente : ``(“”, message)`` — le message dit où la ranger, il ne
    dit rien d'elle.

    La clé d'abonnement ne marche **que dans vibe lui-même** (annexe
    vibe-code-cli §7 : vibe l'échange à l'exécution contre un jeton d'accès) :
    la passer au processus vibe est son seul emploi honnête.
    """
    maison = maison or os.path.expanduser("~")
    fichier = os.path.join(maison, ".vibe", ".env")
    try:
        with open(fichier, encoding="utf-8") as f:
            for ligne in f:
                if "=" not in ligne:
                    continue
                # Les .env honnêtes portent aussi « export » devant le nom et
                # un commentaire en ligne derrière la valeur (relecture de la
                # PR n°237) : l'un se retire du nom, l'autre de la valeur —
                # sauf un « # » entre guillemets, qui fait partie de la valeur.
                ligne = ligne.strip()
                if ligne.startswith("export "):
                    ligne = ligne[len("export "):].lstrip()
                nom, _, valeur = ligne.partition("=")
                if nom.strip() != "MISTRAL_API_KEY":
                    continue
                nue = valeur.strip()
                # Guillemets doubles ou simples, appariés : le `vibe --setup`
                # récent écrit la clé entre apostrophes (mesuré 2026-11-22 :
                # une apostrophe finale rendait la clé invalide, à l'insu de
                # tout le monde). Une valeur entre guillemets se prend toute
                # entière — c'est elle qui décide du dièse.
                entre = any((nue.startswith(b) and nue.endswith(b) and len(nue) >= 2)
                            for b in ('"', "'"))
                if entre:
                    valeur = nue[1:-1]
                else:
                    valeur = nue.split(" #", 1)[0].rstrip()
                valeur = valeur.strip()
                return (valeur, "") if valeur else ("", MESSAGE_CLE_VIBE)
    except OSError:
        return "", MESSAGE_CLE_VIBE
    return "", MESSAGE_CLE_VIBE

#: Le transféreur TCP→unix qui vit dans le bac : `{python}`, `{socket}`,
#: `{etiquette}` et `{pont}` sont les trous. Un process : fils du transféreur pour
#: l'écoute, puis `execvp` le pont — il est remplacé, l'écoute survit
#: (`--die-with-parent` la referme avec le bac). Les octets ne se lisent
#: pas : ils se recopient, et l'étiquette part devant la tête HTTP.
SOURCE_TRANSFEREUR = """#!{python}
import os, socket, sys, threading

SOCKET, ETIQUETTE, PONT, PORT = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])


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
        relais.sendall(("X-Obsia-Sous-Agent: " + ETIQUETTE + "\\r\\n"
                    + "X-Obsia-Sous-Agent-Pont: " + PONT + "\\r\\n").encode("utf-8", "replace"))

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
os.execvp(sys.argv[5], sys.argv[5:])
"""


#: La demande de jeton : un relais vivant dit qui il est à qui le demande —
#: c'est ce qui distingue « ma socket » d'une socket d'une autre instance.
DEMANDE_JETON = "X-Obsia-Relais-Jeton"

#: Le pont authentifié (2026-11-24, relecture de #278, mesuré) : l'en-tête
#: `X-Obsia-Sous-Agent-Pont` est posé **dans le bac**, où la socket du relais
#: est joignable — un bac pouvait donc emprunter la liste de n'importe quel
#: pont (depuis le harnais, pont `direct`, l'en-tête `acp:claude` ouvrait
#: `api.anthropic.com`). Désormais le pont se lit à la **socket** : le relais
#: en ouvre une par pont, sur demande de l'interface (hors bac), et chaque bac
#: ne reçoit que la sienne. L'en-tête ne compte plus ; la socket principale ne
#: donne accès à aucune liste.
DEMANDE_PONT = "X-Obsia-Relais-Pont"
#: Un nom de pont : court, sans chemin, sans espace — il nomme un fichier
#: (par empreinte) et une ligne de la liste, jamais un secret.
_PONT_VALIDE = re.compile(r"^[a-z0-9][a-z0-9:._-]{0,59}$")
#: Tranche 2 de la carte réseau (docs/CADRAGE-identite-session-relais.md) :
#: l'identité « session/agent » d'une socket, demandée par l'interface avec
#: le pont. Courte, sans chemin ni espace — elle n'entre jamais en clair dans
#: un nom de fichier (condensé), et elle se lit à la socket, jamais au bac.
DEMANDE_IDENTITE = "X-Obsia-Relais-Session"
DEMANDE_LIBERER = "X-Obsia-Relais-Liberer"
#: L'isolation (2026-12-25) : le pont d'un agent qui tourne sous un autre
#: utilisateur Linux — sa prise naît dans le dossier de rencontre de celui-ci.
DEMANDE_UTILISATEUR = "X-Obsia-Relais-Utilisateur"
_IDENTITE_VALIDE = re.compile(r"^[A-Za-z0-9_-]{1,64}/[a-z0-9][a-z0-9:._-]{0,59}$")
#: Relecture de #279 : chaque pont coûte une socket et un fil ; sans borne,
#: une boucle de demandes épuiserait les descripteurs de l'interface. Tranche 2
#: (cadrage, D1 bis) : une socket par identité, 6 à 9 par conversation — 32
#: épuisait le relais en cinq conversations ; les sockets d'identité se
#: ferment avec leur dernier détenteur, ce plafond reste une borne.
PLAFOND_PONTS = 256


def chemin_du_pont(chemin_principal: str, pont: str, identite: str = "",
                   utilisateur: str = "") -> str:
    """La socket d'un pont (et d'une identité), à côté de la socket principale
    de l'instance — un condensé, jamais l'identité en clair. Pour un agent isolé :
    dans le dossier de rencontre de son utilisateur, l'instance dans le condensé."""
    if utilisateur:
        dossier = isolation.dossier_des_prises(utilisateur)
        cle = f"{chemin_principal}\0{pont}"
        return (os.path.join(dossier, f"pont-{hashlib.sha256(cle.encode('utf-8')).hexdigest()[:16]}.sock")
                if dossier else "")
    cle = pont if not identite else f"{pont}\0{identite}"
    empreinte = hashlib.sha256(cle.encode("utf-8")).hexdigest()[:16]
    return os.path.join(os.path.dirname(chemin_principal), f"pont-{empreinte}.sock")


def _obsia_bac(socket: str) -> str:
    """Le dossier `obsia-bac/` qui contient `socket`, ou `""`."""
    morceau = os.path.dirname(socket)
    while morceau and morceau != os.path.dirname(morceau):
        if os.path.basename(morceau) == "obsia-bac":
            return morceau
        morceau = os.path.dirname(morceau)
    return ""


def masque_des_sockets(socket: str) -> str:
    """Le dossier à masquer (tmpfs) dans un bac **juste avant** d'y monter
    `socket`, après toutes les zones : `obsia-bac/` — socket principale,
    autres ponts, autres instances —, ou à défaut le dossier de la socket.
    Aucune zone déclarée ne le réexpose (relecture adverse de la PR #284, C3).
    `""` plutôt que `/` : on ne masque jamais la racine."""
    masque = _obsia_bac(socket) or os.path.dirname(socket)
    return "" if not masque or masque == os.path.dirname(masque) else masque


def masque_de_session(socket: str) -> str:
    """Le dossier de session à masquer **avant** les zones déclarées : le
    parent d'`obsia-bac/`, soit `XDG_RUNTIME_DIR` par construction de
    `chemin_socket` — bus, trousseau, gpg… Hors de `/run`, un bac qui monte
    `/` les laissait voir (relecture adverse de la PR #285). Une zone
    déclarée dessous reste visible : elle est montée après, c'est voulu
    (relecture de la PR #287). `""` sans `obsia-bac/`, ou si c'est `/`."""
    bac = _obsia_bac(socket)
    session = os.path.dirname(bac) if bac else ""
    return "" if not session or session == os.path.dirname(session) else session


def _demande(chemin_principal: str, entete: str, pont: str, identite: str,
             utilisateur: str = "") -> str:
    """Une demande d'administration à la socket principale (interface seule)."""
    essai = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    essai.settimeout(3)
    try:
        essai.connect(chemin_principal)
        tete = f"{entete}: {pont}\r\n"
        if identite:
            tete += f"{DEMANDE_IDENTITE}: {identite}\r\n"
        elif utilisateur:
            tete += f"{DEMANDE_UTILISATEUR}: {utilisateur}\r\n"
        essai.sendall((tete + "\r\n").encode())
        return essai.recv(512).decode("utf-8", "replace").strip()
    except OSError:
        return ""
    finally:
        essai.close()


def socket_du_pont(chemin_principal: str, pont: str, identite: str = "") -> str:
    """Demande au relais vivant la socket de ce pont — et de cette identité
    « session/agent », qui prend alors une place de détenteur (à rendre par
    `liberer_pont`) ; chaîne vide si le relais ne répond pas ou refuse le
    nom. Appelée par l'interface, jamais depuis un bac."""
    if not _PONT_VALIDE.match(pont or ""):
        return ""
    if identite and not _IDENTITE_VALIDE.match(identite):
        return ""
    rendu = _demande(chemin_principal, DEMANDE_PONT, pont, identite)
    attendu = chemin_du_pont(chemin_principal, pont, identite)
    return rendu if rendu == attendu and os.path.exists(rendu) else ""


def socket_du_pont_isole(chemin_principal: str, pont: str, utilisateur: str) -> str:
    """La socket de ce pont pour un agent qui tourne sous `utilisateur` ;
    chaîne vide si le relais refuse."""
    if not _PONT_VALIDE.match(pont or ""):
        return ""
    attendu = chemin_du_pont(chemin_principal, pont, utilisateur=utilisateur)
    rendu = _demande(chemin_principal, DEMANDE_PONT, pont, "", utilisateur)
    return rendu if attendu and rendu == attendu and os.path.exists(rendu) else ""


def liberer_pont(chemin_principal: str, pont: str, identite: str = "") -> None:
    """Rend la place de détenteur prise par `socket_du_pont` ; la socket
    d'identité se ferme avec son dernier détenteur. Sans identité : rien (le
    pont nu vit autant que le relais)."""
    if identite and _PONT_VALIDE.match(pont or "") and _IDENTITE_VALIDE.match(identite):
        _demande(chemin_principal, DEMANDE_LIBERER, pont, identite)


def _prise(socket_du_pont: str, identifiant: str) -> str:
    return os.path.join(os.path.dirname(socket_du_pont), f"longue-{identifiant}", "pont.sock")


def poser_prise(socket_du_pont: str, identifiant: str) -> str:
    """La socket de ce pont sous un second nom, seule dans son dossier. Un bac monte une socket
    par inode : celle que le relais recrée en redémarrant lui resterait invisible. Il monte
    donc ce dossier, et la prise s'y repose."""
    prise = _prise(socket_du_pont, identifiant)
    os.makedirs(os.path.dirname(prise), mode=0o700, exist_ok=True)
    if os.path.lexists(prise):
        os.unlink(prise)
    os.link(socket_du_pont, prise)
    return prise


def retirer_prise(socket_du_pont: str, identifiant: str) -> None:
    shutil.rmtree(os.path.dirname(_prise(socket_du_pont, identifiant)), ignore_errors=True)


#: Ce que répond un relais à son plafond : il est **vivant**, saturé — la
#: réponse 503 ne dit pas « d'un autre », elle dit « pas de place » (revue
#: PR #211 : seule l'échec de connexion vaut restant mort). Vaut aussi pour
#: qui accepte la connexion sans se nommer (relecture de #359).
SATURE = "sature-et-vivant"


def empreinte(dossier: str) -> str:
    """Huit caractères du realpath d'un dossier de données : deux instances
    (le vrai service et un serveur de test, S4b) ne partagent pas la même
    socket ; deux fois le même dossier, la même empreinte — et le conflit
    attendu se dit, il ne se vole pas."""
    reelle = os.path.realpath(os.path.abspath(dossier or ""))
    return hashlib.sha256(reelle.encode("utf-8")).hexdigest()[:8]


def chemin_socket(dossier_donnees: str = "") -> str:
    """La socket **du relais de cette instance** : sous `$XDG_RUNTIME_DIR`
    (tmpfs par utilisateur), à l'empreinte de SON dossier de données —
    jamais dans le coffre ni dans la maison remontée. Sans dossier : un
    dernier chemin qui reste aux vieilles épreuves et à rien d'autre."""
    base = os.environ.get("XDG_RUNTIME_DIR") or ""
    if dossier_donnees:
        return os.path.join(base, "obsia-bac", empreinte(dossier_donnees), "relais.sock")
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


def environnement(outil: str, sous_agent: str = "", cache_npm: str = "",
                 maison: str = "") -> dict[str, str]:
    """Ce que les ponts du bac reçoivent pour parler au relais : proxy sur le
    transféreur (son adresse n'existe que dans le bac) et, pour claude, le
    bruit coupé que l'Administrateur a conseillé. `sous_agent` : le nom de la
    version, pour le journal — un nom, jamais un secret.

    `maison` ne sert qu'à l'épreuve, sur un HOME factice (la clé de vibe,
    2026-11-18, se lit à chaque départ).

    `cache_npm` (2026-11-16) : le cache permanent du pont claude, rempli hors
    bac et monté en lecture seule — le pont ne rapatrie plus ~127 Mo de
    `registry.npmjs.org` à chaque départ (mesuré 2026-11-15). L'adresse passe
    par l'environnement **épuré**, jamais par argv. Avec elle,
    `prefer-offline` : npx sert le paquet du cache, le registre ne voit rien.
    """
    env = {
        "HTTP_PROXY": f"http://{PROXY}", "HTTPS_PROXY": f"http://{PROXY}",
        "http_proxy": f"http://{PROXY}", "https_proxy": f"http://{PROXY}",
        # La boucle locale du bac seulement : opencode s'y parle à lui-même
        # (mesuré : sans elle, son serveur interne devient injoignable). Dans
        # le netns du bac, rien d'autre n'y vit — pas d'échappatoire.
        "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
        "OBSIA_SOUS_AGENT": sous_agent,
        # Le cache de npx par défaut : `~/.npm` est monté en lecture dans le
        # bac et le pont « à la demande » de claude écrit dedans (mesuré
        # 2026-11-15 : EROFS). Le cache vit dans le `$HOME` jetable du bac —
        # même chemin dedans et dehors. Le pont claude, lui, reçoit le cache
        # permanent (`cache_npm`) et tourne `prefer-offline` dessus.
        "npm_config_cache": os.path.join(os.environ.get("HOME") or "~", ".npm-cache"),
    }
    nom = (outil or "").strip().lower()
    if nom == "acp:claude" and cache_npm:
        env.update({
            "npm_config_cache": cache_npm,
            "npm_config_prefer_offline": "true",
            "npm_config_offline": "true",
        })
    if nom == "acp:claude":
        env.update({
            "NODE_USE_ENV_PROXY": "1",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "DISABLE_TELEMETRY": "1",
            "DISABLE_AUTOUPDATER": "1",
            "DISABLE_ERROR_REPORTING": "1",
        })
    if nom == "acp:vibe":
        # Décision du 2026-11-18 : la clé d'abonnement de vibe, lue à chaque
        # départ dans `~/.vibe/.env` (le bac ne monte rien de `~/.vibe`,
        # $HOME y est jetable). Elle passe par l'environnement épuré, jamais
        # par argv : `ps` ne dit que des chemins. Absente : l'environnement
        # part sans elle, le refus se dit sur la carte (`MESSAGE_CLE_VIBE`).
        cle, _ = cle_de_vibe(maison or "")
        if cle:
            env["MISTRAL_API_KEY"] = cle
    return env


class Relais:
    """La socket et le journal. Un fil de l'interface, un fil par connexion,
    et une seule ligne de journal par connexion — jamais le contenu."""

    def __init__(self, dossier_donnees: str, chemin: str = "") -> None:
        # S4b : la socket vit à l'empreinte du dossier de données — deux
        # instances, deux relais ; personne ne recalcule le chemin d'un
        # autre. `chemin` ne sert qu'à l'épreuve du voleur.
        self.chemin = chemin or chemin_socket(dossier_donnees)
        #: Le jeton de cette instance : une socket vivante qui répond au
        #: jeton d'un autre ne se retire pas et ne se rebind pas.
        self.jeton = empreinte(dossier_donnees)
        #: L'inode au moment du bind : à l'arrêt, on ne retire que SA
        #: socket — jamais celle d'une autre instance.
        self._ino = 0
        self.journal = os.path.join(os.path.abspath(dossier_donnees),
                                    "relais-journal.jsonl")
        # S6 (2026-11-22) : la liste blanche par pont vit dans le dossier de
        # données — lisible, modifiable ; relue au fil des connexions dès
        # que le fichier bouge, sans relancer l'interface.
        self.liste_chemin = os.path.join(os.path.abspath(dossier_donnees),
                                         LISTE_BLANCHE_NOM)
        self._liste: dict = {}
        #: `-2.0`, pas `-1.0` : c'est la valeur que `_la_liste` donne à un
        #: fichier absent — une sentinelle identique au départ aurait dit
        #: « rien n'a bougé » sur un relais neuf, et la liste serait restée
        #: vide (tout refusé en `pont_inconnu`, mesuré 2026-11-22).
        self._liste_mtime: float = -2.0
        self._verrou = threading.Lock()
        self._stop = threading.Event()
        self._serveur: Optional[socket.socket] = None
        # Revue #208 : les places occupées, comptées sous un verrou propre
        # (le verrou du journal n'attend pas pour ça).
        self._compteur = threading.Lock()
        self._actives = 0
        self._par_etiquette: dict[str, int] = {}
        #: Les sockets par pont : `pont -> (serveur, chemin, inode)`.
        self._ponts: dict[tuple, tuple] = {}
        self._detenteurs: dict[tuple, int] = {}
        self._verrou_ponts = threading.Lock()
        #: Tranche 2 : qui décide d'une destination hors liste pour une
        #: identité — `arbitre(identite, pont, hote, port) -> (verdict, raison)`,
        #: posé par l'interface. Absent : refus, comme avant (fail-closed).
        self.arbitre = None
        #: Où l'interface écoute, (adresse, port), posé par elle dès son bind :
        #: aucun pont ne la joint, même déclarée (`joint_l_interface`).
        self.ecoute_de_l_interface: Optional[tuple] = None

    def demarrer(self) -> None:
        """Idempotent : socket vivante, on ne touche à rien — une deuxième
        interface sur la même machine partage le premier relais. Morte ou
        absente : on la rebâtit (un restant de socket ne répond plus)."""
        if os.path.lexists(self.chemin):
            # Revue PR #211 : trois issues, pas deux. Une réponse HTTP 503
            # (relais à son plafond) veut dire « vivant mais sans place » —
            # jamais « d'un autre ». Seul l'échec de connexion vaut restant
            # mort. Cours du démarrage simultané : deux instances qui voient
            # « rien » en même temps — l'une binde, l'autre échoue sur son
            # propre bind (« adresse déjà utilisée ») : échec honnête, à
            # l'opérateur de relire ; personne ne vole personne.
            le_sien = self.jeton_sur(self.chemin)
            if le_sien == self.jeton:
                return  # nous : le relais de cette instance tourne déjà
            if le_sien == SATURE:
                raise RuntimeError(
                    f"la socket du relais ({self.chemin}) est tenue, mais "
                    f"celui qui l'écoute n'a pas dit qui il est : un relais "
                    f"saturé ou trop lent, ou un autre programme. Rien n'est "
                    f"remplacé : réessaie, ou arrête celui qui la tient.")
            if le_sien:
                raise RuntimeError(
                    f"une autre instance tient déjà la socket du relais "
                    f"({self.chemin}, dossier {le_sien}) : deux interfaces "
                    f"ne partagent pas un relais — choisis un autre dossier "
                    f"de données, ou arrête l'autre.")
            # personne ne répond : restant mort, on le remplace
            os.unlink(self.chemin)
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        os.makedirs(os.path.dirname(self.journal), exist_ok=True)
        # S6 : la liste blanche se pose dès le démarrage — lisible et
        # modifiable avant même la première connexion, pas après coup.
        self._la_liste()
        try:
            os.chmod(dossier, 0o700)
        except OSError:
            pass
        serveur = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        serveur.bind(self.chemin)
        os.chmod(self.chemin, 0o600)
        serveur.listen(16)
        serveur.settimeout(0.2)
        self._ino = os.stat(self.chemin).st_ino
        self._serveur = serveur
        self._stop.clear()
        threading.Thread(target=self._ecouter, daemon=True,
                        name="relais-bac").start()

    def jeton_sur(self, chemin: str) -> str:
        """Le jeton du relais vivant sur ce chemin, si quelqu'un répond ;
        une socket morte ne répond pas (chaîne vide). Le jeton est
        l'empreinte du dossier de données de l'instance qui l'a posée.

        Seul un `connect` refusé vaut « morte » : dès qu'il aboutit, ou que la
        file d'attente est pleine, quelqu'un écoute. Un relais saturé raccroche
        parfois avant de nous lire (EPIPE) ; le dire mort faisait supprimer et
        reprendre sa socket à un relais vivant (CI du 2026-12-22)."""
        essai = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        essai.settimeout(3)
        try:
            try:
                essai.connect(chemin)
            except (TimeoutError, BlockingIOError):
                return SATURE
            except OSError:
                return ""
            try:
                essai.sendall((DEMANDE_JETON + "\r\n\r\n").encode())
                bout = essai.recv(64)
            except OSError:
                return SATURE
            if bout.startswith(b"HTTP/1.1 5"):
                # vivant, sans place : la réponse à TOUT client saturé
                return SATURE
            return bout.decode("utf-8", "replace").strip() or SATURE
        finally:
            essai.close()

    def arreter(self) -> None:
        """Refermé avec l'interface ; la socket part avec — et celles des ponts."""
        self._stop.set()
        with self._verrou_ponts:
            for serveur, chemin, ino in self._ponts.values():
                try:
                    serveur.close()
                    if os.path.lexists(chemin) and os.stat(chemin).st_ino == ino:
                        os.unlink(chemin)
                except OSError:
                    pass
            self._ponts.clear()
        if self._serveur is not None:
            try:
                self._serveur.close()
            except OSError:
                pass
        # S4b : ne retirer que la socket qu'on a posée (même inode) —
        # jamais celle d'une autre instance qui aurait repris le chemin.
        # PR #211 : le dossier d'empreinte vide part avec SA socket —
        # `/run/user` est un tmpfs, 256 dossiers d'un seul tenant
        # s'y étaient amassés ; on ne rmdir que si c'est le nôtre et vide.
        if self._ino and os.path.lexists(self.chemin):
            try:
                if os.stat(self.chemin).st_ino == self._ino:
                    os.unlink(self.chemin)
                    dossier = os.path.dirname(self.chemin)
                    if os.path.basename(dossier) != "obsia-bac":
                        os.rmdir(dossier)  # vide : nos seules affaires y vécurent
            except OSError:
                pass

    # -------------------------------------------------------------- écoute
    def _la_liste(self) -> dict:
        """La liste blanche du moment : relue quand le fichier a bougé,
        gardée sinon — une connexion par connexion, le prix d'un `stat`."""
        try:
            mtime = os.stat(self.liste_chemin).st_mtime
        except OSError:
            mtime = -1.0
        if mtime != self._liste_mtime:
            self._liste = liste_blanche(os.path.dirname(self.liste_chemin))
            self._liste_mtime = mtime
        return self._liste

    def ouvrir_pont(self, pont: str, identite: str = "", utilisateur: str = "") -> str:
        """La socket de ce pont (et de cette identité), ouverte une fois
        (idempotent) ; chaîne vide pour un nom refusé. Tout ce qui y arrive est
        jugé sur **ce** pont et **cette** identité. Une identité compte ses
        détenteurs (D1 bis du cadrage)."""
        if not _PONT_VALIDE.match(pont or ""):
            return ""
        if identite and not _IDENTITE_VALIDE.match(identite):
            return ""
        # T4 (D9) : le pont `admin` reste fermé à tout sous-agent — pas même
        # sa liste blanche : le travail distant passe par le courrier.
        if pont == "admin" and identite.partition("/")[2].startswith("sa-"):
            return ""
        if identite and utilisateur:
            return ""  # la prise d'un agent isolé ne porte pas d'identité
        cle = (pont, identite, utilisateur)
        with self._verrou_ponts:
            if cle in self._ponts:
                if identite:
                    self._detenteurs[cle] = self._detenteurs.get(cle, 0) + 1
                return self._ponts[cle][1]
            if len(self._ponts) >= PLAFOND_PONTS:
                return ""
            chemin = chemin_du_pont(self.chemin, pont, identite, utilisateur)
            if not chemin:
                return ""
            if os.path.lexists(chemin):
                os.unlink(chemin)  # un restant : seul ce relais pose ces noms
            serveur = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            serveur.bind(chemin)
            # Isolé : le groupe, hérité du dossier, est celui du seul utilisateur visé.
            os.chmod(chemin, 0o660 if utilisateur else 0o600)
            serveur.listen(16)
            serveur.settimeout(0.2)
            self._ponts[cle] = (serveur, chemin, os.stat(chemin).st_ino)
            if identite:
                self._detenteurs[cle] = 1
        threading.Thread(target=self._ecouter, args=(serveur, pont, identite), daemon=True,
                         name=f"relais-{pont}").start()
        return chemin

    def _fermer_cle(self, cle: tuple) -> None:
        """Sous `_verrou_ponts` : ferme la socket de cette clé (même inode)."""
        serveur, chemin, ino = self._ponts.pop(cle)
        self._detenteurs.pop(cle, None)
        try:
            serveur.close()
            if os.path.lexists(chemin) and os.stat(chemin).st_ino == ino:
                os.unlink(chemin)
        except OSError:
            pass

    def liberer(self, pont: str, identite: str) -> None:
        """Rend une place de détenteur ; la socket d'identité se ferme avec le
        dernier. Jamais de fermeture pour inactivité : un bac monte sa socket
        par inode et ne la redemande pas."""
        if not identite:
            return
        cle = (pont, identite, "")
        with self._verrou_ponts:
            if cle not in self._ponts:
                return
            reste = self._detenteurs.get(cle, 1) - 1
            if reste > 0:
                self._detenteurs[cle] = reste
            else:
                self._fermer_cle(cle)

    def fermer_ponts(self, session: str) -> None:
        """Ferme toutes les sockets d'une session — détenteurs ou pas. Appelée à
        la suppression d'une conversation (seul geste qui la retire) ; ailleurs,
        chaque détenteur rend sa place (`liberer`)."""
        if not session:
            return
        with self._verrou_ponts:
            for cle in [c for c in self._ponts if c[1].startswith(session + "/")]:
                self._fermer_cle(cle)

    def _ecouter(self, serveur: "Optional[socket.socket]" = None,
                 pont: "Optional[str]" = None, identite: str = "") -> None:
        serveur = serveur or self._serveur
        while not self._stop.is_set():
            try:
                conn, _ = serveur.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            # Revue #208 : chaque place est comptée avant d'être prise — une
            # armée de connexions hostiles n'ouvre pas un fil chacune.
            with self._compteur:
                complet = self._actives >= PLAFOND_CONNEXIONS
            if complet:
                self._refuser(conn, "plafond")
                continue
            threading.Thread(target=self._servir, args=(conn, pont, identite), daemon=True).start()

    def _refuser(self, client: socket.socket, raison: str,
                  sous_agent: str = "", hote: str = "", port: int = 0,
                  pont: str = "", session: str = "", motif: str = "",
                  carte: bool = False) -> None:
        """Un refus qui se dit : au client, une réponse qui se nomme ; au
        journal, une ligne — champ `refus` — puis refermé. Jamais de fil
        ouvert pour attendre.

        Un refus de **liste blanche** (`hors_liste`, `pont_inconnu`,
        `sans_pont`), ou de l'interface elle-même (`interface`), est un
        `403` avec son explication, une cible invalide
        (`cible_invalide`) un `400` qui se nomme : un `503` muet faisait conclure l'agent à
        une panne réseau (2026-11-26, un modèle direct sur huggingface.co).
        Le `503` reste aux vraies indisponibilités (plafonds, tête illisible).
        L'explication ne cite que ce que le client a lui-même envoyé."""
        if raison == "arbitre":
            # Tranche 2 : l'interface a jugé cette destination pour cette
            # conversation ; la raison vient d'elle, jamais du client.
            statut = b"HTTP/1.1 403 Forbidden\r\n"
            texte = (f"Refusé par OBSIA-UI (relais) : {hote}:{port} — {motif or 'refusé'}. "
                     "Ce n'est pas une panne réseau.\n")
            if carte:
                # Tranche 3 : pas un refus définitif — une carte attend la personne.
                texte = (f"En attente de la personne (OBSIA-UI, relais) : {hote}:{port} — "
                         f"{motif}. Ce n'est pas une panne réseau.\n")
            corps = texte.encode("utf-8")
            reponse = (statut + f"X-Obsia-Refus: {'carte_posee' if carte else raison}\r\n".encode()
                       + b"Content-Type: text/plain; charset=utf-8\r\n"
                       + f"Content-Length: {len(corps)}\r\n".encode()
                       + b"Connection: close\r\n\r\n" + corps)
        elif raison in ("hors_liste", "pont_inconnu", "sans_pont", "cible_invalide", "interface"):
            if raison == "interface":
                statut = b"HTTP/1.1 403 Forbidden\r\n"
                texte = (f"Refusé par OBSIA-UI (relais) : {hote}:{port} est l'interface elle-même, "
                         "qu'aucun agent ne joint par le relais. Ce n'est pas une panne réseau.\n")
            elif raison == "cible_invalide":
                statut = b"HTTP/1.1 400 Bad Request\r\n"
                texte = ("Refusé par OBSIA-UI (relais) : la destination demandée n'est pas "
                         "un hôte:port valide (nom DNS, IPv4 ou [IPv6], sans point final). "
                         "Ce n'est pas une panne réseau.\n")
            else:
                statut = b"HTTP/1.1 403 Forbidden\r\n"
                # Sans pont (socket principale) : aucune liste ne s'applique —
                # « pont « ? » » faisait croire à un relais cassé (relecture de #290).
                ou = (f"la liste blanche du pont « {pont} »" if pont
                      else "aucune liste blanche (connexion sans pont)")
                texte = (f"Refusé par OBSIA-UI (relais) : {hote}:{port} n'est pas autorisé "
                         f"par {ou}. Ce n'est pas une panne réseau. Demande à la personne "
                         "d'autoriser cette destination.\n")
            corps = texte.encode("utf-8")
            reponse = (statut
                       + f"X-Obsia-Refus: {raison}\r\n".encode()
                       + b"Content-Type: text/plain; charset=utf-8\r\n"
                       + f"Content-Length: {len(corps)}\r\n".encode()
                       + b"Connection: close\r\n\r\n" + corps)
        else:
            reponse = (b"HTTP/1.1 503 Service Unavailable\r\n"
                       + f"X-Obsia-Refus: {raison}\r\n".encode() + b"\r\n")
        try:
            client.sendall(reponse)
        except OSError:
            pass
        try:
            client.close()
        except OSError:
            pass
        # Une carte posée n'est pas un refus : elle se consigne en `verdict`,
        # pour que le relevé S5 ne la dise pas « refus du relais » (#293).
        self._consigner(sous_agent, hote, port, 0, 0, 0, refus="" if carte else raison,
                        session=session, verdict="carte_posee" if carte else "")

    def _servir(self, client: socket.socket, pont_de_la_socket: "Optional[str]" = None,
                identite: str = "") -> None:
        """Une connexion, un fil, des bornes partout : lire la tête bornée,
        valider la cible, joindre sous délai, recopier sans jamais dormir
        indéfiniment — et consigner une ligne, la seule."""
        debut = time.monotonic()
        sous_agent, hote, port = "", "", 0
        compte = {"montants": 0, "descendants": 0}
        cible: Optional[socket.socket] = None
        with self._compteur:
            self._actives += 1
        try:
            tete, reste, depassee = self._la_tete(client)
            if not tete:
                if depassee:
                    # une tête qui dépasse la borne : refermée et consignée
                    self._refuser(client, "tete")
                return  # la sonde de vie du bac, ou rien : on ne consigne pas
            sous_agent, lancement, _pont_annonce, lignes = self._l_etiquette(tete)
            # Le pont est celui de la socket, jamais celui que la tête annonce
            # (posée dans le bac) ; sur la socket principale : aucun.
            pont = pont_de_la_socket or ""
            if (lignes and pont_de_la_socket is None
                    and (lignes[0].startswith(DEMANDE_PONT + ":")
                         or lignes[0].startswith(DEMANDE_LIBERER + ":"))):
                demande = lignes[0].split(":", 1)[1].strip()
                qui = sous = ""
                if len(lignes) > 1 and lignes[1].startswith(DEMANDE_IDENTITE + ":"):
                    qui = lignes[1].split(":", 1)[1].strip()
                elif len(lignes) > 1 and lignes[1].startswith(DEMANDE_UTILISATEUR + ":"):
                    sous = lignes[1].split(":", 1)[1].strip()
                if lignes[0].startswith(DEMANDE_LIBERER + ":"):
                    self.liberer(demande, qui)
                    rendu = "ok"
                else:
                    rendu = self.ouvrir_pont(demande, qui, sous)
                try:
                    client.sendall(rendu.encode() + b"\r\n")
                except OSError:
                    pass
                return
            if lignes and lignes[0].strip() == DEMANDE_JETON:
                # S4b : qui est-ce ? Sans journal — c'est une demande
                # d'identité, pas une connexion.
                try:
                    client.sendall(self.jeton.encode() + b"\r\n")
                except OSError:
                    pass
                return
            hote, port, a_ecrire = self._decortiquer(lignes[0].strip(), lignes)
            if not self._hote_valide(hote, port):
                # Un refus qui se nomme et se consigne (relecture de #290) —
                # l'hôte invalide n'est pas recopié, ni au client ni au journal.
                self._refuser(client, "cible_invalide", sous_agent=sous_agent, session=identite)
                return
            # S6 (2026-11-22) : la liste blanche par pont — un refus se dit
            # (403 qui se nomme, 2026-11-26) et se consigne, champ `refus` en
            # évidence dans la vue S5. Pont non nommé ou hors liste : fail-closed.
            la_liste = avec_ponts_declares(self._la_liste())
            # Le pont `admin` garde la liste `direct` : une version « accès
            # distant » installe et pousse comme les autres (relecture de #280).
            if pont == "admin":
                la_liste = {**la_liste, "admin": list(la_liste.get("admin", []))
                            + list(la_liste.get("direct", []))}
            if not autorise_pont(la_liste, pont, hote, port):
                verdict, motif = "", ""
                # Tranche 2 : avec une identité, hors des ponts ACP (liste fixe,
                # télémétrie bloquée), l'interface décide selon la conversation.
                if identite and self.arbitre is not None and not pont.startswith("acp:"):
                    try:
                        verdict, motif = self.arbitre(identite, pont, hote, port)
                    except Exception:  # un arbitre qui casse refuse, jamais n'accorde
                        verdict, motif = "refuse", "la décision n'a pas pu être prise"
                if verdict != "accorde":
                    if verdict:
                        self._refuser(client, "arbitre", sous_agent=sous_agent, hote=hote,
                                      port=port, pont=pont, session=identite, motif=motif,
                                      carte=verdict == "carte_posee")
                    else:
                        raison = ("sans_pont" if not pont
                                  else "hors_liste" if pont in la_liste else "pont_inconnu")
                        self._refuser(client, raison, sous_agent=sous_agent,
                                      hote=hote, port=port, pont=pont or "", session=identite)
                    return
            # Dans le bac, le lancement finit l'étiquette ; sur modèle direct,
            # l'étiquette est la même pour tous et l'identité vient de la prise.
            lanceur = f"{sous_agent}{lancement}\0{identite}"
            with self._compteur:
                occupes = self._par_etiquette.get(lanceur, 0)
                sature = occupes >= PLAFOND_PAR_ETIQUETTE
                if not sature:
                    self._par_etiquette[lanceur] = occupes + 1
            if sature:
                self._refuser(client, "plafond_de_version",
                              sous_agent=sous_agent, hote=hote, port=port, session=identite)
                return
            try:
                cible = socket.create_connection((hote, port), timeout=DELAI_CONNEXION)
                if joint_l_interface(cible, self.ecoute_de_l_interface):
                    # Rien n'est encore parti vers elle.
                    self._refuser(client, "interface", sous_agent=sous_agent,
                                  hote=hote, port=port, session=identite)
                    return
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
                        cible.sendall(reste)
                        compte["montants"] += len(reste)
                        reste = b""
                self._tuyau(client, cible, compte, debut)
            finally:
                with self._compteur:
                    restant = self._par_etiquette.get(lanceur, 1) - 1
                    if restant > 0:
                        self._par_etiquette[lanceur] = restant
                    else:
                        self._par_etiquette.pop(lanceur, None)
        except OSError:
            pass
        finally:
            with self._compteur:
                self._actives -= 1
            for ferme in (client, cible):
                if ferme is not None:
                    try:
                        ferme.close()
                    except OSError:
                        pass
        self._consigner(sous_agent, hote, port, compte["montants"],
                        compte["descendants"],
                        int((time.monotonic() - debut) * 1000), session=identite)

    # -------------------------------------------------------------- tuyaux
    @staticmethod
    def _la_tete(client: socket.socket) -> tuple[bytes, bytes, bool]:
        """La tête (jusqu'à la ligne vide) et ce qui la suit déjà dans le
        tampon — un tunnel TLS peut y coller son premier paquet."""
        morceau = b""
        client.settimeout(DELAI_LA_TETE)
        while b"\r\n\r\n" not in morceau and len(morceau) < TETE_MAX:
            try:
                bout = client.recv(65536)
            except OSError:
                return b"", b"", False
            if not bout:
                break
            morceau += bout
        tete, sep, reste = morceau.partition(b"\r\n\r\n")
        if sep:
            return tete + sep, reste, False
        return b"", b"", len(morceau) >= TETE_MAX

    @staticmethod
    def _l_etiquette(tete: bytes) -> tuple[str, str, str, list[str]]:
        """L'étiquette, son lancement et le pont posés par le transféreur, et la
        tête sans eux. L'étiquette dit la **version** (journal), le lancement
        **lequel** de ses sous-agents (plafond), le pont (S6) dit qui
        demande à sortir — la liste blanche le regarde."""
        lignes = tete.decode("latin-1", "replace").split("\r\n")
        sous_agent, lancement, pont = "", "", ""
        autres: list[str] = []
        for ligne in lignes:
            if ligne.lower().startswith(ETIQUETTE_PONT.lower() + ":"):
                pont = ligne.split(":", 1)[1].strip()[:60]
            elif ligne.lower().startswith(ETIQUETTE.lower() + ":"):
                entiere = ligne.split(":", 1)[1].strip()
                # Ôté avant la coupe : un nom long ne doit pas l'emporter.
                nom = LANCEMENT.sub("", entiere)
                sous_agent, lancement = nom[:80], entiere[len(nom):]
            else:
                autres.append(ligne)
        return sous_agent, lancement, pont, autres

    @staticmethod
    def _hote_valide(hote: str, port: int) -> bool:
        """un nom DNS ou une IP — jamais 64 Ko, jamais un chemin, jamais
        `..` — et un port dans son intervalle. Le journal ne sait donc
        qu'écrire des cibles honnêtes, et dialer aussi."""
        if not hote or len(hote) > HOTE_MAX or not (1 <= port <= 65535):
            return False
        if any(c in hote for c in "/\\?#@ 	"):
            return False
        chiffres = hote.split(".")
        if all(m.isdigit() for m in chiffres) and len(chiffres) == 4:
            # IPv4 : une adresse, pas un masque de trente Ko
            return True
        if hote.startswith("[") and hote.endswith("]"):
            # IPv6 entre crochets : c'est la forme que le découpage des
            # `CONNECT` en laisse (`[2001:db8::1]:443` → crochets compris).
            corps = hote[1:-1]
            autorises = set("0123456789abcdefABCDEF:.")
            return bool(corps) and all(c in autorises for c in corps) \
                and ".." not in corps
        if ":" in hote:
            # IPv6 sans crochets : le découpage ne peut pas la séparer de son
            # port — ambigüe, refusée.
            return False
        # Nom DNS, label par label (correctif du 2026-11-15, régression de la
        # revue #208 : le jeu de caractères d'avant, pensé IPv6, ne laissait
        # passer que les lettres a-f — `registry.npmjs.org` était refusé 400
        # et aucun sous-agent ne joignait son API). Chaque label : 1 à 63
        # caractères, alphanumériques et tiret, jamais de tiret en tête ni en
        # queue — le punycode `xn--…` y entre tout seul.
        lettres = set("abcdefghijklmnopqrstuvwxyz"
                      "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-")
        return all(etiquette and 1 <= len(etiquette) <= 63
                   and all(c in lettres for c in etiquette)
                   and not etiquette.startswith("-")
                   and not etiquette.endswith("-")
                   for etiquette in hote.split("."))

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
            # L'autorité s'arrête au premier « / », « ? » ou « # ».
            coupe = min((i for i in map(reste.find, "/?#") if i >= 0), default=len(reste))
            autorite, chemin = reste[:coupe], reste[coupe:]
            port = 443 if schema.lower() == "https" else 80
            hote = autorite
            if ":" in autorite:
                hote, brut = autorite.rsplit(":", 1)
                try:
                    port = int(brut)
                except ValueError:
                    return "", 0, None
            protocol = morceaux[2] if len(morceaux) > 2 else "HTTP/1.1"
            # Toujours en forme origine, chemin vide compris : un serveur local
            # rend 404 à une forme absolue.
            if not chemin.startswith("/"):
                chemin = "/" + chemin
            # Une requête par connexion : après la tête, le relais ne fait que
            # recopier, et une suivante partirait brute, vers la même cible quoi
            # qu'elle demande. Le serveur est donc prié de fermer après sa
            # réponse : c'est pour un client honnête, pas une barrière (la cible
            # est déjà autorisée, et un tunnel vers elle porte ce qu'il veut).
            gardees = [l for l in lignes[1:] if l.strip() and not l.lower().startswith(
                ("connection:", "proxy-connection:", "keep-alive:"))]
            tete = "\r\n".join([f"{morceaux[0]} {chemin} {protocol}"] + gardees
                               + ["Connection: close"]) + "\r\n\r\n"
            return hote, port, tete.encode("latin-1", "replace")
        return "", 0, None

    @staticmethod
    def _tuyau(client: socket.socket, cible: socket.socket, compte: dict,
               debut: float) -> None:
        """La tuyauterie **dans le fil de la connexion** (revue #208) : un
        `selectors` regarde les deux bouts, pas de fil par sens — une
        connexion coûte un fil, pas trois. Chaque octet est compté en
        passant, jamais gardé. Trois raisons de finir : un bout qui se
        referme, l'inactivité (aucun octet pendant `DELAI_INACTIVITE`), ou
        l'âge (`DUREE_MAX_TUNNEL`). Le compte se **cumule**, il ne repart
        jamais de zéro."""
        selecteur = selectors.DefaultSelector()
        selecteur.register(client, selectors.EVENT_READ, ("montants", client, cible))
        selecteur.register(cible, selectors.EVENT_READ,
                           ("descendants", cible, client))
        derniere = time.monotonic()
        try:
            while True:
                present = time.monotonic()
                reste_vie = DUREE_MAX_TUNNEL - (present - debut)
                if reste_vie <= 0:
                    return
                events = selecteur.select(min(DELAI_INACTIVITE, reste_vie))
                if not events:
                    if time.monotonic() - derniere >= DELAI_INACTIVITE:
                        return
                    continue
                for cle, _ in events:
                    nom, source, destinataire = cle.data
                    try:
                        bout = source.recv(65536)
                        if not bout:
                            try:
                                destinataire.shutdown(socket.SHUT_WR)
                            except OSError:
                                pass
                            return
                        destinataire.sendall(bout)
                    except OSError:
                        return
                    compte[nom] += len(bout)
                    derniere = time.monotonic()
        finally:
            selecteur.close()

    # -------------------------------------------------------------- journal
    def _consigner(self, sous_agent: str, hote: str, port: int,
                   montants: int, descendants: int, duree_ms: int,
                   refus: str = "", session: str = "", verdict: str = "") -> None:
        """Une ligne, une connexion : horodatage, version, hôte, port,
        octets, durée — rien d'autre. Jamais une valeur d'en-tête, jamais un
        contenu, jamais une URL. Sans cible et sans refus, rien (la sonde de
        vie). Les champs se tronquent, le journal tourne par taille : le
        disque ne se remplit pas d'un seul tenant (revue #208)."""
        if not hote and not refus:
            return  # le vide de la sonde de vie : on ne consigne pas le vide
        entree = {
            "horodatage": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "sous_agent": sous_agent[:80], "hote": hote[:HOTE_MAX],
            "port": port,
            "octets_montants": montants, "octets_descendants": descendants,
            "duree_ms": duree_ms,
        }
        if refus:
            entree["refus"] = refus[:40]
        if session:
            entree["session"] = session[:130]
        if verdict:
            entree["verdict"] = verdict[:40]
        ligne = json.dumps(entree, ensure_ascii=False)
        with self._verrou:
            self._tourner_si_gros()
            with open(self.journal, "a", encoding="utf-8") as f:
                f.write(ligne + "\n")

    def _tourner_si_gros(self) -> None:
        """La rotation : au-delà de `TAILLE_JOURNAL`, les anciens files se
        décalent d'un cran (`.2` part au néant) et le nouveau repart."""
        try:
            if os.path.getsize(self.journal) < TAILLE_JOURNAL:
                return
        except OSError:
            return
        for tour in range(TOURS_DE_JOURNAL - 1, 0, -1):
            ancien = f"{self.journal}.{tour}"
            if os.path.exists(ancien):
                os.replace(ancien, f"{self.journal}.{tour + 1}")
        os.replace(self.journal, f"{self.journal}.1")
