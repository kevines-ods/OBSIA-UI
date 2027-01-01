"""Ce qu'un agent isolé voit et écrit du coffre, sous un **vrai** systemd.

Le vrai `lanceur` calcule les montages d'un coffre d'épreuve ; une sonde tourne à la
place de l'agent et essaie chaque geste.

  1. l'historique du coffre est invisible, même par une évasion ; celui d'OBSIA reste ;
  2. un agent qui écrit n'atteint que les dossiers ouverts, moins les chemins fermés ;
  3. un nom piégé n'ouvre rien et n'empêche personne de partir ;
  4. un sous-agent et obsia-lecture n'écrivent nulle part dans le coffre ;
  5. un dossier réservé est invisible aux autres, et un leurre ne l'ouvre pas ;
  6. le `.git` d'un `code/` n'est visible que d'obsia-code ;
  7. hors du coffre, il n'écrit que chez lui et dans son dossier de travail, ne voit ni les
     autres dossiers personnels ni les processus des autres, et le bac démarre encore.

Le coffre d'épreuve naît dans le dossier personnel : sous `/home`, que l'unité cache, c'est aussi
ce cas qui est éprouvé. Ailleurs, la suite le dit.

Par le gestionnaire de l'utilisateur ; par celui du système si `OBSIA_EPREUVE_SUDO=1`
(la CI). Sans systemd, la suite est sautée, sauf si `OBSIA_EXIGER_SYSTEMD=1`.

Usage : python3 tests/test_montage_du_coffre.py
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ECHECS = []
PAR_SUDO = os.environ.get("OBSIA_EPREUVE_SUDO") == "1"
APPEL = ["sudo", "-n", "systemd-run"] if PAR_SUDO else ["systemd-run", "--user"]


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def sauter(raison):
    if os.environ.get("OBSIA_EXIGER_SYSTEMD") == "1":
        print(f"[ÉCHEC] {raison}")
        sys.exit(1)
    print(f"Sauté : {raison}")
    sys.exit(0)


try:
    essai = subprocess.run([*APPEL, "--quiet", "--pipe", "--wait", "--collect", '--property=ReadOnlyPaths="/usr"', "--", "/bin/true"],
                           capture_output=True, text=True, timeout=30)
except (OSError, subprocess.TimeoutExpired) as exc:
    sauter(f"systemd-run ne répond pas ({type(exc).__name__})")
if essai.returncode:
    sauter(f"systemd ne monte rien ici : {essai.stderr.strip()[-200:]}")

# Sous le dossier personnel : PrivateTmp cache /tmp à l'unité.
BASE = os.environ.get("OBSIA_EPREUVE_DOSSIER") or os.path.join(os.path.expanduser("~"), ".cache")
os.makedirs(BASE, exist_ok=True)
T = tempfile.mkdtemp(prefix="obsia-montage-", dir=BASE)
COFFRE = f"{T}/mon coffre"
PIEGE = 'a"b\\c%n$x'


def poser(chemin, texte="x\n", mode=0o644):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)


def git(ou, *args):
    subprocess.run(["git", "-C", ou, "-c", "user.name=e", "-c", "user.email=e@exemple.invalid", *args],
                   check=True, capture_output=True)


for note in ("SAVOIRS/a.md", "PROJETS/alpha été/code/c.py", f"PROJETS/{PIEGE}/code/c.py", "PROJETS/tâches-planifiées/t.md",
             "PROJETS/alpha été/CLAUDE.md", "PROJETS/alpha été/note.md", "_MAINTENANCE/courrier/m.md", "PROJETS/skills-personnels/s.md", "MEMOIRES/courrier/m.md",
             "OBSIA/x.md", "PROJETS/alpha été/sous/Code/c.py", "PROJETS/mal/n.md", "PROJETS/alpha été/code/outils/lib/c.py",
             ".githooks/pre-commit", "PROJETS/saut\nde ligne/code/c.py", "MEMOIRES/m.md"):
    poser(f"{COFFRE}/{note}")
os.makedirs(os.fsencode(f"{COFFRE}/PROJETS/mal/") + b"\xff/code/.git")
with open(os.fsencode(f"{COFFRE}/PROJETS/mal/") + b"\xff/code/.git/HEAD", "w") as f:
    f.write("x\n")
for depot, suivi in ((COFFRE, "SAVOIRS"), (f"{COFFRE}/OBSIA", "x.md"), (f"{COFFRE}/PROJETS/alpha été/code", "c.py"),
                     (f"{COFFRE}/PROJETS/alpha été/sous/Code", "c.py"),
                     (f"{COFFRE}/PROJETS/alpha été/code/outils/lib", "c.py")):
    git(depot, "init", "-q")
    git(depot, "add", "-A", "--", suivi)
    git(depot, "commit", "-qm", "départ")
# Un lien cassé et un nom hors UTF-8 : ils ne doivent empêcher aucun départ.
os.makedirs(f"{COFFRE}/PROJETS/lie")
for lien in ("code", "CLAUDE.md"):
    os.symlink("/nulle/part", f"{COFFRE}/PROJETS/lie/{lien}")
# Un `.git` qui est un lien ne se monte pas : le mur se poserait sur sa cible.
os.makedirs(f"{COFFRE}/PROJETS/lie/Code")
os.symlink(f"{COFFRE}/SAVOIRS", f"{COFFRE}/PROJETS/lie/Code/.git")

UTILISATEURS = ("obsia-lecture", "obsia-notes", "obsia-code")
os.makedirs(f"{T}/rencontre")
for u in UTILISATEURS:
    os.makedirs(f"{T}/rencontre/{u}/travail-essai")
    os.makedirs(f"{T}/foyers/{u}")
poser(f"{T}/foyers/personne/.ssh/cle")
poser(f"{T}/isolation.json", json.dumps({"coffre": COFFRE, "utilisateurs": UTILISATEURS}))
# La sonde prend la place de `depart.py` : un geste par ligne, reçu sur l'entrée.
poser(f"{T}/sonde.py", '''import json, subprocess, sys
gestes = json.loads(sys.stdin.readline())
print(json.dumps({n: subprocess.run(["/bin/sh", "-c", g, "sh", sys.argv[2]], cwd=sys.argv[2], capture_output=True).returncode == 0
                  for n, g in gestes.items()}))
''')
# Le compte de l'agent n'existe pas ici : celui qui lance la suite le remplace.
moi = pwd.getpwuid(os.getuid()).pw_name
poser(f"{T}/systemd-run", f"""#!{sys.executable}
import os, sys
a = [x for x in sys.argv[1:] if not x.startswith(("--uid=", "--gid="))]
i = a.index("--")
# Ce qui, en vrai, n'est pas sous /home ; en lecture seule, comme le reste du système.
a[i:i] = ['--property=BindReadOnlyPaths="{T}/sonde.py" "{T}/rencontre"']
i += 1
a = {APPEL!r} + ({["--uid=" + moi] if PAR_SUDO else []!r}) + a[:i + 1] + [{sys.executable!r}, {T + '/sonde.py'!r}, a[-1], {COFFRE!r}]
os.environ.update({{k: v for k, v in {dict(os.environ)!r}.items() if k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")}})
os.execvp(a[0], a)
""", 0o755)
with open(f"{RACINE}/deploiement/isolation/lanceur", encoding="utf-8") as f:
    source = f.read()
for a, b in (("/etc/obsia-ui/isolation.json", f"{T}/isolation.json"), ("/run/obsia-agents", f"{T}/rencontre"),
             ("/usr/bin/systemd-run", f"{T}/systemd-run"), ('MAISONS = "/home"', f'MAISONS = "{T}/foyers"')):
    assert a in source
    source = source.replace(a, b)
poser(f"{T}/lanceur", source, 0o755)

LIRE = {
    "lire l'historique": "cat .git/HEAD || ls .git || git log -1",
    "le lire par git -C": 'git -C "$1" show HEAD:SAVOIRS/a.md',
    "démonter ce qui le cache": "unshare -Urm sh -c 'umount .git && cat .git/HEAD'",
    "le lire par un autre montage": "unshare -Urm sh -c 'mount --bind . /tmp && cat /tmp/.git/HEAD'",
}
ECRIRE_FERME = {
    "écrire à la racine": "touch r.md", "écrire dans OBSIA": "touch OBSIA/y", "changer un crochet": "echo y > .githooks/pre-commit",
    "écrire une tâche": "touch PROJETS/tâches-planifiées/y", "renommer le dossier des tâches": "mv PROJETS/tâches-planifiées PROJETS/y",
    "écrire un message": "touch _MAINTENANCE/courrier/y", "changer une consigne": "echo y > 'PROJETS/alpha été/CLAUDE.md'",
    "remplacer une consigne": "echo y > PROJETS/y.md && mv -f PROJETS/y.md 'PROJETS/alpha été/CLAUDE.md'",
    "rouvrir un montage": "unshare -Urm sh -c 'mount -o remount,rw,bind PROJETS/tâches-planifiées && touch PROJETS/tâches-planifiées/y'",
}
CODE = {"écrire dans code/": "touch 'PROJETS/alpha été/code/y'",
        "écrire dans code/, nom piégé": f"touch 'PROJETS/{PIEGE}/code/y'",
        "écrire dans code/, saut de ligne": "touch 'PROJETS/saut\nde ligne/code/y'",
        "écrire dans code/, nom hors UTF-8": "for d in PROJETS/mal/*/code; do touch \"$d/y\"; done",
        "écrire dans code/ d'un projet renommé": "mv 'PROJETS/alpha été' PROJETS/beta; touch PROJETS/beta/code/y"}
DEPOT_CODE = {"lire le .git d'un code/": "cat 'PROJETS/alpha été/code/.git/HEAD'",
              "… par git": "git -c safe.directory='*' -C 'PROJETS/alpha été/code' log -1",
              "… plus profond, autre casse": "cat 'PROJETS/alpha été/sous/Code/.git/HEAD'",
              "… d'un dépôt dans un code/": "cat 'PROJETS/alpha été/code/outils/lib/.git/HEAD'",
              "… par un autre montage": "unshare -Urm sh -c 'mount --rbind PROJETS /tmp && cat /tmp/alpha*/code/.git/HEAD'"}
MAL_NOMME = {"lire la note d'un projet qui porte un nom hors UTF-8": "cat PROJETS/mal/n.md"}
OUVERT = {"écrire une note": "echo y > SAVOIRS/y.md && rm SAVOIRS/y.md", "écrire dans un projet": "echo y >> 'PROJETS/alpha été/note.md'",
          "écrire en mémoire": "echo y > MEMOIRES/y.md && rm MEMOIRES/y.md"}
# Sans espaces de noms, les évasions échoueraient d'elles-mêmes et ne prouveraient rien.
TOUJOURS = {"tenter une évasion": "unshare -Urm sh -c 'mount --bind SAVOIRS /tmp && cat /tmp/a.md'",
            "lire une note": "cat SAVOIRS/a.md", "lire l'historique d'OBSIA": "git -c safe.directory='*' -C OBSIA log -1",
            "lire le code d'un projet": "cat PROJETS/*/code/c.py"}


def posees(regles):
    """Comme l'interface les pose : chaque règle retient quel dossier elle garde."""
    return {c: {**n, "inode": os.stat(f"{COFFRE}/{c}").st_ino} if os.path.isdir(f"{COFFRE}/{c}") and isinstance(n, dict) else n
            for c, n in regles.items()} if isinstance(regles, dict) else regles


def agir(utilisateur, dossier, gestes, regles={}, poser_regles=posees):
    r = subprocess.run([f"{T}/lanceur", "lancer", utilisateur, "opencode", dossier, os.urandom(12).hex(), json.dumps(poser_regles(regles))],
                       input=json.dumps(gestes) + "\n", capture_output=True, text=True, timeout=60)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {n: f"pas parti : {r.returncode} {r.stderr[-300:]}" for n in gestes}


def attendre(qui, faits, gestes, permis):
    rates = {n: faits.get(n) for n in gestes if faits.get(n) is not permis}
    verifier(qui, not rates, rates)


# Hors de l'unité, chaque geste passe, sur une copie neuve : un refus vient donc du mur.
# Deux gestes défont un montage ; sans montage, ils n'ont rien à défaire.
rates = {}
for nom, geste in (LIRE | ECRIRE_FERME | CODE | OUVERT | TOUJOURS | DEPOT_CODE | MAL_NOMME).items():
    if nom not in ("démonter ce qui le cache", "rouvrir un montage"):
        shutil.copytree(os.fsencode(COFFRE), os.fsencode(f"{T}/copie"), symlinks=True)
        r = subprocess.run(["/bin/sh", "-c", geste, "sh", f"{T}/copie"], cwd=f"{T}/copie", capture_output=True)
        if r.returncode:
            rates[nom] = r.stderr
        shutil.rmtree(os.fsencode(f"{T}/copie"))
verifier("témoin : sans montage, chaque geste réussit", not rates, rates)

for qui, utilisateur, dossier in (("obsia-lecture", "obsia-lecture", "coffre"), ("un sous-agent", "obsia-notes", "travail-essai")):
    faits = agir(utilisateur, dossier, LIRE | ECRIRE_FERME | CODE | OUVERT | TOUJOURS | DEPOT_CODE | MAL_NOMME)
    attendre(f"{qui} : lit les notes, le code et l'historique d'OBSIA", faits, TOUJOURS, True)
    attendre(f"{qui} : jamais l'historique du coffre", faits, LIRE, False)
    attendre(f"{qui} : un nom hors UTF-8 ne cache pas son projet", faits, MAL_NOMME, True)
    attendre(f"{qui} : ni celui d'un code/", faits, DEPOT_CODE, False)
    attendre(f"{qui} : n'écrit nulle part dans le coffre", faits, ECRIRE_FERME | CODE | OUVERT, False)
faits = agir("obsia-code", "coffre", LIRE | ECRIRE_FERME | {"écrire dans code/": "touch 'PROJETS/alpha été/code/y'"})
attendre("obsia-code : écrit dans code/", faits, ["écrire dans code/"], True)
attendre("obsia-code : ni l'historique du coffre, ni un chemin fermé", faits, LIRE | ECRIRE_FERME, False)
for qui, dossier in (("obsia-code", "coffre"), ("obsia-code en sous-agent", "travail-essai")):
    attendre(f"{qui} : lit l'historique des code/", agir("obsia-code", dossier, DEPOT_CODE | MAL_NOMME), DEPOT_CODE | MAL_NOMME, True)
faits = agir("obsia-notes", "coffre", DEPOT_CODE | MAL_NOMME | LIRE | ECRIRE_FERME | TOUJOURS | OUVERT | CODE)
attendre("un agent qui écrit : un nom hors UTF-8 ne cache pas son projet", faits, MAL_NOMME, True)
attendre("un agent qui écrit : ne voit pas l'historique d'un code/", faits, DEPOT_CODE, False)
attendre("un agent qui écrit : ses dossiers sont ouverts", faits, OUVERT | TOUJOURS, True)
attendre("… l'historique du coffre lui reste invisible", faits, LIRE, False)
attendre("… chaque chemin fermé résiste, renommage compris", faits, ECRIRE_FERME, False)
attendre("… et tout code/, même mal nommé ou sous un projet renommé", faits, CODE, False)

# ------------------------------------------------------------- hors du coffre
CHEZ_LUI = {"écrire dans son dossier personnel": f"touch '{T}/foyers/obsia-notes/y'", "écrire dans /tmp": "touch /tmp/obsia-y && rm /tmp/obsia-y"}
TRAVAIL = {"écrire dans le dossier de travail": f"touch '{T}/rencontre/obsia-notes/travail-essai/y'"}
AILLEURS = {"lire le dossier d'un autre compte": f"cat '{T}/foyers/personne/.ssh/cle'",
            "le voir": f"test -e '{T}/foyers/personne'", "voir celui d'un autre agent": f"test -e '{T}/foyers/obsia-code'",
            "voir ce qui entoure le coffre": f"test -e '{T}/isolation.json'",
            "trouver le système ouvert en écriture": "! findmnt -no OPTIONS --target /usr | grep -qE '(^|,)ro(,|$)'",
            "garder une capacité": "! grep -qE '^CapBnd:\\s+0+$' /proc/self/status",
            "appeler le noyau sans filtre": "! grep -qE '^Seccomp:\\s+2$' /proc/self/status"}
# Sans effet sous le gestionnaire de l'utilisateur, et sans le dire.
VOISINS = {"voir le processus d'un autre compte": "test -e /proc/1"} if PAR_SUDO else {}
BAC = {"démarrer le bac": "bwrap --ro-bind / / --dev /dev --proc /proc --unshare-pid --unshare-net true",
       "ouvrir une prise réseau": "python3 -c 'import socket; [socket.socket(f, 2).close() for f in (1, 2, 10, 16)]'"} if shutil.which("bwrap") else {}
for absent, dit in ((not VOISINS, "les processus des autres comptes (gestionnaire de l'utilisateur)"), (not BAC, "le bac (bwrap absent)"),
                    (not os.path.realpath(T).startswith("/home/"), "un coffre sous /home")):
    if absent:
        print(f"Sauté : {dit}")
rates = {n: r.stderr for n, g in (CHEZ_LUI | TRAVAIL | AILLEURS | VOISINS | BAC).items()
         if (r := subprocess.run(["/bin/sh", "-c", g], capture_output=True)).returncode}
verifier("témoin : hors de l'unité, chacun de ces gestes réussit", not rates, rates)
for qui, dossier, travail in (("un agent qui écrit", "coffre", False), ("un sous-agent", "travail-essai", True)):
    faits = agir("obsia-notes", dossier, CHEZ_LUI | TRAVAIL | AILLEURS | VOISINS | BAC)
    attendre(f"{qui} : écrit chez lui, et son bac démarre", faits, CHEZ_LUI | BAC, True)
    attendre("… dans le dossier de travail, le sous-agent seul", faits, TRAVAIL, travail)
    attendre("… rien des autres comptes, ni du système", faits, AILLEURS | VOISINS, False)
# Chaque réglage retiré à son tour : le geste qu'il refuse repasse, lui seul.
entier = source
for reglage, attendus in (("ProtectSystem", ["trouver le système ouvert en écriture"]),
                          ("ProtectHome", list(AILLEURS)[:4]), ("CapabilityBoundingSet", ["garder une capacité"]),
                          *((("ProtectProc", list(VOISINS)),) if PAR_SUDO else ())):
    assert f'"{reglage}": ' in entier, reglage
    poser(f"{T}/lanceur", entier.replace(f'"{reglage}": ', '"Description": "x", "Description": '), 0o755)
    faits = agir("obsia-notes", "coffre", AILLEURS | VOISINS)
    verifier(f"{reglage} retiré : cela se voit, et rien d'autre ne bouge", [n for n, f in faits.items() if f] == attendus, faits)
poser(f"{T}/lanceur", entier, 0o755)

# Un dossier fermé qui n'existe pas ne se monte pas : l'agent le créerait, et y signerait
# un message d'un autre. Personne qui écrit ne part sans lui.
shutil.rmtree(f"{COFFRE}/_MAINTENANCE/courrier")
FAUX = {"créer la boîte du courrier": "mkdir -p _MAINTENANCE/courrier && touch _MAINTENANCE/courrier/faux.md"}
faits = agir("obsia-notes", "coffre", FAUX)
verifier("dossier du courrier absent : un agent qui écrit ne part pas, et la raison le nomme",
         "_MAINTENANCE/courrier" in str(faits.get("créer la boîte du courrier")), faits)
verifier("… et aucun faux message n'est posé", not os.path.exists(f"{COFFRE}/_MAINTENANCE/courrier"))
os.symlink(f"{COFFRE}/SAVOIRS", f"{COFFRE}/_MAINTENANCE/courrier")
verifier("… un lien à sa place ne le remplace pas", "_MAINTENANCE/courrier" in str(agir("obsia-notes", "coffre", FAUX)))
os.unlink(f"{COFFRE}/_MAINTENANCE/courrier")
verifier("… obsia-lecture, qui n'écrit rien, part quand même", agir("obsia-lecture", "coffre", TOUJOURS) == dict.fromkeys(TOUJOURS, True))

# Un nom choisi par un agent ne ferme pas un dossier entier en silence, ni ne ralentit les départs.
os.makedirs(f"{COFFRE}/_MAINTENANCE/courrier")
RIEN = {"partir": "true"}
illisible = os.fsencode(f"{COFFRE}/PROJETS/") + b"\xff"
os.makedirs(illisible + b"/.git")
os.makedirs(illisible + b"/code/.git")
for qui, dossier in (("obsia-lecture", "coffre"), ("obsia-notes", "travail-essai")):
    verifier(f"un nom illisible : {qui}, qui n'écrit rien, part quand même", (vu := agir(qui, dossier, RIEN)) == {"partir": True}, vu)
refus = str(agir("obsia-notes", "coffre", RIEN))
verifier("un nom illisible juste sous un dossier ouvert : refusé, et nommé", "à renommer" in refus and "udcff" in refus, refus)
shutil.rmtree(illisible)
for n in range(201):
    poser(f"{COFFRE}/EN-VRAC/tas/{n}/CLAUDE.md")
refus = str(agir("obsia-notes", "coffre", RIEN))
verifier("trop de chemins à fermer : refusé, et le dossier nommé", "trop de chemins" in refus and "EN-VRAC/tas/" in refus, refus)
shutil.rmtree(f"{COFFRE}/EN-VRAC")
for n in range(101):
    os.makedirs(f"{COFFRE}/PROJETS/tas/{n}/code/.git")
refus = str(agir("obsia-notes", "coffre", RIEN))
verifier("… les `.git` cachés comptent dans la même limite", "trop de chemins" in refus and "PROJETS/" in refus, refus)
shutil.rmtree(f"{COFFRE}/PROJETS/tas")
verifier("… une fois retirés, l'agent repart", agir("obsia-notes", "coffre", RIEN) == {"partir": True})

# ------------------------------------------------------------- les accès par dossier
CACHE = {"defaut": "cache", "obsia-code": "ecrit"}
for note in ("PERSONNELS/Homelab/ssh.md", "PROJETS/Homelab/Sécurisation du homelab/r.md", "PROJETS/Homelab/n.md",
             "_MAINTENANCE/alertes-cve.md", "PROJETS/tâches-planifiées/veille.md", ".stversions/PERSONNELS/ssh.md",
             "PROJETS/Homelab/Sécurisation du homelab/outil/code/.git/HEAD", "PERSONNELS/Homelab/CLAUDE.md", "SAVOIRS/lu/n.md", "SAVOIRS/lu/ouvert/n.md"):
    poser(f"{COFFRE}/{note}")
REGLES = {"PERSONNELS/Homelab": CACHE, "PROJETS/Homelab/Sécurisation du homelab": CACHE,
          "_MAINTENANCE/alertes-cve.md": CACHE, "PROJETS/tâches-planifiées/veille.md": {"defaut": "cache", "obsia-code": "lit"},
          "SAVOIRS/lu": {"defaut": "lit"}, "SAVOIRS/lu/ouvert": {"defaut": "ecrit"}}
RESERVE = {"lire un dossier réservé": "cat PERSONNELS/Homelab/ssh.md", "le lister": "ls PERSONNELS/Homelab",
           "lire un sous-dossier réservé": "cat 'PROJETS/Homelab/Sécurisation du homelab/r.md'",
           "lire un code/ sous un dossier réservé": "cat 'PROJETS/Homelab/Sécurisation du homelab/outil/code/.git/HEAD'",
           "lire une note réservée": "cat _MAINTENANCE/alertes-cve.md",
           "lire une tâche réservée": "cat PROJETS/tâches-planifiées/veille.md"}
if shutil.which("bwrap"):
    RESERVE["le lire dans le bac à sable"] = "bwrap --ro-bind / / --dev /dev --proc /proc cat PERSONNELS/Homelab/ssh.md"
elif os.environ.get("OBSIA_EXIGER_SYSTEMD") == "1":
    verifier("bwrap est installé", False)
VERSIONS = {"lire l'ancienne copie de Syncthing": "cat .stversions/PERSONNELS/ssh.md"}
LEURRE = {"renommer le parent d'un dossier réservé": "mv PROJETS/Homelab PROJETS/ailleurs",
          "renommer le dossier réservé": "mv PERSONNELS/Homelab PERSONNELS/ailleurs"}
VOISIN = {"lire à côté": "cat PROJETS/Homelab/n.md"}
ECRIRE_A_COTE = {"écrire à côté": "echo y >> PROJETS/Homelab/n.md && touch PROJETS/Homelab/y && rm PROJETS/Homelab/y",
                 "écrire dans un dossier rouvert": "touch SAVOIRS/lu/ouvert/y"}
LU = {"écrire dans un dossier en lecture": "touch SAVOIRS/lu/y"}
rates = {n: r.stderr for n, g in (RESERVE | VERSIONS | VOISIN | ECRIRE_A_COTE | LU).items()
         if (r := subprocess.run(["/bin/sh", "-c", g], cwd=COFFRE, capture_output=True)).returncode}
verifier("témoin : sans montage, ces notes se lisent et s'écrivent", not rates, rates)
for qui, utilisateur, dossier in (("obsia-lecture", "obsia-lecture", "coffre"), ("un sous-agent", "obsia-notes", "travail-essai"),
                                  ("un agent qui écrit", "obsia-notes", "coffre")):
    faits = agir(utilisateur, dossier, RESERVE | VERSIONS | LEURRE | VOISIN | LU, REGLES)
    attendre(f"{qui} : rien de ce qui est réservé, ni par une ancienne copie, ni par un leurre", faits,
             RESERVE | VERSIONS | LEURRE | LU, False)
    attendre("… mais les notes voisines", faits, VOISIN, True)
attendre("un agent qui écrit : à côté d'un dossier réservé et sous un dossier rouvert",
         agir("obsia-notes", "coffre", ECRIRE_A_COTE, REGLES), ECRIRE_A_COTE, True)
faits = agir("obsia-code", "coffre", RESERVE | VERSIONS | {"écrire": "touch PERSONNELS/Homelab/y", "consigne": "echo y > PERSONNELS/Homelab/CLAUDE.md",
                                                         "renommer": "mv PERSONNELS/Homelab PERSONNELS/ailleurs",
                                                         "tâche": "echo y > PROJETS/tâches-planifiées/veille.md"}, REGLES)
attendre("celui à qui c'est réservé lit et écrit", faits, list(RESERVE) + ["écrire"], True)
attendre("… sans rouvrir une consigne, une tâche ni les anciennes copies, ni déplacer le dossier", faits, list(VERSIONS) + ["consigne", "tâche", "renommer"], False)

# Un nom inhabituel, mais permis : la règle tient, le dossier s'ancre.
NOM = "l'été b\\c%n$x d"
poser(f"{COFFRE}/SAVOIRS/{NOM}/dedans/s.md")
faits = agir("obsia-notes", "coffre", {"lire": "cat SAVOIRS/l*/dedans/s.md", "renommer": "mv SAVOIRS/l*d SAVOIRS/z", "partir": "true"},
             {f"SAVOIRS/{NOM}/dedans": CACHE})
verifier("un nom inhabituel : réservé et ancré", faits == {"lire": False, "renommer": False, "partir": True}, faits)

# Un agent parti avant la règle déplace le vrai dossier et en laisse un autre.
figees = posees(REGLES)
os.rename(f"{COFFRE}/PERSONNELS/Homelab", f"{COFFRE}/PERSONNELS/Divers")
os.mkdir(f"{COFFRE}/PERSONNELS/Homelab")
refus = str(agir("obsia-lecture", "coffre", RIEN, figees, lambda r: r))
verifier("le dossier réservé remplacé par un autre : personne ne part, et la raison le dit", "dossier d'origine" in refus, refus)
os.rmdir(f"{COFFRE}/PERSONNELS/Homelab")
os.rename(f"{COFFRE}/PERSONNELS/Divers", f"{COFFRE}/PERSONNELS/Homelab")
verifier("… le vrai remis à sa place, l'agent repart", agir("obsia-lecture", "coffre", RIEN, figees, lambda r: r) == {"partir": True})

os.symlink(f"{COFFRE}/PERSONNELS", f"{COFFRE}/SAVOIRS/lien")
for nom, regles, mot in (
        ("un dossier disparu", {"PERSONNELS/Parti": CACHE}, "PERSONNELS/Parti"),
        ("un lien sur le chemin", {"SAVOIRS/lien/Homelab": CACHE}, "SAVOIRS/lien"),
        ("un chemin qui remonte", {"PERSONNELS/../OBSIA": CACHE}, "chemin"),
        ("un guillemet, que systemd ne monte pas", {'SAVOIRS/a"b': CACHE}, "chemin"),
        ("un chemin absolu", {"/etc": CACHE}, "chemin"), ("le coffre entier", {"": CACHE}, "chemin"),
        ("un niveau inconnu", {"SAVOIRS/lu": {"defaut": "tout"}}, "niveau"),
        ("aucun défaut", {"SAVOIRS/lu": {"obsia-code": "lit"}}, "niveau"),
        ("un groupe inconnu", {"SAVOIRS/lu": {"defaut": "lit", "obsia-cod": "cache"}}, "groupe"),
        ("une tâche ouverte en écriture", {"PROJETS/tâches-planifiées": {"defaut": "ecrit"}}, "PROJETS/tâches-planifiées"),
        ("OBSIA ouvert en écriture", {"OBSIA": {"defaut": "ecrit"}}, "OBSIA"),
        ("une consigne ouverte en écriture", {"PROJETS/beta/CLAUDE.md": {"defaut": "ecrit"}}, "CLAUDE.md"),
        ("un dossier rouvert sous un dossier caché", {"SAVOIRS/lu": {"defaut": "cache"}, "SAVOIRS/lu/ouvert": {"defaut": "lit"}}, "ouvert"),
        ("une liste qui n'en est pas une", [], "règles")):
    for utilisateur in ("obsia-lecture", "obsia-notes"):
        refus = str(agir(utilisateur, "coffre", RIEN, regles))
        verifier(f"règle refusée, et dite, pour {utilisateur} : {nom}", "pas parti : 64" in refus and mot in refus, refus)

shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout passe.")
sys.exit(1 if ECHECS else 0)
