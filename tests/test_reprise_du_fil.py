"""Phase 30, US-87 — une session neuve reprend le fil.

Quand le pont d'une conversation repart d'une session neuve — pont arrêté,
inactivité, redémarrage de l'interface, réglage changé —, le premier message
qui suit lui transmet la transcription du fil (brute, sans le raisonnement), et
le fil le dit. Une remise à zéro voulue ne transmet rien ; une session qui
continue non plus (l'agent a déjà tout).

Usage : python3 tests/test_reprise_du_fil.py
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
    racine = tempfile.mkdtemp(prefix="obsia-30-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, donnees, binaires):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: true\nmcp:\n  - alpha\n---\n\nFICHE-DE-L-AGENT-77.\n")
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

    def dernier_prompt():
        prompts = [e["texte"] for e in lus() if e["nature"] == "session/prompt"]
        return prompts[-1] if prompts else ""

    def reprend(t, prompt, *attendus):
        return ("[Reprise de conversation]" in prompt and all(a in prompt for a in attendus)
                and "reprise :" in texte_tour(t))

    try:
        demarrer()
        _, v = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        _, s = appel("POST", "/sessions", {"version": v["id"]})
        tour(s["id"], "Premier message.")
        vider()
        t2 = tour(s["id"], "Second message.")
        verifier("une session qui continue ne renvoie pas le fil", "[Reprise" not in dernier_prompt() and "reprise :" not in texte_tour(t2),
                 dernier_prompt()[:200])

        # -- pont arrêté -------------------------------------------------------
        pid = sorted({e["pid"] for e in lus()})[0]
        with contextlib.suppress(OSError):
            os.kill(pid, 9)
        time.sleep(0.3)
        vider()
        t3 = tour(s["id"], "Après la mort du pont.")
        p = dernier_prompt()
        verifier("pont arrêté : le fil part avec le message suivant", reprend(t3, p, "Premier message.", "Second message."), f"{p[:300]!r} {texte_tour(t3)!r}")
        verifier("la transcription est brute, sans le raisonnement", "Je réfléchis" not in p.split("[Fin de la transcription")[0], p[:400])
        verifier("le fil dit combien d'échanges sont transmis", "2 échanges" in texte_tour(t3), texte_tour(t3))
        verifier("et ne dit plus « sans le contexte »", "sans le contexte" not in texte_tour(t3), texte_tour(t3))
        verifier("et ne le renvoie pas au message d'après", (tour(s["id"], "Encore.") and "[Reprise" not in dernier_prompt()))

        # -- inactivité ---------------------------------------------------------
        # Attendre que le pont soit réellement refermé, pas une durée fixe
        # (relecture PR #106, remarque 8).
        pid_inactif = sorted({e["pid"] for e in lus()})[0]
        fin = time.monotonic() + 20
        while vivant(pid_inactif) and time.monotonic() < fin:
            time.sleep(0.2)
        vider()
        t5 = tour(s["id"], "Après l'inactivité.")
        verifier("inactivité : le fil part avec le message suivant", reprend(t5, dernier_prompt(), "Après la mort du pont."), texte_tour(t5))

        # -- réglage changé -----------------------------------------------------
        appel("POST", f"/versions/{v['id']}/mcp", {"mcp": ["alpha"]})
        vider()
        t6 = tour(s["id"], "Après le réglage.")
        verifier("réglage changé : le fil part avec le message suivant", reprend(t6, dernier_prompt(), "Après l'inactivité."), texte_tour(t6))

        # -- redémarrage de l'interface -----------------------------------------
        arreter()
        demarrer()
        vider()
        t7 = tour(s["id"], "Après le redémarrage.")
        verifier("redémarrage : le fil part avec le message suivant", reprend(t7, dernier_prompt(), "Après le réglage."), texte_tour(t7))

        # -- un tour repris qui échoue avant d'envoyer --------------------------
        pid = sorted({e["pid"] for e in lus()})[0]
        with contextlib.suppress(OSError):
            os.kill(pid, 9)
        time.sleep(0.3)
        os.chmod(os.path.join(binaires, "opencode"), 0o644)  # le pont ne démarre plus
        t_ko = tour(s["id"], "Pendant la panne.")
        os.chmod(os.path.join(binaires, "opencode"), 0o755)
        verifier("échec avant l'envoi : le tour est en erreur et ne prétend rien transmettre",
                 t_ko.get("erreur") and "reprise :" not in texte_tour(t_ko), f"{t_ko.get('erreur')!r} {texte_tour(t_ko)!r}")
        vider()
        t_ok = tour(s["id"], "Après la panne.")
        verifier("… et le message suivant reprend le fil",
                 reprend(t_ok, dernier_prompt(), "Après le redémarrage."), texte_tour(t_ok))

        # -- « continuer » (US-83) et reprise subie le même tour ----------------
        _, v2 = appel("POST", "/versions", {"nom": "assistant (oc2)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        pid = sorted({e["pid"] for e in lus()})[0]
        with contextlib.suppress(OSError):
            os.kill(pid, 9)
        time.sleep(0.3)
        appel("POST", f"/sessions/{s['id']}/version", {"version": v2["id"], "reprise": "continuer"})
        vider()
        t_c = tour(s["id"], "Avec la nouvelle version.")
        p = dernier_prompt()
        verifier("« continuer » après une fermeture subie : une seule transcription part",
                 p.count("[Reprise de conversation]") == 1 and "Après la panne." in p, f"{p.count('[Reprise de conversation]')} {p[:200]!r}")

        # -- remise à zéro voulue -----------------------------------------------
        appel("POST", f"/sessions/{s['id']}/reinitialisation")
        vider()
        t8 = tour(s["id"], "Repartons de zéro.")
        verifier("remise à zéro voulue : rien n'est transmis", "[Reprise" not in dernier_prompt() and "reprise :" not in texte_tour(t8),
                 f"{dernier_prompt()[:200]!r} {texte_tour(t8)!r}")
        # -- le budget de la transcription est tenu (relecture PR #106, remarque 6)
        from obsia_ui import memoire
        from obsia_ui.session import Tour
        longs = [Tour(instruction=f"q{i}", agent="assistant", reponse="x" * 5000, termine=True) for i in range(6)]
        courant = Tour(instruction="maintenant", agent="assistant")
        texte, transmis, total = memoire.transcription(longs + [courant], courant, "assistant", motif="m")
        verifier("une transcription longue tient dans son budget, en gardant les derniers échanges",
                 transmis < total == 6 and len(texte) < memoire.BUDGET_REPRISE + 1000 and "q5" in texte and "q0" not in texte,
                 f"{transmis}/{total} {len(texte)}")
    finally:
        with contextlib.suppress(Exception):
            arreter()
        shutil.rmtree(racine, ignore_errors=True)

    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
