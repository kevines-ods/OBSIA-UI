"""La page d'un sous-agent (2026-11-16), dans un vrai Chromium.

  1. Dans le formulaire de création d'un sous-agent, `modele-local` arrive
     grisé avec sa raison ; un MCP ordinaire reste cochable — la case
     interdite est visible, même sur téléphone.
  2. Un nom déjà pris s'affiche près du champ nom, dans la vue, formulaire
     ouvert, focus au champ ; la frappe efface l'alerte.
  3. L'édition d'une version existante vers un nom déjà pris donne la même
     alerte.

Usage : python3 tests/test_interdits_nom_page.py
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

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


AGENT_MD = """---
name: assistant
description: Agent de test.
read_only: true
mcp:
  - modele-local
  - searxng
---

# assistant de test
"""


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    racine = tempfile.mkdtemp(prefix="obsia-interdits-page-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(fiches)
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)
    for nom, permission in (("modele-local", "normal"), ("searxng", "elevated")):
        with open(os.path.join(fiches, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nkind: mcp\nname: {nom}\ndescription: Le serveur {nom}.\ntransport: stdio\npermission: {permission}\n---\n\n# {nom}\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            "modele-local": {"type": "stdio", "command": "python3", "args": ["-m", "modele_local"]},
            "searxng": {"type": "stdio", "command": "python3", "args": ["-m", "searxng"]},
        }}, f)
    bin = os.path.join(racine, "bin")
    os.makedirs(bin)
    # Sorti aussitôt : la page sonde ce pont au chargement des versions, et
    # un pont qui se tait sans fin tiendrait le formulaire Eve pendant sa
    # sonde — ici, il refuse vite.
    with open(os.path.join(bin, "opencode"), "w") as f:
        f.write("#!/bin/sh\nexit 1\n")
    os.chmod(os.path.join(bin, "opencode"), 0o755)

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": bin + os.pathsep + os.environ.get("PATH", ""), "OBSIA_UI_TERMINAL": "",
        "OBSIA_UI_STT_URL": "", "OBSIA_UI_TTS_URL": "",
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
        # Le faux opencode reste trouvable pendant les requêtes : le serveur
        # relit les outils à chaque appel (agents_cli.detecter), et une machine
        # sans opencode installé refuserait « acp:opencode ».
        os.environ["PATH"] = bin + os.pathsep + avant.get("PATH", "")
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    try:
        # Deux sous-agents existants : « doublon » pour la création, « autre »
        # pour l'édition.
        for nom in ("doublon", "autre"):
            req = urllib.request.Request(
                f"{base}/versions", method="POST",
                data=json.dumps({"nom": nom, "agent": "assistant", "outil": "acp:opencode",
                                 "modele": "", "niveau": "confiance", "catalogue": "sous-agent"}).encode(),
                headers={"Authorization": "Bearer j", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as rep:
                verifier(f"le sous-agent « {nom} » existe pour l'épreuve", rep.status == 201)
        # Les captures de preuve : dans le dossier de la machine, pas de la CI.
        captures = os.environ.get("OBSIA_CAPTURES") or os.path.join(tempfile.gettempdir(), "obsia-interdits-captures")
        sortie = subprocess.run(
            [node, os.path.join(ICI, "interdits_nom.mjs"), f"{base}/?token=j"],
            capture_output=True, text=True, timeout=240,
            env={**os.environ, "OBSIA_CAPTURES": captures})
        for nom in ("bureau-mcp-interdits-grises", "bureau-nom-deja-pris",
                    "telephone-mcp-interdits-grises", "telephone-nom-deja-pris"):
            verifier(f"capture {nom}.png", os.path.exists(os.path.join(captures, f"{nom}.png")))
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(racine, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    if sortie.returncode != 0 or "edition:alerte" not in vu:
        print(sortie.stdout[-2000:])
        print(sortie.stderr[-2000:])
    verifier("la page s'est déroulée jusqu'au bout",
             sortie.returncode == 0 and "edition:alerte" in vu)
    for ecran in ("bureau", "telephone"):
        g = vu.get(f"{ecran}:grises", {})
        verifier(f"{ecran} : le formulaire d'un sous-agent dit son catalogue",
                 g.get("blocVisible") and g.get("catalogue") == "sous-agent", str(g))
        verifier(f"{ecran} : modele-local grisé, raison affichée",
                 g.get("interditGrise") and g.get("interditDit"), str(g))
        verifier(f"{ecran} : searxng reste cochable", g.get("ordinaireCochable"), str(g))
        verifier(f"{ecran} : la case interdite est visible sans défilement",
                 g.get("interditVisible") and g.get("champNomVisible"), str(g))
        # Correctif du 2026-11-16 : nom d'un MCP sur une ligne à côté de sa
        # case, la raison dessous — petite et en retrait.
        ac = g.get("alignementCase", {})
        verifier(f"{ecran} : le nom « modele-local » tient sur une ligne à côté de sa case",
                 ac.get("nomUneLigne") and ac.get("caseEtNomMemeLigne"), str(ac))
        verifier(f"{ecran} : la raison est dessous, petite et en retrait",
                 ac.get("raisonDessous") and ac.get("raisonEnRetrait") and ac.get("raisonPetite"), str(ac))
        verifier(f"{ecran} : la case ne déborde pas du panneau",
                 ac.get("dansLePanneau"), str(ac))
        verifier(f"{ecran} : pas d'alerte au départ", g.get("alerteVideAuDepart"), str(g))
        a = vu.get(f"{ecran}:alerte", {})
        verifier(f"{ecran} : nom déjà pris — alerte près du champ, dans la vue",
                 a.get("visible") and a.get("dansLaVue") and a.get("presDuChamp")
                 and a.get("aligneeAuChamp"), str(a))
        verifier(f"{ecran} : l'alerte dit « s'appelle déjà »",
                 a.get("ditDejaPris"), str(a))
        verifier(f"{ecran} : le formulaire reste ouvert, focus au champ, nom gardé",
                 a.get("formulaireOuvert") and a.get("focusAuChamp") and a.get("nomGarde"), str(a))
        # Correctif du 2026-11-16 : le champ et l'alerte ne débordent plus à
        # droite du panneau — rien de coupé au bord du téléphone.
        verifier(f"{ecran} : le champ et l'alerte restent dans le panneau",
                 a.get("champEtAlerteDansLePanneau"), str(a))
        e = vu.get(f"{ecran}:effacee", {})
        verifier(f"{ecran} : la frappe efface l'alerte", e.get("effaceeALaFrappe"), str(e))
    ea = vu.get("edition:alerte", {})
    verifier("édition : renommer vers un nom déjà pris donne la même alerte",
             ea.get("visible") and ea.get("ditDejaPris") and ea.get("formulaireOuvert"), str(ea))

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        return 1
    print("Page des interdits et du nom pris : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(issue if issue else (1 if ECHECS else 0))
