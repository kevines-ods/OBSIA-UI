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
- Le clone : le dépôt Git qui contient le code en service (le dossier du
  paquet `obsia_ui`). Pas de dépôt Git : la section le dit et n'offre que le
  redémarrage.
- La version en service : le `HEAD` lu **au démarrage du processus** (et non
  relu à chaque fois). Si le `HEAD` du disque diffère, l'interface affiche
  « redémarrage nécessaire ».
- Les 5 dernières PR : `git log --merges --first-parent -5` sur `HEAD`. Pour
  chacune : numéro, titre, première ligne non vide du corps, date. Les fusions
  sans numéro de PR sont affichées telles quelles.
- « Disponible » : comparaison entre `HEAD` et `origin/<branche suivie>` dans
  le clone, **sans fetch lancé par l'interface** (c'est le déployeur qui
  fetch) ; la date du dernier fetch est affichée.

**M2 — Le mode est un réglage du déployeur, pas de l'interface.** Il vit dans
le fichier de réglages que le déployeur lit déjà (le `.env` du service) :
`OBSIA_UI_MISE_A_JOUR=auto|manuel`, `auto` par défaut (comportement
inchangé). En `manuel`, `deployer.sh` fait son fetch et note « disponible »,
mais n'avance pas. L'interface écrit ce réglage, sur place, avec une copie
datée du fichier à côté de lui ; la section affiche la commande qui la
   restaure **à la main, sans l'interface** (un `.env` abîmé peut empêcher le
   service de démarrer). Fichier de réglages absent ou illisible : le mode
   n'est pas proposé, et la raison est dite. Pas de timer installé : la section le dit
(« le suivi automatique n'est pas installé ») et le mode n'est pas proposé.

**M3 — Les deux boutons passent par des commandes déjà existantes.**
- **Mettre à jour** : lance `deploiement/deployer.sh --forcer-manuel` (une
  passe, même en mode manuel) en tâche détachée. Le résultat se lit dans la
  trace du déployeur, puis la page se recharge après le redémarrage.
- **Redémarrer** : si le processus tourne dans une unité systemd utilisateur
  (nom lu dans `/proc/self/cgroup`), `systemctl --user restart <unité>` en
  tâche détachée ; sinon `lancer-obsia-ui.sh` s'il est à côté du clone ;
  sinon bouton grisé, avec la raison.
- La réponse HTTP part **avant** le redémarrage, et la page affiche
  « redémarrage… » puis se reconnecte.

**M4 — Qui peut cliquer.** Seule la personne, par l'interface authentifiée
(jeton d'interface), avec une confirmation. Aucun agent ni outil du harnais
ne peut appeler ces routes : elles sont refusées à toute requête venue d'un
bac ou d'un relais, comme les autres actions réservées à la personne. **Une seule garde,
commune** aux routes de M3, posée en U2 et réutilisée en U3, jamais
recopiée. Chaque clic est consigné au journal de l'interface, **en copie** :
ce qui a été déployé, et quand, se lit dans la trace du déployeur et dans Git,
jamais seulement dans l'interface.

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
| U3 | M2 mode auto/manuel (déployeur + réglage) + M3 Mettre à jour | à faire |
