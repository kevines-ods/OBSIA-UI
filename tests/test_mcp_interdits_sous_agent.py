"""Un sous-agent ne lance pas de sous-agent (2026-11-16).

Demande de l'utilisateur : pour une version du catalogue « sous-agent », les
MCP `proposer-un-sous-agent` et `modele-local` sont refusés côté serveur à la
coche, grisés avec leur raison dans le formulaire, et une version qui les
aurait cochés ne les lit plus — la carte du tour non plus, et le lancement
n'en transmet aucun. La liste des interdits vit en un seul endroit.

  1. La liste des interdits est unique : `sous_agents.INTERDITS_SOUS_AGENT`
     porte `proposer-un-sous-agent` et `modele-local`, et `sans_interdits`
     filtre.
  2. À la coche (`POST /versions/<id>/mcp`), un interdit sur une version
     sous-agent est refusé (400) avec la raison ; un MCP ordinaire reste
     cochable ; une version d'`agent` garde l'interdit déjà refusé pour son
     autre raison (posé par l'interface).
  3. L'édition et le renommage ne créent pas de trou : l'interdit refusé
     à l'édition comme à la création (même route de coche).
  4. Une version sous-agent lue par `GET /versions` ne montre jamais les
     interdits cochés — même écrits à la main dans versions.json — et les
     dit dans `mcp_interdits`, avec la raison ; ses `mcp_proposes` les
     montrent grisés.
  5. Le formulaire avant enregistrement (`GET /versions/mcp?...&catalogue=
     sous-agent`) reçoit les interdits grisés avec leur raison ; sans le
     paramètre, ils restent cochables.
  6. Le lancement d'un sous-agent n'en transmet aucun : la carte du tour
     filtre par la même liste, et le départ part de `serveurs = []` —
     vérifiés dans le source lu ici (test de lecture du chemin, éprouvé
     par la suite de lancement qui l'exécute).
  7. Le nom déjà pris (création et édition) est refusé côté serveur avec
     « Une version s'appelle déjà » — l'alerte près du champ est l'affaire
     de la suite de page.

Usage : python3 tests/test_mcp_interdits_sous_agent.py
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
name: assistant
description: Agent de test.
read_only: true
mcp:
  - modele-local
  - searxng
---

# assistant de test
"""


def main():
    racine = tempfile.mkdtemp(prefix="obsia-interdits-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(agents)
    os.makedirs(os.path.join(fiches))
    os.makedirs(donnees)
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)
    with open(os.path.join(fiches, "modele-local.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: mcp\nname: modele-local\ndescription: Modèle local.\ntransport: stdio\npermission: normal\n---\n\n# modele-local\n")
    with open(os.path.join(fiches, "searxng.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: mcp\nname: searxng\ndescription: Recherche.\ntransport: stdio\npermission: elevated\n---\n\n# searxng\n")
    # Les deux MCP configurés dans le gabarit : cochables pour un agent.
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            "modele-local": {"type": "stdio", "command": "python3", "args": ["-m", "modele_local"]},
            "searxng": {"type": "stdio", "command": "python3", "args": ["-m", "searxng"]},
        }}, f)
    # Un faux binaire opencode pour que acp:opencode soit un outil connu.
    bin = os.path.join(racine, "bin")
    os.makedirs(bin)
    with open(os.path.join(bin, "opencode"), "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(os.path.join(bin, "opencode"), 0o755)

    # -- 1. la liste unique -------------------------------------------------
    from obsia_ui import sous_agents
    verifier("les interdits sont les deux nommés, liste unique",
             sous_agents.INTERDITS_SOUS_AGENT == ("proposer-un-sous-agent", "modele-local"),
             str(sous_agents.INTERDITS_SOUS_AGENT))
    verifier("l'outil de l'interface en fait partie",
             sous_agents.NOM_OUTIL_MCP in sous_agents.INTERDITS_SOUS_AGENT)
    verifier("sans_interdits retire exactement les interdits",
             sous_agents.sans_interdits(["modele-local", "searxng", "proposer-un-sous-agent"]) == ["searxng"])
    verifier("la raison dit qu'un sous-agent ne lance pas de sous-agent",
             "sous-agent ne" in sous_agents.raison_interdit_au_sous_agent("modele-local"),
             sous_agents.raison_interdit_au_sous_agent("modele-local"))

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": bin + os.pathsep + os.environ.get("PATH", ""),
    })
    from obsia_ui import config, server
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
        # Deux versions : une de chaque catalogue, sur un pont ACP.
        st, v_sous = requete("POST", f"{base}/versions", "j", {
            "nom": "sous", "agent": "assistant", "outil": "acp:opencode",
            "modele": "", "niveau": "confiance", "catalogue": "sous-agent"})
        verifier("version sous-agent créée", st == 201, f"HTTP {st} {v_sous}")
        st, v_agent = requete("POST", f"{base}/versions", "j", {
            "nom": "conv", "agent": "assistant", "outil": "acp:opencode",
            "modele": "", "niveau": "prudent", "catalogue": "agent"})
        verifier("version agent créée", st == 201, f"HTTP {st} {v_agent}")

        # -- 2. le refus a lieu à la coche ------------------------------------
        for interdit in ("proposer-un-sous-agent", "modele-local"):
            st, r = requete("POST", f"{base}/versions/{v_sous['id']}/mcp", "j", {"mcp": [interdit]})
            verifier(f"cocher « {interdit} » sur une version sous-agent : refusé",
                     st == 400 and "ne le porte pas" in r.get("erreur", ""),
                     f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sous['id']}/mcp", "j",
                       {"mcp": ["searxng", "modele-local"]})
        verifier("un interdit dans une liste mixte refuse la liste entière",
                 st == 400 and "ne le porte pas" in r.get("erreur", ""), f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sous['id']}/mcp", "j", {"mcp": ["searxng"]})
        verifier("un MCP ordinaire reste cochable sur un sous-agent",
                 st == 200 and r.get("mcp") == ["searxng"], f"HTTP {st} {r}")

        # -- 3. le nom déjà pris (création puis édition) ----------------------
        st, r = requete("POST", f"{base}/versions", "j", {
            "nom": "sous", "agent": "assistant", "outil": "acp:opencode",
            "modele": "", "niveau": "confiance", "catalogue": "sous-agent"})
        verifier("créer un nom déjà pris est refusé avec la phrase du serveur",
                 st == 400 and "Une version s'appelle déjà" in r.get("erreur", ""),
                 f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sous['id']}/edition", "j", {
            "nom": "conv", "agent": "assistant", "outil": "acp:opencode",
            "modele": "", "niveau": "confiance", "catalogue": "sous-agent"})
        verifier("éditer vers un nom déjà pris est refusé aussi",
                 st == 400 and "Une version s'appelle déjà" in r.get("erreur", ""),
                 f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sous['id']}/renommage", "j", {"nom": "conv"})
        verifier("renommer vers un nom déjà pris est refusé aussi",
                 st == 400 and "Une version s'appelle déjà" in r.get("erreur", ""),
                 f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sous['id']}/renommage", "j", {"nom": "sous (bis)"})
        verifier("renommer vers un nom libre passe (200)",
                 st == 200 and r.get("nom") == "sous (bis)", f"HTTP {st} {r}")

        # -- 4. une version qui les portait déjà ne les lit plus --------------
        # Écrite à la main dans versions.json : le registre garde l'histoire,
        # aucune lecture ne doit les rendre.
        chemin_versions = os.path.join(donnees, "versions.json")
        with open(chemin_versions, encoding="utf-8") as f:
            contenu = json.load(f)
        for v in contenu["versions"]:
            if v.get("catalogue") == "sous-agent":
                v["mcp"] = ["modele-local", "searxng"]
        with open(chemin_versions, "w", encoding="utf-8") as f:
            json.dump(contenu, f)
        st, listing = requete("GET", f"{base}/versions", "j")
        la = next((v for v in listing["versions"] if v["id"] == v_sous["id"]), {})
        verifier("la version sous-agent ne montre jamais les interdits cochés",
                 la.get("mcp") == ["searxng"], f"{la.get('mcp')}")
        verifier("les interdits passés sont dits, avec la raison",
                 [i.get("nom") for i in la.get("mcp_interdits", [])] == ["modele-local"]
                 and "ne le porte pas" in (la.get("mcp_interdits") or [{}])[0].get("raison", ""),
                 f"{la.get('mcp_interdits')}")
        grisage = {p["nom"]: p for p in la.get("mcp_proposes", [])}
        verifier("le formulaire grille l'interdit, case par case",
                 grisage.get("modele-local", {}).get("configurable") is False
                 and "ne le porte pas" in grisage.get("modele-local", {}).get("raison", ""),
                 f"{grisage.get('modele-local')}")
        verifier("un MCP ordinaire reste cochable dans les propositions",
                 grisage.get("searxng", {}).get("configurable") is True, f"{grisage.get('searxng')}")

        # Sans le paramètre catalogue, les propositions restent cochables :
        # le formulaire d'une version d'agent n'a pas à changer.
        st, prop_agent = requete(
            "GET", f"{base}/versions/mcp?agent=assistant&outil=acp:opencode", "j")
        grisage = {p["nom"]: p for p in prop_agent.get("mcp_proposes", [])}
        verifier("sans catalogue, modele-local reste cochable en proposition",
                 grisage.get("modele-local", {}).get("configurable") is True,
                 f"{grisage.get('modele-local')}")
        st, prop_sous = requete(
            "GET", f"{base}/versions/mcp?agent=assistant&outil=acp:opencode&catalogue=sous-agent", "j")
        grisage = {p["nom"]: p for p in prop_sous.get("mcp_proposes", [])}
        verifier("avec catalogue=sous-agent, l'interdit arrive grisé avec sa raison",
                 grisage.get("modele-local", {}).get("configurable") is False
                 and "ne le porte pas" in grisage.get("modele-local", {}).get("raison", ""),
                 f"{grisage.get('modele-local')}")

        # Une version d'agent : l'interdit de proposer-un-sous-agent reste
        # refusé pour sa raison propre (posé par l'interface à l'ouverture
        # d'une conversation, pas par une coche).
        st, r = requete("POST", f"{base}/versions/{v_agent['id']}/mcp", "j",
                        {"mcp": ["proposer-un-sous-agent"]})
        verifier("une version d'agent ne coche pas plus proposer-un-sous-agent",
                 st == 400, f"HTTP {st} {r}")

        # -- 6. le chemin du lancement ne transmet rien ------------------------
        with open(os.path.normpath(os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "..", "obsia_ui",
                "gestionnaire", "agents.py")), encoding="utf-8") as f:
            source_agents = f.read()
        verifier("la carte du tour filtre par la même liste",
                 "sous_agents.sans_interdits(v.get(\"mcp\", []))" in source_agents,
                 "la carte du tour n'appelle pas sans_interdits")
        transmission = source_agents.find("serveurs = []")
        verifier("le lancement part toujours de serveurs = [] — rien n'est transmis",
                 transmission != -1 and "serveurs_mcp=serveurs" in source_agents,
                 "le chemin du lancement a changé : le relire")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        import shutil
        shutil.rmtree(racine, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        return 1
    print("Interdits aux sous-agents : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(issue if issue else (1 if ECHECS else 0))
