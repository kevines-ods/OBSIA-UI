"""Les variables transmises à un agent ACP : une liste permise (2026-12-25).

L'interface retirait ses propres réglages (`OBSIA_UI_*`) et transmettait tout le
reste : un secret rangé dans le fichier commun, sans rapport avec l'agent, lui
parvenait. Un agent ne reçoit plus que des variables connues : celles du système,
celles de son propre fournisseur, et celles que `OBSIA_UI_ENV_AGENTS` nomme.
"""
import json
import os
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


from obsia_ui.providers.acp import AcpProvider  # noqa: E402

dossier = tempfile.mkdtemp(prefix="obsia-variables-agents-")
faux = os.path.join(dossier, "faux-pont")
releve = os.path.join(dossier, "noms.json")
# Le faux pont note les NOMS reçus, jamais une valeur : lancé depuis une vraie
# session, ce test verrait passer de vrais secrets.
with open(faux, "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport json, os, sys\n"
            f"json.dump(sorted(os.environ), open({releve!r}, 'w'))\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(faux, 0o755)
for binaire in ("claude", "claude-agent-acp", "vibe", "vibe-acp", "opencode"):
    os.symlink(faux, os.path.join(dossier, binaire))

ETRANGERES = ("SERVICE_FACTICE_TOKEN", "NUAGE_FACTICE_APP_PASSWORD", "ALERTE_FACTICE_JETON",
              "SERVICE_FACTICE_API_KEY", "REGLAGE_FACTICE", "OBSIA_UI_TOKEN",
              "SSH_AUTH_SOCK", "GITHUB_TOKEN")
PROPRES = {"claude": "ANTHROPIC_API_KEY", "vibe": "MISTRAL_API_KEY", "opencode": "OPENCODE_CONFIG_CONTENT"}
SYSTEME = ("PATH", "HOME", "LANG", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "OBSIA_VAULT_PATH")

os.environ["PATH"] = dossier + os.pathsep + os.environ["PATH"]
os.environ.pop("OBSIA_UI_ENV_AGENTS", None)
for nom in ETRANGERES + SYSTEME[2:]:
    os.environ[nom] = "valeur-factice"
for nom in PROPRES.values():
    os.environ[nom] = "{}"


def noms_recus(agent):
    if os.path.exists(releve):
        os.unlink(releve)
    options = {"argv_pont": [faux]} if agent == "claude" else {}
    fournisseur = AcpProvider(agent, dossier_travail=dossier, **options)
    list(fournisseur.repondre("Tu es un test.", "Bonjour."))
    fournisseur.fermer()
    with open(releve, encoding="utf-8") as f:
        return set(json.load(f))


for agent, propre in PROPRES.items():
    noms = noms_recus(agent)
    fuites = sorted(noms & set(ETRANGERES))
    verifier(f"{agent} : aucune variable étrangère ne lui parvient", not fuites, fuites)
    manquent = sorted(set(SYSTEME) - noms)
    verifier(f"{agent} : les variables du système lui parviennent", not manquent, manquent)
    verifier(f"{agent} : celle de son fournisseur aussi", propre in noms)
    autres = sorted(noms & (set(PROPRES.values()) - {propre}))
    verifier(f"{agent} : celles des autres agents, non", not autres, autres)

# --- le réglage qui en ajoute ---------------------------------------------------
os.environ["OBSIA_UI_ENV_AGENTS"] = " REGLAGE_FACTICE, NUAGE_FACTICE_* ,OBSIA_UI_TOKEN,OBSIA_UI_*,*"
noms = noms_recus("vibe")
verifier("un nom listé dans OBSIA_UI_ENV_AGENTS est transmis", "REGLAGE_FACTICE" in noms)
verifier("un préfixe terminé par * aussi", "NUAGE_FACTICE_APP_PASSWORD" in noms)
verifier("« * » seul n'ouvre pas tout", "SERVICE_FACTICE_TOKEN" not in noms)
verifier("un réglage de l'interface ne passe jamais, même listé",
         not [n for n in noms if n.startswith("OBSIA_UI_")])

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
