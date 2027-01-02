"""Ce que le gestionnaire et `construire_serveur` partagent.

Étape 5 du découpage : ces constantes, ces exceptions et ces fonctions étaient
au niveau du module `server.py`. Les domaines du gestionnaire les lisent ; les
laisser dans `server.py` aurait fait un import circulaire (le serveur importe
les domaines, les domaines le serveur).
"""

from __future__ import annotations

import os
import threading
from typing import Callable

from .. import acces, agents_cli, chantiers, isolation, demandes as module_demandes, disposition as module_disposition, efforts as module_efforts, fournisseurs as module_fournisseurs, mcp, mcp_propres, niveaux as module_niveaux, permissions, reserve_acp, reveil_de_commande, sous_agents, terminal, versions as module_versions, vault
from ..config import Config
from ..providers.acp import AcpProvider
from ..providers.base import FournisseurMalConfigure
from ..providers.openai_compat import OpenAICompatProvider
from ..session import MagasinDeSessions, Reveils

FRAPPE_MAX = 4096

# Le plafond d'un corps **JSON** : une instruction, un réglage, une décision —
# jamais un fichier audio de 25 Mo (la dictée passe par `_corps_brut`). Refusé
# avant lecture, comme `_corps_brut` refuse le sien.
TAILLE_MAX_JSON = 1024 * 1024

DELAI_ARRET = 5.0

# `__file__` est désormais celui de `gestionnaire/` : le statique reste au-dessus.
DOSSIER_STATIQUE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")

class CorpsInvalide(Exception):
    """La requête est arrivée avec un corps qui ne se lit pas (`json.JSONDecodeError`).

    Distincte des pannes du coffre : celle-ci est la faute du client et se solde
    par un 400, pas par un 500. Le filet d'erreur a besoin de les distinguer,
    sinon il répondrait « erreur interne » à ce que le demandeur a mal envoyé.
    """

# Les icônes de l'application installée : publiques et fixes, mais servies avec
# les mêmes protections que le style et les scripts (relecture 2026-12-09).
ENTETES_ICONES = {"X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin"}

FICHIERS_SANS_JETON = {
    # La page elle-même : une coquille. L'exiger cassait chaque
    # rafraîchissement — la page retire le jeton de l'adresse (US-47) et le
    # relit dans le navigateur (retour d'usage du 2026-10-30). Elle ne doit pas
    # pouvoir être encadrée par un site tiers : elle y lirait son propre jeton
    # et un clic détourné y accepterait une permission (relecture PR #109).
    # Elle n'exécute que les fichiers de script servis ici : ni script en ligne,
    # ni gestionnaire `onclick="…"`, ni `eval`, ni script d'un autre site. Un
    # script de plus est donc un fichier de plus (`SCRIPTS_DE_LA_PAGE`). Les
    # styles en ligne restent permis : la page en porte.
    # Fermée par défaut (2026-12-30) : la page ne charge et n'envoie rien
    # ailleurs qu'ici — requête, flux, image, son, cadre, formulaire (les siens
    # passent par `fetch`). Deux exceptions, qui ne sortent pas du navigateur :
    # le code QR d'appairage (`data:`) et le son lu à voix haute (`blob:`).
    # Restent hors de portée d'un en-tête : changer d'adresse (lien,
    # `location`), WebRTC et la résolution d'un nom (`preconnect`).
    # Revalidée à chaque chargement : jamais un vieux code face à des routes
    # qui ont changé.
    "/": ("app.html", "text/html; charset=utf-8", {
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; "
                                    "script-src 'self'; object-src 'none'; form-action 'none'; base-uri 'self'; frame-ancestors 'none'"),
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
    # L'application s'installe (DESIGN §1 bis, étape 4, 2026-12-09) : le
    # navigateur lit le manifeste et ses icônes sans en-tête ni adresse qui
    # porterait le jeton. Le manifeste n'en porte jamais : `start_url` est « / »,
    # et la page relit le sien dans le stockage, ou demande l'appairage.
    "/manifeste.webmanifest": ("manifeste.webmanifest", "application/manifest+json", {
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"}),
    "/icone-192.png": ("icone-192.png", "image/png", dict(ENTETES_ICONES)),
    "/icone-512.png": ("icone-512.png", "image/png", dict(ENTETES_ICONES)),
    "/icone-masquable-512.png": ("icone-masquable-512.png", "image/png", dict(ENTETES_ICONES)),
    # iOS la demande à la racine, même sans `<link rel="apple-touch-icon">`.
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png", dict(ENTETES_ICONES)),
}

# Les autres scripts de la page (découpage de `app.js`, tranche T0) : la page en
# charge quatorze, `app.js` en tête. Ils ont exactement le statut de `app.js` — même
# type, mêmes en-têtes, servis sans jeton — et leurs en-têtes sont **copiés** de
# lui plutôt que recopiés à la main, pour qu'une correction de l'un ne laisse pas
# les autres derrière. Un oubli ici ne rend pas un 404 mais un **401** : la page
# se chargerait à moitié, sans erreur visible là où les suites regardent le rendu.
SCRIPTS_DE_LA_PAGE = (
    "modules.js",               # modules et disposition (phase 20)
    "apparence.js",             # menu Apparence
    "disposition-chantier.js",  # disposition par chantier
    "voix.js",                  # lire, dicter, choisir la voix
    "coffre.js",                # le coffre comme point de départ
    "projet.js",                # la page d'un projet en attente
    "equipes.js",               # rendu du fil, cartes, mise à jour et tests
    "jauge.js",                 # jauge et seuil
    "coupure.js",               # rattraper une coupure du flux
    "terminal.js",              # l'écran du terminal
    "terminal-voix.js",         # le câblage de la voix au terminal
    "orchestration.js",         # l'interrupteur de l'orchestration (O4a)
    "courrier.js",              # la carte d'un message à envoyer (tranche 2)
    "coque.js",                 # coque grand écran, et l'amorçage
)
for _script in SCRIPTS_DE_LA_PAGE:
    FICHIERS_SANS_JETON["/" + _script] = (
        _script,
        "text/javascript; charset=utf-8",
        dict(FICHIERS_SANS_JETON["/app.js"][2]),
    )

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
    "Un modèle direct ne reçoit des MCP que si la version coche « outils du "
    "harnais » : l'interface est alors cliente des serveurs cochés. Sinon, "
    "seules les versions qui passent par ACP en reçoivent."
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
        if refus := mcp.refus_du_nom(serveurs.values(), nom):
            # US-136 : un nom déclaré plusieurs fois ne part jamais.
            disparus[nom] = refus
        elif nom in module_versions.reserves_coches(version):
            disparus[nom] = module_versions.raison_reserve_sans_shell(
                nom, str(version.get("outil", "")).startswith(module_versions.PREFIXE_ACP))
        elif nom not in declares:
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

def projet_de(session) -> str:
    """Le projet d'une conversation : celui de son carnet, à défaut le nom déclaré."""
    return chantiers.projet_du_carnet(getattr(session, "chantier", "") or "") or getattr(session, "projet", "") or ""


def noms_des_agents(config: Config) -> list[str] | None:
    """Les agents du coffre ; `None` s'ils ne se lisent pas : aucun worktree ne s'ouvre."""
    try:
        return [a.nom for a in vault.lister_agents(config.chemin_coffre)]
    except Exception:
        return None


def zones_de_lecture(config: Config, agent: str = "", projet: str = "") -> tuple:
    """Où un chemin absolu d'une lecture sans carte peut tomber (N1 du
    chantier « autonome sans cartes inutiles ») : le coffre et le dossier des
    worktrees d'agents, résolus. Le dossier de données de l'interface n'y est
    jamais : une zone qui le contiendrait est retirée plutôt que supposée sans
    lui (relecture adverse de #266). Un projet qui a son dépôt remplace ce
    dossier par les worktrees que l'agent y a."""
    donnees = os.path.realpath(config.dossier_donnees or "data")
    worktrees = [config.dossier_worktrees]
    if permissions.a_son_depot(config.chemin_coffre, projet):
        worktrees = permissions.worktrees_de(config.chemin_coffre, agent, "", noms_des_agents(config), projet)
    zones = [os.path.realpath(z) for z in (config.chemin_coffre, *worktrees) if z and os.path.isdir(z)]
    return tuple(z for z in zones if donnees != z and not donnees.startswith(z + os.sep))


def modele_local(config: Config, fournisseur: str) -> bool:
    """Le fournisseur de la session est-il un modèle local (ses sorties
    ne se masquent pas) ? Un agent en ligne de commande (ACP) parle à un modèle qu'on ne
    voit pas : distant."""
    if fournisseur == "openai_compat":
        return module_niveaux.adresse_locale(config.openai_base_url)
    if fournisseur.startswith(module_fournisseurs.PREFIXE):
        registre = module_fournisseurs.Registre(config.dossier_donnees)
        try:
            enregistre = registre.obtenir(fournisseur[len(module_fournisseurs.PREFIXE):])
        except Exception:
            return False
        return bool(enregistre) and module_niveaux.adresse_locale(enregistre.get("adresse", ""))
    return False


def murs_direct(config: Config, agent: str, fournisseur: str) -> acces.Murs:
    """Les accès par dossier d'un modèle direct, relus à chaque appel."""
    return acces.pour_direct(config.dossier_donnees, config.chemin_coffre,
                             isolation.UTILISATEURS.get(agent, ""), not modele_local(config, fournisseur))


def _construire_fournisseur(
    config: Config,
    fournisseur: str,
    modele: str,
    demander_permission: Callable[[dict], bool | None] | None = None,
    modele_outil: str = "",
    serveurs_mcp: list[dict] | None = None,
    effort: str = "normal",
    noter_effort: Callable[[list[str]], None] | None = None,
    format_reponse: dict | None = None,
    agent: str = "",
    sonde: bool = False,
    conversation: str = "",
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
    sauraient pas appeler. De même pour `format_reponse` (M3) : seule l'API
    compatible OpenAI sait imposer un schéma à la réponse.

    `agent` : la fiche qui parle. Pour ACP, elle décide de l'utilisateur Linux
    (`isolation`), et un nom vide est refusé quand elle est réglée. `sonde` : une
    recherche de modèles, qui ne porte aucun agent.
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
            delai_demarrage=config.delai_demarrage, effort=effort, format_reponse=format_reponse,
        )
    if fournisseur.startswith(module_fournisseurs.PREFIXE):
        # Un fournisseur enregistré au panneau (phase 18, tranche D) : sa clé
        # vient du fichier 600 du dossier de données, sinon de l'environnement.
        # Les erreurs nomment le fournisseur, jamais la clé.
        registre = module_fournisseurs.Registre(config.dossier_donnees)
        try:
            enregistre = registre.obtenir(fournisseur[len(module_fournisseurs.PREFIXE):])
        except module_fournisseurs.FournisseursIllisibles as exc:
            raise FournisseurMalConfigure(str(exc)) from exc
        if enregistre is None:
            raise FournisseurMalConfigure(
                "Ce fournisseur n'est plus enregistré : il a été supprimé du panneau Fournisseurs."
            )
        cle, _ = registre.cle_effective(
            enregistre, config.openai_cle_api, config.openai_base_url
        )
        # Un service local (llama-swap, llama.cpp, vLLM du réseau privé) ne
        # demande pas de clé : seule une adresse distante l'exige.
        local = module_niveaux.adresse_locale(enregistre["adresse"])
        if not cle and not local:
            raise FournisseurMalConfigure(
                f"Le fournisseur « {enregistre['nom']} » n'a pas de clé : enregistrez-en une au "
                "panneau Fournisseurs."
            )
        return OpenAICompatProvider(enregistre["adresse"], cle, modele, delai_connexion=config.delai_modele,
                                    delai_demarrage=config.delai_demarrage,
                                    effort=effort, cle_requise=not local, format_reponse=format_reponse)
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
        utilisateur = "" if sonde else isolation.utilisateur_de(agent)
        isolement = None
        if utilisateur:
            isolation.exiger(utilisateur, config.chemin_coffre)
            isolement = isolation.Lancement(utilisateur, modele, config.chemin_coffre, config.dossier_donnees,
                                             conversation=conversation)
        return AcpProvider(
            modele,
            isolement=isolement,
            dossier_travail=config.chemin_coffre,
            demander_permission=demander_permission,
            # Phase 21 : les MCP sont ceux de la **version** de la session,
            # passés par l'appelant ; sans version, aucun. Les MCP propres de
            # l'agent, eux, sont coupés quand on sait le faire.
            serveurs_mcp=serveurs_mcp or [],
            environnement=mcp_propres.coupure(modele, config.chemin_coffre, serveurs_mcp),
            effort=effort,
            noter_effort=noter_effort,
            # Le modèle demandé **au pont** (tranche E) : `modele`, ici, est
            # déjà pris par le nom de l'agent à lancer.
            modele_outil=modele_outil,
            # T1 : l'identifiant de la version, pour que le pont sache ce que
            # **ce** harness expose comme outils (profil_de_version). Même
            # convention que `versions.outils_connus`, qui fabrique l'id ACP
            # de la même façon.
            outil=module_versions.PREFIXE_ACP + modele,
            # Le silence toléré (`OBSIA_UI_DELAI_REPONSE`) : `None` laisse la
            # constante du pont gouverner.
            delai_reponse=config.delai_reponse,
        )
    raise FournisseurMalConfigure(f"Fournisseur inconnu : « {fournisseur} ».")

class Dependances:
    """Ce que le gestionnaire emprunte au serveur qui l'emploie.

    Étape 4 du découpage : ces objets étaient captés par fermeture depuis
    `construire_serveur`. Nommés ici, posés sur le serveur (`serveur.dependances`)
    et lus par le gestionnaire, ils se voient : ce qu'une route peut atteindre se
    lit à cet endroit, et la classe n'est plus locale à une fonction.
    """

    __slots__ = (
        "arretables", "config", "efforts_exposes", "env_fournisseurs", "magasin",
        "pupitre", "registre_disposition", "registre_fournisseurs", "registre_versions",
        "reserve", "reveils", "terminaux", "verrou_arretables", "file_demandes",
        "journal_demandes", "refus_office", "verrou_refus_office", "mise_a_jour", "redemarrage", "deploiement",
        "tests", "orchestrateur", "commandes_longues",
    )

    def __init__(self, config: Config, magasin: MagasinDeSessions,
                 registre_fournisseurs: module_fournisseurs.Registre,
                 env_fournisseurs: tuple, registre_versions: module_versions.Registre,
                 registre_disposition: module_disposition.Registre,
                 efforts_exposes: module_efforts.Exposes, reserve: reserve_acp.Reserve,
                 pupitre: sous_agents.Pupitre, terminaux: terminal.Registre,
                 arretables: dict, verrou_arretables: threading.Lock,
                 reveils: Reveils | None = None, file_demandes=None,
                 journal_demandes=None, mise_a_jour=None, redemarrage=None, deploiement=None,
                 tests=None) -> None:
        self.config = config
        # Tranche U1 : le lecteur du clone, construit au démarrage — c'est là
        # que se fige le commit en service (`mise_a_jour.Lecteur`).
        self.mise_a_jour = mise_a_jour
        # Tranche U2 : la voie de redémarrage, établie au démarrage.
        self.redemarrage = redemarrage
        # Tranche U3 : l'unité du déployeur, vue de l'interface (mode, demande).
        self.deploiement = deploiement
        # La section « Tests » : l'unité des suites, vue de l'interface.
        self.tests = tests
        # O4b : le guetteur des carnets, posé par le serveur une fois les autres prêts.
        self.orchestrateur = None
        self.magasin = magasin
        # US-137 : les commandes longues qui attendent un clic ou tournent.
        self.commandes_longues = reveil_de_commande.Registre()
        self.registre_fournisseurs = registre_fournisseurs
        self.env_fournisseurs = env_fournisseurs
        self.registre_versions = registre_versions
        self.registre_disposition = registre_disposition
        self.efforts_exposes = efforts_exposes
        self.reserve = reserve
        self.pupitre = pupitre
        self.terminaux = terminaux
        self.arretables = arretables
        self.verrou_arretables = verrou_arretables
        # Les refus d'office qu'un agent ACP n'a pas pu lire (le protocole ne
        # porte pas de motif), par (session, agent) : dits en tête de son
        # message suivant, quel que soit le pont — un changement de version ne
        # les perd pas, un délégataire ne lit pas ceux du principal
        # (relectures adverses de la PR #283).
        self.refus_office: dict[tuple[str, str], list[tuple[str, str]]] = {}
        self.verrou_refus_office = threading.Lock()
        # T2b : l'état des comptes rendus qui doivent revenir à leur agent.
        self.reveils = reveils if reveils is not None else Reveils()
        # T4-2 : la file des demandes déposées sans écran. Elle tient le
        # magasin pour ne purger que des demandes dont le travail est fini.
        self.file_demandes = (file_demandes if file_demandes is not None
                              else module_demandes.File(config.dossier_donnees, self.magasin))
        # T4-5 : le journal des demandes déposées, borné comme la file.
        self.journal_demandes = (journal_demandes if journal_demandes is not None
                                 else module_demandes.Journal(config.dossier_donnees))


class RefusHttp(Exception):
    """Un refus d'une méthode partagée par plusieurs routes : le statut HTTP
    et le corps à rendre — la route traduit, la méthode ne répond jamais."""

    def __init__(self, statut: int, corps: dict) -> None:
        super().__init__(corps.get("erreur", ""))
        self.statut = statut
        self.corps = corps


def _outils_connus(dependances: Dependances) -> list[dict]:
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
                   for f in dependances.registre_fournisseurs.lister(*dependances.env_fournisseurs)]
    except module_fournisseurs.FournisseursIllisibles:
        pass  # le panneau Fournisseurs le dit déjà ; ses outils manquent ici
    return outils


def _version_servie() -> str:
    """L'empreinte du code que la page exécute (2026-11-19) : les fichiers du
    dossier statique, lus une fois au démarrage. Un déploiement qui touche la
    page change l'empreinte ; une page ouverte avant le voit à l'en-tête
    `X-Obsia-Version` de sa prochaine réponse."""
    import hashlib
    empreinte = hashlib.sha1()
    for racine, dossiers, fichiers in os.walk(DOSSIER_STATIQUE):
        dossiers.sort()
        for nom in sorted(fichiers):
            chemin = os.path.join(racine, nom)
            empreinte.update(os.path.relpath(chemin, DOSSIER_STATIQUE).encode())
            with open(chemin, "rb") as f:
                empreinte.update(f.read())
    return empreinte.hexdigest()[:12]


VERSION_SERVIE = _version_servie()
