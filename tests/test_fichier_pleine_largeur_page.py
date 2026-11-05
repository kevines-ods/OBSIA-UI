"""Phase 24, tranche E5 — un fichier ouvert prend toute la largeur de sa
colonne (US-71), mesuré dans un vrai Chromium.

  0. La page s'est déroulée jusqu'au bout.
  1. Avant ouverture : Fichiers et Agents sont visibles dans la colonne 2
     (précondition — les deux modules y sont placés).
  2. Après ouverture : Agents est masqué, Fichiers occupe la colonne (sa
     hauteur égale celle de la colonne, sa largeur est inchangée).
  2a. Les mesures de la colonne sont présentes (précondition des
     comparaisons 2/2b/2c — FAIBLE 2 de la 3e relecture PR #92 : sans ce
     garde, un renommage de la clé dans le scénario laisserait les
     vérifications tautologiques).
  2b. La largeur de la colonne est inchangée par l'ouverture.
  2c. La zone de lecture du fichier (le <pre>) profite de la hauteur
     libérée : sa hauteur occupe la majeure partie de la colonne (le
     plafond de 45vh est levé quand un fichier est ouvert — MOYEN 1 de la
     1re relecture PR #92 ; le seuil est relatif à la colonne, pas à la
     hauteur de fenêtre — FAIBLE 2 de la 2e relecture).
  2d. Le bandeau d'actions (boutons « Revenir au dossier », « Copier le
     chemin ») reste visible quand on défile le fichier jusqu'en bas :
     c'est le <pre> qui défile seul, pas le module (MOYEN 1 de la 2e
     relecture PR #92).
  2e. La prémisse de la mesure est affirmée : le contenu du fichier
     déborde vraiment, assez pour que 2d morde — le seuil est le double
     de la hauteur du module, pas la zone de lecture contrainte (FAIBLE
     1 des 3e et 4e relectures PR #92).
  3. Les autres modules sont masqués, pas déplacés : Agents reste enfant
     direct de la colonne, qui contient toujours les deux modules.
  3b. Un changement de disposition pendant qu'un fichier est ouvert ne
     fait pas réapparaître les autres modules (FAIBLE 2 de la relecture
     PR #92 : l'appel à la fin d'appliquerDisposition repose la classe).
  4. Après fermeture : Agents est revenu, Fichiers a retrouvé sa taille.
  5. La disposition enregistrée n'est pas modifiée par l'ouverture d'un
     fichier (snapshot de `dispositionCourante` émis par la page avant
     l'ouverture et après la fermeture, identiques).

Usage : python3 tests/test_fichier_pleine_largeur_page.py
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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []

AGENT = """---
name: assistant
description: un agent
read_only: true
---

Bonjour.
"""

# Le fichier ouvert doit être assez long pour deux contraintes, exprimées
# en pixels (pas en lignes : à ~387 px de large intérieure, chaque ligne
# de la fixture se replie sur ~2 lignes visuelles, ~35 px — une
# approximation « par ligne » serait fausse) :
# - 2e : le contenu doit mesurer au moins le double du module
#   (2 * 739 ≈ 1478 px à 800 px de fenêtre) — preDefile exige
#   scrollHeight >= 2 * fichiers.clientHeight ;
# - 2c : la zone de lecture doit occuper au moins 70 % de la colonne
#   (≈ 517 px) quand le plafond de 45vh est levé.
# La fixture actuelle (60 lignes) mesure ~2092 px de contenu et un <pre>
# de 622 px : au-dessus des deux seuils, avec marge. La prémisse est
# affirmée par le scénario (preDefile), pas supposée, et assez forte pour
# que la mesure 2d (bandeau visible) morde.
NOTE = "Une note de test pour la tranche E5.\n\n" + "".join(
    f"Ligne {i} : le contenu du fichier ouvert occupe de la hauteur.\n" for i in range(1, 61)
)


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-24e5-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    # Un fichier à la racine du coffre : la racine du module Fichiers le
    # liste directement, sans navigation dans un dossier.
    with open(os.path.join(coffre, "note.md"), "w", encoding="utf-8") as f:
        f.write(NOTE)
    return coffre


def derouler(node, coffre):
    """Un serveur sur le coffre, la page jouée dans Chromium ; rend ce
    qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-24e5-page-donnees-")
    avant_env = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant_env)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        sortie = subprocess.run(
            [node, os.path.join(ICI, "phase24e5.mjs"), f"{base}/?token=j"],
            capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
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
            return 1
        vu, sortie = derouler(node, coffre)
        if sortie.returncode != 0:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("0. la page s'est déroulée jusqu'au bout",
                 sortie.returncode == 0 and "ferme" in vu,
                 f"returncode={sortie.returncode}")

        # 1. Avant ouverture : les deux modules sont visibles dans la colonne.
        av = vu.get("avant", {})
        verifier(
            "1. avant ouverture, Fichiers et Agents sont visibles dans la colonne (précondition)",
            av.get("fichiersVisible") is True and av.get("agentsVisible") is True
            and av.get("modulesDansColonne", 0) == 2,
            f"fichiers={av.get('fichiersVisible')}, agents={av.get('agentsVisible')}, "
            f"modules={av.get('modulesDansColonne')}",
        )

        # FAIBLE 2 (3e relecture PR #92) : les comparaisons 2/2b/2c
        # utilisent colonneHauteur/colonneLargeur comme dénominateur avec
        # un défaut de 0 — si la clé disparaissait du scénario (renommage,
        # nettoyage), le seuil vaudrait 0 et la vérification passerait
        # toujours. Ce garde exige la mesure avant toute comparaison.
        ou = vu.get("ouvert", {})
        verifier(
            "2a. les mesures de la colonne sont présentes (FAIBLE 2, 3e relecture PR #92)",
            isinstance(ou.get("colonneHauteur"), int) and ou.get("colonneHauteur", 0) > 0
            and isinstance(ou.get("colonneLargeur"), int) and ou.get("colonneLargeur", 0) > 0
            and isinstance(av.get("colonneLargeur"), int) and av.get("colonneLargeur", 0) > 0,
            f"ouvert: colonneHauteur={ou.get('colonneHauteur')}, colonneLargeur={ou.get('colonneLargeur')}, "
            f"avant: colonneLargeur={av.get('colonneLargeur')}",
        )

        # 2. Après ouverture : Agents est masqué, Fichiers occupe la colonne.
        #    Falsifiable : un mutant qui ne masque pas Agents laisse
        #    agentsVisible à true ; un mutant qui réduit la colonne change
        #    colonneLargeur ; un mutant qui ne donne pas la hauteur à
        #    Fichiers laisse fichiersHauteur < colonneHauteur.
        verifier(
            "2. après ouverture, Agents est masqué et Fichiers occupe la colonne (US-71)",
            ou.get("fichierOuvert") is True
            and ou.get("fichiersVisible") is True
            and ou.get("agentsVisible") is False
            and ou.get("fichiersHauteur", 0) >= ou.get("colonneHauteur", 0) * 0.95
            and ou.get("colonneLargeur", 0) > 100,
            f"fichierOuvert={ou.get('fichierOuvert')}, fichiers={ou.get('fichiersVisible')}, "
            f"agents={ou.get('agentsVisible')}, fichiersHauteur={ou.get('fichiersHauteur')}, "
            f"colonneHauteur={ou.get('colonneHauteur')}, colonneLargeur={ou.get('colonneLargeur')}",
        )
        verifier(
            "2b. la largeur de la colonne est inchangée par l'ouverture (US-71)",
            ou.get("colonneLargeur", 0) > 0
            and abs(ou.get("colonneLargeur", 0) - av.get("colonneLargeur", 0)) <= 2,
            f"avant={av.get('colonneLargeur')}, après={ou.get('colonneLargeur')}",
        )
        # MOYEN 1 (1re relecture PR #92) + FAIBLE 2 (2e relecture) : la zone
        # de lecture doit profiter de la hauteur libérée. Le seuil est
        # relatif à la colonne (70 %), pas à la hauteur de fenêtre : avec le
        # plafond 45vh, le <pre> ferait 45 % de la fenêtre (360 px à 800,
        # 405 px à 900), toujours sous 70 % de la colonne (~517 px) — le
        # test mord quelle que soit la hauteur émulée. Falsifiable : un
        # mutant qui retire les règles flex/plafond laisse le <pre> à 45vh.
        verifier(
            "2c. la zone de lecture profite de la hauteur libérée (MOYEN 1, relectures PR #92)",
            ou.get("preHauteur", 0) >= ou.get("colonneHauteur", 0) * 0.7,
            f"preHauteur={ou.get('preHauteur')}, colonneHauteur={ou.get('colonneHauteur')} "
            f"(seuil 70 % = {round(ou.get('colonneHauteur', 0) * 0.7)})",
        )
        # MOYEN 1 (2e relecture PR #92) : le bandeau d'actions reste visible
        # quand on défile le fichier jusqu'en bas — c'est le <pre> qui
        # défile seul, pas le module. Falsifiable : un mutant qui retire la
        # règle `.fichier-ouvert #fichiers` (flex column) laisse le module
        # défiler, le bouton sort de la colonne.
        verifier(
            "2d. le bandeau d'actions reste visible après défilement (MOYEN 1, 2e relecture PR #92)",
            ou.get("boutonFermerDansColonne") is True,
            f"boutonFermerDansColonne={ou.get('boutonFermerDansColonne')}",
        )
        # FAIBLE 1 (3e relecture PR #92) + FAIBLE 1 (4e relecture PR #92) :
        # la prémisse de la mesure est affirmée — le contenu du fichier
        # déborde du double de la hauteur du module. Le référentiel est le
        # module, pas la zone de lecture contrainte : 2d ne rougit sur le
        # mutant « règle flex retirée » que si le contenu dépasse le
        # module + la position du bouton (~840 px). Sans ce garde, un
        # fichier de ~45 lignes repliées (~700 px) laisserait 2c, 2d et 2e
        # verts sur ce mutant — la suite perdrait son pouvoir de détection.
        verifier(
            "2e. le contenu du fichier déborde du double du module (FAIBLE 1, 3e et 4e relectures PR #92)",
            ou.get("preDefile") is True,
            f"preDefile={ou.get('preDefile')}",
        )

        # 3. Masqués, pas déplacés : Agents reste enfant de la colonne, qui
        #    contient toujours les deux modules.
        verifier(
            "3. les autres modules sont masqués, pas déplacés (US-71)",
            ou.get("agentsParentEstColonne") is True and ou.get("modulesDansColonne", 0) == 2,
            f"parentEstColonne={ou.get('agentsParentEstColonne')}, "
            f"modules={ou.get('modulesDansColonne')}",
        )

        # FAIBLE 2 (relecture PR #92) : un changement de disposition pendant
        # qu'un fichier est ouvert recrée les colonnes (la classe
        # `fichier-ouvert` est perdue) — l'appel à la fin
        # d'appliquerDisposition la repose. Falsifiable : supprimer cet
        # appel laisse Agents réapparaître à côté du fichier ouvert.
        rd = vu.get("redisposition", {})
        verifier(
            "3b. après un changement de disposition, les autres modules restent masqués (FAIBLE 2, relecture PR #92)",
            rd.get("fichierOuvert") is True
            and rd.get("fichiersVisible") is True
            and rd.get("agentsVisible") is False
            and rd.get("agentsParentEstColonne") is True,
            f"fichierOuvert={rd.get('fichierOuvert')}, fichiers={rd.get('fichiersVisible')}, "
            f"agents={rd.get('agentsVisible')}, parentEstColonne={rd.get('agentsParentEstColonne')}",
        )

        # 4. Après fermeture : Agents est revenu, Fichiers a retrouvé sa taille.
        fe = vu.get("ferme", {})
        verifier(
            "4. après fermeture, Agents est revenu et Fichiers a retrouvé sa taille (US-71)",
            fe.get("fichiersVisible") is True and fe.get("agentsVisible") is True
            and abs(fe.get("fichiersHauteur", 0) - av.get("fichiersHauteur", 0)) <= 2
            and abs(fe.get("agentsHauteur", 0) - av.get("agentsHauteur", 0)) <= 2,
            f"fichiers={fe.get('fichiersVisible')}, agents={fe.get('agentsVisible')}, "
            f"fichiersHauteur avant={av.get('fichiersHauteur')}, après={fe.get('fichiersHauteur')}, "
            f"agentsHauteur avant={av.get('agentsHauteur')}, après={fe.get('agentsHauteur')}",
        )

        # 5. La disposition n'est pas modifiée par l'ouverture d'un fichier :
        #    la page émet un snapshot de dispositionCourante avant l'ouverture
        #    et après la fermeture — les deux doivent être identiques.
        verifier(
            "5. la disposition n'est pas modifiée par l'ouverture d'un fichier (US-71)",
            av.get("disposition") is not None and av.get("disposition") == fe.get("disposition"),
            f"avant={av.get('disposition')}, après={fe.get('disposition')}",
        )

    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Phase 24 E5 (page) : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
