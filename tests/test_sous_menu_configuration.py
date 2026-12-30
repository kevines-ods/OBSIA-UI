"""Phase 18, tranche C — le sous-menu « Configuration » (US-45).

Ce que cette suite prouve, dans un vrai Chromium, à 390 et 1280 px :

  1. MCP et Appairer ne sont plus en direct dans la barre du haut,
     mais dans **un seul sous-menu « Configuration »** ; les autres commandes
     (conversations, Chantiers, « + session » ; Fichiers est dans Configuration depuis US-79) restent en direct.
  2. Chaque entrée ouvre **le même panneau qu'avant**, et ferme le menu ;
     rouvert, le menu **coche** l'entrée dont le panneau est ouvert.
  3. Le menu se ferme par **Échap** (le focus revient au bouton) et par un
     **clic ailleurs**.
  4. Il est **parcourable au clavier** : Entrée l'ouvre et place le focus sur la
     première entrée, ↓ descend, Entrée choisit.
  5. Aucune entrée ne mène à un écran vide : il n'y a que les trois qui existent.

Elle mesure aussi le nombre de lignes de la barre d'actions, pour le dire.

Usage : python3 tests/test_sous_menu_configuration.py
"""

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


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-18c-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-18c-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent pour la suite\nread_only: true\n---\n\nBonjour.\n")
    jeton = "jeton-tranche-18c"
    os.environ.update({
        "OBSIA_UI_TOKEN": jeton, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, server

    srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    time.sleep(0.2)
    try:
        sortie = subprocess.run(
            ["node", os.path.join(RACINE, "tests", "configuration.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token={jeton}"],
            capture_output=True, text=True, timeout=240,
        )
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        if not verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:]):
            return
        ORDRE_MENU = ["§Pendant le travail", "bouton-contexte", "bouton-agents", "bouton-sous-agents",
                      "bouton-orchestrateur", "bouton-voix", "bouton-fichiers", "bouton-terminal",
                      "§Réglés une fois", "bouton-fournisseurs", "bouton-mcp", "bouton-appairer", "bouton-installer", "bouton-mise-a-jour",
                      "bouton-tests", "bouton-apparence", "bouton-orchestration"]
        entrees = ["bouton-contexte", "bouton-mcp", "bouton-agents", "bouton-sous-agents", "bouton-appairer", "bouton-fournisseurs", "bouton-fichiers", "bouton-apparence"]
        for app in ("telephone", "bureau"):
            g = lambda s: m.get(f"{app}:{s}", {})
            o = g("ouverture")
            verifier(f"{app} : MCP et Appairer ne sont plus en direct dans la barre",
                     not any(e in o.get("directs", []) for e in entrees) and not o.get("entrees"), str(o))
            verifier(f"{app} : le bouton Configuration est dans la barre, menu fermé",
                     "zone-configuration" in o.get("directs", []) and o.get("expanded") == "false" and not o.get("menuOuvert"), str(o))
            if app == "telephone":
                verifier(f"{app} : l'onglet Réglages est dans la barre d'onglets", o.get("ongletReglages") is True, str(o))
            verifier(f"{app} : les autres commandes restent en direct",
                     # Chantiers et « + session » vivent désormais dans le panneau des
                     # conversations, au bureau comme au téléphone (tranche F).
                     # US-85 (phase 27) : le menu des conversations est parti.
                     # Tranche UX du 2026-11-05 : le crayon de la barre aussi —
                     # il doublait celui de chaque conversation.
                     "bouton-renommer" not in o.get("directs", []) and "selecteur-sessions" not in o.get("directs", []),
                     str(o.get("directs")))
            verifier(f"{app} : Fichiers n'est plus dans la barre, ni en double (US-79)",
                     "bouton-fichiers" not in o.get("directs", []) and o.get("idsFichiers") == 1, str(o))
            mo = g("menu-ouvert")
            verifier(f"{app} : ouvert, le menu montre exactement les entrées qui existent (Fournisseurs depuis la tranche D)",
                     mo.get("menuOuvert") and mo.get("expanded") == "true" and sorted(mo.get("entrees", [])) == sorted(entrees), str(mo))
            mc = g("mcp-choisi")
            verifier(f"{app} : MCP ouvre le même panneau qu'avant, et ferme le menu",
                     mc.get("panneaux") == ["mcp"] and not mc.get("menuOuvert"), str(mc))
            # DESIGN §1 bis (2026-12-08) : au téléphone, toucher l'onglet Réglages
            # ramène à la liste, comme l'onglet courant de toute application —
            # le module se range ; au bureau, il reste ouvert et coché.
            if app == "telephone":
                verifier(f"{app} : rouvert par l'onglet, la liste revient et le module se range",
                         g("menu-rouvert").get("menuOuvert") and g("menu-rouvert").get("coche") == [] and g("menu-rouvert").get("panneaux") == [],
                         str(g("menu-rouvert")))
            else:
                verifier(f"{app} : rouvert, le menu coche l'entrée dont le panneau est ouvert",
                         g("menu-rouvert").get("coche") == ["bouton-mcp"], str(g("menu-rouvert")))
            e = g("echap")
            ouvreur = "onglet-reglages" if app == "telephone" else "bouton-configuration"
            verifier(f"{app} : Échap ferme le menu et rend le focus au bouton qui l'a ouvert ({ouvreur})",
                     not e.get("menuOuvert") and e.get("focus") == ouvreur and e.get("expanded") == "false", str(e))
            verifier(f"{app} : un clic ailleurs ferme le menu", not g("clic-ailleurs").get("menuOuvert"), str(g("clic-ailleurs")))
            k = g("clavier-ouvert")
            verifier(f"{app} : au clavier, Entrée ouvre le menu sur sa première entrée",
                     k.get("menuOuvert") and k.get("focus") == "bouton-contexte", str(k))
            # Remplace « ↓ mène à MCP » (étape 3, 2026-12-09) : MCP passe dans
            # « Réglés une fois » ; sous Contexte vient Agents.
            verifier(f"{app} : ↓ passe à l'entrée suivante, par-dessus l'intertitre",
                     g("clavier-descend").get("focus") == "bouton-agents", str(g("clavier-descend")))
            verifier(f"{app} : deux groupes, dans l'ordre du DESIGN (§1 bis, étape 3)",
                     # Sans terminal servi, son entrée est retirée de la page.
                     k.get("ordre") == [e for e in ORDRE_MENU if e != "bouton-terminal" or e in (k.get("ordre") or [])],
                     str(k.get("ordre")))
            verifier(f"{app} : les intertitres se lisent sans se toucher", k.get("intertitresBoutons") == 0, str(k))
            verifier(f"{app} : chaque groupe est un « group » nommé par son intertitre",
                     [(x.get("role"), x.get("nom")) for x in k.get("groupes", [])]
                     == [("group", "Pendant le travail"), ("group", "Réglés une fois")]
                     and all(x.get("entrees", 0) > 0 for x in k.get("groupes", [])), str(k.get("groupes")))
            dernier = [e for e in k.get("ordre") or [] if e.startswith("bouton-")]
            dernier_travail = dernier[dernier.index("bouton-fournisseurs") - 1] if "bouton-fournisseurs" in dernier else None
            verifier(f"{app} : ↑ franchit l'intertitre jusqu'à la dernière entrée du travail",
                     dernier_travail in ("bouton-terminal", "bouton-fichiers")
                     and g("clavier-franchit-haut").get("focus") == dernier_travail, str(g("clavier-franchit-haut")))
            verifier(f"{app} : ↓ franchit l'intertitre dans l'autre sens",
                     g("clavier-franchit-bas").get("focus") == "bouton-fournisseurs", str(g("clavier-franchit-bas")))
            kc = g("clavier-choisi")
            verifier(f"{app} : Entrée sur une entrée l'ouvre et ferme le menu",
                     "sous-agents" in kc.get("panneaux", []) and not kc.get("menuOuvert"), str(kc))
            verifier(f"{app} : aucune entrée ne porte un rôle de menu (motif disclosure), l'interrupteur seul a le sien (O4a)",
                     o.get("roles") == ["switch"], str(o.get("roles")))
            ts = g("tab-sort")
            verifier(f"{app} : Tab qui quitte la liste la referme", not ts.get("menuOuvert") and ts.get("focus") not in entrees, str(ts))
            verifier(f"{app} : Appairer ouvre son panneau depuis la liste", "appairage" in g("appairer-choisi").get("panneaux", []),
                     str(g("appairer-choisi")))
            fc = g("fichiers-choisi")
            verifier(f"{app} : Fichiers, choisi dans la liste, ouvre son panneau et ferme le menu (US-79)",
                     "fichiers" in fc.get("panneaux", []) and not fc.get("menuOuvert"), str(fc))
            if app == "telephone":
                verifier(f"{app} : rouvert par l'onglet, la liste revient et Fichiers se range",
                         g("fichiers-coche").get("menuOuvert") and "fichiers" not in g("fichiers-coche").get("panneaux", []),
                         str(g("fichiers-coche")))
            else:
                verifier(f"{app} : rouvert, le menu coche Fichiers", g("fichiers-coche").get("menuOuvert") and "bouton-fichiers" in g("fichiers-coche").get("coche", []),
                         str(g("fichiers-coche")))
            print(f"    (mesure) {app} : la barre d'actions tient sur {o.get('lignes')} ligne(s)")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nTranche 18C : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
