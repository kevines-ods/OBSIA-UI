"""Phase 20, tranche C1 — le registre complété, mesuré dans un vrai Chromium.

  1. Une déclaration sans chargeur est refusée, avec un message qui nomme le
     module ; chaque module existant déclare le sien.
  2. Le terminal est déclaré au registre : son entrée est dans Configuration,
     il s'ouvre en tiroir, son shell répond, l'écran se rejoue à la
     réouverture ; Échap tapé dans sa saisie reste au shell.
  3. Un module placé est chargé à son arrivée à l'écran, et son entrée dit
     vrai : elle ne prétend ni l'ouvrir ni le fermer. Un module en tiroir
     garde son entrée qui bascule, état lisible.
  4. Sur un coffre sans agents, « Créer la version » est inactif et dit
     pourquoi.

Usage : python3 tests/test_registre_des_modules_page.py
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
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def derouler(node, coffre, avec_agent):
    """Un serveur sur un coffre neuf, la page jouée dans Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-20c1-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    if avec_agent:
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "OBSIA_UI_TERMINAL": "1",
                       "SHELL": "/bin/sh"})
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        # La suite rend l'environnement tel qu'elle l'a trouvé (remarque R5).
        os.environ.clear()
        os.environ.update(avant)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    try:
        sortie = subprocess.run([node, os.path.join(ICI, "phase20c1.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j",
                                 "plein" if avec_agent else "vide"],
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
    node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        sys.exit(1)

    coffre = tempfile.mkdtemp(prefix="obsia-20c1-coffre-")
    try:
        vu, sortie = derouler(node, coffre, avec_agent=True)
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
    verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "place" in vu, sortie.stderr[-600:])

    r = vu.get("registre", {})
    verifier("1. une déclaration sans chargeur est refusée, le message nomme le module",
             "sans-chargeur" in (r.get("refus") or "") and "chargeur" in (r.get("refus") or ""), str(r.get("refus")))
    verifier("1. … et aucune entrée ne naît du refus", r.get("entreeCreee") is False, str(r.get("entreeCreee")))
    modules = {m.get("id"): m for m in r.get("modules") or []}
    attendus = ("conversations", "fil", "contexte", "mcp", "equipes", "agents", "appairage", "fournisseurs",
                "fichiers", "chantiers", "terminal")
    verifier("1. chaque module existant déclare son chargeur",
             all(modules.get(i, {}).get("charger") == "function" for i in attendus), str(r.get("modules")))

    t = vu.get("terminal", {})
    o = t.get("ouvert") or {}
    verifier("2. le terminal a son entrée dans Configuration, plus dans la barre du haut",
             (o.get("entree") or {}).get("dansLeMenu") is True and t.get("barreDuHaut") is False, str(o.get("entree")))
    verifier("2. le terminal s'ouvre en tiroir", o.get("visible") is True and o.get("dansLeTiroir") is True, str(o))
    verifier("2. son shell répond (le flux arrive à l'écran)", "c1-21" in ((t.get("shell") or {}).get("texte") or ""),
             ((t.get("shell") or {}).get("texte") or "")[-200:])
    verifier("2. Échap tapé dans la saisie du terminal reste au shell — le tiroir ne se referme pas",
             (t.get("echap") or {}).get("visible") is True, str(t.get("echap")))
    verifier("2. le ✕ range le terminal", (t.get("range") or {}).get("visible") is False, str(t.get("range")))
    verifier("2. rouvert, l'écran se rejoue — ce qui s'est dit est encore là",
             (t.get("rejeu") or {}).get("visible") is True and "c1-21" in ((t.get("rejeu") or {}).get("texte") or ""),
             ((t.get("rejeu") or {}).get("texte") or "")[-200:])

    verifier("2. le ✕ du tiroir coupe aussi le flux du terminal (relecture #74, constat 2)",
             t.get("fluxApresCroix") is True, str(t.get("fluxApresCroix")))
    c = vu.get("course", {})
    verifier("2. refermé pendant son chargement, le terminal ne se rouvre pas seul (relecture #74, constat 1)",
             c.get("visible") is False and c.get("tiroirOuvert") is False, str(c)[:300])
    verifier("2. … et son flux n'est pas resté ouvert", c.get("flux") == "coupé", str(c.get("flux")))

    ro = vu.get("reouverture", {})
    verifier("3. ouvert, rangé, rouvert pendant le chargement : le module est ouvert (contre-relecture #74, A)",
             ro.get("visible") is True and ro.get("fermes") == 1, str(ro)[:300])
    rt = vu.get("retrait", {})
    verifier("2. placé puis retiré par la disposition pendant son chargement : il reste rangé, flux coupé (contre-relecture #74, B)",
             rt.get("visible") is False and rt.get("flux") == "coupé" and rt.get("tiroirOuvert") is False, str(rt)[:300])

    p = vu.get("place", {})
    pl = p.get("place") or {}
    verifier("3. un module placé est chargé à son arrivée à l'écran",
             pl.get("visible") is True and pl.get("dansUneColonne") is True
             and "Le coffre ne déclare aucun serveur MCP." in (pl.get("texte") or ""), str(pl)[:300])
    em = (p.get("placeMenu") or {}).get("entree") or {}
    verifier("3. l'entrée d'un module placé dit qu'il est placé, sans prétendre l'ouvrir ni le fermer",
             em.get("etat") == "place" and em.get("pressed") is None and "placé" in (em.get("texte") or ""), str(em))
    ac = p.get("placeApresClic") or {}
    verifier("3. la choisir ne le ferme pas : il reste dans sa colonne", ac.get("visible") is True and ac.get("dansUneColonne") is True, str(ac)[:300])
    ta = (p.get("tiroirAvant") or {}).get("entree") or {}
    to = p.get("tiroirOuvert") or {}
    verifier("3. un module en tiroir : son entrée bascule, état lisible",
             ta.get("pressed") == "false" and (to.get("entree") or {}).get("pressed") == "true"
             and to.get("visible") is True and to.get("dansLeTiroir") is True, f"{ta} → {to.get('entree')}")

    coffre_vide = tempfile.mkdtemp(prefix="obsia-20c1-vide-")
    try:
        vu_vide, sortie_vide = derouler(node, coffre_vide, avec_agent=False)
    finally:
        shutil.rmtree(coffre_vide, ignore_errors=True)
    c = vu_vide.get("creer-version", {})
    verifier("4. coffre sans agents : « Créer la version » est inactif", c.get("desactive") is True, str(c) + sortie_vide.stderr[-300:])
    verifier("4. … et dit pourquoi, à côté du bouton",
             c.get("raisonVisible") is True and "aucun agent" in (c.get("raison") or ""), str(c))

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("Tranche C1 : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
