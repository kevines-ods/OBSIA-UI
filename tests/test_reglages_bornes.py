#!/usr/bin/env python3
"""Le réglage des bornes de sortie, depuis l'écran (tranche 2b du carnet bornes).

Ce que cette suite prouve :

  1. sans fichier, l'environnement fait foi — `GET /bornes` dit la source ;
  2. un réglage enregistré vit dans le dossier de données (`bornes.json`,
     même dossier que `bilans.json`), mode 600, et l'emporte sur
     l'environnement — pour tout le service, sans redémarrage ;
  3. les niveaux Serré (8 000/4 000), Normal (16 000/8 000) et Large
     (32 000/16 000) fixent les deux bornes ; Personnalisé exige deux nombres
     entre 1 000 et 64 000 — hors plage, niveau inconnu, champ inconnu ou
     réglage incomplet : 400, et rien d'écrit ;
  4. la prise d'effet attend le tour suivant : tant que le tour n'a pas
     recommencé, les bornes en service ne bougent pas, même si le fichier
     change dessous ;
  5. un tour, même en erreur, lit le réglage une fois, à son début ;
  6. l'écran porte le contrôle à côté de la jauge (`jauge.js`), branché sur
     ces routes.

Bibliothèque standard seule.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def port_libre():
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


racine = tempfile.mkdtemp(prefix="obsia-reglages-bornes-")
coffre = os.path.join(racine, "coffre")
donnees = os.path.join(racine, "donnees")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "OBSIA_UI_TERMINAL": "",
                   # Une base de modèles qui ne répond pas : un tour lancé dessus
                   # échoue vite, ce qui suffit à prouver la lecture du réglage.
                   "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_libre()}",
                   "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import bornes, config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    donnees_corps = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(f"{base}{chemin}?token=j", data=donnees_corps, method=methode,
                                 headers={"Content-Type": "application/json"} if corps is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


chemin_bornes = os.path.join(donnees, "bornes.json")

# 1. Sans fichier : l'environnement fait foi.
statut, lu = appel("GET", "/bornes")
verifier("GET /bornes répond 200", statut == 200, f"{statut} {lu}")
verifier("sans fichier : défauts de l'environnement",
         lu.get("mcp") == bornes.LIMITE_MCP_DEFAUT and lu.get("sous_agent") == bornes.LIMITE_SOUS_AGENT_DEFAUT,
         str(lu))
verifier("sans fichier : la source est dite", lu.get("source") == "environnement", str(lu))
verifier("les niveaux sont décrits", lu.get("niveaux", {}).get("normal") == [16000, 8000], str(lu))
verifier("la plage personnalisée est dite", lu.get("borne_min") == 1000 and lu.get("borne_max") == 64000, str(lu))

# 2. Un niveau fixe s'enregistre et s'en suit.
statut, lu = appel("POST", "/bornes", {"niveau": "serre"})
verifier("POST /bornes répond 200", statut == 200, f"{statut} {lu}")
verifier("bornes.json écrit dans le dossier de données", os.path.isfile(chemin_bornes), chemin_bornes)
if os.path.isfile(chemin_bornes):
    verifier("bornes.json en 600", (os.stat(chemin_bornes).st_mode & 0o777) == 0o600, oct(os.stat(chemin_bornes).st_mode))
statut, lu = appel("GET", "/bornes")
verifier("Serré : 8 000 / 4 000", lu.get("niveau") == "serre" and lu.get("mcp") == 8000
         and lu.get("sous_agent") == 4000, str(lu))
verifier("le réglage l'emporte sur l'environnement", lu.get("source") == "fichier", str(lu))

# 3. Personnalisé : dans la plage, puis les refus.
statut, lu = appel("POST", "/bornes", {"niveau": "personnalise", "mcp": 20000, "sous_agent": 10000})
verifier("Personnalisé dans la plage : accepté", statut == 200 and lu.get("mcp") == 20000
         and lu.get("sous_agent") == 10000, f"{statut} {lu}")
for nom, corps in [
    ("sous la plage", {"niveau": "personnalise", "mcp": 999, "sous_agent": 4000}),
    ("au-dessus de la plage", {"niveau": "personnalise", "mcp": 64001, "sous_agent": 4000}),
    ("niveau inconnu", {"niveau": "aucune-coupe"}),
    ("champ inconnu", {"niveau": "normal", "inconnu": 1}),
    ("personnalisé incomplet", {"niveau": "personnalise", "mcp": 20000}),
]:
    statut, lu = appel("POST", "/bornes", corps)
    verifier(f"refusé en 400 : {nom}", statut == 400, f"{statut} {lu}")
statut, lu = appel("GET", "/bornes")
verifier("rien d'écrit après un refus", lu.get("niveau") == "personnalise" and lu.get("mcp") == 20000, str(lu))

# 4. Prise d'effet au tour suivant, jamais au milieu d'un tour.
bornes.desactiver()
avant = bornes.limite_mcp()
appel("POST", "/bornes", {"niveau": "large"})
verifier("le réglage n'agit pas avant le tour suivant",
         bornes.limite_mcp() == avant and bornes.limite_sous_agent() == avant // 2,
         f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
# Le fichier change encore dessous : les bornes en service restent celles du
# tour commencé.
with open(chemin_bornes, "w", encoding="utf-8") as f:
    json.dump({"niveau": "serre"}, f)
bornes.activer(donnees)
en_service = (bornes.limite_mcp(), bornes.limite_sous_agent())
with open(chemin_bornes, "w", encoding="utf-8") as f:
    json.dump({"niveau": "large"}, f)
verifier("les bornes du tour en cours ne bougent pas",
         (bornes.limite_mcp(), bornes.limite_sous_agent()) == en_service,
         f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
bornes.desactiver()

# 5. Un tour, même en erreur, lit le réglage une fois à son début.
appels_activer = []
original = bornes.activer
bornes.activer = lambda dossier: (appels_activer.append(dossier), original(dossier))[1]
try:
    statut, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "x"})
    verifier("session créée", statut in (200, 201), f"{statut} {s}")
    statut, _ = appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Test."})
    verifier("tour lancé", statut in (200, 202), f"{statut}")
    fin = time.monotonic() + 10
    while time.monotonic() < fin:
        _, etat = appel("GET", f"/sessions/{s['id']}")
        tours = etat.get("tours", [])
        if tours and tours[-1].get("termine"):
            break
        time.sleep(0.05)
    verifier("le tour a lu le réglage à son début",
             appels_activer == [donnees], f"{appels_activer}")
finally:
    bornes.activer = original

# 6. L'écran : le contrôle à côté de la jauge, branché sur ces routes.
dossier_statique = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "obsia_ui", "static")
with open(os.path.join(dossier_statique, "app.html"), encoding="utf-8") as f:
    page = f.read()
for identifiant in ("reglage-bornes", "choix-bornes", "bornes-mcp", "bornes-sous-agent", "bouton-bornes"):
    verifier(f"l'écran porte « {identifiant} »", identifiant in page)
with open(os.path.join(dossier_statique, "jauge.js"), encoding="utf-8") as f:
    jauge = f.read()
verifier("le contrôle des bornes vit dans jauge.js", "/bornes" in jauge)
# Réglage général du service (Kev, 2026-12-06) : dans le menu Contexte, plus sous le fil.
verifier("le contrôle est dans le menu Contexte, pas sous le fil",
         page.index('id="contexte"') < page.index('id="reglage-bornes"') < page.index('id="fichiers"')
         and not (page.index('id="barre-etat"') < page.index('id="reglage-bornes"')))

srv.shutdown()
print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
sys.exit(1 if ECHECS else 0)
