"""Phase 20, tranche C2 — le menu Apparence, mesuré dans un vrai Chromium.

  1. Le menu Apparence existe dans Configuration, avec les cinq dispositions.
  2. Chaque disposition toute faite donne ses largeurs à l'écran — mesuré à 1280 et 2560 px,
     et le fil atterrit dans la colonne la plus large de chaque preset (relecture #84, F1/S1,
     et 2e passe N5-bis : la colonne du fil est celle de largeur maximale, pas un indice codé).
  3. Placer et retirer un module par l'API (console) — observé. Les clics réels sur
     ▶ et ✕ sont éprouvés au point 14 (relecture #84, 2e passe, N4-bis).
  4. Une disposition sans le fil est refusée ou signalée — vérifié.
  5. Le réglage survit à un rechargement — observé.
  6. « Une colonne, le fil seul » rend l'écran épuré — observé.
  7. L'entrée Apparence est focusable au clavier, le panneau fermé par défaut — observé.
     Les flèches ↑ ↓ déplacent le focus dans le panneau, éprouvé au point 14 (3e passe).
  8. Un module inconnu est refusé par la page — vérifié.
  9. Le panneau porte les contrôles de placement : un choix « Où l'afficher »
     par panneau (M2 ; ◀ ▶ ✕ et « Placer » jusqu'au 2026-12-10).
 10. Échap ferme le panneau Apparence (F10).
 11. Le preset courant est coché au chargement, sans clic (F9).
 11 bis. Une disposition reçue avant `equipes.js` finit de se poser (CI de la #385).
 12. Un échec de persistance (POST 500) est annoncé dans la zone de refus (M3).
 13. Réduire le nombre de colonnes annonce les modules partis au tiroir, et le message
     tient après le POST (M4 + 2e passe M4-bis).
 14. Les contrôles de placement cliqués pour de vrai : ▶ déplace d'exactement une
     colonne, ✕ retire, le focus suit, les flèches ↑ ↓ déplacent le focus, le menu
     Configuration se ferme, le déplacement et le retrait persistent (N4-bis/N1-bis/N7-bis).
 15. « Une colonne, le fil seul » annonce un choix (« ne garde que le fil »), pas un
     manque de colonnes (2e passe N2-bis).
 16. En cas d'échec d'enregistrement, l'annonce du tiroir n'écrase pas l'avertissement
     de persistance (3e passe M3-bis). La précondition est assertée : « équipes » est
     bien en colonne 4 avant le clic (5e passe FAIBLE-2).
 17. Au chargement, un GET /disposition refusé ne montre pas le chemin absolu du
     fichier (4e passe N9-bis : masquage commun à la lecture et à l'enregistrement ;
     5e passe FAIBLE-1 : le serveur ne met plus le chemin dans ses messages — ce
     scénario est une ceinture, il vérifie que masquerChemin tient si un chemin fuite).

Usage : python3 tests/test_menu_apparence_page.py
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

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def derouler(node, coffre):
    """Un serveur sur un coffre neuf, la page jouée dans Chromium ; rend ce qu'elle a émis."""
    donnees = tempfile.mkdtemp(prefix="obsia-20c2-page-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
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
        sortie = subprocess.run([node, os.path.join(ICI, "phase20c2.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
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
    node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        sys.exit(1)

    coffre = tempfile.mkdtemp(prefix="obsia-20c2-page-coffre-")
    try:
        vu, sortie = derouler(node, coffre)
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
    verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "apparence-existe" in vu,
             sortie.stderr[-600:])

    # 1. Le menu Apparence existe dans Configuration, avec les cinq dispositions.
    a = vu.get("apparence-existe", {})
    verifier("1. le menu Apparence a son entrée dans Configuration",
             a.get("entreeExiste") is True and a.get("entreeDansMenu") is True, str(a))
    verifier("1. … et liste les cinq dispositions toutes faites",
             set(a.get("presets") or []) == {"deux-fil-large", "trois-fil-centre", "trois-egales",
                                             "quatre-egales", "une-colonne-fil-seul"}, str(a.get("presets")))

    # 2. Chaque disposition toute faite donne ses largeurs à l'écran.
    l1280 = (vu.get("largeurs-1280") or {}).get("largeurs") or {}
    l2560 = (vu.get("largeurs-2560") or {}).get("largeurs") or {}
    # À 1280 px : deux-fil-large → 2 colonnes (1/4 + 3/4), trois-fil-centre → 3 colonnes,
    # trois-egales → 3 égales, quatre-egales → 4 égales, une-colonne-fil-seul → 1 colonne.
    verifier("2. deux-fil-large donne 2 colonnes à 1280 px", len(l1280.get("deux-fil-large", [])) == 2, str(l1280.get("deux-fil-large")))
    verifier("2. trois-fil-centre donne 3 colonnes à 1280 px", len(l1280.get("trois-fil-centre", [])) == 3, str(l1280.get("trois-fil-centre")))
    verifier("2. trois-egales donne 3 colonnes égales à 1280 px",
             len(l1280.get("trois-egales", [])) == 3
             and len(set(l1280.get("trois-egales", []))) == 1, str(l1280.get("trois-egales")))
    verifier("2. quatre-egales donne 4 colonnes à 1280 px", len(l1280.get("quatre-egales", [])) == 4, str(l1280.get("quatre-egales")))
    verifier("2. une-colonne-fil-seul donne 1 colonne à 1280 px", len(l1280.get("une-colonne-fil-seul", [])) == 1, str(l1280.get("une-colonne-fil-seul")))
    # À 2560 px : idem.
    verifier("2. deux-fil-large donne 2 colonnes à 2560 px", len(l2560.get("deux-fil-large", [])) == 2, str(l2560.get("deux-fil-large")))
    verifier("2. trois-fil-centre donne 3 colonnes à 2560 px", len(l2560.get("trois-fil-centre", [])) == 3, str(l2560.get("trois-fil-centre")))
    verifier("2. trois-egales donne 3 colonnes égales à 2560 px",
             len(l2560.get("trois-egales", [])) == 3
             and len(set(l2560.get("trois-egales", []))) == 1, str(l2560.get("trois-egales")))
    verifier("2. quatre-egales donne 4 colonnes à 2560 px", len(l2560.get("quatre-egales", [])) == 4, str(l2560.get("quatre-egales")))
    verifier("2. une-colonne-fil-seul donne 1 colonne à 2560 px", len(l2560.get("une-colonne-fil-seul", [])) == 1, str(l2560.get("une-colonne-fil-seul")))
    # Le fil large est bien plus large que la colonne de gauche en deux-fil-large.
    dl = l1280.get("deux-fil-large", [])
    verifier("2. deux-fil-large : le fil est plus large que la colonne de gauche",
             len(dl) == 2 and dl[1] > dl[0], str(dl))

    # 2c. Le fil atterrit dans la colonne la plus large de chaque preset
    # (relecture #84, F1 : avant, aucune assertion ne regardait où posait le fil).
    cd = (vu.get("largeurs-1280") or {}).get("colonneDuFil") or {}
    verifier("2. le fil est dans la colonne 2 (la large) en deux-fil-large",
             cd.get("deux-fil-large") == "1", str(cd))
    verifier("2. le fil est dans la colonne 2 (au centre) en trois-fil-centre",
             cd.get("trois-fil-centre") == "1", str(cd))
    verifier("2. le fil est dans la colonne 2 en trois-egales",
             cd.get("trois-egales") == "1", str(cd))
    verifier("2. le fil est dans la colonne 2 en quatre-egales",
             cd.get("quatre-egales") == "1", str(cd))
    verifier("2. le fil est dans la seule colonne en une-colonne-fil-seul",
             cd.get("une-colonne-fil-seul") == "0", str(cd))

    # 2c-bis. La colonne du fil est celle de largeur maximale — pas un indice codé
    # en dur (relecture #84, 2e passe, N5-bis : avant, un preset dont le CSS
    # mettrait le fil dans une colonne étroite passait les assertions).
    for preset in ["deux-fil-large", "trois-fil-centre", "trois-egales", "quatre-egales", "une-colonne-fil-seul"]:
        largeurs = l1280.get(preset) or []
        indice = cd.get(preset)
        if not largeurs or indice is None:
            verifier(f"2. {preset} : colonne du fil = colonne la plus large", False, f"largeurs={largeurs} colonneFil={indice}")
            continue
        maxLargeur = max(largeurs)
        largeurColonneFil = largeurs[int(indice)]
        verifier(f"2. {preset} : la colonne du fil est la plus large ({largeurColonneFil} == max {maxLargeur})",
                 largeurColonneFil == maxLargeur, f"largeurs={largeurs} colonneFil={indice}")

    # 2d. Transition « une colonne, le fil seul » → « deux colonnes, fil large » :
    # le fil atterrit dans la colonne large (3fr), pas dans l'étroite (relecture #84, S1).
    s1 = vu.get("transition-s1", {})
    verifier("2. après « une colonne, le fil seul » → « deux-fil-large », le fil est dans la colonne large",
             s1.get("colonneFil") == "1" and (s1.get("largeurColonneFil") or 0) > 600,
             str(s1))

    # 3. Placer un module depuis Apparence.
    p = vu.get("placer-module", {})
    verifier("3. placer un module dans une colonne réussit",
             bool(p.get("ok")) and p.get("dansColonne") == "2" and p.get("visible") is True, str(p))

    # 3b. Retirer un module.
    r = vu.get("retirer-module", {})
    verifier("3. retirer un module le renvoie au tiroir, fermé",
             bool(r.get("ok")) and r.get("dansTiroir") is True and r.get("visible") is False, str(r))

    # 4. Une disposition sans le fil est refusée.
    sf = vu.get("sans-fil", {})
    verifier("4. une disposition sans le fil est refusée, avec une raison",
             sf.get("refuse") is True and "fil" in (sf.get("raison") or "").lower(), str(sf))

    # 5. Le réglage survit à un rechargement.
    pe = vu.get("persistance", {})
    av, ap = pe.get("avant") or {}, pe.get("apres") or {}
    verifier("5. le preset survit à un rechargement",
             av.get("preset") == "trois-fil-centre" and ap.get("preset") == "trois-fil-centre",
             f"{av.get('preset')} → {ap.get('preset')}")
    verifier("5. … et les modules placés aussi",
             av.get("colonnes") == ap.get("colonnes") and "fournisseurs" in str(ap.get("colonnes")),
             f"{av.get('colonnes')} → {ap.get('colonnes')}")

    # 6. « Une colonne, le fil seul » rend l'écran épuré.
    fs = vu.get("fil-seul", {})
    verifier("6. une colonne, le fil seul : une seule colonne, le fil visible",
             fs.get("uneSeuleColonne") is True and fs.get("filDansLaColonne") is True and fs.get("filVisible") is True,
             str(fs))
    verifier("6. … et les conversations restent dans la colonne (obligatoires, US-70)",
             fs.get("conversationsDansColonne") is True, str(fs))

    # 7. Le menu est navigable au clavier.
    cl = vu.get("clavier", {})
    verifier("7. l'entrée Apparence est focusable au clavier",
             cl.get("focusable") is True, str(cl))
    # Le panneau est bien fermé à ce point de la mesure (relecture #84, N4 :
    # avant, `menuCache` était mesuré mais jamais asserté).
    verifier("7. le panneau Apparence est fermé quand on ne l'a pas ouvert",
             cl.get("menuCache") is True, str(cl))

    # 8. Un module inconnu est refusé par la page.
    mi = vu.get("module-inconnu", {})
    verifier("8. un module inconnu est refusé par la page, avec une raison",
             mi.get("refuse") is True and "inconnu" in (mi.get("raison") or "").lower(), str(mi))

    # 9. Le panneau Apparence porte les contrôles de placement (relecture #84, M2).
    cp = vu.get("controles-placement", {})
    verifier("9. le panneau Apparence liste les panneaux et où ils s'affichent",
             cp.get("menuOuvert") is True and cp.get("listePresente") is True and (cp.get("nbLignes") or 0) >= 3,
             str(cp))
    # Remplacées (menu Apparence lisible, tranche 2, 2026-12-10) : les jetons
    # ◀ ▶ ✕ et « → N » laissent la place à un choix « Où l'afficher » par
    # panneau ; chaque assertion garde son sens sur la nouvelle forme.
    verifier("9. … le fil a son choix, sans « Masqué » (il ne se retire jamais)",
             cp.get("choixFil") is True and cp.get("filSansMasque") is True, str(cp))
    verifier("9. … un panneau placé se déplace vers chaque colonne",
             cp.get("placeDeplacable") is True, str(cp))
    verifier("9. … un panneau masqué se place dans chacune des colonnes",
             cp.get("mcpMasque") is True and cp.get("colonnesPourMcp") == 3, str(cp))
    verifier("9. … les colonnes se nomment par leur place, pas par un numéro",
             cp.get("nomsColonnes") == ["Masqué", "À gauche", "Au centre", "À droite"], str(cp.get("nomsColonnes")))

    # 10. Échap ferme le panneau Apparence (relecture #84, F10).
    ef = vu.get("echap-ferme", {})
    ei = vu.get("echap-interieur", {})
    verifier("10. Échap sur le bouton ferme le panneau ouvert",
             ef.get("ouvertAvant") is True and ef.get("fermeParEchap") is True, str(ef))
    verifier("10. Échap depuis l'intérieur du panneau le ferme",
             ei.get("ouvertAvant") is True and ei.get("fermeParEchap") is True, str(ei))

    # 11. Le preset courant est coché au chargement, sans aucun clic (relecture #84, F9).
    # Enquête du filet (2026-11-13) : l'ordre est inversé à dessein — la ligne de
    # coque.js qui applique le défaut au démarrage est retardée jusqu'à APRÈS la
    # relecture de la disposition de session. Sans garde dans coque.js, la coche et
    # le preset affiché divergent (le rouge attendu, déterministe) ; le retard mal
    # posé se dit aussi (`retardPose`), il ne laisse pas mesurer une page ordinaire.
    cac = vu.get("coche-au-chargement", {})
    verifier("11. le retardateur du démarrage est réellement posé",
             cac.get("retardPose") is True, str(cac))
    verifier("11. au chargement, le preset courant porte aria-pressed",
             cac.get("presetCoche") == "quatre-egales" and cac.get("presetCourant") == "quatre-egales",
             str(cac))

    # 11 bis. La disposition arrive avant `equipes.js` (réseau lent) : elle est reprise.
    eer = vu.get("equipes-en-retard", {})
    verifier("11 bis. la disposition est réellement posée avant equipes.js", eer.get("poseeAvant") is True, str(eer))
    verifier("11 bis. … et l'écran finit de la poser : le preset courant est coché",
             eer.get("presetCoche") == "quatre-egales" and eer.get("presetCourant") == "quatre-egales", str(eer))

    # 12. Un échec de persistance se dit (relecture #84, M3).
    ep = vu.get("echec-persistance", {})
    verifier("12. un POST /disposition refusé (500) annonce le refus dans la zone prévue",
             ep.get("annonce") is True and "enregistr" in (ep.get("message") or "").lower(),
             str(ep))

    # 13. Réduire le nombre de colonnes dit quels modules partent au tiroir (relecture #84, M4).
    mt = vu.get("modules-au-tiroir", {})
    # Le message dit « masqué » depuis le 2026-12-10 (menu Apparence lisible),
    # plus « tiroir » : même annonce, avec le mot de l'utilisateur.
    verifier("13. réduire les colonnes annonce les modules masqués",
             mt.get("annonce") is True and "masqué" in (mt.get("message") or "").lower(), str(mt))
    verifier("13. … au singulier pour un seul panneau (« Réaffichez-le », relecture 2026-12-10)",
             "réaffichez-le " in (mt.get("message") or "").lower(), str(mt))
    verifier("13. … et le module est bien au tiroir",
             mt.get("fournisseursAuTiroir") is True, str(mt))
    # Le message tient après le POST (relecture #84, 2e passe, M4-bis : avant,
    # « tenter » le levait à l'aboutissement, le test mesurait un clignotement).
    verifier("13. … et le message tient après le POST (pas levé par « tenter »)",
             mt.get("messageTient") is True, str(mt))

    # 14. Les contrôles de placement cliqués pour de vrai (relecture #84, 2e passe,
    # N4-bis : avant, aucun test ne cliquait ◀ ▶ ✕ — un câblage inversé passait).
    cp2 = vu.get("clics-placement", {})
    verifier("14. ouvrir Apparence ferme le menu Configuration (N7-bis)",
             cp2.get("menuConfigFerme") is True, str(cp2))
    verifier("14. ArrowDown avance le focus d'exactement un bouton (4e passe)",
             cp2.get("flecheBas") is True, str(cp2))
    verifier("14. ArrowUp recule le focus d'exactement un bouton (4e passe)",
             cp2.get("flecheHaut") is True, str(cp2))
    verifier("14. ArrowDown boucle du dernier bouton au premier (4e passe)",
             cp2.get("boucle") is True, str(cp2))
    # 14 : « ▶ » et « ✕ » sont devenus le choix « Où l'afficher » (tranche 2,
    # 2026-12-10) ; mêmes mesures sur un vrai changement du choix.
    verifier("14. choisir la colonne suivante déplace le module d'exactement une colonne",
             cp2.get("clicDroite") is True and cp2.get("uneColonne") is True,
             f"avant={cp2.get('colonneAvant')} après={cp2.get('colonneApres')}")
    verifier("14. … le focus reste sur le choix du même module (N1-bis)",
             cp2.get("focusTenu") is True, str(cp2))
    verifier("14. … et le déplacement est enregistré au serveur",
             cp2.get("persiste") is True, str(cp2))
    verifier("14. choisir « Masqué » retire le module (au tiroir)",
             cp2.get("clicRetirer") is True and cp2.get("auTiroir") is True, str(cp2))
    verifier("14. … et le retrait est enregistré au serveur (3e passe)",
             cp2.get("persisteRetrait") is True, str(cp2))

    # 15. « Une colonne, le fil seul » annonce un choix, pas un manque de colonnes
    # (relecture #84, 2e passe, N2-bis).
    fsa = vu.get("fil-seul-annonce", {})
    msg = (fsa.get("message") or "").lower()
    # « masqué » remplace « tiroir » dans le message (2026-12-10).
    verifier("15. « une colonne, le fil seul » annonce les modules masqués",
             fsa.get("annonce") is True and "masqué" in msg, str(fsa))
    verifier("15. … en disant « ne garde que le fil », pas « pas assez de colonnes »",
             "ne garde que le fil" in msg and "pas assez de colonnes" not in msg, str(fsa))
    # US-70 (phase 24, tranche E4) : le message dit aussi « et les conversations »,
    # puisque le module Conversations est obligatoire et reste dans le preset.
    # L'invitation dit « Réaffichez » depuis le 2026-12-10 : elle est cherchée aussi.
    verifier("15. … sans inviter à replacer (preset épuré, 3e passe)",
             "replacez" not in msg and "réaffichez" not in msg, str(fsa))
    verifier("15. … et le message tient après le POST (3e passe)",
             fsa.get("messageTient") is True, str(fsa))

    # 16. En cas d'échec d'enregistrement, l'annonce du tiroir n'écrase pas
    # l'avertissement de persistance (relecture #84, 3e passe, M3-bis).
    ept = vu.get("echec-persistance-tiroir", {})
    verifier("16. la précondition est vraie : « équipes » est en colonne 4 avant le clic (5e passe, FAIBLE-2)",
             ept.get("auTiroirAttendu") is True, str(ept))
    verifier("16. POST refusé + modules au tiroir : le message de persistance est dit",
             ept.get("persistanceDite") is True, str(ept))
    verifier("16. … et le message du tiroir n'apparaît pas (garde du .then)",
             ept.get("tiroirAbsent") is True, str(ept))
    verifier("16. … et le message tient après l'échec",
             ept.get("messageTient") is True, str(ept))

    # 17. Au chargement, un GET /disposition refusé ne montre pas le chemin
    # absolu du fichier (relecture #84, 4e passe, N9-bis : le masquage
    # n'existait qu'à l'enregistrement).
    lcm = vu.get("lecture-chemin-masque", {})
    verifier("17. un GET /disposition refusé au chargement annonce le refus",
             lcm.get("annonce") is True, str(lcm))
    verifier("17. … sans montrer le chemin absolu du fichier",
             lcm.get("cheminMasque") is True, str(lcm))
    verifier("17. … en gardant le nom du fichier",
             lcm.get("nomPresent") is True, str(lcm))

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("Tranche C2 (page) : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
