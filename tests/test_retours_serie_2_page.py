"""Phase 19 — retours de test, série 2 (n°9 à 13), mesurés dans un vrai Chromium.

  n°9   un panneau long (MCP, Agents, Contexte) se lit **jusqu'en bas** : il
        n'est jamais coupé, et son dernier élément vient à l'écran — à 390 et
        1280 px ;
  n°10  la phrase sous « Envoyer » a disparu ;
  n°11  sous le fil ne restent que le **chiffre du contexte** et un bouton
        icône ↻ ; le seuil vit dans une section « Contexte » de Configuration
        (la bascule de mode y vivait aussi, jusqu'à la phase 20) ; réinitialiser
        **demande confirmation**, et « Annuler » n'envoie rien ;
  n°12  le titre est « OBSIA » ;
  n°13  la corbeille du haut a disparu ; le crayon reste.

Usage : python3 tests/test_retours_serie_2_page.py
"""

import contextlib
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

FICHE = """---
schema: 1
kind: mcp
name: {nom}
description: Le serveur {nom}, dont la description est assez longue pour occuper une ligne entière du panneau.
module: mcp-local
type: local
transport: stdio
permission: normal
---

# {nom}
"""


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-19-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-19-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "MCP"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    # Assez de serveurs pour qu'aucun écran ne montre le panneau en entier.
    for i in range(30):
        with open(os.path.join(coffre, "OBSIA", "IA", "MCP", f"serveur-{i:02d}.md"), "w", encoding="utf-8") as f:
            f.write(FICHE.format(nom=f"serveur-{i:02d}"))

    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
    from obsia_ui import config, server

    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    port = srv.server_address[1]
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        conn.request("POST", "/sessions?token=j", body=json.dumps({"agent": "assistant", "fournisseur": "openai_compat"}),
                     headers={"Content-Type": "application/json"})
        conn.getresponse().read()
        conn.close()

        node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        sortie = subprocess.run([node, os.path.join(ICI, "phase19.mjs"), f"http://127.0.0.1:{port}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        vu = {}
        for ligne in sortie.stdout.splitlines():
            try:
                o = json.loads(ligne)
            except ValueError:
                continue
            vu[o.get("scenario")] = o
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "bureau:raz-confirmee" in vu,
                 sortie.stderr[-500:])

        for cle in ("telephone", "bureau"):
            page = vu.get(f"{cle}:page", {})
            verifier(f"{cle} : n°12, le titre est « OBSIA »", page.get("titre") == "OBSIA", str(page.get("titre")))
            verifier(f"{cle} : n°13, la corbeille du haut a disparu, et le crayon aussi (tranche UX 2026-11-05)",
                     page.get("corbeilleHaut") is False and page.get("crayonHaut") is False, str(page))
            verifier(f"{cle} : n°10, plus de phrase sous « Envoyer »", page.get("phraseEnvoi") is False)
            # Au téléphone, remplacé le 2026-12-10 (saisie compacte) : la rangée
            # sous le fil disparaît, sa jauge devient une fine jauge au-dessus de
            # la saisie et son ↻ passe au menu « + » — éprouvé par
            # test_saisie_compacte. Au bureau, la règle n°11 reste entière.
            if cle == "telephone":
                verifier(f"{cle} : n°11, plus de rangée sous le fil (jauge et ↻ au menu « + », test_saisie_compacte)",
                         page.get("barre") == [], str(page.get("barre")))
            else:
                verifier(f"{cle} : n°11, sous le fil ne restent que la jauge et le bouton ↻ (les bornes sont au menu Contexte)",
                         page.get("barre") == ["jauge", "bouton-reinitialiser"], str(page.get("barre")))
            raz = page.get("boutonRaz") or {}
            verifier(f"{cle} : n°11, le bouton est une icône qui se nomme pour un lecteur d'écran",
                     raz.get("texte") == "↻" and "contexte" in raz.get("etiquette", ""), str(raz))
            for panneau in ("mcp", "agents", "contexte"):
                m = (vu.get(f"{cle}:panneau:{panneau}") or {}).get("mesure") or {}
                verifier(f"{cle} : n°9, le panneau {panneau} n'est pas coupé et se lit jusqu'en bas",
                         m.get("affiche") is True and m.get("coupe") == 0 and m.get("dernierVisible") is True, str(m))
            verifier(f"{cle} : n°9, le tiroir défile quand le panneau MCP dépasse l'écran",
                     ((vu.get(f"{cle}:panneau:mcp") or {}).get("mesure") or {}).get("tiroirsDefile") is True)
            entrees = vu.get(f"{cle}:menu", {}).get("entrees")
            # Ordre remplacé le 2026-12-09 (DESIGN §1 bis, étape 3) : « Pendant le travail » puis « Réglés une fois ».
            verifier(f"{cle} : n°11, Configuration porte une section « Contexte »",
                     # O4a : le libellé de l'interrupteur porte son état, relu à l'ouverture : seul son début se fige.
                     [e.split(" :")[0] for e in entrees or []] == ["Contexte", "Agents", "Sous-agents", "Orchestrateur", "Voix", "Fichiers", "Fournisseurs", "MCP", "Appairer", "Installer l'application", "Mise à jour", "Tests", "Apparence ▾", "Orchestration"], str(entrees))
            verifier(f"{cle} : n°11, le seuil vit dans la section Contexte (la bascule est partie en phase 20)",
                     vu.get(f"{cle}:contexte", {}).get("ouvert") is True
                     and vu.get(f"{cle}:contexte", {}).get("dedans") == ["seuil", "bouton-seuil"],
                     str(vu.get(f"{cle}:contexte")))
            annulee = vu.get(f"{cle}:raz-annulee", {})
            verifier(f"{cle} : n°11, réinitialiser demande « Êtes-vous sûr de vouloir réinitialiser le contexte ? »",
                     annulee.get("questions") == ["Êtes-vous sûr de vouloir réinitialiser le contexte ?"], str(annulee))
            verifier(f"{cle} : n°11, « Annuler » n'envoie rien au serveur", annulee.get("envois") == [], str(annulee))
            verifier(f"{cle} : n°11, confirmer réinitialise vraiment",
                     len(vu.get(f"{cle}:raz-confirmee", {}).get("envois") or []) == 1, str(vu.get(f"{cle}:raz-confirmee")))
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
    print("Phase 19 : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
