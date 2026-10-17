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
#
# Les scénarios « ```action » ont disparu avec la phase 6 : ce bloc n'existe
# plus, et un faux modèle qui le produirait ne rejouerait plus rien de réel.
# Écrire, désormais, c'est **demander** — ce que fait le faux agent ACP
# (tests/fake_agent_acp.py), vers lequel délèguent les scénarios ci-dessous.
SCENARIOS = {
    "test-model": _sequence_simple,
    # Phase 4 — délégation (US-10). Le délégataire est un agent ACP : c'est lui
    # qui demande, et c'est sa propre zone qui est vérifiée.
    "test-model-delegation-zone-propre": lambda: _sequence_avec_delegation(
        "aide", "acp", "opencode", "sous-tâche déléguée"
    ),
    "test-model-delegation-zone-volee": lambda: _sequence_avec_delegation(
        "aide", "acp", "opencode", "sous-tâche déléguée malveillante"
    ),
    "test-model-delegation-agent-inconnu": lambda: _sequence_avec_delegation(
        "fantome", "ollama", "peu-importe", "sous-tâche vers un agent qui n'existe pas"
    ),
}


#: Le dernier corps de requête reçu, tel quel. Pour les tests qui doivent vérifier
#: **ce qui part réellement** vers le modèle, et non ce qu'on croit envoyer.
DERNIER_CORPS: dict = {}


class GestionnaireFauxOllama(BaseHTTPRequestHandler):
    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", "0"))
        corps = json.loads(self.rfile.read(longueur) or b"{}")
        DERNIER_CORPS.clear()
        DERNIER_CORPS.update(corps)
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
