"""Une tâche planifiée se propose par une carte (`obsia_ui.carte_tache`).

  1. l'agent propose, la carte montre le texte entier ou la différence entière, et ce qui
     sera lancé ; rien ne s'écrit avant l'accord ;
  2. ce qui tromperait la lecture est refusé : clé inconnue, valeur sur plusieurs lignes,
     caractère invisible, secret, nom qui sort du registre ;
  3. seuls trois agents proposent, et jamais une tâche qui leur est cachée ;
  4. le fichier changé entre la carte et l'accord : rien ne s'écrit, rien ne s'active ;
  5. activer est un second accord : l'installateur ne part qu'à lui, sans les secrets de
     l'interface, et un échec se dit ;
  6. par le vrai serveur, puis à l'écran.

Usage : python3 tests/test_carte_des_taches.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [RACINE, ICI]
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

from obsia_ui import carte_tache  # noqa: E402
from test_courrier import attendre, fabriquer_agent, requete  # noqa: E402

FUSEAU_REEL, carte_tache.fuseau_local = getattr(carte_tache, "fuseau_local", None), lambda: "Europe/Paris"

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


T = os.path.realpath(tempfile.mkdtemp(prefix="obsia-taches-"))
COFFRE, DONNEES = f"{T}/coffre", f"{T}/donnees"
REGISTRE = f"{COFFRE}/PROJETS/tâches-planifiées"
SCRIPT = f"{COFFRE}/OBSIA/IA/skills/cron/scripts/appliquer_taches.py"
APPELS, TIMERS = f"{T}/appels", f"{T}/timers"


def poser(chemin, texte, mode=0o644):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def tache(nom="menage", corps="echo bonjour", **champs):
    tete = {"schema": "1", "kind": "tâche", "name": nom, "description": "Une tâche d'essai.", "module": "planification",
            "mode": "commande", "quand": '"30 4 * * *"', "fuseau": "Europe/Paris", "exécutant": "local", "actif": "true"}
    tete.update({c.replace("executant", "exécutant"): v for c, v in champs.items()})
    section = f"## Instruction\n\n{corps}" if tete["mode"] == "agent" else f"## Commande\n\n```bash\n{corps}\n```"
    return "---\n" + "".join(f"{c}: {v}\n" for c, v in tete.items() if v is not None) + f"---\n\n# Tâche\n\n{section}\n"


def bloc(texte=None, nom="menage", geste="", ambigu=False):
    tete = (f"geste: {geste}\n" if geste else "") + f"nom: {nom}\n"
    return {"corps": tete + (f"---\n{texte}" if texte is not None else ""), "ambigu": ambigu}


def analyser(*blocs, agent="assistant"):
    return carte_tache.analyser(COFFRE, DONNEES, list(blocs), agent)


def code(carte):
    return (carte["refus"] or {}).get("code", carte["statut"])


def au_registre():
    return sorted(os.listdir(REGISTRE))


for agent, lecture in (("assistant", "false"), ("administrateur", "false"), ("batisseur", "false"),
                       ("contradicteur", "true"), ("depanneur-accompagne", "false")):
    poser(f"{COFFRE}/OBSIA/IA/agents/{agent}.md", f"---\nname: {agent}\ndescription: x\nread_only: {lecture}\n---\n\nFICHE.\n")
poser(f"{COFFRE}/OBSIA/IA/tâches/publique.md", tache("publique"))
os.makedirs(REGISTRE)
os.makedirs(DONNEES)
# Le faux installateur dit ce qu'il a reçu ; le faux systemctl, si le déclencheur existe.
poser(SCRIPT, f"""import json, os, sys
open({APPELS!r}, "a").write(json.dumps([sys.argv[1:], sorted(os.environ)]) + "\\n")
nom = sys.argv[sys.argv.index("--tache") + 1]
texte = open({REGISTRE!r} + "/" + nom + ".md").read()
print("installateur :", nom)
if os.path.exists({T!r} + "/panne"): sys.exit(1)
if os.path.exists({T!r} + "/muet"): sys.exit(0)
if "actif: true" in texte: open({TIMERS!r} + nom, "w").close()
elif os.path.exists({TIMERS!r} + nom): os.unlink({TIMERS!r} + nom)
""")
poser(f"{T}/bin/systemctl", f"#!/bin/sh\nn=${{3#obsia-}}; n=${{n%.timer}}\ntest -e {TIMERS}$n\n", 0o755)
CHEMIN = os.environ["PATH"]
os.environ["PATH"] = f"{T}/bin{os.pathsep}{CHEMIN}"
os.environ["OBSIA_UI_SECRET_D_ESSAI"] = "x"

# ------------------------------------------------------------------ 1. la carte
texte, blocs = carte_tache.extraire("Voici.\n\n````tache\nnom: menage\n---\n" + tache() + "````\n\nÀ toi.")
verifier("le bloc quitte le fil, son code intérieur compris",
         "tache" not in texte and "echo" not in texte and "À toi." in texte and len(blocs) == 1, texte)
c = analyser(blocs[0])
verifier("une tâche neuve attend l'accord", c["statut"] == "en_attente" and c["nouvelle"], c["refus"])
verifier("… montre son texte entier et ce qui sera lancé", c["apercu"] == tache() and "echo bonjour" in c["lance"], c)
verifier("… et rien n'est écrit", au_registre() == [])
fait = carte_tache.ecrire(COFFRE, DONNEES, c, "assistant")
verifier("l'accord écrit exactement le texte montré", lire(f"{REGISTRE}/menage.md") == tache(), fait["refus"])
verifier("… et demande ensuite s'il faut l'activer", fait["statut"] == "ecrite" and fait["instance"] == "en_attente", fait)
verifier("… sans que rien ne soit lancé", not os.path.exists(APPELS))
verifier("… avec l'aperçu et le journal", "echo bonjour" in "".join(
    lire(f"{COFFRE}/_MAINTENANCE/previews/{n}") for n in os.listdir(f"{COFFRE}/_MAINTENANCE/previews"))
    and "`menage`" in lire(f"{COFFRE}/_MAINTENANCE/journal.md"))
c = analyser(bloc(tache("lecture", "Relis les notes.", mode="agent", agent="administrateur"), nom="lecture"))
verifier("une tâche d'agent dit lequel l'exécute, et son instruction",
         c["statut"] == "en_attente" and c["execute"] == "administrateur" and c["lance"] == "Relis les notes.", c["refus"])
long = "\n".join(f"echo ligne {n}" for n in range(200))
c = analyser(bloc(tache(corps=long)))
verifier("une modification montre toute la différence, sans coupure",
         not c["nouvelle"] and all(f"+echo ligne {n}\n" in c["apercu"] + "\n" for n in range(200)) and "-echo bonjour" in c["apercu"])
verifier("identique au registre : rien à écrire", code(analyser(bloc(tache()))) == "identique")

# ------------------------------------------------------------------ 2. les refus
for quoi, attendu, b in (
    ("deux blocs", "second_bloc", None),
    ("un bloc refermé trop tôt", "cloture_ambigue", bloc(tache(), ambigu=True)),
    ("un texte absent", "sans_texte", bloc()),
    ("un geste inconnu", "geste_inconnu", bloc(tache(), geste="supprimer")),
    ("un nom qui remonte", "nom_invalide", bloc(tache("../x"), nom="../x")),
    ("le nom du sommaire généré", "nom_invalide", bloc(tache("sommaire"), nom="sommaire")),
    ("un nom qui diffère du texte", "nom_different", bloc(tache("autre"))),
    ("un nom déjà pris au dépôt d'OBSIA", "nom_public", bloc(tache("publique"), nom="publique")),
    ("une clé inconnue", "entete_invalide", bloc(tache(execstart="/bin/sh"))),
    ("une valeur sur plusieurs lignes", "entete_invalide", bloc(tache(description="|\n  a\n  b"))),
    ("une clé en double", "entete_invalide", bloc(tache().replace("mode:", "mode: agent\nmode:", 1))),
    ("une clé manquante", "entete_invalide", bloc(tache(actif=None))),
    ("un horaire incomplet", "entete_invalide", bloc(tache(quand='"30 4 *"'))),
    ("« actif » entre guillemets, que l'installateur lirait vrai", "entete_invalide", bloc(tache(actif='"false"'))),
    ("un horaire dans un autre fuseau que la machine", "entete_invalide", bloc(tache(fuseau="Asia/Tokyo"))),
    ("un nom que l'installateur lirait comme un nombre", "entete_invalide", bloc(tache("20250101"), nom="20250101")),
    ("un fuseau qu'il lirait comme un booléen, et qui l'arrêterait", "entete_invalide",
     bloc(tache(fuseau="True", executant="harness"))),
    ("un exécutant inconnu", "entete_invalide", bloc(tache(executant="ailleurs"))),
    ("une tâche d'agent sans agent", "entete_invalide", bloc(tache(mode="agent"))),
    ("un agent qui n'existe pas", "entete_invalide", bloc(tache(mode="agent", agent="fantome"))),
    ("une tâche sans commande", "sans_commande", bloc(tache(corps="").replace("```bash\n\n```", ""))),
    ("un caractère qui retourne l'affichage", "invisible", bloc(tache(corps="echo \u202e x"))),
    ("un caractère de largeur nulle", "invisible", bloc(tache(corps="echo \u200b x"))),
    ("un retour chariot", "invisible", bloc(tache(corps="echo a\rrm b"))),
    ("un secret", "secret", bloc(tache(corps="echo ghp_" + "a" * 30))),
    ("un texte démesuré", "trop_long", bloc(tache(corps="x" * 50_000))),
    ("suspendre une tâche absente", "inconnue", bloc(nom="absente", geste="suspendre")),
):
    c = analyser(b) if b else analyser(bloc(tache("a"), nom="a"), bloc(tache("b"), nom="b"))
    verifier(f"refusé : {quoi}", c["statut"] == "refuse" and code(c) == attendu and c["refus"]["motif"], code(c))
verifier("le motif d'un secret ne le recopie pas", "ghp_" not in analyser(bloc(tache(corps="echo ghp_" + "a" * 30)))["refus"]["motif"])
os.symlink(f"{T}/dehors.md", f"{REGISTRE}/lien.md")
verifier("refusé : un lien à la place de la tâche", code(analyser(bloc(tache("lien"), nom="lien"))) == "lien")
os.unlink(f"{REGISTRE}/lien.md")
verifier("aucun refus n'a rien écrit", au_registre() == ["menage.md"], au_registre())

verifier("un autre fuseau reste permis à une tâche exécutée ailleurs", analyser(
    bloc(tache("tokyo", fuseau="Asia/Tokyo", executant="harness"), nom="tokyo"))["statut"] == "en_attente")
verifier("un nom daté est permis", analyser(bloc(tache("2026-12-29"), nom="2026-12-29"))["statut"] == "en_attente")
verifier("le fuseau de la machine se lit", bool(FUSEAU_REEL and FUSEAU_REEL()))

# -------------------------------------------------------------------- 3. qui propose
neuve = bloc(tache("neuve"), nom="neuve")
verifier("assistant, administrateur et bâtisseur proposent",
         all(analyser(neuve, agent=a)["statut"] == "en_attente" for a in ("assistant", "administrateur", "batisseur")))
verifier("les autres non", all(code(analyser(neuve, agent=a)) == "agent_refuse"
                               for a in ("contradicteur", "depanneur-accompagne", "inconnu", "")))
poser(f"{REGISTRE}/reservee.md", tache("reservee", corps="echo discret"))
poser(f"{DONNEES}/acces.json", json.dumps({"regles": {
    "PROJETS/tâches-planifiées/reservee.md": {"defaut": "cache", "obsia-admin": "lit"}}}))
modif = bloc(tache("reservee", corps="echo autre"), nom="reservee")
c = analyser(modif)
verifier("une tâche cachée à l'agent ne se propose pas, et la carte n'en montre rien",
         code(c) == "reservee" and "discret" not in json.dumps(c, ensure_ascii=False), c)
c = analyser(modif, agent="administrateur")
verifier("celui qui la lit peut la proposer", c["statut"] == "en_attente", c["refus"])
avant = os.listdir(f"{COFFRE}/_MAINTENANCE/previews")
carte_tache.ecrire(COFFRE, DONNEES, c, "administrateur")
verifier("… sans en laisser de copie dans _MAINTENANCE/", os.listdir(f"{COFFRE}/_MAINTENANCE/previews") == avant
         and "echo autre" in lire(f"{REGISTRE}/reservee.md"))
poser(f"{DONNEES}/acces.json", "{")
verifier("des accès illisibles ferment tout", code(analyser(neuve)) == "acces_illisibles")
os.unlink(f"{DONNEES}/acces.json")

# --------------------------------------------------------------- 4. entre deux
c = analyser(bloc(tache(corps="echo deux")))
poser(f"{REGISTRE}/menage.md", tache(corps="echo entre-temps"))
r = carte_tache.ecrire(COFFRE, DONNEES, c, "assistant")
verifier("modifiée depuis la carte : rien ne s'écrit", code(r) == "a_change" and "entre-temps" in lire(f"{REGISTRE}/menage.md"), r)
journal, pose = lire(f"{COFFRE}/_MAINTENANCE/journal.md"), carte_tache._poser
carte_tache._poser = lambda *a: (_ for _ in ()).throw(OSError("disque plein"))
r = carte_tache.ecrire(COFFRE, DONNEES, analyser(bloc(tache(corps="echo deux"))), "assistant")
carte_tache._poser = pose
verifier("une écriture qui échoue se dit, et le journal ne prétend pas le contraire",
         code(r) == "echec" and lire(f"{COFFRE}/_MAINTENANCE/journal.md") == journal, r)
c = analyser(neuve)
poser(f"{REGISTRE}/neuve.md", tache("neuve", corps="echo un autre"))
verifier("créée par un autre depuis la carte : rien n'est écrasé",
         code(carte_tache.ecrire(COFFRE, DONNEES, c, "assistant")) == "a_change" and "un autre" in lire(f"{REGISTRE}/neuve.md"))
c = analyser(bloc(tache(corps="echo forge")))
verifier("une carte dont le texte ne correspond plus au bloc est rejugée depuis le bloc",
         "echo forge" in lire(f"{REGISTRE}/menage.md") if carte_tache.ecrire(
             COFFRE, DONNEES, dict(c, texte="autre chose"), "assistant")["statut"] == "ecrite" else False)

# --------------------------------------------------------------- 5. le second accord
ecrite = carte_tache.ecrire(COFFRE, DONNEES, analyser(bloc(tache(corps="echo trois"))), "assistant")
poser(f"{REGISTRE}/menage.md", tache(corps="echo glissée après l'accord"))
r = carte_tache.activer(COFFRE, ecrite)
verifier("changée après l'accord : rien ne s'active", r["instance"] == "echec" and not os.path.exists(APPELS), r)
ecrite = carte_tache.ecrire(COFFRE, DONNEES, analyser(bloc(tache(corps="echo trois"))), "assistant")
r = carte_tache.activer(COFFRE, ecrite)
arguments, noms = json.loads(lire(APPELS).splitlines()[-1])
verifier("activer appelle l'installateur pour cette seule tâche", r["instance"] == "faite"
         and arguments == ["--tache", "menage", "--appliquer"], (r, arguments))
verifier("… sans les secrets de l'interface", not [n for n in noms if n.startswith("OBSIA_UI")], noms)
verifier("… et montre ce qu'il a dit", "installateur : menage" in r["sortie"])
c = analyser(bloc(geste="suspendre"))
verifier("suspendre ne change que « actif »", [x for x in c["apercu"].splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")]
         == ["-actif: true", "+actif: false"], c["apercu"])
r = carte_tache.activer(COFFRE, carte_tache.ecrire(COFFRE, DONNEES, c, "assistant"))
verifier("… et le second accord retire le déclencheur", r["instance"] == "faite" and not os.path.exists(f"{TIMERS}menage"), r)
verifier("déjà suspendue : rien à écrire", code(analyser(bloc(geste="suspendre"))) == "identique")
ecrite = carte_tache.ecrire(COFFRE, DONNEES, analyser(bloc(tache(corps="echo quatre"))), "assistant")
for panne in ("panne", "muet"):
    poser(f"{T}/{panne}", "")
    r = carte_tache.activer(COFFRE, ecrite)
    verifier(f"un installateur en échec se dit ({panne})", r["instance"] == "echec", r)
    os.unlink(f"{T}/{panne}")
poser(f"{REGISTRE}/guillemets.md", tache("guillemets", actif='"true"'))
c = analyser(bloc(nom="guillemets", geste="suspendre"))
verifier("une tâche déjà écrite avec des guillemets se suspend quand même", "+actif: false" in c.get("apercu", ""), c["refus"])
r = carte_tache.ecrire(COFFRE, DONNEES, analyser(bloc(tache("ailleurs", executant="harness"), nom="ailleurs")), "assistant")
verifier("une tâche exécutée ailleurs ne propose pas de l'activer ici", r["statut"] == "ecrite" and r["instance"] == "", r)
subprocess.run(["git", "init", "-q", COFFRE], check=True)
for cle, valeur in (("user.name", "x"), ("user.email", "x@example.invalid")):
    subprocess.run(["git", "-C", COFFRE, "config", cle, valeur], check=True)
r = carte_tache.ecrire(COFFRE, DONNEES, analyser(bloc(tache("commise"), nom="commise")), "assistant")
suivis = subprocess.run(["git", "-C", COFFRE, "-c", "core.quotepath=off", "show", "--name-only", "--format=%s"],
                        capture_output=True, text=True).stdout
verifier("la tâche accordée est commitée, avec son seul aperçu", r["commit"] and "commise.md" in suivis
         and "menage.md" not in suivis, (r, suivis))

# --------------------------------------------------------------- 6. le vrai serveur
PROPOSITION = "Je propose.\n\n````tache\nnom: du-serveur\n---\n" + tache("du-serveur") + "````\n"
os.environ.update({"OBSIA_UI_TOKEN": "jeton", "OBSIA_VAULT_PATH": COFFRE, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": DONNEES,
                   "PATH": f"{fabriquer_agent(PROPOSITION)}{os.pathsep}{T}/bin{os.pathsep}{CHEMIN}"})
from obsia_ui import config, etats, server  # noqa: E402

srv = server.construire_serveur(config.charger())
base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
session = requete("POST", f"{base}/sessions", "jeton", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})[1]["id"]
requete("POST", f"{base}/sessions/{session}/tours", "jeton", {"instruction": "propose"})


def dernier():
    tours = requete("GET", f"{base}/sessions/{session}", "jeton")[1]["tours"]
    return tours[-1] if tours and tours[-1].get("tache") else None


tour = attendre(dernier, "la carte de la tâche") or {}
verifier("la carte arrive dans le tour, le bloc quitte la réponse",
         (tour.get("tache") or {}).get("statut") == "en_attente" and "echo" not in tour.get("reponse", "echo"), tour.get("tache"))


def decider(decision, tour_id=None):
    return requete("POST", f"{base}/sessions/{session}/tache", "jeton", {"tour": tour_id or tour.get("id"), "decision": decision})


verifier("un mot inconnu est refusé", decider("oui")[0] == 400)
verifier("remettre à plus tard ce qui n'est pas accepté est refusé", decider("plus_tard")[0] == 409)
verifier("activer avant d'avoir accepté est refusé", decider("activer")[0] == 409 and not os.path.exists(f"{REGISTRE}/du-serveur.md"))
reponses = []
fils = [threading.Thread(target=lambda: reponses.append(decider("ecrire")[0])) for _ in range(4)]
[f.start() for f in fils]
[f.join() for f in fils]
verifier("quatre clics ensemble : un seul accord compte", sorted(reponses) == [200, 409, 409, 409], reponses)
verifier("la tâche est au registre", lire(f"{REGISTRE}/du-serveur.md") == tache("du-serveur"))
attend = requete("GET", f"{base}/sessions/{session}", "jeton")[1]["tours"][-1]["tache"]
verifier("la conversation attend encore : le second accord", etats._attend(type("T", (), {
    "commandes_longues": [],
    "permission": None, "sous_agent": None, "courrier": None, "tache": attend})()), attend)
r, corps = decider("plus_tard")
verifier("« plus tard » laisse le déclencheur en l'état", r == 200 and corps["tache"]["instance"] == "renonce"
         and not os.path.exists(f"{TIMERS}du-serveur"), corps)
poser(f"{T}/panne", "")
r, corps = decider("activer")
verifier("… et reste activable ; un échec se dit", r == 200 and corps["tache"]["instance"] == "echec", corps)
os.unlink(f"{T}/panne")
r, corps = decider("activer")
verifier("le second accord active, même après un échec", r == 200 and corps["tache"]["instance"] == "faite" and os.path.exists(f"{TIMERS}du-serveur"), corps)
verifier("… une seule fois", decider("activer")[0] == 409)
verifier("un tour inconnu est refusé", decider("ecrire", "inconnu")[0] == 409)
srv.shutdown()

# ------------------------------------------------------------------- 6 bis. l'écran
node = shutil.which("node")
verifier("node est là", bool(node))
if node:
    script = f"""
const fs = require("fs"), vm = require("vm");
const ctx = {{ echapper: (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"),
              attribut: (s) => String(s).replace(/"/g, "&quot;") }};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync({RACINE + '/obsia_ui/static/courrier.js'!r}, "utf8"), ctx);
const c = {json.dumps(dict(analyser(bloc(tache("ecran", corps="echo '<b>gras</b>'"), nom="ecran"))))};
const rendre = (x) => ctx.carteDeTache({{ ...c, ...x }}, "t1");
console.log(JSON.stringify([rendre({{}}), rendre({{ statut: "refuse", refus: {{ motif: "parce que" }} }}),
  rendre({{ statut: "ecrite", instance: "en_attente" }}), rendre({{ statut: "ecrite", instance: "echec", sortie: "aïe" }}),
  rendre({{ statut: "ecrite", instance: "en_attente", actif: false }}), rendre({{ statut: "ecrite", instance: "renonce" }}),
  rendre({{ statut: "ecrite", instance: "faite" }}), rendre({{ mode: "agent", execute: "contradicteur" }})]));
"""
    r = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    vues = json.loads(r.stdout) if r.returncode == 0 else [""] * 8
    verifier("la carte montre ce qui sera lancé et le texte, sans pli ni balise active",
             vues[0].count("&lt;b&gt;gras") == 2 and "<b>" not in vues[0] and "<details" not in vues[0], r.stderr or vues[0])
    verifier("… avec deux boutons", 'data-tache-decision="ecrire"' in vues[0] and 'data-tache-decision="renoncer"' in vues[0]
             and 'decision="activer"' not in vues[0])
    verifier("un refus dit pourquoi, sans bouton", "parce que" in vues[1] and "<button" not in vues[1])
    verifier("le second accord a ses propres boutons", 'decision="activer"' in vues[2] and 'decision="ecrire"' not in vues[2])
    verifier("un échec montre ce qui a été dit, et se retente", "aïe" in vues[3] and 'decision="activer"' in vues[3])
    verifier("« plus tard » garde le bouton, une tâche en place n'en a plus", 'decision="activer"' in vues[5]
             and 'decision="plus_tard"' not in vues[5] and "<button" not in vues[6])
    verifier("une tâche d'agent dit que l'agent déclaré n'est pas imposé", "n'est pas imposé" in vues[7]
             and "n'est pas imposé" not in vues[0])
    verifier("une tâche suspendue parle de retirer", "Retirer" in vues[4] and "Activer" not in vues[4])

shutil.rmtree(T)
print(f"{len(ECHECS)} vérification(s) en échec" if ECHECS else "Toutes les vérifications passent.")
sys.exit(1 if ECHECS else 0)
