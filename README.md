# OBSIA-UI

L'interface qui **connaît le coffre OBSIA**. Elle lit les projets, les chantiers, les agents et les compétences là où ils sont décrits, et sert à mener un chantier de bout en bout — sans rien réexpliquer à un outil généraliste.

> Le code vit dans le paquet `obsia_link` : c'est le même projet sous son nom d'origine, resté dans le dépôt.

## Ce qu'elle est

- **À l'ouverture**, elle remet sur le chantier en cours, ou présente les chantiers en cours. Aucun dossier de travail à désigner, aucun contexte à recharger.
- **Pendant le travail**, elle reconnaît le projet et le chantier et charge l'agent qui convient ; elle ne redéfinit jamais ce que le coffre décrit déjà — elle l'affiche et le pilote.
- **Ses équipes** : les agents associés, le modèle de chacun, leur rôle, leur ordre et le chantier visé sont enregistrés une fois et rappelés d'un geste. Ils vivent dans le coffre, sous forme de fichiers relisibles et corrigeables à la main.
- **Une session longue** se suit échange par échange, dans l'ordre, le raisonnement séparé de la réponse ; une action proposée par un agent attend une décision explicite — elle n'expire jamais d'elle-même.
- **Rien de lourd** : ni compte, ni service en ligne, ni base de données. Elle rejoint OBSIA et le coffre là où ils tournent, à travers le réseau privé — jamais l'Internet public.
- **Rien n'est retenu en propre** : sans elle, le coffre reste complet et lisible à la main.

## Les documents qui font autorité

| Document | Ce qu'il fixe |
| --- | --- |
| [`docs/CADRAGE.md`](docs/CADRAGE.md) | Le problème, les utilisateurs visés, les user stories, les critères de succès, le hors périmètre |
| [`docs/STACK.md`](docs/STACK.md) | La pile retenue, et pourquoi — la décision ne se rejoue pas à chaque tranche |
| [`docs/DESIGN.md`](docs/DESIGN.md) | La direction visuelle (aperçu ouvrable : `docs/design-preview.html`) |
| [`docs/PLAN.md`](docs/PLAN.md) | Les phases de livraison, en tranches verticales |
| [`CONSTRAINTS.md`](CONSTRAINTS.md) | Le plancher de qualité : ce qui se refuse à chaque changement, et les chiffres tenus |

## Lancer

```bash
cp .env.example .env      # puis remplir OBSIA_LINK_TOKEN, OBSIA_VAULT_PATH, OBSIA_LINK_PUBLIC_HOST
pip install -r requirements.txt     # une seule dépendance : segno, pour le QR (docs/STACK.md)
python3 -m obsia_link
```

Ouvrir `http://127.0.0.1:8080/?token=<le jeton de .env>`. Depuis le téléphone : bouton **Appairer** dans l'interface, ou directement `GET /appairage` (jeton requis) pour l'URL et le QR.

## Vérifier

```bash
python3 -m py_compile obsia_link/*.py obsia_link/providers/*.py
python3 tests/test_tranche_1a.py
python3 tests/test_tranche_1b.py
python3 tests/test_tranche_1c.py
python3 tests/test_phase2_fournisseur_openai.py
python3 tests/test_phase3_fil_des_tours.py
python3 tests/test_phase4_delegation.py
python3 tests/test_plancher_couverture.py
python3 tests/mesurer_couverture.py     # couverture des tests, seuil de CONSTRAINTS.md
```

`pip install -r requirements.txt` requis avant (une seule dépendance, `segno`, voir `docs/STACK.md`) — le reste n'utilise que la bibliothèque standard. Les scripts simulent Ollama et l'API compatible OpenAI eux-mêmes (`tests/fake_ollama.py`, `tests/fake_openai.py`) : aucun modèle réel n'est requis pour vérifier.

Les sept premiers font partie du **plancher de qualité** ([`CONSTRAINTS.md`](CONSTRAINTS.md)) : ils doivent passer à chaque poussée, et les sept tournent en CI. `test_plancher_couverture.py` éprouve la commande de couverture **elle-même** — sur un dépôt jetable, elle doit refuser une suite rouge, accepter une suite verte et refuser un seuil non tenu.

Le dernier mesure la couverture — **87,5 % des instructions** de `obsia_link/` au 2026-10-15, **plancher à 87 %** (le dernier relevé, pas un objectif) — et sort en erreur sous le seuil **ou** si la suite est rouge. Coûts mesurés le 2026-10-15 sur la VM `ia` : compilation ≈ 0,1 s, les sept scripts ≈ 14 s, la couverture ≈ 15 s.

## État

La première version est fonctionnelle et couverte par les tests ci-dessus : plusieurs sessions actives en parallèle ; l'agent choisi parmi ceux du coffre ; deux fournisseurs au choix — Ollama local, ou toute API compatible OpenAI (OpenAI, OpenRouter, un serveur llama.cpp/vLLM…) — avec le raisonnement replié à part quand le fournisseur le donne ; une action proposée vérifiée **côté serveur** contre les zones autorisées du contrat du coffre, jamais écrite sans validation explicite ; l'appairage du téléphone par QR code ; le fil complet des tours d'une session longue ; la délégation entre agents du coffre, sur des modèles différents.

L'interface visible est `obsia_link/static/app.html` (sobre, sombre, polices auto-hébergées), conforme à `docs/DESIGN.md`.

**La suite** — les quatre phases de `docs/PLAN.md` correspondent au cadrage d'origine. Le cadrage a été refait depuis, à partir de la vision du projet ; les prochaines tranches partent de `docs/CADRAGE.md` tel qu'il est aujourd'hui, pas de ces phases.

## Licence

AGPL-3.0-or-later — texte complet dans [`LICENSE`](LICENSE).
