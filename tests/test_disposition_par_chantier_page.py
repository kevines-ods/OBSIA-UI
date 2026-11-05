"""Phase 20, tranche D — une disposition par chantier (US-53), mesurée dans un vrai Chromium.

  1. Au chargement, la session courante a la disposition par défaut (propre=false).
  2. Une copie enregistrée pour le chantier alpha s'applique à l'ouverture de
     la session alpha (propre=true).
  3. Un chantier sans copie (delta) a le défaut global (propre=false).
  4. Deux chantiers réglés différemment : rouvrir alpha rend la disposition
     d'alpha, rouvrir delta rend celle de delta.
  5. Modifier l'apparence dans un chantier enregistre la copie **du chantier**
     (le serveur rend la copie avec propre=true à la cible du chantier).
  6. Le bouton « Revenir au défaut » est visible avec une copie propre,
     caché sans.
  7. « Revenir au défaut » efface la copie (le serveur rend propre=false) et
     applique le défaut global à l'écran.
  8. Une session sans chantier enregistre sa copie keyed par la session.
  9. Au téléphone (390 px), l'ordre des modules suit la disposition du
     chantier ouvert (US-54) : « une colonne, le fil seul » ne montre que le fil.
 10. Une alerte de copie corrompue (champ `alerte` du serveur) est dite dans
     la zone de refus.

Usage : python3 tests/test_disposition_par_chantier_page.py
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

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


CARNET = """---
projet: {projet}
agent: {agent}
statut: en cours
---

# Carnet — {projet}
"""

AGENT = """---
name: {nom}
description: un agent
read_only: true
---

Bonjour.
"""


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-20d-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))
    carnets = {}
    maintenant = time.time()
    for dossier, projet, agent, decalage in (
        ("alpha", "alpha", "batisseur", 3000),
        (os.path.join("gamma", "delta"), "delta", "assistant", 0),
    ):
        d = os.path.join(coffre, "0-PROJETS", dossier, "carnets")
        os.makedirs(d, exist_ok=True)
        chemin = os.path.join(d, f"2026-10-20-{projet}.md")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(CARNET.format(projet=projet, agent=agent))
        os.utime(chemin, (maintenant - decalage, maintenant - decalage))
        carnets[projet] = os.path.relpath(chemin, coffre)
    return coffre, carnets["alpha"], carnets["delta"]


def derouler(node, coffre, carnet_alpha, carnet_delta):
    """Un serveur sur le coffre, la page jouée dans Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-20d-page-donnees-")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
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
            [node, os.path.join(ICI, "phase20d.mjs"),
             f"http://127.0.0.1:{srv.server_address[1]}/?token=j", carnet_alpha, carnet_delta],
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
    return vu, sortie


def main():
    node = shutil.which("node")
    coffre, carnet_alpha, carnet_delta = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie = derouler(node, coffre, carnet_alpha, carnet_delta)
        if sortie.returncode != 0:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout",
                 sortie.returncode == 0 and "sessions-creees" in vu,
                 f"returncode={sortie.returncode}")

        # 1. Au chargement : le défaut global, propre=false.
        v = vu.get("chargement-defaut", {})
        verifier("1. au chargement, le défaut global est appliqué",
                 v.get("preset") == "deux-fil-large", str(v))
        verifier("1. … propre=false", v.get("propre") is False, str(v))

        # 2. La copie du chantier alpha s'applique à l'ouverture.
        v = vu.get("chantier-alpha-regle", {})
        verifier("2. ouvrir la session alpha applique la copie du chantier",
                 v.get("preset") == "trois-egales", str(v))
        verifier("2. … propre=true", v.get("propre") is True, str(v))
        verifier("2. … avec les colonnes de la copie",
                 v.get("colonnes") == '[["conversations"],["fil"],["mcp"]]', str(v))

        # 3. Delta sans copie : le défaut global.
        v = vu.get("chantier-delta-defaut", {})
        verifier("3. ouvrir la session delta applique le défaut global",
                 v.get("preset") == "deux-fil-large", str(v))
        verifier("3. … propre=false", v.get("propre") is False, str(v))

        # 4. Deux chantiers réglés différemment.
        v = vu.get("alpha-revient", {})
        verifier("4. rouvrir alpha rend la disposition d'alpha",
                 v.get("preset") == "trois-egales" and v.get("propre") is True, str(v))
        v = vu.get("delta-sa-copie", {})
        verifier("4. rouvrir delta rend la disposition de delta",
                 v.get("preset") == "une-colonne-fil-seul" and v.get("propre") is True, str(v))

        # 5. Modifier l'apparence dans alpha enregistre la copie du chantier.
        v = vu.get("preset-enregistre-par-chantier", {})
        verifier("5. appliquerPreset dans alpha enregistre la copie du chantier",
                 v.get("preset") == "quatre-egales" and v.get("propre") is True, str(v))

        # 6. Le bouton « Revenir au défaut » : visible avec une copie, caché sans.
        v = vu.get("bouton-defaut-visible", {})
        verifier("6. le bouton « Revenir au défaut » existe et est visible avec une copie",
                 v.get("existe") is True and v.get("visible") is True, str(v))
        v = vu.get("bouton-defaut-cache-sans-copie", {})
        verifier("6. … et est caché sans copie propre",
                 v.get("existe") is True and v.get("visible") is False, str(v))

        # 7. « Revenir au défaut » efface la copie et applique le défaut.
        v = vu.get("defaut-restauré", {})
        verifier("7. après le clic, l'écran applique le défaut global",
                 v.get("preset") == "deux-fil-large" and v.get("propre") is False, str(v))
        verifier("7. … et le serveur rend propre=false pour le chantier",
                 v.get("serveurPropre") is False, str(v))

        # 8. Une session sans chantier a sa copie keyed par la session.
        v = vu.get("session-sans-chantier", {})
        verifier("8. modifier l'apparence sans chantier enregistre la copie de la session",
                 v.get("preset") == "trois-fil-centre" and v.get("propre") is True, str(v))

        # 9. Au téléphone, l'ordre suit la disposition du chantier (US-54) :
        #    pas de `.colonne` à 390 px, le fil est directement dans
        #    `#disposition` et visible, les conversations repliées derrière ☰.
        v = vu.get("telephone-ordre-chantier", {})
        verifier("9. au téléphone, le fil du chantier delta est seul à l'écran",
                 v.get("preset") == "une-colonne-fil-seul"
                 and v.get("filDansDisposition") is True
                 and v.get("filVisible") is True
                 and v.get("conversationsRepliees") is True, str(v))

        # 10. Une alerte de copie corrompue est dite.
        v = vu.get("alerte-dite", {})
        verifier("10. une alerte de copie corrompue est dite dans la zone de refus",
                 v.get("annonce") is True, str(v))

        # 11. Un refus 400 (chantier renommé) est dit ET survit à
        #     l'enchaînement, et applique VRAIMENT le défaut global
        #     (relecture #85, M1 + M2).
        v = vu.get("refus-400-avant", {})
        verifier("11. avant le refus, la copie du chantier est affichée",
                 v.get("preset") == "trois-egales", str(v))
        v = vu.get("refus-400", {})
        verifier("11. le refus 400 est dit et survit à l'enchaînement",
                 v.get("annonce") is True, str(v))
        verifier("11. … et le défaut global est vraiment appliqué",
                 v.get("preset") == "deux-fil-large" and v.get("propre") is False, str(v))

        # 12. L'alerte de copie corrompue survit à un rafraîchissement
        #     (tick SSE) : le garde n'est pas posé sur le chemin d'alerte
        #     (relecture #85, M3).
        v = vu.get("alerte-survit-tick", {})
        verifier("12. l'alerte est dite au premier chargement",
                 v.get("apresPremier") is True, str(v))
        verifier("12. … et est ré-annoncée après un tick (le garde n'est pas posé)",
                 v.get("apresTick") is True and v.get("nbAppels", 0) >= 2, str(v))

    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("Tranche D (page) : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
