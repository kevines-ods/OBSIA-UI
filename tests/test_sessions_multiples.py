#!/usr/bin/env python3
"""Vérification de la tranche 1c (docs/PLAN.md) : sessions multiples
listées, agents du coffre exposés (US-5), appairage par QR code, polices
servies sans jeton (nécessaire au navigateur), état vide.

Usage : python3 tests/test_sessions_multiples.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import fake_openai  # noqa: E402

ECHECS = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps: dict | None = None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, rep.headers.get("Content-Type", ""), rep.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()


AGENT_MD = """---
schema: 1
kind: agent
name: {nom}
description: Agent de test pour la tranche 1c.
skills:
  - obsidian-manager
read_only: false
---

# {nom} de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-1c-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))

    serveur_ollama, port_ollama = fake_openai.demarrer()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{port_ollama}"; os.environ["OBSIA_UI_OPENAI_API_KEY"] = "bonne-cle"
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")
    os.environ["OBSIA_UI_PUBLIC_HOST"] = "192.168.1.42"  # simule une vraie adresse locale

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- la page et les polices se chargent (les polices SANS jeton) -------
    code, ctype, corps = requete("GET", f"{base}/", jeton)
    verifier(
        "la page se sert (200) et l'onglet porte le nom du projet (`<title>`, "
        "pas seulement le titre visible dans la page)",
        code == 200 and b"<title>OBSIA</title>" in corps,
        f"code={code}",
    )

    code, ctype, corps = requete("GET", f"{base}/fonts/inter-latin-variable.woff2", "")
    verifier(
        "une police se sert SANS jeton (le navigateur ne peut pas en fournir un via @font-face)",
        code == 200 and ctype == "font/woff2" and len(corps) > 1000,
        f"code={code}, type={ctype}, taille={len(corps)}",
    )

    code, ctype, corps = requete("GET", f"{base}/icone.svg", "")
    verifier(
        "l'icône de l'onglet se sert SANS jeton (chargée par <link rel=\"icon\">)",
        code == 200 and ctype == "image/svg+xml" and corps.lstrip().startswith(b"<svg"),
        f"code={code}, type={ctype}, taille={len(corps)}",
    )

    code, ctype, corps = requete("GET", f"{base}/fonts/../../.env", "")
    verifier(
        "un nom de police hors liste blanche est refusé (pas de traversée)",
        code == 401,  # tombe sur la route inconnue -> exige le jeton -> 401 sans jeton
        f"code={code}",
    )

    # --- agents du coffre exposés (US-5) ------------------------------------
    code, _, corps = requete("GET", f"{base}/agents", jeton)
    agents = json.loads(corps)["agents"]
    verifier(
        "les deux agents du coffre de test sont listés",
        {a["nom"] for a in agents} == {"assistant", "batisseur"},
        agents,
    )

    # --- sessions multiples, visibles et indépendantes (US-11) --------------
    _, _, corps1 = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"},
    )
    id1 = json.loads(corps1)["id"]
    _, _, corps2 = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "batisseur", "fournisseur": "openai_compat", "modele": "test-model"},
    )
    id2 = json.loads(corps2)["id"]

    code, _, corps = requete("GET", f"{base}/sessions", jeton)
    sessions = json.loads(corps)["sessions"]
    verifier(
        "les deux sessions apparaissent dans la liste, avec leur propre agent",
        {s["id"] for s in sessions} == {id1, id2}
        and {s["agent"] for s in sessions} == {"assistant", "batisseur"},
        sessions,
    )

    # --- état vide d'une session sans tour (US-6) ---------------------------
    code, _, corps = requete("GET", f"{base}/sessions/{id1}", jeton)
    etat = json.loads(corps)
    verifier(
        "une session sans tour a une liste de tours vide (l'interface en tire l'état vide)",
        etat["tours"] == [],
        etat,
    )

    # --- appairage : une URL avec la bonne adresse, un QR exploitable -------
    code, _, corps = requete("GET", f"{base}/appairage", jeton)
    appairage = json.loads(corps)
    verifier(
        "l'URL d'appairage utilise l'adresse publique configurée, pas 127.0.0.1",
        appairage["url"].startswith("http://192.168.1.42:") and jeton in appairage["url"],
        appairage["url"],
    )
    verifier(
        "le QR est un SVG exploitable directement par une balise <img>",
        appairage["qr_data_uri"].startswith("data:image/svg+xml"),
        appairage["qr_data_uri"][:40],
    )

    srv.shutdown()
    srv.server_close()
    serveur_ollama.shutdown()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
