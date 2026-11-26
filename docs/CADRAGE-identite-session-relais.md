# Cadrage — L'identité de session dans le relais, et la carte réseau

> **Statut** : proposé, version 2 (2026-11-26), en attente de la relecture du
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
conversations épuisent le relais. T2 livre donc `fermer_ponts(session)`,
appelée à la suppression, à l'archivage et à la remise à zéro d'une session ;
la fermeture des sockets **inactives** (aucune connexion depuis 30 minutes,
recréées à la demande) ; un plafond recalé et nommé (256 : des sockets
d'écoute, un descripteur chacune), dont le dépassement se dit au modèle
(« plafond des sockets du relais atteint »).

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
| `carte_posee` | Confiance / Autonome, première demande de cette destination dans ce tour | **403** « une carte est posée à la personne pour hôte:port ; relance après sa réponse » |
| `refuse` | Prudent, carte refusée, aucun tour en cours, sous-agent (jusqu'à T4) | **403** qui se nomme, raison précise |

Aucun fil n'attend 180 s : les plafonds de connexions ne servent plus de file
d'attente, et une page qui ouvre 40 connexions ne pose **qu'une** carte (les
suivantes : « carte déjà posée »). Les outils qui abandonnent vite (pip à 15 s,
`curl`, fetch de Node) échouent tout de suite, avec la raison, et l'agent
relance après la réponse.

**D4 — « Une fois » = cet `hôte:port`, pour ce tour.** L'accord se garde côté
gestionnaire, clé (session, identifiant de tour, `hôte:port`), et disparaît à
la fin du tour — le gestionnaire sait quand un tour finit, le relais n'a pas à
le savoir. Une carte non tranchée à la fin du tour expire. Rien n'entre dans
`relais-liste-blanche.json`.

**D4 bis — Le cran « sorties assumées » vaut pour le réseau.** Le cran existant
(2 heures, tableau Dangereux, « plus aucune carte ne se pose », `niveaux.py`)
couvre aussi les destinations hors liste. Pas de troisième portée pour la même
décision.

**D5 — Une carte réseau est un objet à part.** `demander_permission` n'a qu'un
emplacement par tour (`tour.permission`) et `permissions.classer` raisonne en
chemins et en zones. La carte réseau vit dans une **liste** du tour
(`tour.cartes_reseau`), affichée à part : destination `hôte:port`, pont, outil
demandeur, « Autoriser une fois » / « Refuser ». Une carte d'écriture et une
carte réseau coexistent. Le tour qui la reçoit : le dernier tour **en vol** de
la session ; aucun tour en vol (MCP persistant entre deux tours) → `refuse`,
« aucun tour en cours ».

**D6 — Périmètre des ponts.** La carte concerne `direct`, `admin`, `mcp:*`.
Les ponts ACP gardent leur liste fixe (télémétrie bloquée volontairement,
2026-11-22).

**D7 — Le journal porte l'identité.** Chaque ligne gagne `session` (et
`agent`), et pour une carte son verdict. La vue S5 filtre par conversation.

**D8 — Sous-agents, jusqu'à T4.** Ils ont leur propre identité (D1) mais **ni
carte ni accord d'office** : `refuse` hors de leur liste, quel que soit le
niveau du parent — le comportement d'aujourd'hui, rendu explicite.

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
- Une carte réseau ne s'accorde **jamais** d'office en dessous de Dangereux (hors cran « sorties assumées », D4 bis).
- Les sockets d'une session se ferment avec la session ou après inactivité ;
  leur nombre reste borné (D1 bis).
- Rien de ce que la carte accorde n'entre dans la liste blanche persistante.

## Hors périmètre

- Le « toujours » (ajout persistant à la liste) : écarté par l'utilisateur.
- Les ponts ACP (D5).
- Le contenu des échanges : le relais ne lit aucun contenu ; seulement
  l'hôte, le port, les octets et des jetons d'identité bornés (étiquette,
  pont, session — format contrôlé comme `_PONT_VALIDE`).

## Questions ouvertes

1. **Sous-agents (T4)** : leur carte dans la conversation parente, avec le
   niveau du sous-agent (aligné sur le cap selon le `visionnaire`). D8 tient
   d'ici là.

## Tranches

| Tranche | Contenu | Livre |
| --- | --- | --- |
| T1 | refus lisible (403 qui se nomme, cadre du prompt) | **livrée** (PR #290) |
| T2 | D1, D1 bis, D2, D7, D8 ; D3 sans carte : `accorde` (Dangereux, sorties assumées) ou `refuse` | l'identité de session et son cycle de vie, testés de bout en bout |
| T3 | D3 `carte_posee`, D4, D5 : la carte réseau aux niveaux Confiance et Autonome | la carte, son « une fois », son affichage |
| T4 | question ouverte 1 (sous-agents) | selon la réponse |
