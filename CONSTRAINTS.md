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

*Et le dénominateur ne dépend pas de la version de Python — c'est mesuré, plus
supposé.* Le même arbre donne le **même** rapport sous 3.14 et sous le 3.11 de la
CI : **732/824** (88,8 %) dans les deux cas. Le contrôle refait sur l'arbre de
`f332c4f` donne `658/745` sous les deux interpréteurs également. J'ai d'abord lu
un écart de **5 instructions** (777 contre 782) comme un effet de version : il
venait d'un **changement de code** entre les deux relevés — un arbre ancien
mesuré après un arbre neuf, pas deux versions du même arbre. Le chiffre surveillé
reste un **plancher** et non une valeur, mais la raison n'est pas la version.
*(Cette phrase a elle-même servi sept fois : le relevé qui la porte doit être
refait à chaque commit qui touche `obsia_ui/`, pas recopié — 88,6 %, puis
88,8 %, puis 88,7 % en une heure, puis **88,8 %** après la fusion de `main` dans
la branche, puis **88,9 %** après le critère qui a fait dire au délai de la
poignée de main où regarder, puis **88,8 %** encore quand ce critère a été
réécrit sans son `try` et que le code a **rétréci** de deux instructions — la
baisse du rapport n'est pas une régression, c'est le dénominateur qui est plus
court. Six relevés, un seul jour, un seul projet. Puis **89,2 %** à la phase 6
(807/905), en remplaçant le chemin d'écriture de l'interface — `actions.py`
supprimé, la vérification des zones déplacée sur la demande de permission — par
la demande d'agir d'un agent : le code retiré et le code ajouté ne se
compensent pas, et c'est le dénominateur **du jour** qui compte, pas celui
d'hier. Puis **89,1 %** (811/910) après la relecture du contradicteur : préférer
explicitement `allow_once` ajoute du code, retirer le code mort de
`resoudre_chemin_ecriture` en retire, et le dénominateur **du jour** monte
pourtant de cinq — le compte se refait, il ne se recopie pas. Puis **89,6 %**
(884/987) à la phase 7, le 2026-10-16 : le module des chantiers entre, la route qui
les sert aussi, et la suite de la phase les exécute — le rapport monte alors que le
code ajouté est loin d'être mince, parce que c'est le dénominateur **du jour** qui
compte, et que la phase a écrit ses tests avant son code. Puis **89,7 %**
(955/1065) à la phase 8, le même jour : le module des équipes entre, la route qui
les sert aussi, la session qui les porte gagne deux champs, et la suite de la
phase — écrite avant le code, elle aussi — vient exécuter le tout. Puis **89,8 %**
(965/1075) après la relecture du contradicteur : le rappel d'une équipe vérifie
désormais ses agents, le tour d'une session vérifie le sien, et les deux
vérifications ont leur test — du code ajouté, du code exécuté, et un rapport qui
monte encore une fois. Puis **89,9 %** (976/1086) le même jour, sur la décision de
l'humain qui suit la relecture : un nom d'équipe porté par deux fichiers ne se
rappelle plus (il se refuse, en nommant les fichiers), et la règle a son test —
« deux fichiers au même nom », « le refus nomme les deux fichiers », « le doublon
retiré, le même nom se rappelle de nouveau ». Encore du code ajouté, encore du
code exécuté. Puis **89,9 %** (976/1086) **encore**, après la tranche « un refus du
serveur se dit à l'écran », le même jour : elle ne touche que la **page**
(`obsia_ui/static/app.html`), et cette mesure ne compte pas le JavaScript — le
rapport ne bouge donc **pas**, et ce n'est pas une baisse, c'est le même
dénominateur. C'est dit ici plutôt que passé sous silence : ce que la tranche
ajoute est ailleurs, dans un test qui **exécute** la page — précisément là où le
compteur d'instructions est aveugle. Puis **90,0 %** (992/1102) le même jour, à la
phase 9 : la présence des agents est du **code** neuf, réellement exécuté par la
suite de la phase — le rapport monte, et le dénominateur grandit avec lui, sans
qu'aucun test n'ait été écrit « pour la couverture ». Même règle, même geste : le
compte se refait à chaque commit qui touche `obsia_ui/`. Puis **90,1 %**
(993/1102) le même jour, en corrigeant les deux défauts qu'a relevés la relecture
de la phase 9 : le nom d'agent qui sortait de son attribut, et le fichier d'agent
illisible qui faisait tomber la réponse. Le dénominateur ne bouge pas — c'est un
`except` qui s'élargit et un appel qui change de fonction, pas un module qui
entre — et l'instruction gagnée est celle que les deux tests neufs, écrits avant
le correctif, viennent exécuter. Puis **90,1 %** (1045/1160) le même jour encore,
en fermant le même défaut **là où il restait** : `_demarrer_tour`, la liste des
agents, et la lecture d'une session quand le dossier des agents a disparu. Le
dénominateur grandit de 58 instructions — un type d'erreur nommé
(`vault.FicheIllisible`, qui porte le **nom du fichier fautif**), le filet
d'erreur de `do_GET` / `do_POST`, et les rattrapages par site — et le numérateur
de 52 : la suite neuve (`tests/test_coffre_illisible.py`, 51 vérifications)
exécute chaque ligne des deux, y compris le filet lui-même, éprouvé par une panne
**injectée**. Le rapport ne bouge pas d'un dixième, et ce n'est pas un hasard : le
code ajouté l'est en chemins d'erreur, que seul un test qui **provoque** la panne
exécute. Puis **90,1 %** (1045/1160) **encore**, le même jour, à la phase 10 : seul
le **document servi** change (`obsia_ui/static/app.html` — un `<input>` devenu
`<textarea>`, une phrase d'aide, deux lignes de style), et cette mesure ne compte
pas le JavaScript — le rapport ne bouge donc pas, et ce n'est pas une baisse, c'est
le même dénominateur. Ce que la tranche ajoute, elle, est ailleurs : dans une suite
qui **exécute** la page et parle à un vrai serveur, précisément là où le compteur
d'instructions est aveugle. C'est dit ici plutôt que passé sous silence. Puis
**92,5 %** (6278/6787) le 2026-11-11, à la tranche 2 du courrier : le module neuf
(`obsia_ui/courrier.py`, 152 instructions) entre au dénominateur à **95,4 %**
exécuté, la carte et la route sont éprouvées de bout en bout, et le ratio reste
au-dessus du seuil de 87 % — mais **ce relevé ne se compare pas** aux précédents :
le dénominateur du jour est 6787, celui du relevé de la phase 10 était 1160, et
c'est le **script de mesure** qui a changé entre les deux (phases 14 et suivantes),
pas le code mesuré. Ce qui se compare est ce qui est mesuré le même jour, avec la
même commande. Ce chiffre n'existait d'ailleurs pas avant ce jour : deux suites
`unittest` lisaient `--traceur` dans leurs arguments et sortaient en 2, et le
script refusait alors de rendre le moindre chiffre — la mesure a été réparée dans
son propre commit, sinon le plancher de tout le dépôt devenait invérifiable.)
Puis **92,5 %** (6302/6814) le 2026-11-12, à la clôture des blocs de code :
`obsia_ui/courrier.py` gagne vingt-sept instructions (169/179, **94,4 %** exécuté)
en lisant le bloc ligne par ligne au lieu d'une expression paresseuse, et en
refusant la clôture ambiguë ; le ratio ne bouge pas, le seuil de 87 % reste tenu,
et le refus est éprouvé **aux deux bouts** — la carte et l'écrivain.
Puis **92,6 %** (6482/7001) le 2026-11-12, à la réception du courrier (T3a) :
`obsia_ui/courrier.py` passe à 319/336 instructions (**94,9 %** exécuté) — la
lecture de la boîte, le filtre, le budget, le texte borné et la marque `lu:` sont
éprouvés sur une **vraie** boîte de test, fichier par fichier, y compris la
marque qui ne touche que ses lignes et l'idempotence ; le tour neuf, lui, est
mesuré par `tests/test_reveil_courrier.py` qui exerce la **vraie** décision avec
un vrai `MagasinDeSessions` (éteint par défaut, allumé, plafond partagé, tour en
vol, boîte illisible) et par le harnais de page pour l'étiquette « Courrier
reçu » ; la couverture n'y compte pas le JavaScript, c'est dit ici.
Puis **92,5 %** (6495/7018) le 2026-11-12, à la révision de la marque :
`obsia_ui/courrier.py` gagne dix-sept instructions (334/353, **94,6 %**
exécuté) pour porter l'identifiant **complet** dans `lu:` et écrire la marque
de façon **atomique** ; les deux comportements neufs sont éprouvés des deux
côtés — deux conversations de même suffixe reçoivent chacune le message, et
une boîte en lecture seule laisse le fichier d'origine intact, sans marque et
sans temporaire.
Puis **92,5 %** (6603/7135) le 2026-11-12, au traitement du courrier (T3b) :
`obsia_ui/courrier.py` passe à 396/423 instructions (**93,6 %** exécuté) en
gagnant `traiter` et ses huit refus, et la garde des secrets partagée
(`obsia_ui/garde_des_secrets.py`, 9 instructions, 8 exécutées — la dernière est
la branche défensive d'un texte qui n'est pas une chaîne, qu'aucun appel ne
produit). Les chemins d'échec sont éprouvés **un par un** — boîte, aperçus,
archive et journal rendus non inscriptibles, chacun avec son code et l'état du
coffre attendu — et la route par son `FauxServeur`, sans réseau : liste blanche
du tour, `non_injecte`, `sans_tour`, 404, `deja_traite`.
Puis **92,5 %** (6608/7146) le 2026-11-12, à la tranche 1 « ne plus relire
toute la session à chaque morceau » : le morceau du direct s'ajoute **en page**
(`obsia_ui/static/` — le compteur d'instructions n'y voit rien, c'est dit ici,
et la preuve vit dans une suite qui **exécute** la page : un tour de quatre
morceaux passe de **5 à 1** lectures et de **1290 à 239 octets** échangés) ;
`obsia_ui/gestionnaire/socle.py` gagne les trois refus du corps JSON
(152/160, **95,0 %** exécuté — longueur illisible, plafond refusé **avant
lecture**, JSON qui n'est pas un objet, chacun éprouvé contre un serveur vrai,
avec l'objet normal qui crée toujours sa conversation) ; et l'import de `segno`
descend dans la seule route qui s'en sert — le serveur démarre sans lui,
éprouvé (503 en le nommant sur `/appairage`), un saut **conditionnel** au sens
des règles ci-dessous.
Puis **92,5 %** (6608/7146) le 2026-11-13, à la tranche 1bis « refermer la
course des deux GET /disposition » : le correctif vit entièrement **en page**
(`obsia_ui/static/` — le compteur d'instructions n'y voit rien), le total ne
bouge donc pas, et la mesure est **relancée** sur l'arbre rebasé sur `b91029a`
(les 132 suites du workflow, vertes, et la garde propre — CI GitHub
indisponible ce jour : facturation, vérification locale seule). Un détail
d'arbre pour cette mesure : `tests/test_reveil_courrier.py` passait rouge depuis
minuit sur tout arbre — la marque du courrier se construit sur `now()` et la
comparaison y était dure contre le jour vivant ; le correctif (PR #192,
l'horloge injectée et figée **dans le test**) était appliqué à l'arbre de
travail **non livré** pendant la mesure — il ne touche pas `obsia_ui/`, le
compteur n'en dépend pas.
Puis **92,5 %** (6622/7158) le 2026-11-13, à la tranche 2 « ETag et 304 sur
les statiques » : `obsia_ui/gestionnaire/socle.py` gagne l'ETag (sha1 du
contenu) et la branche 304 de revalidation — **164/172** instructions
(**95,3 %** exécuté), chaque critère éprouvé contre un serveur vrai
(premier chargement porteur d'un ETag, `If-None-Match` exact rend 304 sans
corps y compris dans une liste, inconnu ou mal formé rend le fichier,
fichier modifié change d'ETag et repart en 200, deux fichiers n'en partagent
jamais un). Mesurée sur l'arbre **rebasé sur `main`** (les 133 suites
du workflow, vertes, et la garde propre — CI GitHub indisponible ce jour :
facturation, vérification locale seule).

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
`node` : `tests/test_refus_http.py`, `tests/test_equipe_au_travail.py` et
`tests/test_saisie_et_copie.py` exécutent la page réellement servie — pour voir
ce qu'elle fait après un refus du serveur, ce qu'elle dit à côté de quel agent, et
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
| Agent d'équipe | **0 agent sans état** : chaque agent d'une équipe rappelée est nommé avec son état, et sa présence est **relue du coffre à chaque appel** — jamais recopiée de la session | `python3 tests/test_equipe_au_travail.py` (serveur **et** page servie) | chaque poussée |
| Nom d'agent porté | **0 nom qui sorte de son attribut** : le nom d'un agent part dans `data-agent`, un attribut, où `echapper` ne suffit pas — un guillemet non échappé refermerait l'attribut et ferait du reste du nom du balisage, donc un gestionnaire d'évènement exécutable dans une page qui porte son jeton | `python3 tests/test_equipe_au_travail.py` (exécute la page servie, avec un nom à guillemet) | chaque poussée |
| Coffre illisible | **0 réponse perdue** : un fichier d'agent mal formé — même **hors** de l'équipe de la session — ne coupe ni `GET /sessions/<id>` ni le flux ; l'agent est dit « manquant » au lieu de laisser la connexion tomber sans réponse | `python3 tests/test_equipe_au_travail.py` | chaque poussée |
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

*Aucune autre exception au 2026-11-11.*
