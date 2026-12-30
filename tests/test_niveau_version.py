"""Niveaux d'autorisation — tranche C : le défaut d'une version d'agent.

Ce que cette suite prouve :

  1. une version porte un niveau (prudent par défaut, et pour une version
     d'avant la tranche) ; il se choisit à la création et se change à
     l'édition — le menu Agents —, Dangereux refusé jusqu'à sa confirmation, y compris écrit à la main dans un fichier ;
  2. une session ouverte sur une version part au niveau de celle-ci ;
  3. changer le niveau d'une session ne touche pas la version, et changer la
     version ne touche pas une session déjà ouverte.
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
    from obsia_ui import config, server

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
        # -- 1. le registre ---------------------------------------------------
        from obsia_ui import versions as module_versions
        reg = module_versions.Registre(os.path.join(racine, "reg"))
        v0 = reg.creer("a", "assistant", "acp:opencode", "")
        verifier("une version neuve est en prudent", v0.get("niveau") == "prudent", v0)
        v1 = reg.creer("b", "assistant", "acp:opencode", "", niveau="autonome")
        verifier("une version se crée en autonome", v1.get("niveau") == "autonome", v1)
        for mauvais in ("dangereux", "n-importe", 3):
            try:
                reg.creer(f"c{mauvais}", "assistant", "acp:opencode", "", niveau=mauvais)
                verifier(f"niveau {mauvais!r} refusé à la création", False)
            except module_versions.VersionInvalide:
                verifier(f"niveau {mauvais!r} refusé à la création", True)
        e = reg.editer(v1["id"], "b", "assistant", "acp:opencode", "", niveau="confiance")
        verifier("l'édition change le niveau", e["niveau"] == "confiance", e)
        e = reg.editer(v1["id"], "b", "assistant", "acp:opencode", "")
        verifier("une édition sans niveau garde celui de la version", e["niveau"] == "confiance", e)
        import json as _j
        with open(reg.chemin, encoding="utf-8") as f:
            brut = _j.load(f)
        for x in brut["versions"]:
            x.pop("niveau", None)
        with open(reg.chemin, "w", encoding="utf-8") as f:
            _j.dump(brut, f)
        verifier("une version d'avant la tranche se relit prudente",
                 all(x["niveau"] == "prudent" for x in reg.lister()))
        for x in brut["versions"]:
            x["niveau"] = "dangereux"
        with open(reg.chemin, "w", encoding="utf-8") as f:
            _j.dump(brut, f)
        verifier("dangereux écrit à la main, jamais confirmé, se relit prudent",
                 all(x["niveau"] == "prudent" for x in reg.lister()))
        from obsia_ui.session import Session
        d = Session(id="s", agent="a", fournisseur="f", modele="m").vers_dict()
        d["niveau"] = "dangereux"
        verifier("une session dont le fichier porte dangereux se relit en Autonome (P3)",
                 Session.depuis_dict(d).niveau == "autonome")
        from obsia_ui.permissions import classer
        cat = classer(coffre, "assistant", False, "", [os.path.join(donnees, "versions.json")], "edit",
                      noms_agents=(), interdits=[donnees])[0]
        verifier("écrire dans le dossier de données de l'interface : refus, à tout niveau", cat == "refus", cat)
        cat = classer(coffre, "assistant", False, "", [os.path.join(donnees, "versions.json")], "read",
                      noms_agents=(), interdits=[donnees])[0]
        verifier("… et le lire aussi", cat == "refus", cat)

        # -- 2. par l'API -----------------------------------------------------
        code, v = appel("POST", "/versions", {"nom": "assistant (auto)", "agent": "assistant",
                                              "outil": "acp:opencode", "modele": "", "niveau": "autonome"})
        verifier("POST /versions avec niveau : 201", code == 201 and v.get("niveau") == "autonome", (code, v))
        code, _ = appel("POST", "/versions", {"nom": "x", "agent": "assistant", "outil": "acp:opencode",
                                              "modele": "", "niveau": "dangereux"})
        verifier("dangereux refusé à la création : il n'existe plus", code == 400, code)
        _, s = appel("POST", "/sessions", {"version": v["id"]})
        verifier("la session ouverte sur la version part en autonome", s.get("niveau") == "autonome", s.get("niveau"))
        appel("POST", f"/sessions/{s['id']}/niveau", {"niveau": "prudent"})
        relue = next((x for x in appel("GET", "/versions")[1].get("versions", []) if x["id"] == v["id"]), {})
        verifier("baisser la session ne touche pas la version", relue.get("niveau") == "autonome", relue)
        code, e = appel("POST", f"/versions/{v['id']}/edition", {"nom": "assistant (auto)", "agent": "assistant",
                                                                 "outil": "acp:opencode", "modele": "", "niveau": "confiance"})
        verifier("l'édition au menu Agents change le défaut", code == 200 and e.get("niveau") == "confiance", (code, e))
        verifier("… sans toucher la session déjà ouverte",
                 appel("GET", f"/sessions/{s['id']}")[1].get("niveau") == "prudent")
        _, s2 = appel("POST", "/sessions", {"version": v["id"]})
        verifier("une nouvelle session part au nouveau défaut", s2.get("niveau") == "confiance", s2.get("niveau"))
        # La version par défaut : un fil neuf sans version nommée.
        appel("POST", "/versions/defaut", {"version": v["id"]})
        _, s3 = appel("POST", "/sessions", {})
        verifier("un fil neuf sur la version par défaut part à son niveau", s3.get("niveau") == "confiance", s3)
        # Par un chantier : le carnet nomme l'agent, la version de l'agent donne le niveau.
        carnets = os.path.join(coffre, "PROJETS", "demo", "carnets")
        os.makedirs(carnets, exist_ok=True)
        with open(os.path.join(carnets, "2026-10-31-demo.md"), "w", encoding="utf-8") as f:
            f.write("---\ntype: carnet\nagent: assistant\nprojet: demo\nstatut: en cours\n---\n# demo\n")
        _, s4 = appel("POST", "/sessions", {"chantier": "PROJETS/demo/carnets/2026-10-31-demo.md"})
        verifier("une session ouverte par un chantier part au niveau de la version", s4.get("niveau") == "confiance",
                 (s4.get("niveau"), s4.get("erreur")))
        # US-78 : changer de version en cours de route ne change pas le niveau.
        _, autre = appel("POST", "/versions", {"nom": "assistant (prudent)", "agent": "assistant",
                                               "outil": "acp:opencode", "modele": ""})
        code, _ = appel("POST", f"/sessions/{s['id']}/version", {"version": autre["id"], "reprise": "vierge"})
        verifier("changer de version garde le niveau de la conversation",
                 code == 200 and appel("GET", f"/sessions/{s['id']}")[1].get("niveau") == "prudent", code)
    finally:
        srv.shutdown()
        srv.server_close()

    print()
    print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
