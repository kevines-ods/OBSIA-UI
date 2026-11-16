"""Phase 24, tranche E1 — le raisonnement se distingue (US-64) ; sous
« Envoyer » se trouvent la version de l'agent et le niveau d'autorisation
(US-65 retiré : le nom du modèle n'est plus affiché), mesuré dans un vrai
Chromium.

  1. Le raisonnement déplié a une couleur de texte différente de la réponse.
  2. Le contraste entre le raisonnement et son fond est mesurable (≥ 4,5:1,
     seuil WCAG AA pour le texte normal).
  3. La version de l'agent et le niveau d'autorisation vivent dans le
     menu « + » (DESIGN.md amendé le 2026-11-16), sur la ligne
     d'« Envoyer » ; le nom du modèle n'est plus affiché.
  4. Sans session ouverte, le choix de version est caché.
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
    # Deux versions de l'agent de la conversation, sans quoi `afficherChoixVersion`
    # cache le sélecteur par construction (rien à choisir) et la visibilité ne
    # prouverait rien. `openai_compat` est toujours un outil connu, donc les deux
    # ne sont pas marquées « outil disparu ».
    from obsia_ui import versions as module_versions
    registre = module_versions.Registre(donnees)
    registre.creer("assistant (essai 1)", "assistant", "openai_compat", "modele-essai-1")
    registre.creer("assistant (essai 2)", "assistant", "openai_compat", "modele-essai-2")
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

        # 3. Version et niveau d'autorisation vivent dans le menu « + »
        #    (DESIGN.md amendé le 2026-11-16), qui partage la ligne
        #    d'« Envoyer » ; le nom du modèle (US-65) n'est plus affiché.
        se = vu.get("sous-envoyer", {})
        verifier(
            "3. le nom du modèle n'est plus affiché (US-65 retiré)",
            se.get("modeleCourantAbsent") is True,
            str(se),
        )
        verifier(
            "3. version et niveau sont dans le menu « + », ouvert par le bouton qui le contrôle",
            se.get("memeRangee") is True
            and se.get("dansMenuPlus") is True
            and se.get("ouvertsParLePlus") is True,
            str(se),
        )
        verifier(
            "3. le « + » et « Envoyer » partagent la même ligne, et le niveau est actif (session ouverte)",
            se.get("plusEtEnvoyerAlignes") is True and se.get("niveauActif") is True,
            str(se),
        )
        # La géométrie se mesure en forçant le sélecteur visible ; sans ce
        # critère, une page qui ne l'affiche jamais passerait (relecture #134).
        verifier(
            "3. le choix de version est réellement visible sur la page, "
            "sans que la mesure l'ait rendu visible",
            se.get("versionVisible") is True,
            str(se),
        )

        # 4. Sans session ouverte, le choix de version est caché.
        ss = vu.get("sans-session", {})
        verifier(
            "4. sans session, le choix de version est caché",
            ss.get("versionCachee") is True,
            str(ss),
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
