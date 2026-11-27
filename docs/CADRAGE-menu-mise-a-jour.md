# Cadrage — le menu « Mise à jour »

Statut : proposé (2026-11-27), à relire par le `visionnaire` (cap) et le
`contradicteur` (relecture adverse).

## Problème

Une installation d'OBSIA-UI suit `main` grâce à `deploiement/deployer.sh`,
lancé par un timer systemd utilisateur (`installer-timer`, toutes les 5 min) :
avance sans conflit (ff-only), redémarrage par `lancer-obsia-ui.sh`,
vérification (unité active, page en 200), retour arrière en cas d'échec.
Depuis l'interface, la personne ne voit rien de tout cela : elle ne peut ni
choisir de garder la main, ni savoir ce qui a changé, ni redémarrer.

## Décisions de l'utilisateur (2026-11-27)

1. Une section **Mise à jour** dans le menu de configuration.
2. **Automatique** (comme aujourd'hui) ou **manuel** : en manuel, le timer
   vérifie `main` sans déployer, et l'interface affiche « mise à jour
   disponible (N commits) » avec un bouton **Mettre à jour**, qui lance le même
   déployeur, retour arrière compris.
3. **Redémarrer** : l'interface trouve comment elle a été lancée. Si elle ne
   trouve pas, le bouton est grisé et la raison est affichée.
4. **Les 5 dernières PR** : lues dans l'historique Git local du clone
   (commits de fusion), sans GitHub ni jeton.
5. Tout se lit ou se refuse : la section suppose un clone Git, un lanceur
   connu et, pour le mode, un timer ; partout où une supposition échoue, elle
   le dit et retire le geste concerné.

## Décisions techniques proposées

**M1 — Ce que l'interface lit, et d'où.**
- Le clone : le dépôt Git du dossier d'où le processus a été lancé
  (`WorkingDirectory` de l'unité, sinon le dossier du lanceur), nommé à
  l'écran. Pas de dépôt Git : la section le dit et n'offre que le
  redémarrage. Arbre modifié : « version locale modifiée », jamais un commit
  présenté comme le code servi.
- Le **commit en service** : le `HEAD` lu **au démarrage du processus**. Si le
  `HEAD` du disque diffère : « redémarrage nécessaire ». Ce n'est pas
  `VERSION_SERVIE` (empreinte des fichiers statiques, en-tête
  `X-Obsia-Version`), qui garde son rôle : les deux notions portent deux noms.
- Les 5 dernières fusions : `git log --merges --first-parent -5` sur `HEAD`.
  Le titre d'une PR n'est pas dans Git : on affiche le numéro (extrait du
  sujet « Merge pull request #N »), la **première ligne non vide du corps**
  (c'est le titre que GitHub y écrit), la date ; une fusion sans numéro
  s'affiche avec son sujet tel quel.
- **Disponibilité** : `HEAD` comparé à `origin/<branche suivie>`, **sans fetch
  lancé par l'interface**. La date du dernier contrôle est le mtime de
  `.git/FETCH_HEAD`. « À jour » ne s'affiche que si ce contrôle date de moins
  d'une heure ; sinon « disponibilité inconnue (dernier contrôle : jamais /
  <date>) ». Branche suivie introuvable : refus nommé.

**M2 — Le mode est un réglage du déployeur, pas de l'interface.**
`OBSIA_UI_MISE_A_JOUR=auto|manuel`, `auto` par défaut (comportement
inchangé), dans le fichier de réglages du service. En `manuel`,
`deployer.sh` fait son fetch mais n'avance pas, **sauf demande en attente**
(M3).
- Le fichier : celui que nomme `OBSIA_UI_ENV` dans l'environnement du
  service, déjà résolu par le lanceur ; jamais recalculé. Absent ou illisible :
  le mode n'est pas proposé, et la raison est dite.
- L'écriture est atomique : fichier temporaire dans le même dossier, puis
  `rename` sur la cible résolue (jamais sur un lien), puis relecture de
  contrôle. Une seule ligne change.
- Copie datée à côté, en **0600** ; **aucune copie, et aucune écriture**, si le
  fichier porte encore un secret (`OBSIA_UI_TOKEN` non migré) : la section dit
  de le migrer d'abord. La section affiche la commande qui restaure la copie
  **à la main, sans l'interface**.
- Pas de timer installé : la section le dit (« le suivi automatique n'est pas
  installé ») et le mode n'est pas proposé.

**M3 — Les deux boutons passent par systemd, hors du processus de
l'interface.** Un enfant du serveur mourrait avec lui au redémarrage : le
retour arrière du déployeur ne s'exécuterait jamais.
- **Le déployeur et l'interface lisent les mêmes chemins.** `installer-timer`
  lit l'environnement de l'unité de l'interface (`systemctl --user show -p
  Environment obsia-ui.service`) et en reprend `OBSIA_UI_ENV` dans l'unité du
  déployeur ; il y écrit aussi `OBSIA_UI_DATA=$DEPOT/data` (le défaut de
  `config.py`, l'interface n'en porte pas) et `OBSIA_UI_TRACE`. L'interface
  lit l'environnement de l'unité du déployeur, variable par variable avec un
  vrai déséchappement (un chemin peut contenir une espace). « Mettre à jour »
  et le choix du mode sont grisés avec la raison si `OBSIA_UI_TRACE` manque,
  ou si le fichier de réglages **résolu** du déployeur n'est pas celui de
  l'interface (et non pas seulement si la variable manque : le déployeur a
  ses propres replis). Aucun chemin n'est deviné.
- **Mettre à jour** n'existe que si le timer est installé. Le clic écrit une
  **demande** dans `$OBSIA_UI_DATA/demande-de-mise-a-jour`, de façon atomique
  (temporaire puis `rename`). Elle porte un **identifiant** et sa date. Puis
  `systemctl --user start --no-block obsia-ui-deploiement.service`, l'unité
  oneshot du timer, avec son propre environnement et son propre cgroup.
- Le déployeur **consomme la demande juste après avoir pris son verrou**, en
  la renommant `…en-cours`, avant ses autres vérifications. Toute sortie qui
  suit consigne une ligne qui reprend l'identifiant, puis supprime le
  `…en-cours` : arbre modifié, **fetch en échec** (capturé, plus laissé à
  `set -e`), et **« déjà à jour »** (silencieux aujourd'hui, consigné quand une
  demande a été consommée). Une sortie qui survient avant le verrou (réglages
  illisibles) ne peut rien consigner : la demande expire. Une demande ou un
  `…en-cours` de plus de 24 h (passage tué) est balayé et consigné.
  En mode manuel, il n'avance que si une demande est consommée.
- Si le verrou est pris (passage du timer en cours), la demande n'est pas
  lue et reste : elle sera servie au passage suivant. L'écran dit « demande
  enregistrée, en attente », puis affiche la ligne de la trace qui porte
  **son** identifiant (chemin lu dans l'environnement de l'unité, jamais
  deviné), ou « en attente depuis <durée> ».
- **Redémarrer** : si le processus est dans une unité **utilisateur** (sous
  `user@<uid>.service/`), au suffixe `.service`, dont le cgroup (`systemctl
  --user show -p ControlGroup`) est celui de `/proc/self/cgroup`, alors
  `systemctl --user restart <unité>`. (Le `MainPID` ne sert pas : c'est
  `sops exec-env`, le python en est un enfant — mesuré le 2026-11-27.) Sinon
  `lancer-obsia-ui.sh` à côté du clone. Sinon bouton grisé, avec la raison.
- `systemctl` et `git` sont résolus en chemin absolu au démarrage ; introuvable : les
  deux boutons sont grisés, avec la raison.
- La réponse HTTP part **avant** l'appel, et la page affiche
  « redémarrage… » puis se reconnecte.

**M4 — Qui peut cliquer.** Seule la personne, par l'interface authentifiée,
avec une confirmation. Les deux routes sont en **POST**, avec le jeton **en
en-tête**, jamais dans l'URL. La confirmation est vérifiée côté serveur : un
champ de confirmation dans le corps, en plus de la boîte de dialogue. La garde est le **jeton d'interface**, comme
pour toute route : les bacs et les outils du harnais en sont privés
(`bac.epurer`), c'est ce qui en écarte les agents ; aucun autre porteur n'est
inventé. **Une seule fonction**, commune aux routes de M3, posée en U2 et
réutilisée en U3, jamais recopiée. Chaque clic est consigné au journal de
l'interface, **en copie** : ce qui a été déployé, et quand, se lit dans la
trace du déployeur et dans Git, jamais seulement dans l'interface.

## Hors périmètre

- Une installation sans dépôt Git (paquet, future application de bureau) :
  pas de « version en service » ; elle devra fournir sa propre lecture de
  version et son lanceur pour retrouver ces gestes.

- Choisir une autre branche que celle suivie ; revenir à une version
  ancienne depuis l'interface (le retour arrière automatique du déployeur
  reste le seul).
- Une installation sans systemd qui voudrait le mode automatique (elle n'a
  pas de timer : section limitée à M1 et au redémarrage par le lanceur).

## Tranches

| Tranche | Contenu | Livre |
| --- | --- | --- |
| U1 | M1 : section en lecture seule (version en service, « redémarrage nécessaire », 5 dernières PR, « disponible ») | à faire |
| U2 | M3 Redémarrer + M4 | à faire |
| U3 | M2 mode auto/manuel (déployeur : mode + demande en attente ; réglage) + M3 Mettre à jour | à faire |
