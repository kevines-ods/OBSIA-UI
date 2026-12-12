"""Harnais d'outils — tranche H3 : écrire (2026-11-15).

Ce que cette suite prouve, pour l'outil « ecrire » :

  1. la demande a la forme d'une écriture ACP (genre `edit`, chemin absolu,
     diff à l'écran) et passe par la même décision ;
  2. dans le coffre (dépôt de données), une écriture accordée laisse copie
     datée (ou note de création), preview et ligne de journal, et son effet
     est constaté ;
  3. dans un dépôt de code du coffre (`code/`, son propre git), elle s'écrit
     sans copie ;
  4. une écriture refusée n'écrit rien ; un secret (`.git/`, `.env`) est
     refusé même accordé ; un appel mal formé ne pose aucune question ;
  5. (2026-12-11) dans le dépôt de données, l'écriture accordée est commitée
     par le serveur — le fichier et ses deux témoins, eux seuls : le bac du
     terminal ne voit le dépôt du coffre qu'en lecture, l'agent ne peut pas
     committer lui-même. Le journal et les autres modifications restent hors
     du commit ; un commit refusé se dit, l'écriture reste.
"""
import json
import os
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import harnais  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


coffre = os.path.realpath(tempfile.mkdtemp(prefix="obsia-ecrire-"))
subprocess.run(["git", "init", "-q", coffre], check=True)
for cle, valeur in (("user.name", "essai"), ("user.email", "essai@exemple.invalid")):
    subprocess.run(["git", "-C", coffre, "config", cle, valeur], check=True)
demo = os.path.join(coffre, "PROJETS", "demo")
code = os.path.join(demo, "code")
os.makedirs(code)
subprocess.run(["git", "init", "-q", code], check=True)
carnet = os.path.join(demo, "carnet.md")
open(carnet, "w", encoding="utf-8").write("ligne 1\n")
# Une note d'un autre écrivain, modifiée et non commitée : elle ne doit jamais
# entrer dans le commit d'une écriture.
autre = os.path.join(demo, "autre.md")
open(autre, "w", encoding="utf-8").write("avant\n")
subprocess.run(["git", "-C", coffre, "add", "--", carnet, autre], check=True)
subprocess.run(["git", "-C", coffre, "commit", "-qm", "départ"], check=True)
open(autre, "w", encoding="utf-8").write("modifiée par quelqu'un d'autre\n")


def git(*args):
    return subprocess.run(["git", "-C", coffre, "-c", "core.quotePath=false", *args],
                          capture_output=True, text=True).stdout


def dernier_commit():
    return [l for l in git("show", "--format=%s", "--name-only", "HEAD").strip().splitlines() if l]

demandes = []


def accorder(d):
    demandes.append(d)
    return True


def refuser(d):
    demandes.append(d)
    return False


def ecrire(chemin, contenu, decision=accorder, brut=None):
    arguments = brut if brut is not None else json.dumps({"chemin": chemin, "contenu": contenu})
    return harnais.executer({"id": "c", "nom": "ecrire", "arguments": arguments}, decision, coffre, agent="assistant")


def fichiers(sous):
    dossier = os.path.join(coffre, "_MAINTENANCE", sous)
    return sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []


verifier("l'outil « ecrire » est offert", any(o["function"]["name"] == "ecrire" for o in harnais.OUTILS))

# 1 et 2. dans le coffre : témoins
r = ecrire("PROJETS/demo/carnet.md", "ligne 1\nligne 2\n")
d = demandes[-1]["toolCall"]
verifier("la demande est une écriture ACP, chemin absolu", d["kind"] == "edit" and d["locations"] == [{"path": carnet}], d)
verifier("… elle montre le diff", "+ligne 2" in json.dumps(d.get("content"), ensure_ascii=False), d.get("content"))
verifier("le fichier est écrit, et le modèle le sait", open(carnet).read() == "ligne 1\nligne 2\n" and r.startswith("Écrit"), r)
verifier("copie datée de l'ancien contenu", len(fichiers("copies")) == 1, fichiers("copies"))
verifier("preview conservé", len(fichiers("previews")) == 1, fichiers("previews"))
journal = os.path.join(coffre, "_MAINTENANCE", "journal.md")
verifier("action consignée au journal", os.path.exists(journal) and "carnet.md" in open(journal).read())

r = ecrire("PROJETS/demo/neuve.md", "Une note neuve.\n")
verifier("un fichier neuf : note de création", any("creation" in f for f in fichiers("copies")) and r.startswith("Écrit"),
         (r, fichiers("copies")))

# 5. le serveur commite l'écriture du coffre, avec ses témoins, eux seuls
c = dernier_commit()
verifier("l'écriture du coffre est commitée par le serveur, au nom de l'agent",
         c and c[0] == "obsia-ui : ecrire (assistant) — PROJETS/demo/neuve.md", c)
verifier("… le commit porte le fichier, son preview et sa note de création, rien d'autre",
         sorted(c[1:]) == sorted(["PROJETS/demo/neuve.md"] + [f"_MAINTENANCE/copies/{f}" for f in fichiers("copies") if "neuve" in f]
                                 + [f"_MAINTENANCE/previews/{f}" for f in fichiers("previews") if "neuve" in f]), c)
verifier("… ni le journal ni la note modifiée d'un autre écrivain n'y entrent",
         "_MAINTENANCE/journal.md" not in c and "PROJETS/demo/autre.md" not in c
         and "autre.md" in git("status", "--short"), (c, git("status", "--short")))
verifier("… et le modèle sait que c'est commité", "commité" in r and "non commité" not in r, r)
avant_commits = git("rev-list", "--count", "HEAD")
r = ecrire("PROJETS/demo/neuve.md", "Une note neuve, reprise.\n")
verifier("une écriture par-dessus : un commit de plus, avec sa copie datée",
         int(git("rev-list", "--count", "HEAD")) == int(avant_commits) + 1
         and any("copie" in n for n in dernier_commit()[1:]) and "PROJETS/demo/neuve.md" in dernier_commit(), dernier_commit())
# Un commit refusé (crochet qui refuse) : l'écriture reste, et se dit non commitée.
crochet = os.path.join(coffre, ".git", "hooks", "pre-commit")
open(crochet, "w").write("#!/bin/sh\nexit 1\n")
os.chmod(crochet, 0o755)
r = ecrire("PROJETS/demo/refus-commit.md", "x\n")
verifier("commit refusé : l'écriture reste, et le modèle lit « non commité » avec la raison",
         open(os.path.join(demo, "refus-commit.md")).read() == "x\n" and "non commité" in r, r)
verifier("… et rien ne reste indexé derrière lui", git("diff", "--cached", "--name-only").strip() == "", git("diff", "--cached", "--name-only"))
os.unlink(crochet)
# Relecture #326, n° 1 : le fichier change entre le contrôle et le commit. Le
# contrôle est trompé (il relit le contenu accordé), le disque porte autre
# chose : le commit qui embarque ce contenu est défait par git revert.
from obsia_ui import ecritures as module_ecritures, ligne_de_tour as module_ligne  # noqa: E402
vrai_lire = module_ecritures.lire
module_ecritures.lire = lambda chemin: ("y\n" if chemin.endswith("change.md") else vrai_lire(chemin))
vrai_git = module_ligne._git


def git_qui_change(coffre_, *args):
    if args[:1] == ("commit",):
        open(os.path.join(demo, "change.md"), "w").write("changé par un autre\n")
    return vrai_git(coffre_, *args)


module_ligne._git = git_qui_change
r = ecrire("PROJETS/demo/change.md", "y\n")
module_ligne._git, module_ecritures.lire = vrai_git, vrai_lire
verifier("relecture #326 : un contenu changé avant le commit n'y reste pas — défait par revert, dit « non commité »",
         "non commité" in r and git("show", "HEAD:PROJETS/demo/change.md") == "" and dernier_commit()[0].startswith("Revert"),
         (r, dernier_commit()))
verifier("… et le revert ne touche pas au disque : la version de l'autre écrivain et les traces restent",
         open(os.path.join(demo, "change.md")).read() == "changé par un autre\n"
         and any("change" in f for f in fichiers("previews")), fichiers("previews"))
# Relecture #326, n° 2 : un chemin déjà indexé par quelqu'un d'autre n'est ni
# emporté ni désindexé : pas de commit, et son index reste.
open(autre, "w").write("indexée par l'humain\n")
git("add", "--", "PROJETS/demo/autre.md")
r = ecrire("PROJETS/demo/autre.md", "écrasée par l'agent\n")
verifier("relecture #326 : un chemin déjà indexé — non commité, et l'index de l'autre reste",
         "non commité" in r and "PROJETS/demo/autre.md" in git("diff", "--cached", "--name-only")
         and git("show", ":PROJETS/demo/autre.md") == "indexée par l'humain\n", (r, git("diff", "--cached", "--name-only")))
git("reset", "-q", "--", "PROJETS/demo/autre.md")

# 3. dans code/ : sans copie
avant = (fichiers("copies"), fichiers("previews"))
r = ecrire("PROJETS/demo/code/app.py", "print('ok')\n")
verifier("dans code/ : écrit", open(os.path.join(code, "app.py")).read() == "print('ok')\n", r)
verifier("… sans copie ni preview", (fichiers("copies"), fichiers("previews")) == avant)
verifier("… et sans commit du serveur dans le dépôt de code", git_code := subprocess.run(
    ["git", "-C", code, "rev-list", "--all", "--count"], capture_output=True, text=True).stdout.strip() == "0", git_code)

# 4. refus
r = ecrire("PROJETS/demo/carnet.md", "écrasé\n", refuser)
verifier("le refus dit sa cause, pas un chemin faux", "ce n'est pas une erreur de chemin" in r, r)
verifier("refusée : rien n'est écrit", r.startswith("Refusé") and open(carnet).read() == "ligne 1\nligne 2\n", r)
r = ecrire("PROJETS/demo/code/.git/config", "[core]\n")
verifier("un secret (.git) est refusé même accordé", r.startswith("Refusé") and "[core]\n" != open(os.path.join(code, ".git", "config")).read(), r)
r = ecrire("PROJETS/demo/code/.env", "CLE=x\n")
verifier("un .env est refusé même accordé", r.startswith("Refusé") and not os.path.exists(os.path.join(code, ".env")), r)
# Un lien posé entre la décision et l'écriture ne la détourne pas.
dehors = os.path.realpath(tempfile.mkdtemp(prefix="obsia-dehors-"))
piege = os.path.join(demo, "piege.md")


def accorder_puis_detourner(d):
    os.symlink(os.path.join(dehors, "vole.md"), piege)
    return True


r = ecrire("PROJETS/demo/piege.md", "détourné\n", accorder_puis_detourner)
verifier("un lien posé après l'accord : refusé, rien hors zone",
         r.startswith("Refusé") and not os.path.exists(os.path.join(dehors, "vole.md")), r)
r = ecrire("NOUVEAU-DOSSIER/note.md", "x\n")
verifier("un dossier de premier niveau du coffre ne se crée pas",
         r.startswith("Erreur") and not os.path.exists(os.path.join(coffre, "NOUVEAU-DOSSIER")), r)
r = ecrire("PROJETS/demo/sous/neuve.md", "x\n")
verifier("un sous-dossier d'un dossier existant se crée", r.startswith("Écrit"), r)

demandes.clear()
r = ecrire(None, None, brut=json.dumps({"chemin": "x.md"}))
verifier("sans contenu : erreur, aucune question", r.startswith("Erreur") and not demandes, r)
r = ecrire(None, None, brut="{cassé")
verifier("JSON cassé : erreur, aucune question", r.startswith("Erreur") and not demandes, r)
r = ecrire("PROJETS/demo/gros.md", "x" * (harnais.LIMITE_ECRITURE + 1))
verifier("un contenu trop long : erreur, aucune question", r.startswith("Erreur") and not demandes, r)
r = ecrire("PROJETS/demo", "x")
verifier("un dossier ne s'écrase pas", r.startswith("Erreur") and os.path.isdir(demo), r)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
