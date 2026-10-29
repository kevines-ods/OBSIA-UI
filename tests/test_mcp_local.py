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
  5. Un fichier local illisible est nommé, jamais avalé.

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
        "searxng": {"type": "stdio", "command": "python3", "args": ["-m", "x"], "env": {"SEARXNG_URL": "https://searxng.example.tld"}},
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

try:
    cfg = config.charger()
    serveurs = {s.nom: s for s in mcp.lister(coffre)}
    verifier("le fichier local remplace l'entrée du gabarit",
             serveurs["searxng"].lancement["env"]["SEARXNG_URL"] == "http://vraie-adresse:8888", str(serveurs["searxng"].lancement))
    verifier("les autres entrées restent celles du gabarit",
             serveurs["chrome-devtools"].lancement["args"] == ["--headless=true"])
    verifier("l'entrée locale ne garde aucune valeur d'exemple", mcp.marque_places(serveurs["searxng"]) == [])
    mp = mcp.marque_places(serveurs["coffre-parent"])
    verifier("une valeur d'exemple est repérée", mp == ["/chemin/absolu/vers/Mon coffre"], str(mp))
    ok, raison = mcp.eprouver(serveurs["coffre-parent"])
    verifier("le module MCP l'éprouve en échec, en nommant la valeur et le fichier à régler",
             ok is False and "/chemin/absolu/vers/Mon coffre" in raison and "mcp.local.json" in raison, raison)
    verifier("un serveur sans valeur d'exemple s'éprouve comme avant", mcp.eprouver(serveurs["chrome-devtools"])[0] is True)
    verifier("l'outil de l'interface n'est pas concerné (son jeton est posé par elle)",
             mcp.marque_places(serveurs["proposer-un-sous-agent"]) == [])

    version = {"agent": "administrateur", "mcp": ["searxng", "coffre-parent", "chrome-devtools", "proposer-un-sous-agent"]}
    valides, disparus = server._mcp_de_version(cfg, version)
    noms = sorted(s.nom for s in valides)
    verifier("une version n'envoie que les MCP réellement configurés",
             noms == ["chrome-devtools", "proposer-un-sous-agent", "searxng"], str(noms))
    verifier("le MCP à valeur d'exemple n'est pas compté disparu (sa coche reste)", "coffre-parent" not in disparus, str(disparus))
    a_regler = server._mcp_a_regler(cfg, version)
    verifier("il est dit à régler, avec la valeur et le fichier",
             list(a_regler) == ["coffre-parent"] and "mcp.local.json" in a_regler["coffre-parent"], str(a_regler))

    with open(os.path.join(donnees, "mcp.local.json"), "w", encoding="utf-8") as f:
        f.write("{ pas du json")
    try:
        mcp.lister(coffre)
        verifier("un fichier local illisible est nommé", False, "aucune erreur levée")
    except mcp.McpIllisible as exc:
        verifier("un fichier local illisible est nommé", "mcp.local.json" in str(exc), str(exc))
finally:
    shutil.rmtree(racine, ignore_errors=True)

print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
sys.exit(1 if ECHECS else 0)
