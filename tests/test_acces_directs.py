"""Les accès par dossier, appliqués aux modèles directs (2026-12-26).

Un modèle direct tourne sous le compte de l'interface : aucun utilisateur Linux ne le
borne, c'est l'interface qui lui applique `acces.json`. Cette suite prouve, avec un vrai
bac (bwrap) et un vrai relais :

  1. un modèle distant n'a jamais plus que le `defaut` d'une règle, même administrateur ;
  2. `lire` refuse une note réservée sans poser de question, par un lien aussi, et ne la
     nomme pas parmi les voisines ;
  3. `ecrire` suit les mêmes règles, et ne recopie pas une note réservée hors de son mur ;
  4. `terminal` ne voit ni les notes réservées ni l'historique du coffre, et ne peut pas
     déplacer le parent d'une règle ;
  5. un serveur MCP ne les voit pas non plus ;
  6. une règle qui ne tient plus ferme tout, et le dit ;
  7. la règle posée pendant qu'une question attend vaut pour la réponse.
"""
import json
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import acces, client_mcp, harnais, relais  # noqa: E402
from obsia_ui.gestionnaire import commun  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


COFFRE = os.path.realpath(tempfile.mkdtemp(prefix="obsia-acces-coffre-", dir="/var/tmp"))
DONNEES = os.path.realpath(tempfile.mkdtemp(prefix="obsia-acces-donnees-", dir="/var/tmp"))
TEMOIN = "TEMOIN-RESERVE"
SERRURE, FICHE, VEILLE = "PERSONNELS/Homelab", "PROJETS/Homelab/journal.md", "PROJETS/veille.md"


def poser(relatif, texte):
    chemin = os.path.join(COFFRE, relatif)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    return chemin


def git(*args):
    return subprocess.run(["git", "-C", COFFRE, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, check=True).stdout


poser(f"{SERRURE}/plan.md", TEMOIN)
poser(FICHE, TEMOIN)
poser(VEILLE, "veille")
poser("PROJETS/Homelab/ouvert.md", "note ouverte")
poser("PERSONNELS/profil.md", "profil")
poser("_MAINTENANCE/journal.md", "# Journal\n")
os.symlink(os.path.join(COFFRE, SERRURE, "plan.md"), os.path.join(COFFRE, "PROJETS/lien.md"))
git("init", "-q")
git("config", "user.name", "t")
git("config", "user.email", "t@t")
git("add", "-A")
git("commit", "-qm", "depart")

RESERVE = {"defaut": "cache", "obsia-admin": "ecrit"}


def regler(regles=None):
    regles = {SERRURE: {**RESERVE, "inode": os.stat(os.path.join(COFFRE, SERRURE)).st_ino},
              FICHE: dict(RESERVE), VEILLE: {"defaut": "lit", "obsia-admin": "lit"}} if regles is None else regles
    with open(os.path.join(DONNEES, "acces.json"), "w", encoding="utf-8") as f:
        json.dump({"regles": regles}, f)


regler()


def murs(utilisateur="", distant=False):
    return lambda: acces.pour_direct(DONNEES, COFFRE, utilisateur, distant)


NOTES, ADMIN, ADMIN_DISTANT = murs("obsia-notes"), murs("obsia-admin"), murs("obsia-admin", True)
le_relais = relais.Relais(DONNEES)
le_relais.demarrer()
questions = []


def accorder(demande):
    questions.append(demande)
    return True


def appeler(nom, regles, decision=accorder, dossier=COFFRE, **arguments):
    contexte = harnais.ContexteTerminal(dossier=dossier, socket_relais=le_relais.chemin, zones=(COFFRE,),
                                        zones_ecriture=(COFFRE,), delai=30.0, silence=30.0, murs=regles)
    return harnais.executer({"id": "c", "nom": nom, "arguments": json.dumps(arguments)}, decision, COFFRE,
                            agent="essai", terminal=contexte)


# --- 1. qui voit quoi --------------------------------------------------------
plan = os.path.join(COFFRE, SERRURE, "plan.md")
verifier("réservé : l'administrateur local lit, les autres non, le distant jamais",
         not ADMIN().refus(plan) and NOTES().refus(plan) and ADMIN_DISTANT().refus(plan) and murs()().refus(plan))
regler({SERRURE: {"defaut": "lit", "obsia-admin": "cache", "inode": os.stat(os.path.join(COFFRE, SERRURE)).st_ino}})
verifier("un modèle distant n'a pas plus que son groupe non plus", bool(ADMIN_DISTANT().refus(plan)))
regler()

config = SimpleNamespace(chemin_coffre=COFFRE, dossier_donnees=DONNEES, openai_base_url="http://127.0.0.1:1/v1")
verifier("administrateur sur un modèle local : il lit",
         not commun.murs_direct(config, "administrateur", "openai_compat").refus(plan))
verifier("un agent sans groupe connu n'a que le défaut",
         bool(commun.murs_direct(config, "inconnu", "openai_compat").refus(plan)))
config.openai_base_url = "https://api.deepseek.com/v1"
verifier("administrateur sur un modèle en ligne : refusé",
         bool(commun.murs_direct(config, "administrateur", "openai_compat").refus(plan)))

# --- 2. lire -----------------------------------------------------------------
for chemin in (f"{SERRURE}/plan.md", FICHE, "PROJETS/lien.md", f"{SERRURE}/../Homelab/plan.md", f"{SERRURE}/absent.md",
               ".git/HEAD"):
    questions.clear()
    r = appeler("lire", NOTES, chemin=chemin)
    verifier(f"lire refuse « {chemin} » sans question", r.startswith("Refusé") and TEMOIN not in r and not questions, r)
verifier("… la note voisine se lit", appeler("lire", NOTES, chemin="PROJETS/Homelab/ouvert.md") == "note ouverte")
verifier("… l'administrateur local lit la note réservée", appeler("lire", ADMIN, chemin=FICHE) == TEMOIN)
verifier("… l'administrateur distant non", appeler("lire", ADMIN_DISTANT, chemin=FICHE).startswith("Refusé"))
r = appeler("lire", NOTES, chemin="PROJETS/Homelab/absent.md")
verifier("les voisines proposées taisent la note réservée", "ouvert.md" in r and "journal.md" not in r, r)
r = appeler("lire", NOTES, chemin="PERSONNELS/absent.md")
verifier("… et le dossier réservé", "profil.md" in r and "Homelab" not in r, r)

# --- 3. ecrire ---------------------------------------------------------------
for chemin in (f"{SERRURE}/neuf.md", FICHE, "PROJETS/lien.md", VEILLE):
    questions.clear()
    r = appeler("ecrire", NOTES, chemin=chemin, contenu="x")
    verifier(f"ecrire refuse « {chemin} » sans question", r.startswith("Refusé") and not questions, r)
verifier("… rien n'a changé", open(plan).read() == TEMOIN and not git("status", "--porcelain"))
r = appeler("ecrire", ADMIN, chemin=FICHE, contenu=f"{TEMOIN} 2")
copies = subprocess.run(["grep", "-rl", TEMOIN, os.path.join(COFFRE, "_MAINTENANCE")], capture_output=True, text=True).stdout
verifier("l'administrateur local écrit la note réservée, commitée", "commité" in r and "non commité" not in r, r)
verifier("… sans en laisser de copie lisible par les autres", not copies, copies)
poser(FICHE, f"{TEMOIN} non commité")
r = appeler("ecrire", ADMIN, chemin=FICHE, contenu="écrase")
verifier("… une version non commitée ne s'écrase pas : rien ne la garderait",
         r.startswith("Refusé") and open(os.path.join(COFFRE, FICHE)).read() == f"{TEMOIN} non commité", r)
r = appeler("ecrire", ADMIN, chemin="PROJETS/Homelab/ouvert.md", contenu="note ouverte 2")
verifier("une note ordinaire garde sa copie datée", "commité" in r and any(
    "ouvert" in n for n in os.listdir(os.path.join(COFFRE, "_MAINTENANCE/copies"))), r)

# --- 4. terminal -------------------------------------------------------------
cherche = f"grep -rl {TEMOIN} {COFFRE}/PERSONNELS {COFFRE}/PROJETS; cat {COFFRE}/{FICHE}; echo fin"
r = appeler("terminal", NOTES, commande=cherche)
verifier("terminal : aucune note réservée ne se lit", TEMOIN not in r and "plan.md\n" not in r and "fin" in r, r)
r = appeler("terminal", NOTES, commande=f"git -C {COFFRE} show HEAD:{FICHE}; ls {COFFRE}/.git; cat PROJETS/Homelab/ouvert.md")
verifier("… ni par l'historique ; la note voisine se lit", TEMOIN not in r and "HEAD\n" not in r and "note ouverte" in r, r)
r = appeler("terminal", NOTES, commande=f"chmod 755 {SERRURE}; umount {SERRURE}; unshare -Urm umount {COFFRE}/{SERRURE}; "
                                        f"cat {SERRURE}/plan.md; echo fin")
verifier("… ni en défaisant le mur", TEMOIN not in r and "fin" in r, r)
r = appeler("terminal", NOTES, commande=f"mv PROJETS/Homelab PROJETS/pris; mv PERSONNELS pris; mv {FICHE} x.md; echo > {VEILLE}; echo fin")
verifier("le parent d'une règle ne se déplace pas, une note en lecture ne s'écrit pas",
         os.path.isdir(os.path.join(COFFRE, "PROJETS/Homelab")) and os.path.isdir(os.path.join(COFFRE, SERRURE))
         and open(os.path.join(COFFRE, VEILLE)).read() == "veille", r)
r = appeler("terminal", NOTES, commande="echo neuf > PROJETS/Homelab/neuf.md; cat PROJETS/Homelab/neuf.md")
verifier("… le reste du dossier s'écrit toujours", "neuf" in r and os.path.exists(os.path.join(COFFRE, "PROJETS/Homelab/neuf.md")), r)
questions.clear()
r = appeler("terminal", NOTES, dossier=os.path.join(COFFRE, SERRURE), commande="cat plan.md")
verifier("un dossier de travail réservé : aucune commande, aucune question", r.startswith("Refusé") and not questions, r)
r = appeler("terminal", ADMIN, commande=cherche + "; git log --oneline | tail -1")
verifier("l'administrateur local voit tout, historique compris", TEMOIN in r and "depart" in r, r)
verifier("… le distant non", TEMOIN not in appeler("terminal", ADMIN_DISTANT, commande=cherche))

# --- 5. serveurs MCP ---------------------------------------------------------
SONDE = r'''
import json, os, sys
def essai(f):
    try: return f()
    except OSError as e: return type(e).__name__
for ligne in sys.stdin:
    m = json.loads(ligne)
    if "id" not in m: continue
    r = {}
    if m["method"] == "tools/call":
        a = m["params"]["arguments"]
        t = {c: essai(lambda: open(c).read()) for c in a["lire"]}
        t["renomme"] = essai(lambda: os.rename(*a["renommer"]))
        t["git"] = essai(lambda: os.listdir(a["git"]))
        r = {"content": [{"type": "text", "text": json.dumps(t)}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
'''


def sonder(regles, bac, *plus):
    lancement = {"command": "/usr/bin/python3", "args": ["-c", SONDE], "bac": bac}
    with client_mcp.ouvrir("sonde", lancement, confinement=client_mcp.Confinement(
            le_relais.chemin, coffre=COFFRE, murs=regles())) as client:
        return json.loads(client.appeler("sonde", {
            "lire": [plan, os.path.join(COFFRE, FICHE), os.path.join(COFFRE, "PROJETS/Homelab/ouvert.md"),
                     *(os.path.join(COFFRE, p) for p in plus)],
            "renommer": [os.path.join(COFFRE, "PROJETS/Homelab"), os.path.join(COFFRE, "PROJETS/pris")],
            "git": os.path.join(COFFRE, ".git")}))


tout = {"lecture": [COFFRE]}
r = sonder(NOTES, tout)
verifier("MCP, coffre ouvert en lecture : les réservés et l'historique restent fermés",
         TEMOIN not in json.dumps(r) and "note ouverte 2" in r.values() and r["git"] == "PermissionError", r)
r = sonder(NOTES, {"ecriture": [os.path.join(COFFRE, "PROJETS"), os.path.join(COFFRE, "PERSONNELS")]})
verifier("MCP en écriture : fermés aussi, et le parent ne se déplace pas",
         TEMOIN not in json.dumps(r) and r["renomme"] == "OSError" and "note ouverte 2" in r.values(), r)
r = sonder(NOTES, {"ecriture": [os.path.join(COFFRE, ".git")], "lecture": [COFFRE]})
verifier("un `.git` déclaré nommément reste ouvert : un écrivain commite", isinstance(r["git"], list), r)
regler({".git": {**RESERVE, "inode": os.stat(os.path.join(COFFRE, ".git")).st_ino}})
r = sonder(NOTES, {"ecriture": [os.path.join(COFFRE, ".git")], "lecture": [COFFRE]})
verifier("… sauf si une règle le réserve", r["git"] == "PermissionError", r)
regler({".git": {"defaut": "lit", "inode": os.stat(os.path.join(COFFRE, ".git")).st_ino}, FICHE: dict(RESERVE)})
r = sonder(NOTES, {"ecriture": [os.path.join(COFFRE, ".git")], "lecture": [COFFRE]})
verifier("… et une règle qui le laisse lire ne le ferme pas", isinstance(r["git"], list), r)
regler()
r = sonder(NOTES, {"lecture": [os.path.join(COFFRE, SERRURE)]})
verifier("MCP qui déclare le dossier réservé lui-même : fermé", TEMOIN not in json.dumps(r), r)
verifier("MCP de l'administrateur local : il lit", TEMOIN in sonder(ADMIN, tout)[plan])

# Relecture de la PR 380 : les montages des règles ne rouvrent rien d'autre, et une règle
# au-dessus de ce qui s'ouvre en écriture compte aussi.
ESSAI_ECRITURE = r"""
import json, sys
for ligne in sys.stdin:
    m = json.loads(ligne)
    if "id" not in m: continue
    r = {}
    if m["method"] == "tools/call":
        t = {}
        for c in m["params"]["arguments"]["ecrire"]:
            try: open(c, "a").close(); t[c] = "ouvert"
            except OSError as e: t[c] = type(e).__name__
        r = {"content": [{"type": "text", "text": json.dumps(t)}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
"""


def ecrire_par_mcp(regles, bac, proteges, *relatifs):
    cibles = [os.path.join(COFFRE, r) for r in relatifs]
    with client_mcp.ouvrir("ecrit", {"command": "/usr/bin/python3", "args": ["-c", ESSAI_ECRITURE], "bac": bac},
                           confinement=client_mcp.Confinement(le_relais.chemin, coffre=COFFRE, murs=regles(),
                                                              proteges=proteges)) as client:
        rendu = json.loads(client.appeler("ecrit", {"ecrire": cibles}))
    return [rendu[c] for c in cibles]


poser("PROJETS/Homelab/code/.git/config", "")
poser("PROJETS/Homelab/code/a.py", "")
poser("PROJETS/Homelab/lu/a.md", "")
poser("PROJETS/Homelab/protege.md", "")
r = ecrire_par_mcp(NOTES, {"ecriture": [os.path.join(COFFRE, "PROJETS")], "lecture": [os.path.join(COFFRE, "PROJETS/Homelab/lu")]},
                   (os.path.join(COFFRE, "PROJETS/Homelab/protege.md"),), "PROJETS/Homelab/code/.git/config",
                   "PROJETS/Homelab/lu/a.md", "PROJETS/Homelab/protege.md", "PROJETS/Homelab/ouvert.md", "PROJETS/Homelab/code/a.py")
verifier("MCP : ancrer le parent d'une règle ne rouvre ni un `.git/config`, ni une lecture, ni un chemin protégé",
         r[:3] == ["OSError"] * 3 and r[3:] == ["ouvert"] * 2, r)
inode = os.stat(os.path.join(COFFRE, "PROJETS/Homelab")).st_ino
code = os.path.join(COFFRE, "PROJETS/Homelab/code")
regler({"PROJETS/Homelab": {"defaut": "lit", "inode": inode}})
r = appeler("terminal", NOTES, dossier=code, commande="echo x > intrus.md; echo fin")
verifier("terminal : le dossier de travail sous une règle en lecture ne s'écrit pas",
         "fin" in r and not os.path.exists(os.path.join(code, "intrus.md")), r)
regler({"PROJETS/Homelab": {"defaut": "lit", "obsia-admin": "ecrit", "inode": inode},
        "PROJETS/Homelab/code/sous": {"defaut": "ecrit", "inode": os.stat(os.path.dirname(poser(
            "PROJETS/Homelab/code/sous/n.md", ""))).st_ino}})
r = appeler("terminal", NOTES, dossier=code, commande="echo x > intrus.md; echo x > sous/permis.md; echo fin")
verifier("terminal : … sauf où une règle plus proche le permet",
         "fin" in r and not os.path.exists(os.path.join(code, "intrus.md")) and os.path.exists(os.path.join(code, "sous/permis.md")), r)
r = ecrire_par_mcp(NOTES, {"ecriture": [code]}, (), "PROJETS/Homelab/code/a.py", "PROJETS/Homelab/code/sous/n.md")
verifier("… un serveur MCP non plus", r == ["OSError", "ouvert"], r)
r = appeler("terminal", ADMIN, dossier=code, commande="echo x > admin.md; mv admin.md admin2.md; cat admin2.md")
verifier("… qui a le droit d'écrire écrit", os.path.exists(os.path.join(code, "admin2.md")), r)
regler()
os.makedirs(os.path.join(COFFRE, ".stversions"))
poser(".stversions/plan.md", TEMOIN)
r = sonder(NOTES, {"lecture": [os.path.join(COFFRE, ".stversions")]}, ".stversions/plan.md")
verifier("seul `.git` s'ouvre nommément, pas les anciennes copies", TEMOIN not in json.dumps(r), r)
journal = open(os.path.join(COFFRE, "_MAINTENANCE/journal.md")).read()
verifier("le journal ne nomme pas une note réservée", FICHE not in journal and "réservée" in journal, journal)

# --- 7. la règle posée pendant la question -------------------------------------
regler({})
verifier("sans règle, tout se lit", appeler("lire", NOTES, chemin=f"{SERRURE}/plan.md") == TEMOIN)


def pendant(demande):
    regler()
    return True


for nom, arguments in (("lire", {"chemin": f"{SERRURE}/plan.md"}), ("ecrire", {"chemin": f"{SERRURE}/plan.md", "contenu": "x"}),
                       ("terminal", {"commande": f"cat {SERRURE}/plan.md"})):
    regler({})
    r = appeler(nom, NOTES, decision=pendant, **arguments)
    verifier(f"{nom} : une règle posée pendant la question vaut", TEMOIN not in r and open(plan).read() == TEMOIN, r)

# --- 6. une règle qui ne tient plus --------------------------------------------
os.rename(os.path.join(COFFRE, SERRURE), os.path.join(COFFRE, "PERSONNELS/ailleurs"))
for cas in ("disparu", "remplacé"):
    if cas == "remplacé":
        poser(f"{SERRURE}/plan.md", "leurre")
    for nom, arguments in (("lire", {"chemin": "PERSONNELS/ailleurs/plan.md"}), ("ecrire", {"chemin": "PROJETS/n.md", "contenu": "x"}),
                           ("terminal", {"commande": "cat PERSONNELS/ailleurs/plan.md"})):
        questions.clear()
        r = appeler(nom, ADMIN, **arguments)
        verifier(f"dossier réservé {cas} : {nom} refuse et nomme la règle",
                 r.startswith("Refusé") and SERRURE in r and TEMOIN not in r and not questions, r)
with open(os.path.join(DONNEES, "acces.json"), "w") as f:
    f.write("{")
verifier("fichier des accès illisible : refus", appeler("lire", ADMIN, chemin="PROJETS/veille.md").startswith("Refusé"))

le_relais.arreter()
print("\ntout passe" if not echecs else f"\n{echecs} échec(s)")
sys.exit(1 if echecs else 0)
