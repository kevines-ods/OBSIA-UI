"""Phase 12 — repartir à zéro sans fermer la session (US-27 ; critère 11).

Ce que ce fichier prouve :

- **le fil repart à vide** : après le geste, la session ne porte plus aucun tour, et
  le document sur le disque non plus — un redémarrage juste après ne doit pas ramener
  ce qu'on vient de retirer ;
- **la session, l'agent et le chantier sont retrouvés intacts** : relus depuis un
  magasin **froid** (un dossier, aucun état en mémoire), ils sont les mêmes — et un
  tour envoyé après le geste part bien, ce qui prouve que les droits n'ont pas bougé ;
- **le contexte est vraiment reparti de zéro** : le tour suivant ne porte au modèle
  que le corps de l'agent et la nouvelle instruction, pas le fil effacé ;
- **la jauge retombe au corps de l'agent, pas à `0`** : c'est ce qui part réellement
  au modèle, et le taire laisserait croire à une remise à zéro qui n'a pas lieu ;
- **le geste refuse de s'exécuter pendant qu'un agent écrit** : le fil ne se vide pas
  sous une réponse en cours, et le refus est annoncé (409) au lieu d'être silencieux ;
- **le refus ne bloque pas pour toujours** : un tour inachevé relu après un
  redémarrage — celui que plus personne ne termine — n'empêche pas la remise à zéro.

Ce que ce fichier ne prouve pas, et ne prétend pas : que le navigateur **peint** le
bouton à l'endroit voulu. La page est exécutée dans un DOM simulé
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
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_openai  # noqa: E402  (le faux service compatible OpenAI vit dans tests/)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Le scénario du harnais qui porte ce que ce fichier exige de la page rejouée.
SCENARIO = "repartir à zéro"

AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 12.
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


def bloc_du_document(page: str, id_element: str) -> str:
    """Ce que le document met **entre** les balises du bloc `id="..."`.

    Le premier `</div>` rencontré ferme le bloc cherché : c'est vrai de la barre d'état
    tant qu'elle ne contient que des `span`, des `label`, des `input` et des `button`,
    et le test le dit plutôt que de le supposer — si un `div` s'y glissait, la mesure
    deviendrait fausse en silence.
    """
    trouve = re.search(rf"<div\b[^>]*\bid=\"{re.escape(id_element)}\"[^>]*>(.*?)</div>", page, re.S)
    return trouve.group(1) if trouve else ""


def texte_du_bouton(page: str, id_element: str) -> str:
    """Le texte lisible d'un `<button>` du document, balises internes retirées."""
    trouve = re.search(
        rf"<button\b[^>]*\bid=\"{re.escape(id_element)}\"[^>]*>(.*?)</button>", page, re.S
    )
    if not trouve:
        return ""
    return re.sub(r"<[^>]+>", " ", trouve.group(1)).strip()


def main() -> int:
    page = open(PAGE, encoding="utf-8").read()

    # --- ce que le document servi déclare ----------------------------------
    # « Pour changer de sujet, il faut pouvoir repartir à zéro sans fermer la
    # session » (cadrage, US-27). Un geste qu'on ne peut pas presser n'existe pas :
    # le document doit porter un bouton, pas seulement une fonction.
    verifier(
        "le document porte un bouton pour repartir à zéro",
        balise_du_document(page, "bouton-reinitialiser") == "button",
        f"balise trouvée : {balise_du_document(page, 'bouton-reinitialiser')!r}",
    )
    verifier(
        # Depuis la phase 19 (retour n°11), le bouton est une icône ↻ : c'est
        # son nom accessible qui dit ce qu'il fait, à l'écran (au survol) comme
        # pour un lecteur d'écran.
        "le bouton dit ce qu'il fait",
        re.search(r'id="bouton-reinitialiser"[^>]*aria-label="Réinitialiser le contexte"', page) is not None
        and re.search(r'id="bouton-reinitialiser"[^>]*title="Réinitialiser le contexte"', page) is not None,
        f"texte lu : {texte_du_bouton(page, 'bouton-reinitialiser')!r}",
    )
    # Un `<button>` sans `type` dans un formulaire soumet la page : le geste
    # rechargerait l'écran au lieu d'agir.
    attributs = re.search(r"<button\b[^>]*\bid=\"bouton-reinitialiser\"[^>]*>", page)
    verifier(
        "le bouton ne soumet pas la page",
        attributs is not None and 'type="button"' in attributs.group(0),
        f"attributs lus : {attributs.group(0) if attributs else 'aucun'}",
    )
    # Il vit dans la barre d'état, à côté de la jauge : c'est là qu'on lit le compte
    # du contexte, donc là qu'on veut agir dessus (décision de la tranche, écrite
    # dans docs/DESIGN.md §10).
    verifier(
        "le bouton vit dans la barre d'état, à côté de la jauge",
        'id="bouton-reinitialiser"' in bloc_du_document(page, "barre-etat")
        and 'id="jauge"' in bloc_du_document(page, "barre-etat"),
        "la barre d'état ne contient pas les deux repères"
        if not (
            'id="bouton-reinitialiser"' in bloc_du_document(page, "barre-etat")
            and 'id="jauge"' in bloc_du_document(page, "barre-etat")
        )
        else "",
    )

    # --- le magasin, sans serveur ni navigateur ----------------------------
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase12-")
    try:
        from obsia_ui import session as module_session
    except ImportError as exc:  # le module n'existe pas : c'est un échec, pas un saut
        verifier("le magasin de sessions est importable", False, str(exc))
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    dossier_sessions = os.path.join(dossier_temp, "sessions")
    magasin = module_session.MagasinDeSessions(dossier_sessions)
    essai = magasin.creer(
        agent="assistant", fournisseur="openai_compat", modele="test-model", chantier="Un chantier.md"
    )
    premier = magasin.demarrer_tour(essai, "Premier sujet, qu'on va abandonner.")
    magasin.terminer_tour(essai, premier)
    second = magasin.demarrer_tour(essai, "Second sujet, qu'on va abandonner aussi.")
    magasin.terminer_tour(essai, second)
    verifier(
        "le fil porte deux tours avant le geste",
        len(essai.tours) == 2,
        f"{len(essai.tours)} tour(s)",
    )

    # Un abonné écoute, comme le ferait un second appareil : la remise à zéro doit
    # s'annoncer, sans quoi un téléphone garderait un fil qui n'existe plus.
    abonne = magasin.abonner(essai.id)

    if not hasattr(magasin, "reinitialiser"):
        verifier("le magasin sait vider un fil", False, "MagasinDeSessions.reinitialiser est absent")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    retires = magasin.reinitialiser(essai)
    verifier("le fil repart à vide", essai.tours == [] and retires == 2, f"{retires} tour(s) retiré(s), {len(essai.tours)} restant(s)")

    # Le document, lui, doit être réécrit : sinon un redémarrage ramènerait les tours.
    chemin_document = os.path.join(dossier_sessions, f"{essai.id}.json")
    with open(chemin_document, encoding="utf-8") as f:
        sur_le_disque = json.load(f)
    verifier(
        "le disque ne garde pas les tours retirés",
        sur_le_disque.get("tours") == [],
        f"{len(sur_le_disque.get('tours') or [])} tour(s) encore écrits",
    )

    # « la session et son chantier sont retrouvés intacts » (critère 11) : relus
    # depuis un magasin **froid**, qui ne sait rien de ce qui vient de se passer.
    froid = module_session.MagasinDeSessions(dossier_sessions)
    retrouvee = froid.obtenir(essai.id)
    verifier(
        "la session est retrouvée intacte, relue à froid",
        retrouvee is not None
        and retrouvee.id == essai.id
        and retrouvee.agent == "assistant"
        and retrouvee.chantier == "Un chantier.md"
        and retrouvee.tours == [],
        f"relue : id={getattr(retrouvee, 'id', None)!r}, agent={getattr(retrouvee, 'agent', None)!r}, "
        f"chantier={getattr(retrouvee, 'chantier', None)!r}, "
        f"{len(getattr(retrouvee, 'tours', []) or [])} tour(s)",
    )

    annonce = None
    try:
        annonce = abonne.get_nowait()
    except Exception:  # noqa: BLE001 — queue vide : c'est ce qu'on mesure
        annonce = None
    verifier(
        "la remise à zéro s'annonce aux autres écrans",
        isinstance(annonce, dict)
        and annonce.get("type")
        in {"fil_reinitialise", "session_reinitialisee", "reinitialisation"},
        f"évènement publié : {annonce!r}",
    )

    # --- le refus, pendant qu'un agent écrit -------------------------------
    with open(chemin_document, "rb") as f:
        disque_avant_le_refus = f.read()
    en_cours = magasin.demarrer_tour(essai, "Un tour qui n'a pas encore fini.")
    refuse = None
    try:
        magasin.reinitialiser(essai)
    except Exception as exc:  # noqa: BLE001 — ici, lever est le comportement attendu
        refuse = exc
    verifier(
        "le fil ne se vide pas pendant qu'un agent écrit",
        isinstance(refuse, getattr(module_session, "FilOccupe", ())),
        f"exception levée : {type(refuse).__name__ if refuse else 'aucune'}",
    )
    verifier(
        "le tour en cours est resté dans le fil",
        essai.tours == [en_cours],
        f"{len(essai.tours)} tour(s) en mémoire",
    )
    # Refuser, c'est ne rien faire : le document ne doit pas avoir bougé d'un octet.
    with open(chemin_document, "rb") as f:
        disque_apres_le_refus = f.read()
    verifier(
        "le refus n'a rien écrit sur le disque",
        disque_avant_le_refus == disque_apres_le_refus,
        preciser(
            disque_avant_le_refus == disque_apres_le_refus,
            f"le document a changé : {len(disque_avant_le_refus)} octets avant, "
            f"{len(disque_apres_le_refus)} après",
        ),
    )
    magasin.terminer_tour(essai, en_cours)
    verifier(
        "le refus tombe dès que le tour est terminé",
        magasin.reinitialiser(essai) == 1 and essai.tours == [],
        f"{len(essai.tours)} tour(s) restant(s)",
    )

    # --- un tour inachevé relu après un redémarrage ne bloque pas ---------
    # C'est le piège que la décision du compteur en mémoire évite : un document
    # garde un tour `termine: false` que plus personne ne terminera, et compter
    # cela comme « un agent écrit » condamnerait la remise à zéro exactement
    # quand elle est la seule issue.
    identifiant_orphelin = "0" * 32
    with open(os.path.join(dossier_sessions, f"{identifiant_orphelin}.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "id": identifiant_orphelin,
                "agent": "assistant",
                "fournisseur": "openai_compat",
                "modele": "test-model",
                "tours": [{"instruction": "Resté en plan après un redémarrage.", "agent": "assistant", "termine": False}],
                "chantier": "",
                "equipe": None,
            },
            f,
        )
    froid = module_session.MagasinDeSessions(dossier_sessions)
    orpheline = froid.obtenir(identifiant_orphelin)
    try:
        retires_orphelin = froid.reinitialiser(orpheline)
        pas_bloquee = retires_orphelin == 1 and orpheline.tours == []
    except Exception:  # noqa: BLE001 — bloquée : c'est précisément ce qu'on refuse
        pas_bloquee = False
    verifier(
        "un tour inachevé relu après un redémarrage ne bloque pas la remise à zéro",
        pas_bloquee,
        preciser(
            pas_bloquee,
            "la remise à zéro a été refusée par un tour que plus personne ne termine",
        ),
    )

    # --- le geste traverse le serveur ---------------------------------------
    dossier_coffre = os.path.join(dossier_temp, "coffre")
    dossier_agents = os.path.join(dossier_coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

    # Un faux modèle qui ne répond qu'une fois qu'on le lui dit : c'est ce qui rend
    # « un tour tourne encore » déterministe, au lieu de courir après une course
    # qu'on perdrait une fois sur cent.
    class ModeleQuiAttend(fake_openai.GestionnaireFauxOpenAI):
        porte = threading.Event()
        porte.set()

        def do_POST(self):
            self.porte.wait(timeout=20)
            super().do_POST()

    serveur_modeles = ThreadingHTTPServer(("127.0.0.1", 0), ModeleQuiAttend)
    port_modeles = serveur_modeles.server_address[1]
    threading.Thread(target=serveur_modeles.serve_forever, daemon=True).start()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_coffre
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
    id_session = session["id"]

    def attendre(nombre_de_tours: int, delai: float = 20.0) -> dict:
        """Le serveur répond 202 : le tour part en fond. On attend qu'il ait fini —
        sans quoi on lirait ce qui est parti *avant* qu'il ne parte."""
        fin = time.time() + delai
        etat_courant: dict = {}
        while time.time() < fin:
            _, etat_courant = requete("GET", f"{base}/sessions/{id_session}", jeton)
            tours = etat_courant.get("tours") or []
            if len(tours) >= nombre_de_tours and all(t.get("termine") for t in tours):
                return etat_courant
            time.sleep(0.05)
        return etat_courant

    premiere_instruction = "Premier sujet de la session."
    statut, _ = requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": premiere_instruction})
    verifier("le serveur accepte le premier tour", statut == 202, f"statut {statut}")
    attendre(1)
    messages = (fake_openai.DERNIER_CORPS or {}).get("messages") or []
    prompt_systeme = (messages[0].get("content") or "") if messages else ""
    verifier(
        "le premier tour a porté le corps de l'agent au modèle",
        len(prompt_systeme) > 0,
        f"{len(prompt_systeme)} caractères de corps",
    )

    # Un second tour, qu'on retiendra : le temps qu'il tourne, la remise à zéro
    # doit être refusée. C'est le cas que le cadrage ne couvre pas et que la
    # tranche doit trancher — vider le fil sous une réponse en cours la perdrait.
    ModeleQuiAttend.porte.clear()
    statut, _ = requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": "Un sujet qui prend son temps."})
    verifier("le serveur accepte un second tour", statut == 202, f"statut {statut}")
    statut, corps = requete("POST", f"{base}/sessions/{id_session}/reinitialisation", jeton)
    verifier(
        "le serveur refuse de vider le fil pendant qu'un tour tourne",
        statut == 409 and bool((corps or {}).get("erreur")),
        f"statut {statut}, corps {corps!r}",
    )
    _, pendant = requete("GET", f"{base}/sessions/{id_session}", jeton)
    verifier(
        "sous le refus, le fil n'a rien perdu",
        len(pendant.get("tours") or []) == 2,
        f"{len(pendant.get('tours') or [])} tour(s)",
    )
    ModeleQuiAttend.porte.set()
    attendre(2)

    statut, corps = requete("POST", f"{base}/sessions/{id_session}/reinitialisation", jeton)
    verifier(
        "le serveur accepte la remise à zéro une fois le tour terminé",
        statut == 200 and (corps or {}).get("tours_retires") == 2,
        f"statut {statut}, corps {corps!r}",
    )

    _, apres = requete("GET", f"{base}/sessions/{id_session}", jeton)
    usage = apres.get("usage_contexte") or {}
    verifier(
        "après le geste, le fil de la session est vide",
        apres.get("tours") == [],
        f"{len(apres.get('tours') or [])} tour(s)",
    )
    verifier(
        "la session garde son identifiant, son agent et son modèle",
        apres.get("id") == id_session
        and apres.get("agent") == "assistant"
        and apres.get("modele") == "test-model",
        f"id={apres.get('id')!r}, agent={apres.get('agent')!r}, modèle={apres.get('modele')!r}",
    )
    # La jauge ne lit pas 0 : elle lit le corps de l'agent, parce que c'est bien lui
    # qui repart au modèle. L'écrire ici empêche de prendre ce chiffre pour un défaut.
    verifier(
        "la jauge retombe au corps de l'agent, pas à zéro",
        usage.get("tours") == 0 and usage.get("caracteres") == len(prompt_systeme) and len(prompt_systeme) > 0,
        f"compte {usage.get('caracteres')} pour {usage.get('tours')} tour(s), "
        f"corps {len(prompt_systeme)}",
    )

    # Le contexte est vraiment reparti de zéro : le tour suivant ne porte au modèle
    # que le corps et sa propre instruction. Et il part — donc les droits sont là.
    instruction_apres = "Un sujet tout neuf après la remise à zéro."
    statut, _ = requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": instruction_apres})
    verifier("la session reste utilisable après le geste", statut == 202, f"statut {statut}")
    apres_tour = attendre(1)
    messages = (fake_openai.DERNIER_CORPS or {}).get("messages") or []
    parti = sum(len(m.get("content") or "") for m in messages)
    verifier(
        "le tour suivant ne porte au modèle que le corps et la nouvelle instruction",
        parti == len(prompt_systeme) + len(instruction_apres),
        f"parti {parti}, attendu {len(prompt_systeme) + len(instruction_apres)} "
        f"(si le fil effacé était rejoué, on lirait davantage)",
    )
    verifier(
        "le fil repart bien d'un seul tour",
        len(apres_tour.get("tours") or []) == 1,
        f"{len(apres_tour.get('tours') or [])} tour(s)",
    )

    statut, corps = requete("POST", f"{base}/sessions/inconnue/reinitialisation", jeton)
    verifier(
        "une session inconnue est dite introuvable, sans rien vider",
        statut == 404 and bool((corps or {}).get("erreur")),
        f"statut {statut}, corps {corps!r}",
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
        "le scénario de la remise à zéro est bien dans le harnais",
        SCENARIO in rapport["scenarios"],
        f"scénarios rejoués : {len(rapport['scenarios'])}",
    )
    verifier(
        "le harnais voit lui aussi le bouton dans le document",
        rapport.get("balises", {}).get("bouton-reinitialiser") is not None,
        f"balise vue par le harnais : {rapport.get('balises', {}).get('bouton-reinitialiser')!r}",
    )
    siennes = [v for v in rapport["verifications"] if v["scenario"] == SCENARIO]
    verifier(
        "le harnais a bien rejoué la page pour ce scénario",
        len(siennes) >= 6,
        f"{len(siennes)} vérification(s)",
    )
    for v in siennes:
        verifier(v["nom"], v["ok"], v["detail"])

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nPhase 12 : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
