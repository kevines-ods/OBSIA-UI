"""Lectures sans carte pour un modèle distant (décision de l'utilisateur, 2026-11-20).

Depuis le 2026-12-27, la carte suit `actions_importantes` ; cette liste ne sert plus
qu'à `exclusions_du_grep`, qui ne réécrit que des commandes au découpage sûr.

Au niveau autonome, `cat`, `head`, `wc`, `grep` et `find` passent sans carte
quand ils restent dans le dossier de travail : chemin relatif, sans `..`, sans
élément caché (`.env`, `.git/`), sans nom de fichier secret, sans motif que
bash développerait (glob, variable, `~`). `grep` récursif et `find` qui
exécute ou écrit restent demandés. `cd` est confiné de même : sans quoi
`cd /ailleurs && cat x` sortirait du dossier. La liste est aussi dite au
modèle, dans la description de l'outil `terminal`.

Usage : python3 tests/test_lectures_sans_carte.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import actions_importantes, harnais, niveaux  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


verifier("les lectures sont celles décidées",
         sorted(getattr(niveaux, "LECTURES_SANS_CARTE", ())) == ["cat", "find", "grep", "head", "wc"],
         str(getattr(niveaux, "LECTURES_SANS_CARTE", None)))

PERMISES = [
    "cat README.md", "cat -n docs/CADRAGE.md", "cat ./src/app.py",
    "head -n 40 obsia_ui/niveaux.py", "head -20 x.py", "head -c 100 x.txt", "head --lines=5 x",
    "wc -l obsia_ui/niveaux.py tests/test_x.py", "wc -lw x",
    "grep -n 'def decider' obsia_ui/niveaux.py", "grep -inE 'a+b' x.py y.py",
    "grep -c todo notes.md", "grep -e '-x' -e y x.md", "grep -A 3 -B2 motif x.md",
    "grep 'fin$' x.md", "grep \"motif simple\" x.md", "grep -- -motif x.md",
    "find . -name '*.md'", "find docs -maxdepth 2 -type f", "find", "find . -type d -name tests -prune -o -print",
    "find . \\( -name '*.py' -o -name '*.md' \\)", "find . ! -name x", "find src -iname \"*.JS\" -size +1k",
    "cd docs && cat CADRAGE.md", "cd docs/sous && ls", "cd . && pwd",
    "git log --oneline -3 | head -n 2", "grep -n x a.py | wc -l", "cat x.py | grep -n def | head",
    "ls -la && wc -l x.py",
    # grep récursif (2026-11-20) : le harnais exclut d'office cachés et clés.
    "grep -r motif .", "grep -rn motif src", "grep --recursive x .", "grep -rInE 'a+' src | head -80",
    "grep -r --exclude-dir='node_modules' x .", "grep -r x", "grep -r x ./src",
]
DEMANDEES = [
    # Hors du dossier
    "cat /etc/passwd", "cat ../voisin/x", "cat docs/../../x", "head ~/x", "grep x /srv/autre/y",
    "find / -name x", "find .. -name x", "wc -l /etc/hosts",
    "cd /etc && cat passwd", "cd .. && cat x", "cd", "cd && cat x", "cd && grep -r x .", "cd ~ && cat x", "cd /tmp", "cd docs/.. && cd .. && ls",
    # Cachés et secrets
    "cat .env", "cat config/.env", "cat .git/config", "grep x .ssh/id_rsa", "head .vibe/x",
    "cat server.key", "cat certs/a.pem", "cat id_ed25519", "cat credentials.json", "cat secrets.yaml",
    "wc -c prod.tfstate", "find .git -name x",
    # Ce que bash développerait
    "cat *", "cat *.py", "cat ?", "cat [a]x", "cat {a,b}", "cat $HOME/x", "cat \"$HOME\"/x",
    "grep * x.md", "grep $X x.md", "grep \"$X\" x.md", "cat x\\ y", "cat ${X}",
    # Options qui lisent ailleurs, récursent, exécutent ou écrivent
    "grep -R motif", "grep -Rn motif src", "grep --dereference-recursive x .", "grep -f /etc/x y",
    "grep --file=x y", "grep -d recurse x .", "grep --include=*.py -r x .", "grep -r x /etc",
    "grep -r x ..", "grep -r x .git", "grep -rn x ~",
    # `--include` l'emporterait sur les exclusions du harnais (relecture #262).
    "grep -rn --include='*.py' def .", "grep -r --include='*' x .", "grep -r --include='.env' x .",
    "wc --files0-from=liste", "head -n x y", "cat --unknown x",
    "find . -exec cat {} \\;", "find . -execdir sh \\;", "find . -delete", "find . -fprint out",
    "find . -ok rm {} \\;", "find -L . -name x", "find . -newer /etc/x", "find . -fls out",
    # Redirections, substitutions (déjà refusées par ailleurs)
    "cat x > y", "cat < /etc/passwd", "cat `id`", "cat $(id)", "grep x y & rm z",
    "cat x | sh", "grep x y; rm z",
    # Limite assumée : le découpage ne lit pas les apostrophes, un `|` dans un
    # motif coupe la commande — demandée, jamais accordée à tort.
    "grep -E 'a|b' x.py",
]
for c in PERMISES:
    verifier(f"sans carte : {c!r}", niveaux.commande_sans_carte(c))
for c in DEMANDEES:
    verifier(f"demandée : {c!r}", not niveaux.commande_sans_carte(c))

d = lambda niveau, c, local=False: niveaux.decider(
    niveau, "commande", lecture_seule=False, modele_local=local, harnais=True, commande=c)
verifier("autonome + distant + lecture confinée : accordée", d("autonome", "grep -n x a.py") == niveaux.ACCORDER)
verifier("confiance + distant + lecture : demandée (la liste ne change rien)",
         d("confiance", "cat README.md") == niveaux.DEMANDER)
verifier("autonome + distant + cat .env : demandée",
         niveaux.decider("autonome", "commande", lecture_seule=False, modele_local=False, harnais=True,
                         important=actions_importantes.juger("cat .env") is not None) == niveaux.DEMANDER)
verifier("autonome + local + cat /etc/hosts : inchangé (accordée)",
         d("autonome", "cat /etc/hosts", local=True) == niveaux.ACCORDER)

# grep récursif : le harnais ajoute les exclusions, sur la seule commande de
# la liste blanche (ailleurs le découpage n'est pas sûr : rien ne change).
ex = getattr(niveaux, "exclusions_du_grep", lambda c: c)
r = ex("git status && grep -rn motif src | head")
verifier("grep récursif : cachés exclus", "--exclude='.[!/]*'" in r and "--exclude-dir='.[!/]*'" in r, r)
verifier("grep récursif : clés exclues, sans casse",
         "--exclude='*.[kK][eE][yY]'" in r and "--exclude='[iI][dD]_[rR][sS][aA]*'" in r, r)
verifier("grep récursif : le reste intact", r.startswith("git status && grep ") and r.endswith(" -rn motif src | head"), r)
verifier("grep non récursif : intact", ex("grep -n x a.py") == "grep -n x a.py")
verifier("commande hors liste : intacte", ex("grep -rn x /etc") == "grep -rn x /etc")
verifier("grep -r encore permis une fois réécrit", niveaux.commande_sans_carte(ex("grep -rn x src")), ex("grep -rn x src"))

# Bout à bout, avec le vrai grep : rien de caché ni de secret n'est lu.
import subprocess, tempfile  # noqa: E401,E402
with tempfile.TemporaryDirectory() as tmp:
    for nom in (".env", "server.key", "Server.KEY", "id_rsa", "ID_RSA", "secrets.yaml", ".git/config",
                "src/a.py", "src/.cache/b", "src/.env"):
        os.makedirs(os.path.join(tmp, os.path.dirname(nom)), exist_ok=True)
        with open(os.path.join(tmp, nom), "w") as f:
            f.write("MOTIF\n")
    sortie = subprocess.run(["/bin/bash", "-c", ex("grep -rl MOTIF .")], cwd=tmp,
                            capture_output=True, text=True).stdout.split()
    verifier("bout à bout : seul src/a.py est lu", sortie == ["./src/a.py"], str(sortie))
    sortie = subprocess.run(["/bin/bash", "-c", ex("grep -rl MOTIF ./src")], cwd=tmp,
                            capture_output=True, text=True).stdout.split()
    verifier("bout à bout : ./src est cherché, pas exclu", sortie == ["./src/a.py"], str(sortie))

# Le modèle sait ce qui se demande : c'est dit dans la description de l'outil.
desc = next(o["function"]["description"] for o in harnais.OUTILS if o["function"]["name"] == "terminal")
for mot in ("supprimer", "git reset", "git clean", "forcer un push", "fusionner", "publier", "ssh", "service",
            "hors de ta zone", "extérieur", "clé"):
    verifier(f"description du terminal : nomme {mot!r}", mot in desc, desc)
verifier("description du terminal : dit l'accord pour le reste", "accord" in desc, desc)
verifier("description du terminal : ne nomme pas le niveau",
         not any(n in desc.lower() for n in ("autonome", "niveau", "dangereux", "confiance")), desc)

print()
print(f"{len(ECHECS)} échec(s)" if ECHECS else "Tout passe.")
sys.exit(1 if ECHECS else 0)
