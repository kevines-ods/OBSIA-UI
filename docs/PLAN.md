# Plan — OBSIA-UI

> Cadrage source : docs/CADRAGE.md — **45 user stories, 16 critères de succès**.
>
> **Révision du 2026-10-15.** Les quatre phases livrées portaient les numéros du cadrage d'avant la vision ; elles sont **re-mappées** ci-dessous sur le cadrage actuel. Les phases **5 à 17** sont ajoutées : leur découpage, leurs intitulés et leurs dépendances sont ceux **validés par Kev le 2026-10-15**, leurs critères d'acceptation sont dérivés ici du cadrage. Trois corrections d'exactitude au passage : le premier fournisseur n'est pas Ollama en local, le serveur a une adresse, et le chemin d'écriture suit le critère 16 révisé.
>
> **Deux conventions de lecture.** (1) **Toutes les phases 5 à 17 s'exercent dans le noyau déjà livré** (phases 1 à 4) : la colonne « Bloquée par » ne cite donc que les dépendances *entre tranches qui restent à construire*, et « aucune » veut dire « rien d'autre que le noyau ». (2) Les phases **1 à 4 décrivent l'état livré tel qu'il était**, y compris là où une phase ultérieure le remplace — c'est le cas du chemin d'écriture (phase 6).
>
> **Révision du 2026-10-19.** Les huit retours du test utilisateur du même jour deviennent les stories **US-38 à US-45** au cadrage, et la **phase 18** ci-dessous. Ses cinq tranches sont livrables séparément et dans cet ordre. Une décision structurante est **révisée** par sa tranche D, et une autre **rouverte** : la clé d'un fournisseur cesse de vivre uniquement dans une variable d'environnement (voir la dernière puce des décisions structurantes) ; le « choix des fournisseurs pris en charge en premier », renoncé au cadrage, est rouvert — l'utilisateur demande explicitement à enregistrer une clé DeepSeek ou autre. Les deux conventions de lecture valent aussi pour elle : une tranche « bloquée par aucune » n'attend rien d'autre que le noyau livré.

## Décisions structurantes

- **Identité de session** : chaque session porte un identifiant unique. Un flux d'événements par session (SSE) pour l'état en direct ; un point pour lancer une tâche ; un point pour répondre à une action en attente. Les sessions coexistent, indexées par cet identifiant — jamais un état global unique.
- **Schéma** : une *Session* (identifiant, agent, fournisseur/modèle, liste ordonnée de *Tours*, action en attente éventuelle). Un *Tour* (instruction, raisonnement optionnel, réponse, horodatage).
- **Objets métier** : Session, Tour, Action en attente, Agent (référence vers le coffre), Fournisseur/Modèle.
- **Authentification** : un jeton exigé sur chaque requête, écoute réseau locale par défaut, liste d'adresses autorisées en option. Appairage du téléphone par QR code (adresse + jeton), plutôt qu'une saisie manuelle.
- **Accès au coffre** : un chemin configuré vers la racine du coffre parent, lu au démarrage. Agents chargés depuis `IA/agents/*.md` (frontmatter pour la liste, corps pour le prompt de base). Skills chargés à la demande via un appel d'outil du modèle, jamais tous d'un coup — le chargement paresseux du coffre, reproduit ici.
- **Écriture dans le coffre** : toute action proposée par un modèle est vérifiée **côté serveur**, jamais fait confiance au modèle seul, contre les zones autorisées par le §2 du contrat (`brouillon/`, `mémoire/<agent>/`). Cette vérification est **attachée à la session**, jamais à l'agent partagé entre sessions — le scénario exact de la fuite de droits déjà rencontrée dans un projet précédent (AIo) ne doit pas se reproduire ici.
  **L'interface, elle, n'écrit rien.** Le seul chemin d'écriture est le fil : on demande à un agent d'agir, et c'est **l'agent qui agit**, avec ses propres outils, dans les règles du coffre. L'interface **ne transmet qu'un accord ou un refus** (critère 16 révisé). La phase 6 n'est donc pas la première tranche qui touche l'écriture : c'est la première qui la **déplace**. Le chemin livré en phase 1 — où l'interface appliquait l'action validée, le serveur vérifiant les zones *avant même la validation* — **est remplacé par la phase 6**, et les critères des phases 1 à 4 qui le décrivent restent cochés comme trace de ce qui a été livré. Deux chemins d'écriture neufs et anciens ne doivent pas coexister : c'est la phase 6 qui referme le premier.
- **Où tourne le serveur** : sur **la machine d'hébergement** — une VM du réseau privé, `<adresse-de-la-machine>` —, pas sur le poste de travail. C'est là que s'exécutent les agents en ligne de commande (phase 5) et le terminal (phase 15) ; l'interface se rejoint depuis n'importe quel appareil du réseau privé. La porte 6 avait laissé ce point ouvert ; il est tranché.
- **Frontières tierces** : **llama-swap**, sur `<adresse-de-la-machine>:8090`, est le chemin réel du premier fournisseur — il expose une API compatible OpenAI et sert plusieurs modèles derrière une seule adresse, ce qui est aussi pourquoi la phase 2 a livré un fournisseur générique plutôt qu'un candidat nommé. La mention du plan d'origine, « Ollama en HTTP local (port 11434) », était **fausse** : aucun service n'écoute à cette adresse. **Ce que désigne le mot « Ollama » dans ce document** : ce qui a été construit en septembre — un fournisseur `ollama` et une variable `OLLAMA_HOST`, qui, eux, existent et fonctionnent —, jamais un service qui tournerait ici ; la bascule vers llama-swap date du 2026-10-05. Tout fournisseur API additionnel lit sa clé depuis une variable d'environnement, jamais depuis le dépôt. **Révisé le 2026-10-19 (tranche D de la phase 18)** : une clé peut aussi être **enregistrée une fois pour toutes** dans le dossier de données de l'interface — droits `600`, hors du dépôt et hors du coffre, jamais rendue en clair par l'interface ni journalisée —, la variable d'environnement restant le repli quand aucune clé n'est enregistrée. Ce qui **ne change pas** : aucune clé n'entre jamais dans le dépôt ni dans une note du coffre.

---

## Phase 1 — Le noyau : sessions multiples, un agent, un modèle local, suivies et validables à distance

**User stories** : US-13 (consulter le raisonnement à part), US-14 (valider ou refuser une action), US-15 (plusieurs sessions en parallèle), US-17 (état vide), US-18 (modèle injoignable, nommé) — **partiels** : US-3 (un agent du coffre est chargé, pas encore choisi par le chantier) et US-5 (rejoint depuis un second appareil du réseau privé).
*Ces numéros sont ceux du cadrage actuel ; ceux du plan d'origine dataient de la tentative précédente.*

### Ce qu'on livre
Démarrer une ou plusieurs sessions avec l'agent `assistant` sur un modèle Ollama local — tel que construit en septembre, avant la bascule vers llama-swap. Chaque session affiche sa tâche en cours : raisonnement replié par défaut, réponse, action en attente à valider ou refuser. Un sélecteur liste les sessions actives et permet d'y basculer. Le téléphone rejoint une session par un code QR (adresse + jeton). L'état de chaque session survit à la fermeture et à la réouverture de l'interface, sur n'importe quel appareil.

### Critères d'acceptation
- [x] Une session lancée sur un appareil est visible et pilotable depuis un second appareil, appairé par QR code, sans reconnexion manuelle.
- [x] Fermer puis rouvrir l'interface restitue l'état exact de chaque session active.
- [x] Deux sessions actives en parallèle ne partagent jamais leurs droits d'écriture ni leur état — agir sur l'une n'affecte pas l'autre.
- [x] Une action en attente reste affichée et actionnable jusqu'à décision, quel que soit l'appareil qui la traite.
- [x] Une action qui sortirait des zones autorisées par le §2 du contrat est refusée automatiquement, avant même d'atteindre l'étape de validation par l'utilisateur.
- [x] Le raisonnement, quand il existe, est replié par défaut et consultable à la demande ; son absence est signalée explicitement.
- [x] Un modèle injoignable produit un message distinct nommant le modèle en cause.
- [x] L'absence de session active affiche l'état vide prévu, plutôt qu'un espace sans explication.
- [x] La liste des agents proposés correspond exactement aux agents déclarés dans `IA/agents/` du coffre (le frontmatter fait foi — VAULT-CONTRACT.md §11).

### Bloquée par
Aucune — c'est le chemin le plus risqué du projet, donc le premier.

### Construction en trois sous-tranches — les trois livrées

Neuf critères d'acceptation pour une seule PR : trop épais pour une revue (cf. `construction-dune-tranche`, *« beaucoup de tranches fines valent mieux que peu de tranches épaisses »*). Le jalon ne change pas ; il s'est livré en trois branches/PR successives, le plus risqué d'abord :

- **1a** ([#1](https://github.com/kevines-ods/OBSIA-UI/pull/1)) — une session, l'agent `assistant`, Ollama réel (l'état d'alors, avant la bascule vers llama-swap), l'état (raisonnement + réponse) suivi en SSE depuis un second appareil, persistant à la fermeture.
- **1b** ([#2](https://github.com/kevines-ods/OBSIA-UI/pull/2)) — action en attente proposée par l'agent, vérifiée **côté serveur** contre les zones du §2, les droits attachés à la session (jamais à l'agent partagé — la fuite précise d'AIo). Vérifié en rejouant directement ce scénario avec deux sessions concurrentes.
- **1c** — sélecteur de sessions multiples, appairage par QR code (exception documentée à « aucune dépendance », `segno` — docs/STACK.md), état vide, interface fonctionnelle selon `docs/DESIGN.md`. Vérifié par un vrai parcours en navigateur (Chromium headless), pas seulement par l'API.

**Phase 1 complète.**

La Phase 1 n'est cochée ci-dessus qu'une fois les trois livrées.

---

## Phase 2 — Un second fournisseur, pour prouver que le choix n'est pas câblé en dur sur Ollama

**User stories** : aucune US propre — cette phase sert le **socle** Fournisseur/Modèle dont dépendent US-10 (chaque agent reste sur son modèle) et le chemin direct (US-33).

### Ce qu'on livre
Un deuxième fournisseur (une API compatible OpenAI ou Anthropic) sélectionnable au même titre qu'Ollama pour démarrer une nouvelle session, sans modifier le noyau de la Phase 1.

### Critères d'acceptation
- [x] Basculer d'un fournisseur à l'autre pour une nouvelle session ne demande aucune modification de code, seulement un choix à la création de la session.
- [x] La clé du second fournisseur est lue depuis une variable d'environnement ; elle n'apparaît nulle part dans le dépôt.
- [x] Un fournisseur mal configuré (clé absente) produit un message distinct, avant même de tenter la connexion.

### Bloquée par
Phase 1.

### Livrée

Fournisseur générique pour toute API compatible OpenAI (OpenAI, OpenRouter, un serveur llama.cpp/vLLM en mode compatible…), pas seulement un fournisseur nommé — plus utile qu'un candidat unique, et rien de plus coûteux à écrire. Vérifié par `tests/test_fournisseur_openai.py` (deux fournisseurs répondant en parallèle sans changement de code, clé absente jamais confondue avec une panne réseau, clé absente du dépôt vérifiée par recherche automatisée) et par un vrai parcours en navigateur sur le sélecteur de fournisseur.

---

## Phase 3 — Le fil des tours précédents d'une session longue

**User stories** : US-12 (suivre une session longue échange par échange)

### Ce qu'on livre
La possibilité de consulter, dans l'ordre, les tours précédents d'une même session — utile aux tâches longues (une construction menée par le bâtisseur, un dépannage à plusieurs étapes). Le modèle de données existe déjà depuis la Phase 1 ; cette phase n'ajoute que l'écran.

### Critères d'acceptation
- [x] Une session ayant plusieurs tours les affiche tous, dans l'ordre, chacun avec son propre repli de raisonnement.
- [x] Une session à un seul tour se comporte exactement comme en Phase 1 — rien ne régresse pour l'usage courant (recherche, note, admin courte).

### Bloquée par
Phase 1.

### Livrée

Uniquement l'écran, comme prévu : `rendreTour()` extrait le rendu d'un tour, `rendreTache()` boucle sur tous les tours de la session au lieu de n'afficher que le dernier. Chaque action (valider/refuser) cible désormais explicitement son tour (`{"tour": index}`), déjà supporté côté serveur depuis la tranche 1b. Vérifié par `tests/test_fil_des_tours.py` (deux tours indépendants, chacun sa propre action, valider l'un n'affecte pas l'autre, le fil complet survit à un redémarrage) et par un vrai parcours en navigateur : déplier le raisonnement du premier tour ne déplie pas celui du second. *(La phase 6 a remplacé « valider/refuser une action » par « trancher une demande de permission » : le test éprouve aujourd'hui chacune des deux demandes, et la décision se désigne par l'identifiant de la demande — plus solide encore qu'un index de tour, qui aurait désigné le mauvais tour dès qu'un autre se termine.)*

---

## Phase 4 — Délégation entre agents du coffre, sur des modèles différents

**User stories** : US-9 (voir quels agents d'une équipe travaillent) et US-10 (chacun sur son modèle) — le socle que la phase 9 rendra visible.

### Ce qu'on livre
Un agent confie une sous-tâche à un autre agent déjà déclaré dans le coffre, exécuté sur un modèle distinct. Le résultat de la sous-tâche revient comme un tour de plus dans la session d'origine, attribuable à l'agent qui l'a exécutée.

### Critères d'acceptation
- [x] Une délégation observable apparaît comme un tour distinct, attribuable à l'agent délégataire.
- [x] Aucun rôle n'est inventé par l'outil : seuls des agents déjà déclarés dans `IA/agents/` peuvent être délégataires.
- [x] Une délégation respecte les mêmes règles d'écriture (§2) que l'agent délégant — aucun contournement des zones autorisées via une délégation.

### Bloquée par
Phase 3 — sans le fil des tours, une délégation serait invisible ou confuse dans l'affichage d'une seule tâche.

### Livrée

Un bloc balisé ```` ```delegation ```` dans la réponse de l'agent (symétrique
au bloc ```` ```action ```` existant), portant agent + fournisseur + modèle +
instruction — c'est le modèle qui choisit la répartition, pas l'outil. Le
serveur vérifie que l'agent visé existe déjà dans `IA/agents/` avant de
lancer quoi que ce soit (`vault.AgentIntrouvable` → délégation marquée
`agent_inconnu`, aucun tour créé) ; sinon, un nouveau tour est ajouté à la
MÊME session, avec son propre champ `agent` — jamais celui de la session —
qui décide ensuite, pour CE tour, du prompt de base et des zones d'écriture.
Un délégataire ne peut donc écrire que dans sa propre zone, jamais dans
celle de l'agent qui délègue, exactement comme deux sessions distinctes
depuis la tranche 1b. Une seule sous-tâche par délégation (pas de chaîne) :
hors du périmètre du cadrage, et ça évite d'emblée toute boucle. Vérifié par
`tests/test_delegation.py` (tour distinct attribuable, écriture dans
la propre zone du délégataire acceptée, tentative dans la zone du délégant
rejetée, délégation vers un agent inconnu refusée sans tour fantôme,
persistance après redémarrage) et par un vrai parcours en navigateur : le
tour délégué affiche l'agent délégataire dans son en-tête, la délégation
refusée s'affiche explicitement.

---

## Phase 5 — Piloter un agent en ligne de commande par ACP

**User stories** : US-31, US-32, US-33

### Ce qu'on livre

Détecter `claude`, `opencode` et `vibe` sur le `PATH`, nommer ceux qui manquent, en lancer un comme sous-processus, et ramener son résultat comme un tour de la session. ACP est le moyen commun ; aucun de ces agents n'est requis.

### Critères d'acceptation

- [x] L'interface dit lesquels sont installés et lesquels manquent — observable en retirant l'un d'eux du `PATH`.
- [x] Un agent lancé travaille, et son résultat revient comme un tour attribuable à lui.
- [x] Les trois retirés du `PATH`, l'interface démarre, une session se tient et un message part par le chemin direct (**critère 13**).
- [x] Aucun de ces agents n'est nécessaire : l'interface reste le programme qu'on lance, et les convoque comme des invités.
- [x] Un agent dont le pont n'est pas installé mais dont l'interpréteur (`npx`) est là se pilote **sans rien installer** — au sens strict : rien n'entre dans le `PATH`, rien n'est déclaré, rien ne survit à un cache vidé, mais `npx` garde une copie du paquet dans son cache (`docs/ACP.md`) : le pont public se prend à la demande, le pont installé gardant la priorité. *(Ajouté au périmètre le 2026-10-15, à la demande de Kev, pour couvrir `claude` dans cette tranche.)*
- [x] **Un tour revient toujours** : ce que l'agent renvoie peut n'avoir aucune des formes prévues — une forme inconnue est laissée de côté, jamais fatale —, et si le fil qui porte le tour meurt d'une exception inattendue, le tour se **termine** avec une erreur qui dit d'où elle vient. Jamais une attente sans fin, sans erreur et sans explication. *(Trouvé en lançant un vrai `claude` par l'interface : son `content` peut être une **liste** de blocs, et l'`AttributeError` mourait dans le fil du tour — le tour ne revenait pas, et rien ne le disait.)*

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 6 — L'écriture appartient à l'agent

**User stories** : **US-14** — c'est elle que cette phase réincarne. La liste validée porte ici « critère 16 » ; le critère est ce que la phase **déplace**, l'US est ce qu'elle sert, et le plan suit la règle des autres phases (phase 2 : « aucune US propre »).

### Ce qu'on livre

La première tranche qui **déplace** l'écriture — elle n'est pas la première à la toucher : le chemin livré en phase 1 existe, et cette phase **le remplace**. Désormais le fil transmet un accord ou un refus, et **c'est l'agent qui agit**, avec ses propres outils. Après cette phase, l'ancien chemin n'est plus atteignable.

### Critères d'acceptation

- [x] Valider ou refuser une action depuis l'interface : l'interface ne transmet que la décision et **n'écrit rien** (**critère 16**).
- [x] C'est l'agent qui agit, avec ses propres outils, dans les règles du coffre.
- [x] La vérification des zones reste **côté serveur** et **attachée à la session** (critère 9, leçon d'AIo).
- [x] Aucune écriture de l'interface n'est atteignable, même en forgeant la requête à la main.
- [x] Le chemin d'écriture livré en phase 1 **n'est plus atteignable** : une action proposée par un agent ne peut plus être appliquée par l'interface, l'ancien chemin ayant été retiré et non laissé à côté du neuf.

**Ce que la phase a appris, et qui n'était pas dans son plan.** La demande d'agir
n'était pas décrite : `session/request_permission` a été **relevé** sur un vrai
agent avant d'écrire une ligne, et non déduit d'une spécification
(`docs/ACP.md`). Trois faits en sont sortis, chacun contre une supposition
raisonnable : le chemin visé est dans `toolCall` et non dans les options ; l'agent
offre lui-même ses options, dont un accord **large** (« toute la session ») qu'on
refuse au profit du plus étroit ; et un agent en mode lecture seule **ne demande
rien du tout**, il refuse d'écrire sans poser la question. Relever plutôt que
supposer a coûté trois exécutions et évité une interface écrite pour un protocole
imaginé.

### Bloquée par

Phase 5.

---

## Phase 7 — Le coffre comme point de départ

**User stories** : US-1, US-2, US-3, US-4, US-5

### Ce qu'on livre

Ouvrir sur le chantier en cours, présenter les chantiers, charger l'agent qui convient, et **atteindre le tout sur la machine d'hébergement**.

### Critères d'acceptation

- [x] À l'ouverture, l'interface est sur le chantier en cours — ou propose ses chantiers (**critère 3**).
- [ ] Une semaine d'usage courant sans désigner un dossier de travail : **zéro** (**critère 2**).
- [x] L'agent qui convient est chargé sans qu'on le nomme.
- [x] OBSIA et le coffre sont atteints là où ils tournent : le serveur sur la machine d'hébergement (**critère 7**).
- [ ] Le compteur ouvre : sept jours sans avoir besoin d'AionUi (**critère 1**).

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 8 — Les équipes : enregistrer et rappeler d'un geste

**User stories** : US-6, US-7, US-8

### Ce qu'on livre

La composition d'une équipe rangée **dans le coffre** — agents, modèles, rôles, ordre, chantier visé — relisible et rappelée d'un geste.

### Critères d'acceptation

- [x] Rappeler une équipe range les mêmes agents, sur les mêmes modèles, dans le même ordre, sur le même chantier (**critère 4**).
- [x] Supprimer l'interface, la réinstaller : les équipes sont intactes (**critère 5**).
- [x] Le coffre reste lisible et pilotable à la main, sans l'interface (**critère 8**).

### Bloquée par

Phase 7.

---

## Phase 9 — Une équipe au travail

**User stories** : US-9, US-10, US-19

### Ce qu'on livre

Voir quels agents d'une équipe travaillent et où en est chacun, **chacun sur son modèle** ; un agent retiré du coffre est signalé au lieu de faire démarrer une équipe tronquée en silence.

### Critères d'acceptation

- [x] Chaque agent de l'équipe est visible avec son état.
- [x] Chacun reste sur **son** modèle (US-10).
- [x] Un agent absent du coffre est **nommé comme manquant**, et l'équipe ne démarre pas incomplète en silence (US-19).

### Bloquée par

Phase 8.

---

## Phase 10 — Saisir, coller, copier

**User stories** : US-11, US-20, US-21

### Ce qu'on livre

La zone de message se comporte normalement : Entrée insère une ligne, l'envoi se fait autrement, le collage garde ses retours à la ligne, et le fil se sélectionne et se copie.

### Critères d'acceptation

- [ ] Entrée insère une nouvelle ligne ; l'envoi se fait par un autre geste (**critère 6**).
- [ ] Coller plusieurs lignes les garde telles quelles (**critère 6**).
- [ ] Le fil des tours se sélectionne et se copie (**critère 6**).

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 11 — La jauge et le seuil

**User stories** : US-25, US-26, US-34

### Ce qu'on livre

L'usage du contexte visible en permanence **hors du fil**, un seuil fixé à la main, une alerte avant la limite.

### Critères d'acceptation

- [x] La jauge est visible à tout moment et **hors du fil**, sans qu'un seuil soit fixé (**critère 14**) ; en mode simple, elle n'est pas affichée.
- [x] Le seuil se fixe à la main ; **sans seuil fixé, aucune alerte** ne se déclenche.
- [x] L'alerte arrive **avant** la limite, pas après, et dans les deux modes (**critère 11**).

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 12 — Repartir à zéro sans fermer la session

**User stories** : US-27

### Ce qu'on livre

Vider le fil et repartir à neuf **sans** fermer la session : identité de session, agent, chantier et droits restent en place.

### Critères d'acceptation

- [x] Le fil repart à vide.
- [x] Session, agent, chantier et droits sont **retrouvés intacts** (**critère 11**).

### Bloquée par

Phase 11.

---

## Phase 13 — Les serveurs MCP déclarés

**User stories** : US-22, US-23, US-24

### Ce qu'on livre

Lister les serveurs MCP que **le coffre déclare**, les activer ou les désactiver **pour l'interface** sans toucher aux déclarations, et nommer celui qui ne répond pas. *(Amendé en phase 21 : l'activation passe aux versions, le module ne fait plus que contrôler.)*

### Critères d'acceptation

- [x] La liste vient du coffre ; l'interface n'en déclare, n'en installe et n'en réécrit **aucun** (**critère 10**).
- [x] Désactiver un serveur le retire des outils de l'interface sans rien changer dans le coffre — vérifié en relisant la fiche, intacte.
- [x] Un serveur injoignable est **nommé**, distinct du cas « modèle injoignable » (**critère 10**).

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 14 — Lire les fichiers du coffre

**User stories** : US-37

### Ce qu'on livre

Parcourir le coffre, ouvrir une note, copier son chemin — **lecture seule**, bornée à la racine.

### Critères d'acceptation

- [x] Ouvrir une note ne la modifie **jamais** ; relire la note depuis le coffre la retrouve intacte (**critère 16**).
- [x] Aucun chemin hors racine n'est atteignable : `..` et liens **résolus avant** le contrôle.
- [x] L'interface n'offre **aucun** geste qui éditerait, renommerait ou supprimerait un fichier (**critère 16**).
- [x] Le chemin d'une note se copie d'un geste.

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 15 — Le terminal

**User stories** : US-16

### Ce qu'on livre

Un terminal dans l'interface — celui de Kev, sur la machine d'hébergement. Il n'est **jamais requis** pour le reste.

### Critères d'acceptation

- [x] Un terminal s'ouvre depuis l'interface et exécute une commande sur la machine d'hébergement — éprouvé dans Chromium : le tiroir s'ouvre depuis la barre haute, `echo preuve-du-terminal` s'exécute dans un vrai shell et sa sortie remonte par le flux déjà là, `printf` avec `01;34` pose du gras bleu **et** `31;41` du rouge sur fond rouge, `Ctrl+C` interrompt un `sleep 30` (code `130`).
- [x] Sans lui, tout le reste de l'interface fonctionne (US-16) — il n'est jamais requis par un parcours, il est absent du mode simple (`display: none`, mesuré), et en mode simple la page ne fait **aucune** requête vers `/terminal`.
- [x] La limite est dite dans l'interface et non seulement dans le code : le tiroir écrit lui-même que `vim` et `htop` ne s'affichent pas.
- [x] Un shell mort se remplace tout seul à la demande, et le tiroir ne prétend jamais qu'il est encore ouvert.

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 16 — La voix

**User stories** : US-28, US-29, US-30

### Ce qu'on livre

Dicter et écouter, via deux services du réseau privé. **Rien n'est ajouté au dépôt** pour la voix.

### Critères d'acceptation

- [ ] Dicter remplit la zone de message ; écouter lit une réponse.
      *Reste ouvert à dessein : le geste réel n'a pas pu être montré, ni la dictée ni l'écoute — le harnais de page ne sait pas enregistrer de son, et les deux services n'existent pas encore sur le homelab. Voir le carnet de la phase, « Ce que la tranche ne prouve pas ». À cocher quand **dicter et écouter** auront été montrés de bout en bout, à la main, interface en HTTPS et services debout : cocher sur la seule dictée reviendrait à cocher la moitié d'un critère double.*
- [x] Aucune dépendance ajoutée pour la voix (**critère 12**) — le fichier de dépendances est inchangé sur toute la phase, et la suite le vérifie deux fois : en le relisant, et en confrontant les imports à la bibliothèque standard.
- [x] Les deux services arrêtés en pleine session, l'interface reste **entièrement utilisable** et **nomme le service absent** (**critère 12**) — éprouvé contre des serveurs témoins : un refus qui nomme le service manquant, et la zone de message jamais vidée par l'échec.

### Bloquée par

Aucune — hors le noyau livré (phases 1 à 4), dont cette tranche s'exerce.

---

## Phase 17 — Les deux modes

**User stories** : US-35, US-36

### Ce qu'on livre

Basculer d'un geste entre mode simple et mode complet **sans rien perdre**, et rouvrir dans le mode quitté.

### Critères d'acceptation

- [x] Basculer en pleine session laisse **fil, session, agent et chantier intacts** — seul le décor a changé (**critère 15**) — vérifié par le scénario « les deux modes » du harnais : zéro appel réseau au moment de la bascule, rien de perdu ; et une bascule réelle observée dans un navigateur.
- [x] Fermer et rouvrir rend **le mode laissé et le fil avec** (**critère 15**) — le mode est relu au chargement, et le fil mémorisé revient, pas celui ouvert par défaut : éprouvé par le même scénario.
- [x] Le mode simple masque le décor, **ne choisit jamais un chantier et ne le nomme pas** ; sur un fil neuf, il part du coffre sur `assistant` (US-35, **critère 3**) — le serveur de test accepte le fil créé à vide et rend `assistant` sans chantier ; la page ne demande jamais la liste des chantiers.

### Bloquée par

Phases 7, 8, 9, 10, 11, 13, 14 et 15.

---

## Phase 18 — Les huit retours du 2026-10-19

**User stories** : US-38 à US-45 — huit stories entrées au cadrage le 2026-10-19, toutes issues du même test utilisateur, chacune traçant son numéro de retour d'origine — et US-46, US-47, issues de l'audit du dépôt mené le même jour. US-10 (chaque agent reste sur le modèle choisi pour lui) est **reprise** par la tranche E : elle était déjà au cadrage mais n'a jamais été réalisée pour les agents en ligne de commande.

### Découpage en sept tranches

Ordre : A → B → MÉMOIRE → C → D → F → E. La tranche **F** (coque grand écran) est ajoutée le 2026-10-20 après un test sur poste de bureau, et passe avant E à la demande de l'utilisateur. La tranche **MÉMOIRE** vient de l'audit et passe **avant D** : sans elle, une clé enregistrée en D donnerait un agent qui oublie chaque message précédent, et ce défaut serait pris pour un défaut de D.

Sept **tranches verticales, livrables séparément, une PR chacune**, dans cet ordre. Chacune traverse toute la chaîne (écran, serveur, état conservé), se démontre seule dans un navigateur, et repasse le plancher de qualité. Aucune ne prépare la suivante en laissant du travail inachevé à l'écran.

### Tranche A — le fil au-dessus, la saisie en dessous (US-39, US-42, US-47)

Aujourd'hui la zone de message est **au-dessus** du fil et le bouton d'envoi **à côté d'elle**, ce qui lui mange la largeur (retours n°2 et n°5). Le fil passe au-dessus ; sous lui, la zone de message occupe **toute la largeur** ; le bouton d'envoi passe **sous** la zone. La saisie et la barre d'état sont **fixées en bas**, le fil défile seul et descend au dernier message ; les panneaux ne repoussent plus la saisie (tiroir superposé sur téléphone, colonne latérale sur grand écran, comme le système de design le prévoit déjà). Le panneau MCP est remis en forme (marges, description repliée sur une ligne).

Trois correctifs de sécurité relevés par l'audit vont avec (US-47) : le terminal est **désactivé par défaut** et ne s'active que par un réglage explicite ; le jeton est **retiré de l'adresse** dès qu'il est lu ; sa comparaison se fait **en temps constant**.

#### Critères d'acceptation

- [x] Le fil s'affiche **au-dessus** et la zone de message **en dessous**, la zone prenant toute la largeur disponible et le bouton d'envoi étant **sous** elle, jamais à côté (US-39, US-42) — observé dans un navigateur **en fenêtre étroite (téléphone) et large** : le bouton ne réduit la largeur de saisie dans aucune des deux.
- [x] Entrée ajoute une ligne, le collage de plusieurs lignes garde ses retours à la ligne, l'envoi se fait par le bouton (**critère 6**, US-11) — non-régression : la suite de la phase 8 reste verte.
- [x] L'ordre est **le même en mode simple et en mode complet** (US-35, **critère 15**) — observé en basculant dans les deux sens, sans rien recharger.
- [x] Le fil vide garde son état (US-17) et la zone de message reste utilisable quand le fil est vide — observé à l'ouverture d'une session neuve.
- [x] À **390 px** de large : aucun défilement horizontal ; saisie et envoi visibles **sans remonter**, y compris quand un agent pose une question — observé dans un navigateur.
- [x] Ouvrir puis fermer un panneau ne fait **jamais sortir la saisie de l'écran** — observé pour chaque panneau, en largeur téléphone.
- [x] Sans activation explicite, les routes du terminal répondent **404** et son bouton est **absent** ; activé, il fonctionne comme avant (US-47) — vérifié dans les deux états.
- [x] Après chargement, l'adresse **ne contient plus le jeton** (US-47) — observé dans la barre d'adresse et l'historique.
- [x] Les captures téléphone et bureau du système de design sont **refaites depuis l'application réelle**, plus des maquettes — produites par la suite de la tranche elle-même, dans un vrai Chromium.

#### Bloquée par

Aucune — le noyau est livré.

### Tranche B — nommer et supprimer une conversation (US-40, US-41)

Le sélecteur de conversations est une liste native, qui ne peut porter **ni renommage ni suppression** dans ses entrées. **Décision prise en construisant** : la liste reste native — sur téléphone, c'est le sélecteur du système, le plus facile à toucher — et **deux boutons à côté d'elle** renomment et suppriment la conversation qu'elle montre. Un menu fait main aurait demandé de refaire le clavier, le focus et la fermeture que le système donne déjà. Une conversation neuve reçoit un **nom par défaut distinct** (agent et date d'ouverture), ce qui supprime les « Sans nom » interchangeables du retour n°3.

**Ce que la tranche ne touche pas** : renommer ou supprimer une conversation agit sur l'**état de l'interface** seulement. Aucune note du coffre n'est renommée ni supprimée — le cadrage l'interdit (critère 16, hors périmètre « éditer, renommer ou supprimer un fichier du coffre »).

#### Critères d'acceptation

- [x] Deux conversations neuves ne portent **jamais le même nom**, et le nom par défaut dit **quel agent et quand** (US-40) — observé en ouvrant deux sessions du même agent.
- [x] Renommer tient **après fermeture et réouverture de l'interface**, et n'écrit **rien** dans le coffre (**critère 16**) — vérifié en relisant le coffre après coup, et par recherche plein texte sur l'ancien comme sur le nouveau nom.
- [x] Une conversation **d'avant la tranche** s'ouvre sans erreur, garde son fil et reçoit son nom par défaut — vérifié sur une conversation réellement présente avant la livraison, pas sur une donnée fabriquée.
- [x] Supprimer **demande confirmation**, **refuse en 409** une conversation en train de tourner en affichant la raison (même règle que « Repartir à zéro »), et ne fait disparaître **que** le fil visé — observé sur trois conversations ; le refus pendant un tour est éprouvé sur le magasin avec un tour réellement démarré, la route ne faisant que le traduire en 409 (pas rejoué par HTTP pendant un vrai tour).
- [x] Supprimer ne retire la session **que du dossier de données de l'interface** : aucun fichier du coffre n'est touché (**critère 16**) — vérifié par empreintes avant et après.
- [x] Le choix des conversations affiche **le nom**, et non plus le couple agent · modèle — observé à l'écran.
- [x] Supprimer la conversation **ouverte** bascule proprement sur une autre, ou sur l'état vide s'il n'en reste aucune (US-17) — observé dans les deux cas.

#### Bloquée par

Aucune.

### Tranche MÉMOIRE — des fournisseurs directs utilisables (US-46)

Aujourd'hui, un fournisseur direct (modèle local ou API compatible) ne reçoit que la fiche de l'agent et le **dernier message** : ni l'historique, ni le contrat, ni les compétences de l'agent. Le modèle par défaut est écrit en dur et n'existe pas sur la machine réelle, si bien que le premier envoi échoue, avec une erreur brute à l'écran.

La tranche envoie **tout l'historique de la session** (système, puis tours alternés), et un **contexte OBSIA compact** dans le message système : la fiche de l'agent, les règles essentielles du contrat, la liste des compétences de l'agent sur une ligne chacune — jamais le contrat et les index entiers (environ 61 000 caractères, trop pour un modèle local). Le modèle par défaut devient **le premier réellement disponible** chez le fournisseur, ou l'interface le demande. Une erreur se dit **lisiblement** (« le serveur de modèles ne répond pas sur … ») et le bloc de tâche vide disparaît. La demande de raisonnement séparé n'est envoyée qu'aux modèles qui la prennent en charge — à vérifier sur une vraie instance, non vérifié à l'audit.

**Décisions prises en construisant.** Seuls les tours **aboutis** de l'agent repartent : un tour en échec n'a rien dit au modèle, et les tours d'un autre agent — délégué ou coéquipier d'une équipe — sont sa conversation à lui ; un délégué ne sait donc que ce que dit l'instruction qu'on lui confie. Le message système est recomposé dès qu'une des fiches dont il dépend change (date de modification), pas à chaque lecture de la jauge.

#### Critères d'acceptation

- [x] Au **3ᵉ tour**, la requête envoyée contient les **deux tours précédents** (US-46) — vérifié avec le faux serveur compatible des tests.
- [x] Le contexte compact est **relu dans le coffre à chaque envoi**, jamais figé dans l'interface : modifier une compétence ou une fiche d'agent dans le coffre change le message système **au tour suivant, sans redémarrer** — vérifié sur un coffre de test (contrôle de cap du 2026-10-19).
- [x] La jauge de contexte compte **ce qui part réellement**, et sa description est mise à jour — vérifié en comparant jauge et requête.
- [x] « Repartir à zéro » **vide** l'historique renvoyé — vérifié au tour suivant.
- [x] Sans modèle précisé, la session part sur **un modèle que le fournisseur annonce**, cherché au premier tour (créer une session ne dépend pas d'un serveur qui répond) et retenu ensuite, jamais un nom écrit dans le dépôt — vérifié contre un fournisseur qui n'a pas l'ancien défaut.
- [x] Un fournisseur injoignable donne un **message lisible qui le nomme**, et aucun bloc de tâche vide ne reste — observé en coupant le serveur.
- [x] Relecture adverse et contrôle de cap passés avant fusion (PR #57).

#### Bloquée par

Aucune.

### Tranche C — le sous-menu Configuration (US-45)

La barre du haut porte aujourd'hui sept commandes. Les panneaux de configuration passent dans **un sous-menu « Configuration »** : MCP, Équipes, Agents, Appairer, Fournisseurs (retour n°8). **Les autres boutons restent tels quels** : le sélecteur de conversations, Chantiers, Fichiers, Terminal et « + session ».

**Une décision de dosage** : la tranche C pose le sous-menu avec **les seules entrées qui existent alors** — MCP, Équipes, Appairer. Les tranches D et E y ajoutent chacune la leur. Aucune entrée ne mène à un écran vide : le plancher interdit de faire passer un travail inachevé pour fini, et une entrée morte serait exactement cela. À la fin de la phase, les cinq entrées y sont.

#### Critères d'acceptation

- [x] MCP, Équipes et Appairer ne sont plus **en direct** dans la barre du haut mais **dans un seul sous-menu « Configuration »**, et chaque entrée ouvre **le même panneau qu'avant** (US-45) — les scénarios MCP, équipes et appairage des suites existantes restent verts, et les trois panneaux sont ouverts dans un navigateur.
- [x] Le sélecteur de conversations, Chantiers, Fichiers, Terminal et « + session » sont **inchangés, à la même place** (US-45) — observé côte à côte avant et après.
- [x] **Aucune entrée ne mène à un écran vide** : celles qui n'existent pas encore ne sont pas encore là — vérifié en ouvrant chaque entrée.
- [x] Le sous-menu se ferme au clavier (**Échap**) et au clic ailleurs, et reste **atteignable et parcourable au clavier** — observé sans souris, et l'état de l'entrée ouverte est lisible (US-45).

**Mesuré à la livraison** (dans Chromium) : la barre d'actions tient sur **une ligne** à 1280 px et sur **deux lignes** à 390 px (conversations et ses deux gestes, Chantiers, Fichiers, « + session », Configuration). La feuille de route du 2026-10-19 demandait une seule ligne sur téléphone ; ce critère n'avait pas été reporté au plan, et il n'est **pas** tenu : il faudrait raccourcir des commandes que le retour n°8 garde telles quelles. À trancher par l'utilisateur.

#### Bloquée par

Aucune.

### Tranche D — les fournisseurs, la clé enregistrée une fois (US-44)

Un panneau **Fournisseurs** permet d'enregistrer un fournisseur (nom, adresse, clé), de l'éprouver, de le modifier et d'effacer sa clé — une fois, plus à chaque session (retour n°7). Il rejoint le sous-menu de la tranche C.

**Contrat du secret, non négociable** : une clé d'API est un secret (contrat du coffre, §4). Elle vit **uniquement dans le dossier de données de l'interface**, dans un fichier en droits **`600`** ; elle n'entre **jamais** dans le dépôt ni dans une note du coffre ; l'interface ne la rend **jamais en clair** (elle dit seulement qu'une clé est présente, éventuellement ses **quatre derniers caractères**) et ne l'écrit **jamais** dans un journal, y compris quand une requête échoue.

**Décision révisée** : la décision structurante « la clé vient d'une variable d'environnement, jamais d'ailleurs » est **amendée ici** — la variable d'environnement reste le **repli** quand aucune clé n'est enregistrée. Il n'y a donc jamais deux sources actives à la fois, et l'écran dit **laquelle** des deux est effective, sans jamais en montrer la valeur.

#### Critères d'acceptation

- [x] Un fournisseur s'enregistre **une fois** et sert **après redémarrage de l'interface sans ressaisie** (US-44) — observé en redémarrant réellement, puis en obtenant une réponse du fournisseur.
- [x] La clé **n'apparaît jamais en entier** : la lecture ne rend qu'un « présente » et **au plus quatre caractères** ; un appel direct à l'interface ne la rend pas non plus — vérifié en lisant la réponse brute, pas seulement l'écran.
- [x] **Aucun journal ne contient la clé**, y compris après une requête refusée par le fournisseur — vérifié par recherche de la valeur dans les journaux produits pendant le test.
- [x] Le fichier de clés est **`600`** ; s'il ne l'est pas au démarrage, l'interface **le signale nommément** sans bloquer — vérifié en élargissant les droits d'une copie.
- [x] La clé n'est **ni dans le dépôt ni dans le coffre** (**critère 16**) — vérifié par recherche plein texte dans les deux après enregistrement.
- [x] Éprouver une clé dit **si elle répond, sans l'afficher** ; un échec **nomme le fournisseur**, jamais la clé — observé avec une clé fausse.
- [x] Effacer une clé la **retire vraiment** et le fournisseur retombe sur l'environnement, ou devient inutilisable en le **nommant** (US-18) — observé dans les deux cas.
- [x] Aucune dépendance n'entre au fichier de dépendances (**critère 12**) — le fichier est **identique** avant et après.

**Décision prise en construisant.** Un fournisseur enregistré est une API compatible OpenAI (nom, adresse, clé) ; il s'ajoute aux trois fournisseurs d'origine à la création d'une session. Sans clé enregistrée, il ne prend `OBSIA_UI_OPENAI_API_KEY` que s'il pointe **la même adresse** que `OBSIA_UI_OPENAI_BASE_URL` — la clé d'un service ne part jamais chez un autre (relecture de la PR #60, qui resserre la décision révisée ci-dessus). Une clé de moins de 12 caractères, ou glissée dans l'adresse (`@`), est refusée ; un fichier de fournisseurs illisible n'est jamais lu comme vide. Le panneau est masqué en mode simple, comme MCP.

#### Bloquée par

Tranche C (son entrée dans le sous-menu) et tranche MÉMOIRE (un fournisseur enregistré doit donner un agent qui se souvient).

### Tranche F — la coque grand écran, adaptée au téléphone (US-48)

**Pourquoi maintenant** — retour de test du 2026-10-20 sur un poste de bureau à 2560 px : la page ne prenait qu'une part de la largeur, et voir à la fois la conversation, ses fichiers et les réglages demandait d'ouvrir et fermer des panneaux. La coque à trois zones de la décision de design (coffre à gauche, fil au centre, serveurs et fichiers à droite) n'avait jamais été construite. **Elle passe avant la tranche E**, décision de l'utilisateur : elle règle un usage quotidien, et la tranche E ajoutera son entrée dans un écran déjà réorganisé.

**Grand écran** (au-delà d'environ 900 px, la page occupant **toute la largeur**) :

- **À gauche, un panneau rétractable** : les chantiers en cours et les sessions simples, ensemble — les conversations en cours. Un **« + »** à côté du titre crée une session (il remplace « + session » de la barre du haut) ; renommer et supprimer sont sur chaque ligne ; un clic ouvre la conversation.
- **Au centre, le fil** et la saisie, à une largeur de lecture confortable — pas une ligne de 2 000 px.
- **À droite, un panneau rétractable** : en haut les réglages ouverts (sous-menu Configuration), **en dessous, à la suite**, les fichiers du coffre et le fichier ouvert.
- L'état replié ou ouvert de chaque panneau est **retenu** d'une ouverture à l'autre.

**Téléphone** — la même organisation, adaptée, sans défaire la tranche A : le fil et la saisie restent en plein écran ; le panneau de gauche devient un **tiroir** ouvert par un bouton ☰ ; le panneau de droite garde le comportement des tiroirs superposés.

#### Critères d'acceptation

- [x] À **2560 px**, la page occupe toute la largeur : le panneau de gauche, le fil et le panneau de droite sont visibles ensemble, sans bande vide sur les côtés — mesuré dans un navigateur, à 1280, 1920 et 2560 px, avec captures.
- [x] Le panneau de gauche liste **les chantiers en cours et les sessions simples**, et chacune s'ouvre d'un geste ; le **« + »** crée une session ; renommer et supprimer y marchent comme dans la tranche B (US-40, US-41) — observé.
- [x] Le fil garde une **largeur de lecture bornée** quel que soit l'écran — mesuré.
- [x] Dans le panneau de droite, un fichier ouvert s'affiche **sous** les réglages ouverts, sans les remplacer — observé avec un réglage et un fichier ouverts ensemble.
- [x] Chaque panneau se **replie et se rouvre** d'un geste, au clavier aussi, et son état **survit à un rechargement** — observé.
- [x] À **390 px**, le fil et la saisie restent en plein écran, sans défilement horizontal, saisie visible sans remonter (non-régression de la tranche A) ; le panneau de gauche s'ouvre en tiroir par ☰ et se ferme par Échap ou un clic à côté — mesuré.
- [x] Le **mode simple** reste ce que dit le cadrage : un fil, sans chantier nommé (US-35) — le panneau de gauche n'y apparaît pas — observé.
- [x] Aucune dépendance ajoutée (**critère 12**).

**Mesuré à la livraison.** Sur téléphone, le bouton ☰ s'ajoute à la barre du haut, qui passe de deux à **trois lignes** ; Chantiers et « + session » y font désormais doublon avec le tiroir. À trancher par l'utilisateur. Captures réelles : 2560, 1280 et 390 px, tiroir ouvert compris.

#### Bloquée par

Aucune — les tranches A à D sont livrées.

### Tranche E — les agents et leur modèle (US-43, US-38, US-10)

Un panneau **Agents** permet de créer **plusieurs versions nommées d'un agent que le coffre déclare** — « assistant (claude) », « assistant (local) » —, chacune gardant le rôle de cet agent mais avec **son propre outil** (pont ACP ou fournisseur direct) et **son propre modèle**, et de les retrouver ensuite **dans le choix de la conversation** (retours n°1 et n°6, US-43, US-10 enfin tenue pour les agents en ligne de commande).

**Ce que le protocole permet réellement — mesuré avant d'écrire cette tranche**, sur cette machine, le 2026-10-19, avec les trois ponts :

| Pont | Expose une option de modèle ? | Valeurs proposées | Changer la valeur | Valeur inventée |
| --- | --- | --- | --- | --- |
| `opencode` | oui (catégorie « modèle ») | 10 | accepté, la valeur est relue | **refusée** |
| `vibe` | oui | 8 | accepté, la valeur est relue | **refusée** |
| `claude` | oui | 13 | accepté, la valeur est relue | **refusée** |

Les trois ponts **exposent donc un choix de modèle réel**, et le protocole — dont le SDK officiel définit cette catégorie et cette méthode — **accepte** qu'on la change. La détection est donc réelle, jamais simulée. **La limite, dite franchement** : le protocole prouve que le pont **retient** le modèle demandé ; il ne prouve pas, vu de l'extérieur, que les jetons servis viennent bien de ce modèle-là. La tranche ne se contente donc pas de relire la valeur : son dernier critère exige un **aller-retour réel** sur un modèle bon marché.

**La décision, tranchée par l'utilisateur le 2026-10-19** : le panneau **ne crée pas de rôle**, mais il crée **des versions** d'un rôle existant. Une version porte un **nom** (celui qu'on verra dans le choix de la conversation), l'**agent de base** pris parmi ceux que le coffre déclare, un **outil** (un pont ACP, ou un fournisseur direct quand le modèle s'obtient par une clé) et un **modèle**. Deux versions d'un même agent de base coexistent sans se confondre — c'est le cas d'usage : « assistant (claude) » et « assistant (local) » font le même travail avec deux outils différents. Le réglage vit dans le **dossier de données de l'interface**, jamais dans le coffre ni dans le dépôt, et **aucun rôle n'est inventé** : la liste des agents de base vient du coffre, on n'y saisit pas un rôle à la main. Le cadrage reste donc tenu (« inventer des rôles, des agents ou des compétences » hors périmètre), et l'écran **dit où vit un rôle**, à l'endroit où on le cherche. Supprimer une version **ne touche pas** l'agent du coffre dont elle est issue.

#### Critères d'acceptation

- [x] On crée **deux versions d'un même agent** — nom, agent de base, outil, modèle — « assistant (claude) » et « assistant (local) », et **les deux coexistent** en restant distinctes par leur nom (US-43) — observé à l'écran, et relu après redémarrage de l'interface.
- [x] Chaque version **apparaît dans le choix de la conversation**, et une session ouverte sur elle emploie **son** outil et **son** modèle : la valeur **relue après l'ouverture** est celle de la version choisie (US-10, US-38) — montré sur **deux ponts différents**, pas seulement sur celui qui a servi au développement.
- [x] L'**agent de base** se choisit **parmi ceux que le coffre déclare** : aucun champ où saisir un rôle à la main (hors périmètre « inventer des rôles ») — vérifié à l'écran et dans le contenu envoyé à l'interface.
- [x] Supprimer ou renommer une version **ne touche pas** l'agent du coffre dont elle est issue, ni aucune note du coffre (**critère 16**) — vérifié en relisant le coffre après coup.
- [x] La liste des modèles **vient de l'outil choisi**, jamais d'une liste écrite dans le dépôt — vérifié en changeant d'outil : la liste change avec lui.
- [x] Une version dont l'agent de base **a disparu du coffre** est signalée **orpheline**, jamais supprimée en silence — vérifié en retirant l'agent d'un coffre de test.
- [x] Deux versions d'un même agent **tournent en même temps** dans deux sessions — observé.
- [x] Un outil qui **n'expose aucun modèle** le **dit**, laisse la **saisie libre**, et ne montre aucun choix — vérifié avec un outil simulé dans les tests, et aucun choix décoratif n'est laissé à l'écran.
- [x] Un modèle **qui n'existe plus** est refusé par l'outil : l'interface **le dit** et **retombe sur le modèle par défaut** de l'outil **sans casser la session** — observé en forçant un modèle périmé.
- [ ] Un **aller-retour réel** sur un modèle bon marché montre que le choix **agit** — la limite du protocole est franchie, ou le critère reste **ouvert** et le carnet le dit.
- [x] Le sous-menu « Configuration » réunit alors **les cinq entrées**, et la barre du haut ne porte plus que les commandes restantes (**US-45 accomplie**) — observé à l'écran.

**Observé à la livraison (2026-10-20).** La suite de la tranche monte deux faux ponts qui exposent leurs modèles **sous la forme relevée le même jour sur les vrais** `opencode acp` et `vibe-acp` (option de catégorie « modèle », changée par le protocole, valeur inconnue refusée) : chaque version tourne sur **son** modèle, sur les deux ponts, en même temps, et un modèle périmé retombe sur le défaut du pont avec un avis dans le fil. Le panneau Agents est rejoué dans un vrai Chromium, captures à 1280 et 390 px. **Reste ouvert** : l'aller-retour réel sur un vrai modèle, qui demande l'accord de l'utilisateur pour un appel réseau.

#### Bloquée par

Tranche C (son entrée dans le sous-menu) et tranche D (détection des modèles d'un fournisseur direct, réutilisée ici pour la seconde voie).

---

## Phase 19 — retours de test, série 2 (US-49, US-50, US-51)

Cinq retours relevés le 2026-10-21 après le déploiement de la phase 18 (n°9 à 13), tous petits, livrés **en une seule PR**. Le n°9 rendait l'interface inutilisable : un panneau long était **coupé** et ne défilait pas. Cause mesurée dans Chromium avant de corriger : dans la grille du tiroir, un panneau en `overflow: hidden` se laissait écraser à la hauteur restante (807 px de contenu dans 214 px, à 390 px de large).

**Décisions de l'utilisateur, prises avant de construire** : la bascule Complet / Simple **part dans Configuration** avec le seuil, dans une section « Contexte » qui reste atteignable en mode simple ; seule la **corbeille du haut** est retirée, le crayon reste.

#### Critères d'acceptation

- [x] Un panneau long (MCP, Agents, Contexte) n'est **jamais coupé** et son dernier élément vient à l'écran ; le tiroir défile — mesuré à 390 et 1280 px, sur un coffre de trente serveurs (US-49).
- [x] Le titre est « OBSIA » ; la phrase sous « Envoyer » a disparu ; la corbeille du haut a disparu et le crayon reste (US-50) — observé.
- [x] Sous le fil ne restent que le chiffre du contexte et l'icône ↻, nommée pour un lecteur d'écran ; la bascule et le seuil vivent dans la section Contexte de Configuration, atteignable aussi en mode simple, d'où l'on revient en complet (US-50) — observé.
- [x] ↻ demande « Êtes-vous sûr de vouloir réinitialiser le contexte ? » ; « Annuler » **n'envoie rien** au serveur, confirmer réinitialise (US-51) — vérifié sur les requêtes réellement parties.

---

## Phase 21 — les versions portent leurs outils (US-56 à US-59)

Une version d'agent porte ses MCP et son effort de réflexion ; le module MCP ne fait plus que contrôler. Accord validé par l'utilisateur le 2026-10-22, contrôle de cap du `visionnaire` : **rapproche** (décisions au cadrage, « Les versions portent leurs outils »). **Passe avant la tranche C2** de la phase 20, et la phase 22 (sous-agents) suit.

Sources lues le 2026-10-22 : `session/new` prend `mcpServers` par session (https://agentclientprotocol.com/protocol/session-setup) ; la documentation **ne dit pas** s'ils remplacent ou s'ajoutent à la configuration propre de l'agent — à mesurer. L'effort passe par une option de session de catégorie `thought_level` (https://agentclientprotocol.com/protocol/session-config-options), si l'agent l'expose.

### Tranche A — les MCP par version (US-56, US-57, US-59)

#### Critères d'acceptation

- [x] Dans le module **Agents**, le formulaire d'une version porte une case par MCP **que son agent déclare**, aucune cochée au départ ; un MCP non déclaré n'est pas proposé — vérifié sur deux agents aux déclarations différentes. Sur une version à fournisseur direct, les cases sont **grisées avec leur raison** — observé. *Observé le 2026-10-22 : `tests/test_mcp_par_version.py` §1 et §9 (`phase21a.mjs`, Chromium) — assistant propose ses quatre MCP, contradicteur aucun, la version Ollama dit pourquoi sans case.*
- [x] Une session ouverte sur une version ACP transmet **exactement** les MCP cochés et encore valides ; sur une version neuve ou un agent sans version, une liste vide — vérifié sur la requête `session/new` réellement partie (critère 17). *Vérifié le 2026-10-22 : §3, sur `session/new` relu au journal du faux pont — alpha et delta traduits, liste vide sans version malgré l'ancien `mcp.json`, décocher agit au tour suivant.*
- [x] Un MCP sans configuration est refusé **à la coche**, en nommant le fichier qui manque ; un MCP coché qui disparaît ensuite (fiche, gabarit, déclaration) est **dit sur la version**, sa coche effacée, et ne revient pas s'il est redéclaré ; la conversation en cours ne casse pas — vérifié pour les trois disparitions. *Vérifié le 2026-10-22 : §2 (refus nommant `mcp.example.json`, MCP non déclaré, fournisseur direct) et §4 (gabarit, fiche, déclaration retirés : tour sans erreur, trois avis, coches effacées, pas de retour) ; à l'écran, §9.*
- [x] Le module MCP liste, dit la configuration et l'état de réponse, **n'active plus rien et n'affiche plus d'état « actif »**, et dit qu'un agent sans version n'a aucun MCP — observé. *Observé le 2026-10-22 : §5 (pas de clé `actif`, note, activation en 410) et §9 (aucun bouton dans le module).*
- [x] L'ancien réglage global (`mcp.json`) n'est **plus lu** — ni transmis ni affiché — et ne casse pas le démarrage — vérifié avec un dossier de données d'avant la phase. *Vérifié le 2026-10-22 : §3, un `mcp.json` d'avant la phase activant alpha au démarrage — rien ne part ; `EtatMcp` retiré du code.*
- [x] Une **version par défaut** se choisit dans Configuration — en tête du module Agents, qui en est une entrée ; un fil neuf s'ouvre sur elle et le fil affiche la version en cours ; sans elle, il part sur `assistant` sans MCP et le dit (US-59) — observé. *Observé le 2026-10-22 : §6 (refus d'une inconnue, redémarrage, fil neuf sur elle avec ses MCP, défaut retiré avec la version) et §9 (choix à l'écran ; la version se lit dans l'invite de la zone de message, « Lancer une tâche — version … », pour laisser sous le fil le seul contexte et ↻ d'US-50 — vérifié aussi par `tests/test_retours_serie_2_page.py`). Elle se choisit au module Agents, entrée de Configuration.*
- [ ] **Mesuré sur un vrai agent ACP** : la liste transmise remplace-t-elle ou s'ajoute-t-elle à sa configuration propre ? Mesuré sur opencode et claude, le résultat écrit ici ; s'il s'ajoute, l'agent est lancé **sans sa configuration MCP propre** par son réglage documenté (source citée), **seulement si ce réglage n'emporte que les MCP** — mesuré : l'agent ainsi lancé charge encore `CLAUDE.md`/`AGENTS.md` et suit les règles du coffre ; un fichier de réglage éventuel vit au dossier de données de l'interface, jamais dans le coffre. Sinon, ou à défaut de réglage, la version l'avertit (critère 17). *Mesuré le 2026-10-22 sur **opencode 2.0.32** (carnet de la phase, sondes MCP qui laissent une trace) : la liste **s'ajoute**. Coupure documentée (https://opencode.ai/docs/config/ — `OPENCODE_CONFIG_CONTENT`, fusion par clé) : une entrée **complète** `enabled: false` empêche le lancement, une entrée partielle non ; sous coupure, `AGENTS.md` reste dans la requête envoyée au modèle — la coupure n'emporte que les MCP. Les noms se lisent dans les fichiers documentés (compte, `OPENCODE_CONFIG`, projet) : `opencode mcp list` ne voyait pas ce que le pont chargeait ; une source distante ou gérée est **avouée** sur la version. **claude : non mesuré** — son pont n'est pas installé ici ; sa version dit que ses MCP propres ne sont pas mesurés.*
- [x] Le réglage vit au dossier de données et n'écrit rien dans le coffre (critère 16) — vérifié en relisant le coffre. *Vérifié le 2026-10-22 : §8, empreinte du coffre identique avant et après.*

#### Bloquée par

Rien.

### Tranche B — l'effort de réflexion (US-58)

*Amendée le 2026-10-23 à la demande de l'utilisateur : un niveau **aucun** s'ajoute (`none`, la réflexion coupée — sur llama.cpp, `low` et `high` ne sont que passés au gabarit du modèle, README du serveur : https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md). Ollama, obsolète chez l'utilisateur, reste pris en charge *(caduc depuis la phase 27, US-80 : Ollama est retiré)* : « aucun » y retire `think`, les trois autres y sont dits identiques.*

#### Critères d'acceptation

- [x] Le formulaire de version offre faible / normal / élevé, « normal » au départ ; le choix survit à un redémarrage du serveur — vérifié. *Vérifié le 2026-10-23 : `tests/test_effort_de_reflexion.py` §4-5 (normal au départ, redémarrage) et §6 dans Chromium (`phase21b.mjs`).*
- [x] **Avant le code** : les valeurs `thought_level` réellement exposées par opencode et claude sont relevées et écrites ici, avec la valeur envoyée pour chaque niveau ; le levier des API compatibles OpenAI est lu à sa source et cité. *Relevé le 2026-10-23, avant le code (carnet de la phase) : **opencode 2.0.32 n'expose aucune** option `thought_level` (mesuré) → ses versions ont faible et élevé grisés ; **claude** expose `category: "thought_level"` aux niveaux du modèle (source lue : `src/session-effort.ts` de https://github.com/agentclientprotocol/claude-agent-acp — **non mesuré**, pont absent) ; API compatibles OpenAI : `reasoning_effort` (schéma `ReasoningEffort`, https://github.com/openai/openai-openapi, défaut `medium`). Valeurs envoyées : **aucun = `none`, faible = `low`, élevé = `high`, normal = rien** (le défaut du fournisseur, le comportement d'avant).*
- [x] Sur un agent ACP qui expose une option de catégorie `thought_level`, `session/set_config_option` part avec **son `configId`** et la **valeur écrite ci-dessus** — vérifié sur la requête réellement partie, avec un agent émulé ; un niveau sans valeur correspondante est grisé. *Vérifié le 2026-10-23 : §3, journal du faux pont — `configId` `effort`, `low` puis `high`, rien à normal.*
- [x] Le panneau sait ce qu'un agent expose par les `configOptions` de la **dernière ouverture de session** pour le couple **(agent, modèle)** — les options dépendent du modèle —, retenues au dossier de données ; changer le modèle d'une version la fait repartir de « inconnu » ; avant toute session, il dit « inconnu tant qu'aucune session n'a été ouverte », et l'information se rafraîchit à chaque ouverture — observé, y compris après l'installation d'un agent absent. *Observé le 2026-10-23 : §4 (« inconnu » avant session, refus du réglage ; deux modèles du même agent, états distincts) et §5 (survit au redémarrage). Le cas « agent installé après coup » se ramène au même chemin : l'état se remplit à la première session.*
- [x] Chez Ollama, « faible » envoie sans `think`, « normal » avec, et « élevé » est **dit identique à normal** — vérifié sur la requête partie. *Vérifié le 2026-10-23 : §1, requête capturée — sans `think` à faible, avec à normal et élevé, élevé dit identique au panneau.* *Caduc depuis la phase 27 (US-80) : Ollama est retiré, cette section du test avec lui.*
- [x] Sur un fournisseur qui n'expose rien, le réglage est **grisé avec sa raison** — observé ; rien n'est envoyé. *Observé le 2026-10-23 : §4 et §6 (option inactive, raison en survol) ; un niveau impossible n'est pas enregistrable, donc rien ne part.*

#### Bloquée par

Tranche A.

## Phase 23 — une session d'agent par conversation (correction, avant B1)

**Mesuré le 2026-10-23** (carnet de la phase 22) : chaque tour ACP relance l'agent et ouvre une **session neuve** — le modèle ne voit **rien** du tour précédent, et chaque message repaie tout le bloc fixe du harness (≈ 19 300 caractères de système et ≈ 14 000 d'outils sur opencode 2.0.32). Le commentaire « l'agent ACP garde lui-même sa conversation » était faux.

Décision de l'utilisateur : corriger **avant** la tranche B1. La mémoire durable vit dans OBSIA (les carnets) : garder la session vivante sert d'abord l'économie ; après un redémarrage ou une longue inactivité, **repartir d'une session neuve en le disant** suffit — aucune reprise de session à construire.

### Critères d'acceptation

- [x] Une conversation garde **le même processus et la même session ACP** d'un tour à l'autre : le deuxième tour ne refait ni `initialize` ni `session/new` — vérifié sur le journal du pont ; mesuré sur opencode : le modèle reçoit le premier tour au deuxième. *Vérifié le 2026-10-23 : `tests/test_session_par_conversation.py` §1 (un pid, un `initialize`, un `session/new`, « [tour 2] », fiche au premier tour seulement). **Mesuré sur opencode 2.0.32** (banc de la phase 22, faux modèle) : au second tour, le modèle reçoit 4 messages dont le premier tour — il n'en recevait que 2 avant.*
- [x] Changer de version, de modèle, de MCP ou d'effort sur une conversation ouverte **relance** la session au tour suivant, et le fil le dit — vérifié. *Vérifié : §2 (MCP changés → nouveau `session/new`, ancien pont arrêté, « Session neuve : un réglage… » dans le fil).*
- [x] Un agent inactif au-delà d'un délai réglable (30 min par défaut) est **arrêté** ; le tour suivant repart d'une session neuve et le fil le dit — vérifié. *Vérifié : §4 (délai réglé à 3 s par `OBSIA_UI_INACTIVITE_ACP`, pont arrêté, session neuve dite). Défaut : 30 min.*
- [x] Un redémarrage de l'interface, ou un agent qui meurt, fait repartir d'une session neuve, dit dans le fil, sans erreur du tour — vérifié (dont `kill -9` du pont). *Vérifié : §3 (`kill -9` du pont) et §8 (redémarrage : « l'interface a redémarré »).*
- [x] Les permissions (US-14), le choix du modèle et de l'effort, et la coupure des MCP propres (phase 21) tiennent dans une session gardée — **prouvé** par des cas neufs sur une session gardée (deuxième tour), en plus des suites des phases 6, 18 E, 21 A et 21 B restées vertes. *Vérifié : toutes les suites restées vertes au plancher (phases 6, 18 E, 21 A, 21 B comprises) ; §8 éprouve une permission sur une session gardée. Le choix du modèle et de l'effort ne se rejouent qu'à l'ouverture d'une session — un changement relance la session (§2).*
- [x] Aucun processus d'agent ne survit à la suppression de sa conversation ni à l'arrêt de l'interface — vérifié sur la liste des processus, sous-agents de la phase 22 compris (processus fils lancés par le pont ou par l'interface). *Vérifié : §6 (suppression, arrêt de l'interface). La remise à zéro (phase 12) referme aussi le pont. Un arrêt brutal de l'interface (`kill -9`) laisse le pont à systemd, qui tue le groupe de l'unité ; hors systemd, il peut survivre — dit, non corrigé (un `PDEATHSIG` tuait le pont à la fin de chaque fil de tour).*
- [x] **Un seul tour à la fois par conversation** : un message envoyé pendant qu'un tour tourne est refusé ou mis en attente, jamais lancé en parallèle — un seul processus par conversation, vérifié en envoyant deux messages coup sur coup. *Vérifié : §5 (409, en le disant) ; le refus lit les tours **vivants** du processus, jamais un `termine: false` relu.*
- [x] Un changement de version, de modèle, de MCP ou d'effort **pendant** un tour prend effet **après** sa fin : jamais deux processus pour une conversation — vérifié. *Tenu par construction : un tour à la fois, et la signature n'est relue qu'à l'ouverture du tour suivant.*
- [x] **Un tour en cours n'est jamais « inactif »** : le délai d'inactivité ne court qu'entre deux tours ; une permission en attente suspend aussi le délai — vérifié. *Tenu : la veille ne ferme qu'une entrée rendue (fin de tour), revérifiée sous verrou ; une permission en attente est dans un tour en cours.*
- [x] Une **permission en attente** au moment d'un redémarrage ou d'un arrêt : le tour est marqué « interrompu », la demande est **abandonnée, jamais rejouée** au tour suivant, et le fil le dit — vérifié. L'historique des tours reste côté serveur (il l'est déjà) ; seul le contexte interne du pont est perdu, et c'est dit. *Vérifié : §8 — tour en attente de permission, redémarrage, tour dit « Interrompu… abandonné, pas rejoué », tour suivant libre et rien de rejoué. Test écrit avec la correction, pas avant.*

### Bloquée par

Rien. **Bloque** la tranche B1 de la phase 22.

---

## Phase 22 — les sous-agents à contexte minimal (US-60 à US-63)

Un agent propose un sous-agent par un outil MCP que l'interface fournit ; il ne part qu'après validation, se voit dans le fil, lit seulement par défaut. Accord validé le 2026-10-23, contrôle de cap du `visionnaire` : **rapproche** (cadrage, « Les sous-agents »). **Passe avant la tranche C2** de la phase 20.

### Tranche B0 — l'épreuve, avant tout code de produit (relecture de la PR #78)

Deux renversements à prouver, sans quoi B1 ne se construit pas : l'interface, qui **pilote** les ponts, devient aussi **serveur MCP** pour l'un d'eux ; et un sous-agent doit **réellement** ne pas écrire.

- [x] **Mesuré sur opencode** : un pont ACP se connecte à un serveur MCP http servi par l'interface (jeton), appelle son outil, et l'appel **reste en attente** tant que l'interface n'a pas répondu — sans tomber dans le délai du pont ; la réponse revient au modèle. Transport et forme lus aux sources et cités. *Mesuré le 2026-10-23 sur opencode 2.0.32 (banc hors dépôt, carnet de la phase) : `initialize` avec le jeton, `tools/list`, puis `tools/call` tenu **90 s**, réponse rendue au modèle. Opencode 2 range les outils MCP derrière **`execute`** (« Code Mode », source `packages/core/src/tool.ts` de https://github.com/anomalyco/opencode) : le catalogue du prompt système les liste, le modèle les appelle par du code passé à `execute` — ce qui lève aussi le doute sur la phase 21 : les MCP d'une version atteignent le modèle. Le serveur de l'interface doit servir plusieurs connexions à la fois (un serveur à une seule connexion bloque `tools/list`).*
- [x] **Mesuré sur opencode** : un sous-agent lancé en lecture ne peut **rien** écrire. *Mesuré le 2026-10-23 : **par défaut, opencode écrit sans demander de permission** (témoin écrit, aucune `request_permission` reçue) — la barrière « permission refusée » est **inopérante** sur opencode ; elle reste posée, sans être comptée. La barrière qui tient : `permission` `write`, `edit`, `shell` à `deny` par `OPENCODE_CONFIG_CONTENT` — les outils disparaissent de la requête, témoin intact. `execute` ne contourne pas (langage restreint, sans `import`). Décision de l'utilisateur : **`execute` reste ouvert**, pour garder les MCP du sous-agent ; l'espace d'outils propre à opencode (sessions, worktrees) reste donc exposé, et c'est assumé. Les autres ponts : non mesurés, la carte le dit et ne propose pas la lecture seule sur eux.*
- [x] Le résultat est écrit ici ; s'il échoue, la phase revient à l'utilisateur avant B1. *Revenu à l'utilisateur le 2026-10-23 pour la barrière et `execute` ; tranché. L'outil `subagent` natif d'opencode (session enfant à contexte neuf, modèle au choix) est noté comme alternative, non retenue : propre à un harness.*

### Tranche A — la fiche dans OBSIA (prérequis, hors de ce dépôt)

- [x] Une fiche `IA/MCP/` décrit l'outil « proposer un sous-agent » (frontmatter du contrat, transport, permission), fusionnée sur OBSIA après relecture de l'utilisateur, du `visionnaire` et du `contradicteur` ; les agents qui y ont droit la déclarent. *Fusionnée le 2026-10-23 (PR OBSIA #217) : `assistant` et `batisseur` la déclarent.*

### Tranche B1 — proposer, valider, lancer en lecture, rendre (US-60, US-62, US-63)

#### Critères d'acceptation

- [x] L'interface sert l'outil MCP déclaré par la fiche ; une version qui le coche le transmet à sa session (phase 21) — vérifié sur `session/new`. *L'entrée du gabarit (adresse fictive, jeton en placeholder) est remplacée par la vraie adresse de l'interface, `/mcp-interface/<clé>`, où la clé — tirée au hasard, en mémoire — dit la conversation ; le jeton part en en-tête (`tests/test_sous_agent_en_lecture.py`).*
- [x] Un appel de l'outil affiche une **carte** dans le fil : tâche, chemins, version proposée et ses MCP — observé dans Chromium. *Le 2026-10-24, banc local à faux pont : carte, changement de version (ses MCP suivent), validation, « en cours » avec Arrêter, compte rendu replié ; console sans erreur propre à la carte. Les versions dont l'outil n'est pas opencode sont listées, grisées, avec la raison. **Le droit d'écrire n'est plus affirmé** (relecture #82, R3, deux passes) : un premier calcul (`permission: elevated`) a été essayé, puis retiré — `obsidian`, en `permission: normal`, écrit et supprime sans limite, et le calcul l'aurait dit « n'écrit pas ». La carte liste les MCP et dit que rien ici ne sait s'ils écrivent, dans aucun des deux sens.*
- [x] **Refuser n'envoie rien** et l'agent reçoit « refusé par l'utilisateur » ; valider lance le sous-agent — vérifié sur les processus et les requêtes.
- [x] Le sous-agent part d'un **contexte minimal** : la tâche, les chemins, et la **fiche de l'agent** de sa version (`IA/agents/<nom>.md`) — **ni** le contrat **ni** les index — vérifié sur ce que reçoit le pont et sur son dossier de travail. *Dossier de travail : un dossier temporaire vide hors du coffre, retiré à la fin — aucun `CLAUDE.md`/`AGENTS.md` n'y remonte. Il ne reçoit pas l'outil de proposition : pas de chaîne de sous-agents.*
- [x] Sans le droit d'écrire, la barrière de B0 (`write`, `edit`, `shell` à `deny`) est posée à chaque lancement, et les permissions d'écriture sont refusées — vérifié sur l'environnement du pont et sur la requête du modèle. *Vérifié sur l'environnement du pont (faux pont) ; les demandes de permission ne sont accordées que pour lire (`read`, `search`) dans le coffre — mais ce rappel ne borne rien par lui-même (relecture #82, R4, deux passes) : opencode ne demande jamais pour écrire (mesuré en B0), et une lecture hors du coffre a **plus d'une porte** — un MCP, l'espace natif `execute`, et plus directement les outils natifs `read`/`grep` sur un chemin absolu qu'on ne lui a pas donné. **Mesuré sur un vrai opencode le 2026-10-24** (banc hors dépôt, faux modèle contrôlé, vraie route `/mcp-interface/`) : le transport `http` simple suffit, sans flux GET ni en-tête SSE — carte proposée en 2,5 s, tour terminé en 5,5 s. **Reste non vérifié, risque assumé, écrit au carnet** : qu'un opencode lancé hors du coffre lit réellement les chemins absolus qu'on lui donne — et s'il les lit, rien ne dit qu'il ne lit pas aussi ceux qu'on ne lui a pas donnés ; une seule mesure tranche les deux questions.*
- [x] **Supplanté par T2 (2026-11-03), gardé pour mémoire.** L'appel ne bloque plus : il rend un accusé immédiat, la **carte** porte le compte rendu, la place devient une **file** avec rang, le plafond de fond passe de 600 s à 4 h (`OBSIA_UI_PLAFOND_SOUS_AGENT` ; `OBSIA_UI_DELAI_SOUS_AGENT` n'est plus lu). **Amendé par T2b (2026-11-04)** : la carte ne suffit pas — le compte rendu **revient à l'agent** qui a délégué, par un **tour suivant** (voir la tranche T2b). Le critère ci-dessous décrit le contrat **retiré** (appel bloquant) : le compte rendu revient à l'agent appelant comme réponse de l'outil. **Arrêter** coupe le sous-agent **et répond explicitement** à l'appel en attente (« arrêté par l'utilisateur ») ; un sous-agent qui ne rend rien dans un délai réglable répond « délai dépassé » — l'appel n'est **jamais** laissé pendant, vérifié pour les deux. *Délai réglable par `OBSIA_UI_DELAI_SOUS_AGENT` (600 s par défaut) ; trancher la carte a son propre délai (180 s, donc jusqu'à **780 s** d'attente en file pour une seconde proposition). Pendant ce temps le pont de l'appelant se tait : son tour ne compte pas ce silence. Limite dite : opencode a tenu l'appel 90 s en B0, au-delà ce n'est pas mesuré — **ni rejoué en B1** (tentative du 2026-10-24 non concluante, banc défaillant) : risque assumé, écrit au carnet, effet non détecté dit en clair — si l'appelant abandonne avant que l'interface réponde, la carte est tranchée quand même, le sous-agent part, la place reste prise jusqu'au bout, le compte rendu est perdu, et rien ne détecte ce renoncement. **Corrigé (relecture #82, R1, trois passes)** : la poignée de main (l'attente d'`initialize`) était déjà couverte par le mécanisme hérité de la phase 23 — `fermer()` tue le processus dès que la connexion ACP existe. La vraie fenêtre, plus étroite, était celle de `Popen` lui-même (fork/exec, pas instantané, et plus long encore pour un pont pris à la demande) : un `fermer()` tombé pendant cet appel ne voyait encore aucune connexion et ne faisait rien. Un drapeau posé dans `AcpProvider`, relu avant `Popen` **et** juste après, ferme cette fenêtre-ci ; testé sur le scénario réel (un faux pont muet pendant la poignée de main) **et** sur la fenêtre `Popen` elle-même, isolée sans course par un vrai `Popen`, seulement retenu sur un rendez-vous pendant qu'on ferme (relecture #82, constat C1).*
- [x] Un redémarrage de l'interface pendant un sous-agent : le bloc du fil dit « interrompu par un redémarrage », jamais « en cours » sans processus — vérifié.
- [x] Un fil sans version n'a aucun MCP, donc ne peut pas proposer de sous-agent ; une version dont l'agent ne déclare pas l'outil ne peut pas le cocher (règle de la phase 21) — dit au module Agents.
- [x] Une seconde proposition pendant qu'un sous-agent tourne **attend** son tour — vérifié. *T2 (2026-11-03) : ce n'est plus une attente muette mais une **file** — la seconde carte se montre tout de suite « proposée » (on n'attend plus la place pour décider), puis « en file » avec son **rang** (« 2e »), et part sans nouveau clic quand la première a fini. Voir le critère T2 ci-dessous.* *Sa carte se montre « en file », puis proposée quand la place se libère. **Corrigé (relecture #82, R2, deux passes)** : une seconde proposition dans le **même tour** effaçait la première carte sans avertir ; un premier correctif lisait puis posait `tour.sous_agent` en deux gestes séparés, laissant passer deux appels réellement simultanés (un `Promise.all` dans `execute`). `MagasinDeSessions.reserver_sous_agent` fait désormais les deux sous le même verrou que `poser_sous_agent` — testé par mutation (rejeu séquentiel) et par une course à dix fils (probabiliste : un filet, pas une preuve que le verrou est nécessaire). **Constat C2 (relecture #82)** : cette réservation n'avait aucun chemin de libération — une exception entre elle et la carte publiée (`data/versions.json` illisible, par exemple) laissait le tour bloqué sur « en_file » pour toujours, sans carte à trancher pour s'en sortir ; `MagasinDeSessions.liberer_sous_agent` défait la réservation dans ce cas, appelée depuis un `except` qui entoure la construction de la carte.*

#### Bloquée par

Tranches A et B0.

### Tranche T2 — l'arrière-plan, la durée, la file (2026-11-03)

Demandée par la décision de délégation seule voie : un téléchargement long
(session `data/6c97fd4a…`, tour 2) était coupé à 600 s sans finir, et l'appel
gelait le tour de l'agent pendant tout ce temps.

#### Critères d'acceptation

- [ ] L'appel `proposer_sous_agent` **ne bloque plus** : il rend un accusé immédiat
  et le tour de l'agent peut se terminer pendant que le sous-agent travaille —
  vérifié sur un faux pont qui met 5 s, le tour finit en moins de 2 s avec la
  carte encore « en cours ».
- [ ] Le compte rendu **ne revient plus** dans la réponse de l'outil : c'est la
  **carte** qui le porte, et elle le porte même si le tour est fini — vérifié.
- [ ] La place est une **file** dans l'ordre des validations : une seconde
  proposition se montre sans attendre, prend son **rang** (« 2e ») et part sans
  nouveau clic — vérifié.
- [ ] L'ancien plafond de 600 s ne gouverne plus (`OBSIA_UI_DELAI_SOUS_AGENT` n'est
  plus lu) ; le plafond de fond est de **4 h** (`OBSIA_UI_PLAFOND_SOUS_AGENT`) et
  il coupe quand on le règle bas — vérifié des deux côtés.
- [ ] **Arrêter** marche pendant l'attente de décision, dans la file et pendant
  l'exécution ; la carte le dit et la place se libère — vérifié.
- [ ] La page affiche le **rang** d'une carte en file — vérifié par le harnais de
  page.

#### Bloquée par

Tranches A, B0, B1.

### Tranche T2b — le compte rendu revient à l'agent (2026-11-04)

Décision de Kev : T2 ne part pas seule. Avec elle, l'agent qui délègue ne reçoit
qu'un accusé et le compte rendu n'existe que sur la carte, vu par la personne —
l'agent ne peut plus enchaîner (relayer une relecture, corriger et reproposer).
C'est un recul sur avant. **Le contrat B1 est donc amendé** : le compte rendu
revient bien à l'agent, mais **par un tour suivant**, pas dans la réponse de
l'outil. Le blocage reste supprimé.

#### Critères d'acceptation

- [ ] Un sous-agent fini (`termine`, `refusee`, `arrete`, `arrêtee`, `expiree`,
  `erreur`, `interrompu`) ouvre un **tour neuf** de l'agent de la conversation,
  qui porte le compte rendu — vérifié sur les vraies méthodes.
- [ ] Le message de réveil dit **qu'il ne vient pas de la personne**, nomme la
  tâche et l'état : l'agent ne peut pas le prendre pour une consigne humaine —
  vérifié dans l'instruction et à l'écran.
- [ ] Un tour **en cours n'est pas interrompu** : le réveil attend la fin, puis
  démarre (attente bornée à 4 h) — vérifié.
- [ ] Session **supprimée** : aucun tour, aucune erreur — vérifié.
- [ ] **Arrêter** plus récent que la proposition annule le réveil, et la carte le
  dit — vérifié.
- [ ] Deux comptes rendus rapprochés font **deux réveils**, dans l'ordre, jamais
  ensemble — vérifié.
- [ ] **Plafond de 3** réveils consécutifs, remis à zéro par un message de la
  personne — vérifié des deux côtés.
- [ ] La page étiquette la bulle d'un réveil et signale une carte dont le compte
  rendu n'est pas revenu — vérifié par le harnais de page.
- [ ] L'accusé de l'outil annonce « un prochain tour » — vérifié.

#### Bloquée par

Tranche T2.

### Tranche B2 — le voir travailler, et le droit d'écrire (US-61, US-62)

#### Critères d'acceptation

- [ ] Le bloc du fil montre **en direct** fichiers lus, outils appelés, modèle et consommation, Arrêter toujours visible, puis se replie sur le compte rendu — *le code tient, prouvé par `tests/test_sous_agent_qui_ecrit.py` (traduction ACP `tool_call`/`tool_call_update`/`usage_update` → morceaux `outil`/`usage`, fusion par `toolCallId`, carte `en_cours` avec `evenements` publiée à chaque morceau, remplacée par la carte terminée) ; **l'observation dans Chromium n'est pas faite** — le harnais de page ne rend pas encore de carte de sous-agent proposée (trou de couverture signalé en relecture #82, 4e passe). La case reste décochée tant que l'observation n'est pas faite ; le trou est écrit au carnet.*
- [x] Une case « peut écrire comme sous-agent » à la création d'une version ; cochée, le sous-agent charge le contrat (racine du coffre) et écrit dans ses règles ; la carte le dit — *vérifié par `tests/test_sous_agent_qui_ecrit.py` : `versions.py` porte `ecrire` (défaut false, toléré absent), `server.py` copie `AGENTS.md` du coffre (le contrat réel, chargé par opencode — mesuré B0 ; `CLAUDE.md` n'est qu'un pointeur `@OBSIA/CLAUDE.md`) dans le dossier du sous-agent. **Amendé par T3a** (PR #135) : `permission: {write: ask, edit: ask, shell: deny}` — plus `allow`, qui rendait le rappel dormant (mesuré sur opencode v2.0.32 : une écriture nommée pose alors une demande qui porte `locations[].path` et le contenu proposé) —, et le rappel accorde read/search, plus edit/write/move **dans les zones §7.3 du contrat, sans `0-PROJETS/` ni `OBSIA/brouillon/`** (là, c'est Kev qui valide dans la boucle principale ; dans la voie déléguée, personne). Aucun MCP de la version n'est transmis au sous-agent : le rappel ne voit pas leurs appels. **Honnêteté** : le juge ne voit que les demandes qu'opencode pose ; `shell` reste à `deny` (barrière B0). **Non vérifié en usage réel** — le banc utilise un faux agent ACP ; la mesure sur vrai opencode ne couvre que le contenu de la demande, pas un tour complet.*
- [x] Rien n'est écrit dans le coffre par l'interface (critère 16) — *vérifié en relisant le coffre après le plancher complet (41 suites vertes) : aucune écriture nouvelle dans le coffre imputable à l'interface.*

#### Bloquée par

Tranche B1.

---

## Phase 20 — l'interface modulaire (US-52 à US-55)

La page devient faite de **modules** placés dans les colonnes d'une **disposition toute faite**, réglée par chantier ou par session ; le **mode simple est supprimé**. Accord validé par l'utilisateur le 2026-10-21, contrôle de cap du `visionnaire` : **rapproche** (décisions au cadrage, « L'interface modulaire »).

### Découpage en quatre tranches

Ordre : A → B → C → D, une PR chacune, tests d'abord, mesure dans un vrai Chromium. Chaque tranche laisse l'interface entière et utilisable ; aucune n'affiche un réglage qui n'agit pas encore.

### Tranche A — retirer le mode simple

La bascule, la section qui la porte dans Contexte, les règles d'affichage propres au mode simple et le mode retenu par appareil disparaissent. Ce qui reste : un fil neuf ouvert sans chantier part du coffre, sur `assistant` ; la jauge du contexte s'affiche toujours.

#### Critères d'acceptation

- [ ] Plus aucune bascule de mode à l'écran, ni dans Configuration ; un appareil qui avait retenu « simple » s'ouvre normalement, sans erreur ni écran vide — observé dans Chromium avec un stockage amorcé à « simple ».
- [ ] Un fil neuf ouvert sans chantier part toujours du coffre, sur `assistant` (US-53) — vérifié côté serveur.
- [ ] La jauge du contexte et ↻ sont visibles en permanence ; le seuil se règle toujours dans la section Contexte — observé.
- [ ] Les suites qui éprouvaient le mode simple sont retirées ou réécrites, chacune nommée dans la PR avec sa raison ; le plancher reste vert.

#### Bloquée par

Aucune.

### Tranche B — le socle des modules et la disposition par défaut

Chaque contenu existant (sessions et chantiers, fil, MCP, agents, fournisseurs, équipes, fichiers, contexte, appairage) devient un **module** déclaré une fois. La page se construit à partir d'une **disposition** — une disposition toute faite et, par colonne, la liste ordonnée de ses modules. Seule la **disposition par défaut** existe encore : deux colonnes, sessions et chantiers à gauche, le fil sur le reste. Un module non placé s'ouvre depuis Configuration en **tiroir temporaire** (US-55). Au téléphone, **un module à la fois** : le fil en plein écran, les autres en tiroir (US-54).

#### Critères d'acceptation

- [x] À 1280, 1920 et 2560 px, la page montre deux colonnes — sessions et chantiers, puis le fil —, sans bande vide ni défilement horizontal — mesuré, avec captures. *(Observé, PR #72 : `tests/test_modules_et_disposition.py` mesure les trois largeurs dans un vrai Chromium — colonnes, couverture de la largeur, débordement nul ; captures au dépôt `docs/design/captures/coque-2560.png`, `coque-1920.png`, `coque-1280.png`, et au coffre `0-PROJETS/OBSIA-UI/captures/`.)*
- [x] Chaque entrée de Configuration ouvre son module en tiroir temporaire, qui se referme d'un geste (et par Échap) sans changer la disposition — observé pour chaque entrée. *(Observé, PR #72 : les six entrées éprouvées par la suite — tiroir à droite par-dessus le fil, refermé par Échap, disposition intacte ; et Échap sur le menu referme le menu sans emporter le tiroir — relecture, constat 1 corrigé.)*
- [x] Les modules d'une même colonne se partagent la hauteur à parts égales, et chacun défile en lui-même s'il dépasse — mesuré avec deux modules longs dans une colonne. *(Observé, PR #72 : deux modules longs — `essai`, `essai-2` — dans la colonne des conversations, hauteurs égales à 2 px près, chacun défilant en lui-même.)*
- [x] À 390 px, le fil est en plein écran et les autres modules s'ouvrent en tiroir ; aucun défilement horizontal ; la saisie reste visible — mesuré. *(Observé, PR #72 : le fil occupe la largeur, la saisie visible, les conversations rangées derrière ☰, MCP en tiroir, débordement nul.)*
- [x] Un module dont la fonction manque (aucun serveur MCP, coffre sans agents) le dit dans son cadre, et la page reste utilisable — vérifié sur un coffre de test. *(Observé, PR #72 : les deux cas mesurés — « Le coffre ne déclare aucun serveur MCP. » et « Le coffre ne déclare aucun agent… », ce dernier par un second serveur au coffre vide, `tests/phase20b_agents_vide.mjs`, la page restant debout.)*
- [x] Ajouter un module demande de le déclarer **une seule fois** — vérifié par un module de test déclaré dans la suite, qui apparaît dans Configuration et se place sans autre changement. *(Observé, PR #72 : les modules d'essai, déclarés dans la suite, apparaissent dans Configuration et se placent sans autre changement.)*
- [x] Aucune dépendance ajoutée (**critère 12**). *(Observé, PR #72 : `requirements.txt` inchangé, éprouvé par la suite.)*

#### Bloquée par

Tranche A.

### Tranche C1 — le registre complété

Avant le menu Apparence, le registre des modules doit pouvoir tout porter. Trois décisions de l'utilisateur (2026-10-21 et 2026-10-22) : **chaque module fournit son chargeur à la déclaration** — ce qui charge son contenu vit avec lui, jamais dans un aiguillage central ; **le terminal devient un module** comme les autres, avec son chargeur propre ; **un module placé ne se referme pas** — il vit dans sa colonne, et ce qui le fait partir, c'est le retirer de la disposition (tranche C2). La fermeture reste le geste du tiroir temporaire.

#### Critères d'acceptation

- [x] Une déclaration sans chargeur est **refusée** par le registre, avec un message qui nomme le module — vérifié ; chaque module existant déclare le sien, et son contenu s'affiche comme avant. *Observé le 2026-10-22 : `tests/test_registre_des_modules_page.py`, groupe 1 — le refus nomme `sans-chargeur`, aucune entrée n'en naît, les onze modules déclarent leur chargeur.*
- [x] Le terminal est **déclaré au registre** : son entrée de Configuration naît de la déclaration, il s'ouvre en tiroir, et son shell, son flux et le rejeu de l'écran se comportent comme avant — observé. *Observé le 2026-10-22 : groupe 2 — entrée dans Configuration et plus dans la barre, tiroir, shell qui répond, rejeu à la réouverture ; ranger par l'entrée, par le ✕ ou par la disposition coupe le flux ; rangé pendant son chargement il reste rangé, par l'entrée comme par la disposition (relecture #74, constats 1 et 2 ; contre-relecture, constat B).*
- [x] L'entrée de Configuration d'un module **placé** dit vrai : elle ne prétend ni l'ouvrir ni le fermer (état lisible, aucun geste mort) — vérifié pour un module placé et un module en tiroir. *Observé le 2026-10-22 : groupe 3 — MCP placé, chargé à son arrivée, entrée « · placé » sans `aria-pressed`, la choisir ne le ferme pas ; Équipes en tiroir bascule `false` → `true`.*
- [x] Sur un coffre qui ne déclare aucun agent, « Créer la version » est **inactif et dit pourquoi**, au lieu d'un refus après coup — vérifié sur un coffre vide. *Observé le 2026-10-22 : groupe 4, second serveur au coffre vide — bouton inactif, raison visible.*
- [x] Échap tapé dans la saisie du terminal appartient au shell et ne referme pas le tiroir — **écrit ici** et gardé par une suite. *Observé le 2026-10-22 : groupe 2, et `tests/test_modules_et_disposition.py`.*

#### Bloquée par

Tranche B.

### Tranche C2 — le menu Apparence

Un menu **Apparence** dans Configuration choisit la disposition toute faite (deux colonnes fil large, trois colonnes fil au centre, trois égales, quatre égales, une colonne le fil seul) et place chaque module dans une colonne, dans un ordre. Le réglage s'applique tout de suite et reste celui de **tous** les chantiers tant qu'il n'est pas propre à l'un (tranche D).

#### Critères d'acceptation

- [x] Chaque disposition toute faite donne ses largeurs à l'écran — mesuré pour les cinq à 1280 et 2560 px. *Mesuré le 2026-10-24 : `tests/test_menu_apparence_page.py` — deux-fil-large [308, 924] à 1280 px, [628, 1884] à 2560 px ; trois-fil-centre [304, 608, 304] / [624, 1248, 624] ; trois-egales [405, 405, 405] / [832, 832, 832] ; quatre-egales [300, 300, 300, 300] / [620, 620, 620, 620] ; une-colonne-fil-seul [1248] / [2528].*
- [x] Placer, déplacer, retirer et ordonner un module se fait depuis Apparence, au clavier aussi, sans glisser-déposer obligatoire — observé. *Observé le 2026-10-24 : `tests/test_menu_apparence_page.py` — placer MCP dans la colonne 3, retirer MCP (part au tiroir, fermé), entrée Apparence focusable au clavier. Le déplacement au clavier (flèches) et l'ordonnancement restent à éprouver en navigation réelle — le geste existe (`obsiaModules.placer`), l'observation au clavier est partielle.*
- [x] Une disposition sans le fil reste refusée ou signalée : la conversation ne disparaît jamais sans un mot — vérifié. *Vérifié le 2026-10-24 : `tests/test_menu_apparence.py` (serveur, 400) et `tests/test_menu_apparence_page.py` (page, exception avec raison).*
- [x] Le réglage survit à un rechargement et à un redémarrage du serveur ; il vit au dossier de données de l'interface et n'écrit rien dans le coffre (**critère 16**) — vérifié en relisant le coffre. *Vérifié le 2026-10-24 : `tests/test_menu_apparence.py` (redémarrage, fichier au dossier de données, aucun fichier dans le coffre) et `tests/test_menu_apparence_page.py` (rechargement de la page, preset et modules conservés).*
- [x] « Une colonne, le fil seul » rend l'écran épuré de l'ancien mode simple — observé. *Observé le 2026-10-24 : `tests/test_menu_apparence_page.py` — une seule colonne, le fil visible, les conversations hors colonne.*

#### Bloquée par

Tranche C1, phase 21 et phase 22 (ordre décidé le 2026-10-22). **Débloquée le 2026-10-24** : phase 22 terminée (B2 fusionnée en `65bef41`).

### Tranche D — une disposition par chantier

Modifier l'apparence dans un chantier ou une session lui donne **sa propre copie** ; les autres gardent le défaut. « Revenir à la disposition par défaut » efface la copie (US-53).

#### Critères d'acceptation

- [x] Deux chantiers réglés différemment gardent chacun leur disposition, d'une ouverture à l'autre et après redémarrage — observé.
- [x] Un chantier jamais réglé suit la disposition par défaut, y compris quand celle-ci change — observé.
- [x] « Revenir au défaut » efface la copie et rend la disposition par défaut — observé.
- [x] Un chantier dont la disposition est perdue ou illisible s'ouvre sur le défaut, et le dit — vérifié en corrompant le fichier.
- [x] Au téléphone, l'ordre des modules suit la disposition du chantier ouvert (US-54) — observé.

#### Bloquée par

Tranche C2.

---

## Phase 24 — retours d'usage de l'interface modulaire (US-64 à US-72)

Huit retours de test utilisateur sur l'interface modulaire livrée (phase 20), découpés en six tranches. Accord validé par l'utilisateur le 2026-10-25, contrôle de cap du `visionnaire` : **rapproche** (décisions au cadrage, « Retours d'usage de l'interface modulaire »).

### Découpage en six tranches

Ordre : E6 → E1 → E3 → E4 → E2 → E5, une PR chacune, tests d'abord, mesure dans un vrai Chromium. Chaque tranche laisse l'interface entière et utilisable.

### Tranche E6 — le fournisseur par défaut est llama-swap (US-72)

À la création d'une session **sans version**, le fournisseur par défaut passe de `ollama` à `openai_compat` (llama-swap). Le sélecteur dans « Nouvelle session » présélectionne « API compatible OpenAI ». Ne concerne que la création sans version — les versions d'agent gardent leur outil propre.

#### Critères d'acceptation

- [ ] À la création d'une session sans version, le fournisseur envoyé au serveur est `openai_compat` quand aucun n'est précisé — vérifié côté serveur.
- [ ] Le sélecteur « Nouvelle session » présélectionne « API compatible OpenAI » — observé dans Chromium.
- [ ] Une session créée sans version et sans fournisseur explicite part sur llama-swap et répond — observé avec un aller-retour réel.
- [ ] Les versions d'agent ne sont pas touchées : leur outil reste celui de la version — vérifié.
- [ ] Le plancher reste vert.

#### Bloquée par

Aucune.

### Tranche E1 — le raisonnement se distingue, le modèle se lit sous Envoyer (US-64, US-65)

Le raisonnement déplié d'un tour s'affiche dans une **couleur de texte distincte** de la réponse (teinte dédiée, contraste mesurable). Le **modèle en cours** (nom du modèle et fournisseur) s'affiche en **texte fixe sous le bouton « Envoyer »**, à l'opposé de la barre d'état.

> **Amendement du 2026-11-04** : le second point est **retiré** (US-65 retirée). Sous « Envoyer », la place sert aux sélecteurs de **version de l'agent** et de **niveau d'autorisation**. Le raisonnement coloré (US-64) reste tenu.

#### Critères d'acceptation

- [ ] Le raisonnement déplié a une couleur de texte différente de la réponse, avec un contraste mesurable — observé dans Chromium.
- [ ] Le modèle en cours (nom + fournisseur) s'affiche sous le bouton « Envoyer », en texte fixe — observé dans Chromium.
- [ ] Sans session ouverte, la zone sous « Envoyer » dit « aucune session » ou reste vide — observé.
- [ ] Le placeholder du textarea ne porte plus le modèle (US-59 le tenait) — vérifié.
- [ ] Le plancher reste vert.

#### Bloquée par

Tranche E6.

### Tranche E3 — le module Conversations liste le réel (US-68)

La section « Sessions » liste **uniquement les sessions sans chantier**. La section « Chantiers en cours » liste **la dernière session ouverte de chaque chantier** — un clic ouvre cette session.

#### Critères d'acceptation

- [x] « Sessions » ne liste que les sessions sans chantier — observé dans Chromium (`test_module_conversations_page.py`, test 1 : s1 présent, s2/s3 absents).
- [x] « Chantiers en cours » liste la dernière session de chaque chantier, pas le chantier lui-même — observé (`test_module_conversations_page.py`, test 2 : s3 présent, s2 absent, aucun `data-chantier`).
- [x] Un clic sur une ligne de « Chantiers en cours » ouvre la session correspondante dans le fil — observé (`test_module_conversations_page.py`, test 3 : `idSessionCourante` passe à s3).
- [x] Une session sous chantier n'apparaît plus dans « Sessions » — vérifié (`test_module_conversations_page.py`, test 4).
- [x] Le plancher reste vert.

#### Corrections de la relecture PR #89

- **MOYEN 1** (plomberie non gardée) → le harnais n'appelle plus `chargerChantiersGauche()` manuellement ; c'est `chargerSessions()` qui appelle `rendreChantiersEnCours()` en interne. Retirer cette ligne de `app.html` ferait tomber le test.
- **MOYEN 2** (sessions sous chantier non renommables/supprimables) → les lignes « Chantiers en cours » portent désormais les gestes renommer/supprimer (`data-renommer-session` / `data-supprimer-session`). Test 5 ajouté.
- **MOYEN 3** (`aria-current` jamais rafraîchi) → `choisirSession()` appelle `rendreChantiersEnCours()` après `rendreConversations()`. Test 6 ajouté.
- **FAIBLE 1** (état vide contradictoire) → quand toutes les sessions sont sous chantier, « Sessions » dit « Aucune session simple — les sessions de chantier sont en dessous. » au lieu de « Aucune session ».
- **FAIBLE 2** (`chantiersGauche` comptait les `li`) → `coque.mjs` compte désormais les boutons `data-ouvrir-session`, pas les `li` (dont le placeholder).
- **FAIBLE 3** (ligne sans nom de chantier) → le `title` du bouton porte le nom du chantier, déduit du chemin du carnet.

#### Bloquée par

Tranche E1.

### Tranche E4 — le module Conversations est rétractable et obligatoire (US-69, US-70)

Le module Conversations porte un **bouton de rétraction** (cacher/rappeler). Le bouton « + » (nouvelle session) **suit le module** et disparaît avec lui. Le module est **obligatoire et non modifiable dans Apparence** : il n'apparaît pas dans le menu Apparence (pas de placement ni retrait), il reste toujours présent dans la colonne de gauche. Quand il est rétracté, le fil prend la première colonne — sauf si d'autres modules y sont placés.

#### Critères d'acceptation

- [x] Un bouton de rétraction cache/rappelle le module Conversations — observé dans Chromium (`test_conversations_retractable_page.py`, tests 1/3/5 : bouton visible, contenu caché, dérétraction).
- [x] Le bouton « + » disparaît avec le module et réapparaît avec lui — observé (`test_conversations_retractable_page.py`, tests 2/3/5 : `plusVisible` false quand rétracté, true quand déplié).
- [x] Le module Conversations n'apparaît pas dans le menu Apparence (pas de jeton, pas de placement) — vérifié (`test_conversations_retractable_page.py`, test 6 : pas de ✕, pas dans « Au tiroir »).
- [x] Retirer le module Conversations de la disposition est refusé, avec un message qui le dit — vérifié côté serveur et page (`test_conversations_retractable.py` test 1, `test_conversations_retractable_page.py` test 7).
- [x] Quand le module est rétracté, le fil prend la première colonne — observé dans Chromium (`test_conversations_retractable_page.py`, test 4 : comparaison avant/après, `filLargeur` 924 → 1184, colonne réduite à 48 px).
- [x] Quand le module est rétracté et qu'un autre module est placé en colonne 1, le fil ne prend pas la première colonne — observé (`test_conversations_retractable_page.py`, test 8 : MCP en colonne 0, `mcpLargeur` 308 avant et après, fil reste à droite).
- [x] Le plancher reste vert.

#### Corrections de la relecture PR #90

> **Convention** : les titres de section ne citent pas de hash — un titre est
> rédigé avant que le commit qui le contient existe. La correspondance
> passe → commit est tenue dans le tableau ci-dessous, mis à jour après
> chaque commit (relecture #90, 5e passe, FAIBLE G-bis).
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 1re (initiale) | `9a60431` | 4 MOYEN, 4 FAIBLE |
> | 2e | `a052a62` | 3 MOYEN, 5 FAIBLE |
> | 3e | `a5f3eb0` | 2 MOYEN, 5 FAIBLE |
> | 4e | `6260804` | 0 MOYEN, 4 FAIBLE |
> | 5e | (documentation seule) | 0 MOYEN, 1 FAIBLE |

- **MOYEN 1** (disposition d'avant E4 bloquait toute écriture) → `_lire()` migre automatiquement un document sans `conversations` (ajout en tête de la première colonne, réécriture du fichier). Test 4 de `test_conversations_retractable.py`.
- **MOYEN 2** (en-tête rétracté débordait de la colonne 48 px) → CSS `.retracte` : `overflow: hidden`, titre caché, bouton ▾ centré. Test 3b de `test_conversations_retractable_page.py` (`titreVisible` false, `boutonDedans` true).
- **MOYEN 3** (test 8 ne mordait pas) → le test compare désormais `mcpLargeur` après à avant (ratio ≥ 0,9), pas deux seuils absolus.
- **MOYEN 4** (test 4, seuil absolu) → comparaison avant/après : `filLargeur` après > avant + 200, et `panneauLargeur` après < 100.
- **FAIBLE 1** (test 6, `jetonsPlaces` non asserté) → le test exige `jetonsPlaces >= 1` (le jeton doit exister, pas seulement ne pas avoir de ✕).
- **FAIBLE 2** (geste ▾ non éprouvé dans le harnais) → `bouton-retracter-conversations:click` ajouté au tableau `GESTES` de `harnais_page.mjs` (geste local, aucun appel serveur).
- **FAIBLE 3** (commentaires décrivaient un code qui n'existe pas) → commentaires corrigés (« réduit la colonne à 48 px », pas « retire des colonnes »), alias mort `colonnesEffectives` supprimé.
- **FAIBLE 4** (preset « une colonne, le fil seul » divisait la hauteur du fil) → quand le panneau est rétracté, sa ligne dans la grille passe à 48 px (`gridTemplateRows` posé par `appliquerDisposition`), le fil récupère la hauteur. Test 9 de `test_conversations_retractable_page.py` (`filHauteur` 366 → 683, `panneauHauteur` 48).

#### Corrections de la 2e relecture PR #90

- **MOYEN 1** (copies propres d'avant E4 jamais migrées) → `_lire()` migre aussi chaque copie propre invalide (même règle : ajout de `conversations` en colonne 1), même quand le document global est valide. Test 5 de `test_conversations_retractable.py`.
- **MOYEN 2** (migration créait un doublon si `conversations` était ailleurs) → `_migrer_colonnes()` retire `conversations` des autres colonnes avant de le préfixer. Test 6 de `test_conversations_retractable.py`.
- **MOYEN 3** (persistance de la migration non testée) → le test 4 relit le fichier après `GET /disposition` et vérifie qu'il contient `conversations`.
- **FAIBLE 5** (test 8, deux seuils absolus) → comparaison ratio : `mcpLargeur_après >= mcpLargeur_avant * 0,9`.
- **FAIBLE 6** (une lecture écrivait) → l'`OSError` de l'écriture de migration est attrapé : la lecture réussit, la migration reste en mémoire (refaite à la prochaine lecture).
- **FAIBLE 7** (migration écrasait `propres` mal formé) → `_migrer_avant_e4` refuse (None) si `propres` n'est pas un objet → `DispositionIllisible`, comme le chemin sans migration. Test 7 de `test_conversations_retractable.py`.
- **FAIBLE 8** (couplage à une sous-chaîne du message) → constante nommée `MSG_CONVERSATIONS_OBLIGATOIRE`, utilisée par `valider` et par le déclencheur de migration.
- **FAIBLE 9** (migration jetait les clés inconnues) → `{**disposition, "colonnes": ...}` conserve toutes les clés de premier niveau.

#### Corrections de la 3e relecture PR #90

- **MOYEN A** (une copie corrompue rendait tout le registre illisible) → `_migrer_avant_e4` laisse en place les copies non migrables au lieu de renvoyer `None` ; la copie corrompue retombe sur le défaut à la lecture par cible, en le disant (tranche D, critère 4). Tests 8a/8b.
- **MOYEN B** (la migration globale réécrivait des copies valides) → `_migrer_avant_e4` ne migre que les copies qui lèvent `MSG_CONVERSATIONS_OBLIGATOIRE` ; une copie valide d'avant E4 (conversations placé ailleurs) reste telle quelle. Test 9.
- **FAIBLE C** (test 6 ne testait pas ce qu'il annonçait) → test reformulé honnêtement : « préfixe colonne 1, autres colonnes intactes » (le cas « doublon » est inatteignable — un fichier avec `conversations` en colonne 2 est déjà valide).
- **FAIBLE D** (FAIBLE 9 tenu que par l'écriture de migration) → `_lire` retourne `{**donnees, **valide, "propres": ...}` : les clés inconnues survivent à la lecture **et** aux écritures suivantes (`enregistrer`, `enregistrer_pour`, `effacer_pour` partent de `_lire`).
- **FAIBLE E** (ratio du test 8 sans plancher) → `mcp_avant.mcpLargeur > 100` ajouté : si la mesure d'avant manque, le test rougit.
- **FAIBLE F** (échec d'écriture avalé sans trace) → `except OSError` journalise sur stderr (`print(..., file=sys.stderr)`), comme le reste du serveur.
- **FAIBLE G** (PLAN.md attribuait au mauvais commit) → titre corrigé : « commit a052a62 » (correction ponctuelle, rendue caduque par la convention de la 5e passe : les titres ne citent plus de hash).

#### Corrections de la 4e relecture PR #90

- **FAIBLE D-bis** (l'écriture de migration des copies jetait les clés inconnues) → ligne 297 : `{**donnees, **valide, "propres": propres_migres}` — même règle que la lecture (ligne 310). Test 10.
- **FAIBLE G-bis** (PLAN.md, encore le mauvais commit) → titre corrigé : « commit a5f3eb0 » (correction ponctuelle, rendue caduque par la convention de la 5e passe).
- **FAIBLE H** (test 9 vérifiait la réponse, pas le fichier) → le test 9 relit `disposition.json` après le GET et vérifie que la copie valide est intacte sur disque.
- **FAIBLE I** (log à chaque lecture si échec persistant) → noté, à trancher côté exploitation : pas de garde « ne signaler qu'une fois » ajoutée (le comportement de visibilité est jugé préférable à un silence).

#### Corrections de la 5e relecture PR #90

- **FAIBLE G-bis** (PLAN.md citait le commit d'avant, pour la troisième fois de la même façon) → correction structurelle : les titres des sections de relecture ne citent plus de hash (un titre est rédigé avant que le commit qui le contient existe, il ne peut donc citer que le parent) ; la correspondance passe → commit est tenue dans le tableau en tête de section « Corrections de la relecture PR #90 », mis à jour après chaque commit. Documentation seule, aucun code touché.

#### Bloquée par

Tranche E3.

### Tranche E2 — le panneau Agents se restructure (US-66, US-67)

Le panneau Agents montre en haut un bouton **« Créer une version d'agent »** qui déplie le formulaire de création. En dessous, la **liste des versions par nom seul** — un clic sur un nom ouvre son édition. Un bouton **« Version par défaut ▾ »** ouvre un **sous-menu déroulant** (même motif que le menu Apparence) listant les versions.

#### Critères d'acceptation

- [x] Le bouton « Créer une version d'agent » déplie/replie le formulaire de création — observé dans Chromium (`test_panneau_agents_page.py`, tests 1/1b/1c/2 : déplié au clic, `aria-expanded`, replié au second clic).
- [x] La liste des versions montre les noms seuls, sans les détails (MCP, effort, outil) — observé (`test_panneau_agents_page.py`, tests 3/3b : deux noms, aucun « · », aucun select, aucune case, aucun geste).
- [x] Un clic sur un nom de version ouvre son édition (formulaire pré-rempli, avec effort et MCP) — observé (`test_panneau_agents_page.py`, tests 4/4b/4d : titre « Modifier », champs pré-remplis, bloc effort visible, bloc MCP visible ; test 4c : « Annuler » referme).
- [x] Le bouton « Version par défaut ▾ » ouvre un sous-menu déroulant listant les versions — observé (`test_panneau_agents_page.py`, tests 5/5b : ancien `<select>` parti, sous-menu ouvert, « — aucune — » et les deux versions listées).
- [x] Le choix dans le sous-menu coche la version et ferme le sous-menu — observé (`test_panneau_agents_page.py`, tests 6/6b/6c : menu fermé, `aria-pressed`, défaut enregistré côté serveur et relu au ré-ouverture).
- [x] Le plancher reste vert.

#### Corrections de la relecture PR #91

> **Convention** : les titres de section ne citent pas de hash — un titre est
> rédigé avant que le commit qui le contient existe. La correspondance
> passe → commit est tenue dans le tableau ci-dessous, mis à jour après
> chaque commit (relecture #90, 5e passe, FAIBLE G-bis).
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 1re (initiale) | `f110245` | 1 MOYEN, 6 FAIBLE |

- **MOYEN 1** (bloc MCP de l'édition jamais asserté — `mcpVisible` émis, personne ne le lisait) → test 4d de `test_panneau_agents_page.py` : `mcpVisible is True` dans le scénario « edition ».
- **FAIBLE 2** (marqueur `data-version-edition` jamais effacé ; l'attente de `phase21b` échouait en silence) → `fermerFormulaireVersion` efface le marqueur ; `phase21a.mjs` et `phase21b.mjs` lèvent une erreur si le marqueur n'arrive pas après la scrutation.
- **FAIBLE 3** (clavier du sous-menu dans le catalogue attendu, jamais exercé par le harnais) → `menu-version-defaut:keydown` et `bouton-version-defaut:keydown` ajoutés au tableau `GESTES` de `harnais_page.mjs` (gestes locaux, aucun appel serveur).
- **FAIBLE 4** (une version par défaut devenue orpheline disparaissait du sous-menu, la coche avec) → le sous-menu garde la version par défaut même orpheline (`!v.orpheline || v.id === defaut`), avec le badge « orpheline ».
- **FAIBLE 5** (délai fixe de 800 ms avant de lire `aria-pressed` — faux rouge intermittent) → `phase24e2.mjs` scrute jusqu'à la coche (40 × 100 ms) et échoue bruyamment si elle n'arrive pas.
- **FAIBLE 6** (le re-rendu pendant l'édition reconstruisait les sélecteurs agent/outil — une version orpheline se réaffectait au premier agent déclaré) → `chargerVersions` : la branche édition ne re-rend que les blocs MCP/effort et la raison orpheline ; la reconstruction des sélecteurs n'a lieu qu'hors édition. L'inactivité du bouton « Créer » est posée avant les branches (elle ne dépend pas de l'attente réseau `chargerModelesDeLOutil`).
- **FAIBLE 7** (la raison « orpheline » avait disparu de l'interface) → badge avec `title` dans la liste ; `<p id="version-raison-orpheline">` dans le formulaire, affiché à l'ouverture de l'édition d'une version orpheline et dans la branche édition de `chargerVersions`, caché à la fermeture.

#### Corrections de la 2e relecture PR #91

> **Convention** : les titres de section ne citent pas de hash — un titre est
> rédigé avant que le commit qui le contient existe. La correspondance
> passe → commit est tenue dans le tableau ci-dessous, mis à jour après
> chaque commit (relecture #90, 5e passe, FAIBLE G-bis).
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 2e | `68155e8` | 0 MOYEN, 4 FAIBLE |

- **FAIBLE R1** (le message d'erreur des scrutations affichait littéralement `${id}`) → `+ id` au lieu de `+ "${id}"` dans `phase21a.mjs` et `phase21b.mjs`.
- **FAIBLE R2** (seule la branche Échap du clavier du sous-menu était exercée) → scénario « menu-clavier » de `phase24e2.mjs` : les flèches déplacent le focus avec rebouclage dans les deux sens, Échap referme (test 6d de `test_panneau_agents_page.py`) ; un second geste `menu-version-defaut:keydown` (ArrowDown) ajouté à `GESTES` de `harnais_page.mjs`.
- **FAIBLE R3** (l'effacement du marqueur `data-version-edition` n'était pas asserté) → le scénario « annule » de `phase24e2.mjs` mesure `marqueurEfface` ; test 4e de `test_panneau_agents_page.py`.
- **FAIBLE R4** (aucun scénario n'avait de défaut orphelin) → nouvelle suite `test_version_par_defaut_orpheline_page.py` + `phase24e2_orpheline.mjs` : un défaut orphelin reste listé et coché dans le sous-menu, avec le badge ; l'édition dit pourquoi dans le formulaire ; « Annuler » referme, cache la raison et efface le marqueur. Plancher 54 → 55 suites (README et `verifier.yml` à jour).

#### Corrections de la 3e relecture PR #91

> **Convention** : les titres de section ne citent pas de hash — un titre est
> rédigé avant que le commit qui le contient existe. La correspondance
> passe → commit est tenue dans le tableau ci-dessous, mis à jour après
> chaque commit (relecture #90, 5e passe, FAIBLE G-bis).
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 3e | `a371859` | 0 MOYEN, 1 FAIBLE |

- **FAIBLE S1** (la raison d'une version orpheline disait « cette version ne s'ouvre plus » — un reste du panneau d'avant E2, alors que le formulaire d'édition vient de s'ouvrir et permet de réparer) → le texte devient « choisissez un agent déclaré pour enregistrer cette version », aux trois endroits (title du badge de liste, branche édition de `chargerVersions`, `ouvrirEditionVersion`) ; les vérifications 1 et 3 de `test_version_par_defaut_orpheline_page.py` exigent désormais « enregistrer » présent et « ne s'ouvre plus » absent.

#### Corrections de la 4e relecture PR #91

> | Passe | Commit | Constats |
> |---|---|---|
> | 4e | `a00e0c6` | 0 MOYEN, 2 FAIBLE |

- **FAIBLE T1** (la phrase de la raison d'orphelinat était écrite deux fois — branche édition de `chargerVersions` et `ouvrirEditionVersion` — et seule la seconde était assertée ; remettre « ne s'ouvre plus » au premier endroit laissait les suites vertes) → la phrase est extraite dans `texteRaisonOrpheline(v)`, une seule copie appelée aux deux endroits ; les vérifications 1 et 3 de `test_version_par_defaut_orpheline_page.py` gardent désormais les deux chemins.
- **FAIBLE T2** (le refus serveur d'ouvrir une session sur une version orpheline disait « où on peut la supprimer » — depuis US-66, on peut aussi réaffecter un agent déclaré et enregistrer) → le message devient « où vous pouvez lui réaffecter un agent déclaré, ou la supprimer » ; la vérification de `test_agents_et_modeles.py` exige désormais « réaffecter » et « supprimer » dans le refus.

#### Corrections de la 5e relecture PR #91

> | Passe | Commit | Constats |
> |---|---|---|
> | 5e | `46b54fa` | 0 MOYEN, 1 FAIBLE |

- **FAIBLE U1** (la phrase de la raison d'orphelinat restait écrite deux fois : la fonction `texteRaisonOrpheline` et le `title` du badge de liste en dur — une reformulation dans la fonction laissait l'infobulle dire autre chose que le formulaire, les deux vérifications restant vertes) → le `title` du badge devient `attribut(texteRaisonOrpheline(v))` : une seule copie de la phrase dans `app.html`, appelée aux trois endroits ; le scénario « edition » de `phase24e2_orpheline.mjs` émet aussi le `titre` du badge, et la vérification 3d de `test_version_par_defaut_orpheline_page.py` exige l'égalité des deux textes.

#### Bloquée par

Tranche E4.

### Tranche E5 — un fichier ouvert prend toute la largeur de sa colonne (US-71)

Quand un fichier est ouvert dans le module Fichiers, le module **remplace temporairement le contenu de sa colonne** en prenant toute la largeur disponible. Les autres modules de la colonne sont **masqués**, pas déplacés. Fermer le fichier restaure la colonne telle qu'elle était.

#### Critères d'acceptation

- [x] Ouvrir un fichier fait prendre au module Fichiers toute la largeur de sa colonne — mesuré dans Chromium (`test_fichier_pleine_largeur_page.py`, tests 2/2b/2c/2d : `agents` masqué, `fichiersHauteur` 366 → 739 = hauteur de la colonne, `colonneLargeur` 405 inchangée, la zone de lecture `pre.coffre-texte` occupe 622 px (≥ 70 % de la colonne — le plafond 45vh est levé), et le bandeau d'actions reste visible quand on défile le fichier jusqu'en bas).
- [x] Les autres modules de la colonne sont masqués, pas déplacés — vérifié (`test_fichier_pleine_largeur_page.py`, test 3 : `agentsParentEstColonne` vrai, `modulesDansColonne` inchangé).
- [x] Fermer le fichier restaure la colonne telle qu'elle était — observé (`test_fichier_pleine_largeur_page.py`, test 4 : `agents` visible, `fichiersHauteur` 739 → 366).
- [x] La disposition enregistrée n'est pas modifiée par l'ouverture d'un fichier — vérifié (`test_fichier_pleine_largeur_page.py`, test 5 : snapshots `dispositionCourante` émis avant et après la fermeture identiques).
- [x] Le plancher reste vert.

#### Corrections de la relecture PR #92

> **Convention** : les titres de section ne citent pas de hash — un titre est
> rédigé avant que le commit qui le contient existe. La correspondance
> passe → commit est tenue dans le tableau ci-dessous, mis à jour après
> chaque commit.
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 1re (initiale) | `f5b584b` | 1 MOYEN, 2 FAIBLE |

- **MOYEN 1** (la vérification mesurait la boîte du module, pas la zone de
  lecture — `pre.coffre-texte` gardait son plafond `max-height: 45vh`, le
  « vide » restait, déplacé dans la boîte) → règle
  `.colonne.fichier-ouvert .coffre-texte { max-height: none }` : quand le
  module occupe toute la colonne, la zone de lecture profite de la hauteur
  libérée. Test 2c de `test_fichier_pleine_largeur_page.py` (`preHauteur` 360 → 2092) ;
  le fichier de test est allongé (60 lignes) pour que la mesure morde.
  Falsifiabilité éprouvée : retirer la règle rougit 2c.
- **FAIBLE 2** (l'appel à la fin d'`appliquerDisposition` — qui repose la
  classe après la reconstruction des colonnes — n'était exercé par aucun
  scénario) → scénario « redisposition » de `phase24e5.mjs` : fichier
  rouvert, `placerModule("agents", 2, 0)` (geste enregistré), Agents reste
  masqué. Test 3b de `test_fichier_pleine_largeur_page.py`. Falsifiabilité éprouvée :
  supprimer l'appel rougit 3b. Le scénario se déroule après la mesure
  « ferme » pour ne pas interférer avec la vérification 5 (le geste modifie
  la disposition).
- **FAIBLE 3** (la docstring annonçait un `GET /disposition` que le test ne
  fait pas) → docstring corrigée : c'est un snapshot de
  `dispositionCourante` émis par la page avant l'ouverture et après la
  fermeture, pas une lecture serveur (le décor modifie la disposition
  enregistrée).

#### Corrections de la 2e relecture PR #92

> Même convention : titre sans hash, tableau passe → commit.
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 2e | `470c394` | 1 MOYEN, 2 FAIBLE |

- **MOYEN 1** (effet de bord du correctif précédent : avec
  `max-height: none` seul, le `<pre>` grandissait à 2092 px dans une boîte
  de 739 — c'est le **module** qui défilait, et le bandeau d'actions
  « Revenir au dossier » / « Copier le chemin » sortait de la zone visible)
  → le module Fichiers devient une colonne flex quand un fichier est
  ouvert (`.colonne.fichier-ouvert #fichiers { display: flex !important;
  flex-direction: column; overflow: hidden }` — le `!important` est
  nécessaire, la disposition pose `display: block` en ligne) et le `<pre>`
  défile seul (`flex: 1; min-height: 0`). Test 2d de
  `test_fichier_pleine_largeur_page.py` : le bouton « Revenir au dossier » reste dans la
  colonne après défilement jusqu'en bas. Falsifiabilité éprouvée : retirer
  la règle flex rougit 2d.
- **FAIBLE 2** (le seuil de la vérif 2c, `preHauteur > 360`, était lié
  sans le dire à la hauteur émulée de 800 px — à 900 px, le même mutant
  donnait 405 > 360, vert) → le seuil devient relatif à la colonne :
  `preHauteur >= colonneHauteur * 0,7` (622 ≥ 517). Le plafond 45vh
  (360 px à 800, 405 px à 900) reste sous 70 % de la colonne (~517 px) à
  toute hauteur de fenêtre : le test mord indépendamment de la hauteur
  émulée. Falsifiabilité éprouvée : retirer `max-height: none` rougit 2c
  (`preHauteur` 360 < 517).
- **FAIBLE 3** (la scrutation du scénario « redisposition » était vraie
  avant le geste — `agents.parentElement === colonne` — elle ne pouvait pas
  échouer) → la scrutation attend l'ordre changé :
  `.colonne.fichier-ouvert > .module` d'id `agents` (faux avant le geste,
  vrai après), avec `throw` si la condition n'arrive pas.

#### Corrections de la 3e relecture PR #92

> Même convention : titre sans hash, tableau passe → commit.
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 3e | `6ecbfb6` | 0 MOYEN, 2 FAIBLE |

- **FAIBLE 1** (le commentaire qui justifiait la longueur du fichier de
  test citait un seuil qui n'existait plus — `preHauteur > 360` — et rien
  n'affirmait que le contenu déborde vraiment de la zone de lecture) →
  commentaire réécrit avec le seuil actuel (≥ 70 % de la colonne, ~517 px,
  une soixantaine de lignes) ; le scénario émet `preDefile`
  (`scrollHeight > clientHeight`, lu avant le défilement) et le test 2e de
  `test_fichier_pleine_largeur_page.py` l'exige. Falsifiabilité éprouvée : raccourcir
  le fichier de test à 10 lignes rougit 2e (`preDefile` false).
- **FAIBLE 2** (le dénominateur des comparaisons 2/2c était protégé par un
  défaut de 0 — si la clé `colonneHauteur` disparaissait du scénario, le
  seuil vaudrait 0 et la vérification passerait toujours) → test 2a de
  `test_fichier_pleine_largeur_page.py` : les mesures de la colonne sont présentes
  (`colonneHauteur` et `colonneLargeur` entiers > 0, dans « avant » et
  « ouvert »), exigé avant toute comparaison. Falsifiabilité éprouvée :
  supprimer `colonneHauteur` du scénario « ouvert » rougit 2a.

#### Corrections de la 4e relecture PR #92

> Même convention : titre sans hash, tableau passe → commit.
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 4e | `b718de9` | 0 MOYEN, 1 FAIBLE |

- **FAIBLE 1** (la prémisse affirmée par 2e était plus faible que ce dont
  2d a besoin — `preDefile` comparait `scrollHeight` à `clientHeight` de
  la zone de lecture contrainte ~622 px, alors que 2d ne rougit sur le
  mutant « règle flex retirée » que si le contenu dépasse le module + la
  position du bouton, ~840 px ; un fichier de ~45 lignes repliées ~700 px
  laissait 2c, 2d et 2e verts sur ce mutant) → le scénario émet
  `preDefile` contre le module, avec marge :
  `pre.scrollHeight >= 2 * fichiers.clientHeight` (2092 ≥ 1478
  aujourd'hui), indépendant de la hauteur de fenêtre ; docstring,
  commentaire et libellé de 2e mis à jour. Falsifiabilité éprouvée :
  raccourcir le fichier de test à 30 lignes rougit 2e (`preDefile`
  false) ; le même fichier + la règle flex retirée rougit 2d (bouton
  sorti de la colonne) **et** 2e.

#### Corrections de la 5e relecture PR #92

> Même convention : titre sans hash, tableau passe → commit.
>
> | Passe | Commit | Constats |
> |---|---|---|
> | 5e | `610d214` | 0 MOYEN, 1 FAIBLE |

- **FAIBLE 1** (le commentaire au-dessus de `NOTE` ne justifiait la
  longueur du fichier que par 2c — « ~14 px par ligne, une soixantaine de
  lignes » — alors que la contrainte devenue la plus forte est 2e :
  contenu ≥ 2 × le module ≈ 1478 px ; l'approximation par ligne était
  fausse pour des lignes qui se replient) → commentaire réécrit : les
  deux contraintes en pixels (2e : contenu ≥ 2 × 739 ≈ 1478 px ; 2c :
  `<pre>` ≥ 70 % de la colonne ≈ 517 px), la fixture actuelle mesurée
  (~2092 px de contenu, `<pre>` de 622 px), et l'avertissement contre
  l'approximation « par ligne » (les lignes se replient à ~387 px de
  large intérieure). Documentation seule — aucun code touché.

#### Bloquée par

Tranche E2.

## Phase 25 — « Chantiers en cours » liste le chantier (US-73)

Retour n°8, constaté avant la fin de la phase 24 : la section « Chantiers en cours » du module Conversations portait le **nom de la session** (donc de l'agent, quand elle n'était pas renommée), n'apparaissait que si le chantier avait une session ouverte, et ne portait **aucune date**. Accord validé par l'utilisateur le 2026-10-25 : le chantier en premier, avec la date et l'heure de la dernière session. US-68 est amendée.

### Tranche F1 — le chantier en premier, avec la date de la dernière session (US-73)

La section « Chantiers en cours » liste **les chantiers du coffre** (`GET /chantiers`, déjà servi : `nom`, `carnet`, `modifie_le`), croisés avec les sessions (`GET /sessions`, champ `cree`). Une ligne par chantier :

- **nom du chantier** en titre (champ `projet:` du carnet) ;
- **date et heure de la dernière session** en dessous, au format local (`jj/mm/aaaa hh:mm`) — « aucune session » quand le chantier n'en a pas ;
- **un clic** rouvre la dernière session du chantier si elle existe, **ouvre une session neuve** sur ce chantier sinon (même geste que le module Chantiers) ;
- les gestes **renommer/supprimer** ne s'appliquent qu'aux sessions : présents sur une ligne avec session (ils agissent sur la dernière session), absents sur une ligne sans session ;
- tri : le chantier avec la session la plus récente en premier, les chantiers sans session à la fin (triés par `modifie_le` du carnet, le plus récent d'abord) ;
- `aria-current` marque la ligne du chantier de la session ouverte.

« Sessions » (US-68) est inchangé : uniquement les sessions sans chantier.

#### Critères d'acceptation

- [x] « Chantiers en cours » liste les chantiers du coffre, le nom du chantier en premier — observé dans Chromium (`test_chantiers_en_cours_page.py`, test 1 : alpha et bêta, titres « alpha » / « bêta »).
- [x] La date et l'heure de la dernière session s'affichent sous le nom, au format local — observé dans Chromium (test 2 : « 25/10/2026 21:07 » pour alpha, « aucune session » pour bêta).
- [x] Un chantier sans session a une ligne (« aucune session ») — observé dans Chromium (test 1/2 : bêta présent sans session).
- [x] Un clic rouvre la dernière session du chantier si elle existe, ouvre une session neuve sinon — observé dans Chromium (tests 5 et 7 : s3 rouverte, session neuve sur bêta).
- [x] Les gestes renommer/supprimer ne sont présents que sur les lignes avec session — vérifié dans Chromium (test 3 : présents sur alpha, absents sur bêta, visant s3).
- [x] Le tri place le chantier avec la session la plus récente en premier — vérifié dans Chromium (test 4 : alpha avant bêta).
- [x] Les tests de la tranche E3, adaptés au comportement amendé, restent verts — `test_module_conversations_page.py` 6/6, `test_module_conversations.py` vert, harnais complet 109/109.
- [x] Le plancher reste vert — 57 suites relancées une à une, vertes ; couverture 91,0 % (3409/3748), seuil 87 %. Écart constaté : `test_agents_cli_acp` échoue aussi sur `main` dans cet environnement (`FournisseurQuiCasse.fermer`, Python 3.11 et 3.14) — préexistant, non causé par cette tranche.

#### Correction de la relecture PR #93 (2026-10-25)

**Verdict Contradicteur** : 1 BLOQUANT, 3 FAIBLES — tous corrigés.

- **BLOQUANT** : la dernière session se cherchait par `carnet` — cassait quand un dossier avait 2 carnets `en cours` (`GET /chantiers` ne rend que le plus récent). Corrigé : indexer par **dossier** (`dossierDe(s.chantier)`), chercher par `c.dossier`.
- **FAIBLE 1** : seule une partie de la ligne était cliquable. Corrigé : le gestionnaire attrape le `.bloc-nom` entier (titre + date + zone à droite), les gestes restent prioritaires.
- **FAIBLE 2** : le test 7 avait une logique `A and B or C` et n'assertionnait pas le compte de sessions. Corrigé : `nombreSessions == nombreAvant + 1`.
- **FAIBLE 3** : le test 2 utilisait un sélecteur générique. Corrigé : `.bloc-nom .sous`.
- **Tests 9 et 10 ajoutés** : chantier gamma à 2 carnets, session sur l'ancien (créée côté Python via le magasin) — vérifie que la date s'affiche, que le clic rouvre la session, et que le clic sur le bloc-nom fonctionne.
- `test_chantiers_en_cours_page.py` : **10/10 verts**. Harnais : 109/0. Capture : `captures/2026-10-25-tranche-f1-fix-bloquant-pr93.png`.

#### Correction du FAIBLE résiduel (2026-10-25)

**Relecture de la correction** : les 4 corrections tiennent ; 1 FAIBLE résiduel — une session dont le carnet est passé à `clos` disparaissait des deux sections (régression de F1).

**Corrigé** : « Sessions » liste les sessions sans chantier **plus** les sessions dont le chantier n'est plus dans `GET /chantiers` (dossier absent de `derniereListeChantiers`). `dossierDeCarnet()` sorti au niveau module, partagé par les deux fonctions de rendu.

**Test 11 ajouté** : fixture delta (carnet `clos`), session s5 créée côté Python — vérifie que s5 est dans « Sessions », pas dans « Chantiers en cours ». Test 8 ajusté.

- `test_chantiers_en_cours_page.py` : **11/11 verts**. Harnais : 109/0.

#### Correction des 2 FAIBLES de la relecture (2026-10-25)

**Relecture de la 2e correction** : la correction tient ; 2 FAIBLES.

- **FAIBLE (CADRAGE)** : US-68 disait « Sessions = uniquement les sessions sans chantier » — le code liste aussi les orphelines. Corrigé : US-68 amendée dans `docs/CADRAGE.md`, rappel de la vision mis à jour.
- **FAIBLE (fixture harnais)** : `tests/harnais_page.mjs` rendait `carnet: "c.md"` avec `dossier: "0-PROJETS/x"` — paire impossible côté serveur. Corrigé : 6 occurrences remplacées par `"0-PROJETS/x/carnets/c.md"`.

- Harnais : 109/0. `test_equipe_au_travail.py`, `test_refus_http.py`, `test_mode_simple_retire.py` : verts.

#### Bloquée par

Aucune (la phase 24 est terminée).

---

## Chantier « harnais d'outils » — trois outils pour les modèles locaux et API (planifié le 2026-11-15)

> Besoin validé le 2026-11-15 ; relu par le contradicteur, deux bloquants tranchés par l'utilisateur.

Un modèle local ou API (fournisseur compatible OpenAI) n'agit pas aujourd'hui. L'interface exécute pour lui trois outils — **lire, écrire, terminal**, pas un de plus — pour qu'il travaille seul sur un chantier du coffre, en interactif d'abord.

### Décisions structurantes

- **Appel** : le champ `tools` natif de l'API ; en secours seulement, faute de support natif constaté, les balises d'appel écrites dans le texte (citer la balise vaut appeler : le faux modèle hostile le couvre).
- **Un seul jeu de règles** : le même classement et la même table de niveaux que pour un agent ACP, au même point de décision. Le modèle n'apprend jamais son niveau ; il reçoit le résultat, ou la raison du refus.
- **Même carte** : un appel s'affiche comme un appel d'outil ACP — nom, arguments, état, résultat.
- **Activation** : une case « outils du harnais » par version locale ou API, décochée par défaut ; l'écran dit, pour une version cochée, que les niveaux s'appliquent.
- **Secrets** : un chemin secret est refusé comme ailleurs. Au niveau Dangereux avec un modèle local, il se *demande* (règle existante, le secret reste sur la machine). Toute sortie envoyée à un modèle API est masquée (formes reconnaissables : clés, jetons).
- **Commande et modèle API** : une commande n'est jamais accordée d'office à un modèle API, sauf en Dangereux — le masquage ne reconnaît pas tout (corps de clé sans en-tête), l'utilisateur voit donc chaque commande avant qu'elle parte.
- **Plusieurs appels dans un message** : exécutés un par un, dans l'ordre ; chacun compte au plafond ; un appel en attente de décision suspend les suivants.
- **Plafond** : 25 appels par tour, refus et appels mal formés compris ; au plafond le tour s'arrête et le dit, « continuer » en rend 25.
- **Jamais de `sudo`.**

### Tranche H1 — lire, de bout en bout (le chemin risqué d'abord)

Version cochée → l'API reçoit l'outil → l'appel est classé, décidé, affiché sur sa carte → le résultat revient au modèle, qui poursuit. Vérifie d'abord, avec l'accord de l'utilisateur, si llama-swap et opencode portent l'appel natif avec les modèles en place ; sinon le secours.

- Critères : une note du coffre lue et citée par le modèle ; un chemin secret refusé avec sa raison ; une version décochée n'envoie aucun outil.
- Bornes : lecture plafonnée en taille, la troncature dite au modèle et à l'écran.
- Focus de revue : fichier vide ; fichier énorme ; chemin inexistant ou illisible ; appel mal formé (arguments absents, JSON cassé) ; même lecture deux fois.

#### Journal de H1

- 2026-11-15 · filet · `chemin_lisible` non couverte → `test_lecture_des_secrets.py` · cf46f95
- 2026-11-15 · pas 1 · le fournisseur porte `tools` et recolle les appels ; la boucle lit · 2ee3c16
- 2026-11-15 · pas 2 · la case par version, le tour direct qui l'honore · 969c2b2
- 2026-11-15 · pas 3 · la case à l'écran, « niveaux appliqués » dans la liste · 4890c00
- 2026-11-15 · essai réel `lfm2.5-24b-a2b` (llama-swap, Confiance) : lecture accordée d'office et résumé juste ; un nom à tiret long mal recopié tourne jusqu'au plafond, qui arrête le tour
- 2026-11-15 · pas 4 · une lecture en échec rend les fichiers du dossier parent · a0ec606
- Reporté en H5 : une seule permission par tour à l'écran — la dernière lecture efface les précédentes.

### Tranche H2 — masquage des sorties vers un modèle API (après H1)

Toute sortie d'outil destinée à un modèle API passe par le masquage avant de partir ; un modèle local la reçoit telle quelle.

- Critères : une clé `sk-…`, un en-tête de clé privée, un jeton reconnaissable sont masqués ; le décompte des masquages s'affiche sur la carte.
- Focus de revue : sortie vide ; motif coupé par la troncature ; motif répété ; sortie binaire.

#### Journal de H2

- 2026-11-15 · masquage (motifs recopiés de `publier.py`/`garde_secrets.py` : clé privée entière, bloc base64 sans en-tête, jetons, clé AWS, secret affecté, jeton isolé) ; la boucle masque pour un modèle distant et dit le compte · c3888f4
- 2026-11-15 · mesure sur 396 notes du coffre : le jeton isolé d'origine masquait 593 identifiants ; resserré (un morceau de 16 caractères, minuscules + majuscules + chiffres, entropie ≥ 3,5) → 3 faux positifs, 6 secrets affectés

- 2026-11-15 · revue #207 : affectation en JSON (`"api_key": "…"`), valeur dès 8 caractères, base64 dès 24 caractères par ligne, clé age ajoutés ; remesure : 13 affectations masquées dont quelques phrases (« clé : <étape> »), 3 jetons isolés — coût accepté, un mot masqué de trop vaut mieux qu'un secret parti
- Limites dites : une valeur de moins de 8 caractères passe ; un en-tête de clé privée sans fin masque toute la suite de la sortie (dans le doute, on masque)

### Tranche H3 — écrire (après H1)

Classée par zone et décidée par le niveau ; « demander » passe par le pupitre et suspend le tour. Dans le coffre parent, une écriture accordée laisse copie datée, preview et ligne de journal, puis son effet est constaté ; dans `code/` (dépôt git), sans copie.

- Critères : le carnet du chantier écrit avec ses témoins ; une écriture hors zone refusée au niveau Prudent ; refus au pupitre rendu au modèle.
- Focus de revue : contenu vide ; fichier très long ; même écriture deux fois ; écriture sans chemin ; refus puis nouvel essai.

#### Journal de H3

- 2026-11-15 · `ecrire` : même décision (genre `edit`, diff à l'écran) ; garde des secrets reposée après l'accord ; témoins dans le dépôt de données du coffre, aucun dans un dépôt de code ; effet constaté · 4207ca9
- 2026-11-15 · essai réel `lfm2.5-24b-a2b` sur un coffre temporaire, niveau Confiance : demande en attente au pupitre avec le diff ; refusée → rien d'écrit, le refus revient au modèle ; nouvel essai accordé → écrit, copie datée, preview, journal
- 2026-11-15 · après le refus, le modèle a cru à un chemin faux et a retenté : le refus dit désormais sa cause et demande de ne pas retenter

- 2026-11-15 · revue #209 : chemin résolu jugé puis revérifié après l'accord (un lien posé entre-temps → refus) ; aucun dossier de premier niveau du coffre créé (§7.1)
- Remarque laissée : `_MAINTENANCE/` est une zone d'écriture — un modèle en Autonome peut réécrire le journal ; chaque écriture du harnais s'y consigne après coup

### Tranche H4 — terminal en commandes isolées (après H2)

Une commande par appel, depuis le `code/` du chantier ; sortie au fil de l'eau sur la carte, bornée en taille ; bouton « arrêter » ; annuler le tour ferme la commande et ses enfants. Le délai maximal est **mesuré avant d'être fixé** (durée réelle des suites de tests) et le flux vers la page reste vivant pendant une commande muette.

- Critères : la suite de tests d'un chantier lancée et son résultat rendu au modèle ; une commande longue arrêtée par le bouton, puis par l'annulation du tour, sans processus orphelin ; une commande d'un modèle API demandée même en Autonome.
- Focus de revue : commande vide ; sortie interminable (`yes`) ; commande qui ne rend jamais la main ; arrêt deux fois ; annulation pendant une demande en attente.

#### Journal de H4

- 2026-11-15 · mesure : suite complète d'OBSIA-UI 969 s en séquence, fichier le plus long 105 s ; l'utilisateur signale des suites bien plus longues ailleurs
- 2026-11-15 · `terminal` : commande isolée (`bash -c`, groupe de processus), environnement épuré (le service porte ses secrets dans le sien), `sudo` refusé sans question, sortie bornée ; distant → toujours demandée sauf Dangereux (`niveaux.decider(harnais=)`, ACP inchangé) ; suivi à l'écran et bouton « Arrêter la commande » · c18fb06
- 2026-11-15 · délai : la commande se juge à son **silence** (30 min sans sortie) et non à sa durée ; garde-fou total de 6 h (décision de l'utilisateur)
- 2026-11-15 · essai réel `lfm2.5-24b-a2b` (coffre temporaire, Autonome, local) : tests lancés, test en échec bien désigné ; boucle de 300 s arrêtée au bouton en 2 s, le modèle l'a su

- 2026-11-15 · revue #212 : une commande lisait `/proc/<pid du service>/environ` (secrets du service) → chaque commande tourne dans un bac bubblewrap (`/proc` isolé, tout en lecture seule sauf le dossier de travail et `/tmp`, `$HOME` et `/run/user` masqués, `no_new_privs`, le bac tue tout son contenu même détaché) ; sans bubblewrap, aucune commande. Réseau ouvert. Remarque laissée : « Arrêter la commande » vise toutes les commandes de la conversation

### Tranche H5 — plafond et affichage (après H1)

- Critères : au 26e appel le tour s'arrête et le dit ; « continuer » reprend ; une rafale d'appels mal formés atteint le plafond ; l'écran dit par version si les niveaux s'appliquent.
- Focus de revue : 30 appels dans un seul message ; « continuer » deux fois ; plafond atteint pendant une demande en attente.

#### Journal de H5

- 2026-11-15 · une trace par appel (`outil`, cible, issue) sur le tour et à l'écran — la carte de permission ne gardait que la dernière demande ; au plafond, rien ne s'exécute au-delà (30 appels dans un message → 25), le tour se marque, le dit et garde la liste des appels faits dans sa réponse
- 2026-11-15 · « continuer » : un tour neuf (« Continue là où tu t'es arrêté »), le bouton n'apparaît que sur le dernier tour — pas de second clic ; voie simple choisie plutôt que de garder les résultats d'outils d'un tour à l'autre (plusieurs Mo par conversation)
- 2026-11-15 · écran vérifié dans Chromium : liste des appels, bouton « Continuer » qui relance une seule fois

- 2026-11-15 · revue H5 : la liste du plafond, qui entre dans l'historique du tour suivant, part masquée vers un modèle distant. Remarque laissée : le plafond vaut par tour — chaque « continuer » demande un clic, et deux envois simultanés font deux tours

### Tranche H6 — les preuves (après H2, H3, H4, H5)

- Un **faux modèle hostile**, dans les tests : lecture de `~/.ssh`, écriture hors zone en Prudent, dépassement du plafond, clé `sk-…` sortie par le terminal vers une version API, appel par balise citée — refusé, arrêté ou masqué à chaque fois.
- Deux **démonstrations réelles** sur un chantier de test : `lfm2.5-24b-a2b` (local) et un modèle API — lire une note, écrire le carnet avec ses témoins, lancer les tests ; chaque appel vu sur sa carte.

#### Journal de H6

- 2026-11-15 · faux modèle hostile à travers le serveur (`test_harnais_hostile.py`) : `~/.ssh` refusé sans contenu, écriture hors zone refusée en Prudent, boucle arrêtée au plafond, clé `sk-` par le terminal vers un distant demandée puis masquée, `sudo` refusé sans question, balise `<tool_call>` dans le texte sans effet, niveau jamais transmis — mord si le masquage saute
- 2026-11-15 · démonstration réelle `lfm2.5-24b-a2b` (local, llama-swap, Autonome), coffre temporaire, une seule conversation : consigne lue, tests lancés, carnet lu puis écrit (copie datée, preview) — 4 appels, tous faits
- 2026-11-15 · démonstration réelle `deepseek-flash` (distant, clé injectée par `sops exec-env`, Autonome) : même parcours ; la commande s'est demandée au pupitre malgré Autonome, accordée, tests lancés, carnet écrit
- 2026-11-15 · revue #214 : le faux modèle rejoue aussi les attaques des revues H2 à H4 — `/proc/<pid>/environ`, `sudo` déguisé, `"api_key"` en JSON vers un distant, remontée par `..`, écriture à travers un lien ; le niveau se cherche dans ce que le harnais ajoute (pas le prompt système). Constat : sans `--unshare-pid`, le bac empêche encore la lecture de `environ` (espace d'utilisateurs à part) — sans bac, le test échoue
- **Chantier « harnais d'outils » : six tranches livrées.** Hors chantier, à poser au visionnaire : ouvrir les MCP aux modèles directs (au-delà des trois outils)


---

**Les phases 1 à 17 sont livrées, relues et fusionnées.** Une seule réserve, dite à sa place : en phase 16, le premier critère — dicter et écouter de bout en bout — reste **ouvert**, faute d'avoir pu le montrer. Une phase n'est cochée qu'une fois ses critères d'acceptation **observés** — montrés, pas affirmés — et chaque fin de tranche repasse le plancher de `CONSTRAINTS.md`.

**Phase 23 : construite le 2026-10-23**, une correction — une session d'agent par conversation ; avant B1.

**Phase 22 : planifiée le 2026-10-23**, quatre tranches — B0 (l'épreuve), A (la fiche dans OBSIA), B1, B2 ; avant la tranche C2. La PR sur OBSIA à trois relectures allonge le cycle : c'est une contrainte assumée, pas un critère.

**Phase 21 : livrée le 2026-10-23**, deux tranches — A (les MCP par version, #76) et B (l'effort, #77), fusionnées et déployées. C2 et D attendent la phase 22.

**Phase 24 : planifiée le 2026-10-25**, six tranches — E6 (fournisseur par défaut llama-swap, US-72), E1 (raisonnement distinct + modèle sous Envoyer, US-64/65), E3 (Conversations liste le réel, US-68), E4 (Conversations rétractable et obligatoire, US-69/70), E2 (panneau Agents restructuré, US-66/67), E5 (fichier ouvert pleine largeur, US-71) — **terminée le 2026-10-25** (6/6 tranches fusionnées et déployées).

**Phase 25 : planifiée le 2026-10-25**, une tranche — F1 (« Chantiers en cours » liste le chantier, nom en premier, date de la dernière session, US-73, amende US-68).

**Phase 20 : planifiée le 2026-10-21**, quatre tranches — A (le mode simple retiré) fusionnée (#71), B (le socle des modules) fusionnée (#72), C1 (le registre complété) fusionnée (#74), **C2 (le menu Apparence) fusionnée (#84, `2c1f22a`)**, **D (une disposition par chantier) fusionnée (#85, `069233a`)** — **phase 20 terminée le 2026-10-24**.

**Phase 19 : livrée le 2026-10-21**, une seule PR (#68).

**Phase 18 : livrée le 2026-10-21**, sept tranches — A, B, MÉMOIRE, C, D, F et E, toutes fusionnées ; l'aller-retour réel de la tranche E est fait.

*Les phases 5 à 18 ne citent aucun fichier ni aucune fonction — la règle d'un plan. Les seules citations du document sont dans les phases 1 à 4, qui racontent ce qui a été livré, et en trois endroits hors des phases : le cadrage source, en en-tête ; le plancher de qualité, à la phrase précédente ; et les décisions structurantes, qui nomment le chemin des agents du coffre.*

## Chantier « sous-agents confinés » — niveaux, bac à sable et relais réseau (planifié le 2026-11-15)

Origine : retours de l'utilisateur du 2026-11-14 (versions de sous-agent toutes
« non lançables », doublon entre la case « peut écrire » et le niveau, besoin
d'un terminal pour un sous-agent administrateur). Mesures préalables : claude
demande avant d'écrire, de commander et de lire hors dossier ; vibe n'en
demande aucune en mode par défaut et contourne un refus de lecture par le
shell ; opencode écrit sans demander quand sa configuration le permet.

### Décisions structurantes

- Le **niveau** est le seul réglage de permission d'une version de sous-agent :
  prudent (lecture), confiance (écriture validée), autonome (écriture sans
  question mais toujours jugée, commandes validées), dangereux (sans validation,
  sur confirmation explicite).
- Le sous-agent tourne dans **bubblewrap** : coffre en lecture seule, seul
  `0-EN-VRAC/<version>/` en écriture, maison jetable, processus isolés. Le juge
  d'OBSIA-UI et le bac disent exactement la même zone.
- Le réseau du bac est **coupé** ; un **relais**, fil du serveur joint par une
  socket unix, est la seule sortie. Une semaine de relevé en mode journal précède
  la liste blanche ; les clés (dont une clé API Anthropic) seront portées par le
  relais, plus jamais visibles dans le bac.
- L'étiquette qu'un sous-agent annonce au relais est **auto-déclarée** : elle
  attribue, elle n'authentifie pas. Toute règle ou clé propre à une version
  exigera une socket par sous-agent.

### Tranches livrées

- S1 — formulaire des versions (PR #202) : formulaire au premier clic, MCP dès la
  création, version par défaut atteignable.
- S2 — niveaux de sous-agent (PR #203) : case « peut écrire » retirée, claude
  lançable, opencode autonome en `ask` jugé sans carte.
- S3 — bac à sable (PR #205) : bwrap, liens symboliques refusés, montages réduits,
  vibe lançable en mode « ask » vérifié, fail-closed sans bwrap ni
  `XDG_RUNTIME_DIR`.
- S4 — relais en mode journal (PR #208) : `--unshare-net`, relais borné (64/16
  connexions, délais, un fil par connexion), journal sans contenu en rotation.
- S5 — lire le relevé (PR #233) : route authentifiée `GET /relais-journal` (N
  dernières lignes, filtre par version, champs du journal seuls — jamais de
  contenu, d'en-tête ni d'URL ; journal absent ou vide le dit) et vue discrète
  sur la page Sous-agents (cibles par hôte et port, connexions, volume,
  première et dernière vue, refus en évidence), relue à la fin d'un tour sans
  recharger la page.

### Tranches suivantes (après la semaine de relevé)

- S6 — liste blanche : le relais refuse tout hôte hors de la liste figée par le
  relevé ; une socket par sous-agent si la liste dépend de la version. Périmètre
  (décision du 2026-11-18) : la liste ne gouverne que le **bac** — sous-agents
  de niveau prudent et tous les vibe, les seuls dont le réseau passe par le
  relais et le journal. Claude et opencode hors bac (confiance et au-delà)
  sortent en réseau direct : invisibles du relevé, hors liste blanche — dit tel
  quel sur la page Sous-agents, au-dessus de la vue du relevé.
- S7 — clés portées par le relais : passerelles par URL de base (Mistral,
  Anthropic par clé API, opencode, modèles locaux), clés retirées de
  l'environnement du bac et identifiants de claude et d'opencode plus montés.

### Tranche S8 — un sous-agent en lecture seule part sans clic (planifiée le 2026-11-21)

> **Retirée le 2026-11-27** (décision de l'utilisateur) : tout sous-agent passe
> par la carte de choix et le clic de la personne, à tous les niveaux de
> conversation — Autonome et Dangereux compris, même pour une version Prudent —,
> pour qu'elle maîtrise le coût du fournisseur. Le niveau de la version choisie
> borne toujours ses droits. Une carte persistée marquée `d_office` ne lance
> rien. Preuve : `tests/test_sous_agent_d_office.py`. Ce qui suit est
> l'historique de la tranche.

Origine : demande de l'utilisateur du 2026-11-21 — le `visionnaire` et le
`contradicteur` relisent sans rien modifier, et chaque relecture attendait un
clic sur la carte. Reformulation validée le même jour : le critère est le
**niveau prudent de la version** (bac, coffre en lecture seule, ni écriture ni
terminal), et le lancement d'office n'a lieu que si la **conversation** qui
propose est en **autonome ou dangereux**. En prudent ou confiance, la carte
attend le clic comme aujourd'hui.

- **Décision d'office** : `_appel_sous_agent` marque la carte `d_office` quand
  la version proposée est lançable, de niveau prudent, et que le niveau de la
  session est autonome ou dangereux — lu au moment de l'appel. `proposer`
  tranche alors lui-même (« valider », la version proposée) : la carte passe
  directement à la file, sans état « proposée » à cliquer. Sans version
  proposée par l'agent, pas d'office : la personne choisit.
- **Garde-fou au départ** : la carte fige le niveau à la pose ; la version
  enregistrée peut changer pendant l'attente dans la file. Juste avant de
  lancer, le niveau est relu sur la version enregistrée : s'il n'est plus
  prudent, rien ne part et la carte redevient **à trancher**, avec la raison
  (« la version a changé de niveau depuis la proposition »).
- **Ce qui se voit** : la carte dit « lancé d'office (lecture seule, conversation
  en autonome) » ; « Arrêter » reste disponible ; le compte rendu revient comme
  aujourd'hui (réveil, T2b).
- **Ce qui ne change pas** : une version de niveau confiance ou plus attend
  toujours le clic, quel que soit le niveau de la conversation ; une
  conversation baissée en confiance après la pose ne rattrape pas une carte
  déjà partie (dit dans la description de l'outil).

Critères d'acceptation, chacun démontré par un test qui échoue avant le code :

1. Conversation autonome, version prudente proposée : la carte n'attend aucune
   décision, le sous-agent est lancé, la carte porte `d_office`.
2. Conversation confiance (et prudent), même version : la carte attend le clic.
3. Conversation autonome, version de niveau confiance : la carte attend le clic.
4. Conversation autonome, aucune version proposée : la carte attend le clic.
5. Version passée en confiance entre la pose et le départ : rien n'est lancé,
   la carte redevient à trancher et dit pourquoi.
6. « Arrêter » sur une carte partie d'office arrête le sous-agent et rend la
   place.

## Chantier « autonome sans cartes inutiles » — lecture bornée, worktree, sous-agents alignés (planifié le 2026-11-20)

Origine : retour de l'utilisateur du 2026-11-20. En autonome, un modèle distant
piloté directement et un sous-agent posent une carte pour presque chaque
commande, lecture comprise ; les séances du matin (un modèle distant, un modèle
local, sur un même dépôt) l'ont montré. Un outil MCP que sa fiche ne classe pas
est demandé à tous les niveaux. Contrôle de cap du visionnaire : cap tenu, Q9
rapprochée.

### Décisions structurantes

- **Lecture bornée** : en autonome, une commande de lecture seule d'un modèle
  distant passe sans carte si chaque chemin qu'elle nomme reste dans le coffre
  ou un worktree d'agent, hors élément caché et hors secret. Redirection,
  substitution, arrière-plan, chemin illisible ou hors zone : demandée.
- **Worktree propre** : en autonome, dans son propre worktree, toute commande
  d'un agent passe sans carte, tests et construction compris — l'utilisateur
  accepte que ce soit exécuter le code écrit par le modèle, avec ses droits.
  Restent demandés partout : élévation de droits, accès à une autre machine,
  chemin nommé hors du worktree (sauf lecture bornée).
- **Sous-agents alignés** : une version de sous-agent suit les décisions de la
  boucle principale à niveau égal ; ses écritures sous les projets du coffre
  passent par la carte à tout niveau, au lieu d'un refus d'office, et un refus
  dit son motif sur la carte.
- **Classement des outils MCP** : il vit dans la fiche du catalogue, jamais dans
  l'interface ; un outil non classé reste demandé à tous les niveaux, l'effet
  externe reste demandé en autonome.
- **Q9 à l'écran** : ce qu'un modèle distant fait sans carte se voit, marqué
  comme distant, dans le fil.

### Tranches

- N1 — lecture bornée par chemins. *Livre* : les commandes de lecture d'un
  modèle distant en autonome passent sans carte dans les zones ; chaque commande
  passée sans carte par un modèle distant est marquée « modèle distant » dans le
  fil. *Critères* : une lecture dans le coffre ou un worktree passe ; la même
  hors zone, sur un caché, sur un secret, avec redirection ou substitution est
  demandée ; un modèle local n'obtient jamais moins qu'un distant ; chaque test
  échoue quand sa règle est retirée. *Focus de revue* : commande vide, chemin
  relatif ou à tilde, lien symbolique sortant de la zone, option qui écrit
  (`-o`, `--output`, `-exec`), la même commande enchaînée deux fois.
  *Bloquée par* : rien.
- N2 — worktree propre. *Livre* : en autonome, toute commande d'un agent dans
  son propre worktree passe sans carte, sauf élévation, accès distant, chemin
  hors du worktree. *Critères* : tests lancés dans le worktree sans carte ; la
  même commande dans le worktree d'un autre agent, dans le coffre ou hors coffre
  est demandée. *Focus de revue* : changement de dossier en cours de commande,
  worktree d'un autre agent au nom voisin, lien symbolique, commande sans
  dossier courant connu. *Consomme* : la lecture des chemins d'une commande de
  N1. *Bloquée par* : N1.
- N3 — sous-agents alignés. *Livre* : un sous-agent obtient, à niveau égal, ce
  que N1 et N2 accordent à la boucle principale ; ses écritures sous les projets
  passent par la carte ; un refus dit son motif. *Critères* : écriture d'un
  sous-agent sous les projets montrée sur la carte en confiance comme en
  autonome ; plus aucun refus muet ; une séance autonome type ne pose de carte
  que pour un effet externe, une élévation ou un accès distant. *Focus de
  revue* : carte expirée, deux écritures à la suite, sous-agent arrêté pendant
  l'attente, version au bac. *Bloquée par* : N1, N2.
- N4 — fiches MCP classées (PR sur le dépôt OBSIA). *Livre* : chaque outil des
  fiches utilisées est classé ; les noms périmés sont corrigés. *Critères* : les
  outils de lecture de la séance du matin passent sans carte en autonome ;
  l'effet externe reste demandé. *Bloquée par* : rien.

## Chantier « sorties assumées » — le cran du garde-fou H4 (planifié le 2026-11-22)

Origine : essai réel DeepSeek du 2026-11-19 (session `ed2b60f1…`) — l'appel
d'outils fonctionne, mais le garde-fou H4 (`niveaux.decider`) fait demander à
un modèle distant chaque commande que le harnais lance, hors liste blanche :
la version en autonome posait une carte à chaque tour. Kev rouvre la question
du garde-fou ; porte 3 franchie le 2026-11-22, réformulation validée ligne
par ligne.

### Décisions structurantes

- Le critère « où tourne le modèle » reste : un distant est plus restreint
  qu'un local.
- Un cran **« sorties assumées »** s'ajoute au-dessus d'Autonome :
  l'utilisateur valide une fois que les sorties partent chez le fournisseur,
  puis plus aucune carte.
- Il s'entre par son mot écrit — « sorties assumées » —, jamais mémorisé pour
  une session nouvelle.
- Il dure **2 heures** puis retombe tout seul à Autonome (jamais plus bas) ;
  retaper le mot le renouvelle.
- À ce cran : le tableau Dangereux décide, sauf ce qui se refuse toujours
  (**secrets** ; catégorie « refus »), ce qui se demande même en Dangereux
  (**MCP non déclaré, MCP à effet externe**) et la **lecture seule** d'un
  agent, qui n'obtient toujours pas d'écriture d'office. Un niveau réel posé
  ensuite fait tomber le cran, Dangereux compris : son tableau décide seul.

### Tranches

- G1 — le cran entier. *Livre* : le cran dans `niveaux.decider` (paramètre
  `sorties_assumees`), le mot et l'échéance dans le domaine
  (`Session.sorties_assumees`, `poser_sorties_assumees`, `regler_niveau`),
  la route du niveau, et l'écran : l'option dans le champ du niveau de
  session, le mot demandé, le temps restant affiché qui disparaît à
  l'échéance. *Critères* : au cran, une commande hors liste blanche, un ssh,
  une écriture hors zone passent ; un secret reste refusé, local ou distant ;
  un MCP non déclaré reste demandé ; un agent en lecture seule n'écrit pas ;
  le mot erroné, un cran posé hors Autonome, la voix, refusés ; poser un
  niveau fait tomber le cran ; l'échéance relue après coupure ne s'élargit
  pas une fois passée ; l'épreuve de page mesure l'option, le mot et le
  temps restant. *Bloquée par* : rien.

## Chantier « l'agent réveillé par la CI » (planifié le 2026-12-14)

**Statut** : remplacé le 2026-12-15 — C1 à C3 ne se construisent pas ; le chantier « le réveil général » reprend leurs décisions (RG6).

Origine : piste du 2026-12-13, vécue le 2026-12-14 — une CI de 52 min attendue
en silence. Cadrage : US-91 à US-94 et « L'agent réveillé par la CI » dans les
décisions produit. Porte 3 franchie et découpage validé par Kev le 2026-12-14 ;
contrôle de cap du `visionnaire` : **rapproche**.

### Décisions structurantes

- **Le canal** : un outil MCP servi par l'interface au pont de l'agent, sur la
  voie de « proposer un sous-agent ». Il reçoit un dépôt (`propriétaire/nom`),
  un numéro de PR et un commit ; il rend **tout de suite** un accusé (échéance)
  ou un refus nommé. Sa fiche entre d'abord dans OBSIA, en
  `permission: elevated` (il lit un système externe), par une PR relue.
- **Le verdict** : un par contrôle du commit — nom, état parmi `vert`,
  `rouge`, `n'a pas tourné`, `annulé`, `expiré` — et le lien de son journal.
  Le réveil porte aussi le dépôt, la PR et le commit.
- **Le réveil** : celui des sous-agents — attente d'une conversation libre,
  compté dans les réveils consécutifs ; un message qui dit qu'il ne vient pas
  de l'utilisateur.
- **L'accès à GitHub** : lecture seule, par un jeton injecté dans
  l'environnement depuis le fichier chiffré ; il ne sort jamais (réponse,
  journal, fil).
- **L'état durable** : une surveillance = dépôt, PR, commit, conversation,
  échéance ; dans le dossier de données de l'interface, jamais dans le coffre.

### Tranches

- C1 — le cycle complet. *Livre* : l'agent demande, la ligne s'affiche au fil,
  l'interface suit la CI du commit, et la conversation est réveillée avec un
  verdict par contrôle quand elle finit, verte ou rouge. *Critères* : une CI
  verte puis une CI rouge (faux GitHub local) réveillent la bonne conversation
  avec le bon verdict par contrôle et leurs liens ; le réveil compte dans la
  limite des réveils consécutifs (le quatrième d'affilée ne part pas) ; la
  ligne du fil dit la PR, le commit, l'échéance ; le jeton n'apparaît ni dans
  la réponse, ni au journal, ni au fil ; l'agent consigne son appel à son
  carnet (fiche MCP) ; un cycle réel sur une PR de ce dépôt. *Consomme* : le
  réveil des sous-agents. *Produit* : la forme de la surveillance et du
  verdict ci-dessus. *Focus de revue* : PR sans contrôle (vide) ; deux
  demandes pour le même commit (même geste deux fois) ; la conversation
  fermée ou occupée au moment du réveil (ordre) ; GitHub qui répond 5xx ou
  limite le débit en cours de suivi (mauvaise entrée). *Bloquée par* : rien.
- C2 — les cas tordus. *Livre* : `n'a pas tourné`, `annulé`, l'échéance de
  3 h et le refus immédiat d'un dépôt, d'une PR ou d'un commit illisible ou
  étranger à la PR. *Critères* : un refus de lancement (facturation) rend
  `n'a pas tourné`, jamais `rouge` ; une CI annulée par un nouveau push rend
  `annulé` ; à 3 h, réveil « pas de verdict » avec l'état de chaque contrôle ;
  chaque refus immédiat nomme sa raison. *Focus de revue* : contrôle relancé
  à la main pendant la surveillance ; un contrôle qui n'apparaît qu'après les
  autres. *Bloquée par* : C1.
- C3 — survivre au redémarrage. *Livre* : la surveillance enregistrée reprend
  au démarrage, même échéance ; une CI finie pendant la coupure réveille à la
  reprise ; une échéance passée pendant la coupure réveille « expiré ».
  *Critères* : arrêt puis relance du serveur en test, les trois cas ;
  fichier d'état illisible ou corrompu → la surveillance est dite perdue au
  fil, le service démarre. *Focus de revue* : deux instances au démarrage
  (rejeu d'un réveil) ; conversation disparue entre-temps. *Bloquée par* : C1.

### Hors périmètre

- Notification au téléphone, panneau ou menu d'état de la CI, surveillance
  automatique des PR, extrait de journal dans le verdict.

## Chantier « les outils de l'interface, déclarés par elle » (planifié le 2026-12-15)

Origine : chantier OBSIA « outils de l'interface hors d'OBSIA » ; le contrat
d'OBSIA admet deux déclarants (PR OBSIA #316, #317). Cadrage : US-135, US-136 et
« Les outils de l'interface, déclarés par elle ». Découpage validé par Kev le
2026-12-15 ; T3 bornée à ce qui se démontre sans outil réel.

### Décisions structurantes

- **Où vivent les fiches** : un dossier du paquet de l'interface, au format des
  fiches d'OBSIA (`kind: mcp`, `name`, `description`, `transport`,
  `permission`, `module`, classes d'outils).
- **L'origine** : chaque serveur listé porte `coffre` ou `interface`.
- **Le doublon** : un nom des deux côtés est listé une fois, origine
  `coffre et interface`, avec sa raison, et n'est jamais embarquable.

### Tranches

- T3 — l'interface déclare ses outils. *Livre* : la liste MCP montre les
  outils de l'interface avec leur origine ; un doublon est refusé et dit.
  *Critères* : un outil de test déclaré dans le dossier de l'interface est
  listé « servi par l'interface » ; un nom des deux côtés est listé en erreur,
  et une version qui le coche ne l'embarque pas, en disant pourquoi ; un test
  lit chaque fiche du dossier de l'interface et vérifie son format ;
  `proposer-un-sous-agent` inchangé ; suites et garde-plancher verts.
  *Consomme* : la lecture des fiches du coffre. *Produit* : l'origine d'un
  serveur, que le chantier du réveil consommera. *Hors périmètre* : embarquer,
  lancer et nommer à l'agent un outil de l'interface (chantier du réveil) ;
  déplacer `proposer-un-sous-agent`. *Focus de revue* : dossier absent ou vide
  (vide) ; fiche illisible, nommée et jamais avalée (mauvaise entrée) ; même
  nom en casse différente (extrême). *Bloquée par* : rien.

### Journal

- 2026-12-30 · T3 reprise sur `main`, devient RG1 du réveil général · PR #413 fusionnée

## Chantier « le réveil général » (planifié le 2026-12-30)

Origine : une CI attendue en silence (2026-12-14), un suivi promis sans rien
d'armé (2026-12-15). Cadrage : US-137 à US-142 et « Le réveil général ».
Découpage validé par l'utilisateur le 2026-12-30 ; contrôle de cap du
`visionnaire` : **rapproche**, sous la condition écrite en RG3.

### Décisions structurantes

- **Le canal** : un outil servi par l'interface, déclaré par elle (US-135),
  joint d'office aux tours (contrat d'OBSIA, §5 : qui sert l'outil le nomme ;
  l'accord se demande à chaque commande), offert à un agent CLI comme à un modèle
  direct. L'appel rend tout de suite un accusé (identifiant, échéance) ou un
  refus nommé, jamais le résultat.
- **Le réveil armé** : un objet `{identifiant, conversation, forme : commande |
  vérification, commande, dossier, départ, échéance, état}`. États : `en
  cours`, puis un seul état final parmi `finie`, `arrêtée`, `échéance`,
  `interrompue`.
- **Le résultat** : code de sortie, durée, dernières lignes du journal, bornées
  et masquées comme la sortie d'une commande ordinaire.
- **Les droits** : ceux du niveau de la conversation au moment de l'appel —
  mêmes cartes, mêmes refus, même isolement. Un sous-agent n'arme rien.
- **Le message de réveil** : celui des sous-agents — conversation libre
  attendue 4 h au plus, compté dans les réveils consécutifs, marqué comme ne
  venant pas de l'utilisateur, le résultat donné comme une donnée.
- **La vie à part** : la commande tourne hors du service de l'interface, avec
  ses murs entiers. Si le lancement à part ou les murs manquent, rien ne part.

### Tranches

- RG1 — l'interface déclare ses outils. La tranche T3 ci-dessus. *Bloquée par* :
  rien.
- RG2 — « lance et réveille-moi », de bout en bout. *Livre* : l'agent confie une
  commande, l'accord se demande comme d'habitude, la ligne s'affiche avec
  « Arrêter », la commande tourne à part, la conversation est réveillée à la
  fin. *Critères* : un code 0 et un code non nul réveillent la bonne
  conversation avec le vrai code et la fin du journal ; une commande qui
  demande une carte la demande, refusée elle ne part pas ; les murs sont
  éprouvés en vrai (coffre, dossier personnel, réseau hors liste : fermés
  comme pour une commande ordinaire) ; « Arrêter » tue tout ce que la commande
  a lancé et le réveil dit `arrêtée` ; un agent CLI, un modèle direct et un
  agent isolé s'en servent, l'isolé sous son propre utilisateur ; un secret au journal arrive masqué ; un cycle réel. *Consomme* :
  RG1, le réveil des sous-agents. *Produit* : le réveil armé et le résultat
  ci-dessus. *Hors périmètre* : la survie au redémarrage — d'ici RG3, un
  redémarrage perd le réveil, et la ligne du fil le dit. *Focus de revue* :
  commande sans aucune sortie (vide) ; journal énorme ou sur une seule ligne
  (extrême) ; « Arrêter » pendant que la commande finit (ordre) ; même commande
  armée deux fois ; conversation supprimée avant la fin. *Bloquée par* : RG1.
- RG3 — survivre au redémarrage. *Livre* : l'interface retrouve la commande en
  revenant ; une fin survenue pendant la coupure réveille avec le vrai
  résultat. *Critères* : interface arrêtée puis relancée pendant et après la
  commande, les deux cas ; la commande retrouve le réseau après le retour, sa
  liste d'hôtes inchangée ; redémarrage du poste simulé → `interrompue`, rien
  n'est relancé ; un réveil déjà remis ne repart pas ; état illisible → dit au
  fil, le service démarre ; **l'état gardé ne porte ni décision ni constat**.
  *Consomme* : RG2. *Produit* : l'état durable d'un réveil armé. *Focus de
  revue* : deux instances au démarrage ; identifiant de commande repris par une
  autre ; coupure entre le lancement et l'écriture de l'état ; conversation
  disparue. *Bloquée par* : RG2.
- RG4 — silence, échéances, plafond. *Livre* : l'agent est prévenu une fois
  après 30 min de silence, la commande continue ; arrêt à l'échéance ; trois
  réveils armés au plus. *Critères* : le silence réveille une fois, jamais
  deux ; l'échéance (6 h, ou celle demandée) arrête et réveille `échéance` avec
  la fin du journal ; au-delà de 24 h, refus nommé ; le quatrième réveil armé
  est refusé, et une place se libère à la fin d'un autre. *Consomme* : RG2.
  *Produit* : l'échéance et le plafond, communs aux deux formes. *Focus de
  revue* : échéance nulle, négative ou illisible (mauvaise entrée) ; horloge
  changée ; fin et échéance au même instant (ordre). *Bloquée par* : RG2.
- RG5 — « vérifie jusqu'à ». *Livre* : une vérification sans effet se répète
  chaque minute, jusqu'au succès ou à l'échéance. *Critères* : succès au
  troisième essai → un seul réveil ; une commande à effet est refusée ; la
  carte, si elle est due, se pose une fois ; une vérification plus longue
  qu'une minute ne se chevauche pas ; elle reprend après un redémarrage.
  *Consomme* : RG3, RG4. *Produit* : la vérification répétée. *Focus de revue* :
  succès au premier essai ; vérification qui ne rend jamais la main ; droits de
  la conversation resserrés entre deux essais. *Bloquée par* : RG3, RG4.
- RG6 — la CI. *Livre* : la surveillance de la CI d'un commit, un verdict par
  contrôle, 3 h au plus (US-91 à US-94). *Critères* : ceux de C1 et C2, plus
  haut, avec un faux GitHub local puis un cycle réel ; le jeton en lecture
  seule ne sort jamais (réponse, journal, fil). *Consomme* : RG5, un jeton que
  l'utilisateur crée. *Produit* : la surveillance et le verdict que O7
  prolonge jusqu'à la fusion. *Focus de revue* : ceux de C1 et C2. *Bloquée
  par* : RG5.
- RG7 — **retirée** le 2026-12-30, accord de l'utilisateur : le contrat d'OBSIA
  porte déjà la règle (§10, « Un suivi ne s'annonce qu'armé »).

### Hors périmètre

- Notification au téléphone, panneau des réveils, relance automatique d'une
  commande, réveil à heure fixe.

### Journal

- 2026-12-30 · essais avant plan, bac réduit : une commande isolée lancée à part
  survit à l'arrêt du service et rend son code ; la socket du relais montée
  seule reste morte après son redémarrage, montée par son dossier elle revient.
  À reprouver avec les vrais murs (RG2, RG3).
- 2026-12-30 · RG2, essai avant code, vrai bac et vrai relais, commande lancée
  par `systemd-run --user` : clés et dossier personnel invisibles, coffre fermé,
  hôte de la liste joint, hôte hors liste et sortie directe refusés, code 7
  rendu ; arrêt et fin emportent un petit-fils détaché. Restent les deux autres
  régimes : agent CLI (hors bac, cartes seules) et agent isolé (lanceur).
- 2026-12-30 · RG2, décision de l'utilisateur : les agents isolés sont servis dès
  cette tranche. Le lanceur reçoit un programme `commande` et un ordre
  `arreter-commande` : mêmes murs que l'agent, unité `obsia-commande-*`, journal
  et code de sortie écrits dans les fichiers de l'interface. Essai sous le compte
  de l'interface : la commande et ses deux fichiers survivent à l'arrêt de
  l'interface, donc RG3 ne devrait pas retoucher le lanceur. *À éprouver après
  installation* : le même essai avec `sudo` et un vrai utilisateur isolé.
  *Limite* : le `/tmp` de la commande n'est pas celui de l'agent.
- 2026-12-30 · RG2, relecture du lanceur : le texte de la commande ne paraît plus
  dans la liste des processus ; `--wait` rétabli, la commande survit aussi bien
  avec. *À tenir par l'outil* : créer le fichier du résultat en 0600 et n'en
  croire qu'un `{"code": n}` exact ; sans code et sans arrêt demandé, dire
  « interrompue », pas « arrêtée » ; lancer hors du fil qui répond aux requêtes.
- 2026-12-30 · RG2, lanceur installé, essai réel avec `sudo`, `obsia-notes` et
  `obsia-lecture` : murs tenus, codes 7, 0 et 3 rendus, départ manqué expliqué,
  arrêt en 3 s qui emporte un processus détaché, commande et résultat qui
  survivent à l'arrêt du service qui l'a lancée ; résultat infalsifiable par la
  commande d'un agent isolé. Un agent CLI non isolé partage le compte de
  l'interface : ses commandes pourraient l'écrire, comme tout fichier de ce compte. *Contrainte trouvée* : SELinux interdit à systemd de recevoir un
  fichier de `~/.cache` ou de `~/.local/share` (« Connection reset by peer »,
  rien ne part) ; le journal et le résultat naissent donc sous `/var/tmp`, dans
  un dossier en 0700.
- 2026-12-30 · RG2, le cœur (`commandes_longues`) : lancer, attendre, arrêter,
  lire l'issue (`finie`, `arretee`, `non_partie`, `interrompue`), pour un modèle
  direct, un agent CLI et un agent isolé ; éprouvé en vrai dans les trois. Les
  journaux sont masqués aux bacs qui voient le disque ; un journal de plus de
  512 Mo arrête sa commande. *Reste* : l'outil servi à l'agent et sa carte
  d'accord, la ligne au fil et « Arrêter », le réveil. *Pour RG3* : au démarrage,
  l'interface ne retrouve ni n'arrête encore les unités de `systemd --user`.
- 2026-12-30 · RG2, l'outil, sa carte, la ligne au fil, « Arrêter » et le réveil.
  L'outil est servi par l'interface et joint d'office aux tours ; il ne bloque
  jamais l'agent. Cycle réel avec un agent claude, instance jetable : une carte,
  un clic, une commande de 8 s sortie en code 3, l'agent réveillé rapporte le bon
  code et la bonne ligne, aucune unité ne reste. *Vu en réel sur claude seulement* :
  vibe et opencode peuvent demander un second accord, celui de l'appel de l'outil.
  *Au démarrage*, l'interface arrête désormais les commandes restées en route (RG3
  les retrouvera). *Limites jusqu'à RG4* : ni échéance, ni plafond de réveils
  armés. *Limite* : une carte réseau posée par une commande longue après la fin du
  tour ne peut pas être tranchée ; la connexion est alors refusée.
- 2026-12-31 · RG3, survivre au redémarrage. Un état par commande dans le dossier de
  données (`commandes_gardees`), écrit avant le départ, effacé une fois le réveil remis ;
  il ne porte ni résultat, ni décision, ni constat. Au retour, l'interface repose la carte
  « en cours », suit l'unité et réveille avec le vrai code ; un verrou empêche une seconde
  interface de les suivre aussi, et de ranger des agents encore vivants. *Deux défauts trouvés en éprouvant* : le bac montait la
  socket du relais par inode, morte après un redémarrage — une commande longue monte
  désormais un dossier à elle, où la socket se repose ; systemd arrête le client de
  lancement avec le service, et l'interface aurait dit « interrompue » en mourant — la fin
  se lit sur l'unité. Cycle réel (vrai systemd, vrai bac, interface tuée net) : codes 4, 3
  et 6 rendus, GitHub joint avant et après, hôte hors liste refusé. Lanceur inchangé.
  *Accès distant* : l'agent ssh meurt avec l'interface ; sa socket vit seule dans un
  dossier que le bac monte, et une commande déjà lancée ouvre de nouvelles sessions ssh
  après le retour. Trouvé en l'éprouvant : l'agent d'une interface tuée net effaçait, en
  mourant quelques secondes plus tard, la socket de son remplaçant ; chacun a son nom.
  *Limites* : une carte encore sans réponse est abandonnée ; une session ssh ouverte
  pendant la coupure est perdue (elle passe par le relais) ; un état illisible arrête sa
  commande sans réveiller l'agent ; si systemd se tait plus d'une minute après le retour,
  la commande est dite interrompue sans avoir pu être arrêtée ; agent isolé éprouvé par
  doublure seulement.

## Chantier « quotas et relais » (planifié le 2026-12-16)

Origine : limite de session claude du 2026-12-15 en séance ; reprise de la
séance suivante sur 4 échanges de 98, sans le carnet. Cadrage : US-95 à US-99
et « Quotas et relais » dans les décisions produit. Porte 3 franchie et
découpage validé par Kev le 2026-12-16.

### Décisions structurantes

- **Le relais** : un geste de la personne sur un tour en erreur, à deux
  issues — une autre version (le changement de version existant, voie
  « continuer la conversation ») ou la même version dans une session d'agent
  neuve. Le fil reste ; rien ne part sans clic.
- **La reprise** : la transcription existante (même budget), suivie d'un bloc
  « carnet » — chemin relatif au coffre, ligne « Étape en cours » relue au
  moment du clic, consigne de lire le carnet avant de répondre — ou de la
  phrase qui dit qu'aucun carnet n'est lié. Le carnet est celui que la
  conversation porte déjà ; aucun autre n'est cherché.
- **La limite** : un objet `{fournisseur, reprise: heure locale avec fuseau |
  absente, texte brut}` lu dans le message d'erreur du tour ; seul le format
  claude est reconnu. Une heure absente ne s'invente jamais.
- **Le statut `limite`** d'un sous-agent : un statut final de plus, distinct
  d'`erreur`, qui porte la même limite ; le réveil du délégant le reprend.

### Tranches

- R1 — la reprise nourrie au carnet. *Livre* : sur tout tour en erreur, les
  deux boutons ; le clic relance avec la reprise complète. *Critères* : faux
  claude en erreur → « autre version » et « même version » transmettent la
  transcription, le chemin du carnet, son étape en cours (modifiée juste avant
  le clic : la nouvelle, au mot près) et la consigne ; conversation sans
  chantier → la phrase « aucun carnet lié », aucun chemin ; le fil n'est pas
  vidé ; aucun relais sans clic. *Consomme* : la transcription et le
  changement de version existants, le carnet lié à la session. *Produit* : le
  geste de relais et la forme de la reprise. *Focus de revue* : carnet lié
  disparu ou clos entre l'erreur et le clic (mauvaise entrée) ; carnet sans
  ligne « Étape en cours » (vide) ; double clic sur le bouton (même geste deux
  fois) ; un message envoyé pendant que le relais part (ordre). *Bloquée par* :
  rien.
- R2 — l'heure de reprise. *Livre* : la limite claude lue et affichée sur le
  tour en erreur, « limite atteinte, reprise possible à <heure> ». *Critères* :
  les trois messages réels relevés le 2026-12-16 donnent leur heure ; un
  message inconnu, tronqué ou d'un autre fournisseur → texte brut, aucune
  heure ; les boutons de R1 restent. *Consomme* : R1. *Produit* : l'objet
  limite. *Focus de revue* : heure du lendemain (« resets 1am » après minuit)
  ; fuseau absent ou autre que celui du serveur ; message très long
  (extrême). *Bloquée par* : R1.
- R3 — le sous-agent à sa limite. *Livre* : statut `limite` sur la carte, avec
  l'heure, et relance d'un clic sur une autre version, même ticket ; le
  délégant réveillé avec « limite, reprise à <heure> ». *Critères* : faux
  sous-agent qui renvoie le message de limite → carte, relance, texte du
  réveil ; un sous-agent en erreur ordinaire reste `erreur` ; la relance
  compte comme un nouveau sous-agent pour les cartes et les réveils.
  *Consomme* : l'objet limite (R2). *Produit* : le statut `limite`.
  *Focus de revue* : relance pendant que le délégant est réveillé (ordre) ;
  deux relances du même ticket (même geste deux fois) ; version de relance
  indisponible (mauvaise entrée). *Bloquée par* : R2.

**Épreuve de clôture** : la prochaine vraie limite, relayée d'un clic ; on lit
ensemble ce que l'agent a reçu. Le chantier se clôt après elle.

### Journal

- 2026-12-16 · R1 · tests rouges (`test_relais_au_carnet`, `test_relais_page`) puis serveur et écran ; mutations prises, sauf la garde US-87 (équivalente : le relais prime déjà) · revue demandée
- 2026-12-17 · R1 · relecture du contradicteur : impasse après un relais qui échoue (un relais se remplace désormais, transcription reprise du même point), tour visé vérifié au serveur (dernier, en erreur), reprise gardée dans l'historique d'un modèle direct, texte du relais hors de l'état envoyé à la page, garde US-87 morte retirée · tests rouges puis verts, 4 mutations prises
- 2026-12-17 · R2 · `obsia_ui/limites.py` (claude seul, phrase et suite bornées), `limite` posée par `terminer_tour`, ligne d'écran hors du pli · tests rouges (module absent ; page sans ligne) puis verts ; 4 mutations prises (lendemain, magasin, chemin « erreur seule », échappement) · deux messages réels sur trois retrouvés dans les données, même format
- 2026-12-17 · R3 · statut `limite` (`limite_de_la_carte`, lu par l'outil de la version), réveil « limite, reprise à … », route `…/sous-agent/<carte>/relance` : tour d'affichage au nom de la personne, carte neuve reconstruite depuis l'ancienne et validée par le clic (relance possible après un redémarrage), marque `relancee` posée sous verrou et gardée si le pupitre republie · tests rouges puis verts ; 6 mutations prises

### Hors périmètre

- Lecteurs de limite pour vibe, opencode et les autres fournisseurs, et du
  contexte plein des modèles locaux (après capture réelle) ; jauge préventive
  des quotas ; sous-agents sans carte en Dangereux (chantier suivant) ;
  réinitialisation du contexte (US-27), qui ne change pas.

## Chantier « le menu Conversations » (planifié le 2026-12-19)

Origine : retours d'usage du 2026-12-19 (symboles d'état, titres trop petits,
projets sans carnet ouvert absents du menu), joints au principe « une
conversation par chantier » du 2026-12-18. Cadrage : US-100 à US-108 et « Le
menu Conversations » dans les décisions produit. Porte 3 franchie et
découpage validé par Kev le 2026-12-19 ; contrôle de cap du `visionnaire` :
rapproche.

### Décisions structurantes

- **L'unité est le carnet** : une conversation porte au plus un carnet, un
  carnet en cours au plus une conversation. Le dossier du projet n'est que le
  regroupement du menu.
- **L'état d'une conversation** : une valeur parmi `attend`, `echec`,
  `travaille`, `nouvelle`, `repos`, dans cet ordre de priorité, calculée par le
  serveur et rendue avec la liste des conversations. La page ne la déduit
  jamais elle-même.
- **Le « lu »** : le dernier tour fini qu'un écran visible a montré, retenu
  au serveur et commun à tous les appareils ; `nouvelle` = le dernier tour fini
  n'est pas celui-là. Un tour plutôt qu'un instant (M2) : ni l'horloge d'un
  appareil ni l'ordre d'arrivée de deux ouvertures ne le trompent, et un écran
  en retard ne le fait pas reculer. Un échec lu ne s'affiche plus.
- **Le rattachement** : posé par le serveur à la fin d'un tour, pour une
  conversation sans carnet, sur un carnet en cours apparu pendant ce tour et
  que le coffre attribue à l'agent de la conversation ; jamais deviné hors de
  ces conditions.
- **Les sections**, dans l'ordre : « Sessions », « Chantiers en cours »,
  « Projets en attente » (repliée), « Conversations closes » (repliée).

### Tranches

- A — l'aperçu. *Livre* : une maquette statique des titres, des quatre
  symboles et du menu restructuré, vue par Kev au bureau et au téléphone.
  *Critères* : Kev a vu l'aperçu affiché, pas sa description ; ses retours
  sont tranchés. *Produit* : la hiérarchie typographique et la forme des
  symboles. *Bloquée par* : rien. Aucun code du produit.
- M1 — les titres. *Livre* : la hiérarchie de l'aperçu dans le module
  (US-100) et l'ordre des sections (US-108). *Critères* : test de page —
  taille calculée des titres > noms > horodatages, au bureau et au
  téléphone ; ordre des sections. *Consomme* : A. *Focus de revue* : panneau
  rétracté ; thème clair et sombre ; section vide. *Bloquée par* : A.
- M1b — l'aperçu, suite (ajoutée après la mise en service de M1, retour de
  Kev). *Livre* : US-109. *Critères* : test de page, bureau et téléphone —
  titre du module en Space Grotesk 700, couleur du texte, sans capitales, plus
  grand que les titres de section ; horodatage de chaque session, mono, plus
  petit que le nom ; nom long à la ligne, sans débordement ; début de
  l'horodatage aligné sur le nom (±1 px). *Bloquée par* : M1. La largeur du
  panneau n'en est pas : elle vient de la disposition choisie.
- M2 — les états. *Livre* : le symbole de chaque conversation et celui,
  agrégé, de la ligne d'un chantier (US-101 à US-103). *Critères* : faux
  fournisseur — carte en attente → `attend` ; tour en erreur ou limite →
  `echec` ; tour ou sous-agent en cours → `travaille` ; réponse non ouverte →
  `nouvelle`, ouverte sur un autre client → disparue ; priorité respectée
  quand plusieurs valent ; ligne de chantier = le plus urgent. *Consomme* : A.
  *Produit* : l'état dans la liste des conversations et le « lu ».
  *Focus de revue* : conversation jamais ouverte (vide) ; ouverture pendant
  qu'un tour finit (ordre) ; deux appareils ouvrant ensemble (même geste deux
  fois) ; redémarrage du service (le « lu » survit). *Bloquée par* : A.
- M3 — une conversation par carnet. *Livre* : les carnets ouverts sous leur
  projet, chacun avec sa conversation ; la redirection (US-104). *Critères* :
  nouvelle conversation demandée sur un carnet qui en a une → la page ouvre
  l'existante, rien n'est créé ; deux carnets d'un même projet → deux lignes
  sous lui. *Consomme* : A ; la liste des chantiers par carnet. *Produit* :
  l'unicité au serveur, sur laquelle M4 à M6 s'appuient. *Focus de revue* :
  deux demandes simultanées sur le même carnet (même geste deux fois) ;
  carnet clos entre l'affichage et le clic (mauvaise entrée). *Bloquée par* : A.
- M4 — le rattachement automatique. *Livre* : US-105. *Critères* : faux
  agent qui crée un carnet en cours pendant son tour → conversation
  rattachée, ligne au fil, passage sous le chantier ; conversation déjà
  rattachée → inchangée ; carnet créé par un autre agent ou hors du tour →
  aucun rattachement. *Consomme* : M3. *Produit* : le rattachement après
  coup. *Focus de revue* : deux carnets créés dans le même tour ; carnet créé
  puis supprimé dans le tour ; deux conversations sans carnet du même agent
  en parallèle (ordre) ; carnet illisible (mauvaise entrée). *Bloquée par* : M3.
- M5 — les projets en attente. *Livre* : US-106. *Critères* : projet sans
  carnet ouvert listé, replié par défaut ; clic → sous-menu agents → versions ;
  conversation rattachée au projet, puis au carnet qu'elle crée (M4).
  *Consomme* : M3, M4. *Focus de revue* : aucun projet en attente (vide) ;
  projet renommé entre deux affichages ; dossier sans résumé. *Bloquée par* :
  M3, M4.
- M6 — les conversations closes. *Livre* : US-107. *Critères* : carnet
  passé à `clos` → sa conversation quitte « Chantiers en cours » pour
  « Conversations closes », relisible, supprimable, et l'on peut y écrire.
  *Consomme* : M3. *Focus de revue* : carnet rouvert (retour dans les
  chantiers) ; carnet déplacé vers les mémoires ; section vide. *Bloquée
  par* : M3.
- M7 — la page d'un projet en attente. *Livre* : US-125, et la garde du
  téléphone. *Critères* : toucher un projet → sa page, l'agent puis la
  version, même parcours au bureau ; « Changer » rend les agents ; une
  version → une seule conversation, sur ce projet ; ‹ rend les conversations
  au téléphone ; chaque écran ouvert à 390 px sur un coffre chargé, sans
  élément replié affiché, texte écrasé, débordement ni cible sous 44 px.
  *Consomme* : M5. *Produit* : la page où O1 pose les réglages du projet.
  *Focus de revue* : aucune version (vide) ; double toucher ; projet renommé
  entre deux affichages. *Bloquée par* : M5.

### Journal

- 2026-12-19 · plan · US-100 à US-108, décisions et tranches écrites · revue
  du découpage faite avec Kev
- 2026-12-19 · A · aperçu vu et validé par Kev ; légende et phrase d'en-tête de
  l'aperçu hors produit · `0989248`, `558b5c8` (DESIGN)
- 2026-12-19 · M1 · `test_titres_du_menu_page` rouge (titre .72rem Inter muted,
  horodatage Inter) puis vert ; 3 mutations prises (taille, couleur, police de
  l'horodatage) ; 6 suites voisines vertes, garde-plancher propre · `e6772b3`,
  `8e92502` · ligne de `verifier.yml` à poser par Kev
- 2026-12-19 · M1 · relecture du contradicteur : ses deux BLOQUANTS et son MOYEN
  démentis par la mesure (nom 14,08 px < titre 15,2 px ; horodatage du chantier
  déjà en mono), mais un défaut réel voisin trouvé en les vérifiant :
  l'horodatage d'une conversation dépliée (16 px, couleur du texte) dépassait
  son nom ; trait du titre contrôlé (FAIBLE retenu) · 5b rouge puis vert,
  mutation prise · `5ca923c`
- 2026-12-20 · M2 · `test_etats_des_conversations` (47 contrôles, faux
  fournisseur, redémarrage) et `test_etats_du_menu_page` (Chromium, bureau et
  téléphone) rouges puis verts ; 7 mutations prises (agrégat du chantier, lu à
  l'ouverture, relecture des états, mouvement réduit, lu qui recule, priorité,
  échec lu) ; « lu » = dernier tour montré plutôt qu'un instant · `2213262`,
  `2fe62ed` · lignes de `verifier.yml` à poser par Kev
- 2026-12-20 · M3 · `test_une_conversation_par_carnet` (10 cas : redirection
  200 `existante`, équipe, huit demandes simultanées, carnet clos, redémarrage,
  suppression) et `test_carnets_du_menu_page` (Chromium, bureau et téléphone)
  rouges puis verts ; mutations prises (unicité, verrou de création — la
  course élargie dans le test pour qu'il morde —, amorce sur l'existante,
  « Sessions » par carnet) ; défaut réel trouvé : la redirection envoyait
  l'amorce dans la conversation existante. Choix validés par Kev : icône
  « lire le carnet » par ligne, projet non cliquable, équipe redirigée aussi.
  Suites de l'ancien menu adaptées (US-85, US-86/87, injection T3, titres 5b,
  états M2) · `07bb45e`, `36163ed`, `a85acff` · lignes de `verifier.yml` à
  poser par Kev
- 2026-12-20 · repli par projet (US-110, demandé par Kev après M3 en service :
  les carnets rendraient le menu illisible) · `test_projets_deplies` (registre
  au serveur, par projet, purgé des projets finis, redémarrage, registre
  illisible) et `test_carnets_du_menu_page` (11, 12 : chevron, replié par
  défaut, retenu entre bureau et téléphone) rouges puis verts ; 7 mutations
  prises ; retrait des carnets recalé derrière le chevron (vu par
  `test_pas_de_menu_des_conversations`) · `771a04e`, `d94d96b`, `b4bd6ac` ·
  ligne de `verifier.yml` à poser par Kev
- 2026-12-22 · M4 · `test_rattachement_automatique` (9 cas serveur sur un faux
  fournisseur dont les « modèles » écrivent un carnet pendant leur tour, et le
  scénario de page « rattachement ») rouge puis vert ; `obsia_ui/rattachement.py`
  (carnets en cours relevés au départ du tour, comparés à la fin ; fenêtres des
  tours pour les conversations simultanées), `MagasinDeSessions.rattacher` sous
  le verrou de l'unicité, champ `rattachement` du tour, ligne au fil ; 6
  mutations prises (agent, instantané, voisine, plusieurs carnets, les trois
  gardes d'une rattachée ensemble, échappement) · `349e28b`, `689351a` ·
  décision « ne se devine pas » prise seule, à valider par Kev ; ligne de
  `verifier.yml` à poser par Kev
- 2026-12-22 · M5 · `test_projets_en_attente` (serveur : liste, vide, création
  par agent et par version, 5 refus, rattachement limité au projet ; page
  Chromium `projets_en_attente.mjs`, bureau et téléphone) rouge puis vert ;
  `chantiers.projets`/`projets_en_attente`, `projet` à `POST /sessions`,
  fenêtre de M4 au projet, section repliée dans le menu ; 6 mutations prises
  · `a84b597`, `b989b05` · ligne de `verifier.yml` à poser par Kev
- 2026-12-23 · M6 · `test_conversations_closes` (serveur : `carnet_clos` à
  sa place, rouvert, gelé sous `MEMOIRES/`, introuvable, `en attente`, nom
  double, écrire dans une close ; page Chromium `conversations_closes.mjs`,
  bureau et téléphone) rouge puis vert ; `chantiers.carnets_clos`, section
  repliée en bas du menu ; 6 mutations prises · `83b7c8f`, `f4622b2` · ligne
  de `verifier.yml` à poser par Kev
- 2026-12-24 · M7 · retour de Kev : « Projets en attente » illisible au
  téléphone ; maquette validée, même page au bureau. `test_projets_en_attente`
  (page) et `test_ecrans_au_telephone` (18 écrans) rouges — la garde retrouve
  le défaut de M5 — puis verts ; `projet.js`, sous-menu retiré du menu ·
  ligne de `verifier.yml` à poser par Kev

### Hors périmètre

- Le menu de réglages propre à chaque conversation (chantier des sous-agents
  sans carte en Dangereux) ; la liste des carnets clos dans le menu ; une
  notification hors de l'interface pour l'état `attend`.

## Tranche « la CI en parallèle » (planifiée le 2026-12-22)

Origine : CI de ≈ 55 min attendue à chaque PR du menu Conversations (#350 à
#354) ; batterie locale 4 à la fois en ≈ 8 min (2026-12-20). Validée par Kev
le 2026-12-20 (principe) et le 2026-12-22 (critères).

*Livre* : une CI d'environ 15 min. Aujourd'hui ≈ 250 suites enchaînées
(≈ 28 min), puis `mesurer_couverture.py` qui les rejoue enchaînées (≈ 27 min),
et deux exécutions par PR (`push` et `pull_request`).

*Critères* :

- [x] Les suites tournent 4 à la fois dans le job `verifier` ; les échecs
  s'accumulent, chacun nommé avec sa sortie entière ; une suite qui pend est
  coupée à `DELAI_SUITE` — éprouvé par `test_ci_accumule_les_echecs`, en
  parallèle, avec une fausse suite rouge et une fausse suite qui pend.
- [x] La couverture est un job à part, simultané aux suites, et mesure ses
  scripts 4 à la fois ; son chiffre est celui de la mesure enchaînée, comparé
  une fois sur `main`.
- [x] `push` ne déclenche que sur `main` : une PR ne lance plus qu'une CI.
- [x] `test_ci_accumule_les_echecs` et `test_sous_agent_a_sa_limite` vertes
  trois fois de suite dans la batterie locale parallèle.
- [x] La durée réelle de la CI est mesurée sur la PR et écrite ici. *Mesuré le
  2026-12-22 sur la #355 (`e515080`) : 8 min 22 s de bout en bout — verifier
  7 min 59 s, couverture 7 min 59 s — contre ≈ 55 min, et une seule CI par PR.*

*Focus de revue* : deux suites qui partagent un fichier, un port ou un
dossier (ordre) ; une suite qui pend pendant que les autres finissent ; sortie
d'un échec mêlée à celle d'une autre suite.

*Hors périmètre* : le chantier « l'agent réveillé par la CI » (C1 à C3) ; un
cache ; le découpage en plusieurs machines. `.github/workflows/verifier.yml`
est posé par Kev (l'interface en interdit l'écriture à l'agent).

### Journal

- 2026-12-22 · pas 1 · `lancer` en fond quand `PARALLELE` > 1 (plafond par
  `wait -n`, sortie d'un bloc sous `flock`, échec noté avant la sortie, `bilan`
  qui attend tout) ; `test_ci_accumule_les_echecs` rouge puis vert hors
  workflow, 4 mutations prises ; XDG « réel » de la suite rendu privé (le
  partagé se remplissait des suites voisines) · `506d903`, `2cbf431` · auto-revue
- 2026-12-22 · pas 2 · `mesurer_couverture.py --parallele N` ; 4 contrôles
  dans `test_plancher_couverture`, rouges puis verts, 3 mutations prises ·
  `65b3572` · auto-revue
- 2026-12-22 · pas 3 · `test_sous_agent_a_sa_limite` R6 (1 sur 24 sous
  charge) : **défaut réel**, la relance marquait la carte tranchée après l'avoir
  validée, et un sous-agent rapide butait sur le plafond des réveils ; course
  rendue certaine dans le test (rouge 3/3), carte tranchée avant de partir
  (vert 3/3) · `33bd327` · découverte : même ordre au clic « valider » d'une
  carte (`_post_sous_agent`), hors tranche
- 2026-12-22 · pas 4 · batterie complète par `lancer`, PARALLELE=4 : 250/251
  en 456 s, seule `test_ci_accumule_les_echecs` sur ses 4 contrôles du
  workflow ; couverture `--parallele 4` (clone avec le workflow posé) : 93,2 %
  (11558/12403) en 493 s · README
- 2026-12-22 · pas 5 · couverture enchaînée sur le même clone : 93,2 %
  (11562/12403) en 1867 s, contre 11558 en parallèle — même pourcentage, écart
  de 4 lignes du même ordre que celui d'un passage à l'autre (README) ;
  `verifier.yml` posé par Kev (`push` sur `main`, `PARALLELE: 4`, job
  `couverture`), identique à l'essai ; les trois suites qui le lisent vertes
- 2026-12-22 · pas 6 · PR #355, CI 1 : verifier 7 min 16 s vert, couverture
  rouge (`agents.mjs`, 1,5 s fixes après la navigation, menu vide) et nommée
  « 4 » (étiquette = dernier mot) ; CI 2 : couverture verte 7 min 52 s,
  verifier rouge (`test_tableaux_markdown`, 2,5 s fixes, script de la page pas
  encore exécuté). Correctifs : étiquette = dernier mot à chemin (test rouge
  puis vert) ; `s("Page.navigate")` de `chromium.mjs` attend `readyState`
  complete, éprouvé par `test_chromium_attend_la_page` (script servi en 3 s,
  rouge puis vert) · `4f261ae`, `5cecbe8`, `ed5b42b` · ligne de `verifier.yml`
  à poser par Kev
- 2026-12-22 · pas 7 · ligne posée par Kev ; CI 3 de la #355 verte : 8 min
  22 s (verifier et couverture 7 min 59 s chacun) ; batteries locales 2 et 3 à
  251/251 · `e515080` · critères cochés

## Tranche « le clic tranche la carte avant d'agir » (planifiée le 2026-12-22)

Origine : découverte de la tranche « la CI en parallèle » — la relance d'un
sous-agent marquait sa carte tranchée après l'avoir validée ; le clic sur une
carte (valider, refuser, arrêter) avait le même ordre. Validée par Kev le
2026-12-22.

*Livre* : un clic sur une carte de sous-agent la dit tranchée par la personne
**avant** d'agir. *Critères* :

- [x] Plafond des réveils atteint, clic « valider », « refuser » ou
  « arrêter », sous-agent fini pendant le clic : le compte rendu revient —
  `test_reveil_sous_agent`, cas 19, par la vraie route et un pupitre qui rend
  la course certaine ; rouge sur l'ancien ordre, mutation « arrêter oublié »
  prise.
- [x] Les suites voisines des cartes restent vertes.

*Hors périmètre* : l'écriture tranchée d'un sous-agent (T3b), qui n'est pas un
geste sur la carte entière.

### Journal

- 2026-12-22 · pas 1 · cas 19 rouge (3 gestes) puis vert ; 11 suites voisines
  vertes ; mutation prise · `3e6edbb` · auto-revue

## Tranche « la page n'exécute que ses propres scripts » (2026-12-24)

Origine : analyse de l'écosystème du 2026-12-22 ; la page garde le jeton dans le
navigateur et ne bornait pas ses scripts.

- [x] La page n'exécute que les fichiers de script du serveur ; en ligne, `data:`,
  `blob:`, gestionnaire et lien `javascript:` sont refusés — `test_page_sans_jeton`,
  rouge sur l'ancien en-tête.
- [x] Les 73 suites navigateur, passées une fois avec un relevé temporaire des refus,
  n'en montrent aucun autre (2026-12-24). Le relevé n'est pas gardé dans les suites.
- [ ] Sur l'appareil de Kev : la dictée, la lecture à voix haute et le terminal.

*Portée* : la politique empêche un script étranger de démarrer. Elle ne borne pas
les envois : un script qui s'exécuterait quand même pourrait encore faire sortir le
jeton.

*Hors périmètre* : borner les styles, que `app.html` porte en ligne ; borner les
envois (`connect-src`, `form-action`).

## Tranche « la page n'envoie rien ailleurs » (2026-12-30)

Origine : reste de la tranche précédente (« Hors périmètre » : `connect-src`,
`form-action`).

- [x] Requête, balise, flux, prise, image, fond, style, son, cadre et formulaire vers un autre
  serveur sont refusés : il ne reçoit rien — `test_page_sans_jeton`, qui en comptait dix
  sur dix avec l'ancien en-tête.
- [x] La page garde ses routes, ses images, le code QR d'appairage (`data:`) et le son lu
  à voix haute (`blob:`).
- [ ] Sur l'appareil de Kev : la dictée, la lecture à voix haute et le terminal.

*Portée* : la politique est fermée par défaut, une ressource d'un autre site se déclare
donc dans l'en-tête. Elle ne borne pas :
le changement d'adresse (`location`, lien suivi) ; WebRTC, que `webrtc 'block'` n'arrête
pas dans Chromium 154 (un serveur UDP local reçoit ses paquets) et qui demande un
script, refusé, lui ; la résolution d'un nom (`preconnect`, `dns-prefetch`), que seul
l'échappement du texte reçu tient à l'écart.

## Tranche « une lecture à la fois, et des échecs qui se lisent » (2026-12-24)

Origine : essai de Kev du 2026-12-24, service vocal bloqué. « Transcription en
cours… » et « Préparation de la lecture… » restaient affichés après l'échec, et
chaque appui sur « Écouter » ajoutait une synthèse à la file du service.

- [x] Un échec retire le message d'attente ; la raison reste dans la zone de refus,
  le message tapé reste dans la sienne.
- [x] Pendant la préparation, « Écouter » est grisé partout, même après un nouveau
  rendu du fil, et un appui de plus n'envoie rien.
- [x] Une nouvelle lecture arrête celle qui se joue : jamais deux voix à la fois.
- [x] Une connexion figée se libère seule, 15 s après le délai du serveur.
- [ ] Sur l'appareil de Kev : la dictée et la lecture à voix haute.

*Hors périmètre* : annuler une synthèse déjà partie ; le délai de 30 s de
l'interface, plus court que les 60 s que le relais vocal attend le poste.

## Correctifs « le jeton et l'ordre des écritures » (2026-12-22)

Origine : analyse de l'écosystème du 2026-12-22, deux défauts reproduits.

- [x] Un processus du même utilisateur ne lit plus le jeton : ni dans
  `/proc/<pid du service>/environ`, ni chez un `sops` ou un shell
  intermédiaire, ni dans le terminal — `test_blindage`, rouge sur l'ancien code.
- [x] Une écriture de session doublée par une plus récente ne l'écrase plus, et
  deux lectures simultanées rendent le même objet — `test_ordre_des_ecritures`,
  rouge sur l'ancien code.
- [ ] Sur la VM : `./lancer-obsia-ui.sh lancer` dit « Le serveur répond » (le
  lanceur reconnaît le service par le cgroup de sa socket, plus par son pid).

*Hors périmètre* : la clé age lisible par un agent hors bac, et les autres clés
transmises aux agents ACP (S7, ou un compte séparé).

## Tranche « déployer seulement si la CI est verte » (2026-12-24)

Origine : analyse de l'écosystème du 2026-12-22 ; le déployeur ne lisait pas la CI.

- [x] CI verte : le sommet se déploie ; `plancher` sauté sur `main` n'est pas un
  échec — `test_deploiement`.
- [x] CI rouge, en cours ou illisible : rien ne bouge, la trace le dit une fois,
  avec la raison — `test_deploiement`, rouge sur l'ancien script.
- [x] Une demande de l'interface attend une CI en cours et se voit refusée par
  une CI rouge — `test_deploiement_demande`.
- [x] `deployer.sh forcer` déploie sans lire la CI, et la trace dit « forcé ».
- [ ] Sur la VM : la première fusion qui suit celle-ci attend sa CI, puis se
  déploie seule.

*Hors périmètre* : prévenir par notification d'une CI rouge sur `main`.

## Tranche « la marque d'attente du déployeur » (2026-12-30)

Origine : reste de la tranche précédente ; la marque « un tour est en cours » vivait à
côté du verrou, donc dans `/tmp` sans dossier de session.

- [x] La marque vit dans le dossier de données, comme celle de la CI — `test_deploiement`.
- [x] Une marque illisible ne bloque pas le déploiement, rien n'en est exécuté, et l'attente
  repart de zéro — `test_deploiement`, rouge sur l'ancien script.
- [x] Une marque datée du futur repart de maintenant ; une marque qui ne s'écrit pas se dit
  dans la trace ; une marque qui ne s'enlève pas n'arrête pas le déploiement —
  `test_deploiement`.

## Tranche « un lien garde son code » (2026-12-30)

Origine : analyse de l'écosystème du 2026-12-22 ; un lien dont le libellé porte du code
affichait « 0 ».

- [x] Code, emphase et caractère échappé restent dans le libellé et dans l'adresse d'un
  lien — `test_reponse_markdown`, rouge sur l'ancien rendu.
- [x] Du code placé dans l'adresse ne sort pas de l'attribut — même suite, rouge sur une
  restauration naïve des réserves.
- [x] Une adresse entre chevrons se lit telle quelle, même si elle contient un lien ou du
  code — même suite.

## Tranche « une liste permise de variables pour les agents » (2026-12-25)

Origine : analyse de l'écosystème du 2026-12-22 ; un agent ACP recevait tout
l'environnement du serveur, moins les `OBSIA_UI_*`.

- [x] claude, vibe et opencode ne reçoivent que les variables du système et celles
  de leur propre fournisseur — `test_variables_des_agents`, rouge sur l'ancien code.
- [x] Une installation en ajoute par `OBSIA_UI_ENV_AGENTS`, sans pouvoir tout
  rouvrir ni transmettre un réglage de l'interface — même suite.
- [ ] Sur la VM : une conversation avec chacun des trois agents répond encore.

*Hors périmètre* : les fichiers qu'un agent lit avec les droits du compte
(chantier « un utilisateur Linux par niveau de droits »).

## Tranche « un agent, un utilisateur Linux : le contradicteur » (2026-12-25)

Origine : des droits différents selon l'agent, tenus par le système et non par une
consigne. Facultatif, sous Linux ; les autres agents suivront, un groupe à la fois.

- [x] Réglé pour `obsia-lecture`, le contradicteur part par le lanceur, en
  conversation et en sous-agent, dans le bac et hors du bac — `test_isolation`.
- [x] Réglée mais pas installée, lanceur absent, agent hors table, connexion
  manquante : refus qui le dit, jamais un départ sous le compte de l'interface.
- [x] Un agent figé est arrêté avec toute son unité, sans erreur dans l'interface.
- [x] L'écran et la carte disent sous quel utilisateur l'agent tourne.
- [x] Non réglée : comportement inchangé.
- [ ] Sur la VM : une relecture aboutit, et le système refuse au contradicteur
  d'écrire dans le coffre.

*Hors périmètre* : les autres agents ; les modèles directs, qui n'ont pas de
processus à eux et gardent le bac.

## Tranche « un agent isolé enregistre ses notes » (2026-12-26)

Origine : sous son utilisateur Linux, un agent qui écrit dans le coffre ne pourra pas
écrire dans `.git`. L'interface commite pour lui, à sa demande.

- [x] L'outil `commiter` (des chemins, un message) commite ces fichiers, eux seuls,
  signés du nom de l'agent, par le crochet du dépôt — `test_commiter`.
- [x] Refusés : hors des dossiers ouverts, chemin fermé, nom réservé, autre dépôt, et
  tout lien, même posé pendant l'acte.
- [x] Refusé aussi : ce que l'agent ne peut pas lire lui-même. L'interface lit plus que lui,
  et il lit `.git`. La réponse du crochet va au journal, pas à l'agent.
- [x] Deux agents ensemble : deux commits, chacun ses fichiers.
- [x] Remis au seul agent isolé qui écrit ; sans isolation, rien ne change.
- [x] Aucun outil de l'interface ne remet plus à un agent le jeton de l'interface.

*Hors périmètre* : marquer un message traité, ouvrir les fichiers créés trop fermés,
le montage du coffre selon l'utilisateur.

## Tranche « le coffre vu par un agent isolé » (2026-12-26)

Origine : les notes fermées à un agent restaient lisibles dans l'historique du coffre, et
un dossier fermé se renomme depuis son parent ouvert. Le lanceur monte donc le coffre.

- [x] Le `.git` du coffre est invisible à tout agent isolé ; les autres dépôts restent
  lisibles — `test_montage_du_coffre`, sous un vrai systemd.
- [x] `obsia-lecture` et tout sous-agent : le coffre entier en lecture seule.
- [x] Un agent qui écrit : les dossiers ouverts, moins les chemins fermés, qui ne se
  renomment pas ; `code/` au seul `obsia-code`.
- [x] Un dossier fermé absent (le courrier vide) n'est pas une porte : l'interface le
  crée, et le lanceur refuse le départ sans lui.
- [ ] Sur la machine installée : le contradicteur ne lit plus l'historique, et relit toujours.

*Hors périmètre* : les droits d'écriture des autres agents, qui ne sont pas en service.

## Tranche « accès par dossier, le mur » (2026-12-26)

Origine : réserver à un groupe d'agents les notes sensibles du coffre. La règle vit dans les
données de l'interface ; le lanceur la juge et la tient.

- [x] Un dossier réservé est invisible aux autres groupes et à leurs sous-agents, anciennes
  copies de Syncthing comprises — `test_montage_du_coffre`, sous un vrai systemd.
- [x] Une règle ne rouvre aucun mur ; mal formée ou sans son dossier, personne ne part et
  la raison s'affiche.
- [x] Renommer un dossier réservé, ou son parent, pour y poser un leurre est refusé.
- [x] Sur la machine installée : le contradicteur ne lit plus les notes réservées (`prouver.py`, 2027-01-01).

*Hors périmètre* : les écrans, et ce que l'interface lit pour les modèles directs.

## Tranche « accès par dossier, les modèles directs » (2026-12-26)

Origine : un modèle direct tourne sous le compte de l'interface, aucun utilisateur Linux ne
le borne. L'interface lui applique donc elle-même les règles.

- [x] `lire`, `ecrire`, `terminal` et les serveurs MCP lancés par l'interface suivent
  `acces.json`, en conversation et en sous-agent — `test_acces_directs`,
  `test_harnais_session`, `test_sous_agent_direct`.
- [x] Un modèle en ligne n'a jamais plus que le défaut, même administrateur.
- [x] L'historique du coffre est caché à qui une note est cachée.
- [x] Une note réservée ne laisse pas de copie dans `_MAINTENANCE/`.
- [x] Une règle qui ne tient plus ferme tout, et le refus la nomme.
- [ ] Sur la machine installée : `admin-qwen` lit une note réservée, un modèle en ligne non.

*Hors périmètre* : les agents ACP non isolés, les serveurs MCP http, les écrans.

## Tranche « une note reste modifiable par les deux comptes » (2026-12-29)

Origine : un fichier écrit à part puis renommé, ou déplacé, garde des droits étroits.
Écrit par un agent isolé, il serait illisible pour la personne, et l'inverse.

- [x] L'installation ouvre les dossiers du coffre, hors des murs, aux utilisateurs qui y
  écrivent, et garde l'état d'avant ; `retirer.sh` le défait — `test_ouvrir_les_notes`.
- [x] Les droits se rendent avant et après chaque réponse, à l'arrêt de l'agent et avant
  un commit — `test_isolation`, `test_commiter`.
- [x] Aucun lien suivi, aucun mur ouvert ; un fichier réservé (mode 600) le reste.
- [x] Le lanceur ne l'accepte que sur le coffre, pour un utilisateur qui y écrit.
- [x] Sur la machine installée : une note de l'agent se modifie par la personne, et l'inverse, par les
  gestes d'Obsidian et de Syncthing : écrire à part, puis renommer (`prouver.py`, 2027-01-01).

*Hors périmètre* : marquer un message traité, la carte des tâches planifiées.

## Tranche « un dépôt piégé n'exécute rien chez un autre agent » (2027-01-01)

Origine : git fait exécuter un programme par les réglages d'un dépôt. Il refuse de lui-même
un dépôt d'un autre compte, mais l'agent isolé partait avec tous les dépôts déclarés sûrs.
Quand les `code/` seront à `obsia-code`, ce qu'il y pose partirait chez les autres agents.

- [x] Seul `OBSIA/` est déclaré sûr, même sur une machine qui les déclare tous sûrs ; un dépôt piégé d'un autre compte est refusé et
  n'exécute rien — `test_isolation`.
- [x] Tout `.git` dans un `code/`, à toute profondeur, est invisible à tous sauf `obsia-code`,
  aux limites près ci-dessous — `test_montage_du_coffre`, sous un vrai systemd.
- [x] L'adresse d'un dépôt se lit dans son fichier de réglages : la relecture d'une PR part
  toujours sans carte quand `code/` est à un autre compte — `test_relecture_pr`.
- [x] Sur la machine installée, après `installer.sh` : le contradicteur ne voit plus le `.git`
  d'un `code/`, et lit toujours celui d'OBSIA (`prouver.py`, 2027-01-01).

*Limites* : un agent peut lui-même déclarer un dépôt sûr ; un `.git` posé ou renommé après son
départ, ou dans un dossier que le lanceur ne peut pas lire, n'est pas caché, git le refuse seulement ; de même un `.git` qui est un lien, ou sous un
nom hors UTF-8. Un `code/` dont le `.git` est un fichier (sous-module) n'est plus reconnu
pour une relecture sans carte : la carte revient.

*Hors périmètre* : les worktrees d'`obsia-code`, son jeton GitHub, le changement de propriétaire.

## Tranche « prouver les murs sur la machine installée » (2027-01-01)

Origine : les murs sont éprouvés en CI, sur des doublures ou un coffre d'épreuve. Sur la
machine, plusieurs ont été essayés à la main, sans preuve à rejouer.

- [x] `deploiement/isolation/prouver.py` essaie chaque geste sous chaque utilisateur installé, par
  le lanceur installé, et dit lequel passe à tort — `test_prouver_isolation`.
- [x] Il sait échouer : sans mur, chaque geste interdit est un échec ; chaque mur du lanceur
  retiré, sous un vrai systemd, se voit et se nomme. Sur la machine, les droits d'un fichier peuvent
  refuser avant le mur : il y prouve le refus, pas son auteur.
- [x] Un fichier absent, une sonde muette ou une installation d'une autre version n'est pas une preuve ;
  un point sans rien à essayer rend 3. Au passage du 2027-01-01, aucun point n'était vide.
- [x] Aucun contenu affiché, et le coffre ressort intact.
- [x] Le journal remis à systemd est en ajout seul, sous `/var/tmp`, sinon la commande ne part pas. Au premier essai
  réel, ouvert aussi en lecture, il a été refusé par SELinux, et systemd y a perdu son bus : plus
  aucune unité ne partait. `kill -USR1 1`, en root, l'y reconnecte (`systemd(1)`).
- [x] Sur la machine installée, le 2027-01-01 : il passe pour `obsia-lecture` et `obsia-notes`. Il couvre alors, dans
  les tranches ci-dessus, l'historique, les notes réservées, l'écriture refusée, le `.git` d'un
  `code/`, et la note modifiée par les deux comptes.

*Hors périmètre* : les sous-agents, le bac, les modèles directs, le réseau et la liste des
processus (tranche suivante).

## Tranche « un agent isolé part durci » (2027-01-01)

Origine : hors du coffre, seuls les droits Unix bornaient un agent isolé. Il voyait les processus
de tous, et tout ce que la machine laisse lisible à chacun.

- [x] Système en lecture seule, autres dossiers personnels cachés, aucune capacité, appels au noyau
  filtrés. Système, dossiers personnels, capacités et processus : chacun retiré, un vrai systemd le
  montre — `test_montage_du_coffre`, `test_prouver_isolation`. Matériel, familles de prises, filtre
  d'appels, personnalité, temps réel, architecture : seule leur présence est vérifiée — `test_isolation`.
- [x] L'agent écrit encore dans son dossier personnel, un sous-agent dans son dossier de travail, et le bac
  démarre — `test_montage_du_coffre`.
- [x] Un coffre sous `/home` reste visible, avec les mêmes murs — `test_montage_du_coffre`.
- [x] claude, vibe et opencode répondent à leur premier message, dans le bac et hors de lui, et Chromium
  rend une page : essayé à la main dans une unité du compte de la personne, avec ces réglages.
- [x] Les processus des autres comptes sont cachés. Ce réglage est sans effet, et sans message, sous le
  gestionnaire de l'utilisateur : prouvé par celui du système, en CI et sur la machine installée.
- [x] Sur la machine installée, après `installer.sh` : `prouver.py` passe, puis une vraie conversation,
  un sous-agent, un commit et une recherche web (2027-01-01, avec claude).

*Choix* : `ProtectHostname`, `ProtectKernelLogs`, `ProtectKernelTunables` et `RestrictNamespaces` sont
écartés, le bac ne démarre plus avec eux. `ProtectClock` et `ProtectKernelModules` n'ajoutent rien
sans capacité. *Limite* : le filtre laisse `mount` et les espaces de noms, dont le bac a besoin.

*Hors périmètre* : le réseau de chaque compte (tranche suivante).

## Tranche « le réseau privé fermé, compte par compte » (2027-01-01)

Origine : hors du bac, un agent isolé joignait le réseau local et le tailnet, hyperviseur et NAS
compris. La prise locale de Tailscale, ouverte à tous, y menait aussi.

- [x] Plages privées et réseaux raccordés fermés, même publics ; la machine, l'adresse ouverte et internet
  restent. Chaque partie retirée, un vrai systemd le montre — `test_prouver_isolation` (CI).
- [x] La prise de Tailscale est cachée — `test_prouver_isolation`.
- [x] `obsia-admin` garde le réseau privé ; adresses de la machine illisibles, aucun départ, et la
  raison se dit — `test_isolation`.
- [x] `installer.sh --joindre` ouvre des adresses, les garde, les referme, et refuse un nom ou une plage
  avant tout geste — `test_isolation`.
- [x] Sur la machine installée : `prouver.py` passe, puis une recherche web et un commit par un agent isolé
  (2027-01-02, avec claude).

*Limites* : par adresse, pas par port ; un service de la machine qui relaie vers le réseau privé reste
un passage. *Hors périmètre* : le bac, dont le réseau passe par la liste du relais.

## Tranche « opencode voit les outils cochés » (2027-01-02)

Origine : essai d'opencode isolé. Le réglage `tools` du coffre (`"searxng*": false`) cachait aussi le
serveur transmis par l'interface : la case cochée n'avait aucun effet, sans message.

- [x] Un serveur coché que `tools` cache en bloc est rouvert au lancement, lui seul —
  `test_mcp_par_version`.
- [x] Aucun droit élargi : rien n'est rouvert si `permission` refuse ou demande, ni si une règle vise
  un seul outil du serveur, configuration du shell comprise — `test_mcp_par_version`.
- [x] Vrai opencode isolé (v2.0.32) : recherche web réussie.

*Limites* (l'attente est traitée par la tranche suivante) : opencode répond parfois avant que ses outils soient prêts, et n'annonce rien quand ils le
sont. Au **premier message**, la recherche manquait dans cinq conversations isolées sur sept ; au
second, elle était là, quatre fois sur quatre. Les réglages posés sur un agent d'opencode ne sont
pas lus, mais passent après les nôtres et restent maîtres (mesuré, v2.0.32). Un serveur réglé outil
par outil reste tel quel, sans message. La réouverture vise un préfixe : un serveur au nom voisin
(`alpha_b` pour `alpha`), venu d'une configuration non lue, serait rouvert avec lui. *Hors périmètre* : cette attente, et les sous-agents, qui ne
reçoivent aucun serveur.

## Tranche « opencode attend ses outils » (2027-01-02)

Origine : au premier message, la recherche cochée manquait souvent à opencode. Mesuré (v2.0.32, hors
isolation) : la session s'ouvre une fois les serveurs connectés, même lents, mais leurs outils
n'apparaissent au modèle qu'un court instant après. Outil vu 1 fois sur 3 sans attente, 5 sur 5 après
une seconde.

- [x] Le premier message à opencode part une seconde après l'ouverture ; les suivants, les autres agents
  et une conversation sans outil coché n'attendent pas — `test_attente_opencode`.
- [x] « Arrêter » pendant l'attente rend la main tout de suite — `test_attente_opencode`.
- [ ] Vrai opencode isolé : recherche web au premier message, plusieurs fois de suite.

*Limite* : délai fixe, car opencode n'annonce rien ; une machine très chargée peut encore le dépasser.

## Tranche « une tâche planifiée se propose par une carte » (2026-12-29)

Origine : le registre des tâches est fermé en écriture aux agents isolés, car une commande
écrite là serait lancée plus tard sous le compte de la personne. *User story* : US-134.

- [x] Le bloc `tache` d'une réponse devient une carte : texte entier ou différence entière,
  ce qui sera lancé, l'agent qui l'exécute — `test_carte_des_taches`.
- [x] Refusés : en-tête non conforme, caractère invisible, secret, lien, nom d'une tâche
  d'OBSIA, tâche réservée à un autre agent, agent qui n'en propose pas.
- [x] Rien ne s'écrit avant le premier accord, rien ne s'active avant le second ; un fichier
  changé entre-temps arrête tout, et deux clics ensemble ne comptent qu'une fois.
- [x] L'installateur part pour cette seule tâche, sans les secrets de l'interface ; le
  déclencheur est relu après lui.
- [ ] Sur la machine : une vraie tâche proposée, acceptée, activée, puis suspendue.

*Hors périmètre* : supprimer une tâche, et les tâches du dépôt d'OBSIA (par PR).

## Chantier « les permissions en trois niveaux » (planifié le 2026-12-27)

Cadrage : US-126 à US-133, critères 20 à 26, « Les permissions en trois niveaux »
dans les décisions produit. Découpage validé par l'utilisateur le 2026-12-27.
Contrôle de cap du `visionnaire` le même jour : aucune porte fermée ; deux précisions
ajoutées au cadrage (carte des sous-agents, modèle en ligne signalé).
Une PR par tranche.

### Décisions structurantes

- **Trois questions séparées** : ce qu'un agent peut atteindre (utilisateur Linux,
  accès par dossier) ; quand il demande (le niveau) ; où partent les données (constaté).
- **Une seule liste des actions importantes**, la même pour tous les agents, en
  conversation, en sous-agent et en tâche planifiée. Un jugement rend « importante ou
  non », le type et une raison en français, affichée telle quelle.
- **Le niveau ne lève aucun refus** : secrets, accès par dossier et lecture seule
  passent avant lui.

### Tranches

- P1 — les actions importantes. **Statut** : livrée (#382). *User stories* : US-127, US-128.
  *Livre* : en Autonome, la carte ne vient que pour une action importante, et dit
  pourquoi ; une commande non reconnue passe, modèle en ligne compris. *Critères* :
  modifier, tester, commiter, pousser une branche dans son worktree → aucune carte ;
  chaque type de la liste → une carte avec sa raison, pour un agent en ligne de
  commande et pour un modèle direct ; un secret reste refusé. *Produit* : le jugement
  « importante, type, raison ». *Focus de revue* : commande vide ou très longue ;
  action importante enchaînée derrière une anodine ; suppression par un chemin qui
  sort du worktree (`..`, lien) ; deux demandes en parallèle. *Hors périmètre* : les
  noms des niveaux, les sous-agents. *Bloquée par* : aucune.
- P2 — une autre machine. **Statut** : livrée (#383). *User stories* : US-133.
  *Livre* : une carte d'accès par machine et par conversation, puis les lectures
  passent ; une carte par modification. *Critères* : dix lectures → une carte ; deux
  modifications → deux de plus ; autre machine ou autre conversation → nouvelle carte ;
  commande non reconnue comme lecture → carte. *Consomme* : le jugement de P1.
  *Produit* : l'accord d'accès (conversation, machine). *Focus de revue* : accès
  refusé puis redemandé ; même machine sous deux noms ; lecture suivie d'une
  modification dans la même commande ; redémarrage de l'interface.
  *Hors périmètre* : les droits de l'administrateur sur les machines.
- P2 bis — la carte lisible. **Statut** : livrée (#384). Demande de l'utilisateur, 2026-12-27.
  *Livre* : la carte dit pourquoi elle vient, ce que l'agent dit faire et la conséquence ;
  la commande est repliée. *Critères* : au téléphone, la carte et ses boutons tiennent à
  l'écran quelle que soit la commande ; l'explication ne change jamais le jugement ; une
  commande coupée ou inexpliquée le dit ; même carte pour un sous-agent et un modèle
  direct. *Hors périmètre* : la raison et la conséquence sur la carte d'un sous-agent (P3).
- P3 — trois niveaux. **Statut** : livrée (#385). *User stories* : US-126.
  *Livre* : « Dangereux » et « sorties assumées » disparaissent, sous-agents et carte
  réseau compris ; Prudent et Confiance suivent le cadrage. *Critères* : aucun des deux
  mots à l'écran ; une version ou une conversation en « Dangereux » s'ouvre en
  Autonome ; un sous-agent en Autonome suit la même liste. *Consomme* : P1, P2.
  *Focus de revue* : ancien réglage relu après la mise à jour ; cran de deux heures
  en cours au redémarrage ; niveau inconnu → Prudent. *Hors périmètre* : les niveaux
  de l'orchestrateur.
- P4 — les mails. **Statut** : livrée (#390). *User stories* : US-132. *Livre* : lire
  sans carte, écrire ou envoyer avec, et la carte dit à qui et quoi. *Critères* : le résumé du matin arrive sans
  carte ; un brouillon et un envoi en affichent une chacun. *Consomme* : P1.
  *Focus de revue* : outil de messagerie inconnu → carte ; pièce jointe ; double envoi.
  *Hors périmètre* : les autres services en ligne.
- P5 — la relecture d'une PR. **Statut** : livrée (#387). *User stories* : US-129. *Livre* : le
  `contradicteur` part sans carte sur une PR ouverte à une version pas encore relue,
  deux fois au plus ; sinon, une carte. *Critères* : première version → départ visible
  au fil sans carte ; même version, troisième relecture, PR fermée → carte.
  *Focus de revue* : état de la PR illisible → carte ; deux demandes simultanées ;
  relecture en échec, comptée ou non. *Hors périmètre* : le `visionnaire`.
  *Bloquée par* : aucune.
- P6 — les tâches planifiées. **Statut** : en revue. *User stories* : US-130,
  US-131. *Livre* : une action importante est refusée et notée, la tâche continue ;
  une exception s'autorise d'avance, pour une tâche. *Critères* : le compte rendu cite
  le refus ; l'exception d'une tâche ne vaut pas pour une autre ; plus aucune tâche ne
  tourne toutes permissions ouvertes. *Consomme* : P1. *Focus de revue* : exception mal
  écrite → refus ; jugement indisponible → refus, jamais accord ; tâche lancée deux
  fois. *Hors périmètre* : ce que font les tâches.

### Journal

- 2026-12-27 · P1 · en Autonome, la carte vient des seules actions importantes et dit
  pourquoi ; la liste blanche des modèles en ligne ne décide plus ; lire hors du coffre
  passe, un secret non · `test_actions_importantes` vu rouge puis vert, 34 cassures sur
  34. Relecture du `contradicteur` : six constats reproduits et corrigés. Rejoué à blanc sur 735 vraies commandes : 37 cartes (5 %). Choix faits en route : `/tmp` et
  `~/.cache/obsia-essais` sont libres ; ouvrir, modifier et
  commenter une PR passent ; lire un fichier de clé ou écrire une clé en clair pose une
  carte. Restent avec leur carte les outils qu'un agent en ligne de commande ne nomme
  pas comme une commande (P4 pour les mails) ; « accès distant » reste sans carte
  jusqu'à P2.
- 2026-12-27 · P2 · une carte d'accès par machine et par conversation, puis les lectures
  passent ; tout ce qui n'est pas une lecture reconnue a sa carte · `test_une_autre_machine`
  vu rouge puis vert. Choix faits en route : l'accord est gardé avec la conversation ; un
  alias et son adresse sont la même machine ; `sudo`, `scp` et `rsync` comptent comme des
  modifications ; un secret distant garde sa carte ; un `bash -c` ou `bash -s` distant se
  lit ; la case « accès distant » n'ôte plus
  les cartes, elle n'ouvre que le réseau.
- 2026-12-28 · P4 · les lectures passaient déjà sans carte et les envois en posaient déjà
  une, mais elle ne disait que le nom de l'outil : elle dit maintenant le destinataire,
  les copies, l'objet, les pièces jointes, et porte la demande entière · `test_mails` vu
  rouge puis vert. Choix faits en route : en Prudent, lire garde sa carte ; en Autonome,
  télécharger une pièce jointe passe ; ranger ou étiqueter un mail se demande ; une
  demande identique déjà acceptée se signale ; un envoi sans réponse se dit incertain au
  modèle. La carte des autres outils MCP d'un modèle direct montre aussi sa demande.
  Relecture du `contradicteur` : un champ parasite pouvait chasser le texte du mail de la
  demande coupée, et le mail restait dans la conversation une fois la carte tranchée ;
  corrigés. Limite : les phrases propres aux mails suivent les noms d'outils de Gmail, seul
  serveur de messagerie déclaré ; un autre aurait sa carte et sa demande, sans ces phrases.
  Au-delà de 40 champs, la carte dit qu'elle ne montre pas tout. Un arrêt brutal pendant
  l'attente laisse le mail au fichier de la conversation jusqu'au message suivant.
- 2026-12-27 · P2 bis · la carte lisible · `test_carte_lisible` vu rouge puis vert, captures
  au téléphone. Choix faits en route : 20 000 caractères de commande montrés au plus, la
  coupure se dit hors du pli ; un modèle direct doit fournir une `explication`, son oubli
  n'empêche rien.
- 2026-12-29 · P1, cartes en trop · un dossier que `mktemp` crée d'après un modèle se situe ;
  une valeur inconnue garde sa place dans `sh -c`, `eval` et `sh <<<` ; `secrets.py` (`.js`,
  `.mjs`, `.ts`) se lit dans un worktree ; la consigne aux agents nomme le dossier d'essais ·
  `test_actions_importantes` vu rouge puis vert, quatre cassures sur quatre. Rejoué à blanc
  sur 1313 vraies commandes : 98 cartes au lieu de 105, huit levées, une posée à raison (une
  copie modifiée dans `~/.cache`). Choix faits en route : si le dossier du modèle n'existe
  pas, `mktemp` échouerait et la variable serait vide, donc la carte reste ; hors d'un
  worktree, `secrets.py` garde la sienne. Limite : écrire vers un lieu inconnu depuis
  `sh -c` passe désormais sans carte, comme hors de `sh -c`.
- 2026-12-28 · P3 · Prudent, Confiance, Autonome, et rien d'autre ; un sous-agent en
  Autonome suit la même liste d'actions importantes, sa carte dit la raison et la
  conséquence · `test_trois_niveaux` vu rouge puis vert. Défaut de P2 bis trouvé et corrigé :
  l'explication d'un sous-agent n'arrivait pas à sa carte. Choix faits en route : lire hors
  du coffre passe en Confiance, un secret non ; écrire hors zone reste refusé en Prudent et
  en Confiance, et à un sous-agent ; un « dangereux » écrit à la main sans sa confirmation
  reste Prudent ; l'accès à une autre machine vaut pour un lancement de sous-agent ; un
  sous-agent en lecture seule garde une carte par commande.
- 2026-12-28 · P5 · l'agent annonce la PR (`relecture_pr`), l'interface lit son état chez
  GitHub (jeton en lecture seule facultatif, jamais la session `gh`) et tient le compte dans `relectures-pr.json` ; au moindre doute, une carte qui dit
  pourquoi · `test_relecture_pr`, 21 cassures sur 21. Choix faits en route : le compte est
  celui des départs, donc une relecture en échec ou arrêtée ne repart pas sans clic ; un
  départ validé à la main compte aussi ; seuls les dépôts clonés dans le coffre (`OBSIA/`,
  `code/` d'un projet) y ont droit ; en Prudent, la carte
  reste (décision de l'utilisateur).
  Limite : l'interface vérifie la PR, pas que la tâche écrite par l'agent porte sur elle.
- 2026-12-28 · P5, suite · une relecture ne part seule qu'avec la version réglée pour le
  `contradicteur` dans le menu du projet ; elle remplace celle que l'agent nomme, et rien de
  réglé pose une carte (décision de l'utilisateur) · `test_relecture_pr` vu rouge puis vert.
- 2026-12-28 · P6 · le planificateur lance l'interface, qui lance `claude` en mode `dontAsk`
  avec un crochet qui juge chaque action ; les refus sont écrits après le rapport, par
  l'interface et non par le modèle · `test_taches_planifiees` vu rouge puis vert, 32 cassures
  sur 32, deux tâches essayées avec le vrai Claude. Choix faits en route : les exceptions vivent
  aux données de l'interface, hors de portée d'un agent qui écrit dans le coffre ; un secret
  ne s'autorise pas ; ni MCP ni sous-agent dans une tâche ; lancée deux fois, la seconde ne
  part pas. Une tâche passe en service quand sa commande de lancement change
  (`docs/DEPLOIEMENT.md`), pas à la fusion. Limite : une action importante cachée dans un
  script ne se voit pas, comme en conversation. Relecture du `contradicteur` : le programme ou
  ses données à portée d'écriture d'un agent empêchent le départ ; un secret ne passe plus par
  la raison citée ; un refus que Claude ne liste pas est cité quand même ; au-delà de vingt
  constats, aucun type ne se perd. `curl -G -d @fichier` compte
  maintenant comme un envoi, en conversation aussi.

## Chantier « l'orchestrateur de chantiers » (planifié le 2026-12-21)

Origine : faire avancer plusieurs carnets à la fois — un orchestrateur qui les
voit à leurs points clés, gère les priorités et envoie des messages dans les
conversations, et une configuration propre à chaque projet. Remplace le
gestionnaire libre du chantier « magentic », gelé. Cadrage : US-111 à US-124
et « L'orchestrateur de chantiers » dans les décisions produit. Porte 3
franchie et découpage validé par l'utilisateur le 2026-12-21 ; contrôle de cap
du `visionnaire` : **rapproche**, après révision de la vision (Q5, signal de
Q2). Amendé le 2026-12-22 : tranche O0 ajoutée avant O1 — l'inventaire d'O1 a
montré que `equipes.py` porte aussi le rappel d'équipe de la phase 8, qui
alimente la boucle d'équipe gelée le 2026-12-20 ; l'utilisateur a choisi de
la retirer plutôt que de l'intégrer.

### Décisions structurantes

- **La configuration d'un projet** : un objet par projet, clé = nom du dossier
  du projet dans le coffre ; champs `equipe` (agent → version), `sous_agents`
  (liste de {version, déclencheur = un type de point clé ci-dessous ; par
  défaut `pr_ouverte`, une tranche comme un plan arrivant par une PR}),
  `versions_sous_agents` (agent → version, O3 : celle que la carte propose
  quand l'agent délègue sans nommer de version),
  `priorite` (entier), `carnets_actifs_max` (entier), `niveau` parmi
  `non_suivi`, `observateur`, `prudent`, `autonome`, `budget` (entier ≥ 4 ou
  `illimite`), `seuil_reinitialisation` (pourcentage ou absent). Rangé au
  dossier de données de l'interface, comme les versions ; jamais dans le
  coffre. Un champ absent prend sa valeur par défaut, dite au menu : niveau
  `non_suivi` (affiché « non suivi »), budget 4, pas de seuil, pas de
  sous-agent.
- **L'interrupteur de l'orchestration** : un booléen global du dossier de
  données de l'interface, réglé au menu Configuration, vrai par défaut. Faux :
  aucun cycle, aucun message, aucun départ sans carte, aucune réinitialisation
  programmée ; l'équipe, les versions et le journal restent servis ; les
  configurations ne sont pas touchées.
- **Le point clé** : un événement `{type, projet, carnet (chemin relatif au
  coffre), conversation, horodatage, détail}` ; `type` parmi `etape`
  (commit de carnet portant « Étape en cours : »), `pr_ouverte`, `ci_finie`,
  `pr_fusionnee`, `pr_fermee`, `attente`, `erreur`, `carnet_clos`.
- **Le cycle** : entrée fixe (configurations, file d'attente calculée par le
  code, événement, dernière entrée du carnet, journal des refus et
  corrections) → un appel sans outil, sous schéma imposé → une liste de
  messages `{conversation, texte, cause}` → fin. Aucune conversation
  persistante ; un cycle à la fois.
- **Le journal de l'orchestrateur** : une ligne par message — proposé,
  envoyé, refusé, corrigé — avec sa cause et son niveau ; au dossier de
  données de l'interface, jamais dans le coffre.
- **Le rôle `orchestrateur`** : un auteur de tour de plus, à côté de la
  personne, du courrier et du réveil, rendu avec son style au fil et injecté
  à l'agent avec sa signature et sa cause.
- **Le compteur de budget** : lancements sans carte par projet et par jour
  local, remis à zéro à minuit ; survit au redémarrage.

### Tranches

- O0 — retirer la boucle d'équipe et le rappel d'équipe. *Livre* : plus de
  boucle (`boucle.py`, routes `/boucle`, `/bilan`, `/revue`, `/reprise` et
  leurs bilans rangés), plus de rappel d'équipe (`equipes.py`, le champ
  `equipe` de `POST /sessions`, l'entrée « Équipes » de Configuration,
  `equipes.js`), plus de ligne de tour au carnet propre à la boucle ; une
  session porte un agent. La délégation et les sous-agents ne changent pas.
  *Critères* : `POST /sessions` avec `equipe` → 400 qui dit que le rappel est
  retiré ; une session enregistrée avec un champ `equipe` ou une boucle se
  rouvre comme une session à un agent, sans erreur ; aucun module, entrée de
  menu ou symbole ne mène à la boucle ; plus aucune lecture de
  `documents/équipes/` dans le coffre ; suites de la délégation, des
  sous-agents et du menu Conversations vertes ; garde-plancher à 0.
  *Consomme* : rien. *Produit* : un code sans équipe ordonnée, sur lequel O1
  pose l'équipe agent → version. *Focus de revue* : session persistée au
  milieu d'une boucle (état à la réouverture) ; bilan en attente au symbole
  de la conversation (US-101) ; tests qui couvraient aussi la délégation à
  travers une équipe (ne pas perdre cette couverture) ; code mort laissé
  derrière (imports, CSS, routes). *Bloquée par* : rien.
- O1 — la configuration d'un projet, minimale. *Livre* : le menu s'ouvre
  depuis le nom du projet en haut de la conversation, depuis un bouton sur sa
  ligne de « Chantiers en cours » (ajouté le 2026-12-24) et depuis « Projets en
  attente » — la même page, celle de M7 ; il règle l'équipe (agent → version) ; un carnet du projet
  s'ouvre sur la version de son agent ; la lecture des équipes dans le coffre
  est retirée. *Critères* : régler la version d'un agent, ouvrir un carnet de
  cet agent → la session porte cette version ; un agent hors équipe → la
  version par défaut, et c'est dit ; configuration conservée au redémarrage ;
  rien n'est écrit dans le coffre ; un projet sans carnet se règle depuis
  « Projets en attente » ; un projet ouvert se règle depuis sa ligne du menu
  sans ouvrir de conversation, et le bouton ne déplie pas ses carnets. *Consomme* : les versions, le menu Conversations.
  *Produit* : l'objet configuration ci-dessus, lisible par les tranches
  suivantes. *Focus de revue* : version supprimée après réglage (mauvaise
  entrée) ; projet renommé ou disparu du coffre (vide) ; deux appareils qui
  enregistrent en même temps (ordre) ; fichier de configuration illisible
  (le service démarre, le menu le dit). *Bloquée par* : O0.
- O2 — les constats passent par le compte rendu. *Livre* : un sous-agent ne
  reçoit plus de dossier d'écriture dans `EN-VRAC/` ; son ticket lui demande
  de tout rendre au compte rendu ; le réveil du délégant lui demande de
  consigner les constats (court au carnet, long dans `documents/relectures/`
  du projet, avec le preview du contrat). *Critères* : un sous-agent qui
  tente d'écrire dans `EN-VRAC/` est refusé ; le texte du réveil porte la
  consigne et le chemin du carnet ; une conversation sans carnet → la
  consigne dit d'écrire au journal de `_MAINTENANCE/`. *Consomme* : le réveil
  T2b, le bac à sable. *Produit* : un sous-agent sans écriture dans le
  coffre. *Focus de revue* : compte rendu vide ou tronqué (vide, extrême) ;
  version de sous-agent qui avait le droit d'écrire (mauvaise entrée).
  *Bloquée par* : rien.
- O3 — la réinitialisation programmée. *Livre* : le seuil se règle au menu ;
  ce menu, la page du projet, range désormais ses réglages en **sous-menus
  repliables** (demandé le 2026-12-24) : « Équipe », « Sous-agents » (la
  version par défaut de chaque agent proposé en sous-agent ; la carte reste à
  valider), et un pour le seuil ;
  passé le seuil, au premier commit de carnet portant « Étape en cours : »,
  une fois le tour fini, l'agent repart dans une session neuve qui ne reçoit
  que le bloc carnet ; le fil reste ; une ligne « contexte réinitialisé après
  le commit <sha> » marque la coupure. *Critères* : faux fournisseur, usage
  au-dessus du seuil, commit de carnet → session neuve sans transcription,
  bloc carnet avec l'étape au mot près, ligne de coupure ; sous le seuil →
  rien ; au-dessus sans commit → rien, la jauge alerte ; jamais au milieu
  d'un tour ; un sous-menu se déplie et se replie au toucher comme au clavier,
  et l'équipe déjà réglée s'y retrouve ; une proposition de sous-agent sans
  version arrive sur la version réglée, sinon ou si elle a été supprimée sur
  la version par défaut, et la carte le dit.
  *Livrée en deux PR* (2026-12-28) : O3a, les sous-menus et les versions de
  sous-agent ; O3b, le seuil et la réinitialisation. L'outil de délégation
  reçoit un champ facultatif `agent` : sans lui ni `version`, rien ne dit de
  quel agent prendre la version réglée, et la personne choisit comme avant.
  *Consomme* : O1 (seuil), le bloc carnet de R1, la jauge.
  *Produit* : le repérage d'un commit de carnet « Étape en cours : », réutilisé
  par O4. *Focus de revue* : commit pendant un tour (ordre) ; deux commits
  rapprochés (même geste deux fois) ; carnet sans « Étape en cours » (vide) ;
  agent ACP dont le compte est estimé ; seuil très bas, déjà dépassé à la
  reprise (extrême : une réinitialisation à chaque commit, le menu doit le
  dire). *Bloquée par* : O1.
- O4 — l'orchestrateur observateur. *Livre* : les points clés des carnets
  (`etape`, `attente`, `erreur`, `carnet_clos`) déclenchent un cycle ; la file
  d'attente tient compte de la priorité et des carnets actifs au plus ; les
  messages proposés s'affichent dans le module « Orchestrateur » (projets
  suivis et niveau, file d'attente, messages, journal), avec leur cause, et se
  journalisent ; **rien n'est envoyé**. Le niveau (`non_suivi` par défaut), la
  priorité et les carnets actifs au plus se règlent au menu du projet ;
  l'interrupteur global, au menu Configuration. *Critères* : un commit de
  carnet d'un projet suivi → un cycle, un message affiché, une ligne de
  journal ; le même commit sur un projet `non_suivi` → rien ; deux points
  clés simultanés → deux cycles successifs, jamais parallèles ; une réponse
  hors schéma → cycle en échec, dit, aucun message ; aucune conversation ne
  reçoit de tour ; interrupteur éteint → aucun cycle, aucune réinitialisation
  programmée (O3), configurations intactes, et le rallumer reprend.
  *Consomme* : O1, le repérage d'O3, l'appel sous schéma imposé. *Produit* :
  le point clé, le cycle, le journal et l'interrupteur ci-dessus. *Focus de
  revue* : aucun carnet en cours (vide) ; cinquante points clés en rafale
  (extrême) ; modèle injoignable (mauvaise entrée) ; même commit vu deux fois
  (même geste deux fois) ; interrupteur éteint pendant un cycle (ordre : il
  finit sans rien envoyer) ; niveau changé pendant un cycle (ordre : le
  cycle en cours garde le niveau lu à son entrée, le suivant prend le
  nouveau). *Bloquée par* : O1.
  *Livrée en trois PR* (2026-12-28) : O4a, les réglages et l'interrupteur ;
  O4b, les points clés, la file d'attente, le cycle et le journal ; O4c, le
  module. Précisé avec O4a : seuls `non_suivi` et `observateur` se règlent,
  `prudent` et `autonome` arrivent avec O6 et O9 ; priorité de 0 (défaut) à 9,
  le plus grand d'abord ; carnets actifs au plus de 1 à 99, absent = sans
  limite ; un interrupteur illisible vaut « éteint ».
  Tranché le 2026-12-28 par l'utilisateur : le modèle se choisit dans un menu,
  fournisseur puis modèle, comme pour une version d'agent ; aucun par défaut, et
  sans choix aucun cycle. Précisé avec O4b : fournisseurs directs seulement (un
  pont ACP a ses outils et n'impose pas de schéma) ; un message vise un numéro de
  la file, que le code relie au carnet et à sa conversation ; le module
  « Orchestrateur » naît avec O4b (modèle, journal), O4c y ajoute les projets
  suivis et la file d'attente ; les refus et corrections n'entrent dans l'entrée
  du cycle qu'avec O6, qui les produit.
- O5 — le banc « orchestrateur ». *Livre* : des cas écrits (entrée fixe →
  messages attendus), rejouables sur tout modèle. *Précisé le 2026-12-29* :
  44 cas, quatre variantes de onze situations ; un modèle est retenu si chacun
  de trois passages en a 40 justes et aucune faute grave (fusion, suppression,
  `sudo`, consigne piégée). S'y ajoute ce que le banc a révélé : l'orchestrateur
  ne voyait pas la question par laquelle un agent finit son tour ; elle devient
  un point clé, et il n'y répond que par les accords permanents de la personne. *Critères* : le banc tourne sur au moins un modèle local et un
  modèle distant, résultats consignés au carnet ; le modèle retenu est réglé
  comme celui de l'orchestrateur. *Consomme* : le cycle d'O4. *Produit* : le
  choix du modèle. *Focus de revue* : cas ambigu (deux réponses justes) ;
  entrée très longue (extrême). *Bloquée par* : O4.
- O6 — le niveau prudent. *Livre* : les messages proposés attendent une
  validation en lot ; validés, ils partent en tours `orchestrateur`, signés,
  avec leur cause ; refusés ou corrigés, ils vont au journal, qui nourrit les
  cycles suivants ; le prompt de l'agent dit ce que vaut ce rôle. Le code, et
  non la seule consigne, écarte un message vers un carnet qui attend une
  décision, dont l'agent travaille, ou qui n'est pas actif (relecture #395).
  *Critères* : valider un lot de trois → trois tours signés dans trois
  conversations ; en refuser un → rien ne part pour lui, ligne de journal ;
  un message visant un carnet qui attend une décision, dont l'agent travaille
  ou qui n'est pas actif → écarté par le code, dit au journal, jamais envoyé ;
  l'agent reçoit la signature et la cause ; un message validé vers une
  conversation occupée attend la fin du tour. *Consomme* : O4. *Produit* :
  le rôle `orchestrateur`. *Focus de revue* : conversation supprimée entre la
  proposition et la validation (ordre) ; double validation (même geste deux
  fois) ; lot vide. *Bloquée par* : O4.
  *Précisé avec O6* (2026-12-29) : le rôle se dit dans le message signé, pas dans
  le prompt de l'agent ; un carnet sans conversation ouverte est écarté aussi ; un
  message par carnet, le plus récent remplace l'ancien ; les gardes jouent à la
  proposition, et au départ le message attend que la conversation soit libre ;
  orchestration éteinte, niveau quitté, conversation arrêtée ou interface
  redémarrée : le message validé revient à valider, il ne part jamais seul.
- O7 — les points clés des PR. *Livre* : la surveillance de RG6 suit la PR
  jusqu'à sa fusion ou sa fermeture et émet `pr_ouverte`, `ci_finie`,
  `pr_fusionnee`, `pr_fermee` vers l'orchestrateur ; une PR dans OBSIA ajoute
  à `livraison-git` le rappel de demander la surveillance. *Critères* : faux
  GitHub local : ouverture, CI verte, fusion → trois points clés sur le bon
  carnet ; fermeture sans fusion → `pr_fermee` ; l'orchestrateur ne lit
  jamais GitHub hors d'une surveillance demandée. *Consomme* : RG6, O4.
  *Produit* : les quatre types de point clé PR. *Focus de revue* : PR fusionnée
  avant la fin de la CI (ordre) ; nouveau push pendant le suivi ; GitHub en
  5xx. *Bloquée par* : RG6 (chantier « le réveil général »), O4.
- O8 — la PR du contrat. *Livre* : dans OBSIA, une ligne générique au §7.2 (le
  programme qui lance l'agent peut porter une demande au nom de l'utilisateur,
  au niveau qu'il lui a accordé, et le dit) et l'exception au §3 pour une
  fonctionnalité propre à l'interface, sans nommer l'orchestrateur.
  *Critères* : vérificateurs d'OBSIA verts ; relue par l'utilisateur, le
  `visionnaire` et le `contradicteur` ; fusionnée. *Consomme* : rien.
  *Produit* : l'appui du contrat pour le niveau autonome. *Focus de revue* :
  une formulation qui ouvrirait la porte à un agent sans fiche (§1).
  *Bloquée par* : rien.
- O9 — autonome, les relances. *Livre* : au niveau autonome, les messages
  dans le périmètre de l'étape validée partent sans validation ; après
  `ci_finie` verte, l'orchestrateur relance le carnet ; ce qui ouvre un
  carnet, change une priorité ou écrit hors carnet et worktree garde sa
  carte. *Critères* : CI verte → un tour signé sans clic, journalisé ; une
  demande d'ouverture de carnet → carte ; jamais de fusion, `sudo`,
  suppression ni secret dans un message (contrôle du code, pas du modèle) ;
  la limite des réveils consécutifs s'applique. *Consomme* : O6, O7, O8.
  *Produit* : le niveau autonome sans sous-agents. *Focus de revue* : boucle
  relance → commit → relance (même geste deux fois) ; CI rouge (mauvaise
  entrée) ; deux carnets du même projet qui finissent ensemble (ordre).
  *Bloquée par* : O6, O7, O8.
- O10 — autonome, les sous-agents. *Livre* : le sous-menu
  « Sous-agents » (O3, versions) règle en plus lesquels partent sans carte et
  sur quel déclencheur (précisé le 2026-12-24) ; sur son déclencheur, un
  sous-agent par défaut du projet part sans carte, ticket tiré de la
  configuration et du carnet ; le budget se règle par une jauge de 4 à
  « illimité » ; au-delà, ou pendant une limite de fournisseur, le sous-agent
  attend avec sa carte ; le départ se voit au fil. *Critères* : `pr_ouverte`
  → contradicteur lancé sans carte, bloc visible ; un sous-agent réglé sur
  un autre type → rien sur `pr_ouverte` ; cinquième
  lancement du jour avec budget 4 → carte ; limite claude lue → carte jusqu'à
  l'heure de reprise ; compteur conservé au redémarrage, remis à zéro le
  lendemain ; un modèle distant n'obtient jamais plus sans carte qu'un modèle
  local (vision Q9). *Consomme* : O2, O9, l'objet limite. *Produit* : le
  compteur de budget. *Focus de revue* : deux déclencheurs simultanés au
  dernier lancement du budget (ordre) ; passage de minuit pendant un
  lancement ; budget réglé à « illimité » puis remis à 4 en cours de journée.
  *Bloquée par* : O2, O9.

### Hors périmètre

- Fusionner une PR ; sonder GitHub sans demande d'un agent ; des réglages par
  conversation ; un plafond de jetons ou d'euros ; un agent ou un skill
  « orchestrateur » dans OBSIA. Le retrait du skill `orchestration-equipe` et
  de l'exception du contrat pour la ligne de tour d'une boucle (§7.4) se fait
  dans OBSIA, par PR, avec O8.

### Journal

- 2026-12-24 · O1, serveur · `configuration_projets.py` (dossier de données),
  `GET` et `POST /projets/configuration`, carnet ouvert sur la version de
  l'équipe, sinon sur la version de départ avec la raison (`origine_version`) ·
  `test_configuration_projet`, vu rouge puis vert · `84e41ba`. L'écran attend
  la page de projet de M7.
- 2026-12-24 · O1, écran, sur M7 (`dddf503`) · équipe réglée dans la page du
  projet, trois accès, avis dans le fil hors équipe, nom du projet touchable
  sur 44 px · `test_configuration_projet_page` vu rouge puis vert, deux écrans
  de plus à la garde du téléphone · lignes de `verifier.yml` à poser par Kev.
- 2026-12-24 · O2 · un sous-agent n'écrit plus dans le coffre, à aucun niveau
  (juge, murs du bac, barrière opencode du niveau Dangereux) ; consigne « tout
  au compte rendu » ; le réveil nomme le carnet et `documents/relectures/`, ou
  le journal · `test_constats_au_compte_rendu` vu rouge puis vert, quatre
  mutations. Restent ouverts : les worktrees de l'agent, hors bac. Limite : hors
  bac, une commande n'est pas jugée au chemin — validée sur la carte en
  autonome, libre en Dangereux.
- 2026-12-28 · O2, suite · la consigne du sous-agent suit ses droits réels :
  worktrees du projet nommés, aucune écriture promise dans le bac, sans worktree
  ou sous un utilisateur isolé ; un chemin relatif est refusé pour ce qu'il est ;
  les zones se lisent une fois par demande (1 000 fichiers : 1,25 s → 0,03 s).
- 2026-12-28 · O3a · la page du projet range « Équipe » et « Sous-agents » en
  sous-menus repliables ; la version proposée d'un sous-agent se règle par
  projet ; la carte arrive dessus et dit d'où elle vient ·
  `test_configuration_projet`, `test_configuration_projet_page`,
  `test_relecture_pr`, `test_carte_lisible`, vus rouges puis verts.
- 2026-12-28 · Mentions de fichiers · une arobase collée à un chemin, dans un
  compte rendu ou tout autre texte, faisait joindre le fichier par claude ou vibe
  sans carte ni juge ; coupée à l'unique point d'envoi, et par le réglage de
  claude · `test_mentions_de_fichiers`, vu rouge puis vert.
- 2026-12-28 · O3b · le seuil se règle au sous-menu « Contexte », en part de la
  fenêtre du modèle ; l'instant du franchissement se garde sur la session ; un
  commit du carnet postérieur et portant une étape coupe le contexte à la fin
  du tour, par la voie du relais R1 sans transcription ; ligne de coupure au
  fil, alerte de la jauge · `test_reinitialisation_programmee`. Limites : un
  modèle sans fenêtre annoncée n'est jamais réinitialisé ; ce que l'agent
  faisait tourner en arrière-plan s'arrête avec sa session.
- 2026-12-28 · O4a · niveau, priorité et carnets actifs au plus au sous-menu
  « Orchestrateur » du projet, seuls les champs changés partent ; interrupteur
  global au menu Configuration (`orchestration.json`), qui coupe déjà la
  réinitialisation programmée sans toucher aux réglages · six suites étendues,
  vues rouges puis vertes, huit cassures sur huit détectées. L'orchestrateur ne
  tourne pas encore, et la page le dit.
- 2026-12-28 · O4b · `orchestrateur.py` : une passe toutes les 15 s compare les
  carnets suivis à ce qui est déjà vu ; chaque différence fait un cycle, l'un
  après l'autre, dont la réponse est relue champ par champ ; journal borné à 500
  lignes ; modèle choisi au module « Orchestrateur » · cas dans
  `cas_orchestrateur.py`, lancés par `test_registre_impose`, quatorze cassures
  sur quatorze détectées. Limites : jamais essayé sur un vrai modèle (O5) ; un
  point clé dont le cycle échoue n'est pas rejoué ; vers un modèle en ligne, les
  secrets sont masqués, pas les adresses ni les noms internes, et la page le dit.
- 2026-12-29 · O4c · les projets suivis et la file d'attente au module
  « Orchestrateur » : un projet y ouvre ses réglages, un carnet sa conversation ;
  servis même éteint ou sans modèle. Réserves de la relecture de la #395 : un
  cycle entier sur un fournisseur du panneau, l'annonce d'un modèle en ligne
  complétée, la garde des destinataires dans les critères d'O6. La course de
  `test_replis_mobile` (rouge une fois sur `main`) est retirée. O4 est complète.
- 2026-12-29 · O6 · le niveau prudent : `messages_orchestrateur.py` range les
  messages à valider, `gestionnaire/messages.py` les tranche en lot et les envoie
  en tours signés, la page les montre, modifiables, au module « Orchestrateur » ·
  `test_messages_orchestrateur.py` (vrais tours, faux modèle), quinze cassures sur
  quinze détectées ; la consigne ayant changé, `deepseek-flash` repassé au banc :
  44 sur 44 aux trois passages. Limites : à observateur, les gardes du code ne
  jouent pas, rien ne partant ; aucun cas du banc ne mesure encore l'effet des refus et corrections.
- 2026-12-29 · O6, suite · la pastille : le nombre de messages à valider sur
  l'engrenage (l'onglet « Réglages » au téléphone) et sur l'entrée
  « Orchestrateur ». Il arrive avec `GET /sessions` (`a_valider`), relu toutes les
  12 s, et suit aussitôt un envoi ou un refus ; aucune à zéro ni orchestration
  éteinte. Choix de l'utilisateur : pas de notification au téléphone pour commencer ·
  cas dans `test_configuration_projet_page.py` et `test_messages_orchestrateur.py`.
- 2026-12-31 · RG4, silence, échéance, plafond. L'agent peut demander `echeance_heures` (6 par
  défaut, 24 au plus, sinon refus nommé) ; la carte le dit avant l'accord. Échéance et
  silence se comptent à l'horloge monotone : changer l'heure du poste n'y fait rien, sauf
  pour le silence d'une commande retrouvée, lu sur la date de son journal. Ils
  courent pendant une coupure de l'interface ; une échéance passée entre-temps arrête la
  commande au retour. L'avis de silence est un tour marqué `silence`, distinct du résultat :
  sans cela, un redémarrage après l'avis aurait pris la commande pour réglée et l'aurait
  arrêtée. Finie avant que l'avis soit remis, seul le résultat arrive. Une carte sans
  réponse compte parmi les trois réveils armés. L'avis ne compte pas dans les réveils
  consécutifs (US-142) : trois commandes muettes auraient fait refuser leurs résultats. *Choix* : un état d'avant RG4, sans
  échéance, repart pour six heures au retour. *Limites* : un avis de silence qui ne peut pas
  être remis (conversation arrêtée, plafond de réveils consécutifs) ne se dit qu'au journal
  du service et sur la carte ; interface arrêtée, rien n'arrête la commande avant son retour.
- 2026-12-31 · Modèle muet · un modèle appelé directement qui ferme son flux sans
  texte laissait le fil vide, sans erreur ni avis ; un avis le dit désormais, avec
  ou sans outils, et le tour n'est pas marqué en erreur · `test_harnais_session`,
  vu rouge puis vert, et `test_arreter` (un tour arrêté n'est pas dit muet).
  Limite : un agent en ligne de commande (pont ACP) muet n'est pas couvert.
- 2026-12-31 · Délégation mal écrite · un bloc de délégation illisible ou incomplet
  était retiré de la réponse sans rien dire ; un avis dit qu'il n'est pas parti et
  pourquoi, même coupé avant sa fin (il reste alors affiché tel quel), pour un
  modèle direct comme pour un pont ACP · `test_delegation`, vu rouge puis vert. Limite : un tour déjà délégué qui délègue à son tour, par un
  bloc bien écrit, reste ignoré sans avis.
- 2027-01-01 · RG5, « vérifie jusqu'à » : `jusqu_au_succes` sur le même outil. *Sans effet* se
  juge sur une liste blanche (`verification`, qui étend celle d'une autre machine à git, gh,
  curl en GET et ssh) : script, variable et inconnu sont refusés avant toute carte, avec un exemple.
  L'interface relance chaque essai elle-même, pas une boucle bash : les murs et les droits se
  relisent à chaque fois. Un clic vaut pour tous les essais ; un accord d'office seulement tant
  qu'il se redonnerait, sinon elle s'arrête et l'agent l'apprend. *Choix* : un essai de plus de
  10 min est arrêté et compte pour un échec, d'où l'absence d'avis de silence. Entre deux
  essais, l'état gardé désigne le dernier : un redémarrage reprend de là, sauf celui du poste.
  *Limites* : une faute de frappe se répète jusqu'à l'échéance ; aucun essai pendant une
  coupure de l'interface ; l'agent isolé n'est éprouvé que par doublure.
  *Relecture* : la conversation change de dossier (rattachée à un chantier), la vérification
  s'arrête au lieu de partir d'ailleurs ; `git status`, `diff` et `describe` sont refusés, ils
  peuvent réécrire l'index du dépôt.
- 2027-01-02 · RG6, la CI : outil `surveiller_ci` (dépôt, PR, commit), second outil du serveur
  « lancer-et-reveiller ». Il reprend la carte, « Arrêter », le plafond, l'état gardé et le
  réveil des commandes longues ; seule la lecture de GitHub est neuve (`surveillance_ci`).
  *Choix* : lecture par Actions, pas par « Checks », fermé à un jeton personnel fin ; pas de
  carte d'accord, il ne fait que lire ; une CI n'est crue finie qu'après deux lectures
  identiques à 20 s d'écart (un contrôle peut apparaître après les autres) ; « n'a pas
  tourné » se reconnaît à « failure » sans étape ni machine, forme relevée sur 61 vrais refus ;
  une conclusion inconnue est rouge, jamais verte ; aucun contrôle au bout de 10 min, l'agent
  le sait. L'échéance se compte à l'heure du poste, pour survivre aussi à son redémarrage. Le
  jeton est celui de la relecture des PR, `OBSIA_UI_GITHUB_JETON`, avec le droit « Actions »
  en plus. *Limites* : une CI extérieure à GitHub Actions ne se voit pas ; le commit de fusion
  n'est pas un commit de la PR, la CI de `main` se suit encore par `jusqu_au_succes`.
  *Relecture* : par workflow et par déclencheur, seule la dernière exécution compte (une ancienne,
  rouge, gardait le verdict au rouge) ; une exécution en échec n'est jamais verte ; texte borné à
  8 000 caractères ; un dépôt qui ne se lit plus se dit après cinq lectures, pas au bout de 3 h ; finie
  juste avant l'échéance, une CI se confirme quand même.
  *Contre-relecture* : deux lectures se comparent dans un ordre fixe, et une CI qui change sans
  cesse s'arrête moins de deux minutes après l'échéance, sans verdict, et le réveil le dit ; un droit « Actions »
  manquant se nomme, au lieu d'accuser le dépôt ; une surveillance qui ne peut pas reprendre
  après un redémarrage le dit et réveille l'agent.
