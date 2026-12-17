#!/usr/bin/env python3
"""Quotas et relais, tranche R1 (US-95, US-96) — les boutons de relais,
mesurés dans un vrai Chromium, sur un modèle direct (faux service OpenAI).

  P1  le dernier tour en erreur, et lui seul, porte les deux boutons ; le
      choix ne propose que les autres versions du même agent ;
  P2  « Continuer avec cette version », cliqué deux fois : un seul relais, la
      demande coupée repart une fois, sur l'autre version, avec la
      transcription et le carnet ; les boutons disparaissent ;
  P3  « Repartir à neuf, même version » relaie sur la version de la
      conversation ;
  P4  aucune exception dans la page.

Usage : python3 tests/test_relais_page.py [dossier des captures]
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

ECHECS: list[str] = []
CARNET = "PROJETS/essai/carnets/2026-12-16-essai-relais.md"
RECUS: list[dict] = []
PANNE = threading.Event()


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


class Capteur(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _repondre(self, code: int, corps: bytes, type_: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        if self.path == "/panne/on":
            PANNE.set()
            return self._repondre(200, b"{}")
        if self.path == "/panne/off":
            PANNE.clear()
            return self._repondre(200, b"{}")
        self._repondre(200, json.dumps({"data": [{"id": "modele-a"}, {"id": "modele-b"}]}).encode())

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        RECUS.append(corps)
        if PANNE.is_set():
            return self._repondre(429, json.dumps({"error": {"message": "limite simulée"}}).encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        morceau = {"choices": [{"delta": {"content": f"réponse de {corps.get('model')}"}}]}
        self.wfile.write(f"data: {json.dumps(morceau)}\n\ndata: [DONE]\n\n".encode())


def main() -> None:
    node = shutil.which("node")
    if not node:
        verifier("node est disponible", False)
        return
    coffre = tempfile.mkdtemp(prefix="obsia-relais-page-")
    donnees = tempfile.mkdtemp(prefix="obsia-relais-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    fichier = os.path.join(coffre, CARNET)
    os.makedirs(os.path.dirname(fichier))
    with open(fichier, "w", encoding="utf-8") as f:
        f.write("---\ntitre: Relais\nprojet: essai\nagent: assistant\nstatut: en cours\n---\n\n# Relais\n\n"
                "## Étapes\n\n- 2026-12-16 : essai. **Étape en cours** : ÉTAPE-DU-CLIC\n")

    capteur = ThreadingHTTPServer(("127.0.0.1", 0), Capteur)
    threading.Thread(target=capteur.serve_forever, daemon=True).start()
    base_capteur = f"http://127.0.0.1:{capteur.server_address[1]}"
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                       "OBSIA_UI_OPENAI_BASE_URL": base_capteur, "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def appel(methode, chemin, corps=None):
        requete = urllib.request.Request(f"{base}{chemin}", method=methode,
                                         data=json.dumps(corps).encode() if corps is not None else None,
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer j"})
        with urllib.request.urlopen(requete) as r:
            return json.load(r)

    def tour(sid, texte):
        n = len(appel("GET", f"/sessions/{sid}").get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        for _ in range(200):
            t = appel("GET", f"/sessions/{sid}").get("tours", [])
            if len(t) > n and t[-1].get("termine"):
                return t[-1]
            time.sleep(0.05)
        return {}

    try:
        va = appel("POST", "/versions", {"nom": "assistant (a)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-a"})
        appel("POST", "/versions", {"nom": "assistant (b)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-b"})
        appel("POST", "/versions", {"nom": "batisseur (a)", "agent": "batisseur", "outil": "openai_compat", "modele": "modele-a"})
        s = appel("POST", "/sessions", {"version": va["id"], "chantier": CARNET})
        tour(s["id"], "Premier message.")
        PANNE.set()
        tour(s["id"], "Ancienne erreur.")
        PANNE.clear()
        tour(s["id"], "Entre deux.")
        PANNE.set()
        tour(s["id"], "Message coupé.")
        PANNE.clear()
        RECUS.clear()
        sortie = subprocess.run([node, os.path.join(ICI, "relais_page.mjs"), f"{base}/?token=j", s["id"],
                                 base_capteur + "/panne"] + sys.argv[1:2],
                                capture_output=True, text=True, timeout=240)
        recus = list(RECUS)
    finally:
        srv.shutdown()
        srv.server_close()
        capteur.shutdown()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        with contextlib.suppress(ValueError):
            o = json.loads(ligne)
            vu[o.get("scenario")] = o
    if not vu:
        verifier("le navigateur a rendu ses mesures", False, (sortie.stderr or "")[-600:])
        return

    a = vu.get("affiche") or {}
    verifier("P1 seul le dernier tour en erreur porte les boutons de relais",
             a.get("blocs") == 1 and a.get("autre") and a.get("meme"), f"{a}")
    verifier("P1b le choix ne propose que les autres versions du même agent",
             a.get("options") == ["assistant (b)"], f"{a.get('options')}")
    c = vu.get("autre") or {}
    verifier("P2 deux clics : un seul relais, la demande coupée repart une fois, sur l'autre version",
             c.get("tours") == (c.get("avant") or 0) + 1 and c.get("instruction") == "Message coupé."
             and not c.get("erreur") and c.get("version") == "assistant (b)", f"{c}")
    verifier("P2b le fil dit le relais, et les boutons ont disparu", "relais" in (c.get("avis") or "").lower()
             and c.get("blocs") == 0, f"{c}")
    premiers = [r for r in recus if r.get("model") == "modele-b"]
    message = ((premiers[0].get("messages") or [{}])[-1].get("content", "")) if premiers else ""
    verifier("P2c le modèle reçoit la transcription, le carnet et son étape, puis la demande",
             "[Reprise de conversation]" in message and f"`{CARNET}`" in message and "ÉTAPE-DU-CLIC" in message
             and message.rstrip().endswith("Message coupé."), message[-300:])
    m = vu.get("meme") or {}
    verifier("P3 « Repartir à neuf, même version » relaie sur la version de la conversation",
             m.get("tours") == (m.get("avant") or 0) + 1 and m.get("instruction") == "Seconde coupure."
             and not m.get("erreur") and m.get("version") == m.get("versionAvant") == "assistant (b)", f"{m}")
    verifier("P4 aucune exception dans la page", (vu.get("console") or {}).get("erreurs") == [],
             f"{vu.get('console')}")


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)
