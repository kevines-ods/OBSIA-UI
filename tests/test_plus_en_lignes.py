"""Le « + » d'Envoyer en lignes (2026-12-13, retour de Kev : « il manque de
cohérence entre chaque réglage »). Ce que cette suite prouve, au téléphone
(390 px) et au bureau (1280 px) :

  1. cinq lignes — Agent, Modèle, Niveau, Joindre, Contexte — de même
     charpente : libellé à gauche, valeur, chevron ;
  2. même bord gauche, même hauteur (44 px au moins, aucune sur deux lignes) ;
  3. le niveau est une ligne comme les autres : la liste native est cachée,
     ses cinq choix se déplient, le courant est coché, et en choisir un
     change le niveau de la conversation ;
  4. le contexte est dans le « + » au bureau aussi.
"""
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
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-plus-lignes-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-plus-lignes-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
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
    r = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                               data=json.dumps(corps).encode() if corps is not None else None,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r) as rep:
        return json.load(rep)


try:
    version = appel("POST", "/versions", {"nom": "Essai(m)", "agent": "assistant", "outil": "openai_compat", "modele": "m"})
    session = appel("POST", "/sessions", {"version": version["id"]})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "plus_en_lignes.mjs"), f"{base}/?token=j", session["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        attendus = {"titre-agents-session": ("Agent", "Essai(m)"), "titre-modeles-session": ("Modèle", "m"),
                    "titre-niveau": ("Niveau", "Prudent"), "titre-joindre": ("Joindre", "un fichier"),
                    "ligne-contexte": ("Contexte", None)}
        for format in ("telephone", "bureau"):
            x = m.get(f"{format}-ouvert", {})
            lignes = {l["id"]: l for l in x.get("lignes", [])}
            # Le bureau est mesuré après le choix « Confiance » fait au téléphone.
            attendus["titre-niveau"] = ("Niveau", "Prudent" if format == "telephone" else "Confiance")
            for ident, (libelle, valeur) in attendus.items():
                l = lignes.get(ident, {})
                verifier(f"{format} : la ligne {libelle} est là, libellé et valeur",
                         l.get("visible") is True and l.get("libelle") == libelle
                         and (valeur is None and bool(l.get("valeur")) or l.get("valeur") == valeur), str(l))
            vues = [l for l in lignes.values() if l.get("visible")]
            gauches = {l["gauche"] for l in vues}
            hauteurs = [l["hauteur"] for l in vues]
            verifier(f"{format} : les cinq lignes ont le même bord gauche", len(vues) == 5 and max(gauches) - min(gauches) <= 1, str(gauches))
            verifier(f"{format} : même hauteur, 44 px au moins, aucune sur deux lignes",
                     len(vues) == 5 and min(hauteurs) >= 44 and max(hauteurs) - min(hauteurs) <= 2, str(hauteurs))
            verifier(f"{format} : la liste déroulante native du niveau est cachée", x.get("selectVisible") is False, str(x.get("selectVisible")))
        r = [x for x in m.get("tout-deplie", {}).get("retraits", []) if x is not None]
        verifier("dépliées : les quatre sous-listes ont le même retrait, à droite du libellé",
                 len(r) == 4 and max(r) - min(r) <= 1 and min(r) > 0, str(m.get("tout-deplie", {}).get("retraits")))
        ordre = [l["id"] for l in m.get("telephone-ouvert", {}).get("lignes", [])]
        d = m.get("niveau-deplie", {})
        c0 = {l["id"]: l for l in m.get("telephone-ouvert", {}).get("lignes", [])}
        verifier("contexte : la valeur ne répète pas « contexte » et commence à « ≈ »",
                 (c0.get("ligne-contexte", {}).get("valeur") or "").startswith("≈"), str(c0.get("ligne-contexte")))
        verifier("niveau : ses cinq choix se déplient, le courant coché",
                 [c["niveau"] for c in d.get("choixNiveau", [])] == ["prudent", "confiance", "autonome", "sorties assumées", "dangereux"]
                 and [c["niveau"] for c in d.get("choixNiveau", []) if c["presse"] == "true"] == ["prudent"], str(d.get("choixNiveau")))
        c = m.get("niveau-choisi", {})
        lignes_c = {l["id"]: l for l in c.get("lignes", [])}
        verifier("niveau : en choisir un change le niveau, et la ligne le dit",
                 c.get("selectValeur") == "confiance" and lignes_c.get("titre-niveau", {}).get("valeur") == "Confiance", str(c))
        verifier("niveau : le serveur l'a bien enregistré",
                 appel("GET", f"/sessions/{session['id']}").get("niveau") == "confiance")
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
