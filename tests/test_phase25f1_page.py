"""Phase 25, tranche F1 — « Chantiers en cours » liste le chantier (US-73),
mesuré dans un vrai Chromium.

  1. « Chantiers en cours » liste les chantiers du coffre : une ligne par
     chantier (alpha ET bêta), le nom du chantier en titre — pas le nom de
     la session, pas le nom de l'agent.
  2. La date et l'heure de la dernière session s'affichent sous le nom, au
     format local jj/mm/aaaa hh:mm ; un chantier sans session dit
     « aucune session ».
  3. Les gestes renommer/supprimer ne sont présents que sur les lignes avec
     session — et ils visent la dernière session.
  4. Le tri place le chantier avec la session la plus récente en premier.
  5. Un clic sur un chantier avec session rouvre la dernière session (s3).
  6. aria-current marque la ligne du chantier de la session ouverte.
  7. Un clic sur un chantier sans session ouvre une session neuve sur ce
     chantier.
  8. « Sessions » ne liste toujours que les sessions sans chantier (US-68).

Usage : python3 tests/test_phase25f1_page.py
"""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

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

CARNET_ALPHA = """---
projet: alpha
agent: assistant
statut: en cours
---

# Carnet — alpha
"""

CARNET_BETA = """---
projet: bêta
agent: assistant
statut: en cours
---

# Carnet — bêta
"""


def fabriquer_coffre():
    """Un coffre avec deux chantiers en cours : alpha et bêta (sans session)."""
    coffre = tempfile.mkdtemp(prefix="obsia-25f1-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    for projet, carnet in (("alpha", CARNET_ALPHA), ("bêta", CARNET_BETA)):
        dossier_carnets = os.path.join(coffre, "0-PROJETS", projet, "carnets")
        os.makedirs(dossier_carnets)
        with open(os.path.join(dossier_carnets, f"2026-10-25-{projet}.md"), "w", encoding="utf-8") as f:
            f.write(carnet)
    return coffre


def derouler(node, coffre):
    """Un serveur sur le coffre + un faux serveur OpenAI, la page jouée dans
    Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-25f1-page-donnees-")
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
            [node, os.path.join(ICI, "phase25f1.mjs"),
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


FORMAT_DATE = re.compile(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}")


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

        # 1. « Chantiers en cours » liste les chantiers du coffre : une ligne
        #    par chantier (alpha ET bêta), le nom du chantier en titre.
        lc = vu.get("liste-chantiers", {})
        carnets = lc.get("carnets") or []
        titres = lc.get("titres") or []
        verifier(
            "1. « Chantiers en cours » liste les chantiers, nom du chantier en titre (US-73)",
            lc.get("nombre") == 2
            and any("alpha" in (c or "") for c in carnets)
            and any("beta" in (c or "") or "êta" in (c or "") for c in carnets)
            and any(t == "alpha" for t in titres)
            and any(t and t != "alpha" and "assistant" not in t for t in titres),
            f"nombre={lc.get('nombre')}, carnets={carnets}, titres={titres}",
        )

        # 2. La date et l'heure de la dernière session sous le nom, au format
        #    local ; « aucune session » pour le chantier sans session.
        dates = vu.get("dates-chantiers", {}).get("dates", [])
        ligne_alpha = next((d for d in dates if isinstance(d, dict) and "alpha" in (d.get("carnet") or "")), {})
        ligne_beta = next((d for d in dates if isinstance(d, dict) and ("beta" in (d.get("carnet") or "") or "êta" in (d.get("carnet") or ""))), {})
        verifier(
            "2. la date et l'heure de la dernière session s'affichent, « aucune session » sinon (US-73)",
            bool(FORMAT_DATE.search(ligne_alpha.get("sousTitre") or ""))
            and "aucune session" in (ligne_beta.get("sousTitre") or "").lower(),
            f"alpha={ligne_alpha.get('sousTitre')!r}, bêta={ligne_beta.get('sousTitre')!r}",
        )

        # 3. Les gestes renommer/supprimer ne sont présents que sur les lignes
        #    avec session — et ils visent la dernière session (s3, pas s2).
        gc = vu.get("gestes-chantiers", {}).get("gestes", [])
        g_alpha = next((g for g in gc if isinstance(g, dict) and "alpha" in (g.get("carnet") or "")), {})
        g_beta = next((g for g in gc if isinstance(g, dict) and ("beta" in (g.get("carnet") or "") or "êta" in (g.get("carnet") or ""))), {})
        verifier(
            "3. renommer/supprimer présents seulement avec session, sur la dernière (US-73)",
            g_alpha.get("avecRenommer") is True and g_alpha.get("avecSupprimer") is True
            and g_alpha.get("idRenommer") == s3 and g_alpha.get("idSupprimer") == s3
            and g_beta.get("avecRenommer") is False and g_beta.get("avecSupprimer") is False,
            f"alpha={g_alpha}, bêta={g_beta}, s3={s3}",
        )

        # 4. Le tri : le chantier avec la session la plus récente en premier.
        ordre = vu.get("ordre-chantiers", {}).get("ordre") or []
        verifier(
            "4. le chantier avec la session la plus récente vient en premier (US-73)",
            len(ordre) == 2 and "alpha" in (ordre[0] or ""),
            f"ordre={ordre}",
        )

        # 5. Un clic sur la ligne alpha rouvre la dernière session (s3).
        clic = vu.get("clic-chantier-avec-session", {})
        verifier(
            "5. un clic sur un chantier avec session rouvre la dernière session (US-73)",
            clic.get("apres") == s3,
            f"avant={clic.get('avant')}, après={clic.get('apres')}, attendu={s3}",
        )

        # 6. aria-current marque la ligne du chantier de la session ouverte.
        ac = vu.get("aria-current", {})
        verifier(
            "6. aria-current marque la ligne du chantier de la session ouverte (US-73)",
            ac.get("ariaCurrentPresent") is True and "alpha" in (ac.get("ariaCurrentCarnet") or ""),
            f"courant={ac.get('courant')}, ariaCurrentCarnet={ac.get('ariaCurrentCarnet')}",
        )

        # 7. Un clic sur la ligne bêta (sans session) ouvre une session neuve
        #    sur ce chantier.
        cb = vu.get("clic-chantier-sans-session", {})
        verifier(
            "7. un clic sur un chantier sans session en ouvre une neuve (US-73)",
            cb.get("courant") not in (None, cb.get("avant"))
            and "beta" in (cb.get("chantier") or "") or "êta" in (cb.get("chantier") or ""),
            f"avant={cb.get('avant')}, courant={cb.get('courant')}, chantier={cb.get('chantier')}",
        )

        # 8. « Sessions » ne liste toujours que les sessions sans chantier.
        ls = vu.get("liste-sessions", {})
        ids_sessions = ls.get("ids") or []
        verifier(
            "8. « Sessions » ne liste que les sessions sans chantier (US-68 inchangé)",
            s1 in ids_sessions and s2 not in ids_sessions and s3 not in ids_sessions,
            f"ids={ids_sessions}, s1={s1}, s2={s2}, s3={s3}",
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
    sys.exit(main())
