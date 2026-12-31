"""L'assemblage du serveur HTTP — les domaines sont dans `gestionnaire/`.

La carte des routes est dans `gestionnaire/routage.py`. Ce module ne garde que
`construire_serveur` : la configuration, les magasins, les dépendances nommées
(`Dependances`), le serveur et son gestionnaire.
"""

from __future__ import annotations

import atexit
import os
import sys
import threading
from http.server import ThreadingHTTPServer

from . import (commandes_gardees, commandes_longues, isolation, efforts as module_efforts, disposition as module_disposition,
               arbitre_reseau, fournisseurs as module_fournisseurs, garde_memoire, ntfy, relais as module_relais, ssh_admin as module_ssh_admin,
               deploiement as module_deploiement, mise_a_jour as module_mise_a_jour, redemarrage as module_redemarrage, orchestrateur, reserve_acp, sous_agents, terminal,
               tests_suites as module_tests, versions as module_versions)
from .config import Config
from .session import MagasinDeSessions

# Ce que les tests lisent encore ici reste lisible ici. Le fournisseur, lui, se
# construit désormais dans `gestionnaire.commun` : c'est là qu'un test remplace
# `_construire_fournisseur` ou `AcpProvider`, pas ici (l'alias serait un no-op).
from .gestionnaire import Gestionnaire
from .gestionnaire.commun import (
    CorpsInvalide,
    DELAI_ARRET,
    DOSSIER_STATIQUE,
    Dependances,
    FICHIERS_SANS_JETON,
    FRAPPE_MAX,
    MCP_GRISE_DIRECT,
    NOTE_MCP,
    POLICES,
    _mcp_de_version,
    _mcp_de_version_detail,
    _outils_connus,
    modele_local,
)
from .gestionnaire.routage import ROUTES_GET, ROUTES_POST, SESSIONS_POST


def construire_serveur(config: Config) -> ThreadingHTTPServer:
    magasin = MagasinDeSessions(config.dossier_donnees)
    registre_fournisseurs = module_fournisseurs.Registre(config.dossier_donnees)
    # Des droits trop larges sur le fichier de clés se disent au démarrage,
    # dans le journal, sans bloquer (tranche D) ; l'écran le redit.
    if registre_fournisseurs.avertissement_droits():
        print(registre_fournisseurs.avertissement_droits(), file=sys.stderr)
    # Un registre d'avant la règle §4 peut garder ses clés en clair : elles
    # passent dans le fichier de service au démarrage, une fois, et le journal ne
    # dit que le nombre — jamais un nom ni une valeur.
    migration = registre_fournisseurs.migrer()
    if migration:
        print(migration, file=sys.stderr)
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
    # Tranche 2 « mémoire du service » : un relevé par minute dans le dossier
    # de données ; au-delà du seuil, les sessions inactives se ferment, puis
    # les neuves sont refusées, et le téléphone est prévenu.
    try:
        seuil_mo = int(os.environ.get("OBSIA_UI_GARDE_MEMOIRE_MO", "") or garde_memoire.SEUIL_DEFAUT_MO)
    except ValueError:
        seuil_mo = garde_memoire.SEUIL_DEFAUT_MO
    try:
        pas_releve = float(os.environ.get("OBSIA_UI_RELEVE_PAS", "") or garde_memoire.PAS_DEFAUT)
    except ValueError:
        pas_releve = garde_memoire.PAS_DEFAUT
    garde = garde_memoire.Garde(
        reserve, config.dossier_donnees, seuil_mo=seuil_mo, pas=pas_releve,
        prevenir=lambda texte: ntfy.prevenir(config, texte, "interface", "garde mémoire", titre="mémoire haute"))
    reserve.garde = garde
    garde.demarrer()
    # Le relais réseau des sous-agents (2026-11-15, mode journal) : un fil
    # de l'interface, sa socket vit sous `$XDG_RUNTIME_DIR`. Le bac des
    # sous-agents ferme le réseau — tout ce qui sort passe par là, tout ce
    # qui passe y est consigné, et sans lui aucun sous-agent ne part.
    relais = module_relais.Relais(config.dossier_donnees)
    try:
        relais.demarrer()
    except Exception as exc:
        # POSIX seulement : pas de socket Unix utilisable sous Windows — le
        # relais s'éteint nommé au journal et le serveur démarre quand même
        # (sans lui, aucun sous-agent ne part, et chaque route le dit).
        # Sous Linux, un relais qui ne démarre pas reste fatal : une interface
        # qui ne sait pas servir ses sous-agents ne doit pas le taire.
        if not sys.platform.startswith("win"):
            raise
        print(f"relais indisponible : {exc}", file=sys.stderr)
    # Tranche 2 de la carte réseau : le relais demande à l'interface pour une
    # destination hors liste d'une conversation identifiée ; la suppression
    # d'une conversation ferme ses sockets.
    relais.arbitre = arbitre_reseau.fabriquer(magasin)
    magasin.fermeture_reseau = relais.fermer_ponts
    # Le pont `admin` (2026-11-24) : l'agent ssh de l'interface, à côté de la
    # socket du relais (même dossier 0700). Il n'est lancé, clés chargées, qu'à la
    # première commande d'une version « accès distant ».
    module_ssh_admin.demarrer(os.path.join(os.path.dirname(relais.chemin), "admin"))
    # Phase 22 : l'outil « proposer un sous-agent », servi par l'interface. Le
    # dossier de données porte le compte rendu intégral des sous-agents au-delà
    # de la borne (dossier `comptes-rendus/`).
    pupitre = sous_agents.Pupitre(dossier_donnees=config.dossier_donnees)
    # Phase 29 (US-86) : les tours qu'on peut arrêter, par conversation — un
    # drapeau d'arrêt et, dès qu'il existe, le fournisseur qui porte le tour.
    arretables: dict[str, list[dict]] = {}
    verrou_arretables = threading.Lock()
    pupitre.hote = config.hote
    pupitre.delai_decision = config.delai_permission

    #: Le terminal de l'interface (phase 15, US-16). **Un seul**, et c'est le
    #: registre qui le garantit : une page rechargée trois fois ne doit pas
    #: laisser trois shells à tourner sur la machine d'hébergement.
    terminaux = terminal.Registre()
    dependances = Dependances(
        config=config, magasin=magasin, registre_fournisseurs=registre_fournisseurs,
        env_fournisseurs=env_fournisseurs, registre_versions=registre_versions,
        registre_disposition=registre_disposition, efforts_exposes=efforts_exposes,
        reserve=reserve, pupitre=pupitre, terminaux=terminaux,
        arretables=arretables, verrou_arretables=verrou_arretables,
        # Tranche U1 : git résolu et commit en service figé, ici, au démarrage.
        mise_a_jour=module_mise_a_jour.Lecteur(),
        # Tranche U2 : comment l'interface a été lancée, systemctl résolu ici.
        redemarrage=module_redemarrage.detecter(),
        # Tranche U3 : le déployeur, systemctl résolu ici, son état relu à chaque lecture.
        deploiement=module_deploiement.Deploiement(),
        # La section « Tests » : l'unité des suites, systemctl résolu ici, son état relu à chaque lecture.
        tests=module_tests.Tests(),
    )


    serveur = ThreadingHTTPServer((config.hote, config.port), Gestionnaire)
    # Tout de suite : dès ici, une connexion au port attend d'être servie.
    relais.ecoute_de_l_interface = serveur.server_address[:2]
    # Isolation (2026-12-25) : une interface tuée net laisse ses agents isolés,
    # qui ne sont pas ses enfants. Le port est à nous : aucune autre interface ne
    # sert ces données, ce qui reste est bien un reste.
    # Une autre interface sur les mêmes données suit déjà ses commandes longues : les siennes restent.
    suivi = commandes_gardees.prendre(config.dossier_donnees)
    gardees = commandes_gardees.lire_tout(config.dossier_donnees) if suivi else []
    if suivi:
        garder = frozenset(g["identifiant"] for g in gardees)
        commandes_longues.arreter_les_restantes(config.dossier_donnees, garder)
    else:
        garder = None
        print("commandes longues : une autre interface les suit déjà", file=sys.stderr)
    isolation.arreter_les_restants(config.dossier_donnees, garder)
    # Le gestionnaire lit ce qu'il lui faut sur le serveur qui l'emploie ;
    # aucune requête n'est servie à ce moment.
    serveur.dependances = dependances
    dependances.orchestrateur = orchestrateur.Guetteur(dependances)
    dependances.orchestrateur.demarrer()
    # Phase 23 : arrêter l'interface referme les ponts gardés.
    fermer_serveur = serveur.server_close

    pupitre.port = serveur.server_address[1]

    def server_close():
        garde.arreter()
        dependances.orchestrateur.arreter()
        pupitre.tout_arreter()
        reserve.tout_fermer()
        relais.arreter()
        if suivi:
            suivi.close()
        fermer_serveur()

    serveur.server_close = server_close
    atexit.register(reserve.tout_fermer)
    atexit.register(pupitre.tout_arreter)
    # PR #211 : sorti sans passer par `server_close` (une suite qui finit,
    # notamment), le relais plie quand même ses affaires — socket et
    # dossier d'empreinte. Le tmpfs de l'utilisateur ne se remplit pas
    # d'un seul tenant à chaque passe de tests.
    atexit.register(relais.arreter)
    atexit.register(module_ssh_admin.arreter)
    # RG3 : hors de toute requête ; seul `deps` lui sert.
    reprise = Gestionnaire.__new__(Gestionnaire)
    reprise.server, reprise.deps = serveur, dependances
    reprise._reprendre_les_commandes(gardees)
    return serveur
