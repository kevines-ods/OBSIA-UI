# Design — obsia-link

## Direction
Sobre, épuré, sombre — un tableau de bord technique, pas une application grand public. L'attention va au contenu (l'état d'une tâche, ce qui attend une validation), jamais à la décoration.

## Typographie
- **Titrage** : Space Grotesk (500/700) — une identité propre, distincte d'un dashboard générique.
- **Texte** : Inter (400/500/600) — lisible, standard, sans risque.
- **Données** : JetBrains Mono (400/500) — pour le raisonnement, les chemins de fichiers, l'état technique ; marque visuellement la différence entre une donnée brute et une conversation.

Les trois polices sont auto-hébergées dans `docs/assets/fonts/` (variables, sous-ensemble latin) — aucun appel à un service tiers au chargement.

## Couleur
Mode sombre par défaut, une seule couleur d'accent, plus trois couleurs sémantiques.

| Rôle | Hexadécimal |
| --- | --- |
| Fond | `#0B0E14` |
| Surface (panneaux) | `#131720` |
| Surface secondaire | `#1A1F2B` |
| Bordure | `#232838` |
| Texte principal | `#E6E8EC` |
| Texte atténué | `#8B93A7` |
| Accent | `#6C8EFF` |
| Succès | `#34D399` |
| Attente (action à valider) | `#FBBF24` |
| Erreur | `#F87171` |

Contraste vérifié (WCAG, ratio contre le fond `#0B0E14`) : texte principal ≈ 15.7:1, texte atténué ≈ 6.3:1, accent ≈ 6.4:1 — tous au-dessus du minimum AA (4.5:1) pour du texte normal. Sur un bouton d'accent, le texte est en `#0B0E14` (foncé sur clair) plutôt qu'en blanc, pour garder un contraste élevé.

## Densité
Unité d'espacement de base : 8px (`--space-2`), déclinée en `4/8/16/24/32px`. Densité modérée, pas ultra-compacte : l'usage inclut le téléphone (US-2 à US-4), où des zones tactiles trop serrées deviennent difficiles à toucher.

## Mouvement
Fonctionnel uniquement, jamais décoratif. Un repli (`<details>`) s'ouvre et se ferme sans animation superflue ; l'apparition d'une action en attente peut être signalée par une transition discrète, pour attirer l'œil sans exiger de son ni de popup — utile pour un coup d'œil rapide depuis le téléphone.

## Conventionnel
- Fond sombre avec une seule couleur d'accent — le patron dominant des outils techniques, cohérent avec la direction.
- Une police sans-serif généraliste (Inter) pour le texte courant.
- Un espacement régulier sur une seule unité de base — facile à maintenir sans expertise front-end.

## Pris comme risque
1. **Une police de titrage distincte** (Space Grotesk) plutôt que la même famille partout. Gagné : une identité propre. Coûté : une police de plus à garder cohérente — atténué par l'auto-hébergement, qui évite toute dépendance réseau.
2. **Une police à chasse fixe dédiée** (JetBrains Mono) pour le raisonnement et les données techniques. Gagné : la distinction immédiate entre une donnée et une conversation, ce qui sert directement US-8. Coûté : une troisième police, possiblement superflue si une lecture plus uniforme est préférée à l'usage.

## Structure d'écran — une tâche à la fois
Le premier jalon n'affiche jamais plusieurs tours simultanément : une ligne de saisie lance une tâche, la tâche s'affiche seule, son raisonnement (s'il existe) est replié par défaut (`<details>`, natif, sans script) directement sous elle — jamais dans un panneau séparé qui vivrait indépendamment. Une action en attente de validation se présente comme une carte distincte, encadrée en couleur d'attente, avec ses deux actions (Valider / Refuser) toujours visibles tant qu'elle n'est pas traitée (US-3, décision produit du cadrage).

Ce choix visuel reste valable au-delà du premier jalon : une tranche ultérieure ajoutera le défilement des tours précédents d'une même session (nécessaire aux tâches longues — construction via le bâtisseur, dépannage à plusieurs étapes), en réutilisant le même motif de repli par tour plutôt qu'un panneau de raisonnement global. Le modèle de données le permet déjà (`docs/STACK.md`) ; seul l'écran s'enrichit.

## Sélecteur de sessions (US-11)
Plusieurs sessions actives se listent sobrement dans la barre du haut — à côté du nom de l'agent et du badge de modèle déjà présents sur la maquette — sans ouvrir un second écran ni dupliquer la structure « une tâche à la fois » : choisir une session dans la liste affiche sa dernière tâche, exactement comme le montre la maquette actuelle. Aucune session active ne se ferme ni ne perd son état parce qu'une autre est consultée.

## État vide (US-6)
Quand aucune tâche n'est en cours, l'écran l'indique explicitement (« Aucune session en cours. Démarrez-en une pour voir son état ici. ») plutôt que de laisser un espace vide sans explication.

## Aperçu
`docs/design-preview.html` — spécimen de typographie, nuancier, et une maquette de l'écran réel (tâche en cours, raisonnement replié, action en attente, état vide). Vu et validé par l'utilisateur le 2026-09-12, après deux itérations : séparation du raisonnement de la réponse, puis simplification à une tâche à la fois plutôt qu'un fil à plusieurs tours pour ce premier jalon.
