# obsia-link

Un harness léger pour piloter les agents du coffre [OBSIA](https://github.com/kevines-ods/OBSIA) — modèles locaux (Ollama) et fournisseurs API — suivi et pilotable à distance depuis n'importe quel appareil, sans dépendre de Claude Code.

## Lancer

```bash
cp .env.example .env      # puis remplir OBSIA_LINK_TOKEN et OBSIA_VAULT_PATH
python3 -m obsia_link
```

Ouvrir `http://127.0.0.1:8080/?token=<le jeton de .env>` (ou l'en-tête `Authorization: Bearer <jeton>`).

## État actuel

Tranches 1a et 1b de la Phase 1 (voir [`docs/PLAN.md`](docs/PLAN.md)) : une session, l'agent `assistant`, un fournisseur Ollama, l'état (raisonnement séparé de la réponse) suivi en direct par plusieurs appareils à la fois, persistant après un redémarrage du service — et une action proposée par l'agent (`\`\`\`action` dans sa réponse) vérifiée **côté serveur** contre les zones du §2 (`brouillon/`, `mémoire/<agent>/`), en attente jusqu'à validation explicite, jamais écrite d'office. Pas encore : sélecteur multi-sessions ni appairage QR (tranche 1c), second fournisseur (Phase 2), interface stylée (`docs/DESIGN.md` arrive avec 1c). Le cadrage complet est dans [`docs/CADRAGE.md`](docs/CADRAGE.md), la stack dans [`docs/STACK.md`](docs/STACK.md).

## Vérifier

```bash
python3 -m py_compile obsia_link/*.py obsia_link/providers/*.py
python3 tests/test_tranche_1a.py
python3 tests/test_tranche_1b.py
```

Aucune dépendance externe (bibliothèque standard uniquement, voir `docs/STACK.md`) : ces commandes n'exigent rien d'installé au préalable — les scripts simulent Ollama eux-mêmes (`tests/fake_ollama.py`), aucun modèle réel n'est requis pour vérifier.

## Licence

AGPL-3.0-or-later — texte complet dans [`LICENSE`](LICENSE).
