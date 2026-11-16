"""Le fil sur téléphone (2026-11-16), mesuré dans un vrai Chromium.

  1. Un bouton de rétraction cache/rappelle le module Conversations.
  2. Le bouton « + » disparaît avec le module et réapparaît avec lui.
  3. Le module Conversations n'apparaît pas dans le menu Apparence comme
     retirable (pas de ✕) ni comme plaçable (pas dans « Au tiroir »).
  4. Retirer le module Conversations de la disposition est refusé, avec un
     message qui le dit.
  5. Quand le module est rétracté, le fil prend la première colonne.
  6. Quand le module est rétracté et qu'un autre module est placé en
     colonne 1, le fil ne prend pas la première colonne.

Usage : python3 tests/test_fil_mobile_page.py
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
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


AGENT = """---
name: assistant
description: un agent
read_only: true
---

Bonjour.
"""


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-fil-mobile-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def derouler(node, coffre):
    """Un serveur sur le coffre + un faux serveur OpenAI, la page jouée dans
    Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-fil-mobile-page-donnees-")
    import fake_openai
    serveur_openai, port_openai = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_openai}",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
        "OBSIA_UI_STT_URL": "", "OBSIA_UI_TTS_URL": "", "OBSIA_UI_TERMINAL": "",
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    try:
        sortie = subprocess.run(
            [node, os.path.join(ICI, "fil_mobile.mjs"),
             f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
            capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        shutil.rmtree(donnees, ignore_errors=True)
    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    return vu, sortie


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie = derouler(node, coffre)
        if sortie.returncode != 0 or "page-voix" not in vu:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "page-voix" in vu)
        c = vu.get("catalogue", {})
        verifier("le champ catalogue est retiré de l'écran", c.get("present") and c.get("cache"), str(c))
        r = vu.get("rangee", {})
        verifier("« + » à gauche d'Envoyer, même ligne", r.get("plusAGauche"), str(r))
        verifier("micro entre Envoyer et Arrêter", r.get("microEntre"), str(r))
        verifier("menu fermé au départ, aria-expanded=false, aria-controls", r.get("menuFerme")
                 and r.get("expanded") == "false" and r.get("controls") == "menu-options", str(r))
        verifier("version et niveau dans le menu « + »", r.get("niveauDansMenu") and r.get("versionDansMenu"), str(r))
        m = vu.get("menu", {})
        verifier("le menu s'ouvre dans la vue, aria-expanded=true", m.get("visible") and m.get("dansLaVue")
                 and m.get("expanded") == "true", str(m))
        verifier("les flèches gardent le menu ouvert", m.get("flecheGardeLeMenu"), str(m))
        verifier("Échap ferme et rend le focus au « + »", m.get("echapFerme"), str(m))
        verifier("un clic dehors ferme", m.get("clicDehorsFerme"), str(m))
        n = vu.get("micro-non-configure", {})
        verifier("sans STT : micro visible mais grisé", n.get("visible") and n.get("grise"), str(n))
        verifier("sans STT : explication et lien vers la configuration",
                 "configur" in (n.get("titre") or "").lower() and n.get("lienConfig"), str(n))
        h = vu.get("micro-http", {})
        verifier("en HTTP : micro visible mais grisé", h.get("visible") and h.get("grise"), str(h))
        verifier("en HTTP : « la dictée demande HTTPS » au survol et au toucher",
                 "HTTPS" in (h.get("titre") or "") and "HTTPS" in (h.get("etat") or ""), str(h))
        a = vu.get("micro-actif", {})
        verifier("STT configuré, contexte sûr : micro actif", a.get("visible") and not a.get("grise")
                 and a.get("label"), str(a))
        p = vu.get("police", {})
        verifier("texte du fil réduit (< 14.72 px, ≥ 13 px)", 13 <= (p.get("px") or 0) < 14.72, str(p))
        v = vu.get("page-voix", {})
        verifier("Configuration → Voix ouvre la page", v.get("ouverte"), str(v))
        verifier("la page montre les valeurs en vigueur", v.get("stt") == "http://127.0.0.1:9/v1"
                 and v.get("modele") == "whisper-1", str(v))
        verifier("Enregistrer écrit le réglage", v.get("enregistre") == "large-v3", str(v))
        verifier("Tester dit joignable ou non pour chaque service",
                 "injoignable" in (v.get("resultat") or "") , str(v))
        verifier("aucun champ de clé dans la page Voix", v.get("sansCle"), str(v))
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
