# Cadrage — les versions d'agent et le choix du modèle

Statut : décidé (2026-12-09), option C. M1, M2a (favoris) et M2b (ligne
« Modèle » du « + ») livrées et relues ; M3 et M3 bis (défaut par agent)
livrées ; M4 (icône par agent) abandonnée le 2026-12-10.

## Problème

Aujourd'hui, pour parler à `assistant` avec un autre modèle, il faut une
**version** : une fiche nommée (« assistant opus », « assistant mistral »…) que
l'on crée au panneau Agents, puis que l'on choisit dans le « + ». Chaque modèle
essayé ajoute une version. La liste grossit. Ce que la personne veut le plus
souvent, c'est **changer de modèle** en gardant la conversation, comme le fait
déjà la reprise (« Continuer la conversation »).

La question de l'utilisateur (2026-12-09) : faut-il garder les versions, ou
mettre un simple **sélecteur de modèle dans le « + »**, qui change de modèle
et réinjecte le contexte ?

Le repère visuel des agents (une icône par agent) a été abandonné le
2026-12-10 : le nom de l'agent, déjà écrit, suffit.

## Ce qu'une version porte aujourd'hui

Les champs viennent de `obsia_ui/versions.py`. Le registre est
`versions.json`, dans le dossier de données.

| Champ | Rôle | Changeable en cours de conversation ? |
| --- | --- | --- |
| `agent` | l'agent OBSIA (sa fiche, son prompt) | non : nouvelle conversation |
| `outil` | `acp:<harnais>`, `openai_compat` ou `enregistre:<fournisseur>` | oui, par changement de version |
| `modele` | le modèle | oui, par changement de version |
| `niveau` | autorisation par défaut (prudent → dangereux) | **déjà** réglable dans le « + » |
| `mcp` | les MCP branchés | non |
| `effort` | aucun / faible / normal / élevé | non |
| `outils_harnais`, `acces_distant` | terminal et réseau pour les outils non ACP | non |
| `catalogue` | `agent` ou `sous-agent` | — |
| `defaut` | la version proposée à l'ouverture | — |

## Ce qui dépend des versions

- **La conversation.** `session.version` / `version_id`. Le changement passe
  par `_changer_version` (`gestionnaire/versions.py`). Il exige le même
  agent ; il refuse une équipe rappelée et une version de sous-agent. Il
  applique la reprise « continuer » ou « vierge » (`session.changer_version`).
- **Le « + »** liste les versions de l'agent, tous outils confondus
  (DESIGN §14 bis). Une question de reprise s'ouvre si le fil n'est pas vide.
- **Les équipes.** Une ligne de membre s'écrit `version:<nom> | rôle` ou
  `agent | outil | modele | rôle` (`equipes.py`).
- **Les sous-agents** ne voient que les versions du catalogue `sous-agent`
  (`gestionnaire/agents.py`, `gestionnaire/mcp.py`).
- **Les MCP et l'effort** se lisent sur la version au lancement d'un tour
  (`gestionnaire/sessions.py`).
- **La garde des MCP réservés sans shell** (`gmail`) dépend de l'outil. Une
  version ACP, ou une avec `outils_harnais`, a un terminal : `gmail` y est
  refusé (`a_un_shell`). **Changer d'outil peut donc rendre un MCP interdit.**

## Le constat

Une version mélange deux choses :

1. **Le moteur** : outil + modèle. On veut le changer souvent, en pleine
   conversation.
2. **Le poste de travail** : MCP, effort, terminal, réseau, niveau par
   défaut. On le règle rarement, et il dépend surtout de l'agent.

La reprise existe déjà et marche : le « sélecteur de modèle » proposé par
l'utilisateur, c'est `changer_version` sans avoir à créer de fiche.

## Options

**A — Sélecteur de modèle dans le « + », les versions restent.**
Le « + » gagne une ligne « Modèle : … ». Elle liste les modèles des
fournisseurs configurés et des ponts ACP. Choisir un modèle change l'outil et
le modèle de la conversation seulement, avec la même question de reprise. MCP,
effort et terminal restent ceux de la version d'origine. Pas de migration ;
équipes et sous-agents inchangés. Inconvénient : deux notions côte à côte
(version et modèle), et la garde `gmail` doit refuser un modèle qui ouvrirait
un shell.

**B — Les versions disparaissent.**
Le poste de travail (MCP, effort, terminal, réseau, niveau par défaut) passe
**sur l'agent** : un réglage par agent au panneau Agents. Le moteur se choisit
à l'ouverture et dans le « + ». Il faut migrer `versions.json` vers un réglage
par agent, plus un modèle par défaut. Il faut aussi réécrire les équipes
`version:<nom>` en `agent | outil | modele` et refaire le catalogue des
sous-agents. Le modèle est le plus simple à l'usage, mais le chantier est
lourd. Les versions qui différaient par leurs MCP pour un même agent seraient
perdues.

**C — Hybride : le modèle au « + », les versions deviennent des préréglages
facultatifs.** (recommandé)
- Chaque agent a **un** poste de travail par défaut : la version `defaut`
  actuelle, ou la première de l'agent.
- Le « + » propose **le modèle** (comme en A) et, plus discrètement,
  **« Préréglages »** : les versions existantes, renommées, pour ceux qui
  veulent un poste différent (par exemple « assistant sans shell, avec
  gmail »).
- Créer une version n'est plus nécessaire pour essayer un modèle. Les
  versions existantes restent valides, sans migration forcée.
- Équipes et sous-agents gardent `version:<nom>`. La forme
  `agent | outil | modele` existe déjà pour qui veut s'en passer.

## Décisions techniques proposées (option C)

**V1 — Le modèle dans le « + ».**
- Une ligne « Modèle : <nom> ▾ » dans le menu « + », au-dessus du niveau.
- Liste : les modèles des fournisseurs configurés (`GET /outils/modeles`,
  déjà là), groupés par fournisseur, puis les ponts ACP. Le modèle en cours
  est coché.
- Choisir : même question de reprise que pour une version (Continuer /
  contexte vierge / Annuler), même avis dans le fil (« Modèle : mistral-large
  — reprise de n échanges »).
- Serveur : une route `POST /sessions/<id>/modele` `{outil, modele, reprise}`.
  Elle reprend les gardes de `_changer_version` : équipe rappelée, outil
  disponible, fil occupé (409). Elle change `fournisseur` / `modele` /
  `modele_outil` sans toucher `version_id`.
- La session retient qu'elle a un moteur **surchargé** (`moteur_libre: true`),
  pour que le panneau et la reprise disent « version X, modèle Y ».
- **Garde shell** : si le nouvel outil donne un terminal et que la version
  porte un MCP réservé sans shell, refus avec la raison
  (`raison_reserve_sans_shell`). Le modèle est grisé dans la liste, avec son
  explication au survol et au toucher.
- Au tour, en plus : un tour qui passe par un pont ACP n'envoie **jamais** un
  MCP réservé sans shell, quelle que soit la version chargée (moteur changé à
  la volée, version éditée après l'ouverture, version devinée d'un tour
  délégué). Le tour le dit, et la coche de la version reste. Éprouvé avec le
  faux pont `tests/fake_agent_acp.py` (relecture M1, n° 1 et 2).
- `moteur_libre` n'est pas rangé dans la session : il se calcule à la lecture,
  contre la version telle qu'elle est, et ne sert qu'à l'affichage
  (relecture M1, n° 3).

**Pour M2, relevé par la relecture de M1 :**
- l'événement `modele_change` porte `fournisseur`, `modele` et
  `modele_outil` ; la signature du menu « + » (`coque.js`) doit y ajouter
  `fournisseur`, `modele`, `modele_outil` et `moteur_libre`, sinon il ne se
  redessine pas ;
- la configuration « reste » : une version directe locale avec terminal et
  accès distant, passée sur un modèle distant, donne ces outils au modèle
  distant (le niveau reste jugé sur le modèle du tour). La question de reprise
  le dit quand c'est le cas.

**V2 — Les versions restent des versions.** Le mot ne change pas (décision
2026-12-09). Le « + » montre la ligne « Version » seulement si l'agent en a
plus d'une. Choisir une version applique **toute** sa configuration, modèle
compris : un modèle changé à la volée est alors abandonné.

**V2 bis — Les favoris.** Le panneau Fournisseurs gagne une case « favori »
par modèle. Le « + » ne liste que les favoris (plus le modèle en cours s'il
n'en est pas). Aucun favori : le « + » le dit et renvoie au panneau.

**V3 — Le modèle par défaut est fixé par agent** (décision 2026-12-09) :
c'est celui de la version par défaut de l'agent. Le formulaire « Nouvelle
conversation » (étape 3 de DESIGN §1 bis) le montre dans son résumé ; le
changer se fait dans les options repliées ou ensuite dans le « + ».

**V4 — Le repère d'agent.** Abandonné le 2026-12-10 : le nom de l'agent,
déjà écrit, suffit ; une icône n'ajouterait ni clarté ni compréhension.

## Hors périmètre

- Changer d'**agent** en cours de conversation : c'est toujours une nouvelle
  conversation.
- Changer le moteur d'un membre d'équipe rappelée.
- Supprimer `versions.json` ou réécrire les équipes existantes.
- Choisir MCP ou effort conversation par conversation (ils restent sur le
  préréglage).

## Risques

- **Reprise entre outils.** Passer d'un pont ACP à `openai_compat` transmet
  la transcription, sans le raisonnement ni l'état du harnais. C'est déjà le
  cas avec les versions ; à redire dans la question.
- **Coût.** Un gros fil réinjecté dans un modèle payant coûte cher. La
  question de reprise donne déjà le nombre d'échanges transmis.
- **Effort.** Un effort réglé pour un modèle peut ne pas exister sur l'autre.
  Les efforts exposés se retiennent par (agent, modèle) : on retombe à
  « normal » si la valeur n'existe pas, et l'avis le dit.

## Tranches

| Tranche | Contenu | Livre |
| --- | --- | --- |
| M1 | Route `POST /sessions/<id>/modele`, gardes, `moteur_libre` calculé, événement `modele_change` ; `tests/test_changer_de_modele.py` | livrée et relue (2026-12-09) |
| M2a | Favoris au panneau Fournisseurs (`favoris.json`, `/favoris`) ; `tests/test_favoris.py` | livrée (2026-12-09) |
| M2b | Ligne « Modèle » dans le « + », liste des favoris, reprise, garde shell grisée ; `tests/test_modele_plus.py` (téléphone) | livrée (2026-12-09) |
| M3 | Version de départ présélectionnée par agent, son modèle au résumé de « Nouvelle conversation » ; `tests/test_nouvelle_session.py` | livrée (2026-12-10) |
| M3 bis | Défaut par agent : l'étoile ☆ du panneau Agents fixe la version de départ d'un agent (`POST /versions/defaut-agent`, `defauts_agents` dans `versions.json`), devant la version par défaut commune, pour « Nouvelle session », les conversations de chantier et les tours délégués à cet agent sans version nommée (comportement choisi, relecture du 2026-12-10) ; relu, constats corrigés ; `tests/test_defaut_par_agent.py` | livrée (2026-12-10) |
| M4 | Icône par agent | abandonnée (2026-12-10) : l'utilisateur n'en a pas besoin, elle n'ajouterait ni clarté ni compréhension |

## Décisions de l'utilisateur (2026-12-09)

1. **Option** : C, confirmée. Le parcours visé : ouvrir avec une
   version, changer de modèle en gardant sa configuration (MCP, effort,
   terminal, niveau), puis revenir à une autre version si on veut, qui
   apporte toute la sienne.
2. **Liste des modèles** : des favoris, choisis au panneau Fournisseurs.
3. **Modèle par défaut** : fixé par agent (celui de sa version par défaut).
4. **Le mot** : on garde « Version ».
