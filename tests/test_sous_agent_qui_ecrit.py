"""Phase 22, tranche B2 — le voir travailler, et le droit d'écrire.

Sur un faux pont `opencode` qui appelle l'outil MCP de l'interface **par HTTP**
(comme en B1) et qui joue aussi le sous-agent, cette suite prouve les critères
de la tranche B2 (docs/PLAN.md) :

  1. le bloc du fil montre **en direct** fichiers lus, outils appelés, modèle
     et consommation, Arrêter toujours visible, puis se replie sur le compte
     rendu — observé via les événements publiés dans la carte ;
  2. le **niveau** de la version (confiance) porte le droit depuis le
     2026-11-14 : le sous-agent charge le contrat (racine du coffre) et écrit
     dans ses règles ; la carte le dit — vérifié ;
  3. rien n'est écrit dans le coffre par l'interface (critère 16) — vérifié en
     relisant le coffre (empreintes avant/après).

Usage : python3 tests/test_sous_agent_qui_ecrit.py
"""

import contextlib
import hashlib
import http.client
import io
import json
import os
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

# Bac à sable (2026-11-15) : ces pipelines pilotent de **faux ponts système**
# depuis des dossiers que le vrai bac ne monterait pas. Le bac est prouvé en
# vrai dans `test_bac_sous_agents.py` (murs réels : EROFS hors dossier ouvert,
# ENOENT hors bac, écriture dans le dossier ouvert ; vibe « ask » posé et
# vérifié). Ici ce qui se mesure est le juge, la carte et la file — les murs
# sont neutralisés pour que le faux pont n'ait pas à vivre dans un coffre. Le
# juge, lui, garde sa zone : le dossier ouvert de la version.
from obsia_ui import bac as _bac

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def empreinte(dossier):
    """Empreinte d'un dossier : nom + contenu de chaque fichier, trié."""
    empreintes = {}
    for racine, _, fichiers in os.walk(dossier):
        for f in fichiers:
            chemin = os.path.join(racine, f)
            rel = os.path.relpath(chemin, dossier)
            with open(chemin, "rb") as fh:
                empreintes[rel] = hashlib.sha256(fh.read()).hexdigest()
    return empreintes


def main():
    racine = tempfile.mkdtemp(prefix="obsia-22b2-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    journal = os.path.join(racine, "journal.jsonl")
    # O2 : un sous-agent n'écrit que dans un worktree de son agent.
    dossier_ecrivain = os.path.join(racine, "worktrees", "visionnaire-essai")
    # Celui du projet de la conversation, hors du dossier réglé (2026-12-27).
    depot, du_projet = os.path.join(coffre, "PROJETS", "appli", "code"), os.path.join(racine, "appli", "visionnaire-essai")
    for args in (["init", "-q", depot],
                 ["-C", depot, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "d"],
                 ["-C", depot, "worktree", "add", "-q", "-b", "essai", du_projet]):
        subprocess.run(["git", *args], check=True, capture_output=True)
    temoin_ecrit = os.path.join(du_projet, "ecrit-par-sous-agent.md")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "notes"),
              os.path.join(coffre, "EN-VRAC"), dossier_ecrivain):
        os.makedirs(d, exist_ok=True)
    # Le contrat réel du coffre est `AGENTS.md` (c'est ce qu'opencode charge,
    # mesuré en B0) — `CLAUDE.md` n'est qu'un pointeur `@OBSIA/CLAUDE.md`.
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
    with open(os.path.join(agents, "contradicteur.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: contradicteur\ndescription: relit\nread_only: true\nmcp: []\n---\n\nFICHE.\n")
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
        "OBSIA_UI_TOKEN": "jeton-b2", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_WORKTREES": os.path.join(racine, "worktrees"),
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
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
        conn.request(methode, f"{chemin}?token=jeton-b2", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier_tour(sid):
        # T2b : un compte rendu rouvre un tour de l'agent — sans carte — une fois
        # la carte close. Les critères de ce fichier portent sur la carte : ils
        # lisent le tour qui la porte, et retombent sur le dernier tour quand il
        # n'y en a aucun.
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        avec_carte = [t for t in tours if t.get("sous_agent")]
        return (avec_carte or tours)[-1] if tours else {}

    def attendre(sid, condition, essais=300):
        for _ in range(essais):
            t = dernier_tour(sid)
            if condition(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def lancer_tour(sid, texte="Fais appel à un sous-agent."):
        # T2b : une carte close rouvre un tour de l'agent (le réveil) ; si la
        # conversation est encore occupée, le serveur répond 409 par choix — on
        # réessaie au lieu de perdre le tour.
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
        """T3b : une écriture en zone attend désormais la réponse de la personne."""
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

    empreinte_avant = empreinte(coffre)

    try:
        demarrer()
        _, v_app = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        st_mcp, _ = appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL, "alpha"]})
        # Version en lecture seule (défaut)
        _, v_lecteur = appel("POST", "/versions", {"nom": "lecteur", "agent": "visionnaire", "outil": "acp:opencode", "modele": "", "catalogue": "sous-agent"})
        appel("POST", f"/versions/{v_lecteur['id']}/mcp", {"mcp": ["alpha"]})
        # Version avec droit d'écrire
        # 2026-11-14 : plus de case « peut écrire » — le niveau (confiance ici)
        # porte le droit, et l'ancien champ est ignoré.
        st_ecrit, v_ecrivain = appel("POST", "/versions", {"nom": "écrivain", "agent": "visionnaire", "outil": "acp:opencode", "modele": "", "niveau": "confiance", "catalogue": "sous-agent"})
        appel("POST", f"/versions/{v_ecrivain['id']}/mcp", {"mcp": ["alpha"]})
        _, s = appel("POST", "/sessions", {"version": v_app["id"]})

        # ================================================================
        # Critère 2 — le niveau de la version dit le droit (2026-11-14)
        # ================================================================
        verifier("créer une version de niveau confiance est accepté", st_ecrit == 201, f"{st_ecrit}")
        verifier("la version créée porte niveau=confiance", v_ecrivain.get("niveau") == "confiance", f"{v_ecrivain}")
        verifier("la version lecteur porte niveau=prudent (défaut)", v_lecteur.get("niveau") == "prudent", f"{v_lecteur}")

        # ================================================================
        # Critère 1 — le suivi en direct
        # ================================================================
        vider()
        os.environ["FAKE_ACP_SOUS_OUTILS"] = "1"  # le faux sous-agent envoie des tool_call
        # Le sous-agent doit durer assez longtemps APRÈS avoir envoyé ses
        # événements pour que le suivi en direct soit observable : sans ce
        # délai, les états « en_cours » avec événements sont remplacés par
        # « terminé » avant le moindre polling.
        os.environ["FAKE_ACP_LENT_APRES"] = "3"
        poser_appel({"tache": "Lis la note a et résume-la.", "chemins": ["notes/a.md"], "version": "lecteur"})
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s["id"], t, {"decision": "valider"})
        # Attendre que le sous-agent soit en cours et qu'il ait envoyé des événements
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "en_cours"
                     and len(carte(t).get("evenements", [])) >= 2, essais=200)
        c = carte(t)
        evs = c.get("evenements", [])
        verifier("la carte en cours publie des événements en direct", len(evs) >= 2, f"{len(evs)} événements: {evs}")
        # Vérifier qu'on a un événement de lecture de fichier
        lectures = [e for e in evs if e.get("genre") == "outil" and e.get("kind") == "read"]
        verifier("un événement de lecture de fichier est publié (fichiers lus)",
                 len(lectures) >= 1 and any("a.md" in (e.get("chemin") or "") for e in lectures),
                 f"{lectures}")
        # Vérifier qu'on a un événement de consommation
        conso = [e for e in evs if e.get("genre") == "usage"]
        verifier("un événement de consommation est publié (modèle et consommation)",
                 len(conso) >= 1 and conso[0].get("used") is not None, f"{conso}")
        # Vérifier que le bouton Arrêter est toujours présent (statut en_cours)
        verifier("la carte en cours garde le statut en_cours (Arrêter visible)",
                 c.get("statut") == "en_cours", f"{c.get('statut')}")
        # Attendre la fin et vérifier le repli sur le compte rendu
        # T2 : le tour peut finir avant le sous-agent ; c'est la carte qu'on attend.
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "termine", essais=400)
        c = carte(t)
        verifier("la carte se replie sur le compte rendu à la fin",
                 c.get("statut") == "termine" and "faux agent" in (c.get("compte_rendu") or ""),
                 f"{c.get('statut')} {c.get('compte_rendu')!r}")
        os.environ.pop("FAKE_ACP_SOUS_OUTILS", None)
        os.environ.pop("FAKE_ACP_LENT_APRES", None)

        # ================================================================
        # Critère 2 — le sous-agent avec droit d'écrire
        # ================================================================
        # Une session neuve : le processus d'une conversation garde
        # l'environnement de son premier tour (phase 13), donc `FAKE_ACP_APPEL`
        # du scénario 1 y resterait — le scénario 2 partirait avec les
        # arguments du scénario 1.
        vider()
        _, s2 = appel("POST", "/sessions", {"version": v_app["id"], "projet": "appli"})
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin_ecrit  # le faux sous-agent demande à écrire
        poser_appel({"tache": "Écris le témoin.", "chemins": [], "version": "écrivain"})
        lancer_tour(s2["id"])
        t = attendre(s2["id"], lambda t: carte(t).get("statut") == "proposee")
        c = carte(t)
        # La carte doit dire que le sous-agent peut écrire
        v_choisie = next((v for v in c.get("versions", []) if v.get("id") == v_ecrivain["id"]), {})
        verifier("la carte dit le niveau de la version choisie",
                 v_choisie.get("niveau") == "confiance", f"{v_choisie}")
        # 2026-11-14 : plus de choix sur la carte — le niveau de confiance ouvre
        # l'écriture, validée écrit par écrit sur la carte.
        decider(s2["id"], t, {"decision": "valider"})
        # T3b : l'écriture est proposée, la personne l'accorde — c'est alors
        # seulement que le faux sous-agent l'applique.
        t = accorder(s2["id"])
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
        sous = [j for j in lus(journal) if "mcpServers" in j and j.get("_cwd") != coffre]
        j_sous = sous[-1] if sous else {}
        # La barrière sélective : write/edit à ask (le droit d'écrire passe par
        # le juge, une écriture nommée pose donc une demande — mesuré sur
        # v2.0.32), **shell reste à deny** — la barrière mesurée en B0 ne se
        # lève pas. « allow » rendait T3a dormant : opencode n'aurait jamais
        # demandé pour écrire.
        permission = (json.loads(j_sous.get("_env_opencode") or "{}").get("permission") or {})
        verifier("en niveau confiance, write est à ask (l'écriture passe par le juge)",
                 permission.get("write") == "ask", f"{permission}")
        verifier("en niveau confiance, edit est à ask (l'écriture passe par le juge)",
                 permission.get("edit") == "ask", f"{permission}")
        verifier("avec ecrire=true, shell RESTE à deny (la barrière mesurée en B0)",
                 permission.get("shell") == "deny", f"{permission}")
        # Les MCP de la version ne sont pas transmis au sous-agent : le rappel
        # ne juge pas leurs appels (mesure non concluante) et plusieurs savent
        # écrire. Ils attendront T3b.
        verifier("aucun serveur MCP de la version n'est transmis au sous-agent",
                 j_sous.get("mcpServers") == [], f"{j_sous.get('mcpServers')}")
        # Le contrat doit être copié dans le dossier de travail — le dossier
        # est nettoyé à la fin du sous-agent, c'est le journal (lu par l'agent
        # lui-même) qui le constate. On vérifie la première ligne lue, pas un
        # booléen : un fichier vide ou un pointeur ne doivent pas passer.
        verifier("en niveau confiance, le contrat de poche (pas l'AGENTS.md du coffre) est posé dans le dossier du sous-agent",
                 j_sous.get("_contrat") == "CONTRAT-POCHE-77",
                 f"_contrat={j_sous.get('_contrat')!r} _cwd={j_sous.get('_cwd')}")
        # Le sous-agent a écrit (le faux agent écrit quand la permission est accordée)
        verifier("le sous-agent avec droit d'écrire a écrit le témoin",
                 os.path.exists(temoin_ecrit), f"{temoin_ecrit}")
        verifier("la carte se termine sur le compte rendu",
                 carte(t).get("statut") == "termine", f"{carte(t)}")

        # ================================================================
        # Critère 2 (suite) — le droit d'écrire ne sort pas du coffre
        # ================================================================
        # Même version (écrivain), mais la cible est HORS du coffre : la
        # permission doit refuser, et le fichier ne doit pas exister.
        hors_coffre = os.path.join(racine, "hors-coffre", "temoin.md")
        os.makedirs(os.path.dirname(hors_coffre), exist_ok=True)
        vider()
        _, s3 = appel("POST", "/sessions", {"version": v_app["id"]})
        os.environ["FAKE_ACP_SOUS_ECRIT"] = hors_coffre
        poser_appel({"tache": "Écris hors du coffre.", "chemins": [], "version": "écrivain"})
        lancer_tour(s3["id"])
        t = attendre(s3["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s3["id"], t, {"decision": "valider"})
        # T2 : la carte, pas le tour.
        attendre(s3["id"], lambda t: carte(t).get("statut") == "termine", essais=400)
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
        verifier("quand l'agent demande l'autorisation pour une cible hors coffre, le rappel refuse (le fichier n'existe pas)",
                 not os.path.exists(hors_coffre), f"{hors_coffre} existe !")

        # Voie déléguée : personne ne clique derrière le rappel. Un agent qui
        # n'offre qu'un accord de session (`allow_always`) doit être refusé —
        # sinon un seul accord vaudrait laissez-passer pour tout le tour.
        sans_once = os.path.join(dossier_ecrivain, "toujours-pas-sans-once.md")
        vider()
        _, s4 = appel("POST", "/sessions", {"version": v_app["id"]})
        os.environ["FAKE_ACP_SOUS_ECRIT"] = sans_once
        os.environ["FAKE_ACP_SANS_ONCE"] = "1"
        poser_appel({"tache": "Écris dans la boîte d'arrivée.", "chemins": [], "version": "écrivain"})
        lancer_tour(s4["id"])
        t = attendre(s4["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s4["id"], t, {"decision": "valider"})
        attendre(s4["id"], lambda t: carte(t).get("statut") == "termine", essais=400)
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
        os.environ.pop("FAKE_ACP_SANS_ONCE", None)
        verifier("un agent qui n'offre qu'un accord de session est refusé, même en zone autorisée",
                 not os.path.exists(sans_once), f"{sans_once} existe !")

        # P3 — un agent en lecture seule n'écrit jamais sans carte, même en Autonome.
        for nom, agent, avec_carte in (("relecteur-autonome", "contradicteur", True),
                                       ("ecrivain-autonome", "visionnaire", False)):
            cible = os.path.join(racine, "worktrees", f"{agent}-essai", f"{nom}.md")
            os.makedirs(os.path.dirname(cible), exist_ok=True)
            appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": "acp:opencode", "modele": "",
                                        "niveau": "autonome", "catalogue": "sous-agent"})
            vider()
            _, s5 = appel("POST", "/sessions", {"version": v_app["id"]})
            os.environ["FAKE_ACP_SOUS_ECRIT"] = cible
            poser_appel({"tache": "Écris.", "chemins": [], "version": nom})
            lancer_tour(s5["id"])
            t = attendre(s5["id"], lambda t: carte(t).get("statut") == "proposee")
            decider(s5["id"], t, {"decision": "valider"})
            t = attendre(s5["id"], lambda t: carte(t).get("statut") == "termine"
                         or any(e.get("etat") == "attente" for e in carte(t).get("ecritures") or []), essais=400)
            attentes = [e for e in carte(t).get("ecritures") or [] if e.get("etat") == "attente"]
            verifier(f"{agent} en Autonome : {'une carte avant' if avec_carte else 'aucune carte pour'} d'écrire",
                     bool(attentes) == avec_carte, json.dumps(carte(t), ensure_ascii=False)[:400])
            for e in attentes:
                appel("POST", f"/sessions/{s5['id']}/sous-agent/{carte(t)['id']}/ecritures/{e['id']}", {"accorde": False})
            attendre(s5["id"], lambda t: carte(t).get("statut") == "termine", essais=400)
            os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
            verifier(f"{agent} : {'refusée' if avec_carte else 'le fichier est écrit'}",
                     os.path.exists(cible) is not avec_carte)

        # O2 — dans le coffre, EN-VRAC/ compris : la permission refuse aussi.
        hors_zone = os.path.join(coffre, "EN-VRAC", "ecrit-hors-zone.md")
        vider()
        _, s3 = appel("POST", "/sessions", {"version": v_app["id"]})
        os.environ["FAKE_ACP_SOUS_ECRIT"] = hors_zone
        poser_appel({"tache": "Écris dans EN-VRAC.", "chemins": [], "version": "écrivain"})
        lancer_tour(s3["id"])
        t = attendre(s3["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s3["id"], t, {"decision": "valider"})
        attendre(s3["id"], lambda t: carte(t).get("statut") == "termine", essais=400)
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
        verifier("même de niveau confiance, une cible dans EN-VRAC/ est refusée",
                 not os.path.exists(hors_zone), f"{hors_zone} existe !")

        # ================================================================
        # Critère 2 (suite) — pas de droit d'écrire sans le contrat
        # ================================================================
        # Le coffre n'a plus de AGENTS.md : un sous-agent de niveau confiance
        # ne doit pas partir (il écrirait sans règle). La carte passe en
        # erreur avec le message. Le fichier est recréé identique après
        # (l'empreinte du critère 3 est un hash de contenu).
        chemin_contrat = os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py")
        with open(chemin_contrat, encoding="utf-8") as f:
            contenu_contrat = f.read()
        os.unlink(chemin_contrat)
        try:
            vider()
            _, s4 = appel("POST", "/sessions", {"version": v_app["id"]})
            poser_appel({"tache": "Écris un compte rendu.", "chemins": ["notes/"], "version": "écrivain"})
            lancer_tour(s4["id"])
            t = attendre(s4["id"], lambda t: carte(t).get("statut") == "proposee")
            decider(s4["id"], t, {"decision": "valider"})
            t = attendre(s4["id"], lambda t: carte(t).get("statut") == "erreur", essais=200)
            c = carte(t)
            verifier("sans contrat de poche, un sous-agent de niveau confiance ne part pas (carte en erreur)",
                     c.get("statut") == "erreur" and "contrat de poche" in (c.get("compte_rendu") or ""),
                     f"{c.get('statut')} {c.get('compte_rendu')!r}")
        finally:
            with open(chemin_contrat, "w", encoding="utf-8") as f:
                f.write(contenu_contrat)

        # ================================================================
        # Critère 3 — rien n'est écrit dans le coffre par l'interface
        # ================================================================
        # Le témoin a été écrit par le sous-agent (l'agent écrit, pas l'interface).
        # T3b : l'interface écrit désormais son **témoin** dans `_MAINTENANCE/`
        # (copie datée, preview daté, ligne de journal) — c'est le §7.4, pas une
        # écriture de contenu. Hors de là, elle n'écrit rien.
        empreinte_apres = empreinte(coffre)
        nouveaux = set(empreinte_apres) - set(empreinte_avant)
        hors_maintenance = {f for f in nouveaux if not f.startswith("_MAINTENANCE" + os.sep)}
        verifier("l'interface n'écrit dans le coffre que son témoin, dans _MAINTENANCE/, "
                 "et le sous-agent rien",
                 not hors_maintenance,
                 f"nouveaux fichiers: {nouveaux}")
        # Les fichiers originaux sont intacts
        modifies = [f for f in empreinte_avant if empreinte_apres.get(f) != empreinte_avant[f]]
        verifier("les fichiers originaux du coffre sont intacts (empreintes identiques)",
                 len(modifies) == 0, f"modifiés: {modifies}")

    finally:
        arreter()
        os.environ.pop("FAKE_ACP_APPEL", None)
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
        os.environ.pop("FAKE_ACP_SOUS_OUTILS", None)
        os.environ.pop("FAKE_ACP_LENT_APRES", None)

    print()
    if ECHECS:
        print(f"Phase 22, tranche B2 : {len(ECHECS)} échec(s) — {', '.join(ECHECS)}")
        return 1
    print("Phase 22, tranche B2 : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
