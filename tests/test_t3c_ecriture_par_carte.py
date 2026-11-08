"""T3c — le droit d'écrire d'un sous-agent se choisit sur la carte.

Sur un faux pont `opencode` qui joue le sous-agent (comme la tranche B2), cette
suite prouve la tranche T3c (docs/PLAN.md) :

  1. la carte de délégation propose deux choix — « lecture seule » (défaut) et
     « écriture validée » — et le choix part **avec** la demande ;
  2. le droit `ecrire` de la version est un **plafond** : une version sans droit
     d'écrire ne se promeut pas d'un clic, et la carte dit le refus ;
  3. les barrières suivent le choix effectif : write/edit/patch restent à `deny`
     en lecture seule **même quand la version a le droit d'écrire** ;
  4. le choix est tracé sur la carte et dans la session, et il traverse la file
     (#130) comme le réveil (#131).

Usage : python3 tests/test_t3c_ecriture_par_carte.py
"""

import contextlib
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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"
SCENARIO_PAGE = "écriture par carte"
ATTENDUS_PAGE = [
    "la carte propose « Lecture seule » et « Écriture validée »",
    "« Lecture seule » est cochée par défaut",
    "sur une version sans droit d'écrire, « Écriture validée » est impossible",
    "et la carte dit pourquoi",
    "le clic Valider envoie le choix d'écriture",
]


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    racine = tempfile.mkdtemp(prefix="obsia-t3c-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    journal = os.path.join(racine, "journal.jsonl")
    temoin_ecrit = os.path.join(coffre, "0-EN-VRAC", "ecrit-par-sous-agent.md")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "notes"),
              os.path.join(coffre, "0-EN-VRAC")):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-AGENTS-77\nseconde ligne du contrat\n")
    # Ligne A2 : le contrat de poche est engendré par OBSIA ; un faux
    # générateur le rend ici, reconnaissable à sa première ligne.
    os.makedirs(os.path.join(coffre, "OBSIA", "scripts"), exist_ok=True)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "system"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md"), "w", encoding="utf-8") as f:
        f.write("noyau de test\n")
    with open(os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py"), "w", encoding="utf-8") as f:
        f.write("import sys, os\nargs = sys.argv\nok = '--poche' in args and '--racine' in args and os.path.isfile(os.path.join(args[args.index('--racine') + 1], 'IA', 'system', 'VAULT-CONTRACT.md'))\nif ok:\n    print('CONTRAT-POCHE-77')\n    print('seconde ligne du contrat')\nelse:\n    sys.exit(1)\n")
    with open(os.path.join(coffre, "notes", "a.md"), "w", encoding="utf-8") as f:
        f.write("note a\n")
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: assistant\ndescription: assistant\nread_only: false\nmcp:\n  - {OUTIL}\n  - alpha\n---\n\nFICHE-ASSISTANT-31.\n")
    with open(os.path.join(agents, "visionnaire.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: visionnaire\ndescription: visionnaire\nread_only: false\nmcp:\n  - alpha\n---\n\nFICHE-VISIONNAIRE-42.\n")
    with open(os.path.join(fiches, f"{OUTIL}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {OUTIL}\ndescription: sous-agent\ntransport: http\npermission: elevated\n---\n")
    with open(os.path.join(fiches, "alpha.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: mcp\nname: alpha\ndescription: alpha\ntransport: stdio\npermission: normal\n---\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                    "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}},
            "alpha": {"type": "stdio", "command": "python3", "args": []}}}, f)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\nos.environ['FAKE_ACP_JOURNAL_ENV'] = '1'\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-t3c", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        # Le faux `opencode` d'abord, mais **le PATH d'origine conservé** : la
        # suite de page a besoin du vrai `node`, qui vit ailleurs sur un runner.
        "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
    })
    from obsia_ui import config, server

    etat = {}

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
        conn.request(methode, f"{chemin}?token=jeton-t3c", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier_tour(sid):
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        avec_carte = [t for t in tours if t.get("sous_agent")]
        return (avec_carte or tours)[-1] if tours else {}

    def attendre(sid, condition, essais=400):
        for _ in range(essais):
            t = dernier_tour(sid)
            if condition(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def lancer_tour(sid, texte="Fais appel à un sous-agent."):
        for _ in range(200):
            st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
            if st != 409:
                return st
            time.sleep(0.05)
        return st

    def carte(t):
        return t.get("sous_agent") or {}

    def lus(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    def vider():
        for c in (evenements, journal):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(c)

    def decider(sid, t, corps):
        return appel("POST", f"/sessions/{sid}/sous-agent/{carte(t).get('id')}", corps)

    def accorder(sid, accorde=True, essais=900):
        """T3b : une écriture demandée par le sous-agent attend la personne."""
        vues = set()
        for _ in range(essais):
            t = dernier_tour(sid)
            for e in carte(t).get("ecritures") or []:
                if e.get("etat") == "attente" and e.get("id") not in vues:
                    vues.add(e.get("id"))
                    appel("POST", f"/sessions/{sid}/sous-agent/{carte(t).get('id')}"
                                  f"/ecritures/{e.get('id')}", {"accorde": accorde})
            if carte(t).get("statut") == "termine":
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def poser_appel(arguments):
        os.environ["FAKE_ACP_APPEL"] = json.dumps(arguments, ensure_ascii=False)

    def nouvelle_session():
        # Une session neuve : le processus d'une conversation garde
        # l'environnement de son premier tour, donc `FAKE_ACP_APPEL` aussi.
        vider()
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin_ecrit
        return appel("POST", "/sessions", {"version": v_app["id"]})[1]

    def permission_du_sous_agent():
        sous = [j for j in lus(journal) if "mcpServers" in j and j.get("_cwd") != coffre]
        j_sous = sous[-1] if sous else {}
        return json.loads(j_sous.get("_env_opencode") or "{}").get("permission") or {}

    def carte_proposee(sid, version):
        poser_appel({"tache": "Écris un compte rendu dans le coffre.",
                     "chemins": ["0-EN-VRAC/"], "version": version})
        lancer_tour(sid)
        return attendre(sid, lambda t: carte(t).get("statut") == "proposee")

    try:
        demarrer()
        _, v_app = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant",
                                               "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL, "alpha"]})
        # Version sans droit d'écrire (défaut), et version avec le droit.
        _, v_lecteur = appel("POST", "/versions", {"nom": "lecteur", "agent": "visionnaire",
                                                   "outil": "acp:opencode", "modele": "", "catalogue": "sous-agent"})
        appel("POST", f"/versions/{v_lecteur['id']}/mcp", {"mcp": ["alpha"]})
        _, v_ecrivain = appel("POST", "/versions", {"nom": "écrivain", "agent": "visionnaire",
                                                    "outil": "acp:opencode", "modele": "",
                                                    "ecrire": True, "catalogue": "sous-agent"})
        appel("POST", f"/versions/{v_ecrivain['id']}/mcp", {"mcp": ["alpha"]})

        # ================================================================
        # Critère 1 — la carte montre le plafond de chaque version, et le
        # défaut est la lecture seule, même sur une version qui sait écrire
        # ================================================================
        s1 = nouvelle_session()
        t0 = carte_proposee(s1["id"], "écrivain")
        c = carte(t0)
        vus = {v.get("id"): v for v in c.get("versions", [])}
        verifier("la carte porte le plafond de la version qui écrit",
                 vus.get(v_ecrivain["id"], {}).get("ecrire") is True, f"{vus}")
        verifier("la carte porte l'absence de droit de la version lectrice",
                 vus.get(v_lecteur["id"], {}).get("ecrire") is False, f"{vus}")

        st_d1, r_d1 = decider(s1["id"], t0, {"decision": "valider"})
        verifier("la décision est acceptée", st_d1 == 200, f"{st_d1} {r_d1}")
        t = attendre(s1["id"], lambda t: carte(t).get("statut") == "termine")
        c = carte(t)
        verifier("sans choix explicite, la carte part en lecture seule même si la version écrit",
                 c.get("ecrire") is False, f"{c.get('ecrire')!r}")
        verifier("rien n'a été demandé : la carte n'affiche pas de refus",
                 not c.get("ecrire_refuse"), f"{c.get('ecrire_refuse')!r}")
        permission = permission_du_sous_agent()
        verifier("lecture seule : write est à deny, même si la version sait écrire",
                 permission.get("write") == "deny", f"{permission}")
        verifier("lecture seule : edit est à deny", permission.get("edit") == "deny", f"{permission}")
        verifier("lecture seule : patch est à deny", permission.get("patch") == "deny", f"{permission}")
        verifier("et le sous-agent n'a pas écrit le témoin", not os.path.exists(temoin_ecrit))
        verifier("la session garde le choix : le tour porte ecrire=false",
                 carte(dernier_tour(s1["id"])).get("ecrire") is False,
                 f"{carte(dernier_tour(s1['id'])).get('ecrire')!r}")

        # ================================================================
        # Critère 2 — le plafond : une écriture demandée sur une version sans
        # droit ne promeut rien, et la carte le dit
        # ================================================================
        s2 = nouvelle_session()
        t0 = carte_proposee(s2["id"], "lecteur")
        decider(s2["id"], t0, {"decision": "valider", "ecrire": True})
        t = attendre(s2["id"], lambda t: carte(t).get("statut") == "termine")
        c = carte(t)
        verifier("une écriture demandée sur une version sans droit reste en lecture seule",
                 c.get("ecrire") is False, f"{c.get('ecrire')!r}")
        verifier("et la carte dit le refus du plafond",
                 c.get("ecrire_refuse") is True, f"{c.get('ecrire_refuse')!r}")
        permission = permission_du_sous_agent()
        verifier("le refus du plafond laisse write à deny", permission.get("write") == "deny", f"{permission}")
        verifier("le refus du plafond n'écrit pas le témoin", not os.path.exists(temoin_ecrit))

        # ================================================================
        # Critère 3 — l'écriture validée sur une version qui écrit passe, et
        # c'est le choix de la carte qui l'ouvre
        # ================================================================
        s3 = nouvelle_session()
        t0 = carte_proposee(s3["id"], "écrivain")
        decider(s3["id"], t0, {"decision": "valider", "ecrire": True})
        # T3b : le choix d'écrire ouvre la demande ; l'écriture n'est appliquée
        # qu'une fois que la personne l'a vue et accordée sur la carte.
        t = accorder(s3["id"])
        c = carte(t)
        verifier("écriture validée sur une version qui écrit : la carte porte ecrire=true",
                 c.get("ecrire") is True, f"{c.get('ecrire')!r}")
        verifier("aucun refus n'est affiché", not c.get("ecrire_refuse"), f"{c.get('ecrire_refuse')!r}")
        permission = permission_du_sous_agent()
        verifier("écriture validée : write est à ask (le juge tranche)",
                 permission.get("write") == "ask", f"{permission}")
        verifier("écriture validée : edit est à ask", permission.get("edit") == "ask", f"{permission}")
        verifier("écriture validée : shell reste à deny", permission.get("shell") == "deny", f"{permission}")
        verifier("et le sous-agent a bien écrit le témoin", os.path.exists(temoin_ecrit))
        verifier("la session garde le choix : le tour porte ecrire=true",
                 carte(dernier_tour(s3["id"])).get("ecrire") is True,
                 f"{carte(dernier_tour(s3['id'])).get('ecrire')!r}")

        # ================================================================
        # Critère 4 — un `ecrire` qui n'est pas un booléen est refusé, pas deviné
        # ================================================================
        s4 = nouvelle_session()
        t0 = carte_proposee(s4["id"], "écrivain")
        st_texte, _ = decider(s4["id"], t0, {"decision": "valider", "ecrire": "oui"})
        st_nombre, _ = decider(s4["id"], t0, {"decision": "valider", "ecrire": 1})
        st_nul, _ = decider(s4["id"], t0, {"decision": "valider", "ecrire": None})
        verifier("un ecrire en chaîne est refusé (400)", st_texte == 400, f"{st_texte}")
        verifier("un ecrire en nombre est refusé (400)", st_nombre == 400, f"{st_nombre}")
        verifier("un ecrire nul est refusé (400)", st_nul == 400, f"{st_nul}")
        verifier("après ces refus, la carte attend toujours sa décision",
                 carte(attendre(s4["id"], lambda t: bool(carte(t)))).get("statut") == "proposee",
                 f"{carte(dernier_tour(s4['id'])).get('statut')!r}")
        st_ok, _ = decider(s4["id"], t0, {"decision": "valider", "ecrire": False})
        verifier("une décision bien formée passe ensuite", st_ok == 200, f"{st_ok}")
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)

        # ================================================================
        # Critère 5 — la borne du lanceur : une carte en file dont la version
        # perd son droit d'écrire avant de recevoir sa place repart en lecture
        # seule. C'est la troisième borne (carte, pupitre, lanceur) et la plus
        # importante : sans le rebornage de `lancer`, la carte dirait
        # « écriture validée » et la barrière s'ouvrirait.
        # ================================================================
        temoin_a = os.path.join(coffre, "0-EN-VRAC", "ecrit-par-la-premiere.md")
        temoin_b = os.path.join(coffre, "0-EN-VRAC", "ecrit-malgre-la-borne.md")
        for reste in (temoin_a, temoin_b):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(reste)

        s5 = nouvelle_session()
        # La première carte a le droit d'écrire et son sous-agent traîne : il
        # tient la place pendant que la seconde se met en file.
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin_a
        os.environ["FAKE_ACP_LENT"] = "8"
        t5 = carte_proposee(s5["id"], "écrivain")
        decider(s5["id"], t5, {"decision": "valider", "ecrire": True})
        verifier("la première carte prend la place",
                 bool(carte(attendre(s5["id"], lambda t: carte(t).get("statut") == "en_cours"))))

        s6 = nouvelle_session()
        os.environ.pop("FAKE_ACP_LENT", None)  # seule la première traîne
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin_b
        t6 = carte_proposee(s6["id"], "écrivain")
        # La carte est posée avec une version qui a le droit : elle le dit.
        verifier("la carte posée pendant que la place est prise voit le droit de sa version",
                 any(v.get("ecrire") is True for v in carte(t6).get("versions") or []),
                 f"{carte(t6).get('versions')}")
        decider(s6["id"], t6, {"decision": "valider", "ecrire": True})
        en_file = carte(attendre(s6["id"], lambda t: carte(t).get("statut") == "en_file"))
        verifier("elle attend son tour en portant le choix d'écriture",
                 en_file.get("ecrire") is True, f"{en_file.get('statut')!r} {en_file.get('ecrire')!r}")

        # Pendant qu'elle attend, la version perd son droit d'écrire.
        st_edit, _ = appel("POST", f"/versions/{v_ecrivain['id']}/edition",
                           {"nom": "écrivain", "agent": "visionnaire", "outil": "acp:opencode",
                            "modele": "", "ecrire": False, "catalogue": "sous-agent"})
        verifier("la version se laisse dépouiller de son droit d'écrire pendant l'attente",
                 st_edit == 200, f"{st_edit}")

        # T3b : on accorde l'écriture de la première carte ; la seconde, elle,
        # n'a plus le droit d'écrire, donc aucune demande n'est posée.
        accorder(s5["id"])
        t6 = attendre(s6["id"], lambda t: carte(t).get("statut") == "termine", essais=2000)
        verifier("la carte a bien couru", carte(t6).get("statut") == "termine",
                 f"{carte(t6).get('statut')!r}")
        verifier("le choix de la personne est resté sur la carte",
                 carte(t6).get("ecrire") is True, f"{carte(t6).get('ecrire')!r}")
        derivee = permission_du_sous_agent()
        verifier("mais le lanceur reborne : la version dépouillée impose write à deny",
                 derivee.get("write") == "deny", f"{derivee}")
        verifier("et edit reste à deny", derivee.get("edit") == "deny", f"{derivee}")
        verifier("le sous-agent n'a pas écrit malgré le choix de la carte",
                 not os.path.exists(temoin_b))
        verifier("la première, elle, avait bien écrit (témoin de la comparaison)",
                 os.path.exists(temoin_a))

        # ================================================================
        # Critère 6 — la file (#130) et le réveil (#131) portent le choix
        # ================================================================
        from obsia_ui import sous_agents

        class Morceau:
            def __init__(self, type_, texte=""):
                self.type, self.texte, self.donnees = type_, texte, None

        class FournisseurMuet:
            def repondre(self, prompt, instruction):
                yield Morceau("reponse", "compte rendu du sous-agent")

            def fermer(self):
                pass

        pupitre = sous_agents.Pupitre()
        publiees, reveils, lances = [], [], []
        place = threading.Event()

        def lancer(dossier, version_id, ecrire=False, demande=None):
            lances.append(ecrire)
            if not place.is_set():
                place.wait(10)  # la première tient la place, la seconde attend
            return FournisseurMuet(), "prompt", "instruction"

        def reveiller(sid, etat, publier=None):
            # Signature réelle du gestionnaire : (session, état final, publier).
            reveils.append(dict(etat))

        carte_file = {"tache": "relire le plan", "chemins": [],
                      "versions": [{"id": "v-ecr", "nom": "écrivain", "ecrire": True}],
                      "version_id": "v-ecr"}
        pupitre.proposer("sA", publiees.append, dict(carte_file), lancer, reveiller)
        pupitre.proposer("sB", publiees.append, dict(carte_file), lancer, reveiller)
        id_a = publiees[0]["id"]
        id_b = publiees[1]["id"]
        pupitre.decider("sA", id_a, "valider", "v-ecr", True)

        def chercher(identifiant, statut, essais=300):
            for _ in range(essais):
                trouve = [e for e in publiees if e.get("id") == identifiant
                          and e.get("statut") == statut]
                if trouve:
                    return trouve[-1]
                time.sleep(0.02)
            return {}

        chercher(id_a, "en_cours")
        pupitre.decider("sB", id_b, "valider", "v-ecr", True)
        en_file = chercher(id_b, "en_file")
        verifier("la carte en file porte déjà le choix d'écriture",
                 en_file.get("ecrire") is True, f"{en_file}")
        verifier("et elle annonce son rang", (en_file.get("rang") or 0) >= 1, f"{en_file.get('rang')!r}")

        place.set()
        for _ in range(300):
            if not [e for e in publiees if e.get("statut") in ("en_cours", "en_file")]:
                break
            time.sleep(0.02)
        for _ in range(300):
            # Le réveil part après la publication de la carte finale : laisser au
            # fil du pupitre le temps de la clore.
            if len(reveils) >= 2:
                break
            time.sleep(0.02)
        verifier("le lanceur reçoit le choix effectif, pour chaque carte",
                 lances == [True, True], f"{lances}")
        verifier("le réveil reçoit la carte avec son choix d'écriture",
                 bool(reveils) and reveils[-1].get("ecrire") is True, f"{reveils}")

        # ================================================================
        # Critère 7 — la carte, dans le harnais de page
        # ================================================================
        node = shutil.which("node")
        verifier("node est là (requis pour l'épreuve de page)", bool(node))
        if node:
            sortie = subprocess.run([node, os.path.join(ICI, "harnais_page.mjs"), PAGE],
                                    capture_output=True, text=True, timeout=180, cwd=RACINE)
            debut = sortie.stdout.find("{")
            rapport = json.loads(sortie.stdout[debut:]) if debut >= 0 else {}
            du_scenario = [v for v in rapport.get("verifications", [])
                           if v.get("scenario") == SCENARIO_PAGE]
            verifier(f"le harnais rejoue le scénario « {SCENARIO_PAGE} »",
                     len(du_scenario) >= len(ATTENDUS_PAGE),
                     f"{len(du_scenario)} vérification(s) : {sortie.stderr.strip()[-300:]}")
            tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
            reussies = {v["nom"] for v in du_scenario if v.get("ok")}
            for nom in ATTENDUS_PAGE:
                verifier(nom, nom in reussies, " ; ".join(tombees))

        arreter()
    finally:
        with contextlib.suppress(Exception):
            arreter()

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nT3c — le droit d'écrire se choisit sur la carte : tout passe.")
    return 0


if __name__ == "__main__":
    try:
        issue = main()
    except Exception as e:  # une suite interrompue doit être rouge, pas un traceback nu
        import traceback
        traceback.print_exc()
        print(f"[ÉCHEC] la suite s'est arrêtée sur une erreur inattendue — {type(e).__name__} : {e}")
        ECHECS.append("suite interrompue par une erreur inattendue")
        issue = 1
    sys.exit(1 if ECHECS else (issue or 0))
