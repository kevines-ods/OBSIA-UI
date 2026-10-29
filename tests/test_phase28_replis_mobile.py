"""Phase 28 : un pli ouvert (raisonnement, sous-agent fini) le reste quand le
fil se redessine, pour son tour et sa conversation seulement ; une conversation
réinitialisée oublie ses plis ; la carte d'un sous-agent, en cours ou finie,
tient dans un écran de téléphone (Chromium)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-p28-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-p28-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "0-PROJETS/alpha/carnets/2026-10-28-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: Voix et dictée\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    session = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "phase28_replis_mobile.mjs"), f"{base}/?token=j", session["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        for largeur in (1280, 390):
            c = m.get(f"{largeur}:carte", {})
            verifier(f"{largeur} : la carte d'un sous-agent proposé ne dépasse pas l'écran", (c.get("carte") or 9999) <= largeur, str(c))
            verifier(f"{largeur} : la carte d'un sous-agent fini ne dépasse pas l'écran", (c.get("fini") or 9999) <= largeur, str(c))
            verifier(f"{largeur} : le texte d'un sous-agent fini ne déborde pas de sa carte", c.get("finiDeborde") is False, str(c))
            verifier(f"{largeur} : le fil ne défile pas en largeur", c.get("zoneDeborde") is False, str(c))
            verifier(f"{largeur} : la page ne défile pas en largeur", c.get("largeurPage", 9999) <= largeur, str(c))
        r, a, f, o, z = (m.get(k, {}) for k in ("redessine", "autre", "referme", "rouvert", "reinitialise"))
        verifier("le raisonnement ouvert le reste après un nouveau rendu, et lui seul", r.get("plis") == [True, False], str(r))
        verifier("le sous-agent fini ouvert le reste après un nouveau rendu", r.get("sousAgentOuvert") is True, str(r))
        verifier("une autre conversation n'hérite pas des plis ouverts", a.get("plis") == [False, False] and a.get("sousAgentOuvert") is False, str(a))
        verifier("un pli refermé le reste après un nouveau rendu", f.get("plis") == [False, False], str(f))
        verifier("un pli rouvert l'est bien avant la réinitialisation", o.get("plis") == [True, False], str(o))
        verifier("une conversation réinitialisée oublie ses plis", z.get("plis") == [False, False] and z.get("sousAgentOuvert") is False, str(z))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
