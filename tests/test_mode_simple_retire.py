"""Phase 20, tranche A — le mode simple retiré (US-53, décision « L'interface
modulaire » du cadrage).

  1. Plus aucune bascule de mode, nulle part dans la page ; le document ne porte
     plus d'attribut de mode.
  2. Un appareil qui avait retenu « simple » s'ouvre **normalement** : le panneau
     des conversations, le sélecteur, la jauge et ↻ sont là, aucune erreur.
  3. La section Contexte garde le seuil, et plus aucune bascule.
  4. Le menu Configuration montre ses entrées (huit : Apparence en C2, Fichiers en US-79).
  5. Côté serveur, ce qui reste d'US-35 : un fil neuf ouvert sans chantier part
     du coffre, sur `assistant`, sans chantier (US-53).
  7. La réouverture rend le fil où l'on était, même sur un appareil qui avait
     retenu l'ancien mode simple, dont la clé est effacée — scénario « la
     réouverture » du harnais, repris de la phase 17.
  6. Repris de la suite de la phase 17, retirée avec le mode : les deux règles CSS
     qui empêchent le débordement à 390 px, et la barre du haut sans style en
     ligne — un garde-fou, la mesure vit dans les suites Chromium.

Usage : python3 tests/test_mode_simple_retire.py
"""

import contextlib
import re
import http.client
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


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-20a-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-20a-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: l'agent {nom}\nread_only: true\n---\n\nBonjour.\n")

    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
    from obsia_ui import config, server

    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data, headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith("{") else {}), brut

    try:
        # -- 5. le fil neuf sans chantier ---------------------------------------
        statut, session, _ = appel("POST", "/sessions", {})
        verifier("un fil neuf ouvert sans chantier part sur `assistant`, sans chantier (US-53)",
                 statut == 201 and session.get("agent") == "assistant" and session.get("chantier") == "", f"{statut} {session}")

        # -- 1. la page servie ne porte plus le mode ----------------------------
        _, _, page = appel("GET", "/")
        verifier("la page ne porte plus aucune bascule de mode",
                 'id="mode-simple"' not in page and 'id="mode-complet"' not in page)
        verifier("aucune règle d'affichage propre au mode simple ne reste",
                 'data-mode="simple"' not in page and "data-mode=" not in page)

        # -- 6. la largeur, repris de la phase 17 --------------------------------
        # Le style vit dans /app.css depuis la séparation de la page (P2) :
        # servi sans jeton, comme la page qui le charge.
        code_css, _, style = appel("GET", "/app.css")
        verifier("le style se sert à part (/app.css)", code_css == 200 and "main" in style, code_css)
        page = page + style
        verifier("la colonne de `main` est bornée, pas laissée au `min-content`",
                 re.search(r"main\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)", page) is not None)
        verifier("la rangée d'actions de la barre supérieure se replie",
                 re.search(r"\.topbar-actions\s*\{[^}]*flex-wrap:\s*wrap", page) is not None)
        verifier("la barre supérieure n'a pas de style en ligne", '<div class="topbar-actions">' in page)

        node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return

        # -- 7. la réouverture, rejouée par le harnais --------------------------
        proc = subprocess.run([node, os.path.join(ICI, "harnais_page.mjs"), os.path.join(RACINE, "obsia_ui", "static", "app.html")],
                              capture_output=True, text=True, timeout=180, cwd=RACINE)
        try:
            rapport = json.loads(proc.stdout)
        except ValueError:
            rapport = {"scenarios": [], "verifications": []}
        siennes = [v for v in rapport["verifications"] if v["scenario"] == "la réouverture"]
        verifier("le harnais a rejoué le scénario « la réouverture »", len(siennes) >= 6,
                 f"{len(siennes)} vérification(s) ; {proc.stderr.strip()[:300]}")
        for v in siennes:
            verifier(v["nom"], v["ok"], v["detail"])
        sortie = subprocess.run([node, os.path.join(ICI, "phase20a.mjs"), f"http://127.0.0.1:{port}/?token=j"],
                                capture_output=True, text=True, timeout=180)
        vu = {}
        for ligne in sortie.stdout.splitlines():
            try:
                o = json.loads(ligne)
            except ValueError:
                continue
            vu[o.get("scenario")] = o
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "menu" in vu, sortie.stderr[-500:])

        o = vu.get("ouverture-apres-simple", {})
        verifier("2. un appareil qui avait retenu « simple » s'ouvre normalement : rien n'est caché",
                 o.get("panneauGauche") is True and o.get("jauge") is True and o.get("raz") is True,
                 str(o))
        # Le crayon de la barre est parti le 2026-11-05 : il doublait celui des
        # conversations. Ce qui compte ici, c'est que « simple » ne le rende pas.
        verifier("… et le crayon retiré de la barre ne réapparaît pas",
                 o.get("selecteur") is False, str(o.get("selecteur")))
        verifier("… sans bascule, sans attribut de mode, sans erreur",
                 o.get("bascule") is False and o.get("modeSurLeDocument") is False and o.get("erreurs") == [], str(o))
        c = vu.get("contexte", {})
        verifier("3. la section Contexte garde le seuil, et plus aucune bascule",  # les bornes y vivent depuis le 2026-12-06
                 c.get("ouvert") is True and c.get("seuil") is True and c.get("boutons") == ["bouton-seuil", "bouton-bornes"], str(c))
        # 2026-11-16 : « Voix » (réglages STT/TTS du fil) s'ajoute entre
        # « Appairer » et « Fournisseurs ».
        # Ordre remplacé le 2026-12-09 (DESIGN §1 bis, étape 3) : « Pendant le travail » puis « Réglés une fois ».
        # O0 (2026-12-22) : « Équipes » part avec le rappel d'équipe.
        verifier("4. le menu Configuration montre ses entrées (quatorze : Orchestration depuis O4a, Orchestrateur depuis O4b, Sous-agents puis Voix depuis les cadrages, Mise à jour depuis U1, Tests depuis #304, Installer l'application depuis le 2026-12-11, sans Équipes depuis O0)",
                 # O4a : le libellé de l'interrupteur porte son état, relu à l'ouverture : seul son début se fige.
                 [e.split(" :")[0] for e in vu.get("menu", {}).get("entrees") or []] == ["Contexte", "Agents", "Sous-agents", "Orchestrateur", "Voix", "Fichiers", "Fournisseurs", "MCP", "Appairer", "Installer l'application", "Mise à jour", "Tests", "Apparence ▾", "Orchestration"],
                 str(vu.get("menu")))
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("Phase 20, tranche A : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
