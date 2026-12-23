"""Claude demande ses permissions à l'interface (2026-12-23).

Depuis la 0.119, le pont `claude-agent-acp` ouvre ses sessions en mode `auto` :
claude y tranche lui-même ses permissions, et les niveaux de l'interface ne
voient plus passer toutes les demandes. L'interface pose donc le mode `default`
(« Always ask before making changes ») à l'ouverture, pour une conversation
comme pour un sous-agent, avant la première instruction. Un pont qui n'annonce
pas ce mode, ou qui le refuse, ne reçoit aucune instruction.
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


#: Un pont qui note ce qu'il reçoit et annonce les modes qu'on lui donne.
PONT = '''#!{python}
import json, os, sys
modes = json.loads(os.environ["FAUX_MODES"])
def rendre(i, **corps):
    print(json.dumps(dict(jsonrpc="2.0", id=i, **corps)), flush=True)
for ligne in sys.stdin:
    m = json.loads(ligne)
    with open(os.environ["FAUX_JOURNAL"], "a", encoding="utf-8") as f:
        f.write(json.dumps(m) + "\\n")
    methode = m.get("method")
    if methode == "session/new":
        corps = {{"sessionId": "s1"}}
        if modes:
            corps["modes"] = {{"currentModeId": "auto", "availableModes": [{{"id": x}} for x in modes]}}
        rendre(m["id"], result=corps)
    elif methode == "session/set_mode" and os.environ.get("FAUX_REFUS"):
        rendre(m["id"], error={{"code": -32603, "message": "Invalid Mode"}})
    elif methode == "session/prompt":
        rendre(m["id"], result={{"stopReason": "end_turn"}})
    elif "id" in m:
        rendre(m["id"], result={{}})
'''

dossier = tempfile.mkdtemp(prefix="obsia-mode-claude-")
journal = os.path.join(dossier, "journal.jsonl")
dossier_bin = os.path.join(dossier, "bin")
os.makedirs(dossier_bin)
for nom in ("claude", "claude-agent-acp", "opencode"):
    chemin = os.path.join(dossier_bin, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(PONT.format(python=sys.executable))
    os.chmod(chemin, 0o755)
os.environ["PATH"] = dossier_bin + os.pathsep + os.environ["PATH"]

from obsia_ui.providers.acp import AcpProvider  # noqa: E402
from obsia_ui.providers.base import FournisseurInjoignable  # noqa: E402

TOUS = ["default", "acceptEdits", "plan", "auto"]


def tour(agent, modes, refus=False, **options):
    """Un tour : ce que le pont a reçu, et l'erreur rendue s'il y en a une."""
    if os.path.exists(journal):
        os.unlink(journal)
    env = {"FAUX_MODES": json.dumps(modes), "FAUX_JOURNAL": journal}
    if refus:
        env["FAUX_REFUS"] = "1"
    pont = AcpProvider(agent, dossier_travail=dossier, outil="acp:" + agent,
                       environnement=env, delai_reponse=20.0, **options)
    erreur = ""
    try:
        list(pont.repondre("Tu es un test.", "Bonjour."))
    except FournisseurInjoignable as exc:
        erreur = str(exc)
    finally:
        pont.fermer()
    with open(journal, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f if ligne.strip()], erreur


def methodes(recus):
    return [m.get("method") for m in recus]


def modes_poses(recus):
    return [m["params"]["modeId"] for m in recus if m.get("method") == "session/set_mode"]


for quoi, options in (("conversation", {}), ("sous-agent", {"une_seule_fois": True})):
    recus, erreur = tour("claude", TOUS, **options)
    verifier(f"{quoi} claude : le mode « default » est posé", modes_poses(recus) == ["default"],
             f"{methodes(recus)} {erreur}")
    ordre = methodes(recus)
    verifier(f"{quoi} claude : il est posé avant l'instruction",
             "session/set_mode" in ordre and "session/prompt" in ordre
             and ordre.index("session/set_mode") < ordre.index("session/prompt"), ordre)

recus, erreur = tour("claude", ["auto", "plan"])
verifier("claude sans mode « default » annoncé : aucune instruction ne part",
         "session/prompt" not in methodes(recus) and "default" in erreur, f"{methodes(recus)} {erreur}")

recus, erreur = tour("claude", [])
verifier("claude sans aucun mode annoncé : aucune instruction ne part",
         "session/prompt" not in methodes(recus) and "default" in erreur, f"{methodes(recus)} {erreur}")

recus, erreur = tour("claude", TOUS, refus=True)
verifier("claude qui refuse le mode : aucune instruction ne part",
         "session/prompt" not in methodes(recus) and "Invalid Mode" in erreur, f"{methodes(recus)} {erreur}")

recus, erreur = tour("opencode", [])
verifier("opencode : aucun mode imposé, le tour part",
         modes_poses(recus) == [] and "session/prompt" in methodes(recus), f"{methodes(recus)} {erreur}")

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
