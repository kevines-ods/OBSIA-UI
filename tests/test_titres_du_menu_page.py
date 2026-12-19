"""Chantier « le menu Conversations », tranche M1 (US-100, US-108) — la
hiérarchie des titres du module Conversations, mesurée dans un vrai Chromium,
au bureau (1280 px) et au téléphone (390 px).

  1. Le titre de section est plus grand que le nom d'une conversation, lui-même
     plus grand que l'horodatage (avant : titre et horodatage à .72rem).
  2. Le titre est en Space Grotesk 600, de la couleur du texte (pas du second
     plan), souligné d'un trait.
  3. « Sessions » vient avant « Chantiers en cours » (US-108).
  4. L'horodatage est une donnée : JetBrains Mono, en second plan (DESIGN §2).
  5. Relecture #345 : le trait du titre a la couleur de --line-strong ; sous un
     chantier à plusieurs conversations, l'horodatage déplié reste plus petit
     que le nom, en JetBrains Mono et en second plan.
  6. M1b (US-109) : le titre du module « Conversations » est un titre (Space
     Grotesk 700, couleur du texte, pas en capitales) plus grand que ceux des
     sections ; une session porte son horodatage, plus petit que son nom ; un
     nom long passe à la ligne au lieu d'être coupé ; le texte d'un horodatage
     commence au même endroit que celui du nom qu'il suit, sans vide entre
     eux au téléphone, où le nom garde pourtant ses 44 px de cible.

Usage : python3 tests/test_titres_du_menu_page.py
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

CARNET = """---
projet: alpha
agent: assistant
statut: en cours
---

# Carnet — alpha
"""


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-m1-titres-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    dossier_carnets = os.path.join(coffre, "PROJETS", "alpha", "carnets")
    os.makedirs(dossier_carnets)
    with open(os.path.join(dossier_carnets, "2026-10-25-alpha.md"), "w", encoding="utf-8") as f:
        f.write(CARNET)
    return coffre


def derouler(node, coffre):
    """Un serveur sur le coffre + un faux serveur OpenAI, la page jouée dans
    Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-m1-titres-donnees-")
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
            [node, os.path.join(ICI, "titres_du_menu.mjs"),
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


def controler(largeur, m):
    titres = [t for t in (m.get("titres") or []) if t]
    nom, heure = m.get("nom") or {}, m.get("heure") or {}
    verifier(f"{largeur} : les mesures sont là (deux titres, un nom, un horodatage)",
             len(titres) >= 2 and nom and heure, f"titres={len(titres)}, nom={bool(nom)}, heure={bool(heure)}")
    if not (titres and nom and heure):
        return
    verifier(f"1. {largeur} : titre > nom > horodatage (US-100)",
             all(t["taille"] > nom["taille"] for t in titres) and nom["taille"] > heure["taille"],
             f"titres={[t['taille'] for t in titres]}, nom={nom['taille']}, heure={heure['taille']}")
    verifier(f"2. {largeur} : titre en Space Grotesk 600, couleur du texte, souligné (US-100)",
             all("Space Grotesk" in t["famille"] and int(t["graisse"]) >= 600
                 and t["couleur"] == m.get("couleurTexte") and t["trait"] >= 1 for t in titres),
             f"titres={[(t['famille'][:20], t['graisse'], t['couleur'], t['trait']) for t in titres]}, "
             f"texte={m.get('couleurTexte')}")
    verifier(f"4. {largeur} : horodatage en JetBrains Mono (donnée, DESIGN §2)",
             "JetBrains Mono" in heure["famille"], f"famille={heure['famille']}")
    verifier(f"5a. {largeur} : trait du titre couleur --line-strong (relecture #345)",
             all(t["couleurTrait"] == m.get("couleurTraitAttendue") for t in titres),
             f"traits={[t['couleurTrait'] for t in titres]}, attendu={m.get('couleurTraitAttendue')}")
    nd, hd = m.get("nomDeplie") or {}, m.get("heureDepliee") or {}
    verifier(f"5b. {largeur} : horodatage déplié < nom déplié, mono, second plan (relecture #345)",
             nd and hd and hd["taille"] < nd["taille"] and "JetBrains Mono" in hd["famille"]
             and hd["couleur"] == heure["couleur"],
             f"nom={nd.get('taille')}, heure={hd.get('taille')}, famille={hd.get('famille')}, "
             f"couleur={hd.get('couleur')}, attendue={heure['couleur']}")
    tm, hs, lg = m.get("titreModule") or {}, m.get("heureSession") or {}, m.get("long") or {}
    verifier(f"6a. {largeur} : titre du module en Space Grotesk 700, couleur du texte, sans capitales (US-109)",
             tm and "Space Grotesk" in tm["famille"] and int(tm["graisse"]) >= 700
             and tm["couleur"] == m.get("couleurTexte") and m.get("casse") == "none"
             and all(tm["taille"] > t["taille"] for t in titres),
             f"titre={tm.get('famille', '')[:20]}, {tm.get('graisse')}, {tm.get('taille')} px, "
             f"{tm.get('couleur')}, casse={m.get('casse')}")
    verifier(f"6b. {largeur} : une session porte son horodatage, mono, plus petit que son nom (US-109)",
             hs and hs["taille"] < nom["taille"] and "JetBrains Mono" in hs["famille"] and hs["couleur"] == heure["couleur"],
             f"heure={hs.get('taille')}, famille={hs.get('famille')}, couleur={hs.get('couleur')}")
    verifier(f"6c. {largeur} : un nom long passe à la ligne, sans être coupé (US-109)",
             lg and lg["espace"] != "nowrap" and not lg["deborde"] and lg["lignes"] >= 2, f"long={lg}")
    verifier(f"6d. {largeur} : le panneau est visible pour mesurer l'alignement", m.get("visible"))
    for cle, quoi in (("alignSession", "session"), ("alignChantier", "chantier")):
        al = m.get(cle) or {}
        verifier(f"6e. {largeur} : horodatage d'une {quoi} aligné sur son nom (US-109)",
                 al.get("nom") is not None and al.get("heure") is not None and abs(al["nom"] - al["heure"]) <= 1,
                 f"début du nom={al.get('nom')}, de l'horodatage={al.get('heure')}")
    blocs = m.get("blocs") or []
    verifier(f"6f. {largeur} : pas de vide entre un nom et son horodatage (US-109)",
             blocs and all(b["vide"] <= 4 for b in blocs),
             f"vides={[round(b['vide']) for b in blocs]}, hauteurs des noms={[round(b['hauteurNom']) for b in blocs]}")
    noms = [t["texte"] for t in titres]
    verifier(f"3. {largeur} : « Sessions » avant « Chantiers en cours » (US-108)",
             "Sessions" in noms and "Chantiers en cours" in noms
             and noms.index("Sessions") < noms.index("Chantiers en cours"), f"ordre={noms}")


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie = derouler(node, coffre)
        if sortie.returncode != 0:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout",
                 sortie.returncode == 0 and "telephone" in vu, f"returncode={sortie.returncode}")
        controler("bureau", vu.get("bureau", {}))
        controler("téléphone", vu.get("telephone", {}))
    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
