# Plan — obsia-link

> Cadrage source : docs/CADRAGE.md

## Décisions structurantes

- **Identité de session** : chaque session porte un identifiant unique. Un flux d'événements par session (SSE) pour l'état en direct ; un point pour lancer une tâche ; un point pour répondre à une action en attente. Les sessions coexistent, indexées par cet identifiant — jamais un état global unique.
- **Schéma** : une *Session* (identifiant, agent, fournisseur/modèle, liste ordonnée de *Tours*, action en attente éventuelle). Un *Tour* (instruction, raisonnement optionnel, réponse, horodatage).
- **Objets métier** : Session, Tour, Action en attente, Agent (référence vers le coffre), Fournisseur/Modèle.
- **Authentification** : un jeton exigé sur chaque requête, écoute réseau locale par défaut, liste d'adresses autorisées en option. Appairage du téléphone par QR code (adresse + jeton), plutôt qu'une saisie manuelle.
- **Accès au coffre** : un chemin configuré vers la racine du coffre parent, lu au démarrage. Agents chargés depuis `IA/agents/*.md` (frontmatter pour la liste, corps pour le prompt de base). Skills chargés à la demande via un appel d'outil du modèle, jamais tous d'un coup — le chargement paresseux du coffre, reproduit ici.
- **Écriture dans le coffre** : toute action proposée par un modèle est vérifiée **côté serveur**, jamais fait confiance au modèle seul, contre les zones autorisées par le §2 du contrat (`brouillon/`, `mémoire/<agent>/`). Cette vérification est **attachée à la session**, jamais à l'agent partagé entre sessions — le scénario exact de la fuite de droits déjà rencontrée dans un projet précédent (AIo) ne doit pas se reproduire ici.
- **Frontières tierces** : Ollama en HTTP local (port 11434) pour le premier fournisseur. Tout fournisseur API additionnel lit sa clé depuis une variable d'environnement, jamais depuis le dépôt.

---

## Phase 1 — Le noyau : sessions multiples, un agent, un modèle local, suivies et validables à distance

**User stories** : US-1 (partiel — un seul fournisseur), US-2, US-3, US-4, US-5, US-6, US-7, US-8, US-11

### Ce qu'on livre
Démarrer une ou plusieurs sessions avec l'agent `assistant` sur un modèle Ollama local. Chaque session affiche sa tâche en cours : raisonnement replié par défaut, réponse, action en attente à valider ou refuser. Un sélecteur liste les sessions actives et permet d'y basculer. Le téléphone rejoint une session par un code QR (adresse + jeton). L'état de chaque session survit à la fermeture et à la réouverture de l'interface, sur n'importe quel appareil.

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

- **1a** ([#1](https://github.com/kevines-ods/obsia-link/pull/1)) — une session, l'agent `assistant`, Ollama réel, l'état (raisonnement + réponse) suivi en SSE depuis un second appareil, persistant à la fermeture.
- **1b** ([#2](https://github.com/kevines-ods/obsia-link/pull/2)) — action en attente proposée par l'agent, vérifiée **côté serveur** contre les zones du §2, les droits attachés à la session (jamais à l'agent partagé — la fuite précise d'AIo). Vérifié en rejouant directement ce scénario avec deux sessions concurrentes.
- **1c** — sélecteur de sessions multiples, appairage par QR code (exception documentée à « aucune dépendance », `segno` — docs/STACK.md), état vide, interface fonctionnelle selon `docs/DESIGN.md`. Vérifié par un vrai parcours en navigateur (Chromium headless), pas seulement par l'API.

**Phase 1 complète.**

La Phase 1 n'est cochée ci-dessus qu'une fois les trois livrées.

---

## Phase 2 — Un second fournisseur, pour prouver que le choix n'est pas câblé en dur sur Ollama

**User stories** : US-1 (complet)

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

**User stories** : US-9

### Ce qu'on livre
La possibilité de consulter, dans l'ordre, les tours précédents d'une même session — utile aux tâches longues (une construction menée par le bâtisseur, un dépannage à plusieurs étapes). Le modèle de données existe déjà depuis la Phase 1 ; cette phase n'ajoute que l'écran.

### Critères d'acceptation
- [x] Une session ayant plusieurs tours les affiche tous, dans l'ordre, chacun avec son propre repli de raisonnement.
- [x] Une session à un seul tour se comporte exactement comme en Phase 1 — rien ne régresse pour l'usage courant (recherche, note, admin courte).

### Bloquée par
Phase 1.

### Livrée

Uniquement l'écran, comme prévu : `rendreTour()` extrait le rendu d'un tour, `rendreTache()` boucle sur tous les tours de la session au lieu de n'afficher que le dernier. Chaque action (valider/refuser) cible désormais explicitement son tour (`{"tour": index}`), déjà supporté côté serveur depuis la tranche 1b. Vérifié par `tests/test_phase3_fil_des_tours.py` (deux tours indépendants, chacun sa propre action, valider l'un n'affecte pas l'autre, le fil complet survit à un redémarrage) et par un vrai parcours en navigateur : déplier le raisonnement du premier tour ne déplie pas celui du second.

---

## Phase 4 — Délégation entre agents du coffre, sur des modèles différents

**User stories** : US-10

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

**Le plan est complet — les quatre phases sont livrées.**
