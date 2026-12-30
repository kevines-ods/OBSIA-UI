"""Une note écrite par un compte reste modifiable par l'autre (`obsia_ui.ouverture`).

  1. un fichier privé renommé dans le coffre, un fichier déplacé, un dossier déplacé
     reçoivent les droits promis par leur dossier ; rien n'est retiré ;
  2. aucun lien suivi, aucun mur touché, rien hors du coffre ;
  3. ce que la personne s'est réservé (600) le reste quand l'interface passe ;
  4. l'installation pose les droits d'un compte, et les retire à l'identique ;
  5. le nom des murs est celui du lanceur.

Usage : python3 tests/test_ouvrir_les_notes.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)

from obsia_ui import commiter, ouverture  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


# Deux comptes qui n'existent pas ici : leurs droits se lisent comme le système les juge.
AGENT, AUTRE = commiter.Lecteur(64001, frozenset()), commiter.Lecteur(64002, frozenset())
T = tempfile.mkdtemp(prefix="obsia-ouvrir-", dir=os.environ.get("RUNNER_TEMP"))
COFFRE = f"{T}/coffre"
os.umask(0o022)
for d in ("PROJETS/alpha/code", "PROJETS/tâches-planifiées", "SAVOIRS", "OBSIA", "SAVOIRS/.git"):
    os.makedirs(f"{COFFRE}/{d}")


def ecrire(chemin, mode=0o644):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("texte")
    os.chmod(chemin, mode)
    return chemin


def droits(chemin, qui=AGENT):
    """Les droits réels de ce compte, comme « rwx »."""
    fd = os.open(chemin, os.O_RDONLY)
    try:
        return "".join(lettre for droit, lettre in ((4, "r"), (2, "w"), (1, "x")) if commiter._permet(fd, qui, droit))
    finally:
        os.close(fd)


def tout(chemin):
    """Tous les droits sous `chemin`, pour comparer avant et après."""
    vus = {}
    for d, sous, fichiers in os.walk(chemin):
        for nom in [".", *sous, *fichiers]:
            c = os.path.join(d, nom)
            if not os.path.islink(c) and (os.path.isfile(c) or os.path.isdir(c)):
                fd = os.open(c, os.O_RDONLY)
                vus[c] = (ouverture.lire(fd, ouverture.ACCES), ouverture.lire(fd, ouverture.DEFAUT), os.fstat(fd).st_mode)
                os.close(fd)
    return vus


# ------------------------------------------------------------ 4. l'installation
ancienne = ecrire(f"{COFFRE}/SAVOIRS/ancienne.md")
reservee = ecrire(f"{COFFRE}/SAVOIRS/reservee.md", 0o600)
for c in (f"{COFFRE}/PROJETS/alpha/code/c.py", f"{COFFRE}/PROJETS/tâches-planifiées/t.md", f"{COFFRE}/OBSIA/o.md",
          f"{COFFRE}/CLAUDE.md", f"{COFFRE}/PROJETS/alpha/CLAUDE.md", f"{COFFRE}/SAVOIRS/.git/config"):
    ecrire(c)
avant = tout(COFFRE)
verifier("sans droits promis, ouvrir ne change rien", ouverture.ouvrir(COFFRE) == 0 and tout(COFFRE) == avant)
ouverture.poser(COFFRE, [AGENT.uid, AUTRE.uid])
verifier("poser ouvre une note existante aux deux comptes", droits(ancienne) == droits(ancienne, AUTRE) == "rw", droits(ancienne))
verifier("… et les dossiers", droits(f"{COFFRE}/PROJETS/alpha") == "rwx")
verifier("poser laisse fermé un fichier réservé", droits(reservee) == "")
MURS = ("PROJETS/alpha/code", "PROJETS/alpha/code/c.py", "PROJETS/tâches-planifiées", "PROJETS/tâches-planifiées/t.md",
        "OBSIA", "OBSIA/o.md", "CLAUDE.md", "PROJETS/alpha/CLAUDE.md", "SAVOIRS/.git", "SAVOIRS/.git/config", ".")
verifier("poser ne touche aucun mur", all("w" not in droits(f"{COFFRE}/{m}") for m in MURS),
         [m for m in MURS if "w" in droits(f"{COFFRE}/{m}")])
verifier("une note créée sur place est ouverte d'elle-même",
         "w" in droits(shutil.copyfile(ancienne, f"{COFFRE}/SAVOIRS/sur-place.md")))
verifier("poser deux fois ne change plus rien", ouverture.poser(COFFRE, [AGENT.uid, AUTRE.uid]) == 0)

# ----------------------------------------------------- 1. les droits du dossier
privee = f"{COFFRE}/SAVOIRS/privee.md"
fd, provisoire = tempfile.mkstemp(dir=f"{COFFRE}/SAVOIRS")
os.close(fd)
os.rename(provisoire, privee)
deplacee = f"{COFFRE}/PROJETS/alpha/deplacee.md"
os.rename(ecrire(f"{T}/deplacee.md"), deplacee)
script = f"{COFFRE}/PROJETS/alpha/script.sh"
os.rename(ecrire(f"{T}/script.sh", 0o700), script)
os.makedirs(f"{T}/dossier/dedans", 0o700)
ecrire(f"{T}/dossier/dedans/note.md", 0o600)
os.rename(f"{T}/dossier", f"{COFFRE}/PROJETS/alpha/dossier")
verifier("le défaut existe : ces fichiers sont fermés à l'autre compte",
         "w" not in droits(privee) + droits(deplacee), (droits(privee), droits(deplacee)))
ouverture.ouvrir(COFFRE)
verifier("un fichier privé renommé redevient modifiable", droits(privee) == droits(privee, AUTRE) == "rw", droits(privee))
verifier("un fichier déplacé aussi, sans devenir exécutable", droits(deplacee) == "rw", droits(deplacee))
verifier("un script garde l'exécution", droits(script) == "rwx", droits(script))
dedans = f"{COFFRE}/PROJETS/alpha/dossier/dedans"
verifier("un dossier déplacé s'ouvre avec son contenu", droits(dedans) == "rwx" and droits(f"{dedans}/note.md") == "rw")
verifier("… et ce qu'on y crée ensuite", droits(ecrire(f"{dedans}/apres.md")) in ("rw", "r")
         and "w" in droits(shutil.copyfile(ancienne, f"{dedans}/apres2.md")))
verifier("une note du coffre reste lisible à tous", os.stat(privee).st_mode & 0o004)
ouverture.ouvrir(COFFRE)
apres = tout(COFFRE)
verifier("une passe de plus ne change rien", ouverture.ouvrir(COFFRE) == 0 and tout(COFFRE) == apres)

# Un dossier qui ne promet rien à un compte nommé n'a pas de masque : le groupe se borne lui-même.
sans_masque = f"{T}/autre/SAVOIRS"
os.makedirs(sans_masque)
fd = os.open(sans_masque, os.O_RDONLY)
ouverture.ecrire(fd, ouverture.DEFAUT, ouverture._du_mode(0o775))
os.close(fd)
os.rename(ecrire(f"{T}/groupe.md"), f"{sans_masque}/groupe.md")
ouverture.ouvrir(f"{T}/autre")
verifier("le groupe non plus ne gagne pas l'exécution", os.stat(f"{sans_masque}/groupe.md").st_mode & 0o111 == 0,
         oct(os.stat(f"{sans_masque}/groupe.md").st_mode))

# ------------------------------------------------------------ 2. liens et murs
dehors = ecrire(f"{T}/dehors.md", 0o600)
os.makedirs(f"{T}/dossier-dehors", 0o700)
ecrire(f"{T}/dossier-dehors/x.md", 0o600)
os.symlink(dehors, f"{COFFRE}/SAVOIRS/lien.md")
os.symlink(f"{T}/dossier-dehors", f"{COFFRE}/SAVOIRS/lien")
os.mkfifo(f"{COFFRE}/SAVOIRS/tube")
mur = ecrire(f"{COFFRE}/PROJETS/alpha/code/prive.py", 0o600)
ouverture.ouvrir(COFFRE)
verifier("aucun lien suivi", all(os.stat(c).st_mode & 0o077 == 0 for c in (dehors, f"{T}/dossier-dehors", f"{T}/dossier-dehors/x.md")))
verifier("aucun mur ouvert", os.stat(mur).st_mode & 0o077 == 0)
shutil.move(f"{COFFRE}/SAVOIRS", f"{T}/vrai")
os.symlink(f"{T}/dossier-dehors", f"{COFFRE}/SAVOIRS")
ouverture.ouvrir(COFFRE)
verifier("un dossier du haut remplacé par un lien n'est pas suivi", os.stat(f"{T}/dossier-dehors/x.md").st_mode & 0o077 == 0)
os.unlink(f"{COFFRE}/SAVOIRS")
shutil.move(f"{T}/vrai", f"{COFFRE}/SAVOIRS")

# ---------------------------------------------------- 3. le passage de l'interface
verifier("ouvert plus haut par son propre compte, sinon rien à prouver", droits(reservee) == "rw")
os.chmod(reservee, 0o600)
etroite = f"{COFFRE}/SAVOIRS/etroite.md"
os.rename(ecrire(f"{T}/etroite.md"), etroite)
ouverture.ouvrir(COFFRE, aussi_prives=False)
verifier("l'interface laisse fermé ce que la personne s'est réservé", droits(reservee) == "")
verifier("… et ouvre ses autres notes", droits(etroite) == "rw")

# -------------------------------------------------------------- 4 bis. le retrait
ouverture.retirer(COFFRE, [AGENT.uid])
verifier("retirer ôte ce compte seul", "w" not in droits(ancienne) and droits(ancienne, AUTRE) == "rw")
verifier("… des dossiers et de ce qu'ils promettent", not any(
    (ouverture.UTILISATEUR, AGENT.uid) in acl for acls in tout(COFFRE).values() for acl in acls[:2]))
r = subprocess.run([sys.executable, "-I", f"{RACINE}/obsia_ui/ouverture.py", "poser", COFFRE, str(AGENT.uid)],
                   capture_output=True, text=True)
verifier("lancé seul, comme installé", r.returncode == 0 and droits(ancienne) == "rw", r.stderr)
r = subprocess.run([sys.executable, "-I", f"{RACINE}/obsia_ui/ouverture.py", "poser", COFFRE], capture_output=True)
verifier("un ordre incomplet est refusé", r.returncode == 64)

# --------------------------------------------------------------- 5. mêmes murs
with open(f"{RACINE}/deploiement/isolation/lanceur", encoding="utf-8") as f:
    source = f.read()
pose = {}
exec("\n".join(re.findall(r"^(?:OUVERTS|FERMES|NOMS_FERMES) = [({].*?[)}]$", source, re.M | re.S)), pose)
verifier("les murs sont ceux du lanceur", set(pose["OUVERTS"]) == set(ouverture.DOSSIERS_OUVERTS)
         and set(pose["FERMES"]) == ouverture.CHEMINS_FERMES and pose["NOMS_FERMES"] == ouverture.NOMS_FERMES)

shutil.rmtree(T)
print(f"{len(ECHECS)} vérification(s) en échec" if ECHECS else "Toutes les vérifications passent.")
sys.exit(1 if ECHECS else 0)
