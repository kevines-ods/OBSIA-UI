"""DESIGN §1 bis (2026-12-08) : sous 900 px, une barre d'onglets en bas — Fil,
Conversations, Réglages (les chantiers vivent dans Conversations) —, chaque onglet ouvre son écran plein sans
recouvrir la barre, l'onglet actif suit l'écran ouvert, le geste « retour »
rend le fil, la barre s'efface pendant la saisie ; au bureau, elle n'existe pas
(Chromium)."""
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


coffre = tempfile.mkdtemp(prefix="obsia-onglets-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-onglets-donnees-")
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
# Une session ouverte, sans version : le fil vide dit où en créer une.
import urllib.request  # noqa: E402
with urllib.request.urlopen(urllib.request.Request(f"{base}/sessions?token=j", method="POST", data=b"{}",
                                                   headers={"Content-Type": "application/json"})) as _r:
    _r.read()

try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "barre_onglets.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        b, fil = m.get("bureau", {}), m.get("fil", {})
        verifier("au bureau, la barre d'onglets n'est pas affichée", b.get("affichee") is False, str(b))
        verifier("au téléphone, la barre d'onglets est affichée", fil.get("affichee") is True, str(fil))
        verifier("trois onglets, dans l'ordre Fil, Conversations, Réglages",
                 fil.get("onglets") == ["fil", "conversations", "reglages"], str(fil.get("onglets")))
        verifier("chaque onglet porte son mot", fil.get("libelles") == ["Fil", "Conversations", "Réglages"], str(fil.get("libelles")))
        verifier("chaque onglet est une cible d'au moins 44 × 44 px",
                 bool(fil.get("cibles")) and all(w >= 44 and h >= 44 for w, h in fil["cibles"]), str(fil.get("cibles")))
        verifier("la barre est collée au bas de l'écran", fil.get("enBas") == 0, str(fil.get("enBas")))
        verifier("sur le fil, l'onglet Fil est actif", fil.get("actif") == ["fil"], str(fil.get("actif")))
        c, ch, rg, mo, rt, sa, ti = (m.get(k, {}) for k in ("conversations", "chantiers", "reglages", "module", "retour", "saisie", "titre"))
        verifier("le titre de la barre du haut ouvre la liste des conversations",
                 ti.get("conversationsPlein") is True and ti.get("actif") == ["conversations"], str(ti))
        verifier("Conversations ouvre le panneau en plein écran et devient actif",
                 c.get("conversationsPlein") is True and c.get("actif") == ["conversations"], str(c))
        verifier("le module Chantiers ouvert, c'est l'onglet Conversations qui est actif",
                 ch.get("tiroirPlein") is True and ch.get("actif") == ["conversations"], str(ch))
        verifier("Réglages ouvre la liste en plein écran et devient actif",
                 rg.get("reglagesPlein") is True and rg.get("actif") == ["reglages"] and rg.get("tiroirPlein") is False, str(rg))
        verifier("un module ouvert depuis Réglages garde l'onglet Réglages actif",
                 mo.get("tiroirPlein") is True and mo.get("actif") == ["reglages"], str(mo))
        for nom, x in (("conversations", c), ("chantiers", ch), ("réglages", rg), ("module", mo)):
            verifier(f"écran {nom} ouvert : la barre reste touchable", x.get("barreTouchable") is True, str(x))
            verifier(f"écran {nom} ouvert : la page ne défile pas en largeur", x.get("largeurPage", 9999) <= 390, str(x))
        verifier("le geste « retour » referme l'écran et rend le fil",
                 rt.get("tiroirPlein") is False and rt.get("reglagesPlein") is False and rt.get("actif") == ["fil"], str(rt))
        verifier("pendant la saisie, la barre s'efface", sa.get("affichee") is False, str(sa))
        # Relecture du 2026-12-09.
        verifier("après le retour, le focus est sur l'onglet Fil", rt.get("focus") == "onglet-fil", str(rt.get("focus")))
        ar = m.get("avancer-retour", {})
        verifier("avancer puis reculer ne fait pas quitter la page", ar.get("restee") is True and ar.get("actif") == ["fil"], str(ar))
        cf, cl, op = (m.get(k, {}) for k in ("chantiers-ferme", "chantiers-fil", "options"))
        verifier("Chantiers refermé par ‹ : le focus revient à l'onglet Conversations",
                 cf.get("focus") == "onglet-conversations", str(cf.get("focus")))
        verifier("Chantiers puis l'onglet Fil : le focus est sur l'onglet Fil",
                 cl.get("focus") == "onglet-fil" and cl.get("actif") == ["fil"], str(cl))
        nv, nf = m.get("nouvelle", {}), m.get("nouvelle-fermee", {})
        verifier("« + » des conversations : Nouvelle session ouverte, l'onglet Conversations est actif",
                 nv.get("tiroirPlein") is True and nv.get("actif") == ["conversations"], str(nv))
        verifier("Nouvelle session refermée par ‹ : le focus revient à l'onglet Conversations",
                 nf.get("focus") == "onglet-conversations" and nf.get("actif") == ["fil"], str(nf))
        ap, ar2, ae, ao, mj = (m.get(k, {}) for k in ("apparence", "apparence-retour", "apparence-echap", "apparence-onglet", "mise-a-jour"))
        verifier("Apparence s'ouvre en écran plein, l'onglet Réglages allumé",
                 ap.get("apparencePlein") is True and ap.get("actif") == ["reglages"] and ap.get("barreTouchable") is True, str(ap))
        verifier("Apparence porte en tête un ‹ d'au moins 44 × 44 px",
                 bool(ap.get("retourApparence")) and min(ap["retourApparence"]) >= 44, str(ap.get("retourApparence")))
        for nom, x in (("‹", ar2), ("Échap", ae)):
            verifier(f"Apparence refermée par {nom} : la liste des Réglages revient, focus sur « Apparence »",
                     x.get("apparencePlein") is False and x.get("reglagesPlein") is True and x.get("focus") == "bouton-apparence"
                     and x.get("actif") == ["reglages"], str(x))
        verifier("l'onglet Réglages, depuis Apparence, rend la liste",
                 ao.get("apparencePlein") is False and ao.get("reglagesPlein") is True and ao.get("actif") == ["reglages"], str(ao))
        verifier("Mise à jour dit qu'il charge pendant la lecture de Git", "Chargement" in mj.get("attente", ""), str(mj.get("attente")))
        verifier("puis l'attente laisse place à l'état lu", "Chargement" not in mj.get("lu", "x") and "Commit en service" in mj.get("lu", ""), str(mj.get("lu"))[:200])
        verifier("une lecture refusée ne laisse pas « Chargement… » affiché",
                 "Chargement" not in mj.get("echec", "Chargement") and "non lu" in mj.get("echec", ""), str(mj.get("echec")))
        verifier("un onglet referme le menu ⋯ de la saisie", op.get("avant") is True and op.get("options") is False, str(op))
        verifier("les onglets disent l'écran qu'ils déplient",
                 c.get("deplie") == {"conversations": "true", "reglages": "false"}
                 and rg.get("deplie") == {"conversations": "false", "reglages": "true"}
                 and fil.get("deplie") == {"conversations": "false", "reglages": "false"}, str([c.get("deplie"), rg.get("deplie")]))
        verifier("au téléphone, le titre est un bouton atteignable au clavier",
                 fil.get("titre") == {"role": "button", "tabindex": "0"}, str(fil.get("titre")))
        verifier("au téléphone, le fil vide renvoie à l'onglet Réglages", "onglet Réglages" in fil.get("vide", ""), str(fil.get("vide")))
        verifier("au bureau, le fil vide renvoie au menu Configuration", "menu Configuration" in b.get("vide", ""), str(b.get("vide")))
        for nom, x in (("au bureau", b), ("au téléphone", fil)):
            verifier(f"{nom}, l'icône d'OBSIA se voit à côté du titre, qui garde son nom",
                     x.get("logo") == {"charge": True, "taille": [24, 24], "nom": "OBSIA"}, str(x.get("logo")))
        for nom, x in (("au bureau", b), ("au téléphone", fil)):
            verifier(f"{nom}, le fil vide montre l'icône d'OBSIA en grand",
                     x.get("logoFil") == {"charge": True, "taille": [64, 64]}, str(x.get("logoFil")))
        verifier("au bureau, le titre reste un titre", b.get("titre") == {"role": None, "tabindex": None}, str(b.get("titre")))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
