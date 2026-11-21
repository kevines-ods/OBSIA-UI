"""Lecture bornée par les chemins (chantier « autonome sans cartes inutiles », N1, 2026-11-20).

Décision de l'utilisateur : en autonome, une commande de lecture d'un modèle
distant passe sans carte si chaque chemin qu'elle nomme reste dans une
**zone** — le coffre, ou le dossier des worktrees d'agents —, hors élément
caché et hors secret. Les lectures relatives au dossier de travail (#262)
restent permises ; s'y ajoutent les chemins absolus dans une zone, `cd` vers
une zone, `2>/dev/null` et `2>&1`, `echo`, `whoami`, `hostname`, et git en
lecture (log, diff, show) avec ses options, sauf celles qui écrivent, lisent
hors du dépôt ou exécutent. `ls` est désormais borné comme les autres
lectures. Le bac du harnais monte le dossier des worktrees en lecture seule :
sans quoi la zone serait promise mais invisible.

Usage : python3 tests/test_lecture_bornee.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import harnais, niveaux  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = os.path.realpath(tempfile.mkdtemp(prefix="obsia-lecture-bornee-"))
coffre = os.path.join(racine, "coffre")
worktrees = os.path.join(racine, "worktrees")
dehors = os.path.join(racine, "dehors")
for d in (os.path.join(coffre, "0-PROJETS", "p", "code"), os.path.join(worktrees, "batisseur-x"), dehors):
    os.makedirs(d)
# Un lien du coffre qui pointe dehors : suivi, il sortirait de la zone.
os.symlink(dehors, os.path.join(coffre, "lien-dehors"))
ZONES = (coffre, worktrees)
C, W = coffre, worktrees

PERMISES = [
    f"ls -la {C}/0-PROJETS/", f"ls {C}", f"cat {C}/0-PROJETS/p/code/a.py",
    f"head -n 20 {W}/batisseur-x/README.md", f"grep -n def {C}/0-PROJETS/p/code/a.py",
    f"grep -rn motif {W}/batisseur-x", f"find {C}/0-PROJETS -maxdepth 2 -type d",
    f"wc -l {C}/0-PROJETS/p/code/a.py",
    f'cd "{C}/0-PROJETS/p/code" && grep -n x a.py', f"cd {W}/batisseur-x && cat README.md",
    f"ls -la {C}/0-PROJETS/ 2>/dev/null", f"cat {C}/a.md 2>&1 | head -5", "cat a.md 2> /dev/null",
    'echo "=== fichiers ==="', "echo ---", "whoami", "hostname",
    f'ls -la {C}/0-PROJETS/ 2>/dev/null; echo "---"; ls {C}',
    "git log --oneline --since=yesterday -n 5", "git log --format='%h %s' -- docs",
    "git log --author=kev --grep=fil -i --no-merges --date=short", "git log -S motif -G 'a.b' main..HEAD",
    "git diff --stat origin/main...HEAD -- src/a.py", "git show HEAD~2:docs/PLAN.md",
    "git add -A", "git add src/a.py docs", "git commit -m 'N1 : x'",
    "git diff --stat HEAD~3", "git diff -U0 HEAD -- a.py", "git show --format=%B HEAD",
    "git log -p -2", "git show HEAD:README.md",
    # #262 tient toujours : les lectures relatives au dossier de travail.
    "cat README.md", "grep -rn motif src", "cd docs && cat CADRAGE.md",
]
DEMANDEES = [
    # Hors zone
    "cat /etc/passwd", f"ls {dehors}", "ls /", "ls /home", f"cat {racine}/x",
    f"cat {C}/../dehors/x", f"cd {dehors} && cat x", "cd /tmp && ls", "find / -name x",
    f"cat {C}/lien-dehors/x", f"ls {C}/lien-dehors",
    # Un nom voisin d'une zone n'est pas la zone.
    f"cat {C}-bis/x", f"ls {W}2",
    # Cachés et secrets, même dans une zone
    f"cat {C}/.git/config", f"cat {C}/0-PROJETS/p/code/.env", f"ls {C}/.obsidian",
    f"cat {W}/batisseur-x/server.key", f"head {C}/id_ed25519",
    # Ce que bash développerait, `ls` compris désormais
    "ls ~", "echo sk-proj-A1b2C3d4E5f6G7h8I9j0KlMnOp", f"grep -r sk-proj-A1b2C3d4E5f6G7h8I9j0KlMnOp {C}", "ls $HOME", "ls -la \"$HOME\"", "echo $HOME", 'echo "HOME=$HOME"', "echo ~", "ls *",
    # Redirections autres que vers /dev/null ou la sortie
    f"ls {C} 2>/tmp/x", f"cat {C}/a > {C}/b", "cat a 1>/dev/null", "cat a &>/dev/null",
    "cat a 2>/dev/nullx", "cat a 2>&3",
    # git qui écrit, lit hors du dépôt ou exécute
    "git diff --output=x", "git log --output x", "git show --output=/tmp/x HEAD",
    "git diff --no-index /etc/passwd a", "git diff --ext-diff", "git log --textconv",
    "git diff -Oordre", "git diff -O ordre", "git log --open-files-in-pager",
    "git -C /etc log", "git -c core.pager=sh log",
    # … y compris par ce que bash développe, qu'aucune liste d'interdits ne voit
    "git log -1 --format=%B --out{put,}=conftest.py", "git diff $V--output=x",
    "git show $'--output=x' HEAD", "git diff --no-i{ndex,} /etc/passwd a", "git log -- *",
    "git diff ~/x", "git log --textc", "git log --show-signature", "git log --format=%G?",
    # git diff à deux chemins hors du dépôt : --no-index implicite
    "git diff /dev/null /etc/passwd", f"git diff /dev/null {C}/.env", "git diff ../a b",
    # Cachés et secrets par l'historique
    "git show HEAD:.env", "git show HEAD:code/.env", "git log -p -- id_rsa",
    "git diff HEAD -- config/server.key", "git show :.git/config", "git log -- .obsidian",
    # La commande écrite autrement que son nom : décision et réécriture
    # liraient deux commandes différentes (seconde relecture de #266)
    "'grep' -rn motif .", '"grep" -r x .', "g'r'ep -r x .", 'gr""ep -r x .',
    '"cd" code && git diff HEAD', 'cd code && "git" log -p', "g'i't log -p", 'gi""t status',
    "2>&1 'grep' -r x .", '2>&1 "git" log', "GREP -r x .", "/usr/bin/grep -r x .",
    "git show HEAD:a:b", "git diff x(y:docs",
    # Un secret ajouté puis poussé partirait sans carte (troisième relecture, #256)
    "git add *", "git add id_rsa", "git add .env", "git add config/server.key", "git add $F",
    # Pathspec et index : le chemin réel n'est pas celui qu'on lit
    "git show :0:.npmrc", "git log -p -- ':(top).npmrc'", "git log -p -- ':.netrc'",
    "git log -p --relative=.ssh", "git log -S --output=x", "git log -G -x",
    # git après un cd : autre dépôt, autre configuration
    f"cd {W}/batisseur-x && git diff", f"cd {C} && git log --oneline",
    # Le reste ne change pas
    "whoami x", "hostname -F f", "python3 -m py_compile a.py", "ssh 100.64.0.1 ls",
]
for c in PERMISES:
    verifier(f"sans carte : {c!r}", niveaux.commande_sans_carte(c, zones=ZONES))
for c in DEMANDEES:
    verifier(f"demandée : {c!r}", not niveaux.commande_sans_carte(c, zones=ZONES))

# Sans zone (appel ancien) : un chemin absolu reste demandé.
verifier("sans zone, un chemin absolu reste demandé", not niveaux.commande_sans_carte(f"ls {C}"))

d = lambda niveau, c, local=False: niveaux.decider(
    niveau, "commande", lecture_seule=False, modele_local=local, harnais=True, commande=c, zones=ZONES)
verifier("autonome + distant + lecture dans le coffre : accordée",
         d("autonome", f"ls -la {C}/0-PROJETS/ 2>/dev/null") == niveaux.ACCORDER)
verifier("autonome + distant + lecture hors zone : demandée", d("autonome", "ls /home") == niveaux.DEMANDER)
verifier("confiance + distant + lecture dans le coffre : demandée", d("confiance", f"ls {C}") == niveaux.DEMANDER)
verifier("autonome + local : jamais moins qu'un distant", d("autonome", f"ls {C}", local=True) == niveaux.ACCORDER)

# Le grep récursif d'un chemin absolu reçoit les exclusions, comme le relatif :
# sans quoi il passerait sans carte et lirait `.env`.
ex = lambda c: niveaux.exclusions_du_grep(c, zones=ZONES)
r = ex(f"grep -rn motif {C}/0-PROJETS 2>/dev/null")
verifier("grep récursif absolu : cachés exclus", "--exclude='.[!/]*'" in r, r)
verifier("grep récursif absolu : la redirection est gardée", r.endswith("2>/dev/null"), r)
for c in (f"2>&1 grep -r motif {C}", f"2>/dev/null grep -rn motif .", f"grep 2>&1 -r motif {C}"):
    r = ex(c)
    verifier(f"grep récursif, redirection ailleurs qu'à la fin : cachés exclus : {c!r}",
             "--exclude='.[!/]*'" in r, r)

# Bout à bout, avec le vrai bash : la redirection gardée fait ce qu'elle dit.
import subprocess  # noqa: E402
with open(os.path.join(coffre, "a.md"), "w") as f:
    f.write("MOTIF\n")
with open(os.path.join(coffre, ".env"), "w") as f:
    f.write("MOTIF\n")
sortie = subprocess.run(["/bin/bash", "-c", ex(f"grep -rl MOTIF {C} 2>/dev/null")],
                        capture_output=True, text=True).stdout.split()
verifier("bout à bout : seul a.md est lu, .env sauté", sortie == [os.path.join(C, "a.md")], str(sortie))

# Le bac rend le dossier des worktrees visible, en lecture seule, malgré la
# maison masquée — et seulement s'il est donné.
maison = os.path.join(racine, "maison")
wt_maison = os.path.join(maison, "obsia-ui-worktrees")
os.makedirs(wt_maison)
argv = harnais.argv_du_bac("/usr/bin/bwrap", coffre, maison, lectures=(wt_maison,))
i_maison = argv.index(maison) if maison in argv else -1
verifier("bac : la maison reste masquée", argv[i_maison - 1] == "--tmpfs" if i_maison > 0 else False, str(argv))
j = [k for k in range(len(argv) - 2) if argv[k] == "--ro-bind" and argv[k + 1] == wt_maison]
verifier("bac : les worktrees montés en lecture seule, après la maison",
         bool(j) and j[0] > i_maison, str(argv))
sans = harnais.argv_du_bac("/usr/bin/bwrap", coffre, maison)
verifier("bac : sans worktrees donnés, rien de plus", wt_maison not in sans, str(sans))

# Le dossier de données de l'interface n'est jamais dans une zone : la zone
# qui le contiendrait est retirée.
from types import SimpleNamespace  # noqa: E402
from obsia_ui.gestionnaire import commun  # noqa: E402
os.makedirs(os.path.join(coffre, "donnees"), exist_ok=True)
zc = lambda donnees: commun.zones_de_lecture(SimpleNamespace(
    chemin_coffre=coffre, dossier_worktrees=worktrees, dossier_donnees=donnees))
verifier("zones : données hors zone, coffre et worktrees gardés",
         zc(os.path.join(racine, "ailleurs")) == (os.path.realpath(coffre), os.path.realpath(worktrees)))
verifier("zones : données dans le coffre, le coffre est retiré",
         zc(os.path.join(coffre, "donnees")) == (os.path.realpath(worktrees),))

# Q9 à l'écran : ce qu'un modèle distant fait se voit comme tel dans le fil.
equipes = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "obsia_ui", "static", "equipes.js"), encoding="utf-8").read()
verifier("le fil nomme le modèle distant", "modèle distant" in equipes)

print()
print(f"{len(ECHECS)} échec(s)" if ECHECS else "Tout passe.")
sys.exit(1 if ECHECS else 0)
