# Cadrage — Le courrier inter-agents

> **Statut** : proposition à relire par l'équipe. Les renvois au contrat et au
> code sont vérifiables dans les dépôts cités. Ce document suit le patron des
> documents d'autorité d'OBSIA-UI (`docs/CADRAGE.md`, `docs/STACK.md`) : il
> fixe le problème, la solution, les règles, le hors périmètre et les tranches.
> Il ne se rejoue pas à chaque tranche.

## Problème

L'écosystème connaît déjà deux canaux d'échange entre agents, tous deux
**synchrones et fermés** :

- le bloc ` ```delegation ` (membre d'équipe) : instruction → travail →
  compte rendu, dans le cadre d'un tour d'équipe ;
- l'outil MCP `proposer_sous_agent` : ticket → travail de fond → compte rendu
  injecté au tour suivant (`message_de_reveil`, `sous_agents.py`).

Il manque le canal **asynchrone** : déposer une information pour plus tard,
pour un autre travail, sans lancer de tâche. Le cas réel qui l'a révélé :
l'utilisateur travaille avec `assistant`, découvre une information utile à un
autre projet, et l'agent pose un fichier dans `0-PROJETS/` — une note
inter-agents **muette** : personne ne prévient le lecteur, rien ne garantit
qu'il la lira. Un second cas : une faille de sécurité apprise en conversation
doit pouvoir être adressée directement à `administrateur`, sans attendre qu'un
projet de veille existe.

Le transport existe déjà (le coffre) ; ce qui manque, c'est **l'adresse et le
réveil**.

## Solution en une phrase

Un message inter-agents est une **note du coffre** qui attend dans une zone
unique, que l'interface d'OBSIA-UI relève et injecte au tour de la
conversation concernée — et que tout autre harness sait lire sur simple
demande, puisque c'est un dossier de fichiers Markdown.

## Décisions structurantes

### D1 — Une seule zone, deux adresses

Le courrier vit en **`_MAINTENANCE/courrier/`** — un seul dossier, aucune BAL
par agent ni par projet. L'adresse est **un champ du frontmatter, pas un
emplacement** :

```yaml
---
schema: 1
kind: message
de: assistant
pour: batisseur        # facultatif
projet: obsia-ui      # facultatif
sujet: Le mécanisme de réveil des sous-agents, réutilisable
lu: false
---
Le texte du message, rédigé par l'agent émetteur.
```

**Règle d'adresse** : au moins un des deux champs `pour:` ou `projet:`,
sinon le message est refusé — une adresse vide est un message que personne ne
recevra jamais. Les deux remplis sont valides : « pour cet agent, sur ce
chantier ».

**Raison du choix** : deux BAL (par agent / par projet) auraient coûté deux
zones, deux règles, deux questions à chaque envoi — pour deux besoins que des
champs de métadonnées couvrent sans rien perdre. Le test de l'émetteur, une
seule question :

> **« Est-ce que ça intéresse le travail, ou l'expert ? »**
> - le travail → `projet:` — qu'importe qui reprendra le chantier ;
> - l'expert → `pour:` — qu'importe le chantier, c'est ce rôle-là qui saura
>   quoi en faire.

### D2 — L'emplacement : `_MAINTENANCE/courrier/`

Le contrat définit aujourd'hui `_MAINTENANCE/` comme ne portant **que
l'entretien du coffre parent** (previews, journaux, registre — §7.4 et le
tableau des dossiers de `contrat-coffre-parent.md`). Poser le courrier
demande donc un **amendement écrit** du contrat, avec deux garde-fous :

1. **Le courrier n'est pas purgable** : le jour où l'on nettoie les journaux
   et previews de `_MAINTENANCE/`, le courrier est hors de ce geste. Ligne à
   écrire : *« `_MAINTENANCE/courrier/` porte les messages en attente entre
   agents ; il ne se purge jamais avec les journaux. »*
2. **Un message lu ne s'efface pas, il se marque** : le frontmatter porte
   `lu:` ; le fichier reste — lisible à la main, cherchable, rétrolienable.

Ce choix évite un dossier racine nouveau (le contrat réserve la création des
dossiers de base à l'utilisateur — un sous-dossier posé par l'interface ne
touche pas à cette règle) et donne aux messages sans projet — la veille
sécurité adressée à `administrateur` — un lieu neutre qui n'appartient à
aucun projet.

*Alternative écartée* : le courrier dans chaque `0-PROJETS/<projet>/` — bon
pour les messages `projet:`, mais le message `pour:` sans projet n'y aurait
pas de chez lui, et il faudrait une seconde zone : on retombe dans les deux
boîtes.

### D3 — L'injection : l'interface lit, jamais l'agent

L'agent ne charge jamais le dossier du courrier. C'est l'interface qui, à
l'ouverture et à chaque tour d'une conversation, relit la zone et **injecte
en tête du tour** les messages non lus qui concernent cette conversation :

> un message est injecté si son `projet:` est celui de la conversation,
> **ou** son `pour:` est l'agent de la conversation.

- conversation sans chantier → rien n'est injecté ;
- message déjà lu → jamais réinjecté ; il reste une note lisible à la main ;
- le coût en contexte est **le texte des messages non lus qui concernent la
  conversation, au moment où ils la concernent** — zéro chargement
  structurel, quel que soit le remplissage de la zone.

C'est la généralisation du patron existant de `message_de_reveil`
(`sous_agents.py`) : le compte rendu d'un sous-agent n'attend pas dans un
dossier que l'agent parcourt — l'interface le pousse au bon tour. Le courrier
suit le même geste.

### D4 — L'envoi : un bloc balisé, une carte, une écriture validée

L'agent émet un bloc balisé, comme il émet déjà ses délégations :

````
```message
{"pour": "administrateur", "sujet": "Faille CVE-…", "corps": "…"}
```
````

Le serveur ne fait confiance ni au nom d'agent destinataire ni au reste du
bloc : il vérifie que l'agent existe dans `IA/agents/` (`vault.py`) avant
d'écrire quoi que ce soit — aucun rôle n'est inventé (§1 du
VAULT-CONTRACT.md). L'interface montre **une carte à valider** — rien ne part
sans un clic (§2 : preview avant écriture) — puis écrit la note par le
chemin d'écriture validée existant (`ecritures.py` : copie datée, preview
consigné, journal).

**Plafonnement** : un message est court. Un message long, c'est une note du
coffre (`0-SAVOIRS/` ou le dossier du projet) + un message qui pointe dessus.
À faire dire par la carte, pas par une règle de longueur mécanique.

### D5 — Le traitement : un geste explicite, un archivage en mémoires

« Lu » et « traité » ne sont pas la même chose :

- **lu** : injecté au tour, marqué `lu: true` dans le frontmatter ; le
  message reste dans le courrier — un autre agent, une autre conversation, ou
  l'utilisateur à la main peut encore le voir ;
- **traité** : quelqu'un a décidé que le message avait servi. Là seulement,
  il part.

L'archivage **n'est jamais automatique sur la lecture** : un message
`projet:` peut concerner plusieurs conversations — l'archiver à la première
lecture le ferait disparaître alors que le travail n'est pas fait. Le geste
est un bouton « Traité » sur la carte ou le panneau ; le fichier part pour
`0-MEMOIRES/courrier/` — daté, jamais effacé, rétrolienable. Le déplacement
passe par le chemin d'écriture validée. Un message archivé qui redevient
d'actualité revient au courrier d'un simple déplacement à la main : tout
reste des fichiers.

### D6 — La portabilité : tout harness sait lire le courrier

La zone vit dans le coffre, donc **tout harness sait la lire**. OBSIA-UI
automatise (injection, panneau, marquage) ; AionUi, Claude Code, OpenCode
n'automatisent rien — mais l'utilisateur dit *« va voir ton courrier dans
`_MAINTENANCE/courrier/` »* et l'agent lit des fichiers Markdown. Zéro
protocole, zéro dépendance. C'est la promesse d'OBSIA tenue : *le coffre dit
quoi, le harness fournit avec quoi* — changer de harness ne coupe pas la
messagerie, il n'enlève que le confort.

Pour que ce geste marche **sans réexpliquer**, la convention doit être
écrite là où tout agent peut la trouver : une **annexe du contrat**
(`IA/system/contrat/contrat-courrier.md`), qui dit en dix lignes où vit le
courrier, ce qu'est un message, et le geste — *un agent à qui l'on demande de
vérifier son courrier lit les non-lus qui le concernent*. L'annexe précise,
elle n'ajoute aucune règle au noyau — le patron exact de
`contrat-delegation.md`. (À rédiger côté atelier : le contrat fait foi là-bas.)

*Écarté pour l'instant* : une ligne dans la fiche de chaque agent — six
fichiers touchés pour une phrase, un gain mince ; l'annexe suffit.

## Hors périmètre

- ❌ **Pas de conversation agent→agent en temps réel** sans l'utilisateur :
  chaque envoi passe par une carte validée.
- ❌ **Pas de lancement automatique de session cible** : le message attend
  que la conversation s'ouvre. Une session qui démarre seule, c'est une tâche
  planifiée (`IA/tâches/`) — un autre mécanisme, déjà couvert.
- ❌ **Pas de priorité, pas de réponse, pas de fils de discussion** : un
  message est une note, qui attend, et qui s'injecte une fois.
- ❌ **Pas de messagerie en mémoire d'interface** : elle contredirait « rien
  n'est retenu en propre » (un redémarrage perdrait les messages non lus).

## Livraison en tranches

1. **T1 — Le contrat** (dépôt atelier) : l'amendement de la zone
   (`_MAINTENANCE/courrier/`, contenu et non entretien, jamais purgé) et
   l'annexe `contrat-courrier.md` (format, geste de relève).
2. **T2 — L'envoi** (OBSIA-UI) : bloc ` ```message `, carte de validation,
   écriture par `ecritures.py`. Sans le réveil : la zone est d'ores et déjà
   lisible à la main — l'usage réel commence ici, et il dit si les filtres
   sont bien calibrés.
3. **T3 — Le réveil** (OBSIA-UI) : injection au tour de la conversation
   concernée, marquage `lu` — généralisation de `message_de_reveil`.
4. **T4 — Le panneau et la notification** (OBSIA-UI) : un module
   « Courrier » dans le système `MODULES`/disposition (courrier par
   conversation, lu/non-lu, geste « Traité »), et une notification ntfy
   optionnelle à l'arrivée d'un message (`ntfy.py` existe).

## Questions ouvertes pour la relecture

1. Le nom de la zone : `courrier/` plutôt que `BAL/` — le second est un
   sigle que tout le monde ne connaît pas ; à trancher à la relecture.
2. `lu:` : un booléen suffit-il, ou note-t-on *qui* a lu (agent, date) ?
   Le booléen suffit à l'injection ; la date d'archivage, elle, vit dans
   le nom de fichier côté mémoires.
3. Le plafond d'un message : le faire dire par la carte (recommandé) ou
   le mesurer par le serveur ?
4. La tâche planifiée de veille sécurité (mentionnée par l'utilisateur)
   émettra des messages `pour: administrateur` : vérifier en T2 que le
   chemin d'écriture d'un agent sans conversation (tâche cron) passe la
   carte — sinon, définir le geste pour une émission hors conversation.

## Critères de succès

- Un message déposé arrive au tour de la conversation qui le concerne, une
  fois, sans que l'agent ait chargé quoi que ce soit pour ça.
- Un message adressé `pour:` un agent arrive à cet agent, quel que soit le
  chantier de la conversation (cas veille sécurité).
- Un message adressé `projet:` arrive à qui que soit qui ouvre le chantier,
  même avec un autre agent (cas note de projet).
- Sans OBSIA-UI, l'utilisateur dit « regarde ton courrier » à un agent sous
  un autre harness, et le message est lu.
- Rien de tout ça ne se perd : le coffre reste complet et lisible à la main
  si on retire l'interface.
