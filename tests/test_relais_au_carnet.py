"""Quotas et relais, tranche R1 (US-95, US-96) — la reprise nourrie au carnet.

Un tour en erreur se relaie d'un clic, vers une autre version ou vers la même
dans une session neuve : le message suivant porte la transcription récente,
le chemin du carnet lié à la conversation, son étape en cours relue au moment
du clic et la consigne de le relire ; sans carnet lié, la reprise le dit. Le
fil reste, rien ne part sans clic, un double clic ne relaie pas deux fois.
Un pont ACP (faux opencode) et un modèle direct (faux service OpenAI).

Usage : python3 tests/test_relais_au_carnet.py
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()
CARNET = "PROJETS/essai/carnets/2026-12-16-essai-relais.md"
ENTETE = "---\ntitre: Relais\nprojet: essai\nagent: assistant\nstatut: {statut}\n---\n\n# Relais\n\n## Étapes\n\n"

#: Le faux service OpenAI : il retient ce qu'il reçoit et échoue sur demande.
RECUS = []
PANNE_DIRECTE = threading.Event()


class Capteur(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "modele-a"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
        RECUS.append(corps)
        if PANNE_DIRECTE.is_set():
            erreur = json.dumps({"error": {"message": "limite simulée"}}).encode()
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(erreur)))
            self.end_headers()
            self.wfile.write(erreur)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        morceau = {"choices": [{"delta": {"content": "réponse directe"}}]}
        self.wfile.write(f"data: {json.dumps(morceau)}\n\ndata: [DONE]\n\n".encode())


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    racine = tempfile.mkdtemp(prefix="obsia-r1-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), os.path.join(coffre, os.path.dirname(CARNET)),
              donnees, binaires):
        os.makedirs(d, exist_ok=True)
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: l'agent {nom}\nread_only: true\n---\n\nFiche.\n")
    chemin_carnet = os.path.join(coffre, CARNET)

    def ecrire_carnet(etape, statut="en cours"):
        with open(chemin_carnet, "w", encoding="utf-8") as f:
            f.write(ENTETE.format(statut=statut) + f"- 2026-12-16 : essai. **Étape en cours** : {etape}\n")

    ecrire_carnet("ÉTAPE-ANCIENNE")
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    capteur = ThreadingHTTPServer(("127.0.0.1", 0), Capteur)
    threading.Thread(target=capteur.serve_forever, daemon=True).start()
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{capteur.server_address[1]}",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server

    with contextlib.redirect_stderr(JOURNAL):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def tours(sid):
        return appel("GET", f"/sessions/{sid}")[1].get("tours", [])

    def tour(sid, texte):
        avant = len(tours(sid))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        for _ in range(400):
            t = tours(sid)
            if len(t) > avant and t[-1].get("termine"):
                return t[-1]
            time.sleep(0.05)
        return {}

    def lus():
        try:
            with open(evenements, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    def vider():
        with contextlib.suppress(FileNotFoundError):
            os.unlink(evenements)

    def prompts():
        return [e["texte"] for e in lus() if e["nature"] == "session/prompt"]

    def tuer_ponts():
        for pid in sorted({e["pid"] for e in lus()}):
            with contextlib.suppress(OSError):
                os.kill(pid, 9)
        time.sleep(0.3)

    def en_erreur(sid, texte):
        """Un tour qui échoue : le pont est relancé en panne de tour."""
        tuer_ponts()
        os.environ["FAKE_ACP_PANNE"] = "erreur_tour"
        try:
            return tour(sid, texte)
        finally:
            os.environ.pop("FAKE_ACP_PANNE", None)
            tuer_ponts()

    def avis(t):
        return " ".join(t.get("avis") or []).lower()

    def relayer(sid, version, tour_vise=None):
        """Le geste de la page : la version, et le tour coupé qu'elle a vu."""
        vise = tour_vise if tour_vise is not None else (tours(sid) or [{}])[-1].get("id")
        return appel("POST", f"/sessions/{sid}/relais", {"version": version, "tour": vise})

    try:
        _, v1 = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        _, v2 = appel("POST", "/versions", {"nom": "assistant (oc2)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        _, vb = appel("POST", "/versions", {"nom": "batisseur (oc)", "agent": "batisseur", "outil": "acp:opencode", "modele": ""})
        code, s = appel("POST", "/sessions", {"version": v1["id"], "chantier": CARNET})
        verifier("la conversation naît du chantier", code == 201 and s.get("chantier") == CARNET, f"{code} {s}")
        sid = s["id"]
        tour(sid, "Premier message.")
        t_ko = en_erreur(sid, "Message coupé.")
        verifier("le tour coupé est en erreur", bool(t_ko.get("erreur")), str(t_ko))

        # -- les refus -----------------------------------------------------------
        code, r = appel("POST", "/sessions/inconnue/relais", {"version": v2["id"], "tour": "x"})
        verifier("relais d'une session inconnue : 404", code == 404 and "session introuvable" in r.get("erreur", ""), f"{code} {r}")
        code, r = relayer(sid, "inconnue")
        verifier("relais vers une version inconnue : 400", code == 400, f"{code} {r}")
        code, r = relayer(sid, vb["id"])
        verifier("relais vers la version d'un autre agent : 400", code == 400 and "batisseur" in r.get("erreur", ""), f"{code} {r}")
        code, r = appel("POST", f"/sessions/{sid}/relais", {"version": v2["id"]})
        verifier("relais sans le tour coupé : 400", code == 400, f"{code} {r}")
        premier_id = tours(sid)[0]["id"]
        code, r = relayer(sid, v2["id"], premier_id)
        verifier("relais d'un tour qui n'est pas le dernier (vieil écran) : 409, rien ne bouge",
                 code == 409 and appel("GET", f"/sessions/{sid}")[1].get("version") == "assistant (oc)", f"{code} {r}")

        # -- autre version : l'étape relue au moment du clic ----------------------
        ecrire_carnet("ÉTAPE-NOUVELLE")
        nb = len(tours(sid))
        vider()
        code, r = relayer(sid, v2["id"])
        verifier("relais vers une autre version : 200, la conversation passe sur elle",
                 code == 200 and r.get("version") == "assistant (oc2)", f"{code} {r}")
        verifier("l'état envoyé à la page dit qu'un relais attend, sans en porter le texte",
                 r.get("relais_attendu") is True and "relais_en_attente" not in r
                 and "Premier message." not in json.dumps(r.get("relais_avis", "")), str(sorted(r))[:300])
        code2, r2 = relayer(sid, v2["id"])
        verifier("un second clic remplace le relais, sans le doubler : 200", code2 == 200, f"{code2} {r2}")
        time.sleep(0.3)
        verifier("le relais seul n'envoie rien : aucun tour, aucun message au pont",
                 len(tours(sid)) == nb and not prompts(), f"{len(tours(sid))}/{nb} {prompts()[:1]}")
        ecrire_carnet("ÉTAPE-APRÈS-LE-CLIC")  # écrite après le clic : elle ne part pas
        t_r = tour(sid, "Message coupé.")
        p = (prompts() or [""])[-1]
        verifier("le message suivant porte la transcription, une fois", p.count("[Reprise de conversation]") == 1 and "Premier message." in p, p[:300])
        verifier("… le chemin du carnet lié", f"`{CARNET}`" in p, p[:600])
        verifier("… son étape en cours, celle du moment du clic", "ÉTAPE-NOUVELLE" in p and "ÉTAPE-ANCIENNE" not in p and "APRÈS-LE-CLIC" not in p, p[:800])
        verifier("… et la consigne de relire le carnet", "Relis ce carnet" in p, p[-600:])
        verifier("le tour d'erreur ne passe pas pour un échange abouti", p.count("Message coupé.") == 1, p)
        verifier("le fil dit le relais et le carnet transmis", "relais" in avis(t_r) and "carnet" in avis(t_r), avis(t_r))
        verifier("le fil n'est pas vidé", len(tours(sid)) == nb + 1, f"{len(tours(sid))} {nb}")
        vider()
        tour(sid, "Encore.")
        verifier("la reprise ne repart pas au message d'après", not any("[Reprise" in x for x in prompts()), (prompts() or [""])[-1][:200])

        # -- même version, session neuve -------------------------------------------
        en_erreur(sid, "Deuxième coupure.")
        vider()
        code, r = relayer(sid, v2["id"])
        verifier("relais sur la même version : 200", code == 200 and r.get("version") == "assistant (oc2)", f"{code} {r}")
        # Le tour relayé échoue à son tour, et son pont meurt ensuite : le relais
        # attend toujours, et la reprise subie (US-87) ne s'y ajoute pas.
        t_re = en_erreur(sid, "Deuxième coupure.")
        verifier("le tour relayé peut échouer", bool(t_re.get("erreur")), str(t_re))
        code, r = relayer(sid, v1["id"])
        verifier("le tour relayé a échoué : on relaie encore, vers une autre version (pas d'impasse)",
                 code == 200 and r.get("version") == "assistant (oc)", f"{code} {r}")
        vider()
        tour(sid, "Deuxième coupure.")
        p = (prompts() or [""])[-1]
        verifier("le fil ne dit pas « sans le contexte » quand le relais le transmet",
                 "sans le contexte" not in avis(tours(sid)[-1]), avis(tours(sid)[-1]))
        verifier("même version : une seule reprise part, avec le carnet",
                 p.count("[Reprise de conversation]") == 1 and "Encore." in p and f"`{CARNET}`" in p, p[:400])

        # -- carnet clos entre l'erreur et le clic ----------------------------------
        en_erreur(sid, "Troisième coupure.")
        ecrire_carnet("ÉTAPE-CLOSE", statut="clos")
        vider()
        relayer(sid, v1["id"])
        tour(sid, "Troisième coupure.")
        p = (prompts() or [""])[-1]
        verifier("carnet clos : la reprise le dit, sans citer son étape",
                 "n'est plus un carnet en cours" in p and f"`{CARNET}`" in p and "ÉTAPE-CLOSE" not in p, p[-700:])
        ecrire_carnet("ÉTAPE-NOUVELLE")

        # -- sans chantier ----------------------------------------------------------
        _, s2 = appel("POST", "/sessions", {"version": v1["id"]})
        tour(s2["id"], "Sans chantier.")
        en_erreur(s2["id"], "Coupé sans chantier.")
        vider()
        relayer(s2["id"], v1["id"])
        tour(s2["id"], "Coupé sans chantier.")
        p = (prompts() or [""])[-1]
        verifier("sans chantier : la reprise dit qu'aucun carnet n'est lié, sans en deviner un",
                 "Aucun carnet n'est lié" in p and "carnets/" not in p and "Sans chantier." in p, p[-600:])

        # -- un modèle direct : la même version repart à neuf -----------------------
        _, vd = appel("POST", "/versions", {"nom": "assistant (direct)", "agent": "assistant", "outil": "openai_compat", "modele": "modele-a"})
        # M3 (US-104) : une conversation par carnet — celle du premier scénario
        # est supprimée, sans quoi la nouvelle demande y ramènerait.
        appel("POST", f"/sessions/{s['id']}/suppression", {})
        _, s3 = appel("POST", "/sessions", {"version": vd["id"], "chantier": CARNET})
        tour(s3["id"], "Direct, premier.")
        PANNE_DIRECTE.set()
        t_d = tour(s3["id"], "Direct, coupé.")
        PANNE_DIRECTE.clear()
        verifier("direct : le tour coupé est en erreur", bool(t_d.get("erreur")), str(t_d))
        code, r = relayer(s3["id"], vd["id"])
        verifier("direct : relais sur la même version, 200", code == 200, f"{code} {r}")
        PANNE_DIRECTE.set()
        t_d2 = tour(s3["id"], "Direct, coupé.")
        PANNE_DIRECTE.clear()
        verifier("direct : le tour relayé échoue aussi", bool(t_d2.get("erreur")), str(t_d2))
        RECUS.clear()
        tour(s3["id"], "Direct, coupé.")
        messages = (RECUS[-1] if RECUS else {}).get("messages", [])
        utilisateurs = [m for m in messages if m.get("role") == "user"]
        dernier = (utilisateurs or [{}])[-1].get("content", "")
        verifier("direct : la reprise attend un tour abouti ; l'ancien fil ne repart pas en historique",
                 len(utilisateurs) == 1 and "[Reprise de conversation]" in dernier and "Direct, premier." in dernier
                 and f"`{CARNET}`" in dernier, f"{len(utilisateurs)} {dernier[:300]!r}")
        RECUS.clear()
        tour(s3["id"], "Direct, suite.")
        messages = (RECUS[-1] if RECUS else {}).get("messages", [])
        utilisateurs = [m.get("content", "") for m in messages if m.get("role") == "user"]
        verifier("direct : au tour d'après, l'historique garde la reprise (transcription et carnet)",
                 len(utilisateurs) == 2 and "[Reprise de conversation]" in utilisateurs[0]
                 and f"`{CARNET}`" in utilisateurs[0] and utilisateurs[1] == "Direct, suite."
                 and "[Reprise" not in utilisateurs[1], f"{[u[:80] for u in utilisateurs]}")
    finally:
        with contextlib.suppress(Exception):
            srv.shutdown()
            srv.server_close()
        with contextlib.suppress(Exception):
            tuer_ponts()
        capteur.shutdown()
        shutil.rmtree(racine, ignore_errors=True)

    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
