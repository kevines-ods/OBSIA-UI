"""Harnais d'outils, H1 — la case « outils du harnais » à l'écran (Chromium).

Cadrage 2026-11-06 : deux entrées séparées dans le menu Configuration —
« Agents » et « Sous-agents » ; le panneau Agents groupe les versions par
agent (sous-menu dépliable) ; le formulaire porte le catalogue ; la page
Sous-agents liste les versions `sous-agent` avec la raison `lancable`.

Usage : python3 tests/test_catalogue_versions_page.py
"""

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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


AGENT = """---
schema: 1
kind: agent
name: assistant
description: un agent
read_only: false
---

# assistant de test
"""


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-harnais-case-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    coffre = fabriquer_coffre()
    donnees = tempfile.mkdtemp(prefix="obsia-harnais-case-donnees-")
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, server
    from obsia_ui.session import MagasinDeSessions, Tour
    magasin = MagasinDeSessions(donnees)
    plafond = magasin.creer("assistant", "openai_compat", "m")
    plafond.tours.append(Tour(instruction="Boucle", termine=True, plafond_harnais=True, reponse="…",
                              appels_harnais=[{"nom": "lire", "cible": "a.md", "issue": "fait"},
                                              {"nom": "ecrire", "cible": "b.md", "issue": "refusé"}]))
    magasin._sauvegarder(plafond)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        sortie = subprocess.run(
            [node, os.path.join(ICI, "harnais_case.mjs"), f"{base}/?token=j", plafond.id],
            capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    if sortie.returncode != 0:
        print(sortie.stdout[-2000:])
        print(sortie.stderr[-2000:])
    verifier("la page s'est déroulée jusqu'au bout (Chromium)", sortie.returncode == 0, f"rc={sortie.returncode}")
    d = vu.get("direct", {})
    verifier("une version directe montre la case, décochée", d.get("visible") is True and d.get("cochee") is False, d)
    if "acp" in vu:
        verifier("un pont ACP la cache", vu["acp"].get("visible") is False, vu["acp"])
    else:
        print("[--] aucun pont ACP pilotable ici : le cas caché n'est pas éprouvé")
    c = vu.get("creee", {})
    verifier("la case cochée est enregistrée", {"nom": "avec outils", "outils_harnais": True} in (c.get("versions") or []), c)
    verifier("la liste dit que les niveaux s'appliquent",
             any("niveaux appliqués" in e for e in c.get("etiquettes") or []), c.get("etiquettes"))
    p = vu.get("plafond", {})
    verifier("l'écran liste chaque appel du harnais", len((p.get("avant") or {}).get("lignes") or []) == 2
             and "refusé" in " ".join(p["avant"]["lignes"]), p.get("avant"))
    verifier("« continuer » relance un tour, et une seule fois",
             (p.get("avant") or {}).get("boutons") == 1 and (p.get("apres") or {}).get("tours") == 2
             and (p.get("apres") or {}).get("instruction", "").startswith("Continue")
             and (p.get("apres") or {}).get("boutons") == 0, p)
    print()
    print("Tout est vert." if not ECHECS else f"{len(ECHECS)} échec(s).")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
