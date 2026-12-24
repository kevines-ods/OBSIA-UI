"""Phase 25, tranche F1 — « Chantiers en cours » liste le chantier (US-73),
mesuré dans un vrai Chromium.

  1. « Chantiers en cours » liste les chantiers du coffre : une ligne par
     chantier (alpha, bêta ET gamma), le nom du chantier en titre — pas le
     nom de la session, pas le nom de l'agent.
  2. La date et l'heure de la dernière session s'affichent sous le nom, au
     format local jj/mm/aaaa hh:mm ; un chantier sans session dit
     « aucune session ».
  3. Les gestes renommer/supprimer ne sont présents que sur les lignes avec
     session — et ils visent la dernière session.
  4. Le tri place le chantier avec la session la plus récente en premier.
  5. Un clic sur un chantier avec session rouvre la dernière session (s3).
  6. aria-current marque la ligne du chantier de la session ouverte.
  7. Un clic sur un chantier sans session ouvre une session neuve sur ce
     chantier (et le nombre de sessions augmente d'exactement 1).
  8. « Sessions » liste les sessions sans chantier — mais pas les sessions
     de chantier en cours (US-68) ; une session sur carnet clos va dans
     « Conversations closes » (M6, US-107).
  9. Régression BLOQUANT relecture PR #93 : un chantier avec deux carnets
     `en cours` (gamma) — la session est sur l'ancien carnet ; depuis M3
     (une ligne par carnet), la ligne de l'ancien carnet porte la date de la
     session, pas « aucune session ».
 10. Le clic sur la ligne gamma (bloc-nom, pas le bouton) rouvre la session
     sur l'ancien carnet (s4) — et le clic sur le bloc-nom fonctionne (toute
     la ligne est cliquable, FAIBLE 1).
 11. FAIBLE résiduel relecture PR #93 : une session dont le carnet est passé
     à `clos` (delta, s5) apparaît dans « Sessions », pas dans « Chantiers
     en cours » — elle ne disparaît pas du panneau.

Usage : python3 tests/test_chantiers_en_cours_page.py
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

CARNET_GAMMA_ANCIEN = """---
projet: gamma
agent: assistant
statut: en cours
---

# Carnet — gamma (ancien, avec une session)
"""

CARNET_GAMMA_NOUVEAU = """---
projet: gamma
agent: assistant
statut: en cours
---

# Carnet — gamma (nouveau, sans session)
"""

CARNET_DELTA_CLOS = """---
projet: delta
agent: assistant
statut: clos
---

# Carnet — delta (clos, avec une session ouverte)
"""


def fabriquer_coffre():
    """Un coffre avec trois chantiers en cours : alpha, bêta, et gamma —
    gamma a **deux** carnets `en cours` dans le même dossier (un ancien,
    un nouveau plus récent). `GET /chantiers` ne rend que le plus récent
    (le nouveau) ; une session peut exister sur l'ancien. C'est le cas
    que le BLOQUANT de la relecture PR #93 a remonté. Un quatrième dossier,
    delta, a un carnet `clos` — une session ouverte dessus ne doit
    apparaître dans aucune des deux sections sans la correction du FAIBLE
    résiduel (session orpheline listée dans « Sessions »)."""
    coffre = tempfile.mkdtemp(prefix="obsia-25f1-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    for projet, carnet in (("alpha", CARNET_ALPHA), ("bêta", CARNET_BETA)):
        dossier_carnets = os.path.join(coffre, "PROJETS", projet, "carnets")
        os.makedirs(dossier_carnets)
        with open(os.path.join(dossier_carnets, f"2026-10-25-{projet}.md"), "w", encoding="utf-8") as f:
            f.write(carnet)
    # Delta : un carnet `clos` — pas un chantier en cours.
    dossier_carnets_delta = os.path.join(coffre, "PROJETS", "delta", "carnets")
    os.makedirs(dossier_carnets_delta)
    with open(os.path.join(dossier_carnets_delta, "2026-10-20-delta.md"), "w", encoding="utf-8") as f:
        f.write(CARNET_DELTA_CLOS)
    # Gamma : deux carnets dans le même dossier. L'ancien est créé en premier
    # (mtime plus ancien), le nouveau en second (mtime plus récent) — c'est le
    # nouveau que `GET /chantiers` rend comme représentant du dossier.
    dossier_carnets_gamma = os.path.join(coffre, "PROJETS", "gamma", "carnets")
    os.makedirs(dossier_carnets_gamma)
    with open(os.path.join(dossier_carnets_gamma, "2026-10-24-gamma-ancien.md"), "w", encoding="utf-8") as f:
        f.write(CARNET_GAMMA_ANCIEN)
    with open(os.path.join(dossier_carnets_gamma, "2026-10-25-gamma-nouveau.md"), "w", encoding="utf-8") as f:
        f.write(CARNET_GAMMA_NOUVEAU)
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
            cfg = config.charger()
            srv = server.construire_serveur(cfg)
    finally:
        os.environ.clear()
        os.environ.update(avant)
    # Créer une session directement via le magasin, sur l'**ancien** carnet
    # de gamma — un carnet que `GET /chantiers` ne rend pas (le dossier a deux
    # carnets `en cours`, seul le plus récent est servi). C'est le scénario du
    # BLOQUANT remonté par la relecture PR #93 : la session existe sur un
    # carnet qui n'est plus le représentant du dossier.
    from obsia_ui.session import MagasinDeSessions
    magasin = MagasinDeSessions(donnees)
    session_gamma = magasin.creer(
        "assistant", "openai_compat", "test-model",
        chantier="PROJETS/gamma/carnets/2026-10-24-gamma-ancien.md",
    )
    session_gamma.nom = "gamma-ancien"
    magasin._sauvegarder(session_gamma)
    id_s4 = session_gamma.id
    # Créer une session sur le carnet **clos** de delta — le chantier n'est
    # plus en cours, la session ne doit apparaître ni dans « Chantiers en
    # cours » ni (sans la correction) dans « Sessions ». C'est le FAIBLE
    # résiduel remonté par la relecture de la correction PR #93.
    session_delta = magasin.creer(
        "assistant", "openai_compat", "test-model",
        chantier="PROJETS/delta/carnets/2026-10-20-delta.md",
    )
    session_delta.nom = "delta-clos"
    magasin._sauvegarder(session_delta)
    id_s5 = session_delta.id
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
    return vu, sortie, id_s4, id_s5


FORMAT_DATE = re.compile(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}")


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie, id_s4, id_s5 = derouler(node, coffre)
        if sortie.returncode != 0:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout",
                 sortie.returncode == 0 and "sessions-creees" in vu,
                 f"returncode={sortie.returncode}")

        cree = vu.get("sessions-creees", {})
        s1, s2, s3 = cree.get("s1"), cree.get("s2"), cree.get("s3")
        s4 = id_s4  # créée côté Python (magasin), sur l'ancien carnet de gamma
        s5 = id_s5  # créée côté Python (magasin), sur le carnet clos de delta

        # 1. « Chantiers en cours » liste les chantiers du coffre : une ligne
        #    par chantier (alpha ET bêta), le nom du chantier en titre.
        lc = vu.get("liste-chantiers", {})
        carnets = lc.get("carnets") or []
        titres = lc.get("titres") or []
        verifier(
            "1. « Chantiers en cours » liste les chantiers, nom du chantier en titre (US-73)",
            lc.get("nombre") == 3
            and any("alpha" in (c or "") for c in carnets)
            and any("beta" in (c or "") or "êta" in (c or "") for c in carnets)
            and any("gamma" in (c or "") for c in carnets)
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
        #    s4 (gamma) est créée côté Python avant le serveur — son `cree`
        #    est antérieur à s1/s2/s3. alpha (s3, la plus récente) est premier,
        #    gamma (s4) deuxième, bêta (sans session) troisième.
        # M3 : une ligne par carnet — gamma en a deux, celui qui porte s4
        # d'abord.
        ordre = vu.get("ordre-chantiers", {}).get("ordre") or []
        verifier(
            "4. le chantier avec la session la plus récente vient en premier (US-73)",
            len(ordre) == 4
            and "alpha" in (ordre[0] or "")
            and "gamma-ancien" in (ordre[1] or "")
            and "gamma-nouveau" in (ordre[2] or "")
            and ("beta" in (ordre[3] or "") or "êta" in (ordre[3] or "")),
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
        #    sur ce chantier : la session courante change, le chantier de la
        #    nouvelle session est bêta, et le nombre de sessions augmente
        #    d'exactement 1 (un écouteur branché deux fois créerait 2
        #    sessions — le test doit le détecter).
        cb = vu.get("clic-chantier-sans-session", {})
        verifier(
            "7. un clic sur un chantier sans session en ouvre une neuve (US-73)",
            cb.get("courant") not in (None, cb.get("avant"))
            and ("beta" in (cb.get("chantier") or "") or "êta" in (cb.get("chantier") or ""))
            and cb.get("nombreSessions") == (cb.get("nombreAvant") or 0) + 1,
            f"avant={cb.get('avant')}, courant={cb.get('courant')}, chantier={cb.get('chantier')}, "
            f"nombreAvant={cb.get('nombreAvant')}, nombreAprès={cb.get('nombreSessions')}",
        )

        # 8. « Sessions » liste les sessions sans chantier, plus les sessions
        #    dont le chantier n'est plus en cours (carnet clos) — mais pas
        #    les sessions de chantier en cours (US-68 + correction FAIBLE
        #    résiduel relecture PR #93).
        ls = vu.get("liste-sessions", {})
        ids_sessions = ls.get("ids") or []
        verifier(
            "8. « Sessions » liste les sans-chantier, pas les chantiers en cours ni les closes (US-68, US-107)",
            s1 in ids_sessions and s5 not in ids_sessions and s5 in (ls.get("closes") or [])
            and s2 not in ids_sessions and s3 not in ids_sessions and s4 not in ids_sessions,
            f"ids={ids_sessions}, closes={ls.get('closes')}, s1={s1}, s2={s2}, s3={s3}, s4={s4}, s5={s5}",
        )

        # 9. Régression BLOQUANT relecture PR #93 : le chantier gamma a deux
        #    carnets `en cours`. `GET /chantiers` ne rend que le plus récent
        #    (le nouveau) ; la session s4 est sur l'ancien. La ligne gamma
        #    doit porter la date de s4 (pas « aucune session »), les gestes
        #    renommer/supprimer, et `data-ouvrir-session` = s4.
        g = vu.get("chantier-deux-carnets", {})
        verifier(
            "9. chantier à deux carnets : la session sur l'ancien carnet est trouvée (BLOQUANT PR #93)",
            g.get("present") is True
            and bool(FORMAT_DATE.search(g.get("sousTitre") or ""))
            and "aucune session" not in (g.get("sousTitre") or "").lower()
            and g.get("ouvrirSession") == s4
            and g.get("avecRenommer") is True
            and "gamma-ancien" in (g.get("carnet") or ""),
            f"gamma={g}, s4={s4}",
        )

        # 10. Le clic sur le bloc-nom de gamma (pas sur le bouton) rouvre s4 —
        #     toute la ligne est cliquable (FAIBLE 1), et le clic rouvre la
        #     session sur l'ancien carnet (BLOQUANT).
        cg = vu.get("clic-chantier-deux-carnets", {})
        verifier(
            "10. clic sur le bloc-nom rouvre la session de l'ancien carnet (FAIBLE 1 + BLOQUANT)",
            cg.get("apres") == s4,
            f"avant={cg.get('avant')}, après={cg.get('apres')}, attendu={s4}",
        )

        # 11. FAIBLE résiduel relecture PR #93 : une session dont le carnet
        #     est passé à `clos` (delta, s5) doit apparaître dans « Sessions »
        #     — depuis M6 (US-107), dans « Conversations closes » — : elle ne
        #     doit pas disparaître du panneau. Elle ne doit pas
        #     apparaître dans « Chantiers en cours » (le chantier n'est plus
        #     en cours).
        so = vu.get("sessions-orphelines", {})
        ids_sessions_11 = so.get("idsSessions") or []
        ids_chantiers_11 = so.get("idsChantiers") or []
        verifier(
            "11. session sur carnet clos listée dans « Conversations closes », ni dans « Sessions » ni dans « Chantiers en cours » (FAIBLE résiduel, US-107)",
            s5 in (so.get("idsCloses") or []) and s5 not in ids_sessions_11 and s5 not in ids_chantiers_11,
            f"idsSessions={ids_sessions_11}, idsChantiers={ids_chantiers_11}, idsCloses={so.get('idsCloses')}, s5={s5}",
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
