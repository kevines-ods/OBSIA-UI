"""Le panneau des chantiers se met à jour seul (Chromium) — question d'usage du
2026-10-30. Le serveur relit le coffre à chaque appel ; la page, elle, ne
chargeait le panneau qu'une fois. Un carnet né pendant que la page est ouverte
doit apparaître : au retour sur l'onglet, à la fin d'un tour, et sans aucun
geste au bout de 60 s. Rien ne se recharge tant qu'aucun de ces moments n'est
venu (le panneau ne clignote pas en permanence)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)
import fake_openai  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-chantiers-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-chantiers-donnees-")
signal = os.path.join(donnees, "signal")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")


def carnet(projet):
    chemin = os.path.join(coffre, "PROJETS", projet, "carnets", f"2026-10-30-{projet}.md")
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"---\nprojet: {projet}\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")


carnet("Alpha")
modeles, port_modeles = fake_openai.demarrer()
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_modeles}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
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


def veiller(fini):
    """Crée le carnet que la page demande, au moment où elle le demande."""
    vus = set()
    while not fini.is_set():
        with contextlib.suppress(OSError):
            with open(signal, encoding="utf-8") as f:
                etape = f.read().strip()
            if etape and etape not in vus:
                vus.add(etape)
                carnet({"visibilite": "Bravo", "tour": "Charlie", "minuterie": "Delta"}[etape])
        time.sleep(0.05)


try:
    # La session ouverte est sous chantier (Alpha) : le formulaire « Nouvelle
    # session » ne doit pourtant jamais s'y rattacher (2026-12-06).
    session = appel("POST", "/sessions", {"chantier": os.path.join("PROJETS", "Alpha", "carnets", "2026-10-30-Alpha.md")})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        fini = threading.Event()
        threading.Thread(target=veiller, args=(fini,), daemon=True).start()
        sortie = subprocess.run([node, os.path.join(ICI, "chantiers_a_jour.mjs"), f"{base}/?token=j", session["id"], signal],
                                capture_output=True, text=True, timeout=240)
        fini.set()
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and len(m) == 8, sortie.stderr.strip()[-300:])
        d, sg, vi, rn, ca, ft, mi, fs = (m.get(k, {}) for k in ("depart", "sans-geste", "visibilite", "rien-de-neuf", "cachee", "fin-de-tour", "minuterie", "formulaire-sans-chantier"))
        verifier("la page est visible (sinon rien ne se relirait, et ce serait voulu)", d.get("visible") is True, str(d))
        verifier("au départ, le chantier existant est listé", "Alpha" in d.get("noms", []), str(d))
        verifier("sans geste, aucune relecture en 5 s — même si un carnet naît",
                 sg.get("delta") == 0 and "Bravo" not in sg.get("noms", ["Bravo"]), str(sg))
        verifier("au retour sur l'onglet, un carnet né entre-temps apparaît", "Bravo" in vi.get("noms", []), str(vi))
        verifier("une relecture qui ne trouve rien de neuf ne redessine pas (le nœud survit, donc le focus)",
                 rn.get("marqueAvant") is True and rn.get("marque") is True and rn.get("relectures", 0) >= 2, str(rn))
        verifier("page cachée : aucune relecture", ca.get("delta") == 0, str(ca))
        verifier("à la fin d'un tour, un carnet né pendant le tour apparaît", "Charlie" in ft.get("noms", []), str(ft))
        verifier("… le tour est bien terminé sans erreur", ft.get("fini") is True, str(ft))
        verifier("… et une seule demande de relecture pour tout le tour, pas une par morceau", ft.get("delta") == 1, str(ft))
        verifier("sans aucun geste, au bout de 60 s, un nouveau carnet apparaît", "Delta" in mi.get("noms", []), str(mi))
        verifier("2026-12-06 : « Nouvelle session » crée une session vierge, sans chantier, même avec un chantier ouvert",
                 fs.get("bascule") is True and fs.get("chantier") == "" and fs.get("agent") == "assistant", str(fs))
finally:
    srv.shutdown()
    srv.server_close()
    modeles.shutdown()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
