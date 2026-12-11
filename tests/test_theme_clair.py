"""DESIGN §3 (2026-12-09) : le thème clair — il suit le réglage de l'appareil,
sauf choix contraire dans Apparence (Auto, Sombre, Clair), gardé sur l'appareil ;
texte ≥ 4,5:1 et trait franc ≥ 3:1 sur les trois fonds, dans les deux thèmes ;
la barre système suit le thème affiché ; les deux copies du bloc clair de la
feuille de style sont identiques (Chromium)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-theme-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-theme-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "PROJETS/alpha/carnets/2026-12-08-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: Alpha\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")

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
    import urllib.request
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    import re
    with open(os.path.join(os.path.dirname(ICI), "obsia_ui", "static", "app.css"), encoding="utf-8") as f:
        feuille = f.read()
    blocs = re.findall(r':root(?::not\(\[data-theme="sombre"\]\)|\[data-theme="clair"\]) \{([^}]*)\}', feuille)
    normaliser = lambda b: " ".join(b.split())
    verifier("le bloc clair est écrit deux fois, à l'identique (requête média et choix manuel)",
             len(blocs) == 2 and normaliser(blocs[0]) == normaliser(blocs[1]), str(len(blocs)))
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "theme.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        SOMBRE, CLAIR = "#0B0E14", "#F6F7F9"
        g = lambda k: m.get(k, {})
        a_s, a_c = g("auto-sombre"), g("auto-clair")
        verifier("appareil en sombre, sans choix : thème sombre, barre sombre",
                 a_s.get("fond") == SOMBRE and a_s.get("barre") == SOMBRE and a_s.get("attribut") is None, str(a_s))
        verifier("l'appareil passe en clair : la page suit, sans recharger",
                 a_c.get("fond") == CLAIR and a_c.get("barre") == CLAIR and a_c.get("schema") == "light", str(a_c))
        for nom, x in (("sombre", a_s), ("clair", a_c)):
            verifier(f"thème {nom} : tout texte ≥ 4,5:1 sur les trois fonds", x.get("textesFaibles") == [], str(x.get("textesFaibles")))
            verifier(f"thème {nom} : trait franc ≥ 3:1 sur les trois fonds", x.get("traitFaible") == [], str(x.get("traitFaible")))
            verifier(f"thème {nom} : texte sur accent ≥ 4,5:1", x.get("surAccent", 0) >= 4.5, str(x.get("surAccent")))
        cs, csr, cc, ra = g("choix-sombre"), g("choix-sombre-recharge"), g("choix-clair"), g("retour-auto")
        verifier("choisir Sombre sur un appareil clair : la page passe en sombre, le choix est gardé et coché",
                 cs.get("fond") == SOMBRE and cs.get("stocke") == "sombre" and cs.get("coches") == ["sombre"]
                 and cs.get("barre") == SOMBRE, str(cs))
        verifier("le choix survit au rechargement", csr.get("fond") == SOMBRE and csr.get("attribut") == "sombre", str(csr))
        verifier("choisir Clair sur un appareil sombre : la page passe en clair",
                 cc.get("fond") == CLAIR and cc.get("stocke") == "clair" and cc.get("barre") == CLAIR, str(cc))
        verifier("revenir à Auto oublie le choix et suit l'appareil",
                 ra.get("stocke") is None and ra.get("attribut") is None and ra.get("fond") == SOMBRE and ra.get("coches") == ["auto"], str(ra))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
