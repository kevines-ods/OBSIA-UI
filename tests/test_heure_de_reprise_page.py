#!/usr/bin/env python3
"""Quotas et relais, tranche R2 (US-97) — l'heure de reprise à l'écran,
mesurée dans un vrai Chromium.

Les conversations sont écrites par le magasin, comme les écrirait un tour de
claude tombé sur sa limite ; le serveur les relit du disque.

  H1  le message réel : « Limite atteinte, reprise possible à 22:50. », hors
      du pli de l'erreur, et les boutons de relais de R1 restent ;
  H2  un tour en erreur sans réponse (l'autre chemin du rendu) le dit aussi ;
  H3  une heure non lue : la phrase brute, échappée, sans heure ;
  H4  une erreur ordinaire : aucune ligne de limite ;
  H5  aucune exception dans la page.

Usage : python3 tests/test_heure_de_reprise_page.py [dossier des captures]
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
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

ECHECS: list[str] = []
REEL = ("L'agent « claude » n'a pas tenu le tour : Internal error: You've hit your session limit · "
        "resets 10:50pm (Europe/Paris) Ce que son pont a écrit sur sa sortie d'erreur : [authStatus] "
        "session account carries no identity signal")
PIEGE = "You've hit your session limit · resets <img src=x onerror=alert(1)>"


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


class Modeles(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "modele-a"}, {"id": "modele-b"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


def main() -> None:
    node = shutil.which("node")
    if not node:
        verifier("node est disponible", False)
        return
    coffre = tempfile.mkdtemp(prefix="obsia-heure-page-")
    donnees = tempfile.mkdtemp(prefix="obsia-heure-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    modeles = ThreadingHTTPServer(("127.0.0.1", 0), Modeles)
    threading.Thread(target=modeles.serve_forever, daemon=True).start()
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                       "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{modeles.server_address[1]}",
                       "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
    from obsia_ui import config, server
    from obsia_ui.session import MagasinDeSessions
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

    try:
        va = appel("POST", "/versions", {"nom": "assistant (a)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-a"})
        appel("POST", "/versions", {"nom": "assistant (b)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-b"})
        magasin = MagasinDeSessions(donnees)

        def conversation(erreur: str, reponse: str) -> str:
            s = magasin.creer(agent="assistant", fournisseur="acp", modele="claude",
                              version=va["nom"], version_id=va["id"])
            t = magasin.demarrer_tour(s, "Premier message.")
            t.reponse = "Bonjour."
            magasin.terminer_tour(s, t)
            t = magasin.demarrer_tour(s, "Message coupé.")
            t.reponse = reponse
            magasin.terminer_tour(s, t, erreur=erreur)
            return s.id

        ids = {
            "reel": conversation(REEL, "You've hit your session limit · resets 10:50pm (Europe/Paris)"),
            "nue": conversation(REEL, ""),
            "piege": conversation(PIEGE, ""),
            "ordinaire": conversation("L'agent « claude » n'a pas tenu le tour : connexion refusée", ""),
        }
        sortie = subprocess.run([node, os.path.join(ICI, "heure_de_reprise_page.mjs"), f"{base}/?token=j",
                                 ",".join(ids.values())] + sys.argv[1:2],
                                capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        modeles.shutdown()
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

    r = vu.get(ids["reel"]) or {}
    verifier("H1 message réel : « Limite atteinte, reprise possible à 22:50 », une fois",
             len(r.get("limites") or []) == 1 and (r.get("limites") or [""])[0].startswith(
                 "Limite atteinte, reprise possible à 22:50"), f"{r}")
    verifier("H1b la ligne est hors du pli de l'erreur", r.get("horsDuPli") is True, f"{r}")
    verifier("H1c les boutons de relais de R1 restent", r.get("relais") is True, f"{r}")
    n = vu.get(ids["nue"]) or {}
    verifier("H2 tour en erreur sans réponse : la limite est dite aussi",
             len(n.get("limites") or []) == 1 and "22:50" in (n.get("limites") or [""])[0]
             and n.get("relais") is True, f"{n}")
    p = vu.get(ids["piege"]) or {}
    verifier("H3 heure non lue : la phrase brute, sans heure inventée",
             len(p.get("limites") or []) == 1 and "non lue" in (p.get("limites") or [""])[0]
             and "<img" in (p.get("limites") or [""])[0], f"{p}")
    verifier("H3b la phrase brute est échappée (aucune image)", p.get("images") == 0, f"{p}")
    o = vu.get(ids["ordinaire"]) or {}
    verifier("H4 erreur ordinaire : aucune ligne de limite",
             o.get("limites") == [] and o.get("relais") is True, f"{o}")
    verifier("H5 aucune exception dans la page", (vu.get("console") or {}).get("erreurs") == [],
             f"{vu.get('console')}")


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)
