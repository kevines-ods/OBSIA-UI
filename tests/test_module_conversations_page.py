"""Phase 24, tranche E3 — le module Conversations liste le réel (US-68),
mesuré dans un vrai Chromium. US-68 amendée par US-73 (phase 25, tranche F1,
2026-10-25) : « Chantiers en cours » liste les chantiers du coffre, pas la
dernière session de chaque chantier.

  1. « Sessions » ne liste que les sessions sans chantier.
  2. « Chantiers en cours » liste les chantiers du coffre, le nom du chantier
     en titre (US-73) ; le bouton porte data-chantier et, avec une session,
     data-ouvrir-session — depuis M3 (US-104), une conversation par carnet :
     la seconde demande sur alpha (s3) ramène à la première (s2).
  3. Un clic sur une ligne de « Chantiers en cours » rouvre la dernière
     session du chantier dans le fil.
  4. Une session sous chantier n'apparaît plus dans « Sessions ».
  5. Les lignes « Chantiers en cours » portent renommer et supprimer
     (relecture PR #89, MOYEN 2).
  6. aria-current marque la ligne du chantier de la session ouverte
     (relecture PR #89, MOYEN 3).

Usage : python3 tests/test_module_conversations_page.py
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
    coffre = tempfile.mkdtemp(prefix="obsia-24e3-page-coffre-")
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
    donnees = tempfile.mkdtemp(prefix="obsia-24e3-page-donnees-")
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
            [node, os.path.join(ICI, "phase24e3.mjs"),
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
                 sortie.returncode == 0 and "sessions-creees" in vu,
                 f"returncode={sortie.returncode}")

        cree = vu.get("sessions-creees", {})
        s1, s2, s3 = cree.get("s1"), cree.get("s2"), cree.get("s3")

        # 1. « Sessions » ne liste que les sessions sans chantier.
        ls = vu.get("liste-sessions", {})
        ids_sessions = ls.get("ids") or []
        verifier(
            "1. « Sessions » ne liste que les sessions sans chantier (US-68)",
            s1 in ids_sessions and s2 not in ids_sessions and s3 not in ids_sessions,
            f"ids={ids_sessions}, attendu s1={s1} présent, s2={s2} et s3={s3} absents",
        )

        # 2. US-73 (amende US-68) : « Chantiers en cours » liste les chantiers
        #    du coffre — le nom du chantier en titre. Le bouton porte
        #    data-chantier (l'identité de la ligne) et data-ouvrir-session de
        #    la dernière session (s3, pas s2).
        lc = vu.get("liste-chantiers", {})
        ids_sessions_chantiers = lc.get("idsSession") or []
        ids_chantiers_bruts = lc.get("idsChantier") or []
        titres = lc.get("titres") or []
        verifier(
            "2. « Chantiers en cours » liste les chantiers, nom en titre, dernière session en clic (US-73)",
            s3 == s2 and s3 in ids_sessions_chantiers
            and any(c and "alpha" in c for c in ids_chantiers_bruts)
            and "alpha" in titres,
            f"idsSession={ids_sessions_chantiers}, idsChantier={ids_chantiers_bruts}, "
            f"titres={titres}, attendu s3 = s2 ({s3} / {s2}) présent, titre « alpha »",
        )

        # 3. Un clic sur une ligne de « Chantiers en cours » rouvre la dernière
        #    session du chantier dans le fil.
        clic = vu.get("clic-chantier", {})
        verifier(
            "3. un clic sur « Chantiers en cours » rouvre la dernière session dans le fil (US-73)",
            clic.get("apres") == s3,
            f"avant={clic.get('avant')}, après={clic.get('apres')}, attendu={s3}",
        )

        # 4. Une session sous chantier n'apparaît plus dans « Sessions ».
        sa = vu.get("sessions-apres", {})
        ids_apres = sa.get("ids") or []
        verifier(
            "4. une session sous chantier n'apparaît plus dans « Sessions » (US-68)",
            s1 in ids_apres and s2 not in ids_apres and s3 not in ids_apres,
            f"ids={ids_apres}",
        )

        # 5. Les lignes « Chantiers en cours » portent les gestes renommer et
        #    supprimer (relecture PR #89, MOYEN 2).
        gc = vu.get("gestes-chantiers", {})
        verifier(
            "5. les lignes « Chantiers en cours » portent renommer et supprimer (relecture MOYEN 2)",
            gc.get("nombre", 0) >= 1
            and gc.get("avecRenommer", 0) == gc.get("nombre", 0)
            and gc.get("avecSupprimer", 0) == gc.get("nombre", 0)
            and s3 in (gc.get("idsRenommer") or [])
            and s3 in (gc.get("idsSupprimer") or []),
            f"nombre={gc.get('nombre')}, renommer={gc.get('avecRenommer')}, "
            f"supprimer={gc.get('avecSupprimer')}, s3={s3}",
        )

        # 6. aria-current suit la session choisie (relecture PR #89, MOYEN 3)
        #    — sur le bouton du chantier (US-73), qui porte data-ouvrir-session.
        ac = vu.get("aria-current", {})
        verifier(
            "6. aria-current marque la ligne du chantier de la session ouverte (relecture MOYEN 3)",
            ac.get("ariaCurrentPresent") is True and ac.get("ariaCurrentId") == s3
            and "alpha" in (ac.get("ariaCurrentCarnet") or ""),
            f"courant={ac.get('courant')}, ariaCurrentId={ac.get('ariaCurrentId')}, "
            f"ariaCurrentCarnet={ac.get('ariaCurrentCarnet')}, attendu={s3}",
        )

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
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
