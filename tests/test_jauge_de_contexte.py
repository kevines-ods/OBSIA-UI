"""Phase 11 — la jauge et le seuil (US-25, US-26, US-34 ; critères 11 et 14).

Ce que ce fichier prouve :

- **le compte** : l'usage du contexte vaut le corps de l'agent, plus l'instruction et
  la réponse de chaque tour — et **pas** le raisonnement, que le modèle ne reçoit pas
  en retour ;
- **il grandit** : un tour de plus fait monter le compte. Le critère 14 demande un
  repère qui *suit* la session ; un compte qui ne bougerait pas passerait pour une
  jauge et n'en serait pas une ;
- **il ne sort pas du dépôt** : le seuil vit sur l'appareil, donc le serveur n'a
  jamais à le connaître ;
- **la jauge est hors du fil** et existe **sans seuil**, sans rien avertir ;
- **le seuil se fixe à la main**, et **sans seuil aucune alerte ne part** ;
- **l'alerte arrive avant la limite** : elle est là alors que l'usage est encore
  *sous* le seuil fixé.

Ce que ce fichier ne prouve pas, et ne prétend pas : que le navigateur **peint** la
jauge à l'endroit voulu. La page est exécutée dans un DOM simulé
(`tests/harnais_page.mjs`) ; le rendu réel se montre à part, capture à l'appui.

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
SCENARIO = "jauge et seuil"

#: Le corps que le faux agent porte dans le coffre de l'essai. Sa longueur n'est pas
#: devinée : le test la lit dans la session et dans `contexte`, jamais en dur.
AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 11.
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""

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


def preciser(condition: bool, detail: str) -> str:
    """Le détail ne sert que quand ça échoue : une ligne verte qui annonce un manque
    se contredit et fait douter du reste du rapport."""
    return "" if condition else detail


def balise_du_document(page: str, id_element: str):
    """La balise qui porte `id="..."` dans le document servi, en minuscules."""
    trouve = re.search(rf"<([a-zA-Z][\w-]*)\b[^>]*\bid=\"{re.escape(id_element)}\"", page)
    return trouve.group(1).lower() if trouve else None


def corps_du_fil(page: str) -> str:
    """Ce que le document met **entre** les balises de `#tache`, au chargement."""
    trouve = re.search(r"<div\b[^>]*\bid=\"tache\"[^>]*>(.*?)</div>", page, re.S)
    return trouve.group(1).strip() if trouve else "<div id=\"tache\"> introuvable>"


def main() -> int:
    page = open(PAGE, encoding="utf-8").read()

    # --- ce que le document servi déclare ----------------------------------
    # « la jauge est visible à tout moment et **hors du fil par construction** »
    # (critère 14). Le fil, c'est `#tache` : le panneau y écrit son contenu à chaque
    # évènement. Si la jauge vivait dedans, le premier rafraîchissement l'effacerait.
    # Le document la déclare donc ailleurs, et `#tache` est vide au chargement — ce
    # qui rend la séparation vérifiable sans deviner l'imbrication.
    verifier(
        "le document déclare une jauge",
        balise_du_document(page, "jauge") is not None,
        "aucun élément ne porte id=\"jauge\"" if balise_du_document(page, "jauge") is None else "",
    )
    verifier(
        "le fil est vide au chargement — la jauge ne peut donc pas être dedans",
        corps_du_fil(page) == "",
        f"contenu de #tache : {corps_du_fil(page)[:120]!r}",
    )
    verifier(
        "la jauge vient après le fil dans le document",
        page.find('id="tache"') != -1
        and page.find('id="jauge"') != -1
        and page.find('id="tache"') < page.find('id="jauge"'),
        preciser(
            page.find('id="tache"') != -1 and page.find('id="jauge"') != -1,
            "l'un des deux repères manque",
        ),
    )
    # « un seuil se fixe à la main » : il lui faut un endroit où se fixer, et un geste
    # pour le faire. Sans eux, le seuil ne se fixerait que dans le code.
    verifier(
        "le seuil se fixe à la main, depuis l'écran",
        balise_du_document(page, "seuil") == "input" and balise_du_document(page, "bouton-seuil") is not None,
        f"champ : {balise_du_document(page, 'seuil')!r}, bouton : {balise_du_document(page, 'bouton-seuil')!r}",
    )

    # --- le compte, sans serveur ni navigateur ------------------------------
    # Le comptage est une fonction pure : ce qui décide du nombre ne doit pas dépendre
    # d'une requête pour être lisible.
    try:
        from obsia_ui import contexte
        from obsia_ui.session import Tour
    except ImportError as exc:  # le module n'existe pas encore : c'est un échec, pas un saut
        verifier("le comptage vit dans son propre module", False, str(exc))
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    corps = "Tu es un agent de test."
    vide = contexte.usage(corps, [])
    verifier(
        "sans tour, l'usage vaut le corps de l'agent",
        vide.get("caracteres") == len(corps) and vide.get("tours") == 0,
        f"usage rendu : {vide}",
    )

    instruction = "Explique la jauge."
    reponse = "C'est un compte de caractères."
    raisonnement = "Je réfléchis longuement, et le modèle ne reçoit pas ceci en retour."
    un_tour = [Tour(instruction=instruction, agent="assistant", reponse=reponse, raisonnement=raisonnement)]
    attendu = len(corps) + len(instruction) + len(reponse)
    avec_un = contexte.usage(corps, un_tour)
    verifier(
        "un tour compte son instruction et sa réponse, pas son raisonnement",
        avec_un.get("caracteres") == attendu,
        f"attendu {attendu}, obtenu {avec_un.get('caracteres')} "
        f"(le raisonnement pèse {len(raisonnement)} : s'il était compté, on lirait {attendu + len(raisonnement)})",
    )
    verifier(
        "l'usage dit aussi combien de tours il a comptés",
        avec_un.get("tours") == 1,
        f"tours rendus : {avec_un.get('tours')}",
    )

    # « le repère suit quand la session grandit » (critère 14). Un compte qui ne
    # bougerait pas serait constant : ce test le refuse.
    deux_tours = un_tour + [Tour(instruction="Et ensuite ?", agent="assistant", reponse="On continue.")]
    avec_deux = contexte.usage(corps, deux_tours)
    verifier(
        "un tour de plus fait grandir l'usage",
        avec_deux.get("caracteres", 0) > avec_un.get("caracteres", 0),
        f"{avec_un.get('caracteres')} puis {avec_deux.get('caracteres')}",
    )

    # Un agent qu'on ne sait pas lire ne donne pas un compte de zéro : il ne donne pas
    # de compte. Un zéro se lirait comme « contexte vide » et n'avertirait jamais.
    verifier(
        "un corps d'agent illisible ne fait pas un compte de zéro",
        contexte.usage(None, un_tour).get("caracteres") is None,
        f"usage rendu : {contexte.usage(None, un_tour)}",
    )

    # --- l'usage traverse la route -----------------------------------------
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase11-")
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
    if statut != 201:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    statut, avant = requete("GET", f"{base}/sessions/{session['id']}", jeton)
    usage_avant = (avant or {}).get("usage_contexte")
    verifier(
        "la session dit son usage du contexte, même avant le premier tour",
        isinstance(usage_avant, dict) and isinstance(usage_avant.get("caracteres"), int),
        f"usage_contexte : {usage_avant!r}",
    )

    def attendre_premier_tour_termine():
        """Le serveur répond 202 : le tour part en fond. On attend qu'il ait fini —
        sans quoi on lirait ce qui est parti *avant* qu'il ne parte."""
        fin = time.time() + 10.0
        etat_courant = {}
        while time.time() < fin:
            _, etat_courant = requete("GET", f"{base}/sessions/{session['id']}", jeton)
            if (etat_courant.get("tours") or [{}])[0].get("termine"):
                return etat_courant
            time.sleep(0.05)
        return etat_courant

    instruction_essai = "Où en est la jauge ?"
    statut, _ = requete(
        "POST", f"{base}/sessions/{session['id']}/tours", jeton, {"instruction": instruction_essai}
    )
    verifier("le serveur accepte le tour", statut == 202, f"statut {statut}")

    # Ce qui est **parti** pour ce tour, relevé sur le faux modèle : la seule mesure
    # honnête de « ce que l'interface envoie au modèle ». Comparer le compte à
    # lui-même ne prouverait rien.
    apres = attendre_premier_tour_termine()
    messages = (fake_openai.DERNIER_CORPS or {}).get("messages") or []
    parti = sum(len(m.get("content") or "") for m in messages)
    verifier(
        "le tour a porté au modèle un message système et un message d'instruction",
        len(messages) == 2 and messages[0].get("role") == "system" and messages[1].get("role") == "user",
        f"messages : {[m.get('role') for m in messages]}",
    )
    prompt_systeme = (messages[0].get("content") or "") if messages else ""
    verifier(
        "sans tour, l'usage valait le message système réellement parti",
        (usage_avant or {}).get("caracteres") == len(prompt_systeme)
        and (usage_avant or {}).get("tours") == 0,
        f"attendu {len(prompt_systeme)}, obtenu {(usage_avant or {}).get('caracteres')} "
        f"pour {(usage_avant or {}).get('tours')} tour(s)",
    )

    usage_apres = (apres or {}).get("usage_contexte") or {}
    tour_rendu = ((apres or {}).get("tours") or [{}])[0]
    reponse_rendue = tour_rendu.get("reponse") or ""
    raisonnement_rendu = tour_rendu.get("raisonnement") or ""
    # Au premier tour, ce qui est **parti** est le message système et l'instruction :
    # la réponse, elle, revient du modèle, elle ne part pas. Le compte la compte
    # pourtant — c'est le choix, et son coût, dits un par un plutôt que supposés :
    # cette réponse n'entrera dans le contexte que si le fil est rejoué (ce que fait
    # un agent ACP, pas un fournisseur direct).
    verifier(
        "au premier tour, le compte vaut ce qui est parti, plus la réponse reçue",
        usage_apres.get("caracteres") == parti + len(reponse_rendue)
        and usage_apres.get("tours") == 1,
        f"parti {parti} + réponse {len(reponse_rendue)} = {parti + len(reponse_rendue)}, "
        f"compté {usage_apres.get('caracteres')} pour {usage_apres.get('tours')} tour(s)",
    )
    verifier(
        "le raisonnement du tour ne grossit pas l'usage — le modèle ne le reçoit pas",
        len(raisonnement_rendu) > 0
        and usage_apres.get("caracteres") == parti + len(reponse_rendue)
        and usage_apres.get("caracteres") != parti + len(reponse_rendue) + len(raisonnement_rendu),
        f"raisonnement de {len(raisonnement_rendu)} caractères ; compte "
        f"{usage_apres.get('caracteres')}, qui vaut ce qui est parti plus la réponse seule",
    )

    # Le second tour : depuis la phase 18 (tranche MÉMOIRE), l'interface **rejoue**
    # le fil au fournisseur direct. Le second envoi porte donc le premier tour, et le
    # compte suit ce qui part — il n'est plus une borne haute.
    seconde_instruction = "Et maintenant ?"
    requete("POST", f"{base}/sessions/{session['id']}/tours", jeton, {"instruction": seconde_instruction})
    fin = time.time() + 10.0
    while time.time() < fin:
        _, apres_2 = requete("GET", f"{base}/sessions/{session['id']}", jeton)
        if len((apres_2.get("tours") or [])) == 2 and apres_2["tours"][1].get("termine"):
            break
        time.sleep(0.05)
    messages_2 = (fake_openai.DERNIER_CORPS or {}).get("messages") or []
    parti_2 = sum(len(m.get("content") or "") for m in messages_2)
    usage_2 = (apres_2 or {}).get("usage_contexte") or {}
    premier = len(tour_rendu.get("instruction") or "") + len(reponse_rendue)
    verifier(
        "le second envoi porte le corps, le premier tour et la nouvelle instruction (phase 18)",
        parti_2 == len(prompt_systeme) + premier + len(seconde_instruction),
        f"parti {parti_2}, attendu {len(prompt_systeme) + premier + len(seconde_instruction)}",
    )
    reponse_2 = ((apres_2 or {}).get("tours") or [{}, {}])[1].get("reponse") or ""
    verifier(
        "le compte vaut ce qui est parti au second envoi, plus la réponse reçue",
        usage_2.get("caracteres") == parti_2 + len(reponse_2) and usage_2.get("tours") == 2,
        f"compté {usage_2.get('caracteres')} pour {usage_2.get('tours')} tours ; "
        f"parti {parti_2} + réponse {len(reponse_2)}",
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
        "le scénario de la jauge et du seuil est bien dans le harnais",
        SCENARIO in rapport["scenarios"],
        f"scénarios rejoués : {len(rapport['scenarios'])}",
    )
    verifier(
        "le harnais voit lui aussi la jauge dans le document",
        rapport.get("balises", {}).get("jauge") is not None,
        f"balise vue par le harnais : {rapport.get('balises', {}).get('jauge')!r}",
    )
    siennes = [v for v in rapport["verifications"] if v["scenario"] == SCENARIO]
    verifier(
        "le harnais a bien rejoué la page pour ce scénario",
        len(siennes) >= 5,
        f"{len(siennes)} vérification(s)",
    )
    for v in siennes:
        verifier(v["nom"], v["ok"], v["detail"])

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nPhase 11 : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
