"""La lecture et la dictée dans la page (2026-12-24), jouées dans un vrai Chromium.

  1. Une lecture en préparation bloque les autres : un second appui, ou un
     appui après un nouveau rendu du fil, n'envoie rien.
  2. Le son prêt, les boutons se libèrent ; une nouvelle lecture arrête celle
     qui se joue : jamais deux voix à la fois.
  3. Un échec retire « Préparation… » ou « Transcription en cours… », laisse la
     raison dans la zone de refus, et permet de réessayer.
  4. Une connexion figée se libère seule, et un son tardif ne se joue pas.
  5. Une lecture ne retire que son propre message, pas celui de la dictée.

Usage : python3 tests/test_voix_page.py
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
    coffre = tempfile.mkdtemp(prefix="obsia-voix-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def derouler(node, coffre):
    """Un serveur sur le coffre + un faux serveur OpenAI, la page jouée dans
    Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-voix-page-donnees-")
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
            [node, os.path.join(ICI, "voix_page.mjs"),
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
        complet = sortie.returncode == 0 and "connexion-figee" in vu
        if not complet:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout", complet)
        a = vu.get("attente", {})
        verifier("au repos, « Écouter » est actif sur chaque réponse", a.get("avant") == [False, False], str(a))
        verifier("quatre appuis pendant la préparation : une seule demande", a.get("demandes") == 1, str(a))
        verifier("pendant la préparation, tous les « Écouter » sont grisés", a.get("pendant") == [True, True], str(a))
        verifier("ils le restent quand le fil se redessine", a.get("redessine") == [True, True], str(a))
        verifier("la préparation se dit", a.get("etat") == "Préparation de la lecture…", str(a))
        j = vu.get("lecture", {})
        verifier("le son prêt se joue", j.get("joue") == [True], str(j))
        verifier("les boutons se libèrent et le message part", j.get("grises") == [False, False]
                 and j.get("etat") == "", str(j))
        r = vu.get("remplace", {})
        verifier("une nouvelle lecture arrête la précédente dès l'appui", r.get("nouvelles") == 1
                 and r.get("pendant") == [False], str(r))
        verifier("une seule voix à la fois", r.get("joue") == [False, True], str(r))
        e = vu.get("lecture-en-echec", {})
        verifier("lecture en échec : « Préparation… » part, la raison reste", e.get("pendant") == "Préparation de la lecture…"
                 and e.get("etat") == "" and "muette" in (e.get("refus") or ""), str(e))
        verifier("lecture en échec : on peut réessayer", e.get("grises") == [False, False]
                 and e.get("relance") == 1, str(e))
        verifier("connexion coupée : rien ne reste bloqué",
                 e.get("apresCoupure") == {"etat": "", "grises": [False, False]}, str(e))
        d = vu.get("dictee-en-echec", {})
        verifier("dictée en échec : « Transcription en cours… » part, la raison reste",
                 d.get("pendant") == "Transcription en cours…" and d.get("etat") == ""
                 and "muette" in (d.get("refus") or ""), str(d))
        verifier("dictée en échec : le message déjà tapé reste", d.get("champ") == "déjà tapé", str(d))
        m = vu.get("message-d-un-autre", {})
        verifier("une lecture en échec laisse le message de la dictée", m.get("etat") == "Parlez…", str(m))
        c = vu.get("connexion-figee", {})
        verifier("connexion figée : les boutons se libèrent seuls", c.get("pendant") == [True, True]
                 and c.get("grises") == [False, False] and c.get("etat") == "", str(c))
        verifier("connexion figée : la raison se dit", "pas répondu à temps" in (c.get("refus") or ""), str(c))
        verifier("connexion figée : un son tardif ne se joue pas", c.get("sonTardif") == 0, str(c))
        verifier("connexion figée : la dictée se libère aussi", c.get("dictee") == "", str(c))
        verifier("son figé en route : les boutons se libèrent", c.get("corpsFige") == [False, False], str(c))
        verifier("une pièce jointe n'est pas coupée par la limite de la voix",
                 c.get("piece") == {"partie": True, "refus": ""}, str(c))
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
