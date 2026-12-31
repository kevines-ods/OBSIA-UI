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

À l'ouverture, elle sait où il en est : elle le remet sur le chantier où il s'était arrêté, ou lui présente ses chantiers en cours. Il n'a plus de dossier à désigner ni de contexte à recharger — elle lit les projets, les chantiers, les agents et les compétences là où ils sont décrits. *En mode simple, il n'y a pas de chantier à ouvrir : le fil part du coffre, sur `assistant`, et c'est la conversation qui ramène au chantier (US-1, US-35). Un fil déjà engagé dans un chantier se retrouve tel quel — le chantier n'est pas perdu, il n'est pas nommé.*

Quand il travaille, elle reconnaît d'elle-même le projet et le chantier en cours, et charge l'agent qui convient sans qu'il ait à le désigner — **en mode complet** : c'est le geste d'ouvrir un chantier qui choisit l'agent, et rien d'autre. En mode simple, elle ne présélectionne personne : le fil part du coffre, sur `assistant` — le chantier déjà engagé reste celui de la session, sans être nommé — et **c'est la demande qui amène l'agent qui convient** (US-35).

Pour faire travailler ses agents, elle **pilote les agents en ligne de commande qu'il a déjà installés** — `claude`, `opencode`, `vibe` — en leur parlant le protocole commun **ACP** : elle les convoque, ils travaillent avec leurs propres outils, et c'est le harness qui agit sur le système, pas elle. Un modèle appelé **en direct** (local ou par API) reste un chemin **complet** : ce qu'elle sait faire avec un agent piloté, elle doit pouvoir le faire sans lui.

*Amendé le 2026-12-22 (orchestrateur, O0) : l'équipe d'un projet se réduit à agent → version, réglée au menu du projet ; ni ordre, ni rôle, ni rappel.* Elle retient ses équipes. L'utilisateur enregistre une fois les agents qu'il a l'habitude d'associer, le modèle de chacun, leur rôle, leur ordre et le chantier visé ; ensuite il les rappelle d'un geste, et l'équipe revient telle qu'il l'a pensée. Ces équipes vivent dans son coffre sous forme de fichiers : il peut les relire et les corriger lui-même, et elles survivent à l'interface.

Elle rejoint OBSIA et le coffre là où ils tournent — sur le poste lui-même ou sur une autre machine de son réseau privé — sans qu'il ait à choisir ni à reconfigurer quoi que ce soit.

Elle lui permet de mener un chantier de bout en bout depuis un seul endroit : suivre ce que fait un agent, voir ce qu'il propose, valider ou refuser, revenir sur un échange précédent d'une session longue. La zone de saisie des messages se comporte normalement — on peut revenir à la ligne, et **coller** un texte de plusieurs lignes ; ce qui s'affiche dans le fil se **sélectionne et se copie** comme n'importe quel texte. Quand le contexte d'une session approche d'un seuil qu'il a fixé lui-même, elle le prévient et lui laisse repartir de zéro **sans fermer la session** — le carnet du chantier étant tenu, ce qui était à garder est déjà ailleurs. Où en est ce contexte, il le voit **hors du fil des échanges**, sans avoir à le chercher dans le fil — en permanence en mode complet ; le mode simple, lui, n'affiche pas ce repère, mais l'alerte de seuil y reste due.

Les serveurs MCP que son coffre déclare, elle les montre et les pilote : lesquels existent, lesquels sont actifs pour elle, lequel ne répond plus. *(Amendé le 2026-10-22, phase 21 : un serveur n'est plus actif « pour elle » mais pour une version d'agent — US-56, US-57.)* Elle n'en déclare aucun — ce qui existe se décide dans le coffre. *(Amendé le 2026-12-15 : sauf les outils qu'elle sert elle-même — US-135.)*

Et si ce vocabulaire — chantier, équipe, session, serveur, terminal — n'est pas le sien, elle sait s'en passer : un **mode simple** n'ouvre que le fil, et il ne **choisit jamais** de chantier — il part du coffre, sur **`assistant`**, et c'est `assistant` qui renvoie à l'agent qui convient selon ce qu'on lui demande. Ce rôle est déjà le sien dans le coffre : il y est décrit comme l'interlocuteur par défaut qui oriente vers le bon agent. On ne présélectionne donc aucun agent de chantier, et **aucun agent ne change sans qu'on l'ait demandé** — un seul geste rend tout le reste. Ce mode ne retire rien du travail en cours : en basculant depuis le mode complet, même session, même agent, même chantier, **rien n'est perdu ni rechargé** ; ce qu'il retire, c'est le décor et les gestes de navigation. Et l'interface se rouvre dans le mode où on l'a laissée, **et le fil avec** — donc le chantier s'il y en avait un, que ce mode ne nomme pas. *Amendé le 2026-10-21 (phase 20) : le mode simple est **supprimé**, voir « Décisions produit », section « L'interface modulaire (2026-10-21) ». Ce qui reste de ce paragraphe : un fil neuf ouvert sans chantier part du coffre, sur `assistant`, et rien ne choisit un chantier à sa place.*

Enfin, elle reste légère et à sa main : elle n'exige ni compte, ni service en ligne, ni base de données pour l'usage d'aujourd'hui. Rien de ce qu'elle contient n'est indispensable au-delà d'elle-même — si on la retire, le coffre reste complet et lisible à la main. Elle ne redéfinit jamais ce que le coffre décrit déjà : elle l'affiche et le pilote.

## User stories

**Ce que l'interface sait d'elle-même**

- **US-1** — En tant qu'utilisateur, je veux qu'à l'ouverture l'interface me remette sur le chantier où je m'étais arrêté, afin de reprendre mon travail sans chercher où j'en étais. *En mode complet : le chantier. En mode simple, elle ne **choisit** pas de chantier — le fil part du coffre, sur `assistant` — et c'est la conversation qui ramène au chantier ; un fil déjà engagé se retrouve tel quel, sans que le chantier soit nommé. La finalité tient, le chemin change (US-35).*
- **US-2** — En tant qu'utilisateur, je veux qu'elle me présente mes chantiers en cours quand je veux en changer, afin de choisir sans parcourir le coffre à la main. *Le geste vit en mode complet ; en mode simple, c'est la conversation qui y ramène.*
- **US-3** — En tant qu'utilisateur, je veux qu'elle reconnaisse d'elle-même le projet et le chantier en cours et charge l'agent qui convient, afin de ne plus le désigner ni réexpliquer le contexte. *En mode simple, elle ne le nomme pas et ne charge aucun agent de chantier d'office : le fil part sur `assistant`, et n'en change que si on le demande (US-35). Le chantier, lui, n'est pas perdu — c'est la session qui le porte (critère 15).*
- **US-4** — En tant qu'utilisateur, je veux ne jamais avoir à désigner un dossier de travail, afin de ne plus refaire ce geste à chaque session.
  - *Précision datée du 2026-12-13 (décision de Kev, pièces jointes)* : joindre un **fichier** au message n'est pas désigner un dossier de travail. L'interface porte un seul sélecteur de fichier, celui des pièces jointes du « + » (« Joindre un fichier ») ; aucun sélecteur de dossier.

**Là où tournent OBSIA et le coffre**

- **US-5** — En tant qu'utilisateur, je veux que l'interface atteigne OBSIA et mon coffre là où ils tournent, y compris sur une autre machine de mon réseau privé, afin de travailler depuis mon poste sans dépendre de l'endroit où l'interface est installée.

**Les équipes mémorisées**

- ~~US-6~~ **Retirée le 2026-12-22 (orchestrateur, O0)** — la boucle d'équipe et le rappel d'équipe sont retirés ; l'équipe d'un projet n'est plus qu'agent → version (US-112). Texte d'origine : **US-6** — En tant qu'utilisateur, je veux enregistrer une équipe — les agents, le modèle de chacun, leur rôle, leur ordre et le chantier visé — afin de ne plus la reconstruire à chaque fois.
- ~~US-7~~ **Retirée le 2026-12-22 (orchestrateur, O0)** — la boucle d'équipe et le rappel d'équipe sont retirés ; l'équipe d'un projet n'est plus qu'agent → version (US-112). Texte d'origine : **US-7** — En tant qu'utilisateur, je veux rappeler une équipe enregistrée d'un geste, afin de la faire travailler telle que je l'ai pensée.
- ~~US-8~~ **Retirée le 2026-12-22 (orchestrateur, O0)** — la boucle d'équipe et le rappel d'équipe sont retirés ; l'équipe d'un projet n'est plus qu'agent → version (US-112). Texte d'origine : **US-8** — En tant qu'utilisateur, je veux relire et corriger une équipe enregistrée dans mon coffre, afin qu'elle reste à moi et survive à l'interface.
- ~~US-9~~ **Retirée le 2026-12-22 (orchestrateur, O0)** — la boucle d'équipe et le rappel d'équipe sont retirés ; l'équipe d'un projet n'est plus qu'agent → version (US-112). Texte d'origine : **US-9** — En tant qu'utilisateur, je veux voir quels agents d'une équipe travaillent et où en est chacun, afin de suivre le travail sans ouvrir plusieurs interfaces.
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
- ~~US-19~~ **Retirée le 2026-12-22 (orchestrateur, O0)** — la boucle d'équipe et le rappel d'équipe sont retirés ; l'équipe d'un projet n'est plus qu'agent → version (US-112). Texte d'origine : **US-19** — En tant qu'utilisateur, si un agent d'une équipe enregistrée a été retiré du coffre, je veux que l'interface me le signale au lieu de lancer une équipe incomplète, afin de ne pas travailler avec une composition qui n'existe plus.

**Écrire et copier**

- **US-20** — En tant qu'utilisateur, je veux coller un texte de plusieurs lignes dans la zone de saisie, afin de ne pas le retaper ligne à ligne.
- **US-21** — En tant qu'utilisateur, je veux sélectionner et copier le texte affiché dans le fil, afin de le réutiliser ailleurs sans repasser par une autre interface.

**Les serveurs MCP que le coffre déclare**

- **US-22** — En tant qu'utilisateur, je veux voir dans l'interface les serveurs MCP que mon coffre déclare, afin de savoir lesquels existent sans ouvrir les fichiers du dépôt.
- **US-23** — En tant qu'utilisateur, je veux activer ou désactiver un serveur MCP pour cette interface, afin de n'embarquer que ceux dont j'ai besoin, sans rien changer dans le coffre. *Amendée le 2026-10-22 (phase 21) : l'activation passe de l'interface entière à chaque version (US-56) ; le module MCP ne fait plus que contrôler (US-57).*
- **US-24** — En tant qu'utilisateur, je veux qu'un serveur MCP activé soit éprouvé et, s'il ne répond pas, nommé, afin de distinguer un outil manquant d'une panne de l'interface ou du modèle.

**Les fichiers du coffre**

- **US-37** — En tant qu'utilisateur, je veux parcourir les fichiers de mon coffre, ouvrir une note et copier son chemin, afin de retrouver un fichier sans passer par un terminal.

**Le contexte d'une session**

- **US-25** — En tant qu'utilisateur, je veux fixer moi-même le seuil d'usage du contexte à partir duquel être prévenu, afin de choisir le moment où je réagis au lieu de le subir.
- **US-26** — En tant qu'utilisateur, je veux être prévenu quand le contexte d'une session approche de ce seuil, afin de ne pas découvrir trop tard que le modèle a perdu le fil.
- **US-27** — En tant qu'utilisateur, je veux réinitialiser le contexte d'une session sans la fermer, afin de repartir de zéro sans perdre la session — son agent, son chantier et ses droits restent ; le fil, lui, repart à vide.
- **US-34** — En tant qu'utilisateur, je veux voir où en est l'usage du contexte de la session, dans une zone **hors du fil des échanges**, afin de savoir où j'en suis sans avoir à le chercher dans le fil. *Le repère est permanent en mode complet ; le mode simple ne l'affiche pas (critère 14, US-35). L'alerte de seuil, elle, reste due dans les deux modes.*

**La voix — dicter et écouter**

- **US-28** — En tant qu'utilisateur, je veux dicter un message à la voix, afin d'écrire sans clavier.
- **US-29** — En tant qu'utilisateur, je veux écouter une réponse en audio, afin de suivre le travail sans rester devant l'écran.
- **US-30** — En tant qu'utilisateur, je veux que l'interface reste entièrement utilisable quand aucun service vocal ne répond, afin de ne jamais dépendre d'une brique pour travailler.

**Piloter les agents**

- **US-31** — En tant qu'utilisateur, je veux que l'interface pilote les agents en ligne de commande que j'ai déjà installés (`claude`, `opencode`, `vibe`) par leur protocole commun, afin de travailler avec les mêmes agents que dans mon terminal, sans en sortir.
- **US-32** — En tant qu'utilisateur, je veux voir lesquels de ces agents sont installés sur la machine et lesquels manquent, afin de ne pas lancer un agent absent.
- **US-33** — En tant qu'utilisateur, je veux que, même sans aucun agent en ligne de commande installé, l'interface reste utilisable et qu'un message parte par le chemin direct, afin de ne jamais dépendre d'un harness.

**Deux modes — simple et complet**

- ~~US-35~~ **Retirée le 2026-10-21 (phase 20)** — le mode simple est supprimé ; seul survit le fil neuf sans chantier, ouvert sur `assistant` au niveau du coffre (US-53). Texte d'origine : **US-35** — En tant qu'utilisateur, je veux passer d'un mode simple — le fil, rien d'autre, **ouvert sur l'agent `assistant` au niveau du coffre, jamais dans un chantier** — à un mode complet — équipes, chantier, sessions, MCP, terminal — par un seul geste, afin de me servir de l'interface sans apprendre tout son vocabulaire. *Ce qu'il ne fait jamais, c'est **choisir** un chantier : un fil où l'on est entré par bascule reste le même fil, et le rouvrir le rend tel quel (US-36, critère 15).*
- ~~US-36~~ **Retirée le 2026-10-21 (phase 20)**, avec le mode qu'elle rouvrait. Texte d'origine : **US-36** — En tant qu'utilisateur, je veux que l'interface se rouvre dans le mode où je l'ai laissée, afin de ne pas rebasculer à chaque ouverture.

**Retours de test du 2026-10-19**

*Huit manques relevés à l'usage, consignés à la suite du test utilisateur du même jour. Chacun porte son numéro de retour d'origine, pour que le plan et le carnet s'y renvoient sans ambiguïté.*

- **US-38** — En tant qu'utilisateur, je veux que l'interface me propose les modèles qu'un agent sait servir, afin d'en choisir un sans avoir à en taper le nom de mémoire. *Retour n°1.*
- **US-39** — En tant qu'utilisateur, je veux que le fil des échanges s'affiche **au-dessus** de la zone de message, afin de lire la conversation dans le sens où elle se déroule. *Retour n°2.*
- **US-40** — En tant qu'utilisateur, je veux **renommer** une conversation, afin de retrouver la bonne quand plusieurs portent le même nom. *Retour n°3.*
- **US-41** — En tant qu'utilisateur, je veux **supprimer** une conversation devenue inutile, afin que la liste reste courte et lisible. *Retour n°4.*
- **US-42** — En tant qu'utilisateur, je veux que la zone de message occupe **toute la largeur** de l'écran et que le bouton d'envoi soit **sous** elle, afin de disposer d'un vrai espace pour écrire. *Retour n°5.*
- **US-43** — En tant qu'utilisateur, je veux **créer plusieurs versions nommées d'un agent existant** — « assistant (claude) », « assistant (local) » —, chacune gardant le rôle de l'agent du coffre mais avec **son propre outil** (pont ACP ou fournisseur direct) et **son propre modèle**, afin de faire travailler le même assistant sur l'un ou l'autre sans dupliquer le rôle. *Retour n°6. Complétée le 2026-10-22 (phase 21) : une version porte aussi ses MCP et son effort (US-56, US-58).*
- **US-44** — En tant qu'utilisateur, je veux **enregistrer une clé d'API une seule fois** chez un fournisseur, afin de ne pas la ressaisir à chaque session. *Retour n°7.*
- **US-45** — En tant qu'utilisateur, je veux que les panneaux de configuration soient **regroupés dans un sous-menu « Configuration »**, afin que la barre du haut reste courte. *Retour n°8.*
- **US-46** — En tant qu'utilisateur, je veux qu'un agent servi par un fournisseur direct (modèle local ou API) **se souvienne des échanges précédents de la session** et parte du **premier modèle réellement disponible**, afin qu'une clé enregistrée donne un agent utilisable et non un agent qui oublie chaque message. *Constat de l'audit du 2026-10-19, préalable au retour n°7.*
- **US-47** — En tant qu'utilisateur, je veux que le terminal ne soit **ouvert que si je l'ai activé** et que le jeton d'accès **ne reste pas affiché dans l'adresse**, afin qu'un téléphone prêté ou une capture d'écran n'ouvre pas ma machine. *Constat de l'audit du 2026-10-19, livré avec la tranche A.*
- **US-48** — En tant qu'utilisateur sur grand écran, je veux voir **en même temps** mes conversations en cours (chantiers et sessions simples), le fil, les fichiers et les réglages — dans des panneaux **rétractables**, la page occupant toute la largeur —, et retrouver sur téléphone une version adaptée de la même organisation, afin de ne plus travailler dans un tiers de l'écran ni passer d'un panneau à l'autre. *Retour de test sur un poste de bureau (écran de 2560 px), 2026-10-20.*
- **US-49** — En tant qu'utilisateur, je veux qu'un panneau ouvert (MCP, Agents…) **se lise jusqu'en bas**, sur téléphone comme sur bureau, afin de pouvoir m'en servir. *Retour n°9, 2026-10-21.*
- **US-50** — En tant qu'utilisateur, je veux que la page reste **dépouillée** — le titre « OBSIA », pas de phrase sous « Envoyer », pas de corbeille en double en haut, et sous le fil seulement le chiffre du contexte et une icône ↻ —, les réglages du contexte et la bascule de mode vivant dans Configuration, afin que l'écran serve d'abord à la conversation. *Retours n°10, 11, 12 et 13, 2026-10-21.*
- **US-51** — En tant qu'utilisateur, je veux que réinitialiser le contexte **me demande confirmation**, afin qu'un appui malencontreux n'efface pas le fil. *Retour n°11, 2026-10-21. Amende la décision de la phase 12 (« aucune question posée avant »), le bouton étant devenu une petite icône.*
- **US-52** — En tant qu'utilisateur sur ordinateur, je veux que la page soit faite de **modules** — sessions et chantiers, fil, MCP, agents, fichiers, et toute fonctionnalité future d'OBSIA-UI — que je **place dans les colonnes** d'une **disposition toute faite**, choisie dans un menu **Apparence** de Configuration, les modules d'une même colonne se partageant la hauteur à parts égales, afin d'avoir sous les yeux ce dont j'ai besoin, sans collision ni réglage au pixel. *Demande du 2026-10-21.*
- **US-53** — En tant qu'utilisateur, je veux que chaque chantier ou session **garde sa propre disposition** dès que je l'y modifie, partant sinon d'une **disposition par défaut** — deux colonnes, sessions et chantiers à gauche, le fil sur le reste —, avec un geste pour **revenir au défaut**, afin que chaque chantier ait l'écran qui lui convient. *Un fil neuf ouvert sans chantier part toujours du coffre, sur `assistant` (ce qui reste d'US-35).* *Amendée le 2026-10-22 (phase 21) : ce fil neuf part sur la **version par défaut** si l'utilisateur en a choisi une (US-59), sinon sur `assistant` sans MCP, et le dit.*
- **US-54** — En tant qu'utilisateur sur téléphone, je veux voir **un module à la fois** — le fil en plein écran, les autres en tiroir, dans l'ordre de ma disposition —, afin que la même organisation me suive sans écraser la lecture.
- **US-55** — En tant qu'utilisateur, je veux ouvrir depuis Configuration un module **que ma disposition ne place pas**, dans un **tiroir temporaire** qui se referme sans la toucher, afin d'y accéder un instant sans réorganiser mon écran.
- **US-56** — En tant qu'utilisateur, je veux qu'une **version d'agent porte ses propres MCP**, choisis parmi ceux que l'agent du coffre déclare et jamais au-delà — « assistant (local) » sans outil, « assistant (opus) » complet, « assistant (local-nextcloud) » —, une version neuve n'en ayant **aucun** — **seules les versions qui passent par ACP** reçoivent des MCP ; sur un fournisseur direct, les cases sont grisées avec leur raison, et « assistant (local-nextcloud) » passe par un agent ACP (opencode) réglé sur le modèle local —, afin de ne payer en contexte que les outils dont elle se sert. *Demande du 2026-10-22, pistes du projet d'optimisation des jetons.*
- **US-57** — En tant qu'utilisateur, je veux que le module MCP **contrôle** les serveurs — ceux que le coffre déclare, leur configuration, s'ils répondent — sans plus les activer pour tout le monde, et qu'il dise qu'un agent lancé **sans version n'a aucun MCP**, afin qu'il n'y ait qu'un seul endroit où l'on choisit les outils.
- **US-58** — En tant qu'utilisateur, je veux régler l'**effort de réflexion** d'une version sur trois niveaux — **faible, normal, élevé** —, « normal » au départ, traduits pour chaque fournisseur, et **grisés avec leur raison** quand le fournisseur ne sait pas les régler, afin qu'une tâche répétitive ne paie pas un raisonnement dont elle n'a pas besoin. *Amendée le 2026-10-23 : un quatrième niveau, **aucun**, coupe la réflexion (`none` — sur llama.cpp, le seul qui agisse quel que soit le modèle) ; les niveaux deviennent aucun, faible, normal, élevé.*
- **US-59** — En tant qu'utilisateur, je veux choisir dans Configuration une **version par défaut** sur laquelle s'ouvre un fil neuf, le fil affichant toujours la version en cours, afin de garder mes outils sans les rechoisir à chaque fil. *Tant qu'aucune n'est choisie, le fil neuf part sur `assistant` sans MCP et le dit (US-53).*
- **US-60** — En tant qu'utilisateur, je veux qu'un agent puisse **proposer un sous-agent** — tâche, chemins à lire, version — et qu'il **ne parte qu'après ma validation**, sur une carte où je vois la tâche, la version, ses MCP et s'il peut écrire, et où je peux **changer la version**, afin qu'aucun travail ne parte, ni ne coûte, sans mon accord. *Demande du 2026-10-22, accord du 2026-10-23. Précisée le 2026-12-29 : cette carte est la seule ; l'appel de l'outil ne demande plus un premier accord.*
- **US-61** — En tant qu'utilisateur, je veux voir le sous-agent **travailler dans le fil**, dans un bloc dépliable sous l'agent qui l'a lancé — fichiers lus, outils appelés, modèle, consommation —, avec **Arrêter** toujours visible, et le bloc replié sur son **compte rendu** à la fin, afin qu'il n'agisse jamais sans que je voie ce qu'il fait.
- **US-62** — En tant qu'utilisateur, je veux qu'un sous-agent soit **en lecture seule par défaut** et parte d'un **contexte minimal** — la tâche, les chemins et la fiche de l'agent de sa version, sans le contrat ni les index —, une case **à la création d'une version** l'autorisant à écrire, en chargeant alors le contrat, afin que l'économie soit réelle sans que la sûreté en dépende.
- **US-63** — En tant qu'utilisateur, je veux **un seul sous-agent à la fois** — une seconde proposition attend la fin du premier —, afin que le fil et le coût restent lisibles. *Amendée par T2 le 2026-11-03 : l'attente est une **file** visible — la seconde carte s'affiche tout de suite, annonce son rang (« 2e »), et part sans nouveau clic ; on n'attend plus la place pour décider.* *Amendée le 2026-12-29 : **un seul à la fois par conversation**. Deux chantiers font travailler leurs sous-agents en même temps ; la file et le rang ne valent qu'au sein d'une conversation. Aucun plafond global.*

**Retours de test du 2026-10-25 (série 3)**

*Huit manques relevés à l'usage de l'interface modulaire (phase 20 livrée), consignés à la suite du test utilisateur du même jour. Chacun porte son numéro de retour d'origine, pour que le plan et le carnet s'y renvoient sans ambiguïté.*

- **US-64** — En tant qu'utilisateur, je veux que le **raisonnement déplié** d'un tour s'affiche dans une **couleur de texte distincte** de la réponse, afin de distinguer d'un coup d'œil ce que l'agent a pensé de ce qu'il a répondu. *Retour n°1, 2026-10-25.*
- **US-65** — ~~En tant qu'utilisateur, je veux voir **le modèle en cours** (nom du modèle et fournisseur) **sous le bouton « Envoyer »**, à l'opposé de la barre d'état (contexte et ↻), afin de savoir avec quoi je parle sans chercher dans les menus.~~ *Retour n°2, 2026-10-25.* **Retirée le 2026-11-04 (Kev)** : le nom du modèle ne s'affiche plus sous « Envoyer » ; la place sert au **choix de version de l'agent** (US-78) et au **niveau d'autorisation**, côte à côte. Deux textes pour une même information (le choix et le nom) se contredisaient dès qu'on changeait de version.
- **US-66** — En tant qu'utilisateur, je veux que le panneau **Agents** montre en haut un bouton **« Créer une version d'agent »** qui déplie le formulaire de création, et en dessous la **liste des versions par nom seul** — un clic sur un nom ouvre son édition —, afin de ne plus avoir le formulaire et la liste mélangés sur un même écran. *Retour n°3, 2026-10-25.*
- **US-67** — En tant qu'utilisateur, je veux choisir la **version par défaut** dans un **sous-menu déroulant** « Version par défaut ▾ » (même motif que le menu Apparence), afin de la régler sans quitter le panneau Agents. *Retour n°3, 2026-10-25.*
- **US-68** — En tant qu'utilisateur, je veux que le module **Conversations** liste, sous « Sessions », **les sessions sans chantier, plus les sessions dont le chantier n'est plus en cours** (carnet passé à `clos`, dossier renommé — une session ouverte ne disparaît jamais du panneau), et sous « Chantiers en cours », **les chantiers du coffre** — afin que chaque ligne représente une conversation réelle et non un doublon. *Retour n°4, 2026-10-25. Amendée par US-73 le 2026-10-25 : « Chantiers en cours » liste le chantier, pas la session. Amendée par la correction de la relecture PR #93 le 2026-10-25 : « Sessions » liste aussi les sessions orphelines (chantier clos).*
- **US-69** — En tant qu'utilisateur, je veux que le module **Conversations** soit **rétractable** — un bouton le cache et le rappelle —, le bouton « + » (nouvelle session) suivant le module et disparaissant avec lui, afin de gagner de la place quand je n'en ai pas besoin. *Retour n°5, 2026-10-25.*
- **US-70** — En tant qu'utilisateur, je veux que le module **Conversations** soit **obligatoire et non modifiable dans Apparence** — il n'apparaît pas dans le menu Apparence (pas de placement ni retrait), il reste toujours présent —, afin qu'il ne disparaisse jamais par erreur, tout en pouvant être rétracté (US-69). *Retour n°5, 2026-10-25.*
- **US-71** — En tant qu'utilisateur, je veux que, quand un **fichier est ouvert** dans le module Fichiers, ce module **remplace temporairement le contenu de sa colonne** en prenant toute la largeur disponible — les autres modules de la colonne étant masqués, pas déplacés —, afin de lire le fichier sans quitter la conversation. *Retour n°6, 2026-10-25.*
- **US-72** — En tant qu'utilisateur, je veux qu'à la création d'une session **sans version**, le fournisseur par défaut soit **l'API compatible OpenAI** (llama-swap) et non plus Ollama, afin que le fil parte sur le fournisseur réellement en service. *Retour n°7, 2026-10-25.*

**Retour de test du 2026-10-25 (série 4)**

*Constaté avant la fin de la phase 24, sur l'interface modulaire livrée : la section « Chantiers en cours » du module Conversations portait le nom de la session (donc de l'agent, quand elle n'était pas renommée), n'apparaissait que si le chantier avait une session ouverte, et ne portait aucune date.*

- **US-73** — En tant qu'utilisateur, je veux que la section « Chantiers en cours » du module **Conversations** liste **les chantiers du coffre** — le **nom du chantier** en premier, avec la **date et l'heure de la dernière session** en dessous — même quand le chantier n'a aucune session ouverte, afin de voir le chantier avant d'y entrer. Un clic rouvre la dernière session du chantier si elle existe, ouvre une session neuve sur ce chantier sinon. *Retour n°8, 2026-10-25. Amende US-68.*

**Retours d'usage du 2026-10-27 (phase 27)** — US-74 à US-76 sont réservées par la phase 26 (PR n° 94).

- **US-77** — En tant qu'utilisateur, je veux qu'une conversation ouverte depuis un chantier porte **le nom de son projet** (champ `projet:` du carnet) au lieu de « agent — date », et que **le projet reste affiché** dans la barre du haut quel que soit le défilement du fil, afin de toujours savoir sur quel projet je travaille. Une conversation sans chantier garde « agent — date ». *Retour n°1, 2026-10-27.*
- **US-78** — En tant qu'utilisateur, je veux **changer la version de l'agent dans une conversation ouverte**, parmi les versions **du même outil** ; le changement vaut pour les tours suivants et le fil reste. Changer d'outil (ACP ↔ direct, ou d'un pont ACP à un autre) demande une nouvelle conversation. *Retour n°2, 2026-10-27.*
- **US-79** — En tant qu'utilisateur, je veux que **« Fichiers » soit une entrée du menu Configuration** et non un bouton de la barre du haut, et que **Configuration soit une icône engrenage** (nom accessible et infobulle « Configuration »), afin d'alléger la barre. *Retour n°3, 2026-10-27.*
- **US-81** — En tant qu'utilisateur, je veux qu'une conversation ouverte depuis un chantier **parte sur une version de l'agent du carnet** — la version par défaut si elle est de cet agent, sinon la première de cet agent dont l'outil est disponible — et, sans version, que l'écran **dise comment en créer une** au lieu de « modèle non défini ». *Retour du 2026-10-28.*
- **US-82** — En tant qu'utilisateur, je veux **choisir la version de l'agent** de la conversation, et que le choix liste **toutes les versions de l'agent** de la conversation, **tous outils confondus** ; changer d'outil bascule sur place. Une version d'un autre agent n'est pas proposée. *Retour du 2026-10-28. Amende US-78 (la règle « même outil » est levée).* ~~Le choix de version est dans la barre du haut.~~ **Amendée le 2026-11-04 (Kev)** : le choix de version n'est pas dans la barre du haut, il est **sous « Envoyer »**, dans la même rangée que le **niveau d'autorisation** (`.lancer-choix`) — la place que US-65 a laissée libre en retirant le nom du modèle. Le reste de l'US tient sans changement : toutes les versions de l'agent, tous outils confondus, changement d'outil sur place, aucune version d'un autre agent proposée. Il reste caché quand il n'y a rien à choisir.
- **US-83** — En tant qu'utilisateur, je veux qu'au changement de version sur un fil non vide l'interface me demande **« Continuer la conversation »** ou **« Repartir avec un contexte vierge »** : continuer transmet à la nouvelle version la **transcription des derniers échanges** (questions et réponses, sans le raisonnement, bornée en taille), une seule fois, et le fil le dit ; repartir à vide ne lui transmet rien du fil d'avant. Le fil affiché reste entier dans les deux cas. *Retour du 2026-10-28. Le résumé par un modèle est écarté pour l'instant.*
- **US-84** — En tant qu'utilisateur, je veux que **le fil soit un dialogue en bulles** — mes messages au bord gauche (« Vous · heure »), ceux de l'agent à droite, décalés, les avis de l'interface en pastille centrée entre les deux —, et que l'interface **demande aux modèles de raisonner en français** (consigne ajoutée par l'interface : message système d'un fournisseur direct, premier message d'une session ACP), afin de relire ce que j'ai demandé et de suivre le raisonnement. *Retour du 2026-10-28, maquette validée. Amende DESIGN §16.1.*
- **US-85** — En tant qu'utilisateur, je veux que le **menu déroulant des conversations quitte la barre du haut** (il doublait l'étiquette du projet) ; l'étiquette montre le projet, suivi du nom de la conversation s'il diffère ; les conversations d'un même projet se choisissent dans le panneau Conversations, **dépliées sous leur projet** quand il en a plusieurs. *Retour du 2026-10-28.*
- **US-80** — En tant qu'utilisateur, je veux **qu'Ollama disparaisse de l'interface et du code** : les modèles locaux passent par opencode (ACP) ou par un fournisseur compatible OpenAI (llama-swap). Une conversation enregistrée sur Ollama reste lisible et **dit** qu'elle ne peut plus répondre, au lieu d'échouer. *Retour n°5, 2026-10-27.*

*Les numéros continuent à la suite ; les blocs sont thématiques, leur ordre n'est pas chronologique. Les user stories déjà numérotées avant cet ajout gardent leur numéro, pour ne pas invalider les renvois qui existent ailleurs (`US-5`, `US-16` dans `docs/STACK.md`).*

**Les carnets depuis les chantiers (2026-11-13)** — vision révisée le même jour (porte Q8).

- **US-86** — En tant qu'utilisateur, je veux qu'une **icône de fichier** sur chaque projet du menu Chantiers liste **les carnets en cours de ce projet seulement** — titre, agent, date de dernière modification.
- **US-87** — En tant qu'utilisateur, je veux **lire** le carnet choisi : sur grand écran dans une colonne **à côté du fil**, sur téléphone **par-dessus le fil**, avec un bouton pour fermer ; en lecture seule (critère 16).
- **US-88** — En tant qu'utilisateur, je veux qu'un bouton **« Lancer une discussion »** sur le carnet affiché ouvre une **nouvelle conversation** sur l'agent du champ `agent:` du carnet (version choisie comme à l'US-81), nommée par son projet (US-77).
- **US-89** — En tant qu'utilisateur, je veux que le premier tour de cette conversation reçoive **l'en-tête du carnet et son étape en cours**, pas le carnet entier : la ligne « **Étape en cours** » si elle existe, sinon la dernière entrée de « Étapes » ; à défaut, l'en-tête seul, et l'écran dit « étape en cours absente ».
- **US-90** — En tant qu'utilisateur, je veux que ce que je vois et ce que l'agent reçoit viennent **du même fichier, relu au moment du clic** (Q8), et que le message injecté **cite le chemin du carnet** pour que l'agent le relise lui-même (§6 du contrat) : l'injection sert sa recherche, elle ne la remplace pas.

**L'agent réveillé par la CI (2026-12-14)** — piste du 2026-12-13 : un agent qui attend la CI d'une PR reste muet, et l'utilisateur doit demander si elle a fini.

- **US-91** — En tant qu'utilisateur, je veux que l'agent puisse **demander lui-même** la surveillance de la CI d'**un commit précis** d'une PR, sur tout dépôt GitHub que le compte de la machine peut lire ; un dépôt ou une PR illisible est **refusé tout de suite**, avec sa raison.
- **US-92** — En tant qu'utilisateur, je veux voir dans le fil, au départ, **une ligne** qui dit la PR, le commit et l'échéance de la surveillance — sans panneau ni menu nouveau.
- **US-93** — En tant qu'utilisateur, je veux que la conversation soit **réveillée** quand la CI finit, ou au bout de **3 h**, avec un **verdict par contrôle** — vert, rouge, n'a pas tourné, annulé ou expiré — et le lien vers son journal ; le message est visible dans le fil comme un compte rendu de sous-agent, et dit qu'il ne vient pas de moi.
- **US-94** — En tant qu'utilisateur, je veux qu'une surveillance **survive au redémarrage** de l'interface : elle reprend avec la même échéance, et une CI finie pendant la coupure réveille l'agent à la reprise.

**Les outils que l'interface sert elle-même** (2026-12-15)

- **US-135** — En tant qu'utilisateur, je veux voir dans la même liste que les serveurs du coffre les outils que l'interface **sert elle-même**, chacun avec son **origine** (« servi par l'interface » ou « déclaré par le coffre »), afin de savoir où corriger une fiche.
- **US-136** — En tant qu'utilisateur, je veux qu'un **même nom déclaré des deux côtés** soit **refusé des deux côtés** — aucun des deux n'est embarqué — et que la liste le dise en nommant les deux origines, afin qu'une fiche oubliée ne passe jamais en silence pour l'autre. *Étendu le 2026-12-30 : deux fiches de même nom d'un même côté sont refusées pareil.*

**Le réveil général (2026-12-30)** — un agent qui attend une commande longue, une CI ou une fusion promet un suivi qu'il ne peut pas tenir : son tour finit, et rien ne le relance. Remplace l'outil limité à la CI ; US-91 à US-94 en deviennent un cas (RG6).

- **US-137** — En tant qu'utilisateur, je veux qu'un agent puisse **confier une commande longue à l'interface** et finir son tour, avec les **mêmes cartes d'accord et le même isolement** qu'une commande ordinaire, puis soit **réveillé à la fin** avec le résultat et les dernières lignes du journal.
- **US-138** — En tant qu'utilisateur, je veux voir dans le fil **une ligne au départ**, avec un bouton **« Arrêter »**, puis le message de réveil — sans panneau nouveau.
- **US-139** — En tant qu'utilisateur, je veux que la commande et son réveil **survivent à un redémarrage de l'interface** ; après un redémarrage du **poste**, l'agent est réveillé avec « interrompue » et rien n'est relancé tout seul.
- **US-140** — En tant qu'utilisateur, je veux que l'agent soit **prévenu une seule fois après 30 min de silence**, la commande continuant, et qu'elle soit **arrêtée à l'échéance** : 6 h par défaut, 24 h au plus si l'agent le demande.
- **US-141** — En tant qu'utilisateur, je veux qu'un agent puisse demander de **répéter une vérification sans effet chaque minute**, jusqu'au succès ou à l'échéance, en ne me demandant mon accord **qu'une fois, au départ**.
- **US-142** — En tant qu'utilisateur, je veux qu'une conversation ait **3 réveils armés au plus** en même temps, et que chaque réveil compte dans la limite existante de réveils consécutifs.

**Quotas et relais (2026-12-16)** — vécu le 2026-12-15 : une limite de session claude tombe en séance, l'heure de reprise se lit sur claude.ai, et la conversation reprise sur une autre version ne reçoit que ses derniers échanges, sans son carnet.

- **US-95** — En tant qu'utilisateur, je veux que **toute erreur de tour**, quel que soit le fournisseur, me propose d'un clic **« Continuer avec une autre version »** ou **« Repartir à neuf, même version »** — jamais un relais sans mon clic.
- **US-96** — En tant qu'utilisateur, je veux que cette reprise transmette la transcription récente **et** le chemin du carnet en cours avec sa ligne « Étape en cours », et dise à l'agent de **lire ce carnet avant de répondre** ; sans carnet lié, elle **dit** qu'il n'y en a pas, sans en deviner un.
- **US-97** — En tant qu'utilisateur, je veux voir, quand claude atteint sa limite, **« limite atteinte, reprise possible à <heure> »**, lue dans son message ; un message qu'on ne sait pas lire s'affiche tel quel, sans heure inventée.
- **US-98** — En tant qu'utilisateur, je veux qu'un **sous-agent** à sa limite le dise sur sa carte, avec l'heure de reprise, et se **relance d'un clic avec une autre version** sur le même ticket.
- **US-99** — En tant qu'utilisateur, je veux que l'agent qui a lancé ce sous-agent soit réveillé avec **« limite, reprise à <heure> »**, pas avec « erreur », pour me le dire au lieu de conclure à une panne.

**Le menu Conversations (2026-12-19)** — vécu : relancer un projet sans carnet ouvert (`modeles-locaux`) oblige à ouvrir une session simple, faire créer le carnet, puis rouvrir la conversation sous le chantier ; l'état d'une conversation (attente, tour en cours, réponse non lue) ne se voit qu'en l'ouvrant ; les titres de section sont plus petits que les noms qu'ils coiffent. Amende US-68, US-73, US-85 et US-86.

- **US-100** — En tant qu'utilisateur, je veux que les titres de section du module **Conversations** dominent les noms des conversations, eux-mêmes au-dessus des horodatages.
- **US-101** — En tant qu'utilisateur, je veux voir, à gauche du nom de chaque conversation, **un seul symbole**, le plus urgent : **elle m'attend** (autorisation, carte de sous-agent ou de plan, bilan de boucle — *retiré avec la boucle le 2026-12-22, O0*), **elle a échoué** (erreur, limite), **elle travaille** (tour ou sous-agent en cours), **nouvelle réponse** non lue ; rien au repos.
- **US-102** — En tant qu'utilisateur, je veux qu'une conversation ouverte sur **un** appareil soit lue sur **tous** : le symbole « nouvelle réponse » disparaît partout.
- **US-103** — En tant qu'utilisateur, je veux que la ligne d'un chantier montre le symbole le plus urgent **de toutes ses conversations**, même repliée.
- **US-104** — En tant qu'utilisateur, je veux **une conversation par carnet** : sous chaque projet de « Chantiers en cours », ses carnets ouverts, chacun avec sa conversation ; demander une nouvelle conversation sur un carnet qui en a déjà une **m'amène à l'existante**, sans refus.
- **US-105** — En tant qu'utilisateur, je veux qu'une conversation **sans carnet** soit rattachée d'elle-même au **premier carnet qu'elle crée**, et qu'une ligne du fil le dise (« Conversation rattachée au chantier … — carnet … ») ; une conversation déjà rattachée **ne change jamais** de carnet.
- **US-106** — En tant qu'utilisateur, je veux une section repliée **« Projets en attente »** — les projets sans carnet ouvert, par leur nom seul ; un clic ouvre la page du projet (US-125 ; *le sous-menu agents → versions du « + » jusqu'au 2026-12-24*), et la conversation naît rattachée au projet.
- **US-107** — En tant qu'utilisateur, je veux une section repliée **« Conversations closes »** — les conversations dont le carnet est clos, à relire, supprimer ou poursuivre — au lieu qu'elles retombent dans « Sessions ».
- **US-108** — En tant qu'utilisateur, je veux l'ordre **« Sessions »**, **« Chantiers en cours »**, **« Projets en attente »**, **« Conversations closes »** : les conversations courtes d'abord, pour ne pas en rouvrir une sur un sujet déjà traité ni les laisser s'accumuler.
- **US-109** — En tant qu'utilisateur, je veux que le menu ressemble à l'aperçu validé : le titre « Conversations » coiffe ses sections, chaque session porte son horodatage, un nom long passe à la ligne au lieu d'être coupé, et l'horodatage commence sous le début du nom.
- **US-110** — En tant qu'utilisateur, je veux **replier les carnets de chaque projet** de « Chantiers en cours » d'un clic sur sa ligne, repliés par défaut, et retrouver sur tous mes appareils ce que j'ai déplié : le nombre de carnets rendrait sinon le menu illisible.
- **US-111** — En tant qu'utilisateur, je veux ouvrir **la configuration d'un projet** depuis son nom en haut de la conversation, depuis un bouton sur sa ligne de « Chantiers en cours » ou depuis « Projets en attente », pour régler le projet avant même d'y ouvrir un carnet.
- **US-112** — En tant qu'utilisateur, je veux y régler **l'équipe du projet** — chaque agent et sa version —, afin que chaque carnet du projet s'ouvre sur la bonne version sans réglage par conversation.
- **US-113** — En tant qu'utilisateur, je veux qu'un sous-agent **rende ses constats dans son compte rendu** et que l'agent du carnet les consigne — court au carnet, long dans les documents du projet —, afin que rien n'atterrisse plus dans `EN-VRAC/`.
- **US-114** — En tant qu'utilisateur, je veux régler par projet **un seuil d'usage du contexte** au-delà duquel l'agent repart dans une session neuve, au premier commit de carnet portant « Étape en cours : » qui suit, avec le seul carnet pour reprise.
- **US-115** — En tant qu'utilisateur, je veux que le fil reste à l'écran et qu'**une ligne marque la coupure** avec le commit du carnet, afin de savoir ce que l'agent a encore en tête.
- **US-116** — En tant qu'utilisateur, je veux qu'**un orchestrateur** voie mes carnets à leurs points clés et me montre, au niveau observateur, ce qu'il enverrait et pourquoi, sans rien envoyer.
- **US-117** — En tant qu'utilisateur, je veux régler par projet **la priorité, le nombre de carnets actifs au plus et le niveau de l'orchestrateur** (non suivi, observateur, prudent, autonome) ; un projet est **non suivi** tant que je ne lui ai pas donné de niveau.
- **US-118** — En tant qu'utilisateur, je veux qu'**au niveau prudent** l'orchestrateur rédige ses messages et que je les valide ou refuse en lot.
- **US-119** — En tant qu'utilisateur, je veux qu'un message de l'orchestrateur soit **signé « orchestrateur »**, porte sa cause (point clé, niveau) et reste retrouvable après coup, refus compris, afin de distinguer une relance automatique d'une consigne de ma part.
- **US-120** — En tant qu'utilisateur, je veux que l'orchestrateur sache **qu'une PR est ouverte, que sa CI est finie et qu'elle est fusionnée ou fermée**, par la surveillance que l'agent du carnet a demandée.
- **US-121** — En tant qu'utilisateur, je veux qu'**au niveau autonome** l'orchestrateur relance une étape déjà validée et fasse avancer un carnet après une CI verte, sans m'attendre.
- **US-122** — En tant qu'utilisateur, je veux qu'au niveau autonome **les sous-agents par défaut du projet partent sans carte** sur leur déclencheur, dans un **budget** réglé par une jauge — de 4 lancements par jour au minimum à « illimité » —, et qu'une limite de fournisseur suspende ces départs.
- **US-123** — En tant qu'utilisateur, je veux **couper l'orchestration de tous les projets d'un seul bouton** du menu Configuration, et revenir aussitôt au comportement sans orchestrateur — sans perdre les réglages des projets, qui reprennent quand je le rallume.
- **US-124** — En tant qu'utilisateur, je veux un **module « Orchestrateur »** qui montre les projets suivis et leur niveau, la file d'attente, les messages à valider et le journal, sans conversation à ouvrir. *Précisé le 2026-12-29* : le menu Configuration porte le nombre de messages à valider.
- **US-125** — En tant qu'utilisateur, je veux qu'un projet en attente ouvre **une page à lui**, la même au téléphone et au bureau : l'agent d'abord, puis sa version, et la conversation s'ouvre. Les réglages du projet (US-111) s'y ajouteront.
- **US-126** — En tant qu'utilisateur, je veux **choisir entre trois niveaux, Prudent, Confiance et Autonome**, afin de savoir ce qui me sera demandé.
- **US-127** — En tant qu'utilisateur, je veux qu'**en Autonome seules les actions importantes me soient demandées**, afin de ne plus valider pour rien.
- **US-128** — En tant qu'utilisateur, je veux **lire sur la carte pourquoi l'action est importante**, afin de décider vite.
- **US-129** — En tant qu'utilisateur, je veux que **la relecture d'une PR parte sans carte**, afin de ne pas la retarder.
- **US-130** — En tant qu'utilisateur, je veux qu'**une tâche planifiée refuse et note une action importante**, puis continue, afin qu'elle ne bloque pas la nuit.
- **US-131** — En tant qu'utilisateur, je veux **autoriser d'avance une action importante pour une seule tâche**, afin qu'elle aille au bout.
- **US-134** — En tant qu'utilisateur, je veux qu'un agent me **propose une tâche planifiée par une carte** — la créer, la modifier ou la suspendre —, où je lis le texte entier et ce qui sera lancé, puis qu'un **second accord** l'active sur cette machine, afin qu'aucune commande ne tourne plus tard sans que je l'aie lue. *Accord du 2026-12-26.*
- **US-132** — En tant qu'utilisateur, je veux que **mes mails se lisent sans carte**, mais ne s'écrivent ni ne s'envoient sans mon accord.
- **US-133** — En tant qu'utilisateur, je veux **une seule carte d'accès pour consulter une autre machine**, puis une carte pour chaque modification, afin de surveiller ce qui change sans valider chaque lecture.

## Critères de succès

1. **Une semaine de travail courant sans ouvrir AionUi.** L'utilisateur note le jour de sa dernière ouverture d'AionUi pour un travail que ce chantier couvre ; si sept jours passent sans qu'il en ait besoin, le critère est atteint.
2. **Aucune désignation de dossier.** Sur une semaine d'usage, le nombre de fois où l'utilisateur a dû désigner son dossier de travail est **zéro** : l'interface l'a trouvé seule à chaque ouverture.
3. **Ouverture directement sur le bon chantier.** À chaque lancement, l'interface rouvre le chantier en cours — ou propose ses chantiers en cours — sans qu'il ait à le chercher. *En mode simple, elle ne le **choisit** pas et ne le nomme pas : au premier fil, elle part du coffre, sur `assistant` ; ensuite, elle rouvre le fil où l'on était, chantier compris (US-35, US-36).*
4. **Abrogé le 2026-12-22 (orchestrateur, O0)** : le rappel d'équipe est retiré. Texte d'origine : **Équipe rappelée en un geste.** L'utilisateur rappelle une équipe enregistrée en **un** geste ; en comparant à ce qu'il avait enregistré, les agents, leurs modèles, leurs rôles, leur ordre et le chantier visé sont **identiques**.
5. **Amendé le 2026-12-21 (orchestrateur, vision Q5 révisée) : une équipe est un réglage d'OBSIA-UI, tenu hors coffre ; la perdre coûte un passage au menu, jamais un savoir — ce qu'une équipe a décidé ou produit vit au carnet (critère 8).** Texte d'origine : **Les équipes survivent à l'interface.** En supprimant l'interface, puis en la réinstallant, les équipes enregistrées se retrouvent intactes — elles étaient dans le coffre, pas dans l'interface.
6. **La saisie et la copie se comportent normalement.** Dans la zone de message, appuyer sur Entrée insère une nouvelle ligne ; l'envoi se fait par un autre moyen ; **coller** un texte de plusieurs lignes en conserve les retours à la ligne. Le texte affiché dans le fil se sélectionne et se copie comme n'importe quel autre texte. Observable en tapant, en collant, puis en copiant.
7. **Rien de lourd n'est nécessaire.** L'usage complet en solo fonctionne sans compte, sans service en ligne et sans base de données **qui appartiennent à l'interface** : observable en l'installant sur un poste neuf sans créer aucun compte ni lancer aucun service **de son fait**. Si OBSIA et le coffre se trouvent sur une autre machine du réseau privé de l'utilisateur, l'interface les y rejoint — c'est son infrastructure existante, pas un service exigé par l'interface.
8. **Le coffre reste complet sans elle.** Après suppression de l'interface, le coffre reste lisible et pilotable à la main : aucune information nécessaire au travail n'existe uniquement dans l'interface.
9. **Le travail se suit et se tranche dans l'interface.** Un agent qui propose une action attend visiblement une décision, et l'utilisateur la valide ou la refuse depuis l'interface — observable sans regarder ailleurs.
10. **Amendé le 2026-10-22 (phase 21) : on n'active plus un serveur pour toute l'interface, on le choisit par version (critère 17).** Le reste tient : l'interface liste exactement les serveurs que le coffre déclare, sans rien changer dans le coffre, et nomme un serveur injoignable, distinct du cas « modèle injoignable ». Texte d'origine : **Les serveurs MCP déclarés se pilotent depuis l'interface.** L'interface liste exactement les serveurs que le coffre déclare ; en désactiver un le retire de **ses** outils sans rien changer dans le coffre — vérifiable en relisant la fiche, intacte. Un serveur rendu injoignable est **nommé**, distinct du cas « modèle injoignable ». *Amendé le 2026-12-15 (chantier OBSIA « outils de l'interface hors d'OBSIA ») : l'interface liste aussi les outils qu'elle sert elle-même, déclarés dans son dépôt, avec leur origine (US-135) ; un nom déclaré plusieurs fois, des deux côtés ou d'un seul, est refusé (US-136).*
11. **Le contexte alerte avant la panne, et repart à zéro sans perdre la session.** Un seuil fixé par l'utilisateur déclenche une alerte **visible avant** la limite ; le bouton de réinitialisation remet le contexte à zéro et **vide le fil**, sans fermer la session — observable en réinitialisant en pleine session : le fil est vide, la session et son chantier sont retrouvés intacts. Tant qu'aucun seuil n'est fixé, aucune alerte n'apparaît.
12. **La voix marche sans rien ajouter au dépôt, et son absence ne gêne pas.** Avec les deux services vocaux joignables, dicter un message et écouter une réponse fonctionnent ; en les arrêtant, l'interface reste **entièrement utilisable** et nomme le service absent — observable en coupant les services en pleine session. Aucune ligne de `requirements.txt` n'a changé pour la voix.
13. **Aucun harness ne lui est nécessaire.** Avec `claude`, `opencode` et `vibe` retirés du `PATH`, l'interface démarre, une session se tient et un message part par le chemin direct — observable en les désinstallant. Elle reste **le programme qu'on lance** : elle convoque un harness comme un invité, elle ne s'y installe jamais.
14. **Amendé le 2026-10-21 (phase 20) : la jauge s'affiche toujours, il n'y a plus de mode simple.** Texte d'origine : **L'usage du contexte se voit en permanence, hors du fil — en mode complet.** En pleine session, l'interface affiche à tout moment où en est l'usage du contexte de la session courante, dans une zone **distincte du fil des échanges**, et ce repère suit quand la session grandit — observable en échangeant quelques messages : le repère bouge sans qu'on ait à ouvrir ni parcourir le fil. Il existe **sans** que l'utilisateur ait fixé de seuil, et n'avertit de rien : l'alerte, elle, reste liée au seuil (critère 11). **En mode simple, la jauge n'est pas affichée** — ce mode sert aux petites interactions, où un repère permanent n'apporte rien ; l'alerte de seuil, elle, reste due dans les deux modes.
15. **Retiré le 2026-10-21 (phase 20)**, avec la bascule. Texte d'origine : **Basculer de mode ne perd rien.** Passer du mode simple au mode complet, et l'inverse, laisse le **fil, la session, l'agent et le chantier intacts** : on retrouve son travail tel quel, seul le décor a changé — observable en basculant en pleine session, sans rien relancer. *C'est la bascule qui préserve, et elle seule est en cause ici : **à l'ouverture d'un fil neuf**, le mode simple ne choisit pas de chantier (US-35), et cette clause ne le contredit pas.* Refermer l'interface et la rouvrir rend le mode où on l'avait laissée **et le fil avec** — la session, donc le chantier s'il y en avait un, que le mode simple ne nomme pas. Observable en basculant en pleine session de chantier, puis en fermant et rouvrant : on retombe sur le même travail, au même endroit.
16. **On lit le coffre, on ne l'écrit pas.** Ouvrir un fichier du coffre depuis l'interface le montre **sans jamais le modifier** — observable en ouvrant une note, puis en relisant la même note depuis le coffre : elle est intacte, et l'interface n'offre aucun geste qui l'aurait changée. Le **seul** chemin d'écriture reste le fil : on le demande à un agent, **qui agit lui-même** dans les règles du coffre. L'interface, elle, **ne transmet qu'un accord ou un refus** et n'écrit rien — elle pilote, elle n'exécute pas. *Amendement du 2026-11-16 (validé par l'utilisateur) : l'interface n'offre **aucun geste d'écriture** ; un **modèle direct** écrit par les outils du harnais ou les outils MCP, chaque écriture passant par le tableau des niveaux, avec copie datée, preview et journal pour le coffre. Pour un agent ACP, le critère reste tel quel.*
17. **Une version n'emporte que ses outils.** Une session ouverte sur une version ACP reçoit **exactement** les MCP cochés pour elle **et encore déclarés et configurés** — un MCP coché qui a disparu du coffre ou de sa configuration est **dit sur la version** et ne revient jamais seul s'il est redéclaré, et rien sur une version neuve ou un agent sans version — vérifié sur ce que l'interface transmet à l'ouverture de session. Si un agent ajoute de lui-même les MCP de sa propre configuration, l'interface **le dit** au lieu de laisser croire au contraire. L'effort choisi est transmis à l'agent qui le propose ; ailleurs, le réglage est grisé et dit pourquoi, et un niveau qui ne change rien chez un fournisseur **le dit**.
18. **Un sous-agent ne part pas sans accord, ne fait rien sans qu'on le voie, et n'écrit pas sans droit.** Refuser la carte n'envoie rien ; validée, le bloc du fil montre son travail en direct et Arrêter le coupe ; une version sans le droit d'écrire voit **toute** tentative d'écriture refusée, par les outils d'écriture coupés au lancement — mesuré sur opencode, qui écrit sans demander de permission (une permission refusée n'y suffit pas) ; les autres ponts dits non mesurés ; son compte rendu s'affiche **sur la carte**, et l'appel a rendu un accusé depuis longtemps (T2, 2026-11-03 : un appel qui ne répond qu'à la fin du travail est le blocage qu'on a retiré) ; **il revient aussi à l'agent**, dans un tour suivant, pour qu'il puisse enchaîner (T2b, 2026-11-04 : un contrat qui ne rend le résultat qu'à la personne paralyse l'agent qui délègue).

19. **Ce qui s'affiche est ce que l'agent reçoit.** Modifier l'étape en cours d'un carnet, puis lancer la discussion sans recharger la page : le message injecté porte la **nouvelle** étape, au mot près — observable dans le fil et le module Contexte.
20. **En Autonome, le travail courant ne demande rien.** Modifier, tester, commiter et pousser une branche dans son worktree n'affiche aucune carte.
21. **Une action importante se demande toujours.** Chaque type reconnu affiche une carte qui dit pourquoi, quel que soit l'agent.
22. **« Dangereux » et « sorties assumées » n'existent plus.** Ni l'un ni l'autre n'apparaît à l'écran ; une version ou une conversation réglée sur « Dangereux » se retrouve en Autonome.
23. **La relecture automatique est bornée.** Une troisième relecture de la même PR, ou celle d'une version déjà relue, affiche une carte.
24. **Une tâche planifiée ne force rien.** Celle qui tente une action importante continue, et son compte rendu cite le refus.
25. **Le résumé des mails du matin arrive sans carte.**
26. **Une autre machine se consulte après un seul accord.** Dix lectures de suite sur la même machine affichent une carte ; deux modifications en affichent deux de plus.

## Hors périmètre

**Refusés pour de bon — portes de la vision (quelle que soit la suite)**

- **Toute dépendance à AionUi ou à un autre harness** : l'interface vit à côté d'eux, jamais dedans. **Les piloter n'est pas en dépendre** : elle les convoque comme des invités, elle ne s'y installe pas, et **aucun d'eux ne lui est nécessaire** (critère 13).
- **Détenir la mémoire** : ni note, ni décision, ni chantier, ni historique ne vivent uniquement dans l'interface.
- **Faire entrer l'orchestration dans le cœur d'OBSIA** : compositions d'équipes, chefs, ordonnanceurs restent dans l'interface ; le cœur n'en connaît pas le format.
- **Inventer** des rôles, des agents ou des compétences : l'interface compose à partir de ce que le coffre déclare. *Les outils qu'elle sert elle-même ne sont pas une invention : ils sont à elle, et elle les déclare dans son propre dépôt (2026-12-15, US-135).*
- **Exiger une brique qui appartienne à l'interface elle-même** — un compte, un abonnement, un service payant, un service en ligne, une base de données ou un relais — pour l'usage en solo.
- **Toute mise en ligne accessible publiquement**, tout hébergement chez un tiers exigé. *Atteindre une autre machine de son propre réseau privé n'est ni l'un ni l'autre.*
- **Être le lieu où les agents agissent sur leur environnement** : comment un agent lit et modifie le système reste l'affaire du harness et de ses outils ; l'interface pilote les agents, elle n'est pas leur environnement d'exécution.
- **Laisser le support se figer** : rien ne doit rendre inatteignable, plus tard, une application de bureau et une application mobile liées.

**Renoncés pour ce chantier — réexaminables plus tard**

- Le multi-utilisateur — comptes, plusieurs personnes, partage. *(horizon)*
- Le choix du support définitif. *(horizon)*
- Voir et piloter une session depuis un autre appareil. *(horizon)*
- Les extensions ou modules greffés — c'est-à-dire charger du code tiers **dans** l'interface. *Se raccorder à un service existant n'est pas un greffon* : la dictée et la lecture s'y raccordent comme elles se raccordent à un modèle.
- L'aperçu enrichi des documents produits.
- **Une barre d'avancement du travail de l'agent** — « où en est la tâche en cours ». *Le pilotage des agents donne un état, pas une progression chiffrée : l'afficher demanderait qu'un agent déclare son avancement.* À ne pas confondre avec la **jauge d'usage du contexte** (US-34), qui, elle, est retenue — en mode complet.
- **Sans objet depuis le 2026-10-21** (mode simple supprimé). Texte d'origine : **Un mode simple qui ferait perdre le travail en cours** — un fil reparti de zéro à chaque ouverture, ou qui obligerait à repasser en mode complet pour retrouver ce qu'on faisait. *Le mode simple se suffit* : quand il n'y a rien à reprendre, le fil part du coffre, sur `assistant`, sans chantier (US-35) ; sinon il **rouvre le fil où l'on était**, chantier compris (US-36, critère 15), et il ne le nomme pas. À ne pas confondre avec le **décor** du mode simple, qui, lui, disparaît bel et bien — la règle retenue est que ce mode **ne choisit jamais un chantier**, pas qu'il n'en porte aucun.
- **Éditer, renommer ou supprimer un fichier du coffre depuis l'interface.** *Écrire dans le coffre est gouverné par ses propres règles et déjà servi par un agent qui les connaît : l'interface n'ouvre pas un second chemin.* À ne pas confondre avec l'**accès en lecture** (US-37), qui, lui, est retenu.
- Le rejeu façon messagerie de tout l'historique mot à mot — seuls l'état courant et le fil des échanges sont montrés.
- L'exécution ou la planification des tâches récurrentes — elles restent définies et déclenchées comme le coffre le prévoit ; l'interface en montre l'état. *Amendé le 2026-12-29 (US-134) : une tâche proposée par un agent s'accepte et s'active par une carte ; l'installateur du coffre fait le reste.*
- Le choix des fournisseurs de modèles pris en charge en premier.
- **Déclarer, installer ou réécrire une fiche MCP depuis l'interface** — la déclaration reste le fait du coffre (`IA/MCP/`), écrite à la main ou par un agent. L'interface gère ce qui est déclaré, elle ne le déclare pas. *Amendé le 2026-12-15 : sauf pour les outils qu'elle sert elle-même, dont la fiche vit dans son dépôt (contrat d'OBSIA, §5) — jamais écrite depuis l'interface en marche, toujours par une PR de ce dépôt.*

- **Les carnets clos depuis le menu Chantiers** (2026-11-13) — ils se relisent par le module Fichiers, ou plus tard par un menu « Mémoire » limité à `0-MEMOIRES/` ; **injecter un carnet dans une conversation déjà ouverte** ; l'état « commité ou non » d'un carnet.

## Décisions produit

**À l'ouverture**

- L'interface rouvre le chantier sur lequel l'utilisateur travaillait en dernier ; s'il n'y en a aucun, elle affiche la liste de ses chantiers en cours — jamais un espace vide.
- Elle n'affiche **aucun** sélecteur de dossier de travail, à aucun moment.
- La liste des chantiers reflète le coffre au moment de l'affichage ; un chantier clos disparaît sans action manuelle.

**Deux modes — simple et complet**

- **Abrogé le 2026-10-21 (phase 20).** **Le mode simple retire le décor et les gestes de navigation, jamais le travail.** En **basculant**, même session, même agent, même chantier : ce qui disparaît de l'écran **reste en place et continue de valoir**, et il n'y a **rien à recharger**. À l'**ouverture d'un fil neuf**, en revanche, il n'y a pas de chantier à retrouver : le fil part du coffre, sur `assistant` (US-1, US-35) — et **rouvrir l'interface rend le fil où l'on était**, chantier compris, puisque la bascule l'a préservé (US-36) : ce mode ne le nomme pas, il ne le perd pas. Deux exceptions, nommées plutôt que laissées implicites — la première valait déjà, la seconde vient du premier fil : **on ne change pas de session en mode simple** — la liste des sessions est masquée (US-15 n'y a pas de chemin, c'est le mode complet qui l'offre) ; et **on n'y choisit pas de chantier** — la colonne des chantiers est masquée, c'est la conversation qui y ramène (US-1, US-2). La session en cours reste la même, intacte, et le mode complet la retrouve telle quelle. *Le mode simple n'est pas un autre produit et ne promet pas moins* — dès qu'un chantier est engagé, l'agent sait toujours où l'utilisateur travaille (US-1 à US-4, US-15, critère 15).
- **Abrogé le 2026-10-21 (phase 20).** Le mode simple existe **pour tenir « légère »** et pour quelqu'un qui n'a jamais appris le vocabulaire d'OBSIA ; le mode complet ne cache rien à qui veut tout voir. Le geste qui bascule vit **au même endroit dans les deux modes**, et chaque mode se suffit : aucun ne renvoie à l'autre pour finir un travail.
- **Abrogé le 2026-10-21 (phase 20).** Ce que le mode simple **ne montre pas** : la colonne des chantiers, les équipes, le panneau des serveurs MCP, **l'accès aux fichiers du coffre** (US-37), la liste des sessions, le terminal (US-16, déjà jamais requis). Ce qu'il **garde** : le fil, la zone de message, et **toute action qui attend une décision** (US-14) — ce qui doit être tranché ne se cache jamais derrière un mode. Il ne **nomme** jamais le chantier de la session — ni pour l'annoncer, ni pour le nier. *Ce qu'il ne montre pas, il ne le refuse pas* : on le demande dans le fil, et c'est `assistant` qui y répond ou qui renvoie.
- **Abrogé le 2026-10-21 (phase 20).** La **jauge d'usage du contexte** (US-34, critère 14) **n'est pas affichée en mode simple** : ce mode sert aux petites interactions, où un repère permanent n'apporte rien. Ce qui reste dû dans les deux modes, c'est l'**alerte de seuil** (US-25, US-26) : elle vit dans le fil, et une petite interaction ne doit pas se terminer sur un contexte plein sans un mot. **Où se fixe le seuil, lui ?** En mode complet, là où vit la jauge qu'il accompagne — c'est un réglage rangé sur l'appareil. En mode simple, l'alerte joue le **seuil déjà fixé** ; un geste ramène au mode complet pour le changer. Et tant qu'aucun seuil n'est fixé, aucune alerte n'a lieu — dans les deux modes, sans exception.
- Le mode retenu est une **préférence d'usage rangée sur l'appareil**, jamais dans le coffre : ce n'est pas une mémoire du projet, et la perdre ne perd rien (Q2).

**Agents**

- L'agent proposé d'office est celui que le coffre désigne pour le chantier en cours ; l'utilisateur peut en désigner un autre à tout moment.
- La liste des agents proposés correspond, à l'identique, à ceux déclarés dans le coffre ; un agent retiré disparaît sans action manuelle.

**Piloter les agents**

- **Aucun harness n'est nécessaire à son fonctionnement** — c'est le mot de l'accord d'interrogation du besoin, et il ferme le débat « piloter ou dépendre ». La façon normale de mener un agent est de **piloter son harness en ligne de commande** par le protocole **ACP**, mais elle n'en dépend pas : elle le convoque comme un **sous-processus** — elle le lance, il ne l'héberge pas, et elle reste le programme qu'on lance.
- L'interface est **cliente** ACP et n'annonce **aucune** capacité de système de fichiers ni de terminal : c'est l'agent qui agit sur la machine avec ses propres outils. L'interface pilote, elle n'exécute pas.
- Ce qu'elle sait faire avec un agent piloté, elle doit pouvoir le faire **sans lui** : le chemin **direct** vers un modèle (local ou par API) reste **complet**, jamais une coquille. Une fois tous les harness retirés, l'interface démarre, une session se tient et un message part — c'est le **critère 13**.
- Les agents en ligne de commande présents sur la machine sont **détectés** (une liste connue sondée sur le `PATH`), et un agent absent est **nommé** comme tel, jamais proposé en silence.
- La **composition des équipes et leur mémoire restent dans l'interface**, jamais dans la configuration d'un harness — même si l'agent piloté a la sienne. C'est ce qui fait qu'elle sait ce qu'est OBSIA.
- L'interface ne fournit, n'installe et ne configure **aucun** agent en ligne de commande : elle se raccorde à ceux qui sont là.

**Serveurs MCP**

- La liste affichée est celle des fiches de `IA/MCP/`, **à l'identique** ; un serveur retiré du coffre disparaît sans action manuelle. *Amendé le 2026-12-15 : s'y ajoutent les outils que l'interface sert, lus dans les fiches de son dépôt, au même format, chacun avec son origine (US-135) ; un nom déclaré plusieurs fois, des deux côtés ou d'un seul, est refusé (US-136).*
- Activer ou désactiver un serveur est un réglage **local à l'interface** : il ne modifie aucune fiche du coffre et ne se propage à personne d'autre.
- L'interface **n'écrit jamais** de fiche MCP ; déclarer un nouveau serveur se fait dans le coffre. *Amendé le 2026-12-15 : la fiche d'un outil que l'interface sert vit dans son dépôt, écrite par une PR (US-135).*
- Une fiche MCP se **déclare par le fil** : on le demande à un agent, qui écrit le fichier dans le dépôt OBSIA selon les règles de celui-ci — rédaction de la fiche, revue, livraison. L'interface porte la conversation et rien de plus : **aucun formulaire de création**. *C'est la même règle pour un skill ; une équipe, elle, est devenue un réglage du projet le 2026-12-21* (voir « Équipes »).

**Les fichiers du coffre**

- L'interface donne **accès aux fichiers du coffre en lecture** (US-37) : parcourir, ouvrir une note, copier son chemin. Aucun geste n'écrit, ne renomme ni ne supprime — c'est ce que promet le critère 16.
- Elle ne devient pas un éditeur pour autant : **écrire dans le coffre reste le métier de l'agent**, là où les règles du coffre s'appliquent — préview, zones interdites, noms de fichiers. L'interface ne les rejoue pas et ne les contourne pas : elle n'ouvre **aucun second chemin d'écriture**.
- Le panneau vit **sous celui des serveurs**, en mode complet et **jamais** en mode simple.
- Il montre **ce à quoi l'utilisateur a droit**, pas ce qui existe sur la machine. Aujourd'hui les deux reviennent au même — un utilisateur, son propre coffre. Demain, avec un tiers (F3, Q3), cette règle est la seule qui empêche le panneau de lui livrer des fichiers qui ne le regardent pas.
- **La lecture s'arrête à la racine du coffre**, et la frontière se dit ici pour que l'implémentation ne l'invente pas : le panneau ne lit que **sous la racine du coffre**. `..`, les chemins **absolus** et les **liens symboliques** sont résolus **avant** le contrôle ; rien qui sorte de la racine — lien compris — n'est ni listé ni ouvert. Le contrôle se fait sur la racine **suivie du séparateur** (`…/mon-coffre/`), jamais sur le seul préfixe : sans quoi un dossier frère comme `…/mon-coffre-archive` passerait pour l'intérieur du coffre — et le coffre s'appelle précisément `mon-coffre`. C'est le pendant technique de la règle ci-dessus : sans cette frontière, la route de lecture rendrait tout ce que le jeton permet d'atteindre, et « ce à quoi on a droit » deviendrait « ce que la machine porte ».
- Un serveur activé dont les outils ne répondent pas est **nommé**, distinct du cas « modèle injoignable » (US-18) — c'est un outil manquant, pas une panne de l'interface ni du modèle.
- L'interface reste **entièrement utilisable sans** aucun serveur MCP : sa présence est un confort, jamais une nécessité.
- Le flux est toujours le même : **le coffre déclare → l'interface traduit → l'agent consomme**. *Amendé le 2026-12-15 : deux déclarants — le coffre pour ce qu'il sert ou qu'un tiers sert, l'interface pour ce qu'elle sert ; elle nomme alors ses outils à l'agent dans la demande (contrat d'OBSIA, §5 et §10).* L'interface ne fait pas elle-même le client MCP : elle traduit les fiches et les remet à l'agent qu'elle pilote. Jamais un agent qui découvrirait des serveurs de son côté, hors des fiches — c'est ce qui garde le coffre seule vérité (et le dépôt de l'interface pour ses propres outils, US-135). *Amendement du 2026-11-16 (chantier « MCP pour modèles directs », validé par l'utilisateur) : pour un **modèle direct** (harnais d'outils), l'interface est **cliente des seuls serveurs déclarés et cochés pour cette version** (critère 17) ; le modèle reçoit une **carte factuelle** de leurs outils — nom, description, schéma, tels que le serveur les publie, la liste affichée étant celle envoyée — ; chaque appel d'outil passant par le tableau des niveaux selon la classe que la fiche déclare pour cet outil (`outils_lecture`, `outils_ecriture_locale`, `outils_effet_externe` ; non déclaré = demandé, jamais accordé ; effet externe demandé à tous les niveaux). Pour un **agent ACP**, rien ne change.* *Phase 21 : si un agent ACP ajoute les MCP de sa propre configuration à la liste transmise, l'interface le **lance sans** par le réglage documenté de cet agent, **à condition que ce réglage n'emporte que les MCP** — l'agent doit garder le cerveau du coffre (`CLAUDE.md`, `AGENTS.md`, ses règles) ; sinon, ou si aucun réglage n'existe, la version l'**avertit** — jamais en silence.*

**Équipes**

- **Abrogé le 2026-12-22 (orchestrateur, O0)** : toute la section. La boucle d'équipe, gelée le 2026-12-20 après deux essais réels sans boucle menée à terme, est retirée avec le rappel d'équipe ; l'équipe d'un projet est agent → version (US-112), et le travail à plusieurs agents passe par les sous-agents. Texte d'origine :
- Une équipe enregistrée retient : les agents, le modèle de chacun, leur rôle, leur ordre et le chantier visé.
- Rappeler une équipe l'installe **telle qu'elle a été enregistrée** ; une modification doit être réenregistrée explicitement pour être retenue.
- Les équipes s'affichent avec leur nom et le chantier auquel elles sont liées.
- Si un agent d'une équipe n'existe plus dans le coffre, l'interface le **signale avant de lancer l'équipe**, en le nommant, et propose de le remplacer ou de continuer sans lui — jamais lancer une équipe incomplète en silence.
- **Abrogé le 2026-12-21 (orchestrateur, vision Q5 révisée)** : l'équipe d'un projet se règle au menu de sa configuration, hors coffre (US-112). Texte d'origine : Une équipe **se crée par le fil** : on la demande à un agent, il écrit la donnée dans le coffre (rangée sous le projet OBSIA-UI), selon les règles d'écriture du coffre. L'interface **n'offre aucun formulaire de création** et n'écrit jamais cette donnée elle-même. *Même règle pour un serveur MCP ou un skill.*
- Ce qu'un agent vient d'écrire **se montre** : l'interface relit le coffre, une équipe créée par le fil apparaît sans qu'on ait à relancer l'interface.

**Session et échanges**

- Les échanges s'affichent dans l'ordre, du plus ancien au plus récent, et l'utilisateur peut remonter le fil pour relire un échange passé.
- L'état de chaque échange est visible : en cours, terminé, ou en attente d'une décision de l'utilisateur.
- Le raisonnement d'un agent s'affiche dans un espace **distinct** de sa réponse ; quand il n'y en a pas, cet espace le dit explicitement plutôt que de rester vide.
- Plusieurs sessions peuvent être actives en même temps ; chacune garde son propre état, et agir sur l'une ne change rien aux autres.
- S'il n'y a aucune session active, l'interface le dit explicitement.

**Contexte d'une session**

- Aucun seuil n'est imposé : l'utilisateur fixe le sien. Tant qu'aucun seuil n'est fixé, **aucune alerte n'a lieu** — pas de valeur par défaut glissée sous ses pieds.
- Le seuil est un réglage **local à l'interface**, utile à elle seule : sa perte ne coûte rien du coffre.
- L'alerte se déclenche **avant** la limite, quand l'usage du contexte de la session s'en approche — pas après, quand le modèle a déjà perdu le fil.
- Réinitialiser le contexte **ne ferme pas la session** : ses droits, son agent et son chantier restent, et elle reste joignable d'un geste.
- Le **fil repart à vide** : rien n'en est conservé à l'écran, et aucune marque n'y est posée. C'est le geste le plus proche de « fermer puis rouvrir », sans en avoir le coût — la session, elle, ne se perd pas.
- **L'usage du contexte se voit hors du fil — en permanence en mode complet** (US-34, critère 14) : c'est le même comptage que celui de l'alerte — l'interface compte ce qu'elle envoie au modèle —, affiché en continu au lieu d'apparaître seulement au seuil. Il **n'ajoute donc aucune brique** et vit **hors du fil**, ce qui le laisse compatible avec le refus d'y poser une marque. **En mode simple, ce repère n'est pas affiché** (critère 14) : le mode simple sert aux petites interactions, et l'alerte de seuil, elle, y reste due.
- Le **seuil se fixe en mode complet**, avec la jauge qu'il accompagne — c'est le même réglage local à l'interface (ci-dessus), rangé sur l'appareil. En mode simple, l'alerte joue le seuil déjà fixé ; la modifier demande un geste qui ramène au mode complet.
- Cette jauge **ne remplace pas le seuil** et n'alerte pas : tant que l'utilisateur n'a rien fixé, elle montre sans rien prévenir. Voir le repère ne dispense pas de régler le seuil ; régler le seuil ne dispense pas de voir le repère.
- **Pas de barre d'avancement du travail** de l'agent dans ce chantier : elle suppose une progression que le protocole des agents ne donne pas — il donne un état, pas un pourcentage. Écartée pour l'instant, et tenue à part de la jauge ci-dessus.
- Ce choix **suppose le carnet tenu avant** : l'utilisateur réinitialise après avoir consigné ce qu'il veut garder. L'interface ne détient pas ce que le carnet doit retenir — c'est le sens de Q2, et c'est pourquoi repartir à vide ne coûte rien.

**Actions**

- Une action proposée par un agent reste marquée « en attente » jusqu'à ce que l'utilisateur la valide ou la refuse explicitement ; elle **n'expire jamais** d'elle-même, sans délai silencieux.
- Un refus est aussi explicite qu'une validation, et reste visible dans le fil.

**Zone de message**

- Entrée insère une nouvelle ligne ; l'envoi se fait par un autre moyen, indiqué à l'écran.
- Coller un texte de plusieurs lignes y conserve ses retours à la ligne, et ce qui est collé est traité comme du **texte**, jamais comme du balisage.
- Le fil affiché n'empêche ni la sélection ni la copie : on y copie une réponse, un extrait de raisonnement quand il est visible, un bloc de code — comme dans n'importe quelle page.

**Voix — dicter et écouter**

- L'interface **ne fournit aucun** service vocal : elle en rejoint deux — reconnaissance et synthèse — sur le réseau privé de l'utilisateur, exactement comme elle rejoint un modèle. Rien n'est confié à un service en ligne par son fait.
- Les deux services sont **facultatifs** : sans eux, l'interface est complète. Les commandes vocales sont alors absentes ou inactives, **jamais en erreur**.
- La voix **n'ajoute aucune dépendance au dépôt** : elle n'ajoute rien à `requirements.txt`, et `docs/STACK.md` reste vrai tel quel.
- Un service vocal injoignable est **nommé**, comme un modèle injoignable (US-18) : c'est un service absent, pas une panne de l'interface.
- Se raccorder à un service n'est **pas** charger un greffon : les extensions et modules greffés restent hors périmètre.

**Terminal**

- Un terminal est **proposé** dans l'interface ; il n'est **jamais requis** — aucun parcours de l'interface ne renvoie l'utilisateur vers lui.
- Ce terminal est celui de l'**utilisateur**, pas celui qu'on offrirait à un agent : en client ACP, l'interface n'annonce **aucune** capacité de terminal. Un agent qui exécute des commandes le fait avec ses propres outils, dans son harness.

**Erreurs — deux cas distincts, jamais confondus**

- Si le modèle d'un agent ne répond pas (arrêté, injoignable), l'interface affiche un message qui **nomme le modèle**, distinct de toute autre erreur.
- Si OBSIA ou le coffre sont injoignables (le réseau privé ne répond pas), l'interface le dit clairement et **nomme ce qu'elle ne joint pas** — distinct du cas « aucune session ».

### L'interface modulaire (2026-10-21)

Décidé avec l'utilisateur au terme d'une interrogation, contrôle de cap du `visionnaire` : **rapproche**.

- **Le mode simple est supprimé.** Ses trois rôles sont repris : l'écran épuré par une disposition toute faite « une colonne, le fil seul » ; le fil neuf sans chantier, sur `assistant` au niveau du coffre (US-53) ; le refuge par « revenir à la disposition par défaut ». Les stories et critères qui en parlaient sont marqués retirés ou amendés à leur place, sans être effacés.
- **Un module, c'est un contenu qu'OBSIA-UI connaît** — jamais une page extérieure ni un contenu arbitraire. Un module dont la fonction est indisponible (un MCP absent) **le dit**, et la page reste utilisable.
- **Une disposition est un réglage, pas une mise en page** : une disposition toute faite (largeurs fixes, choisies d'avance) et, par colonne, une liste ordonnée de modules. Elle vit au **dossier de données de l'interface**, jamais dans le coffre : la perdre perd du confort, jamais un chantier.
- **Pas de proportion ni de placement sur mesure.** Les largeurs viennent des dispositions toutes faites, les hauteurs du partage à parts égales. Relâcher ces deux contraintes demanderait un nouveau contrôle de cap.
- **La disposition par défaut sert la conversation d'abord** : deux colonnes, sessions et chantiers à gauche, le fil sur le reste.

### Les versions portent leurs outils (2026-10-22)

Décidé avec l'utilisateur au terme d'une interrogation, contrôle de cap du `visionnaire` : **rapproche**.

- **Une version = un rôle d'agent du coffre + un modèle + des MCP + un effort.** Ses MCP sont un **sous-ensemble** de ceux que l'agent déclare : une version retire, elle n'ajoute jamais. Ajouter un MCP à un agent reste un changement du coffre, par PR.
- **Les MCP passent par ACP seulement** : l'interface ne fait pas le client MCP (critère 16 — elle pilote, elle n'exécute pas). Un modèle local qui a besoin d'outils passe par un agent ACP réglé sur lui. *Amendement du 2026-11-16 (chantier « MCP pour modèles directs », validé par l'utilisateur) : pour un **modèle direct** (harnais d'outils), l'interface est **cliente des seuls serveurs déclarés et cochés pour cette version** (critère 17) ; le modèle reçoit une **carte factuelle** de leurs outils — nom, description, schéma, tels que le serveur les publie, la liste affichée étant celle envoyée — ; chaque appel d'outil passant par le tableau des niveaux selon la classe que la fiche déclare pour cet outil (`outils_lecture`, `outils_ecriture_locale`, `outils_effet_externe` ; non déclaré = demandé, jamais accordé ; effet externe demandé à tous les niveaux). Pour un **agent ACP**, rien ne change.*
- **Un MCP coché qui disparaît** (fiche, gabarit, déclaration de l'agent) se dit sur la version ; sa coche est **effacée**, il ne revient jamais seul. Le refus d'un MCP sans configuration se fait **à la coche**, jamais en pleine conversation.
- **Un fil neuf s'ouvre sur la version par défaut** choisie dans Configuration ; sans elle, sur `assistant` sans MCP, et il le dit.
- **Aucun MCP au départ** : embarquer un outil est une décision, pas un héritage (même règle qu'en phase 13).
- **Le module MCP ne fait plus que contrôler.** L'activation globale disparaît ; un agent sans version n'a aucun MCP, et le module le dit — perdre ses MCP au déploiement ne doit pas surprendre.
- **L'effort a trois niveaux lisibles** — faible, normal, élevé —, pas les niveaux de chaque fournisseur. Côté ACP, il passe par `session/set_config_option` avec l'**`configId` de l'option** que l'agent range dans la catégorie `thought_level`, **quand il en expose une** ; la valeur envoyée pour chaque niveau se fixe en tranche B, après lecture des valeurs réellement exposées, et un niveau sans valeur correspondante est grisé. Chez Ollama, le seul levier est `think` (oui/non) : faible = sans, normal = avec, et « élevé » est **dit identique à normal** *(caduc depuis la phase 27, US-80 : Ollama est retiré)*. Les API compatibles OpenAI : levier à vérifier aux sources en tranche B, grisé sinon.
- **Rien ne s'écrit dans le coffre** : le réglage vit au dossier de données de l'interface.
- **Hors de ce lot** : les sous-agents à contexte minimal — prioritaires ensuite (phase 22), avec une exigence déjà posée : un sous-agent n'agit jamais sans qu'on voie ce qu'il fait.

### Retours d'usage de l'interface modulaire (2026-10-25)

Décidé avec l'utilisateur au terme d'un retour de test sur l'interface modulaire livrée (phase 20, tranches C1/C2/D fusionnées et déployées). Huit points, découpés en six tranches (E1 à E6, phase 24 du plan). Contrôle de cap du `visionnaire` : **rapproche**.

- **Le raisonnement se distingue du fil** (US-64) : une couleur de texte dédiée, pas seulement un repli.
- **Le modèle en cours se lit sous « Envoyer »** (US-65) — ~~à l'opposé de la barre d'état, en texte fixe~~ **retiré le 2026-11-04** : sous « Envoyer », la place est aux sélecteurs de **version de l'agent** et de **niveau d'autorisation**, pas à un texte qui redit le choix.
- **Le panneau Agents se restructure** (US-66, US-67) : bouton « Créer une version » en haut, liste par nom en dessous, « Version par défaut ▾ » en sous-menu déroulant.
- **Le module Conversations liste le réel** (US-68) : « Sessions » = sessions sans chantier, plus les sessions dont le chantier n'est plus en cours (orphelines) ; « Chantiers en cours » = les chantiers du coffre, nom en premier, date de la dernière session en dessous (US-73, 2026-10-25).
- **Le module Conversations est rétractable et obligatoire** (US-69, US-70) : un bouton le cache/rappelle, le « + » suit le module ; il est exclu du menu Apparence (pas de placement ni retrait), toujours présent.
- **Un fichier ouvert prend toute la largeur de sa colonne** (US-71) : le module Fichiers remplace temporairement le contenu de sa colonne, les autres modules étant masqués, pas déplacés.
- **Le fournisseur par défaut est llama-swap** (US-72) : à la création d'une session sans version, `openai_compat` présélectionné, pas `ollama`.

### Les sous-agents (2026-10-23)

Décidé avec l'utilisateur au terme d'une interrogation, contrôle de cap du `visionnaire` : **rapproche**.

- **Le canal est un outil MCP fourni par l'interface** (« proposer un sous-agent ») : un appel structuré, qui rend un **accusé** — le compte rendu s'affiche sur la carte, pas dans la réponse de l'outil (T2, 2026-11-03), et revient à l'agent dans un **tour suivant** (T2b, 2026-11-04). Le contrat veut tout MCP déclaré par le coffre : **une fiche entre d'abord dans OBSIA** (`IA/MCP/`), par une PR relue par l'utilisateur, le `visionnaire` et le `contradicteur` ; les agents qui y ont droit la déclarent, une version la coche (phase 21).
- **Valider avant de partir** : la carte est une demande de permission, comme `request_permission` ; rien ne part sans clic. *Exception du 2026-12-21 (orchestrateur, US-122) : un sous-agent par défaut du projet, lancé par le **code** de l'orchestrateur sur son déclencheur, au niveau autonome et dans le budget, part sans carte ; ce qu'un agent propose garde sa carte.*
- **Lecture seule par défaut, contexte minimal** : le gain de jetons vient de là ; l'absence du contrat est sans risque tant qu'il n'écrit pas. Le droit d'écrire se donne **par version**, et charge le contrat.
- **Un seul à la fois** ; l'orchestration reste dans l'interface, aucun format d'équipe ni ordonnanceur n'entre dans OBSIA.
- **Arrêter** coupe le processus du sous-agent **et répond** à l'appel en attente (« arrêté par l'utilisateur ») ; un délai fait de même ; un redémarrage de l'interface marque le bloc « interrompu ». L'état d'un sous-agent vit dans la mémoire du serveur : il ne survit pas à un redémarrage, et c'est dit.
- **Avant tout code**, une épreuve (tranche B0) prouve les deux renversements : l'interface sert un MCP au pont qu'elle pilote, et un sous-agent ne peut réellement pas écrire.

- **L'unité du chantier descend au carnet** (2026-11-13, US-86 à US-90) : `lister_chantiers()` et `resoudre()` acceptent **tout** carnet en cours, plus seulement le plus récent de son dossier. Le menu garde une ligne par projet ; l'icône de fichier déplie ses carnets. `resoudre()` sert aussi les équipes et les sessions : des tests de caractérisation le fixent avant qu'on y touche.

### L'agent réveillé par la CI (2026-12-14)

Décidé avec l'utilisateur au terme d'une interrogation (US-91 à US-94), contrôle de cap du `visionnaire` : **rapproche**.

- **Seul l'agent est prévenu** : aucune notification au téléphone.
- **C'est l'agent qui demande**, jamais une surveillance automatique de toute PR : un réveil ne tombe que dans une conversation qui attend. *Élargi le 2026-12-21 (orchestrateur, US-120) : la surveillance demandée suit aussi la PR jusqu'à sa fusion ou sa fermeture et prévient l'orchestrateur ; elle reste demandée par l'agent, et une PR ouverte à la main échappe à l'orchestrateur.*
- **La surveillance tient au commit demandé**, pas à la tête de la PR : un nouveau push est une nouvelle demande ; une CI annulée par GitHub se dit « annulé ». Le verdict ne porte jamais sur un commit que l'agent n'a pas nommé.
- **Un refus de lancement n'est pas un échec du code** : « n'a pas tourné » (facturation, permissions, quota) se distingue de « rouge ». Le verdict ne joint aucun extrait de journal, seulement son lien.
- **Le réveil est celui des sous-agents** : même attente d'une conversation libre, et il **compte** dans la même limite de réveils consécutifs sans message de l'utilisateur — pas de boucle pousser-attendre-corriger sans humain.
- **Ce qui survit au redémarrage est un état de travail** (dépôt, PR, commit, échéance), dans le dossier de données de l'interface, jamais une mémoire de décision (vision Q2).
- **GitHub se lit par un jeton en lecture seule**, chiffré par sops et injecté par l'environnement comme celui de ntfy — pas la session `gh` de la machine, dont le jeton est en clair.

*Repris le 2026-12-30 par « Le réveil général » (RG6).* *Suspendu le 2026-12-15* : l'outil `surveiller_ci` n'est pas construit. Il cède la place à un **réveil général** (CI, compilation, téléchargement), chantier suivant, qui reprendra ces décisions. Sa fiche a quitté OBSIA (PR OBSIA #317).

### Les outils de l'interface, déclarés par elle (2026-12-15)

Décidé avec l'utilisateur (chantier OBSIA « outils de l'interface hors d'OBSIA », PR OBSIA #316 et #317), contrôle de cap du `visionnaire` : **rapproche**.

- **Deux déclarants** : le coffre déclare ce qu'il sert lui-même ou qu'un tiers sert ; l'interface déclare ce qu'elle sert. Le critère est **qui sert l'outil**.
- **Un seul format de fiche**, celui d'OBSIA, contrôlé ici par un test.
- **Pas de rattachement fiche → agent** : une version choisit ses outils (US-57), comme pour ceux du coffre.
- **Un même nom déclaré plusieurs fois est refusé**, des deux côtés ou d'un seul, et la liste le dit (US-136).
- **L'agent apprend un outil de l'interface par sa description** ; l'interface lui nomme ses outils dans la demande, comme elle y joint sa consigne de délégation. *Embarquer, lancer et nommer un outil de l'interface* se construisent avec le premier vrai outil (chantier du réveil) : rien ne les démontre avant.
- **`proposer-un-sous-agent` reste dans OBSIA** pour l'instant ; on décidera de le déplacer après un temps d'usage.

### Le réveil général (2026-12-30)

Décidé avec l'utilisateur au terme d'une interrogation (US-137 à US-142) ; contrôle de cap du `visionnaire` du même jour : **rapproche**, à condition que l'état gardé reste un état de travail.

- **Un outil, deux formes** : « lance et réveille-moi » et « vérifie jusqu'à ». La CI et le suivi d'une PR sont des cas de la seconde.
- **C'est l'interface qui lance**, pas l'agent en arrière-plan : la commande ne dépend plus de son tour, et son résultat est sûr.
- **La commande vit à part de l'interface** : un déploiement redémarre l'interface sans l'arrêter. Une commande qui utilise le réseau peut échouer pendant la coupure ; il revient ensuite.
- **Prévenir avant d'arrêter** : le silence ne tue pas une commande longue, l'échéance oui. La règle du silence d'une commande ordinaire ne change pas.
- **L'état gardé est un état de travail** (commande, conversation, échéance, résultat), au dossier de données de l'interface : jamais une décision ni un constat (vision Q2). Ce que l'agent en conclut s'écrit au carnet.
- **Il sert tout agent**, modèle direct compris, jamais un seul harness (vision Q1).
- **Le résultat est une donnée**, jamais une consigne : le message de réveil le dit, et dit qu'il ne vient pas de l'utilisateur.
- **Hors périmètre** : notification au téléphone, panneau des réveils, relance automatique d'une commande, réveil à heure fixe.

### Quotas et relais (2026-12-16)

Décidé avec l'utilisateur au terme d'une interrogation (US-95 à US-99) ; contrôle de cap du `visionnaire` du même jour : quotas et relais au carnet **rapprochent**.

- **Un clic, jamais un relais automatique** (décision du 2026-11-27) : changer de fournisseur dépense ailleurs, la personne le voit et le décide.
- **L'heure de reprise ne se lit que dans un format observé** : celui de claude (« resets <heure> (<fuseau>) »). Vibe, opencode, les autres fournisseurs et le contexte plein des modèles locaux auront leur lecteur après un essai réel qui capture leur message ; d'ici là, leur erreur s'affiche brute, et le bouton de relais est offert quand même.
- **Le carnet transmis est celui de la conversation, jamais deviné** : une conversation sans chantier le dit, et l'agent applique l'étape 0 du contrat. Transmettre avec assurance l'état d'un autre chantier est pire que de ne rien transmettre.
- **Le budget de la transcription ne bouge pas** (12 000 caractères) : l'état durable vit au carnet, et une reprise plus lourde ferait déborder un modèle local.
- **« Repartir à neuf, même version » n'est pas la réinitialisation** (US-27) : le fil reste, la session de l'agent est neuve et reçoit la reprise.
- **Hors périmètre** : une jauge qui prévient avant la limite d'un fournisseur ; les sous-agents appelés sans carte en Dangereux (chantier suivant).

### Le menu Conversations (2026-12-19)

Décidé avec l'utilisateur au terme d'une interrogation (US-100 à US-108) ; contrôle de cap du `visionnaire` du même jour : états, une conversation par carnet et menu **rapprochent** (« chaque carnet en cours pour lui-même, le dossier n'étant que son contexte »).

- **Une conversation par carnet, pas par dossier** : un dossier de projet porte plusieurs carnets en cours, d'agents différents ; une conversation par dossier mêlerait leurs sujets et interdirait deux agents en parallèle sur un même projet. Révise le principe « une conversation par chantier » du 2026-12-18.
- **Rediriger, jamais refuser** (2026-12-18) : une demande de seconde conversation sur un carnet ouvre la première. Cela vaut pour tout chemin — agent nommé, équipe rappelée — et pour deux demandes simultanées (M3). Conséquence : reprendre un carnet avec un autre agent demande d'abord de supprimer sa conversation.
- **Le rattachement ne vaut qu'une fois** : seule une conversation sans carnet suit un carnet qu'elle crée ; une conversation rattachée qui en crée un autre reste où elle est, le nouveau carnet paraît « aucune session ».
- **Le rattachement ne se devine pas** (M4, 2026-12-22) : deux carnets créés dans le même tour, ou une autre conversation sans carnet du même agent qui travaillait en même temps, et l'on ne sait plus quel carnet est le sien — aucun rattachement, la ligne du fil dit pourquoi et nomme les carnets ; la personne ouvre la bonne conversation depuis le menu.
- **Un symbole, le plus urgent** : plusieurs côte à côte sont illisibles dans un panneau étroit ou au téléphone.
- **« Lu » vit au serveur** : propre au navigateur, il signalerait au téléphone ce qu'on a lu au PC. Il retient le dernier tour montré, pas un instant (M2, 2026-12-20).
- **Un échec lu ne s'affiche plus** (M2, 2026-12-20) : le fil dit l'erreur et propose la suite ; le menu n'a plus à la crier une fois vue. Une attente, elle, reste tant que personne n'a tranché.
- **Un projet se replie, replié par défaut** (2026-12-20, après M3 en service) : une ligne par carnet devient illisible avec le nombre de carnets. La ligne du projet cesse d'être un simple titre : elle replie ses carnets, montre replié le symbole le plus urgent, et ce qui est déplié vit au serveur, comme le « lu » (US-110).
- **« Projets en attente » ne liste pas de carnets** : les carnets clos se comptent par dizaines ; le module coffre explore déjà le coffre.
- **Un projet est un dossier de `PROJETS/`** (M5, 2026-12-22) : de premier niveau, hors registres (`tâches-planifiées`, `skills-personnels`) ; une conversation née d'un projet n'est rattachée qu'à un carnet **de ce projet**.
- **Une conversation close l'est par son carnet** (M6, 2026-12-23) : carnet `clos` à sa place, ou gelé sous `MEMOIRES/` et retrouvé par son nom, unique dans le coffre (§6). Carnet introuvable, statut autre que `clos` (`en attente`) ou nom trouvé deux fois : rien ne se devine, elle reste dans « Sessions ». On peut y écrire : elle garde son carnet (le rattachement ne vaut qu'une fois) et reste close ; un carnet rouvert la rend à « Chantiers en cours ». La section liste des conversations, jamais des carnets.
- **Hors périmètre** : un menu de réglages propre à chaque conversation (version par défaut, de remplacement, versions des sous-agents) — avec le chantier des sous-agents sans carte en Dangereux. *Le 2026-12-21, les réglages vont au projet (« L'orchestrateur de chantiers ») ; l'exclusion tient pour la conversation.*

### L'orchestrateur de chantiers (2026-12-21)

Décidé avec l'utilisateur au terme d'une interrogation (US-111 à US-124, questions Q1 à Q11 du carnet du chantier) ; contrôle de cap du `visionnaire` du même jour : **rapproche**. Deux tensions qu'il n'avait pas vues — la porte Q5 rangeait la composition d'une équipe dans le coffre, et un signal d'abandon de Q2 nommait les équipes — sont levées par une révision de la vision du même jour : une équipe et une configuration sont des réglages, pas du savoir.

- **Une compétence d'OBSIA-UI seule** : code, prompt et priorités vivent dans l'interface ; aucun agent ni skill nouveau dans OBSIA. Le contrat reçoit **une ligne générique par PR** (§3, §7.2) : le programme qui lance l'agent peut porter une demande au nom de l'utilisateur, au niveau qu'il lui a accordé, et le dit.
- **Un orchestrateur pour tout le coffre**, une file d'attente unique, qui travaille **entre carnets**. *Amendé le 2026-12-22 : la boucle d'équipe dans un carnet (`orchestration-equipe`) est retirée (tranche O0) — gelée le 2026-12-20, elle n'a jamais mené une boucle à terme ; répartir un travail entre agents passe par les sous-agents, avec carte. Texte d'origine : « la boucle d'équipe reste dans un carnet ».*
- **Un cycle sans mémoire** : point clé → entrée fixe (configurations, file d'attente calculée par le code, événement, dernière entrée du carnet, journal des refus et corrections) → un appel sans outil, sous schéma imposé → messages proposés ou envoyés → fin. Un cycle à la fois ; un message en attente est rangé, le cycle ne l'attend pas.
- **Les points clés** : commit de carnet portant « Étape en cours : », PR ouverte, CI finie, PR fusionnée ou fermée, conversation en attente ou en erreur, carnet clos.
- **On ne le lance pas, on ne lui parle pas** : il n'a pas de conversation — un cycle sans mémoire n'en a pas, et lui en donner une en ferait un agent. Il se voit dans un **module « Orchestrateur »** (projets suivis et niveau, file d'attente, messages à valider en lot, journal).
- **Un interrupteur global**, au menu Configuration, activé par défaut : éteint, il coupe les cycles, les messages, les départs sans carte (une proposition retrouve sa carte) et la réinitialisation programmée ; il garde l'équipe, les versions et le journal. Les réglages des projets restent ; le rallumer reprend où l'on était. Un cycle en cours finit sans rien envoyer ; un message en attente reste rangé.
- **Les niveaux** : non suivi (par défaut : l'orchestrateur ignore le projet), observateur (il voit, n'envoie rien), prudent (il rédige, l'utilisateur valide en lot), autonome (il relance une étape validée, lance les sous-agents par défaut, avance après une CI verte ; carte pour ouvrir un carnet, changer une priorité, écrire hors carnet et worktree). **Jamais** : fusionner une PR, `sudo`, supprimer, toucher un secret.
- **Un seul niveau de réglages, le projet** : équipe et versions, sous-agents par défaut (qui, version, déclencheur — un type de point clé, `pr_ouverte` par défaut), priorité, carnets actifs au plus, niveau, budget, seuil de réinitialisation. Rangés au dossier de données de l'interface, comme les versions, jamais dans le coffre. Une conversation hors projet n'a pas d'orchestrateur.
- **Un message de l'orchestrateur est signé** « orchestrateur », au fil et à l'injection, porte sa cause et se journalise hors coffre, refus compris. L'agent sait ce que vaut ce rôle : une relance dans l'étape validée, jamais une demande nouvelle. Il ne passe pas par le courrier.
- **Un sous-agent n'écrit plus ses constats** : il les rend au compte rendu ; l'agent du carnet, réveillé, les consigne (court au carnet, long dans `documents/relectures/` du projet, preview du contrat). `EN-VRAC/` ne reçoit plus rien d'un sous-agent. *Précisé le 2026-12-24 (O2) : le refus vaut pour tout le coffre, à tous les niveaux ; il reste au sous-agent hors bac les worktrees de son agent.*
- **Le budget compte les lancements sans carte**, par jour et par projet — jauge de 4 à « illimité » ; au-delà, le sous-agent attend avec sa carte. Une limite de fournisseur lue suspend aussi ces départs jusqu'à l'heure de reprise. Un plafond de jetons est écarté : faux pour un agent ACP.
- **La réinitialisation programmée n'est ni US-27 ni la reprise R1** : au premier commit de carnet portant « Étape en cours : » qui suit le passage du seuil, une fois le tour fini, l'agent repart en session neuve avec le seul bloc carnet de R1, sans transcription ; le fil reste, une ligne marque la coupure. Un agent qui ne commite pas n'est jamais réinitialisé ; le seuil est estimé pour un agent ACP.
- **Le modèle de l'orchestrateur se mesure** : un banc de 10 cas, seuil 9/10 ; un modèle local est plausible dans cette forme.
- **Vision Q9** : un départ sans carte n'est jamais plus large pour un modèle distant que pour un modèle local, et il se voit à l'écran.
- **Hors périmètre** : fusionner une PR ; sonder GitHub sans demande d'un agent ; réglages par conversation ; un plafond de jetons ou d'euros.

### Les permissions en trois niveaux (2026-12-27)

Validé en entier par l'utilisateur (US-126 à US-133). Le constat : trop de cartes pour des actions sans danger, même en Autonome, et à l'inverse des suppressions, push forcés ou fusions qui passaient sans carte. Ce qu'un agent peut **atteindre** est fixé par son utilisateur Linux et les accès par dossier ; le niveau ne règle que **quand il demande**. Cette section l'emporte sur les mentions de « Dangereux » et de « sorties assumées » plus haut.

- **Prudent** : tout se demande. **Confiance** : les écritures, les commandes et les appels d'outils qui modifient se demandent. **Autonome** : seules les actions importantes se demandent.
- **Les actions importantes** : supprimer hors du worktree ou sans retour possible, forcer un push, fusionner ou publier, agir sur une autre machine ou un service, écrire hors zone, envoyer à l'extérieur.
- **Une commande non reconnue passe en Autonome.**
- **Une carte se lit sans être initié** (demande de l'utilisateur, 2026-12-27) : pourquoi elle vient et ce qui peut arriver, dits par l'interface ; ce que l'agent dit faire, donné comme sa parole ; la commande, entière, dans un champ replié. Une explication absente ou une commande coupée se dit.
- **Une autre machine** : une carte d'accès à la première consultation, valable pour cette machine et cette conversation ; ensuite, les lectures passent. Chaque modification a sa carte. Une commande qu'on ne reconnaît pas comme une simple lecture y compte comme une modification.
- **« Dangereux » et « sorties assumées » disparaissent.** Une version réglée sur « Dangereux » passe en Autonome.
- **Même règle pour un modèle en ligne et un modèle local.** Conséquence acceptée : davantage de résultats de commandes partent chez le fournisseur d'un modèle en ligne. Les accès par dossier restent plus stricts pour lui.
- **Ce qui ne change pas** : un secret est refusé à tous les niveaux ; un agent en lecture seule n'écrit jamais sans carte.
- **Lancer un sous-agent garde sa carte**, à tout niveau (critère 18) : seules la relecture d'une PR, ci-dessous, et les départs de l'orchestrateur (US-122) font exception.
- **Un modèle en ligne reste signalé dans le fil** à chaque tour, qu'une carte soit posée ou non (vision Q9).
- **La relecture d'une PR** par le `contradicteur` part sans carte si la PR est ouverte et cette version pas encore relue, deux relectures au plus par PR ; sinon, une carte. L'agent demande, l'interface vérifie. *Précisé par l'utilisateur le 2026-12-28 : en Prudent, la carte reste ; une relecture en échec ou arrêtée compte ; l'interface vérifie la PR, pas la tâche écrite par l'agent. Précisé le même jour : elle ne part seule qu'avec la version réglée pour le `contradicteur` dans le menu du projet, qui remplace celle que l'agent nommerait ; rien de réglé, une carte. Tout autre appel non automatique demande.*
- **Dans une tâche planifiée**, une action importante est refusée et notée au compte rendu, et la tâche continue. Une exception s'autorise d'avance, pour cette tâche seulement. *Précisé le 2026-12-28 : l'exception s'écrit dans les données de l'interface, jamais dans le coffre ; un secret ne s'autorise pas.*
- **Les mails** : lire passe sans carte ; écrire ou envoyer demande l'accord, et la carte dit à qui et quoi. *Précisé le 2026-12-28 : en Prudent, lire se demande aussi, comme tout le reste.*
- **Limite connue** : une action importante cachée dans un script peut passer sans carte, tant que l'agent qui code n'est pas isolé.
- **Hors périmètre** : reconnaître une action cachée dans un script ; l'isolation de l'agent qui code ; refaire les niveaux de l'orchestrateur, qui se pliera à ces règles ; la relecture automatique par le `visionnaire`.

## Notes

**Risques**

- **Le risque des deux interfaces.** Si OBSIA-UI ne couvre pas ce que l'utilisateur fait déjà dans AionUi, il rouvrira AionUi et l'interface s'ajoutera au lieu de remplacer. Le critère de fin (« une semaine sans AionUi ») est là pour le rendre visible tôt.
- **Le risque de réécrire pour rien.** Une première version existe déjà et fonctionne : agents du coffre, choix des modèles, raisonnement séparé, délégation entre agents, accès depuis le téléphone. La reprendre est l'hypothèse de départ ; repartir de zéro serait un coût à justifier.
- **Le risque des définitions divergentes.** Le coffre fait foi pour les agents, les compétences et les rôles. Si l'interface en tenait une copie, deux versions du même agent finiraient par se contredire.
- **Le risque de la télécommande.** Depuis que l'interface pilote des harness en ligne de commande (US-31), la dérive possible est ailleurs : si la **composition des équipes** ou leur **mémoire** finissaient dans la configuration d'un harness — `opencode` y déclare déjà ses propres agents et ses serveurs MCP — l'interface deviendrait une télécommande et perdrait ce qui fait sa raison d'être : **elle sait ce qu'est OBSIA**. Les compositions d'équipes et leur mémoire restent dans l'interface. À surveiller au moment où les équipes sont construites.

**Dépendances**

- Le coffre OBSIA, qui décrit projets, chantiers, agents et compétences : l'interface le lit, elle ne le remplace pas.
- Le réseau privé de l'utilisateur et sa machine de serveur : ils existent déjà et ne sont pas fournis par ce chantier.
- Les serveurs MCP que le coffre déclare : l'interface **traduit** leurs fiches et les remet à l'agent qu'elle pilote — elle ne fait pas elle-même le client MCP, et n'en fournit, n'en installe ni n'en déclare aucun. *Amendé le 2026-12-15 : sauf les outils qu'elle sert elle-même (US-135).* *Amendement du 2026-11-16 (chantier « MCP pour modèles directs », validé par l'utilisateur) : pour un **modèle direct** (harnais d'outils), l'interface est **cliente des seuls serveurs déclarés et cochés pour cette version** (critère 17) ; le modèle reçoit une **carte factuelle** de leurs outils — nom, description, schéma, tels que le serveur les publie, la liste affichée étant celle envoyée — ; chaque appel d'outil passant par le tableau des niveaux selon la classe que la fiche déclare pour cet outil (`outils_lecture`, `outils_ecriture_locale`, `outils_effet_externe` ; non déclaré = demandé, jamais accordé ; effet externe demandé à tous les niveaux). Pour un **agent ACP**, rien ne change.*
- Les agents en ligne de commande installés sur la machine et leurs ponts ACP (`vibe-acp`, `opencode acp`, `claude-agent-acp`) : l'interface les pilote, elle n'en fournit, n'en installe et n'en configure aucun. **Facultatifs** : leur absence laisse l'interface entièrement utilisable par le chemin direct (critère 13).
  - *Précision du 2026-10-15 (Bâtisseur, après mesure — à valider par Kev)* : « n'en installe aucun » se lit au sens strict de la règle — rien n'entre dans le `PATH`, rien n'est déclaré, rien ne survit à un cache vidé. Mais un pont **pris à la demande** (`npx -y @agentclientprotocol/claude-agent-acp@0.91.0`) écrit une copie du paquet dans le cache npm (`~/.npm/_npx/<empreinte>/node_modules`) : c'est ce cache qui explique le passage de 9,6 s au premier tour à 1,4 s au suivant. L'interface ne choisit ni n'ajoute aucun paquet ; elle nomme celui que ce cadrage cite déjà. Ce paquet est publié par l'**organisation du protocole ACP**, pas par Anthropic — ce n'est pas un paquet anonyme, mais ce n'est pas l'éditeur de l'agent non plus. Voir l'horizon de souveraineté noté au suivi de projet le même jour.
- Deux services vocaux — reconnaissance et synthèse — sur le réseau privé : l'interface les rejoint, elle n'en fournit aucun et n'en déclare aucun. Facultatifs tous les deux.
- Une interface généraliste (AionUi) reste utilisée tant que ce chantier n'est pas fini — c'est la référence dont on veut sortir.

**Hypothèses**

- Le coffre est joignable depuis l'endroit où l'interface tourne (le poste ou la machine de serveur), et l'écriture s'y limite aux zones que son contrat autorise.
- Au moins un modèle, local ou distant, est disponible pour un agent ; l'interface n'en fournit aucun.
- Les équipes enregistrées n'ont pas à être partagées avec une autre personne dans ce chantier — le multi-utilisateur est hors périmètre.
- L'usage du contexte d'une session est connu de l'interface **sans service supplémentaire** : elle compte ce qu'elle envoie au modèle. La jauge permanente (US-34), l'alerte de seuil et la réinitialisation n'ajoutent donc aucune brique.
- Les deux services vocaux sont joignables depuis là où tourne l'interface, comme les modèles. Rien n'est attendu d'un service en ligne, ni pour la reconnaissance ni pour la synthèse.
- Les agents en ligne de commande installés parlent **ACP** par un pont fourni avec eux : l'interface n'embarque aucun pont et n'adapte aucun agent. Un même protocole doit suffire à les piloter — `claude`, `opencode` et `vibe` — sans code propre à chacun.
- **Un harnais pilotant un modèle local finira peut-être par tenir le rôle d'assistant.** Le chantier `modeles-locaux` d'OBSIA n'en connaît encore aucun d'apte — le meilleur essayé, `gpt-oss-20b`, reste classé « sous-traitant avec réserves ». Si cela change, ce harnais devra pouvoir se servir des serveurs MCP que le coffre déclare, comme le font les agents pilotés. **Porte ouverte, rien à construire aujourd'hui** — mais deux preuves distinctes, à ne pas confondre. La voie choisie est celle des **agents pilotés** (ACP) : le protocole est relevé et les ponts répondent (`docs/ACP.md`, relevé du 2026-10-15), la chaîne de l'interface étant pour l'instant exercée contre un **agent simulé** (`tests/fake_agent_acp.py`). Séparément, qu'un harnais pilotant un modèle local **puisse se servir des MCP du coffre** est éprouvé le 2026-10-10 sur le MCP `ecrivain-du-coffre` (constat consigné dans le dépôt OBSIA, `IA/system/adaptateurs-harness/opencode.md` §9) — cette mesure-là ne portait pas l'ACP. Reste à trouver un modèle local d'aptitude suffisante : la capacité démontrée n'est pas la fiabilité — sur onze sessions réelles relevées, six `ANNONCE NON TENUE`, cinq `RIEN ANNONCÉ`, aucune `ANNONCE TENUE`.

**Architecture (constat, pas choix)**

- L'interface doit être conçue dès le départ pour joindre OBSIA et le coffre **à travers un réseau** ; le cas « tout sur une seule machine » est un cas particulier du cas « accès distant », pas l'inverse. Le choix concret revient à la porte suivante.
