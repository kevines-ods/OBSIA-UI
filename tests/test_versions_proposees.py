"""T5, lot 2 (2026-11-05) : l'outil dit quelles versions il peut lancer.

La mesure du 2026-11-05 (carnet `2026-11-05-OBSIA-UI-t5-consigne-delegation.md`)
a montré que l'outil `proposer_sous_agent` **est** exposé aux trois harnais, et
que ce qui manque est ce qu'il dit de lui-même : son paramètre `version` est une
chaîne libre, sans la liste des versions qui existent. Claude, dans la session de
Kev, l'a dit sans détour — « je ne vois pas les versions d'agent ».

Ces critères tiennent la correction :

- `tools/list` porte un `enum` des versions **lançables**, et n'y met jamais une
  version que `sous_agents.lancable` refuse (un outil jamais mesuré) ;
- la description nomme chaque version lançable avec son rôle, sur une ligne ;
- la liste est figée à l'ouverture de la conversation : une version créée après
  coup n'apparaît pas dans cette session-là, mais dans la suivante ;
- un appel qui nomme une version inconnue est **refusé**, et l'erreur cite les
  versions lançables — aucune carte ne s'ouvre pour autant.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}"
          + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


racine = tempfile.mkdtemp(prefix="obsia-version-liste-")
coffre, donnees, binaires = (os.path.join(racine, d) for d in ("coffre", "donnees", "bin"))
evenements = os.path.join(racine, "evenements.jsonl")
journal_acp = os.path.join(racine, "session-new.jsonl")
fichier_appel = os.path.join(racine, "appel.json")
fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, donnees, binaires):
    os.makedirs(d, exist_ok=True)

ROLE = "Relit les changements et cherche ce qui cloche."
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: " + ROLE + "\nread_only: true\n"
            "mcp:\n  - proposer-un-sous-agent\n---\n\nBonjour, je suis l'assistant du coffre.\n")
with open(os.path.join(fiches, "proposer-un-sous-agent.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: mcp\nname: proposer-un-sous-agent\n"
            "description: Proposer à l'utilisateur de confier une tâche à un sous-agent.\n"
            "module: sous-agents\ntype: tool\ntransport: http\npermission: elevated\n---\n\n"
            "# MCP — Proposer un sous-agent\n")
with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
    json.dump({"mcpServers": {"proposer-un-sous-agent": {
        "type": "http", "url": "https://sous-agent.example.tld/mcp",
        "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"},
    }}}, f)

# Le faux harnais : il peut appeler l'outil, mais seulement quand le fichier
# `appel.json` existe — ce qui permet de choisir la session qui essaie une
# version inconnue sans que les précédentes n'appellent rien.
with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_MODELES'] = 'oc/a'\n"
            f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
            f"os.environ['FAKE_ACP_JOURNAL'] = {journal_acp!r}\n"
            f"if not os.environ.get('FAKE_ACP_APPEL') and os.path.exists({fichier_appel!r}):\n"
            f"    os.environ['FAKE_ACP_APPEL'] = open({fichier_appel!r}, encoding='utf-8').read()\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(os.path.join(binaires, "opencode"), 0o755)

os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
                   "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")})
from obsia_ui import config, server, sous_agents  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(
        f"{base}{chemin}?token=j", method=methode,
        data=json.dumps(corps).encode() if corps is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(requete, timeout=60) as r:
        return json.load(r)


def tour(sid, texte):
    avant = len(appel("GET", f"/sessions/{sid}").get("tours", []))
    appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
    for _ in range(600):
        tours = appel("GET", f"/sessions/{sid}").get("tours", [])
        if len(tours) > avant and tours[-1].get("termine"):
            return tours[-1]
        time.sleep(0.05)
    return {}


def mcp(entree, message):
    entetes = {h["name"]: h["value"] for h in entree.get("headers", [])}
    entetes["Content-Type"] = "application/json"
    requete = urllib.request.Request(entree["url"], data=json.dumps(message).encode(), headers=entetes)
    with urllib.request.urlopen(requete, timeout=60) as r:
        brut = r.read()
    return json.loads(brut) if brut else {}


def schema_de(entree):
    """Le `tools/list` réellement servi pour cette conversation."""
    mcp(entree, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-03-26"}})
    mcp(entree, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    reponse = mcp(entree, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    outil = next((o for o in reponse["result"]["tools"] if o["name"] == "proposer_sous_agent"), {})
    return outil.get("inputSchema", {}).get("properties", {}).get("version", {})


def entree_de(session_id, dernier=None):
    """L'entrée MCP que l'interface a donnée à l'agent pour cette conversation."""
    with open(journal_acp, encoding="utf-8") as f:
        lignes = [json.loads(l) for l in f if l.strip()]
    for ligne in reversed(lignes):
        for entree in reversed(ligne.get("mcpServers") or []):
            if entree.get("name") == sous_agents.NOM_OUTIL_MCP:
                return entree
    return {}


def version(nom, outil="acp:opencode"):
    # Cadrage 2026-11-06 : seules les versions du catalogue « sous-agent » sont
    # proposées à `proposer_sous_agent` — la fixture les crée dans ce catalogue.
    creee = appel("POST", "/versions", {"nom": nom, "agent": "assistant", "outil": outil,
                                        "modele": "oc/a", "catalogue": "sous-agent"})
    # 2026-11-16 : un sous-agent ne lance pas de sous-agent — cocher
    # `proposer-un-sous-agent` sur une version du catalogue « sous-agent » est
    # refusé à la coche. La suite le vérifie au lieu de le poser : le refus
    # dit la raison, et la version reste cochable côté conversation.
    refus = None
    try:
        appel("POST", f"/versions/{creee['id']}/mcp", {"mcp": [sous_agents.NOM_OUTIL_MCP]})
    except urllib.error.HTTPError as exc:
        refus = exc
    assert refus is not None and refus.code == 400, \
        f"cocher proposer-un-sous-agent sur « {nom} » : refus 400 attendu"
    return creee


try:
    v = version("lecteur opencode")
    # La conversation s'ouvre sur une version du catalogue « agent » (cadrage
    # 2026-11-06 : une version de sous-agent ne peut pas ouvrir de conversation).
    conv = appel("POST", "/versions", {"nom": "conv", "agent": "assistant",
                                       "outil": "acp:opencode", "modele": "oc/a",
                                       "catalogue": "agent"})
    appel("POST", f"/versions/{conv['id']}/mcp", {"mcp": [sous_agents.NOM_OUTIL_MCP]})
    # Une version d'un outil que `lancable` refuse : inconnue sur un runner sans le
    # binaire, le serveur la refuse déjà à la création (400) — c'est la même barre ;
    # là où elle existe, elle ne doit **pas** entrer dans l'énumération.
    try:
        non_lancable = version("lecteur brume", outil="acp:brume")
        non_lancable_absente = None  # jugé plus bas, contre l'énumération servie
    except urllib.error.HTTPError as refus:
        non_lancable, non_lancable_absente = {}, (
            refus.code == 400 and not sous_agents.lancable({"outil": "acp:brume"})[0]
        )

    # Session 1 : la liste se fige ici.
    s1 = appel("POST", "/sessions", {"version": conv["id"]})
    tour(s1["id"], "Premier message")
    entree1 = entree_de(s1["id"])
    annonce1 = schema_de(entree1)
    valeurs1 = annonce1.get("enum") or []
    verifier(
        "l'énumération du paramètre `version` porte la version lançable",
        v["nom"] in valeurs1,
        json.dumps(annonce1, ensure_ascii=False)[:400],
    )
    verifier(
        "elle ne porte jamais une version que le serveur refuserait de lancer",
        (non_lancable_absente if non_lancable_absente is not None
         else non_lancable["nom"] not in valeurs1)
        and set(valeurs1) <= {v["nom"]},
        json.dumps(valeurs1, ensure_ascii=False)[:300],
    )
    description = str(annonce1.get("description", ""))
    verifier(
        "la description nomme chaque version lançable et son rôle, sur une ligne",
        v["nom"] in description and ROLE.rstrip(".") in description
        and "\n" not in description,
        description[:300],
    )

    # Une version créée après l'ouverture : pas dans cette session, oui dans la suivante.
    tardive = version("lecteur tardif")
    verifier(
        "une version créée après l'ouverture n'apparaît pas dans cette conversation",
        tardive["nom"] not in (schema_de(entree1).get("enum") or []),
        json.dumps(schema_de(entree1).get("enum") or [], ensure_ascii=False)[:300],
    )
    s2 = appel("POST", "/sessions", {"version": conv["id"]})
    tour(s2["id"], "Premier message")
    valeurs2 = schema_de(entree_de(s2["id"])).get("enum") or []
    verifier(
        "… mais la conversation suivante la propose",
        tardive["nom"] in valeurs2,
        json.dumps(valeurs2, ensure_ascii=False)[:300],
    )

    # Une version inconnue est refusée, et l'erreur dit ce qui est lançable.
    with open(fichier_appel, "w", encoding="utf-8") as f:
        json.dump({"tache": "relire ceci", "version": "inconnue"}, f)
    s3 = appel("POST", "/sessions", {"version": conv["id"]})
    dernier = tour(s3["id"], "Propose une relecture")
    texte = str(dernier.get("reponse", ""))
    verifier(
        "un appel qui nomme une version inconnue est refusé, en citant les versions lançables",
        "n'est pas une version d'agent connue" in texte and v["nom"] in texte,
        texte[:400],
    )
    verifier(
        "et aucune carte de sous-agent ne s'ouvre pour autant",
        not dernier.get("sous_agent") and not dernier.get("delegations_non_conduites"),
        json.dumps({k: dernier.get(k) for k in ("sous_agent", "delegations_non_conduites")},
                   ensure_ascii=False)[:300],
    )
except Exception as erreur:  # noqa: BLE001 — une suite qui s'arrête doit le dire
    print(f"[ÉCHEC] la suite s'est arrêtée : {type(erreur).__name__} : {erreur}")
    echecs += 1

sys.exit(1 if echecs else 0)
