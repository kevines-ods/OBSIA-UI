# Cadrage — L'identité de session dans le relais, et la carte réseau

> **Statut** : proposé (2026-11-26), en attente de la relecture du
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

**D1 — Une socket par couple (pont, session).** L'interface demande déjà la
socket d'un pont au relais (`socket_du_pont`, en-tête `X-Obsia-Relais-Pont`).
Elle y ajoute l'identifiant de session (`X-Obsia-Relais-Session`) ; le relais
ouvre `pont-<empreinte(pont, session)>.sock` et retient la correspondance
socket → (pont, session). L'identité vient de la socket, **jamais d'un en-tête
posé dans le bac** : même garantie que le pont authentifié. Sans session
(appel hérité, tests), le comportement est celui d'aujourd'hui.

**D2 — Un arbitre dans le processus, pas un protocole.** Le relais tourne dans
le processus de l'interface (`server.py`, `module_relais.Relais(...)`). Sur une
destination hors liste **avec** une session connue, il appelle un arbitre
enregistré par le gestionnaire de sessions :
`arbitre(session, pont, hote, port) -> (accorde, raison)`. Pas de socket de
contrôle, pas de format à maintenir. Sans arbitre ou sans session : refus,
comme aujourd'hui (fail-closed).

**D3 — L'arbitre lit le niveau de la session.** Prudent : refus. Dangereux :
accord, consigné. Confiance / Autonome : une carte posée sur le tour en cours
de la session, par la voie existante (`magasin.demander_permission`), catégorie
nouvelle `reseau_hors_liste`, avec le même délai que les autres cartes
(`delai_permission`, 180 s par défaut). La connexion attend la réponse ;
personne ne répond : refus (« personne n'a répondu »).

**D4 — « Une fois » = cet `hôte:port`, pour le tour en cours.** Un
téléchargement ouvre plusieurs connexions vers le même hôte : une carte par
connexion serait ingérable. L'accord vaut pour la destination exacte jusqu'à
la fin du tour ; un autre hôte (redirection vers un CDN) refait une carte.
Rien n'est écrit dans `relais-liste-blanche.json`.

**D5 — Périmètre des ponts.** La carte concerne les ponts des outils de
l'agent : `direct`, `admin`, `mcp:*`. Les ponts ACP (`acp:claude`,
`acp:vibe`, `acp:opencode`) gardent leur liste fixe : leur télémétrie est
bloquée volontairement (2026-11-22) et ferait pleuvoir les cartes.

**D6 — Le journal porte la session.** Chaque ligne du relais gagne un champ
`session` (identifiant, jamais de contenu) et, pour une carte, son sort. La
vue S5 peut filtrer par conversation.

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
- Une carte réseau ne s'accorde **jamais** d'office en dessous de Dangereux.
- Les sockets d'une session se ferment avec la session ; le nombre de sockets
  ouvertes reste borné (plafond nommé, comme `PLAFOND_CONNEXIONS`).
- Rien de ce que la carte accorde n'entre dans la liste blanche persistante.

## Hors périmètre

- Le « toujours » (ajout persistant à la liste) : écarté par l'utilisateur.
- Les ponts ACP (D5).
- Le contenu des échanges : le relais ne lit toujours que l'hôte, le port et
  les octets, jamais un contenu ni une valeur d'en-tête.

## Questions ouvertes

1. **Sous-agents** : un sous-agent a son propre niveau (celui de sa version).
   Sa carte va-t-elle à la conversation qui l'a lancé, avec le niveau du
   sous-agent ? Proposition : oui — l'identité porte (session parente,
   sous-agent), la carte s'affiche dans la conversation parente.
2. **Outils qui abandonnent avant la réponse** (`curl`, fetch de Node) : ils
   verront un échec pendant que la carte attend. Proposition : l'accord reste
   valable pour le tour (D4), l'agent relance ; le cadre du prompt le dira.

## Tranches

| Tranche | Contenu | Livre |
| --- | --- | --- |
| T1 | refus lisible (403 qui se nomme, cadre du prompt) | **livrée** (PR #290) |
| T2 | D1 + D2 + D6, et le niveau Dangereux (accord d'office) | l'identité de session, testée de bout en bout |
| T3 | D3 + D4 : la carte réseau aux niveaux Confiance et Autonome | la carte, son délai, son « une fois » |
| T4 | questions ouvertes tranchées (sous-agents) | selon la réponse |
