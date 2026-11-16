"""Les tableaux Markdown des réponses du fil (2026-11-16), dans un vrai
Chromium, fonctions du fil appelées telles quelles.

  1. `| a | b |` + `|---|` se rend en tableau (en-têtes, lignes, texte
     d'avant et d'après gardés) avec les alignements `:---:`/`---:`.
  2. Aucune injection : `<script>` et `<img onerror>` dans une cellule restent
     du texte échappé, rien ne s'exécute.
  3. Le streaming ne saute pas : sans sa ligne de séparation, l'ébauche reste
     du texte ; elle devient un tableau quand la ligne arrive.
  4. La barre échappée `\\|` reste dans sa cellule.
  5. Dans le fil — grand écran et téléphone (390×844) — un tableau large
     défile dans son cadre sans élargir la bulle ni l'écran.

Usage : python3 tests/test_tableaux_markdown.py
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
    return condition


AGENT = """---
name: assistant
description: un agent
read_only: true
---

Bonjour.
"""


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    coffre = tempfile.mkdtemp(prefix="obsia-tableaux-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-tableaux-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
        "OBSIA_UI_TERMINAL": "", "OBSIA_UI_STT_URL": "", "OBSIA_UI_TTS_URL": "",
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
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        captures = os.environ.get("OBSIA_CAPTURES") or os.path.join(tempfile.gettempdir(), "obsia-tableaux-captures")
        sortie = subprocess.run(
            [node, os.path.join(ICI, "tableaux_markdown.mjs"), f"{base}/?token=j"],
            capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    if sortie.returncode != 0 or "telephone:fil" not in vu:
        print(sortie.stdout[-2500:])
        print(sortie.stderr[-2500:])
    verifier("la page s'est déroulée jusqu'au bout",
             sortie.returncode == 0 and "telephone:fil" in vu)

    r = vu.get("rendu", {})
    verifier("le tableau se rend : en-têtes, lignes, texte d'avant et d'après",
             r.get("tablePresente") and r.get("entetes") == ["Élément", "Quantité"]
             and r.get("caseAvant") == "Avant." and r.get("caseApres") == "Après."
             and r.get("lignesCorps") == 2, str(r))
    verifier("les alignements :---: et ---: sont lus",
             r.get("alinEments", [])[:2] == ["left", "right"], str(r))

    inj = vu.get("injection", {})
    verifier("aucun <script> ne s'ajoute à la page", inj.get("scriptsInjectes") == 0, str(inj))
    verifier("aucune image piégée onerror", inj.get("imagesPiegees") == 0, str(inj))
    verifier("le contenu hostile s'affiche en texte, échappé",
             "<script>" in (inj.get("enClair") or "") and "vol(" in (inj.get("enClair") or ""), str(inj))

    st = vu.get("streaming", {})
    verifier("sans sa ligne de séparation, l'ébauche reste du texte",
             st.get("resteTexte") and st.get("texteBrut"), str(st))
    verifier("la ligne de séparation arrivée, c'est un tableau",
             st.get("devientTable"), str(st))

    b = vu.get("barres", {})
    verifier("la barre échappée reste dans sa cellule",
             b.get("uneSeuleBarre") and (b.get("premiere") or "") == "x|y" and b.get("barreEncoreLa"), str(b))

    # Le fil est visible, pas rendu sous le tiroir des modules : les mesures
    # portent sur ce que l'écran montre, et la capture le prouve.
    g = vu.get("bureau:fil", {})
    verifier("bureau : le tiroir des modules est fermé, le fil à l'écran",
             g.get("tiroirFerme") and g.get("filVisible"), str(g))
    verifier("bureau : le tableau du fil a ses en-têtes et ses lignes",
             g.get("tablePresente") and g.get("teteTh") == 12 and g.get("lignesTd") == 2, str(g))
    verifier("bureau : le cadre reste dans la bulle, la bulle dans l'écran",
             g.get("cadreDansLeFil") and g.get("filDansLEcran"), str(g))
    t = vu.get("telephone:fil", {})
    verifier("téléphone : le tiroir des modules est fermé, le fil à l'écran",
             t.get("tiroirFerme") and t.get("filVisible"), str(t))
    verifier("téléphone : le tableau large défile dans son cadre, plus large que lui",
             t.get("cadreScrollable") and t.get("tablePlusLargeQueCadre"), str(t))
    verifier("téléphone : aucune cellule cassée lettre par lettre — en-têtes d'une ligne, mots entiers",
             t.get("entetesUneLigne") and t.get("motLongEntier") and t.get("motsEntiers"), str(t))
    verifier("téléphone : le fil ne s'élargit pas — cadre et bulle dans l'écran",
             t.get("cadreDansLeFil") and t.get("filDansLEcran"), str(t))
    # Bureau : même règle — le tableau ne s'écrase pas ; les colonnes gardent
    # leurs mots.
    verifier("bureau : en-têtes d'une ligne, mots entiers",
             g.get("entetesUneLigne") and g.get("motLongEntier"), str(g))

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        return 1
    print("Tableaux Markdown : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(issue if issue else (1 if ECHECS else 0))
