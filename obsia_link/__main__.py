"""Point d'entrée du squelette : `python3 -m obsia_link`.

Démarre un serveur HTTP minimal (bibliothèque standard uniquement, cf.
docs/STACK.md) qui répond sur `/` une fois le jeton vérifié. Aucune
session, aucun agent, aucun fournisseur ici — c'est tout le travail de
la Phase 1 (docs/PLAN.md). Ce fichier ne sert qu'à amorcer le dépôt avec
une commande de vérification qui soit vraie dès le premier commit.
"""

import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def _jeton_attendu() -> str:
    jeton = os.environ.get("OBSIA_LINK_TOKEN", "")
    if not jeton:
        print(
            "OBSIA_LINK_TOKEN n'est pas défini — copier .env.example en .env "
            "et le remplir avant de démarrer.",
            file=sys.stderr,
        )
        sys.exit(1)
    return jeton


class Handler(BaseHTTPRequestHandler):
    jeton_attendu = ""  # posé par main() avant de démarrer le serveur

    def _autorise(self) -> bool:
        recu = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not recu:
            recu = parse_qs(urlparse(self.path).query).get("token", [""])[0]
        return recu == self.jeton_attendu

    def do_GET(self):
        if not self._autorise():
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"jeton manquant ou invalide")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            "obsia-link — squelette. Rien de fonctionnel : voir docs/PLAN.md.".encode(
                "utf-8"
            )
        )

    def log_message(self, format, *args):  # silence les logs par défaut
        pass


def main() -> None:
    Handler.jeton_attendu = _jeton_attendu()
    hote = os.environ.get("OBSIA_LINK_HOST", "127.0.0.1")
    port = int(os.environ.get("OBSIA_LINK_PORT", "8080"))
    serveur = ThreadingHTTPServer((hote, port), Handler)
    print(f"obsia-link (squelette) à l'écoute sur http://{hote}:{port}")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()
