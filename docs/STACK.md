# Stack — OBSIA-UI

Décision prise le **2026-10-14**, après le cadrage (`docs/CADRAGE.md`). Elle ne se
rejoue pas à chaque tranche : les signes qui diraient qu'il faut y revenir sont
rassemblés en fin de document.

## Critères retenus et leur poids

Écrits **avant** de regarder les candidats, pondérés d'après le profil de
l'utilisateur (`0-PERSONNELS/profil-utilisateur.md`).

| Critère | Poids | Pourquoi ce poids |
| --- | --- | --- |
| **Reprise en main** | Très fort | connaissances en codage modestes, de son propre aveu : le code doit rester lisible et modifiable sans l'agent |
| **Entretien** | Très fort | leçon du projet `AIo` — moins de pièces, moins de dérive ; et l'utilisateur travaille souvent depuis son téléphone, donc rarement disponible pour réparer |
| **Infrastructure** | Fort | l'infrastructure existe déjà (VM Fedora dédiée à l'IA, VM Debian + Traefik, Docker sur le poste, tailnet) : une pile qui s'y insère sans ajouter de brique part avec un avantage réel |
| **Licence** | Fort, peu discriminant | orientation open source assumée ; non négociable, mais tous les candidats sérieux sont libres |
| **Dépendances** | Moyen-fort | volonté explicite d'alléger l'interface ; une dépendance abandonnée coûte cher à qui ne code pas |
| **Sortie de secours** | Moyen | projet de taille réduite : un mauvais choix coûte peu à défaire |

**Trois exigences éliminatoires**, vérifiées avant le tableau et non notées
dedans : atteindre OBSIA et le coffre **à travers le réseau** (US-5) ; **ne pas
refermer la porte Q7** (application de bureau et application mobile liées,
atteignables plus tard) ; **n'exiger aucune brique en ligne** pour l'usage solo.

## Candidats confrontés

Faits de licence et de version **vérifiés aux sources le 2026-10-14**
(`gh api repos/<dépôt>/license` et `/releases/latest`) — jamais de mémoire.

| Critère | **A — Reprendre Python + client web sans build** *(retenu)* | **B — Réécrire en Rust** (+ client web) | **C — Réécrire en Node.js/TypeScript** |
| --- | --- | --- | --- |
| **Licence** | CPython : PSF-2.0, permissive | Rust : MIT **et** Apache-2.0 | Node.js : MIT (chaque paquet npm ajouté a la sienne) |
| **Version suivie** | Python 3.14.7 déjà présent sur le poste | Rust 1.99.0 (2026-10-01) | Node.js 26.12.0 (2026-10-14) |
| **Entretien** | Une dépendance (`segno`) et **aucune étape de build** : presque rien à tenir à jour | Deux écosystèmes à suivre (cargo + client), et un arbre de dépendances à surveiller | npm tire des dizaines de paquets transitifs ; sobre sans cadriciel, lourd avec |
| **Reprise en main** | **Le plus lisible** : ~1 200 lignes de Python déjà écrites et testées | Le plus raide : le borrow-checker reste un obstacle réel pour qui ne code pas | Lisible, mais l'écosystème bouge vite et déroute qui n'y baigne pas |
| **Infrastructure** | Conteneur Docker trivial sur la VM Fedora ; rien à ajouter | Binaire à compiler par architecture, **et** un serveur à maintenir malgré tout pour l'accès distant | Conteneurisable aussi simplement que Python |
| **Dépendances** | **Une seule** (`segno`) pour tout le projet | Cargo tire un arbre à surveiller ; beaucoup de paquets tenus par peu de gens | Des dizaines de paquets, souvent tenus par une seule personne |
| **Sortie de secours** | Un serveur Python se jette ou se reprend sans reste | **Le plus coûteux** : ~1 200 lignes + ~1 270 lignes de tests éprouvées à réécrire, puis le contrôle d'écriture et l'isolation des droits à re-verrouiller | Intermédiaire, mais dette npm à trier en chemin |

**Ce que le tableau ne dit pas** : le goulot de performance de cette interface
n'est **jamais** le serveur, mais l'attente du modèle — locale ou distante — qui
se compte en secondes. Le serveur, lui, relaie du texte et un flux d'état. Rust
n'apporterait donc **aucun gain perceptible**, au prix de la réécriture complète.
`Tauri` n'a pas été retenu comme candidat à part entière : il produit un binaire
de bureau natif, ce qui **fermerait Q7** sans un serveur maintenu malgré tout.

## Décision

**Reprendre le serveur Python existant**, avec un client web léger servi tel
quel — **aucun cadriciel, aucune étape de build**. Aucune base de données : une
session est une **suite ordonnée de tours** (instruction, raisonnement, réponse),
tenue en mémoire côté serveur, avec une sauvegarde légère en fichier pour
survivre à un redémarrage du service.

Raison principale, en une phrase : **le serveur est déjà écrit, déjà testé,
presque sans dépendance, et c'est le plus lisible par quelqu'un qui ne fait pas
de code son métier** — et rien dans le cadrage ne demande ce qu'il ne sait pas
déjà faire.

**Le serveur est le moyen, pas la finalité.** La vision a rejeté le **web comme
finalité** (« une interface joignable de partout »), pas un serveur. Ici le
serveur porte la logique et parle à OBSIA et au coffre par le réseau, et un
**client léger** s'y branche : c'est précisément ce qui garde **Q7** ouverte —
le même serveur pourra plus tard servir une application mobile, et le même
client être empaqueté dans une coquille de bureau. On choisit un moyen, on ne
fige pas un support.

**Hébergement.** Développement et premiers tests sur le poste (CachyOS, Docker
déjà installé). L'hébergement visé à terme est la **VM Fedora** dédiée à l'IA sur
l'hôte Proxmox — séparée de la VM Debian, réservée aux conteneurs personnels. Le
service se conteneurise avec Docker, cohérent avec le Traefik déjà en place.

**Accès distant.** OBSIA et le coffre sont sur une autre machine que l'interface
(US-5). Le chemin passe par le **tailnet de l'utilisateur, qui est un headscale
auto-hébergé** — pas un service en ligne : aucun tiers n'est dans le chemin, ce
qui conforte le refus « aucune brique en ligne exigée pour l'usage solo ».

**Le modèle en suite de tours** — plutôt qu'un état unique qui s'écraserait à
chaque tâche — reste décidé volontairement : une tâche courte n'a qu'un tour,
une tâche longue en accumule plusieurs. Le coût est le même à écrire dans les
deux cas ; le reporter aurait forcé une réécriture le jour où une tâche longue
se présente, au lieu d'un ajout d'écran.

**Aucun secret dans le dépôt.** Clés et jetons passent par variables
d'environnement ou configuration hors dépôt (VAULT-CONTRACT §3/§4), comme les
adresses des modèles.

**Exception à « aucune dépendance » : `segno`** (génération du QR code
d'appairage). Écrire un encodeur QR à la main (correction Reed-Solomon comprise)
serait plus fragile et plus difficile à vérifier soi-même qu'une bibliothèque
éprouvée — contraire au critère « reprise en main », qui pèse le plus lourd.
`segno==1.6.6`, bibliothèque Python pure sans sous-dépendance, est listée dans
`requirements.txt` pour cette seule fonctionnalité.

## Ce que ça coûte

- **Aucune commodité de cadriciel** : le serveur HTTP et le flux d'état
  s'écrivent à la main — pas de routage déclaratif, pas d'ORM d'office.
- **Un client sans outillage moderne** : du HTML/CSS/JS servi tel quel, donc pas
  de composants prêts à l'emploi ni d'étape de compilation (c'est le prix de la
  simplicité, pas un oubli).
- **Ce qu'on perd en écartant Rust** : rien d'observable pour l'utilisateur, mais
  on renonce à un langage qui aurait été pertinent **ailleurs** dans l'écosystème
  OBSIA (outil en ligne de commande, indexation du coffre, traitement par lots) —
  ce n'était pas le sujet ici.

**Signe qu'il faudrait rouvrir la décision** : si le projet grossit au point
qu'un serveur HTTP fait à la main devient plus difficile à maintenir qu'un
cadriciel léger l'aurait été — à ce moment-là, rouvrir la décision plutôt que
continuer à empiler. Ni le nombre de sessions ni le nombre d'agents ne sont un
signe de ce genre : ils n'ajoutent pas de pièces à la pile.

## Ce qu'on a écarté, et pourquoi

- **Rust** (serveur, ou application de bureau avec Tauri) — écarté parce qu'il
  coûterait la réécriture complète (~1 200 lignes de code et ~1 270 lignes de
  tests éprouvées) sans bénéfice observable sur aucun critère : le goulot est le
  modèle, pas le serveur. La courbe d'apprentissage va en outre contre le critère
  « reprise en main ». Reste pertinent pour d'autres outils d'OBSIA, pas pour
  cette interface.
- **Tauri / toute application de bureau native** — écarté comme **support** :
  un binaire natif ne répond pas au besoin d'accès depuis le poste *et* plus tard
  le téléphone sans maintenir un serveur en plus, et il fermerait Q7.
- **Node.js / TypeScript** — écarté faute d'avantage net sur Python pour cet
  usage, et parce que l'écosystème npm introduit plus de dépendances transitives
  à surveiller dans la durée.
- **Une base de données** (SQLite, comme dans `AIo`) — écartée : le cadrage
  exclut un historique persistant et rejouable entre sessions ; la suite des
  tours d'une session *en cours* reste un objet léger, qu'un fichier suffit à
  sauvegarder.
- **Un cadriciel front** — écarté pour cette étape : il ajouterait une chaîne de
  compilation et des mises à jour majeures à suivre, contre le critère
  « entretien », pour un écran qui se dessine à la main sans peine.
