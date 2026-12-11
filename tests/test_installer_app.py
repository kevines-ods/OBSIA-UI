"""Réglages → Installer l'application (retour de test du 2026-12-11, Android) :
l'entrée existe dans « Réglés une fois » ; sans proposition du navigateur, la
page dit le geste à faire ; quand Chrome propose l'installation, un bouton au
doigt l'ouvre ; une fois installée, la page le dit. L'icône de l'onglet
Réglages est une roue dentée, plus un soleil (Chromium, format téléphone)."""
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
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-installer-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-installer-donnees-")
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

try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "installer_app.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        sp = m.get("sans-proposition", {})
        verifier("l'entrée « Installer l'application » est dans « Réglés une fois »",
                 sp.get("entree") == {"texte": "Installer l'application", "groupe": "groupe-reglages"}, str(sp.get("entree")))
        verifier("le panneau s'ouvre au téléphone", sp.get("visible") is True, str(sp))
        texte = sp.get("texte") or ""
        verifier("sans proposition, il dit le geste d'Android (menu ⋮, Installer l'application)",
                 "⋮" in texte and "Installer l'application" in texte, texte)
        verifier("et celui d'iPhone (Partager, Sur l'écran d'accueil)", "Partager" in texte and "Sur l'écran d'accueil" in texte, texte)
        verifier("sans proposition, aucun bouton qui ne ferait rien", sp.get("bouton") is None, str(sp.get("bouton")))
        pr = m.get("proposee", {})
        verifier("Chrome propose : un bouton « Installer », au doigt (≥ 44 px)",
                 (pr.get("bouton") or {}).get("texte") == "Installer" and (pr.get("bouton") or {}).get("hauteur", 0) >= 44, str(pr.get("bouton")))
        ins = m.get("installee", {})
        verifier("un double toucher ouvre la fenêtre d'installation une seule fois, sans erreur",
                 ins.get("proposee") == 1 and ins.get("rejets") == 0, str([ins.get("proposee"), ins.get("rejets")]))
        verifier("installée : la page le dit, et le bouton s'efface",
                 "installée" in (ins.get("texte") or "") and ins.get("bouton") is None, str(ins))
        ap = m.get("apparence", {})
        verifier("au téléphone, les trois thèmes et les six couleurs tiennent dans l'écran",
                 "hors" in ap and ap["hors"] == [], str(ap))
        ic = sp.get("icone") or {}
        verifier("l'icône Réglages est une roue dentée : un contour fermé, plus des rayons séparés",
                 ic.get("ferme") is True and ic.get("segments", 99) <= 2, str(ic))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
