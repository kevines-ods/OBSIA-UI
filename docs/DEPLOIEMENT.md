# Déploiement automatique de la VM `ia`

Décision de Kev du 2026-11-18 : **chaque fusion sur `main` d'OBSIA-UI est servie
par la VM `ia` automatiquement**, sans que personne n'ait à le demander. Le
déploiement manuel — celui des traces `_MAINTENANCE/apercu-deploiement-*.md` —
est l'exception qui garde son nom ; la règle est le mécanisme ci-dessous.

## Seulement si la CI est verte

Le déclencheur est **local à la VM** : une unité *timer* systemd **utilisateur**
interroge le sommet distant de `main` et ne déploie que s'il diffère du HEAD du
clone de service. GitHub n'a donc aucun accès à la machine. Aucun secret n'y circule : le clone lit son amont `https` comme le fait
n'importe quel `git fetch`.

Depuis le 2026-12-24, le passage lit aussi les contrôles GitHub **du commit
visé**, sans jeton (dépôt public). Quatre sont exigés : `verifier`, `couverture`,
`systemd` et `windows-lanceur`. `plancher` ne tourne que sur les PR.

| La CI du commit | Ce que fait le passage | Sortie |
|---|---|---|
| verte : les quatre ont réussi | il déploie | 0 |
| en cours, ou pas encore créée | rien ; le passage suivant relit | 0 |
| toujours en cours après trois heures (`OBSIA_UI_CI_ATTENTE_MAX`, en secondes) | rien, mais le passage échoue : la CI est à regarder | 1 |
| rouge : échec, annulation ou saut d'un contrôle exigé | rien ; relancer la CI ou fusionner un correctif | 1 |
| illisible : GitHub injoignable, limite de requêtes, réponse inattendue | rien ; le passage suivant relit | 1 |

La trace le dit **une fois** par sommet et par état. Une demande déposée par
l'interface attend tant que la CI est en cours ; elle est refusée, avec la
raison, si la CI est rouge, illisible ou sans verdict. Une fusion est donc servie quelques
minutes plus tard qu'avant : le temps de la CI.

**En urgence**, `deployer.sh forcer` déploie sans lire la CI, même en mode
manuel, et la trace dit « forcé ». Il lui faut les réglages de l'unité, et il
doit tourner hors de l'interface, que le redémarrage arrête avec son terminal :

    systemd-run --user \
      -E PATH="$PATH" -E OBSIA_UI_ENV=<fichier de réglages> \
      -E OBSIA_UI_DATA=<clone de service>/data -E OBSIA_UI_TRACE=<fichier de trace> \
      <clone de service>/deploiement/deployer.sh forcer

Un tour en cours le reporte, comme un passage ordinaire : ajouter
`-E OBSIA_UI_ATTENTE_MAX=0` pour ne pas attendre.

## Les trois pièces

| Fichier | Rôle |
|---|---|
| `deploiement/deployer.sh` | le contrôle : fetch, ff-only, dépendances, redémarrage, vérification, retour arrière, trace |
| `obsia-ui-deploiement.timer` (+ `.service`) | écrits sur la VM par `deployer.sh installer-timer` dans `~/.config/systemd/user` |
| `_MAINTENANCE/deploiements-ia.md` | le journal : une ligne par déploiement et par retour arrière |

Le clone de service est celui où vit ce script sur `ia` —
`/srv/mon-coffre/PROJETS/OBSIA-UI/code` — la méthode constante depuis la
première trace. Le pilotage (venv, jeton par sops, unité `--user`) reste entier à
`lancer-obsia-ui.sh` : `deployer.sh` ne sait pas lancer le serveur, il sait le
**faire suivre**.

## Ce qu'un passage fait

1. **rien ne se devine** (correction du 2026-11-18, après l'aperçu
   d'installation) : l'adresse éprouvée et la trace se résolvent **avant tout
   geste**, avec refus net (`OBSIA_UI_URL_TEST` prioritaire, sinon le `.env` du
   service ; `OBSIA_UI_TRACE` **exigée**) — un passage qui ne sait pas où
   éprouver ni où consigner ne tente rien ;
2. `git fetch origin`, lecture de `origin/main` ;
3. égal au HEAD local → **rien** : pas de redémarrage, pas de trace (le cas le
   plus fréquent sur cinq passages sur six) ;
4. arbre sale ou hors de `main` → **refus net** : le clone de service n'est pas
   un espace de travail ; puis CI du commit visé non verte → **pas de
   déploiement** (ci-dessus) ;
5. avance **ff-only**, puis `requirements.txt` changé sur le saut → les
   dépendances du venv sont réinstallées : le pip du venv s'il est là, sinon —
   un venv `uv` n'a pas de pip — `uv pip install --python "$VENV/bin/python"`,
   sinon `python -m pip` dans le venv ; **aucun des trois** : refus bruyant et
   retour arrière, jamais un échec silencieux au milieu d'une fusion ;
6. redémarrage par `./lancer-obsia-ui.sh lancer` — **la sortie du lanceur se
   voit** (vérification du 2026-11-18) : un redémarrage qui échoue ne meurt
   jamais en silence ; sa sortie va sur stderr du passage et sa première ligne
   dans la trace, avec le verdict ;
7. vérification minimale : `systemctl --user is-active obsia-ui` **et** la page
   racine servie en **200** — l'adresse, si `OBSIA_UI_URL_TEST` ne la fixe pas,
   se compose **sans rien deviner** : l'hôte vient du `.env` du service
   (`OBSIA_UI_HOST`, défaut 127.0.0.1), le **port effectif** du réglage du
   lanceur (`PORT="…"` — le lanceur écrase `OBSIA_UI_PORT`, le `.env` n'y fait
   qu'avertir) ; deux `.env` à la fois refusent comme le lanceur les refuse
   déjà, et un port illisible refuse net — jamais déduit
8. échec à l'une des deux → **retour arrière** : `git reset --hard` au sommet
   d'avant, dépendances réinstallées si elles l'avaient été, redémarrage —
   puis **le retour arrière se vérifie lui-même** : unité active et page en 200
   sur le sommet d'avant, sinon trace distincte
   (« retour arrière INCOMPLET … ») et sortie non nulle — jamais un état à
   moitié déployé en silence. Réussi, le service relancé et vérifié se consigne
   dans la trace, sortie 1 pour le déploiement lui-même.

## Le verrou

Un passage tient un **verrou** (`flock -n`) du début à la fin — pris avant tout
geste, sur un lockfile : `${XDG_RUNTIME_DIR:-/tmp}/obsia-ui-deploiement.lock`,
posé par `OBSIA_UI_VERROU` pour une autre installation. **Deux passages ne se
chevauchent jamais** : un run manuel lancé pendant que le timer déploie — ou
pire, pendant son retour arrière — partirait sinon, et la trace pourrait dire
« déployé » d'un état annulé aussitôt après. Un passage qui trouve le verrou
pris **s'en va** : sortie 0, rien touché, une ligne dans la trace —

    contrôle abandonné : un déploiement est déjà en cours

Le passage suivant, cinq minutes plus tard, voit le même sommet — il ne perd
rien et n'empêche rien. Et `flock` lui-même absent de la machine : **refus
bruyant, sortie non nulle** — jamais un déploiement silencieusement désactivé :
la sonnerie suivante échouerait pareil, et personne ne le verrait.

## L'intervalle

Le timer contrôle le sommet **toutes les cinq minutes** (`OnUnitActiveSec=5min`,
`RandomizedDelaySec=60`, `Persistent=true` — un arrêt de la VM rattrape le
contrôle manqué au boot). Un contrôle qui n'a rien à déployer ne coûte qu'un
`git fetch` : quelques requêtes, aucun déploiement, aucune trace.

## Installation (une fois, sur la VM, par l'Administrateur)

Le clone de service étant à jour de `main` (la PR fusionnée) :

    cd /srv/mon-coffre/PROJETS/OBSIA-UI/code
    ./deploiement/deployer.sh installer-timer
    systemctl --user list-timers obsia-ui-deploiement.timer

C'est tout : l'unité service et le timer sont écrits dans
`~/.config/systemd/user`, `daemon-reload` et `enable --now` inclus. La session
de l'utilisateur `kevines` persiste par *linger* — le timer bat sans session
ouverte (même régime que l'unité `obsia-ui.service`).

Deux protections tiennent au moment de l'installation (vérification du
2026-11-18, une unité `--user` ne voit pas `~/.local/bin` dans son PATH) :

- **garde sops** : `installer-timer` refuse bruyamment (sortie non nulle) si
  `sops` est absent du PATH — le lanceur du déploiement décode le jeton par
  sops, une unité sans lui est condamnée à faire des retours arrière muets ;
- **PATH porté** : l'unité écrite reçoit
  `Environment="PATH=<le PATH du shell qui installe>"` (quoté et échappé pour
  systemd) — `sops` peut exister au shell d'installation et rester invisible à
  l'unité : c'était le cas d'`ia`, mesuré. L'arbitrage est à deux filets : la
  garde attrape l'installation où sops n'existe nulle part, le PATH porté
  attrape l'installation où sops existe mais hors du PATH accordé à l'unité.

Le service lui-même suit le même régime depuis l'épreuve VM du 2026-11-18 :
`lancer-obsia-ui.sh installer-unite` **porte aussi le PATH du shell qui
installe dans `obsia-ui.service`** — même mécanisme, mêmes échappements
(antislash, guillemet, `$` doublé ; `%` spécificateur refusé). L'unité du
service ne doit plus son PATH au `DefaultEnvironment` d'un `user.conf` posé à
la main : après re-install de l'unité, plus rien ne dépend d'un réglage
extérieur au dépôt.

**Le jeton et les agents du même compte.** Le service ferme son `/proc` aux
autres processus de l'utilisateur (`obsia_ui/blindage.py`), et le lanceur appelle
`sops exec-env --same-process` : aucun intermédiaire ne garde le jeton dans un
environnement lisible. Un sops qui ne connaît pas l'option sert encore, et le
journal le dit. Conséquence : `ss -p`, `strace` et `py-spy` demandent désormais
`sudo` pour voir le service. Le lanceur le reconnaît par `ss --cgroup` (éprouvé
avec iproute2 6.1) : un `ss` trop vieux donne un faux « Le serveur ne répond
pas », et le lanceur le dit. Le terminal intégré ne reçoit plus les `OBSIA_UI_*` ;
`OBSIA_VAULT_PATH` et le reste de l'environnement y sont toujours. Limite : un agent hors bac peut toujours lancer
`sops` avec la clé age du compte ; seul un compte séparé ferme cette voie.

Arrêt du déploiement automatique :

    systemctl --user disable --now obsia-ui-deploiement.timer

Tout ce qui est propre à une autre installation se règle par l'environnement de
l'unité : `OBSIA_UI_DEPOT` (le clone de service), `OBSIA_UI_LANCEUR` (le
pilotage), `OBSIA_UI_UNIT` (l'unité à éprouver), `OBSIA_UI_VENV` (le venv des
dépendances), `OBSIA_UI_URL_TEST` (l'adresse éprouvée en 200 — sinon l'hôte du `.env`
désigné par `OBSIA_UI_ENV` et le port du lanceur), `OBSIA_UI_TRACE` (**le fichier de
trace, exigé** — elle n'a plus de valeur devinée depuis la correction du
2026-11-18 : la racine du coffre ne se déduit pas du chemin du clone, le service
de `ia` tourne depuis `~/.local/share`), `OBSIA_UI_UV` (le binaire uv des
dépendances, sinon celui du PATH), `OBSIA_UI_VERROU` (le lockfile du verrou),
`OBSIA_UI_CI_API` (la racine de l'API du dépôt où lire les contrôles, sinon
déduite de l'amont GitHub ; un amont hors de GitHub sans ce réglage ne se
déploie que par `forcer`).

`installer-timer` porte, dans l'unité qu'il écrit, la trace et l'adresse
réglées dans le shell qui installe (`Environment=OBSIA_UI_TRACE=…`,
`Environment=OBSIA_UI_URL_TEST=…`), **et le PATH de ce même shell**
(`Environment="PATH=…"`) — le drop-in de rattrapage de la première
installation n'est plus nécessaire ; un environnement réglé plus tard (drop-in,
shell d'un run manuel) reste toujours prioritaire sur l'unité installée.

## La trace

Une ligne par tentative, dans le fichier désigné par `OBSIA_UI_TRACE`
(`_MAINTENANCE/deploiements-ia.md` du coffre sur `ia`) — **exigée** : sans elle,
le passage refuse net, jamais une ligne écrite hors du coffre :

    2026-11-18 09:12:03 déployé 931697b → c4438ac (3 commit(s) franchi(s), dépendances intactes)
    2026-11-18 09:41:17 retour arrière c4438ac → 931697b (vérification de service échouée) — service relancé et vérifié sur le sommet d'avant
    2026-11-18 10:03:44 retour arrière INCOMPLET ab12cd3 → c4438ac (échec du retour arrière lui-même : relance échouée — le lanceur a dit : …)
    2026-11-18 10:17:02 retour arrière IMPOSSIBLE ab12cd3 → c4438ac (le reset a échoué) — l'arbre est resté sur ab12cd3

Jamais de jeton, jamais d'adresse : des sommets Git et un verdict — et la
parole du lanceur retenue dans la trace passe une barrière à formes de secret
(mêmes formes que `garde_des_secrets.py`, masquées plutôt que refusées). Les aperçus
détaillés par PR (`2026-11-18-apercu-deploiement-PR238.md`, etc.) restent
l'écriture de l'Administrateur quand il regarde un déploiement de près ; la
trace automatique ne remplace pas cette lecture — elle empêche qu'une fusion
reste **non déployée sans que personne ne le voie** (arrivé entre #236 et
#238, consigné dans l'aperçu du 2026-11-18).

`tests/test_deploiement.py` éprouve aussi les corrections du 2026-11-18 :
l'adresse lue du `.env` quand la surcharge manque, le refus net sans
`OBSIA_UI_TRACE`, l'installation par `uv` d'un venv sans pip, le refus
bruyant — retour arrière — quand aucun moyen n'est disponible ; et la
vérification du même jour : la sortie d'un lanceur qui meurt (stderr **et**
trace, « INCOMPLET »), la relance du retour arrière qui meurt, le retour
arrière vérifié, et la garde sops de `installer-timer`.

## Isoler les agents (facultatif)

Chaque agent claude, vibe ou opencode peut tourner sous un utilisateur Linux à lui :
c'est alors le système qui borne ce qu'il lit et écrit. Il faut systemd, `sudo` et
`bwrap`. La table agent → utilisateur est dans `obsia_ui/isolation.py`.

1. **Installer**, depuis le compte de l'interface. À relancer pour mettre à jour
   claude, vibe ou opencode, dont les agents isolés ont leur propre copie (l'interface
   arrêtée si un agent isolé tourne ; le script le dit) :

        sudo bash deploiement/isolation/installer.sh <coffre> obsia-lecture

2. **Connecter** les agents. Les connexions de l'interface ne servent jamais aux
   agents isolés. opencode n'a rien à connecter pour ses modèles gratuits.

        cd / && sudo -u obsia-lecture -H /opt/obsia-agents/vibe/bin/python /usr/local/libexec/obsia-ui/connecter-vibe.py
        cd / && sudo -u obsia-lecture -H /opt/obsia-agents/bin/claude setup-token

   Le jeton de claude se range dans le fichier **commun** chiffré, sous
   `OBSIA_UI_JETON_CLAUDE_OBSIA_LECTURE` (le nom de l'utilisateur, en majuscules). La
   saisie ne s'affiche pas :

        read -rsp 'Jeton : ' J && printf '"%s"' "$J" | sops set --value-stdin ~/.config/obsia/secrets.enc.yaml '["OBSIA_UI_JETON_CLAUDE_OBSIA_LECTURE"]'; unset J

   Déjà rangé dans le fichier du service, il y reste valable : le panneau Fournisseurs
   le garde quand il réécrit ce fichier. Jamais dans les deux : l'interface ne démarrerait pas.
3. **Régler** `OBSIA_UI_ISOLATION=obsia-lecture` dans le fichier de réglages, puis
   redémarrer l'interface.

| Ce qui manque | Ce que fait l'interface |
|---|---|
| l'installation, le lanceur, l'utilisateur, la connexion | l'agent ne part pas, la raison s'affiche ; jamais de repli sous le compte de l'interface |
| l'agent dans la table | il ne démarre pas tant que l'isolation est réglée |
| un nom connu dans `OBSIA_UI_ISOLATION` (faute de frappe) | l'interface ne démarre pas, et le dit |

**Prouver que les murs tiennent**, après chaque installation, depuis le compte de
l'interface et **sans `sudo`** :

        python3 deploiement/isolation/prouver.py

Une sonde part sous chaque utilisateur installé, par le lanceur, et essaie pour de vrai : lire
les clés, l'historique et les notes réservées, écrire dans ce qui est fermé, puis ce qui doit
marcher. Elle n'affiche aucun contenu et retire ce qu'elle crée. Code 0 : tout est prouvé ;
1 : un mur ou un accès manque, et la ligne le nomme ; 2 : la preuve n'a pas pu se faire ; 3 : rien
ne manque, mais un point n'avait rien à essayer ici. Elle prouve le refus, pas lequel des droits du
fichier ou du montage le prononce. Elle n'essaie ni
un vrai sous-agent, ni les modèles directs, ni les autres services de cette machine.

**Le réseau privé est fermé** à tout agent isolé, sauf à `obsia-admin` : plages privées, tailnet, et réseaux où la
machine est raccordée, même publics. Restent ouverts internet, la machine elle-même, et son résolveur de noms
(box, NAS ou adresse du tailnet : tous ses ports le sont). Un service du réseau local dont un agent a
besoin, comme une recherche web, s'ouvre par son adresse IP, gardée aux passages suivants ; `aucune` referme tout :

        sudo bash deploiement/isolation/installer.sh --joindre <adresse>[,<adresse>…] <coffre> <utilisateur>

*Limites* : systemd filtre par adresse, pas par port. Un service de la machine qui relaie vers le réseau
privé (proxy, administration de Caddy sur `127.0.0.1:2019`) reste joignable : le fermer, ou lui
mettre un mot de passe. La prise de Tailscale, elle, est cachée à sa place habituelle, `/run/tailscale`. Les adresses sont lues au départ de
l'agent : un réseau rejoint ensuite n'est fermé que s'il est privé.

**Revenir en arrière** : vider `OBSIA_UI_ISOLATION` et redémarrer suffit.
`deploiement/isolation/retirer.sh` défait l'installation.

**Ce qu'un agent isolé voit du coffre** : tout en lecture seule, son `.git` et `.stversions` invisibles,
car l'historique rendrait lisible une note fermée à l'agent. `obsia-lecture` et tout
sous-agent n'y écrivent rien. Les autres écrivent dans les dossiers ouverts, sauf les
consignes et réglages d'agents, les tâches planifiées, le courrier et `code/` (réservé à
`obsia-code`). Le `.git` d'un `code/` n'est visible que d'`obsia-code`, sauf s'il est un lien, sous un nom
illisible, ou posé ou renommé après le départ de l'agent ; git ne tient pour
sûr que `OBSIA/` : le dépôt d'un autre compte pourrait lui faire exécuter un programme. Pour
faire relire du code à un agent isolé, lui donner un diff. C'est le lanceur installé qui pose ces murs : après une mise à jour de
l'interface qui le change, relancer `installer.sh`.
Les dossiers des tâches planifiées, du courrier et des skills personnels sont créés s'ils
manquent, sinon l'agent ne part pas. Un autre nom fermé qui n'existe pas encore au départ
de l'agent n'est pas protégé par ces murs ; l'outil `commiter` le refuse.

**Hors du coffre**, un agent isolé voit le système en lecture seule. Il n'écrit que dans son dossier
personnel, `/tmp`, et le dossier de travail d'un sous-agent. Les autres dossiers de `/home`
et les processus des autres comptes lui sont invisibles, comme le matériel. Il n'a aucune capacité, et
les appels au noyau sont filtrés. Un coffre placé sous `/home` lui est remonté seul. Trois
conséquences : un outil rangé dans le dossier personnel de quelqu'un ne lui sert pas (le mettre dans
`/opt` ou `/usr/local`), un programme 32 bits ne démarre pas, et `ps` ne montre que les siens.
Si plus aucun agent isolé ne part après `installer.sh`, vider `OBSIA_UI_ISOLATION` rend la main
le temps de lire `sudo journalctl -u 'obsia-agent-*'`.

**Une note reste modifiable par les deux comptes.** Pour un utilisateur qui écrit,
`installer.sh` ajoute ses droits aux dossiers ouverts du coffre, hors des murs, et garde
l'état d'avant dans `~/.local/share/obsia-ui/droits-du-coffre-<date>.acl`. Un fichier écrit à
part puis renommé, ou déplacé, perd ces droits : l'interface les rend avant et après chaque
réponse, à l'arrêt de l'agent, à son propre démarrage et avant un commit (`obsia_ui/ouverture.py`). Un fichier que la
personne s'est réservé (mode 600) reste fermé à l'agent. `retirer.sh` rend les notes de
l'agent à la personne et ôte ses droits.

**Les accès par dossier** : `acces.json`, au dossier de données de l'interface, réserve un
dossier du coffre à un groupe d'agents (`obsia_ui/acces.py` en donne la forme ; pas encore
d'écran). Trois niveaux : `ecrit`, `lit`, `cache`. Une règle vaut pour tout le dossier et ne
rouvre aucun des murs ci-dessus. Elle s'applique au prochain départ d'un agent. Si son
dossier est renommé ou remplacé par un autre (une restauration compte), plus aucun agent
isolé ne part, et la raison le nomme. Arrêter les agents déjà partis avant de poser une
règle : ils ne la connaissent pas. Réserver un
dossier plutôt qu'un fichier : un fichier caché redevient lisible s'il est remplacé pendant
que l'agent tourne. Les agents non isolés ne sont pas concernés.
Les modèles directs le sont : l'interface tient les mêmes règles pour `lire`, `ecrire`,
`terminal` et les serveurs MCP qu'elle lance, à l'appel suivant, isolation réglée ou non.
Un serveur MCP déjà ouvert quand une règle change refuse jusqu'au message suivant.
Un modèle direct **en ligne** n'a jamais plus que le `defaut`, même pour l'agent d'un groupe
autorisé : ce qu'il lit quitte la machine. Une note réservée s'écrit sans copie datée ni
preview, qui la rendraient lisible ; elle doit donc être commitée avant d'être remplacée.
L'interface et le lanceur installé vont ensemble : après la mise à jour qui apporte ces
règles, aucun agent isolé ne part avant d'avoir relancé `installer.sh`.

Le réglage qui empêche claude de joindre un fichier cité après une arobase est posé
par `depart.py` : relancer `installer.sh` pour l'avoir. D'ici là, l'interface coupe
déjà ces mentions dans le texte envoyé.

Un agent isolé ne lit pas le dossier personnel de l'interface, worktrees compris :
donner à relire un fichier du coffre. Sa mémoire est bornée à 4 Go par agent et ne
compte plus dans celle du service.

## Les tâches planifiées (facultatif)

Une tâche planifiée qui lance `claude` tourne sans personne devant l'écran. Passée par
l'interface, elle suit les règles d'Autonome, et ce qui y poserait une carte est **refusé
et noté** : la tâche continue, et chaque refus suit son rapport, au journal du service.
Dans `~/.config/obsia/appliquer.conf`, sur une seule ligne :

```
commande_agent = cd ~/.local/share/obsia-ui/deploiement && set -a && . ~/.config/obsia-ui/.env && OBSIA_UI_DATA="$PWD/data" && PATH="$HOME/.local/bin:$PATH" && set +a && python3 -m obsia_ui.tache_planifiee {instruction}
```

Une tâche déjà posée garde son ancienne commande : corriger aussi son script, sous
`~/.local/share/obsia/taches/`. L'agent est celui que la tâche nomme dans son registre ;
une tâche non déclarée ne part pas. Elle ne part pas non plus si le programme ou les données
de l'interface sont dans le coffre, les worktrees ou un dossier jetable : l'agent pourrait les changer. Aucun serveur MCP n'y est joint, aucun sous-agent n'y part.

**Une exception** s'écrit d'avance dans `exceptions-taches.json`, au dossier de données,
pour une tâche et une commande :

```json
{"exceptions": {"revue-des-notes-du-coffre": [
  {"types": ["hors_zone"], "commande": "mv EN-VRAC/* DOCUMENTS/*"}]}}
```

- La commande se compare mot à mot ; `*` couvre une partie d'un mot, sous-dossiers et noms
  cachés compris, jamais un `..`, une option, un second fichier ou un lien. Une commande composée (`;`, `|`, `>`, `$`…) n'en a jamais.
- Elle part de la racine du coffre.
- `types` : `suppression`, `push_force`, `publication`, `autre_machine` (un service local
  compris), `hors_zone`, `envoi`. Un secret ne s'autorise pas.
- Mal écrite, elle annule toutes celles de la tâche, et le compte rendu le dit.

Limites : une action importante cachée dans un script ne se voit pas, ni des données glissées
dans l'adresse d'une lecture (`curl 'https://…?x=1'`) ; les tâches
`mode: commande`, sans agent, ne sont pas concernées.

## Un compte GitHub pour les agents (facultatif)

Tant que les agents poussent avec le compte de la personne, GitHub ne peut pas
exiger son approbation : on n'approuve pas sa propre PR. D'où un second compte,
invité en écriture seulement, jamais administrateur.

1. **Le jeton** : classique, `repo` et `workflow`, avec une date d'expiration (pourquoi
   pas « fine-grained » : fiche `git-hub` du dépôt OBSIA). Il se range sous `GH_TOKEN` dans le
   fichier commun chiffré. `gh auth login` le refuserait : il exige d'autres portées.
2. **`gh` et Git** : déplacer le vrai `gh` dans `~/.local/libexec/obsia/gh`, puis poser à sa place,
   dans `~/.local/bin/gh`, une enveloppe exécutable. Git la suit s'il s'authentifie par `gh auth git-credential`.

   ```sh
   #!/bin/sh
   GH_TOKEN=$("$HOME/.local/bin/sops" decrypt --extract '["GH_TOKEN"]' \
       "$HOME/.config/obsia/secrets.enc.yaml") || GH_TOKEN=
   [ -n "$GH_TOKEN" ] || { echo "gh : jeton des agents illisible, rien n'a été fait." >&2; exit 1; }
   export GH_TOKEN
   exec "$HOME/.local/libexec/obsia/gh" "$@"
   ```

   Sans jeton lisible, elle s'arrête : retomber sur le compte de la personne rouvrirait ce qu'on
   ferme. Un `GH_TOKEN` déjà présent dans l'environnement est remplacé, pour la même raison.
   Contrôler ensuite que `gh api user --jq .login` rend le second compte : sinon, un autre `gh`
   passe avant l'enveloppe dans le `PATH`. Mettre `gh` à jour, c'est remplacer le vrai programme,
   pas l'enveloppe.
3. **Le MCP `git-hub`** : son en-tête `Authorization`, dans `mcp.local.json` du dossier de données
   (`0600`), porte le même jeton, en clair. Un renouvellement se fait donc aux **deux** endroits.
4. **La règle de `main`** : PR obligatoire, une approbation exigée, annulée par toute nouvelle
   poussée, et aucun contournement autorisé, même pour un administrateur.
5. **En dernier** : `gh auth logout` avec le vrai programme, puis révoquer l'ancien jeton. Avant
   cela, un agent lancé sous le compte de l'interface peut encore lire celui de la personne.

Un agent isolé ne reçoit pas `GH_TOKEN`.

## Éprouvé par

`tests/test_deploiement.py` — un amont local (dépôt nu), un clone de service,
un lanceur factice, un serveur de page : rien à déployer, déploiement à
l'identique, dépendances réinstallées, retour arrière sur échec de
vérification (vérifié), lanceur qui meurt (sortie visible, « INCOMPLET »),
refus d'arbre sale, garde sops de l'installation, et la CI verte, rouge, en
cours ou illisible (un faux GitHub local), avec le passage forcé.
