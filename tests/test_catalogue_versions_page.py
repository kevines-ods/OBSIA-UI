"""T2 — écrans des deux catalogues (Chromium).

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
    coffre = tempfile.mkdtemp(prefix="obsia-catalogue-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    coffre = fabriquer_coffre()
    donnees = tempfile.mkdtemp(prefix="obsia-catalogue-page-donnees-")
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, server, sous_agents
    # 2026-11-25 : un modèle direct est lançable s'il a son bac. La version
    # « sous » (openai_compat) doit rester non lançable pour que la page montre
    # le badge : le chantier du bac est déclaré impossible, avec sa raison.
    sous_agents.chantier_possible = lambda: (False, "bac indisponible (épreuve)")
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
            [node, os.path.join(ICI, "catalogue_versions.mjs"), f"{base}/?token=j"],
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

    ed0 = vu.get("edition-directe-sans-agents", {})
    verifier("premier clic depuis Sous-agents (Agents jamais ouvert) ouvre l'édition",
             ed0.get("formulaireVisible") is True and "modifier" in (ed0.get("titre") or "").lower(),
             f"{ed0}")

    ca = vu.get("creation-apres-edition", {})
    apres = ca.get("apresCreation", {})
    verifier("« Créer un sous-agent » après une édition d'agent réinitialise le formulaire (pas d'édition déguisée)",
             (ca.get("editionOuverte") or {}).get("marqueur")
             and apres.get("marqueur") is None
             and "sous-agent" in (apres.get("titre") or "").lower()
             and apres.get("catalogue") == "sous-agent", f"{ca}")

    menu = vu.get("menu-configuration", {})
    entrees = [e.lower() for e in (menu.get("entrees") or [])]
    verifier("le menu Configuration porte « Agents » et « Sous-agents »",
             any("agents" == e or e == "agents" for e in entrees)
             and any("sous-agents" in e for e in entrees), f"{entrees}")

    ini = vu.get("agents-initial", {})
    verifier("le panneau Agents groupe par agent (sous-menu replié)",
             ini.get("groupes") == ["assistant"] and ini.get("sousMenuCache") is True, f"{ini}")
    verifier("le formulaire porte le choix de catalogue",
             ini.get("catalogueOptions") == ["agent", "sous-agent"], f"{ini.get('catalogueOptions')}")
    verifier("la version par défaut ne liste que le catalogue agent",
             all("sous" != n.strip() for n in (ini.get("menuDefaut") or [])), f"{ini.get('menuDefaut')}")

    dep = vu.get("agents-deplie", {})
    verifier("un clic sur l'agent déplie ses versions, la sous-agent n'y est pas",
             dep.get("sousMenuVisible") is True and any("conv" in n for n in (dep.get("noms") or []))
             and not any("sous" == n.strip() for n in (dep.get("noms") or [])), f"{dep}")

    sa = vu.get("sous-agents", {})
    verifier("la page Sous-agents s'ouvre et ne liste que le catalogue sous-agent",
             sa.get("panneauVisible") is True
             and any("sous" in n for n in (sa.get("noms") or []))
             and not any("conv" == n.strip() for n in (sa.get("noms") or [])), f"{sa}")
    verifier("une version non lançable porte le badge avec la raison",
             sa.get("badgeNonLancable") is True, f"{sa}")

    ed = vu.get("edition-depuis-sous-agents", {})
    verifier("le premier clic sur un nom depuis Sous-agents ouvre l'édition (formulaire pré-rempli)",
             ed.get("formulaireVisible") is True and ed.get("catalogue") == "sous-agent"
             and "modifier" in (ed.get("titre") or "").lower(), f"{ed}")
    verifier("l'édition depuis Sous-agents reste sur la page Sous-agents (pas de bascule sur Agents)",
             ed.get("sousAgentsVisible") is True
             and ed.get("formulaireDansSousAgents") is True
             and "sous-agent" in (ed.get("titre") or "").lower(), f"{ed}")

    cs = vu.get("creation-sous-agent", {})
    verifier("« Créer une version de sous-agent » ouvre le formulaire, catalogue pré-rempli",
             cs.get("formulaireVisible") is True and cs.get("catalogue") == "sous-agent", f"{cs}")
    verifier("la création depuis Sous-agents reste sur la page Sous-agents, titre explicite",
             cs.get("sousAgentsVisible") is True
             and cs.get("formulaireDansSousAgents") is True
             and "sous-agent" in (cs.get("titre") or "").lower(), f"{cs}")

    mb = vu.get("menu-agent-base", {}).get("menu", {})
    verifier("sous-agent : l'agent de base se choisit par le sous-menu des agents du coffre",
             mb.get("visible") is True and "assistant" in (mb.get("groupes") or []), f"{mb}")
    verifier("sous-agent : un clic sur l'agent le choisit et déplie ses versions",
             mb.get("deplie") is True and mb.get("agent") == "assistant", f"{mb}")
    verifier("sous-agent : une version existante sert de modèle (outil repris)",
             mb.get("outilAttendu") is not None and mb.get("outil") == mb.get("outilAttendu"), f"{mb}")
    verifier("sous-agent : le formulaire fermé, le sous-menu se replie",
             mb.get("refermee") is True, f"{mb}")

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
