<!--
Modèle de PR, aligné sur le §5 de IA/skills/livraison-git.md (coffre OBSIA) :
un changement se soumet par PR, et la relecture adverse le précède.

Les sections se remplissent, puis s'effacent quand elles n'ont plus rien à dire :
une section vidée n'est pas une section ratée.

La case de relecture est un signal **pour l'humain qui fusionne**. Ce dépôt n'a
pas de contrôle automatique qui la lit (contrairement au dépôt de l'agent
OBSIA) : la laisser vide tant que la relecture n'a pas eu lieu est une
convention, pas un verrou — la fusion reste possible et reste humaine.
-->

## Demande

<!-- Ce qui était demandé, en une ou deux phrases, dans les mots de qui l'a demandé. -->

## Ce que ça change

<!-- Une à trois puces, tournées vers le pourquoi plutôt que vers le comment. -->

## Comment le vérifier

<!-- Les étapes exactes qui rejouent le comportement, ou ce qui a été lancé et
     ce qui est vert. Pour ce dépôt :

     python3 -m py_compile obsia_ui/*.py obsia_ui/providers/*.py
     python3 tests/test_tranche_1a.py
     python3 tests/test_tranche_1b.py
     python3 tests/test_tranche_1c.py
     python3 tests/test_phase2_fournisseur_openai.py
     python3 tests/test_phase3_fil_des_tours.py
     python3 tests/test_phase4_delegation.py
     python3 tests/test_phase5_agents_cli.py
     python3 tests/test_phase7_chantiers.py
     python3 tests/test_phase8_equipes.py
     python3 tests/test_coffre_illisible.py   # parle au serveur en direct, sans écran
     python3 tests/test_refus_http.py         # demande `node` (exécute la page servie)
     python3 tests/test_phase9_equipe_au_travail.py  # demande `node` aussi (même harnais)
     python3 tests/test_phase10_saisie_copie.py      # `node`, et un vrai serveur en direct
     python3 tests/test_plancher_couverture.py
     python3 tests/mesurer_couverture.py     # fin de tranche : seuil de CONSTRAINTS.md

     `pip install -r requirements.txt` requis avant (une seule dépendance). -->

## Relecture

Relecture : <!-- lien vers la relecture adverse, ou résumé de ses constats -->

- [ ] Relu par le contradicteur
