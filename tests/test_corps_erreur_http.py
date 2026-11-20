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

    # Relecture adverse de #258.
    cle = "3f9a" * 8
    m = str(serveur_muet("http://x/v1", erreur(400, f"Authorization: Bearer {cle} invalide".encode()), "m", cle=cle))
    verifier("la clé exacte de l'appelant est masquée, même sans forme reconnue", cle not in m and "invalide" in m, m)

    corps_cle = "\n".join(["MIIEvQIBADANBgkqhkiG9w0BAQEFAASC/+abcdefghijklmnopqrstuvwxyz0123"] * 4)
    m = str(serveur_muet("http://x/v1", erreur(400, f"clé lue :\n{corps_cle}\nfin".encode()), "m"))
    verifier("bloc base64 sur plusieurs lignes : masqué avant la mise sur une ligne", "MIIEvQIBADAN" not in m, m)

    secret = "ghp_" + "Z" * 36
    m = str(serveur_muet("http://x/v1", erreur(400, ("x " * 140 + secret + " y" * 50).encode()), "m"))
    verifier("secret à cheval sur la coupe : aucun morceau ne paraît", "ZZZZZZZZZZ" not in m and "ghp_Z" not in m, m)

    fastapi = json.dumps({"detail": [{"msg": "Field required", "input": {"messages": [{"role": "system", "content": "PROMPT-PRIVE du coffre"}]}}]})
    m = str(serveur_muet("http://x/v1", erreur(422, fastapi.encode()), "m"))
    verifier("FastAPI : le msg est cité, jamais la requête recopiée", "Field required" in m and "PROMPT-PRIVE" not in m, m)

    m = str(serveur_muet("http://x/v1", erreur(400, b'{"inconnu": {"messages": "PROMPT-PRIVE"}}'), "m"))
    verifier("JSON sans message reconnu : rien n'est cité", "PROMPT-PRIVE" not in m and m.endswith("refusée."), m)

    m = str(serveur_muet("http://x/v1", erreur(400, b'{"error": "modele inconnu"}'), "m"))
    verifier("error en chaîne : cité", "modele inconnu" in m, m)

    m = str(serveur_muet("http://x/v1", erreur(400, b'[1, 2]'), "m"))
    verifier("JSON liste : message d'avant", m.endswith("refusée."), m)

    bizarre = json.dumps({"error": {"type": "exceed_context_size_error", "message": "trop long",
                                    "n_prompt_tokens": "A" * 2000, "n_ctx": 32768}})
    m = str(serveur_muet("http://x/v1", erreur(400, bizarre.encode()), "m"))
    verifier("jetons non entiers : pas recopiés", "AAAA" not in m and "contexte" in m, m)

    m = str(serveur_muet("http://x/v1", erreur(503, CONTEXTE), "m"))
    verifier("contexte dépassé hors 400 : le sens du code reste", "en difficulté" in m, m)

    long_ctx = json.dumps({"error": {"type": "exceed_context_size_error", "message": "x" * 6000,
                                     "n_prompt_tokens": 41233, "n_ctx": 32768}})
    m = str(serveur_muet("http://x/v1", erreur(400, long_ctx.encode()), "m"))
    verifier("corps de plus de 4 Kio : le JSON se lit encore", "41233" in m, m)

    sans_corps = urllib.error.HTTPError("http://x", 400, "Bad Request", {}, None)
    m = str(serveur_muet("http://x/v1", sans_corps, "m"))
    verifier("HTTPError sans corps (fp=None) : message d'avant", m.endswith("refusée."), m)

    lu = erreur(400, b'{"error":{"message":"un"}}')
    serveur_muet("http://x/v1", lu, "m")
    verifier("la réponse d'erreur est fermée après lecture", lu.fp is None or getattr(lu.fp, "closed", True), str(lu.fp))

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

    os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"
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
        serveur.server_close()

    print(f"\n{len(ECHECS)} échec(s)")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    sys.exit(main())
