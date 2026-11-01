"""Le serveur HTTP — bibliothèque standard uniquement, sauf `segno` pour le
QR d'appairage (exception documentée dans docs/STACK.md).

Routes :
  GET  /                        l'interface (obsia_ui/static/app.html) — sans jeton : une coquille sans donnée
  GET  /fonts/<nom>              les trois polices auto-hébergées de l'interface
  GET  /agents                   liste des agents du coffre (US-5)
  GET  /agents-cli                les agents CLI de la machine et leur état (US-32)
  GET  /appairage                 QR code + URL pour rejoindre depuis le téléphone
  GET  /chantiers                 les chantiers en cours du coffre, et celui du jour
  GET  /equipes                   les équipes enregistrées du coffre (phase 8)
  GET  /sessions                 liste des sessions actives (US-11)
  POST /sessions                  en crée une : {"equipe"}, {"chantier"}, ou
                                   {"agent", "fournisseur", "modele"} — cf. plus bas
  GET  /sessions/<id>              état courant (tous les tours, US-9 en germe)
  POST /sessions/<id>/tours        lance un tour : {"instruction"}
  GET  /sessions/<id>/events       flux SSE de l'état en direct (US-2, US-4)
  POST /sessions/<id>/permission   transmet la décision sur une demande
                                    d'agir : {"id", "accepte": bool} (US-14)
  POST /sessions/<id>/reinitialisation
                                    vide le fil sans fermer la session (US-27,
                                    phase 12) — rien à envoyer ; 409 tant qu'un
                                    tour tourne

**Plus aucune route n'écrit dans le coffre.** Jusqu'à la phase 5, l'interface validait
le bloc ```action d'un agent et écrivait le fichier à sa place. Ce chemin est
retiré, pas doublé (phase 6, US-14, critère 16) : une demande d'agir est
désormais *transmise* à l'agent, qui écrit lui-même, avec ses propres outils —
la seule chose que cette interface transmette est un accord ou un refus. (Les
sessions, elles, s'écrivent dans le dossier de données de l'interface depuis la
phase 2 : ce n'est pas le coffre, et la remise à zéro de la phase 12 en est un
usage de plus, pas une exception nouvelle.)

Deux fournisseurs, choisis à la création d'une session (Ollama est retiré
depuis la phase 27, US-80) : `openai_compat` (toute API compatible OpenAI,
llama-swap compris — Phase 2 du plan) et `acp`
(un agent en ligne de commande piloté par le protocole ACP — Phase 5, voir
docs/ACP.md). Pour `acp`, le champ `modele` porte le **nom de l'agent à
lancer** (`claude`, `opencode`, `vibe`) : ces agents n'ont pas de nom de
modèle à nous, c'est leur propre configuration qui le choisit.

Aucune route propre à la délégation (Phase 4, US-10) : un agent la propose
dans sa réponse (bloc ```delegation, cf. delegation.py), le serveur la
vérifie et ajoute le tour délégué à LA MÊME session — visible par les mêmes
routes que n'importe quel autre tour.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import atexit
import contextlib
import json
import shutil
import sys
import os
import queue
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import parse_qs, unquote, urlparse

import segno

from . import efforts as module_efforts, agents_cli, chantiers, coffre, contexte, disposition as module_disposition, fournisseurs as module_fournisseurs, memoire, delegation as delegation_module, equipes, mcp, mcp_propres, niveaux as module_niveaux, reserve_acp, permissions, sous_agents, terminal, vault, versions as module_versions, voix

#: Ce qu'une page a le droit d'envoyer en une frappe, en octets. Une frappe,
#: c'est une touche ou un collage ; au-delà, c'est un transfert de fichier, et
#: ce n'est pas le sujet de ce terminal (US-16).
FRAPPE_MAX = 4096
#: Phase 29 : un pont qui n'a pas obéi à `session/cancel` au bout de ce délai
#: est fermé — un arrêt qui n'arrête pas n'en est pas un.
DELAI_ARRET = 5.0
from .config import Config
from .providers.acp import AcpProvider
from .providers.base import FournisseurInjoignable, FournisseurMalConfigure
from .providers.openai_compat import OpenAICompatProvider
from .session import FilOccupe, MagasinDeSessions, Session

DOSSIER_STATIQUE = os.path.join(os.path.dirname(__file__), "static")

#: Les genres (`toolCall.kind`) dont une demande ACP annonce une écriture. Relevé
#: du 2026-10-15 (docs/ACP.md) : `edit` pour un outil d'écriture de fichier. La
#: liste sert à une seule chose : refuser une écriture **qui ne nomme aucun
#: fichier** (il n'y aurait alors rien à vérifier contre les zones). Elle n'est
#: pas une liste blanche des genres acceptés — un genre inconnu passe, mais s'il
#: annonce un chemin, ce chemin est vérifié.


class CorpsInvalide(Exception):
    """La requête est arrivée avec un corps qui ne se lit pas (`json.JSONDecodeError`).

    Distincte des pannes du coffre : celle-ci est la faute du client et se solde
    par un 400, pas par un 500. Le filet d'erreur a besoin de les distinguer,
    sinon il répondrait « erreur interne » à ce que le demandeur a mal envoyé.
    """


# whitelist explicite : jamais de chemin de fichier construit depuis la
# requête sans passer par cette liste (pas de traversée de répertoire possible)
#: Les fichiers servis **sans jeton** : rien de sensible, aucune donnée — tout
#: ce qui est réel passe par des routes qui exigent le jeton. Les polices
#: (`POLICES`, sous `/fonts/`) le sont aussi.
FICHIERS_SANS_JETON = {
    # La page elle-même : une coquille. L'exiger cassait chaque
    # rafraîchissement — la page retire le jeton de l'adresse (US-47) et le
    # relit dans le navigateur (retour d'usage du 2026-10-30). Elle ne doit pas
    # pouvoir être encadrée par un site tiers : elle y lirait son propre jeton
    # et un clic détourné y accepterait une permission (relecture PR #109).
    # Revalidée à chaque chargement : jamais un vieux code face à des routes
    # qui ont changé.
    "/": ("app.html", "text/html; charset=utf-8", {
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": "frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-cache",
    }),
    # Son style et son script : même statut que la page ; aucun site tiers ne
    # les charge (une route sans jeton reste inoffensive ou protégée).
    "/app.css": ("app.css", "text/css; charset=utf-8",
                 {"X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin",
                  "Cache-Control": "no-cache"}),
    "/app.js": ("app.js", "text/javascript; charset=utf-8",
                {"X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin",
                 "Cache-Control": "no-cache"}),
    # L'icône de l'onglet, chargée par `<link rel="icon">` sans jeton possible.
    "/icone.svg": ("icone.svg", "image/svg+xml", {}),
}

#: Les routes GET exactes (sous jeton) et la méthode qui les sert ; une
#: session (`/sessions/<id>`) et son flux (`…/events`) se reconnaissent à part.
ROUTES_GET = {
    tuple(["mcp"]): "_get_mcp",
    tuple(["coffre"]): "_get_coffre",
    tuple(["coffre", "fichier"]): "_get_coffre",
    tuple(["agents"]): "_get_agents",
    tuple(["versions"]): "_get_versions",
    tuple(["disposition"]): "_get_disposition",
    tuple(["outils", "modeles"]): "_get_modeles_des_outils",
    tuple(["agents-cli"]): "_get_agents_cli",
    tuple(["appairage"]): "_get_appairage",
    tuple(["terminal"]): "_get_terminal",
    tuple(["terminal", "sortie"]): "_get_sortie_terminal",
    tuple(["chantiers"]): "_get_chantiers",
    tuple(["equipes"]): "_get_equipes",
    tuple(["fournisseurs"]): "_get_fournisseurs",
    tuple(["sessions"]): "_get_sessions",
    tuple(["voix"]): "_get_voix",
}

#: Les routes POST exactes (sous jeton) et la méthode qui les sert ; les
#: routes à préfixe (`versions…`, `fournisseurs…`, `mcp-interface/<clé>`,
#: `mcp/<nom>/<sens>`) et celles dont un segment varie (`sessions/<id>/<action>`,
#: `sessions/<id>/sous-agent/…`) se reconnaissent après la table, dans
#: `_traiter_post` — la dictée et la garde du terminal avant la lecture du corps.
ROUTES_POST = {
    tuple(["terminal"]): "_post_terminal",
    tuple(["terminal", "frappe"]): "_post_pilotage_terminal",
    tuple(["terminal", "taille"]): "_post_pilotage_terminal",
    tuple(["terminal", "fermeture"]): "_post_pilotage_terminal",
    tuple(["sessions"]): "_post_sessions",
    tuple(["voix", "ecoute"]): "_post_ecoute",
    tuple(["disposition"]): "_post_disposition",
    tuple(["disposition", "defaut"]): "_post_disposition_defaut",
}

#: Les actions POST sur une session ouverte (`sessions/<id>/<action>`).
SESSIONS_POST = {
    "tours": "_post_tours",
    "permission": "_post_permission",
    "version": "_post_version",
    "arret": "_post_arret",
    "reinitialisation": "_post_reinitialisation",
    "niveau": "_post_niveau",
    "nom": "_post_nom",
    "suppression": "_post_suppression",
}

POLICES = {
    "space-grotesk-latin-variable.woff2",
    "inter-latin-variable.woff2",
    "jetbrains-mono-latin-variable.woff2",
}


NOTE_MCP = (
    "On choisit les MCP par version d'agent, au module Agents : un agent lancé "
    "sans version n'a aucun MCP. Ce module contrôle seulement ce que le coffre "
    "déclare, sa configuration, et s'il répond."
)
MCP_GRISE_DIRECT = (
    "Seules les versions qui passent par ACP reçoivent des MCP : l'interface ne "
    "fait pas le client MCP. Pour un modèle local outillé, créez une version sur "
    "un agent ACP (opencode) réglé sur ce modèle."
)


def _mcp_de_version(config: Config, version: dict) -> tuple[list, dict[str, str]]:
    """`(valides, disparus)` — voir `_mcp_de_version_detail`."""
    valides, disparus, _ = _mcp_de_version_detail(config, version)
    return valides, disparus


def _mcp_de_version_detail(config: Config, version: dict) -> tuple[list, dict[str, str], dict[str, str]]:
    """`(valides, disparus, a_regler)` des MCP cochés sur une version — une
    seule lecture, un seul prédicat (relecture PR #107, n° 5).

    Un MCP ne part que s'il est **encore** déclaré par l'agent, a sa fiche et
    son entrée au gabarit ; sinon il est rangé dans `disparus` (phase 21), avec
    la raison qu'on dira sur la version — et sa coche est effacée. Un MCP qui
    remplit tout cela mais garde un champ à régler (valeur d'exemple, champ
    requis absent) va dans `a_regler` : il ne part pas, **sa coche reste**, et
    le tour le dit. Un coffre ou un gabarit illisible lève, comme avant : une
    liste vide dirait « aucun outil », ce qui serait faux.
    """
    if not version.get("mcp"):
        return [], {}, {}
    try:
        declares = set(vault.lire_agent(config.chemin_coffre, version["agent"]).mcp)
    except vault.AgentIntrouvable:
        declares = set()
    serveurs = {s.nom: s for s in mcp.lister(config.chemin_coffre, config.dossier_donnees)}
    valides, disparus, a_regler = [], {}, {}
    for nom in version["mcp"]:
        if nom not in declares:
            disparus[nom] = f"l'agent « {version['agent']} » ne le déclare plus"
        elif nom not in serveurs:
            disparus[nom] = f"sa fiche n'existe plus dans {mcp.DOSSIER_FICHES}/"
        elif not serveurs[nom].configurable:
            disparus[nom] = f"il n'a plus d'entrée dans {mcp.GABARIT}"
        else:
            champs = mcp.marque_places(serveurs[nom])
            if champs:
                a_regler[nom] = mcp.raison_exemple(champs)
            else:
                valides.append(serveurs[nom])
    return valides, disparus, a_regler


def _projet_du_carnet(chemin_coffre: str, carnet: str) -> str:
    """Le nom du projet (champ `projet:`) du chantier en cours que `carnet`
    désigne, ou la chaîne vide (US-77)."""
    chantier = chantiers.resoudre(chemin_coffre, carnet) if carnet else None
    return chantier.nom if chantier else ""


def modele_local(config: Config, fournisseur: str) -> bool:
    """Le fournisseur de la session est-il un modèle local (niveau Dangereux,
    secrets) ? Un agent en ligne de commande (ACP) parle à un modèle qu'on ne
    voit pas : distant."""
    if fournisseur == "openai_compat":
        return module_niveaux.adresse_locale(config.openai_base_url)
    if fournisseur.startswith(module_fournisseurs.PREFIXE):
        try:
            enregistre = module_fournisseurs.Registre(config.dossier_donnees).obtenir(
                fournisseur[len(module_fournisseurs.PREFIXE):]
            )
        except Exception:
            return False
        return bool(enregistre) and module_niveaux.adresse_locale(enregistre.get("adresse", ""))
    return False


def _construire_fournisseur(
    config: Config,
    fournisseur: str,
    modele: str,
    demander_permission: Callable[[dict], bool | None] | None = None,
    modele_outil: str = "",
    serveurs_mcp: list[dict] | None = None,
    effort: str = "normal",
    noter_effort: Callable[[list[str]], None] | None = None,
):
    """Le seul endroit qui sait quel fournisseur correspond à quel nom —
    ajouter un troisième fournisseur un jour n'implique de toucher qu'ici.
    Une erreur de configuration (clé absente, fournisseur inconnu) est
    levée ici, donc AVANT toute tentative de connexion (Phase 2).

    Reçoit `fournisseur`/`modele` explicitement plutôt qu'une session
    entière : un tour né d'une délégation (Phase 4) porte les siens,
    potentiellement différents de ceux de la session qui l'a lancé — c'est
    tout le sens d'US-10 (« exécuté sur un modèle distinct »).

    `demander_permission` n'a de sens que pour ACP, le seul fournisseur dont
    l'agent agit de lui-même (Phase 6, US-14) : on le lui passe, et on ne le
    passe pas aux autres — plutôt que de leur donner un rappel qu'ils ne
    sauraient pas appeler.
    """
    if fournisseur == "ollama":
        # US-80 (phase 27) : Ollama est retiré. Une conversation qui l'avait le
        # dit au lieu d'échouer sur une connexion refusée.
        raise FournisseurMalConfigure(
            "Ollama n'est plus pris en charge : les modèles locaux passent par opencode (ACP) "
            "ou par l'API compatible OpenAI (llama-swap). Ouvrez une nouvelle conversation."
        )
    if fournisseur == "openai_compat":
        return OpenAICompatProvider(
            config.openai_base_url, config.openai_cle_api, modele, delai_connexion=config.delai_modele,
            effort=effort,
        )
    if fournisseur.startswith(module_fournisseurs.PREFIXE):
        # Un fournisseur enregistré au panneau (phase 18, tranche D) : sa clé
        # vient du fichier 600 du dossier de données, sinon de l'environnement.
        # Les erreurs nomment le fournisseur, jamais la clé.
        try:
            enregistre = module_fournisseurs.Registre(config.dossier_donnees).obtenir(
                fournisseur[len(module_fournisseurs.PREFIXE):]
            )
        except module_fournisseurs.FournisseursIllisibles as exc:
            raise FournisseurMalConfigure(str(exc)) from exc
        if enregistre is None:
            raise FournisseurMalConfigure(
                "Ce fournisseur n'est plus enregistré : il a été supprimé du panneau Fournisseurs."
            )
        cle, _ = module_fournisseurs.Registre.cle_effective(
            enregistre, config.openai_cle_api, config.openai_base_url
        )
        if not cle:
            raise FournisseurMalConfigure(
                f"Le fournisseur « {enregistre['nom']} » n'a pas de clé : enregistrez-en une au "
                "panneau Fournisseurs."
            )
        return OpenAICompatProvider(enregistre["adresse"], cle, modele, delai_connexion=config.delai_modele,
                                    effort=effort)
    if fournisseur == "acp":
        # `modele` porte ici le nom de l'agent à lancer (docs/ACP.md). Le dossier
        # de travail est **la racine du coffre**, et rien d'autre.
        #
        # C'est là que vit le cerveau de l'agent : `CLAUDE.md` et `AGENTS.md`, que
        # les harness chargent **par remontée hiérarchique depuis le dossier de
        # travail**, et qui portent le contrat, les index des agents, des skills
        # et des tâches. Un agent lancé ailleurs travaille sans contrat — donc
        # sans être conforme à OBSIA. Restreindre ce dossier au chantier en cours
        # a été essayé, puis corrigé : le gain était nul, la perte entière.
        # Le chantier est un **contexte** que l'interface présente (nom, agent,
        # dossier affiché), jamais une clôture.
        return AcpProvider(
            modele,
            dossier_travail=config.chemin_coffre,
            demander_permission=demander_permission,
            # Phase 21 : les MCP sont ceux de la **version** de la session,
            # passés par l'appelant ; sans version, aucun. Les MCP propres de
            # l'agent, eux, sont coupés quand on sait le faire.
            serveurs_mcp=serveurs_mcp or [],
            environnement=mcp_propres.coupure(modele, config.chemin_coffre),
            effort=effort,
            noter_effort=noter_effort,
            # Le modèle demandé **au pont** (tranche E) : `modele`, ici, est
            # déjà pris par le nom de l'agent à lancer.
            modele_outil=modele_outil,
        )
    raise FournisseurMalConfigure(f"Fournisseur inconnu : « {fournisseur} ».")


def _agent_equipe_json(a: equipes.AgentEquipe) -> dict:
    """Un agent d'équipe tel qu'il se lit sur le fil.

    La même projection sert à deux endroits — la liste des équipes
    (`GET /equipes`) et la composition qu'une session rappelée range dans son
    état (`POST /sessions`). Deux copies de cette forme, c'est une qui se
    corrige un jour et l'autre qui reste fausse, sans que rien ne le dise.
    """
    return {
        "agent": a.agent,
        "fournisseur": a.fournisseur,
        "modele": a.modele,
        "role": a.role,
    }


def construire_serveur(config: Config) -> ThreadingHTTPServer:
    magasin = MagasinDeSessions(config.dossier_donnees)
    registre_fournisseurs = module_fournisseurs.Registre(config.dossier_donnees)
    # Des droits trop larges sur le fichier de clés se disent au démarrage,
    # dans le journal, sans bloquer (tranche D) ; l'écran le redit.
    if registre_fournisseurs.avertissement_droits():
        print(registre_fournisseurs.avertissement_droits(), file=sys.stderr)
    env_fournisseurs = (config.openai_cle_api, config.openai_base_url)
    registre_versions = module_versions.Registre(config.dossier_donnees)
    registre_disposition = module_disposition.Registre(config.dossier_donnees)
    efforts_exposes = module_efforts.Exposes(config.dossier_donnees)
    # Phase 23 : une session d'agent par conversation, gardée d'un tour à l'autre.
    try:
        inactivite = float(os.environ.get("OBSIA_UI_INACTIVITE_ACP", "") or reserve_acp.INACTIVITE_DEFAUT)
    except ValueError:
        inactivite = reserve_acp.INACTIVITE_DEFAUT
    reserve = reserve_acp.Reserve(inactivite)
    # Phase 22 : l'outil « proposer un sous-agent », servi par l'interface.
    pupitre = sous_agents.Pupitre()
    # Phase 29 (US-86) : les tours qu'on peut arrêter, par conversation — un
    # drapeau d'arrêt et, dès qu'il existe, le fournisseur qui porte le tour.
    arretables: dict[str, list[dict]] = {}
    verrou_arretables = threading.Lock()
    pupitre.jeton, pupitre.hote = config.jeton, config.hote

    def outils_connus() -> list[dict]:
        """Les outils qu'une version peut prendre (tranche E), relus à chaque
        appel : les ponts ACP **pilotables** sur cette machine, puis les
        fournisseurs directs. Un pont absent n'est pas proposé — une version
        qui ne pourrait jamais tourner serait un choix décoratif."""
        outils = [
            {"id": module_versions.PREFIXE_ACP + a.nom, "nom": f"{a.nom} (ACP)"}
            for a in agents_cli.detecter() if a.pilotable
        ]
        outils += [{"id": "openai_compat", "nom": "API compatible OpenAI"}]
        try:
            outils += [{"id": module_fournisseurs.PREFIXE + f["id"], "nom": f["nom"]}
                       for f in registre_fournisseurs.lister(*env_fournisseurs)]
        except module_fournisseurs.FournisseursIllisibles:
            pass  # le panneau Fournisseurs le dit déjà ; ses outils manquent ici
        return outils

    #: Le terminal de l'interface (phase 15, US-16). **Un seul**, et c'est le
    #: registre qui le garantit : une page rechargée trois fois ne doit pas
    #: laisser trois shells à tourner sur la machine d'hébergement.
    terminaux = terminal.Registre()

    class Gestionnaire(BaseHTTPRequestHandler):
        def _autorise(self) -> bool:
            recu = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
            if not recu:
                recu = parse_qs(urlparse(self.path).query).get("token", [""])[0]
            # En temps constant (US-47) : une comparaison `==` s'arrête au
            # premier caractère faux, et sa durée dit combien étaient justes.
            return hmac.compare_digest(recu.encode("utf-8"), config.jeton.encode("utf-8"))

        def send_response(self, code, message=None):
            # Retenu pour le filet d'erreur : une fois l'en-tête parti, on ne
            # peut plus répondre 500 — il s'écrirait **dans** un corps déjà
            # commencé. C'est le cas du flux SSE, qui envoie son en-tête puis
            # streame, et de tout fichier statique.
            self._reponse_engagee = True
            super().send_response(code, message)

        def _json(self, code: int, contenu: dict) -> None:
            corps = json.dumps(contenu, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _octets(self, code: int, corps: bytes, type_mime: str) -> None:
            # Le son traverse tel quel : on ne le décode pas, on ne le retouche
            # pas. Ce que le service de synthèse a rendu est ce que le
            # navigateur lira — le réencoder ici en changerait le format pour
            # rien, et il ne saurait pas toujours quoi en faire.
            self.send_response(code)
            self.send_header("Content-Type", type_mime)
            self.send_header("Content-Length", str(len(corps)))
            # Un son ne doit pas rester dans un cache partagé : la réponse
            # dépend du texte envoyé, et ce texte n'est pas dans l'URL.
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def _corps_json(self) -> dict:
            longueur = int(self.headers.get("Content-Length", "0"))
            if longueur == 0:
                return {}
            try:
                return json.loads(self.rfile.read(longueur))
            except json.JSONDecodeError as exc:
                # Un corps illisible est une faute du **client**, pas du
                # serveur : il mérite un 400 qui le dit, pas le 500 du filet.
                raise CorpsInvalide(f"corps JSON illisible : {exc}") from exc

        def _corps_brut(self, limite: int) -> bytes:
            """Le corps tel quel. `Content-Length` annoncé fait foi.

            Une limite est nécessaire : un corps de plusieurs gigaoctets
            remplirait la mémoire du serveur, et la voix n'a aucune raison de
            recevoir plus qu'un fichier audio de message (voix.TAILLE_MAX). Le
            refus tombe **avant** la lecture, sur la longueur annoncée, pour ne
            pas lire ce qu'on s'apprête à jeter.
            """
            try:
                longueur = int(self.headers.get("Content-Length", "0"))
            except ValueError as exc:
                raise CorpsInvalide("Content-Length illisible") from exc
            if longueur > limite:
                raise CorpsInvalide(
                    f"corps trop gros : {longueur} octets, {limite} au plus"
                )
            if longueur <= 0:
                return b""
            return self.rfile.read(longueur)

        def _erreur_imprevue(self, exc: Exception) -> None:
            """Une panne imprévue **répond** au lieu de couper la connexion.

            Sans ce filet, la moindre exception qui remonte d'un `do_GET` ou
            d'un `do_POST` fermait la connexion sans un octet de réponse :
            l'écran affichait « le serveur ne répond pas », et l'auteur du
            coffre n'avait aucun moyen de savoir ce qui avait échoué ni où.
            Une panne du coffre ne doit pas ressembler à une panne du réseau.

            Il ne remplace pas les rattrapages précis — ceux-ci répondent 400 ou
            500 **en nommant le fichier fautif**, ce que ce filet ne sait pas
            faire. Il est le dernier recours, pour ce que personne n'a anticipé.

            La trace part sur la sortie d'erreur : un 500 muet côté serveur
            serait aussi aveugle que la connexion coupée qu'il remplace.
            """
            if isinstance(exc, ConnectionError):
                # Le client a refermé la connexion (onglet fermé, flux
                # abandonné). Ce n'est pas un incident : rien à signaler.
                self.close_connection = True
                return
            if isinstance(exc, CorpsInvalide):
                # Une faute du client se dit **au client**, en 400 : elle n'a
                # rien à faire dans le journal du serveur, où une trace ferait
                # croire à une panne là où il n'y a qu'une requête mal formée.
                if getattr(self, "_reponse_engagee", False):
                    self.close_connection = True
                else:
                    self._json(400, {"erreur": str(exc)})
                return
            traceback.print_exc()
            if getattr(self, "_reponse_engagee", False):
                # L'en-tête est parti : il ne reste qu'à fermer proprement. Un
                # 500 s'écrirait **dans** un corps déjà commencé.
                self.close_connection = True
                return
            try:
                self._json(500, {"erreur": f"erreur interne : {type(exc).__name__} — {exc}"})
            except Exception:
                self.close_connection = True

        # ------------------------------------------------------------ GET

        def do_GET(self):
            try:
                self._traiter_get()
            except Exception as exc:
                self._erreur_imprevue(exc)

        def _servir_sans_jeton(self, chemin: str, morceaux: list[str]) -> bool:
            """Sert un fichier de `FICHIERS_SANS_JETON` s'il en est un, et le
            dit ; sinon ne touche à rien."""
            # Les polices : chargées par `@font-face`, sans en-tête qui
            # porterait le jeton. Le nom doit être **dans** `POLICES` : aucun
            # chemin ne se construit depuis la requête (pas de traversée).
            if len(morceaux) == 2 and morceaux[0] == "fonts" and morceaux[1] in POLICES:
                fichier, type_contenu, entetes = os.path.join("fonts", morceaux[1]), "font/woff2", {}
            elif chemin in FICHIERS_SANS_JETON:
                fichier, type_contenu, entetes = FICHIERS_SANS_JETON[chemin]
            else:
                return False
            with open(os.path.join(DOSSIER_STATIQUE, fichier), "rb") as f:
                corps = f.read()
            self.send_response(200)
            self.send_header("Content-Type", type_contenu)
            self.send_header("Content-Length", str(len(corps)))
            for nom, valeur in entetes.items():
                self.send_header(nom, valeur)
            self.end_headers()
            self.wfile.write(corps)
            return True

        def _traiter_get(self):
            chemin = urlparse(self.path).path
            morceaux = [p for p in chemin.split("/") if p]

            if chemin == "/favicon.ico":
                # demandé automatiquement par tout navigateur, sans jeton
                # possible — répondre vide plutôt que de laisser un 401
                # muet polluer la console ; l'icône réelle est `/icone.svg`
                self.send_response(204)
                self.end_headers()
                return

            # Les fichiers servis sans jeton (`FICHIERS_SANS_JETON`) : la page,
            # son style, son script, l'icône et les polices.
            if self._servir_sans_jeton(chemin, morceaux):
                return

            if not self._autorise():
                self._json(401, {"erreur": "jeton manquant ou invalide"})
                return

            # ----------------------------------------------------- terminal
            # Éteint par défaut (US-47) : ses routes n'existent pas.
            if morceaux and morceaux[0] == "terminal" and not config.terminal_actif:
                self._json(404, {"erreur": "le terminal est éteint sur ce serveur (OBSIA_UI_TERMINAL=1 l'allume)"})
                return

            # Le routage : une route exacte (`ROUTES_GET`), ou une session et
            # son flux, dont l'identifiant varie.
            gestion = ROUTES_GET.get(tuple(morceaux))
            if gestion is None and len(morceaux) == 2 and morceaux[0] == "sessions":
                gestion = "_get_session"
            if gestion is None and len(morceaux) == 3 and morceaux[0] == "sessions" and morceaux[2] == "events":
                gestion = "_get_flux_session"
            if gestion is not None:
                getattr(self, gestion)(chemin, morceaux)
                return

            self._json(404, {"erreur": "route inconnue"})

        def _get_mcp(self, chemin: str, morceaux: list[str]) -> None:
            # Ce que le coffre déclare, tel qu'il le déclare (US-22,
            # critère 10) : la liste vient des fiches de `IA/MCP/`, à
            # l'identique — une fiche retirée du coffre disparaît sans
            # qu'on ait rien à faire ici, et aucune route n'écrit de fiche.
            try:
                serveurs = mcp.lister(config.chemin_coffre, config.dossier_donnees)
            except mcp.McpIllisible as exc:
                # Une fiche qu'on n'a pas su lire n'est pas une fiche
                # absente : répondre une liste plus courte ferait croire à
                # un coffre en ordre. On nomme le fichier.
                self._json(500, {"erreur": str(exc)})
                return
            listing = []
            for serveur in serveurs:
                # Phase 21 (US-57) : le module contrôle — plus d'état
                # « actif », l'activation vit sur les versions. On éprouve
                # tout serveur configuré : c'est ce qu'on vient voir ici.
                joignable, raison = mcp.eprouver(serveur) if serveur.configurable else (None, "")
                listing.append(
                    {
                        "nom": serveur.nom,
                        "description": serveur.description,
                        "transport": serveur.transport,
                        "permission": serveur.permission,
                        "configurable": serveur.configurable,
                        "joignable": joignable,
                        "raison": raison,
                    }
                )
            self._json(200, {"serveurs": listing, "note": NOTE_MCP})
            return

        def _get_coffre(self, chemin: str, morceaux: list[str]) -> None:
            # Lire les fichiers du coffre, et rien d'autre (US-37,
            # critère 16). Les deux routes sont des GET ; il n'existe
            # aucune route qui écrive, renomme ou supprime — la lecture
            # seule n'est pas promise ici, elle est constatée par l'absence.
            demandes = parse_qs(urlparse(self.path).query, keep_blank_values=True)
            relatif = demandes.get("chemin", [""])[0]
            try:
                if morceaux == ["coffre", "fichier"]:
                    self._json(200, coffre.lire(config.chemin_coffre, relatif))
                else:
                    self._json(200, coffre.lister(config.chemin_coffre, relatif))
            except coffre.HorsCoffre as exc:
                # 403 : le chemin existe peut-être, mais il n'est pas dans
                # le coffre — et on le nomme tel qu'il a été demandé.
                self._json(403, {"erreur": str(exc)})
            except coffre.Absent as exc:
                self._json(404, {"erreur": str(exc)})
            except (
                coffre.PasUnDossier,
                coffre.PasUnFichier,
                coffre.TropGros,
                coffre.PasDuTexte,
            ) as exc:
                # 400 : la demande ne vise pas ce qu'il faut, ou ce qu'on
                # refuse de faire — la raison est dans le message.
                self._json(400, {"erreur": str(exc)})
            return

        def _get_agents(self, chemin: str, morceaux: list[str]) -> None:
            try:
                agents = vault.lister_agents(config.chemin_coffre)
            except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                # Un coffre illisible n'est pas un coffre sans agents :
                # répondre « aucun agent » ferait proposer à l'écran un
                # travail que le serveur ne saurait pas faire, et personne
                # n'irait voir le fichier qui bloque. La réponse le nomme.
                self._json(500, {"erreur": str(exc)})
                return
            self._json(
                200,
                {"agents": [{"nom": a.nom, "description": a.description} for a in agents]},
            )
            return

        def _get_versions(self, chemin: str, morceaux: list[str]) -> None:
            # Les versions d'agents (tranche E), chacune dite **orpheline**
            # quand son agent de base a quitté le coffre : relu à chaque
            # appel, jamais supprimée en silence.
            try:
                declares = [a.nom for a in vault.lister_agents(config.chemin_coffre)]
                liste = registre_versions.lister()
            except (vault.CoffreIntrouvable, vault.FicheIllisible, module_versions.VersionsIllisibles) as exc:
                self._json(500, {"erreur": str(exc)})
                return
            try:
                self._json(200, {
                    "versions": [self._version_json(v, declares) for v in liste],
                    "agents": declares,
                    "outils": outils_connus(),
                    "defaut": registre_versions.defaut(),
                })
            except mcp.McpIllisible as exc:
                self._json(500, {"erreur": str(exc)})
            return

        def _get_disposition(self, chemin: str, morceaux: list[str]) -> None:
            # La disposition de l'interface (tranche C2, US-52) : le preset
            # et les modules par colonne. Relue à chaque appel — jamais en
            # mémoire seule, pour qu'un redémarrage ne la perde pas.
            # Tranche D (US-53) : avec `?cible=chantier:<carnet>` ou
            # `?cible=session:<id>`, rend la copie propre de la cible, ou le
            # défaut global avec `propre: false` — et une `alerte` si la
            # copie existe mais ne se lit pas.
            cible = parse_qs(urlparse(self.path).query).get("cible", [None])[0]
            try:
                if cible is None:
                    courante = registre_disposition.obtenir()
                    propre, alerte = False, None
                else:
                    courante, propre, alerte = registre_disposition.obtenir_pour(cible)
                    # L'existence de la cible est une affaire de serveur :
                    # le module valide la forme, ici on résout.
                    if not self._cible_existe(cible):
                        self._json(400, {"erreur": (
                            f"Cible inconnue : « {cible} ». L'interface ne propose "
                            "que les chantiers en cours du coffre et les sessions ouvertes."
                        )})
                        return
            except module_disposition.CibleInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            except module_disposition.DispositionIllisible as exc:
                # Le chemin du fichier est une affaire de serveur : il va
                # dans le journal, jamais dans le message à l'utilisateur
                # (relecture #84, 5e passe, FAIBLE-1).
                print(f"disposition illisible : {exc.chemin} — {exc}", file=sys.stderr)
                self._json(500, {"erreur": str(exc)})
                return
            reponse = {
                **courante,
                "presets": module_disposition.Registre.presets(),
                "propre": propre,
            }
            if alerte:
                reponse["alerte"] = alerte
            self._json(200, reponse)
            return

        def _get_modeles_des_outils(self, chemin: str, morceaux: list[str]) -> None:
            outil = parse_qs(urlparse(self.path).query).get("outil", [""])[0]
            self._modeles_d_un_outil(outil)
            return

        def _get_agents_cli(self, chemin: str, morceaux: list[str]) -> None:
            # relu à chaque appel : un agent installé ou retiré pendant que
            # le service tourne doit se voir sans rien relancer (US-32)
            self._json(
                200,
                {"agents": [a.vers_dict() for a in agents_cli.detecter()]},
            )
            return

        def _get_appairage(self, chemin: str, morceaux: list[str]) -> None:
            url = f"http://{config.hote_public}:{config.port}/?token={config.jeton}"
            qr = segno.make(url)
            self._json(200, {"url": url, "qr_data_uri": qr.svg_data_uri(scale=4)})
            return

        def _get_terminal(self, chemin: str, morceaux: list[str]) -> None:
            # US-16 : le terminal de l'utilisateur sur la machine d'hébergement. Il n'est **jamais**
            # requis pour le reste, et l'interface ne l'annonce à aucun agent :
            # ce sont deux routes pour **lui**, pas une capacité ACP.
            courant = terminaux.courant
            self._json(
                200,
                {
                    "ouvert": courant is not None and courant.vivant,
                    "curseur": courant.curseur if courant is not None else 0,
                },
            )
            return

        def _get_sortie_terminal(self, chemin: str, morceaux: list[str]) -> None:
            # US-16 : la seconde des deux routes du terminal (voir _get_terminal).
            self._flux_du_terminal()
            return

        def _get_chantiers(self, chemin: str, morceaux: list[str]) -> None:
            # relu à chaque appel, jamais mis en cache : un carnet passé à
            # `clos` quitte la liste de lui-même, sans rien relancer (US-2).
            trouves = chantiers.lister_chantiers(config.chemin_coffre)
            self._json(
                200,
                {
                    "chantiers": [self._chantier_json(c) for c in trouves],
                    # celui sur lequel l'interface ouvre (US-1) — le carnet
                    # touché en dernier, ou rien s'il n'y a aucun chantier
                    "courant": trouves[0].carnet if trouves else None,
                },
            )
            return

        def _get_equipes(self, chemin: str, morceaux: list[str]) -> None:
            # relu à chaque appel, jamais mis en cache : une équipe écrite
            # « par le fil » apparaît de elle-même, sans rien relancer
            # (cadrage : « ce qu'un agent vient d'écrire se montre »).
            trouves = equipes.lister_equipes(config.chemin_coffre)
            self._json(
                200,
                {"equipes": [self._equipe_json(e) for e in trouves]},
            )
            return

        def _get_fournisseurs(self, chemin: str, morceaux: list[str]) -> None:
            try:
                liste = registre_fournisseurs.lister(*env_fournisseurs)
            except module_fournisseurs.FournisseursIllisibles as exc:
                self._json(500, {"erreur": str(exc)})
                return
            self._json(200, {"fournisseurs": liste, "avertissement": registre_fournisseurs.avertissement_droits()})
            return

        def _get_sessions(self, chemin: str, morceaux: list[str]) -> None:
            self._json(
                200,
                {
                    "sessions": [
                        {"id": s.id, "nom": s.nom, "agent": s.agent, "modele": s.modele,
                         "fournisseur": s.fournisseur, "cree": s.cree, "version": s.version,
                         "chantier": s.chantier}
                        for s in magasin.lister()
                    ]
                },
            )
            return

        def _get_session(self, chemin: str, morceaux: list[str]) -> None:
            session = magasin.obtenir(morceaux[1])
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            self._json(200, self._session_json(session))
            return

        def _get_flux_session(self, chemin: str, morceaux: list[str]) -> None:
            self._flux_sse(magasin, morceaux[1])
            return

        def _get_voix(self, chemin: str, morceaux: list[str]) -> None:
            # L'état des deux services, tel que l'écran doit le dire :
            # configuré ou non, sous quel nom, à quelle adresse. Il ne
            # sonde rien (voir voix.etat) — l'écran s'ouvre vite, et la
            # panne se dit au geste.
            self._json(200, voix.etat(config))
            return

        def _cible_existe(self, cible) -> bool:
            """Si une cible de copie propre (tranche D, US-53) désigne quelque
            chose de réel : un chantier en cours du coffre, ou une session
            ouverte. Le module `disposition` valide la **forme** de la cible ;
            l'**existence** se vérifie ici, où vivent le coffre et le magasin.
            """
            if not isinstance(cible, str):
                return False
            prefixe, _, reste = cible.partition(":")
            if prefixe == "chantier":
                return chantiers.resoudre(config.chemin_coffre, reste) is not None
            if prefixe == "session":
                # Un document illisible n'est pas une session : la cible
                # n'existe pas (relecture #85, F5). `lister` attrape les mêmes
                # exceptions pour la même raison.
                try:
                    return magasin.obtenir(reste) is not None
                except (OSError, ValueError, KeyError, TypeError):
                    return False
            return False

        def _chantier_json(self, chantier: chantiers.Chantier) -> dict:
            """Un chantier tel que l'interface le présente.

            `dossier` est **relatif à la racine du coffre** : c'est le dossier du
            **chantier**, celui dont on parle — **pas** celui dans lequel l'agent
            s'exécute, qui reste la racine du coffre (`_construire_fournisseur`).
            L'interface l'affiche pour dire de quoi il retourne ; aucun chemin
            absolu du serveur ne sort, et l'identifiant qui circule est le
            `carnet` — jamais un dossier.
            """
            return {
                "carnet": chantier.carnet,
                "nom": chantier.nom,
                "agent": chantier.agent,
                "dossier": os.path.relpath(chantier.dossier, config.chemin_coffre),
                "modifie_le": chantier.modifie_le,
            }

        def _equipe_json(self, equipe: equipes.Equipe) -> dict:
            """Une équipe telle que l'interface la présente.

            `chantier` est l'identifiant du **carnet** — le même que partout
            ailleurs (`POST /sessions`, `_chantier_json`) : l'interface n'a qu'une
            seule façon de nommer un chantier, et celui qui la lit n'a rien de
            nouveau à apprendre.

            Les agents sont dans **l'ordre du fichier** : c'est cet ordre qui
            décide qui parle en premier, et il n'existe nulle part ailleurs.
            """
            return {
                "nom": equipe.nom,
                "chantier": equipe.chantier,
                "fichier": equipe.fichier,
                "agents": [_agent_equipe_json(a) for a in equipe.agents],
            }

        def _session_json(self, session: Session) -> dict:
            """L'état d'une session tel que l'interface le reçoit — **une seule
            forme, pour tous les chemins qui en envoient une**.

            Pourquoi une fonction plutôt que `session.vers_dict()` semé dans les
            routes : la session ne sait pas ce que le **coffre** dit de ses agents,
            et c'est exactement ce que la phase 9 fait voir (« chaque agent de
            l'équipe est visible avec son état », US-19 : « un agent absent du
            coffre est nommé comme manquant »). Deux formes d'un même état, c'est
            une qui se corrige un jour et l'autre qui reste fausse.

            La présence est **relue du coffre à chaque appel**, jamais rangée dans
            la session : un agent retiré pendant que la session est ouverte doit
            apparaître manquant au rendu suivant, sans rien redémarrer — même règle
            que les chantiers et les équipes (« ce qu'un agent vient d'écrire se
            montre », et ici : ce qui disparaît du coffre se voit).
            """
            etat = session.vers_dict()
            etat["presence_agents"] = self._presence_des_agents(session)
            etat["usage_contexte"] = self._usage_du_contexte(session)
            etat["modele_local"] = modele_local(config, session.fournisseur)
            return etat

        def _usage_du_contexte(self, session: Session) -> dict:
            """Le contexte que la session porte, compté ici et **jamais rangé** dans la
            session : il est recalculé à chaque lecture, donc il ne peut pas mentir.

            Le corps de l'agent est relu du coffre, comme la présence : c'est le texte
            qui part vraiment comme message système à chaque tour. S'il ne se lit pas
            — agent retiré, fiche cassée, coffre absent — le compte vaut `None` plutôt
            que zéro : un zéro se lirait « contexte vide » et n'avertirait jamais.

            Le raisonnement n'est pas compté, et c'est voulu : il ne repart pas au
            modèle. Ce qui est compté, et pourquoi la session entière plutôt que le
            dernier envoi, est écrit dans `obsia_ui/contexte.py` — un seul endroit.
            """
            try:
                agent = vault.lire_agent(config.chemin_coffre, session.agent)
            except (vault.AgentIntrouvable, vault.FicheIllisible,
                    vault.CoffreIntrouvable):
                return contexte.usage(None, session.tours[session.debut_contexte:])
            # Ce qui part vraiment comme message système : pour un fournisseur
            # direct, la fiche **et** le contexte OBSIA compact (phase 18).
            if memoire.est_direct(session.fournisseur):
                corps = memoire.prompt_systeme(config.chemin_coffre, agent)
            else:
                corps = agent.corps
            # US-83 : la jauge compte ce qui part — depuis un contexte vierge.
            return contexte.usage(corps, session.tours[session.debut_contexte:])

        def _presence_des_agents(self, session: Session) -> dict:
            """Ce que le coffre dit **maintenant** de chaque agent que la session
            utilise : le sien d'abord, puis ceux de son équipe, dans l'ordre où ils
            travaillent.

            « present » ou « manquant », jamais rien d'autre : ce n'est pas un avis
            sur l'agent, c'est une réponse à une question qu'on peut reposer — le
            fichier de l'agent est-il là, oui ou non. Une équipe dont un agent n'est
            plus dans le coffre se voit donc **nommée**, au lieu de démarrer
            tronquée en silence.

            « manquant » veut dire « on ne peut pas compter sur lui », pas
            seulement « son fichier est absent ». `lire_agent` passe par
            `lister_agents`, qui lit **tout** le dossier : un seul fichier mal formé
            — frontmatter jamais refermé, champ `name` ou `description` absent —
            fait lever pour **tous** les noms, y compris ceux dont la fiche est
            intacte. C'est le bon verdict : aucun de ces agents ne recevrait un tour
            (`_demarrer_tour` refuse pareil), et une équipe ne doit pas se croire
            complète quand le coffre ne se lit plus.

            Et si le dossier des agents a disparu, c'est encore « manquant » : on ne
            peut pas compter sur eux davantage. Les trois pannes du coffre —
            `AgentIntrouvable`, `FicheIllisible`, `CoffreIntrouvable` — se lisent
            donc ici de la même façon, parce qu'elles veulent dire la même chose
            **pour l'écran**. Les autres chemins, eux, les distinguent : ils
            répondent 400 quand l'agent manque, 500 quand le coffre ne se lit pas,
            et les nomment quand ils savent quoi nommer.
            """
            noms = [session.agent]
            for a in (session.equipe or {}).get("agents", []):
                if a["agent"] not in noms:
                    noms.append(a["agent"])
            presence = {}
            for nom in noms:
                try:
                    vault.lire_agent(config.chemin_coffre, nom)
                    presence[nom] = "present"
                except (vault.AgentIntrouvable, vault.FicheIllisible,
                        vault.CoffreIntrouvable):
                    presence[nom] = "manquant"
            return presence

        def _flux_sse(self, magasin: MagasinDeSessions, id_session: str) -> None:
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")  # cf. AIo — traverse un proxy sans tampon
            self.end_headers()

            # snapshot immédiat : un appareil qui rejoint en cours de route
            # voit l'état déjà là, pas seulement les prochains morceaux (US-4).
            # Même projection que la lecture et le rappel : l'instantané d'un
            # appareil n'a pas à en dire moins que le reste (phase 9).
            self._envoyer_evenement(self._session_json(session))

            q = magasin.abonner(id_session)
            try:
                while True:
                    try:
                        evenement = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")  # garde la connexion vivante
                        self.wfile.flush()
                        continue
                    self._envoyer_evenement(evenement)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                magasin.desabonner(id_session, q)

        def _envoyer_evenement(self, contenu: dict) -> None:
            donnee = json.dumps(contenu, ensure_ascii=False)
            self.wfile.write(f"data: {donnee}\n\n".encode("utf-8"))
            self.wfile.flush()

        # --------------------------------------------------------- terminal

        def _ouvrir_terminal(self) -> None:
            """Ouvre le terminal, ou rend celui qui tourne déjà (US-16).

            Un seul par interface, et c'est le registre qui le tient : une page
            rechargée trois fois ne doit pas laisser trois shells sur la machine d'hébergement. Un
            second appel n'est donc pas une erreur — il dit seulement qu'il n'a
            rien créé.
            """
            try:
                courant, nouveau = terminaux.ouvrir()
            except OSError as exc:
                self._json(
                    500,
                    {"erreur": f"le terminal n'a pas pu s'ouvrir sur cette machine : {exc}"},
                )
                return
            self._json(
                201 if nouveau else 200,
                {
                    "ouvert": True,
                    "nouveau": nouveau,
                    "curseur": courant.curseur,
                    "vivant": courant.vivant,
                },
            )

        def _pilotage_du_terminal(self, quoi: str, corps: dict) -> None:
            """Frappe, taille, fermeture — les trois gestes de l'utilisateur.

            Chaque refus est nommé : pas de terminal ouvert (404), frappe qui
            n'est pas des octets en base64 (400), taille hors de ce qu'un pty
            encode (400), terminal qui n'accepte plus d'écriture parce qu'il est
            mort (409). Rien ne tombe en silence.

            La fermeture est le seul geste qui n'exige qu'un terminal *présent* :
            un shell déjà sorti de lui-même est exactement ce qu'on veut fermer.
            L'exiger vivant rendrait le bouton « Fermer » du tiroir inopérant
            après un `exit`, et le mort resterait dans le registre.
            """
            courant = terminaux.courant
            if courant is None:
                self._json(
                    404,
                    {"erreur": "aucun terminal ouvert : ouvrez-le avant de le piloter"},
                )
                return

            if quoi == "fermeture":
                self._json(200, {"ferme": terminaux.fermer()})
                return

            if not courant.vivant:
                self._json(
                    404,
                    {"erreur": "aucun terminal ouvert : ouvrez-le avant de le piloter"},
                )
                return

            if quoi == "frappe":
                brut = corps.get("octets")
                if not isinstance(brut, str):
                    self._json(
                        400,
                        {"erreur": "frappe sans octets : la page envoie ses frappes en base64"},
                    )
                    return
                try:
                    donnees = base64.b64decode(brut, validate=True)
                except (binascii.Error, ValueError):
                    self._json(400, {"erreur": "frappe illisible : base64 attendu"})
                    return
                if not donnees:
                    self._json(400, {"erreur": "frappe vide : rien n'a été envoyé au shell"})
                    return
                if len(donnees) > FRAPPE_MAX:
                    self._json(
                        400,
                        {
                            "erreur": (
                                f"frappe trop longue : {len(donnees)} octets, "
                                f"maximum {FRAPPE_MAX} par envoi"
                            )
                        },
                    )
                    return
                try:
                    courant.ecrire(donnees)
                except terminal.TerminalFerme as exc:
                    self._json(409, {"erreur": str(exc)})
                    return
                self._json(200, {"ecrit": len(donnees)})
                return

            lignes = corps.get("lignes")
            colonnes = corps.get("colonnes")
            # `isinstance(True, int)` est vrai : un booléen passerait pour une
            # taille. On l'écarte nommément, sinon `true` vaut 1 sans que
            # personne ne l'ait décidé.
            if (
                isinstance(lignes, bool)
                or isinstance(colonnes, bool)
                or not isinstance(lignes, int)
                or not isinstance(colonnes, int)
            ):
                self._json(
                    400,
                    {"erreur": "taille attendue : deux entiers, lignes et colonnes"},
                )
                return
            if not 1 <= lignes <= terminal.TAILLE_MAX or not 1 <= colonnes <= terminal.TAILLE_MAX:
                self._json(
                    400,
                    {
                        "erreur": (
                            f"taille hors bornes : chaque valeur va de 1 à "
                            f"{terminal.TAILLE_MAX} (un pty encode 16 bits), "
                            f"reçu {lignes} x {colonnes}"
                        )
                    },
                )
                return
            courant.redimensionner(lignes, colonnes)
            self._json(200, {"lignes": lignes, "colonnes": colonnes})

        def _flux_du_terminal(self) -> None:
            """Le flux de sortie du terminal, en SSE — le même sens unique que les sessions.

            L'aller se fait par `POST /terminal/frappe`, le retour par ici : c'est
            ce qui évite un WebSocket, et donc une dépendance, pour un besoin que
            le flux existant couvre. Le curseur `?depuis=` permet de reprendre
            après une coupure sans rediffuser l'écran depuis le début ; quand la
            reprise est trop tardive, l'événement le dit (`perdu`) au lieu de
            recoller un morceau de sortie au milieu.
            """
            demandes = parse_qs(urlparse(self.path).query, keep_blank_values=True)
            depuis_brut = demandes.get("depuis", [""])[0]
            try:
                depuis = int(depuis_brut) if depuis_brut else None
            except ValueError:
                self._json(400, {"erreur": f"curseur illisible : {depuis_brut!r}"})
                return
            if depuis is not None and depuis < 0:
                self._json(400, {"erreur": f"curseur négatif : {depuis}"})
                return

            courant = terminaux.courant
            if courant is None:
                self._json(404, {"erreur": "aucun terminal ouvert : ouvrez-le d'abord"})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            dernier_envoi = time.monotonic()
            try:
                while True:
                    sortie = courant.lire(depuis)
                    depuis = sortie.curseur
                    if sortie.octets or sortie.perdu:
                        self._envoyer_evenement(
                            {
                                "curseur": sortie.curseur,
                                "octets": base64.b64encode(sortie.octets).decode("ascii"),
                                "perdu": sortie.perdu,
                                "vivant": courant.vivant,
                            }
                        )
                        dernier_envoi = time.monotonic()
                    if not courant.vivant:
                        self._envoyer_evenement(
                            {
                                "curseur": depuis,
                                "octets": "",
                                "perdu": False,
                                "vivant": False,
                                "fin": True,
                                "code": courant.code_sortie,
                            }
                        )
                        return
                    if time.monotonic() - dernier_envoi > 15:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        dernier_envoi = time.monotonic()
                    time.sleep(0.05)
            except (BrokenPipeError, ConnectionResetError):
                # La page s'est fermée ou a rechargé : le shell continue de
                # tourner — il est à l'utilisateur, pas à l'onglet qui l'a ouvert.
                pass

        def do_POST(self):
            try:
                self._traiter_post()
            except Exception as exc:
                self._erreur_imprevue(exc)

        def _traiter_post(self):
            if not self._autorise():
                self._json(401, {"erreur": "jeton manquant ou invalide"})
                return

            chemin = urlparse(self.path).path
            morceaux = [p for p in chemin.split("/") if p]

            if morceaux == ["voix", "dictee"]:
                # **Avant** `_corps_json` : ce corps n'est pas du JSON, c'est un
                # son. Passer par le lecteur JSON le déclarerait illisible et
                # renverrait 400 sur une dictée parfaitement valide.
                self._dicter()
                return

            if morceaux and morceaux[0] == "terminal" and not config.terminal_actif:
                self._json(404, {"erreur": "le terminal est éteint sur ce serveur (OBSIA_UI_TERMINAL=1 l'allume)"})
                return

            corps = self._corps_json()

            # Le routage : une route exacte (`ROUTES_POST`), une action de
            # session (`SESSIONS_POST`), puis les routes à préfixe, dont un
            # segment varie.
            gestion = ROUTES_POST.get(tuple(morceaux))
            if gestion is None and len(morceaux) == 3 and morceaux[0] == "sessions":
                gestion = SESSIONS_POST.get(morceaux[2])
            if gestion is not None:
                getattr(self, gestion)(chemin, morceaux, corps)
                return

            if (
                len(morceaux) == 3
                and morceaux[0] == "mcp"
                and morceaux[2] in ("activation", "desactivation")
            ):
                self._post_activation_mcp(chemin, morceaux, corps)
                return

            if morceaux and morceaux[0] == "versions":
                self._post_versions(chemin, morceaux, corps)
                return

            if morceaux and morceaux[0] == "fournisseurs":
                self._post_fournisseurs(chemin, morceaux, corps)
                return

            if len(morceaux) == 2 and morceaux[0] == "mcp-interface":
                self._post_mcp_interface(chemin, morceaux, corps)
                return

            if len(morceaux) in (4, 5) and morceaux[0] == "sessions" and morceaux[2] == "sous-agent":
                self._post_sous_agent(chemin, morceaux, corps)
                return

            self._json(404, {"erreur": "route inconnue"})

        def _post_terminal(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._ouvrir_terminal()

        def _post_pilotage_terminal(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._pilotage_du_terminal(morceaux[1], corps)

        def _post_activation_mcp(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            # US-23 : activer ou désactiver **pour cette interface**. Aucune
            # de ces deux routes n'ouvre un fichier du coffre en écriture —
            # l'état va dans le dossier de données, et la fiche reste
            # intacte (critère 10).
            # Phase 21 (US-57) : l'activation pour toute l'interface n'existe
            # plus — on la dit partie, et où elle vit désormais.
            self._json(410, {"erreur": (
                "Les MCP ne s'activent plus pour toute l'interface : on les coche "
                "sur une version d'agent, au module Agents.")})

        def _post_sessions(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            # Une **équipe rappelée** (phase 8) range une session telle qu'elle
            # a été enregistrée : ses agents, leurs fournisseurs et modèles,
            # dans l'ordre, sur le chantier qu'elle vise. L'équipe **fait
            # foi** : ce qu'une requête proposerait en plus (`agent`,
            # `fournisseur`, `modele`, `chantier`) ne la corrige pas. Pour la
            # modifier, on corrige son fichier dans le coffre, puis on la
            # rappelle (DESIGN.md §12 : « Pour la modifier, on corrige le
            # fichier, puis on la rappelle. ») — rien ici ne le fait à votre
            # place.
            nom_equipe = corps.get("equipe")
            if nom_equipe is not None:
                # Un nom porté par deux fichiers ne se rappelle pas : on ne
                # choisit pas à la place de l'auteur du coffre. Rendre la
                # première par ordre alphabétique rappellerait **une équipe en
                # croyant en rappeler une autre**, en 201 et sans un mot —
                # l'erreur la plus coûteuse, parce qu'elle a l'air de marcher.
                try:
                    equipe = (
                        equipes.resoudre(config.chemin_coffre, nom_equipe)
                        if isinstance(nom_equipe, str)
                        else None
                    )
                except equipes.EquipeAmbigue as exc:
                    self._json(400, {"erreur": str(exc)})
                    return
                if equipe is None:
                    self._json(
                        400,
                        {
                            "erreur": (
                                f"Équipe inconnue : {nom_equipe!r}. L'interface "
                                "ne propose que les équipes du coffre."
                            )
                        },
                    )
                    return
                # Chaque agent de l'équipe doit exister dans le coffre, et
                # c'est **ici** qu'on s'en assure — pas au premier tour.
                # Les agents parlent chacun leur tour : un agent renommé ou
                # supprimé ne fait pas échouer le rappel, il fait mourir la
                # session **plus tard**, quand vient son tour — et sans
                # réponse HTTP, donc sans rien à montrer à l'écran. On refuse
                # d'emblée, en nommant le fautif : c'est une ligne du fichier
                # d'équipe qu'il faut corriger, et on dit laquelle.
                for a in equipe.agents:
                    if a.fournisseur == "ollama":
                        # US-80 : refusé ici, en nommant la ligne, plutôt qu'à
                        # chaque tour (relecture PR #98, BLOQUANT).
                        self._json(400, {"erreur": (
                            f"Équipe « {equipe.nom} » : la ligne de « {a.agent} » vise Ollama, qui n'est "
                            "plus pris en charge. Corrigez son fournisseur dans le fichier de l'équipe "
                            "(openai_compat ou acp).")})
                        return
                    try:
                        vault.lire_agent(config.chemin_coffre, a.agent)
                    except vault.AgentIntrouvable as exc:
                        self._json(400, {"erreur": f"Équipe « {equipe.nom} » : {exc}"})
                        return
                    except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                        # Le coffre ne se lit pas : ce n'est pas une faute de
                        # la requête (400), c'est une panne côté coffre (500)
                        # — et la réponse nomme le fichier à corriger.
                        self._json(500, {"erreur": f"Équipe « {equipe.nom} » : {exc}"})
                        return
                premier = equipe.agents[0]  # le fil s'ouvre sur le premier de l'ordre
                session = magasin.creer(
                    premier.agent,
                    premier.fournisseur,
                    premier.modele,
                    chantier=equipe.chantier,
                    # US-77 : le projet du chantier de l'équipe nomme aussi la
                    # conversation (relecture PR #97, FAIBLE 1).
                    projet=_projet_du_carnet(config.chemin_coffre, equipe.chantier),
                    equipe={
                        "nom": equipe.nom,
                        "agents": [_agent_equipe_json(a) for a in equipe.agents],
                    },
                )
                self._json(201, self._session_json(session))
                return

            # Une **version** d'agent (tranche E) apporte tout : l'agent de
            # base, l'outil et le modèle. Elle fait foi, comme une équipe.
            id_version = corps.get("version")
            # Un fil neuf sans rien de désigné s'ouvre sur la version par
            # défaut, si l'utilisateur en a choisi une (US-59).
            if id_version is None and not any(
                k in corps for k in ("agent", "chantier", "equipe", "fournisseur", "modele")
            ):
                id_version = registre_versions.defaut() or None
            if id_version is not None:
                version = registre_versions.obtenir(id_version) if isinstance(id_version, str) else None
                if version is None:
                    self._json(400, {"erreur": "Version d'agent inconnue : elle a peut-être été supprimée du panneau Agents."})
                    return
                try:
                    vault.lire_agent(config.chemin_coffre, version["agent"])
                except vault.AgentIntrouvable:
                    self._json(400, {"erreur": (
                        f"La version « {version['nom']} » est orpheline : l'agent « {version['agent']} » "
                        "n'est plus déclaré par le coffre. Elle reste au panneau Agents, où vous pouvez lui réaffecter un agent déclaré, ou la supprimer.")})
                    return
                except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                    self._json(500, {"erreur": str(exc)})
                    return
                # L'outil aussi peut avoir disparu — un fournisseur supprimé, un
                # pont désinstallé : refusé ici en le disant, plutôt qu'un 201
                # suivi d'un premier tour en échec (relecture de la PR #67).
                if not self._outil_valide(version["outil"]):
                    self._json(400, {"erreur": (
                        f"La version « {version['nom']} » vise un outil qui n'est plus disponible sur "
                        f"cette machine (« {version['outil']} »). Corrigez-la ou supprimez-la au panneau Agents.")})
                    return
                fournisseur, modele, modele_outil = module_versions.vers_session(version)
                session = magasin.creer(
                    version["agent"], fournisseur, modele,
                    version=version["nom"], modele_outil=modele_outil,
                    version_id=version["id"], niveau=version.get("niveau", "prudent"),
                )
                self._json(201, self._session_json(session))
                return

            # Le chantier, s'il est donné, apporte l'**agent** — lu dans le
            # carnet, donc sans qu'on ait à le nommer (US-3). Il est
            # identifié par son carnet, pris dans la liste servie par
            # /chantiers : ce qui n'est pas un chantier du coffre ne résout
            # rien.
            #
            # Le dossier de travail, lui, ne se déduit **pas** du chantier :
            # il reste la racine du coffre, où vit le cerveau de l'agent
            # (cf. `_construire_fournisseur`). Rien, dans une requête, ne le
            # désigne — et l'US-4 porte sur le geste de l'utilisateur, pas sur
            # la portée du dossier.
            identifiant = corps.get("chantier")
            chantier = None
            if identifiant is not None:
                if isinstance(identifiant, str):
                    chantier = chantiers.resoudre(config.chemin_coffre, identifiant)
                if chantier is None:
                    self._json(
                        400,
                        {
                            "erreur": (
                                f"Chantier inconnu : {identifiant!r}. L'interface "
                                "ne propose que les chantiers en cours du coffre."
                            )
                        },
                    )
                    return
            agent = corps.get("agent") or (chantier.agent if chantier else "assistant")
            # US-72 (phase 24, tranche E6) : le fournisseur par défaut à la
            # création d'une session sans version est openai_compat (llama-swap
            # en local), pas ollama. Ce défaut ne s'applique que quand aucune
            # version par défaut n'a été choisie (US-59) : une version par
            # défaut reste prioritaire, c'est un choix explicite de
            # l'utilisateur. `or` plutôt que `.get(clé, défaut)` : un client
            # qui envoie explicitement `"fournisseur": null` retombe sur le
            # défaut au lieu de créer une session au fournisseur nul.
            fournisseur = corps.get("fournisseur") or "openai_compat"
            # Plus de modèle écrit en dur (phase 18) : vide, il sera le
            # premier que le serveur annonce, cherché au premier tour —
            # créer une session ne dépend pas d'un serveur qui répond.
            modele = (corps.get("modele") or "").strip()
            if fournisseur == "ollama":
                # US-80 (phase 27) : plus de session neuve sur Ollama.
                self._json(400, {"erreur": "Ollama n'est plus pris en charge : choisissez opencode (ACP) ou l'API compatible OpenAI (llama-swap)."})
                return
            if fournisseur == "acp" and not modele:
                # Pour ACP, le « modèle » est le nom de l'agent à lancer : sans
                # lui, il n'y a rien à lancer (relecture de la PR #57, n°2).
                self._json(400, {"erreur": "Un agent en ligne de commande se lance par son nom : choisissez-le dans la liste (claude, vibe, opencode…)."})
                return
            try:
                vault.lire_agent(config.chemin_coffre, agent)
            except vault.AgentIntrouvable as exc:
                self._json(400, {"erreur": str(exc)})
                return
            except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                self._json(500, {"erreur": str(exc)})
                return
            # US-81 (phase 27) : une conversation de chantier, sans rien de
            # désigné, part sur une version de l'agent du carnet — la version
            # par défaut si elle est de cet agent, sinon la première de cet
            # agent dont l'outil est disponible. Sans version, elle part comme
            # avant, et la page le dit.
            version = None
            if chantier and not any(k in corps for k in ("agent", "fournisseur", "modele")):
                version = self._version_pour_agent(agent)
            if version is not None:
                fournisseur, modele, modele_outil = module_versions.vers_session(version)
                session = magasin.creer(
                    agent, fournisseur, modele,
                    chantier=chantier.carnet, projet=chantier.nom,
                    version=version["nom"], modele_outil=modele_outil, version_id=version["id"],
                    niveau=version.get("niveau", "prudent"),
                )
            else:
                session = magasin.creer(
                    agent,
                    fournisseur,
                    modele,
                    chantier=chantier.carnet if chantier else "",
                    projet=chantier.nom if chantier else "",
                )
            self._json(201, self._session_json(session))

        def _post_tours(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._demarrer_tour(morceaux[1], corps.get("instruction", ""))

        def _post_ecoute(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._lire(corps.get("texte", ""))

        def _post_permission(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._decider_permission(morceaux[1], corps=corps)

        def _post_version(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._changer_version(morceaux[1], corps)

        def _post_arret(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._arreter_tour(morceaux[1])

        def _post_reinitialisation(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._reinitialiser(morceaux[1])

        def _post_versions(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            try:
                self._versions(morceaux[1:], corps)
            except module_versions.VersionsIllisibles as exc:
                self._json(500, {"erreur": str(exc)})

        def _post_disposition(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            # Enregistrer la disposition (tranche C2, US-52) — dans
            # `disposition.json`, au dossier de données, jamais dans le
            # coffre (critère 16). Tranche D (US-53) : avec une `cible`
            # (`chantier:<carnet>` ou `session:<id>`), enregistre la **copie
            # propre** de la cible ; sans, enregistre le défaut global.
            cible = (corps or {}).get("cible")
            try:
                if cible is None:
                    enregistree = registre_disposition.enregistrer(corps)
                else:
                    # La forme d'abord (le module la valide), l'existence
                    # ensuite (ici, où vivent le coffre et le magasin).
                    module_disposition.valider_cible(cible)
                    if not self._cible_existe(cible):
                        self._json(400, {"erreur": (
                            f"Cible inconnue : « {cible} ». L'interface ne propose "
                            "que les chantiers en cours du coffre et les sessions ouvertes."
                        )})
                        return
                    enregistree = registre_disposition.enregistrer_pour(cible, corps)
            except module_disposition.CibleInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            except module_disposition.DispositionInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            except module_disposition.DispositionIllisible as exc:
                # Même règle qu'au GET : le chemin va dans le journal,
                # pas dans le message (relecture #84, 5e passe, FAIBLE-1).
                print(f"disposition illisible : {exc.chemin} — {exc}", file=sys.stderr)
                self._json(500, {"erreur": str(exc)})
                return
            self._json(200, enregistree)

        def _post_disposition_defaut(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            # « Revenir à la disposition par défaut » (tranche D, US-53) :
            # efface la copie propre de la cible. Une cible sans copie est
            # refusée (404) — effacer deux fois n'est pas effacer une fois.
            cible = (corps or {}).get("cible")
            try:
                module_disposition.valider_cible(cible)
                if not self._cible_existe(cible):
                    self._json(400, {"erreur": (
                        f"Cible inconnue : « {cible} ». L'interface ne propose "
                        "que les chantiers en cours du coffre et les sessions ouvertes."
                    )})
                    return
                registre_disposition.effacer_pour(cible)
            except module_disposition.CibleInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            except module_disposition.CibleSansCopie as exc:
                self._json(404, {"erreur": str(exc)})
                return
            except module_disposition.DispositionIllisible as exc:
                print(f"disposition illisible : {exc.chemin} — {exc}", file=sys.stderr)
                self._json(500, {"erreur": str(exc)})
                return
            self._json(200, {"effacee": cible})

        def _post_fournisseurs(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._fournisseurs(morceaux[1:], corps)

        def _post_niveau(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._regler_niveau(morceaux[1], corps)

        def _post_nom(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._renommer(morceaux[1], corps)

        def _post_suppression(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            pupitre.arreter_session(morceaux[1])
            self._supprimer(morceaux[1])

        def _post_mcp_interface(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            self._mcp_interface(morceaux[1], corps)

        def _post_sous_agent(self, chemin: str, morceaux: list[str], corps: dict) -> None:
            try:
                if len(morceaux) == 5 and morceaux[4] == "arret":
                    pupitre.arreter(morceaux[1], morceaux[3])
                elif len(morceaux) == 4 and corps.get("decision") in ("valider", "refuser"):
                    version = corps.get("version")
                    pupitre.decider(morceaux[1], morceaux[3], corps["decision"],
                                    version if isinstance(version, str) and version else None)
                else:
                    self._json(400, {"erreur": "décision attendue : « valider » ou « refuser »"})
                    return
            except ValueError as exc:
                self._json(409, {"erreur": str(exc)})
                return
            self._json(200, {"ok": True})


        def _mcp_interface(self, cle: str, corps: dict) -> None:
            """Le serveur MCP de l'interface (phase 22, B1) : un seul outil,
            `proposer_sous_agent`. Le jeton est déjà vérifié ; la clé dit la
            conversation."""
            identifiant = corps.get("id")
            if identifiant is None:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            id_session = pupitre.session_de(cle)
            session = magasin.obtenir(id_session) if id_session else None
            if session is None:
                self._json(200, sous_agents.erreur_mcp(identifiant, -32001, "conversation inconnue de l'interface"))
                return
            methode = corps.get("method")
            if methode == "initialize":
                params = corps.get("params") or {}
                self._json(200, sous_agents.reponse_mcp(identifiant, {
                    "protocolVersion": params.get("protocolVersion", "2025-03-26"),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "obsia-ui", "version": "1"},
                }))
                return
            if methode == "tools/list":
                self._json(200, sous_agents.reponse_mcp(identifiant, {"tools": [{
                    "name": sous_agents.NOM_FONCTION,
                    "description": sous_agents.DESCRIPTION_OUTIL,
                    "inputSchema": sous_agents.SCHEMA,
                }]}))
                return
            if methode == "ping":
                self._json(200, sous_agents.reponse_mcp(identifiant, {}))
                return
            if methode != "tools/call":
                self._json(200, sous_agents.erreur_mcp(identifiant, -32601, f"« {methode} » n'est pas servie"))
                return
            params = corps.get("params") or {}
            if params.get("name") != sous_agents.NOM_FONCTION:
                self._json(200, sous_agents.erreur_mcp(identifiant, -32602, "outil inconnu"))
                return
            texte, erreur = self._appel_sous_agent(session, params.get("arguments") or {})
            self._json(200, sous_agents.reponse_mcp(identifiant, sous_agents.texte_mcp(texte, erreur)))

        def _appel_sous_agent(self, session, arguments: dict) -> tuple[str, bool]:
            tache = arguments.get("tache")
            if not isinstance(tache, str) or not tache.strip():
                return "« tache » est obligatoire : elle doit dire tout ce que le sous-agent doit faire.", True
            chemins = arguments.get("chemins")
            absolus, faute = sous_agents.chemins_valides(config.chemin_coffre, chemins)
            if faute:
                return faute, True
            tour = next((t for t in reversed(session.tours)
                         if not t.termine and t.agent in ("", session.agent)), None)
            if tour is None:
                return "aucun tour en cours dans cette conversation.", True
            # Relecture #82, R2 (deuxième passe) : lire `tour.sous_agent` puis
            # le poser étaient deux gestes séparés — deux appels simultanés
            # (un `Promise.all` dans `execute`) lisaient tous deux « rien en
            # cours » avant que l'un ait publié, et passaient tous les deux.
            # `reserver_sous_agent` fait les deux sous le même verrou.
            if not magasin.reserver_sous_agent(tour):
                return "une proposition de sous-agent est déjà en cours pour ce tour : tranche-la avant d'en proposer une autre.", True

            # Relecture #82, C2 : la réservation qui précède n'avait aucun
            # chemin de libération — une exception entre elle et la carte
            # publiée (p. ex. `data/versions.json` illisible) laissait
            # `tour.sous_agent` bloqué sur « en_file » pour toujours : plus
            # aucune proposition n'était possible sur ce tour, sans carte à
            # trancher pour s'en sortir.
            try:
                # Relecture #82, R3 (deuxième passe) : un calcul depuis
                # `permission: elevated` a été essayé et retiré — le noyau
                # réserve `elevated` à « touche un système externe », pas à
                # « écrit » : la fiche `obsidian`, en `normal`, écrit et
                # supprime sans limite ; `searxng`, en `elevated`, ne fait que
                # lire. Rien dans les fiches MCP ne dit aujourd'hui si un
                # serveur écrit — la carte ne l'invente pas, elle liste les
                # MCP et le dit sans détour.
                versions = []
                for v in registre_versions.lister():
                    ok, raison = sous_agents.lancable(v)
                    mcp_coches = [m for m in v.get("mcp", []) if m != sous_agents.NOM_OUTIL_MCP]
                    versions.append({
                        "id": v["id"], "nom": v["nom"], "agent": v["agent"], "outil": v["outil"],
                        "mcp": mcp_coches,
                        "ecrire": v.get("ecrire") is True,
                        "lancable": ok, "raison": raison,
                    })
            except Exception:
                magasin.liberer_sous_agent(tour)
                raise
            demandee = arguments.get("version")
            proposee = next((v for v in versions if demandee in (v["nom"], v["id"])), None)
            carte = {
                "appelant": session.agent,
                "tache": tache.strip(),
                "chemins": list(chemins or []),
                "version_id": proposee["id"] if proposee else "",
                "versions": versions,
            }

            def lancer(dossier: str, version_id: str):
                version = registre_versions.obtenir(version_id) if version_id else None
                if version is None:
                    raise ValueError("aucune version choisie sur la carte")
                ok, raison = sous_agents.lancable(version)
                if not ok:
                    raise ValueError(raison)
                fiche = vault.lire_agent(config.chemin_coffre, version["agent"]).corps
                _, nom_cli, modele_outil = module_versions.vers_session(version)
                valides, _ = _mcp_de_version(config, version)
                serveurs = mcp.configurer([s for s in valides if s.nom != sous_agents.NOM_OUTIL_MCP])
                coffre_reel = os.path.realpath(config.chemin_coffre)
                ecrire = version.get("ecrire") is True

                def dans_le_coffre(demande: dict) -> bool:
                    lus = permissions.chemins_demandes(demande)
                    return bool(lus) and all(
                        os.path.realpath(c) == coffre_reel or os.path.realpath(c).startswith(coffre_reel + os.sep)
                        for c in lus)

                def lecture_seule(demande: dict) -> bool:
                    # Une barrière de plus, jamais comptée seule (B0) : on
                    # n'accorde que lire, et seulement dans le coffre.
                    outil = demande.get("toolCall") if isinstance(demande.get("toolCall"), dict) else {}
                    return outil.get("kind") in sous_agents.GENRES_DE_LECTURE and dans_le_coffre(demande)

                def lecture_ecriture(demande: dict) -> bool:
                    # Tranche B2 : la version porte `ecrire`. Le rappel accorde
                    # lire **et** écrire, dans le coffre — mais mesuré en B0,
                    # opencode ne demande jamais pour écrire : avec `write`/
                    # `edit` à `allow`, ce rappel ne borne pas l'écriture, il
                    # ne filtre que les demandes que l'agent pose quand même.
                    # La vraie règle est le contrat chargé (`AGENTS.md`) ;
                    # `shell` reste à `deny` par la barrière.
                    outil = demande.get("toolCall") if isinstance(demande.get("toolCall"), dict) else {}
                    return outil.get("kind") in sous_agents.GENRES_DE_LECTURE + sous_agents.GENRES_D_ECRITURE \
                        and dans_le_coffre(demande)

                environnement = mcp_propres.coupure(nom_cli, config.chemin_coffre)
                if not ecrire:
                    # La barrière `write`/`edit`/`shell` à `deny` reste la
                    # barrière mesurée en B0 — et la seule qui compte.
                    environnement = sous_agents.barriere_opencode(environnement)
                else:
                    # Droit d'écrire : `write`/`edit` passent, **`shell` reste
                    # à `deny`** — la barrière mesurée en B0 ne se lève pas.
                    environnement = sous_agents.barriere_ecriture_opencode(environnement)
                    # Avec le droit d'écrire, le sous-agent charge le contrat
                    # du coffre : il écrit **dans ses règles**, pas à côté.
                    # C'est `AGENTS.md` qu'opencode charge (mesuré en B0) —
                    # `CLAUDE.md` n'est qu'un pointeur `@OBSIA/CLAUDE.md`, une
                    # syntaxe Claude Code qu'opencode ne résout pas. Sans contrat,
                    # pas de droit d'écrire : le sous-agent ne part pas plutôt
                    # que d'écrire sans règle.
                    contrat = os.path.join(coffre_reel, "AGENTS.md")
                    if not os.path.isfile(contrat):
                        raise FileNotFoundError(
                            "le coffre n'a pas de AGENTS.md : un sous-agent avec le "
                            "droit d'écrire ne part pas sans le contrat du coffre")
                    shutil.copyfile(contrat, os.path.join(dossier, "AGENTS.md"))

                fournisseur_sous = AcpProvider(
                    nom_cli,
                    dossier_travail=dossier,
                    demander_permission=lecture_ecriture if ecrire else lecture_seule,
                    serveurs_mcp=serveurs,
                    modele_outil=modele_outil,
                    environnement=environnement,
                    effort=version.get("effort", "normal"),
                )
                prompt, instruction = sous_agents.consigne(
                    fiche, session.agent, tache.strip(), absolus, config.chemin_coffre, ecrire)
                return fournisseur_sous, prompt, instruction

            texte = pupitre.proposer(
                session.id, lambda c: magasin.poser_sous_agent(session, tour, c), carte, lancer)
            return texte, False

        def _dicter(self) -> None:
            """Un fichier audio entre, du texte sort (US-28, phase 16).

            Le corps est **brut** : un son, pas du JSON. Le nom du fichier
            arrive dans `X-Nom-Fichier`, son type dans `Content-Type` — le
            service de reconnaissance vocale s'en sert pour décoder, et sans
            type il refuserait.

            Trois échecs, trois codes, et **jamais** un tour perdu : le message
            déjà tapé reste dans la zone de l'écran, c'est l'appel qui échoue,
            pas la saisie.
            """
            try:
                contenu = self._corps_brut(voix.TAILLE_MAX)
            except CorpsInvalide as exc:
                self._json(400, {"erreur": str(exc)})
                return
            nom_fichier = self.headers.get("X-Nom-Fichier", "dictee.webm")
            type_mime = self.headers.get("Content-Type", "application/octet-stream")
            try:
                texte = voix.transcrire(config, contenu, nom_fichier, type_mime)
            except voix.ServiceVocalInjoignable as exc:
                # 503 : le service manque, pas la demande. L'écran lit `service`
                # pour dire **lequel** et ne perd pas la zone de message.
                self._json(
                    503,
                    {"erreur": str(exc), "service": exc.nom, "adresse": exc.service},
                )
                return
            except voix.DicteeVide as exc:
                self._json(422, {"erreur": str(exc), "service": voix.NOM_DICTEE})
                return
            except voix.ReponseInattendue as exc:
                self._json(502, {"erreur": str(exc), "service": voix.NOM_DICTEE})
                return
            self._json(200, {"texte": texte})

        def _lire(self, texte: str) -> None:
            """Un texte entre, un son sort (US-29, phase 16).

            La réponse n'est **pas** du JSON : ce sont les octets du service de
            synthèse, tels quels, avec leur type. L'écran en fait une source
            d'audio et la joue ; il ne décode rien, il ne stocke rien.
            """
            # Un texte vide est une **faute du client**, pas du service : il n'a
            # rien demandé à lire. `voix.synthetiser` le refuse aussi (défense en
            # profondeur), mais il le refuserait en `ReponseInattendue` — un 502
            # qui accuserait le service d'un vide qu'il n'a pas causé.
            if not (texte or "").strip():
                self._json(400, {"erreur": "rien à lire : le texte est vide"})
                return
            try:
                audio, type_audio = voix.synthetiser(config, texte)
            except voix.ServiceVocalInjoignable as exc:
                self._json(
                    503,
                    {"erreur": str(exc), "service": exc.nom, "adresse": exc.service},
                )
                return
            except voix.ReponseInattendue as exc:
                self._json(502, {"erreur": str(exc), "service": voix.NOM_ECOUTE})
                return
            self._octets(200, audio, type_audio)

        def _version_pour_agent(self, agent: str) -> dict | None:
            """La version de départ d'une conversation de l'agent `agent`
            (US-81) : la version par défaut si elle est de cet agent, sinon la
            première de cet agent **dans l'ordre de création** (celui du
            registre) ; seules comptent celles dont l'outil est disponible sur
            cette machine."""
            candidates = [v for v in registre_versions.lister()
                          if v["agent"] == agent and self._outil_valide(v["outil"])]
            defaut = registre_versions.defaut()
            return next((v for v in candidates if v["id"] == defaut), None) or (candidates[0] if candidates else None)

        def _changer_version(self, id_session: str, corps: dict) -> None:
            """Change la version d'une conversation ouverte (US-78, phase 27),
            parmi celles **du même agent**, tous outils confondus (US-82 : la
            règle « même outil » d'US-78 ne laissait rien à choisir). Le fil
            reste ; ce que la nouvelle version en reçoit, c'est `reprise` qui le
            décide (US-83)."""
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            if session.equipe:
                self._json(400, {"erreur": "Une équipe rappelée garde sa composition : sa version ne se change pas ici."})
                return
            identifiant = (corps or {}).get("version")
            version = registre_versions.obtenir(identifiant) if isinstance(identifiant, str) else None
            if version is None:
                self._json(400, {"erreur": "Version d'agent inconnue : elle a peut-être été supprimée du panneau Agents."})
                return
            if version["agent"] != session.agent:
                self._json(400, {"erreur": (
                    f"La version « {version['nom']} » est celle de l'agent « {version['agent']} », pas de "
                    f"« {session.agent} » : ouvrez une nouvelle conversation pour changer d'agent.")})
                return
            if not self._outil_valide(version["outil"]):
                self._json(400, {"erreur": (
                    f"La version « {version['nom']} » vise un outil qui n'est plus disponible sur "
                    f"cette machine (« {version['outil']} »).")})
                return
            reprise = (corps or {}).get("reprise", "vierge")
            if reprise not in ("vierge", "continuer"):
                self._json(400, {"erreur": "« reprise » vaut « vierge » ou « continuer »."})
                return
            fournisseur, modele, modele_outil = module_versions.vers_session(version)
            try:
                magasin.changer_version(session, version, fournisseur, modele, modele_outil, reprise=reprise)
            except FilOccupe as exc:
                self._json(409, {"erreur": str(exc)})
                return
            if reprise == "vierge" and session.tours:
                # Même un pont dont le réglage ne change pas repart à neuf. Sans
                # fil, rien n'a existé : pas d'avis « session neuve » (FAIBLE 6).
                reserve.oublier(id_session, raison="un contexte vierge a été demandé au changement de version")
            elif reprise == "continuer" and fournisseur == "acp":
                # Le pont repart toujours, pour recevoir la transcription : un pont
                # encore vivant n'aurait pas vu les tours d'une autre version
                # (relecture PR #101, FAIBLE 1). L'avis de reprise tient lieu
                # d'avis de session neuve.
                reserve.oublier(id_session)
            self._json(200, self._session_json(session))

        def _arreter_tour(self, id_session: str) -> None:
            """Phase 29 (US-86) : arrête les tours en cours de la conversation.

            ACP : `session/cancel`, et le pont rend `cancelled` (mesuré sur les
            trois ponts) ; direct : la connexion coupée. Une permission en
            attente est refusée. Si un pont ignore l'annulation, il est fermé au
            bout de `DELAI_ARRET` s : un arrêt qui n'arrête pas n'en est pas un.
            """
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "conversation inconnue"})
                return
            with verrou_arretables:
                entrees = list(arretables.get(id_session, []))
            if not entrees:
                self._json(409, {"erreur": "Aucun tour en cours dans cette conversation : rien à arrêter."})
                return
            for entree in entrees:
                entree["arret"].set()
                fournisseur_obj = entree.get("fournisseur")
                if fournisseur_obj is not None:
                    fournisseur_obj.annuler()

                    def forcer(entree=entree, fournisseur_obj=fournisseur_obj):
                        # Sous le verrou : le tour ne peut pas rendre son pont
                        # (et un tour suivant le reprendre) entre le constat et
                        # la fermeture. Une permission demandée après le premier
                        # balayage est refusée ici aussi.
                        with verrou_arretables:
                            if entree in arretables.get(id_session, []):
                                magasin.refuser_permissions(id_session)
                                if hasattr(fournisseur_obj, "fermer"):
                                    fournisseur_obj.fermer()

                    minuterie = threading.Timer(DELAI_ARRET, forcer)
                    minuterie.daemon = True
                    minuterie.start()
            magasin.refuser_permissions(id_session)
            self._json(200, {"arretes": len(entrees)})

        def _reinitialiser(self, id_session: str) -> None:
            """Vide le fil **sans** fermer la session (US-27, phase 12, critère 11).

            Ce que ça ne touche pas compte autant que ce que ça touche : la session,
            son agent, son chantier et ses droits restent — même entrée du magasin,
            même identifiant — et le tour suivant part de là comme avant. Seul `tours`
            repart à vide, et avec lui ce que la jauge comptait.

            Le refus (409) quand un tour tourne n'est pas une timidité : vider le fil
            sous une réponse en train de s'écrire la perdrait sans un mot (cf.
            `session.FilOccupe`). L'écran lit la raison dans `erreur` et l'affiche.
            """
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            try:
                retires = magasin.reinitialiser(session)
            except FilOccupe as exc:
                self._json(409, {"erreur": str(exc)})
                return
            # Phase 23 : repartir à zéro vide aussi la session de l'agent —
            # sinon il garderait en tête ce que l'écran vient d'effacer.
            reserve.oublier(id_session, raison="la conversation a été remise à zéro")
            self._json(200, {"tours_retires": retires})

        def _fournisseurs(self, suite: list[str], corps: dict) -> None:
            """Enregistrer, éprouver, effacer la clé, supprimer (tranche D).
            Aucune réponse ne porte la clé : seulement son état (`public`)."""
            try:
                self._fournisseurs_geste(suite, corps)
            except module_fournisseurs.FournisseursIllisibles as exc:
                self._json(500, {"erreur": str(exc)})

        def _fournisseurs_geste(self, suite: list[str], corps: dict) -> None:
            env = env_fournisseurs
            if not suite:
                try:
                    cree = registre_fournisseurs.enregistrer(corps.get("nom"), corps.get("adresse"), corps.get("cle"))
                except module_fournisseurs.FournisseurInvalide as exc:
                    self._json(400, {"erreur": str(exc)})
                    return
                self._json(201, registre_fournisseurs.public(cree, *env))
                return
            if len(suite) != 2:
                self._json(404, {"erreur": "route inconnue"})
                return
            identifiant, geste = suite
            if geste == "suppression":
                if registre_fournisseurs.supprimer(identifiant):
                    self._json(200, {"supprime": identifiant})
                else:
                    self._json(404, {"erreur": "fournisseur introuvable"})
                return
            if geste == "effacement-cle":
                efface = registre_fournisseurs.effacer_cle(identifiant)
                if efface is None:
                    self._json(404, {"erreur": "fournisseur introuvable"})
                else:
                    self._json(200, registre_fournisseurs.public(efface, *env))
                return
            if geste == "epreuve":
                enregistre = registre_fournisseurs.obtenir(identifiant)
                if enregistre is None:
                    self._json(404, {"erreur": "fournisseur introuvable"})
                    return
                try:
                    modeles = _construire_fournisseur(config, module_fournisseurs.PREFIXE + identifiant, "").modeles()
                except (FournisseurInjoignable, FournisseurMalConfigure) as exc:
                    self._json(200, {"repond": False, "erreur": f"« {enregistre['nom']} » : {exc}"})
                    return
                self._json(200, {"repond": True, "modeles": modeles})
                return
            self._json(404, {"erreur": "route inconnue"})

        def _outil_valide(self, outil: object) -> str:
            """L'outil s'il est connu de cette machine, sinon la chaîne vide."""
            if not isinstance(outil, str):
                return ""
            return outil if any(o["id"] == outil for o in outils_connus()) else ""

        def _modeles_d_un_outil(self, outil: str) -> None:
            """Les modèles que **l'outil** annonce (tranche E) — jamais une liste
            écrite dans le dépôt. Un pont ACP est sondé par sa poignée de main,
            sans prompt ; un fournisseur direct, par sa liste de modèles."""
            if not self._outil_valide(outil):
                self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {outil} »."})
                return
            fournisseur, nom_agent, _ = module_versions.vers_session({"outil": outil, "modele": ""})
            try:
                if fournisseur == "acp":
                    sonde = _construire_fournisseur(config, "acp", nom_agent).sonder_modeles()
                else:
                    annonces = _construire_fournisseur(config, fournisseur, "").modeles()
                    sonde = {"expose": bool(annonces), "modeles": annonces, "defaut": annonces[0] if annonces else ""}
            except (FournisseurInjoignable, FournisseurMalConfigure) as exc:
                self._json(200, {"repond": False, "erreur": str(exc), "expose": False, "modeles": []})
                return
            if not sonde["expose"]:
                sonde["message"] = "Cet outil n'expose aucun choix de modèle : saisissez-en un à la main, ou laissez vide pour son défaut."
            self._json(200, {"repond": True, **sonde})

        def _version_json(self, v: dict, declares: list[str]) -> dict:
            """Une version telle que le module Agents la montre (phase 21) :
            ce qu'elle propose, ce qui est grisé et pourquoi, ce qui est tombé.
            Les disparitions constatées ici sont **rangées** : la coche s'efface
            et l'avis reste, jusqu'à ce que l'utilisateur recoche."""
            orpheline = v["agent"] not in declares
            acp = v["outil"].startswith(module_versions.PREFIXE_ACP)
            proposes = []
            if acp and not orpheline:
                _, disparus = _mcp_de_version(config, v)
                if disparus:
                    registre_versions.noter_disparus(v["id"], disparus)
                    v = registre_versions.obtenir(v["id"]) or v
                serveurs = {s.nom: s for s in mcp.lister(config.chemin_coffre, config.dossier_donnees)}
                for nom in vault.lire_agent(config.chemin_coffre, v["agent"]).mcp:
                    s = serveurs.get(nom)
                    proposes.append({
                        "nom": nom,
                        "configurable": bool(s and s.configurable),
                        "raison": "" if s and s.configurable else (
                            f"aucune entrée dans {mcp.GABARIT}" if s else f"aucune fiche dans {mcp.DOSSIER_FICHES}/"),
                    })
            agent_cli = v["outil"][len(module_versions.PREFIXE_ACP):] if acp else ""
            # Un outil disparu (Ollama retiré, pont désinstallé) : la version ne
            # peut plus tourner, et le panneau le dit (relecture PR #98).
            outil_disparu = not self._outil_valide(v["outil"])
            niveaux = module_efforts.niveaux(v["outil"], agent_cli, v.get("modele", ""), efforts_exposes)
            if outil_disparu:
                raison = "l'outil de cette version n'est plus disponible"
                niveaux = {n: ({"possible": True, "raison": ""} if n == "normal" else {"possible": False, "raison": raison})
                           for n in ("aucun", "faible", "normal", "eleve")}
            return {
                **v,
                "orpheline": orpheline,
                "outil_disparu": outil_disparu,
                "mcp_proposes": proposes,
                "mcp_grise": "" if acp else MCP_GRISE_DIRECT,
                "mcp_avertissement": mcp_propres.avertissement(agent_cli) if acp else "",
                "effort_niveaux": niveaux,
            }

        def _regler_effort(self, identifiant: str, effort) -> None:
            """L'effort d'une version (US-58), refusé au réglage s'il ne peut
            pas être tenu — jamais un réglage qui ne fait rien en silence."""
            version = registre_versions.obtenir(identifiant)
            if version is None:
                self._json(404, {"erreur": "version introuvable"})
                return
            if effort not in module_efforts.NIVEAUX:
                self._json(400, {"erreur": "L'effort se règle sur aucun, faible, normal ou élevé."})
                return
            acp = version["outil"].startswith(module_versions.PREFIXE_ACP)
            agent_cli = version["outil"][len(module_versions.PREFIXE_ACP):] if acp else ""
            niveau = module_efforts.niveaux(version["outil"], agent_cli, version.get("modele", ""), efforts_exposes)[effort]
            if not niveau["possible"]:
                self._json(400, {"erreur": f"Effort impossible sur cette version : {niveau['raison']}."})
                return
            self._json(200, registre_versions.regler_effort(identifiant, effort))

        def _regler_mcp(self, identifiant: str, noms) -> None:
            """Cocher les MCP d'une version (US-56). Le refus a lieu **ici**, à
            la coche, en nommant ce qui manque — jamais en pleine conversation."""
            version = registre_versions.obtenir(identifiant)
            if version is None:
                self._json(404, {"erreur": "version introuvable"})
                return
            if not isinstance(noms, list) or not all(isinstance(n, str) for n in noms):
                self._json(400, {"erreur": "Les MCP d'une version s'envoient en liste de noms."})
                return
            if not version["outil"].startswith(module_versions.PREFIXE_ACP):
                self._json(400, {"erreur": MCP_GRISE_DIRECT})
                return
            try:
                declares = vault.lire_agent(config.chemin_coffre, version["agent"]).mcp
                serveurs = {s.nom: s for s in mcp.lister(config.chemin_coffre, config.dossier_donnees)}
            except vault.AgentIntrouvable:
                self._json(400, {"erreur": f"La version est orpheline : l'agent « {version['agent']} » n'est plus déclaré."})
                return
            except (vault.CoffreIntrouvable, vault.FicheIllisible, mcp.McpIllisible) as exc:
                self._json(500, {"erreur": str(exc)})
                return
            for nom in noms:
                if nom not in declares:
                    self._json(400, {"erreur": (
                        f"L'agent « {version['agent']} » ne déclare pas le MCP « {nom} » : une version "
                        "n'en prend jamais d'autres. L'ajouter à l'agent se fait dans le coffre.")})
                    return
                if nom not in serveurs:
                    self._json(400, {"erreur": f"Le MCP « {nom} » n'a pas de fiche dans {mcp.DOSSIER_FICHES}/."})
                    return
                if not serveurs[nom].configurable:
                    self._json(400, {"erreur": (
                        f"Le MCP « {nom} » n'a pas d'entrée dans {mcp.DOSSIER_FICHES}/{mcp.GABARIT} : "
                        "complétez ce fichier avant de le cocher.")})
                    return
            self._json(200, registre_versions.regler_mcp(identifiant, noms))

        def _versions(self, suite: list[str], corps: dict) -> None:
            """Créer, renommer, supprimer une version d'agent (tranche E). Aucun
            de ces gestes n'ouvre un fichier du coffre : seulement
            `versions.json`, au dossier de données (critère 16)."""
            if not suite:
                agent = corps.get("agent")
                try:
                    if not isinstance(agent, str):
                        raise vault.AgentIntrouvable("Une version reprend un agent du coffre : choisissez-le dans la liste.")
                    vault.lire_agent(config.chemin_coffre, agent)
                except vault.AgentIntrouvable as exc:
                    self._json(400, {"erreur": f"{exc} Une version ne crée pas de rôle : elle reprend un agent que le coffre déclare."})
                    return
                except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                    self._json(500, {"erreur": str(exc)})
                    return
                outil = self._outil_valide(corps.get("outil"))
                if not outil:
                    self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {corps.get('outil')} »."})
                    return
                try:
                    cree = registre_versions.creer(corps.get("nom"), agent, outil, corps.get("modele"),
                                                   corps.get("ecrire"), corps.get("niveau"))
                except module_versions.VersionInvalide as exc:
                    self._json(400, {"erreur": str(exc)})
                    return
                self._json(201, cree)
                return
            if suite == ["defaut"]:
                choisie = corps.get("version")
                if not isinstance(choisie, str) or not registre_versions.fixer_defaut(choisie):
                    self._json(400, {"erreur": "Version inconnue : choisissez-en une de la liste, ou aucune."})
                    return
                self._json(200, {"defaut": registre_versions.defaut()})
                return
            if len(suite) != 2:
                self._json(404, {"erreur": "route inconnue"})
                return
            identifiant, geste = suite
            if geste == "mcp":
                self._regler_mcp(identifiant, corps.get("mcp"))
                return
            if geste == "effort":
                self._regler_effort(identifiant, corps.get("effort"))
                return
            if geste == "suppression":
                if registre_versions.supprimer(identifiant):
                    self._json(200, {"supprime": identifiant})
                else:
                    self._json(404, {"erreur": "version introuvable"})
                return
            if geste == "renommage":
                try:
                    renommee = registre_versions.renommer(identifiant, corps.get("nom"))
                except module_versions.VersionInvalide as exc:
                    self._json(400, {"erreur": str(exc)})
                    return
                if renommee is None:
                    self._json(404, {"erreur": "version introuvable"})
                else:
                    self._json(200, renommee)
                return
            if geste == "edition":
                # Phase 24, tranche E2 (US-66) : le formulaire d'édition envoie
                # les cinq champs en une écriture. L'agent et l'outil sont
                # vérifiés ici, comme à la création — jamais pris tels quels.
                agent = corps.get("agent")
                try:
                    if not isinstance(agent, str):
                        raise vault.AgentIntrouvable("Une version reprend un agent du coffre : choisissez-le dans la liste.")
                    vault.lire_agent(config.chemin_coffre, agent)
                except vault.AgentIntrouvable as exc:
                    self._json(400, {"erreur": f"{exc} Une version ne crée pas de rôle : elle reprend un agent que le coffre déclare."})
                    return
                except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                    self._json(500, {"erreur": str(exc)})
                    return
                outil = self._outil_valide(corps.get("outil"))
                if not outil:
                    self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {corps.get('outil')} »."})
                    return
                try:
                    editee = registre_versions.editer(identifiant, corps.get("nom"), agent, outil,
                                                      corps.get("modele"), corps.get("ecrire"), corps.get("niveau"))
                except module_versions.VersionInvalide as exc:
                    self._json(400, {"erreur": str(exc)})
                    return
                if editee is None:
                    self._json(404, {"erreur": "version introuvable"})
                else:
                    self._json(200, editee)
                return
            self._json(404, {"erreur": "route inconnue"})

        def _renommer(self, id_session: str, corps: dict) -> None:
            """Renomme une conversation (US-40, phase 18) — dans l'état de
            l'interface seulement, jamais dans le coffre (critère 16)."""
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            if not isinstance(corps.get("nom"), str):
                self._json(400, {"erreur": "le nom manque : envoyez {\"nom\": \"…\"}"})
                return
            try:
                nom = magasin.renommer(session, corps["nom"])
            except ValueError as exc:
                self._json(400, {"erreur": str(exc)})
                return
            self._json(200, {"nom": nom})

        def _regler_niveau(self, id_session: str, corps: dict) -> None:
            """Règle le niveau d'autorisation d'une session. Dangereux exige sa
            confirmation écrite (`"confirmation": "dangereux"`, exacte)."""
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            niveau = corps.get("niveau") if isinstance(corps, dict) else None
            if niveau == "dangereux" and corps.get("confirmation") != module_niveaux.CONFIRMATION_DANGEREUX:
                self._json(400, {"erreur": (
                    "Le niveau Dangereux se confirme en écrivant « dangereux » : il accorde d'office "
                    "la lecture et l'écriture hors du coffre.")})
                return
            if not isinstance(niveau, str):
                self._json(400, {"erreur": "le niveau manque : envoyez {\"niveau\": \"…\"}"})
                return
            try:
                regle = magasin.regler_niveau(session, niveau)
            except ValueError as exc:
                self._json(400, {"erreur": str(exc)})
                return
            self._json(200, {"niveau": regle})

        def _supprimer(self, id_session: str) -> None:
            """Supprime une conversation du dossier de données (US-41, phase 18).
            409 tant qu'un tour tourne, avec la raison, comme « repartir à zéro »."""
            try:
                trouvee = magasin.supprimer(id_session)
            except FilOccupe as exc:
                self._json(409, {"erreur": str(exc)})
                return
            if not trouvee:
                self._json(404, {"erreur": "session introuvable"})
                return
            reserve.oublier(id_session)  # phase 23 : son pont ne lui survit pas
            self._json(200, {"supprimee": id_session})

        def _decider_permission(self, id_session: str, corps: dict) -> None:
            """Transmet la décision de l'utilisateur à l'agent qui l'attend.

            **Cette route n'écrit rien**, et c'est tout le point de la phase 6
            (US-14, critère 16) : l'interface transmet un accord ou un refus, et
            c'est l'agent qui agit ensuite, avec ses propres outils. Il n'y a
            donc plus ici ni chemin, ni contenu, ni `open()` : la seule chose
            qui entre est `accepte`, la seule qui sorte est l'accusé.

            La demande est désignée par son **identifiant** (`{"id": …}`) et non
            par la position du tour : dès que deux tours vivent en parallèle
            (US-16), un index désignerait le mauvais tour à la première
            rotation d'un autre.
            """
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            identifiant = corps.get("id")
            if not isinstance(identifiant, str) or not identifiant:
                self._json(400, {"erreur": "identifiant de demande manquant"})
                return
            accepte = corps.get("accepte")
            if not isinstance(accepte, bool):
                self._json(400, {"erreur": "« accepte » doit être un booléen"})
                return
            try:
                magasin.decider_permission(session, identifiant, accepte)
            except ValueError as exc:
                self._json(409, {"erreur": str(exc)})
                return
            self._json(200, {"permission": {"id": identifiant, "accepte": accepte}})

        def _demander_permission(self, session, tour, demande: dict) -> bool | None:
            """Une demande d'agir d'un agent : le serveur la juge, l'écran la tranche.

            Trois responsabilités, dans cet ordre, et pas une de plus :

            1. **Juger les chemins, ici et nulle part ailleurs.** La demande
               vient d'un modèle : c'est une *prétention*, et un modèle n'a
               aucune autorité sur les zones. On vérifie donc chaque chemin
               demandé pour `tour.agent` — **son** agent, jamais celui de la
               session : un délégataire n'écrit que chez lui (phase 4).
               `permissions.classer` range la demande (lecture du coffre ou
               hors, écriture en zone ou hors, secret, commande), puis le
               **niveau de la session** (`niveaux.decider`) l'accorde d'office,
               la pose à l'écran ou la refuse. Au niveau Prudent, une écriture
               hors zone est refusée d'office ; en Autonome elle se demande, en
               Dangereux elle s'accorde. Un secret ne s'accorde jamais d'office.
            2. **Montrer sans exécuter.** On publie de quoi juger sur pièces —
               titre, genre, chemins, et le texte que l'agent se propose
               d'écrire — puis on attend la décision, jusqu'à `DELAI_PERMISSION`.
            3. **Rendre un verdict net.** `True` accordé, `False` refusé, `None`
               personne n'a tranché — et `None` vaut refus, parce qu'une écriture
               sans réponse n'est pas une écriture autorisée.

            **Aucun fichier n'est ouvert ici**, et c'est tout le point : l'écriture
            appartient à l'agent. Cette méthode ne fait que juger, montrer et
            attendre.

            Limite connue, écrite ici pour ne pas être découverte en production :
            un agent peut demander à *exécuter* un programme plutôt qu'à écrire
            un fichier. On ne vérifie alors que les chemins qu'il annonce — et il
            n'en annonce aucun. La règle des zones ne s'applique pas à du code
            qui tourne : ce que le coffre contrôle à cette porte, c'est
            l'écriture de fichier, pas l'exécution (docs/ACP.md).
            """
            outil = demande.get("toolCall")
            outil = outil if isinstance(outil, dict) else {}
            genre = str(outil.get("kind") or "")
            chemins = permissions.chemins_demandes(demande)
            # Un agent dont la fiche ne se lit pas est tenu pour lecture seule :
            # dans le doute, on n'élargit rien.
            # Le niveau se lit **une fois** : c'est celui qui juge et celui
            # qu'on écrit au fil, même si l'utilisateur le change entre-temps.
            niveau = session.niveau
            try:
                lecture_seule = vault.lire_agent(config.chemin_coffre, tour.agent).read_only
            except Exception:
                lecture_seule = True
            try:
                noms_agents = [a.nom for a in vault.lister_agents(config.chemin_coffre)]
            except Exception:
                noms_agents = None  # inconnus : aucun worktree accordé
            try:
                categorie, raison = permissions.classer(
                    config.chemin_coffre, tour.agent, lecture_seule,
                    config.dossier_worktrees, chemins, genre,
                    ecrit=permissions.porte_une_ecriture(demande),
                    noms_agents=noms_agents,
                    interdits=[config.dossier_donnees],
                )
                # Le modèle local (niveau Dangereux, secrets) : tranche D.
                verdict = module_niveaux.decider(
                    niveau, categorie, lecture_seule=lecture_seule,
                    modele_local=modele_local(config, session.fournisseur),
                )
            except Exception:
                # Une demande qui ne se juge pas est refusée, jamais laissée
                # sans réponse ni accordée.
                categorie, verdict = "refus", module_niveaux.REFUSER
                raison = "la demande n'a pas pu être jugée : refusée par précaution."
            # Le motif d'une demande qui se pose (écriture hors zone en
            # autonome…) reste à l'écran : c'est ce qui la distingue d'une autre.
            motif = raison
            if verdict == module_niveaux.REFUSER:
                raison = raison or "le niveau de la session refuse ce genre de demande."
            else:
                raison = ""
            options = demande.get("options")
            options = [o for o in options if isinstance(o, dict)] if isinstance(options, list) else []
            # Un accord se donne une fois : un accord « toujours » ferait que
            # l'agent ne demande plus, et le serveur ne verrait plus aucun
            # chemin — filtre des secrets et zones compris.
            if not raison and permissions.toujours_seul(options):
                raison = "la demande n'offre pas d'accord valable une seule fois."
            titre = outil.get("title")
            permission = {
                "titre": titre if isinstance(titre, str) and titre else "Action de l'agent",
                "genre": genre,
                "chemins": chemins,
                "apercu": permissions.apercu_de_la_demande(demande),
                "commande": permissions.commande_de(demande),
                "options": options,
                "raison": raison,
            }
            if raison:
                statut = "hors_zone"
            elif verdict == module_niveaux.ACCORDER and permissions.une_fois_offerte(options):
                # Sans option « une fois » offerte, rien ne s'accorde d'office :
                # le fil dirait « accordée » quand l'agent recevrait un refus.
                statut = "acceptee_auto"
            else:
                statut = "en_attente"
            permission["categorie"] = categorie
            permission["motif"] = motif if statut == "en_attente" else ""
            permission["niveau"] = niveau
            return magasin.demander_permission(session, tour, permission, statut)

        def _demarrer_tour(self, id_session: str, instruction: str) -> None:
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            if not instruction.strip():
                self._json(400, {"erreur": "instruction vide"})
                return

            # L'agent qui parle est celui de la session (un tour délégué, lui,
            # passe par `_executer_tour` avec le sien). On le résout **avant**
            # de créer le tour, et non après : un agent disparu du coffre entre
            # la création de la session et ce tour doit se voir ici, en 400 —
            # et ne rien laisser derrière lui. Résoudre après coup faisait
            # remonter `AgentIntrouvable` hors de `do_POST` : la connexion se
            # fermait sans réponse, l'écran ne montrait rien, et un tour
            # attendait dans la session un résultat qui n'arriverait jamais.
            try:
                agent = vault.lire_agent(config.chemin_coffre, session.agent)
            except vault.AgentIntrouvable as exc:
                self._json(400, {"erreur": str(exc)})
                return
            except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                # Un fichier mal formé ne dit pas que l'agent n'existe pas, il
                # dit que **le coffre ne se lit pas** : la requête n'y est pour
                # rien, donc 500 — et la réponse nomme le fichier fautif, seul
                # moyen pour son auteur de savoir quoi corriger.
                self._json(500, {"erreur": str(exc)})
                return

            # Phase 23 : un tour à la fois par conversation — un second lancé
            # pendant le premier ouvrirait un second pont pour la même session.
            try:
                tour = magasin.demarrer_tour(session, instruction, seul=True)
            except FilOccupe:
                self._json(409, {"erreur": (
                    "Un message est encore en cours dans cette conversation : "
                    "attendez sa réponse avant d'en envoyer un autre.")})
                return
            self._json(202, {"tour": {"instruction": instruction}})
            self._executer_tour(
                session, tour, agent, session.fournisseur, session.modele, autoriser_delegation=True,
                modele_outil=session.modele_outil,
            )

        def _executer_tour(
            self, session, tour, agent, fournisseur: str, modele: str, autoriser_delegation: bool,
            modele_outil: str = "",
        ) -> None:
            """Fait vraiment tourner un tour — sur son propre thread, pour
            l'appel direct (un tour lancé par l'utilisateur) comme pour un
            tour né d'une délégation (Phase 4, US-10) : même code, seul
            change ce qui l'a déclenché. `tour.agent` (jamais session.agent)
            décide des zones d'écriture — c'est ce qui permet à un
            délégataire de n'écrire que dans SA propre zone, même si la
            session appartient à un autre agent. `agent` (déjà résolu par
            l'appelant, cf. vault.AgentIntrouvable) porte le prompt de base.

            `autoriser_delegation=False` pour un tour déjà né d'une
            délégation : une seule sous-tâche par délégation, jamais de
            chaîne — hors du périmètre décrit par le cadrage (US-10 parle
            d'UN agent confiant une sous-tâche à UN autre), et ça évite
            d'emblée toute boucle A délègue à B qui délègue à A.
            """

            def demander_permission(demande: dict) -> bool | None:
                # Passé au fournisseur ACP : c'est par ici, et par ici
                # seulement, qu'un agent obtient le droit d'agir. Ça bloque le
                # tour — l'agent attend vraiment sa réponse.
                # Phase 29 : un tour arrêté ne pose plus de question — une
                # demande partie avant l'arrêt reçoit « non » sans attendre.
                if arretable["arret"].is_set():
                    return False
                return self._demander_permission(session, tour, demande)

            etat_reserve = {"garde": None}
            reprise_neuve = {"avis": ""}
            # Phase 29 : ce tour est arrêtable dès maintenant — même avant que
            # son fournisseur existe (l'arrêt est alors appliqué à sa naissance).
            arretable = {"arret": threading.Event(), "fournisseur": None}
            with verrou_arretables:
                arretables.setdefault(session.id, []).append(arretable)

            def rendre_arretable(fournisseur_obj) -> None:
                # Tout `Fournisseur` sait s'arrêter ; un objet qui n'en hérite
                # pas (un double de test) reste arrêtable par le drapeau seul.
                if not hasattr(fournisseur_obj, "annuler"):
                    return
                fournisseur_obj.nouveau_tour()
                arretable["fournisseur"] = fournisseur_obj
                if arretable["arret"].is_set():
                    fournisseur_obj.annuler()

            def travailler():
                try:
                    _travailler()
                finally:
                    with verrou_arretables:
                        liste = arretables.get(session.id, [])
                        if arretable in liste:
                            liste.remove(arretable)
                        if not liste:
                            arretables.pop(session.id, None)
                    if etat_reserve["garde"] is not None:
                        reserve.rendre(session.id, etat_reserve["garde"])

            def _travailler():
                choisi = modele
                if fournisseur == "acp" and not choisi:
                    # Même refus qu'à la création, pour un tour né d'une
                    # délégation : sans nom, il n'y a pas d'agent à lancer.
                    magasin.terminer_tour(session, tour, erreur=(
                        "Un agent en ligne de commande se lance par son nom : "
                        "la délégation n'en donnait aucun."))
                    return
                try:
                    if not choisi and memoire.est_direct(fournisseur):
                        # Le modèle par défaut réglé dans l'environnement, sinon
                        # le premier que le serveur annonce ; retenu dans la
                        # session pour les tours suivants (phase 18).
                        annonces = _construire_fournisseur(config, fournisseur, "").modeles()
                        if config.modele_par_defaut:
                            # Le défaut réglé n'est retenu que si le serveur
                            # l'annonce : une coquille dans `.env` ne doit pas
                            # devenir une session bloquée sur un modèle qui
                            # n'existe pas (relecture de la PR #59).
                            if annonces and config.modele_par_defaut not in annonces:
                                magasin.terminer_tour(session, tour, erreur=(
                                    f"OBSIA_UI_MODELE_PAR_DEFAUT vaut « {config.modele_par_defaut} », "
                                    "que le serveur de modèles n'annonce pas. Modèles annoncés : "
                                    + ", ".join(annonces) + "."))
                                return
                            choisi = config.modele_par_defaut
                        elif annonces:
                            choisi = annonces[0]
                        else:
                            magasin.terminer_tour(session, tour, erreur=(
                                "Le serveur de modèles n'annonce aucun modèle : "
                                "ouvrez une session en en précisant un, ou réglez "
                                "OBSIA_UI_MODELE_PAR_DEFAUT."))
                            return
                        # Seul un tour de l'agent de la session fixe le modèle de
                        # la session : un tour délégué porte le sien, et ne doit
                        # jamais l'écrire à sa place.
                        if session.modele == "" and tour.agent in ("", session.agent):
                            magasin.fixer_modele(session, choisi)
                    serveurs_mcp = []
                    version = (registre_versions.obtenir(session.version_id)
                               if session.version_id and tour.agent in ("", session.agent) else None)
                    if version is not None and fournisseur == "acp":
                        valides, disparus, a_regler = _mcp_de_version_detail(config, version)
                        registre_versions.noter_disparus(version["id"], disparus)
                        # Dit une fois, pas à chaque message : seulement si le tour
                        # précédent ne le disait pas déjà (PR #107, n° 7).
                        precedent = next((t for t in reversed(session.tours) if t is not tour), None)
                        for nom, raison in a_regler.items():
                            avis = f"MCP « {nom} » non envoyé : {raison}."
                            if precedent is None or avis not in (precedent.avis or []):
                                magasin.ajouter_avis(session, tour, avis)
                        # L'outil de l'interface part à sa vraie adresse, avec une
                        # clé propre à la conversation — jamais le gabarit fictif.
                        serveurs_mcp = [
                            pupitre.entree_mcp(session.id) if e["name"] == sous_agents.NOM_OUTIL_MCP else e
                            for e in mcp.configurer(valides)
                        ]
                    # Ce qu'un pont expose en effort se retient par (agent,
                    # modèle), à chaque session — y compris sans version.
                    noter_effort = None
                    if fournisseur == "acp":
                        agent_cli, modele_pont = choisi, modele_outil
                        noter_effort = lambda valeurs: efforts_exposes.noter(agent_cli, modele_pont, valeurs)
                    effort = version.get("effort", "normal") if version else "normal"

                    def fabriquer():
                        return _construire_fournisseur(
                            config,
                            fournisseur,
                            choisi,
                            demander_permission=demander_permission,
                            modele_outil=modele_outil,
                            serveurs_mcp=serveurs_mcp,
                            effort=effort,
                            noter_effort=noter_effort,
                        )

                    # Phase 23 : le tour de l'agent d'une conversation reprend sa
                    # session ACP ; un tour délégué garde son pont d'un tour.
                    if fournisseur == "acp" and tour.agent in ("", session.agent):
                        signature = json.dumps([choisi, modele_outil, serveurs_mcp, effort], sort_keys=True)
                        a_deja_parle = any(
                            t is not tour and t.agent in ("", session.agent) for t in session.tours
                        )
                        fournisseur_obj, avis_session, jeton_reserve = reserve.prendre(
                            session.id, signature, fabriquer, a_deja_parle)
                        etat_reserve["garde"] = jeton_reserve
                        fournisseur_obj.demander_permission = demander_permission
                        fournisseur_obj.noter_effort = noter_effort
                        # Phase 30 (US-87) : une session neuve subie reprend le fil ;
                        # « continuer » d'US-83 garde sa propre transcription.
                        if reserve.fil_a_reprendre(session.id) and not session.reprise_en_attente:
                            # Transcription brute, jamais un résumé (garde du
                            # visionnaire : l'interface relaie, elle n'interprète pas).
                            texte, transmis, total = memoire.transcription(
                                session.tours[session.debut_contexte:], tour, agent.nom,
                                motif="dont ta session précédente s'est refermée")
                            if texte:
                                reprise_neuve.update(auto=texte, avis_auto=(
                                    f"Reprise : {transmis} échange{'s' if transmis > 1 else ''} sur {total} "
                                    "transmis à la session neuve (transcription, sans le raisonnement)."))
                        if avis_session and reprise_neuve.get("auto"):
                            # Le fil part : « sans le contexte » serait faux.
                            avis_session = avis_session.replace(reserve_acp.SANS_CONTEXTE, "")
                        if avis_session and not session.reprise_en_attente:
                            magasin.ajouter_avis(session, tour, avis_session)
                    else:
                        fournisseur_obj = fabriquer()
                    if fournisseur == "acp":
                        fournisseur_obj.attente_externe = lambda: pupitre.occupe_pour(session.id)
                    rendre_arretable(fournisseur_obj)
                except mcp.McpIllisible as exc:
                    magasin.terminer_tour(session, tour, erreur=str(exc))
                    return
                except (FournisseurMalConfigure, FournisseurInjoignable) as exc:
                    magasin.terminer_tour(session, tour, erreur=str(exc))
                    return
                try:
                    if memoire.est_direct(fournisseur):
                        # Un fournisseur direct ne garde rien : l'historique et le
                        # contexte OBSIA lui sont renvoyés à chaque tour (US-46).
                        flux = fournisseur_obj.repondre(
                            memoire.prompt_systeme(config.chemin_coffre, agent),
                            tour.instruction,
                            # US-83 : un contexte vierge commence au changement de version.
                            historique=memoire.historique(session.tours[session.debut_contexte:], tour, agent.nom),
                        )
                    else:
                        instruction = tour.instruction
                        if (fournisseur == "acp" and session.reprise_en_attente
                                and tour.agent in ("", session.agent)):
                            # US-83 : « continuer » vers un pont (qui repart toujours à
                            # neuf, cf. _changer_version) — la transcription du fil part
                            # avec ce premier tour ; l'avis et le solde attendent que le
                            # tour ait abouti (relecture PR #101, FAIBLE 2).
                            texte, transmis, total = memoire.transcription(
                                session.tours[session.debut_contexte:], tour, agent.nom)
                            instruction = texte + instruction
                            reprise_neuve["avis"] = (
                                f"Reprise : {transmis} échange{'s' if transmis > 1 else ''} sur {total} "
                                "transmis à la nouvelle version (transcription, sans le raisonnement)."
                                if texte else "Reprise : aucun échange abouti à transmettre à la nouvelle version.")
                        elif reprise_neuve.get("auto"):
                            # Phase 30 (US-87) : le fil part avec ce message ; l'avis
                            # attend que le message soit parti (comme US-83).
                            instruction = reprise_neuve["auto"] + instruction
                            reprise_neuve["avis"] = reprise_neuve["avis_auto"]
                        if fournisseur == "acp" and not getattr(fournisseur_obj, "consigne_langue_donnee", False):
                            # US-84 : la consigne de langue part au premier message de
                            # chaque session du pont.
                            instruction = memoire.CONSIGNE_LANGUE + "\n\n" + instruction
                            fournisseur_obj.consigne_langue_donnee = True
                        flux = fournisseur_obj.repondre(agent.corps, instruction)
                    for morceau in flux:
                        # Phase 29 : arrêté — en direct, on cesse de lire (la
                        # connexion est déjà coupée) ; un pont ACP, lui, finit
                        # son tour de lui-même en rendant `cancelled`.
                        if arretable["arret"].is_set() and memoire.est_direct(fournisseur):
                            break
                        if morceau.type == "raisonnement":
                            magasin.ajouter_raisonnement(session, tour, morceau.texte)
                        elif morceau.type == "avis":
                            magasin.ajouter_avis(session, tour, morceau.texte)
                        elif morceau.type == "reponse":
                            magasin.ajouter_reponse(session, tour, morceau.texte)
                        # « outil » et « usage » (phase 22, tranche B2) : le
                        # suivi en direct ne concerne que les sous-agents —
                        # ici, un outil appelé par l'agent lui-même n'est ni
                        # du raisonnement ni de la réponse : il est passé.

                    # Le bloc ```delegation ne peut être reconnu qu'une fois la
                    # réponse entière assemblée — un modèle en streaming peut le
                    # couper en plein milieu d'un morceau. Simplification
                    # connue : il reste visible tel quel pendant le direct, et
                    # disparaît du texte seulement à cette relecture finale.
                    # (Le bloc ```action, lui, a disparu avec la phase 6 : ce
                    # n'est plus à l'interface d'écrire, et il n'y a plus rien
                    # à extraire — cf. docs/ACP.md, relevé du 2026-10-15.)
                    # Un appel d'outil écrit par un modèle sans outils se lit comme
                    # tel, au lieu d'un marqueur brut — et il est neutralisé
                    # **avant** d'extraire la délégation : un bloc de délégation
                    # glissé dans un faux appel d'outil ne doit pas partir pour de
                    # vrai pendant que l'écran dit « rien n'a été fait »
                    # (relecture de la PR #61). Une délégation écrite à côté reste.
                    if arretable["arret"].is_set():
                        with contextlib.suppress(Exception):
                            flux.close()
                        if reprise_neuve.get("auto"):
                            # Le message est parti, la transcription avec lui.
                            magasin.ajouter_avis(session, tour, reprise_neuve["avis_auto"])
                        magasin.terminer_tour(session, tour, arrete=True)
                        return
                    brut = tour.reponse
                    if memoire.est_direct(fournisseur):
                        brut = memoire.neutraliser_appels_outils(brut)
                    texte_propre, delegation_brute = delegation_module.extraire_delegation(brut)
                    magasin.finaliser_reponse(session, tour, texte_propre)

                    if delegation_brute is not None and autoriser_delegation:
                        self._traiter_delegation(session, tour, delegation_brute)

                    if reprise_neuve.get("avis"):
                        magasin.ajouter_avis(session, tour, reprise_neuve["avis"])
                        magasin.solder_reprise(session)
                    magasin.terminer_tour(session, tour)
                except FournisseurInjoignable as exc:
                    # Phase 29 : un pont fermé faute d'avoir obéi à l'arrêt —
                    # c'est l'arrêt demandé, pas une panne.
                    if arretable["arret"].is_set():
                        magasin.terminer_tour(session, tour, arrete=True)
                    else:
                        if reprise_neuve.get("auto"):
                            # Phase 30 : le fil n'a pas pu partir — le message
                            # suivant le reprendra (relecture PR #106, constat 1).
                            reserve.rearmer(session.id)
                        magasin.terminer_tour(session, tour, erreur=str(exc))
                except Exception as exc:  # noqa: BLE001
                    # Un tour **revient toujours** : c'est ce que la phase 5
                    # promet. Ce fil est un démon, personne ne l'attend, et une
                    # exception qu'on ne rattrape pas le tue en silence — le tour
                    # reste alors « en cours » pour toujours, sans erreur à
                    # montrer, et l'attente n'a plus de fin. Une forme de message
                    # inattendue a fait exactement ça le jour où un vrai `claude`
                    # a été lancé pour de bon (`content` en **liste** de blocs,
                    # que le protocole autorise). Le défaut est corrigé à la
                    # source ; ce filet-ci est là pour que le prochain ne se
                    # paie pas en attente muette.
                    if reprise_neuve.get("auto"):
                        reserve.rearmer(session.id)
                    magasin.terminer_tour(
                        session, tour,
                        erreur=(
                            f"Le tour s'est interrompu côté interface "
                            f"({type(exc).__name__} : {exc}). Le modèle "
                            f"« {session.modele} » a bien été lancé ; "
                            f"l'interface n'a pas su lire ce qu'il a renvoyé."
                        ),
                    )

            threading.Thread(target=travailler, daemon=True).start()

        def _traiter_delegation(self, session, tour_delegant, delegation_brute: dict) -> None:
            """Vérifie que l'agent visé existe déjà dans le coffre (aucun
            rôle n'est inventé, VAULT-CONTRACT.md §1) avant de lancer quoi
            que ce soit pour lui. Le tour délégué est ajouté à LA MÊME
            session — il y apparaît comme un tour distinct, attribuable à
            l'agent délégataire (US-10) — pas dans une session séparée.

            `tour_delegant` est passé explicitement, jamais déduit de
            `session.tours[-1]` : plusieurs tours peuvent tourner en
            parallèle sur une même session (Phase 3), et le dernier de la
            liste au moment de l'appel n'est pas forcément celui qui délègue.
            """
            try:
                agent_delegue = vault.lire_agent(config.chemin_coffre, delegation_brute["agent"])
            except vault.AgentIntrouvable:
                # aucun tour créé pour un agent qui n'existe pas — seule la
                # délégation elle-même est marquée refusée, sur le tour qui
                # l'a proposée.
                magasin.proposer_delegation(session, tour_delegant, delegation_brute, "agent_inconnu")
                return

            magasin.proposer_delegation(session, tour_delegant, delegation_brute, "acceptee")
            tour_delegue = magasin.demarrer_tour(
                session, delegation_brute["instruction"], agent=delegation_brute["agent"]
            )
            self._executer_tour(
                session,
                tour_delegue,
                agent_delegue,
                delegation_brute["fournisseur"],
                delegation_brute["modele"],
                autoriser_delegation=False,
            )

        def log_message(self, format, *args):
            pass

    serveur = ThreadingHTTPServer((config.hote, config.port), Gestionnaire)
    # Phase 23 : arrêter l'interface referme les ponts gardés.
    fermer_serveur = serveur.server_close

    pupitre.port = serveur.server_address[1]

    def server_close():
        pupitre.tout_arreter()
        reserve.tout_fermer()
        fermer_serveur()

    serveur.server_close = server_close
    atexit.register(reserve.tout_fermer)
    atexit.register(pupitre.tout_arreter)
    return serveur
