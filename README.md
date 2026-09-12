# obsia-link

Un harness léger pour piloter les agents du coffre [OBSIA](https://github.com/kevines-ods/OBSIA) — modèles locaux (Ollama) et fournisseurs API — suivi et pilotable à distance depuis n'importe quel appareil, sans dépendre de Claude Code.

## Lancer

```bash
cp .env.example .env      # puis remplir OBSIA_LINK_TOKEN et OBSIA_VAULT_PATH
python3 -m obsia_link
```

Ouvrir `http://127.0.0.1:8080/?token=<le jeton de .env>` (ou l'en-tête `Authorization: Bearer <jeton>`).

## État actuel

Squelette seulement — voir [`docs/PLAN.md`](docs/PLAN.md). Rien de fonctionnel avant la Phase 1 : ni session, ni agent, ni fournisseur. Le cadrage complet est dans [`docs/CADRAGE.md`](docs/CADRAGE.md), la stack dans [`docs/STACK.md`](docs/STACK.md), le design dans [`docs/DESIGN.md`](docs/DESIGN.md).

## Vérifier

```bash
python3 -m py_compile obsia_link/__init__.py obsia_link/__main__.py
```

Aucune dépendance externe (bibliothèque standard uniquement, voir `docs/STACK.md`) : cette commande n'exige rien d'installé au préalable.

## Licence

AGPL-3.0-or-later — texte complet dans [`LICENSE`](LICENSE).
