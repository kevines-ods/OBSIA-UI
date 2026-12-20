"""Phase 27, US-77 : une conversation ouverte depuis un chantier — ou depuis
une équipe rattachée à un chantier — porte le nom de son projet, le garde au
relu du disque, et l'étiquette « Projet : … » le montre dans la barre du haut
(Chromium, 390 et 1280 px). Sans projet, rien ne change."""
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

from obsia_ui.session import MagasinDeSessions  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


# --- 1. le magasin -----------------------------------------------------------
with tempfile.TemporaryDirectory() as dossier:
    magasin = MagasinDeSessions(dossier)
    a = magasin.creer("batisseur", "acp", "claude", chantier="PROJETS/X/carnets/c.md", projet="OBSIA-UI")
    verifier("le nom par défaut est le nom du projet", a.nom == "OBSIA-UI", a.nom)
    verifier("le projet est rangé dans la session", a.vers_dict().get("projet") == "OBSIA-UI")
    # M3 (US-104) : une conversation par carnet — le second fil est sur un
    # autre carnet du même projet.
    b = magasin.creer("batisseur", "acp", "claude", chantier="PROJETS/X/carnets/c2.md", projet="OBSIA-UI")
    verifier("un second fil du même projet est numéroté", b.nom == "OBSIA-UI (2)", b.nom)
    c = magasin.creer("assistant", "openai_compat", "")
    verifier("sans projet, le nom reste « agent — date »", c.nom.startswith("assistant — "), c.nom)
    relu = {s.id: s for s in MagasinDeSessions(dossier).lister()}
    verifier("le projet survit au relu du disque", relu[a.id].projet == "OBSIA-UI" and relu[a.id].nom == "OBSIA-UI")

# --- 2. le serveur : chemins « chantier » et « équipe » ----------------------
AGENT = "---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n"
CARNET = "---\nprojet: Voix et dictée\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n"
CARNET_ANCIEN = "---\nprojet: beta\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n"
coffre = tempfile.mkdtemp(prefix="obsia-us77-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-us77-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write(AGENT)
carnet = "PROJETS/alpha/carnets/2026-10-27-alpha.md"
carnet_ancien = "PROJETS/beta/carnets/2026-10-27-beta.md"
# M3 (US-104) : une conversation par carnet — l'équipe vise un second carnet
# du même projet.
carnet_equipe = "PROJETS/alpha/carnets/2026-10-27-alpha-equipe.md"
for chemin, texte in ((carnet, CARNET), (carnet_ancien, CARNET_ANCIEN), (carnet_equipe, CARNET)):
    os.makedirs(os.path.join(coffre, os.path.dirname(chemin)), exist_ok=True)
    with open(os.path.join(coffre, chemin), "w", encoding="utf-8") as f:
        f.write(texte)
dossier_equipes = os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes")
os.makedirs(dossier_equipes)
with open(os.path.join(dossier_equipes, "equipe-alpha.md"), "w", encoding="utf-8") as f:
    f.write(f"---\nnom: Équipe alpha\nchantier: {carnet_equipe}\nagents:\n  - assistant | openai_compat | test-model | faire\n---\n\nUne équipe.\n")
# Une conversation d'avant la phase 27 : un chantier, pas de `projet` rangé.
ancienne = MagasinDeSessions(donnees).creer("assistant", "openai_compat", "", chantier=carnet_ancien)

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


def creer(corps):
    requete = urllib.request.Request(f"{base}/sessions?token=j", data=json.dumps(corps).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    s1 = creer({"chantier": carnet})
    verifier("POST /sessions depuis un chantier : nom et projet = champ projet: du carnet",
             s1.get("nom") == "Voix et dictée" and s1.get("projet") == "Voix et dictée", str({k: s1.get(k) for k in ("nom", "projet")}))
    s2 = creer({"equipe": "Équipe alpha"})
    verifier("POST /sessions depuis une équipe à chantier : même projet, numéroté",
             s2.get("projet") == "Voix et dictée" and s2.get("nom") == "Voix et dictée (2)", str({k: s2.get(k) for k in ("nom", "projet")}))

    # --- 3. la page : l'étiquette, à 1280 et 390 px --------------------------
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "phase27_us77.mjs"), f"{base}/?token=j", s1["id"], ancienne.id],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        for largeur in (1280, 390):
            o = m.get(f"{largeur}:courante", {})
            verifier(f"{largeur} : l'étiquette montre le projet, et le fil est rendu",
                     o.get("vu") and o.get("texte") == "Voix et dictée" and o.get("nom") == "Projet : Voix et dictée" and o.get("fil"), str(o))
            v = m.get(f"{largeur}:ancienne", {})
            verifier(f"{largeur} : une conversation d'avant la phase 27 a son étiquette, par le dossier du carnet",
                     v.get("vu") and v.get("texte") == "beta", str(v))
        verifier("390 : le nom du projet tient sans être tronqué", m.get("390:courante", {}).get("tronque") is False, str(m.get("390:courante")))
        t = m.get("390:courante", {})
        verifier("390 : avec l'étiquette, la barre tient sur deux lignes au plus, sans défilement horizontal",
                 1 <= t.get("lignesBarre", 0) <= 2 and t.get("largeurPage", 999) <= 390, str(t))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
