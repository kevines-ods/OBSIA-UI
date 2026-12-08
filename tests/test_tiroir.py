#!/usr/bin/env python3
"""Le tiroir des modules de configuration, dans un vrai Chromium.

Critères d'acceptation de la tranche UX du 2026-11-05, écrits **avant** le code.

  1. Le crayon de la barre du haut (`#bouton-renommer`) a disparu : chaque ligne
     du panneau des conversations a déjà le sien.
  2. Téléphone (390×844) : le tiroir couvre la fenêtre entière — barre du haut
     et zone de saisie comprises —, il nomme le module ouvert, porte son ✕, et
     prend le focus dessus à l'ouverture.
  3. Téléphone : le fond ne défile plus tant qu'il est ouvert.
  4. Téléphone : Échap le referme et rend le focus au bouton Configuration —
     à l'onglet Réglages depuis le 2026-12-08 (DESIGN §1 bis).
  5. Grand écran (1440×900) : le tiroir est une 3e colonne pleine hauteur à
     droite ; le fil n'est pas recouvert et répond encore au clic ; le fond
     n'est pas figé.
  6. Téléphone, tiroir ouvert : les zones qu'il recouvre (barre du haut, panneau
     des conversations, fil et saisie, barre d'état) portent `inert` ; une
     tabulation depuis son dernier contrôle ne réveille aucun contrôle d'une
     zone recouverte. Grand écran : aucune zone `inert`.
  7. Page d'arrivée sans conversation : « Chantiers » s'affiche tout seul, mais
     le focus n'est pas volé (il reste sur `body`, le ✕ ne le prend pas).

Usage : python3 tests/test_tiroir.py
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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

ECHECS: list[str] = []


def verifier(libelle: str, condition: bool, detail: str = "") -> None:
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(libelle)


def main() -> int:
    coffre = tempfile.mkdtemp(prefix="obsia-tiroir-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-tiroir-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")

    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
    from obsia_ui import config, server  # noqa: E402

    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    try:
        node = shutil.which("node")
        verifier("node est là (requis pour l'épreuve de page)", bool(node))
        if node:
            sortie = subprocess.run([node, os.path.join(ICI, "tiroir.mjs"), f"{base}/?token=j"],
                                    capture_output=True, text=True, timeout=240)
            m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
            verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-400:])
            tel, echap, bureau = (m.get(k, {}) for k in ("telephone:ouvert", "telephone:echap", "bureau:ouvert"))
            arrivee, tab = m.get("telephone:arrivee", {}), m.get("telephone:tab", {})
            zones = ("topbar", "conversations", "fil", "saisie", "barreEtat")

            # -- page d'arrivée : personne n'a demandé le tiroir ---------------
            verifier("arrivée sans conversation : Chantiers s'affiche sans que le focus soit pris",
                     arrivee.get("corps") is True and arrivee.get("focus") == "",
                     f"focus {arrivee.get('focus')!r} — corps {arrivee.get('corps')!r}")

            verifier("le crayon de la barre du haut a disparu", tel.get("renommer") is False, str(tel.get("renommer")))

            # -- téléphone ----------------------------------------------------
            t, f = tel.get("tiroir") or {}, tel.get("fenetre") or {}
            verifier("téléphone : le tiroir est ouvert", tel.get("ouvert") is True, str(tel.get("ouvert")))
            # DESIGN §1 bis (2026-12-08) : la barre d'onglets reste visible sous
            # l'écran plein ; le tiroir couvre tout le reste, jusqu'à elle.
            verifier(
                "téléphone : le tiroir couvre la fenêtre entière, jusqu'à la barre d'onglets",
                t.get("gauche", 1) <= 0 and t.get("haut", 1) <= 0
                and t.get("droite", 0) >= f.get("largeur", 0)
                and tel.get("hautOnglets") is not None and t.get("bas", 0) >= tel["hautOnglets"],
                f"{tel.get('tiroir')} · haut des onglets {tel.get('hautOnglets')}",
            )
            verifier("téléphone : la zone de saisie n'est pas visible", tel.get("dessusSaisie") == "tiroirs", str(tel.get("dessusSaisie")))
            verifier("téléphone : le tiroir nomme le module ouvert", tel.get("titre") == "MCP", str(tel.get("titre")))
            verifier("téléphone : le tiroir porte son ✕", tel.get("croix") is True, str(tel.get("croix")))
            verifier("téléphone : le premier élément du tiroir prend le focus", tel.get("focus") == "fermer-tiroir", str(tel.get("focus")))
            verifier("téléphone : le fond ne défile plus", tel.get("verrou") == "hidden", str(tel.get("verrou")))
            inertes = tel.get("inertes") or {}
            verifier("téléphone : ce que le tiroir recouvre est retiré du clavier (inert)",
                     all(inertes.get(z) is True for z in zones), str(inertes))
            passages = tab.get("passages") or []
            verifier("téléphone : la tabulation ne réveille aucun contrôle recouvert",
                     tab.get("focusDansRecouvert") is False and not any(p in zones for p in passages),
                     f"passages {passages!r} — focus {tab.get('focus')!r}")
            # La barre d'onglets n'est pas recouverte (DESIGN §1 bis) : la
            # tabulation peut y passer, et nulle part ailleurs hors du tiroir.
            verifier("téléphone : la tabulation reste dans le tiroir ou la barre d'onglets (ou nulle part)",
                     bool(passages) and all(p in ("tiroirs", "corps") or p.startswith("onglet-") for p in passages),
                     f"passages {passages!r}")

            verifier("téléphone : Échap referme le tiroir", echap.get("ouvert") is False, str(echap.get("ouvert")))
            # Au téléphone, l'engrenage est caché : le focus revient à l'onglet
            # Réglages, qui ouvre la même liste (DESIGN §1 bis, 2026-12-08).
            verifier(
                "téléphone : le focus revient à l'onglet Réglages",
                echap.get("focus") == "onglet-reglages", str(echap.get("focus")),
            )

            # -- grand écran --------------------------------------------------
            t, zone, bas, f = (bureau.get(k) or {} for k in ("tiroir", "zone", "bas", "fenetre"))
            verifier("grand écran : le tiroir est ouvert", bureau.get("ouvert") is True, str(bureau.get("ouvert")))
            verifier(
                "grand écran : le fil n'est pas recouvert — le tiroir commence après lui",
                zone.get("droite", 9999) <= t.get("gauche", 0) + 1, str(bureau.get("tiroir")),
            )
            verifier("grand écran : la conversation répond encore au clic", bureau.get("dessusFil") == "fil", str(bureau.get("dessusFil")))
            verifier(
                "grand écran : le tiroir est une colonne pleine hauteur",
                abs(t.get("haut", 0) - zone.get("haut", 0)) <= 2 and abs(t.get("bas", 0) - bas.get("bas", 0)) <= 2,
                f"tiroir {t} — fil {zone}, barre d'état {bas}",
            )
            verifier("grand écran : la colonne est assez large", t.get("largeur", 0) >= 300, str(t.get("largeur")))
            verifier("grand écran : le fond n'est pas figé", bureau.get("verrou") != "hidden", str(bureau.get("verrou")))
            inertes = bureau.get("inertes") or {}
            verifier("grand écran : rien n'est retiré du clavier — le tiroir est une colonne",
                     all(inertes.get(z) is False for z in zones), str(inertes))
            verifier("grand écran : la fenêtre est bien celle de 1440×900", f.get("largeur") == 1440, str(f))
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} critère(s) en échec.")
        return 1
    print("\nTous les critères passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
