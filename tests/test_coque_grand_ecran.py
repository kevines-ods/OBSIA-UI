"""Phase 18, tranche F — la coque grand écran, adaptée au téléphone (US-48).

Mesuré dans un vrai Chromium (`tests/coque.mjs`), sur un serveur à coffre jetable
qui porte deux conversations et un chantier en cours :

  1. À 2560, 1920 et 1280 px, la page occupe toute la largeur ; le panneau de
     gauche, le fil et le panneau de droite sont visibles ensemble.
  2. Le panneau de gauche liste les conversations et les chantiers en cours ;
     une conversation s'y ouvre d'un geste ; le « + » ouvre la création.
  3. Les bulles du fil gardent une largeur de lecture bornée (US-84).
  4. Un fichier ouvert s'affiche sous les réglages ouverts, sans les remplacer.
  5. (Phase 20 : le repli des panneaux est parti ; le tiroir de droite se ferme
     par son ✕.)
  6. (Retiré en phase 20 avec le mode simple.)
  7. À 390 px : pas de défilement horizontal, saisie visible, le panneau de
     gauche est un écran ouvert par l'onglet Conversations (DESIGN §1 bis,
     2026-12-08 : il remplace ☰), fermé par Échap ou un clic à côté.

Usage : python3 tests/test_coque_grand_ecran.py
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

LECTURE_MAX = 1000  # px : au-delà, une ligne de fil se lit mal
ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-18f-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-18f-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    carnets = os.path.join(coffre, "PROJETS", "Essai", "carnets")
    os.makedirs(carnets, exist_ok=True)
    with open(os.path.join(carnets, "2026-10-20-Essai-chantier.md"), "w", encoding="utf-8") as f:
        f.write("---\nschema: 1\nkind: carnet\nstatut: en cours\nprojet: Essai\nagent: assistant\n---\n\n# Carnet\n")
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, server, session as module_session

    magasin = module_session.MagasinDeSessions(donnees)
    for _ in range(2):
        magasin.creer(agent="assistant", fournisseur="ollama", modele="m")
    # US-68 (phase 24, tranche E3) : « Chantiers en cours » liste la dernière
    # session de chaque chantier — il faut une session sous le chantier pour
    # qu'il apparaisse dans le panneau de gauche.
    magasin.creer(agent="assistant", fournisseur="ollama", modele="m",
                  chantier="PROJETS/Essai/carnets/2026-10-20-Essai-chantier.md")

    srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    time.sleep(0.2)
    try:
        sortie = subprocess.run(["node", os.path.join(RACINE, "tests", "coque.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
                                capture_output=True, text=True, timeout=300)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        if not verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:]):
            return

        for largeur in (2560, 1920, 1280):
            o = m.get(f"{largeur}:ouverture", {})
            g, d, fl = o.get("gauche") or {}, o.get("droite") or {}, o.get("fil") or {}
            verifier(f"{largeur} : la page occupe toute la largeur (moins de 40 px de marge en tout)",
                     o.get("main", {}).get("d", 0) - o.get("main", {}).get("g", 0) >= largeur - 40, str(o.get("main")))
            verifier(f"{largeur} : aucun défilement horizontal", o.get("largeurPage", 0) <= largeur)
            # Phase 20 : la colonne de droite est devenue le tiroir temporaire, posé
            # par-dessus le fil ; restent côte à côte les conversations puis le fil.
            verifier(f"{largeur} : le panneau des conversations et le fil côte à côte, dans cet ordre",
                     g.get("vu") and fl.get("vu") and g.get("d", 0) <= fl.get("g", 0),
                     f"gauche {g} · fil {fl}")
            # US-84 (phase 27) : le fil occupe sa colonne (bulles aux bords) ;
            # ce sont les bulles qui bornent la largeur de lecture.
            bulles = o.get("bulles") or []
            # Les bornes promises par DESIGN §16.1 : 560 px pour vos bulles, 680
            # pour celles de l'agent, et 72 % / 82 % du fil (relecture PR #102).
            filw = fl.get("l", 0)
            verifier(f"{largeur} : les bulles gardent leur largeur de lecture (560 et 680 px, 72 % et 82 % du fil)",
                     len(bulles) == 2 and 0 < bulles[0] <= min(560, 0.72 * filw) + 1 and 0 < bulles[1] <= min(680, 0.82 * filw) + 1,
                     f"{bulles} fil {filw}")
            mcp, fi = o.get("mcp") or {}, o.get("fichiers") or {}
            verifier(f"{largeur} : le fichier s'affiche sous les réglages ouverts, sans les remplacer",
                     mcp.get("vu") and fi.get("vu") and fi.get("h", 0) >= mcp.get("b", 0) - 1, f"mcp {mcp} · fichiers {fi}")
            verifier(f"{largeur} : le bouton ☰ n'est pas là (le panneau est déjà visible)", not (o.get("menu") or {}).get("vu"))

        o = m.get("2560:ouverture", {})
        verifier("le panneau de gauche liste les deux conversations", len(o.get("sessions", [])) == 2, str(o.get("sessions")))
        verifier("… et le chantier en cours", o.get("chantiersGauche") == 1, str(o.get("chantiersGauche")))
        c = m.get("2560:conversation-ouverte", {})
        verifier("une conversation s'ouvre d'un geste depuis la liste", c.get("courante") == c.get("visee"), f"{c.get('courante')} / {c.get('visee')}")
        verifier("le « + » ouvre la création d'une session", m.get("2560:plus", {}).get("nouvelleOuverte"))
        rn = m.get("2560:renommee-panneau", {})
        verifier("renommer depuis le panneau une conversation non courante change son nom",
                 "Renommée depuis le panneau" in rn.get("noms", []) and rn.get("courante") != rn.get("autre"), str(rn.get("noms")))
        sp = m.get("2560:supprimee-panneau", {})
        verifier("supprimer depuis le panneau une conversation non courante la retire, sans changer la courante",
                 sp.get("autre") not in sp.get("sessions", []) and len(sp.get("sessions", [])) == 1 and sp.get("courante") == c.get("visee"),
                 f"{sp.get('sessions')} · courante {sp.get('courante')}")
        # Le repli des panneaux (tranche F) est parti en phase 20 : les largeurs
        # viennent de la disposition. Le tiroir de droite se ferme par son ✕.
        tf = m.get("2560:tiroir-ferme", {})
        verifier("le ✕ ferme le tiroir et le module qu'il portait",
                 not (tf.get("droite") or {}).get("vu") and not (tf.get("mcp") or {}).get("vu"), f"{tf.get('droite')} · mcp {tf.get('mcp')}")

        t = m.get("390:ouverture", {})
        verifier("390 : aucun défilement horizontal", t.get("largeurPage", 999) <= 390, str(t.get("largeurPage")))
        sa = t.get("saisie") or {}
        verifier("390 : la saisie est visible sans remonter", sa.get("vu") and sa.get("b", 9999) <= 844, str(sa))
        # DESIGN §1 bis (2026-12-08) : ☰ et l'engrenage sont passés dans la barre
        # d'onglets du bas ; la barre du haut peut ne plus rien porter à droite.
        verifier("390 : la barre du haut tient sur deux lignes au plus (Fichiers est passé dans Configuration, US-79)",
                 0 <= t.get("lignesBarre", 9) <= 2, str(t.get("lignesBarre")))
        verifier("390 : le panneau de gauche est caché, ☰ aussi, et l'onglet Conversations est là",
                 not (t.get("gauche") or {}).get("vu") and not (t.get("menu") or {}).get("vu") and (t.get("onglet") or {}).get("vu"),
                 f"{t.get('gauche')} · ☰ {t.get('menu')} · onglet {t.get('onglet')}")
        to = m.get("390:tiroir-ouvert", {})
        verifier("390 : l'onglet Conversations ouvre le tiroir des conversations (une seule reste : l autre a été supprimée plus haut)", (to.get("gauche") or {}).get("vu") and len(to.get("sessions", [])) == 1, str(to.get("gauche")))
        verifier("390 : Échap ferme le tiroir et rend le focus à l'onglet Conversations",
                 not (m.get("390:tiroir-echap", {}).get("gauche") or {}).get("vu") and m.get("390:tiroir-echap", {}).get("focus") == "onglet-conversations",
                 str(m.get("390:tiroir-echap", {}).get("focus")))
        verifier("390 : un clic à côté ferme le tiroir", not (m.get("390:tiroir-clic-ailleurs", {}).get("gauche") or {}).get("vu"))
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nTranche 18F : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
