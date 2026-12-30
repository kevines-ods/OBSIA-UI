# Stack — OBSIA-UI

Décision prise le **2026-10-14**, après le cadrage (`docs/CADRAGE.md`). Elle ne se
rejoue pas à chaque tranche : les signes qui diraient qu'il faut y revenir sont
rassemblés en fin de document.

> **Note de branche — levée le 2026-10-15, gardée pour la trace.**
> Ce document a été écrit sur `batisseur/obsia-ui-stack`, coupée d'`origin/main`,
> quand le cadrage n'était pas encore fusionné : ses renvois `US-n` désignaient
> alors le nouveau `docs/CADRAGE.md` (US-1 … US-19, branche
> `batisseur/obsia-ui-cadrage`, commit `55ac104`), complété depuis par la PR #13
> (`batisseur/obsia-ui-cadrage-ajouts`, US-20 … **US-33**). **L'ordre de livraison
> a été suivi** : cadrage et ajouts sont fusionnés, `main` porte ce cadrage-là, et
> les quatre numéros d'US que le corps de ce document cite (quatorze renvois)
> y répondent tous — vérifié un par un.
> Reste un reliquat, sans effet sur ce document : les commentaires du code qui
> citent d'anciens numéros d'US (`obsia_ui/`, `tests/`, `static/`) ne sont pas
> encore réalignés — à traiter dans leur propre tranche.

## Critères retenus et leur poids

Écrits **avant** de regarder les candidats, pondérés d'après le profil de
l'utilisateur (`0-PERSONNELS/profil-utilisateur.md`).

| Critère | Poids | Pourquoi ce poids |
| --- | --- | --- |
| **Reprise en main** | Très fort | connaissances en codage modestes, de son propre aveu : le code doit rester lisible et modifiable sans l'agent |
| **Entretien** | Très fort | leçon du projet `AIo` — moins de pièces, moins de dérive ; et l'utilisateur travaille souvent depuis son téléphone, donc rarement disponible pour réparer |
| **Infrastructure** | Fort | l'infrastructure existe déjà (VM Fedora dédiée à l'IA — services en **systemd**, **sans** moteur de conteneurs ; VM Debian avec Docker + Traefik ; Docker sur le poste CachyOS ; tailnet headscale) : une pile qui s'y insère sans ajouter de brique part avec un avantage réel |
| **Licence** | Fort, peu discriminant | orientation open source assumée ; non négociable, mais tous les candidats sérieux sont libres |
| **Dépendances** | Moyen-fort | volonté explicite d'alléger l'interface ; une dépendance abandonnée coûte cher à qui ne code pas |
| **Sortie de secours** | Moyen | projet de taille réduite : un mauvais choix coûte peu à défaire |

**Trois exigences éliminatoires**, vérifiées avant le tableau et non notées
dedans : que l'interface atteigne OBSIA et le coffre **où qu'ils tournent**, à
travers le réseau (US-5) ; **ne pas
refermer la porte Q7** (application de bureau et application mobile liées,
atteignables plus tard) ; **n'exiger aucune brique en ligne** pour l'usage solo.

## Candidats confrontés

Faits de licence et de version **vérifiés aux sources le 2026-10-14**
(`gh api repos/<dépôt>/license` et `/releases/latest`) — jamais de mémoire.

| Critère | **A — Reprendre Python + client web sans build** *(retenu)* | **B — Réécrire en Rust** (+ client web) | **C — Réécrire en Node.js/TypeScript** |
| --- | --- | --- | --- |
| **Licence** | CPython : PSF-2.0 (permissive) ; `segno` : BSD ; **le dépôt repris est sous AGPL-3.0** (`LICENSE`) — le reprendre, c'est garder cette licence | Rust : MIT **et** Apache-2.0 | Node.js : MIT (chaque paquet npm ajouté a la sienne) |
| **Version suivie** | Python 3.14.7 déjà présent (vérifié sur la VM IA) | Rust 1.99.0 (2026-10-01) | Node.js 26.12.0 (2026-10-14) |
| **Entretien** | Une dépendance (`segno`) et **aucune étape de build** : presque rien à tenir à jour | Deux écosystèmes à suivre (cargo + client), et un arbre de dépendances à surveiller | npm tire des dizaines de paquets transitifs ; sobre sans cadriciel, lourd avec |
| **Reprise en main** | **Le plus lisible** : ~1 200 lignes de Python déjà écrites et testées | Le plus raide : le borrow-checker reste un obstacle réel pour qui ne code pas | Lisible, mais l'écosystème bouge vite et déroute qui n'y baigne pas |
| **Infrastructure** | **Rien à ajouter** : un processus Python supervisé par **systemd** sur la VM Fedora, comme `llama-swap` déjà en place — pas de moteur de conteneurs à y installer | Binaire à compiler par architecture, **et** un serveur à maintenir malgré tout pour l'accès distant | Conteneurisable, mais suppose un moteur de conteneurs sur la VM Fedora — **absent** |
| **Dépendances** | **Une seule** (`segno`) pour tout le projet — hors terminal, qui rouvrirait cette ligne (voir plus bas) | Cargo tire un arbre à surveiller ; beaucoup de paquets tenus par peu de gens | Des dizaines de paquets, souvent tenus par une seule personne |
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
de code son métier**. Il couvre déjà le socle du cadrage (sessions, tours, agents
du coffre, délégation entre agents) ; **les points qu'il ne sait pas encore
faire — le terminal (US-16) et le pilotage des agents en ligne de commande par
ACP (US-31) — ne lui sont pas propres et ne décident pas de la pile**
(voir « Le terminal (US-16) » et « Piloter les agents CLI (US-31) » plus bas).

**Le serveur est le moyen, pas la finalité.** La vision a rejeté le **web comme
finalité** (« une interface joignable de partout »), pas un serveur. Ici le
serveur porte la logique et atteint OBSIA et le coffre — **par chemin local**
quand il tourne sur la machine qui les héberge, par le réseau sinon — et un
**client léger** s'y branche : c'est précisément ce qui garde **Q7** ouverte —
le même serveur pourra plus tard servir une application mobile, et le même
client être empaqueté dans une coquille de bureau. On choisit un moyen, on ne
fige pas un support.

**Hébergement.** Développement et premiers tests sur le poste (CachyOS, où
Docker est installé). L'hébergement visé à terme est la **VM Fedora** dédiée à
l'IA sur l'hôte Proxmox — séparée de la VM Debian, réservée aux conteneurs
personnels.

Cette VM **n'a aucun moteur de conteneurs** — `docker`, `podman`, `compose`,
`nerdctl` : absents (vérifié le 2026-10-14). Elle héberge déjà ses services IA en
**systemd** : c'est ainsi que `llama-swap` y tourne. Le serveur y suivra la même
forme — un **processus Python supervisé par systemd**, sans rien ajouter à la
machine. C'est un **point en faveur de Python** : un interpréteur et la
bibliothèque standard suffisent, là où chacun des autres candidats devrait, lui
aussi, trouver sa façon de tourner sur cette VM. Vouloir un conteneur sur la VM
Fedora plus tard supposerait d'**y installer un moteur** — une brique à ajouter,
à décider explicitement et non à supposer.

Le **Traefik en place** appartient à la VM Debian, avec ses conteneurs :
héberger sur la VM Fedora ne place donc **pas** l'interface derrière lui. La
rendre joignable (MagicDNS du tailnet, ou un proxy dédié) relève de la porte
`mise-en-ligne`, pas de ce document.

**Accès distant.** OBSIA (les agents, les modèles) et le coffre
(`<chemin-du-coffre>`) tournent sur la **même** machine — la machine d'hébergement (Fedora). Le
serveur les atteint donc **par chemin local** (`OBSIA_VAULT_PATH`), ce qui est
déjà la façon dont le code lit le coffre. Ce qui traverse le réseau, c'est le
**client** : le navigateur du poste ou du téléphone joint le serveur via le
**tailnet de l'utilisateur, un headscale auto-hébergé** — pas un service en
ligne : aucun tiers n'est dans le chemin, ce qui conforte le refus « aucune
brique en ligne exigée pour l'usage solo ». **US-5 porte sur le client → le
serveur, pas sur un coffre lu à distance.**

*Point laissé à la porte `plan-de-livraison`* : **où tourne le serveur** pendant
le développement (poste CachyOS ou VM Fedora). Il compte, car le **terminal
(US-16) s'exécute là où tourne le serveur**.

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

**La vérification, elle, demande `node`** — ce n'est pas la même colonne du
tableau. **Deux suites exécutent la page servie** (son `<script>` extrait de
`obsia_ui/static/app.html`) dans un DOM simulé et avec un `fetch` simulé, par le
harnais `tests/harnais_page.mjs` : `tests/test_refus_http.py` regarde ce que la
page fait **après** un refus du serveur — ce qu'elle affiche, ce qu'elle garde
dans le champ d'instruction (la suite de la phase 9, qui regardait chaque agent
d'une équipe, est partie avec les équipes en O0). C'est le seul moyen de le voir : lire
le source de la page ne prouverait que la présence d'une chaîne de caractères.

Le harnais s'appelait `harnais_refus_http.mjs` jusqu'au 2026-10-16 ; il a été
**renommé** quand la phase 9 l'a réutilisé, parce que son vrai travail n'a jamais
été de s'occuper des refus mais d'**exécuter la page** — un nom qui dit son objet
plutôt que sa première mission. Il ne juge rien : c'est le comparateur Python qui
juge, et **chaque vérification porte le nom du scénario d'où elle vient**, si bien
qu'une suite ne réclame que **ses** scénarios par leur nom. En retirer un se voit ;
avant, une vérification qui disparaissait ne se voyait pas.

Le produit reste à **un** paquet (`requirements.txt` n'a pas bougé, et le tableau
ci-dessus compte les dépendances du produit) ; `node` est fourni par la VM et par
les runners GitHub, et son absence **échoue** au lieu d'être sautée : un contrôle
qui se saute se lit comme un vert. Une seconde plateforme de test se justifie par
l'endroit du défaut, jamais par commodité — quand un défaut vit dans le
JavaScript, un test Python ne le voit pas.

**Le terminal (US-16) — tranché : ni WebSocket, ni bibliothèque, ni brique
tierce.** Le cadrage le garde dans le périmètre sous la règle « jamais
nécessaire ». `ThreadingHTTPServer` et le flux SSE sont **à sens unique**, et la
bibliothèque standard de CPython **n'a pas de WebSocket** ; l'issue retenue est
de **ne pas en avoir besoin** :

- la **sortie descend le flux SSE déjà là** — c'est un flux de serveur vers la
  page, exactement ce qu'un terminal produit, avec un `curseur` pour reprendre
  au bon endroit et un `perdu` quand le tampon a cédé ;
- les **frappes montent par `POST`** — un octet ou un collage, borné à 4 Kio,
  ce qui suffit à une touche et ne suffit pas à un transfert de fichier ;
- le **PTY est celui de la bibliothèque standard** : `pty.fork`, `select`,
  `os.write`. Aucune ligne RFC 6455, aucune dépendance ajoutée.

Le coût est assumé et **dit dans l'interface** : le rendu ANSI est partiel, écrit
à la main. Couleurs et lignes oui ; `vim` et `htop` non. Les trois issues
écartées l'étaient pour la même raison qu'on n'écrit pas Rust : la reprise en
main. Un client `xterm.js` aurait été la plus fidèle et la plus grosse brique
d'un coup ; un `^C` qui ne répond pas aurait été la plus petite et la pire.

**Le terminal gêne les trois candidats de la même façon** : il n'argumente donc
pas pour Rust. Il est **reporté** hors des premières tranches et **ne bloque pas
cette décision** ; à rouvrir le jour venu, porte ouverte assumée.

**Piloter les agents CLI (US-31) — un client ACP, écrit à la main.** Le cadrage
fait désormais du pilotage des agents en ligne de commande (`claude`, `opencode`,
`vibe`) la **voie première** ; l'appel direct à un modèle reste un chemin
**complet**. Pour la pile, cela ajoute **une seule chose** : un **client ACP**
(Agent Client Protocol). ACP est du **JSON-RPC 2.0 sur l'entrée/sortie standard
d'un sous-processus** — même nature que le serveur HTTP déjà écrit à la main,
même outillage : `subprocess`, `json`, `threading`, tous dans la **bibliothèque
standard**. Le client s'écrit donc à la main, et la ligne « une seule
dépendance » **n'est pas rouverte** — contrairement au terminal ci-dessus.

Deux conséquences, toutes deux dans le bon sens :

- **Aucun client MCP à écrire.** Le harness est déjà client MCP ; l'interface se
  contente de **traduire** les fiches `IA/MCP/` du coffre dans la configuration
  qu'elle remet à l'agent (cadrage, « Serveurs MCP »). *Depuis le 2026-12-15,
  elle lit aussi les fiches des outils qu'elle sert, dans son propre dépôt, au
  même format (cadrage, « Les outils de l'interface, déclarés par elle »).* Pas de protocole MCP, pas
  de boucle d'outils, pas de garde par outil à inventer — et le « valider ou
  refuser une action » du cadrage (US-14) arrive par `request_permission` d'ACP.
  *Amendement du 2026-11-16 : vrai pour un agent ACP ; pour un modèle direct,
  l'interface devient cliente des serveurs MCP déclarés (cadrage, « Serveurs MCP »).*
- **Rien ne change pour l'hébergement** : toujours **un processus Python
  supervisé par systemd**, plus ses agents fils. Les harnesses sont convoqués,
  jamais requis.

**Ce que ça coûte à écrire** : au-delà du lancement du sous-processus, il faut
tenir l'*initialisation*, l'*ouverture de session*, le *tour de conversation*, le
*flux d'état*, le *relais des demandes de permission* et l'*annulation* — plus de
surface que le serveur HTTP seul, mais toujours en bibliothèque standard et
lisible. **Signe qu'il faudrait rouvrir** : si les agents se mettaient à
**diverger** et qu'un code propre à chacun devenait nécessaire — le cadrage pose
l'hypothèse inverse (un seul protocole pour les trois). **Le terminal (US-16) ne
bouge pas** : en client ACP, l'interface n'annonce **aucune** capacité de
terminal ; ce terminal reste celui de l'utilisateur, pas celui d'un agent.

## Ce que ça coûte

- **Aucune commodité de cadriciel** : le serveur HTTP et le flux d'état
  s'écrivent à la main — pas de routage déclaratif, pas d'ORM d'office.
- **Un client ACP écrit à la main** (US-31) : piloter les agents en ligne de
  commande, c'est le même genre de travail que le serveur HTTP — du JSON-RPC sur
  un tube, sans bibliothèque — avec, en plus, les sessions, le relais des
  permissions et l'annulation à tenir. C'est le prix du « sans dépendance » sur
  cette pièce aussi.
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
  « entretien », pour un écran qui se dessine à la main sans peine (le terminal
  et le client ACP, à part — voir « Le terminal (US-16) » et « Piloter les agents
  CLI (US-31) »).
