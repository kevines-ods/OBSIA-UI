# Cadrage — obsia-link

## Problème
L'utilisateur pilote des agents IA depuis un coffre Obsidian (OBSIA), sur plusieurs appareils aux systèmes différents — un ordinateur et un téléphone — avec, à terme, un serveur personnel non encore opérationnel. Claude Code lui donne déjà une continuité de session pour les échanges avec les modèles Claude, mais rien ne couvre le reste de son usage : des modèles exécutés localement, d'autres fournisseurs par API, et la possibilité de confier une tâche à un agent puis de vérifier, changer d'appareil en main, où elle en est et si elle attend une décision. Quand il change d'appareil dans ces cas-là, il perd la visibilité sur le travail en cours et ne peut plus intervenir dessus tant qu'il n'est pas revenu au premier appareil.

## Utilisateur cible
Une seule personne, propriétaire du coffre OBSIA et de l'infrastructure associée (un poste de travail Linux, un téléphone, un serveur personnel à venir). Elle a des connaissances de codage modestes, une préférence marquée pour les logiciels libres, et gère déjà elle-même agents, compétences et tâches planifiées dans son coffre.

## Solution
Un outil qui donne accès aux agents déjà décrits dans le coffre OBSIA, permet de choisir quel modèle répond pour chacun (local ou par API), et affiche l'état d'une session en cours — ce que l'agent fait, ce qui attend une validation — de façon identique quel que soit l'appareil utilisé pour la regarder. L'outil ne redéfinit jamais ce que le coffre décrit déjà : il l'affiche et le pilote.

## User stories
- US-1 : En tant qu'utilisateur, je veux démarrer une session avec un agent du coffre en choisissant son modèle, afin de travailler avec le fournisseur de mon choix pour cette tâche.
- US-2 : En tant qu'utilisateur, je veux consulter l'état d'une session en cours depuis un autre appareil que celui qui l'a démarrée, afin de ne pas perdre le fil quand je change de contexte.
- US-3 : En tant qu'utilisateur, je veux valider ou refuser une action qu'un agent propose, depuis n'importe quel appareil, afin de garder le contrôle sans devoir revenir au premier appareil.
- US-4 : En tant qu'utilisateur, je veux retrouver l'état exact d'une session après avoir fermé puis rouvert l'interface, afin que fermer un onglet ne fasse rien perdre.
- US-5 : En tant qu'utilisateur, je veux que la liste des agents proposés reflète exactement ceux déclarés dans le coffre, afin de ne jamais avoir deux définitions divergentes du même agent.
- US-6 : En tant qu'utilisateur, si aucune session n'est en cours, je veux une page qui le dit clairement plutôt qu'un écran vide sans explication, afin de savoir que l'absence d'activité est normale.
- US-7 : En tant qu'utilisateur, si le modèle choisi ne répond pas (arrêté, injoignable), je veux un message qui l'indique clairement, afin de ne pas confondre une panne de modèle avec une panne de l'outil.
- US-8 : En tant qu'utilisateur, je veux voir si l'agent est en train de réfléchir et pouvoir consulter ce raisonnement séparément de sa réponse, afin de savoir ce qu'il fait même quand le modèle le permet mais que l'interface ne le montre pas.
- US-9 : En tant qu'utilisateur, je veux consulter les tours précédents d'une session longue (plusieurs échanges), afin de suivre une tâche complexe — une construction menée par le bâtisseur, un dépannage à plusieurs étapes — sans perdre le fil.
- US-10 : En tant qu'utilisateur, je veux qu'un agent du coffre puisse déléguer une sous-tâche à un autre agent du coffre exécuté sur un modèle différent, afin de répartir le coût et la charge entre plusieurs modèles.
- US-11 : En tant qu'utilisateur, je veux pouvoir avoir plusieurs sessions actives en parallèle et basculer de l'une à l'autre, afin de ne pas être bloqué sur une seule tâche à la fois.

## Critères de succès
- Une session démarrée sur un appareil est consultable et pilotable depuis un second appareil, sans ressaisie ni reconnexion manuelle du contexte.
- Fermer puis rouvrir l'interface sur un appareil restitue le même état de session qu'avant la fermeture.
- La liste des agents affichés correspond, à l'identique, aux agents déclarés dans `IA/agents/` du coffre (le frontmatter fait foi — VAULT-CONTRACT.md §11).
- Une action en attente de validation reste visible et actionnable tant qu'elle n'a pas été traitée, quel que soit l'appareil qui la traite.
- Quand le modèle en cours produit une trace de raisonnement, elle est consultable dans un espace distinct de la réponse finale, sans avoir à la chercher dans le fil de conversation.
- Une session de plusieurs tours reste consultable tour par tour, dans l'ordre, même après qu'elle ait avancé.
- Un agent qui délègue une sous-tâche à un autre agent du coffre le fait sur un modèle distinct de celui de l'agent délégant, sans que l'utilisateur ait à le configurer manuellement à chaque délégation.
- Plusieurs sessions actives peuvent coexister, chacune consultable et pilotable indépendamment, sans qu'agir sur l'une affecte l'état ou les droits d'une autre.

## Hors périmètre
- Rejouer un historique complet de conversation façon messagerie — seul l'état courant d'une session est montré, pas son déroulé mot à mot.
- Une application mobile native distribuée en magasin d'applications.
- Un terminal intégré, des extensions/plugins, un aperçu enrichi de documents produits.
- Plusieurs comptes ou plusieurs utilisateurs.
- Toute mise en ligne accessible publiquement dès cette première version.
- Un système de rôles ou d'équipe défini dans cet outil : les rôles restent uniquement ceux déclarés dans les agents du coffre.
- L'exécution ou la planification de tâches récurrentes : elles restent définies et déclenchées comme le prévoit déjà le coffre ; l'outil se contente d'en montrer l'état.
- Le choix technique du ou des fournisseurs de modèles pris en charge en premier : décidé à la porte suivante, pas ici.

## Décisions produit
- Quand aucune session n'est active, l'interface affiche explicitement l'absence d'activité plutôt qu'un espace vide.
- Quand le modèle configuré pour une session ne répond pas, l'interface affiche un message distinct de toute autre erreur, nommant le modèle en cause.
- Une action en attente de validation reste signalée comme telle jusqu'à ce que l'utilisateur choisisse explicitement de la valider ou de la refuser — jamais de délai après lequel elle expire silencieusement.
- La liste des agents proposés se limite à ceux déclarés dans `IA/agents/` du coffre au moment de l'affichage ; un agent retiré du coffre disparaît de la liste sans action manuelle supplémentaire.
- Le raisonnement d'un modèle, quand il existe, s'affiche dans un espace séparé de la réponse — jamais mélangé au fil de discussion, pour rester consultable sans s'imposer à qui ne veut pas le lire.
- Quand le modèle en cours ne produit aucune trace de raisonnement, cet espace le dit explicitement plutôt que de rester vide sans explication — pour ne jamais laisser croire qu'un raisonnement invisible existe alors qu'il n'y en a simplement pas.
- Le téléphone rejoint une session existante par un code QR affichant l'adresse et le jeton, plutôt que par une saisie manuelle.

## Notes
- Risque : le coffre OBSIA (`Mon coffre/`) n'est pas accessible depuis toutes les sessions de travail (par exemple une session cloud) — l'outil doit fonctionner depuis un poste qui, lui, a cet accès (le PC de l'utilisateur, à terme le serveur personnel).
- Dépendance : le serveur personnel visé pour l'hébergement final n'est pas encore opérationnel ; la première version tourne depuis le poste de travail.
- Hypothèse : un modèle exécuté localement (via Ollama) est déjà disponible ou installable sans effort sur le poste de travail de l'utilisateur.
- Hypothèse : le coffre reste accessible en lecture (agents, skills, MCP, tâches) **et en écriture** (zones du §2 du contrat — `brouillon/`, `mémoire/<agent>/`) depuis l'endroit où l'outil s'exécute.
