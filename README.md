# obsia-link

Un harness léger pour piloter les agents du coffre [OBSIA](https://github.com/kevines-ods/OBSIA) — modèles locaux (Ollama) et fournisseurs API — suivi et pilotable à distance depuis n'importe quel appareil, sans dépendre de Claude Code.

## Lancer

```bash
cp .env.example .env      # puis remplir OBSIA_LINK_TOKEN, OBSIA_VAULT_PATH, OBSIA_LINK_PUBLIC_HOST
pip install -r requirements.txt     # une seule dépendance : segno, pour le QR (docs/STACK.md)
python3 -m obsia_link
```

Ouvrir `http://127.0.0.1:8080/?token=<le jeton de .env>`. Depuis le téléphone : bouton **Appairer** dans l'interface, ou directement `GET /appairage` (jeton requis) pour l'URL et le QR.

## État actuel

Phase 1 complète (voir [`docs/PLAN.md`](docs/PLAN.md)) : plusieurs sessions actives en parallèle, listées et sélectionnables (US-11) ; l'agent choisi parmi ceux du coffre (US-5) ; un fournisseur Ollama, raisonnement replié séparé de la réponse ; une action proposée (`\`\`\`action` dans la réponse) vérifiée **côté serveur** contre les zones du §2, jamais écrite sans validation explicite ; appairage du téléphone par QR code ; état vide et messages d'erreur explicites. Interface fonctionnelle selon `docs/DESIGN.md` (`obsia_link/static/app.html`, sobre, sombre, polices auto-hébergées). Pas encore : second fournisseur (Phase 2), fil des tours précédents (Phase 3), délégation entre agents (Phase 4). Le cadrage complet est dans [`docs/CADRAGE.md`](docs/CADRAGE.md), la stack dans [`docs/STACK.md`](docs/STACK.md).

## Vérifier

```bash
python3 -m py_compile obsia_link/*.py obsia_link/providers/*.py
python3 tests/test_tranche_1a.py
python3 tests/test_tranche_1b.py
python3 tests/test_tranche_1c.py
```

`pip install -r requirements.txt` requis avant (une seule dépendance, `segno`, voir `docs/STACK.md`) — le reste n'utilise que la bibliothèque standard. Les scripts simulent Ollama eux-mêmes (`tests/fake_ollama.py`), aucun modèle réel n'est requis pour vérifier.

## Licence

AGPL-3.0-or-later — texte complet dans [`LICENSE`](LICENSE).
