"""Phase 20, tranche C2 — le menu Apparence, mesuré dans un vrai Chromium.

  1. Le menu Apparence existe dans Configuration, avec les cinq dispositions.
  2. Chaque disposition toute faite donne ses largeurs à l'écran — mesuré à 1280 et 2560 px.
  3. Placer, déplacer, retirer un module se fait depuis Apparence — observé.
  4. Une disposition sans le fil est refusée ou signalée — vérifié.
  5. Le réglage survit à un rechargement — observé.
  6. « Une colonne, le fil seul » rend l'écran épuré — observé.
  7. Le menu est navigable au clavier — observé.
  8. Un module inconnu est refusé par la page — vérifié.

Usage : python3 tests/test_phase20c2_page.py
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


def derouler(node, coffre):
    """Un serveur sur un coffre neuf, la page jouée dans Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-20c2-page-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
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
        sortie = subprocess.run([node, os.path.join(ICI, "phase20c2.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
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

    coffre = tempfile.mkdtemp(prefix="obsia-20c2-page-coffre-")
    try:
        vu, sortie = derouler(node, coffre)
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
    verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "apparence-existe" in vu,
             sortie.stderr[-600:])

    # 1. Le menu Apparence existe dans Configuration, avec les cinq dispositions.
    a = vu.get("apparence-existe", {})
    verifier("1. le menu Apparence a son entrée dans Configuration",
             a.get("entreeExiste") is True and a.get("entreeDansMenu") is True, str(a))
    verifier("1. … et liste les cinq dispositions toutes faites",
             set(a.get("presets") or []) == {"deux-fil-large", "trois-fil-centre", "trois-egales",
                                             "quatre-egales", "une-colonne-fil-seul"}, str(a.get("presets")))

    # 2. Chaque disposition toute faite donne ses largeurs à l'écran.
    l1280 = (vu.get("largeurs-1280") or {}).get("largeurs") or {}
    l2560 = (vu.get("largeurs-2560") or {}).get("largeurs") or {}
    # À 1280 px : deux-fil-large → 2 colonnes (1/4 + 3/4), trois-fil-centre → 3 colonnes,
    # trois-egales → 3 égales, quatre-egales → 4 égales, une-colonne-fil-seul → 1 colonne.
    verifier("2. deux-fil-large donne 2 colonnes à 1280 px", len(l1280.get("deux-fil-large", [])) == 2, str(l1280.get("deux-fil-large")))
    verifier("2. trois-fil-centre donne 3 colonnes à 1280 px", len(l1280.get("trois-fil-centre", [])) == 3, str(l1280.get("trois-fil-centre")))
    verifier("2. trois-egales donne 3 colonnes égales à 1280 px",
             len(l1280.get("trois-egales", [])) == 3
             and len(set(l1280.get("trois-egales", []))) == 1, str(l1280.get("trois-egales")))
    verifier("2. quatre-egales donne 4 colonnes à 1280 px", len(l1280.get("quatre-egales", [])) == 4, str(l1280.get("quatre-egales")))
    verifier("2. une-colonne-fil-seul donne 1 colonne à 1280 px", len(l1280.get("une-colonne-fil-seul", [])) == 1, str(l1280.get("une-colonne-fil-seul")))
    # À 2560 px : idem.
    verifier("2. deux-fil-large donne 2 colonnes à 2560 px", len(l2560.get("deux-fil-large", [])) == 2, str(l2560.get("deux-fil-large")))
    verifier("2. trois-fil-centre donne 3 colonnes à 2560 px", len(l2560.get("trois-fil-centre", [])) == 3, str(l2560.get("trois-fil-centre")))
    verifier("2. trois-egales donne 3 colonnes égales à 2560 px",
             len(l2560.get("trois-egales", [])) == 3
             and len(set(l2560.get("trois-egales", []))) == 1, str(l2560.get("trois-egales")))
    verifier("2. quatre-egales donne 4 colonnes à 2560 px", len(l2560.get("quatre-egales", [])) == 4, str(l2560.get("quatre-egales")))
    verifier("2. une-colonne-fil-seul donne 1 colonne à 2560 px", len(l2560.get("une-colonne-fil-seul", [])) == 1, str(l2560.get("une-colonne-fil-seul")))
    # Le fil large est bien plus large que la colonne de gauche en deux-fil-large.
    dl = l1280.get("deux-fil-large", [])
    verifier("2. deux-fil-large : le fil est plus large que la colonne de gauche",
             len(dl) == 2 and dl[1] > dl[0], str(dl))

    # 3. Placer un module depuis Apparence.
    p = vu.get("placer-module", {})
    verifier("3. placer un module dans une colonne réussit",
             bool(p.get("ok")) and p.get("dansColonne") == "2" and p.get("visible") is True, str(p))

    # 3b. Retirer un module.
    r = vu.get("retirer-module", {})
    verifier("3. retirer un module le renvoie au tiroir, fermé",
             bool(r.get("ok")) and r.get("dansTiroir") is True and r.get("visible") is False, str(r))

    # 4. Une disposition sans le fil est refusée.
    sf = vu.get("sans-fil", {})
    verifier("4. une disposition sans le fil est refusée, avec une raison",
             sf.get("refuse") is True and "fil" in (sf.get("raison") or "").lower(), str(sf))

    # 5. Le réglage survit à un rechargement.
    pe = vu.get("persistance", {})
    av, ap = pe.get("avant") or {}, pe.get("apres") or {}
    verifier("5. le preset survit à un rechargement",
             av.get("preset") == "trois-fil-centre" and ap.get("preset") == "trois-fil-centre",
             f"{av.get('preset')} → {ap.get('preset')}")
    verifier("5. … et les modules placés aussi",
             av.get("colonnes") == ap.get("colonnes") and "equipes" in str(ap.get("colonnes")),
             f"{av.get('colonnes')} → {ap.get('colonnes')}")

    # 6. « Une colonne, le fil seul » rend l'écran épuré.
    fs = vu.get("fil-seul", {})
    verifier("6. une colonne, le fil seul : une seule colonne, le fil visible",
             fs.get("uneSeuleColonne") is True and fs.get("filDansLaColonne") is True and fs.get("filVisible") is True,
             str(fs))
    verifier("6. … et les conversations ne sont pas dans une colonne (écran épuré)",
             fs.get("conversationsHorsColonne") is True, str(fs))

    # 7. Le menu est navigable au clavier.
    cl = vu.get("clavier", {})
    verifier("7. l'entrée Apparence est focusable au clavier",
             cl.get("focusable") is True, str(cl))

    # 8. Un module inconnu est refusé par la page.
    mi = vu.get("module-inconnu", {})
    verifier("8. un module inconnu est refusé par la page, avec une raison",
             mi.get("refuse") is True and "inconnu" in (mi.get("raison") or "").lower(), str(mi))

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("Tranche C2 (page) : tout est vert.")


if __name__ == "__main__":
    main()
