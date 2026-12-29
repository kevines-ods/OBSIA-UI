"""L'outil `commiter` (I3a) — `obsia_ui.commiter` et ses deux adresses.

  1. un commit porte les fichiers nommés, eux seuls, et l'index du coffre suit ;
  2. chaque chemin fermé est refusé, avant toute lecture ;
  3. aucun lien n'est suivi, même posé pendant l'acte : git ne lit que le contenu ;
     ce que l'agent ne peut pas lire lui-même n'entre pas dans git ;
  4. le crochet du dépôt juge (garde des secrets), et son refus ne laisse rien ;
     (sa réponse, qui peut citer un fichier hors du coffre, ne revient pas à l'agent) ;
  5. deux agents ensemble, ou une branche qui bouge : rien n'est perdu ;
  6. par le serveur : la clé d'un agent n'ouvre que son outil, et le jeton de
     l'interface ne part vers aucun agent.

Usage : python3 tests/test_commiter.py
"""
import contextlib
import http.client
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import unicodedata

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import commiter, config, isolation, server  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


T = os.path.realpath(tempfile.mkdtemp(prefix="obsia-commiter-"))
COFFRE, DEHORS = f"{T}/coffre", f"{T}/dehors.md"
#: Le compte de l'agent : ni celui qui tourne ici, ni son groupe.
AGENT = commiter.Lecteur(65533, frozenset({65533}))
os.umask(0o022)


def git(*args, entree=None):
    return subprocess.run(["git", "-C", COFFRE, *args], input=entree, capture_output=True, text=True).stdout.strip()


def ecrire(relatif, texte="une note\n"):
    chemin = os.path.join(COFFRE, relatif)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    return chemin


def essayer(chemins, message="une étape", agent="assistant", lecteur=AGENT):
    """(ce que l'outil rend, le refus) — l'un des deux est vide."""
    try:
        return commiter.commiter(COFFRE, chemins, message, agent, lecteur), ""
    except commiter.Refus as exc:
        return "", str(exc)


def portes(sha="HEAD"):
    return sorted(n for n in git("-c", "core.quotePath=false", "show", "--no-renames", "--name-only",
                                 "--format=", sha).splitlines() if n)


def crochet(nom, corps):
    chemin = f"{COFFRE}/.git/hooks/{nom}"
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\n" + corps)
    os.chmod(chemin, 0o755)
    return chemin


os.makedirs(COFFRE)
with open(DEHORS, "w", encoding="utf-8") as f:
    f.write("CONFIDENTIEL\n")
subprocess.run(["git", "init", "-q", "-b", "main", COFFRE], check=True)
git("config", "user.name", "essai")
git("config", "user.email", "essai@exemple.invalid")
for fiche, lecture in (("assistant", "false"), ("contradicteur", "true")):
    ecrire(f"OBSIA/IA/agents/{fiche}.md",
           f"---\nname: {fiche}\ndescription: un agent\nread_only: {lecture}\n---\n\nBonjour.\n")
ecrire("PROJETS/alpha/suivie.md")
ecrire("PROJETS/alpha/autre.md")
ecrire("EN-VRAC/a-ranger.md")
git("add", "--", "PROJETS", "EN-VRAC")
git("commit", "-qm", "départ")

# ---------------------------------------------------------------- 1. le commit
ecrire("PROJETS/alpha/suivie.md", "changée\n")
ecrire("PROJETS/alpha/autre.md", "changée par quelqu'un d'autre\n")
ecrire("PROJETS/alpha/indexée.md")
git("add", "--", "PROJETS/alpha/indexée.md")
ecrire("SAVOIRS/nouvelle été.md")
temoin = f"{T}/apres-commit"
crochet("post-commit", f"echo fait >> {temoin}\n")
fait, refus = essayer(["PROJETS/alpha/suivie.md", f"{COFFRE}/SAVOIRS/nouvelle été.md"], "deux notes")
verifier("deux fichiers nommés sont commités, eux seuls",
         fait and portes() == ["PROJETS/alpha/suivie.md", "SAVOIRS/nouvelle été.md"], f"{refus} {portes()}")
verifier("le message est celui de l'agent, signé par l'interface",
         git("log", "-1", "--format=%B").split("\n\n") == ["deux notes", "OBSIA-UI-Agent: assistant"], git("log", "-1", "--format=%B"))
verifier("ce que d'autres ont changé ou indexé reste tel quel",
         git("-c", "core.quotePath=false", "status", "--porcelain", "-uno").splitlines()
         == ["M PROJETS/alpha/autre.md", "A  PROJETS/alpha/indexée.md"]
         or git("-c", "core.quotePath=false", "status", "--porcelain", "-uno").splitlines()
         == [" M PROJETS/alpha/autre.md", "A  PROJETS/alpha/indexée.md"], git("status", "--porcelain", "-uno"))
verifier("le crochet d'après-commit a tourné (c'est lui qui pousse)", os.path.exists(temoin))
os.rename(f"{COFFRE}/EN-VRAC/a-ranger.md", f"{COFFRE}/SAVOIRS/rangée.md")
fait, refus = essayer(["EN-VRAC/a-ranger.md", "SAVOIRS/rangée.md"])
verifier("un déplacement se commite avec ses deux chemins, et le retrait est dit",
         portes() == ["EN-VRAC/a-ranger.md", "SAVOIRS/rangée.md"] and "Retirés du coffre : EN-VRAC/a-ranger.md" in fait,
         f"{fait} {refus}")
verifier("rien de neuf : refusé, dit", "déjà enregistrés" in essayer(["SAVOIRS/rangée.md"])[1])
ecrire("SAVOIRS/[a]*.md")
ecrire("SAVOIRS/a1.md")
git("add", "--", "SAVOIRS/a1.md")
fait, refus = essayer(["SAVOIRS/[a]*.md"])
verifier("un nom à joker ne désigne que lui-même",
         portes() == ["SAVOIRS/[a]*.md"] and "SAVOIRS/a1.md" in git("diff", "--cached", "--name-only"), f"{refus} {portes()}")
git("reset", "-q", "--", "SAVOIRS/a1.md")
os.unlink(f"{COFFRE}/PROJETS/alpha/indexée.md")
git("reset", "-q", "--", "PROJETS/alpha/indexée.md")

# --------------------------------------------------------- 2. les chemins fermés
depart = git("rev-parse", "HEAD")
nfd = unicodedata.normalize("NFD", "tâches-planifiées")
for chemin in ("note.md", "CLAUDE.md", ".git/config", "OBSIA/IA/agents/assistant.md", "PROJETS", "projets/x.md",
               "../dehors.md", "PROJETS/../.git/config", "PROJETS//x.md", "/etc/passwd", COFFRE, "",
               "PROJETS/alpha/CLAUDE.md", "PROJETS/alpha/Agents.md", "SAVOIRS/.claude/settings.json",
               "SAVOIRS/.gitattributes", "PROJETS/alpha/.git/config", "DOCUMENTS/opencode.json",
               "PROJETS/tâches-planifiées/x.md", f"PROJETS/{nfd}/x.md", "PROJETS/skills-personnels/x.md",
               "_MAINTENANCE/courrier/x.md", "MEMOIRES/courrier/x.md", "PROJETS/alpha/code/x.py",
               "PROJETS/alpha/lot/code/src/x.py", "SAVOIRS/a\nb.md", "SAVOIRS/a\0b.md", "SAVOIRS/\udce9.md", 3, None):
    if isinstance(chemin, str) and chemin and not os.path.isabs(chemin) and ".." not in chemin \
            and chemin.isprintable() and ".git/" not in chemin and not chemin.startswith(("OBSIA", "PROJETS//")) and chemin != "PROJETS":
        ecrire(chemin)
    fait, refus = essayer([chemin])
    verifier(f"refusé : {chemin!r}"[:70], refus and not fait, fait)
verifier("un fichier permis ne sauve pas le fichier fermé qui l'accompagne",
         essayer(["SAVOIRS/a1.md", "PROJETS/alpha/CLAUDE.md"])[1] != "")
ecrire("SAVOIRS/depot/x.md")
subprocess.run(["git", "init", "-q", f"{COFFRE}/SAVOIRS/depot"], check=True)
verifier("un dépôt imbriqué est refusé, quel que soit son nom", "autre dépôt" in essayer(["SAVOIRS/depot/x.md"])[1])
verifier("un fichier absent est refusé", "n'existe pas" in essayer(["SAVOIRS/absente.md"])[1])
verifier("un dossier est refusé", "nomme chaque fichier" in essayer(["PROJETS/alpha"])[1])
for quoi, chemins, message in (("liste vide", [], "m"), ("pas une liste", "SAVOIRS/a1.md", "m"),
                               ("trop de fichiers", ["SAVOIRS/a1.md"] * 51, "m"), ("message vide", ["SAVOIRS/a1.md"], "  "),
                               ("message absent", ["SAVOIRS/a1.md"], None), ("message trop long", ["SAVOIRS/a1.md"], "x" * 2001),
                               ("message à séquence d'écran", ["SAVOIRS/a1.md"], "m\x1b[2J"),
                               ("fausse signature", ["SAVOIRS/a1.md"], "m\n\n obsia-ui-agent: autre\n\nfin"),
                               ("secret dans le message", ["SAVOIRS/a1.md"], "clé " + "gh" + "p_" + "a" * 24)):
    verifier(f"refusé : {quoi}", essayer(chemins, message)[1] != "")

# ------------------------------------------------------------------ 3. les liens
os.symlink(DEHORS, f"{COFFRE}/SAVOIRS/lien.md")
os.symlink("a1.md", f"{COFFRE}/SAVOIRS/interne.md")
os.symlink(T, f"{COFFRE}/SAVOIRS/dossier-lie")
os.link(DEHORS, f"{COFFRE}/SAVOIRS/dur.md")
os.mkfifo(f"{COFFRE}/SAVOIRS/tube.md")
for chemin in ("lien.md", "interne.md", "dossier-lie/dehors.md", "dur.md", "tube.md"):
    fait, refus = essayer([f"SAVOIRS/{chemin}"])
    verifier(f"refusé : {chemin}", refus and not fait, fait)
os.rename(f"{COFFRE}/PROJETS/alpha", f"{COFFRE}/PROJETS/alpha-vrai")
os.symlink("alpha-vrai", f"{COFFRE}/PROJETS/alpha")
verifier("une note suivie devenue lisible par un lien n'est ni lue ni retirée",
         "lien" in essayer(["PROJETS/alpha/autre.md"])[1])
os.unlink(f"{COFFRE}/PROJETS/alpha")
os.rename(f"{COFFRE}/PROJETS/alpha-vrai", f"{COFFRE}/PROJETS/alpha")
verifier("aucun de ces refus n'a commité", git("rev-parse", "HEAD") == depart)


def acl(chemin, *entrees):
    """Pose une ACL : (genre, droits, identifiant), sans dépendre de `setfacl`."""
    os.setxattr(chemin, "system.posix_acl_access", struct.pack("<I", 2) + b"".join(
        struct.pack("<HHI", g, d, 0xFFFFFFFF if i is None else i) for g, d, i in entrees))


def prive(nom, mode=0o600, entrees=()):
    ecrire(f"SAVOIRS/{nom}", f"PRIVÉ {nom}\n")
    os.chmod(f"{COFFRE}/SAVOIRS/{nom}", mode)
    if entrees:
        acl(f"{COFFRE}/SAVOIRS/{nom}", *entrees)
    return f"SAVOIRS/{nom}"


moi, groupe, autre = 65533, os.getgid(), 65532
for quoi, chemin, lecteur in (
        ("fermé à tous", prive("p1.md"), AGENT),
        ("ouvert au seul groupe d'un autre", prive("p2.md", 0o640), AGENT),
        ("ouvert à tous sauf à son groupe", prive("p3.md", 0o604), commiter.Lecteur(moi, frozenset({groupe}))),
        ("ACL au masque vide", prive("p4.md", 0o600, [(1, 6, None), (2, 6, moi), (4, 0, None), (16, 0, None), (32, 0, None)]), AGENT),
        ("ACL qui le refuse nommément", prive("p5.md", 0o644, [(1, 6, None), (2, 0, moi), (4, 4, None), (16, 4, None), (32, 4, None)]), AGENT),
        ("ACL pour un autre utilisateur", prive("p6.md", 0o600, [(1, 6, None), (2, 4, autre), (4, 0, None), (16, 4, None), (32, 0, None)]), AGENT)):
    fait, refus = essayer([chemin], lecteur=lecteur)
    verifier(f"ce que l'agent ne lit pas est refusé : {quoi}", "fermé en lecture" in refus, f"{fait} {refus}")
ecrire("SAVOIRS/clos/x.md")
os.chmod(f"{COFFRE}/SAVOIRS/clos", 0o700)
verifier("… comme un fichier ouvert dans un dossier fermé", "fermé en lecture" in essayer(["SAVOIRS/clos/x.md"])[1])
os.chmod(COFFRE, 0o700)
verifier("… et comme tout fichier d'un coffre fermé", "fermé en lecture" in essayer(["SAVOIRS/a1.md"])[1])
os.chmod(COFFRE, 0o755)
verifier("aucun de ces contenus n'est entré dans un objet du dépôt",
         git("rev-parse", "HEAD") == depart and "PRIVÉ".encode() not in subprocess.run(
             ["git", "-C", COFFRE, "cat-file", "--batch-all-objects", "--batch"], capture_output=True).stdout)
for quoi, chemin, lecteur in (
        ("le sien", prive("o1.md"), commiter.Lecteur(os.getuid(), frozenset())),
        ("par son groupe", prive("o2.md", 0o640), commiter.Lecteur(moi, frozenset({groupe}))),
        ("par une ACL à son nom", prive("o3.md", 0o600, [(1, 6, None), (2, 6, moi), (4, 0, None), (16, 6, None), (32, 0, None)]), AGENT),
        ("par une ACL à son groupe", prive("o4.md", 0o600, [(1, 6, None), (4, 0, None), (8, 4, moi), (16, 4, None), (32, 0, None)]), AGENT)):
    fait, refus = essayer([chemin], lecteur=lecteur)
    verifier(f"ce que l'agent lit se commite : {quoi}", fait, refus)
with open(f"{COFFRE}/.gitignore", "w", encoding="utf-8") as f:
    f.write("*.local.yml\n")
ecrire("SAVOIRS/x.local.yml")
verifier("un fichier ignoré par le dépôt est refusé", "ignoré" in essayer(["SAVOIRS/x.local.yml"])[1])
git("add", "-f", "--", "SAVOIRS/x.local.yml")
git("commit", "-qm", "suivi malgré tout", "--", "SAVOIRS/x.local.yml")
ecrire("SAVOIRS/x.local.yml", "changé\n")
ecrire("SAVOIRS/[x].local.yml")
verifier("… même si son nom à joker désigne un fichier suivi", "ignoré" in essayer(["SAVOIRS/[x].local.yml"])[1])
verifier("… sauf s'il est déjà suivi", essayer(["SAVOIRS/x.local.yml"])[0] != "")
os.unlink(f"{COFFRE}/.gitignore")

vrai_git = commiter._git


def echanger(racine, *args, **k):
    if args[0] == "hash-object":           # le fichier est lu ; git n'a encore rien vu
        os.unlink(f"{COFFRE}/SAVOIRS/a1.md")
        os.symlink(DEHORS, f"{COFFRE}/SAVOIRS/a1.md")
    return vrai_git(racine, *args, **k)


commiter._git = echanger
fait, refus = essayer(["SAVOIRS/a1.md"])
commiter._git = vrai_git
verifier("échangé contre un lien pendant l'acte : le contenu lu est commité, rien de dehors",
         fait and git("show", "HEAD:SAVOIRS/a1.md") == "une note", f"{refus} {git('show', 'HEAD:SAVOIRS/a1.md')}")
objets = git("cat-file", "--batch-all-objects", "--batch-check=%(objectname) %(objecttype)")
verifier("le fichier du dehors n'est entré dans aucun objet du dépôt",
         not any("CONFIDENTIEL" in git("cat-file", "-p", o.split()[0]) for o in objets.splitlines() if o.endswith("blob")))
os.unlink(f"{COFFRE}/SAVOIRS/a1.md")
ecrire("SAVOIRS/a1.md")

# ---------------------------------------------------------------- 4. le crochet
depart = git("rev-parse", "HEAD")
crochet("pre-commit", 'git diff --cached | grep -q "+INTERDIT" && '
        '{ echo "  ✗ SAVOIRS/s.md : carnet statut: LU-AILLEURS" >&2; exit 1; }\nexit 0\n')
ecrire("SAVOIRS/s.md", "INTERDIT\n")
ecrire("PROJETS/alpha/autre.md", "INTERDIT chez un autre\n")
journal = io.StringIO()
with contextlib.redirect_stderr(journal):
    fait, refus = essayer(["SAVOIRS/s.md"])
verifier("le crochet juge ce commit ; le refus nomme le fichier, le détail va au journal",
         "le dépôt refuse" in refus and "En cause : SAVOIRS/s.md" in refus and COFFRE not in refus
         and "LU-AILLEURS" not in refus and "LU-AILLEURS" in journal.getvalue(), f"{fait} {refus}")
verifier("un refus ne laisse ni commit, ni index, ni atelier",
         git("rev-parse", "HEAD") == depart and not git("diff", "--cached", "--name-only")
         and not [n for n in os.listdir(f"{COFFRE}/.git") if n.startswith("obsia-ui-commiter-")])
ecrire("SAVOIRS/s.md", "propre\n")
verifier("le crochet ne juge que ce commit, pas les fichiers des autres", essayer(["SAVOIRS/s.md"])[0] != "")
crochet("pre-commit", 'echo "Refusé : ce commit ajoute une valeur à forme de secret" >&2\necho "  AUTRE — SAVOIRS/s.md" >&2\nexit 1\n')
ecrire("SAVOIRS/s.md", "encore\n")
with contextlib.redirect_stderr(io.StringIO()):
    refus = essayer(["SAVOIRS/s.md"])[1]
verifier("la garde des secrets est dite ; un nom cité en cours de ligne ne compte pas",
         "forme d'un secret" in refus and "En cause" not in refus, refus)
crochet("pre-commit", "echo 'panne du contrôle' >&2\nexit 1\n")
with contextlib.redirect_stderr(io.StringIO()):
    refus = essayer(["SAVOIRS/s.md"])[1]
verifier("une cause inconnue ne se fait pas passer pour un carnet mal formé",
         "pas reconnue" in refus and "statut" not in refus, refus)
crochet("pre-commit", "cp SAVOIRS/s.md SAVOIRS/glissé.md\ngit add SAVOIRS/glissé.md\n")
depart = git("rev-parse", "HEAD")
verifier("un crochet qui ajoute au commit le fait refuser",
         "a changé le commit" in essayer(["SAVOIRS/s.md"])[1] and git("rev-parse", "HEAD") == depart)
crochet("pre-commit", "exit 0\n")


def en_panne(racine, *args, **k):
    if args[0] == "reset" or "post-commit" in args:
        raise subprocess.TimeoutExpired("git", 120)
    return vrai_git(racine, *args, **k)


commiter._git = en_panne
with contextlib.redirect_stderr(io.StringIO()):
    fait, refus = essayer(["SAVOIRS/s.md"])
commiter._git = vrai_git
verifier("une panne après le commit ne le dit pas refusé, et l'avertit",
         fait and "n'a pas suivi" in fait and git("rev-parse", "HEAD") != depart, f"{fait} {refus}")
git("reset", "-q")
import fcntl  # noqa: E402
ecrire("SAVOIRS/s.md", "pendant un verrou\n")
commiter.ATTENTE_VERROU = 0.2
with open(f"{COFFRE}/.git/{commiter.NOM_VERROU}", "a+") as tenu:
    fcntl.flock(tenu, fcntl.LOCK_EX)
    verifier("un autre écrivain qui tarde : refusé au lieu d'attendre", "autre écrivain" in essayer(["SAVOIRS/s.md"])[1])
commiter.ATTENTE_VERROU = 30.0
vrai_atelier = commiter.tempfile.TemporaryDirectory._rmtree


def menage_en_panne(cls, nom, ignore_errors=False, **k):
    vrai_atelier(nom, ignore_errors=True)
    if not ignore_errors:
        raise OSError("ménage impossible")


commiter.tempfile.TemporaryDirectory._rmtree = classmethod(menage_en_panne)
try:
    fait, refus = essayer(["SAVOIRS/s.md"])
except OSError as exc:
    fait, refus = "", str(exc)
commiter.tempfile.TemporaryDirectory._rmtree = vrai_atelier
verifier("un ménage raté après le commit ne le dit pas refusé", fait, refus)
ecrire("SAVOIRS/s.md", "encore une fois\n")
crochet("post-commit", f"flock -n .git/{commiter.NOM_VERROU} true && touch {T}/verrou-libre\n")
verifier("la poussée se fait hors du verrou", essayer(["SAVOIRS/s.md"])[0] and os.path.exists(f"{T}/verrou-libre"))
git("add", "--", "PROJETS/alpha/autre.md")
verifier("un fichier déjà indexé par un autre est refusé et reste indexé",
         "déjà indexé" in essayer(["PROJETS/alpha/autre.md"])[1]
         and git("diff", "--cached", "--name-only") == "PROJETS/alpha/autre.md")
git("reset", "-q")
open(f"{COFFRE}/.git/MERGE_HEAD", "w").close()
ecrire("SAVOIRS/s.md", "pendant une fusion\n")
verifier("pendant une fusion : refusé", "fusion" in essayer(["SAVOIRS/s.md"])[1])
os.unlink(f"{COFFRE}/.git/MERGE_HEAD")
os.rename(f"{COFFRE}/PROJETS/alpha", f"{T}/alpha-mis-de-cote")
ecrire("PROJETS/alpha", "un fichier à la place d'un dossier\n")
verifier("un fichier mis à la place d'un dossier ne retire pas ses notes en silence",
         essayer(["PROJETS/alpha"])[1] != "" and "PROJETS/alpha/suivie.md" in git("ls-tree", "-r", "--name-only", "HEAD"))
os.unlink(f"{COFFRE}/PROJETS/alpha")
git("checkout", "-q", "--", "PROJETS")

# --------------------------------------------------------------- 5. à plusieurs
crochet("pre-commit", "exit 0\n")
avant = int(git("rev-list", "--count", "HEAD"))
resultats = {}
for i in range(6):
    ecrire(f"SAVOIRS/ensemble-{i}.md", f"{i}\n")
fils = [threading.Thread(target=lambda i=i: resultats.update({i: essayer([f"SAVOIRS/ensemble-{i}.md"], f"n{i}")})) for i in range(6)]
[f.start() for f in fils]
[f.join() for f in fils]
verifier("six agents ensemble : six commits, chacun son fichier",
         int(git("rev-list", "--count", "HEAD")) == avant + 6
         and all(portes(resultats[i][0].split("(")[1][:12]) == [f"SAVOIRS/ensemble-{i}.md"] for i in range(6)), str(resultats))
ecrire("SAVOIRS/moi.md")
ecrire("SAVOIRS/lui.md")
crochet("pre-commit", f"[ -e {T}/une-fois ] && exit 0\ntouch {T}/une-fois\nunset GIT_INDEX_FILE\n"
        "git add SAVOIRS/lui.md && git commit -q --no-verify -m 'un autre' -- SAVOIRS/lui.md\n")
fait, refus = essayer(["SAVOIRS/moi.md"])
crochet("pre-commit", "exit 0\n")
verifier("un autre commit arrive pendant l'acte : les deux restent, chacun son fichier",
         fait and portes() == ["SAVOIRS/moi.md"] and portes("HEAD~1") == ["SAVOIRS/lui.md"]
         and not git("status", "--porcelain", "--", "SAVOIRS/moi.md", "SAVOIRS/lui.md"), f"{refus} {git('log', '-3', '--stat')}")

# --------------------------------------------------------------- 6. le serveur
avant_env = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "jeton-de-l-interface", "OBSIA_VAULT_PATH": COFFRE, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": f"{T}/donnees",
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "cle"})
try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant_env)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]


def poster(chemin, corps, jeton=""):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request("POST", chemin, json.dumps(corps), {"Content-Type": "application/json",
                                                  **({"Authorization": f"Bearer {jeton}"} if jeton else {})})
    r = c.getresponse()
    brut = r.read()
    return r.status, json.loads(brut) if brut else {}


pupitre = srv.dependances.pupitre
statut, session = poster("/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "x"}, "jeton-de-l-interface")
verifier("une conversation s'ouvre", "id" in session, f"{statut} {session}")
entrees = {a: pupitre.entree_commiter(session["id"], a) for a in ("assistant", "contradicteur")}
sous_agent = pupitre.entree_mcp(session["id"])
verifier("aucune entrée remise à un agent ne porte le jeton de l'interface",
         "jeton-de-l-interface" not in json.dumps([entrees, sous_agent, pupitre.entree_harnais_mcp(session["id"])]))
adresse = {a: "/" + e["url"].split("/", 3)[3] for a, e in entrees.items()}
verifier("deux agents d'une conversation ont deux clés, stables",
         adresse["assistant"] != adresse["contradicteur"]
         and pupitre.entree_commiter(session["id"], "assistant") == entrees["assistant"])


def outil(chemin, methode, **params):
    return poster(chemin, {"jsonrpc": "2.0", "id": 1, "method": methode, "params": params})


s, r = outil(adresse["assistant"], "tools/list")
verifier("la clé seule liste l'outil", s == 200 and [o["name"] for o in r["result"]["tools"]] == ["commiter"], f"{s} {r}")
s, r = outil("/" + sous_agent["url"].split("/", 3)[3], "tools/list")
verifier("… et celle des sous-agents le sien",
         s == 200 and [o["name"] for o in r["result"]["tools"]] == ["proposer_sous_agent"], f"{s} {r}")
ecrire("SAVOIRS/servie.md")
appel = {"name": "commiter", "arguments": {"chemins": ["SAVOIRS/servie.md"], "message": "par le serveur"}}
s, r = outil(adresse["contradicteur"], "tools/call", **appel)
verifier("un agent en lecture seule est refusé", r["result"]["isError"] and "lecture seule" in str(r), f"{r}")
s, r = outil(adresse["assistant"], "tools/call", **appel)
verifier("un agent qui n'est plus isolé est refusé", r["result"]["isError"] and "pas isolé" in str(r), f"{r}")
isolation.utilisateur_affiche = lambda agent: "obsia-inconnu"
# Le vrai lanceur n'est jamais appelé d'ici ; l'état du dépôt dit si l'ouverture vient avant.
ouvertures = []
isolation.ouvrir_ses_notes = lambda utilisateur, donnees: ouvertures.append((utilisateur, git("rev-parse", "HEAD")))
s, r = outil(adresse["assistant"], "tools/call", **appel)
verifier("un utilisateur absent de la machine est refusé", r["result"]["isError"] and "n'existe pas" in str(r), f"{r}")
commiter.lecteur_de = lambda utilisateur: AGENT
ouvertures.clear()
tete = git("rev-parse", "HEAD")
s, r = outil(adresse["assistant"], "tools/call", **appel)
verifier("les notes de l'agent s'ouvrent avant le commit", ouvertures == [("obsia-inconnu", tete)], f"{ouvertures}")
verifier("un appel commite, signé de l'agent de la clé",
         not r["result"]["isError"] and git("log", "-1", "--format=%s|%(trailers:key=OBSIA-UI-Agent,valueonly)").strip()
         == "par le serveur|assistant", f"{r}")
s, r = outil(adresse["assistant"], "tools/call", name="commiter", arguments="n'importe quoi")
verifier("des arguments mal formés sont un refus, pas une panne", s == 200 and r["result"]["isError"], f"{s} {r}")
s, r = outil(adresse["assistant"], "tools/call", name="proposer_sous_agent", arguments={"tache": "x"})
verifier("la clé d'un outil n'ouvre pas l'autre", "error" in r, f"{r}")
cle = adresse["assistant"].rsplit("/", 1)[1]
for chemin in (f"/mcp-interface/{cle}", "/mcp-commiter/inconnue", "/mcp-commiter", "/sessions", f"/sessions/{cle}",
               f"/sessions/{session['id']}/messages"):
    verifier(f"sans jeton, refusé : {chemin.replace(cle, '<clé>')}"[:70], poster(chemin, {})[0] == 401)
srv.shutdown()

subprocess.run(["rm", "-rf", "--", T], check=False)
print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout passe.")
sys.exit(1 if ECHECS else 0)
