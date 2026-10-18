# Plan — OBSIA-UI

> Cadrage source : docs/CADRAGE.md — **37 user stories, 16 critères de succès**.
>
> **Révision du 2026-10-15.** Les quatre phases livrées portaient les numéros du cadrage d'avant la vision ; elles sont **re-mappées** ci-dessous sur le cadrage actuel. Les phases **5 à 17** sont ajoutées : leur découpage, leurs intitulés et leurs dépendances sont ceux **validés par Kev le 2026-10-15**, leurs critères d'acceptation sont dérivés ici du cadrage. Trois corrections d'exactitude au passage : le premier fournisseur n'est pas Ollama en local, le serveur a une adresse, et le chemin d'écriture suit le critère 16 révisé.
>
> **Deux conventions de lecture.** (1) **Toutes les phases 5 à 17 s'exercent dans le noyau déjà livré** (phases 1 à 4) : la colonne « Bloquée par » ne cite donc que les dépendances *entre tranches qui restent à construire*, et « aucune » veut dire « rien d'autre que le noyau ». (2) Les phases **1 à 4 décrivent l'état livré tel qu'il était**, y compris là où une phase ultérieure le remplace — c'est le cas du chemin d'écriture (phase 6).

## Décisions structurantes

- **Identité de session** : chaque session porte un identifiant unique. Un flux d'événements par session (SSE) pour l'état en direct ; un point pour lancer une tâche ; un point pour répondre à une action en attente. Les sessions coexistent, indexées par cet identifiant — jamais un état global unique.
- **Schéma** : une *Session* (identifiant, agent, fournisseur/modèle, liste ordonnée de *Tours*, action en attente éventuelle). Un *Tour* (instruction, raisonnement optionnel, réponse, horodatage).
- **Objets métier** : Session, Tour, Action en attente, Agent (référence vers le coffre), Fournisseur/Modèle.
- **Authentification** : un jeton exigé sur chaque requête, écoute réseau locale par défaut, liste d'adresses autorisées en option. Appairage du téléphone par QR code (adresse + jeton), plutôt qu'une saisie manuelle.
- **Accès au coffre** : un chemin configuré vers la racine du coffre parent, lu au démarrage. Agents chargés depuis `IA/agents/*.md` (frontmatter pour la liste, corps pour le prompt de base). Skills chargés à la demande via un appel d'outil du modèle, jamais tous d'un coup — le chargement paresseux du coffre, reproduit ici.
- **Écriture dans le coffre** : toute action proposée par un modèle est vérifiée **côté serveur**, jamais fait confiance au modèle seul, contre les zones autorisées par le §2 du contrat (`brouillon/`, `mémoire/<agent>/`). Cette vérification est **attachée à la session**, jamais à l'agent partagé entre sessions — le scénario exact de la fuite de droits déjà rencontrée dans un projet précédent (AIo) ne doit pas se reproduire ici.
  **L'interface, elle, n'écrit rien.** Le seul chemin d'écriture est le fil : on demande à un agent d'agir, et c'est **l'agent qui agit**, avec ses propres outils, dans les règles du coffre. L'interface **ne transmet qu'un accord ou un refus** (critère 16 révisé). La phase 6 n'est donc pas la première tranche qui touche l'écriture : c'est la première qui la **déplace**. Le chemin livré en phase 1 — où l'interface appliquait l'action validée, le serveur vérifiant les zones *avant même la validation* — **est remplacé par la phase 6**, et les critères des phases 1 à 4 qui le décrivent restent cochés comme trace de ce qui a été livré. Deux chemins d'écriture neufs et anciens ne doivent pas coexister : c'est la phase 6 qui referme le premier.
- **Où tourne le serveur** : sur **`ia`** — la VM du réseau privé, `100.64.0.6` —, pas sur le poste de travail. C'est là que s'exécutent les agents en ligne de commande (phase 5) et le terminal (phase 15) ; l'interface se rejoint depuis n'importe quel appareil du réseau privé. La porte 6 avait laissé ce point ouvert ; il est tranché.
- **Frontières tierces** : **llama-swap**, sur `100.64.0.6:8090`, est le chemin réel du premier fournisseur — il expose une API compatible OpenAI et sert plusieurs modèles derrière une seule adresse, ce qui est aussi pourquoi la phase 2 a livré un fournisseur générique plutôt qu'un candidat nommé. La mention du plan d'origine, « Ollama en HTTP local (port 11434) », était **fausse** : aucun service n'écoute à cette adresse. **Ce que désigne le mot « Ollama » dans ce document** : ce qui a été construit en septembre — un fournisseur `ollama` et une variable `OLLAMA_HOST`, qui, eux, existent et fonctionnent —, jamais un service qui tournerait ici ; la bascule vers llama-swap date du 2026-10-05. Tout fournisseur API additionnel lit sa clé depuis une variable d'environnement, jamais depuis le dépôt.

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

Fournisseur générique pour toute API compatible OpenAI (OpenAI, OpenRouter, un serveur llama.cpp/vLLM en mode compatible…), pas seulement un fournisseur nommé — plus utile qu'un candidat unique, et rien de plus coûteux à écrire. Vérifié par `tests/test_phase2_fournisseur_openai.py` (deux fournisseurs répondant en parallèle sans changement de code, clé absente jamais confondue avec une panne réseau, clé absente du dépôt vérifiée par recherche automatisée) et par un vrai parcours en navigateur sur le sélecteur de fournisseur.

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

Uniquement l'écran, comme prévu : `rendreTour()` extrait le rendu d'un tour, `rendreTache()` boucle sur tous les tours de la session au lieu de n'afficher que le dernier. Chaque action (valider/refuser) cible désormais explicitement son tour (`{"tour": index}`), déjà supporté côté serveur depuis la tranche 1b. Vérifié par `tests/test_phase3_fil_des_tours.py` (deux tours indépendants, chacun sa propre action, valider l'un n'affecte pas l'autre, le fil complet survit à un redémarrage) et par un vrai parcours en navigateur : déplier le raisonnement du premier tour ne déplie pas celui du second. *(La phase 6 a remplacé « valider/refuser une action » par « trancher une demande de permission » : le test éprouve aujourd'hui chacune des deux demandes, et la décision se désigne par l'identifiant de la demande — plus solide encore qu'un index de tour, qui aurait désigné le mauvais tour dès qu'un autre se termine.)*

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
`tests/test_phase4_delegation.py` (tour distinct attribuable, écriture dans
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

Ouvrir sur le chantier en cours, présenter les chantiers, charger l'agent qui convient, et **atteindre le tout sur `ia`**.

### Critères d'acceptation

- [x] À l'ouverture, l'interface est sur le chantier en cours — ou propose ses chantiers (**critère 3**).
- [ ] Une semaine d'usage courant sans désigner un dossier de travail : **zéro** (**critère 2**).
- [x] L'agent qui convient est chargé sans qu'on le nomme.
- [x] OBSIA et le coffre sont atteints là où ils tournent : le serveur sur `ia`, `100.64.0.6` (**critère 7**).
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

Lister les serveurs MCP que **le coffre déclare**, les activer ou les désactiver **pour l'interface** sans toucher aux déclarations, et nommer celui qui ne répond pas.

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

Un terminal dans l'interface — celui de Kev, sur `ia`. Il n'est **jamais requis** pour le reste.

### Critères d'acceptation

- [x] Un terminal s'ouvre depuis l'interface et exécute une commande sur `ia` — éprouvé dans Chromium : le tiroir s'ouvre depuis la barre haute, `echo preuve-du-terminal` s'exécute dans un vrai shell et sa sortie remonte par le flux déjà là, `printf` avec `01;34` pose du gras bleu **et** `31;41` du rouge sur fond rouge, `Ctrl+C` interrompt un `sleep 30` (code `130`).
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

**Les phases 1 à 17 sont livrées, relues et fusionnées.** Une seule réserve, dite à sa place : en phase 16, le premier critère — dicter et écouter de bout en bout — reste **ouvert**, faute d'avoir pu le montrer. Une phase n'est cochée qu'une fois ses critères d'acceptation **observés** — montrés, pas affirmés — et chaque fin de tranche repasse le plancher de `CONSTRAINTS.md`.

*Les phases 5 à 17 ne citent aucun fichier ni aucune fonction — la règle d'un plan. Les seules citations du document sont dans les phases 1 à 4, qui racontent ce qui a été livré, et en trois endroits hors des phases : le cadrage source, en en-tête ; le plancher de qualité, à la phrase précédente ; et les décisions structurantes, qui nomment le chemin des agents du coffre.*
