# Cadrage — OBSIA-UI

## Problème

L'utilisateur pilote ses agents depuis une interface généraliste (AionUi), qui ne connaît pas son coffre OBSIA. À chaque nouvelle session, il doit lui réindiquer son dossier de travail, recharger OBSIA, et lui réexpliquer ce qu'est son projet : quels agents existent, quelles compétences s'appliquent, sur quoi il travaille. Il redécrit donc à l'outil ce que son coffre sait déjà.

Il rencontre la même répétition pour ses équipes : pour faire travailler ensemble les agents qu'il a l'habitude d'associer — une équipe « construction application », une équipe « optimisation OBSIA » — il doit chaque fois re-sélectionner les agents, leur modèle et leur rôle. Rien ne retient ces compositions.

S'y ajoute une gêne d'usage quotidienne : la zone de saisie des messages ne permet pas de revenir à la ligne, ce qui rend pénible la rédaction d'un message un peu long.

Ces frictions ne sont pas des défauts de l'outil généraliste, qui n'a pas à savoir ce qu'est OBSIA. Elles viennent de ce qu'OBSIA n'a pas encore d'interface qui le connaisse.

Pourquoi maintenant : le coffre est désormais structuré — projets, chantiers, agents, compétences — et sa vision fixe une interface qui vit à côté de lui, jamais dedans. Une interface qui lirait ce coffre pourrait supprimer ces réexplications.

## Utilisateur cible

Ce chantier vise d'abord une seule personne : l'auteur d'OBSIA lui-même.

- Il tient son coffre — projets, chantiers, agents, compétences, tâches — et le fait vivre à la main ; il en connaît le vocabulaire et les règles.
- Il a des connaissances de codage modestes : il sait lire, installer et lancer, mais ne veut ni compiler, ni administrer une base de données, ni tenir un service en ligne pour son usage personnel.
- Il préfère les logiciels libres et travaille sur un poste Linux ; il dispose aussi d'un téléphone.
- Son travail ne tient pas à une seule machine : ses agents, son coffre et ses modèles vivent sur une machine de son serveur personnel, tandis qu'il travaille depuis son poste. Il les rejoint par son réseau privé (son « tailnet »), jamais par l'Internet public.
- Il pilote aujourd'hui ses agents depuis une interface généraliste (AionUi), à côté de son coffre.
- Il travaille par chantiers : il ouvre un projet, le mène par étapes, s'arrête, y revient. Son travail ne tient ni dans une seule conversation, ni dans une seule journée.
- Il a l'habitude d'associer plusieurs agents sur un même travail — un qui construit, un qui relit, un qui garde le cap — et d'en confier chacun à un modèle différent selon le coût ou la capacité.

**Contexte d'usage** : il s'en sert seul, au quotidien, pour son propre travail — c'est là qu'OBSIA-UI remplace l'interface généraliste.

**Horizons (hors de ce chantier, pour situer)** : plus tard, d'autres non-développeurs installeraient OBSIA-UI chez eux, sans sa machine ni son coffre ; plus loin encore, un client ou un secteur d'activité, en version adaptée. Ces deux publics ne sont pas ceux de ce chantier et ne doivent pas alourdir sa première version.

## Solution

OBSIA-UI est une interface qui **connaît le coffre**. Elle le lit, et s'en sert pour tout ce que l'utilisateur devait jusqu'ici réexpliquer.

À l'ouverture, elle sait où il en est : elle le remet sur le chantier où il s'était arrêté, ou lui présente ses chantiers en cours. Il n'a plus de dossier à désigner ni de contexte à recharger — elle lit les projets, les chantiers, les agents et les compétences là où ils sont décrits.

Quand il travaille, elle reconnaît d'elle-même le projet et le chantier en cours, et charge l'agent qui convient sans qu'il ait à le désigner.

Elle retient ses équipes. L'utilisateur enregistre une fois les agents qu'il a l'habitude d'associer, le modèle de chacun, leur rôle, leur ordre et le chantier visé ; ensuite il les rappelle d'un geste, et l'équipe revient telle qu'il l'a pensée. Ces équipes vivent dans son coffre sous forme de fichiers : il peut les relire et les corriger lui-même, et elles survivent à l'interface.

Elle rejoint OBSIA et le coffre là où ils tournent — sur le poste lui-même ou sur une autre machine de son réseau privé — sans qu'il ait à choisir ni à reconfigurer quoi que ce soit.

Elle lui permet de mener un chantier de bout en bout depuis un seul endroit : suivre ce que fait un agent, voir ce qu'il propose, valider ou refuser, revenir sur un échange précédent d'une session longue. La zone de saisie des messages se comporte normalement — on peut revenir à la ligne.

Enfin, elle reste légère et à sa main : elle n'exige ni compte, ni service en ligne, ni base de données pour l'usage d'aujourd'hui. Rien de ce qu'elle contient n'est indispensable au-delà d'elle-même — si on la retire, le coffre reste complet et lisible à la main. Elle ne redéfinit jamais ce que le coffre décrit déjà : elle l'affiche et le pilote.

## User stories

**Ce que l'interface sait d'elle-même**

- **US-1** — En tant qu'utilisateur, je veux qu'à l'ouverture l'interface me remette sur le chantier où je m'étais arrêté, afin de reprendre mon travail sans chercher où j'en étais.
- **US-2** — En tant qu'utilisateur, je veux qu'elle me présente mes chantiers en cours quand je veux en changer, afin de choisir sans parcourir le coffre à la main.
- **US-3** — En tant qu'utilisateur, je veux qu'elle reconnaisse d'elle-même le projet et le chantier en cours et charge l'agent qui convient, afin de ne plus le désigner ni réexpliquer le contexte.
- **US-4** — En tant qu'utilisateur, je veux ne jamais avoir à désigner un dossier de travail, afin de ne plus refaire ce geste à chaque session.

**Là où tournent OBSIA et le coffre**

- **US-5** — En tant qu'utilisateur, je veux que l'interface atteigne OBSIA et mon coffre là où ils tournent, y compris sur une autre machine de mon réseau privé, afin de travailler depuis mon poste sans dépendre de l'endroit où l'interface est installée.

**Les équipes mémorisées**

- **US-6** — En tant qu'utilisateur, je veux enregistrer une équipe — les agents, le modèle de chacun, leur rôle, leur ordre et le chantier visé — afin de ne plus la reconstruire à chaque fois.
- **US-7** — En tant qu'utilisateur, je veux rappeler une équipe enregistrée d'un geste, afin de la faire travailler telle que je l'ai pensée.
- **US-8** — En tant qu'utilisateur, je veux relire et corriger une équipe enregistrée dans mon coffre, afin qu'elle reste à moi et survive à l'interface.
- **US-9** — En tant qu'utilisateur, je veux voir quels agents d'une équipe travaillent et où en est chacun, afin de suivre le travail sans ouvrir plusieurs interfaces.
- **US-10** — En tant qu'utilisateur, je veux que chaque agent reste sur le modèle que j'ai choisi pour lui, afin de répartir le coût et la charge entre les modèles.

**Le travail au quotidien**

- **US-11** — En tant qu'utilisateur, je veux pouvoir revenir à la ligne dans la zone de message, afin d'écrire un message long sans gêne.
- **US-12** — En tant qu'utilisateur, je veux suivre une session longue échange par échange, dans l'ordre, afin de mener une tâche complexe sans perdre le fil.
- **US-13** — En tant qu'utilisateur, je veux consulter le raisonnement d'un agent séparément de sa réponse, afin de savoir ce qu'il fait sans qu'il s'impose à ma lecture.
- **US-14** — En tant qu'utilisateur, je veux valider ou refuser une action qu'un agent propose, afin de garder le contrôle sur ce qui est fait.
- **US-15** — En tant qu'utilisateur, je veux mener plusieurs sessions en parallèle et basculer de l'une à l'autre, afin de ne pas être bloqué sur une seule tâche à la fois.

**Le terminal**

- **US-16** — En tant qu'utilisateur, je veux disposer d'un terminal dans l'interface pour mes propres interventions sur le système, afin de ne pas avoir à en sortir — sans que ce terminal soit jamais nécessaire au reste.

**États vides, erreurs, cas limites**

- **US-17** — En tant qu'utilisateur, si aucune session n'est en cours, je veux une page qui le dit clairement plutôt qu'un écran vide, afin de savoir que l'absence d'activité est normale.
- **US-18** — En tant qu'utilisateur, si le modèle d'un agent ne répond pas (arrêté, injoignable), je veux un message qui le nomme clairement, afin de ne pas confondre une panne de modèle avec une panne de l'interface.
- **US-19** — En tant qu'utilisateur, si un agent d'une équipe enregistrée a été retiré du coffre, je veux que l'interface me le signale au lieu de lancer une équipe incomplète, afin de ne pas travailler avec une composition qui n'existe plus.

## Critères de succès

1. **Une semaine de travail courant sans ouvrir AionUi.** L'utilisateur note le jour de sa dernière ouverture d'AionUi pour un travail que ce chantier couvre ; si sept jours passent sans qu'il en ait besoin, le critère est atteint.
2. **Aucune désignation de dossier.** Sur une semaine d'usage, le nombre de fois où l'utilisateur a dû désigner son dossier de travail est **zéro** : l'interface l'a trouvé seule à chaque ouverture.
3. **Ouverture directement sur le bon chantier.** À chaque lancement, l'interface rouvre le chantier en cours — ou propose ses chantiers en cours — sans qu'il ait à le chercher.
4. **Équipe rappelée en un geste.** L'utilisateur rappelle une équipe enregistrée en **un** geste ; en comparant à ce qu'il avait enregistré, les agents, leurs modèles, leurs rôles, leur ordre et le chantier visé sont **identiques**.
5. **Les équipes survivent à l'interface.** En supprimant l'interface, puis en la réinstallant, les équipes enregistrées se retrouvent intactes — elles étaient dans le coffre, pas dans l'interface.
6. **Le retour à la ligne fonctionne.** Dans la zone de message, appuyer sur Entrée insère une nouvelle ligne ; l'envoi se fait par un autre moyen. Observable en tapant un message de plusieurs lignes.
7. **Rien de lourd n'est exigé.** L'usage complet en solo fonctionne sans compte, sans service en ligne et sans base de données **qui appartiennent à l'interface** : observable en l'installant sur un poste neuf sans créer aucun compte ni lancer aucun service **de son fait**. Si OBSIA et le coffre se trouvent sur une autre machine du réseau privé de l'utilisateur, l'interface les y rejoint — c'est son infrastructure existante, pas un service exigé par l'interface.
8. **Le coffre reste complet sans elle.** Après suppression de l'interface, le coffre reste lisible et pilotable à la main : aucune information nécessaire au travail n'existe uniquement dans l'interface.
9. **Le travail se suit et se tranche dans l'interface.** Un agent qui propose une action attend visiblement une décision, et l'utilisateur la valide ou la refuse depuis l'interface — observable sans regarder ailleurs.

## Hors périmètre

**Refusés pour de bon — portes de la vision (quelle que soit la suite)**

- **Toute dépendance à AionUi ou à un autre harness** : l'interface vit à côté d'eux, jamais dedans.
- **Détenir la mémoire** : ni note, ni décision, ni chantier, ni historique ne vivent uniquement dans l'interface.
- **Faire entrer l'orchestration dans le cœur d'OBSIA** : compositions d'équipes, chefs, ordonnanceurs restent dans l'interface ; le cœur n'en connaît pas le format.
- **Inventer** des rôles, des agents ou des compétences : l'interface compose à partir de ce que le coffre déclare.
- **Exiger une brique qui appartienne à l'interface elle-même** — un compte, un abonnement, un service payant, un service en ligne, une base de données ou un relais — pour l'usage en solo.
- **Toute mise en ligne accessible publiquement**, tout hébergement chez un tiers exigé. *Atteindre une autre machine de son propre réseau privé n'est ni l'un ni l'autre.*
- **Être le lieu où les agents agissent sur leur environnement** : comment un agent lit et modifie le système reste l'affaire du harness et de ses outils ; l'interface pilote les agents, elle n'est pas leur environnement d'exécution.
- **Laisser le support se figer** : rien ne doit rendre inatteignable, plus tard, une application de bureau et une application mobile liées.

**Renoncés pour ce chantier — réexaminables plus tard**

- Le multi-utilisateur — comptes, plusieurs personnes, partage. *(horizon)*
- Le choix du support définitif. *(horizon)*
- Voir et piloter une session depuis un autre appareil. *(horizon)*
- Les extensions ou modules greffés.
- L'aperçu enrichi des documents produits.
- Le rejeu façon messagerie de tout l'historique mot à mot — seuls l'état courant et le fil des échanges sont montrés.
- L'exécution ou la planification des tâches récurrentes — elles restent définies et déclenchées comme le coffre le prévoit ; l'interface en montre l'état.
- Le choix des fournisseurs de modèles pris en charge en premier.

## Décisions produit

**À l'ouverture**

- L'interface rouvre le chantier sur lequel l'utilisateur travaillait en dernier ; s'il n'y en a aucun, elle affiche la liste de ses chantiers en cours — jamais un espace vide.
- Elle n'affiche **aucun** sélecteur de dossier de travail, à aucun moment.
- La liste des chantiers reflète le coffre au moment de l'affichage ; un chantier clos disparaît sans action manuelle.

**Agents**

- L'agent proposé d'office est celui que le coffre désigne pour le chantier en cours ; l'utilisateur peut en désigner un autre à tout moment.
- La liste des agents proposés correspond, à l'identique, à ceux déclarés dans le coffre ; un agent retiré disparaît sans action manuelle.

**Équipes**

- Une équipe enregistrée retient : les agents, le modèle de chacun, leur rôle, leur ordre et le chantier visé.
- Rappeler une équipe l'installe **telle qu'elle a été enregistrée** ; une modification doit être réenregistrée explicitement pour être retenue.
- Les équipes s'affichent avec leur nom et le chantier auquel elles sont liées.
- Si un agent d'une équipe n'existe plus dans le coffre, l'interface le **signale avant de lancer l'équipe**, en le nommant, et propose de le remplacer ou de continuer sans lui — jamais lancer une équipe incomplète en silence.

**Session et échanges**

- Les échanges s'affichent dans l'ordre, du plus ancien au plus récent, et l'utilisateur peut remonter le fil pour relire un échange passé.
- L'état de chaque échange est visible : en cours, terminé, ou en attente d'une décision de l'utilisateur.
- Le raisonnement d'un agent s'affiche dans un espace **distinct** de sa réponse ; quand il n'y en a pas, cet espace le dit explicitement plutôt que de rester vide.
- Plusieurs sessions peuvent être actives en même temps ; chacune garde son propre état, et agir sur l'une ne change rien aux autres.
- S'il n'y a aucune session active, l'interface le dit explicitement.

**Actions**

- Une action proposée par un agent reste marquée « en attente » jusqu'à ce que l'utilisateur la valide ou la refuse explicitement ; elle **n'expire jamais** d'elle-même, sans délai silencieux.
- Un refus est aussi explicite qu'une validation, et reste visible dans le fil.

**Zone de message**

- Entrée insère une nouvelle ligne ; l'envoi se fait par un autre moyen, indiqué à l'écran.

**Terminal**

- Un terminal est **proposé** dans l'interface ; il n'est **jamais requis** — aucun parcours de l'interface ne renvoie l'utilisateur vers lui.

**Erreurs — deux cas distincts, jamais confondus**

- Si le modèle d'un agent ne répond pas (arrêté, injoignable), l'interface affiche un message qui **nomme le modèle**, distinct de toute autre erreur.
- Si OBSIA ou le coffre sont injoignables (le réseau privé ne répond pas), l'interface le dit clairement et **nomme ce qu'elle ne joint pas** — distinct du cas « aucune session ».

## Notes

**Risques**

- **Le risque des deux interfaces.** Si OBSIA-UI ne couvre pas ce que l'utilisateur fait déjà dans AionUi, il rouvrira AionUi et l'interface s'ajoutera au lieu de remplacer. Le critère de fin (« une semaine sans AionUi ») est là pour le rendre visible tôt.
- **Le risque de réécrire pour rien.** Une première version existe déjà et fonctionne : agents du coffre, choix des modèles, raisonnement séparé, délégation entre agents, accès depuis le téléphone. La reprendre est l'hypothèse de départ ; repartir de zéro serait un coût à justifier.
- **Le risque des définitions divergentes.** Le coffre fait foi pour les agents, les compétences et les rôles. Si l'interface en tenait une copie, deux versions du même agent finiraient par se contredire.

**Dépendances**

- Le coffre OBSIA, qui décrit projets, chantiers, agents et compétences : l'interface le lit, elle ne le remplace pas.
- Le réseau privé de l'utilisateur et sa machine de serveur : ils existent déjà et ne sont pas fournis par ce chantier.
- Une interface généraliste (AionUi) reste utilisée tant que ce chantier n'est pas fini — c'est la référence dont on veut sortir.

**Hypothèses**

- Le coffre est joignable depuis l'endroit où l'interface tourne (le poste ou la machine de serveur), et l'écriture s'y limite aux zones que son contrat autorise.
- Au moins un modèle, local ou distant, est disponible pour un agent ; l'interface n'en fournit aucun.
- Les équipes enregistrées n'ont pas à être partagées avec une autre personne dans ce chantier — le multi-utilisateur est hors périmètre.

**Architecture (constat, pas choix)**

- L'interface doit être conçue dès le départ pour joindre OBSIA et le coffre **à travers un réseau** ; le cas « tout sur une seule machine » est un cas particulier du cas « accès distant », pas l'inverse. Le choix concret revient à la porte suivante.
