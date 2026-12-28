# Cadrage — L'identité de session dans le relais, et la carte réseau

> *Amendement du 2026-12-28 (P3, « Les permissions en trois niveaux »)* : « Dangereux » et le
> cran « sorties assumées » n'existent plus. Les lignes et la décision D4 bis qui les citent sont
> caduques : une destination hors liste ne s'accorde plus jamais d'office.

> **Statut** : proposé, version 3 (2026-11-26) — validé sur le principe par l'utilisateur (relais non bloquant), en attente de la relecture du
> `visionnaire` (cap) et de l'accord de l'utilisateur. Ce document suit le
> patron des cadrages d'OBSIA-UI (`docs/CADRAGE.md`,
> `docs/CADRAGE-courrier-inter-agents.md`) : problème, décisions, règles, hors
> périmètre, tranches. La tranche 1 (refus lisible) est déjà livrée (PR #290).

## Problème

Le relais réseau (`obsia_ui/relais.py`) sait **quel pont** parle, par la
socket qui reçoit la connexion — `acp:claude`, `direct`, `mcp:searxng`…
(pont authentifié, 2026-11-24). Il ne sait pas **quelle conversation** parle :
deux sessions sur le même pont partagent la même socket. Conséquences :

- la liste blanche ne peut pas suivre le **niveau** de la session : aujourd'hui
  tout ce qui n'est pas listé est refusé, même au niveau Dangereux
  (`relais.autorise_pont`, égalité exacte, aucun niveau en entrée) ;
- un refus ne peut pas devenir une **carte** : on ne sait pas à quelle
  conversation la poser ;
- le journal du relais dit la version et le pont, pas la conversation : la
  vue S5 ne peut pas filtrer « ce que cette session a fait sur le réseau ».

Le cas réel qui l'a révélé (2026-11-26) : un agent sur un modèle direct a
cherché un modèle sur Hugging Face ; la recherche SearXNG a marché, la
lecture de la page trouvée a été refusée (`hors_liste`), et l'agent a conclu à
une panne. Les agents perdent une compétence de base — lire ce qu'ils
trouvent.

## Décisions de l'utilisateur (2026-11-26)

| Niveau | Destination hors de la liste du pont |
| --- | --- |
| **Prudent** | refusée — refus lisible (403 qui se nomme, livré en T1) |
| **Confiance**, **Autonome** | **carte réseau**, accord valable **une fois** (jamais « toujours ») |
| **Dangereux** | passe d'office, consignée au journal |

L'identité par session est un **socle** : elle servira à d'autres
fonctionnalités, au-delà de la carte réseau.

## Décisions techniques proposées

> Version 2 (2026-11-26), après la relecture adverse du `contradicteur`
> (2 bloquants, 4 à corriger, 3 à discuter) et le contrôle de cap du
> `visionnaire` (« rapproche »). Le changement de fond : **le relais ne retient
> jamais une connexion** en attendant une carte.

**D1 — Une socket par identité (pont, session, agent).** L'interface demande
déjà la socket d'un pont (`socket_du_pont`, en-tête `X-Obsia-Relais-Pont`) ;
elle y ajoute l'identité `X-Obsia-Relais-Session` (session, et `principal` ou
l'identifiant d'un sous-agent). Le relais ouvre
`pont-<empreinte(pont, session, agent)>.sock` et retient socket → identité.
L'identité se lit à la socket, **jamais à un en-tête posé dans le bac** (même
garantie que le pont authentifié). Sans identité (appels hérités, tests) :
comportement d'aujourd'hui.

**D1 bis — Cycle de vie et plafond des sockets.** Aujourd'hui `PLAFOND_PONTS =
32` (`relais.py`), sans aucune fermeture unitaire ; une session réelle demande
6 à 9 ponts (`direct`, `admin`, chaque `mcp:*` à `bac.reseau`, `acp:*`) : cinq
conversations épuisent le relais. T2 livre donc un **compteur de détenteurs**
par socket : `socket_du_pont` le prend (un bac qui démarre, un MCP qui s'ouvre)
et le rend dans un `finally` autour de la vie du processus ; un nettoyage de fin
de tour rend ce que tient encore un processus mort (OOM, `SIGKILL`) ;
`liberer_pont` le rend (le bac fini, le MCP fermé — sur le chemin direct, à la
fin de chaque tour) ; la socket se ferme quand son dernier détenteur l'a
rendue, et `fermer_ponts(session)` vide tout à la suppression, à l'archivage
ou à la remise à zéro. **Jamais de fermeture pour inactivité** : un bac
monte la socket par son inode (`--ro-bind`) et ne la redemande pas — la
recréer sous lui le couperait sans un mot. Plafond recalé et nommé (256),
dépassement dit au modèle (« plafond des sockets du relais atteint »). Le nom
d'une socket reste un condensé (`pont-<16 hex>.sock`), jamais l'identité en
clair : le chemin tient loin sous la limite d'environ 108 octets. Les sockets
d'écoute se servent d'**une seule** boucle d'attente (sélecteur), pas d'un fil
par socket.

**D2 — Un arbitre dans le processus, pas un protocole.** Le relais tourne dans
le processus de l'interface. Sur une destination hors liste **avec** une
identité, il appelle `arbitre(identite, pont, hote, port) -> verdict`,
enregistré par le gestionnaire de sessions. Sans arbitre ou sans identité :
refus lisible, comme aujourd'hui (fail-closed).

**D3 — Le verdict ne bloque jamais la connexion.** L'arbitre rend aussitôt l'un
de trois verdicts ; le relais répond tout de suite :

| Verdict | Quand | Réponse |
| --- | --- | --- |
| `accorde` | niveau Dangereux, cran « sorties assumées » actif, ou accord « une fois » déjà donné pour ce tour | tunnel ouvert, consigné |
| `carte_posee` | Confiance / Autonome, première demande de cette destination dans ce tour | **403** « une carte est posée à la personne pour hôte:port ; continue sans cette destination, et relance quand elle aura répondu — au besoin au message suivant » |
| `refuse` | Prudent, carte refusée, aucun tour en cours, sous-agent hors du cadre de D9 | **403** qui se nomme, raison précise |

Aucun fil n'attend 180 s : les plafonds de connexions ne servent plus de file
d'attente, et une page qui ouvre 40 connexions ne pose **qu'une** carte (les
suivantes : « carte déjà posée »). Les outils qui abandonnent vite (pip à 15 s,
`curl`, fetch de Node) échouent tout de suite, avec la raison, et l'agent
relance après la réponse.

**D4 — « Une fois » = cette destination, pour ce tour et le suivant.** L'accord
se garde côté gestionnaire, clé (session, pont, `hôte:port`), avec le tour où
la carte a été posée ; il vaut pour ce tour **et le tour suivant de la même
session**, et jamais plus de 30 minutes après la carte, puis disparaît. Pourquoi le suivant : un modèle qui reçoit
`carte_posee` peut finir son tour (« j'attends ta réponse ») ; si la carte
mourait avec lui, la relance poserait une carte neuve, sans fin. Une carte
reste tranchable tant que son accord pourrait servir. Le pont est dans la
clé : autoriser `mcp:searxng` vers un hôte n'autorise pas `direct` vers le
même. Rien n'entre dans `relais-liste-blanche.json`.

**D4 bis — Le cran « sorties assumées » vaut pour le réseau.** Le cran existant
(2 heures, tableau Dangereux, « plus aucune carte ne se pose », `niveaux.py`)
couvre aussi les destinations hors liste. Pas de troisième portée pour la même
décision.

**D5 — Une carte réseau est un objet à part.** `demander_permission` n'a qu'un
emplacement par tour (`tour.permission`) et `permissions.classer` raisonne en
chemins et en zones. La carte réseau vit dans une **liste** du tour
(`tour.cartes_reseau`), affichée à part : destination `hôte:port`, pont, outil
demandeur, « Autoriser une fois » / « Refuser ». Une carte d'écriture et une
carte réseau coexistent ; deux outils qui demandent la même destination
posent deux cartes (le pont est dans la clé) : voulu — on consent à un outil
qui sort, pas seulement à une destination. Le tour qui la reçoit : celui
de l'**agent de l'identité** (une délégation fait voler deux tours à la fois —
le parent et le délégué) ; aucun tour en vol pour cet agent → `refuse`,
« aucun tour en cours ». Sur le chemin direct les MCP se ferment à la fin de
chaque tour : ce cas vise les réveils (courrier, compte rendu de sous-agent)
et les restes. La carte reste affichée sur son tour dans le fil (les tours ne
disparaissent pas) et s'y tranche tant que son accord peut servir ; au-delà,
elle se marque « expirée », comme une carte d'écriture sans réponse.

**D6 — Périmètre des ponts.** La carte concerne `direct`, `admin`, `mcp:*`.
Les ponts ACP gardent leur liste fixe (télémétrie bloquée volontairement,
2026-11-22).

**D7 — Le journal porte l'identité.** Chaque ligne gagne `session` (et
`agent`), et pour une carte son verdict. La vue S5 filtre par conversation.

**D8 — Sous-agents, jusqu'à T4.** Ils ont leur propre identité (D1) mais **ni
carte ni accord d'office** : `refuse` hors de leur liste, quel que soit le
niveau du parent — le comportement d'aujourd'hui, rendu explicite.

**D9 — Sous-agents : leur carte dans la conversation parente (T4, décision
de l'utilisateur 2026-11-27).** D8 est remplacé ainsi :

- l'arbitre lit le **niveau du sous-agent**, pas celui du parent : Prudent
  → `refuse` ; Confiance / Autonome → `carte_posee` ; Dangereux → `accorde` ;
- la carte s'affiche **dans le fil de la conversation parente**, nommée « le
  sous-agent <nom> demande hôte:port » ; un accord « une fois » vaut pour
  **ce sous-agent** (clé pont + identité sa- + destination), jamais pour le
  parent ni pour un autre sous-agent ;
- le tour de référence de D4 est le **tour du parent en vol** au moment de la
  pose : aucun tour parent en vol = `refuse` (comme D3) ;
- périmètre : ponts `direct` et `mcp:*` seulement. **Le pont `admin` reste
  fermé à tout sous-agent** — le travail distant passe par le courrier à
  l'`administrateur`, que la personne ouvre elle-même ;
- la recherche web native des sous-agents (`WEB_OUVERT`, refusée à tous les
  niveaux) n'est pas rouverte : D9 ne concerne que les connexions qui passent
  par le relais.

**D9 bis — Ce que D9 demande au code (relecture contradicteur, 2026-11-27).**

- **Une identité par lancement** : `sa-<version>-<jeton court>`, et non plus
  `sa-<version>` — deux sous-agents de la même version ne partagent ni carte,
  ni accord, ni ligne de journal ;
- **le niveau est déclaré au lancement** : le gestionnaire inscrit au magasin
  (identité sa- → niveau, nom affiché) quand il lance le sous-agent et l'en
  retire à la fin, comme les détenteurs de D1 bis. L'arbitre le lit là, par le
  `magasin` qu'il reçoit déjà : `fabriquer(magasin)` ne change pas, et une
  identité sa- inconnue du magasin = `refuse` ;
- **la carte cherche le tour du parent** : pour une identité sa-, `carte_reseau`
  prend le tour en vol **de l'agent principal de la conversation**
  (`session.agent`), jamais celui d'un délégué (D5 : deux tours en vol) ni
  un tour au nom sa- — le sous-agent n'a pas de tour à lui ;
- **la carte et l'accord portent l'identité** : la carte garde son `identite`,
  et la recherche d'un accord compare (pont, destination, **identité**) ;
  un accord du parent ne sert pas au sous-agent, ni l'inverse ;
- sous-agent toujours en marche quand le parent n'a plus de tour en vol :
  `refuse` (D3), le refus le dit ; la réserve du `visionnaire` (un réveil côté
  parent) reste hors de T4.

## Ce que l'identité de session ouvre ensuite (hors de ce chantier)

- couper le réseau d'**une** conversation (arrêt, abus) sans toucher aux
  autres ;
- un plafond de connexions ou d'octets **par session** ;
- la vue « ce que cette conversation a fait sur le réseau », et son export
  avec le carnet ;
- attribuer une sortie réseau à un sous-agent **et** à la conversation qui
  l'a lancé.

## Règles

- L'identité ne s'affirme jamais depuis le bac : elle se lit à la socket.
- Fail-closed partout : session inconnue, arbitre absent, carte expirée →
  refus lisible (403 qui se nomme).
- Le cadre du prompt dit qu'un 403 « carte posée » se relance après la
  réponse de la personne, au besoin au message suivant.
- Une carte réseau ne s'accorde **jamais** d'office en dessous de Dangereux (hors cran « sorties assumées », D4 bis).
- Les sockets se ferment quand leur dernier détenteur les rend, ou avec la
  session — jamais pour inactivité ; leur nombre reste borné (D1 bis).
- Rien de ce que la carte accorde n'entre dans la liste blanche persistante.

## Hors périmètre

- Le « toujours » (ajout persistant à la liste) : écarté par l'utilisateur.
- Les ponts ACP (D5).
- Le contenu des échanges : le relais ne lit aucun contenu ; seulement
  l'hôte, le port, les octets et des jetons d'identité bornés (étiquette,
  pont, session — format contrôlé comme `_PONT_VALIDE`).

## Questions ouvertes

1. ~~Sous-agents (T4)~~ : tranchée par D9 (2026-11-27).

## Tranches

| Tranche | Contenu | Livre |
| --- | --- | --- |
| T1 | refus lisible (403 qui se nomme, cadre du prompt) | **livrée** (PR #290) |
| T2 | D1, D1 bis, D2, D7, D8 ; D3 sans carte : `accorde` (Dangereux, sorties assumées) ou `refuse` | **livrée** (PR #292) |
| T3 | D3 `carte_posee`, D4, D5 : la carte réseau aux niveaux Confiance et Autonome | **livrée** (PR #293) |
| T4 | D9 : la carte réseau des sous-agents, dans la conversation parente, au niveau du sous-agent | **livrée** (PR #296) |
