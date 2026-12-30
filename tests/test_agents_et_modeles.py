"""Phase 18, tranche E — les agents et leur modèle (US-43, US-38, US-10).

Une **version** d'un agent porte un nom, l'agent de base (pris dans le coffre),
un outil (un pont ACP ou un fournisseur direct) et un modèle. Ce que cette
suite prouve, sur deux faux ponts ACP qui **exposent des modèles différents**
— la forme relevée le 2026-10-20 sur `opencode acp` et `vibe-acp` :

  1. Deux versions d'un même agent coexistent, distinctes par leur nom, et
     **survivent à un vrai redémarrage** ; un nom déjà pris est refusé.
  2. Une session ouverte sur une version emploie **son** outil et **son**
     modèle : le pont a reçu `session/set_config_option`, et la réponse nomme
     le modèle courant — sur **deux ponts différents**.
  3. L'agent de base se prend **dans le coffre** : un nom inventé est refusé.
  4. Renommer et supprimer une version ne touchent **aucun fichier du coffre**.
  5. La liste des modèles **vient de l'outil** : elle change avec lui.
  6. Une version dont l'agent a quitté le coffre est dite **orpheline**, gardée,
     et ne s'ouvre plus en session.
  7. Deux versions du même agent tournent **en même temps**.
  8. Un outil qui n'expose aucun modèle **le dit** et laisse la saisie libre.
  9. Un modèle **périmé** est refusé par le pont : le tour le **dit** et
     retombe sur le défaut du pont, sans erreur.
 10. Le sous-menu « Configuration » réunit les cinq entrées, et le panneau
     Agents crée une version dans un vrai Chromium (`agents.mjs`).

L'aller-retour sur un vrai modèle bon marché ne se fait pas ici : il coûte, et
il se mène à la main (le carnet de la phase dit son résultat).

Usage : python3 tests/test_agents_et_modeles.py
"""

import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

import secrets_de_test  # noqa: E402

# Depuis la règle §4, une clé de fournisseur s'écrit dans le fichier chiffré du
# service : ce décor pose un faux sops et le témoin dans un dossier temporaire.
DECOR = secrets_de_test.pose()

ECHECS = []
JOURNAL = io.StringIO()


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def lanceur(dossier, nom, modeles, journal):
    """Un faux pont ACP nommé `nom`, qui expose `modeles` (vide : aucun) et
    consigne ce qu'il reçoit dans `journal`."""
    chemin = os.path.join(dossier, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"os.environ['FAKE_ACP_MODELES'] = {','.join(modeles)!r}\n"
            f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\n"
            f"sys.path.insert(0, {ICI!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)


def empreinte(dossier):
    """L'empreinte de tout le coffre : chemins et contenus."""
    h = hashlib.sha256()
    for racine, dossiers, fichiers in sorted(os.walk(dossier)):
        dossiers.sort()
        for nom in sorted(fichiers):
            chemin = os.path.join(racine, nom)
            h.update(os.path.relpath(chemin, dossier).encode())
            with open(chemin, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def ecrire_agent(coffre, nom):
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: l'agent {nom}\nread_only: true\n---\n\nBonjour.\n")


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-18e-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-18e-donnees-")
    binaires = tempfile.mkdtemp(prefix="obsia-18e-bin-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    for nom in ("assistant", "contradicteur"):
        ecrire_agent(coffre, nom)

    j_opencode = os.path.join(binaires, "journal-opencode")
    j_vibe = os.path.join(binaires, "journal-vibe")
    lanceur(binaires, "opencode", ["oc/defaut", "oc/rapide", "oc/lourd"], j_opencode)
    lanceur(binaires, "vibe-acp", ["v-moyen", "v-petit"], j_vibe)
    lanceur(binaires, "claude-agent-acp", [], os.path.join(binaires, "journal-claude"))
    # L'agent lui-même doit être présent, mais c'est son **pont** qu'on lance :
    # un `vibe` ou un `claude` lancé à la place échouerait le tour.
    for agent in ("vibe", "claude"):
        with open(os.path.join(binaires, agent), "w", encoding="utf-8") as f:
            f.write(f"#!{sys.executable}\nimport sys\nsys.exit(7)\n")
        os.chmod(os.path.join(binaires, agent), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
        # Une clé de fournisseur s'écrit dans le fichier chiffré du service
        # (règle §4) : le PATH de l'épreuve garde donc le faux sops du décor
        # devant les ponts factices.
        "PATH": os.pathsep.join([DECOR.sops.bacs, binaires]),
    })
    from obsia_ui import config, server

    etat = {"port": 0, "srv": None}

    def demarrer():
        with contextlib.redirect_stderr(JOURNAL):
            srv = server.construire_serveur(config.charger())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        etat.update(srv=srv, port=srv.server_address[1])

    def arreter():
        etat["srv"].shutdown()
        etat["srv"].server_close()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        sep = "&" if "?" in chemin else "?"
        conn.request(methode, f"{chemin}{sep}token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def lancer_tour(sid, texte):
        avant = len(appel("GET", f"/sessions/{sid}")[1].get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        return avant

    def attendre_tour(sid, avant):
        for _ in range(400):
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            if len(tours) > avant and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    def tour(sid, texte):
        return attendre_tour(sid, lancer_tour(sid, texte))

    def journal(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    try:
        demarrer()
        empreinte_avant = empreinte(coffre)

        # -- 5 et 8. la liste des modèles vient de l'outil -------------------
        statut, oc = appel("GET", "/outils/modeles?outil=acp:opencode")
        verifier("les modèles d'opencode sont ceux que son pont expose",
                 statut == 200 and oc.get("expose") is True
                 and oc.get("modeles") == ["oc/defaut", "oc/rapide", "oc/lourd"]
                 and oc.get("defaut") == "oc/defaut", f"{statut} {oc}")
        statut, vb = appel("GET", "/outils/modeles?outil=acp:vibe")
        verifier("changer d'outil change la liste (vibe)",
                 statut == 200 and vb.get("modeles") == ["v-moyen", "v-petit"], f"{statut} {vb}")
        statut, cl = appel("GET", "/outils/modeles?outil=acp:claude")
        verifier("un outil sans modèle exposé le dit, sans liste",
                 statut == 200 and cl.get("expose") is False and cl.get("modeles") == []
                 and cl.get("message"), f"{statut} {cl}")
        statut, inconnu = appel("GET", "/outils/modeles?outil=acp:inexistant")
        verifier("un outil inconnu est refusé en le nommant",
                 statut == 400 and "inexistant" in inconnu.get("erreur", ""), f"{statut} {inconnu}")
        verifier("sonder un outil n'envoie aucun prompt",
                 all("prompt" not in json.dumps(l) for l in journal(j_opencode)))

        # -- 1. deux versions d'un même agent --------------------------------
        statut, v_oc = appel("POST", "/versions", {"nom": "assistant (opencode)", "agent": "assistant",
                                                    "outil": "acp:opencode", "modele": "oc/rapide"})
        verifier("créer une version répond 201", statut == 201 and v_oc.get("id"), f"{statut} {v_oc}")
        statut, v_vb = appel("POST", "/versions", {"nom": "assistant (vibe)", "agent": "assistant",
                                                    "outil": "acp:vibe", "modele": "v-petit"})
        verifier("une seconde version du même agent répond 201", statut == 201, f"{statut} {v_vb}")
        statut, double = appel("POST", "/versions", {"nom": "assistant (vibe)", "agent": "contradicteur",
                                                      "outil": "acp:vibe", "modele": ""})
        verifier("un nom déjà pris est refusé", statut == 400 and double.get("erreur"), f"{statut} {double}")

        # -- 3. l'agent de base vient du coffre -------------------------------
        statut, invente = appel("POST", "/versions", {"nom": "x", "agent": "role-invente",
                                                       "outil": "acp:opencode", "modele": ""})
        verifier("un agent de base absent du coffre est refusé",
                 statut == 400 and "role-invente" in invente.get("erreur", ""), f"{statut} {invente}")
        statut, outil_faux = appel("POST", "/versions", {"nom": "y", "agent": "assistant",
                                                          "outil": "acp:inexistant", "modele": ""})
        verifier("un outil inconnu est refusé à la création", statut == 400, f"{statut} {outil_faux}")

        arreter()
        demarrer()
        statut, liste = appel("GET", "/versions")
        noms = sorted(v["nom"] for v in liste.get("versions", []))
        verifier("après un vrai redémarrage, les deux versions sont là et distinctes",
                 noms == ["assistant (opencode)", "assistant (vibe)"], str(liste))
        verifier("la liste dit les agents de base que le coffre déclare",
                 liste.get("agents") == ["assistant", "contradicteur"], str(liste.get("agents")))
        verifier("la liste dit les outils pilotables",
                 {"acp:opencode", "acp:vibe", "acp:claude"} <= {o["id"] for o in liste.get("outils", [])},
                 str(liste.get("outils")))

        # -- 2. une session sur une version : son outil, son modèle ----------
        statut, s_oc = appel("POST", "/sessions", {"version": v_oc["id"]})
        verifier("ouvrir une session sur une version répond 201",
                 statut == 201 and s_oc.get("agent") == "assistant" and s_oc.get("fournisseur") == "acp"
                 and s_oc.get("modele") == "opencode" and s_oc.get("modele_outil") == "oc/rapide"
                 and s_oc.get("version") == "assistant (opencode)", f"{statut} {s_oc}")
        statut, s_vb = appel("POST", "/sessions", {"version": v_vb["id"]})
        verifier("… sur la seconde aussi", statut == 201 and s_vb.get("modele") == "vibe", f"{statut} {s_vb}")

        # -- 7. en même temps ------------------------------------------------
        a_oc = lancer_tour(s_oc["id"], "Bonjour")
        a_vb = lancer_tour(s_vb["id"], "Bonjour")
        t_oc = attendre_tour(s_oc["id"], a_oc)
        t_vb = attendre_tour(s_vb["id"], a_vb)
        verifier("opencode répond avec le modèle de la version",
                 "[modèle oc/rapide]" in t_oc.get("reponse", "") and not t_oc.get("erreur"), str(t_oc))
        verifier("vibe répond avec le modèle de la version — un second pont",
                 "[modèle v-petit]" in t_vb.get("reponse", "") and not t_vb.get("erreur"), str(t_vb))
        demandes = [l["set_config_option"] for l in journal(j_opencode) if "set_config_option" in l]
        verifier("le pont a reçu la demande de modèle par le protocole",
                 any(d.get("configId") == "model" and d.get("value") == "oc/rapide" for d in demandes), str(demandes))

        # -- 9. un modèle périmé ---------------------------------------------
        _, v_perime = appel("POST", "/versions", {"nom": "assistant (périmé)", "agent": "assistant",
                                                   "outil": "acp:opencode", "modele": "oc/retire"})
        _, s_perime = appel("POST", "/sessions", {"version": v_perime["id"]})
        t = tour(s_perime["id"], "Bonjour")
        verifier("un modèle refusé ne casse pas le tour : il retombe sur le défaut du pont",
                 not t.get("erreur") and "[modèle oc/defaut]" in t.get("reponse", ""), str(t))
        avis = " ".join(t.get("avis") or [])
        verifier("… et le tour le dit, en nommant le modèle refusé et celui retenu",
                 "oc/retire" in avis and "oc/defaut" in avis, avis)

        # -- 8 bis. un outil sans modèle exposé, modèle saisi à la main -------
        _, v_cl = appel("POST", "/versions", {"nom": "assistant (claude)", "agent": "assistant",
                                               "outil": "acp:claude", "modele": "saisi-a-la-main"})
        _, s_cl = appel("POST", "/sessions", {"version": v_cl["id"]})
        t = tour(s_cl["id"], "Bonjour")
        verifier("un pont sans option de modèle tient son tour, et le dit",
                 not t.get("erreur") and "saisi-a-la-main" in " ".join(t.get("avis") or []), str(t))

        # -- 4. renommer et supprimer ne touchent pas le coffre ---------------
        statut, r = appel("POST", f"/versions/{v_vb['id']}/renommage", {"nom": "assistant (mistral)"})
        verifier("renommer une version répond 200", statut == 200 and r.get("nom") == "assistant (mistral)", f"{statut} {r}")
        statut, r = appel("POST", f"/versions/{v_cl['id']}/renommage", {"nom": "assistant (opencode)"})
        verifier("renommer vers un nom pris est refusé", statut == 400, f"{statut} {r}")
        statut, r = appel("POST", f"/versions/{v_perime['id']}/suppression", {})
        verifier("supprimer une version répond 200", statut == 200, f"{statut} {r}")
        verifier("la version supprimée a quitté la liste",
                 all(v["id"] != v_perime["id"] for v in appel("GET", "/versions")[1]["versions"]))
        verifier("renommer et supprimer n'ont touché aucun fichier du coffre",
                 empreinte(coffre) == empreinte_avant)
        verifier("le réglage vit dans le dossier de données", os.path.isfile(os.path.join(donnees, "versions.json")))

        # -- 6. orpheline -----------------------------------------------------
        _, v_orph = appel("POST", "/versions", {"nom": "contradicteur (vibe)", "agent": "contradicteur",
                                                 "outil": "acp:vibe", "modele": "v-moyen"})
        os.remove(os.path.join(coffre, "OBSIA", "IA", "agents", "contradicteur.md"))
        _, liste = appel("GET", "/versions")
        ligne = next((v for v in liste["versions"] if v["id"] == v_orph["id"]), None)
        verifier("une version dont l'agent a quitté le coffre est gardée, et dite orpheline",
                 ligne is not None and ligne.get("orpheline") is True, str(ligne))
        verifier("les autres ne le sont pas",
                 all(not v.get("orpheline") for v in liste["versions"] if v["id"] != v_orph["id"]))
        statut, refus = appel("POST", "/sessions", {"version": v_orph["id"]})
        verifier("une version orpheline ne s'ouvre pas en session, en le disant",
                 statut == 400 and "contradicteur" in refus.get("erreur", ""), f"{statut} {refus}")
        verifier("le refus dit qu'on peut réaffecter un agent, pas seulement supprimer (relecture #91, T2)",
                 "réaffecter" in refus.get("erreur", "") and "supprimer" in refus.get("erreur", ""),
                 str(refus))
        # Un outil disparu (relecture de la PR #67, n°3) : même traitement que
        # l'agent disparu — refusé à l'ouverture en le disant, pas un 201 suivi
        # d'un premier tour en échec.
        _, f = appel("POST", "/fournisseurs", {"nom": "Éphémère", "adresse": "http://127.0.0.1:9/v1",
                                                "cle": "sk-test-ephemere-0000"})
        _, v_f = appel("POST", "/versions", {"nom": "assistant (éphémère)", "agent": "assistant",
                                              "outil": f"enregistre:{f['id']}", "modele": "m"})
        appel("POST", f"/fournisseurs/{f['id']}/suppression", {})
        statut, refus = appel("POST", "/sessions", {"version": v_f.get("id", "")})
        verifier("une version dont l'outil a disparu ne s'ouvre pas, en nommant l'outil",
                 statut == 400 and "outil" in refus.get("erreur", ""), f"{statut} {refus}")
        appel("POST", f"/versions/{v_f.get('id', '')}/suppression", {})
        statut, refus = appel("POST", "/sessions", {"version": "inconnue"})
        verifier("une version inconnue est refusée", statut == 400, f"{statut} {refus}")
        # Une entrée sans nom, écrite à la main dans versions.json (relecture de
        # la PR #67) : ignorée à la lecture, elle ne fait pas tomber la création.
        chemin_versions = os.path.join(donnees, "versions.json")
        with open(chemin_versions, encoding="utf-8") as fichier:
            brut = json.load(fichier)
        brut["versions"].append({"id": "sans-nom", "agent": "assistant", "outil": "acp:vibe"})
        with open(chemin_versions, "w", encoding="utf-8") as fichier:
            json.dump(brut, fichier)
        statut, rep = appel("POST", "/versions", {"nom": "assistant (après édition)", "agent": "assistant",
                                                   "outil": "acp:vibe", "modele": ""})
        verifier("une entrée sans nom dans versions.json ne fait pas tomber la création",
                 statut == 201, f"{statut} {rep}")
        appel("POST", f"/versions/{rep.get('id', '')}/suppression", {})

        # -- 10. la page (le coffre est encore privé de `contradicteur`) ------
        # Une version de sous-agent existe au moment de l'épreuve de la page :
        # le choix de conversation n'a pas à la montrer — elle n'ouvre pas de
        # conversation, le serveur la refuserait (2026-11-17).
        _, v_sous = appel("POST", "/versions", {"nom": "Petite main (écran)", "agent": "assistant",
                                                "outil": "acp:opencode", "modele": "oc/defaut",
                                                "catalogue": "sous-agent"})
        # 2026-12-06 : un second agent déclaré, avec sa version — pour éprouver
        # que le « + » d'Envoyer ouvre une session neuve sur un autre agent.
        # (`contradicteur` reste absent : sa version garde le cas orpheline.)
        ecrire_agent(coffre, "batisseur")
        statut, v_bat = appel("POST", "/versions", {"nom": "batisseur (vibe)", "agent": "batisseur",
                                                    "outil": "acp:vibe", "modele": "v-petit"})
        verifier("une version d'un second agent est créée pour l'épreuve de page", statut == 201, f"{statut} {v_bat}")
        node = shutil.which("node", path="/usr/bin:/usr/local/bin")
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        capture = os.environ.get("OBSIA_18E_CAPTURE", "")
        sortie = subprocess.run(
            [node, os.path.join(ICI, "agents.mjs"), f"http://127.0.0.1:{etat['port']}/?token=j", capture],
            capture_output=True, text=True, timeout=180,
            # Le navigateur a besoin du PATH de la machine ; le serveur, lui,
            # garde celui de l'épreuve, réduit aux faux ponts.
            env={**os.environ, "PATH": os.pathsep.join(["/usr/bin", "/usr/local/bin", binaires])},
        )
        vu = {}
        for ligne in sortie.stdout.splitlines():
            try:
                objet = json.loads(ligne)
            except ValueError:
                continue
            vu[objet.get("scenario")] = objet
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "avis" in vu,
                 sortie.stderr[-500:])
        menu = vu.get("menu", {})
        # Ordre remplacé le 2026-12-09 (DESIGN §1 bis, étape 3) : « Pendant le travail » puis « Réglés une fois ».
        verifier("le sous-menu Configuration réunit ses entrées (US-45, Voix depuis le 2026-11-16)",
                 # O4a : le libellé de l'interrupteur porte son état, relu à l'ouverture : seul son début se fige.
                 [e.split(" :")[0] for e in menu.get("entrees") or []] == ["Contexte", "Agents", "Sous-agents", "Orchestrateur", "Voix", "Fichiers", "Fournisseurs", "MCP", "Appairer", "Installer l'application", "Mise à jour", "Tests", "Apparence ▾", "Orchestration"], str(menu.get("entrees")))
        verifier("aucune des cinq n'est restée dans la barre du haut",
                 not {"bouton-mcp", "bouton-equipes", "bouton-agents", "bouton-appairer", "bouton-fournisseurs"}
                 & set(menu.get("barre") or []), str(menu.get("barre")))
        panneau = vu.get("panneau", {})
        verifier("le panneau liste les versions, l'orpheline nommée comme telle",
                 "assistant (opencode)" in panneau.get("texte", "") and "orpheline" in panneau.get("texte", ""),
                 panneau.get("texte", "")[:300])
        verifier("l'agent de base se choisit dans la liste du coffre — aucun champ pour en saisir un",
                 panneau.get("agents") == ["assistant", "batisseur"]
                 # les seuls champs libres : le nom de la version, et le modèle
                 # quand l'outil n'en propose pas — jamais l'agent
                 and set(panneau.get("champsTexte") or []) <= {"version-nom", "version-modele-libre"},
                 f"{panneau.get('agents')} {panneau.get('champsTexte')}")
        # 2026-11-14 : plus de case « peut écrire » — le niveau est le seul
        # réglage de permission. La seule case restante est celle du harnais
        # d'outils (H1, 2026-11-15), qui n'est pas une permission.
        verifier("plus de case de permission dans le panneau : « peut écrire » est partie (2026-11-14)",
                 # La case « accès distant » (pont admin, 2026-11-24) est une décision
                 # de l'utilisateur, comme celle des outils du harnais.
                 [c for c in panneau.get("cases") or []
                  if c not in ("version-outils-harnais", "version-acces-distant")] == [],
                 f"{panneau.get('cases')}")
        oc, cl, vb = vu.get("outil-opencode", {}), vu.get("outil-claude", {}), vu.get("outil-vibe", {})
        verifier("les modèles proposés viennent de l'outil choisi, et changent avec lui",
                 oc.get("modeles") == ["", "oc/defaut", "oc/rapide", "oc/lourd"]
                 and vb.get("modeles") == ["", "v-moyen", "v-petit"], f"{oc.get('modeles')} {vb.get('modeles')}")
        verifier("un outil sans modèle exposé le dit, sans choix affiché, saisie libre",
                 cl.get("choixVisible") is False and cl.get("libreVisible") is True and "aucun choix" in cl.get("etat", ""),
                 str(cl))
        verifier("une version créée à l'écran apparaît dans la liste",
                 "assistant (écran)" in vu.get("creee", {}).get("texte", ""), vu.get("creee", {}).get("texte", "")[:300])
        options = vu.get("choix-conversation", {}).get("options", [])
        verifier("les versions de l'agent choisi apparaissent dans le choix de la conversation",
                 any(o["texte"] == "assistant (écran)" and not o["desactivee"] for o in options), str(options))
        verifier("une version de sous-agent n'apparaît pas dans le choix de conversation",
                 all(o["texte"] != "Petite main (écran)" for o in options), str(options))
        form = vu.get("formulaire-nouvelle-session", {}).get("form", {})
        verifier("formulaire allégé : plus de sous-menu agents → versions, plus de case « rattacher »",
                 form.get("sousMenuAbsent") is True and form.get("rattacherAbsent") is True, str(form))
        verifier("la liste des versions est visible, « sans version » en premier, agents du coffre proposés",
                 form.get("listeVisible") is True and "sans version" in (form.get("premier") or "")
                 and form.get("agents") == ["assistant", "batisseur"], str(form))
        verifier("la liste liste les versions de l'agent choisi (assistant), pas celles d'un autre agent",
                 any(o[1] == "assistant (écran)" for o in form.get("optionsInit", []))
                 and all("batisseur" not in o[1] for o in form.get("optionsInit", [])), str(form.get("optionsInit")))
        # Remplace « sans version par défaut » (cadrage des versions d'agent, M3,
        # 2026-12-10) : l'agent part sur sa version de départ — la seule de
        # batisseur ici —, comme le serveur la choisit (`_version_pour_agent`).
        verifier("changer d'agent recharge la liste avec ses versions, et présélectionne sa version de départ",
                 any(o[1] == "batisseur (vibe)" for o in form.get("optionsBatisseur", []))
                 and all("assistant" not in o[1] for o in form.get("optionsBatisseur", []))
                 and form.get("apresChange") == v_bat["id"], str((form.get("optionsBatisseur"), form.get("apresChange"))))
        verifier("une version choisie fait foi : fournisseur et modèle masqués, l'agent reste (il pilote la liste)",
                 form.get("masques") == [False, True, True] and form.get("sousAgent") is False, str(form.get("masques")))
        verifier("PR #323 : aucun champ du formulaire « Nouvelle session » ne dépasse du panneau",
                 (form.get("panneau") or {}).get("aucunDeborde") is True, str(form.get("panneau")))
        verifier("sans version choisie, les champs agent, fournisseur et modèle se voient",
                 vu.get("champs-sans", {}).get("sansVersion") == [False, False, False], str(vu.get("champs-sans")))
        verifier("une version choisie masque fournisseur et modèle — elle fait foi",
                 vu.get("champs-avec", {}).get("avecVersion") == [False, True, True], str(vu.get("champs-avec")))
        verifier("la version défaite, les trois champs reviennent",
                 vu.get("champs-sans-apres", {}).get("sansVersionApres") == [False, False, False], str(vu.get("champs-sans-apres")))
        verifier("une conversation ouverte à l'écran sur une version tourne sur son modèle",
                 "[modèle v-moyen]" in vu.get("tour", {}).get("fil", ""), vu.get("tour", {}).get("fil", "")[-300:])
        mo = vu.get("menu-options", {}).get("menuOptions", {})
        sec = mo.get("section", {})
        verifier("« + » d'Envoyer : une seule ligne « Agent » (libellé, version, chevron), repliée, aucun agent visible",
                 sec.get("texte") == "Agentassistant (écran)▸"  # libellé, valeur, chevron (2026-12-13) and sec.get("replie") == "false"
                 and sec.get("agentsVisibles") == 0, str(sec))
        verifier("« + » d'Envoyer : déplier la ligne montre les agents",
                 sec.get("deplie") == "true" and sec.get("agentsVisiblesApres", 0) >= 2, str(sec))
        verifier("« + » d'Envoyer : rouvert, le « + » repart avec la ligne Agent repliée",
                 sec.get("repliRouvert") == "false", str(sec))
        verifier("« + » d'Envoyer : le sous-menu agents → versions groupe par agent",
                 "assistant" in mo.get("groupes", []) and "batisseur" in mo.get("groupes", []), str(mo))
        verifier("« + » d'Envoyer, même agent : la reprise est demandée sur un fil non vide, puis le changement se fait sur place",
                 mo.get("question", {}).get("vu") is True
                 and mo.get("apresMeme", {}).get("memeSession") is True
                 and mo.get("apresMeme", {}).get("versionId") == mo.get("apresMeme", {}).get("cible"), str(mo))
        verifier("« + » d'Envoyer, autre agent : une session neuve sur cet agent et l'écran a basculé dessus",
                 mo.get("autre", {}).get("bascule") is True
                 and mo.get("autre", {}).get("agent") == "batisseur"
                 and mo.get("autre", {}).get("version") == "batisseur (vibe)", str(mo))
        verifier("la session de l'autre agent existe bien côté serveur",
                 any(s.get("agent") == "batisseur" and s.get("version") == "batisseur (vibe)"
                     for s in appel("GET", "/sessions")[1].get("sessions", [])),
                 str(appel("GET", "/sessions")[1].get("sessions", [])))
        verifier("l'avis d'un modèle non tenu s'affiche dans le fil",
                 any("saisi-a-la-main" in a for a in vu.get("avis", {}).get("avis", [])), str(vu.get("avis")))
        ecrire_agent(coffre, "contradicteur")
        arreter()
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)
        shutil.rmtree(binaires, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for e in ECHECS:
            print(f"  - {e}")
        sys.exit(1)
    print("Tranche E : tout est vert.")


if __name__ == "__main__":
    try:
        issue = main()
    finally:
        DECOR.retirer()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
