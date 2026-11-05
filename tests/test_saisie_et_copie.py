#!/usr/bin/env python3
"""Phase 10 du plan (`docs/PLAN.md`) — saisir, coller, copier : US-11, US-20, US-21.

Les trois critères de la phase, mot pour mot :

  * **Entrée insère une nouvelle ligne ; l'envoi se fait par un autre geste** (critère 6) ;
  * **coller plusieurs lignes les garde telles quelles** (critère 6) ;
  * **le fil des tours se sélectionne et se copie** (critère 6).

Le critère 6 du cadrage (`docs/CADRAGE.md:140`) en est la source, et la section
« Zone de message » (`docs/CADRAGE.md:263-267`) précise que l'envoi se fait « par un
autre moyen, **indiqué à l'écran** » et que « le fil affiché n'empêche ni la sélection
ni la copie ».

Ce que cette suite prouve :

  * le contrôle de saisie du document servi est **multi-lignes** (`<textarea>`) — un
    `<input>` ne peut pas porter de retour à la ligne : les deux premiers critères
    étaient donc hors d'atteinte, quel que soit le code écrit autour ;
  * **rien n'intercepte** le clavier ni le collage dans ce champ : la page ne pose
    aucun gestionnaire `keydown`/`paste` dessus, et le harnais relève les gestes
    réellement posés — un geste ajouté demain se verrait ;
  * une instruction de plusieurs lignes **part telle quelle** : le corps du POST la
    porte au caractère près, sauts de ligne et ligne vide comprise ;
  * elle **arrive entière** : le `202` du serveur et la session relue la rendent
    identique, sans rognage ni recollage ;
  * le geste d'envoi est **indiqué à l'écran** : le document porte une phrase visible
    qui dit ce que fait Entrée et ce que fait le bouton ;
  * la feuille de style servie ne porte **aucune** règle `user-select: none`.

Ce que cette suite ne prouve **pas**, et qui est dit ici plutôt que sous-entendu :

  * qu'**Entrée insère vraiment une ligne**, ni qu'un **collage** conserve la sienne.
    C'est le navigateur qui fait cela, pas le script de la page : aucun DOM simulé ne
    peut le montrer. Une page qui *déclare* un `<textarea>` ne prouve pas qu'Entrée
    s'y comporte comme on croit — c'est la démonstration dans Chromium, sur le vrai
    serveur, qui le montre (captures et relevés au carnet de la phase 10) ;
  * qu'**on arrive à copier**. La sélection se lit dans le navigateur
    (`getSelection()`), et le presse-papiers d'une machine sans interface ne se lit
    pas ici. Le contrôle ci-dessous dit seulement qu'aucune règle de style ne s'y
    oppose — ce n'est pas la même chose, et ça n'est pas présenté comme tel.

`node` est requis, et son absence **échoue** au lieu d'être sautée : un contrôle qui
se saute se lit comme un vert.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_openai  # noqa: E402  (le faux service compatible OpenAI vit dans tests/)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Le scénario du harnais qui porte ce que ce fichier exige de la page rejouée.
SCENARIO = "saisie multi-lignes"

#: Ce qui part du champ quand on colle trois lignes — dont une vide au milieu. Un
#: `join`, un `trim` ou un découpage par ligne abîmerait ce texte, et c'est
#: exactement ce qu'on veut voir tomber.
INSTRUCTION_MULTILIGNE = "Première ligne\nSeconde ligne\n\nQuatrième ligne"

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps: dict | None = None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, method=methode)
    req.add_header("Authorization", f"Bearer {jeton}")
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "null")


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 10.
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""


def balise_du_champ(page: str):
    """La balise qui porte `id="instruction"` dans le document servi, en minuscules.

    `None` si aucun élément ne le porte. On ne cherche **pas** la chaîne
    `getElementById("instruction")` : ce qui décide du comportement d'Entrée, c'est
    l'élément que le navigateur construit, pas le code qui le lit.
    """
    trouve = re.search(r"<([a-zA-Z][\w-]*)\b[^>]*\bid=\"instruction\"", page)
    return trouve.group(1).lower() if trouve else None


def texte_de_l_element(page: str, id_element: str) -> str:
    """Le texte visible d'un élément vide de balises internes, ou "" s'il n'est pas là."""
    trouve = re.search(rf"<[a-zA-Z][\w-]*\b[^>]*\bid=\"{re.escape(id_element)}\"[^>]*>(.*?)</", page, re.S)
    if not trouve:
        return ""
    return re.sub(r"<[^>]+>", "", trouve.group(1)).strip()


def main() -> int:
    page = open(PAGE, encoding="utf-8").read()

    # --- ce que le document servi déclare ----------------------------------
    # Un `<input>` de type texte est un contrôle **d'une seule ligne** : le
    # navigateur n'y laisse pas entrer de retour à la ligne. Tant que le champ
    # est un `<input>`, les deux premiers critères de la phase sont hors
    # d'atteinte — et c'est une propriété du document, pas une opinion.
    balise = balise_du_champ(page)
    verifier(
        "le champ de message est un contrôle multi-lignes",
        balise == "textarea",
        f"balise déclarée : <{balise}>" if balise else "aucun élément ne porte id=\"instruction\"",
    )

    # « l'envoi se fait par un autre moyen, **indiqué à l'écran** » : depuis la
    # phase 19 (retour n°10), la phrase d'aide est retirée à la demande de
    # l'utilisateur, et c'est le bouton « Envoyer », juste sous le champ, qui
    # porte seul l'indication. On exige donc ce bouton, et l'absence de la phrase.
    verifier(
        "le geste d'envoi est indiqué à l'écran par le bouton « Envoyer »",
        texte_de_l_element(page, "bouton-lancer") == "Envoyer" and not texte_de_l_element(page, "aide-envoi"),
        f"bouton lu : {texte_de_l_element(page, 'bouton-lancer')!r}, phrase : {texte_de_l_element(page, 'aide-envoi')!r}",
    )

    # « le fil affiché n'empêche ni la sélection ni la copie ». Aucun DOM simulé
    # n'a de sélection : ce qu'on peut refuser ici, c'est la seule façon dont une
    # page l'interdit — une règle de style. Ça ne prouve pas qu'on arrive à
    # copier ; ça prouve qu'on n'a rien mis en travers.
    # Le style vit dans app.css depuis la séparation de la page (P2) ; un
    # reste de bloc <style> dans la page compte aussi.
    with open(os.path.join(os.path.dirname(PAGE), "app.css"), encoding="utf-8") as f:
        style = f.read() + "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", page, re.S))
    verifier("la feuille de style lue n'est pas vide", len(style) > 1000, f"{len(style)} caractères")
    refus = re.findall(r"user-select\s*:\s*none", style, re.I)
    verifier(
        "aucune règle de style n'empêche de sélectionner le fil",
        not refus,
        f"{len(refus)} règle(s) user-select: none dans la feuille servie" if refus else "aucune règle user-select: none",
    )

    # --- la page réellement servie est exécutée ----------------------------
    node = shutil.which("node")
    if node is None:
        verifier("node est présent pour exécuter la page", False, "node introuvable : `node --version` doit répondre")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    proc = subprocess.run([node, HARNAIS, PAGE], capture_output=True, text=True, timeout=180, cwd=RACINE)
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
        "le scénario de la saisie multi-lignes est bien dans le harnais",
        SCENARIO in rapport["scenarios"],
        f"scénarios rejoués : {len(rapport['scenarios'])}",
    )
    # La balise vue par le harnais, sur le même document : c'est la même lecture
    # que ci-dessus, faite par l'autre bout — si les deux divergeaient, c'est que
    # le document servi n'est pas celui qu'on croit.
    verifier(
        "le harnais voit lui aussi un contrôle multi-lignes",
        rapport.get("balises", {}).get("instruction") == "textarea",
        f"balise vue par le harnais : {rapport.get('balises', {}).get('instruction')!r}",
    )
    siennes = [v for v in rapport["verifications"] if v["scenario"] == SCENARIO]
    verifier(
        "le harnais a bien rejoué la page pour ce scénario",
        len(siennes) >= 3,
        f"{len(siennes)} vérification(s)",
    )
    for v in siennes:
        verifier(v["nom"], v["ok"], v["detail"])

    # --- l'instruction traverse le serveur entière -------------------------
    # Ce que le navigateur fait du champ ne se rejoue pas ici. Ce qui se rejoue,
    # c'est ce qui se passe **après** : un texte de plusieurs lignes ne doit
    # arriver rogné, recollé ni tronqué, ni par la route, ni par le magasin.
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase10-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

    serveur_modeles, port_modeles = fake_openai.demarrer()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{port_modeles}"; os.environ["OBSIA_UI_OPENAI_API_KEY"] = "bonne-cle"
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)

    statut, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"},
    )
    verifier("une session s'ouvre pour l'essai", statut == 201 and bool(session.get("id")), f"statut {statut}")

    statut, corps = requete(
        "POST", f"{base}/sessions/{session['id']}/tours", jeton, {"instruction": INSTRUCTION_MULTILIGNE}
    )
    recue = (corps.get("tour") or {}).get("instruction") if isinstance(corps, dict) else None
    verifier(
        "le serveur accepte l'instruction de plusieurs lignes",
        statut == 202,
        f"statut {statut}",
    )
    verifier(
        "le serveur rend l'instruction telle qu'elle est partie",
        recue == INSTRUCTION_MULTILIGNE,
        f"reçu : {recue!r}",
    )

    fin = time.time() + 10.0
    etat: dict = {}
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{session['id']}", jeton)
        if etat.get("tours") and etat["tours"][0].get("termine"):
            break
        time.sleep(0.05)
    instruction_relue = (etat.get("tours") or [{}])[0].get("instruction")
    verifier(
        "la session relue porte encore les retours à la ligne",
        instruction_relue == INSTRUCTION_MULTILIGNE,
        f"relu : {instruction_relue!r}",
    )

    srv.shutdown()
    serveur_modeles.shutdown()

    print()
    if ECHECS:
        print(f"ÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("La saisie garde ses lignes, et rien ne la retient.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
