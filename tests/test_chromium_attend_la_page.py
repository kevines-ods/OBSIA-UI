#!/usr/bin/env python3
"""Une navigation de `tests/chromium.mjs` attend la page chargée.

Les scénarios Chromium attendaient une durée fixe après `Page.navigate` (1,5 s,
2,5 s…). Sous la CI en parallèle, 4 suites à la fois sur les 4 cœurs du
runner, la page n'avait pas fini de charger ses scripts : `reponseEnHtml is not
defined` (`test_tableaux_markdown`), menu Configuration vide
(`test_agents_et_modeles`), CI de la PR #355. `s("Page.navigate", …)` attend
désormais `document.readyState === "complete"`.

L'épreuve : une page dont le seul script est servi en 3 s ; juste après la
navigation, sans aucune attente du scénario, ce script doit avoir tourné.

Usage : python3 tests/test_chromium_attend_la_page.py
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
LENTEUR = 3.0

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: object = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 — nom imposé par http.server
        if self.path == "/lent.js":
            time.sleep(LENTEUR)
            corps, type_ = b"window.pret = 42;", "text/javascript"
        else:
            corps = b'<!doctype html><title>lente</title><script src="/lent.js"></script>'
            type_ = "text/html"
        self.send_response(200)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):  # le journal du test reste lisible
        pass


def main() -> int:
    node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
    if not node:
        verifier("node est disponible pour l'épreuve", False)
        return 1
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    try:
        url = f"http://127.0.0.1:{serveur.server_address[1]}/"
        sortie = subprocess.run(
            [node, os.path.join(ICI, "chromium_attend_la_page.mjs"), url],
            capture_output=True, text=True, timeout=180,
        )
    finally:
        serveur.shutdown()
        serveur.server_close()
    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            objet = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        vu[objet.get("scenario")] = objet
    apres = vu.get("apres-navigation", {})
    verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and bool(apres),
             sortie.stderr[-500:])
    verifier("juste après la navigation, le script lent de la page a tourné",
             apres.get("pret") == 42, apres)
    verifier("et la page est chargée (readyState complete)",
             apres.get("etat") == "complete", apres.get("etat"))
    verifier(f"la navigation a bien attendu le script ({LENTEUR:.0f} s)",
             (apres.get("ms") or 0) >= LENTEUR * 1000 - 200, f"{apres.get('ms')} ms")

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
