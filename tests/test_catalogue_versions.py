"""T1 — deux catalogues de versions : « agent » et « sous-agent ».

Cadrage `2026-11-06-OBSIA-UI-menu-agents-cadrage.md` : un seul
`data/versions.json` gagne un champ `catalogue` ; seules les versions
`sous-agent` entrent dans l'`enum` `version` de `proposer_sous_agent`,
toujours filtrées par `lancable`. Une entrée sans `catalogue` vaut `agent`
à la lecture (migration sans perte).

  1. Créer avec `catalogue: "sous-agent"` est accepté et persisté ;
     sans `catalogue`, la version vaut `"agent"`.
  2. Une entrée écrite à la main sans `catalogue` dans versions.json est lue
     `"agent"` — la migration ne perd rien.
  3. `GET /versions` expose `catalogue` sur chaque version.
  4. L'édition peut changer le catalogue ; un catalogue inconnu est refusé (400).
  5. `_propositions_de_sous_agent` ne retient que `catalogue == "sous-agent"`
     ET `lancable` : une version `acp:opencode` en catalogue `agent` n'y est
     pas, la même en `sous-agent` y est, une `acp:vibe` en `sous-agent` n'y
     est pas.
  6. Une version `sous-agent` est refusée comme version d'une conversation
     (`POST /sessions/<id>/version`), une version `agent` est acceptée.

Usage : python3 tests/test_catalogue_versions.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test.
read_only: false
---

# assistant de test
"""


def main():
    racine = tempfile.mkdtemp(prefix="obsia-catalogue-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w") as f:
        f.write(AGENT_MD)
    # Un faux binaire opencode pour que acp:opencode soit un outil connu.
    bin = os.path.join(racine, "bin")
    os.makedirs(bin)
    with open(os.path.join(bin, "opencode"), "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(os.path.join(bin, "opencode"), 0o755)

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": bin + os.pathsep + os.environ.get("PATH", ""),
    })
    from obsia_ui import bac, config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
        # Le faux opencode reste trouvable pendant les requêtes : le serveur
        # relit les outils à chaque appel (agents_cli.detecter), et une machine
        # sans opencode installé refuserait « acp:opencode ».
        os.environ["PATH"] = bin + os.pathsep + avant.get("PATH", "")
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        # 1. Création avec et sans catalogue.
        st, va = requete("POST", f"{base}/versions", "j", {
            "nom": "conv", "agent": "assistant", "outil": "openai_compat",
            "modele": "", "niveau": "prudent", "catalogue": "agent"})
        verifier("créer avec catalogue=agent accepté (201)", st == 201, f"HTTP {st} {va}")
        verifier("le catalogue est persisté", va.get("catalogue") == "agent", f"{va}")
        st, vs = requete("POST", f"{base}/versions", "j", {
            "nom": "sous", "agent": "assistant", "outil": "acp:opencode",
            "modele": "", "niveau": "confiance", "catalogue": "sous-agent"})
        verifier("créer avec catalogue=sous-agent accepté (201)", st == 201, f"HTTP {st} {vs}")
        st, vd = requete("POST", f"{base}/versions", "j", {
            "nom": "defaut", "agent": "assistant", "outil": "openai_compat", "modele": ""})
        verifier("créer sans catalogue accepted, défaut = agent",
                 st == 201 and vd.get("catalogue") == "agent", f"HTTP {st} {vd}")

        # 4. Édition du catalogue + refus d'un catalogue inconnu.
        st, rep = requete("POST", f"{base}/versions/{vd['id']}/edition", "j", {
            "nom": "defaut", "agent": "assistant", "outil": "openai_compat",
            "modele": "", "niveau": "prudent", "catalogue": "sous-agent"})
        verifier("l'édition peut passer une version en sous-agent",
                 st == 200 and rep.get("catalogue") == "sous-agent", f"HTTP {st} {rep}")
        st, rep = requete("POST", f"{base}/versions/{vd['id']}/edition", "j", {
            "nom": "defaut", "agent": "assistant", "outil": "openai_compat",
            "modele": "", "catalogue": "inconnu"})
        verifier("un catalogue inconnu est refusé (400)", st == 400, f"HTTP {st} {rep}")

        # 2. Migration : une entrée écrite à la main sans catalogue vaut agent.
        with open(os.path.join(donnees, "versions.json"), "r+") as f:
            data = json.load(f)
            data["versions"].append({"id": "x1", "nom": "vieille", "agent": "assistant",
                                     "outil": "openai_compat", "modele": ""})
            f.seek(0)
            json.dump(data, f)
            f.truncate()
        st, rep = requete("GET", f"{base}/versions", "j")
        vieille = next((v for v in rep.get("versions", []) if v["id"] == "x1"), {})
        verifier("une entrée sans catalogue est lue « agent » (migration sans perte)",
                 vieille.get("catalogue") == "agent", f"{vieille}")

        # 3. GET /versions expose catalogue partout.
        st, rep = requete("GET", f"{base}/versions", "j")
        verifier("GET /versions expose catalogue sur chaque version",
                 st == 200 and all("catalogue" in v for v in rep.get("versions", [])),
                 f"{rep.get('versions')}")

        # 5. Les propositions de sous-agent : catalogue sous-agent ET lancable.
        with open(os.path.join(donnees, "versions.json"), "r+") as f:
            data = json.load(f)
            data["versions"].append({"id": "vibe1", "nom": "sous-vibe", "agent": "assistant",
                                     "outil": "acp:vibe", "modele": "", "catalogue": "sous-agent",
                                     "mcp": [], "mcp_disparus": [], "effort": "normal",
                                     "niveau": "prudent"})
            f.seek(0)
            json.dump(data, f)
            f.truncate()
        # calcule les propositions comme le fait la session
        import types
        from obsia_ui.gestionnaire.sessions import SessionsMixin
        registre = types.SimpleNamespace(
            lister=lambda: json.load(open(os.path.join(donnees, "versions.json")))["versions"])
        faux = types.SimpleNamespace(deps=types.SimpleNamespace(
            registre_versions=registre, config=types.SimpleNamespace(chemin_coffre=coffre)))
        props = SessionsMixin._propositions_de_sous_agent(faux)
        noms = [p["nom"] for p in props]
        verifier("seule une version sous-agent ET lancable est proposée",
                 noms == ["sous", "defaut", "sous-vibe"]
                 # bac à sable (2026-11-15) : vibe est lançable désormais —
                 # « ask » posé et vérifié à l'ouverture. 2026-11-25 : un
                 # modèle direct (« defaut », openai_compat) aussi, dans le bac.
                 if bac.disponible() else noms == ["sous"],
                 f"propositions={noms}")
        verifier("une version agent lancable n'est pas proposée", "conv" not in noms, f"{noms}")
        verifier("vibe : lançable dans le bac, non sans lui",
                 ("sous-vibe" in noms) == bac.disponible(), f"{noms}")

        # 6. Une version sous-agent refusée comme version de conversation.
        st, sess = requete("POST", f"{base}/sessions", "j", {"agent": "assistant"})
        sid = sess.get("id")
        st, rep = requete("POST", f"{base}/sessions/{sid}/version", "j", {"version": vs["id"]})
        verifier("une version sous-agent est refusée comme version de conversation (400/409)",
                 st in (400, 409), f"HTTP {st} {rep}")
        st, rep = requete("POST", f"{base}/sessions/{sid}/version", "j", {"version": va["id"]})
        verifier("une version agent reste acceptée comme version de conversation",
                 st == 200, f"HTTP {st} {rep}")

        # MOYEN relecture : la carte de proposer_sous_agent filtre le catalogue
        # comme l'enum — une version agent lancable est refusée et absente.
        import types
        from obsia_ui.gestionnaire.agents import AgentsMixin
        registre2 = types.SimpleNamespace(
            lister=lambda: json.load(open(os.path.join(donnees, "versions.json")))["versions"],
            obtenir=lambda i: next((v for v in json.load(open(os.path.join(donnees, "versions.json")))["versions"] if v["id"] == i), None))
        magasin = types.SimpleNamespace(reserver_sous_agent=lambda tour: True,
                                       liberer_sous_agent=lambda tour: None)
        faux2 = types.SimpleNamespace(_reveiller_sur_sous_agent=lambda *a, **k: None, deps=types.SimpleNamespace(
            registre_versions=registre2, magasin=magasin,
            config=types.SimpleNamespace(chemin_coffre=coffre)))
        session_f = types.SimpleNamespace(agent="assistant", tours=[
            types.SimpleNamespace(termine=False, agent="assistant")])
        # « conv » est acp:opencode ? non : openai_compat. On rend "conv" lancable
        # en la passant acp:opencode côté registre, catalogue agent.
        data = json.load(open(os.path.join(donnees, "versions.json")))
        for v in data["versions"]:
            if v["nom"] == "conv":
                v["outil"] = "acp:opencode"
        json.dump(data, open(os.path.join(donnees, "versions.json"), "w"))
        msg, est_erreur = AgentsMixin._appel_sous_agent(
            faux2, session_f, {"tache": "Relis.", "version": "conv"})
        verifier("nommer une version catalogue agent (lançable) à proposer_sous_agent est refusé",
                 est_erreur is True and "conv" in msg, f"{msg!r}")
        capture = {}
        faux2.deps.pupitre = types.SimpleNamespace(
            proposer=lambda sid, poser, carte, lancer, **k: capture.update(carte) or "ok")
        session_f.id = "s-f"
        AgentsMixin._appel_sous_agent(faux2, session_f, {"tache": "Relis.", "version": "sous"})
        noms_carte = [v["nom"] for v in capture.get("versions", [])]
        verifier("la carte ne liste que les versions sous-agent (la version agent en est absente)",
                 "sous" in noms_carte and "conv" not in noms_carte, f"{noms_carte}")

        # MOYEN relecture : la version par défaut ne bascule pas en sous-agent.
        st, rep = requete("POST", f"{base}/versions/defaut", "j", {"version": va["id"]})
        verifier("poser une version agent comme défaut fonctionne (200)", st == 200, f"HTTP {st} {rep}")
        st, rep = requete("POST", f"{base}/versions/defaut", "j", {"version": vs["id"]})
        verifier("une version sous-agent refusée comme version par défaut (400)",
                 st == 400, f"HTTP {st} {rep}")
        st, rep = requete("POST", f"{base}/versions/{va['id']}/edition", "j", {
            "nom": "conv", "agent": "assistant", "outil": "openai_compat",
            "modele": "", "catalogue": "sous-agent"})
        verifier("basculer la version par défaut en sous-agent est refusé (400)",
                 st == 400, f"HTTP {st} {rep}")
        st, rep = requete("POST", f"{base}/sessions", "j", {"version": va["id"]})
        verifier("POST /sessions sur la version par défaut reste vert après ces refus",
                 st == 201, f"HTTP {st} {rep}")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
