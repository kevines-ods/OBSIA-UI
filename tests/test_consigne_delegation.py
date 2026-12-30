"""T5 (2026-11-05) : la délégation passe par l'interface, et la consigne le dit.

Constat de Kev : en session réelle, un agent d'une version opencode a délégué
par l'outil **natif** du harnais (`subagent`) et jamais par
`proposer_sous_agent` — T1 a bien vu la délégation non conduite, mais T2 et T3
ne peuvent pas être éprouvées si l'agent ne passe jamais par l'interface.

La mesure (carnet 2026-11-05-OBSIA-UI-t5-consigne-delegation.md) a montré que
les deux harnais, opencode comme vibe, démarrent bien un serveur MCP fourni par
la session ACP et lui demandent `tools/list` : l'outil **est exposé**, ce qui
manquait est la règle. Ces critères la tiennent :

- elle part en tête du premier message d'une session ACP, une seule fois ;
- elle nomme `proposer_sous_agent` et interdit l'outil du harnais ;
- la fiche de l'agent, elle, ne la porte pas : la règle est de l'interface,
  jamais du coffre ;
- garde-fou : l'outil est bien **annoncé** dans `session/new`.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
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


racine = tempfile.mkdtemp(prefix="obsia-t5-")
coffre, donnees, binaires = (os.path.join(racine, d) for d in ("coffre", "donnees", "bin"))
evenements = os.path.join(racine, "evenements.jsonl")
journal_acp = os.path.join(racine, "session-new.jsonl")
fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, donnees, binaires):
    os.makedirs(d, exist_ok=True)

CORPS_AGENT = "Bonjour, je suis l'assistant du coffre."
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n"
            "mcp:\n  - proposer-un-sous-agent\n---\n\n" + CORPS_AGENT + "\n")

# La fiche de l'outil, telle qu'elle vit dans le coffre : le coffre déclare,
# l'interface sert. L'adresse du gabarit est fictive et l'interface la remplace
# par la sienne — c'est le comportement qu'on veut voir arriver à l'agent.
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

with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_MODELES'] = 'oc/a'\n"
            f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
            f"os.environ['FAKE_ACP_JOURNAL'] = {journal_acp!r}\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(os.path.join(binaires, "opencode"), 0o755)

os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
                   "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")})
from obsia_ui import actions_importantes, config, memoire, server  # noqa: E402
# Bac à sable (2026-11-15) : ces pipelines pilotent de **faux ponts système**
# depuis des dossiers que le vrai bac ne monterait pas. Le bac est prouvé en
# vrai dans `test_bac_sous_agents.py` (murs réels : EROFS hors dossier ouvert,
# ENOENT hors bac, écriture dans le dossier ouvert ; vibe « ask » posé et
# vérifié). Ici ce qui se mesure est le juge, la carte et la file — les murs
# sont neutralisés pour que le faux pont n'ait pas à vivre dans un coffre. Le
# juge, lui, garde sa zone : le dossier ouvert de la version.
from obsia_ui import bac as _bac

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})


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
    with urllib.request.urlopen(requete, timeout=30) as r:
        return json.load(r)


def tour(sid, texte):
    avant = len(appel("GET", f"/sessions/{sid}").get("tours", []))
    appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
    for _ in range(400):
        tours = appel("GET", f"/sessions/{sid}").get("tours", [])
        if len(tours) > avant and tours[-1].get("termine"):
            return tours[-1]
        time.sleep(0.05)
    return {}


def prompts_acp():
    try:
        with open(evenements, encoding="utf-8") as f:
            return [json.loads(l)["texte"] for l in f if '"session/prompt"' in l]
    except FileNotFoundError:
        return []


def serveurs_annonces():
    """Ce que l'agent a réellement reçu dans `session/new`, sur le tuyau."""
    try:
        with open(journal_acp, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except FileNotFoundError:
        return []


try:
    v = appel("POST", "/versions", {
        "nom": "assistant (opencode)", "agent": "assistant", "outil": "acp:opencode",
        "modele": "oc/a",
    })
    appel("POST", f"/versions/{v['id']}/mcp", {"mcp": ["proposer-un-sous-agent"]})
    v = next((x for x in appel("GET", "/versions").get("versions", []) if x["id"] == v["id"]), v)
    s = appel("POST", "/sessions", {"version": v["id"]})
    tour(s["id"], "Premier message")
    tour(s["id"], "Second message")
    p = prompts_acp()

    verifier(
        "ACP : la consigne de délégation part avec le premier message, avant l'instruction",
        len(p) >= 2 and memoire.CONSIGNE_DELEGATION in p[-2]
        and p[-2].index(memoire.CONSIGNE_DELEGATION) < p[-2].index("Premier message"),
        str([x[-120:] for x in p[-2:]]),
    )
    verifier(
        "ACP : elle ne repart pas au second message (une seule fois par session)",
        len(p) >= 2 and memoire.CONSIGNE_DELEGATION not in p[-1],
        str(p[-1][:120]) if p else "aucun message",
    )
    envoyee = p[-2] if len(p) >= 2 else ""
    essais = os.path.expanduser("~/.cache/obsia-essais")
    verifier(
        "la consigne des essais part avec elle, une fois, et nomme un dossier vraiment libre",
        memoire.CONSIGNE_ESSAIS in envoyee and len(p) >= 2 and memoire.CONSIGNE_ESSAIS not in p[-1]
        and "`~/.cache/obsia-essais/`" in memoire.CONSIGNE_ESSAIS and essais in actions_importantes.BROUILLONS,
        envoyee[:200],
    )
    verifier(
        "la consigne nomme `proposer_sous_agent` et interdit l'outil du harnais",
        "proposer_sous_agent" in envoyee
        and "jamais" in envoyee.lower()
        and "harnais" in envoyee.lower(),
        envoyee[:200],
    )
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), encoding="utf-8") as f:
        fiche = f.read()
    verifier(
        "la fiche de l'agent, elle, ne porte pas la règle : elle est de l'interface",
        memoire.CONSIGNE_DELEGATION not in fiche and CORPS_AGENT in fiche,
        fiche[-120:],
    )
    ouverts = serveurs_annonces()
    serveurs = [srv_ for o in ouverts for srv_ in (o.get("mcpServers") or [])]
    annonce = next((x for x in serveurs if x.get("name") == "proposer-un-sous-agent"), None)
    verifier(
        "l'outil est annoncé à l'agent : `proposer-un-sous-agent` dans `session/new`",
        bool(annonce) and str(annonce.get("url", "")).startswith(base),
        str(serveurs)[:300],
    )
except Exception as erreur:  # noqa: BLE001 — une suite qui s'arrête doit le dire
    print(f"[ÉCHEC] la suite s'est arrêtée : {type(erreur).__name__} : {erreur}")
    echecs += 1

sys.exit(1 if echecs else 0)
