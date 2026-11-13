# Historique des relevés de couverture — OBSIA-UI

Le journal daté des relevés de la commande `tests/mesurer_couverture.py`,
déménagé de `CONSTRAINTS.md` (tranche 3, le 2026-11-13) sans qu'un chiffre ne
soit réécrit : ce fichier ne se lit pas pour connaître la règle — elle vit
dans `CONSTRAINTS.md`, avec le plancher tenu et le chiffre du jour.

---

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
facturation, vérification locale seule).\n
Puis **92,5 %** (6620/7158) le 2026-11-13, à la tranche 3 « sortir
l'historique des relevés de couverture de `CONSTRAINTS.md` » : aucun code
de `obsia_ui/` n'est touché — la tranche déménage son propre journal —
et la mesure le confirme sur les 134 suites du workflow, vertes, la garde
propre. C'est depuis cette tranche que ce paragraphe s'écrit ici : le
chiffre du jour, lui, reste dans `CONSTRAINTS.md`.
