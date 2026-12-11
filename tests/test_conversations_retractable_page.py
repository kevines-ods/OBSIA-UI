"""Phase 24, tranche E4 — le module Conversations est rétractable et
obligatoire (US-69, US-70), mesuré dans un vrai Chromium.

  1. Un bouton de rétraction cache/rappelle le module Conversations.
  2. Le bouton « + » disparaît avec le module et réapparaît avec lui.
  3. Le module Conversations n'apparaît pas dans le menu Apparence comme
     retirable (pas de ✕) ni comme plaçable (pas dans « Au tiroir »).
  4. Retirer le module Conversations de la disposition est refusé, avec un
     message qui le dit.
  5. Quand le module est rétracté, le fil prend la première colonne.
  6. Quand le module est rétracté et qu'un autre module est placé en
     colonne 1, le fil ne prend pas la première colonne.

Usage : python3 tests/test_conversations_retractable_page.py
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


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-24e4-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def derouler(node, coffre):
    """Un serveur sur le coffre + un faux serveur OpenAI, la page jouée dans
    Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-24e4-page-donnees-")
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
            [node, os.path.join(ICI, "phase24e4.mjs"),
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
                 sortie.returncode == 0 and "bouton-retraction" in vu,
                 f"returncode={sortie.returncode}")

        # 1. Le bouton de rétraction existe et est visible.
        b = vu.get("bouton-retraction", {})
        verifier(
            "1. le bouton de rétraction existe dans l'en-tête du module (US-69)",
            b.get("existe") is True and b.get("visible") is True,
            f"existe={b.get('existe')}, visible={b.get('visible')}",
        )

        # 2. Avant rétraction : le « + » et le contenu sont visibles.
        pa = vu.get("plus-avant", {})
        ca = vu.get("contenu-avant", {})
        verifier(
            "2. avant rétraction, le « + » et le contenu sont visibles",
            pa.get("visible") is True and ca.get("visible") is True,
            f"plus={pa.get('visible')}, contenu={ca.get('visible')}",
        )

        # 3. Après rétraction : le contenu est caché, le « + » disparaît,
        #    aria-expanded passe à false, le titre est caché, le bouton ▾
        #    reste dans la colonne (pas de débordement sur le fil).
        ar = vu.get("apres-retraction", {})
        verifier(
            "3. après rétraction, le contenu est caché et le « + » disparaît (US-69)",
            ar.get("contenuVisible") is False and ar.get("plusVisible") is False
            and ar.get("ariaExpanded") == "false",
            f"contenu={ar.get('contenuVisible')}, plus={ar.get('plusVisible')}, "
            f"aria={ar.get('ariaExpanded')}",
        )
        verifier(
            "3b. après rétraction, le titre est caché et le ▾ reste dans la colonne (relecture #90, MOYEN 2)",
            ar.get("titreVisible") is False and ar.get("boutonDedans") is True,
            f"titre={ar.get('titreVisible')}, panneauLargeur={ar.get('panneauLargeur')}, "
            f"boutonDedans={ar.get('boutonDedans')}",
        )

        # 4. Le fil prend la première colonne quand Conversations est rétracté.
        #    MOYEN 4 (relecture #90) : comparaison avant/après, pas seuil absolu.
        #    Le fil doit être significativement plus large après rétraction,
        #    et la colonne du panneau doit être réduite à ~48 px.
        fa = vu.get("fil-avant-retraction", {})
        fr = vu.get("fil-apres-retraction", {})
        verifier(
            "4. quand rétracté, le fil prend la première colonne (US-69)",
            fr.get("filLargeur", 0) > fa.get("filLargeur", 0) + 200
            and fr.get("panneauLargeur", 999) < 100,
            f"filLargeur avant={fa.get('filLargeur')}, après={fr.get('filLargeur')}, "
            f"panneauLargeur après={fr.get('panneauLargeur')}",
        )

        # 5. Après dérétraction : le contenu et le « + » réapparaissent.
        ad = vu.get("apres-deretraction", {})
        verifier(
            "5. après dérétraction, le contenu et le « + » réapparaissent (US-69)",
            ad.get("contenuVisible") is True and ad.get("plusVisible") is True
            and ad.get("ariaExpanded") == "true",
            f"contenu={ad.get('contenuVisible')}, plus={ad.get('plusVisible')}, "
            f"aria={ad.get('ariaExpanded')}",
        )

        # 6. Le module Conversations n'est pas retirable dans le menu Apparence
        #    (pas de ✕) et n'est pas dans « Au tiroir ».
        #    FAIBLE 1 (relecture #90) : le jeton doit exister (jetonsPlaces >= 1),
        #    sinon la vérification est verte même si le module a disparu du menu.
        #    Depuis le 2026-12-10 (menu Apparence lisible) : « jeton » = le choix
        #    « Où l'afficher » de Conversations, panneau présent à l'écran ;
        #    « retirer » = l'option « Masqué » ; « tiroir » = un choix qui ne
        #    désigne aucune colonne. Même sens qu'avant, sur la nouvelle forme.
        ma = vu.get("menu-apparence", {})
        verifier(
            "6. Conversations n'est pas retirable ni plaçable dans le menu Apparence (US-70)",
            ma.get("ouvert") is True
            and ma.get("jetonsPlaces", 0) >= 1
            and ma.get("avecBoutonRetirer", 0) == 0
            and ma.get("dansTiroir", 0) == 0,
            f"ouvert={ma.get('ouvert')}, jetons={ma.get('jetonsPlaces')}, "
            f"avecRetirer={ma.get('avecBoutonRetirer')}, tiroir={ma.get('dansTiroir')}",
        )

        # 7. Retirer le module Conversations est refusé avec un message.
        rr = vu.get("refus-retrait", {})
        verifier(
            "7. retirer Conversations est refusé, avec un message qui le dit (US-70)",
            rr.get("refuse") is True and "conversations" in (rr.get("raison") or "").lower(),
            f"refuse={rr.get('refuse')}, raison={rr.get('raison')!r}",
        )

        # 8. Quand rétracté avec un autre module en colonne 1, le fil ne prend
        #    pas la première colonne.
        #    MOYEN 3 + FAIBLE 5 (relecture #90) : la colonne 0 (MCP +
        #    conversations) ne doit PAS être réduite — on compare la largeur
        #    de MCP après rétraction à sa largeur avant (ratio, pas seuil
        #    absolu : un seuil de 100 px laisserait passer une réduction de
        #    300 à 120 px). FAIBLE E (3e passe) : le plancher mcp_avant > 100
        #    ferme le cas où la mesure d'avant manquerait (ratio à 0).
        fm = vu.get("fil-avec-mcp-colonne1", {})
        mcp_avant = vu.get("mcp-avant-retraction", {})
        verifier(
            "8. rétracté + autre module en colonne 1 → le fil ne prend pas la colonne 1 (US-69)",
            fm.get("filApresMcp") is True
            and mcp_avant.get("mcpLargeur", 0) > 100
            and fm.get("mcpLargeur", 0) >= mcp_avant.get("mcpLargeur", 0) * 0.9,
            f"filGauche={fm.get('filGauche')}, mcpGauche={fm.get('mcpGauche')}, "
            f"mcpLargeur avant={mcp_avant.get('mcpLargeur')}, après={fm.get('mcpLargeur')}, "
            f"filApresMcp={fm.get('filApresMcp')}",
        )

        # 9. FAIBLE 4 (relecture #90) : dans le preset « une colonne, le fil
        #    seul », rétracter Conversations rend la hauteur au fil (la ligne
        #    du panneau passe à 48 px, le fil récupère le reste).
        ha = vu.get("hauteur-avant-retraction", {})
        hp = vu.get("hauteur-apres-retraction", {})
        verifier(
            "9. rétracté dans « une colonne, le fil seul », le fil récupère la hauteur (relecture #90, FAIBLE 4)",
            hp.get("filHauteur", 0) > ha.get("filHauteur", 0) + 200
            and hp.get("panneauHauteur", 999) <= 60,
            f"filHauteur avant={ha.get('filHauteur')}, après={hp.get('filHauteur')}, "
            f"panneauHauteur après={hp.get('panneauHauteur')}",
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
