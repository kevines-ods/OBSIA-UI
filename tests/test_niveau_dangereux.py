"""Niveaux d'autorisation — tranche D : le niveau Dangereux.

Ce que cette suite prouve :

  1. un modèle est « local » quand son adresse est sur la machine ou le réseau
     privé (boucle, IP privée, tailnet) ; un nom d'hôte, une adresse publique
     ou un agent en ligne de commande ne le sont pas ;
  2. Dangereux se pose sur une session avec une confirmation écrite
     (« dangereux ») et seulement ainsi ; sans elle, 400 ;
  3. une session en Dangereux retombe en Prudent à la relecture (redémarrage) :
     le danger ne survit pas à la conversation qui l'a confirmé ;
  4. Dangereux ne devient jamais le défaut d'une version ;
  5. en Dangereux, un secret se demande avec un modèle local, et reste refusé
     avec un modèle distant.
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
        from obsia_ui import niveaux
        from obsia_ui.server import modele_local
        for url, attendu in (("http://127.0.0.1:8080/v1", True), ("http://localhost:8090/v1", True),
                             ("http://192.168.1.20:8090/v1", True), ("http://100.64.0.9:8090/v1", True),
                             ("http://10.0.0.3/v1", True), ("https://api.openai.com/v1", False),
                             ("http://8.8.8.8/v1", False), ("http://serveur-maison:8090/v1", False), ("", False)):
            verifier(f"adresse {url or '(vide)'} → {'locale' if attendu else 'distante'}",
                     niveaux.adresse_locale(url) is attendu)

        from obsia_ui import config as module_config, fournisseurs as module_fournisseurs
        cfg = module_config.charger()
        reg_f = module_fournisseurs.Registre(cfg.dossier_donnees)
        f_loc = reg_f.enregistrer("local", "http://192.168.1.20:8090/v1", "")
        f_dist = reg_f.enregistrer("distant", "https://api.exemple.org/v1", "")
        pre = module_fournisseurs.PREFIXE
        verifier("fournisseur enregistré local reconnu", modele_local(cfg, pre + f_loc["id"]) is True)
        verifier("fournisseur enregistré distant reconnu", modele_local(cfg, pre + f_dist["id"]) is False)
        verifier("un agent ACP compte comme distant", modele_local(cfg, "acp") is False)
        _, v = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant",
                                           "outil": "acp:opencode", "modele": ""})
        _, s = appel("POST", "/sessions", {"version": v["id"]})
        sid = s["id"]
        code, _ = appel("POST", f"/sessions/{sid}/niveau", {"niveau": "dangereux"})
        verifier("dangereux sans confirmation : 400", code == 400, code)
        code, _ = appel("POST", f"/sessions/{sid}/niveau", {"niveau": "dangereux", "confirmation": "oui"})
        verifier("dangereux avec une mauvaise confirmation : 400", code == 400, code)
        code, corps = appel("POST", f"/sessions/{sid}/niveau", {"niveau": "dangereux", "confirmation": "dangereux"})
        verifier("dangereux confirmé : 200", code == 200 and corps.get("niveau") == "dangereux", (code, corps))
        etat = appel("GET", f"/sessions/{sid}")[1]
        verifier("la session dit son niveau et que son modèle est distant (agent ACP)",
                 etat.get("niveau") == "dangereux" and etat.get("modele_local") is False, (etat.get("niveau"), etat.get("modele_local")))
        from obsia_ui.session import MagasinDeSessions
        relue = MagasinDeSessions(donnees).obtenir(sid)
        verifier("au redémarrage, dangereux retombe en prudent", relue is not None and relue.niveau == "prudent",
                 relue and relue.niveau)
        code, _ = appel("POST", "/versions", {"nom": "x", "agent": "assistant", "outil": "acp:opencode",
                                              "modele": "", "niveau": "dangereux"})
        verifier("dangereux n'est jamais le défaut d'une version", code == 400, code)
        verifier("secret en dangereux, modèle local : demandé",
                 niveaux.decider("dangereux", "secret", lecture_seule=False, modele_local=True) == "demander")
        verifier("secret en dangereux, modèle distant : refusé",
                 niveaux.decider("dangereux", "secret", lecture_seule=False, modele_local=False) == "refuser")
    finally:
        srv.shutdown()
        srv.server_close()

    print()
    print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
