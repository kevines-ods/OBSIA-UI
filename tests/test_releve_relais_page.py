"""Tranche S5 — la vue du relevé du relais, sur la page Sous-agents (Chromium).

Pendant la semaine de relevé, l'utilisateur voit ce que les sous-agents
joignent sans ouvrir de fichier (critère écrit avant le code) :

  1. le panneau Sous-agents montre la vue discrète : par hôte et port, le
     nombre de connexions, le volume, la première et la dernière vue ;
  2. le refus du relais y est en évidence ;
  3. après un tour (événement `tour_termine` du flux de la conversation), la
     vue montre la connexion nouvelle **sans recharger la page à la main** ;
  4. un journal absent se dit ;
  5. une ligne forgée (horodatage non chaîne, octets non nombres) ne fait
     jamais disparaître les autres : les lignes valides restent, avec leur
     volume juste (revue de la PR n°233).

Usage : python3 tests/test_releve_relais_page.py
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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return bool(condition)


AGENT_ = """---
schema: 1
kind: agent
name: assistant
description: un agent
read_only: false
---

# assistant de test
"""


def ligne(sous_agent, hote, port, montants, descendants, heure, refus=""):
    entree = {"horodatage": f"2026-11-17T{heure}:00+0100", "sous_agent": sous_agent,
              "hote": hote, "port": port, "octets_montants": montants,
              "octets_descendants": descendants, "duree_ms": 500}
    if refus:
        entree["refus"] = refus
    return json.dumps(entree, ensure_ascii=False)


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    coffre = tempfile.mkdtemp(prefix="obsia-releve-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_)
    donnees = tempfile.mkdtemp(prefix="obsia-releve-donnees-")
    journal = os.path.join(donnees, "relais-journal.jsonl")
    with open(journal, "w", encoding="utf-8") as f:
        f.write(ligne("semainiere", "api.mistral.ai", 443, 100, 200, "10:00") + "\n")
        f.write(ligne("semainiere", "api.mistral.ai", 443, 50, 80, "10:05") + "\n")
        f.write(ligne("semainiere", "api.anthropic.com", 443, 30, 40, "10:10") + "\n")
        f.write(ligne("semainiere", "", 0, 0, 0, "10:15", refus="plafond_de_version") + "\n")
        # T3 de la carte réseau : une carte posée n'est ni un refus ni une connexion.
        f.write(json.dumps({"horodatage": "2026-11-17T10:20:00+0100", "sous_agent": "",
                            "hote": "hf.co", "port": 443, "octets_montants": 0,
                            "octets_descendants": 0, "duree_ms": 0,
                            "verdict": "carte_posee"}) + "\n")
        # Revue #233 : des lignes forgées par un dessous (types mensongers).
        # La vue doit les tenir — vue inconnue, volume nul — sans jamais faire
        # disparaître les lignes valides autour d'elles.
        f.write(json.dumps({"horodatage": 123, "sous_agent": "forge", "hote": "forge.example",
                            "port": 443, "octets_montants": "12", "octets_descendants": "34",
                            "duree_ms": 5}) + "\n")
        f.write(json.dumps({"horodatage": [1], "sous_agent": "forge", "hote": "forge.example",
                            "port": 443, "octets_montants": {"n": 7}, "octets_descendants": float("nan"),
                            "duree_ms": 1, "refus": "tete"}) + "\n")

    avant_env = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, server
    from obsia_ui.session import MagasinDeSessions
    magasin = MagasinDeSessions(donnees)
    session = magasin.creer("assistant", "openai_compat", "m")
    magasin._sauvegarder(session)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant_env)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        sortie = subprocess.run(
            [node, os.path.join(ICI, "releve_relais.mjs"), f"{base}/?token=j",
             session.id, journal],
            capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
    mesures = {}
    for l in sortie.stdout.splitlines():
        try:
            m = json.loads(l)
        except ValueError:
            continue
        mesures[m.get("scenario", "")] = m

    if not verifier("l'épreuve de la page a rendu ses mesures",
                    "panneau" in mesures and "apres-tour" in mesures,
                    (sortie.returncode, sortie.stderr[-400:] if sortie.stderr else "")):
        return 1

    panneau = mesures["panneau"]
    texte = panneau.get("texte", "")
    verifier("la vue vit sur la page Sous-agents", panneau.get("visible", False), panneau)
    verifier("les cibles y sont, par hôte et port",
             any("api.mistral.ai:443" == (l or {}).get("cible") for l in panneau.get("lignes", []))
             and any("api.anthropic.com:443" == (l or {}).get("cible") for l in panneau.get("lignes", [])),
             panneau.get("lignes"))
    verifier("les deux connexions de api.mistral.ai:443 se comptent",
             "2" in texte and "api.mistral.ai:443" in texte, texte[:300])
    verifier("le volume se dit (430 octets au total sur la cible la plus vue)",
             "430" in texte, texte[:300])
    verifier("la première et la dernière vue se disent",
             "10:00" in texte and "10:05" in texte, texte[:300])
    verifier("le refus du relais est en évidence",
             panneau.get("refusEnEvidence", 0) >= 1 and "plafond_de_version" in texte,
             (panneau.get("refusEnEvidence"), texte[:200]))

    verifier("une carte posée se dit « carte réseau posée », pas « refus du relais »",
             "carte réseau posée à la personne vers hf.co" in texte
             and "refus du relais (carte_posee)" not in texte, texte[:400])
    verifier("une carte posée ne se compte pas comme une connexion établie",
             "hf.co:443" not in texte, texte[:400])
    verifier("la ligne forgée ne fait pas disparaître les valides : la cible la plus vue est là avec ses 2 connexions",
             "api.mistral.ai:443" in texte and "2 connexions, 430 octets" in texte, texte[:300])
    verifier("la ligne forgée ne grossit aucun volume : 430 + 70 octets, pas plus",
             "1234" not in texte and "340" not in texte.replace("4430", ""), texte[:300])
    verifier("la ligne forgée se tient : vue inconnue, volume nul, sans disparaître",
             "forge.example:443" in texte and "??" not in texte, texte[:300])

    verifier("la limite du relevé se dit, discrète et telle quelle : le bac seul",
             "ne couvre que le bac" in panneau.get("note", "")
             and "réseau direct" in panneau.get("note", ""), panneau.get("note", "")[:150])

    apres = mesures["apres-tour"]
    verifier("après le tour, la connexion nouvelle se voit sans recharger la page",
             apres.get("apres", {}).get("texte", "") != apres.get("avant", {}).get("texte", "")
             and "12:40" in apres.get("apres", {}).get("texte", ""),
             (apres.get("avant", {}).get("texte", "")[:160], apres.get("apres", {}).get("texte", "")[:160]))

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
        return 1
    print("\nrelevé à l'écran : tout passe")
    return 0


if __name__ == "__main__":
    code = main()
    sys.exit(1 if ECHECS else (code or 0))
