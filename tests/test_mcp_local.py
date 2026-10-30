"""Les MCP lancés avec les vraies valeurs de la machine, jamais celles du gabarit.

Retour d'usage du 2026-10-29 : sur une version « claude » avec `searxng` et
`coffre-parent` cochés, le modèle n'a pu se servir d'aucun des deux. L'interface
lançait le gabarit publié `OBSIA/IA/MCP/mcp.example.json`, dont les valeurs sont
des exemples (`https://searxng.example.tld`, « /chemin/absolu/vers/Mon coffre »).

Ce que cette suite prouve :

  1. Un fichier local hors dépôt, `<données>/mcp.local.json`, remplace l'entrée
     du gabarit pour son nom ; les autres restent celles du gabarit.
  2. Une entrée qui garde une valeur d'exemple est **dite** : le module MCP
     l'éprouve en échec en nommant la valeur et le fichier à régler…
  3. … et une version qui la coche ne l'envoie pas à l'agent, sans la décocher
     (ce n'est pas une disparition) ; le tour le dit — un outil cassé envoyé en
     silence est pire qu'un outil absent.
  4. L'outil de l'interface (`proposer-un-sous-agent`) n'est pas concerné : son
     jeton est posé par l'interface elle-même.
  5. Un fichier local illisible, ou une entrée qui n'est pas un objet, est
     nommé — fichier et entrée —, jamais avalé.
  6. Une entrée locale partielle **complète** le gabarit (`env` fusionné) ;
     une entrée sans commande est dite à régler, pas envoyée vide.
  7. Ce qui est dit cite des **champs**, jamais des valeurs : une valeur peut
     mêler un exemple et un vrai secret.
  8. Bout à bout : un vrai tour d'une version qui coche un MCP à régler le
     dit au fil, une fois — pas à chaque message.

Usage : python3 tests/test_mcp_local.py
"""

import json
import os
import shutil
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-mcp-local-")
coffre, donnees = os.path.join(racine, "coffre"), os.path.join(racine, "donnees")
fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
agents = os.path.join(coffre, "OBSIA", "IA", "agents")
for d in (fiches, agents, donnees):
    os.makedirs(d)
for nom in ("searxng", "coffre-parent", "chrome-devtools", "proposer-un-sous-agent"):
    with open(os.path.join(fiches, f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {nom}\ndescription: {nom}\ntransport: stdio\npermission: normal\n---\n")
with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
    json.dump({"mcpServers": {
        "searxng": {"type": "stdio", "command": "python3", "args": ["-m", "x"], "env": {"SEARXNG_URL": "https://searxng.example.tld", "SEARXNG_LANGUE": "fr"}},
        "coffre-parent": {"type": "stdio", "command": "python3", "args": ["/chemin/absolu/vers/Mon coffre"]},
        "chrome-devtools": {"type": "stdio", "command": "python3", "args": ["--headless=true"]},
        "proposer-un-sous-agent": {"type": "http", "url": "http://127.0.0.1:8081/mcp", "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}},
    }}, f)
with open(os.path.join(agents, "administrateur.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: administrateur\ndescription: admin\nread_only: false\nmcp:\n  - searxng\n  - coffre-parent\n  - chrome-devtools\n  - proposer-un-sous-agent\n---\n\nAdmin.\n")
with open(os.path.join(donnees, "mcp.local.json"), "w", encoding="utf-8") as f:
    json.dump({"mcpServers": {"searxng": {"type": "stdio", "command": "python3", "args": ["-m", "x"],
                                          "env": {"SEARXNG_URL": "http://vraie-adresse:8888"}}}}, f)

os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_DATA": donnees})
from obsia_ui import config, mcp, server  # noqa: E402


def ecrire_local(contenu):
    with open(os.path.join(donnees, "mcp.local.json"), "w", encoding="utf-8") as f:
        f.write(contenu if isinstance(contenu, str) else json.dumps(contenu))


try:
    cfg = config.charger()
    serveurs = {s.nom: s for s in mcp.lister(coffre, donnees)}
    verifier("le fichier local complète l'entrée du gabarit",
             serveurs["searxng"].lancement["env"]["SEARXNG_URL"] == "http://vraie-adresse:8888"
             and serveurs["searxng"].lancement["command"] == "python3", str(serveurs["searxng"].lancement))
    verifier("les autres entrées restent celles du gabarit",
             serveurs["chrome-devtools"].lancement["args"] == ["--headless=true"])
    verifier("l'entrée locale n'a plus rien à régler", mcp.marque_places(serveurs["searxng"]) == [])
    mp = mcp.marque_places(serveurs["coffre-parent"])
    verifier("une valeur d'exemple est repérée par son champ", mp == ["args[0]"], str(mp))
    ok, raison = mcp.eprouver(serveurs["coffre-parent"])
    verifier("le module MCP l'éprouve en échec, en nommant le champ et le fichier",
             ok is False and "args[0]" in raison and "mcp.local.json" in raison, raison)
    verifier("… sans citer la valeur ni le chemin absolu du dossier de données",
             "/chemin/absolu" not in raison and donnees not in raison, raison)
    verifier("un serveur sans valeur d'exemple s'éprouve comme avant", mcp.eprouver(serveurs["chrome-devtools"])[0] is True)
    verifier("l'outil de l'interface n'est pas concerné (son jeton est posé par elle)",
             mcp.marque_places(serveurs["proposer-un-sous-agent"]) == [])

    # Un secret voisin d'un exemple dans la même valeur ne sort pas.
    ecrire_local({"mcpServers": {"searxng": {"env": {"SEARXNG_URL": "https://moi:SECRET-42@searxng.example.tld/"}}}})
    s2 = {s.nom: s for s in mcp.lister(coffre, donnees)}["searxng"]
    raison = mcp.eprouver(s2)[1]
    verifier("une valeur mixte (exemple + secret) est dite par son champ, le secret n'est pas recopié",
             "env.SEARXNG_URL" in raison and "SECRET-42" not in raison, raison)

    # Entrées locales partielles ou vides : elles complètent, elles ne vident pas.
    ecrire_local({"mcpServers": {"searxng": {}}})
    s3 = {s.nom: s for s in mcp.lister(coffre, donnees)}["searxng"]
    ecrire_local({"mcpServers": {"searxng": {"env": {"SEARXNG_URL": "http://vraie-adresse:8888"}}}})
    s_env = {s.nom: s for s in mcp.lister(coffre, donnees)}["searxng"]
    verifier("une entrée locale qui ne donne qu'une variable garde les autres du gabarit",
             s_env.lancement["env"] == {"SEARXNG_URL": "http://vraie-adresse:8888", "SEARXNG_LANGUE": "fr"}, str(s_env.lancement))
    ecrire_local({"mcpServers": {"searxng": {}}})
    verifier("une entrée locale vide garde le gabarit (et donc son exemple, dit)",
             s3.lancement["command"] == "python3" and mcp.marque_places(s3) == ["env.SEARXNG_URL"], str(mcp.marque_places(s3)))
    ecrire_local({"mcpServers": {"searxng": {"command": ""}}})
    s4 = {s.nom: s for s in mcp.lister(coffre, donnees)}["searxng"]
    verifier("une entrée sans commande est dite à régler, pas envoyée vide",
             "command (absent)" in mcp.marque_places(s4), str(mcp.marque_places(s4)))

    for contenu, libelle in (({"mcpServers": {"searxng": "python3 -m x"}}, "une chaîne"),
                             ({"mcpServers": {"searxng": None}}, "null"),
                             ("{ pas du json", "du texte illisible")):
        ecrire_local(contenu)
        try:
            mcp.lister(coffre, donnees)
            verifier(f"une entrée locale qui est {libelle} est nommée", False, "aucune erreur levée")
        except mcp.McpIllisible as exc:
            nomme = "mcp.local.json" in str(exc) and (libelle == "du texte illisible" or "searxng" in str(exc))
            verifier(f"une entrée locale qui est {libelle} est nommée (fichier et entrée)", nomme, str(exc))

    # Le dossier de données passé l'emporte sur l'environnement.
    ailleurs = tempfile.mkdtemp(dir=racine)
    with open(os.path.join(ailleurs, "mcp.local.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {"coffre-parent": {"args": ["/vrai/coffre"]}}}, f)
    s5 = {s.nom: s for s in mcp.lister(coffre, ailleurs)}["coffre-parent"]
    verifier("lister lit le fichier du dossier de données qu'on lui passe", s5.lancement["args"] == ["/vrai/coffre"], str(s5.lancement))
    ecrire_local({"mcpServers": {"searxng": {"env": {"SEARXNG_URL": "http://vraie-adresse:8888"}}}})

    version = {"agent": "administrateur", "mcp": ["searxng", "coffre-parent", "chrome-devtools", "proposer-un-sous-agent"]}
    valides, disparus, a_regler = server._mcp_de_version_detail(cfg, version)
    noms = sorted(s.nom for s in valides)
    verifier("une version n'envoie que les MCP réellement configurés",
             noms == ["chrome-devtools", "proposer-un-sous-agent", "searxng"], str(noms))
    verifier("le MCP à régler n'est pas compté disparu (sa coche reste)", "coffre-parent" not in disparus, str(disparus))
    verifier("il est dit à régler, avec le champ et le fichier",
             list(a_regler) == ["coffre-parent"] and "args[0]" in a_regler["coffre-parent"], str(a_regler))
    v_non_declare = {"agent": "administrateur", "mcp": ["inconnu-du-coffre"]}
    _, d2, r2 = server._mcp_de_version_detail(cfg, v_non_declare)
    verifier("un MCP disparu n'est pas aussi dit « à régler » (un seul message)", "inconnu-du-coffre" in d2 and not r2, f"{d2} {r2}")

    # -- bout à bout : un vrai tour le dit, une fois ----------------------------
    import contextlib, http.client, io, threading, time
    binaires = os.path.join(racine, "bin")
    os.makedirs(binaires)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)
    os.environ.update({"OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0", "HOME": racine,
                       "PATH": binaires + os.pathsep + os.environ.get("PATH", "")})
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data, headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse(); brut = r.read().decode(); conn.close()
        return json.loads(brut) if brut.startswith(("{", "[")) else {}

    def tour(sid, texte):
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        for _ in range(300):
            tours = appel("GET", f"/sessions/{sid}").get("tours", [])
            if tours and tours[-1].get("instruction") == texte and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    try:
        v = appel("POST", "/versions", {"nom": "admin (oc)", "agent": "administrateur", "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v['id']}/mcp", {"mcp": ["coffre-parent", "chrome-devtools"]})
        sess = appel("POST", "/sessions", {"version": v["id"]})
        t1, t2 = tour(sess["id"], "Un."), tour(sess["id"], "Deux.")
        avis1, avis2 = " ".join(t1.get("avis") or []), " ".join(t2.get("avis") or [])
        verifier("un vrai tour dit au fil le MCP non envoyé, avec son champ",
                 "coffre-parent" in avis1 and "non envoyé" in avis1 and "args[0]" in avis1, f"{avis1!r} {t1.get('erreur')!r}")
        verifier("… une seule fois : le message suivant ne le répète pas", "coffre-parent" not in avis2, avis2)
        coche = next((x for x in appel("GET", "/versions").get("versions", []) if x["id"] == v["id"]), {})
        verifier("et la coche reste sur la version", "coffre-parent" in (coche.get("mcp") or []), str(coche))
    finally:
        srv.shutdown(); srv.server_close()
finally:
    shutil.rmtree(racine, ignore_errors=True)

print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
sys.exit(1 if ECHECS else 0)
