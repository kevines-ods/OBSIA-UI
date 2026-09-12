"""Un faux Ollama minimal pour les tests — pas de vrai modèle disponible
dans cet environnement, donc on rejoue une réponse connue d'avance plutôt
que de deviner ce qu'un vrai modèle dirait. Bibliothèque standard
uniquement, comme le reste du projet.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class GestionnaireFauxOllama(BaseHTTPRequestHandler):
    # Séquence rejouée pour toute requête — suffisant pour vérifier que le
    # client sait distinguer raisonnement et réponse, et détecter la fin.
    SEQUENCE = [
        {"message": {"role": "assistant", "thinking": "Je vérifie la note existante… "}},
        {"message": {"role": "assistant", "thinking": "aucune entrée, je poursuis."}},
        {"message": {"role": "assistant", "content": "J'ai trouvé la note "}},
        {"message": {"role": "assistant", "content": "et je la complète."}},
        {"message": {"role": "assistant", "content": ""}, "done": True},
    ]

    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(longueur)  # corps ignoré : réponse fixe rejouée

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for objet in self.SEQUENCE:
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
