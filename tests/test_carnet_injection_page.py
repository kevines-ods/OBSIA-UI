#!/usr/bin/env python3
"""Les carnets depuis les chantiers — tranche T3, l'injection (US-88 à US-90,
critère 19), mesurée dans un vrai Chromium.

  I1  « Lancer une discussion » est présent et actif sur le carnet affiché ;
  I2  il ouvre **une** nouvelle conversation, sur l'agent du carnet et rattachée
      à lui ;
  I3  le premier message est l'amorce : chemin du carnet, en-tête, étape en
      cours, et la demande de relire le carnet — pas le carnet entier ;
  I4  critère 19 : l'étape modifiée sur le disque après l'affichage, sans
      recharger, est celle qui part ;
  I5  l'amorce se lit dans le fil (ce que l'on voit est ce que l'agent reçoit) ;
  I6  aucune exception dans la page ;
  I7  un premier tour refusé laisse l'amorce dans la saisie de la conversation
      créée — une seule conversation de plus, rien à recliquer.

Usage : python3 tests/test_carnet_injection_page.py [dossier des captures]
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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


AGENT = "---\nname: {nom}\ndescription: un agent\nread_only: false\n---\n\nBonjour.\n"
CARNET_ID = "0-PROJETS/alpha/carnets/2026-11-02-alpha-cadrage.md"
CARNET = """---
titre: Cadrage du menu
projet: alpha
statut: en cours
agent: batisseur
---

# Cadrage

**Étape en cours** : porte 2 — cadrage, brouillon soumis.

## Corps à ne pas injecter

PHRASE-DU-CORPS qui ne doit pas partir.
"""


def main() -> None:
    node = shutil.which("node")
    if not node:
        verifier("node est disponible", False)
        return
    coffre = tempfile.mkdtemp(prefix="obsia-injection-page-")
    donnees = tempfile.mkdtemp(prefix="obsia-injection-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    for nom in ("batisseur", "assistant"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))
    fichier = os.path.join(coffre, CARNET_ID)
    os.makedirs(os.path.dirname(fichier))
    with open(fichier, "w", encoding="utf-8") as f:
        f.write(CARNET)
    with open(os.path.join(coffre, "0-PROJETS", "alpha", "alpha — résumé.md"), "w", encoding="utf-8") as f:
        f.write("---\ntype: projet\n---\n\n# alpha\n")

    import fake_openai
    serveur_openai, port_openai = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                       "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_openai}",
                       "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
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
        sortie = subprocess.run([node, os.path.join(ICI, "carnet_injection.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j", fichier, CARNET_ID]
                                + sys.argv[1:2],
                                capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    if not vu:
        verifier("le navigateur a rendu ses mesures", False, (sortie.stderr or "")[-400:])
        return

    b = vu.get("bouton") or {}
    verifier("I1 « Lancer une discussion » présent et actif", b.get("present") and b.get("actif"), f"{b}")
    verifier("I1b l'agent du carnet est présélectionné, les autres agents se choisissent",
             b.get("choisi") == "batisseur" and len(b.get("options") or []) > 1, f"{b}")
    l = vu.get("lancee") or {}
    verifier("I2 une nouvelle conversation, sur l'agent du carnet",
             l.get("nombre") == (l.get("avant") or 0) + 1 and l.get("agent") == "batisseur" and l.get("chantier") == CARNET_ID,
             f"{ {k: l.get(k) for k in ('nombre', 'avant', 'agent', 'chantier')} }")
    i = l.get("instruction", "")
    verifier("I3 le premier message est l'amorce, pas le carnet entier",
             i.startswith("Reprise depuis le carnet") and f"`{CARNET_ID}`" in i and "Cadrage du menu" in i
             and "Relis ce carnet" in i and "PHRASE-DU-CORPS" not in i, repr(i[:300]))
    verifier("I4 critère 19 : l'étape modifiée après l'affichage est celle qui part",
             "porte 2" in (b.get("affichee") or "") and "porte 3 — stack, brouillon soumis." in i and "porte 2" not in i,
             f"affichée {b.get('affichee')!r}")
    verifier("I5 l'amorce se lit dans le fil", l.get("filMontre") is True and l.get("carnetFerme") is True, f"{l}")
    if "echec" not in vu:
        print((sortie.stderr or "")[-600:])
    e = vu.get("echec") or {}
    verifier("I7 premier tour refusé : une conversation, l'amorce dans la saisie",
             e.get("nombre") == (e.get("avant") or 0) + 1 and (e.get("saisie") or "").startswith("Reprise depuis le carnet"),
             f"{ {k: e.get(k) for k in ('avant', 'nombre')} } saisie={(e.get('saisie') or '')[:40]!r}")
    erreurs = (vu.get("console") or {}).get("erreurs")
    o = vu.get("ouvrir") or {}
    a = vu.get("autre-agent", {})
    verifier("I10 un autre agent choisi dans le panneau du carnet porte la conversation",
             a.get("voulu") and a.get("agent") == a.get("voulu") and a.get("chantier"), f"{a}")
    verifier("I8 « Ouvrir » un chantier crée une conversation dont le premier message est l'amorce",
             o.get("nombre") == (o.get("avant") or 0) + 1 and o.get("instruction", "").startswith("Reprise depuis le carnet")
             and CARNET_ID in o.get("instruction", ""), f"{o}")
    verifier("I9 l'amorce d'« Ouvrir » cite le résumé du projet",
             "Résumé du projet : `0-PROJETS/alpha/alpha — résumé.md`." in o.get("instruction", ""), f"{o}")
    verifier("I6 aucune exception dans la page", erreurs == [], f"{erreurs}")
    print(f"\n{len(ECHECS)} échec(s)")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
