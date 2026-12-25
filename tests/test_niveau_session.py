"""Niveaux d'autorisation — tranche B : le niveau se règle dans la session.

Ce que cette suite prouve, sur un vrai serveur et un agent ACP factice :

  1. `POST /sessions/<id>/niveau` règle le niveau de **cette** session
     (prudent, confiance, autonome), le garde après relecture, et le rend
     dans `GET /sessions/<id>` ; un niveau inconnu est refusé (400), Dangereux
     aussi tant que sa confirmation n'existe pas (tranche D) ; une session
     inconnue répond 404 ;
  2. le niveau d'une session ne touche pas celui d'une autre ;
  3. bout à bout : l'agent demande à écrire dans `PROJETS/` — en Prudent la
     question est posée, en Autonome l'écriture est accordée d'office, le
     fichier est écrit par l'agent et le fil dit « acceptee_auto ».
"""
import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.join(ICI, "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def main():
    racine = tempfile.mkdtemp(prefix="obsia-niveau-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), os.path.join(coffre, "PROJETS", "demo"),
              donnees, binaires):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: false\n---\n\nFICHE.\n")
    cible = os.path.join(coffre, "PROJETS", "demo", "ecrit.md")
    env_agent = os.path.join(racine, "env-agent.json")
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport json, os, sys\njson.dump(dict(os.environ), open({env_agent!r}, 'w'))\n"
                f"os.environ['FAKE_ACP_PANNE'] = 'permission'\n"
                f"os.environ['FAKE_ACP_CIBLE'] = {cible!r}\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
    })
    from obsia_ui import config, server, session as module_session

    with contextlib.redirect_stderr(io.StringIO()):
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

    def permission_du_dernier_tour(sid, attendus, delai=15.0):
        fin = time.time() + delai
        while time.time() < fin:
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            p = tours[-1].get("permission") if tours else None
            if p and p.get("statut") in attendus:
                return p
            time.sleep(0.05)
        return None

    try:
        _, v = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant",
                                           "outil": "acp:opencode", "modele": ""})
        _, s1 = appel("POST", "/sessions", {"version": v["id"]})
        _, s2 = appel("POST", "/sessions", {"version": v["id"]})
        sid, autre = s1["id"], s2["id"]

        # -- 1. la route ------------------------------------------------------
        verifier("une session neuve est en prudent", appel("GET", f"/sessions/{sid}")[1].get("niveau") == "prudent")
        code, corps = appel("POST", f"/sessions/{sid}/niveau", {"niveau": "autonome"})
        verifier("régler autonome : 200", code == 200 and corps.get("niveau") == "autonome", (code, corps))
        verifier("le niveau se relit", appel("GET", f"/sessions/{sid}")[1].get("niveau") == "autonome")
        for mauvais in ("n-importe", "", None, 3):
            code, _ = appel("POST", f"/sessions/{sid}/niveau", {"niveau": mauvais})
            verifier(f"niveau {mauvais!r} refusé (400)", code == 400, code)
        code, corps = appel("POST", f"/sessions/{sid}/niveau", {"niveau": "dangereux"})
        verifier("dangereux refusé tant qu'il n'a pas sa confirmation (400)", code == 400, (code, corps))
        verifier("… et le niveau n'a pas bougé", appel("GET", f"/sessions/{sid}")[1].get("niveau") == "autonome")
        verifier("session inconnue : 404", appel("POST", "/sessions/inconnue/niveau", {"niveau": "prudent"})[0] == 404)

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("POST", f"/sessions/{sid}/niveau", body=b'{"niveau": "prudent"}',
                     headers={"Content-Type": "application/json"})
        r = conn.getresponse(); r.read(); conn.close()
        verifier("sans jeton : 401, et le niveau n'a pas bougé",
                 r.status == 401 and appel("GET", f"/sessions/{sid}")[1].get("niveau") == "autonome", r.status)
        verifier("corps qui n'est pas un objet : 400", appel("POST", f"/sessions/{sid}/niveau", [])[0] == 400)
        from obsia_ui.session import MagasinDeSessions
        relu = MagasinDeSessions(donnees)
        relue = relu.obtenir(sid) if hasattr(relu, "obtenir") else None
        verifier("le niveau survit à un redémarrage (relecture du disque)", relue is not None and relue.niveau == "autonome",
                 relue and relue.niveau)

        # -- 2. une session à la fois -----------------------------------------
        verifier("l'autre session reste en prudent", appel("GET", f"/sessions/{autre}")[1].get("niveau") == "prudent")

        # -- 3. bout à bout ---------------------------------------------------
        appel("POST", f"/sessions/{autre}/tours", {"instruction": "Écris."})
        p = permission_du_dernier_tour(autre, ("en_attente", "acceptee_auto", "hors_zone"))
        verifier("en prudent, l'écriture dans PROJETS se demande", p and p["statut"] == "en_attente", p)
        if p:
            appel("POST", f"/sessions/{autre}/permissions", {"id": p["id"], "accepte": False})

        appel("POST", f"/sessions/{sid}/tours", {"instruction": "Écris."})
        p = permission_du_dernier_tour(sid, ("en_attente", "acceptee_auto", "hors_zone"))
        verifier("en autonome, elle s'accorde d'office", p and p["statut"] == "acceptee_auto", p)
        verifier("… le fil dit le niveau qui l'a accordée", p and p.get("niveau") == "autonome", p)
        fin = time.time() + 10
        while time.time() < fin and not os.path.exists(cible):
            time.sleep(0.05)
        verifier("… et l'agent a écrit le fichier", os.path.exists(cible))
        with open(env_agent, encoding="utf-8") as f:
            vu = json.load(f)
        verifier("l'agent ne reçoit pas le jeton de l'interface", "OBSIA_UI_TOKEN" not in vu, sorted(vu)[:5])
        verifier("… ni aucun réglage OBSIA_UI_*", not [k for k in vu if k.startswith("OBSIA_UI_")])

        # -- 4. une session qui vient de la voix ne s'élève pas ----------------
        # T4-4 : c'est le canal qui tranche, pas le mot écrit. Une session née
        # d'une demande voix refuse toute élévation, Dangereux compris.
        code, voix = appel("POST", "/demandes", {"instruction": "mets mes notes à jour", "origine": "voix"})
        sid_voix = voix.get("session")
        verifier("une demande de la voix ouvre une session", code == 201 and bool(sid_voix), (code, voix))
        niveau_voix = appel("GET", f"/sessions/{sid_voix}")[1].get("niveau")
        verifier("… jamais Dangereux à la naissance", niveau_voix in ("prudent", "confiance", "autonome"), niveau_voix)
        code, corps = appel("POST", f"/sessions/{sid_voix}/niveau",
                            {"niveau": "dangereux", "confirmation": "dangereux"})
        verifier("à la voix, Dangereux refusé même confirmé : 409",
                 code == 409 and corps.get("code") == "elevation_refusee", (code, corps))
        # La voie passe avant l'invitation à confirmer : à la voix, Dangereux
        # n'est jamais accordable, l'invitation serait un piège
        # (relecture du complément, point 2).
        code, corps = appel("POST", f"/sessions/{sid_voix}/niveau", {"niveau": "dangereux"})
        verifier("à la voix, Dangereux sans confirmation : 409, jamais l'invitation",
                 code == 409 and corps.get("code") == "elevation_refusee"
                 and "confirme" not in corps.get("erreur", ""), (code, corps))
        verifier("… et le niveau n'a pas bougé",
                 appel("GET", f"/sessions/{sid_voix}")[1].get("niveau") == niveau_voix)
        code, corps = appel("POST", f"/sessions/{sid_voix}/niveau", {"niveau": "prudent"})
        verifier("à la voix, descendre reste permis : 200",
                 code == 200 and corps.get("niveau") == "prudent", (code, corps))
        code, corps = appel("POST", f"/sessions/{sid_voix}/niveau", {"niveau": "confiance"})
        verifier("à la voix, remonter est refusé : 409",
                 code == 409 and corps.get("code") == "elevation_refusee", (code, corps))
        verifier("… et le niveau est resté prudent",
                 appel("GET", f"/sessions/{sid_voix}")[1].get("niveau") == "prudent")
        code, corps = appel("POST", f"/sessions/{autre}/niveau", {"niveau": "confiance"})
        verifier("une session sans origine s'élève toujours : 200",
                 code == 200 and corps.get("niveau") == "confiance", (code, corps))

        # -- 5. une session d'écran déclarée s'élève ---------------------------
        # L'origine `ecran` se déclare comme `voix` ; c'est elle qui doit
        # s'élever sans entrave (relecture T4-4, point 2).
        magasin = srv.dependances.magasin
        magasin.fixer_origine(magasin.obtenir(autre), "ecran")
        verifier("origine `ecran` retenue", magasin.obtenir(autre).origine == "ecran")
        code, corps = appel("POST", f"/sessions/{autre}/niveau", {"niveau": "autonome"})
        verifier("une session d'écran s'élève : 200", code == 200 and corps.get("niveau") == "autonome", (code, corps))

        # -- 6. la garde vit dans le domaine, pas seulement dans la route ------
        # Sans HTTP : `MagasinDeSessions.regler_niveau` refuse lui-même
        # l'élévation d'une session d'origine `voix` (relecture T4-4, point 1).
        audit = os.path.join(racine, "donnees-audit")
        magasin_nu = module_session.MagasinDeSessions(audit)
        refus = getattr(module_session, "ElevationRefusee", None)
        voix_nue = magasin_nu.creer(agent="assistant", fournisseur="acp", modele="")
        magasin_nu.fixer_origine(voix_nue, "voix")
        leve = None
        try:
            magasin_nu.regler_niveau(voix_nue, "confiance")
        except Exception as exc:  # noqa: BLE001 — on veut voir laquelle
            leve = exc
        verifier("au magasin, l'élévation d'une session de la voix est refusée",
                 refus is not None and isinstance(leve, refus), repr(leve))
        verifier("… et le niveau n'a pas bougé", magasin_nu.obtenir(voix_nue.id).niveau == "prudent")
        leve = None
        try:
            magasin_nu.regler_niveau(voix_nue, "dangereux")
        except Exception as exc:  # noqa: BLE001
            leve = exc
        verifier("au magasin, Dangereux est refusé à la voix sans lire de confirmation",
                 refus is not None and isinstance(leve, refus), repr(leve))
        verifier("au magasin, la voix descend sans refus",
                 magasin_nu.regler_niveau(voix_nue, "prudent") == "prudent")
        ecran_nue = magasin_nu.creer(agent="assistant", fournisseur="acp", modele="")
        magasin_nu.fixer_origine(ecran_nue, "ecran")
        verifier("au magasin, une session d'écran s'élève",
                 magasin_nu.regler_niveau(ecran_nue, "dangereux") == "dangereux")
        # `a_la_creation` ne croit pas l'appelant : le niveau de naissance doit
        # être celui que le canal plafonne, sinon le drapeau serait une porte
        # dérobée vers Dangereux (relecture du complément, point 1).
        leve = None
        try:
            magasin_nu.regler_niveau(voix_nue, "dangereux", a_la_creation=True)
        except Exception as exc:  # noqa: BLE001
            leve = exc
        verifier("a_la_creation=True ne laisse pas naître une session voix en Dangereux",
                 refus is not None and isinstance(leve, refus), repr(leve))
        verifier("… et le niveau de la session n'a pas bougé",
                 magasin_nu.obtenir(voix_nue.id).niveau == "prudent")
    finally:
        srv.shutdown()
        srv.server_close()

    print()
    print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
