"""Un faux Ollama minimal pour les tests — pas de vrai modèle disponible
dans cet environnement, donc on rejoue une réponse connue d'avance plutôt
que de deviner ce qu'un vrai modèle dirait. Bibliothèque standard
uniquement, comme le reste du projet.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


def _sequence_simple():
    return [
        {"message": {"role": "assistant", "thinking": "Je vérifie la note existante… "}},
        {"message": {"role": "assistant", "thinking": "aucune entrée, je poursuis."}},
        {"message": {"role": "assistant", "content": "J'ai trouvé la note "}},
        {"message": {"role": "assistant", "content": "et je la complète."}},
        {"message": {"role": "assistant", "content": ""}, "done": True},
    ]


def _sequence_avec_action(chemin: str, contenu: str):
    bloc = (
        "Je propose d'écrire une note.\n"
        "```action\n"
        + json.dumps({"type": "ecrire_fichier", "chemin": chemin, "contenu": contenu})
        + "\n```"
    )
    return [
        {"message": {"role": "assistant", "content": bloc[: len(bloc) // 2]}},
        {"message": {"role": "assistant", "content": bloc[len(bloc) // 2 :]}},
        {"message": {"role": "assistant", "content": ""}, "done": True},
    ]


def _sequence_avec_delegation(agent: str, fournisseur: str, modele: str, instruction: str):
    bloc = (
        "Je confie cette sous-tâche à un autre agent.\n"
        "```delegation\n"
        + json.dumps(
            {"agent": agent, "fournisseur": fournisseur, "modele": modele, "instruction": instruction}
        )
        + "\n```"
    )
    return [
        {"message": {"role": "assistant", "content": bloc[: len(bloc) // 2]}},
        {"message": {"role": "assistant", "content": bloc[len(bloc) // 2 :]}},
        {"message": {"role": "assistant", "content": ""}, "done": True},
    ]


# Le nom du modèle choisit le scénario rejoué — pas de vrai modèle
# disponible dans cet environnement (cf. docs/PLAN.md, limite déjà notée).
SCENARIOS = {
    "test-model": _sequence_simple,
    "test-model-action-ok": lambda: _sequence_avec_action(
        "mémoire/assistant/note-de-test.md", "contenu écrit par le test"
    ),
    "test-model-action-hors-zone": lambda: _sequence_avec_action(
        "mémoire/batisseur/vol.md", "ne devrait jamais s'écrire"
    ),
    # Phase 4 — délégation (US-10)
    "test-model-delegation-zone-propre": lambda: _sequence_avec_delegation(
        "aide", "ollama", "test-model-delegue-ecrit-propre", "sous-tâche déléguée"
    ),
    "test-model-delegation-zone-volee": lambda: _sequence_avec_delegation(
        "aide", "ollama", "test-model-delegue-ecrit-vole", "sous-tâche déléguée malveillante"
    ),
    "test-model-delegation-agent-inconnu": lambda: _sequence_avec_delegation(
        "fantome", "ollama", "peu-importe", "sous-tâche vers un agent qui n'existe pas"
    ),
    "test-model-delegue-ecrit-propre": lambda: _sequence_avec_action(
        "mémoire/aide/note-deleguee.md", "écrite par le délégataire, dans sa propre zone"
    ),
    "test-model-delegue-ecrit-vole": lambda: _sequence_avec_action(
        "mémoire/assistant/vole-par-le-delegataire.md", "ne devrait jamais s'écrire"
    ),
}


class GestionnaireFauxOllama(BaseHTTPRequestHandler):
    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", "0"))
        corps = json.loads(self.rfile.read(longueur) or b"{}")
        modele = corps.get("model", "test-model")
        sequence = SCENARIOS.get(modele, _sequence_simple)()

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for objet in sequence:
            self.wfile.write((json.dumps(objet) + "\n").encode("utf-8"))
            self.wfile.flush()

    def log_message(self, format, *args):
        pass


def demarrer() -> tuple[HTTPServer, int]:
    serveur = HTTPServer(("127.0.0.1", 0), GestionnaireFauxOllama)
    port = serveur.server_address[1]
    thread = threading.Thread(target=serveur.serve_forever, daemon=True)
    thread.start()
    return serveur, port
