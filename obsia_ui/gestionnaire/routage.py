"""La carte des routes du serveur, et les notes qui vont avec.

QR d'appairage (exception documentée dans docs/STACK.md).

Routes :
  GET  /                        l'interface (obsia_ui/static/app.html) — sans jeton : une coquille sans donnée
  GET  /fonts/<nom>              les trois polices auto-hébergées de l'interface
  GET  /agents                   liste des agents du coffre (US-5)
  GET  /agents-cli                les agents CLI de la machine et leur état (US-32)
  GET  /appairage                 QR code + URL pour rejoindre depuis le téléphone
  GET  /bornes                    le réglage des bornes de sortie (tranche 2b) :
                                  niveau, bornes (MCP, sous-agent), source
  POST /bornes                    l'enregistre : {"niveau": "serre"|"normal"|
                                  "large"|"personnalise", "mcp"?, "sous_agent"?}
                                  — 400 et rien d'écrit sur un réglage refusé
  GET  /chantiers                 les chantiers en cours du coffre, et celui du jour
  POST /chantiers/deplie          déplie ou replie un projet du menu (US-110) :
                                  {"carnet", "deplie": bool} — pour tous les
                                  appareils ; replié par défaut
  GET  /projets/configuration?projet=…
                                 la configuration d'un projet (O1, US-111) : son
                                  équipe, agent par agent — version réglée, état,
                                  version sur laquelle un carnet s'ouvrira
  POST /projets/configuration     règle un agent de l'équipe (US-112) : {"projet",
                                  "agent", "version"} — version vide : le retire ;
                                  rangée au dossier de données, jamais au coffre ;
                                  ou des réglages simples : {"projet",
                                  "seuil_reinitialisation"?, "niveau"?,
                                  "priorite"?, "carnets_actifs_max"?}
  GET  /orchestration             l'interrupteur global (US-123) : {active, erreur}
  POST /orchestration             l'allume ou l'éteint : {"active": bool}
  GET  /orchestrateur             son modèle, les fournisseurs possibles, les
                                  projets suivis, la file d'attente, les messages
                                  à valider et son journal (US-116 à US-119)
  POST /orchestrateur             choisit son modèle : {"outil", "modele"} —
                                  outil vide : aucun, et aucun cycle ; ou règle
                                  ses accords permanents : {"accords": [...]}
  POST /orchestrateur/messages    valide ou refuse en lot ses messages (US-118) :
                                  {"decisions": [{"id", "decision":
                                  "envoyer"|"refuser", "texte"?}]} — un message
                                  validé part en tour signé, conversation libre
  GET  /coffre/recherche?q=…&limite=20&chemin=…
                                 cherche dans les notes du coffre, en lecture
                                 seule (T4-1), notes .md/.txt seulement
                                 (champ « portee ») ; erreurs {"erreur", "code"}
  POST /demandes                 dépose une demande (T4-2) : {"instruction",
                                   "origine", "agent"?, "fournisseur"?, "modele"?,
                                   "niveau"?} — crée la session, poste le premier
                                   tour, répond sans attendre ; niveau plafonné
  GET  /demandes                  la file des demandes, avec leur état
  GET  /relais-journal?n=…&version=…  les N dernières lignes du journal du relais (S5) :
                                  horodatage, version, hôte, port, octets, durée, refus — jamais
                                  de contenu, d'en-tête ni d'URL ; un journal absent ou vide le dit
  GET  /mise-a-jour               la section « Mise à jour », en lecture seule (U1) :
                                  le clone, le commit en service (HEAD du démarrage),
                                  « redémarrage nécessaire », « version locale
                                  modifiée », les 5 dernières fusions, la
                                  disponibilité — aucun fetch ; refus nommés
  POST /mise-a-jour/mode          le mode du déployeur (U3) : {"confirmation":
                                  "changer-de-mode", "mode": "auto"|"manuel"} ;
                                  écriture atomique, copie datée, restauration
                                  rendue ; 409 si grisé (raisons)
  POST /mise-a-jour/demande       « Mettre à jour » (U3) : {"confirmation":
                                  "mettre-a-jour"} ; 202 et l'identifiant ; la
                                  ligne de trace se suit par GET
                                  /mise-a-jour?demande=<id>
  POST /mise-a-jour/redemarrage   redémarre l'interface (U2) : {"confirmation":
                                  "redemarrer"}, jeton en en-tête seulement ; 202
                                  puis le geste, hors du fil ; 409 sans lanceur
                                  connu ; le GET de cette route rend 405
  GET  /demandes/<id>             une demande : état, dernier message, accord en attente
  GET  /sessions                 liste des sessions actives (US-11)
  POST /sessions                  en crée une : {"version"}, {"chantier"}, ou
                                   {"agent", "fournisseur", "modele"} — cf. plus bas
  GET  /sessions/<id>              état courant (tous les tours, US-9 en germe)
  POST /sessions/<id>/tours        lance un tour : {"instruction"}
  POST /flux/cookie               le cookie de flux (204), jeton en en-tête : il
                                  n'ouvre que les flux, `EventSource` n'ayant pas d'en-tête
  GET  /sessions/<id>/events       flux SSE de l'état en direct (US-2, US-4) ; jeton en
                                  en-tête ou cookie de flux, jamais dans l'URL
  POST /sessions/<id>/permission   transmet la décision sur une demande
  POST /sessions/<id>/arret-commande  arrête la commande du harnais en cours (H4)
                                    d'agir : {"id", "accepte": bool} (US-14)
  POST /sessions/<id>/relais       relaie après un tour en erreur (R1, US-95) :
                                    {"version"} du même agent, la même comprise ;
                                    la reprise part au message suivant ; 409 si un
                                    tour tourne ou qu'un relais attend déjà
  POST /sessions/<id>/reinitialisation
                                    vide le fil sans fermer la session (US-27,
                                    phase 12) — rien à envoyer ; 409 tant qu'un
                                    tour tourne
  POST /sessions/<id>/courrier     la décision sur un message annoncé (tranche 2
                                    du courrier) : {"tour", "decision":
                                    "envoyer"|"renoncer"} — `envoyer` écrit le
                                    message dans `_MAINTENANCE/courrier/`, son
                                    aperçu daté et la ligne de journal
  POST /sessions/<id>/tache        la décision sur une tâche planifiée proposée :
                                   {"tour", "decision": "ecrire"|"renoncer"}, puis
                                   {"tour", "decision": "activer"|"plus_tard"}
  POST /sessions/<id>/carte-reseau la décision sur une carte réseau (T3,
                                   D5) : {"tour", "carte", "decision":
                                   "autoriser"|"refuser"} — un accord « une
                                   fois », gardé en mémoire de session, jamais
                                   dans la liste blanche
  POST /sessions/<id>/lu           un écran a montré ce tour (M2, US-102) :
                                   {"tour"} — lu sur tous les appareils ;
                                   un tour plus ancien que le lu ne le
                                   fait pas reculer
  POST /sessions/<id>/courrier-traite
                                   le geste « Traiter » d'un message reçu
                                   (tranche 3b) : {"tour", "nom"} — pose
                                   `traité:` daté et signé de la personne, puis
                                   range le fichier dans `MEMOIRES/courrier/`
                                   selon §7.4 (aperçu, copie datée, journal)

**Trois routes écrivent dans le coffre, et trois seulement : l'envoi d'un message,
le geste qui le traite, et une tâche planifiée accordée (`carte_tache`).** Jusqu'à la
phase 5, l'interface validait le bloc ```action d'un agent et écrivait le
fichier à sa place. Ce chemin est retiré, pas doublé (phase 6, US-14, critère
16) : une demande d'agir est désormais *transmise* à l'agent, qui écrit
lui-même, avec ses propres outils — la seule chose que cette interface
transmette est un accord ou un refus. L'exception est l'annexe
`contrat-courrier.md`, et elle est étroite : la personne vient de lire
l'aperçu **complet** du fichier sur la carte, la requête ne porte qu'un
identifiant de tour et un mot, le `de:` est posé par la conversation et jamais
par l'écran ni par le bloc, et la destination est la boîte
`_MAINTENANCE/courrier/` — trois choses, pas quatre. Le geste « Traiter » est
l'autre bout du même canal, et il est plus étroit encore : la requête ne porte
qu'un nom de fichier **déjà reçu par ce tour** (la liste blanche est le tour
lui-même), la marque `traité:` est une exemption bornée du §7.4, et le
déplacement vers `MEMOIRES/courrier/` passe par l'aperçu, la copie datée et
la consignation du même §7.4 — jamais d'effacement, jamais d'écrasement. (Les
sessions, elles,
s'écrivent dans le dossier de données de l'interface depuis la phase 2 : ce
n'est pas le coffre, et la remise à zéro de la phase 12 en est un usage de
plus, pas une exception nouvelle.)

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

ROUTES_GET = {
    tuple(["mcp"]): "_get_mcp",
    tuple(["coffre"]): "_get_coffre",
    tuple(["coffre", "fichier"]): "_get_coffre",
    tuple(["coffre", "recherche"]): "_get_recherche_coffre",
    tuple(["agents"]): "_get_agents",
    tuple(["versions"]): "_get_versions",
    tuple(["versions", "mcp"]): "_get_mcp_proposes",
    tuple(["disposition"]): "_get_disposition",
    tuple(["outils", "modeles"]): "_get_modeles_des_outils",
    tuple(["agents-cli"]): "_get_agents_cli",
    tuple(["appairage"]): "_get_appairage",
    tuple(["bornes"]): "_get_bornes",
    tuple(["terminal"]): "_get_terminal",
    tuple(["terminal", "sortie"]): "_get_sortie_terminal",
    tuple(["chantiers"]): "_get_chantiers",
    tuple(["chantiers", "carnet"]): "_get_carnet",
    tuple(["projets", "configuration"]): "_get_configuration_projet",
    tuple(["orchestration"]): "_get_orchestration",
    tuple(["orchestrateur"]): "_get_orchestrateur",
    tuple(["fournisseurs"]): "_get_fournisseurs",
    tuple(["favoris"]): "_get_favoris",
    tuple(["sessions"]): "_get_sessions",
    tuple(["voix"]): "_get_voix",
    tuple(["voix", "reglages"]): "_get_reglages_voix",
    tuple(["demandes"]): "_get_demandes",
    tuple(["relais-journal"]): "_get_relais_journal",
    tuple(["mise-a-jour"]): "_get_mise_a_jour",
    tuple(["mise-a-jour", "redemarrage"]): "_get_geste_refuse",
    tuple(["mise-a-jour", "mode"]): "_get_geste_refuse",
    tuple(["mise-a-jour", "demande"]): "_get_geste_refuse",
    tuple(["tests"]): "_get_tests",
    tuple(["tests", "passer"]): "_get_geste_refuse",
}

ROUTES_POST = {
    tuple(["favoris"]): "_post_favoris",
    tuple(["flux", "cookie"]): "_post_flux_cookie",
    tuple(["favoris", "retrait"]): "_post_favoris",
    tuple(["bornes"]): "_post_bornes",
    tuple(["terminal"]): "_post_terminal",
    tuple(["terminal", "frappe"]): "_post_pilotage_terminal",
    tuple(["terminal", "taille"]): "_post_pilotage_terminal",
    tuple(["terminal", "fermeture"]): "_post_pilotage_terminal",
    tuple(["sessions"]): "_post_sessions",
    tuple(["demandes"]): "_post_demandes",
    tuple(["voix", "ecoute"]): "_post_ecoute",
    tuple(["voix", "reglages"]): "_post_reglages_voix",
    tuple(["voix", "test"]): "_post_test_voix",
    tuple(["chantiers", "deplie"]): "_post_deplie",
    tuple(["projets", "configuration"]): "_post_configuration_projet",
    tuple(["orchestration"]): "_post_orchestration",
    tuple(["orchestrateur"]): "_post_orchestrateur",
    tuple(["orchestrateur", "messages"]): "_post_messages_orchestrateur",
    tuple(["disposition"]): "_post_disposition",
    tuple(["disposition", "defaut"]): "_post_disposition_defaut",
    tuple(["mise-a-jour", "redemarrage"]): "_post_redemarrage",
    tuple(["mise-a-jour", "mode"]): "_post_mode",
    tuple(["mise-a-jour", "demande"]): "_post_demande",
    tuple(["tests", "passer"]): "_post_tests_passer",
}

SESSIONS_POST = {
    "tours": "_post_tours",
    "permission": "_post_permission",
    "version": "_post_version",
    "relais": "_post_relais",
    "modele": "_post_modele",
    "arret": "_post_arret",
    "arret-commande": "_post_arret_commande",
    "reinitialisation": "_post_reinitialisation",
    "niveau": "_post_niveau",
    "nom": "_post_nom",
    "suppression": "_post_suppression",
    "courrier": "_post_courrier",
    "courrier-traite": "_post_courrier_traite",
    "tache": "_post_tache",
    "carte-reseau": "_post_carte_reseau",
    "lu": "_post_lu",
}
