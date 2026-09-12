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

Les quatre phases du plan sont complètes (voir [`docs/PLAN.md`](docs/PLAN.md)) : plusieurs sessions actives en parallèle, listées et sélectionnables (US-11) ; l'agent choisi parmi ceux du coffre (US-5) ; **deux fournisseurs au choix** — Ollama local ou toute API compatible OpenAI (OpenAI, OpenRouter, un serveur llama.cpp/vLLM…) — raisonnement replié séparé de la réponse quand le fournisseur le donne ; une action proposée (`\`\`\`action` dans la réponse) vérifiée **côté serveur** contre les zones du §2, jamais écrite sans validation explicite ; appairage du téléphone par QR code ; état vide et messages d'erreur explicites, y compris un fournisseur mal configuré (clé absente) détecté avant toute tentative de connexion ; **le fil complet des tours d'une session longue** (US-9), chacun avec son propre repli de raisonnement et sa propre action, sans interférence entre eux ; **la délégation entre agents du coffre, sur des modèles différents** (US-10) — un agent confie une sous-tâche à un autre agent déjà déclaré dans `IA/agents/` (`\`\`\`delegation` dans la réponse), qui apparaît comme un tour distinct dans la même session, attribué au délégataire, et qui n'écrit jamais que dans sa propre zone du §2, jamais celle de l'agent qui délègue. Interface fonctionnelle selon `docs/DESIGN.md` (`obsia_link/static/app.html`, sobre, sombre, polices auto-hébergées). Le cadrage complet est dans [`docs/CADRAGE.md`](docs/CADRAGE.md), la stack dans [`docs/STACK.md`](docs/STACK.md).

## Vérifier

```bash
python3 -m py_compile obsia_link/*.py obsia_link/providers/*.py
python3 tests/test_tranche_1a.py
python3 tests/test_tranche_1b.py
python3 tests/test_tranche_1c.py
python3 tests/test_phase2_fournisseur_openai.py
python3 tests/test_phase3_fil_des_tours.py
python3 tests/test_phase4_delegation.py
```

`pip install -r requirements.txt` requis avant (une seule dépendance, `segno`, voir `docs/STACK.md`) — le reste n'utilise que la bibliothèque standard. Les scripts simulent Ollama et l'API compatible OpenAI eux-mêmes (`tests/fake_ollama.py`, `tests/fake_openai.py`), aucun modèle réel n'est requis pour vérifier.

## Licence

AGPL-3.0-or-later — texte complet dans [`LICENSE`](LICENSE).
