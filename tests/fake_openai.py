"""Un faux serveur compatible OpenAI, minimal — même esprit que
fake_ollama.py : aucun vrai service disponible dans cet environnement,
donc une réponse connue d'avance, rejouée en streaming SSE comme le
ferait une vraie API compatible OpenAI.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

SEQUENCE = [
    {"choices": [{"delta": {"reasoning_content": "Je réfléchis un instant… "}}]},
    {"choices": [{"delta": {"content": "Réponse de l'API compatible OpenAI."}}]},
]


class GestionnaireFauxOpenAI(BaseHTTPRequestHandler):
    def do_GET(self):
        # GET /models : annonce un seul modèle, pour que le serveur puisse
        # choisir le premier disponible au premier tour d'une session créée
        # sans modèle explicite.
        if self.path.rstrip("/").endswith("/models"):
            corps = json.dumps({"data": [{"id": "test-model", "object": "model"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(longueur)

        cle_recue = self.headers.get("Authorization", "")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        if cle_recue != "Bearer bonne-cle":
            # une vraie API renverrait plutôt un 401 avant tout streaming ;
            # ce test-ci vérifie surtout le client, pas ce cas précis —
            # géré côté client par FournisseurMalConfigure, testé sans
            # même contacter ce faux serveur (clé absente = pas d'appel).
            self.wfile.write('data: {"choices":[{"delta":{"content":"refuse"}}]}\n\n'.encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return

        for objet in SEQUENCE:
            self.wfile.write((f"data: {json.dumps(objet)}\n\n").encode("utf-8"))
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, format, *args):
        pass


def demarrer() -> tuple[HTTPServer, int]:
    serveur = HTTPServer(("127.0.0.1", 0), GestionnaireFauxOpenAI)
    port = serveur.server_address[1]
    thread = threading.Thread(target=serveur.serve_forever, daemon=True)
    thread.start()
    return serveur, port
