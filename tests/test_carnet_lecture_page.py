#!/usr/bin/env python3
"""Les carnets depuis les chantiers — tranche T2, la page (US-86, US-87),
mesurée dans un vrai Chromium, à 1920 px et à 390 px.

  P1  une icône de fichier sur chaque projet qui a des carnets en cours, avec
      leur nombre ; repliée au départ ;
  P2  la déplier liste **les carnets en cours de ce projet seulement**, le plus
      récent d'abord, par leur titre ;
  P3  un clic ouvre le carnet : titre, étape en cours mise en avant, corps ;
      sur grand écran à côté du fil, sur téléphone par-dessus (toute la largeur) ;
  P4  un carnet sans étape le dit (« étape en cours absente ») ;
  P5  « Lancer une discussion » est là, actif (son effet : tranche T3) ;
  P6  Échap le referme ;
  P7  aucune erreur dans la console.

Usage : python3 tests/test_carnet_lecture_page.py [dossier des captures]
"""
from __future__ import annotations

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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


AGENT = "---\nname: batisseur\ndescription: un agent\nread_only: false\n---\n\nBonjour.\n"

CARNETS = {
    "alpha/carnets/2026-11-01-alpha-libre.md": ("Carnet sans étape", "# Notes\n\nUn texte libre, sans étape écrite.\n", 300),
    "alpha/carnets/2026-11-02-alpha-cadrage.md": ("Cadrage du menu", "# Cadrage\n\n**Étape en cours** : porte 2 — cadrage, brouillon soumis.\n\n## Étapes\n\n- 2026-11-02 — ouverture.\n", 100),
    "alpha/carnets/2026-11-03-alpha-clos.md": ("Ancien clos", "# Clos\n", 50),
    "beta/carnets/2026-11-04-beta.md": ("Carnet bêta", "# Bêta\n", 200),
    # Retour de Kev du 2026-11-14 : un nom de projet long poussait les icônes
    # hors de l'écran du téléphone.
    "Test ROCm flux-amd-rocm et local-llm-stack (RX 9060 XT)/carnets/2026-11-05-rocm.md": ("ROCm", "# ROCm\n", 250),
}


def fabriquer_coffre() -> str:
    coffre = tempfile.mkdtemp(prefix="obsia-carnets-page-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "batisseur.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    for relatif, (titre, corps, age) in CARNETS.items():
        chemin = os.path.join(coffre, "0-PROJETS", relatif)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        statut = "clos" if "clos" in relatif else "en cours"
        projet = relatif.split("/")[0]
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(f"---\ntitre: {titre}\nprojet: {projet}\nstatut: {statut}\nagent: batisseur\n---\n\n{corps}")
        instant = time.time() - age
        os.utime(chemin, (instant, instant))
    return coffre


def derouler(node: str, coffre: str, captures: str | None):
    donnees = tempfile.mkdtemp(prefix="obsia-carnets-page-donnees-")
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
        commande = [node, os.path.join(ICI, "carnets_lecture.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j"]
        if captures:
            commande.append(captures)
        sortie = subprocess.run(commande, capture_output=True, text=True, timeout=240)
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


def main() -> None:
    node = shutil.which("node")
    if not node:
        verifier("node est disponible", False)
        return
    captures = sys.argv[1] if len(sys.argv) > 1 else None
    coffre = fabriquer_coffre()
    try:
        vu, sortie = derouler(node, coffre, captures)
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
    if not vu:
        verifier("le navigateur a rendu ses mesures", False, (sortie.stderr or "")[-400:])
        return

    for l in ("1920", "390"):
        b = {x["dossier"]: x for x in (vu.get(f"boutons-{l}") or {}).get("boutons", [])}
        verifier(f"P1 [{l}] icône et nombre de carnets en cours, repliée",
                 b.get("0-PROJETS/alpha", {}).get("compte") == "2" and b.get("0-PROJETS/beta", {}).get("compte") == "1"
                 and b.get("0-PROJETS/alpha", {}).get("deplie") == "false", f"{b}")
        li = vu.get(f"liste-{l}") or {}
        verifier(f"P2 [{l}] les carnets en cours de ce projet seulement, récent d'abord",
                 li.get("deplie") == "true" and li.get("titres") == ["Cadrage du menu", "Carnet sans étape"], f"{li}")
        d = vu.get(f"debord-{l}") or {}
        verifier(f"P8 [{l}] aucun défilement de côté, toutes les icônes dans l'écran",
                 d.get("deborde") is False and d.get("iconesHors") == 0, f"{d}")
        if l == "390":
            verifier("P9 [390] ☰ couvre toute la largeur", d.get("largeurPanneau", 0) >= d.get("viewport", 1) - 1, f"{d}")
        verifier(f"P2 [{l}] la liste est au premier plan, cliquable", (vu.get(f"premier-plan-{l}") or {}).get("atteignable") is True,
                 f"{vu.get(f'premier-plan-{l}')}")
        c = vu.get(f"carnet-ligne-{l}") or {}
        verifier(f"P3 [{l}] le carnet s'ouvre, étape en avant, corps",
                 c.get("visible") and c.get("titre") == "Cadrage du menu"
                 and "porte 2 — cadrage, brouillon soumis." in (c.get("etape") or "") and c.get("corps"), f"{c}")
        if l == "1920":
            verifier("P3 [1920] à côté du fil", c.get("filVisibleACote") is True, f"{c}")
        else:
            verifier("P3 [390] par-dessus le fil, toute la largeur",
                     c.get("largeur", 0) >= c.get("viewport", 1) - 2 and c.get("gauche", 99) <= 1, f"{c}")
        verifier(f"P3 [{l}] le carnet remplace la liste des chantiers dans le tiroir", c.get("listeChantiersAussi") is False, f"{c}")
        a = vu.get(f"carnet-absente-{l}") or {}
        verifier(f"P4 [{l}] un carnet sans étape le dit", a.get("visible") and a.get("absente") and a.get("etape") is None, f"{a}")
        verifier(f"P5 [{l}] « Lancer une discussion », actif",
                 c.get("bouton") == {"texte": "Lancer une discussion", "inactif": False}, f"{c.get('bouton')}")
        verifier(f"P6 [{l}] Échap le referme", (vu.get(f"echap-{l}") or {}).get("ferme") is True)
    erreurs = (vu.get("console") or {}).get("erreurs")
    verifier("P7 aucune erreur dans la console", erreurs == [], f"{erreurs}")
    print(f"\n{len(ECHECS)} échec(s)")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
