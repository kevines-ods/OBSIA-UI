# Plancher de qualité — OBSIA-UI

Ce que ce projet tient **en permanence**, et à quoi on le mesure. Écrit le
**2026-10-15**, à la porte `plancher-qualite`, avant la première tranche du plan
en cours. Il couvre `obsia_ui/` (le serveur, son paquet et ses fournisseurs) et
`tests/`.

Un plancher qui ne tourne pas n'existe pas : chaque chiffre ci-dessous a un
contrôle qui le mesure, et les règles d'un *diff* sont tenues par le garde
`garde_plancher.py` du dépôt OBSIA
(`OBSIA/IA/skills/plancher-qualite/scripts/garde_plancher.py`), lu à sa source par
le travail `plancher` de `.github/workflows/verifier.yml` à chaque pull request —
et, en dernier ressort, à la relecture de la branche. **On ne baisse pas un
chiffre pour passer au vert** : on corrige le code, ou on écrit l'exception ici,
avec sa raison et son échéance.

*Corrigé le 2026-10-15, après une relecture adverse.* La phrase ci-dessus était
vraie pour le garde, **fausse pour la couverture** : la CI lançait les suites
et pas la mesure, tout en appelant son étape « la même que le README » —
elle affirmait donc un fait qu'elle ne faisait pas, et le mot « bloquant » de la
ligne suivante n'était tenu que par la discipline. La mesure est **dans la CI**
depuis ce jour, et l'étape s'appelle ce qu'elle fait. Vérifié sous le Python 3.11
de la CI avant de l'y écrire, parce qu'une ligne qu'on n'a pas fait tourner
n'est pas un contrôle de plus, c'est une phrase de plus.

Dernier relevé : **92,5 %** des instructions (**6620/7158**), le 2026-11-13, à
la tranche 3 « sortir l'historique des relevés de couverture » — aucun code
touché, la mesure le confirme ; le chiffre exact est celui de la sortie de la
commande, pas celui d'une phrase. L'historique daté des
relevés vit dans `docs/HISTORIQUE-COUVERTURE.md` : un déménagement, pas une
révision — aucun chiffre n'y est réécrit.

**Régime : bloquant.** Un chiffre raté refuse la fusion — ce n'est pas un
avertissement qu'on note en passant. Les exceptions ne font qu'**annoncer** un
écart assumé, et le garde les signale sans échouer. Le sursis de deux semaines que
le skill propose par défaut a été écarté, et c'est une décision : le plancher est
posé **avant** la première tranche, sur des chiffres déjà verts, donc un sursis ne
protégerait rien — il retarderait seulement la discipline.

Le détail des motifs surveillés (neutralisation, allègement, inachèvement, seuil)
vit dans `garde_plancher.py`. On ne le recopie pas ici : une copie se
désynchronise de la règle, et c'est la règle qui juge.

## Le plancher — tenu à chaque *diff*

Ces règles n'ont pas de chiffre : elles sont vraies ou fausses à chaque
changement.

- **Aucun vérificateur fait taire.** Pas de motif de neutralisation ajouté — type
  ignoré, analyse désactivée, contrôle désarmé. Si un contrôle gêne, il se discute
  et se corrige à la règle, il ne s'éteint pas dans le code.
- **Aucun test allégé.** Pas de script de test désactivé, pas d'assertion retirée,
  pas de fichier de test supprimé pour faire passer un changement.
- **Aucun travail inachevé laissé** dans le code livré : pas de marqueur de
  reste-à-faire, pas de raccourci avoué, pas de méthode annoncée et jamais écrite.
- **Aucun secret dans le dépôt.** Le jeton et le chemin du coffre vivent dans
  l'environnement — `.env.example` dit lesquels —, et `.gitignore` couvre `.env`
  et `*.local`. Un secret rencontré dans une sortie se **masque** ; il ne se
  recopie ni dans une note, ni dans un journal, ni dans une réponse.
- **Aucun seuil desserré en silence.** Baisser un chiffre du tableau ci-dessous se
  voit : c'est une décision, elle se dit. *La limite du garde est écrite sous le
  tableau : deux lignes ne s'apparient que si elles portent autant de nombres, et
  un chiffre ajouté ou retiré rend un constat à direction indéterminée.*
- **Le droit d'écrire se vérifie au serveur, jamais à l'écran.** Le refus d'une
  action ne dépend ni de l'agent, ni de ce que l'interface a bien voulu montrer.
  C'est la leçon du projet AIo, et elle vaut pour toute tranche qui touche à
  l'écriture.

Les sauts **conditionnels** portant sur l'environnement (le système d'exploitation,
la présence de `segno`) ne sont pas des allègements : ils contournent une absence,
pas un échec. Ce qui est interdit, c'est d'en ajouter un pour éviter d'affronter
un échec.

*Le seul outil hors bibliothèque standard que la **vérification** demande est
`node` : `tests/test_refus_http.py` et `tests/test_saisie_et_copie.py` exécutent
la page réellement servie — pour voir ce qu'elle fait après un refus du serveur, et
si le champ de message est bien le contrôle multi-lignes sur lequel on appuie : lire
son source ne prouverait que la présence d'une chaîne de caractères. Ce n'est **pas**
une dépendance du **produit**
(le tableau ci-dessous compte les paquets de `requirements.txt`, qui reste à un) et
son absence **échoue** : elle ne saute pas. Un contrôle qui se saute se lit comme
un vert, et ceux-là sont les seuls qui regardent l'écran.*

## Tenu avec des chiffres

| Dimension | Règle | Vérifié par | Quand |
| --- | --- | --- | --- |
| Compilation | **0 erreur** | `python3 -m py_compile obsia_ui/*.py obsia_ui/providers/*.py` | chaque poussée |
| Suite de tests | **0 échec** sur toute la suite | les `python3 tests/test_*.py` du `README.md`, et la CI | chaque poussée |
| Refus montré | **0 refus muet** : tout statut non-2xx atteint l'écran, le champ d'instruction survit, et le refus levé **ne laisse aucun texte périmé** dans le document | `python3 tests/test_refus_http.py` (exécute la page servie) | chaque poussée |
| Session lisible, coffre illisible | **0 réponse perdue** : un fichier d'agent mal formé ou un dossier d'agents disparu ne coupe ni `GET /sessions/<id>` d'une session déjà ouverte, ni son flux | `python3 tests/test_coffre_illisible.py` | chaque poussée |
| Coffre illisible, et nommé | **0 chemin qui lise le coffre ne coupe, et la réponse dit lequel corriger** : `GET /agents`, l'ouverture d'une session (agent nommé ou équipe) et le lancement d'un tour reçoivent une réponse **qui nomme le fichier fautif** — et non une connexion fermée sans un octet — quand une fiche est mal formée ou que le dossier des agents a disparu | `python3 tests/test_coffre_illisible.py` | chaque poussée |
| Panne imprévue | **0 connexion coupée sans réponse** : une exception que personne n'a anticipée reçoit un **500** avec un corps, au lieu d'une connexion fermée sans un octet ; une faute du client — corps qui n'est pas du JSON — reçoit un **400**, jamais un 500, et ne laisse pas de trace dans le journal du serveur | `python3 tests/test_coffre_illisible.py` (panne **injectée**) | chaque poussée |
| Saisie multi-lignes | **0 champ d'une seule ligne** : le contrôle de message du document servi est un `<textarea>` — un `<input>` ne peut pas porter de retour à la ligne, donc « Entrée insère une ligne » et « coller garde les lignes » y sont hors d'atteinte, quel que soit le code autour —, **aucun** gestionnaire n'intercepte le clavier ni le collage dans ce champ, aucune règle de style n'empêche de sélectionner le fil, et une instruction de plusieurs lignes **part et revient au caractère près** | `python3 tests/test_saisie_et_copie.py` (serveur **et** page servie) | chaque poussée |
| Couverture | **≥ 87 %** des instructions — le plancher monte, il ne descend pas | `python3 tests/mesurer_couverture.py` | fin de tranche |
| Zones d'écriture | **0 écriture hors zone**, refusée **côté serveur** | la suite de tests, par le script du refus d'écriture | chaque poussée |
| Dépendances | **≤ 1** paquet tiers hors bibliothèque standard | `requirements.txt`, lu en revue | chaque revue |

*Une ligne de seuil **ne s'édite pas** : on en ajoute une. Le 2026-10-16, en
élargissant la ligne « Coffre illisible » — le défaut qu'elle épingle s'était
révélé plus large —, `garde_plancher.py` a refusé le commit : le nombre de
valeurs de la ligne avait changé, et de là il ne peut pas dire si le seuil monte
ou descend. Il a raison, et c'est exactement ce qu'on lui demande : un seuil est
un point fixe, pas un texte qu'on réécrit en passant. La règle appliquée est donc
d'ajouter une ligne neuve — la plus étroite reste vraie, la plus large dit ce
qu'elle ignore — plutôt que de réécrire l'ancienne. Le geste a coûté une ligne de
tableau ; il a évité d'apprendre au garde à ne plus regarder.*

État mesuré le **2026-10-15**, avant la première tranche, sur la machine d'hébergement (Python
3.14.7) : compilation propre, la suite passe, couverture des instructions de
`obsia_ui/` **87,5 %** (502 / 574). Le seuil du tableau est ce relevé arrondi au
point inférieur — pas un objectif, l'état actuel qu'on ne laisse pas descendre. Le
refus d'écrire hors zone est tenu par un script de la suite : il s'exécute pour de
bon, il ne se contente pas d'exister.

Coûts remesurés le 2026-10-18, trois fois chacun, après la phase 17 (Python 3.14.7) :
compilation **≈ 0,12 s**, les **vingt-trois** suites **≈ 36,0 s**, l'émulateur d'écran
**≈ 0,14 s**, la couverture **≈ 41,1 s** (90,9 % des instructions, 1738/1913). La
suite ajoutée en porte **≈ 1,2 s** : elle rejoue la page sous `node` — le scénario
« les deux modes » compte pour l'essentiel — et monte un serveur à coffre jetable
pour vérifier qu'un premier fil en mode simple part sur `assistant`, sans chantier.
La suite du **jeton** (2026-10-19) porte **≈ 3,3 s** — trois mesures : 3,29, 3,29 et
3,28 s — et les suites passent donc à **vingt-quatre** (≈ 39,3 s, soit 36,0 s + 3,3 s ;
la remesure d'ensemble n'a pas été retenue, la VM portait en parallèle les suites d'une
relecture). Ses nombres sont **comptés** : **huit** appels au script — sept scénarios,
plus la relance de `nouveau-jeton` qui ré-exécute `lancer` —, dont **cinq** démarrages de
serveur (les trois refus n'en démarrent aucun), et **sept** `stop`, un par test ; chaque
serveur tourne sur un dossier et un port jetables. Aucune ligne Python de `obsia_ui/`
n'étant touchée, le dénominateur de la couverture reste celui de la phase 17.
Le dénominateur de la couverture **ne bouge pas** : la phase 17 n'ajoute aucune
ligne Python dans `obsia_ui/` (elle ajoute du CSS et du JavaScript, que la mesure
ne compte pas) ; le 90,9 % est donc le même relevé qu'après la phase 16, et il faut
le redire plutôt que le laisser deviner.

Coûts remesurés le 2026-10-18, après la phase 16 : compilation **≈ 0,07 s**,
les **vingt-deux** suites **≈ 34,7 s**, l'émulateur d'écran **≈ 0,13 s**, la
couverture **≈ 39,7 s** (90,9 % des instructions, 1738/1913). La suite ajoutée en
porte **≈ 2,1 s** : elle monte deux serveurs témoins et deux serveurs
d'interface, sur trois configurations, parce que c'est la seule façon de prouver
un aller-retour avec des services qui n'existent pas encore sur le homelab. Le
seuil, lui, ne bouge pas : on ne l'abaisse pas parce qu'un module neuf est plus
cher à couvrir — `voix.py` est tenu à la même hauteur que le reste (94,7 %), et
le terminal reste couvert comme avant (92,8 % de `terminal.py`).

Coûts remesurés le 2026-10-18, après la phase 13 : compilation **≈ 0,07 s**, les
**dix-sept** suites **≈ 26,9 s**, la couverture **≈ 31 s** (90,4 % des
instructions, 1255/1389). La suite ajoutée en porte **≈ 0,8 s** : ce n'est pas
la lecture des fiches qui coûte, c'est la preuve — un vrai coffre de test, une
vraie écoute pour éprouver un serveur http, un faux agent ACP qui relit ce qu'il
a reçu, et la page rejouée sous `node`.

Coûts remesurés le 2026-10-16, trois fois chacun, après la phase 10 : compilation
**≈ 0,07 s**, les **quatorze** suites **≈ 23,7 s**, la couverture **≈ 28,5 s**. La
suite neuve (`tests/test_saisie_et_copie.py`) en porte **≈ 1,6 s** : elle
démarre un vrai serveur, rejoue la page servie sous `node`, et l'interroge en
direct. Plusieurs suites exécutent la page sous `node` ou parlent à un serveur
réel : leur prix est compris dans les 23,7 s, et il n'est pas assez grand pour se
voir à cette précision — ce qui bouge, c'est le nombre d'instructions exécutées,
donc le dénominateur de la couverture.
(Juste avant, après la fermeture du silence d'erreur du coffre : **≈ 0,06 s**, les
**treize** suites **≈ 21,8 s**, **≈ 26 s**. Et avant elle, après la phase 9 :
**≈ 0,06 s**, les **douze** suites **≈ 21,4 s**,
**≈ 25 s**. Et avant elle, après la tranche « un refus du serveur se dit à
l'écran » : **≈ 0,06 s**,
les **onze** suites **≈ 21 s**, **≈ 24 s**. Et avant elle, après la décision sur le nom
d'équipe ambigu : **≈ 0,06 s**, **≈ 20,5 s**, **≈ 24 s**. Et avant elle, sur la
relecture de la phase 8 : **≈ 0,06 s**,
**≈ 20,5 s**, **≈ 24 s** — quatre vérifications de plus dans une suite existante
n'ont pas déplacé le prix de façon mesurable ; ce qui bouge, c'est le nombre
d'instructions que la suite exécute, donc la couverture. Après la phase 7, le
même jour : **≈ 0,09 s**, **≈ 21 s**, **≈ 23 s** — la phase 7 avait ajouté une
suite, et la sienne éprouve la joignabilité réseau : c'est elle qui portait
l'essentiel des trois secondes de plus, pas la mesure. Après la phase 5, le
2026-10-15 : **≈ 0,1 s**, **≈ 18 s**, **≈ 20 s**.) Les scripts tournent une seconde fois, sous
traceur de lignes, un processus chacun. Le tout tient sous la minute : c'est ce qui
rend le chiffre acceptable à chaque fin de tranche, et pas seulement quand on a le
temps. Un contrôle dont on ne connaît pas le prix est un contrôle qu'on finit par
sauter.

Trois précisions sur ce que le tableau mesure, plutôt que de les laisser croire :

- **La couverture porte sur le paquet entier, pas sur les lignes changées.** Sans
  dépendance ajoutée, on ne mesure pas par *diff* — le modèle du skill le prévoit,
  ce projet ne le peut pas. Et ce qui est protégé est le **ratio**, pas la masse :
  la masse de référence est écrite juste au-dessus (574 instructions) pour la
  relecture, mais rien ne l'automatise. La limite se dit : **déplacer** du code peu
  couvert hors du paquet — une extraction, un paquet frère — fait monter le ratio
  sans une ligne de test ajoutée, et le tableau s'en réjouirait. Ce qui est tenu est
  que le ratio ne descende pas ; ce qui est demandé à la relecture est de regarder
  aussi la masse.
- **Le dénominateur est recoupé, le numérateur ne l'est pas.** Les 574 instructions
  de `obsia_ui/` ont été recomptées une seconde fois, indépendamment de cette
  commande, par un parcours `ast` du même paquet (docstrings exclues, même règle) :
  même total, et même répartition fichier par fichier. Les 502 instructions
  exécutées, elles, ne sortent que de cette commande : ses deux modes passés
  partageaient le comptage des instructions et le prédicat de trace, donc leur
  accord portait sur la plomberie, pas sur la règle de comptage. Il n'existe pas de
  deuxième mesure pour contredire le 502, et le dire vaut mieux que de laisser
  croire à deux méthodes.
- **La couverture est branchée en CI depuis le 2026-10-15**, et la question de
  version a été **tranchée par la mesure** avant de l'y écrire : le même arbre
  rend le même rapport sous 3.14 et sous le 3.11 de la CI. Le nombre
  d'instructions dépend du **code**, pas de l'interpréteur — ce qui veut dire
  aussi qu'un relevé ancien comparé à un relevé neuf mesure un **diff**, et rien
  d'autre. C'est l'erreur que j'ai commise en écrivant ici qu'un écart de
  5 instructions venait de la version : il venait du code, et la phrase a été
  corrigée le jour où le contrôle a été refait sur les deux interpréteurs.

**Ce que ce fichier ne tient pas**, et qui n'est donc la promesse de personne : le
**temps de réponse** — aucun budget n'est posé — et l'**accessibilité** : les
contrastes AA annoncés dans `docs/DESIGN.md` §3 ne sont mesurés par aucun contrôle,
et le §16 le dit déjà. Le jour où l'un des deux deviendra une promesse, il
descendra dans le tableau ci-dessus.

**Un seuil appartient à sa ligne, et deux lignes ne s'apparient que si elles
portent autant de nombres.** Le garde rapproche les lignes de seuil par leur
**libellé** — le premier champ du tableau — puis compare leurs nombres, les
valeurs et non les écritures. Quand la ligne d'après en porte un de plus ou un de
moins, il **refuse d'apparier** et rend un constat à **direction indéterminée** :
deux nombres d'une même ligne ne mesurent pas forcément la même chose (« 87
lignes » et « 80 % »), et il ne devine pas ce que le chiffre nouveau mesure.
Rien n'est donc à tenir dans la ligne : **le seuil n'a plus besoin de venir en
premier** — pour la commande, pas pour le garde. Le garde apparie les lignes
**rang par rang** (même nombre de valeurs, même position) : l'ordre **compte**
pour lui, et insérer un nombre avant le seuil, même en gardant le nombre de
valeurs, lui fait dire `✗ [seuil-desserre] CONSTRAINTS.md → 87 → 12` — le dernier nombre n'est **pas une constante** : c'est
celui qu'on a inséré, 12 dans cet essai et 3 dans une autre sonde, la ligne de
seuil n'y étant pour rien — alors que le seuil n'a pas bougé — un **faux** constat, mesuré, et à **contester** plutôt
qu'à tracer en exception : l'exception apparie sur (règle, fichier-glob) et
ferait taire **tous** les constats `seuil-desserre` de ce fichier. La
contestation ne se fait pas ici, d'ailleurs : le garde vit dans OBSIA, et c'est
le dépôt public `kevines-ods/OBSIA` qui le sert à cette CI. Dans OBSIA-UI, l'exception
ne serait que le premier des mauvais leviers ; le suivant serait d'éteindre le
travail `plancher`.
L'écart joue aussi dans l'autre sens, et c'est la commande qui est alors la
plus stricte : retourner le comparateur (`≥ 87 %` → `≤ 87 %`, chiffre et rang
intacts) laisse le garde **muet** — « propre » — tandis que la commande
**refuse** la ligne, un plafond n'étant pas un plancher. La commande prend le
nombre du comparateur où qu'il soit dans la ligne, et c'est elle qui ferme la
perte silencieuse. Même ligne lue, **deux règles de lecture** : c'est la
commande qui dit le seuil tenu.
Ce que le garde ne manque jamais, c'est un vrai changement — il compare
les nombres de la ligne entière, un par un, et il refuse d'apparier dès que leur
nombre change. Il peut en revanche rendre du **bruit** : il lit tous les nombres,
toutes colonnes confondues, donc retirer le `3` de `python3` dans la colonne
« Vérifié par » produit un `seuil-modifie` (« 87 3 → 87 ») qui ne desserre rien.
Bruit annoncé, jamais un desserrement silencieux. Un seuil **sans opérateur** reste
protégé pour autant : « **100 %** couverts » est une barre même sans `≥`, et le
descendre serait un desserrement.

*(2026-10-15, seconde passe — deux phrases corrigées après relecture, sans effacer
l'erreur. « C'est le premier chiffre de la ligne qui est protégé », dans la liste
des interdits ci-dessus, contredisait ce paragraphe : il n'y a plus de rang
protégé. Et « le `3` de `python3` n'est plus jamais confondu avec un seuil » était
faux au pied de la lettre — le garde lit tous les nombres de la ligne ; le mesurer
a montré qu'il en rend du bruit, ce qu'il ne fait jamais, c'est manquer un vrai
changement.)*

*(2026-10-15 — ce paragraphe remplace un contournement. Le garde appariait les
nombres de position en position : un chiffre inséré avant le seuil, ou une ligne
qui en gagnait un, décalait l'appariement et laissait filer un vrai desserrement
— « ≥ 87 % » devenu « ≥ 87 lignes, et ≥ 80 % » passait sans un mot. La parade
était d'exiger que le seuil vînt en premier, et c'était cette discipline qui
rendait vraie la règle « aucun seuil desserré en silence ». Elle n'est plus
nécessaire : le défaut est corrigé dans le dépôt OBSIA — PR **n° 184** — et ce
paragraphe le suit. **À fusionner après elle, dans cet ordre** : tant que le
correctif n'est pas sur `main` du dépôt OBSIA, le garde qui tourne ici est encore
l'ancien, et ce paragraphe décrit un état qui n'est pas encore le sien.)*

**Ce nombre n'existe qu'une fois.** `tests/mesurer_couverture.py` ne garde pas de
seuil à lui : il **lit** celui du tableau, sur la ligne qui le nomme — celle dont
la colonne « Vérifié par » dit `python3 tests/mesurer_couverture.py` — et il écrit
dans sa sortie d'où il le tient. Il n'y a donc pas de copie à baisser en douce :
le chiffre qui décide et le chiffre que le garde protège sont le même. Ce qu'il
lit, c'est le nombre qu'annonce un **comparateur** (`≥`, `≤`), pas le premier de
la ligne : celle-ci en porte d'autres — le `3` de `python3` — qui ne portent rien.
Il tolère l'**emphase** que Markdown autorise entre le comparateur et le chiffre :
`≥ **87 %**` se lit comme `≥ 87 %`, sinon un seuil mis en gras cesserait d'être
lisible. Un cinquième critère fige cette tolérance — il tient sur l'ancien lecteur
comme sur le nouveau, c'est un garde de non-régression, pas un constat.
Et quand il ne peut pas le lire — tableau absent, ligne disparue, deux lignes qui
porteraient son nom, deux comparateurs sur la même ligne, un comparateur sans
nombre, un comparateur qui n'est pas un `≥` (un plafond n'est pas un plancher) —
la commande **refuse de mesurer** au lieu d'inventer un seuil. Un plancher qu'on
ne sait pas lire ne protège rien.

*(2026-10-15, troisième passe — un second lecteur, et un garde qui ne tournait
pas. La phrase « le seuil n'a plus besoin de venir en premier » était vraie du
garde et **fausse de la commande** : `mesurer_couverture.py` prenait le premier
chiffre de la ligne, et sa docstring revendiquait ce rang. Écrire « **≤ 3** zones
encore sans test et **≥ 87 %** des instructions » dans la même cellule faisait
donc tomber le seuil tenu de 87 % à 3 %, la commande annonçant « OK : au-dessus du
seuil » — le garde, lui, ne voyait qu'une ligne changée. La commande lit
maintenant le nombre qu'annonce un comparateur, exige que ce soit un minimum
(« ≥ »), refuse une ligne qui en annonce deux, et **quatre critères neufs tombent
sur l'ancien lecteur**. Le second trou
était plus grave : `garde_plancher.py` **ne tournait pas du tout** sur ce dépôt —
aucun pas de `verifier.yml` ne l'appelait, seul le dépôt OBSIA le lançait chez
lui, sur lui. Le paragraphe ci-dessus décrivait donc une protection qui n'existait
que sur invocation manuelle. Un travail `plancher` de
`.github/workflows/verifier.yml` l'appelle désormais à chaque pull request, en
lisant la règle **à sa source** (dépôt public OBSIA, sans secret) : il est
**rouge** si la règle ne peut pas être lue, et c'est voulu, parce qu'un contrôle qui
se saute se lit comme un vert. La condition de la note plus haut est remplie — le
correctif de la PR n° 184 est sur `main` du dépôt OBSIA — donc « le garde qui
tourne ici » se lit désormais au sens propre. Deux demi-verrous restent, et le
workflow les écrit : sa propre définition est lue dans la tête de la PR, et la
règle est lue sur la `main` d'OBSIA, pas sur une base de ce dépôt.)*

*(2026-10-15, rectification du même jour, relevée par la relecture adverse. La
première version de la note ci-dessus — et la phrase du paragraphe « Rien n'est
donc à tenir dans la ligne » — disait que **les deux** lecteurs lisent le nombre
annoncé par un comparateur. C'est **faux du garde** : il apparie les lignes par
leur nombre de valeurs, et ne lit le sens que pour dire si un changement desserre
ou resserre. Troisième fois dans ce chantier qu'un texte allait plus loin que le
code, et un texte qui va plus loin que le code est la faute que ce document
traque. La phrase a été réécrite ci-dessus, la docstring du lecteur avec elle, et
la commande exige maintenant un `≥` — un « ≤ » n'y serait pas un plancher plus
bas, mais une autre règle, et rien ne le dit : elle refuse. Un quatrième critère
couvre ce cas.)*

*(2026-10-15, quatrième passe, relevée par la relecture adverse. La **seconde**
version de la phrase ci-dessus gardait une chute fausse : « aucun rang n'est
protégé, chez l'un ni chez l'autre » — la clause ne serait vraie que si le garde
appariait **par comparateur**, comme la commande ; il apparie **rang par rang**.
Mesuré de première main : en insérant un nombre avant le seuil **sans changer le
nombre de valeurs**, le garde rend `✗ [seuil-desserre] CONSTRAINTS.md → 87 → 12` — le 12, encore, est le nombre inséré, pas une
constante — alors que le seuil tenu n'a pas bougé, et rc=1. L'ordre compte donc pour le garde
— rang par rang — et pas pour la commande. L'écart joue aussi dans l'autre sens,
également mesuré : retourner le comparateur (`≥ 87 %` → `≤ 87 %`, chiffre et rang
intacts) laisse le garde **muet** là où la commande **refuse**. Les deux
conséquences pratiques sont écrites dans le paragraphe : le faux constat se
**conteste** — l'exception qu'il conseille ferait taire tous les `seuil-desserre`
de ce fichier — et c'est la commande, non le garde, qui tient le **sens**.
Quatrième fois dans ce chantier qu'un texte dépasse d'un cran ce que le code
fait, et la première fois que **deux relectures successives** corrigent la même
phrase.)*

Le seuil peut aussi être donné à la main (`--seuil 84`). Cette porte reste ouverte,
mais elle n'est **pas muette** : la commande imprime alors les **deux** chiffres dès
qu'ils diffèrent — « le tableau porte 87,0 % : celui-ci est 3,0 point(s) plus bas ».
C'est la seule baisse qui n'apparaîtrait dans aucun *diff*, le garde ne regardant
que les lignes du tableau : un écart tu serait un desserrement dont personne ne
parle.

## Ce qu'il ne faut pas faire pour « passer au vert »

Le garde attrape les gestes mécaniques. Ceux-ci, non : ils demandent un jugement,
et c'est la relecture qui les porte.

- Écrire le refus d'une écriture dans l'écran parce que c'est plus court, au lieu
  de le tenir côté serveur.
- Faire autoriser tout à un harnais pour que la démonstration passe — c'est
  précisément ce que l'outil remplacé faisait, et ce que le projet refuse.
- Faire porter à l'agent la décision d'écrire : il **propose**, l'interface
  n'exécute qu'après validation.
- Ajouter un paquet tiers pour s'épargner trente lignes, alors que le peu de
  dépendances est un choix écrit de la pile.
- Régénérer une capture d'aperçu sans relire la maquette qu'elle montre, ou
  décrire un contraste, une couverture ou un temps **de mémoire** au lieu de le
  mesurer.
- Déclarer une tranche finie alors que ses critères d'acceptation passent mais
  qu'un chiffre de ce tableau a reculé.

## Exceptions tracées

Une exception s'ajoute **ici, et seulement ici** ; sa forme est une ligne de
tableau, quatre colonnes dans cet ordre :

    | E<n> | règle | fichier | raison |

- **E** suivi d'un numéro : l'identifiant de l'exception, stable entre les revues.
- **règle** : le nom exact du constat visé (`seuil-desserre`, `test-supprime`…),
  ou `*` pour tous.
- **fichier** : un glob de chemin, comme dans `.plancherignore`, ou `*`.
- **raison** : pourquoi, et la date à laquelle l'exception se révise.

Le garde **annonce** chaque exception nouvelle en avertissement — visible dans le
journal et dans le résumé — et **n'échoue pas** pour autant. C'est voulu : une
exception est une décision assumée, pas une faute ; ce qui serait une faute, c'est
qu'elle passe inaperçue. Une phrase d'exception écrite hors de ce tableau ne
compte pas : le garde ne lit que le tableau, il ne devine pas une intention.

| Id | règle | fichier | raison |
| --- | --- | --- | --- |
| E1 | test-supprime | tests/test_decoupage.py | Le test de découpage était **temporaire par décision** : il ne vivait que le temps de la bascule de `app.js` (T0, PR #184), et le cadrage dit qu'il se retire ensuite. La tranche 2 du courrier le retire, avec sa fixture, dans la même PR et un commit à part ; la preuve durable du découpage est le test d'égalité `app.html` ↔ `SCRIPTS_DE_LA_PAGE` (`test_fichiers_sans_jeton.py`). Révision : à la prochaine revue du plancher. |
| E2 | test-supprime | tests/test_boucle_*.py | Retrait de la boucle d'équipe et du rappel d'équipe (O0, 2026-12-22, décision de l'utilisateur) : la fonction disparaît, ses tests avec elle ; ce qui restait de commun (délégation, statut des tours, coffre illisible, schéma imposé du fournisseur) est gardé dans `test_equipe_version_tour.py`, `test_statut_tours_equipe.py`, `test_coffre_illisible.py` et `test_registre_impose.py`. Révision : à la prochaine revue du plancher. |
| E3 | test-supprime | tests/test_equipe*.py | Retrait de la boucle d'équipe et du rappel d'équipe (O0, 2026-12-22, décision de l'utilisateur) : la fonction disparaît, ses tests avec elle ; ce qui restait de commun (délégation, statut des tours, coffre illisible, schéma imposé du fournisseur) est gardé dans `test_equipe_version_tour.py`, `test_statut_tours_equipe.py`, `test_coffre_illisible.py` et `test_registre_impose.py`. Révision : à la prochaine revue du plancher. |
| E4 | test-supprime | tests/test_registre_de_progression.py | Retrait de la boucle d'équipe et du rappel d'équipe (O0, 2026-12-22, décision de l'utilisateur) : la fonction disparaît, ses tests avec elle ; ce qui restait de commun (délégation, statut des tours, coffre illisible, schéma imposé du fournisseur) est gardé dans `test_equipe_version_tour.py`, `test_statut_tours_equipe.py`, `test_coffre_illisible.py` et `test_registre_impose.py`. Révision : à la prochaine revue du plancher. |
| E5 | test-supprime | tests/test_ligne_de_tour.py | Retrait de la boucle d'équipe et du rappel d'équipe (O0, 2026-12-22, décision de l'utilisateur) : la fonction disparaît, ses tests avec elle ; ce qui restait de commun (délégation, statut des tours, coffre illisible, schéma imposé du fournisseur) est gardé dans `test_equipe_version_tour.py`, `test_statut_tours_equipe.py`, `test_coffre_illisible.py` et `test_registre_impose.py`. Révision : à la prochaine revue du plancher. `commiter_ecriture`, seule partie gardée de `ligne_de_tour.py`, reste éprouvé par `test_harnais_ecrire.py` et `test_pieces_jointes.py`. |
| E6 | seuil-disparu | CONSTRAINTS.md | Retrait de la boucle d'équipe et du rappel d'équipe (O0, 2026-12-22, décision de l'utilisateur) : la fonction disparaît, ses tests avec elle ; ce qui restait de commun (délégation, statut des tours, coffre illisible, schéma imposé du fournisseur) est gardé dans `test_equipe_version_tour.py`, `test_statut_tours_equipe.py`, `test_coffre_illisible.py` et `test_registre_impose.py`. Révision : à la prochaine revue du plancher. Les lignes « Agent d'équipe » et « Nom d'agent porté » ne mesurent plus rien (plus de composition d'équipe à l'écran, plus d'attribut `data-agent`) ; « Coffre illisible » (première ligne) est remplacée par « Session lisible, coffre illisible », qui garde la même exigence sans l'équipe. |
| E7 | test-supprime | tests/test_sorties_assumees.py | Retrait du cran « sorties assumées » (P3, critère 22, décision de l'utilisateur du 2026-12-27) : la fonction disparaît, son test et sa page `sorties_assumees.mjs` avec elle. `test_trois_niveaux.py` garde l'exigence qui reste : le serveur refuse le mot, un cran en cours s'éteint, l'écran n'en parle plus. Révision : à la prochaine revue du plancher. |

*Aucune autre exception au 2026-12-28.*
