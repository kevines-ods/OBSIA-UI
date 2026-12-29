# Design — OBSIA-UI

Système visuel de l'interface OBSIA-UI. Il réécrit la note précédente (2026-09-12,
écrite pour `obsia-link`, l'ancien nom du projet, « une tâche à la fois ») : la **peau ne bouge pas** — mêmes
trois polices, même fond `#0B0E14`, même accent — mais le propos change. L'interface
n'est plus un *tableau de bord technique*, c'est un **poste de travail** : un chantier,
des agents, un fil qu'on relit.

Aperçu vivant : `docs/design-preview.html` (et ses captures dans `docs/design/`).

---

> **Note du 2026-10-21** — le mode simple décrit plus bas (§9 et mentions éparses) est **supprimé** depuis la phase 20 ; voir l'avertissement en tête du §9.

> **Note du 2026-10-21 (phase 20, tranche B)** — la coque **fixe** décrite en §4 (largeurs 196/216 px) et §6 (trois zones) est **remplacée** par la disposition modulaire : des colonnes de largeurs toutes faites portent des **modules** (défaut : les conversations à gauche, le fil sur le reste) ; un module non placé s'ouvre en **tiroir temporaire** depuis Configuration. Voir les avertissements en tête des §4, §6 et §7.

> **Note du 2026-12-08** — l'interface est **pensée d'abord pour le téléphone** : une seule application, un seul code, **deux mises en page** selon la largeur (§1 bis). La disposition modulaire du bureau (§4, §6) reste celle de 900 px et plus. Le pari du §16.5 (le cadre au survol) est **rouvert** pour le doigt.

## 1. Direction

> Sobre et dense, sans spectacle : l'interface montre l'état du travail, elle ne se
> montre pas.

Ce que ça engage, et que chaque décision ci-dessous doit servir :

1. **Un seul accent** — il ne marque que ce sur quoi on peut agir. Jamais de couleur
   pour décorer, jamais pour distinguer un agent.
2. **Des filets, pas des cartes** — la page ressemble à un registre tenu à la main :
   fond profond, séparations franches, rien d'empilé.
3. **Le texte porte le contenu** — pas d'icône là où un mot suffit, pas d'illustration
   qui remplace une phrase. **Exceptions tranchées**, et elles seules : un geste
   universel dont l'icône est plus lisible que le mot dans une barre étroite — ↻
   (recharger, phase 14), ✎ (renommer, phase 18) et l'engrenage de Configuration
   (US-79, phase 27, demandé par l'utilisateur). Chacune porte un nom accessible
   et une infobulle ; toute nouvelle icône seule s'ajoute ici, avec sa raison.
   *Ajout du 2026-12-08 (§1 bis)* : les icônes de la **barre d'onglets du
   téléphone**. Elles ne sont jamais seules : chacune est **suivie de son mot**,
   parce qu'au pouce, sur trois cibles, la forme se repère avant la lecture.
4. **Rien ne bouge pour le plaisir** — un mouvement dit qu'il s'est passé quelque
   chose, ou il n'existe pas.

---

## 1 bis. Le téléphone d'abord — une application, deux mises en page

> **Décidé le 2026-12-08.** L'utilisateur travaille avec OBSIA-UI **surtout depuis son
> téléphone**. Jusqu'ici, le téléphone recevait la mise en page du bureau, rétrécie :
> des colonnes qui disparaissent, des boutons qui se cachent, un menu de réglages
> resserré. Désormais, le téléphone est **le cas de départ**, et le bureau un cas élargi.

### Ce qui est décidé

- **Une seule application, un seul code.** Le serveur, la lecture du coffre, les
  agents, les sessions et les permissions sont les mêmes partout. Seule la
  **présentation** change, selon la largeur de la fenêtre. Il n'y a **pas** d'application
  mobile séparée, ni native ni web : elle doublerait chaque fonction, et l'une des deux
  prendrait du retard.
- **Deux mises en page, un seuil : 900 px** (celui que le §6 emploie déjà).
  - **900 px et plus** : la disposition modulaire du §4 et du §6, **inchangée** — colonnes,
    modules, tiroir en troisième colonne. Seul l'**ordre des entrées** de Configuration
    suit le tri du point 4 ci-dessous.
  - **Moins de 900 px** : la **coque du téléphone**, décrite ci-dessous. Ce n'est pas la
    coque du bureau à laquelle on aurait retiré des morceaux : c'est une coque à part, qui
    affiche **les mêmes modules**.
- **Rien n'est réservé à une seule taille.** Tout ce que le bureau permet, le téléphone
  le permet aussi, au plus à un écran de distance. Aucun bouton ne disparaît sans qu'un
  autre chemin, visible, le remplace.

### La coque du téléphone (< 900 px)

1. **Une barre d'onglets en bas**, toujours visible hors saisie, avec **trois entrées** :
   **Fil** (la conversation ouverte), **Conversations** (les sessions **et** les chantiers
   en cours, une seule liste), **Réglages**. Chaque entrée est une icône suivie de son mot
   (§1, point 3). L'onglet actif porte l'accent, et suit l'écran réellement ouvert : un
   chantier ou un carnet ouverts depuis la liste allument Conversations. Le bas de l'écran
   est la zone du pouce : c'est là que vont les gestes de tous les jours, et non dans les
   coins du haut. Elle **remplace** ☰ et l'engrenage de la barre du haut, et le **titre**
   de la barre du haut ouvre la liste des conversations d'un toucher. *Tranché le
   2026-12-08 : pas d'onglet Chantiers — il doublait la liste des conversations, ce que la
   décision du 2026-10-20 avait déjà retiré de la barre du haut.* Toucher **Réglages**
   alors qu'un réglage est ouvert ramène à la liste, comme l'onglet courant de toute
   application.
2. **Un écran à la fois, plein format.** Conversations, Chantiers et chaque réglage
   ouvrent un **écran entier**, avec un en-tête qui le nomme et un retour **à gauche**.
   Le geste « retour » du téléphone y ramène aussi. Le fil reste là où on l'a laissé.
3. **Le fil occupe toute la largeur.** De haut en bas : le fil, la saisie, la **barre
   d'état** (jauge, ↻ — elle ne disparaît jamais, §6), puis la barre d'onglets. Pendant la
   saisie, **la barre d'onglets seule** s'efface pour laisser la place au clavier ; la barre
   d'état reste. Le signal est le **focus du champ de saisie** (`:focus`), et non une
   détection du clavier : une page web ne sait pas de façon fiable qu'il est ouvert (sur
   iOS, la fenêtre ne rétrécit pas).
4. **Les réglages sont triés par usage**, en deux groupes, chacun sous son intertitre :
   « Pendant le travail » (contexte, agents, équipes, sous-agents, voix, fichiers,
   terminal), puis « Réglés une fois » (fournisseurs, MCP, appairage, mise à jour, tests,
   apparence). Deux sources font l'ordre (amendé le 2026-12-09) : le champ `groupe` du
   registre décide du groupe — sans lui, « Réglés une fois » ; une valeur inconnue est
   refusée —, et l'ordre de déclaration décide de la place dans le groupe. Chaque groupe
   est un `role="group"` nommé par son intertitre, que le lecteur d'écran annonce. Tout module qui a une entrée dans
   Configuration (`modules.js`) figure dans l'une des deux listes : aucun ne perd son
   chemin. Le carnet n'a pas d'entrée : il s'ouvre depuis un chantier, comme au bureau ; la page
   d'un projet non plus : elle s'ouvre depuis « Projets en attente » (M7). Le
   même ordre vaut pour le menu Configuration du bureau.
5. **La nouvelle session part d'un choix d'agent**, puis on écrit. Version, fournisseur et
   modèle ont une valeur par défaut, et se dévoilent sur demande, au lieu de quatre menus
   déroulants alignés.

### Les mesures, au doigt

| Mesure | Valeur | Pourquoi |
| --- | --- | --- |
| Cible tactile | **44 × 44 px** au moins, zone touchable comprise | en dessous, on touche le voisin |
| Écart entre deux cibles | 8 px (`--space-2`) au moins | même raison |
| Texte de **tout** champ (`input`, `select`, `textarea`) | **16 px** au moins | en dessous, iOS zoome la page au toucher du champ — la saisie du fil comme les formulaires des réglages |
| Texte qu'on lit | pas plus petit qu'aujourd'hui (le fil est à .86rem, choix du 2026-11-16) ; les étiquettes en monospace gardent leurs 11 px (§2) | aucune réduction de plus au nom de la densité |
| Bords de l'écran | `viewport-fit=cover` et `env(safe-area-inset-*)` | l'encoche et la barre de gestes ne mangent ni la saisie ni la barre d'onglets |

Ces mesures valent pour **tout pointeur grossier** (`pointer: coarse`), y compris une
tablette ou un PC tactile, même au-dessus de 900 px. Au doigt, **il n'y a pas de survol** :
les contrôles libellés y portent le **trait franc** (3,62:1) dès le repos, et non au
survol seulement (§16.5, rouvert). *Livré le 2026-12-09* : le code porte maintenant
`--line-strong: #5E6A8F` — **3,62:1** sur `--bg`, **3,36:1** sur `--surface`, **3,09:1** sur
`--surface-2`, le fond des boutons : au-dessus du seuil de 3:1 partout (mesuré). La bordure
de repos du code reste `--border: #232838` (1,32:1), sous le `--rule` du §3 : un écart
connu, sans effet au doigt, à traiter avec le §3 lui-même. Les cases à cocher passent à
22 px ; le libellé qui les porte reste touchable, mais aucune épreuve ne mesure encore sa
taille. Cibles et champs : `tests/test_mesures_doigt.py`.

### L'application s'installe

Elle porte un **manifeste** (nom, icône, couleur de fond `#0B0E14`, `display: standalone`)
et une **couleur de barre système** (`theme-color`), pour s'ouvrir depuis l'écran d'accueil
comme une application, **sans store** et sans service en ligne. Elle ne garde **aucune
donnée hors ligne** : sans réseau privé, elle le dit, comme aujourd'hui (§14).

Trois limites, à résoudre **avant** l'étape 4 et non découvertes après :

- **Le serveur change** : le manifeste et son icône s'ajoutent à la liste fermée des
  fichiers servis sans jeton (`tests/test_fichiers_sans_jeton.py`). C'est l'exception à
  « seule la présentation change », et le manifeste ne porte jamais le jeton.
- **Android (Chrome)** n'installe une vraie application qu'en **HTTPS** ; sur une adresse
  `http://` du réseau privé, on obtient un simple raccourci.
- **iOS** : l'application installée ne partage pas le `localStorage` de Safari ; elle
  démarre **sans jeton** et demande un nouvel appairage. La page sans jeton doit alors le
  dire, et non rester muette.

**Livré le 2026-12-09 (étape 4)** :

- `manifeste.webmanifest` (`start_url` et `scope` à `/`, `standalone`, fond et barre
  `#0B0E14`), servi sans jeton. Ses icônes sont tirées de `icone.svg` : 192 et 512 px,
  une masquable de 512 px (logo à 80 % sur fond plein) et `apple-touch-icon.png` en
  180 px, qu'iOS demande à la racine. Sur `127.0.0.1`, Chromium juge l'application
  installable.
- Le manifeste ne porte jamais le jeton, et le test le vérifie.
- Sans jeton, le panneau « Cet appareil n'est pas appairé » le dit et renvoie à
  Réglages → Appairer. On y colle le lien d'appairage ou le jeton seul. La page n'en
  garde **que le jeton**, et **seulement une fois que le serveur l'a accepté**. Elle ne
  suit jamais l'adresse collée et recharge sa propre racine.
- Relecture du 2026-12-09 :
  - Un collage faux ou tronqué, rangé tel quel, cachait le panneau et enfermait
    l'application installée. Le jeton est donc désormais éprouvé avant d'être rangé.
  - Un jeton rangé que le serveur refuse (après `nouveau-jeton`) est oublié, et le
    panneau revient en disant pourquoi.
  - Sur iPhone, il ne faut pas scanner le QR : il ouvre Safari. Réglages → Appairer
    offre « Copier le lien », avec un repli par sélection hors contexte sûr.
  - Tant que le panneau est affiché, le refus « jeton manquant ou invalide » se tait.
- Les icônes se régénèrent avec `node outils/generer-icones.mjs` quand `icone.svg`
  change.
- Épreuves : `tests/test_installation.py` et `tests/test_fichiers_sans_jeton.py`.

**Réglages → Installer l'application (2026-12-11, retour de test)** : au téléphone,
rien ne disait où installer. Quand Chrome propose l'installation
(`beforeinstallprompt`), un bouton « Installer » l'ouvre ; sinon, le panneau dit le
geste (Android : menu ⋮ → « Installer l'application » ; iPhone : Partager → « Sur
l'écran d'accueil ») et, hors https, que le navigateur ne la proposera pas. Une fois
installée, il le dit. L'icône de l'onglet Réglages devient une roue dentée (elle se
lisait comme un soleil). Épreuve : `tests/test_installer_app.py`.

### Le sens du fil, au téléphone — tranché le 2026-12-08

Sous 900 px — de 0 à 899 px, sans palier à 600 px —, le fil **s'inverse** : vos messages
passent **à droite**, dans leur bulle bleutée (85 % de la largeur au plus) ; la réponse de
l'agent prend **toute la largeur** du fil, sans bulle décalée. C'est le sens de toutes les
messageries, et c'est ce qui rend la place aux réponses longues, au code et aux tableaux.

Tout ce qui **n'est pas votre parole** suit l'agent, en pleine largeur et calé à gauche : la
consigne d'un tour délégué (elle vient de l'agent délégant, relecture de la PR #102), le
compte rendu d'un sous-agent, les cartes d'action, les erreurs du fil. Ils gardent leur
filet à gauche, qui les distingue de la réponse. Les avis de l'interface restent centrés.

Au bureau, le §16.1 tient tel quel : décision de l'utilisateur, qui ne change qu'à sa
demande.

### Ce qui restait ouvert — tout tranché le 2026-12-10

- ~~Un repère par agent qui ne soit pas une couleur~~ : abandonné le 2026-12-10, voir plus bas.
- ~~Un thème clair~~ : tranché le 2026-12-09 (il suit l'appareil, avec un choix manuel
  dans Apparence) et livré le même jour, voir §3 « Le thème clair ».
- ~~Le repère par agent~~ : abandonné le 2026-12-10. L'utilisateur n'en a pas besoin : le nom de l'agent est déjà écrit, et une icône n'ajouterait ni clarté ni compréhension (§1, principe 3). Les versions d'agent, elles, sont cadrées et livrées dans `docs/CADRAGE-versions-d-agent.md`.

### Comment on le vérifie

Chaque tranche qui touche la coque du téléphone produit ses **captures à 390 × 844** et
ses **mesures dans le navigateur** : aucune cible sous 44 px, aucun champ sous 16 px,
pas de défilement en largeur. Ce sont les épreuves de page existantes (`tests/*.mjs`) qui
les portent, et non un contrôle à l'œil.

**Depuis le 2026-12-24 (M7)**, `tests/test_ecrans_au_telephone.py` ouvre **chaque** écran
sur un coffre chargé (sept agents, neuf versions, noms longs) et refuse un élément replié
mais affiché, un texte écrasé en colonne étroite, un débordement, une cible sous 44 px.
Une entrée ajoutée à Configuration y passe sans qu'on l'inscrive. La mesure ne juge pas
l'esthétique : la même commande, suivie d'un dossier, photographie chaque écran, et ces
captures se **montrent à l'utilisateur avant la PR** de toute tranche qui touche l'écran.

**Le sens du fil a déjà ses assertions** : `tests/test_fil_en_bulles_et_langue.py` affirme
à 390 px « vos bulles au bord gauche, l'agent à droite ». La tranche qui inverse le fil les
**remplace par l'assertion inverse**, dans le même changement — `CONSTRAINTS.md` interdit de
retirer une assertion sans la remplacer.

### L'ordre de livraison

1. La barre d'onglets et les écrans pleins (Conversations, Réglages) — livré le 2026-12-08, avec le signal « travail en cours » du §5.
2. Les mesures au doigt (cibles, champ de saisie, bords de l'écran, trait franc) — livré le 2026-12-09.
3. Le tri des réglages et la nouvelle session en deux temps — livré le 2026-12-09 : deux intertitres (« Pendant le travail », « Réglés une fois ») qui se lisent sans se toucher, le même ordre au bureau ; l'agent et Créer sur une ligne, version, fournisseur et modèle sous « Options », dont la ligne dit le choix en cours ; la session créée donne le focus à la saisie au bureau, pas au téléphone (relecture du 2026-12-09 : un focus donné après le réseau n'ouvre pas toujours le clavier d'iOS, mais cachait la barre d'onglets). Depuis le 2026-12-10 (cadrage des versions d'agent, M3), l'agent choisi part sur sa version de départ — celle que son étoile ☆ du panneau Agents désigne (elle vaut aussi pour un tour délégué à cet agent sans version nommée), sinon la version par défaut si elle est sienne, sinon sa première utilisable, comme le serveur pour un chantier — et la ligne « Options » dit aussi son modèle ; « sans version » ne reste choisi que pour un agent qui n'en a aucune.
4. Le manifeste — livré le 2026-12-09 (voir « L'application s'installe »).
5. Le sens du fil au téléphone — livré le 2026-12-09 —, puis les points ouverts : tous tranchés le 2026-12-10 (thème clair livré, repère par agent abandonné).

Les tranches s'écrivent dans `docs/PLAN.md` au moment de les ouvrir.

---

## 2. Typographie

Trois polices, toutes sous licence libre (OFL), **déjà dans le dépôt** — aucune n'appelle
un service tiers au chargement. Ce sont des polices variables, sous-ensemble latin.

| Rôle | Famille | Taille / interligne | Où |
| --- | --- | --- | --- |
| Phrase de direction | Space Grotesk 700 | 24 / 1.25 | titres d'écran |
| Texte courant | Inter 400 | 15 / 1.5 | fil, formulaires, aide |
| Second plan | Inter 400 | 13 / 1.5 | explications, états |
| Étiquette | JetBrains Mono 400 | 11 / 1.4, majuscules | titres de panneau |
| Donnée | JetBrains Mono 400 | 12 / 1.45 | chemins, modèles, heures, identifiants |

Fichiers (`docs/assets/fonts/` et `obsia_ui/static/fonts/`) :
`space-grotesk-latin-variable.woff2`, `inter-latin-variable.woff2`,
`jetbrains-mono-latin-variable.woff2`.

Le monospace n'est **jamais décoratif** : il dit « ceci est une donnée, pas une phrase ».

---

## 3. Couleur

Mode sombre. Une seule couleur d'accent, trois couleurs sémantiques, et deux gris de
structure.

| Rôle | Jeton | Hexadécimal | Contraste sur le fond |
| --- | --- | --- | --- |
| Fond | `--bg` | `#0B0E14` | — |
| Surface (panneaux) | `--surface` | `#131720` | 1,08:1 (surface) |
| Surface haute | `--surface-2` | `#1A1F2B` | — |
| Filet (séparation, sous le seuil — voir ci-dessous) | `--rule` | `#333B52` | 1,74:1 |
| Trait franc — ce que rien d'autre ne désigne | `--line-strong` | `#5E6A8F` | 3,62:1 — seuil des éléments d'interface |
| Texte principal | `--text` | `#E6E8EC` | 15,75:1 |
| Texte atténué | `--text-muted` | `#8B93A7` | 6,28:1 |
| Accent | `--accent` | `#6C8EFF` | 6,39:1 |
| Texte sur accent | `--accent-text-on` | `#0B0E14` | foncé sur clair |
| Succès | `--ok` | `#34D399` | 10,05:1 |
| Attente (décision à prendre) | `--warn` | `#FBBF24` | 11,57:1 |
| Erreur | `--error` | `#F87171` | 6,98:1 |

Paires vérifiées (WCAG 2.1) :

| Paire | Rapport | Verdict |
| --- | --- | --- |
| Texte sur le fond | 15,75:1 | AA ✓ AAA ✓ |
| Texte sur surface | 14,62:1 | AA ✓ AAA ✓ |
| Texte atténué sur le fond | 6,28:1 | AA ✓ |
| Accent sur le fond | 6,39:1 | AA ✓ |
| Erreur sur le fond | 6,98:1 | AA ✓ |
| Erreur sur surface | 6,48:1 | AA ✓ |
| Trait franc sur le fond | 3,62:1 | AA (élément d'interface) ✓ |
| Filet sur le fond | 1,74:1 | sous le seuil, assumé — voir ci-dessous |

> **Défaut trouvé dans la note précédente, corrigé ici.** La bordure y était à **1,32:1 du
> fond** (1,22:1 sur les surfaces) et les surfaces à **1,08:1** — autrement dit, à l'écran,
> *rien ne séparait rien*. Sur un écran médiocre ou en plein soleil, la page se dissolvait.
> Je n'éclaircis pas le fond (on perdrait la profondeur) : je **renforce les filets** à
> 1,74:1, visibles sans crier, et je donne un **trait franc** à ce qu'on peut toucher **là où
> ce trait est la seule chose qui le désigne** — à 3,62:1, le seuil des éléments d'interface.
> La structure vient des lignes, comme sur un registre.

**Le filet est sous le seuil, et c'est assumé — mais pas par confort.** Un filet à 1,74:1
ne passe pas les 3:1 exigés d'un élément d'interface, et la tentation serait de l'appeler
« décoratif » pour s'en dispenser. Ce n'est pas un ornement : ce filet porte la structure
visuelle. Il est exempté pour une raison précise — **aucune information ne dépend de lui
seul**. Ce qu'il sépare (un tour du suivant) l'est aussi par l'espace et par l'en-tête en
monospace de chaque tour ; **ce qui se touche et que rien d'autre ne désigne** garde son trait
à 3,62:1 — la zone de saisie, dont le cadre est le seul indice qu'on peut y écrire, et la
bascule de mode, dont le cadre délimite les deux options. Les contrôles qui portent un
**libellé** sont désignés par lui : leur cadre reste au filet au repos et **passe au trait
franc dès qu'on les survole ou qu'on les atteint au clavier** — **et le libellé lui-même
s'éclaircit alors** de 6,28:1 à 15,75:1, ce qui est dit ici parce que le spécimen le fait et
qu'aucune autre ligne ne le prescrit : c'est la même intention, l'approche rend le contrôle
plus franc, sur son cadre *et* sur son mot. Si le filet
disparaît — écran de mauvaise qualité, luminosité forte —, la page reste lisible et
complète ; elle perd en netteté, pas en information. C'est la limite que je pose
volontairement plutôt que d'éclaircir le fond, qui aurait coûté la profondeur sur écran
*correct*.

> **Limite connue, non vérifiée.** Cette exemption n'a pas été mesurée sur un écran
> médiocre dans la vraie lumière : le raisonnement ci-dessus est arithmétique et
> structural, pas expérimental. Le jour où l'interface existe, c'est le premier point à
> regarder dehors, en plein jour.

> **Une réserve que ce paragraphe doit dire lui-même.** Au repos, un contrôle **libellé** ne
> porte qu'un filet à 1,74:1 : sur un écran médiocre, son cadre s'efface et il se lit comme du
> texte jusqu'à ce qu'on l'approche. Je le tiens pour acceptable parce que son libellé, lui,
> reste à 6,28:1 et le désigne — mais **c'est un pari sur le survol**, et il ne tient pas au
> doigt, où le survol n'existe pas. Si l'interface est utilisée sur écran tactile, c'est ce
> pari qu'il faut rouvrir avant tout le reste (§16, risque 5).

Aucun vert, orange ou rouge n'est utilisé pour décorer : ces trois couleurs ne disent que
**ça marche**, **ça attend une décision**, **ça a échoué**.

---


### Le thème clair (tranché et livré le 2026-12-09)

Pour le plein jour, puisque la limite du filet n'a jamais été mesurée dehors. Il **suit le
réglage de l'appareil** (`prefers-color-scheme`) et le suit en direct ; Apparence propose
**Auto, Sombre, Clair**, un choix gardé sur l'appareil (`localStorage`, clé
`obsia.theme`, attribut `data-theme` sur la racine). La barre système (`theme-color`)
suit le thème affiché. Le terminal reste sombre : c'est un écran de terminal.

| Rôle | Jeton | Clair | Pire rapport sur les trois fonds |
| --- | --- | --- | --- |
| Fond | `--bg` | `#F6F7F9` | — |
| Surface | `--surface` | `#FFFFFF` | — |
| Surface haute | `--surface-2` | `#ECEEF3` | — |
| Filet | `--border` | `#C9CFDB` | sous le seuil, assumé comme en sombre |
| Trait franc | `--line-strong` | `#7B8398` | 3,26:1 |
| Texte | `--text` | `#151922` | 15,15:1 |
| Texte atténué | `--text-muted` | `#525A6E` | 5,94:1 |
| Accent | `--accent` | `#2F54D0` | 5,48:1 (texte blanc dessus : 6,36:1) |
| Succès | `--ok` | `#0B7A52` | 4,62:1 |
| Attente | `--warn` | `#8A5800` | 5,20:1 |
| Erreur | `--error` | `#C2261F` | 5,04:1 |
| Raisonnement | `--reasoning` | `#5A3EB5` | 6,48:1 |
| Votre bulle | `--bulle-vous` | `#DDE6FF` | texte dessus 14,1:1 |

Le bloc clair est écrit deux fois dans la feuille (requête média et choix manuel, qui ne
se combinent pas en CSS), et `tests/test_theme_clair.py` vérifie que les deux copies sont
identiques. Il recalcule aussi les rapports dans le navigateur, pour les deux thèmes.

- **Limite** : l'écran de démarrage de l'application installée reste sombre
  (`background_color` du manifeste, une seule valeur).
### Le menu Apparence lisible (2026-12-10)

Retour de l'utilisateur : le menu n'était ni ergonomique ni compréhensible pour qui
découvre l'interface. Deux tranches.

1. **Livrée le 2026-12-10.** Trois parties titrées, chacune avec une phrase d'aide :
   **Thème** (Auto suit l'appareil), **Colonnes de l'écran** (un petit schéma des
   colonnes devant chaque disposition, caché aux lecteurs d'écran) et **Panneaux
   affichés**. Au téléphone, où l'écran s'organise en onglets, les deux dernières ne
   se montrent pas : une ligne dit pourquoi. La **portée** d'un changement est
   écrite : le réglage par défaut sans conversation choisie, sinon « ne vaudra que
   pour cette conversation » (ou ce chantier), puis « a sa propre disposition »
   avec le bouton de retour, qui apparaît désormais dès le premier changement.
   `tests/test_apparence_lisible.py`.
2. **Livrée le 2026-12-10.** Une ligne par panneau, son nom et une liste « Où
   l'afficher » : **Masqué** (il reste ouvrable depuis Configuration), ou une colonne
   nommée par sa place — À gauche, Au centre, À droite (à quatre colonnes : Tout à
   gauche, Au centre à gauche, Au centre à droite, Tout à droite). Le fil et
   Conversations n'offrent pas « Masqué ». Elle remplace « Colonne N », « → N »,
   « ◀ ▶ ✕ » et « Au tiroir ». Les panneaux affichés viennent d'abord, de gauche à
   droite, dans l'ordre de l'écran. Au clavier, les flèches passent d'un contrôle au
   suivant ; Alt+↓ (ou Espace, selon le navigateur) ouvre une liste. Les annonces
   disent « masqué » au lieu de « au tiroir ». Relue le 2026-12-10, constats corrigés :
   la portée se lit en tête, avant les colonnes et les panneaux ; le menu défile s'il
   dépasse la hauteur de l'écran ; il reprend toute la largeur au téléphone ; un
   enregistrement lent ne marque plus la conversation ouverte entre-temps.

### Le tour des écrans au téléphone (2026-12-10)

Chaque écran a été ouvert et regardé au téléphone. Ce qui en est sorti :

- **Lignes vides** : `.panel-body` garde les retours à la ligne ; l'indentation
  du gabarit HTML y devenait des lignes vides (sous « Options » de Nouvelle
  session, dans Fournisseurs, dans Voix). Ces panneaux repassent en blancs
  ordinaires ; `test_panneaux_sans_blancs` ouvre chaque panneau et le vérifie.
- **Onglet allumé** : Nouvelle session, ouverte du « + » des conversations,
  allumait Réglages ; elle compte désormais parmi les écrans de Conversations.
- **Apparence** devient un écran plein des Réglages, comme les autres : ‹ en
  tête, onglet Réglages allumé ; ‹, Échap ou l'onglet Réglages rendent la liste.
  Avant, il s'ouvrait en bas, par-dessus le fil, et l'onglet Fil s'allumait.
- **Mise à jour** dit « Chargement de l'état du clone… » pendant la lecture de
  Git (quelques secondes, auparavant un panneau vide), et « non lu » si elle échoue.
- **L'icône d'OBSIA** se voit à côté du titre de la barre du haut (24 px), la
  même que l'onglet du navigateur et l'application installée ; en grand (64 px) en
  tête de la page d'appairage et dans le fil vide.
- **Le mot de l'écran** : le fil vide renvoie à l'« onglet Réglages » au
  téléphone, au « menu Configuration » au bureau.

### La saisie compacte au téléphone (2026-12-10)

Retour de l'utilisateur : la zone de saisie et ses boutons prenaient près de 30 %
de l'écran (233 px sur 844, mesuré). Le bouton ↻, à 44 px pour le doigt, imposait
61 px à une rangée dont le texte n'en demandait que 16. Au téléphone seulement :

- la rangée « contexte » sous la saisie disparaît ; une **fine jauge colorée**
  (3 px) se pose au-dessus du champ — accent, puis avertissement dès l'alerte
  (80 %), puis erreur à la limite. Sans limite connue (ni fenêtre ni seuil), elle
  se cache : un trait vide se lirait « contexte vide » ;
- le compte du contexte et **« ↻ Réinitialiser le contexte »** passent dans le
  menu « + », avec la même question avant d'agir ;
- le **champ part sur une ligne** (44 px) et grandit en écrivant jusqu'à 30 % de
  l'écran, puis défile ; vidé après l'envoi, il revient à une ligne.

Au repos, la saisie passe de 233 à environ 128 px. Au bureau, rien ne change.
`test_saisie_compacte` l'éprouve.

### Les couleurs : OBSIA et Violet (2026-12-10)

Le logo d'OBSIA est vert, l'interface était bleue. Apparence gagne une partie
**« Couleur »**, à côté de « Thème » et indépendante de lui : **Bleu** (celle
d'origine, par défaut), **OBSIA** (le vert du logo, `#52B788` en sombre) et
**Violet**. Chaque couleur a son sombre et son clair, aux mêmes seuils que le
thème (texte ≥ 4,5:1 sur les trois fonds, trait franc ≥ 3:1) ; elle teinte
fonds, accent et bulle, et laisse les couleurs d'état (ok, avertissement,
erreur) à celles du thème. Le choix se garde sur l'appareil (`obsia.couleur`),
la barre système prend le fond affiché, et le nom « OBSIA » de la barre du haut
prend l'accent de la couleur. `test_couleurs` vérifie les contrastes
depuis le CSS et le choix dans la page.

**Noir, Orange et Rouge (2026-12-11, retour de test)** s'ajoutent, aux mêmes
règles. **Noir** a un fond noir pur (`#000000`, pixels éteints sur un écran OLED)
et un accent gris clair ; en clair, il est blanc et noir. **Rouge** prend un rouge
framboise (`#F43F5E` en sombre), et `test_couleurs` vérifie qu'il ne se confond pas
avec le rouge d'erreur. Écart assumé, à la demande : la règle « aucun vert, orange
ou rouge pour décorer » (§3) cède, comme pour OBSIA, à une couleur que l'utilisateur
**choisit** ; les couleurs d'état restent celles du thème. Une réserve : l'accent
Orange reste proche de l'ambre d'avertissement.

### Le « + » d'Envoyer en lignes (2026-12-13)

Retour de Kev : le « + » « manquait de cohérence entre chaque réglage ». Les
alignements différaient (« Modèle » décalé), quatre styles se côtoyaient (lignes
▾, liste déroulante grise sans libellé, un séparateur isolé, un gros bouton), et
« Agent : … — … » tenait sur deux lignes.

Chaque réglage est désormais une **ligne de même charpente** : libellé à gauche,
valeur en gris à droite (coupée par « … » si elle est longue), chevron ▸ au bord,
qui tourne quand la ligne est dépliée. Toutes ont **44 px** et le même bord
gauche ; un trait fin les sépare. L'ordre : **Agent** (la version en cours),
**Modèle**, **Niveau**, **Joindre**, **Contexte**.

- Dépliée, une ligne montre ses choix **en retrait, tous du même**, à 44 px
  chacun, le choix en cours coché ✓.
- Le **niveau** devient une ligne comme les autres (décision de Kev) : la liste
  native reste dans la page, cachée, pilotée par la ligne.
- Le **contexte** est la dernière ligne (compte « ≈ … tokens » et ↻), au bureau
  comme au téléphone.

Épreuve : `tests/test_plus_en_lignes.py`.

### Les pièces jointes (2026-12-13)

Le « + » d'Envoyer porte une ligne **« Joindre ▾ »**, qui déplie une entrée,
**« Joindre un fichier »** : sans liste imposée, Android ouvre son gestionnaire de
fichiers, d'où l'on va aux photos ou aux documents. Le champ natif est posé,
invisible, par-dessus l'entrée et reçoit le toucher lui-même. Deux essais sur
Android (2026-12-13) l'ont décidé : un bouton qui relaie le clic par script, puis
deux étiquettes « Photo » / « Fichier » vers des champs cachés, aiguillaient mal
le geste. Le
fichier choisi s'affiche en **étiquette** au-dessus de la saisie (📎 nom · taille,
✕ pour l'ôter) et part avec le message suivant, dont il peut être le seul contenu.

- **Liste fermée**, 20 Mo au plus : PNG, JPEG, WebP, HEIC ; PDF, texte, Markdown,
  CSV, Word, Excel. La page refuse tout de suite (type, taille) ; le serveur
  revérifie, **contenu compris** (premiers octets).
- **Rangement** : session de chantier → `documents/` du projet, créé s'il manque,
  et **commité seul** par l'interface ; sans chantier → dossier de données.
- **Transmission** : le message porte « Pièce jointe : `<chemin>` » ; l'agent
  ouvre le fichier avec ses outils. L'image n'est pas envoyée telle quelle au
  modèle (tranche ultérieure). Un agent isolé ne lit pas le dossier de données : il
  reçoit une copie des pièces que le message cite, effacée quand il s'arrête ; l'écran garde
  le chemin d'origine.
- Un fichier à la fois ; pas d'aperçu dans le fil. Épreuve : `tests/test_pieces_jointes.py`.

### Les réponses en Markdown (2026-12-11)

Le fil montrait les signes de mise en page des agents tels quels (`**`, `#`, « ``` »).
La réponse d'un agent est désormais **lue comme du Markdown**, sans dépendance et sans
jamais faire du HTML du texte reçu (tout passe par l'échappement) :

- titres, gras, italique, barré, code en ligne, listes (imbriquées, numérotées, cases à
  cocher), citations, filets, liens `http(s)` ouverts à part (`noopener noreferrer`) et
  tableaux ; un lien `javascript:` reste du texte ;
- un **bloc de code** porte sa langue et un bouton **Copier**, qui copie la commande sans
  l'invite `$ ` et dit « Copié ✓ » ; une ligne longue défile dans son cadre. Pendant le
  streaming, un bloc pas encore fermé se montre déjà en bloc ;
- **les choix** : quand un agent finit sur une question et une courte liste d'options
  (2 à 6, chacune courte), chaque option devient un bouton sous la bulle, au dernier tour
  fini seulement. Un toucher met l'option dans la zone de saisie **sans l'envoyer** : on
  relit, on complète au besoin, on envoie ;
- **Écouter** lit le texte, pas les signes, et annonce un bloc de code sans l'épeler.

Vos propres messages restent du texte brut : c'est votre parole, telle que tapée.
Épreuve : `tests/test_reponse_markdown.py`.

## 4. Densité

Une unité de 8 px, quatre pas. Tout l'écran est fait de multiples de ces pas, et rien
d'autre.

| Pas | Valeur | Usage |
| --- | --- | --- |
| `--space-1` | 4 px | entre une icône et son mot |
| `--space-2` | 8 px | dans une ligne, entre deux boutons |
| `--space-3` | 16 px | entre deux blocs d'un même ensemble |
| `--space-4` | 24 px | entre deux ensembles |
| `--space-5` | 32 px | marges d'écran |

| Mesure | Valeur |
| --- | --- |
| Hauteur d'un contrôle | 32 px (`--control-h`) |
| Largeur de lecture du fil | 72 signes (`--thread-max`) |
| Barre latérale (colonne de gauche) | 196 px — **176 px** quand la fenêtre passe sous 900 px |
| Panneau de droite | 216 px — **masqué** sous 900 px |
| Arrondi | 6–8 px (`--radius`) |

**Les colonnes ne se resserrent qu'en largeur de fenêtre, jamais en nombre.** Sous 900 px,
le panneau de droite s'efface et la barre latérale tombe à **176 px** ; sous 700 px, la
barre latérale s'efface à son tour. C'est pourquoi une entrée d'agent se conçoit pour
176 px (§7), pas pour 196 : la largeur la plus contrainte est celle qui fait foi.

> **Changé le 2026-10-21 (phase 20, tranche B).** Les largeurs fixes ci-dessus (196 px,
> 216 px) et ce repli décrivent l'état d'avant : la coque est maintenant une
> **disposition** — colonnes de largeurs toutes faites, modules qui s'y partagent la
> hauteur à parts égales. La colonne des conversations est fluide (environ 308 px à
> 1280, 628 px à 2560), et la contrainte « une entrée d'agent pour 176 px » (§7) n'a
> plus d'objet. Gardé comme trace des décisions.

**Les deux modes ne changent pas la densité** — même rythme, mêmes hauteurs, même fil. Le
mode simple **retire des colonnes**, il ne tasse rien et n'agrandit rien. C'est ce qui fait
qu'on ne se perd pas en basculant : on retrouve son fil au même endroit, à la même place.

---

## 5. Mouvement

| Quoi | Durée | Pourquoi |
| --- | --- | --- |
| Ouverture d'un panneau | 120 ms | dire d'où il vient |
| Bascule de mode | 160 ms | le décor s'efface, **le fil ne bouge pas** |
| Apparition d'un tour | 0 ms | ce qu'on lit ne doit pas arriver en glissant |
| Signal « travail en cours » | 1,4 s | respire, ne saute pas |

Si l'appareil demande moins de mouvement (`prefers-reduced-motion`), le signal de travail
s'arrête et reste visible, doucement allumé. Rien d'autre ne dépend du mouvement pour être
compris : **aucune information ne se lit uniquement dans une animation**.

> **Construit le 2026-12-08** (demande de l'utilisateur : le fil était monotone, rien n'y
> disait qu'un tour était en route). Le signal est **trois points** qui ondulent, l'un après
> l'autre, sur 1,4 s, dans la bulle de l'agent tant que le tour n'est pas fini : **à la
> place** de la réponse tant qu'il n'y en a pas (« L'agent réfléchit »), **à sa suite**
> pendant qu'elle s'écrit (« L'agent écrit »). Ils disparaissent quand le tour se termine,
> s'arrête ou échoue. Le « … » reste dans le texte, pour un lecteur d'écran et pour qui
> demande moins de mouvement — les points restent alors immobiles, à demi allumés. C'est le
> **seul** mouvement du fil (`tests/test_points_travail.py`).

---

## 6. La coque de l'écran

> **Changé le 2026-10-21 (phase 20, tranche B).** Les trois zones fixes décrites dans
> cette section sont l'état d'avant : la page se construit désormais à partir d'une
> **disposition** (défaut : deux colonnes — les conversations, puis le fil), et chaque
> contenu est un **module** ; un module non placé s'ouvre en **tiroir temporaire**
> depuis Configuration, refermé d'un geste sans toucher la disposition. Les panneaux
> ne se replient plus : le tiroir se referme. Gardé comme trace des décisions.

> **Changé le 2026-11-05 (tranche UX).** Le tiroir ne se **pose plus sur** le fil. Au-dessus
> de 900 px, c'est une **3e colonne pleine hauteur** à droite : la conversation est **poussée**,
> jamais recouverte, et reste utilisable. En dessous, il prend **la fenêtre entière** — au-dessus
> de la barre et de la saisie, le fond figé —, avec un **en-tête** qui nomme le module ouvert et
> porte son ✕ ; le focus entre avec lui (le ✕) et revient, à la fermeture, au bouton d'origine ou,
> à défaut, à « Configuration ». Le **crayon de la barre du haut** est parti : il doublait celui
> de chaque ligne du panneau des conversations, qui reste le seul chemin pour renommer.

Trois zones : à gauche le **coffre** (chantiers, sessions, équipes), au centre le **fil**,
à droite les **serveurs**, et sous ceux-ci les **fichiers du coffre** (§11). En bas, une
**barre d'état** qui ne bouge jamais de place — c'est elle qui porte la jauge de contexte et
le geste de bascule.

Le panneau des serveurs (US-22) tient en **une ligne par serveur**, avec **trois états** —
actif, inactif, en échec. On **active ou désactive** ; on **n'écrit aucune fiche** (voir
§12). *Amendé le 2026-10-22 (phase 21) : le panneau ne fait plus que **contrôler** — configuré
et répond, muet avec sa raison, configuration absente ; on coche les MCP **sur une version
d'agent**, au module Agents (voir « Ce que la phase 21 a changé » plus bas).*

- **Colonne de gauche** repliable sous 900 px, disparaît sous 700 px (un bouton la
  rappelle dans la barre du haut).
- **Panneau de droite** idem, avec son propre bouton.
- **La barre d'état, elle, ne disparaît jamais** : c'est elle qui porte le geste de bascule,
  et la jauge là où elle est due.

Le fil s'écrit au clavier : la zone de message est un contrôle **multi-lignes**,
`Entrée` y insère une nouvelle ligne et **n'envoie pas** — l'envoi passe par le
bouton « Envoyer », indiqué à l'écran sous le champ. `Ctrl+V` colle tel quel,
retours à la ligne compris ; rien n'intercepte `Ctrl+C`, et le fil se sélectionne
et se copie comme n'importe quel texte (US-11, US-20, US-21 ; `CADRAGE.md`,
critère 6).

L'anneau de focus (2 px d'accent, décalé de 2 px) reste visible partout, y compris sur un
bouton plein.

---

## 7. Deux agents d'une même équipe, en même temps (US-9)

> **Note du 2026-10-21 (phase 20, tranche B)** — la contrainte de **176 px** citée plus
> bas décrit la barre latérale fixe d'avant la disposition modulaire ; la colonne des
> conversations est maintenant fluide. La règle des deux lignes reste celle du composant
> — une entrée d'agent se conçoit lisible étroite —, gardée telle quelle.

Une équipe a plusieurs agents, avec un ordre et des rôles ; **deux peuvent travailler en
même temps**. Le design sépare deux choses que l'on confond vite :

1. **Qui travaille, et où en est chacun** → dans le **panneau de l'équipe** (US-9). Une
   **entrée de deux lignes** par agent : le **nom** et, à droite, **son état, écrit** — les
   cinq mots et ce que chacun colore sont au §14, jamais une couleur d'identité ; puis, en
   dessous, le **modèle et le rôle** en gris, plus petits. Deux lignes, parce que `nom ·
   modèle · rôle` et l'état ne tiennent pas dans la barre latérale réduite à **176 px** (elle
   fait 196 px au-dessus de 900 px, §4) — et cette colonne ne s'élargit pas pour ça.
2. **Ce qui se dit** → **un seul fil, un seul registre**. Les tours de tous les agents s'y
   succèdent, chacun ouvert par son en-tête monospace `nom · modèle · heure`. Un fil par
   agent serait « plusieurs interfaces » — et US-9 dit justement « sans ouvrir plusieurs
   interfaces ».

Quand **deux agents tournent en même temps**, le fil ne les entrelace pas au hasard : il
**empile** les tours finis, chacun acquis, et ne tient **qu'une seule ligne vivante**, en
bas, au pluriel —

```
2 agents travaillent — batisseur · contradicteur
```

— chaque nom ouvrant le journal de son tour (§8). Le fil ne prétend donc jamais que deux
choses se passent au même endroit : il dit **qui**, et c'est le panneau de l'équipe qui dit
**où en est chacun**.

**Sessions parallèles (US-15).** Deux agents peuvent aussi travailler sur **deux sessions
différentes** : là, chacune est une entrée de la **liste des sessions**, avec sa propre
marque d'activité ; basculer de l'une à l'autre ne change rien à l'autre.

Ce qui **distingue** un agent, en un mot : **son nom**, écrit en monospace. Jamais une
couleur, jamais une pastille (§16.2).

---

## 8. Le raisonnement et les actions se déplient (US-13)

Deux textes du cadrage, à ne pas confondre — le premier dit *où*, le second dit *comment* :

- les **Décisions produit** : « le raisonnement d'un agent s'affiche dans un espace
  **distinct** de sa réponse ; quand il n'y en a pas, cet espace le dit explicitement plutôt
  que de rester vide » ;
- **US-13** : pouvoir « consulter le raisonnement d'un agent séparément de sa réponse, afin
  de savoir ce qu'il fait **sans qu'il s'impose à ma lecture** ».

Rien n'oblige à l'afficher : c'est US-13 qui tranche, et le design en tire une
**divulgation fermée par défaut**.

Chaque tour porte **une ligne dépliable**, fermée par défaut, dont le libellé annonce **ce
qu'elle contient** :

```
> raisonnement · 6 actions
```

— et quand il n'y a rien à montrer, elle le dit au lieu de rester vide : `aucun
raisonnement pour ce tour`.

Ouverte, elle montre le **journal du tour**, dans l'ordre : les passages de raisonnement, et
**entre eux les actions** — chacune en monospace, avec son résultat.

```
lit docs/CADRAGE.md                    ok
exécute pytest tests/                  6 tests verts
écrit docs/DESIGN.md                   ok
```

**Deux choses distinctes, donc** — et c'est la réponse à « est-ce que ça couvre aussi les
actions en cours ? » :

| | Ce que c'est | Où ça vit |
| --- | --- | --- |
| **Le raisonnement** | ce que l'agent a **pensé** (texte) | dans le journal du tour (voir ci-dessus) |
| **Les actions** | ce qu'il a **fait** (outils) | dans le même journal, **et** en ligne vivante pendant le tour |

Pendant que le tour tourne, la même ligne est **vivante** : son libellé nomme l'action du
moment (`écrit docs/DESIGN.md…`) et le journal s'allonge. C'est le **seul** endroit où
« travail en cours » (§14) et « raisonnement » se rejoignent : **un journal, à un endroit** —
pas deux zones à surveiller.

**Ce que l'utilisateur a ouvert reste ouvert.** Le fil se rafraîchit à chaque jeton reçu, et
c'est exactement le piège : si l'état déplié vivait dans le rendu, le journal se refermerait
tout seul au premier jeton suivant — l'utilisateur devrait rouvrir son journal en boucle, en
plein travail. Donc l'état **ouvert/fermé appartient au tour**, pas au rendu : le tour le
garde, et un rafraîchissement ne le touche pas. Deux conséquences, qui vont ensemble :
un tour **fermé** le reste (rien ne s'ouvre tout seul sous les yeux), et un tour **ouvert**
le reste (rien ne se referme tout seul pendant qu'on lit). Un tour dont on n'a jamais
touché la ligne garde le défaut — fermé.

Le focus clavier suit `<details>` **natif** : rien à câbler, ça marche au clavier et au
lecteur d'écran sans une ligne de script.

---

## 9. Les deux modes (US-35, US-36, critère 15)

> **Retiré le 2026-10-21 (phase 20, tranche A).** Le mode simple est supprimé : la disposition modulaire de la phase 20 le remplace (cadrage, « L'interface modulaire »). Cette section, et les mentions du mode simple ailleurs dans ce document (§4, §10, §11, §13, §17), décrivent l'état d'avant ; elles sont gardées comme trace des décisions.

Un seul geste dans la barre d'état bascule entre **simple** et **complet**, et l'interface
se rouvre dans le dernier mode utilisé.

- **Mode simple** — un fil et un fil seulement. Il **retire des colonnes, pas des
  capacités** : la colonne des chantiers, les équipes, le panneau des serveurs MCP, la liste
  des sessions, l'accès aux fichiers du coffre et le terminal ne sont plus affichés.
  **Il ne choisit jamais de chantier** : le fil part du coffre, sur `assistant`, sans chantier
  attaché (US-35). Aucun agent de chantier n'est présélectionné —
  c'est la demande qui amène l'agent qui convient, et `assistant` est déjà, dans le coffre,
  l'interlocuteur par défaut qui oriente vers le bon agent. **C'est le même fil d'une
  ouverture à l'autre** : en ouvrir un neuf à chaque fois remplirait la liste des sessions —
  celle du mode complet — de fils que personne n'a demandés. Ce qu'il ne montre pas, il ne le
  refuse pas : on le demande dans le fil. **Ce qu'une ouverture rend, en clair** — parce que
  « le même fil » ne dit pas tout : un **premier fil** part du coffre, sur `assistant`, sans
  chantier ; une **réouverture** (US-36) rend le fil où l'on était, donc la session et le
  chantier s'il y en avait un, tels quels. Le mode simple ne le **nomme** jamais — ni pour
  l'annoncer, ni pour le nier — et c'est tout ce que « jamais dans un projet » veut dire.
- **Mode complet** — tout le reste : c'est le geste d'ouvrir un chantier qui choisit l'agent,
  et l'ouverture remet sur le chantier où l'on s'était arrêté (US-1, US-2).

Ce qui **reste dû dans les deux modes** : tout ce qui attend une décision. Sinon on
cacherait à l'utilisateur la seule chose qu'il doit faire.

Basculer ne perd rien : fil, session, agent et chantier sont intacts ; on retrouve son fil
au même endroit (voir §4). *C'est la bascule qui préserve — le premier fil, lui, ne choisit pas
de chantier : les deux règles ne se contredisent pas* (critère 15). Le mode est rangé **sur
l'appareil**, pas dans le coffre.

---

## 10. La jauge de contexte (US-34, US-25, US-26)

Elle vit dans la **barre d'état en bas** — hors du fil par construction, et elle ne
dispute pas l'en-tête au chantier et à l'agent. Le bouton de bascule y vit aussi : les
deux répondent à « où je suis / comment je regarde ».

- **En mode complet** : affichée en permanence, `contexte ▓▓▓░░ 34 %`.
- **En mode simple** : **pas affichée du tout**. Ce mode sert aux petites interactions, où
  un repère permanent n'apporte rien.
- **L'alerte de seuil reste due dans les deux modes** : elle apparaît **dans le fil** quand
  le contexte approche du seuil fixé — une petite interaction ne doit pas se terminer en
  panne muette.

### Ce que la phase 11 a construit (2026-10-17)

- **Ce qui est compté** : le corps de l'agent, puis l'instruction et la réponse de chaque
  tour. Le **raisonnement n'est pas compté** — il ne repart pas au modèle. Le compte vient
  du serveur, **recalculé à chaque lecture**, jamais rangé dans la session : il ne peut donc
  pas mentir sur un état plus vieux que la session.
- **Pourquoi la session entière** et non le dernier envoi : le dernier envoi donne un
  nombre **constant**, qui ne suivrait pas la session (critère 14). Le prix est écrit et
  éprouvé : pour un fournisseur **direct** (compatible OpenAI), l'interface ne
  rejoue pas le fil, donc le compte est une **borne haute** de ce qui part réellement — on
  prévient trop tôt, jamais trop tard. Pour un agent qui garde la conversation (ACP), c'est
  ce que le modèle a sous les yeux.
- **Sans seuil**, la jauge montre le **nombre**, jamais un pourcentage : il n'y a rien à
  rapporter, puisqu'aucune fenêtre n'est connue. Avec un seuil, c'est un pourcentage **de
  ce seuil**.
- **Le seuil est rangé sur l'appareil** (`localStorage`, clé `obsia.seuil`) et ne part
  jamais au serveur. Il n'a **aucun défaut** : une valeur inventée alerterait pour une
  limite que personne n'a choisie. Le champ vide l'efface.
- **L'alerte se déclenche à 80 % du seuil**, donc avant la limite, et ne se tait pas quand
  le seuil est dépassé : elle change de mot. Elle **constate un compte** — elle ne commande
  aucun geste, et ne promet rien d'autre que ce que la tranche livre.
- **Le mode est lu sur le document** (`body[data-mode]`, clé `obsia.mode`, défaut
  `complet`). La règle « en mode simple, pas de jauge » est remplie ici ; c'est la **phase
  17** qui posera le geste de bascule, sans avoir à retoucher cette règle.
- **Un compte inconnu s'affiche `—`**, jamais `0` : un zéro se lirait « contexte vide » et
  n'avertirait jamais.
- Vérifié par `tests/test_jauge_de_contexte.py` (DOM simulé, et relevé de **ce qui
  part réellement** au modèle), puis dans un vrai navigateur sur la page servie : jauge
  hors du fil, `96 %` avec un seuil de 200 pour 191 caractères, alerte « approche » dans le
  fil alors que l'usage est **sous** le seuil, et jauge `display:none` en mode simple
  tandis que l'alerte reste.

---

### Ce que la phase 12 a construit (2026-10-17)

- **« Repartir à zéro » vit dans la barre d'état**, à côté de la jauge. C'est là qu'on
  lit le compte du contexte, donc là qu'on veut agir dessus ; et la barre accueille déjà
  un réglage à la main (le seuil). Le contre-argument est admis plutôt que caché : une
  barre d'état renseigne d'ordinaire, elle n'agit pas — mais ce n'est plus vrai depuis
  que le seuil y vit, et deux gestes au même endroit valent mieux qu'un troisième dans
  une barre supérieure déjà pleine.
- **Le geste ne demande rien avant.** Le cadrage en fait « le geste le plus proche de
  fermer puis rouvrir », et ajoute que « repartir à vide ne coûte rien » : une boîte de
  confirmation ferait de ce geste autre chose, et traiterait le fil comme un document à
  sauver alors que c'est le **carnet du chantier** qui garde ce qui compte. Le prix,
  assumé et écrit ici : **le fil effacé ne se relit pas**.
- **Ce que le geste ne touche pas compte autant que ce qu'il touche** : la session, son
  agent, son chantier et ses droits restent — même entrée, même identifiant — et le tour
  suivant part de là, sans rien redéclarer (critère 11).
- **La jauge ne retombe pas à `0`, elle retombe au corps de l'agent.** C'est ce qui part
  réellement au modèle quand le fil est vide : l'écrire ici empêche de prendre ce chiffre
  pour un défaut, et confirme la règle de la phase 11 — la jauge dit ce qui part, pas ce
  qu'on aimerait lire.
- **Il reste visible en mode simple**, à l'inverse de la jauge : ce n'est pas un repère,
  c'est un geste. Cacher le seul moyen de vider un contexte plein, dans le mode qui sert
  aux petites interactions, en ferait un piège.
- **Il est refusé pendant qu'un agent écrit** (409, la raison affichée dans la zone de
  refus). Vider le fil sous une réponse en cours la perdrait en silence : l'écran se
  viderait, puis le tour terminerait sur un document où il n'est plus. Le refus porte sur
  les tours qui tournent **maintenant** — un compteur en mémoire, qui oublie au
  redémarrage — et non sur un `termine: false` relu dans un document : celui-là n'a plus
  personne derrière lui, et le compter condamnerait la remise à zéro précisément dans le
  cas où elle est la seule issue.
- **Un évènement est publié** (`fil_reinitialise`) : un second appareil ne garde pas un
  fil qui n'existe plus.
- Vérifié par `tests/test_repartir_a_zero.py` (magasin froid pour la survie de la
  session, disque pour la persistance, refus déterministe par un faux modèle qui attend,
  ce qui part réellement au tour suivant), page rejouée comprise, puis dans un vrai
  navigateur sur la page servie.

### Ce que la phase 13 a construit (2026-10-18)

- **Un bouton « MCP » dans la rangée du haut**, à côté de Chantiers et Équipes, et un
  panneau qui liste **exactement** ce que le coffre déclare dans `OBSIA/IA/MCP/` — ni plus
  (aucun formulaire, aucune installation), ni moins (une fiche sans configuration est
  montrée, avec son bouton **inerte** et son explication en survol). Une fiche retirée du
  coffre disparaît sans qu'on ait rien à faire.
- **Chaque ligne dit trois choses** : le nom, la description du coffre, et l'état — inactif,
  actif et éprouvé, ou **muet avec la raison constatée** (« commande absente du PATH :
  npx », « ne répond pas sur 127.0.0.1:8080 »). Le mot « panne » n'y est jamais : un outil
  qui ne répond pas n'est ni l'interface ni le modèle qui tombent (US-24).
- **Un seul bouton par ligne**, Activer ou Désactiver, jamais les deux : l'état est dans le
  libellé, pas dans une case à cocher qu'on pourrait mal lire. Le geste n'écrit **que** dans
  le dossier de données de l'interface ; aucune fiche n'est touchée, et le pied du panneau
  le dit en une phrase plutôt que de le laisser deviner.
- **Rien avant qu'on l'ait décidé** : par défaut aucun serveur n'est actif. Embarquer un
  outil est une décision de l'utilisateur, pas un héritage de la première ouverture.

### Ce que la phase 21 a changé (2026-10-22)

- **Le panneau MCP contrôle, il n'active plus** : plus de bouton, chaque ligne dit
  « configuré, répond », « ne répond pas » avec sa raison, ou « configuration absente » ; le
  pied du panneau dit qu'un agent lancé sans version n'a aucun MCP.
- **Les MCP se cochent sur une version**, au module Agents : une case par MCP que l'agent
  déclare, aucune cochée au départ, une case **inactive** avec sa raison quand la
  configuration manque. Une version à fournisseur direct n'a pas de case, et dit pourquoi à
  la place. Un MCP tombé (fiche, gabarit, déclaration) est nommé sous la version, décoché.
  Ici, une case plutôt qu'un bouton : on choisit **plusieurs** outils pour une version, et
  l'état se lit d'un coup d'œil sur la ligne.
- **La version par défaut** se choisit en tête du module Agents ; un fil neuf s'ouvre sur
  elle. La version du fil se lit dans l'**invite de la zone de message** (« Lancer une
  tâche — version … »), pas sous le fil, qui ne garde que le contexte et ↻ (US-50).
- **L'effort de réflexion** se choisit sous les MCP de la version, dans une liste à quatre
  niveaux — aucun, faible, normal, élevé. Un niveau impossible reste **visible et inactif**, sa
  raison en survol (« inconnu tant qu'aucune session… », « n'expose pas ce réglage ») ; un
  niveau qui ne change rien le dit dans son libellé (sur un service compatible OpenAI, faible et élevé disent que sur llama.cpp
  l'effet dépend du modèle). Normal n'envoie
  rien : c'est le défaut du fournisseur.
- **Le mode simple ne montre ni le bouton ni le panneau** : c'est un outil d'atelier.
- Vérifié par `tests/test_mcp_declares.py` (fiches lues et nommées, fiche illisible nommée,
  traduction dans la forme ACP du protocole, coffre identique octet pour octet après
  activation comme après refus, état dans le dossier de données, agent qui relit ce qu'il a
  reçu, serveur muet nommé, page rejouée comprise), puis dans un vrai navigateur sur la page
  servie.

## 11. Les fichiers du coffre (US-37, critère 16)

Sous le panneau des serveurs, en **mode complet seulement**, un panneau pour **parcourir
les fichiers, ouvrir une note et copier son chemin**.

- **Lecture seule.** Ce n'est pas un éditeur : aucun geste n'y modifie, ne renomme ni ne
  supprime un fichier.
- Il montre **ce à quoi l'utilisateur a droit, pas ce qui existe sur la machine** — la même
  règle qui tient déjà pour un tiers (F3, Q3).
- **La lecture s'arrête à la racine du coffre** (cadrage, US-37) : `..`, les chemins
  absolus et les liens symboliques sont résolus **avant** le contrôle, et rien qui sorte de
  la racine n'est ni listé ni ouvert.
- Le **seul chemin d'écriture reste le fil** : on le demande à un agent, qui **agit
  lui-même** selon les règles du coffre — celles du **contrat** (`IA/system/VAULT-CONTRACT.md` :
  §2, où l'on a le droit d'écrire ; §5, le frontmatter ; §7.3, les zones autorisées ; §7.4, le
  preview et la traçabilité), pas d'un chapitre de cette note. L'interface ne transmet qu'un
  accord ou un refus : elle pilote, elle n'exécute pas.

### Ce que la phase 14 a construit (2026-10-18)

- **Un bouton « Fichiers » dans la rangée du haut**, après MCP — son entrée vit dans
  **Configuration** depuis la phase 27 (US-79), plus dans la barre du haut —, et un panneau qui montre le
  contenu d'un dossier du coffre — dossiers d'abord, puis fichiers, par ordre alphabétique
  sans que la casse décide. Chaque ligne porte **le nom et la taille** pour un fichier, rien
  pour un dossier : une information qu'on ne peut pas utiliser (la taille d'un dossier, qui
  n'est pas celle de ce qu'il contient) est une information qui trompe.
- **Remonter est un geste, pas une convention** : une ligne « ↰ dossier parent » avec le nom
  du parent, et à la racine pas de ligne du tout. La page ne fabrique **jamais** un `..` :
  elle redemande exactement le chemin que le serveur lui a rendu. Un chemin composé côté page
  serait un chemin que le serveur n'a pas validé.
- **Un fichier ouvert montre trois choses** : son nom et sa taille, son chemin **en clair et
  sélectionnable**, puis son contenu dans une boîte qui défile (un long fichier ne pousse pas
  la page). Deux boutons seulement : « Copier le chemin » et « Revenir au dossier ».
- **La copie ne ment pas, et elle essaie avant de renoncer.** `navigator.clipboard` n'existe
  qu'en contexte sûr ; l'interface est servie en HTTP sur le réseau local, donc le cas ordinaire
  est qu'il manque. La page essaie donc deux moyens dans l'ordre : l'API quand elle est là,
  puis la sélection du chemin suivie de l'ordre de copie, qui fonctionne encore en HTTP. Si les
  deux échouent, elle le dit — « Copie automatique indisponible ici : sélectionnez le chemin
  ci-dessus et copiez-le (Ctrl+C) » — le chemin étant de toute façon affiché en clair et
  sélectionnable. L'ordre de copie est déprécié : il n'est là que pour le cas que l'API refuse,
  et il est **prouvé dans le navigateur**, pas dans le harnais, qui n'a pas d'arbre DOM à
  interroger.
- **Le pied du panneau dit « Lecture seule : rien ici ne modifie le coffre ».** Ce n'est pas
  une précaution orale : il n'existe aucune route qui écrive, renomme ou supprime, et la page
  n'en appelle aucune — un `POST` sur ces chemins est une route inconnue.
- **Les entrées en point ne sont pas listées** (`.git`, `.obsidian`) : c'est l'état des outils,
  pas le contenu du coffre. C'est un choix d'affichage, dit comme tel — pas une mesure de
  sécurité.
- **Le mode simple ne montre ni le bouton ni le panneau** : le cadrage range l'accès aux
  fichiers du coffre parmi ce qu'il cache. Un bouton qui n'ouvre rien serait une porte peinte
  sur un mur, d'où les deux règles ensemble.
  Le navigateur a montré que la règle du panneau était **perdante** : le script l'ouvre par un
  `display: block` posé en ligne, et une déclaration en ligne bat la feuille de style — mesuré,
  le panneau restait `block` en mode simple dès qu'il avait été ouvert. La règle porte donc
  `!important`, et le défaut identique du panneau MCP (phase 13) est corrigé dans le même geste.
  Les deux règles sont désormais tenues par la suite, et pas seulement écrites.
- **Ce que le bouton coûte** : la rangée du haut gagne un sixième contrôle, et le débordement
  à 390 px déjà connu s'en trouve plus large — mesuré dans le navigateur à cette largeur :
  472 px sans le bouton, **556 px avec**, soit 84 px de plus (76 px de bouton et 8 px d'écart).
  Le correctif est **déjà diagnostiqué et
  rattaché à la phase 17** (`flex-wrap: wrap` sur la rangée, `grid-template-columns: minmax(0,
  1fr)` sur `main`) ; cette phase ne le corrige pas et ne prétend pas le contraire.
- Vérifié par `tests/test_fichiers_du_coffre.py` (rien ne sort de la racine, y compris par un lien
  symbolique ; la note relue est intacte par empreinte et par date ; un binaire ou un fichier
  trop gros est nommé avec sa raison ; aucune réponse ne révèle le chemin du coffre sur la
  machine ; la page rejouée sous `node` ne prétend pas avoir copié), puis dans Chromium sur la
  page réellement servie, coffre d'essai de quatre fichiers sous `/tmp` : le panneau s'ouvre,
  les dossiers passent avant les fichiers, un dossier s'ouvre par le chemin rendu par le
  serveur, la note s'affiche avec son chemin et son texte, un binaire est refusé en le nommant.
  Le contexte décide du moyen de copie, et les deux cas ont été vus : en `http://127.0.0.1`
  (contexte sûr) `navigator.clipboard` est un objet et « Chemin copié » suit une écriture qui a
  réussi ; sur l'adresse du réseau local il vaut `undefined`, la copie passe par l'ordre de
  copie et le message est le même — mais on ne peut pas relire le presse-papier depuis ce
  contexte pour le prouver davantage. La console ne signale aucune erreur. Le mode simple a été
  mesuré sur les deux panneaux, bouton et panneau `none`, et le retour au mode complet les rend
  `block`.

### Ce que la relecture de la PR #43 a changé (2026-10-18)

Trois points non bloquants relevés par le contradicteur, corrigés dans la même PR avant fusion.

- **Le plafond de 2 Mio se tient à la lecture, plus sur une taille demandée avant.** Le module
  demandait la taille (`getsize`) puis lisait le fichier entier : un fichier qui grossit entre
  les deux passait le refus et partait en entier — la promesse « 2 Mio » était rompue **sans
  refus nommé**, ce qui est la pire façon de rompre une promesse. Il lit désormais
  `TAILLE_MAX + 1` octets et refuse si la longueur dépasse : c'est la seule mesure qui porte sur
  le contenu réellement en main. Le message dit « plus de N octets » quand la taille exacte
  n'est pas connue, plutôt que d'inventer un chiffre.
  La suite le vérifie **en simulant la course** : un `os.path.getsize` menteur annonce un octet,
  le fichier en pèse 2 Mio de trop, et le refus doit tomber quand même.
- **Une seule règle d'appartenance**, `_est_dedans(racine_reelle, reel)`, employée par la
  résolution d'un chemin et par le listage d'un dossier. Deux copies de cette règle
  divergeraient à la première retouche, et on aurait des chemins qu'on ouvre et qu'on ne liste
  pas — une divergence invisible jusqu'au jour où elle surprend.
- **Le geste « remonter » est rejoué par une suite.** Il ne l'était pas : le serveur savait
  rendre le parent, mais une page qui aurait demandé le dossier **courant** au lieu du parent
  serait restée sur place sans qu'aucune suite ne proteste. Le contrôle vérifie que le clic sur
  la ligne parente redemande bien `?chemin=` (le parent, ici vide) et **pas** `?chemin=0-SAVOIRS`
  (le dossier qu'on quitte) ; éprouvé en cassant volontairement la page, puis restauré.

---

## 12. La création passe par le fil

Une **équipe**, un **skill**, une **fiche MCP** se créent en le **demandant à un agent** :
l'agent écrit le fichier selon ses règles. **L'interface n'offre aucun formulaire de
création et n'écrit rien.** C'est la règle déjà posée pour les MCP, étendue aux équipes.
Ce qu'un agent vient d'écrire **se montre** (relire le coffre).

Une équipe se lit comme une ligne par équipe, puis une **entrée de deux lignes** par agent —
le nom et son état d'un côté, le modèle et le rôle en dessous (§7).

**Où une équipe vit, et comment elle se rappelle** (phase 8). Une équipe est un
**fichier**, sous `0-PROJETS/OBSIA-UI/documents/équipes/`, dans le coffre : c'est ce
qui la fait survivre à l'interface, et ce qui la laisse corrigeable à la main. Le
format est celui des carnets — frontmatter du coffre — `nom`, `chantier`, et une
ligne par agent, `agent | fournisseur | modèle | rôle`, **dans l'ordre de
l'équipe**. `chantier` est le **carnet** du chantier visé : l'interface ne nomme un
chantier que d'une seule façon, partout.

Ce chemin n'est pas décoratif : `documents/` est une des quatre zones qu'un projet
a le droit d'écrire (`VAULT-CONTRACT.md` §7.3), et c'est là que se fait le geste
« une équipe se crée par le fil ». Le sous-dossier `équipes/` garde la frontière
nette — il n'y a pas à deviner, dans un dossier de documents, lequel est une
équipe.

**Rappeler** une équipe crée **une seule session** — un seul fil (§7) — qui porte
la composition enregistrée : ses agents, leurs fournisseurs et leurs modèles, dans
l'ordre, et son chantier. Ce qui est rangé est ce qui a été **enregistré** : une
requête ne corrige pas une équipe, elle la rappelle. Pour la modifier, on corrige
le fichier, puis on la rappelle. C'est la même règle que ci-dessus, vue de l'autre
bout : l'écriture appartient au fil, l'interface ne fait que lire.

Une équipe se désigne **par son nom** — c'est ce que la liste montre, et
l'interface n'a pas à connaître les chemins du coffre. Ce nom doit donc être
**unique** : deux fichiers qui le partagent rendent la seconde équipe
inatteignable. Le rappel est alors **refusé** (400), et le refus nomme les
fichiers en cause — parce que renvoyer la première par ordre alphabétique
rappellerait une équipe en croyant en rappeler une autre, en 201 et sans un mot.
C'est la seule erreur qu'on ne pardonne pas ici : elle a l'air de marcher. Le
geste reste juste, c'est la donnée qui est à corriger — on renomme l'un des deux
fichiers, et le rappel repasse. Le refus s'annonce dans la zone commune (§14) et le
panneau reste ouvert : depuis le 2026-10-16 le rappel d'équipe n'a plus de zone de
refus à lui, il est servi par le même mécanisme que **tous** les autres gestes — le
silence n'a pas de cas particulier.

---

## 13. Le terminal (US-16)

Un **module** (phase 20, tranche C1) : déclaré au registre comme les autres, son
entrée vit dans **Configuration** — plus dans la barre du haut —, et il s'ouvre dans
le tiroir temporaire. Jamais dans un parcours ; rien ne renvoie jamais vers lui.
Terminal éteint côté serveur, l'entrée et le module disparaissent ensemble.

Ce qu'il est, tel qu'il a été livré : le terminal **de Kev sur la machine d'hébergement**, pas un
terminal d'agent. Il s'ouvre en un geste, il exécute ce qu'on lui tape, et il
reste vivant quand on referme le tiroir — c'est en le rouvrant qu'on retrouve
son historique, rejoué depuis le début du tampon.

Il rend les couleurs et les lignes ; il **ne rend pas** les écrans plein écran,
et il le dit dans le tiroir même, pas dans un fichier de documentation que
personne ne lit devant l'écran : `vim` et `htop` ne s'afficheront pas. Ce qui
n'est pas rendu est ignoré franchement — un fond n'est jamais pris pour une
couleur de texte, un attribut non géré ne peint rien de travers — parce qu'un
terminal qui invente est pire qu'un terminal qui avoue.

Deux gestes distincts, nommés distinctement. **Ranger** — l'entrée Terminal de
Configuration choisie à nouveau, le ✕ du tiroir ou Échap : trois chemins, un seul
état — cache le terminal et coupe le flux de son écran, **sans tuer le shell** ;
rouvrir rejoue l'historique. Le bouton **Fermer** du panneau, lui, tue le shell. Un
terminal rangé n'est pas un terminal fermé, et l'interface ne confond jamais les
deux. Échap tapé **dans la saisie** du terminal appartient au shell : il ne range
rien.

Comme tout module, il fournit son **chargeur** à sa déclaration — lancer ou
retrouver le shell, rejouer l'écran — et ce chargeur remplit, il ne décide pas :
aucun chargeur n'ouvre un panneau, seul le geste le fait. Rangé pendant qu'il se
charge — par son entrée, par le tiroir ou par la disposition —, le terminal reste
rangé quand la réponse arrive, et le flux ouvert en retard est coupé à l'arrivée
de cette réponse — la garde ne joue que pour un chargeur qui répond ; rouvert
avant la réponse, il reste ouvert. (Quelques gestes du fil — choisir une session,
ouvrir un chantier, rappeler une équipe — cachent encore Chantiers et Équipes
directement, sans passer par le rangement ; sans effet tant que ces modules n'ont
rien à couper.)

Quand le shell sort de lui-même (`exit`), le tiroir reste ouvert et l'annonce —
« le shell s'est terminé — code 0 » — plutôt que de se taire ou de se refermer
sous les doigts. **Fermer** reste le geste qui range : il vide le registre même
si le shell est déjà mort. C'est le même bouton pour la même intention, et il
n'a pas à savoir dans quel état on le presse.

---

## 14. Les états, sans panique silencieuse (US-17/18/19, US-24)

Quatre états distincts, chacun disant **ce qui s'est passé** et **la seule chose à faire** :

| État | Ce qu'il dit |
| --- | --- |
| **vide** | Rien à montrer — et ce qu'on peut faire ensuite, en une phrase. |
| **attente d'une décision** | L'agent s'est arrêté avant d'agir. Le geste, et lui seul, est mis en avant : *Valider / Refuser* — jamais « continuer ». La carte reste encadrée tant qu'elle n'est pas traitée. |
| **travail en cours** | Ce qui se passe, en mots : chercher, écrire, attendre. **Jamais un pourcentage inventé.** C'est la ligne vivante du §8. |
| **échec** | Ce qui a échoué et la seule action utile ; le détail technique reste disponible, sans occuper la place. **Il nomme toujours ce qui ne répond pas** — voir le tableau ci-dessous. |

Quand aucune tâche n'est en cours, l'écran l'indique explicitement plutôt que de laisser un
espace vide sans explication.

Et « aucune session » ne sert qu'à **une** situation : quand il n'y en a réellement aucune
(US-6). Une session ouverte qui n'a pas encore de tour dit qu'elle est ouverte, et où
écrire. Jusqu'au 2026-10-16 la même phrase servait aux deux, et annonçait « Aucune session
en cours » juste après un envoi refusé — quand la session, elle, était bel et bien là.

**Un refus du serveur se dit, et à un seul endroit.** `appel` — le seul morceau de la page
qui connaît le code de la réponse — **lève** sur tout statut non-2xx : le corps d'un refus
n'est jamais rendu comme un résultat, donc aucun code en aval ne peut le prendre pour une
réussite. Tout ce qui suit un appel vit dans l'action que `tenter` enveloppe : vider le
champ d'instruction, fermer un panneau, changer de session. **Le champ d'instruction ne se
vide donc qu'après un envoi accepté** — c'est la seule ligne qui l'efface, et elle
s'exécute après l'accord du serveur. Avant, elle s'exécutait après un refus : on perdait
ce qu'on venait d'écrire, sans un mot.

Le refus s'affiche **hors du panneau de la session** : `rendreTache` remplace ce panneau
entier, et un refus écrit dedans disparaîtrait au premier rendu — c'est-à-dire avant
d'avoir été lu. Il nomme la raison venue du serveur, telle quelle ; si le corps n'est pas
du JSON (la page d'erreur d'un proxy), il nomme au moins le statut — « le serveur a refusé
(502) sans dire pourquoi » ; si le réseau n'a pas répondu, il dit qu'il n'a pas pu joindre
OBSIA-UI, ce qui est le cas « OBSIA injoignable » du tableau ci-dessous, **pas** le cas
« aucune session ».

Un panneau qui garde une liste (chantiers, équipes, nouvelle session) ne se ferme qu'après
l'accord du serveur : un refus le laisse en place, avec sa raison, et on corrige puis on
réessaie — sans avoir à rouvrir ce qu'on avait ouvert.

**Un échec nomme ce qui ne répond pas.** Le cadrage en distingue **quatre** — et les
confondre enverrait réparer la mauvaise chose, ce qui est toute la raison d'être de US-18 :
« afin de ne pas confondre une panne de modèle avec une panne de l'interface ».

| Ce qui ne répond pas | Ce que l'écran dit | Ce que ce n'est **pas** |
| --- | --- | --- |
| le **modèle** d'un agent (US-18) | il le nomme, tel quel | une panne de l'interface |
| **OBSIA ou le coffre** (US-18) | il nomme ce qu'il ne joint pas — le réseau privé | le cas « aucune session » |
| un **serveur MCP** activé (US-24, critère 10) | il le nomme | une panne de l'interface, ou du modèle |
| un **service vocal** (voix, brique externe) | il le nomme | un modèle injoignable |

L'interface reste **entièrement utilisable sans** les deux derniers : un serveur muet ou une
voix absente retirent un confort, jamais le travail. Seuls les deux premiers empêchent
d'avancer — et aucun des quatre ne se présente comme « une erreur » sans nom.

**Une équipe se lit agent par agent (US-9 / US-10 / US-19).** Une équipe rappelée n'est pas
une liste de noms : chaque agent est nommé sur **sa** ligne, avec **son** fournisseur et **son**
modèle (US-10 — l'interface ne rabat jamais un agent sur le modèle d'un autre), et avec **son**
état. Cinq états, aucun inventé :

| Ce que dit la ligne | Quand |
| --- | --- |
| *manque au coffre* | il n'y est plus, ou sa fiche ne se lit pas — un seul fichier mal formé rend le dossier illisible pour tout le monde |
| *travaille, sur son modèle* | un tour de **cet** agent n'est pas terminé — le tour porte son agent, donc un tour délégué allume le délégué, pas celui qui a délégué (US-10) |
| *a échoué* | son dernier tour est revenu avec une erreur |
| *a fini* | un tour de cet agent est revenu |
| *au repos* | l'équipe est rappelée, aucun tour ne le concerne — « prêt » ou « en attente » inventeraient une intention que personne n'a eue |

Cet ordre est celui du **calcul** : le premier qui s'applique gagne, et il n'est pas cosmétique
— un agent manquant n'est donc **jamais** dit « au repos ». L'un ne demande rien, l'autre
demande qu'on le remette dans le coffre.

La présence est calculée **fichier par fichier, mais lue en entier** : `lire_agent` parcourt
tout le dossier des agents, si bien qu'un **seul** fichier mal formé — frontmatter jamais
refermé, clé `name` ou `description` absente — fait lever pour **tous** les noms, y compris ceux
dont la fiche est intacte. L'écran dit alors « manque au coffre » de chacun : c'est la seule
réponse que cette liste sait donner, et elle est juste au sens qui compte — un agent dont la
fiche ne se lit pas ne recevrait aucun tour, et une équipe ne doit pas se croire complète.

Le serveur, lui, **répond**, sur **tous** les chemins qui lisent le coffre — et il **nomme le
fichier fautif**, parce qu'une erreur qui ne nomme personne ne se répare pas : « une fiche ne se
lit pas » laisse chercher à l'aveugle dans un dossier qui en compte des dizaines. C'est pourquoi
`lister_agents` ne laisse plus remonter les `ValueError` et `KeyError` telles quelles, mais les
enveloppe dans un type qui **porte le nom du fichier** (`vault.FicheIllisible`) et la raison en
clair (`la clé 'name' manque au frontmatter`). Les chemins distinguent ensuite ce qui n'a pas le
même sens : **400** quand l'agent demandé n'est pas au coffre — la requête se trompe —, **500**
quand le coffre ne se lit pas — la requête n'y est pour rien. La lecture d'une session, elle,
garde son verdict unique : « manquant », pour les trois pannes du coffre, parce que pour l'écran
elles veulent dire la même chose.

Et ce qui n'a été anticipé nulle part ne tombe plus dans le vide : un dernier filet entoure
`do_GET` et `do_POST`, pour qu'une exception imprévue se solde par un **500 avec un corps** — la
trace partant sur la sortie d'erreur, un 500 muet côté serveur serait aussi aveugle que la
connexion coupée qu'il remplace. Il ne se substitue pas aux rattrapages précis, il les
complète : eux seuls savent **quoi** nommer. Deux cas où le filet mentirait s'il était seul y
sont distingués — une connexion refermée par le client n'est pas un incident et ne laisse pas de
trace, et un corps qui n'est pas du JSON est une faute du **client**, qui reçoit un **400**,
jamais un 500. Une panne du coffre ne doit pas se confondre avec une panne du réseau, ni une
faute du demandeur avec une panne du serveur.

Le nom de chaque agent vient d'un **fichier du coffre**, que la page ne tient pas : il part
donc dans un attribut (`data-agent`), où il s'échappe **comme attribut** — jamais comme du
texte. Un guillemet non échappé y refermerait l'attribut et ferait du reste du nom du balisage,
donc un gestionnaire d'évènement exécutable dans une page qui porte son jeton d'API.

La couleur suit la règle du §3, rien de plus : **vert** pour un tour fini (*ça marche*),
**ambre** pour un agent qu'on ne joint plus (*ça attend une décision* — remettre le fichier ou
corriger l'équipe), **rouge** pour un échec. Le repos et le travail en cours n'en portent
aucune : les colorier serait décorer. L'alerte d'équipe incomplète est **ambre** pour la même
raison — elle demande une décision, elle ne signale pas une panne.

La présence vient du **serveur** et elle est **relue du coffre à chaque appel** — jamais
recopiée dans la session : un agent effacé après le rappel est nommé absent sans qu'on
redémarre quoi que ce soit. Un agent manquant n'est d'ailleurs pas seulement marqué, il est
**nommé**, et l'interface dit qu'elle ne laissera pas démarrer l'équipe tronquée en silence
(US-19) — l'apprendre au moment d'envoyer serait trop tard, on aurait laissé croire l'équipe
entière. Le refus, lui, vient du serveur : confier un tour à un agent absent répond 400 en le
nommant.

---

### 14 bis. La version de l'agent et la reprise (phase 27, US-77, US-82, US-83)

- **La barre du haut porte l'étiquette de la conversation ouverte** — le projet, suivi
  du nom de la conversation quand il en dit plus (ni le projet, ni le nom automatique
  « agent — date ») ; « Projet : » en infobulle et en nom accessible. Il n'y a plus de
  menu des conversations (US-85) : on les choisit au panneau Conversations, où un projet
  qui en a plusieurs les déplie sous lui. La barre ne porte **rien d'autre** : le choix de
  version en est sorti (US-82 amendée le 2026-11-04).
- **Le choix « version : … » vit dans le menu « + »** (amendé le 2026-11-16), à gauche
  d'« Envoyer », avec le **niveau d'autorisation** : une seule ligne sous la saisie —
  « + », Envoyer, micro, Arrêter, carrés de 44 px autour d'Envoyer qui prend le reste —
  et le fil gagne la hauteur de l'ancienne rangée (553 → 590 px visibles à 390×844). Le
  menu suit le motif des autres (`aria-expanded`/`aria-controls`, Échap rend le focus au
  « + », clic dehors, flèches d'un choix à l'autre) ; répondre à la question de reprise ne
  le ferme pas. Il liste **toutes les versions
  de l'agent de la conversation, tous outils confondus** ; il est **caché** quand il n'y a
  rien à choisir (une seule version, déjà la version courante) et sur une équipe rappelée.
- **Sous les versions, une ligne « Modèle : … ▾ »** (cadrage des versions d'agent,
  2026-12-09) : dépliée, les modèles favoris choisis au panneau Fournisseurs. Choisir
  change le seul modèle — la version garde MCP, effort, terminal et niveau — avec la
  même question de reprise ; le titre dit alors que la version garde ses réglages
  — sauf sur une version au modèle vide (« défaut de l'outil »), où un modèle choisi
  ne se distingue pas du défaut retenu au premier tour : écart accepté. Un
  favori qui ouvrirait un terminal à un MCP réservé sans shell est grisé
  (`aria-disabled`), sa raison dessous. Sans favori, un lien ouvre Fournisseurs.
  Cachée pour une équipe rappelée.
- **Le micro est toujours visible**, entre Envoyer et Arrêter : grisé (`aria-disabled`,
  pas `disabled`, pour que survol et toucher l'expliquent) quand aucun service de
  reconnaissance vocale n'est configuré — avec le lien « Régler la voix » — ou hors
  contexte sûr (« la dictée demande HTTPS »). Configuration → Voix règle STT et TTS ;
  le texte du fil passe de .92 à .86rem.
  Sa visibilité réelle est vérifiée par une suite de page : la géométrie se mesurait en
  forçant le sélecteur visible, ce qui ne prouvait pas que la page l'affiche.
- **Sur un fil non vide, choisir une version ouvre une question en pleine largeur sous la
  rangée** : « Continuer la conversation » (accent, focus posé dessus), « Repartir avec un
  contexte vierge », « Annuler ». Échap vaut « Annuler » ; à la fermeture, le focus revient
  au choix de version ; changer de conversation la referme. Un texte, pas une modale : rien
  ne bloque l'écran, et la question dit ce qui part (la transcription, sans le raisonnement).
- Ce qui s'est passé se lit **dans le fil**, comme tout avis : « Reprise : n échanges sur m
  transmis… » ou « Session neuve : … ».

### Le menu Conversations (2026-12-19, US-100 à US-109)

Aperçu : `docs/design/apercu-menu-conversations.html`, captures dans `docs/design/captures/menu-conversations-*.png` ; vu et validé par Kev le 2026-12-19.

| Élément | Police | Taille | Couleur |
| --- | --- | --- | --- |
| Titre du module « Conversations » | Space Grotesk 700 | 1.25rem / 1.25, sans capitales | `--text` |
| Titre de section | Space Grotesk 600 | .95rem / 1.3, trait `--line-strong` dessous | `--text` |
| Nom de projet | Inter 600 | .875rem / 1.35 | `--text` |
| Nom de conversation | Inter 500 | .875rem / 1.35 | `--text` (`--accent` si courante) |
| Horodatage, agent, compte | JetBrains Mono 400 | .72rem / 1.45 | `--text-muted` |

Le titre de section gagne ainsi sur le nom qu'il coiffe : avant, il avait la taille et la couleur de l'horodatage. Le chevron (▾ / ▸) et le compte de la section se placent sur la ligne du titre. Un nom long passe à la ligne, jamais coupé par « … » ; l'horodatage, sous chaque nom (session comprise), commence où commence le texte du nom.

**Un symbole d'état, une forme** — 14 px, à gauche du nom, place réservée même au repos pour que les noms restent alignés ; la couleur n'en porte jamais seule le sens :

| État | Forme | Couleur |
| --- | --- | --- |
| `attend` | pastille pleine, « ! » évidé | `--warn` |
| `echec` | triangle au trait, « ! » | `--error` |
| `travaille` | arc qui tourne sur un cercle pâle ; immobile sous `prefers-reduced-motion` | `--accent` |
| `nouvelle` | petit point plein | `--accent` |
| `repos` | rien | — |

Le sens se dit par `aria-label` et `title` du symbole — « t'attend », « a échoué », « travaille », « nouvelle réponse » ; aucune légende permanente dans le menu. La ligne d'un chantier porte le plus urgent de ses conversations ; une conversation dépliée sous lui suit la même ligne que les autres : symbole, nom, horodatage dessous (M2).

**Une ligne par carnet** (M3, US-104) — sous « Chantiers en cours », chaque projet est un **titre** : symbole le plus urgent de ses carnets, nom (Inter 600), « N carnet(s) ouvert(s) » dessous. Depuis US-110, cette ligne est un bouton sans fond précédé d'un chevron `--text-muted` (▸ replié, ▾ déplié, comme les plis du fil) : elle replie ses carnets, repliés par défaut ; 44 px au téléphone. Sous lui, en retrait derrière un filet `--border` qui passe sous le symbole du projet, une ligne par carnet ouvert : le symbole de sa conversation, le titre du carnet (cliquable : sa conversation, ou une neuve), « agent · date » ou « agent · aucune session » dessous, puis l'icône de fichier « Lire le carnet » et, s'il a sa conversation, renommer et supprimer. Le carnet est l'unité ; le projet n'est que son contexte.

**« Projets en attente »** (M5, US-106) — après « Chantiers en cours », absente sans projet en attente. Son titre de section est un bouton (chevron ▸/▾, compte en mono à droite), replié par défaut. Chaque projet, par son nom seul (Inter 600) ; un clic ouvre sa page. 44 px au téléphone pour le titre et les projets.

**La page d'un projet** (M7, US-125) — un écran plein au téléphone, le tiroir au bureau : le même parcours. Le nom du projet (Space Grotesk 700), puis **une question à la fois** : « Avec quel agent ? », une ligne par agent sur toute la largeur (52 px), son nombre de versions à droite, les agents sans version en dernier, grisés et sans bouton ; puis l'agent choisi avec « Changer », et « Avec quelle version ? », l'outil et le modèle en mono sous le nom. Toucher une version ouvre la conversation. Un refus se lit dans la page. Au téléphone, ‹ rend les conversations. Dessous, « Réglages du projet » ouvre trois **sous-menus repliables** (O3), des `<details>` natifs au titre de section, 44 px, chevron ▸/▾ : **Équipe**, déplié, et **Sous-agents**, replié — la version proposée quand un agent délègue sans en nommer une ; le troisième, **Contexte**, replié, porte le seuil de réinitialisation (O3b, US-114) : un nombre en %, « Enregistrer », et un avertissement sous 30 %. La coupure se lit dans le fil en une ligne discrète, celle du rattachement (US-115). Même liste dans les deux premiers (O1, US-112) : une ligne par agent, la version sur laquelle ses carnets s'ouvrent en mono sous son nom, son état à droite (« par défaut », « réglée », « indisponible ») ; puis ses versions, « Version par défaut » en tête, « ✓ Réglée » sur la bonne. Un projet ouvert arrive directement sur l'équipe, par le bouton aux deux curseurs de sa ligne de « Chantiers en cours » ou par son nom en haut de la conversation (bouton au téléphone et au bureau, 44 px au doigt) ; sans projet, le titre ouvre toujours les conversations au téléphone. ‹ rend l'écran d'où l'on vient. Un carnet ouvert hors équipe le dit en tête du fil. Aperçu : `docs/design/apercu-page-projet.html`, vu et validé par Kev le 2026-12-24.

*Pourquoi une page* : le sous-menu tenait projet, agent et versions dans la largeur du menu ; au téléphone, trois colonnes de texte écrasé.

## 15. Ce qui est conventionnel

- **Trois zones** — une colonne de contexte, le contenu au centre, une colonne de détail :
  c'est ce que fait tout poste de travail (éditeur, messagerie). On ne l'apprend pas.
- Colonne de gauche repliable, contenu limité à une largeur de lecture, barre de saisie en
  bas.
- Un **bouton principal plein**, un **bouton secondaire en contour**. Le contour ne crie pas.
- Le raisonnement se replie en `<details>` **natif** : accessible au clavier sans une ligne
  de script.
- Le **monospace** pour les chemins, les modèles, les heures, les identifiants — comme dans
  un éditeur de code.
- Barre latérale repliable sous 900 px, masquée sous 700 px ; la barre d'état ne disparaît
  jamais. *(Depuis le 2026-12-08, cette ligne et celle des trois zones ne valent plus qu'au
  bureau : sous 900 px, c'est la coque du téléphone du §1 bis.)*
- L'**anneau de focus** visible partout.
- Au téléphone (§1 bis), une **barre d'onglets en bas**, des écrans pleins avec un retour à
  gauche et des cibles de 44 px : c'est ce que fait toute application de téléphone, on ne
  l'apprend pas non plus.

---

## 16. Ce qui est pris comme risque

### 1. Le fil est un dialogue en bulles (phase 27, US-84 — remplace « un registre »)

*Jusqu'à la phase 27, le fil était un registre de blocs pleine largeur, et le message
envoyé n'y apparaissait pas. Kev a demandé un dialogue (retour du 2026-10-28), maquette validée.*

Vos messages sont **au bord gauche** du fil, dans une bulle bleutée, ouverte par
`Vous · heure` ; ceux de l'agent sont **à droite, décalés du bord** (6 %, 4 % au
téléphone), dans une bulle sombre ouverte par `agent · heure` (« délégué » pour un tour
confié), raisonnement replié puis réponse. Les avis de l'interface (changement de
version, reprise, session neuve) passent **entre** les bulles, en pastille centrée : ce
n'est la parole de personne. Le fil occupe toute sa colonne ; la largeur de lecture est
bornée par les bulles (560 et 680 px).

- **Gagné** : on relit ce qu'on a demandé, et qui parle se voit à la position autant qu'à
  l'en-tête, qui reste écrit.
- **Payé** : sur très grand écran, l'espace entre vos bulles et celles de l'agent est
  large ; plusieurs agents dans un fil se distinguent par leur en-tête, pas par la couleur
  (le §2 tient toujours).

> **Amendé le 2026-12-08 (§1 bis).** Au téléphone (moins de 900 px), le sens s'inverse :
> vos messages à droite, l'agent en pleine largeur — décision de l'utilisateur. Ce qui
> précède vaut pour le bureau.

### 2. Un seul accent, et jamais pour identifier un agent

L'accent ne marque que ce sur quoi on peut agir : bouton principal, session active, anneau
de focus. Les agents se distinguent par leur **nom en monospace**, pas par une couleur —
aucune pastille colorée par agent.

- **Gagné** : on sait toujours, d'un coup d'œil, ce qui est cliquable et ce qui est
  information ; et le jour où le coffre comptera douze agents, rien à redessiner.
- **Payé** : dans une équipe de cinq agents, ils se ressemblent au premier regard — il faut
  lire les noms. C'est assumé : la reconnaissance par couleur ne passe pas l'épreuve du
  daltonisme.

### 3. Trois polices plutôt qu'une

Space Grotesk pour le titrage, Inter pour le texte, JetBrains Mono pour les données.
**Gagné** : une identité propre et la distinction immédiate entre une donnée et une phrase.
**Payé** : trois polices à garder cohérentes — atténué par l'auto-hébergement, qui évite
toute dépendance réseau.

### 4. L'équipe se suit à deux endroits, pas dans une vue d'ensemble

Qui travaille se lit dans le **panneau de l'équipe** ; ce qui se dit se lit dans le **fil**.
Il n'y a **pas** d'écran « vue d'ensemble » qui montrerait, côte à côte, les tours de tous
les agents. **Gagné** : un seul fil à suivre, et un état par agent toujours au même endroit ;
**payé** : pour savoir ce que deux agents ont dit **au même moment**, il faut lire l'ordre du
fil — le fil dit `2 agents travaillent` et nomme, mais ne dessine pas deux colonnes.

### 5. Un contrôle libellé ne montre son cadre qu'au survol ou au clavier

Le trait franc (3,62:1) est réservé à ce que **rien d'autre ne désigne** : la zone de saisie,
la bascule de mode. Les boutons qui portent un libellé — `☰ Chantiers`, `Serveurs`,
`›_ Terminal`, `Refuser` — gardent le filet à 1,74:1 au repos et ne prennent le trait franc
qu'au survol ou au clavier. **Gagné** : la barre reste une ligne de texte, pas une grille de
boîtes, et c'est ce qui donne à l'écran son calme. **Payé** : sur un écran médiocre, au
repos, ces boutons se lisent comme du texte ; et **au doigt il n'y a pas de survol**, donc le
pari ne tient pas du tout. Assumé pour un outil de bureau piloté au clavier ; **à rouvrir
avant toute utilisation tactile**, et c'est le premier point à revoir si Kev ouvre
l'interface sur une tablette.

> **Rouvert le 2026-12-08 (§1 bis).** L'interface sert surtout au téléphone : sous un
> pointeur grossier, les contrôles libellés portent le trait franc **dès le repos**. Le
> pari tient toujours à la souris.

---

## 17. Aperçu

`docs/design-preview.html` — spécimen de typographie, nuancier et ses contrastes mesurés,
échelle de densité, barème de mouvement, **quatre maquettes** (mode complet, mode simple,
deux agents d'une même équipe en même temps, le raisonnement déplié), les quatre états, et
les sections de verdict ci-dessus.

Captures committées dans `docs/design/` : `apercu-mode-complet.png`,
`apercu-mode-simple.png`, `apercu-equipe-2-agents.png`, `apercu-raisonnement.png`,
`apercu-telephone-mode-complet.webp` et `apercu-telephone-mode-simple.webp` — les deux
dernières sont **l'app seule**, sans le chapeau de la maquette, dans un cadre de 390 × 844
(un écran de téléphone réel), et leur nom dit laquelle des deux maquettes elles montrent.
C'est la barre d'état — jauge, « Repartir à zéro », bascule de mode — qui impose ce cadrage :
à 780 px de haut, elle restait sous la ligne de coupe (l'app fait 801 px de haut à 390 px de
large). Toutes sont lisibles depuis un téléphone sans ouvrir l'aperçu sur la VM.

Elles se **régénèrent** avec `docs/design/capturer.py`, qui porte la recette (largeurs
1280 px et 390 px, image = la section exactement, pour le téléphone l'app seule dans un
écran de 844 px) et
la relit à chaque exécution : il mesure la section dans le navigateur, prend l'image à
cette hauteur, relit l'en-tête du fichier produit, refuse une image rognée, et **échoue**
si la typographie de l'aperçu n'est pas rendue. `--verifier` dit seulement si les images
du dépôt sont à jour. Il n'est **pas** branché sur la CI — il faudrait un Chromium sur le
runner : c'est un outil d'entretien, à relancer à la main quand l'aperçu change. Deux
exécutions de suite donnent des fichiers identiques octet pour octet (vérifié le
2026-10-17) ; le WebP du téléphone demande Pillow, et le script le dit si Pillow manque
plutôt que de sauter une image.

Origine : peau validée par l'utilisateur le 2026-09-12 (note précédente, écrite sous l'ancien nom `obsia-link`).
Réécrit le 2026-10-15 pour OBSIA-UI ; les points tranchés par l'utilisateur ce jour-là —
jauge retirée en mode simple, création par le fil, accès fichiers en lecture seule, puis le
suivi d'une équipe à deux agents et la divulgation du raisonnement et des actions — sont
intégrés au §7, §8, §9, §10, §11 et §12.

**Puis, le même jour**, la décision de Kev sur le mode simple : *il ne **choisit jamais de
chantier** — le fil part du coffre, sur `assistant`, et c'est la demande qui amène l'agent qui
convient*. C'est ce qui a déplacé le §9 et la maquette du mode simple : le « chantier tenu en
coulisse » ne vaut qu'en **basculant** depuis le mode complet, pas au **premier fil**. Cette
maquette se regarde en capture de bureau (`apercu-mode-simple.png`) **et sur un écran de
téléphone** (`apercu-telephone-mode-simple.webp`) : c'est le mode qu'on ouvre depuis un
téléphone, la seconde image le montre dans son cadre réel plutôt que dans une colonne de
1280 px.

**Et une dernière relecture, le même jour encore**, sur ce qu'une **réouverture** rend dans ce
mode. Le cas — travailler dans un chantier, basculer, fermer, rouvrir en mode simple — n'était
couvert par aucune des trois règles, et les deux lectures se payaient : soit on se rouvre dans un
chantier (contre US-35), soit on perd le fil qu'on venait de tenir, dans un mode qui n'offre
aucun chemin pour aller le rechercher. Or la bascule **ne change pas de session** — elle change
ce qui est montré. C'est donc **le fil où l'on était** qu'une réouverture rend, chantier compris,
et le mode simple ne le **nomme** jamais, ni pour l'annoncer ni pour le nier. Le §9, US-1, US-3,
US-35, US-36 et les critères 3 et 15 le disent maintenant de la même façon.
