"""Le délai d'une demande d'accord est réglable (2026-11-20).

Retour de l'utilisateur : travaillant depuis son téléphone, ses demandes
d'accord expiraient (180 s, figés dans le code) avant même qu'il les voie.

  1. `OBSIA_UI_DELAI_PERMISSION` règle l'attente : 180 s par défaut, une heure
     au plus ; une valeur nulle, illisible ou au-delà refuse le démarrage.
  2. Le serveur passe ce réglage à chaque demande (`gestionnaire/sessions.py`).
  3. Le pont ACP ne compte pas le silence pendant qu'une demande attend la
     personne : un décideur plus lent que `delai_reponse` ne fait pas déclarer
     l'agent muet.

Usage : python3 tests/test_delai_permission.py
"""
import ast
import os
import subprocess
import sys
import tempfile
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def charger(valeur):
    env = {**os.environ, "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": tempfile.gettempdir()}
    env.pop("OBSIA_UI_DELAI_PERMISSION", None)
    if valeur is not None:
        env["OBSIA_UI_DELAI_PERMISSION"] = valeur
    return subprocess.run([sys.executable, "-c", "from obsia_ui import config; print(config.charger().delai_permission)"],
                          cwd=RACINE, env=env, capture_output=True, text=True)


r = charger(None)
verifier("sans réglage : 180 s", r.returncode == 0 and r.stdout.strip() == "180.0", r.stdout + r.stderr)
r = charger("3600")
verifier("une heure se règle", r.returncode == 0 and r.stdout.strip() == "3600.0", r.stdout + r.stderr)
for mauvais in ("0", "-5", "4000", "abc", "inf"):
    r = charger(mauvais)
    verifier(f"{mauvais!r} refuse le démarrage, en le disant", r.returncode != 0 and "OBSIA_UI_DELAI_PERMISSION" in r.stderr,
             r.stderr[-200:])

# 2. Le serveur passe le réglage à la demande.
source = open(os.path.join(RACINE, "obsia_ui", "gestionnaire", "sessions.py"), encoding="utf-8").read()
appels = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
          and n.func.attr == "demander_permission"]
verifier("chaque appel de magasin.demander_permission passe delai=config.delai_permission",
         bool(appels) and all(any(k.arg == "delai" and "delai_permission" in ast.unparse(k.value) for k in a.keywords)
                              for a in appels), f"{len(appels)} appel(s)")

# 2b. La carte d'un sous-agent suit le même réglage (2026-11-22) : elle
#     expirait en 180 s, figés dans `sous_agents.py`.
serveur = open(os.path.join(RACINE, "obsia_ui", "server.py"), encoding="utf-8").read()
verifier("le serveur règle pupitre.delai_decision sur config.delai_permission",
         "pupitre.delai_decision = config.delai_permission" in serveur)
from obsia_ui import sous_agents  # noqa: E402
pupitre = sous_agents.Pupitre()
verifier("sans réglage, une carte attend 180 s", pupitre.delai_decision == 180.0, str(pupitre.delai_decision))
pupitre.delai_decision = 0.2
poses = []
pupitre.proposer("s1", poses.append, {"tache": "relire", "versions": []}, lambda *a, **k: None)
limite = time.monotonic() + 3.0
while time.monotonic() < limite and not (poses and poses[-1].get("statut") == "expiree"):
    time.sleep(0.02)
verifier("la carte expire au délai du pupitre, pas à la constante",
         bool(poses) and poses[-1].get("statut") == "expiree", str([c.get("statut") for c in poses]))

# 3. Le silence ne court pas pendant l'attente de la personne.
from obsia_ui.providers.acp import AcpProvider  # noqa: E402
dossier = tempfile.mkdtemp(prefix="obsia-delai-permission-")
binaire = os.path.join(dossier, "opencode")
with open(binaire, "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
os.chmod(binaire, 0o755)
avant = dict(os.environ)
os.environ.update({"PATH": dossier + os.pathsep + os.environ["PATH"], "FAKE_ACP_PANNE": "permission"})
try:
    appele = []
    lent = lambda demande: (appele.append(1), time.sleep(2.5), True)[2]
    fournisseur = AcpProvider("opencode", demander_permission=lent, delai_reponse=1.0)
    erreur = ""
    try:
        list(fournisseur.repondre("tu es un test", "fais quelque chose"))
    except Exception as exc:  # noqa: BLE001
        erreur = f"{type(exc).__name__}: {exc}"
    verifier("le faux agent a bien posé sa demande (le décideur a été appelé)", appele == [1], str(appele))
    verifier("un décideur plus lent que delai_reponse ne fait pas déclarer l'agent muet",
             "n'a rien dit" not in erreur, erreur[:200])
finally:
    os.environ.clear()
    os.environ.update(avant)

print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
