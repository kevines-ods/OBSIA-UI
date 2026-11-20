#!/usr/bin/env python3
"""Un refus HTTP du serveur de modèles dit **sa** raison (2026-11-20).

Constat : session qwen, HTTP 400 après la lecture d'un gros README ; le
message ne disait que « la demande a été refusée », le corps de la réponse
(llama.cpp : `exceed_context_size_error`) était jeté. Le corps se lit, se
borne, se masque, et un contexte dépassé se dit en mots.

Usage : python3 tests/test_corps_erreur_http.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obsia_ui.providers.base import FournisseurInjoignable, serveur_muet  # noqa: E402
from obsia_ui.providers.openai_compat import OpenAICompatProvider  # noqa: E402

ECHECS = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def erreur(code: int, corps: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("http://x/v1/chat/completions", code, "Bad Request", {}, io.BytesIO(corps))


CONTEXTE = json.dumps({"error": {
    "code": 400, "type": "exceed_context_size_error",
    "message": "the request exceeds the available context size, try increasing it",
    "n_prompt_tokens": 41233, "n_ctx": 32768,
}}).encode()


def main() -> int:
    m = str(serveur_muet("http://x/v1", erreur(400, CONTEXTE), "qwen3.8-27b"))
    verifier("contexte dépassé : dit en mots", "contexte" in m and "dépass" in m, m)
    verifier("contexte dépassé : les nombres de jetons", "41233" in m and "32768" in m, m)
    verifier("contexte dépassé : le remède", "nouvelle conversation" in m, m)

    m = str(serveur_muet("http://x/v1", erreur(400, b'{"error":{"message":"Invalid tool schema"}}'), "m"))
    verifier("autre 400 : le message du serveur est cité", "Invalid tool schema" in m, m)
    verifier("autre 400 : le code reste", "HTTP 400" in m, m)

    m = str(serveur_muet("http://x/v1", erreur(422, b"champ inconnu: tools"), "m"))
    verifier("corps en texte brut : cité", "champ inconnu: tools" in m, m)

    m = str(serveur_muet("http://x/v1", erreur(400, b"x" * 5000), "m"))
    verifier("corps long : borné", len(m) < 700, str(len(m)))

    secret = "sk-" + "a" * 40
    m = str(serveur_muet("http://x/v1", erreur(401, json.dumps({"error": {"message": f"bad key {secret}"}}).encode()), "m"))
    verifier("corps masqué", secret not in m, m)
    verifier("401 garde son sens", "clé est refusée" in m, m)

    m = str(serveur_muet("http://x/v1", erreur(400, b""), "m"))
    verifier("corps vide : message d'avant", m.endswith("la demande a été refusée."), m)

    # Bout à bout : le corps se lit bien sur l'exception que lève urlopen.
    class Refus(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(CONTEXTE)))
            self.end_headers()
            self.wfile.write(CONTEXTE)

        def log_message(self, *a):
            pass

    serveur = ThreadingHTTPServer(("127.0.0.1", 0), Refus)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        f = OpenAICompatProvider(f"http://127.0.0.1:{serveur.server_port}/v1", "", "qwen3.8-27b", cle_requise=False)
        try:
            list(f.repondre("système", "bonjour"))
            m = ""
        except FournisseurInjoignable as exc:
            m = str(exc)
        verifier("bout à bout : contexte dépassé remonté", "41233" in m and "contexte" in m, m)
    finally:
        serveur.shutdown()

    print(f"\n{len(ECHECS)} échec(s)")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    sys.exit(main())
