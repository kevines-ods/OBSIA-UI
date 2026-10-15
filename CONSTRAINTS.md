# Plancher de qualité — OBSIA-UI

Ce que ce projet tient **en permanence**, et à quoi on le mesure. Écrit le
**2026-10-15**, à la porte `plancher-qualite`, avant la première tranche du plan
en cours. Il couvre `obsia_link/` (le serveur, son paquet et ses fournisseurs) et
`tests/`.

Un plancher qui ne tourne pas n'existe pas : chaque chiffre ci-dessous a un
contrôle qui le mesure, et les règles d'un *diff* sont tenues par le garde
`garde_plancher.py` du dépôt OBSIA
(`OBSIA/IA/skills/plancher-qualite/scripts/garde_plancher.py`, dans le coffre),
lancé à la relecture de la branche. **On ne baisse pas un chiffre pour passer au
vert** : on corrige le code, ou on écrit l'exception ici, avec sa raison et son
échéance.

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
  voit : c'est une décision, elle se dit.
- **Le droit d'écrire se vérifie au serveur, jamais à l'écran.** Le refus d'une
  action ne dépend ni de l'agent, ni de ce que l'interface a bien voulu montrer.
  C'est la leçon du projet AIo, et elle vaut pour toute tranche qui touche à
  l'écriture.

Les sauts **conditionnels** portant sur l'environnement (le système d'exploitation,
la présence de `segno`) ne sont pas des allègements : ils contournent une absence,
pas un échec. Ce qui est interdit, c'est d'en ajouter un pour éviter d'affronter
un échec.

## Tenu avec des chiffres

| Dimension | Règle | Vérifié par | Quand |
| --- | --- | --- | --- |
| Compilation | **0 erreur** | `python3 -m py_compile obsia_link/*.py obsia_link/providers/*.py` | chaque poussée |
| Suite de tests | **0 échec** sur toute la suite | les `python3 tests/test_*.py` du `README.md`, et la CI | chaque poussée |
| Couverture | **≥ 80 %** des instructions — le plancher monte, il ne descend pas | `python3 tests/mesurer_couverture.py` | fin de tranche |
| Zones d'écriture | **0 écriture hors zone**, refusée **côté serveur** | la suite de tests, par le script du refus d'écriture | chaque poussée |
| Dépendances | **≤ 1** paquet tiers hors bibliothèque standard | `requirements.txt`, lu en revue | chaque revue |

État mesuré le **2026-10-15**, avant la première tranche : compilation propre, la
suite passe, couverture des instructions de `obsia_link/` **87,5 %**. Le refus
d'écrire hors zone est tenu par un script de la suite — il s'exécute pour de bon,
il ne se contente pas d'exister.

Ces chiffres ne sont pas des objectifs à atteindre : c'est ce qui existe, et on ne
le laisse pas descendre.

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

*Aucune exception au 2026-10-15.*
