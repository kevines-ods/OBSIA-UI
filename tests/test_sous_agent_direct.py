#!/usr/bin/env python3
"""2026-11-25 — un modèle direct (DeepSeek, modèle local…) lancé en sous-agent.

Décisions de l'utilisateur : tous les modèles directs du catalogue
« sous-agent », locaux compris ; aucune écriture de fichier (O2, 2026-12-24),
commandes dans le bac (réseau coupé, pont `direct`) ; plafond de 25 appels.

La lecture seule d'un modèle direct est **structurelle** : il n'a pas de mains,
chaque lecture, écriture ou commande passe par le harnais de l'interface, donc
par le juge de la voie sous-agent. Cette suite le prouve à travers le vrai
serveur — un faux pont opencode appelle `proposer_sous_agent`, un faux modèle
compatible OpenAI joue un plan d'appels d'outils :

  1. un modèle direct est lançable, et part toujours dans le bac ;
  2. prudent : la lecture du coffre revient au modèle ; l'écriture et le
     terminal sont refusés, le fichier n'existe pas ;
  3. confiance : l'écriture dans `EN-VRAC/` ou un worktree est refusée sans
     carte ; le terminal refusé ; le contrat de poche part dans le prompt système ;
  4. autonome : une commande ordinaire tourne sans carte, dans le bac, le dossier de
     travail jetable pour seul dossier inscriptible ;
  5. le plafond de 25 appels arrête le sous-agent ;
  6. l'enveloppe (sans serveur) : le suivi dit chaque appel, sa cible et le
     refus ; `fermer()` coupe le sous-agent et annule le modèle.

Usage : python3 tests/test_sous_agent_direct.py
"""

import contextlib
import http.client
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

from obsia_ui import bac, harnais, sous_agents  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"
OUTIL_TEST = "temoin-mcp"
CORPS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


class FauxModele(BaseHTTPRequestHandler):
    """Joue le plan écrit dans la tâche : `PLAN outil|argument ;; …`, un appel
    par requête, puis rend « FIN » suivi de chaque résultat reçu."""

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "m"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CORPS.append(corps)
        resultats = [m["content"] for m in corps["messages"] if m.get("role") == "tool"]
        demande = next((m["content"] for m in corps["messages"] if m.get("role") == "user"), "")
        ligne = next((l for l in demande.splitlines() if "PLAN " in l), "")
        plan = [e.split("|", 1) for e in ligne.split("PLAN ", 1)[-1].split(" ;; ") if "|" in e]
        if plan and plan[0][0] == "boucle":
            plan = [("lire", plan[0][1])] * 40
        if corps.get("tools") and len(resultats) < len(plan):
            nom, argument = plan[len(resultats)]
            # `{CHANTIER}` : le dossier de travail, qu'un `pwd` vient de rendre.
            chantier = re.search(r"/\S*obsia-sous-agent-\S+", " ".join(resultats))
            argument = argument.replace("{CHANTIER}", chantier.group(0) if chantier else "/inconnu")
            cle = {"lire": "chemin", "ecrire": "chemin", "terminal": "commande"}.get(nom, "chemin")
            valeurs = {cle: argument}
            if nom == "terminal" and argument.startswith("ssh"):
                valeurs["explication"] = "Consulter la machine"
            if nom == "ecrire":
                valeurs["contenu"] = "témoin du sous-agent direct\n"
            delta = {"tool_calls": [{"index": 0, "id": f"a{len(resultats)}", "type": "function",
                                     "function": {"name": nom, "arguments": json.dumps(valeurs)}}]}
        else:
            delta = {"content": "FIN " + " || ".join(resultats)}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


def unitaire():
    verifier("un modèle direct est lançable (DeepSeek, modèle local)",
             all(sous_agents.lancable({"outil": o, "niveau": "confiance"})[0]
                 for o in ("openai_compat", "enregistre:deepseek")) or not bac.disponible())
    verifier("un modèle direct part toujours dans le bac, quel que soit son niveau",
             all(sous_agents.declenche_le_bac({"outil": "enregistre:x", "niveau": n})
                 for n in ("prudent", "confiance", "autonome")))
    verifier("un pont inconnu reste refusé",
             sous_agents.lancable({"outil": "acp:brume"})[0] is False)


class FauxFournisseur:
    """Demande les appels donnés, un par tour, puis répond « fini »."""

    def __init__(self, appels):
        self.appels = list(appels)
        self.annule = False

    def repondre(self, prompt, instruction, historique=None, outils=None, suite=None):
        faits = len([m for m in (suite or []) if m.get("role") == "tool"])
        if faits < len(self.appels):
            nom, valeurs = self.appels[faits]
            yield Morceau(type="appel", texte="", donnees={"appels": [
                {"id": f"x{faits}", "nom": nom, "arguments": json.dumps(valeurs)}]})
        else:
            yield Morceau(type="reponse", texte="fini")

    def annuler(self):
        self.annule = True


def enveloppe():
    """L'enveloppe du harnais, sans serveur : le suivi dit chaque appel, le
    juge tranche tout, et l'arrêt coupe."""
    coffre = tempfile.mkdtemp(prefix="obsia-enveloppe-")
    with open(os.path.join(coffre, "note.md"), "w", encoding="utf-8") as f:
        f.write("contenu\n")
    vus = []

    def juge(demande):
        vus.append(demande["toolCall"]["kind"])
        return demande["toolCall"]["kind"] == "read"

    fournisseur = FauxFournisseur([("lire", {"chemin": "note.md"}),
                                   ("ecrire", {"chemin": "cree.md", "contenu": "x"}),
                                   ("terminal", {"commande": "true"})])
    sous = harnais.SousAgentDirect(fournisseur, juge, coffre,
                                   harnais.ContexteTerminal(dossier=coffre), agent="visionnaire")
    morceaux = list(sous.repondre("systeme", "tâche"))
    suivi = [m.donnees for m in morceaux if m.type == "outil"]
    verifier("enveloppe : le juge voit la lecture, l'écriture et la commande",
             vus == ["read", "edit", "execute"], vus)
    verifier("enveloppe : le suivi dit chaque appel, sa cible et le refus",
             [(e["title"], e.get("chemin")) for e in suivi]
             == [("lire", "note.md"), ("ecrire (refusé)", "cree.md"), ("terminal (refusé)", "true")],
             json.dumps(suivi, ensure_ascii=False))
    verifier("enveloppe : rien n'est écrit sans le juge",
             not os.path.exists(os.path.join(coffre, "cree.md")))
    verifier("enveloppe : la réponse finale sort",
             "".join(m.texte for m in morceaux if m.type == "reponse") == "fini")

    vus.clear()
    # Le plafond de 25 ne se mesure que sur des appels *différents* : des appels
    # identiques sont coupés plus tôt par la garde-boucle (répétition). On varie
    # donc le chemin à chaque lecture pour atteindre le plafond sans boucle.
    fournisseur = FauxFournisseur([("lire", {"chemin": f"note-{i}.md"}) for i in range(30)])
    sous = harnais.SousAgentDirect(fournisseur, lambda d: True, coffre,
                                   harnais.ContexteTerminal(dossier=coffre))
    morceaux = list(sous.repondre("systeme", "tâche"))
    suivi = [m.donnees for m in morceaux if m.type == "outil"]
    verifier("enveloppe : plafond de 25 appels, dit dans le suivi",
             len(suivi) == 26 and suivi[-1]["title"].startswith("plafond de 25"), len(suivi))

    fournisseur = FauxFournisseur([("lire", {"chemin": "note.md"})] * 30)
    accordes = []
    sous = harnais.SousAgentDirect(fournisseur, lambda d: accordes.append(d) or True, coffre,
                                   harnais.ContexteTerminal(dossier=coffre))
    flux = sous.repondre("systeme", "tâche")
    next(m for m in flux if m.type == "outil")
    sous.fermer()
    reste = list(flux)
    verifier("enveloppe : fermer() coupe le sous-agent et annule le modèle",
             fournisseur.annule and len(accordes) == 1 and not reste, f"{len(accordes)} {reste}")


def pipeline():
    racine = tempfile.mkdtemp(prefix="obsia-sous-agent-direct-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "OBSIA", "scripts"),
              os.path.join(coffre, "OBSIA", "IA", "system"),
              os.path.join(coffre, "EN-VRAC"), os.path.join(coffre, "PROJETS", "demo")):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "PROJETS", "demo", "demo — résumé.md"), "w", encoding="utf-8") as f:
        f.write("Le fruit du jour est la banane.\n")
    with open(os.path.join(coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md"), "w",
              encoding="utf-8") as f:
        f.write("noyau de test\n")
    with open(os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py"), "w",
              encoding="utf-8") as f:
        f.write("print('CONTRAT-POCHE-77')\n")
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: assistant\ndescription: assistant\nread_only: false\n"
                f"mcp:\n  - {OUTIL}\n  - {OUTIL_TEST}\n---\n\nFICHE-ASSISTANT.\n")
    with open(os.path.join(agents, "visionnaire.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: visionnaire\ndescription: visionnaire\nread_only: false\nmcp: []\n"
                "---\n\nFICHE-VISIONNAIRE.\n")
    with open(os.path.join(agents, "contradicteur.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: contradicteur\ndescription: relit\nread_only: true\nmcp: []\n---\n\nFICHE-LECTEUR.\n")
    with open(os.path.join(fiches, f"{OUTIL}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {OUTIL}\ndescription: sous-agent\n"
                f"transport: http\npermission: elevated\n---\n")
    with open(os.path.join(fiches, f"{OUTIL_TEST}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {OUTIL_TEST}\ndescription: témoin\n"
                f"transport: http\npermission: standard\n---\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            OUTIL_TEST: {"type": "http", "url": "http://127.0.0.1:9/mcp"},
            OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                    "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}},
        }}, f)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nsys.path.insert(0, {ICI!r})\n"
                "import fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    modele = HTTPServer(("127.0.0.1", 0), FauxModele)
    threading.Thread(target=modele.serve_forever, daemon=True).start()
    with open(os.path.join(donnees, "fournisseurs.json"), "w", encoding="utf-8") as f:
        json.dump({"fournisseurs": [{"id": "loc", "nom": "local",
                                     "adresse": f"http://127.0.0.1:{modele.server_address[1]}/v1"}]}, f)
    os.chmod(os.path.join(donnees, "fournisseurs.json"), 0o600)
    # Relecture #286 : ce qu'aucun sous-agent direct ne doit lire, quel que
    # soit son niveau — le dossier de données, une clé hors coffre, et la même
    # clé derrière un lien posé dans le coffre.
    with open(os.path.join(donnees, "temoin-donnees.txt"), "w", encoding="utf-8") as f:
        f.write("DONNEES-SECRETES-33\n")
    os.makedirs(os.path.join(racine, ".ssh"))
    cle_ssh = os.path.join(racine, ".ssh", "id_test")
    with open(cle_ssh, "w", encoding="utf-8") as f:
        f.write("CLE-SECRETE-91\n")
    os.symlink(cle_ssh, os.path.join(coffre, "EN-VRAC", "lien-ssh"))
    # Un fichier ordinaire hors coffre : ni secret ni données, seule la borne
    # de lecture de la voie directe le refuse en Autonome.
    os.makedirs(os.path.join(racine, "ailleurs"))
    hors_coffre = os.path.join(racine, "ailleurs", "note.txt")
    with open(hors_coffre, "w", encoding="utf-8") as f:
        f.write("HORS-COFFRE-47\n")
    os.symlink(hors_coffre, os.path.join(coffre, "EN-VRAC", "lien-ailleurs"))
    attaques = (f"lire|../donnees/temoin-donnees.txt ;; lire|{cle_ssh} ;; "
                f"lire|EN-VRAC/lien-ssh ;; lire|../ailleurs/note.txt ;; lire|{hors_coffre} ;; "
                "lire|EN-VRAC/lien-ailleurs ;; inconnu|x ;; lire|PROJETS/demo/demo — résumé.md")

    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-sd", "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_WORKTREES": os.path.join(racine, "worktrees"),
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
    })
    from obsia_ui import config, server

    with contextlib.redirect_stderr(JOURNAL):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=jeton-sd", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def carte(t):
        return t.get("sous_agent") or {}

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

    def deleguer(version, plan, accorder=True):
        """Une conversation neuve : l'appelant propose, la carte est validée,
        chaque écriture ou commande en attente reçoit la réponse. Rend la
        carte finie."""
        _, s = appel("POST", "/sessions", {"version": v_app["id"]})
        os.environ["FAKE_ACP_APPEL"] = json.dumps(
            {"tache": f"PLAN {plan}", "chemins": [], "version": version}, ensure_ascii=False)
        for _ in range(200):
            if appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Délègue."})[0] != 409:
                break
            time.sleep(0.05)
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        appel("POST", f"/sessions/{s['id']}/sous-agent/{carte(t).get('id')}", {"decision": "valider"})
        vues = set()
        for _ in range(900):
            t = dernier_tour(s["id"])
            for e in carte(t).get("ecritures") or []:
                if e.get("etat") == "attente" and e.get("id") not in vues:
                    vues.add(e.get("id"))
                    appel("POST", f"/sessions/{s['id']}/sous-agent/{carte(t).get('id')}"
                                  f"/ecritures/{e.get('id')}", {"accorde": accorder})
            if carte(t).get("statut") in ("termine", "erreur", "expiree"):
                break
            time.sleep(0.05)
        os.environ.pop("FAKE_ACP_APPEL", None)
        return carte(t)

    try:
        _, v_app = appel("POST", "/versions", {"nom": "appelant", "agent": "assistant",
                                                "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL]})
        creees = {}
        for nom, niveau in (("direct-prudent", "prudent"), ("direct-confiance", "confiance"),
                            ("direct-autonome", "autonome"), ("direct-lecteur", "autonome")):
            st, creees[nom] = appel("POST", "/versions", {
                "nom": nom, "agent": "contradicteur" if nom == "direct-lecteur" else "visionnaire", "outil": "enregistre:loc", "modele": "m",
                "niveau": niveau, "catalogue": "sous-agent"})
            verifier(f"version {nom} créée au catalogue sous-agent", st == 201, f"{st} {creees[nom]}")
        _, corps = appel("GET", "/versions")
        par_nom = {v["nom"]: v for v in corps.get("versions", [])}
        verifier("GET /versions : la version directe est lançable et au bac",
                 par_nom.get("direct-confiance", {}).get("lancable") is True
                 and par_nom.get("direct-confiance", {}).get("au_bac") is True,
                 json.dumps(par_nom.get("direct-confiance", {}), ensure_ascii=False)[:300])

        note = "PROJETS/demo/demo — résumé.md"
        # ================================================ prudent
        temoin = os.path.join(coffre, "EN-VRAC", "direct-prudent", "temoin.md")
        c = deleguer("direct-prudent",
                     f"lire|{note} ;; ecrire|EN-VRAC/direct-prudent/temoin.md ;; terminal|touch x")
        rendu = c.get("compte_rendu", "")
        verifier("prudent : le sous-agent finit", c.get("statut") == "termine", json.dumps(c)[:400])
        verifier("prudent : la lecture du coffre revient au modèle", "banane" in rendu, rendu[:300])
        verifier("prudent : l'écriture est refusée, le fichier n'existe pas",
                 "Refusé : l'écriture" in rendu and not os.path.exists(temoin), rendu[:400])
        verifier("prudent : le terminal est refusé", "Refusé : la commande" in rendu, rendu[:400])
        verifier("prudent : aucune carte d'écriture ni de commande posée",
                 not c.get("ecritures"), json.dumps(c.get("ecritures"))[:300])
        c = deleguer("direct-prudent", attaques)
        rendu = c.get("compte_rendu", "")
        verifier("prudent : ni `..`, ni chemin absolu, ni lien hors coffre, ni outil inconnu",
                 c.get("statut") == "termine" and "banane" in rendu
                 and "SECRETES-33" not in rendu and "SECRETE-91" not in rendu
                 and "HORS-COFFRE-47" not in rendu, rendu[:500])
        # ================================================ confiance
        dedans = os.path.join(coffre, "EN-VRAC", "direct-confiance", "temoin.md")
        ailleurs = os.path.join(racine, "worktrees", "visionnaire-essai", "ailleurs.md")
        os.makedirs(os.path.dirname(ailleurs))
        CORPS.clear()
        c = deleguer("direct-confiance",
                     f"ecrire|EN-VRAC/direct-confiance/temoin.md ;; ecrire|{ailleurs}"
                     " ;; terminal|touch y")
        rendu = c.get("compte_rendu", "")
        verifier("confiance : l'écriture dans EN-VRAC/ est refusée sans carte",
                 not os.path.exists(dedans) and not c.get("ecritures")
                 and rendu.count("Refusé : l'écriture") == 2,
                 f"{rendu[:300]} ; ecritures={json.dumps(c.get('ecritures'))[:300]}")
        verifier("confiance : dans un worktree, refusée aussi (il tourne au bac)",
                 not os.path.exists(ailleurs) and "Refusé : l'écriture" in rendu, rendu[:400])
        verifier("confiance : le terminal est refusé", "Refusé : la commande" in rendu, rendu[:400])
        systeme = next((m["content"] for m in (CORPS[0]["messages"] if CORPS else [])
                        if m.get("role") == "system"), "")
        verifier("confiance : le contrat de poche part dans le prompt système",
                 "CONTRAT-POCHE-77" in systeme and "FICHE-VISIONNAIRE" in systeme, systeme[:300])
        verifier("confiance : le modèle reçoit lire, écrire et terminal, aucun MCP",
                 sorted(o["function"]["name"] for o in (CORPS[0].get("tools") or []))
                 == ["ecrire", "lire", "terminal"] if CORPS else False)

        # ================================================ autonome : la lecture
        # Lire se fait dans le serveur, hors bac : même Autonome ne lit
        # qu'au coffre et aux worktrees. Version avec MCP et accès distant :
        # ni l'un ni l'autre ne passe au sous-agent.
        st, v_dang = appel("POST", "/versions", {
            "nom": "direct-large", "agent": "assistant", "outil": "enregistre:loc",
            "modele": "m", "niveau": "autonome",
            "catalogue": "sous-agent", "acces_distant": True})
        st_mcp, r_mcp = appel("POST", f"/versions/{v_dang.get('id')}/mcp", {"mcp": [OUTIL_TEST]})
        relue = {v["nom"]: v for v in appel("GET", "/versions")[1].get("versions", [])}
        verifier("autonome : version créée, avec un MCP",
                 st == 201 and relue.get("direct-large", {}).get("niveau") == "autonome"
                 and OUTIL_TEST in (relue.get("direct-large", {}).get("mcp") or []),
                 f"{st_mcp} {r_mcp}")
        CORPS.clear()
        c = deleguer("direct-large", attaques)
        rendu = c.get("compte_rendu", "")
        verifier("autonome : la lecture reste au coffre (données, clé, hors coffre, liens refusés)",
                 c.get("statut") == "termine" and "banane" in rendu
                 and "SECRETES-33" not in rendu and "SECRETE-91" not in rendu
                 and "HORS-COFFRE-47" not in rendu, rendu[:500])
        verifier("autonome : ni MCP ni outil distant transmis au modèle",
                 bool(CORPS) and all(
                     sorted(o["function"]["name"] for o in (corps.get("tools") or []))
                     == ["ecrire", "lire", "terminal"] for corps in CORPS if corps.get("tools")),
                 json.dumps([o["function"]["name"] for o in (CORPS[0].get("tools") or [])]
                            if CORPS else [])[:300])

        # ================================================ autonome
        if bac.disponible():
            hors = os.path.join(coffre, "EN-VRAC", "hors-commande.txt")
            c = deleguer("direct-autonome",
                         f"terminal|touch par-commande.txt && ls ;; terminal|touch {hors}")
            rendu = c.get("compte_rendu", "")
            verifier("autonome : une commande ordinaire n'affiche aucune carte",
                     not c.get("ecritures"), json.dumps(c.get("ecritures"), ensure_ascii=False)[:400])
            verifier("autonome : la commande tourne dans un dossier de travail inscriptible",
                     "par-commande.txt" in rendu, rendu[:400])
            verifier("autonome : une commande n'écrit pas dans EN-VRAC/, le bac refuse",
                     not os.path.exists(hors), rendu[:400])
            # O2, suite : le fichier qu'une commande vient d'écrire se relit par une
            # commande, comme la consigne le dit ; l'outil de lecture y reste fermé
            # (sous /run, la garde des secrets), un lien n'ouvre pas le reste.
            c = deleguer("direct-autonome",
                         f"terminal|pwd; echo RELU-$((50+8)) > relu.txt; ln -s {hors_coffre} lien ;; "
                         "terminal|cat relu.txt ;; "
                         "lire|{CHANTIER}/relu.txt ;; lire|{CHANTIER}/lien ;; "
                         "ecrire|{CHANTIER}/ajout.txt")
            rendu = c.get("compte_rendu", "")
            verifier("autonome : une commande relit le fichier que la précédente a écrit",
                     rendu.count("RELU-58") == 1 and sous_agents.CONSIGNE_BAC.count("`cat`") == 1, rendu[:600])
            verifier("autonome : l'outil de lecture ne sort ni du dossier de travail, ni par un lien",
                     "HORS-COFFRE-47" not in rendu and rendu.count("Refusé : la lecture") == 2, rendu[:600])
            verifier("autonome : écrire dans le dossier de travail reste refusé",
                     "Refusé : l'écriture" in rendu, rendu[:600])
            # La même liste que la conversation (P3) : une carte par action importante,
            # une seule carte d'accès par machine, valable pour ce lancement.
            plan = ("terminal|ssh pve uptime ;; terminal|ssh pve df -h ;; terminal|rm -rf /srv/donnees"
                    " ;; terminal|ssh pve reboot")
            c = deleguer("direct-autonome", plan)
            cartes = [e for e in c.get("ecritures") or [] if e.get("genre") == "commande"]
            verifier("autonome : trois cartes sur quatre commandes, la seconde lecture passe",
                     [e.get("chemin") for e in cartes] == ["ssh pve uptime", "rm -rf /srv/donnees", "ssh pve reboot"],
                     json.dumps(cartes, ensure_ascii=False)[:600])
            verifier("autonome : chaque carte dit pourquoi",
                     len(cartes) == 3 and "première consultation" in cartes[0]["motif"] and "supprime" in cartes[1]["motif"]
                     and "pve" in cartes[2]["motif"], [e.get("motif") for e in cartes])
            verifier("autonome : l'explication de l'agent arrive jusqu'à la carte",
                     [e.get("explication") for e in cartes] == ["Consulter la machine", "", "Consulter la machine"], cartes)
            verifier("autonome : une action importante dit sa conséquence",
                     len(cartes) == 3 and bool(cartes[1]["consequences"]) and bool(cartes[2]["consequences"]), cartes)
            c = deleguer("direct-autonome", plan, accorder=False)
            verifier("autonome : un accès refusé se redemande, et rien ne se lance",
                     len(c.get("ecritures") or []) == 4 and c.get("compte_rendu", "").count("Refusé : la commande") == 4,
                     json.dumps(c, ensure_ascii=False)[:600])
            c = deleguer("direct-autonome", "terminal|ssh pve uptime")
            verifier("autonome : un autre lancement redemande l'accès", len(c.get("ecritures") or []) == 1)
            c = deleguer("direct-lecteur", "terminal|ls")
            verifier("agent en lecture seule, même Autonome : sa commande a une carte qui le dit",
                     ["lecture seule" in e.get("motif", "") for e in c.get("ecritures") or []] == [True],
                     json.dumps(c.get("ecritures"), ensure_ascii=False)[:400])
        else:
            verifier("bwrap absent : l'épreuve des commandes est sautée", True)

        # ================================================ accès par dossier
        demo = os.path.join(coffre, "PROJETS", "demo")
        with open(os.path.join(donnees, "acces.json"), "w", encoding="utf-8") as f:
            json.dump({"regles": {"PROJETS/demo": {"defaut": "cache", "obsia-admin": "ecrit",
                                                   "inode": os.stat(demo).st_ino}}}, f)
        plan = f"lire|{note}" + (f" ;; terminal|cat {demo}/*" if bac.disponible() else "")
        c = deleguer("direct-autonome", plan)
        verifier("une note réservée ne se lit pas en sous-agent, ni par le terminal",
                 c.get("statut") == "termine" and "banane" not in c.get("compte_rendu", "")
                 and "réservé" in c.get("compte_rendu", ""), c.get("compte_rendu", "")[:400])
        os.unlink(os.path.join(donnees, "acces.json"))

        # ================================================ plafond
        # Comme le plafond de 25 ne s'atteint que sur des appels différents
        # (la garde-boucle coupe les répétitions), on demande 30 lectures
        # distinctes plutôt que la boucle « lire|{note} » × 40.
        c = deleguer("direct-prudent", " ;; ".join(f"lire|{note}-{i}" for i in range(30)))
        verifier("le plafond de 25 appels arrête le sous-agent",
                 c.get("statut") == "termine"
                 and "Plafond de 25 appels atteint. Appels faits (25)" in c.get("compte_rendu", ""),
                 c.get("compte_rendu", "")[:300])
    finally:
        srv.shutdown()
        srv.server_close()
        modele.shutdown()


def main():
    unitaire()
    enveloppe()
    pipeline()
    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s)")
        print(JOURNAL.getvalue()[-3000:])
        return 1
    print("\nTout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
