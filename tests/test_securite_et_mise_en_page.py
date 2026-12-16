"""Phase 18, tranche A — le fil au-dessus, la saisie en dessous, et trois
correctifs de sécurité (US-39, US-42, US-47).

Ce que cette suite prouve :

  1. **Le terminal est éteint par défaut** : sans `OBSIA_UI_TERMINAL=1`, toutes
     ses routes répondent 404, en lecture comme en écriture. Allumé, il répond
     comme avant (la suite de la phase 15 le prouve en détail).
  2. **Le jeton se compare en temps constant** : `hmac.compare_digest`, et un
     jeton faux reste refusé.
  3. **La mise en page, mesurée dans un vrai Chromium**, à 390 px et à 1280 px :
     aucun défilement horizontal ; le fil au-dessus, la saisie en dessous sur
     toute la largeur, « Envoyer » sous elle ; saisie et barre d'état visibles
     sans remonter, même avec un fil long, qui est descendu au dernier message ;
     ouvrir puis fermer chaque panneau ne fait jamais sortir la saisie de
     l'écran.
  4. **Le jeton quitte l'adresse** dès qu'il est lu, et le bouton du terminal
     est absent quand le terminal est éteint.

Usage : python3 tests/test_securite_et_mise_en_page.py [dossier où écrire les captures]
"""

import dataclasses
import http.client
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def demarrer(cfg):
    from obsia_ui import server

    srv = server.construire_serveur(cfg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    return srv, srv.server_address[1]


def statut(port, methode, chemin, jeton):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    corps = b"{}" if methode == "POST" else None
    # Jeton en en-tête : les flux refusent le jeton dans l'URL (2026-12-16).
    conn.request(methode, chemin, body=corps,
                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {jeton}"})
    reponse = conn.getresponse()
    reponse.read()
    conn.close()
    return reponse.status


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-18a-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-18a-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent pour la suite\nautorite: lecture\nread_only: true\n---\n\nBonjour.\n")

    jeton = "jeton-tranche-18a"
    os.environ.update({
        "OBSIA_UI_TOKEN": jeton, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    os.environ.pop("OBSIA_UI_TERMINAL", None)

    from obsia_ui import config, server

    cfg = config.charger()
    serveurs = []
    try:
        # -- 1. le terminal, éteint par défaut ------------------------------
        verifier("sans OBSIA_UI_TERMINAL, la configuration dit le terminal éteint", cfg.terminal_actif is False)
        srv, port = demarrer(cfg)
        serveurs.append(srv)
        for methode, chemin in [("GET", "/terminal"), ("GET", "/terminal/sortie"), ("POST", "/terminal"),
                                ("POST", "/terminal/frappe"), ("POST", "/terminal/taille"), ("POST", "/terminal/fermeture")]:
            code = statut(port, methode, chemin, jeton)
            verifier(f"terminal éteint : {methode} {chemin} répond 404", code == 404, f"reçu {code}")

        os.environ["OBSIA_UI_TERMINAL"] = "1"
        allume = config.charger()
        os.environ.pop("OBSIA_UI_TERMINAL")
        verifier("OBSIA_UI_TERMINAL=1 allume le terminal", allume.terminal_actif is True)
        srv2, port2 = demarrer(allume)
        serveurs.append(srv2)
        code = statut(port2, "GET", "/terminal", jeton)
        verifier("terminal allumé : GET /terminal répond 200", code == 200, f"reçu {code}")

        # -- 2. le jeton -----------------------------------------------------
        # La comparaison vit dans la méthode qui la fait, lue sur le gestionnaire
        # en service : depuis l'étape 4 du découpage, elle n'est plus dans le
        # corps de `construire_serveur`, elle n'y a d'ailleurs jamais été.
        source = inspect.getsource(srv.RequestHandlerClass._autorise)
        verifier("le jeton se compare par hmac.compare_digest", "compare_digest" in source)
        code = statut(port, "GET", "/chantiers", "jeton-faux")
        verifier("un jeton faux reste refusé (401)", code == 401, f"reçu {code}")

        # -- 3 et 4. la page, dans un vrai navigateur --------------------------
        # Le dossier des captures, s'il est demandé à la main. Sous
        # `mesurer_couverture.py`, le premier argument est `--traceur` : le
        # prendre pour un dossier faisait échouer le navigateur (ENOENT) — et
        # cet échec était masqué par un code de sortie 0.
        premier = sys.argv[1] if len(sys.argv) > 1 else ""
        captures = "" if premier.startswith("-") else premier
        sortie = subprocess.run(
            ["node", os.path.join(RACINE, "tests", "mise_en_page.mjs"), f"http://127.0.0.1:{port}/?token={jeton}", captures],
            capture_output=True, text=True, timeout=240,
        )
        mesures = [json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{")]
        if not verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and mesures,
                        sortie.stderr.strip()[-300:]):
            return
        par_scenario = {m["scenario"]: m for m in mesures}
        for appareil in ("telephone", "bureau"):
            attendus = [f"{appareil}:ouverture", f"{appareil}:fil-long"] + [
                f"{appareil}:panneau-{etat}:{b}"
                for b in ("bouton-chantiers", "bouton-equipes", "bouton-mcp", "bouton-fichiers", "bouton-nouvelle", "bouton-appairer")
                for etat in ("ouvert", "ferme")
            ]
            manquants = [a for a in attendus if a not in par_scenario]
            verifier(f"{appareil} : tous les scénarios ont été mesurés", not manquants, ", ".join(manquants))

        for m in mesures:
            nom = m["scenario"]
            if ":panneau-" in nom:
                ouvert = ":panneau-ouvert:" in nom
                verifier(f"{nom} : le tiroir est {'visible' if ouvert else 'refermé'}", m.get("tiroirVisible") is ouvert)
            if "largeurPage" not in m:
                continue
            verifier(f"{nom} : aucun défilement horizontal", m["largeurPage"] <= m["largeurVue"],
                     f"{m['largeurPage']} px de page pour {m['largeurVue']} px de vue")
            verifier(f"{nom} : saisie et Envoyer visibles sans remonter", m["saisieVisible"])
            verifier(f"{nom} : barre d'état visible", m["barreVisible"])

        for appareil in ("telephone", "bureau"):
            m = par_scenario.get(f"{appareil}:ouverture", {})
            verifier(f"{appareil} : le fil est au-dessus de la saisie", m.get("filAuDessus"))
            verifier(f"{appareil} : Envoyer est sous la saisie", m.get("envoyerSousSaisie"))
            verifier(f"{appareil} : la saisie prend toute la largeur (celle de la ligne Envoyer · Arrêter)", m.get("saisiePleineLargeur"))
            verifier(f"{appareil} : l'adresse ne porte plus le jeton", "token=" not in m.get("url", "token="), m.get("url", ""))
            verifier(f"{appareil} : terminal éteint, son entrée de Configuration est absente et il quitte le registre",
                     m.get("boutonTerminal") is False and m.get("terminalAuRegistre") is False)
            verifier(f"{appareil} : un refus affiché au-dessus du fil ne le décroche pas du bas",
                     par_scenario.get(f"{appareil}:refus-affiche", {}).get("filEnBas"))
            verifier(f"{appareil} : un fil long est descendu au dernier message",
                     par_scenario.get(f"{appareil}:fil-long", {}).get("filEnBas"))
    finally:
        for srv in serveurs:
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nTranche 18A : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
