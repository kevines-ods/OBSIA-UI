"""Les jetons des MCP hors de la ligne de commande de claude (2026-12-16).

Le pont `claude-agent-acp` recopie les `mcpServers` reçus dans `--mcp-config`,
sur la ligne de commande de claude : `ps` y lisait les jetons des MCP. Pour le
pont claude, chaque valeur `env` et `headers` devient `${OBSIA_MCP_SECRET_n}`,
et la vraie valeur part dans l'environnement du pont. L'URL d'un MCP HTTP aussi
(2026-12-17) : celle de l'outil de l'interface porte la clé de la conversation
(`/mcp-interface/<clé>`), et claude développe `${…}` dans `url` (mesuré). Les autres ponts ne
développent pas forcément `${…}` : ils reçoivent les valeurs telles quelles.
"""
import json
import os
import sys
import tempfile

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


from obsia_ui import mcp  # noqa: E402

# Lancé depuis une session d'agent, le test hériterait des vraies variables
# (2026-12-17 : le faux pont les a écrites dans son journal, et l'échec les a
# affichées) : aucune ne doit lui parvenir.
for variable in [v for v in os.environ if v.startswith(mcp.PREFIXE_SECRET)]:
    del os.environ[variable]

STDIO = {"name": "outil-local", "command": "npx", "args": ["-y", "outil"],
         "env": [{"name": "API_KEY", "value": "cle-factice-1"}, {"name": "VIDE", "value": ""},
                 {"name": "DEJA", "value": "${AUTRE}"}]}
HTTP = {"name": "outil-distant", "type": "http", "url": "https://exemple.invalid/mcp/cle-factice-3",
        "headers": [{"name": "Authorization", "value": "Bearer jeton-factice-2"}]}
SERVEURS = [STDIO, HTTP]
AVANT = json.dumps(SERVEURS)

# --- la traduction ----------------------------------------------------------
masques, secrets = mcp.masquer_pour_claude(SERVEURS)
texte = json.dumps(masques)
verifier("les valeurs secrètes ne figurent plus dans les entrées", "factice" not in texte, texte)
verifier("chaque valeur devient une variable à développer",
         masques[0]["env"][0]["value"] == "${OBSIA_MCP_SECRET_1}"
         and masques[1]["headers"][0]["value"] == "${OBSIA_MCP_SECRET_2}", texte)
verifier("l'URL d'un MCP HTTP devient une variable à développer",
         masques[1]["url"] == "${OBSIA_MCP_SECRET_3}", texte)
verifier("les variables portent les vraies valeurs",
         secrets == {"OBSIA_MCP_SECRET_1": "cle-factice-1", "OBSIA_MCP_SECRET_2": "Bearer jeton-factice-2",
                     "OBSIA_MCP_SECRET_3": "https://exemple.invalid/mcp/cle-factice-3"}, secrets)
verifier("une valeur vide ou déjà à développer reste telle quelle",
         masques[0]["env"][1]["value"] == "" and masques[0]["env"][2]["value"] == "${AUTRE}", masques[0]["env"])
verifier("noms, commande, arguments et type ne changent pas",
         [e["name"] for e in masques[0]["env"]] == ["API_KEY", "VIDE", "DEJA"]
         and masques[0]["command"] == "npx" and masques[0]["args"] == ["-y", "outil"]
         and masques[1]["type"] == "http", texte)
deja, _ = mcp.masquer_pour_claude([{"name": "d", "type": "http", "url": "${MON_URL}"}, {"name": "v", "type": "http", "url": ""}])
verifier("une URL vide ou déjà à développer reste telle quelle",
         deja[0]["url"] == "${MON_URL}" and deja[1]["url"] == "", deja)
verifier("les entrées reçues ne sont pas modifiées", json.dumps(SERVEURS) == AVANT)

# --- ce que le pont reçoit réellement -----------------------------------------
from obsia_ui.providers.acp import AcpProvider  # noqa: E402

dossier = tempfile.mkdtemp(prefix="obsia-jetons-mcp-")
journal = os.path.join(dossier, "journal-acp.jsonl")
dossier_bin = os.path.join(dossier, "bin")
os.makedirs(dossier_bin)
faux = os.path.join(dossier_bin, "faux-pont")
with open(faux, "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(faux, 0o755)
# claude aussi : la CI ne l'a pas, et le fournisseur cherche l'agent sur le PATH
# avant de lancer `argv_pont`.
for nom_binaire in ("vibe", "vibe-acp", "claude", "claude-agent-acp"):
    os.symlink(faux, os.path.join(dossier_bin, nom_binaire))
os.environ["PATH"] = dossier_bin + os.pathsep + os.environ["PATH"]
os.environ["FAKE_ACP_JOURNAL"] = journal
os.environ["FAKE_ACP_JOURNAL_ENV"] = "1"


def recu_par(fournisseur):
    if os.path.exists(journal):
        os.unlink(journal)
    list(fournisseur.repondre("Tu es un test.", "Bonjour."))
    fournisseur.fermer()
    with open(journal, encoding="utf-8") as f:
        lignes = [json.loads(ligne) for ligne in f if ligne.strip()]
    return next((l for l in lignes if "mcpServers" in l), {})


params = recu_par(AcpProvider("claude", dossier_travail=dossier, serveurs_mcp=SERVEURS, argv_pont=[faux]))
recus = params.get("mcpServers")
verifier("pont claude : session/new ne porte aucune valeur secrète",
         recus is not None and "factice" not in json.dumps(recus), recus)
verifier("pont claude : il reçoit les entrées masquées", recus == masques, recus)
verifier("pont claude : son environnement porte les vraies valeurs", params.get("_env_mcp") == secrets,
         params.get("_env_mcp"))

params = recu_par(AcpProvider("vibe", dossier_travail=dossier, serveurs_mcp=SERVEURS))
verifier("autre pont : les valeurs arrivent telles quelles, rien dans l'environnement",
         params.get("mcpServers") == SERVEURS and not params.get("_env_mcp"), params)

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
