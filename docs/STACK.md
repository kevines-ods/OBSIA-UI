# Stack — obsia-link

## Critères retenus et leur poids

| Critère | Poids | Pourquoi ce poids |
| --- | --- | --- |
| Reprise en main | Très fort | connaissances de codage modestes — le code doit rester lisible et modifiable sans l'agent |
| Entretien | Très fort | leçon directe d'un projet précédent (AIo) : moins de pièces, moins de dérive |
| Infrastructure | Fort | Docker déjà installé sur le poste (CachyOS), et une VM Fedora dédiée à l'IA existe sur l'hôte Proxmox pour l'hébergement final |
| Licence | Fort | non négociable, mais peu discriminant : tous les candidats sont libres |
| Dépendances | Moyen-fort | cohérent avec la volonté explicite d'alléger l'interface au strict nécessaire |
| Sortie de secours | Moyen | projet de taille réduite, un mauvais choix coûte peu à défaire |

## Candidats confrontés

| | Python + SSE, sans build (le plus ennuyeux) | Rust + Tauri | Node.js/TypeScript |
| --- | --- | --- | --- |
| Licence | libre | libre | libre (majorité des bibliothèques) |
| Entretien | peu de pièces : un serveur HTTP, du HTML/JS servi tel quel, pas de build front | plus de pièces : toolchain Rust + Tauri + build front à surveiller | dépend fortement du framework et du nombre de paquets tirés |
| Reprise en main | le plus lisible pour quelqu'un qui bricole sans en faire son métier | courbe d'apprentissage nettement plus raide (borrow-checker) | lisible, mais l'écosystème npm évolue vite et déroute qui n'y baigne pas |
| Infrastructure | s'empaquette en conteneur Docker trivial, déployable sur la VM Fedora dédiée à l'IA | produit un binaire desktop natif — ne répond pas nativement au besoin d'un accès identique PC/téléphone | conteneurisable aussi facilement que Python |
| Dépendances | minimales : bibliothèque standard ou serveur HTTP très léger, zéro étape de build front | lourdes : cargo + npm + Tauri CLI | npm apporte vite des dizaines de paquets transitifs |
| Sortie de secours | abandon = un script Python, facile à jeter ou reprendre | coûteux : compilation, bundling, deux écosystèmes à la fois | simple, mais dette npm à trier en cours de route |

## Décision

**Python**, servi en HTTP avec un flux SSE (Server-Sent Events) pour l'état en direct, HTML/CSS/JS servis tels quels — aucun framework front, aucune étape de build. Aucune base de données : une session est modélisée comme une **suite ordonnée de tours** (instruction, raisonnement, réponse), tenue en mémoire côté serveur, avec une sauvegarde légère en fichier JSON pour survivre à un redémarrage du service.

Ce modèle en suite de tours — plutôt qu'un état unique qui s'écraserait à chaque nouvelle tâche — est décidé maintenant volontairement : une tâche courte n'a qu'un tour, une tâche longue (construction via le bâtisseur, dépannage à plusieurs étapes) en accumule plusieurs. Le coût est le même à écrire dans les deux cas ; le reporter aurait forcé une réécriture du modèle le jour où une tâche longue se présente, au lieu d'un simple ajout d'écran (le défilement des tours précédents, prévu dans le plan de livraison).

Raison principale : c'est le patron déjà éprouvé par un projet précédent (AIo), qui fonctionnait — la leçon retenue n'était pas que Python ait échoué, mais que trop de fonctionnalités avaient été empilées sans cadrage. En gardant le périmètre resserré validé au cadrage (une session, un agent, un modèle, un état visible), cette pile reste petite et lisible par une personne aux connaissances de codage modestes.

**Hébergement.** Développement et premiers tests sur le poste de travail (CachyOS, Docker déjà installé). L'hébergement visé à terme est la **VM Fedora** dédiée à l'IA sur l'hôte Proxmox — séparée de la VM Debian, qui reste réservée aux conteneurs personnels et divers. Le service se conteneurise avec Docker, cohérent avec l'infrastructure Traefik déjà en place, sans la mélanger à d'autres usages.

**Exception à « aucune dépendance » : la génération du QR code d'appairage** (tranche 1c). Deux options pesées à ce moment précis : écrire un encodeur QR à la main (correction Reed-Solomon comprise), ou ajouter `segno` — bibliothèque Python pure, sans sous-dépendance, déjà validée par l'usage qu'AIo en avait fait (porte 1, « à reprendre »). Un encodeur écrit à la main serait plus fragile et plus difficile à vérifier soi-même qu'une bibliothèque éprouvée — contraire au critère « reprise en main » qui pèse le plus lourd dans ce projet. `segno` est retenu, listé dans `requirements.txt`, pour cette seule fonctionnalité.

## Ce que ça coûte

Pas de composants tout faits façon framework : le petit serveur HTTP/SSE s'écrit à la main plutôt que de s'appuyer sur un cadriciel qui masquerait ce qu'il fait. C'est un choix délibéré — moins de dépendance, plus de lignes à comprendre soi-même — mais ça veut dire qu'aucune commodité de framework (routage déclaratif, ORM, etc.) n'est disponible d'office.

Signe qu'il faudrait revenir sur ce choix : si le projet grossit au point qu'un serveur HTTP fait à la main devient plus difficile à maintenir qu'un cadriciel léger l'aurait été — à ce moment-là, rouvrir la décision plutôt que continuer à empiler.

## Ce qu'on a écarté, et pourquoi

- **Rust + Tauri** : repris de l'expérience `ObsiaUi`. Écarté parce qu'il produit un binaire desktop natif, qui ne répond pas nativement au besoin central du projet (un accès identique depuis le PC et le téléphone) sans construire malgré tout un serveur séparé pour le mobile — et parce que la courbe d'apprentissage de Rust va à l'encontre du critère « reprise en main ».
- **Node.js/TypeScript** : écarté faute d'avantage net sur Python pour cet usage, et parce que l'écosystème npm introduit plus de dépendances transitives à surveiller dans la durée.
- **Une base de données (SQLite, comme dans AIo)** : écartée parce que le cadrage exclut un historique **persistant, rejouable entre sessions** — pas la suite des tours d'une session **en cours**, qui reste un objet léger. Un fichier JSON par session suffit ; aucun besoin d'un SGBD pour une donnée qui ne survit pas à la fermeture de la session.
