"""Phase 23 — une session d'agent par conversation (correction).

Mesuré le 2026-10-23 : chaque tour ACP relançait l'agent sur une session
neuve — le modèle ne voyait rien du tour précédent, et chaque message
repayait tout le bloc fixe du harness. Ce que cette suite prouve, sur un faux
pont qui consigne ses `initialize`, `session/new` et `session/prompt` avec son
pid, et qui compte ses tours dans sa réponse :

  1. Deux tours d'une conversation : **un seul** processus, **une seule**
     poignée de main ; le second tour répond « [tour 2] » ; la fiche de
     l'agent ne part qu'au premier.
  2. Changer les MCP de la version entre deux tours relance la session au
     tour suivant, et le fil le dit.
  3. Un pont tué (`kill -9`) entre deux tours : le tour suivant repart d'une
     session neuve, sans erreur, et le dit.
  4. Un pont inactif au-delà du délai est arrêté ; le tour suivant repart
     d'une session neuve et le dit.
  5. Un message envoyé pendant qu'un tour tourne est refusé (409) : jamais
     deux processus pour une conversation.
  6. Supprimer la conversation, arrêter l'interface : aucun pont ne survit.
  7. Deux conversations ont chacune leur pont.

Usage : python3 tests/test_session_par_conversation.py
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

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()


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
    racine = tempfile.mkdtemp(prefix="obsia-23-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, donnees, binaires):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: false\nmcp:\n  - alpha\n---\n\nFICHE-DE-L-AGENT-77.\n")
    with open(os.path.join(fiches, "alpha.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: mcp\nname: alpha\ndescription: alpha\ntransport: stdio\npermission: normal\n---\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {"alpha": {"type": "stdio", "command": "python3", "args": []}}}, f)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
        "OBSIA_UI_INACTIVITE_ACP": "3",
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
        conn.request(methode, f"{chemin}?token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def attendre_fin(sid, avant):
        for _ in range(400):
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            if len(tours) > avant and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    def tour(sid, texte="Bonjour."):
        avant = len(appel("GET", f"/sessions/{sid}")[1].get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        return attendre_fin(sid, avant)

    def lus():
        try:
            with open(evenements, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    def vider():
        with contextlib.suppress(FileNotFoundError):
            os.unlink(evenements)

    def pids():
        return sorted({e["pid"] for e in lus()})

    def texte_tour(t):
        return ((t.get("reponse") or "") + " " + " ".join(t.get("avis") or [])).lower()

    try:
        demarrer()
        _, v = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        _, s = appel("POST", "/sessions", {"version": v["id"]})

        # -- 1. deux tours, une session --------------------------------------
        vider()
        t1 = tour(s["id"], "Premier message.")
        t2 = tour(s["id"], "Second message.")
        ev = lus()
        natures = [e["nature"] for e in ev]
        verifier("deux tours, un seul processus", len(pids()) == 1, f"{pids()}")
        verifier("une seule poignée de main : un initialize et un session/new",
                 natures.count("initialize") == 1 and natures.count("session/new") == 1, f"{natures}")
        verifier("le second tour répond dans la même session (« [tour 2] »)",
                 "[tour 2]" in (t2.get("reponse") or ""), f"{t2.get('reponse')!r} {t2.get('erreur')!r}")
        prompts = [e["texte"] for e in ev if e["nature"] == "session/prompt"]
        verifier("la fiche de l'agent ne part qu'au premier tour",
                 len(prompts) == 2 and "FICHE-DE-L-AGENT-77" in prompts[0] and "FICHE-DE-L-AGENT-77" not in prompts[1],
                 f"{prompts}")
        pid_1 = pids()[0] if pids() else 0
        verifier("le pont reste vivant entre deux tours", vivant(pid_1))

        # -- 2. un réglage change : session relancée, et dit ------------------
        appel("POST", f"/versions/{v['id']}/mcp", {"mcp": ["alpha"]})
        vider()
        t3 = tour(s["id"], "Après le réglage.")
        verifier("changer les MCP relance la session au tour suivant",
                 [e["nature"] for e in lus()].count("session/new") == 1 and not vivant(pid_1), f"{lus()}")
        verifier("et le fil le dit", "session neuve" in texte_tour(t3), f"{texte_tour(t3)!r}")
        pid_2 = pids()[0] if pids() else 0

        # -- 3. un pont tué ---------------------------------------------------
        with contextlib.suppress(OSError):
            os.kill(pid_2, 9)
        time.sleep(0.3)
        vider()
        t4 = tour(s["id"], "Après la mort du pont.")
        verifier("un pont tué : le tour suivant repart d'une session neuve, sans erreur",
                 t4.get("termine") and not t4.get("erreur") and "[tour 1]" in (t4.get("reponse") or ""),
                 f"{t4.get('erreur')!r} {t4.get('reponse')!r}")
        verifier("et le fil le dit", "session neuve" in texte_tour(t4), f"{texte_tour(t4)!r}")

        # -- 4. inactivité -----------------------------------------------------
        pid_3 = pids()[0] if pids() else 0
        time.sleep(4.5)
        verifier("un pont inactif au-delà du délai est arrêté", pid_3 and not vivant(pid_3))
        vider()
        t5 = tour(s["id"], "Après l'inactivité.")
        verifier("le tour suivant repart d'une session neuve et le dit",
                 "[tour 1]" in (t5.get("reponse") or "") and "session neuve" in texte_tour(t5), f"{texte_tour(t5)!r}")

        # -- 7. deux conversations, deux ponts --------------------------------
        vider()
        tour(s["id"], "Réveil de la première.")
        pid_s1 = pids()[0] if pids() else 0
        _, s2 = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        vider()
        tour(s2["id"], "Un tour sans version.")
        pid_s2 = pids()[0] if pids() else 0
        verifier("deux conversations, deux ponts distincts, tous deux vivants",
                 pid_s1 and pid_s2 and pid_s1 != pid_s2 and vivant(pid_s1) and vivant(pid_s2), f"{pid_s1} {pid_s2}")

        # -- 8. une permission en attente au redémarrage ----------------------
        _, s3 = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        os.environ["FAKE_ACP_PANNE"] = "permission"
        avant = len(appel("GET", f"/sessions/{s3['id']}")[1].get("tours", []))
        appel("POST", f"/sessions/{s3['id']}/tours", {"instruction": "Écris quelque chose."})
        time.sleep(1.5)
        os.environ.pop("FAKE_ACP_PANNE")
        en_attente = appel("GET", f"/sessions/{s3['id']}")[1].get("tours", [])
        verifier("le tour attend bien une permission avant le redémarrage",
                 len(en_attente) > avant and not en_attente[-1].get("termine"), f"{en_attente[-1:]}")
        # -- 5. un tour à la fois : celui-ci attend une permission, il tourne encore
        st2, r2 = appel("POST", f"/sessions/{s3['id']}/tours", {"instruction": "Deux, trop tôt."})
        verifier("un message envoyé pendant un tour est refusé (409), en le disant",
                 st2 == 409 and r2.get("erreur"), f"{st2} {r2}")
        arreter()
        demarrer()
        relu = appel("GET", f"/sessions/{s3['id']}")[1].get("tours", [])
        verifier("après le redémarrage, le tour est dit interrompu, sa demande abandonnée",
                 relu and relu[-1].get("termine") and "interrompu" in (relu[-1].get("erreur") or "").lower(), f"{relu[-1:]}")
        vider()
        t6 = tour(s3["id"], "Et maintenant ?")
        verifier("la conversation n'est pas bloquée : le tour suivant part, rien n'est rejoué",
                 t6.get("termine") and not t6.get("erreur")
                 and not any("Écris quelque chose" in e["texte"] for e in lus() if e["nature"] == "session/prompt"),
                 f"{t6.get('erreur')!r}")
        verifier("et il dit la session neuve (redémarrage)", "redémarré" in texte_tour(t6), f"{texte_tour(t6)!r}")

        # -- 6. aucun pont ne survit -------------------------------------------
        appel("POST", f"/sessions/{s2['id']}/suppression", {})
        time.sleep(0.5)
        verifier("supprimer la conversation arrête son pont", pid_s2 and not vivant(pid_s2))
        vider()
        tour(s["id"], "Encore un.")
        pid_4 = pids()[0] if pids() else 0
        arreter()
        time.sleep(0.5)
        verifier("arrêter l'interface arrête les ponts", pid_4 and not vivant(pid_4))
    finally:
        with contextlib.suppress(Exception):
            arreter()
        shutil.rmtree(racine, ignore_errors=True)

    # -- 9. unitaires : jeton de prise et refus atomique (relecture de la PR #81)
    from obsia_ui import reserve_acp
    from obsia_ui.session import FilOccupe, MagasinDeSessions

    class Faux:
        persistante = False
        vivant = True

        def fermer(self):
            self.vivant = False

    r = reserve_acp.Reserve(inactivite=3600)
    _, _, jeton_ancien = r.prendre("s", "sig-1", Faux, False)
    r.rendre("s", jeton_ancien)
    _, _, jeton_neuf = r.prendre("s", "sig-1", Faux, True)
    r.rendre("s", jeton_ancien)  # un tour ancien qui finit tard
    verifier("un jeton périmé ne libère pas l'entrée d'un tour en cours",
             r._entrees["s"]["occupee"] is True)
    r.rendre("s", jeton_neuf)
    verifier("le bon jeton la libère", r._entrees["s"]["occupee"] is False)
    r.tout_fermer()

    dossier = tempfile.mkdtemp(prefix="obsia-23-magasin-")
    m = MagasinDeSessions(dossier)
    sm = m.creer("assistant", "acp", "opencode")
    m.demarrer_tour(sm, "un", seul=True)
    try:
        m.demarrer_tour(sm, "deux", seul=True)
        refuse = False
    except FilOccupe:
        refuse = True
    verifier("le refus d'un second tour se fait sous le verrou qui l'ajouterait",
             refuse and len(sm.tours) == 1, f"{len(sm.tours)} tour(s)")
    shutil.rmtree(dossier, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Phase 23 : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
