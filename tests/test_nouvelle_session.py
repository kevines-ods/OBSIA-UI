"""DESIGN §1 bis, étape 3 (2026-12-09) : la nouvelle session en deux temps —
l'agent et Créer d'abord, sur une ligne ; version, fournisseur et modèle repliés
sous « Options », dont la ligne dit le choix en cours ; la session créée donne
le focus à la saisie. Au bureau comme au téléphone (Chromium).

Cadrage des versions d'agent, M3 (2026-12-10) : un agent part sur sa version de
départ — la version par défaut si elle est sienne, sinon sa première
utilisable —, et la ligne « Options » dit son modèle."""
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


coffre = tempfile.mkdtemp(prefix="obsia-nouvelle-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-nouvelle-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
# M3 (cadrage des versions d'agent) : deux agents avec des versions ; assistant
# n'en a aucune, et garde « sans version ».
for nom in ("batisseur", "visionnaire"):
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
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
    def version(nom, agent, modele):
        return appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": "openai_compat", "modele": modele,
                                           "niveau": "prudent", "catalogue": "agent"})
    version("batisseur (b)", "batisseur", "modele-b")
    vc = version("batisseur (c)", "batisseur", "modele-c")
    vd = version("visionnaire (disparue)", "visionnaire", "modele-d")
    ve_ = version("visionnaire (e)", "visionnaire", "")
    appel("POST", "/versions/defaut", {"version": vc["id"]})
    # Une version dont l'outil a quitté la machine (écrite à la main) : jamais
    # présélectionnée, même première.
    chemin_versions = os.path.join(donnees, "versions.json")
    with open(chemin_versions, encoding="utf-8") as f:
        registre = json.load(f)
    for v in registre["versions"]:
        if v["id"] == vd["id"]:
            v["outil"] = "acp:absent"
    with open(chemin_versions, "w", encoding="utf-8") as f:
        json.dump(registre, f)
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "nouvelle_session.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        for nom in ("bureau", "telephone"):
            o, op, c = (m.get(f"{nom}:{k}", {}) for k in ("ouvert", "options", "cree"))
            verifier(f"{nom} : le formulaire montre l'agent et Créer, sur une ligne",
                     o.get("formulaire") and o.get("agentVu") and o.get("creerVu") and o.get("memeLigne"), str(o))
            verifier(f"{nom} : version, fournisseur et modèle sont repliés sous Options",
                     o.get("optionsOuvertes") is False and o.get("champsVus") == [], str(o))
            verifier(f"{nom} : la ligne Options dit le choix en cours",
                     o.get("resume", "").startswith("· sans version · API compatible OpenAI · premier modèle"), str(o.get("resume")))
            verifier(f"{nom} : Options ouvert, les champs se montrent",
                     op.get("optionsOuvertes") is True and len(op.get("champsVus", [])) == 3, str(op))
            verifier(f"{nom} : sous Options ouvert, les champs suivent sans vide",
                     op.get("ecartOptions") is not None and op.get("ecartOptions") < 12, str(op.get("ecartOptions")))
            verifier(f"{nom} : la ligne Options suit le modèle tapé", op.get("resume", "").endswith("· m1"), str(op.get("resume")))
            verifier(f"{nom} : la page ne défile pas en largeur", o.get("largeurPage", 9999) <= (390 if nom == "telephone" else 1280), str(o))
            if nom == "bureau":
                verifier(f"{nom} : Créer ouvre la session et donne le focus à la saisie",
                         c.get("formulaire") is False and c.get("focus") == "instruction", str(c))
            else:
                # Remplace « focus à la saisie » au téléphone (relecture 2026-12-09) :
                # un focus hors geste cachait la barre d'onglets sans ouvrir le
                # clavier d'iOS. La session s'ouvre, la barre reste.
                verifier(f"{nom} : Créer ouvre la session sans voler le focus ; la barre d'onglets reste",
                         c.get("formulaire") is False and c.get("focus") != "instruction" and c.get("barreVue") is True, str(c))
            se, ve = m.get(f"{nom}:sans-evenement", {}), m.get(f"{nom}:version", {})
            verifier(f"{nom} : une valeur posée sans événement se lit à l'ouverture du volet",
                     "Agent en ligne de commande (ACP)" in se.get("resume", ""), str(se.get("resume")))
            # Remplace « la ligne la nomme seule » (cadrage des versions d'agent,
            # M3, 2026-12-10) : la ligne dit aussi le modèle de départ — ici une
            # version inconnue de la page, donc « défaut de l'outil ».
            verifier(f"{nom} : une version choisie, la ligne la nomme avec son modèle",
                     ve.get("resume") == "· Version essai · défaut de l'outil", str(ve.get("resume")))
        b, v_ = m.get("depart-batisseur", {}), m.get("depart-visionnaire", {})
        verifier("M3 : un agent part sur la version par défaut quand elle est sienne, la ligne dit son modèle",
                 b.get("version") == vc["id"] and b.get("resume") == "· batisseur (c) · modele-c", str(b))
        verifier("M3 : sinon sur sa première version utilisable (l'outil disparu est sauté), modèle vide dit « défaut »",
                 v_.get("version") == ve_["id"] and v_.get("resume") == "· visionnaire (e) · défaut de l'outil", str(v_))
        gi = m.get("groupe-inconnu", {})
        verifier("un groupe inconnu est refusé, le module n'est pas enregistré",
                 "groupe" in gi.get("refus", "") and gi.get("enregistre") is False, str(gi))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
