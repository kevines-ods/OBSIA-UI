"""Phase 22, tranche B1 — proposer, valider, lancer en lecture, rendre.

Sur un faux pont `opencode` qui appelle l'outil MCP de l'interface **par HTTP**
(comme opencode le fait par `execute`, mesuré en B0) et qui joue aussi le
sous-agent, cette suite prouve les critères de la tranche (docs/PLAN.md) :

  1. l'outil part dans `session/new` d'une version qui le coche, à l'adresse de
     l'interface ; un fil sans version n'en a aucun ;
  2. l'appel affiche une carte (tâche, chemins, version et ses MCP, droit
     d'écrire) ; la version se change à la validation ;
  3. refuser ne lance rien et répond « refusé par l'utilisateur » ;
  4. le sous-agent part d'un contexte minimal, hors du coffre ;
  5. la barrière d'écriture est posée, et une demande d'écrire est refusée ;
  6. le compte rendu revient ; Arrêter et le délai répondent toujours ;
  7. un redémarrage dit le sous-agent interrompu ;
  8. une version dont l'agent ne déclare pas l'outil ne peut pas le cocher ;
  9. une seconde proposition attend la fin de la première.

Usage : python3 tests/test_phase22_b1.py
"""

import contextlib
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def vivant(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return f.read().split()[2] != "Z"
    except OSError:
        return False


def main():
    racine = tempfile.mkdtemp(prefix="obsia-22b1-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    journal = os.path.join(racine, "journal.jsonl")
    temoin = os.path.join(coffre, "notes", "temoin.md")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "notes")):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "CLAUDE.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-DU-COFFRE-55\n")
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
        "OBSIA_UI_TOKEN": "jeton-b1", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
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
        conn.request(methode, f"{chemin}?token=jeton-b1", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier_tour(sid):
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        return tours[-1] if tours else {}

    def attendre(sid, condition, essais=300):
        for _ in range(essais):
            t = dernier_tour(sid)
            if condition(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def lancer_tour(sid, texte="Fais appel à un sous-agent."):
        st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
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

    def poser_appel(arguments):
        os.environ["FAKE_ACP_APPEL"] = json.dumps(arguments, ensure_ascii=False)

    try:
        demarrer()
        _, v_app = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        st_mcp, _ = appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL, "alpha"]})
        _, v_sous = appel("POST", "/versions", {"nom": "lecteur", "agent": "visionnaire", "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_sous['id']}/mcp", {"mcp": ["alpha"]})
        _, v_sous2 = appel("POST", "/versions", {"nom": "lecteur bis", "agent": "visionnaire", "outil": "acp:opencode", "modele": ""})
        _, s = appel("POST", "/sessions", {"version": v_app["id"]})
        poser_appel({"tache": "Résume la note a.", "chemins": ["notes/a.md"], "version": "lecteur"})

        # -- 1 et 2. l'outil part, la carte s'affiche --------------------------
        vider()
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        recus = [j for j in lus(journal) if "mcpServers" in j]
        entree = next((m for m in (recus[0]["mcpServers"] if recus else []) if m.get("name") == OUTIL), {})
        verifier("cocher l'outil sur la version est accepté", st_mcp == 200, f"{st_mcp}")
        verifier("l'outil part dans session/new, à l'adresse de l'interface",
                 entree.get("type") == "http" and f"127.0.0.1:{etat['port']}/" in entree.get("url", ""), f"{entree}")
        verifier("avec le jeton de l'interface, jamais le placeholder",
                 {"name": "Authorization", "value": "Bearer jeton-b1"} in entree.get("headers", []), f"{entree}")
        c = carte(t)
        verifier("l'appel affiche une carte : tâche, chemins, version proposée",
                 c.get("tache") == "Résume la note a." and c.get("chemins") == ["notes/a.md"]
                 and c.get("version_id") == v_sous["id"], f"{c}")
        proposee = next((v for v in c.get("versions", []) if v.get("id") == v_sous["id"]), {})
        verifier("la carte montre les MCP de la version et son droit d'écrire",
                 proposee.get("mcp") == ["alpha"] and proposee.get("ecrire") is False, f"{proposee}")

        # -- 3. refuser n'envoie rien ----------------------------------------
        pids_avant = {e["pid"] for e in lus(evenements)}
        st_ref, _ = decider(s["id"], t, {"decision": "refuser"})
        t = attendre(s["id"], lambda t: t.get("termine"))
        verifier("refuser : l'agent reçoit « refusé par l'utilisateur »",
                 st_ref == 200 and "refusé par l'utilisateur" in (t.get("reponse") or ""), f"{st_ref} {t.get('reponse')!r} {t.get('erreur')!r}")
        verifier("refuser ne lance aucun processus", {e["pid"] for e in lus(evenements)} == pids_avant,
                 f"{pids_avant} {lus(evenements)}")
        verifier("la carte dit le refus", carte(t).get("statut") == "refusee", f"{carte(t)}")

        # -- 4, 5 et 6. valider, contexte minimal, barrière, compte rendu -----
        vider()
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        st_val, _ = decider(s["id"], t, {"decision": "valider", "version": v_sous2["id"]})
        t = attendre(s["id"], lambda t: t.get("termine"), essais=400)
        os.environ.pop("FAKE_ACP_SOUS_ECRIT")
        sous = [j for j in lus(journal) if "mcpServers" in j and j.get("_cwd") != coffre]
        verifier("valider lance le sous-agent", st_val == 200 and len(sous) == 1, f"{st_val} {lus(journal)}")
        j_sous = sous[0] if sous else {}
        verifier("la version changée sur la carte est celle lancée",
                 carte(t).get("version_id") == v_sous2["id"], f"{carte(t)}")
        verifier("le sous-agent travaille hors du coffre : ni contrat ni index ne remontent",
                 j_sous.get("_cwd") and not os.path.realpath(j_sous["_cwd"]).startswith(os.path.realpath(coffre))
                 and not os.path.exists(os.path.join(j_sous["_cwd"], "CLAUDE.md")), f"{j_sous.get('_cwd')}")
        verifier("le sous-agent ne reçoit pas l'outil de proposition (pas de chaîne)",
                 not any(m.get("name") == OUTIL for m in j_sous.get("mcpServers", [])), f"{j_sous.get('mcpServers')}")
        prompts = [e for e in lus(evenements) if e["nature"] == "session/prompt"]
        p_sous = next((e["texte"] for e in prompts if "FICHE-VISIONNAIRE-42" in e["texte"]), "")
        verifier("il reçoit la fiche de l'agent de sa version, la tâche et le chemin absolu",
                 "Résume la note a." in p_sous and os.path.join(coffre, "notes", "a.md") in p_sous, f"{prompts}")
        verifier("il ne reçoit pas le contrat", p_sous and "CONTRAT-DU-COFFRE-55" not in p_sous)
        config_oc = json.loads(j_sous.get("_env_opencode") or "{}")
        verifier("la barrière write, edit, shell à deny est posée",
                 all((config_oc.get("permission") or {}).get(o) == "deny" for o in ("write", "edit", "shell")), f"{config_oc}")
        verifier("sa demande d'écrire est refusée : le témoin n'existe pas", not os.path.exists(temoin))
        verifier("le compte rendu revient à l'agent appelant comme réponse de l'outil",
                 "[outil : Bonjour, c'est le faux agent." in (t.get("reponse") or ""), f"{t.get('reponse')!r} {t.get('erreur')!r}")
        verifier("la carte se termine sur le compte rendu",
                 carte(t).get("statut") == "termine" and "faux agent" in (carte(t).get("compte_rendu") or ""), f"{carte(t)}")

        # -- 6 bis. Arrêter -----------------------------------------------------
        vider()
        os.environ["FAKE_ACP_LENT"] = "20"
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s["id"], t, {"decision": "valider"})
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "en_cours")
        time.sleep(1.0)
        pid_sous = next((j["_pid"] for j in lus(journal) if j.get("_cwd") and j["_cwd"] != coffre), 0)
        st_arr, _ = appel("POST", f"/sessions/{s['id']}/sous-agent/{carte(t).get('id')}/arret", {})
        t = attendre(s["id"], lambda t: t.get("termine"))
        verifier("Arrêter répond « arrêté par l'utilisateur » à l'appel",
                 st_arr == 200 and "arrêté par l'utilisateur" in (t.get("reponse") or ""), f"{st_arr} {t.get('reponse')!r}")
        time.sleep(0.3)
        verifier("et le sous-agent est coupé", pid_sous and not vivant(pid_sous), f"{pid_sous}")

        # -- 6 ter. le délai ------------------------------------------------------
        vider()
        os.environ["OBSIA_UI_DELAI_SOUS_AGENT"] = "2"
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s["id"], t, {"decision": "valider"})
        t = attendre(s["id"], lambda t: t.get("termine"), essais=300)
        pid_sous = next((j["_pid"] for j in lus(journal) if j.get("_cwd") and j["_cwd"] != coffre), 0)
        verifier("un sous-agent trop long répond « délai dépassé »",
                 "délai dépassé" in (t.get("reponse") or ""), f"{t.get('reponse')!r} {t.get('erreur')!r}")
        time.sleep(0.3)
        verifier("et il est coupé", pid_sous and not vivant(pid_sous), f"{pid_sous}")
        os.environ.pop("OBSIA_UI_DELAI_SOUS_AGENT")

        # -- 9. une seconde proposition attend ---------------------------------
        os.environ["FAKE_ACP_LENT"] = "3"
        _, s_b = appel("POST", "/sessions", {"version": v_app["id"]})
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s["id"], t, {"decision": "valider"})
        attendre(s["id"], lambda t: carte(t).get("statut") == "en_cours")
        lancer_tour(s_b["id"])
        t_b = attendre(s_b["id"], lambda t: carte(t).get("statut") in ("en_file", "proposee"))
        verifier("une seconde proposition attend la fin du premier", carte(t_b).get("statut") == "en_file", f"{carte(t_b)}")
        t_b = attendre(s_b["id"], lambda t: carte(t).get("statut") == "proposee", essais=200)
        verifier("puis se montre quand il a fini",
                 carte(t_b).get("statut") == "proposee" and dernier_tour(s["id"]).get("termine"), f"{carte(t_b)}")
        decider(s_b["id"], t_b, {"decision": "refuser"})
        attendre(s_b["id"], lambda t: t.get("termine"))
        os.environ.pop("FAKE_ACP_LENT")

        # -- R2 (relecture #82) : une seconde proposition dans le même tour --
        os.environ["FAKE_ACP_LENT"] = "3"
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        id_premiere = carte(t).get("id")
        # La clé est stable pour la vie de la session (`pupitre.cle_de` la met en
        # cache) : celle captée au tout premier appel de `s` reste la bonne,
        # même si la connexion ACP est gardée d'un tour à l'autre (phase 23) et
        # qu'aucun nouveau `session/new` ne réapparaît dans le journal ici.
        cle = entree.get("url", "").rsplit("/mcp-interface/", 1)[-1]
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=10)
        corps_double = json.dumps({"id": 99, "method": "tools/call",
                                    "params": {"name": "proposer_sous_agent", "arguments": {"tache": "Autre."}}}).encode()
        conn.request("POST", f"/mcp-interface/{cle}?token=jeton-b1",
                     body=corps_double, headers={"Content-Type": "application/json", "Authorization": "Bearer jeton-b1"})
        r2 = conn.getresponse(); rep2 = json.loads(r2.read()); conn.close()
        texte2 = (rep2.get("result") or {}).get("content", [{}])[0].get("text", "")
        verifier("une seconde proposition dans le même tour est refusée",
                 "déjà en cours" in texte2, f"{rep2}")
        verifier("la première carte n'a pas été effacée par la seconde",
                 carte(dernier_tour(s["id"])).get("id") == id_premiere, f"{carte(dernier_tour(s['id']))}")
        decider(s["id"], dernier_tour(s["id"]), {"decision": "refuser"})
        attendre(s["id"], lambda t: t.get("termine"))
        os.environ.pop("FAKE_ACP_LENT")

        # -- R3 (relecture #82) : une version qui coche un MCP d'écriture ----
        with open(os.path.join(fiches, "beta-ecrivain.md"), "w", encoding="utf-8") as f:
            f.write("---\nkind: mcp\nname: beta-ecrivain\ndescription: écrit\ntransport: stdio\npermission: elevated\n---\n")
        with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {
                OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                        "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}},
                "alpha": {"type": "stdio", "command": "python3", "args": []},
                "beta-ecrivain": {"type": "stdio", "command": "python3", "args": []}}}, f)
        with open(os.path.join(agents, "visionnaire.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: visionnaire\ndescription: visionnaire\nread_only: false\nmcp:\n  - alpha\n  - beta-ecrivain\n---\n\nFICHE-VISIONNAIRE-42.\n")
        _, v_ecrit = appel("POST", "/versions", {"nom": "rédacteur", "agent": "visionnaire", "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_ecrit['id']}/mcp", {"mcp": ["beta-ecrivain"]})
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        v_rendue = next((v for v in carte(t).get("versions", []) if v.get("id") == v_ecrit["id"]), {})
        verifier("une version qui coche un MCP `permission: elevated` est dite « écrire »",
                 v_rendue.get("ecrire") is True, f"{v_rendue}")
        decider(s["id"], t, {"decision": "refuser"})
        attendre(s["id"], lambda t: t.get("termine"))

        # -- 7. un redémarrage pendant un sous-agent ---------------------------
        os.environ["FAKE_ACP_LENT"] = "20"
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s["id"], t, {"decision": "valider"})
        attendre(s["id"], lambda t: carte(t).get("statut") == "en_cours")
        time.sleep(0.5)
        arreter()
        os.environ.pop("FAKE_ACP_LENT")
        demarrer()
        t = dernier_tour(s["id"])
        verifier("après un redémarrage, le sous-agent est dit interrompu, jamais en cours",
                 carte(t).get("statut") == "interrompu" and "redémarrage" in (carte(t).get("compte_rendu") or ""), f"{carte(t)}")

        # -- 8. sans version, ou sans déclaration --------------------------------
        vider()
        os.environ.pop("FAKE_ACP_APPEL")
        _, s_nue = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        lancer_tour(s_nue["id"], "Bonjour.")
        attendre(s_nue["id"], lambda t: t.get("termine"))
        j_nue = [j for j in lus(journal) if "mcpServers" in j]
        verifier("un fil sans version n'a aucun MCP, donc pas l'outil",
                 j_nue and j_nue[0]["mcpServers"] == [], f"{j_nue}")
        st_refus, _ = appel("POST", f"/versions/{v_sous['id']}/mcp", {"mcp": [OUTIL]})
        verifier("une version dont l'agent ne déclare pas l'outil ne peut pas le cocher", st_refus == 400, f"{st_refus}")

        # -- R1 (relecture #82) : Arrêter avant que le pont n'ait démarré ----
        # `fermer()` ne faisait rien tant que `_cnx` n'existait pas, c'est-à-
        # dire pendant tout le lancement et la poignée de main — la fenêtre
        # que la relecture décrivait comme « Arrêter silencieusement perdu ».
        from obsia_ui.providers.acp import AcpProvider
        from obsia_ui.providers.base import FournisseurInjoignable
        p = AcpProvider("opencode", dossier_travail=tempfile.mkdtemp(dir=racine))
        p.fermer()  # l'arrêt arrive avant tout lancement, comme un clic très tôt
        leve = False
        try:
            list(p.repondre("Tu es un test.", "vas-y"))
        except FournisseurInjoignable:
            leve = True
        verifier("fermer() avant le lancement empêche Popen de partir",
                 leve and p._cnx is None, f"leve={leve} cnx={p._cnx}")
    finally:
        with contextlib.suppress(Exception):
            arreter()
        shutil.rmtree(racine, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Phase 22, tranche B1 : tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
