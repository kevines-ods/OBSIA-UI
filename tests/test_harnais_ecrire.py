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
     refusé même accordé ; un appel mal formé ne pose aucune question.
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
demo = os.path.join(coffre, "0-PROJETS", "demo")
code = os.path.join(demo, "code")
os.makedirs(code)
subprocess.run(["git", "init", "-q", code], check=True)
carnet = os.path.join(demo, "carnet.md")
open(carnet, "w", encoding="utf-8").write("ligne 1\n")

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
r = ecrire("0-PROJETS/demo/carnet.md", "ligne 1\nligne 2\n")
d = demandes[-1]["toolCall"]
verifier("la demande est une écriture ACP, chemin absolu", d["kind"] == "edit" and d["locations"] == [{"path": carnet}], d)
verifier("… elle montre le diff", "+ligne 2" in json.dumps(d.get("content"), ensure_ascii=False), d.get("content"))
verifier("le fichier est écrit, et le modèle le sait", open(carnet).read() == "ligne 1\nligne 2\n" and r.startswith("Écrit"), r)
verifier("copie datée de l'ancien contenu", len(fichiers("copies")) == 1, fichiers("copies"))
verifier("preview conservé", len(fichiers("previews")) == 1, fichiers("previews"))
journal = os.path.join(coffre, "_MAINTENANCE", "journal.md")
verifier("action consignée au journal", os.path.exists(journal) and "carnet.md" in open(journal).read())

r = ecrire("0-PROJETS/demo/neuve.md", "Une note neuve.\n")
verifier("un fichier neuf : note de création", any("creation" in f for f in fichiers("copies")) and r.startswith("Écrit"),
         (r, fichiers("copies")))

# 3. dans code/ : sans copie
avant = (fichiers("copies"), fichiers("previews"))
r = ecrire("0-PROJETS/demo/code/app.py", "print('ok')\n")
verifier("dans code/ : écrit", open(os.path.join(code, "app.py")).read() == "print('ok')\n", r)
verifier("… sans copie ni preview", (fichiers("copies"), fichiers("previews")) == avant)

# 4. refus
r = ecrire("0-PROJETS/demo/carnet.md", "écrasé\n", refuser)
verifier("le refus dit sa cause, pas un chemin faux", "ce n'est pas une erreur de chemin" in r, r)
verifier("refusée : rien n'est écrit", r.startswith("Refusé") and open(carnet).read() == "ligne 1\nligne 2\n", r)
r = ecrire("0-PROJETS/demo/code/.git/config", "[core]\n")
verifier("un secret (.git) est refusé même accordé", r.startswith("Refusé") and "[core]\n" != open(os.path.join(code, ".git", "config")).read(), r)
r = ecrire("0-PROJETS/demo/code/.env", "CLE=x\n")
verifier("un .env est refusé même accordé", r.startswith("Refusé") and not os.path.exists(os.path.join(code, ".env")), r)
# Un lien posé entre la décision et l'écriture ne la détourne pas.
dehors = os.path.realpath(tempfile.mkdtemp(prefix="obsia-dehors-"))
piege = os.path.join(demo, "piege.md")


def accorder_puis_detourner(d):
    os.symlink(os.path.join(dehors, "vole.md"), piege)
    return True


r = ecrire("0-PROJETS/demo/piege.md", "détourné\n", accorder_puis_detourner)
verifier("un lien posé après l'accord : refusé, rien hors zone",
         r.startswith("Refusé") and not os.path.exists(os.path.join(dehors, "vole.md")), r)
r = ecrire("NOUVEAU-DOSSIER/note.md", "x\n")
verifier("un dossier de premier niveau du coffre ne se crée pas",
         r.startswith("Erreur") and not os.path.exists(os.path.join(coffre, "NOUVEAU-DOSSIER")), r)
r = ecrire("0-PROJETS/demo/sous/neuve.md", "x\n")
verifier("un sous-dossier d'un dossier existant se crée", r.startswith("Écrit"), r)

demandes.clear()
r = ecrire(None, None, brut=json.dumps({"chemin": "x.md"}))
verifier("sans contenu : erreur, aucune question", r.startswith("Erreur") and not demandes, r)
r = ecrire(None, None, brut="{cassé")
verifier("JSON cassé : erreur, aucune question", r.startswith("Erreur") and not demandes, r)
r = ecrire("0-PROJETS/demo/gros.md", "x" * (harnais.LIMITE_ECRITURE + 1))
verifier("un contenu trop long : erreur, aucune question", r.startswith("Erreur") and not demandes, r)
r = ecrire("0-PROJETS/demo", "x")
verifier("un dossier ne s'écrase pas", r.startswith("Erreur") and os.path.isdir(demo), r)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
