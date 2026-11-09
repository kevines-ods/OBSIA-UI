"""Un faux serveur ntfy pour les tests : il écoute sur 127.0.0.1, aucun accès
réseau réel, et il enregistre ce qu'on lui envoie.

`demarrer()` pose aussi les deux variables d'environnement que lit la
configuration (`OBSIA_UI_NTFY_URL`, `OBSIA_UI_NTFY_JETON`) et range le jeton
dans un fichier 0600 d'un dossier temporaire — hors du coffre, hors du dépôt,
comme en vrai. Il faut donc l'appeler **avant** `config.charger()`.
"""

import http.server
import json
import os
import tempfile
import threading
import time


class _Poignee(http.server.BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        taille = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(taille)
        self.server.recues.append({
            "chemin": self.path,
            "entetes": dict(self.headers),
            "corps": json.loads(corps or b"{}"),
        })
        self.send_response(self.server.code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"id":"faux"}')

    def log_message(self, *args):
        pass


class FauxNtfy:
    def __init__(self, jeton="jeton-de-test-ntfy"):
        self.jeton = jeton
        self.recues = []
        self.dossier = tempfile.mkdtemp(prefix="obsia-ntfy-faux-")
        self.chemin_jeton = os.path.join(self.dossier, "identifiants.txt")
        with open(self.chemin_jeton, "w", encoding="utf-8") as f:
            f.write(jeton + "\n")
        os.chmod(self.chemin_jeton, 0o600)
        self.serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Poignee)
        self.serveur.recues = self.recues
        self.serveur.code = 200
        self.url = f"http://127.0.0.1:{self.serveur.server_address[1]}"
        self._thread = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self._thread.start()

    def poser(self):
        """Met l'environnement que lit `config.charger()`."""
        os.environ["OBSIA_UI_NTFY_URL"] = self.url
        os.environ["OBSIA_UI_NTFY_JETON"] = self.chemin_jeton

    def attendre(self, motif, delai=8.0):
        """Le premier message dont le titre contient `motif` — sinon None.

        Les envois partent d'un fil : on attend qu'ils arrivent, on ne suppose
        pas qu'ils sont déjà là.
        """
        limite = time.time() + delai
        while time.time() < limite:
            for recue in list(self.recues):
                if motif in recue["corps"].get("title", ""):
                    return recue
            time.sleep(0.05)
        return None

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()
        os.environ.pop("OBSIA_UI_NTFY_URL", None)
        os.environ.pop("OBSIA_UI_NTFY_JETON", None)


def demarrer(jeton="jeton-de-test-ntfy"):
    """Démarre le faux serveur et pose l'environnement. À `arreter()` après."""
    faux = FauxNtfy(jeton)
    faux.poser()
    return faux
