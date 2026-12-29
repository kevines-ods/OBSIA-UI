#!/usr/bin/env python3
"""Un refus du serveur se dit à l'écran — sur **tous** les chemins.

Ce fichier n'appartient à aucune phase du plan : il répare un défaut dans du code
que le plan déclare déjà livré (`docs/PLAN.md`, phase 1 : « un modèle injoignable
produit un message distinct nommant le modèle en cause » et « l'absence de session
active affiche l'état vide prévu »). Voir le carnet
`2026-10-16-OBSIA-UI-refus-http.md` du coffre.

Ce que ce fichier prouve :

  * un statut HTTP non-2xx ne peut plus passer pour un résultat. `appel` lève, et
    le corps d'un refus n'est **jamais** traité comme une réponse ;
  * **on ne perd plus ce qu'on a tapé** : le champ d'instruction ne se vide qu'après
    un envoi accepté — le scénario rapporté (agent disparu, tour refusé en 400) est
    rejoué tel quel, et l'instruction survit au refus ;
  * la raison du refus **atteint l'écran**, pour **chaque geste** de l'interface —
    y compris les dix gestes simulés ici un par un, serveur qui refuse ;
  * « Aucune session en cours » ne sert plus à deux situations différentes : elle
    ne s'affiche que lorsqu'il n'y a réellement aucune session ;
  * un réseau injoignable se dit, et n'est pas confondu avec « aucune session ».

Comment : la page **réellement servie** est exécutée sous `node`
(`tests/harnais_page.mjs`, le harnais commun), son `<script>` extrait du fichier,
dans un DOM simulé et avec un `fetch` simulé. Rien n'est recopié de `app.html` :
si la page change, le test suit — et s'il tombe, c'est la page qui a changé de
comportement. Son nom a été changé le 2026-10-16 (il s'appelait
`harnais_refus_http.mjs`) : son métier est depuis toujours d'exécuter la page
servie, et la phase 9 lui a demandé des scénarios qui ne parlent pas de refus.
Le comparateur ci-dessous n'exige que **ses** scénarios (`SCENARIOS_ATTENDUS`) :
retirer l'un d'eux se voit.

Ce que ce fichier ne prouve **pas**, et qui est dit ici plutôt que sous-entendu :

  * que le refus est *joli*, lisible pour un lecteur d'écran ou visible sans
    couleur : le CSS n'est pas évalué ici, et une capture d'écran ne se rejoue pas.
    C'est la démonstration dans Chromium qui le montre, sur le vrai serveur ;
  * qu'aucun chemin ne lève d'exception inattendue **en dehors** des gestes listés.
    La liste est confrontée à celle que la page porte réellement, pour qu'un geste
    ajouté demain se voie — mais un appel `appel(...)` posé dans une fonction que
    personne n'appelle n'est vu par personne.

`node` est requis, et son absence **échoue** au lieu d'être sautée : un contrôle
qui se saute se lit comme un vert, et ce test est le seul qui regarde l'écran.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from page_source import lire_page  # noqa: E402

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Les scénarios du harnais qui portent ce que ce fichier exige. Ils sont
#: **exigés nommément** : le harnais en porte d'autres (la phase 9), et un
#: scénario retiré du harnais doit faire tomber ce test-là plutôt que de
#: ressembler à un silence.
SCENARIOS_ATTENDUS = [
    "tour refusé",
    "tour accepté",
    "refus levé",
    "réseau injoignable",
    "corps non JSON",
    "enchaînement",
    "état vide",
    "tous les gestes",
    "chargement",
]

#: Les gestes de l'interface, tels que la page les porte. Cette liste est
#: confrontée à celle que le harnais relève **dans la page réelle** : un geste
#: ajouté sans être ajouté ici fait tomber le test au lieu de passer inaperçu.
GESTES_ATTENDUS = [
    # Phase 18, tranche E : le panneau Agents — renommer et supprimer une
    # version passent par le panneau lui-même.
    # Phase 21 : cocher les MCP d'une version, choisir la version par défaut.
    "agents:change",
    "agents:click",
    # DESIGN §1 bis (2026-12-08) : la barre d'onglets du téléphone — des gestes
    # **locaux** (ouvrir un écran plein, revenir au fil), mesurés dans Chromium
    # par `tests/test_barre_onglets.py`.
    "barre-onglets:click",
    # 2026-11-18 (#244) : geste **local** — cocher un MCP réservé sans shell
    # grise « outils du harnais » (éprouvé par tests/test_gmail_sans_shell.py).
    "bloc-version-mcp:change",
    "bouton-agents:click",
    # Les modèles favoris (cadrage des versions d'agent, 2026-12-09).
    "bouton-ajouter-favori:click",
    # Phase 24, tranche E2 (US-66) : « Annuler » referme le formulaire de
    # création/édition — un geste **local**, éprouvé dans Chromium par
    # `tests/test_panneau_agents_page.py`.
    "bouton-annuler-version:click",
    "bouton-appairer:click",
    # Phase 20, tranche C2 : le menu Apparence — des gestes **locaux** (ouvrir le
    # sous-menu, le fermer à Échap, parcourir au clavier), qui ne demandent rien
    # au serveur ; ce qu'ils font est mesuré dans Chromium par
    # `tests/test_menu_apparence_page.py`.
    "bouton-apparence:click",
    "bouton-apparence:keydown",
    # Phase 29 (US-86) : arrêter le tour en cours.
    "bouton-arreter:click",
    # Tranche 2b du carnet bornes : « Fixer » un réglage personnalisé des
    # bornes de sortie — une écriture au serveur (`POST /bornes`), refusée
    # elle nomme sa route ; le reste du contrôle vit dans
    # `tests/test_reglages_bornes.py`.
    "bouton-bornes:click",
    "bouton-chantiers:click",
    # Phase 18, tranche C : le sous-menu Configuration. Des gestes **locaux**
    # (ouvrir, fermer, parcourir) : ils ne demandent rien au serveur, et sont
    # éprouvés ici pour qu'aucune exception ne s'en échappe ; ce qu'ils font est
    # mesuré dans Chromium par `tests/test_sous_menu_configuration.py`.
    "bouton-configuration:click",
    "bouton-configuration:keydown",
    # Phase 19 : ouvrir la section Contexte (rien n'y part au serveur).
    "bouton-contexte:click",
    # M6 (US-107) : le titre « Conversations closes » replie ou déplie la
    # section, local ; ses lignes passent par le panneau (panneau-gauche:click).
    "bouton-conversations-closes:click",
    # Phase 18, tranche F : la coque grand écran. Ouvrir le tiroir des
    # conversations (☰), replier un panneau, le « + » : des gestes locaux ;
    # le panneau de gauche porte ouvrir, renommer, supprimer et le chantier.
    "bouton-conversations:click",
    # Phase 24, tranche E2 (US-66) : déplier/replier le formulaire de création
    # — un geste **local**, éprouvé dans Chromium par
    # `tests/test_panneau_agents_page.py`. (Trié avant « bouton-creer-version:click » :
    # « - » précède « : » dans l'ordre du relevé.)
    "bouton-creer-version-deplier:click",
    "bouton-creer-version:click",
    "bouton-creer:click",
    # Phase 20, tranche D (US-53) : « Revenir à la disposition par défaut » —
    # une écriture (efface la copie propre), refusée elle nomme sa route.
    "bouton-defaut-disposition:click",
    # Phase 16 : le seul geste de la voix qui parte d'un clic. Il est **local**
    # quand le micro manque (pas de contexte sûr, pas de `MediaRecorder`), et
    # c'est ce que le harnais éprouve : il ne demande rien au serveur et ne
    # rejette rien hors de l'écran. La dictée réelle se prouve à la main, le
    # carnet de la phase 16 dit où.
    "bouton-dicter:click",
    "bouton-enregistrer-fournisseur:click",
    # 2026-11-16 : Configuration → Voix, enregistrer et tester.
    "bouton-enregistrer-voix:click",
    # Phase 14 : deux gestes de lecture, et c'est tout — il n'existe pas de geste
    # du coffre qui écrive. Refusés, ces deux-là doivent nommer leur route comme
    # les autres : lire un fichier n'est pas une raison de se taire sur un échec.
    "bouton-fichiers:click",
    # Phase 18, tranche D : le panneau Fournisseurs — l'ouvrir (une lecture) et
    # ses gestes d'écriture (enregistrer, éprouver, effacer la clé, supprimer).
    "bouton-fournisseurs:click",
    # 2026-12-11 : Réglages → Installer l'application. Geste local, aucune route.
    "bouton-installer:click",
    "bouton-lancer:click",
    # Phase 13 : lire la liste des serveurs MCP (une lecture, aucun refus
    # possible du côté du coffre) puis en embarquer un, qui écrit — dans le
    # dossier de données de l'interface, jamais dans le coffre.
    "bouton-mcp:click",
    # Tranche U1 : la section « Mise à jour » — une lecture du clone.
    "bouton-mise-a-jour:click",
    "bouton-nouvelle:click",
    # 2026-11-16 : le « + » de la barre de conversation, local.
    "bouton-options:click",
    "bouton-options:keydown",
    # O4b (US-116) : le module « Orchestrateur », son modèle et son journal.
    "bouton-orchestrateur:click",
    # O4a (US-123) : l'interrupteur de l'orchestration, au menu Configuration.
    "bouton-orchestration:click",
    "bouton-plus-session:click",
    # M5 (US-106) : le titre « Projets en attente » replie ou déplie la section,
    # local ; ses projets passent par le panneau (panneau-gauche:click).
    "bouton-projets-attente:click",
    # Phase 12 : le seul geste qui écrit dans la session sans passer par un tour.
    # Refusé, il doit nommer sa route comme les autres — un geste qui vide un fil et
    # se taît quand il échoue serait le pire des deux mondes.
    # 2026-12-10 : le même geste depuis le menu « + » du téléphone.
    "bouton-reinitialiser-menu:click",
    "bouton-reinitialiser:click",
    # Phase 18 : renommer la conversation ouverte. Le crayon de la barre est
    # parti le 2026-11-05 (il doublait celui de chaque ligne du panneau) : le
    # seul chemin passe par la ligne, un écouteur délégué sur
    # `data-renommer-session`, qui ne porte pas d'identifiant de geste ici.
    # Phase 24, tranche E4 (US-69) : le bouton de rétraction du module
    # Conversations — un geste **local** (pas d'appel au serveur), éprouvé
    # dans Chromium par `tests/test_conversations_retractable_page.py`.
    "bouton-retracter-conversations:click",
    # Le seul geste **local** de l'interface : fixer le seuil du contexte ne demande
    # rien au serveur. Il est ici parce qu'il est un geste, et il est éprouvé là-bas
    # sur ce qui le distingue — aucun appel ne part de lui.
    "bouton-seuil:click",
    "bouton-sous-agents:click",
    # Phase 24, tranche E2 (US-66) : supprimer la version en édition — une
    # écriture (avec confirmation), refusée elle nomme sa route.
    "bouton-supprimer-version:click",
    # Phase 15 : le tiroir du terminal. Trois gestes, tous les trois des écritures
    # (ouvrir, frapper, fermer) : refusés, ils doivent nommer leur route comme les
    # autres. Le terminal n'est jamais requis par un parcours, mais un geste qui se
    # tait quand il échoue le rendrait pire qu'inutile.
    "bouton-terminal:click",
    # Phase 24, tranche E2 (US-67) : le sous-menu « Version par défaut ▾ » —
    # des gestes **locaux** (ouvrir, fermer à Échap, parcourir au clavier), qui
    # ne demandent rien au serveur ; ce qu'ils font est mesuré dans Chromium
    # par `tests/test_panneau_agents_page.py`.
    "bouton-tester-voix:click",
    # La section Tests (#304) : ouvrir le tiroir des suites.
    "bouton-tests:click",
    "bouton-version-defaut:click",
    "bouton-version-defaut:keydown",
    # 2026-11-16 : l'entrée Configuration → Voix (née du registre des modules).
    "bouton-voix:click",
    # 2026-12-13 : pièces jointes — gestes locaux ; l'envoi passe par « Envoyer ».
    "champ-piece-jointe:change",
    "champ-piece-jointe:click",
    "chantiers:click",
    # Tranche 2b du carnet bornes : choisir un niveau de coupure des sorties
    # d'outils — une écriture au serveur (`POST /bornes`).
    "choix-bornes:change",
    # Niveaux, tranche B : régler le niveau de la conversation ouverte — une
    # écriture dans l'état de l'interface ; refusée, elle nomme sa route et le
    # choix affiché revient au niveau réel (tests/test_niveau_session.py).
    "choix-niveau:change",
    # Les modèles favoris (cadrage des versions d'agent, 2026-12-09).
    "favori-outil:change",
    # Phase 20 : fermer le tiroir temporaire (✕) — un geste local, qui ne
    # demande rien au serveur ; ce qu'il fait est mesuré dans Chromium par
    # `tests/test_modules_et_disposition.py`.
    "fermer-tiroir:click",
    # Phase 14 : un geste de lecture du coffre (bouton-fichiers est plus haut dans
    # l'ordre alphabétique). Refusé, il doit nommer sa route comme les autres.
    # Le geste « remonter » de la même tranche n'est **pas** ici : cette liste est
    # celle des gestes que la **page** porte, et remonter se fait par la ligne
    # parente du panneau, pas par une poignée propre. Son chemin attendu est
    # éprouvé dans le harnais (relecture de la PR #43, point (c)).
    "fichiers:click",
    # DESIGN §1 bis, étape 4 (2026-12-09) : sans jeton, appairer l'appareil en
    # collant le lien — un geste **local** (ranger le jeton, recharger).
    "form-appairage:submit",
    "fournisseurs:click",
    # Les modèles favoris (cadrage des versions d'agent, 2026-12-09).
    "liste-favoris:click",
    # Menu Apparence lisible, tranche 2 (2026-12-10) : « Où l'afficher » par
    # panneau — un geste local, sauf l'écriture de la disposition.
    # 2026-12-13 : le niveau, ligne du « + » — gestes locaux ; le choix passe par #choix-niveau.
    "liste-niveau:click",
    "liste-placement:change",
    # Phase 13 : embarquer ou retirer un serveur MCP pour cette interface.
    "menu-apparence:click",
    "menu-apparence:keydown",
    "menu-configuration:click",
    "menu-configuration:keydown",
    # Cadrage des versions d'agent (2026-12-09) : la ligne « Modèle » du « + ».
    "menu-modeles-session:click",
    # 2026-11-16 : le menu « + » de la barre (version et niveau), local.
    "menu-options:keydown",
    # Phase 24, tranche E2 (US-67) : choisir dans le sous-menu « Version par
    # défaut » ferme le menu ; le clic et le clavier y sont relevés comme pour
    # le menu Apparence.
    "menu-version-defaut:click",
    "menu-version-defaut:keydown",
    # 2026-12-06 : le « + » d'Envoyer — sous-menu agents → versions (même
    # agent : changement sur place ; autre agent : session neuve).
    "menu-versions-session:click",
    # 2026-12-06 : changer d'agent recharge la liste de ses versions dans le
    # formulaire « Nouvelle session » — un geste local.
    "nouveau-agent:change",
    # DESIGN §1 bis, étape 3 (2026-12-09) : la ligne « Options » de la
    # nouvelle session suit le fournisseur et le modèle — un geste local.
    "nouveau-fournisseur:change",
    "nouveau-modele:input",
    # 2026-11-17 : une version choisie masque les champs fournisseur et
    # modèle du panneau « Nouvelle session » — un geste local.
    "nouveau-version:change",
    # Relecture 2026-12-09 : ouvrir « Options » relit le choix — local.
    "nouvelle-options:toggle",
    # O4c : ouvrir la conversation ou les réglages d'un projet — gestes locaux.
    "orchestrateur-accords:submit",
    "orchestrateur-file:click",
    # O6 : cocher est local ; un lot refusé par le serveur passe par `tenter`.
    "orchestrateur-messages:change",
    "orchestrateur-messages:submit",
    "orchestrateur-modele:submit",
    "orchestrateur-outil:change",
    "orchestrateur-projets:click",
    "orchestrateur-relire:click",
    # M7 (US-125) : agent, « Changer » et version d'un projet en attente ; le
    # refus de la création se lit dans la page (test_projets_en_attente).
    "page-projet:click",
    # O3 : déplier un sous-menu de réglages — un geste local.
    # O3b : le seuil ; son refus se lit dans la page, comme celui de l'équipe.
    "page-projet:submit",
    "page-projet:toggle",
    "panneau-gauche:click",
    # DESIGN §1 bis (2026-12-08) : au téléphone, le titre de la conversation
    # ouvre la liste d'un toucher — un geste **local**.
    "piece-jointe-oter:click",
    "projet-courant:click",
    "projet-courant:keydown",
    "reprise-annuler:click",
    "reprise-continuer:click",
    "reprise-version:keydown",
    "reprise-vierge:click",
    # 2026-12-10 : le ‹ d'Apparence au téléphone rend la liste des Réglages,
    # un geste **local**.
    "retour-apparence:click",
    "sous-agents:change",
    "sous-agents:click",
    # Phase 22, B1 : choisir la version d'un sous-agent sur sa carte.
    "tache:change",
    "tache:click",
    "terminal-fermer:click",
    "terminal-saisie:keydown",
    "titre-app:click",
    "titre-app:keydown",
    # Retour du 2026-11-14 : changer d'agent recharge les MCP proposés.
    "titre-joindre:click",
    "titre-niveau:click",
    "version-agent:change",
    # 2026-11-14 : les libellés du niveau suivent le catalogue (sous-agent)
    "version-catalogue:change",
    # 2026-11-16 : la frappe au champ nom efface l'alerte « nom déjà pris ».
    "version-nom:input",
    # Tranche E : changer d'outil interroge le serveur sur ses modèles (et,
    # depuis le retour du 2026-11-14, sur les MCP proposés).
    "version-outil:change",
    # 2026-11-18 (#244) : gestes **locaux** — gmail et « outils du harnais »
    # se grisent l'un l'autre ; rien n'est demandé au serveur. Ce qu'ils font
    # est éprouvé dans Chromium par `tests/test_gmail_sans_shell.py`.
    "version-outils-harnais:change",
    # Phase 18 : un geste **local** — faire défiler le fil retient seulement si
    # l'on est en bas, pour que le fil n'y redescende pas pendant qu'on relit.
    # Il ne demande rien au serveur ; éprouvé ici pour qu'aucune exception ne
    # s'en échappe, et dans `tests/test_securite_et_mise_en_page.py` pour ce qu'il fait.
    "zone-configuration:focusout",
    "zone-fil:scroll",
]

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def main() -> int:
    page = open(PAGE, encoding="utf-8").read()

    # --- la zone de refus vit dans la page, pas dans le panneau -------------
    # `rendreTache` remplace `#tache` entièrement : un refus écrit là-dedans
    # disparaîtrait au premier rendu, c'est-à-dire avant d'avoir été lu.
    i_refus = page.find('id="refus"')
    i_tache = page.find('id="tache"')
    verifier(
        "la zone de refus est écrite dans la page, hors du panneau que `rendreTache` remplace",
        i_refus != -1 and i_tache != -1 and i_refus < i_tache and "<div id=\"tache\"></div>" in page,
        f"#refus à l'index {i_refus}, #tache à l'index {i_tache}, #tache vide dans la source",
    )
    verifier(
        "il n'y a qu'un seul endroit où un refus s'annonce",
        'id="refus-equipe"' not in page and 'id="refus-equipe"' not in lire_page(),
        "aucune zone de refus propre à un panneau : le même mécanisme sert tous les gestes",
    )

    # --- la page réellement servie est exécutée ----------------------------
    node = shutil.which("node")
    if node is None:
        verifier("node est présent pour exécuter la page", False, "node introuvable : `node --version` doit répondre")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    proc = subprocess.run(
        [node, HARNAIS, PAGE], capture_output=True, text=True, timeout=180, cwd=RACINE,
    )
    if proc.returncode != 0:
        verifier("le harnais exécute la page", False, f"node a rendu {proc.returncode} : {proc.stderr.strip()[:800]}")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    try:
        rapport = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        verifier("le harnais rend un rapport lisible", False, f"{exc} — sortie : {proc.stdout[:400]}")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    verifier(
        "la liste des gestes éprouvés est celle que la page porte",
        rapport["gestes"] == GESTES_ATTENDUS,
        f"relevés : {', '.join(rapport['gestes'])}",
    )
    manquants = [s for s in SCENARIOS_ATTENDUS if s not in rapport["scenarios"]]
    verifier(
        "les scénarios du refus montré sont tous là",
        not manquants,
        f"manquants : {', '.join(manquants)}" if manquants else f"{len(SCENARIOS_ATTENDUS)} scénarios exigés présents",
    )

    # Ce fichier ne juge que **ses** scénarios : le harnais est commun aux
    # tranches, et une vérification voisine qui tomberait ne dirait rien du refus.
    # Ce qu'il ne juge pas, il le **montre** quand même — un échec voisin qui
    # disparaîtrait sous le tapis serait pire qu'un échec ; c'est la suite qui
    # cite ce scénario qui a la charge de le refuser.
    siennes = [v for v in rapport["verifications"] if v["scenario"] in SCENARIOS_ATTENDUS]
    autres = [v for v in rapport["verifications"] if v["scenario"] not in SCENARIOS_ATTENDUS]
    verifier(
        "le harnais a bien rejoué la page",
        len(siennes) >= 20,
        f"{len(siennes)} vérifications pour ces scénarios, {len(autres)} pour d'autres tranches",
    )
    for v in siennes:
        verifier(v["nom"], v["ok"], v["detail"])

    if autres:
        print(f"\n  {len(autres)} vérification(s) d'autres tranches — montrées, pas jugées ici :")
        for v in autres:
            print(f"    [{'OK' if v['ok'] else 'ÉCHEC'}] {v['scenario']} / {v['nom']}")

    print()
    if ECHECS:
        print(f"ÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("Un refus du serveur se dit à l'écran, sur tous les chemins éprouvés.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
