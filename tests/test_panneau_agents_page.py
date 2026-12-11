"""Phase 24, tranche E2 — le panneau Agents se restructure (US-66, US-67),
mesuré dans un vrai Chromium.

  1. Le bouton « Créer une version d'agent » déplie le formulaire de
     création — observé dans Chromium.
  2. Un second clic replie le formulaire.
  3. La liste des versions montre les noms seuls, sans les détails (MCP,
     effort, outil) — observé.
     En création, les MCP de l'agent sont proposés (retour du 2026-11-14).
  4. Un clic sur un nom de version ouvre son édition (formulaire pré-rempli,
     avec le réglage effort et le réglage MCP) — observé. « Annuler » referme
     et efface le marqueur d'édition.
  5. Le bouton « Version par défaut ▾ » ouvre un sous-menu déroulant listant
     les versions — observé.
  6. Le choix dans le sous-menu coche la version et ferme le sous-menu —
     observé, et le défaut part au serveur. Les flèches déplacent le focus
     dans le sous-menu, avec rebouclage — observé.

Usage : python3 tests/test_panneau_agents_page.py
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
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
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
    coffre = tempfile.mkdtemp(prefix="obsia-24e2-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as rep:
        return rep.status, json.loads(rep.read().decode("utf-8"))


def derouler(node, coffre):
    """Un serveur sur le coffre, la page jouée dans Chromium ; rend ce
    qu'elle a émis, plus l'état final du défaut côté serveur."""
    donnees = tempfile.mkdtemp(prefix="obsia-24e2-page-donnees-")
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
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
        sortie = subprocess.run(
            [node, os.path.join(ICI, "phase24e2.mjs"), f"{base}/?token=j"],
            capture_output=True, text=True, timeout=240)
        _, etat = requete("GET", f"{base}/versions", "j")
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
    return vu, sortie, etat


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie, etat = derouler(node, coffre)
        if sortie.returncode != 0:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout",
                 sortie.returncode == 0 and "menu-reouvert" in vu,
                 f"returncode={sortie.returncode}")

        cree = vu.get("versions-creees", {})
        v1, v2 = cree.get("v1"), cree.get("v2")

        # 1. Le bouton « Créer une version d'agent » déplie le formulaire.
        ini = vu.get("initial", {})
        bd = ini.get("boutonDeplier", {})
        verifier(
            "1. le bouton « Créer une version d'agent » existe, en haut du panneau (US-66)",
            bd.get("existe") is True and bd.get("visible") is True
            and "créer une version" in (bd.get("texte") or "").lower(),
            f"existe={bd.get('existe')}, visible={bd.get('visible')}, texte={bd.get('texte')!r}",
        )
        verifier(
            "1b. le formulaire est replié au départ",
            ini.get("formulaireVisible") is False
            and bd.get("ariaExpanded") == "false",
            f"formulaire={ini.get('formulaireVisible')}, aria={bd.get('ariaExpanded')}",
        )
        dep = vu.get("deplie", {})
        verifier(
            "1c. un clic déplie le formulaire de création (US-66)",
            dep.get("formulaireVisible") is True and dep.get("ariaExpanded") == "true"
            and "créer" in (dep.get("titre") or "").lower()
            and "créer" in (dep.get("boutonTexte") or "").lower(),
            f"formulaire={dep.get('formulaireVisible')}, aria={dep.get('ariaExpanded')}, "
            f"titre={dep.get('titre')!r}, bouton={dep.get('boutonTexte')!r}",
        )
        verifier(
            "1d. en création, pas de réglage effort, mais les MCP sont proposés (retour du 2026-11-14)",
            dep.get("effortVisible") is False and dep.get("mcpVisible") is True
            and dep.get("supprimerVisible") is False and dep.get("annulerVisible") is True,
            f"effort={dep.get('effortVisible')}, mcp={dep.get('mcpVisible')}, "
            f"supprimer={dep.get('supprimerVisible')}, annuler={dep.get('annulerVisible')}",
        )

        # 2. Un second clic replie le formulaire.
        rep = vu.get("replie", {})
        verifier(
            "2. un second clic replie le formulaire",
            rep.get("formulaireVisible") is False and rep.get("ariaExpanded") == "false",
            f"formulaire={rep.get('formulaireVisible')}, aria={rep.get('ariaExpanded')}",
        )

        # 3. La liste montre les noms seuls, sans les détails.
        verifier(
            "3. la liste montre les noms seuls des deux versions (US-66)",
            ini.get("listeNoms") == ["assistant (un)", "assistant (deux)"],
            f"noms={ini.get('listeNoms')}",
        )
        verifier(
            # Remplace « pas de geste » : depuis le défaut par agent (2026-12-10),
            # chaque version porte son étoile ☆ (version de départ de son agent,
            # test_defaut_par_agent) ; aucun autre geste dans la liste.
            "3b. la liste ne montre aucun détail : pas de « · », pas de select, pas de case, aucun geste hors l'étoile ☆ (US-66)",
            "·" not in (ini.get("listeTexte") or "")
            and ini.get("listeSelects") == 0 and ini.get("listeCases") == 0
            and all(g in ("☆", "★") for g in (ini.get("listeBoutonsGeste") or [])),
            f"texte={ini.get('listeTexte')!r}, selects={ini.get('listeSelects')}, "
            f"cases={ini.get('listeCases')}, gestes={ini.get('listeBoutonsGeste')}",
        )

        # 4. Un clic sur un nom ouvre son édition, pré-remplie.
        edi = vu.get("edition", {})
        verifier(
            "4. un clic sur un nom ouvre l'édition, pré-remplie (US-66)",
            edi.get("formulaireVisible") is True
            and edi.get("nom") == "assistant (un)"
            and edi.get("agent") == "assistant"
            and edi.get("outil") == "openai_compat"
            and "enregistrer" in (edi.get("boutonTexte") or "").lower()
            and edi.get("supprimerVisible") is True and edi.get("annulerVisible") is True,
            f"formulaire={edi.get('formulaireVisible')}, nom={edi.get('nom')!r}, "
            f"agent={edi.get('agent')!r}, outil={edi.get('outil')!r}, "
            f"bouton={edi.get('boutonTexte')!r}",
        )
        verifier(
            "4b. en édition, le réglage effort est visible (US-66)",
            edi.get("effortVisible") is True and edi.get("effortValeur") == "normal",
            f"effort={edi.get('effortVisible')}, valeur={edi.get('effortValeur')!r}",
        )
        verifier(
            "4d. en édition, le réglage MCP est visible (US-66)",
            edi.get("mcpVisible") is True,
            f"mcp={edi.get('mcpVisible')}",
        )
        ann = vu.get("annule", {})
        verifier(
            "4c. « Annuler » referme le formulaire d'édition",
            ann.get("formulaireVisible") is False,
            f"formulaire={ann.get('formulaireVisible')}",
        )
        verifier(
            "4e. « Annuler » efface le marqueur d'édition (pas d'oracle périmé)",
            ann.get("marqueurEfface") is True,
            f"marqueurEfface={ann.get('marqueurEfface')}",
        )

        # 5. Le bouton « Version par défaut ▾ » ouvre un sous-menu déroulant.
        bdef = ini.get("boutonDefaut", {})
        verifier(
            "5. le bouton « Version par défaut ▾ » existe, et l'ancien sélecteur est parti (US-67)",
            bdef.get("existe") is True and bdef.get("visible") is True
            and "version par défaut" in (bdef.get("texte") or "").lower()
            and ini.get("selectDefautReste") is False,
            f"existe={bdef.get('existe')}, visible={bdef.get('visible')}, "
            f"texte={bdef.get('texte')!r}, selectRestant={ini.get('selectDefautReste')}",
        )
        mo = vu.get("menu-ouvert", {})
        entrees = mo.get("entrees") or []
        verifier(
            "5b. le clic ouvre le sous-menu, qui liste les versions et « aucune » (US-67)",
            mo.get("menuVisible") is True and mo.get("ariaExpanded") == "true"
            and [e.get("texte") for e in entrees] == ["— aucune —", "assistant (un)", "assistant (deux)"],
            f"menu={mo.get('menuVisible')}, aria={mo.get('ariaExpanded')}, "
            f"entrées={[e.get('texte') for e in entrees]}",
        )

        # 6. Le choix coche la version, ferme le sous-menu, et part au serveur.
        mc = vu.get("menu-choix", {})
        verifier(
            "6. le choix coche la version et ferme le sous-menu (US-67)",
            mc.get("menuVisible") is False and mc.get("coche") == "true",
            f"menu={mc.get('menuVisible')}, coche={mc.get('coche')}",
        )
        verifier(
            "6b. le défaut a été enregistré côté serveur",
            etat.get("defaut") == v2,
            f"defaut={etat.get('defaut')!r}, attendu={v2!r}",
        )
        ro = vu.get("menu-reouvert", {})
        coches = [e.get("texte") for e in (ro.get("entrees") or []) if e.get("coche") == "true"]
        verifier(
            "6c. au ré-ouverture, la coche vient du serveur (elle est restée)",
            coches == ["assistant (deux)"],
            f"cochées={coches}",
        )
        mc2 = vu.get("menu-clavier", {})
        verifier(
            "6d. les flèches déplacent le focus dans le sous-menu, avec rebouclage ; Échap referme (US-67)",
            mc2.get("focus") == ["assistant (un)", "assistant (deux)", "— aucune —", "assistant (deux)"]
            and mc2.get("menuVisible") is False,
            f"focus={mc2.get('focus')}, menu={mc2.get('menuVisible')}",
        )
    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for e in ECHECS:
            print(f"  - {e}")
        sys.exit(1)
    print("Phase 24 E2 (page) : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
