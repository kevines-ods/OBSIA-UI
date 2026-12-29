"""2026-11-14 — le **niveau** de la version dit le droit du sous-agent.

Réécrite à la suite de la décision : la case « peut écrire » disparaît, la carte
ne propose plus de choix, et le niveau de la version choisie (prudent =
lecture seule ; confiance = écritures validées sur la carte) dit le droit.
Sur un faux pont `opencode` qui joue le sous-agent, cette suite prouve :

  1. la carte montre le niveau de chaque version, et la carte courue le porte ;
  2. les barrières suivent le niveau : write/edit/patch à `deny` en prudent,
     à `ask` en confiance — shell jamais ouvert en confiance ;
  3. le niveau traverse la file (#130) et le réveil (#131), et le lanceur
     **relit la version au départ** : une version rabaissée en prudent pendant
     l'attente repart en lecture seule, quoi qu'en dise la carte posée ;
  4. un ancien « ecrire » dans le corps de la décision n'ouvre plus rien ;
  5. décision 2026-11-15 : en autonome, l'écriture est **libre** — aucune
     carte d'écriture ne se pose, la barrière met `write`/`edit` à `allow` et
     garde `shell` à `ask` (seule la commande se valide).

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

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
sys.path.insert(0, RACINE)

# Bac à sable (2026-11-15) : ces pipelines pilotent de **faux ponts système**
# depuis des dossiers que le vrai bac ne monterait pas. Le bac est prouvé en
# vrai dans `test_bac_sous_agents.py` (murs réels : EROFS hors dossier ouvert,
# ENOENT hors bac, écriture dans le dossier ouvert ; vibe « ask » posé et
# vérifié). Ici ce qui se mesure est le juge, la carte et la file — les murs
# sont neutralisés pour que le faux pont n'ait pas à vivre dans un coffre. Le
# juge, lui, garde sa zone : les worktrees de l'agent (O2).
from obsia_ui import bac as _bac

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"
SCENARIO_PAGE = "niveau sur la carte"
ATTENDUS_PAGE = [
    "la carte dit le niveau de la version choisie",
    "plus de choix d'écriture sur la carte",
    "le clic Valider n'envoie que la décision et la version",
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
    # O2 : un sous-agent n'écrit que dans un worktree de son agent.
    dossier_ecrivain = os.path.join(racine, "worktrees", "visionnaire-essai")
    temoin_ecrit = os.path.join(dossier_ecrivain, "ecrit-par-sous-agent.md")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "notes"),
              os.path.join(coffre, "EN-VRAC"), dossier_ecrivain):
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
        "OBSIA_UI_WORKTREES": os.path.join(racine, "worktrees"),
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

    def accorder(sid, accorde=True, essais=900, identifiant=None):
        """T3b : une écriture demandée par le sous-agent attend la personne.
        `identifiant` : la carte visée, quand une plus récente la suit."""
        vues = set()
        for _ in range(essais):
            t = next((x for x in appel("GET", f"/sessions/{sid}")[1].get("tours", [])
                      if identifiant and carte(x).get("id") == identifiant), None) or dernier_tour(sid)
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
                     "chemins": [], "version": version})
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
                                                    "niveau": "confiance", "catalogue": "sous-agent"})
        appel("POST", f"/versions/{v_ecrivain['id']}/mcp", {"mcp": ["alpha"]})

        # ================================================================
        # Critère 1 — la carte montre le niveau de chaque version ; la version
        # prudente validée ne pose aucune question et n'écrit rien
        # ================================================================
        s1 = nouvelle_session()
        t0 = carte_proposee(s1["id"], "lecteur")
        c = carte(t0)
        vus = {v.get("id"): v for v in c.get("versions", [])}
        verifier("la carte porte le niveau de la version de confiance",
                 vus.get(v_ecrivain["id"], {}).get("niveau") == "confiance", f"{vus}")
        verifier("la carte porte le niveau de la version prudente",
                 vus.get(v_lecteur["id"], {}).get("niveau") == "prudent", f"{vus}")

        st_d1, r_d1 = decider(s1["id"], t0, {"decision": "valider"})
        verifier("la décision est acceptée", st_d1 == 200, f"{st_d1} {r_d1}")
        t = attendre(s1["id"], lambda t: carte(t).get("statut") == "termine")
        c = carte(t)
        verifier("la carte courue porte le niveau de sa version",
                 c.get("niveau") == "prudent", f"{c.get('niveau')!r}")
        verifier("la carte ne connaît plus de champ « ecrire »",
                 "ecrire" not in c, f"{c.get('ecrire')!r}")

        # ================================================================
        # Critère 2 — un ancien « ecrire: true » dans le corps de la décision
        # n'ouvre plus rien : le champ est mort, seul le niveau dit
        # ================================================================
        s2 = nouvelle_session()
        t0 = carte_proposee(s2["id"], "lecteur")
        st_e, _ = decider(s2["id"], t0, {"decision": "valider", "ecrire": True})
        t = attendre(s2["id"], lambda t: carte(t).get("statut") == "termine")
        c = carte(t)
        verifier("une décision qui porte encore « ecrire » est acceptée (le champ est mort)",
                 st_e == 200, f"{st_e}")
        verifier("la version prudente reste en lecture seule",
                 c.get("niveau") == "prudent", f"{c.get('niveau')!r}")
        permission = permission_du_sous_agent()
        verifier("prudent : write reste à deny", permission.get("write") == "deny", f"{permission}")
        verifier("prudent : le sous-agent n'écrit pas le témoin", not os.path.exists(temoin_ecrit))

        # ================================================================
        # Critère 3 — au niveau confiance, l'écriture s'ouvre à la demande et
        # n'est appliquée qu'une fois vue et accordée sur la carte
        # ================================================================
        s3 = nouvelle_session()
        t0 = carte_proposee(s3["id"], "écrivain")
        decider(s3["id"], t0, {"decision": "valider"})
        # T3b subsiste : le niveau confiance ouvre la demande, la carte la
        # valide.
        t = accorder(s3["id"])
        c = carte(t)
        verifier("la carte courue en confiance porte son niveau",
                 c.get("niveau") == "confiance", f"{c.get('niveau')!r}")
        permission = permission_du_sous_agent()
        verifier("confiance : write est à ask (le juge tranche)",
                 permission.get("write") == "ask", f"{permission}")
        verifier("confiance : edit est à ask", permission.get("edit") == "ask", f"{permission}")
        verifier("confiance : shell reste à deny (jamais de terminal)",
                 permission.get("shell") == "deny", f"{permission}")
        verifier("et le sous-agent a bien écrit le témoin", os.path.exists(temoin_ecrit))
        verifier("la session garde le niveau : le tour le porte",
                 carte(dernier_tour(s3["id"])).get("niveau") == "confiance",
                 f"{carte(dernier_tour(s3['id'])).get('niveau')!r}")


        # ================================================================
        # Critère 3bis — décision 2026-11-15, après revue : au niveau
        # autonome, l'écriture est libre **pour la personne** (aucune carte
        # d'écriture) mais pas **sans juge** — la barrière opencode garde
        # `write`/`edit`/`patch` en `ask` (en `allow`, opencode n'envoie
        # aucune demande : zones, secrets et dossier de données n'étaient
        # plus vérifiés). Le juge accorde sans carte ce que `classer`
        # accepte, refuse le reste. `shell` reste à `ask`.
        # ================================================================
        _, v_libre = appel("POST", "/versions", {"nom": "libre", "agent": "visionnaire",
                                                  "outil": "acp:opencode", "modele": "",
                                                  "niveau": "autonome", "catalogue": "sous-agent"})
        appel("POST", f"/versions/{v_libre['id']}/mcp", {"mcp": ["alpha"]})
        s4 = nouvelle_session()
        # Quatre cibles dans le même tour : la zone ouverte, une zone interdite
        # à cette voie, le dossier de données (pas `versions.json` : c'est le
        # registre vivant du serveur de test), et un élément caché qui porte
        # des secrets même dans une zone d'écriture.
        temoin_zone = os.path.join(dossier_ecrivain, "ecrit-librement.md")
        temoin_interdit = os.path.join(coffre, "EN-VRAC", "interdit.md")
        temoin_donnees = os.path.join(donnees, "mordu-par-personne.json")
        temoin_secret = os.path.join(dossier_ecrivain, ".ssh", "cle")
        for reste in (temoin_zone, temoin_interdit, temoin_donnees, temoin_secret):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(reste)
        os.environ["FAKE_ACP_SOUS_ECRITS"] = json.dumps(
            [temoin_zone, temoin_interdit, temoin_donnees, temoin_secret])
        t0 = carte_proposee(s4["id"], "libre")
        decider(s4["id"], t0, {"decision": "valider"})
        # Personne n'accorde rien : au niveau autonome, l'écriture ne doit
        # **pas** se poser sur la carte — elle passe seule si le juge l'accorde.
        t = attendre(s4["id"], lambda t: carte(t).get("statut") == "termine")
        verifier("autonome : aucune écriture ne se pose sur la carte",
                 not [e for e in carte(t).get("ecritures") or [] if e.get("genre") != "commande"],
                 f"{carte(t).get('ecritures')}")
        permission = permission_du_sous_agent()
        verifier("autonome : l'écriture reste à ask (jugée sans carte)",
                 permission.get("write") == "ask" and permission.get("edit") == "ask",
                 f"{permission}")
        verifier("autonome : shell reste à ask (chaque commande validée)",
                 permission.get("shell") == "ask", f"{permission}")
        verifier("autonome : l'écriture en zone passe sans carte", os.path.exists(temoin_zone),
                 f"journal : {[j.get('ecriture') for j in lus(journal) if 'ecriture' in j]}")
        verifier("autonome : le coffre, EN-VRAC/ compris, n'est pas écrit",
                 not os.path.exists(temoin_interdit))
        verifier("autonome : le dossier de données n'est pas écrit",
                 not os.path.exists(temoin_donnees))
        verifier("autonome : un élément caché qui porte des secrets n'est pas écrit",
                 not os.path.exists(temoin_secret))
        del os.environ["FAKE_ACP_SOUS_ECRITS"]


        # ================================================================
        # Critère 5 — la borne du lanceur : une carte en file dont la version
        # est rabaissée au niveau prudent avant de recevoir sa place repart en
        # lecture seule. La carte posée disait « confiance » — c'est la version
        # **relue au départ** qui fait foi, pas la carte figée.
        # ================================================================
        temoin_a = os.path.join(dossier_ecrivain, "ecrit-par-la-premiere.md")
        temoin_b = os.path.join(dossier_ecrivain, "ecrit-malgre-la-borne.md")
        for reste in (temoin_a, temoin_b):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(reste)

        s5 = nouvelle_session()
        # La première carte a le droit d'écrire et son sous-agent traîne : il
        # tient la place pendant que la seconde se met en file.
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin_a
        os.environ["FAKE_ACP_LENT"] = "8"
        t5 = carte_proposee(s5["id"], "écrivain")
        decider(s5["id"], t5, {"decision": "valider"})
        verifier("la première carte prend la place",
                 bool(carte(attendre(s5["id"], lambda t: carte(t).get("statut") == "en_cours"))))

        # La même conversation : ailleurs, elle partirait sans attendre.
        s6 = s5
        os.environ.pop("FAKE_ACP_LENT", None)  # seule la première traîne
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin_b
        t6 = carte_proposee(s6["id"], "écrivain")
        # La carte est posée avec une version de confiance : elle le dit.
        verifier("la carte posée pendant que la place est prise voit le niveau de sa version",
                 any(v.get("niveau") == "confiance" for v in carte(t6).get("versions") or []),
                 f"{carte(t6).get('versions')}")
        decider(s6["id"], t6, {"decision": "valider"})
        en_file = carte(attendre(s6["id"], lambda t: carte(t).get("statut") == "en_file"))
        verifier("elle attend son tour en portant le niveau de sa version",
                 en_file.get("niveau") == "confiance", f"{en_file.get('statut')!r} {en_file.get('niveau')!r}")

        # Pendant qu'elle attend, la version est rabaissée au niveau prudent.
        st_edit, _ = appel("POST", f"/versions/{v_ecrivain['id']}/edition",
                           {"nom": "écrivain", "agent": "visionnaire", "outil": "acp:opencode",
                            "modele": "", "niveau": "prudent", "catalogue": "sous-agent"})
        verifier("la version se laisse rabaissée au niveau prudent pendant l'attente",
                 st_edit == 200, f"{st_edit}")

        # T3b : on accorde l'écriture de la première carte ; la seconde, elle,
        # n'a plus le droit d'écrire, donc aucune demande n'est posée.
        accorder(s5["id"], identifiant=carte(t5).get("id"))
        t6 = attendre(s6["id"], lambda t: carte(t).get("statut") == "termine", essais=2000)
        verifier("la carte a bien couru", carte(t6).get("statut") == "termine",
                 f"{carte(t6).get('statut')!r}")
        verifier("le niveau du moment du choix est resté sur la carte",
                 carte(t6).get("niveau") == "confiance", f"{carte(t6).get('niveau')!r}")
        derivee = permission_du_sous_agent()
        verifier("mais le lanceur reborne : la version rabaissée impose write à deny",
                 derivee.get("write") == "deny", f"{derivee}")
        verifier("et edit reste à deny", derivee.get("edit") == "deny", f"{derivee}")
        verifier("le sous-agent n'a pas écrit malgré le niveau de la carte posée",
                 not os.path.exists(temoin_b))
        verifier("la première, elle, avait bien écrit (témoin de la comparaison)",
                 os.path.exists(temoin_a))

        # ================================================================
        # Critère 6 — la file (#130) et le réveil (#131) portent le niveau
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

        def lancer(dossier, version_id, demande=None):
            lances.append(version_id)
            if not place.is_set():
                place.wait(10)  # la première tient la place, la seconde attend
            return FournisseurMuet(), "prompt", "instruction"

        def reveiller(sid, etat, publier=None):
            # Signature réelle du gestionnaire : (session, état final, publier).
            reveils.append(dict(etat))

        carte_file = {"tache": "relire le plan", "chemins": [],
                      "versions": [{"id": "v-ecr", "nom": "écrivain", "niveau": "confiance"}],
                      "version_id": "v-ecr"}
        pupitre.proposer("sA", publiees.append, dict(carte_file), lancer, reveiller)
        pupitre.proposer("sA", publiees.append, dict(carte_file), lancer, reveiller)
        id_a = publiees[0]["id"]
        id_b = publiees[1]["id"]
        pupitre.decider("sA", id_a, "valider", "v-ecr")

        def chercher(identifiant, statut, essais=300):
            for _ in range(essais):
                trouve = [e for e in publiees if e.get("id") == identifiant
                          and e.get("statut") == statut]
                if trouve:
                    return trouve[-1]
                time.sleep(0.02)
            return {}

        chercher(id_a, "en_cours")
        pupitre.decider("sA", id_b, "valider", "v-ecr")
        en_file = chercher(id_b, "en_file")
        verifier("la carte en file porte déjà le niveau",
                 en_file.get("niveau") == "confiance", f"{en_file}")
        verifier("et elle annonce son rang", en_file.get("rang") == 2, f"{en_file.get('rang')!r}")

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
        verifier("le lanceur reçoit sa version, pour chaque carte",
                 lances == ["v-ecr", "v-ecr"], f"{lances}")
        verifier("le réveil reçoit la carte avec son niveau",
                 bool(reveils) and reveils[-1].get("niveau") == "confiance", f"{reveils}")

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
