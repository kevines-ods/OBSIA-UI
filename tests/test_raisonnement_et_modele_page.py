"""Phase 24, tranche E1 — le raisonnement se distingue, le modèle se lit sous
Envoyer (US-64, US-65), mesuré dans un vrai Chromium.

  1. Le raisonnement déplié a une couleur de texte différente de la réponse.
  2. Le contraste entre le raisonnement et son fond est mesurable (≥ 4,5:1,
     seuil WCAG AA pour le texte normal).
  3. Le modèle en cours (nom + fournisseur) s'affiche sous le bouton
     « Envoyer », en texte fixe.
  4. Sans session ouverte, la zone sous « Envoyer » dit « aucune session »
     ou reste vide.
  5. Le placeholder du textarea ne porte pas le modèle.

Usage : python3 tests/test_raisonnement_et_modele_page.py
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
    coffre = tempfile.mkdtemp(prefix="obsia-24e1-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def rgb_vers_hex(rgb: str) -> str | None:
    """'rgb(196, 181, 253)' → '#C4B5FD'. None si le format n'est pas reconnu."""
    m = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", rgb or "")
    if not m:
        return None
    return "#{:02X}{:02X}{:02X}".format(*(int(g) for g in m.groups()))


def luminance(hex_couleur: str) -> float:
    r = int(hex_couleur[1:3], 16) / 255
    g = int(hex_couleur[3:5], 16) / 255
    b = int(hex_couleur[5:7], 16) / 255
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contraste(fg: str, bg: str) -> float:
    l1, l2 = luminance(fg), luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def derouler(node, coffre):
    """Un serveur sur le coffre + un faux serveur OpenAI, la page jouée dans
    Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-24e1-page-donnees-")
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
            [node, os.path.join(ICI, "phase24e1.mjs"),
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
                 sortie.returncode == 0 and "session-cree" in vu,
                 f"returncode={sortie.returncode}")

        # La session a bien reçu du raisonnement (sinon les mesures de couleur
        # n'ont pas de sens).
        cree = vu.get("session-cree", {})
        verifier("la session a reçu du raisonnement",
                 bool(cree.get("raisonnement")),
                 f"raisonnement={cree.get('raisonnement')!r}")

        # 1. Le raisonnement déplié a une couleur différente de la réponse
        #    ET différente de l'ancienne teinte (--text-muted, #8B93A7).
        #    Exiger seulement « ≠ réponse » laisserait vert un retour à
        #    --text-muted, qui était déjà différent de la réponse avant la
        #    tranche : la garde ne mordrait pas (relecture PR #88, MOYEN 1).
        c = vu.get("couleurs", {})
        verifier("le raisonnement est présent à l'écran", c.get("raisonnementPresent") is True)
        verifier("la réponse est présente à l'écran", c.get("reponsePresent") is True)
        verifier(
            "1. le raisonnement a une teinte dédiée, distincte de la réponse et de l'ancienne teinte (US-64)",
            c.get("couleurRaisonnement") and c.get("couleurReponse")
            and c["couleurRaisonnement"] != c["couleurReponse"]
            and c["couleurRaisonnement"] != "rgb(139, 147, 167)",
            f"raisonnement={c.get('couleurRaisonnement')}, réponse={c.get('couleurReponse')}, "
            f"ancienne teinte=rgb(139, 147, 167)",
        )
        # La teinte du summary (en-tête du pli) est aussi gardée : retirer
        # `color: var(--reasoning)` de `.reasoning-fold summary` doit tomber.
        verifier(
            "1. le summary du raisonnement porte aussi la teinte dédiée",
            c.get("couleurSummary") == c.get("couleurRaisonnement"),
            f"summary={c.get('couleurSummary')}, body={c.get('couleurRaisonnement')}",
        )

        # 2. Le contraste entre le raisonnement et son fond est mesurable.
        hex_raison = rgb_vers_hex(c.get("couleurRaisonnement") or "")
        hex_fond = rgb_vers_hex(c.get("fondRaisonnement") or "")
        if hex_raison and hex_fond and hex_fond != "#000000":
            ratio = contraste(hex_raison, hex_fond)
            verifier(
                "2. le contraste raisonnement/fond est ≥ 4,5:1 (WCAG AA)",
                ratio >= 4.5,
                f"{hex_raison} sur {hex_fond} = {ratio:.2f}:1",
            )
        else:
            # Le repli sur le fond du parent (.reasoning-fold) est fait côté
            # JS dans phase24e1.mjs : si le fond reste transparent ou absent
            # ici, c'est que le .reasoning-fold lui-même n'a plus de fond.
            verifier(
                "2. le contraste raisonnement/fond est ≥ 4,5:1 (WCAG AA)",
                False,
                f"fond non mesurable: {c.get('fondRaisonnement')!r}",
            )

        # 3. Le modèle en cours s'affiche sous le bouton « Envoyer ».
        #    Conjonction stricte : visible ET modèle ET fournisseur. Un `or`
        #    laisserait passer « (modèle non encore choisi) · API compatible
        #    OpenAI » si GET /sessions cessait de rendre `modele` (relecture
        #    PR #88, MOYEN 2).
        se = vu.get("sous-envoyer", {})
        verifier("3. la zone sous « Envoyer » existe", se.get("zoneExiste") is True)
        verifier(
            "3. le modèle et le fournisseur s'affichent sous « Envoyer » (US-65)",
            se.get("visible") is True
            and "test-model" in (se.get("texte") or "")
            and "API compatible OpenAI" in (se.get("texte") or ""),
            f"texte={se.get('texte')!r}, visible={se.get('visible')}, "
            f"sousLeBouton={se.get('sousLeBouton')}",
        )
        verifier(
            "3. la zone est bien sous le bouton « Envoyer »",
            se.get("sousLeBouton") is True,
            f"sousLeBouton={se.get('sousLeBouton')}",
        )

        # 4. Sans session ouverte, la zone dit « aucune session » ou reste vide.
        ss = vu.get("sans-session", {})
        texte_sans = (ss.get("texteSansSession") or "").lower()
        verifier(
            "4. sans session, la zone sous « Envoyer » dit « aucune session » ou est vide",
            texte_sans == "" or "aucune session" in texte_sans,
            f"texte={ss.get('texteSansSession')!r}",
        )

        # 5. Le placeholder du textarea ne porte pas le modèle.
        ph = vu.get("placeholder", {})
        verifier(
            "5. le placeholder du textarea ne porte pas le modèle",
            "test-model" not in (ph.get("placeholder") or ""),
            f"placeholder={ph.get('placeholder')!r}",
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
