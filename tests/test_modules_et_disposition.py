"""Phase 20, tranche B — le socle des modules et la disposition par défaut
(US-52, US-54, US-55), mesurés dans un vrai Chromium.

  1. À 1280, 1920 et 2560 px : deux colonnes, les conversations puis le fil,
     sans bande vide ni défilement horizontal.
  2. Chaque entrée de Configuration ouvre son module en tiroir temporaire, par-
     dessus le fil, qui se referme par Échap sans toucher la disposition.
  3. Deux modules **longs** dans une même colonne se partagent la hauteur à
     parts égales, et chacun défile en lui-même.
  4. Ajouter un module demande de le déclarer une seule fois : le module de
     test apparaît dans Configuration et se place.
  5. À 390 px : le fil en plein écran, sans débordement, la saisie visible, les
     conversations rangées (☰), MCP en tiroir.
  6. Un module dont la fonction manque le dit dans son cadre — un coffre sans
     serveur MCP, un coffre sans agents — et la page reste utilisable.
  7. Aucune dépendance ajoutée (critère 12).
  8. Relecture : Échap referme le menu Configuration sans emporter le tiroir ;
     le ✕ range le terminal seul ouvert (sans tuer son shell) ; Échap tapé
     dans le terminal reste au shell ; le module MCP dit son absence.

Usage : python3 tests/test_modules_et_disposition.py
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


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-20b-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-20b-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    with open(os.path.join(RACINE, "requirements.txt"), "rb") as f:
        dependances_avant = f.read()

    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "OBSIA_UI_TERMINAL": "1"})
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
        conn.request("GET", "/mcp?token=j")
        reponse = conn.getresponse()
        mcp = json.loads(reponse.read() or b"{}")
        conn.close()
        verifier("6. un coffre sans serveur MCP : la route répond, sans erreur", reponse.status == 200, f"{reponse.status} {mcp}")

        node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        sortie = subprocess.run([node, os.path.join(ICI, "phase20b.mjs"), f"http://127.0.0.1:{port}/?token=j"],
                                capture_output=True, text=True, timeout=300)
        vu = {}
        for ligne in sortie.stdout.splitlines():
            try:
                o = json.loads(ligne)
            except ValueError:
                continue
            vu[o.get("scenario")] = o
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "390" in vu, sortie.stderr[-600:])

        for largeur in (1280, 1920, 2560):
            d = vu.get(f"{largeur}:defaut", {})
            cols = d.get("colonnes") or []
            verifier(f"1. {largeur} px : deux colonnes, les conversations puis le fil",
                     [c.get("modules") for c in cols] == [["conversations"], ["fil"]], str(cols))
            couverte = (cols[-1]["d"] - cols[0]["g"]) if cols else 0
            verifier(f"1. {largeur} px : les colonnes couvrent la largeur, sans bande vide",
                     couverte >= largeur - 48, f"{couverte} px sur {largeur}")
            verifier(f"1. {largeur} px : aucun défilement horizontal", d.get("debordement") == 0, str(d.get("debordement")))
            if len(cols) == 2:
                part = (cols[0]["d"] - cols[0]["g"]) / couverte if couverte else 1
                verifier(f"1. {largeur} px : le fil prend la plus grande part (fil large)", part < 0.35, f"conversations : {part:.0%}")

        for panneau in ("contexte", "mcp", "equipes", "agents", "appairage", "fournisseurs"):
            t = vu.get(f"tiroir:{panneau}", {})
            o = t.get("ouvert") or {}
            verifier(f"2. {panneau} s'ouvre en tiroir temporaire, à droite, par-dessus le fil",
                     o.get("vu") is True and o.get("dansLeTiroir") is True and o.get("auDessus") is True, str(t))
            verifier(f"2. {panneau} se referme par Échap, et la disposition n'a pas bougé",
                     t.get("ferme") is True and t.get("dispositionIntacte") is True, str(t))

        em = vu.get("echap-menu", {})
        av = em.get("avant") or {}
        ap = em.get("apres") or {}
        verifier("8. avant Échap : le menu est ouvert, le focus dedans, MCP visible dans le tiroir",
                 av.get("menuOuvert") is True and av.get("focus") == "bouton-contexte" and av.get("mcpVisible") is True, str(em))
        verifier("8. Échap referme le menu Configuration sans emporter le tiroir",
                 ap.get("menuFirme") is True and ap.get("mcpVisible") is True and ap.get("tiroirOuvert") is True, str(em))

        t = vu.get("terminal", {})
        verifier("8. le terminal s'ouvre dans le tiroir",
                 (t.get("ouvert") or {}).get("visible") is True and (t.get("ouvert") or {}).get("tiroirOuvert") is True, str(t))
        verifier("8. le ✕ range le terminal quand il est seul ouvert — le tiroir se ferme",
                 (t.get("croix") or {}).get("visible") is False and (t.get("croix") or {}).get("tiroirOuvert") is False, str(t))
        verifier("8. Échap tapé dans le terminal reste au shell — le tiroir ne se referme pas",
                 (t.get("echap") or {}).get("visible") is True, str(t))

        m = vu.get("module-declare", {})
        verifier("4. les modules déclarés une seule fois apparaissent dans Configuration",
                 "Essai" in (m.get("entrees") or []) and "Essai 2" in (m.get("entrees") or []), str(m.get("entrees")))
        verifier("4. … et se placent dans une colonne",
                 [c.get("modules") for c in m.get("colonnes") or []] == [["conversations", "essai", "essai-2"], ["fil"]], str(m.get("colonnes")))
        verifier("3. deux modules longs d'une même colonne se partagent la hauteur à parts égales",
                 m.get("memeColonne") is True and abs((m.get("hautEssai") or 0) - (m.get("hautEssai2") or -99)) <= 2
                 and abs((m.get("hautConv") or 0) - (m.get("hautEssai") or -99)) <= 2,
                 f"{m.get('hautConv')} / {m.get('hautEssai')} / {m.get('hautEssai2')}")
        verifier("3. … et chacun des deux défile en lui-même",
                 m.get("essaiDefile") is True and m.get("essai2Defile") is True,
                 f"{m.get('essaiDefile')} / {m.get('essai2Defile')}")

        t = vu.get("390", {})
        verifier("5. 390 px : le fil occupe la largeur, sans débordement, la saisie visible",
                 t.get("filVisible") is True and t.get("filLargeur", 0) >= 350 and t.get("debordement") == 0 and t.get("saisieVisible") is True, str(t))
        verifier("5. 390 px : les conversations sont rangées (☰), le fil seul à l'écran", t.get("conversationsCachees") is True, str(t))
        verifier("5. 390 px : MCP s'ouvre en tiroir", (t.get("mcp") or {}).get("vu") is True and (t.get("mcp") or {}).get("dansLeTiroir") is True, str(t.get("mcp")))
        verifier("6. un coffre sans serveur MCP : le module s'ouvre quand même, page utilisable",
                 (vu.get("tiroir:mcp", {}).get("ouvert") or {}).get("vu") is True)
        texte_mcp = ((vu.get("tiroir:mcp", {}).get("ouvert") or {}).get("texte") or "")
        verifier("6. un coffre sans serveur MCP : le module le dit dans son cadre",
                 "Le coffre ne déclare aucun serveur MCP." in texte_mcp, texte_mcp[:120])

        # Le second cas du critère : un coffre **sans agents**. Le module le dit
        # dans son cadre, et la page reste debout — second serveur, coffre vide.
        coffre_vide = tempfile.mkdtemp(prefix="obsia-20b-vide-")
        donnees_vides = tempfile.mkdtemp(prefix="obsia-20b-vide-donnees-")
        os.makedirs(os.path.join(coffre_vide, "OBSIA", "IA", "agents"))
        os.environ.update({"OBSIA_VAULT_PATH": coffre_vide, "OBSIA_UI_DATA": donnees_vides})
        with contextlib.redirect_stderr(io.StringIO()):
            srv_vide = server.construire_serveur(config.charger())
        fil_vide = threading.Thread(target=srv_vide.serve_forever, daemon=True)
        fil_vide.start()
        try:
            port_vide = srv_vide.server_address[1]
            sortie_vide = subprocess.run([node, os.path.join(ICI, "phase20b_agents_vide.mjs"),
                                         f"http://127.0.0.1:{port_vide}/?token=j"],
                                        capture_output=True, text=True, timeout=120)
            vu_vide = {}
            for ligne in sortie_vide.stdout.splitlines():
                try:
                    o = json.loads(ligne)
                except ValueError:
                    continue
                vu_vide[o.get("scenario")] = o
            av = vu_vide.get("agents-vide", {})
            texte_agents = av.get("texte") or ""
            verifier("6. un coffre sans agents : le module Agents le dit dans son cadre",
                     "Le coffre ne déclare aucun agent" in texte_agents, texte_agents[:120])
            verifier("6. … la page reste debout, le module s'ouvre en tiroir",
                     av.get("pageDebout") is True and av.get("vu") is True and av.get("dansLeTiroir") is True, str(av))
        finally:
            srv_vide.shutdown()
            srv_vide.server_close()
            fil_vide.join(timeout=5)
            shutil.rmtree(coffre_vide, ignore_errors=True)
            shutil.rmtree(donnees_vides, ignore_errors=True)

        with open(os.path.join(RACINE, "requirements.txt"), "rb") as f:
            verifier("7. aucune dépendance ajoutée (critère 12)", f.read() == dependances_avant)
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
    print("Phase 20, tranche B : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
