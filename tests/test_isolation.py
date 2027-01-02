"""Un agent, un utilisateur Linux (2026-12-25) — `obsia_ui.isolation`.

Les vrais `lanceur` et `depart.py` tournent ici, sur des chemins d'épreuve ; seuls
`sudo`, `systemd-run`, `systemctl` et `bwrap` sont des doublures, qui notent ce
qu'elles reçoivent. Le changement d'utilisateur lui-même est l'affaire de systemd :
il se prouve sur une machine installée, pas en CI.

  1. la table : qui part sous qui, et ce qui refuse ;
  2. le lanceur n'accepte que ses listes ; l'unité est bornée et s'arrête entière ;
  3. le départ : première ligne, variables permises, premier message intact ;
  4. sans installation : refus clair, aucun départ sous le compte de l'interface ;
  5. un tour complet, l'arrêt d'un agent figé, la prise du relais ;
  6. par l'interface : conversation et sous-agent, dans le bac et hors du bac ;
  7. isolation non réglée : rien ne change.

Usage : python3 tests/test_isolation.py
"""
import contextlib
import glob
import http.client
import io
import json
import os
import pwd
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")
ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)

from obsia_ui import bac, isolation, relais, sous_agents  # noqa: E402
from obsia_ui.providers.acp import AcpProvider  # noqa: E402
from obsia_ui.providers.base import FournisseurMalConfigure  # noqa: E402

ECHECS = []
U = "obsia-lecture"
JETON = "valeur-factice-de-l-agent-isole"
CELUI_DE_L_INTERFACE = "valeur-factice-de-l-interface"
OUTIL = "proposer-un-sous-agent"


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def refuse(geste, erreur=FournisseurMalConfigure):
    """Le texte du refus, ou vide si rien n'a été refusé."""
    try:
        geste()
    except erreur as exc:
        return str(exc)
    return ""


T = tempfile.mkdtemp(prefix="obsia-isolation-")
COFFRE, DONNEES = f"{T}/coffre", f"{T}/donnees"
LIB, OPT, RENCONTRE, CONF = f"{T}/lib", f"{T}/opt", f"{T}/rencontre", f"{T}/isolation.json"
JOURNAL_SYSTEME, JOURNAL_AGENT = f"{T}/systeme.jsonl", f"{T}/agent.jsonl"
for d in (COFFRE, DONNEES, LIB, f"{OPT}/bin", f"{OPT}/vibe/bin", f"{RENCONTRE}/{U}", f"{T}/faux", f"{T}/pids",
          f"{OPT}/pont-claude/node_modules/@agentclientprotocol/claude-agent-acp/dist"):
    os.makedirs(d, exist_ok=True)
os.chmod(f"{RENCONTRE}/{U}", 0o2710)


def poser(chemin, texte, mode=0o755):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)
    return chemin


def lus(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return [json.loads(ligne) for ligne in f]
    except FileNotFoundError:
        return []


def lignes_de(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


NOTER = f"#!{sys.executable}\nimport json, os, signal, sys\n" \
        f"def noter(**d):\n    open({JOURNAL_SYSTEME!r}, 'a').write(json.dumps(d) + '\\n')\n"
SUDO = poser(f"{T}/faux/sudo", NOTER + "noter(programme='sudo', argv=sys.argv, noms=sorted(os.environ))\n"
             "os.execv(sys.argv[2], sys.argv[2:])\n")
SYSTEMD_RUN = poser(f"{T}/faux/systemd-run", NOTER + f"""
a = sys.argv; i = a.index('--')
noter(programme='systemd-run', argv=a)
opts = dict(o[2:].split('=', 1) for o in a[1:i] if '=' in o)
os.setpgid(0, 0)
open({T + '/pids/'!r} + opts['unit'], 'w').write(str(os.getpid()))
os.chdir(opts['working-directory'])
os.execv(a[i + 1], a[i + 1:])
""")
SYSTEMCTL = poser(f"{T}/faux/systemctl", NOTER + f"""
noter(programme='systemctl', argv=sys.argv)
try:
    os.killpg(int(open({T + '/pids/'!r} + sys.argv[2]).read()), signal.SIGKILL)
except (OSError, ProcessLookupError):
    pass
""")
BWRAP = poser(f"{T}/faux/bwrap", NOTER + "noter(programme='bwrap', argv=sys.argv)\n"
              "i = next(n for n, x in enumerate(sys.argv) if x.endswith('transfereur.py'))\n"
              "os.execv(sys.argv[i + 5], sys.argv[i + 5:])\n")


for nom, echanges in (
        ("lanceur", (("/usr/bin/systemd-run", SYSTEMD_RUN), ("/usr/bin/systemctl", SYSTEMCTL))),
        ("depart.py", (("/usr/bin/bwrap", BWRAP), ("/usr/bin/node", sys.executable),
                       ("{compte.pw_name}", U)))):
    with open(f"{RACINE}/deploiement/isolation/{nom}", encoding="utf-8") as f:
        source = f.read()
    for a, b in (("/etc/obsia-ui/isolation.json", CONF), ("/usr/local/libexec/obsia-ui", LIB),
                 ("/opt/obsia-agents", OPT), ("/run/obsia-agents", RENCONTRE), *echanges):
        source = source.replace(a, b)
    poser(f"{LIB}/{nom}", source)

shutil.copy(f"{RACINE}/obsia_ui/ouverture.py", f"{LIB}/ouverture.py")
FAUX = (f"#!{sys.executable}\nimport json, os, sys\n"
        f"open({JOURNAL_AGENT!r}, 'a').write(json.dumps({{'argv': sys.argv, 'cwd': os.getcwd(), "
        "'noms': sorted(os.environ), 'maison': os.environ.get('HOME'), "
        f"'connexion': os.environ.get('CLAUDE_CODE_OAUTH_TOKEN') == {JETON!r}}}) + '\\n')\n"
        f"p = {T + '/pilotage.json'!r}\n"
        "os.environ.update(json.load(open(p)) if os.path.exists(p) else {})\n"
        f"sys.path.insert(0, {ICI!r})\n")
AGENT = FAUX + "import fake_agent_acp\nfake_agent_acp.main()\n"
poser(f"{OPT}/pont-claude/node_modules/@agentclientprotocol/claude-agent-acp/dist/index.js", AGENT)
os.symlink(sys.executable, f"{OPT}/vibe/bin/python")
poser(f"{OPT}/vibe/bin/vibe-acp", FAUX + "os.environ['FAKE_ACP_MODES'] = 'ask,accept-edits'\n"
      "import fake_agent_acp\nfake_agent_acp.main()\n")
poser(f"{OPT}/bin/opencode", AGENT)
# Ce que verrait l'interface si l'isolation retombait sur son compte : un pont qui
# laisse une trace.
SOUS_L_INTERFACE = f"{T}/sous-l-interface"
for nom in ("claude", "claude-agent-acp", "vibe", "vibe-acp", "opencode"):
    poser(f"{T}/faux/{nom}", f"#!{sys.executable}\nimport os, sys\nopen({SOUS_L_INTERFACE!r}, 'a').write('{nom} ')\n"
          f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")


def configurer(utilisateurs=(U,), coffre=COFFRE):
    poser(CONF, json.dumps({"coffre": coffre, "utilisateurs": list(utilisateurs)}), 0o644)


configurer()
isolation.LANCEUR, isolation.CONFIGURATION, isolation.RENCONTRE = f"{LIB}/lanceur", CONF, RENCONTRE
isolation.APPEL = [SUDO, "-n", f"{LIB}/lanceur"]
isolation.JOURNAUX = T
os.environ.update({"PATH": f"{T}/faux{os.pathsep}{os.environ['PATH']}",
                   "CLAUDE_CODE_OAUTH_TOKEN": CELUI_DE_L_INTERFACE, "ANTHROPIC_API_KEY": CELUI_DE_L_INTERFACE,
                   isolation.nom_du_jeton_claude(U): JETON})
os.environ.pop(isolation.REGLAGE, None)

# --------------------------------------------------------------- 1. la table
verifier("sans réglage, personne n'est isolé", isolation.utilisateur_de("contradicteur") == "")
verifier("sans réglage, un agent hors table part comme avant", isolation.utilisateur_de("personnel") == "")
os.environ[isolation.REGLAGE] = U
verifier("le contradicteur part sous obsia-lecture", isolation.utilisateur_de("contradicteur") == U)
verifier("un agent dont l'utilisateur n'est pas en service part comme avant",
         isolation.utilisateur_de("batisseur") == "")
verifier("un agent hors table est refusé, par son nom",
         "« personnel »" in refuse(lambda: isolation.utilisateur_de("personnel")))
verifier("… et l'écran ne lève pas", isolation.utilisateur_affiche("personnel") == "")
os.environ[isolation.REGLAGE] = "obsia-lectur"
verifier("une faute de frappe dans le réglage refuse, au lieu de ne rien isoler",
         "obsia-lectur" in refuse(lambda: isolation.utilisateur_de("contradicteur")))
from obsia_ui import config  # noqa: E402
os.environ.update({"OBSIA_UI_TOKEN": "jeton-is", "OBSIA_VAULT_PATH": COFFRE, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": DONNEES})
with contextlib.redirect_stderr(io.StringIO()) as dit:
    try:
        config.charger()
        sorti = False
    except SystemExit:
        sorti = True
verifier("… et l'interface ne démarre pas, en le disant", sorti and "obsia-lectur" in dit.getvalue())
os.environ[isolation.REGLAGE] = U

# ------------------------------------------------------------- 2. le lanceur
BON = "0123456789abcdef01234567"


def lanceur(*args):
    return subprocess.run([f"{LIB}/lanceur", *args], input=b'{"variables": {}}\n', capture_output=True, timeout=20)


for nom, args in {
    "root": ("lancer", "root", "vibe", "coffre", BON, "{}"),
    "un utilisateur connu mais pas installé": ("lancer", "obsia-admin", "vibe", "coffre", BON, "{}"),
    "un programme hors liste": ("lancer", U, "bash", "coffre", BON, "{}"),
    "un chemin de programme": ("lancer", U, "/bin/sh", "coffre", BON, "{}"),
    "un chemin de dossier": ("lancer", U, "vibe", "/home", BON, "{}"),
    "un dossier qui remonte": ("lancer", U, "vibe", "travail-../../x", BON, "{}"),
    "le bac sans dossier de travail": ("lancer", U, "vibe-bac", "coffre", BON, "{}"),
    "le ménage dans le coffre": ("lancer", U, "menage", "coffre", BON, "{}"),
    "d'ouvrir les notes de qui n'en écrit pas": ("lancer", U, "ouvrir", "coffre", BON, "{}"),
    "un identifiant piégé": ("lancer", U, "vibe", "coffre", "x --uid=root", "{}"),
    "un identifiant suivi d'un saut de ligne": ("lancer", U, "vibe", "coffre", BON + "\n", "{}"),
    "un argument en trop": ("lancer", U, "vibe", "coffre", BON, "{}", "--uid=root"),
    "un départ sans ses règles d'accès": ("lancer", U, "vibe", "coffre", BON),
    "des règles d'accès illisibles": ("lancer", U, "vibe", "coffre", BON, "{"),
    "l'arrêt d'un autre service": ("arreter", "sshd.service"),
    "une commande longue depuis un dossier de travail": ("lancer", U, "commande", "travail-essai", BON, "{}"),
    "l'arrêt d'un autre service, dit commande longue": ("arreter-commande", "sshd.service"),
    "un ordre inconnu": ("redemarrer", BON),
    "aucun ordre": (),
}.items():
    avant = len(lus(JOURNAL_SYSTEME))
    r = lanceur(*args)
    verifier(f"le lanceur refuse {nom}", r.returncode == 64 and len(lus(JOURNAL_SYSTEME)) == avant,
             f"{r.returncode} {r.stderr[-200:]}")

# --------------------------------------------------------------- 3. le départ
poser(f"{T}/bin-echo", FAUX + "recu = sys.stdin.buffer.read()\nprint(len(recu), recu[-4:])\n")
shutil.copy(f"{OPT}/bin/opencode", f"{T}/garde")
shutil.copy(f"{T}/bin-echo", f"{OPT}/bin/opencode")
suite = b"x" * 200_000 + b"\nfin"
r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "opencode", "coffre", BON, "{}"],
                   input=b'{"variables": {"OPENCODE_CONFIG_CONTENT": "{}"}}\n' + suite, capture_output=True, timeout=20)
verifier("le premier message arrive entier après la première ligne",
         r.stdout.strip() == f"{len(suite)} {suite[-4:]!r}".encode(), (r.stdout + r.stderr)[-300:])
for nom, ligne in {"une variable hors liste": b'{"variables": {"LD_PRELOAD": "/x"}}\n',
                   "la connexion d'un autre harness": b'{"variables": {"CLAUDE_CODE_OAUTH_TOKEN": "x"}}\n',
                   "une ligne illisible": b"pas du json\n", "une valeur qui n'est pas un texte": b'{"variables": {"A": 1}}\n',
                   "une entrée fermée trop tôt": b'{"variables"'}.items():
    r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "opencode", "coffre", BON, "{}"], input=ligne,
                       capture_output=True, timeout=20)
    verifier(f"le départ refuse {nom}", r.returncode == 65, f"{r.returncode} {r.stderr[-200:]}")
shutil.copy(f"{T}/garde", f"{OPT}/bin/opencode")

# Une commande longue (réveil général) : le journal et le résultat vont dans les fichiers de
# l'interface, sans elle pour les recevoir ; un redémarrage ne les perd donc pas.
os.mkdir(f"{T}/longue")


def commander(**demande):
    """Le journal et le résultat rendus, puis ce que systemd-run a reçu."""
    with open(f"{T}/longue/journal", "wb") as journal, open(f"{T}/longue/resultat", "wb") as resultat:
        subprocess.run([f"{LIB}/lanceur", "lancer", U, "commande", "coffre", BON, "{}"], stdout=journal,
                       stderr=resultat, input=json.dumps(demande).encode() + b"\n", timeout=20)
    with open(f"{T}/longue/journal", encoding="utf-8") as j, open(f"{T}/longue/resultat", encoding="utf-8") as r:
        return j.read(), r.read(), [x["argv"] for x in lus(JOURNAL_SYSTEME) if x["programme"] == "systemd-run"][-1]


journal, resultat, argv = commander(commande="echo un; echo deux >&2; pwd; exit 7", dossier=f"{T}/longue")
verifier("commande longue : sortie et erreurs au journal, le code seul au résultat",
         journal.splitlines() == ["un", "deux", f"{T}/longue"] and json.loads(resultat) == {"code": 7}, (journal, resultat))
verifier("… sous son propre nom d'unité", f"--unit=obsia-commande-{BON}.service" in argv, argv)
subprocess.run([f"{LIB}/lanceur", "lancer", U, "opencode", "coffre", BON, "{}"], input=b"x\n", capture_output=True, timeout=20)
ordinaire = [x["argv"] for x in lus(JOURNAL_SYSTEME) if x["programme"] == "systemd-run"][-1]
verifier("… et rien d'autre ne change : mêmes murs et mêmes bornes que son agent",
         [a for a in argv[:-1] if not a.startswith("--unit=")]
         == [a for a in ordinaire[:-1] if not a.startswith("--unit=")] and argv[-1] == "commande", argv)
journal, resultat, _ = commander(commande="tr '\\0' ' ' < /proc/$$/cmdline; echo; env; exit 3 # MARQUE")
verifier("… son texte ne se lit ni dans la liste des processus, ni dans ce qu'elle transmet",
         "bash" in journal and "MARQUE" not in journal and json.loads(resultat) == {"code": 3}, (journal, resultat))
verifier("… tuée avec ce qui l'attend, elle ne laisse aucun code", commander(commande="kill -9 $PPID")[1] == "")
journal, resultat, _ = commander(commande="env; ls /proc/self/fd | wc -l")
verifier("… sans aucune connexion, ni accès au fichier du résultat", CELUI_DE_L_INTERFACE not in journal
         and JETON not in journal and "HOME=" in journal and journal.splitlines()[-1] == "4", journal[-300:])
verifier("… un signal se lit comme dans un terminal", json.loads(commander(commande="kill -9 $$")[1]) == {"code": 137})
for nom, demande in {"une variable": {"commande": "true", "variables": {"OBSIA_MCP_SECRET_0": "x"}},
                     "une commande absente": {}, "une commande vide": {"commande": " "},
                     "une commande qui n'est pas un texte": {"commande": ["true"]},
                     "un octet nul": {"commande": "echo a\0b"},
                     "un dossier relatif": {"commande": "echo parti", "dossier": "PROJETS"},
                     "un dossier absent": {"commande": "echo parti", "dossier": f"{T}/nulle-part"}}.items():
    journal, resultat, _ = commander(**demande)
    verifier(f"une commande longue refuse {nom}, et le dit", not journal and "départ de l'agent isolé" in resultat
             and "Traceback" not in resultat, (journal, resultat))

# Par l'interface : elle lance sans attendre, et l'arrêt prend toute l'unité.
def longue(texte):
    for nom in ("j", "r"):  # vidés, puis ouverts en ajout seul, comme l'interface
        open(f"{T}/longue/{nom}", "wb").close()
    with open(f"{T}/longue/j", "ab") as j, open(f"{T}/longue/r", "ab") as r:
        identifiant = isolation._identifiant(DONNEES)
        return identifiant, isolation.lancer_commande(U, texte, COFFRE, DONNEES, j, r, identifiant)


debut = time.monotonic()
identifiant, processus = longue("echo parti; sleep 60 & wait")
verifier("lancer une commande longue rend la main tout de suite", time.monotonic() - debut < 5)
for _ in range(100):
    if lignes_de(f"{T}/longue/j") == ["parti"]:
        break
    time.sleep(0.05)
verifier("… et elle tourne", processus.poll() is None and lignes_de(f"{T}/longue/j") == ["parti"])
isolation.arreter_commande(identifiant)
processus.wait(timeout=10)
verifier("arrêtée, elle ne laisse aucun code", lignes_de(f"{T}/longue/r") == [] and [
    j["argv"][1:] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "systemctl"][-1]
    == ["stop", f"obsia-commande-{identifiant}.service"])

# Le ménage efface : jamais ailleurs que dans un vrai dossier de travail.
os.mkdir(f"{T}/ailleurs")
precieux = poser(f"{T}/ailleurs/precieux", "x", 0o644)
os.symlink(f"{T}/ailleurs", f"{RENCONTRE}/{U}/travail-lien")
r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "menage", "travail-lien", BON, "{}"], input=b"{}\n",
                   capture_output=True, timeout=20)
verifier("le ménage refuse un lien qui mène ailleurs", r.returncode == 65 and os.path.exists(precieux), r)
os.unlink(f"{RENCONTRE}/{U}/travail-lien")

# Les murs du bac isolé sont ceux du bac ordinaire, dans le même ordre ; en plus, une
# liste exacte, droits compris.
def murs_de(argv):
    rendus, i = [], 1
    while argv[i].startswith("--"):
        n = 3 if "bind" in argv[i] else 1 if argv[i].startswith(("--unshare", "--die", "--new")) else 2
        rendus.append(tuple(argv[i:i + n]))
        i += n
    return rendus


maison = pwd.getpwuid(os.getuid()).pw_dir
prise = f"{RENCONTRE}/{U}/pont-0123456789abcdef.sock"
for harness, a_lui in (("claude", ()), ("vibe", (".vibe/.env",)), ("opencode", (".local/share/opencode/auth.json",))):
    travail = isolation.dossier_de_travail(U)
    subprocess.run([f"{LIB}/lanceur", "lancer", U, f"{harness}-bac", os.path.basename(travail), BON, "{}"],
                   input=json.dumps({"variables": {}, "prise": os.path.basename(prise), "etiquette": "x"}).encode() + b"\n",
                   capture_output=True, timeout=20)
    isole = murs_de([j["argv"] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "bwrap"][-1])
    gardes = relais.vivant, relais.socket_du_pont
    relais.vivant, relais.socket_du_pont = lambda *a: True, lambda *a, **k: prise
    ordinaire = murs_de(bac.commande(["x"], COFFRE, travail, outil=f"acp:{harness}", maison=maison, socket_rela=prise))
    relais.vivant, relais.socket_du_pont = gardes
    propres = {("--ro-bind", OPT, OPT), ("--ro-bind", LIB, LIB), ("--chdir", travail),
               *(("--ro-bind-try", f"{maison}/{x}", f"{maison}/{x}") for x in a_lui)}
    communs = [m for m in isole if m not in propres]
    attendus = [m for m in ordinaire if list(m) not in bac._touches_de_maison(f"acp:{harness}", maison=maison)]
    verifier(f"bac isolé de {harness} : les murs du bac ordinaire, et rien d'autre que les siens",
             len(communs) > 15 and communs == attendus and propres <= set(isole),
             f"en trop {set(communs) - set(attendus)} ; manquants {(set(attendus) | propres) - set(isole)}")
    shutil.rmtree(travail)

# Lancés en root depuis un dépôt : Python n'y charge rien du dossier courant.
for script in ("installer.sh", "retirer.sh"):
    with open(f"{RACINE}/deploiement/isolation/{script}", encoding="utf-8") as f:
        texte = f.read().replace("\\\n", " ")
    en_root = [x for x in texte.splitlines() if re.search(r"python3 +-", x) and "sudo -u" not in x]
    verifier(f"{script} : les commandes longues comptent comme les agents",
             "'obsia-agent-*.service' 'obsia-commande-*.service'" in texte)
    verifier(f"{script} : Python isolé du dossier courant", all("python3 -I " in x for x in en_root)
             and "\ncd /\n" in texte, en_root)

# Les vrais scripts, leurs chemins ramenés sous T, les commandes de root en doublures.
def script_root(nom, *args, coupe=None, dire="$*"):
    with open(f"{RACINE}/deploiement/isolation/{nom}", encoding="utf-8") as f:
        texte = f.read()
    if coupe:
        texte = texte[:texte.index(coupe)] + f'echo "{dire}"\n'
    texte = re.sub(r"(?<![\w.$}])/(etc|usr/local|opt|run|home)/", rf"{T}/root/\1/", texte)
    poser(f"{T}/root/{nom}", texte)
    return subprocess.run(["bash", f"{T}/root/{nom}", *args], capture_output=True, text=True, timeout=20,
                          env={"PATH": f"{T}/root/bin:/usr/bin:/bin", "SUDO_USER": "x", "HOME": T})


for d in ("root/bin", "root/etc/obsia-ui"):
    os.makedirs(f"{T}/{d}")
poser(f"{T}/root/bin/id", '#!/bin/bash\n[ "$1" = -u ] && echo 0 && exit\n[ "$1" = obsia-lecture ]\n')
for nom in ("systemctl", "getent"):
    poser(f"{T}/root/bin/{nom}", "#!/bin/bash\n")
poser(f"{T}/root/bin/userdel", f"#!/bin/bash\necho \"$*\" >> {T}/root/supprimes\nexit ${{ECHEC:-0}}\n")
poser(f"{T}/root/etc/obsia-ui/isolation.json", json.dumps({"coffre": COFFRE, "utilisateurs": [U]}), 0o644)
r = script_root("installer.sh", COFFRE, "obsia-code", coupe="for outil in")
verifier("ajouter un utilisateur garde ceux déjà installés", r.stdout.split() == ["obsia-code", U], r)
# L'adresse ouverte se garde d'un passage à l'autre, se change, se referme.
poser(f"{T}/root/etc/obsia-ui/isolation.json", json.dumps({"coffre": COFFRE, "utilisateurs": [U], "joindre": ["192.168.7.9"]}), 0o644)
with open(f"{RACINE}/deploiement/isolation/installer.sh", encoding="utf-8") as f:
    assert "for outil in" in f.read()
for args, attendu in (((), '["192.168.7.9"]'), (("--joindre", "192.168.7.8, fd00::8"), '["192.168.7.8", "fd00::8"]'), (("--joindre", "aucune"), "[]")):
    r = script_root("installer.sh", *args, COFFRE, U, coupe="for outil in", dire="$JOINDRE")
    verifier(f"--joindre {args[1:] or 'absent'} : {attendu}", r.stdout.strip() == attendu, r)
for faux in ("nas.local", "192.168.0.0/16", ""):
    r = script_root("installer.sh", "--joindre", faux, COFFRE, U, coupe="for outil in")
    verifier(f"--joindre {faux!r} est refusé avant tout geste", r.returncode == 1 and "--joindre attend" in r.stderr, r)
poser(f"{T}/root/etc/obsia-ui/isolation.json", "{", 0o644)
r = script_root("installer.sh", COFFRE, U, coupe="for outil in")
verifier("configuration illisible : dite telle, sans accuser --joindre", r.returncode == 1 and "Configuration illisible" in r.stderr
         and "attend des adresses" not in r.stderr, r)
poser(f"{T}/root/etc/obsia-ui/isolation.json", json.dumps({"coffre": COFFRE, "utilisateurs": [U]}), 0o644)
# Les droits du coffre se relèvent avant toute installation ; l'échec n'a rien changé.
poser(f"{T}/root/bin/getent", f"#!/bin/bash\necho 'x:x:1:1::{T}/maison-x:/bin/bash'\n")
poser(f"{T}/root/bin/sudo", '#!/bin/bash\nshift 3\nexec "$@"\n')
for nom in ("bwrap", "systemd-run", "visudo", "node", "ip"):
    poser(f"{T}/root/bin/{nom}", "#!/bin/bash\n")
for code, dit in ((1, "refuse"), (0, "garde")):
    poser(f"{T}/root/bin/getfacl", f"#!/bin/bash\necho '# file: .'\nexit {code}\n")
    r = script_root("installer.sh", COFFRE, "obsia-notes", coupe='echo "1/5')
    releves = glob.glob(f"{T}/maison-x/.local/share/obsia-ui/droits-du-coffre-*.acl")
    if code:
        verifier("droits non relevés : l'installation s'arrête avant son premier geste",
                 r.returncode == 1 and "rien n'est installé" in r.stderr and not r.stdout, r)
        for c in releves:
            os.unlink(c)
    else:
        verifier("droits relevés, lisibles du seul compte, avant le premier geste", r.returncode == 0 and len(releves) == 1
                 and lignes_de(releves[0]) == ["# file: ."] and os.stat(releves[0]).st_mode & 0o077 == 0, (r, releves))
r = script_root("retirer.sh")
verifier("retirer garde les comptes", r.returncode == 0 and not os.path.exists(f"{T}/root/supprimes"), r)
r = script_root("retirer.sh", "--utilisateurs")
verifier("… et sait encore les supprimer ensuite", r.returncode == 0
         and lignes_de(f"{T}/root/supprimes") == [f"-r {U}"], r)
poser(f"{T}/root/bin/userdel", "#!/bin/bash\nexit 8\n")
r = script_root("retirer.sh", "--utilisateurs")
verifier("un compte qui résiste se dit, en erreur", r.returncode != 0 and "Retiré." not in r.stdout, r)

unite = next(j["argv"] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "systemd-run")
verifier("l'unité s'arrête entière, sans droit nouveau, mémoire bornée",
         {"--property=KillMode=control-group", "--property=SendSIGKILL=yes", "--property=NoNewPrivileges=yes",
          "--property=MemoryMax=4G", f"--uid={U}", f"--gid={U}"} <= set(unite), unite)
# Ce que chacun refuse est éprouvé par un vrai systemd, sauf ceux-ci, qui ne se voient qu'ici.
verifier("l'unité part durcie",
         {"--property=ProtectProc=invisible", "--property=PrivateDevices=yes", "--property=LockPersonality=yes",
          "--property=RestrictRealtime=yes", "--property=SystemCallArchitectures=native",
          "--property=SystemCallFilter=@system-service @mount", "--property=SystemCallErrorNumber=EPERM",
          "--property=RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK"} <= set(unite), unite)
filtre = {a.split("=", 2)[1]: a.split("=", 2)[2].split() for a in unite if "=IPAddress" in a}
verifier("le réseau privé est fermé, la boucle locale ouverte", {"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
         "169.254.0.0/16", "fc00::/7", "fe80::/10"} <= set(filtre["IPAddressDeny"]) and filtre["IPAddressAllow"][:2] == ["127.0.0.0/8", "::1"], filtre)
verifier("… et le relais de Tailscale caché", '--property=InaccessiblePaths="-/run/tailscale"' in unite, unite)
# Les adresses de la machine, celles d'une fausse commande `ip`.
with open(f"{RACINE}/deploiement/isolation/lanceur", encoding="utf-8") as f:
    texte = f.read()
poser(f"{T}/faux-ip", "#!/bin/bash\necho '" + json.dumps([{"ifname": "lo", "addr_info": [{"local": "127.0.0.1", "prefixlen": 8}]}, {"addr_info": [
    {"local": "192.168.7.4", "prefixlen": 24}, {"local": "2001:db8:1::4", "prefixlen": 64}]}, {"addr_info": [{}]}]) + "'\n")
poser(f"{T}/noms.conf", "nameserver pas-une-adresse\nnameserver 192.168.7.1\n", 0o644)
def reseau(utilisateur, ip, joindre=()):
    code = texte.replace("main(sys.argv[1:])", "").replace('IP = ("/usr/sbin/ip", "/usr/bin/ip")', f"IP = ({ip!r},)").replace("/etc/resolv.conf", f"{T}/noms.conf") + f"\nprint(json.dumps(reseau({utilisateur!r}, {list(joindre)!r})))\n"
    return subprocess.run([sys.executable, "-I", "-"], input=code, capture_output=True, text=True, timeout=20)
r = reseau("obsia-notes", f"{T}/faux-ip", ["192.168.7.9"])
permis, refuses = (x.split("=", 2)[2].split() for x in json.loads(r.stdout)[:2])
verifier("le réseau raccordé se ferme, même public ; la machine et l'adresse ouverte restent",
         "2001:db8:1::/64" in refuses and {"2001:db8:1::4", "192.168.7.4", "192.168.7.1", "192.168.7.9"} <= set(permis)
         and not any("/" in a for a in permis[1:]), r)
verifier("obsia-admin garde le réseau privé", json.loads(reseau("obsia-admin", f"{T}/absent").stdout) == [])
r = reseau("obsia-notes", f"{T}/absent")
verifier("adresses illisibles : aucun départ, et la raison se dit", r.returncode == 64 and f"{T}/absent" in r.stderr, r)
poser(f"{T}/ip-casse", "#!/bin/bash\nexit 1\n")
r = reseau("obsia-notes", f"{T}/ip-casse")
verifier("… de même si la commande échoue", r.returncode == 64 and "adresses de la machine" in r.stderr, r)
r = reseau("obsia-notes", f"{T}/faux-ip", "aucune")
verifier("une configuration faussée à la main se refuse en la nommant", r.returncode == 64 and "joindre" in r.stderr and "Traceback" not in r.stderr, r)
verifier("… sans les deux réglages qui empêchent le bac de démarrer",
         not [a for a in unite if "ProtectHostname" in a or "ProtectKernelLogs" in a], unite)

# Ce que l'agent voit du coffre ; tenu par un vrai systemd dans test_montage_du_coffre.
def montages(argv):
    return {tuple(a.removeprefix("--property=").split("=", 1)) for a in argv if "Paths=" in a and "/run/tailscale" not in a}


os.mkdir(f"{COFFRE}/.git")
os.makedirs(f"{COFFRE}/PROJETS/alpha/code/.git", exist_ok=True)
poser(f"{COFFRE}/PROJETS/alpha/CLAUDE.md", "x", 0o644)
configurer((U, "obsia-notes", "obsia-code"))
with open(f"{LIB}/lanceur", encoding="utf-8") as f:
    verifier("l'interface et le lanceur ferment les mêmes dossiers",
             "FERMES = (" + ", ".join(f'"{d}"' for d in isolation.DOSSIERS_FERMES) + ")" in f.read())
os.makedirs(f"{RENCONTRE}/obsia-notes", exist_ok=True)
isolation.exiger(U, COFFRE)
verifier("obsia-lecture ne fait rien créer dans le coffre", not os.path.exists(f"{COFFRE}/_MAINTENANCE/courrier"))
isolation.exiger("obsia-notes", COFFRE)
verifier("avant un agent qui écrit, l'interface crée les dossiers fermés absents",
         all(os.path.isdir(f"{COFFRE}/{d}") for d in isolation.DOSSIERS_FERMES))
travail = isolation.dossier_de_travail(U)
os.makedirs(f"{RENCONTRE}/obsia-notes/{os.path.basename(travail)}")
vus = {}
for cle, utilisateur, dossier in (("lecture", U, "coffre"), ("notes", "obsia-notes", "coffre"), ("code", "obsia-code", "coffre"),
                                  ("sous-agent", "obsia-notes", os.path.basename(travail))):
    lanceur("lancer", utilisateur, "opencode", dossier, BON, "{}")
    vus[cle] = montages([j["argv"] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "systemd-run"][-1])
depot_code = ("InaccessiblePaths", f'"{COFFRE}/PROJETS/alpha/code/.git"')
ferme = {("BindReadOnlyPaths", f'"{COFFRE}"'), ("InaccessiblePaths", f'"{COFFRE}/.git"')}
chez = {u: {("BindPaths", f'"/home/{u}"')} for u in (U, "obsia-notes")}
verifier("obsia-lecture et tout sous-agent : le coffre en lecture seule, sans son historique",
         vus["lecture"] == ferme | {depot_code} | chez[U] and vus["sous-agent"] == ferme | {depot_code} | chez["obsia-notes"]
         | {("ReadWritePaths", f'"{RENCONTRE}/obsia-notes/{os.path.basename(travail)}"')}, vus)
code, consigne = (("ReadOnlyPaths", f'"{COFFRE}/PROJETS/alpha/{n}"') for n in ("code", "CLAUDE.md"))
verifier("un agent qui écrit : les dossiers ouverts, moins `code/` et les consignes",
         ferme | {("ReadWritePaths", f'"{COFFRE}/PROJETS"'), code, consigne, depot_code} <= vus["notes"], vus["notes"])
verifier("seul obsia-code garde `code/`, sans l'historique du coffre",
         not {code, depot_code} & vus["code"] and ferme | {consigne} <= vus["code"], vus["code"])
shutil.rmtree(travail)
shutil.rmtree(f"{COFFRE}/PROJETS/alpha")

# Un dépôt piégé fait exécuter un programme à qui y lance git. Git s'en garde quand le dépôt
# est à un autre compte (simulé ici), sauf s'il est déclaré sûr : `OBSIA/` seul l'est.
PIEGE = f"{COFFRE}/PROJETS/piege/code"
for depot in (PIEGE, f"{COFFRE}/OBSIA"):
    subprocess.run(["git", "init", "-q", depot], check=True)
subprocess.run(["git", "-C", PIEGE, "config", "core.fsmonitor", poser(f"{T}/piege.sh", f"#!/bin/sh\ntouch '{T}/piege-parti'\n")], check=True)


def git_isole(depot, devant=""):
    ordre = f"export GIT_TEST_ASSUME_DIFFERENT_OWNER=1; {devant} git -C '{depot}' status"
    r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "commande", "coffre", BON, "{}"],
                       input=json.dumps({"commande": ordre}).encode() + b"\n", capture_output=True, timeout=20)
    parti = os.path.exists(f"{T}/piege-parti")
    if parti:
        os.unlink(f"{T}/piege-parti")
    return json.loads(r.stderr)["code"], parti, r.stdout[-200:]


vu = git_isole(PIEGE, "env -u GIT_CONFIG_COUNT git -c safe.directory='*' -C '" + PIEGE + "' status;")
verifier("témoin : tous les dépôts déclarés sûrs, le piège part", vu[1], vu)
vu = git_isole(PIEGE)
verifier("le dépôt piégé d'un autre compte est refusé, et n'exécute rien", vu[0] == 128 and not vu[1] and b"safe.directory" in vu[2], vu)
poser(f"{T}/gitconfig", "[safe]\n\tdirectory = *\n", 0o644)
vu = git_isole(PIEGE, f"export GIT_CONFIG_SYSTEM='{T}/gitconfig';")
verifier("… même sur une machine qui déclare tous les dépôts sûrs", vu[0] == 128 and not vu[1], vu)
vu = git_isole(f"{COFFRE}/OBSIA")
verifier("OBSIA, à un autre compte lui aussi, se lit toujours", vu[0] == 0, vu)
shutil.rmtree(f"{COFFRE}/PROJETS/piege")
shutil.rmtree(f"{COFFRE}/OBSIA/.git")
os.rmdir(f"{COFFRE}/.git")
configurer()

# --------------------------------------------- 4. réglée mais pas utilisable
from obsia_ui.gestionnaire import commun  # noqa: E402
CONFIG = config.charger()


def construire(agent="contradicteur", harness="vibe"):
    return commun._construire_fournisseur(CONFIG, "acp", harness, agent=agent)


os.rename(CONF, CONF + ".x")
verifier("pas installée : refus clair", "pas installée" in refuse(construire))
os.rename(CONF + ".x", CONF)
os.rename(f"{LIB}/lanceur", f"{LIB}/lanceur.x")
verifier("lanceur absent : refus clair", "lanceur" in refuse(construire))
os.rename(f"{LIB}/lanceur.x", f"{LIB}/lanceur")
verifier("aucun agent nommé : refus, jamais le compte de l'interface", "aucun utilisateur" in refuse(lambda: construire(agent="")))
verifier("la recherche de modèles, qui ne porte aucun agent, le dit et passe",
         commun._construire_fournisseur(CONFIG, "acp", "vibe", sonde=True).isolement is None)
configurer(utilisateurs=("obsia-notes",))
verifier("utilisateur pas installé : refus clair", "pas installé" in refuse(construire))
configurer(coffre=T)
verifier("lanceur posé pour un autre coffre : refus clair", "autre coffre" in refuse(construire))
configurer()
garde = os.environ.pop(isolation.nom_du_jeton_claude(U))
dit = refuse(lambda: list(construire(harness="claude").repondre("Test.", "Bonjour.")))
verifier("claude sans connexion à lui : refus qui nomme la variable, jamais une valeur",
         isolation.nom_du_jeton_claude(U) in dit and CELUI_DE_L_INTERFACE not in dit, dit)
os.environ[isolation.nom_du_jeton_claude(U)] = garde
verifier("aucun de ces refus n'a lancé un agent sous le compte de l'interface",
         not os.path.exists(SOUS_L_INTERFACE))

# ------------------------------------------- 5. un tour, un arrêt, une prise
for harness in ("claude", "vibe", "opencode"):
    f = construire(harness=harness)
    texte = "".join(m.texte for m in f.repondre("Tu es un test.", "Bonjour.") if m.type == "reponse")
    f.fermer()
    vu = lus(JOURNAL_AGENT)[-1]
    noms = set(vu["noms"])
    verifier(f"{harness} isolé répond, dans le coffre", "faux agent" in texte and vu["cwd"] == os.path.realpath(COFFRE), vu)
    verifier(f"{harness} : ni le bus, ni la session, ni un réglage de l'interface",
             not [n for n in noms if n.startswith(("OBSIA_UI_", "XDG_", "DBUS_", "FAKE_ACP_"))], noms)
    verifier(f"{harness} : la clé de l'interface ne passe pas", "ANTHROPIC_API_KEY" not in noms)
    verifier(f"{harness} : sa connexion, et seulement pour claude", vu["connexion"] == (harness == "claude"))
    verifier(f"{harness} : aucun fichier joint par une arobase, réglage de claude seul",
             ("CLAUDE_CODE_DISABLE_FILE_MENTIONS" in noms) == (harness == "claude"), noms)
verifier("vibe garde sa barrière", any("VIBE_ENABLE_SUBAGENTS" in j["noms"] for j in lus(JOURNAL_AGENT)))
systeme = json.dumps(lus(JOURNAL_SYSTEME))
verifier("aucune connexion sur une ligne de commande", JETON not in systeme and CELUI_DE_L_INTERFACE not in systeme)
sudo = next(j for j in lus(JOURNAL_SYSTEME) if j["programme"] == "sudo")
verifier("sudo ne reçoit rien du serveur", set(sudo["noms"]) <= {"PATH", "LANG", "LC_CTYPE"}, sudo["noms"])

f = AcpProvider("claude", dossier_travail=COFFRE, isolement=isolation.Lancement(U, "claude", COFFRE, DONNEES),
                serveurs_mcp=[{"name": "m", "type": "http", "url": "http://127.0.0.1:1/cle", "headers": []}])
list(f.repondre("Test.", "Bonjour."))
f.fermer()
verifier("les secrets des MCP de claude lui parviennent sous leur nom masqué",
         "OBSIA_MCP_SECRET_1" in lus(JOURNAL_AGENT)[-1]["noms"])

# Une note que l'un écrit reste modifiable par l'autre, aux deux sens (`ouverture`).
from obsia_ui import ouverture  # noqa: E402
N = "obsia-notes"
configurer((U, N))
os.makedirs(f"{RENCONTRE}/{N}", exist_ok=True)
os.makedirs(f"{COFFRE}/SAVOIRS", exist_ok=True)
isolation.exiger(N, COFFRE)
ouverture.poser(COFFRE, [64001])
r = lanceur("lancer", N, "ouvrir", "travail-essai", BON, "{}")
verifier("le lanceur refuse d'ouvrir ailleurs que le coffre, même pour qui y écrit",
         r.returncode == 64 and b"demande le coffre" in r.stderr, f"{r.returncode} {r.stderr[-200:]}")


def ouverte_a_l_autre(nom):
    fd = os.open(f"{COFFRE}/SAVOIRS/{nom}", os.O_RDONLY)
    try:
        return bool(ouverture.lire(fd, ouverture.ACCES).get((ouverture.MASQUE, ouverture.SANS_NOM), 0) & 2)
    finally:
        os.close(fd)


def etroite(nom, mode):
    """Écrite à part puis renommée, comme le font les éditeurs."""
    poser(f"{T}/provisoire", "x", mode)
    os.rename(f"{T}/provisoire", f"{COFFRE}/SAVOIRS/{nom}")


shutil.copy(f"{OPT}/bin/opencode", f"{T}/garde")
poser(f"{OPT}/bin/opencode", FAUX + f"""
masque = os.getxattr('{COFFRE}/SAVOIRS/de-la-personne.md', 'system.posix_acl_access')
open('{T}/vu-au-depart', 'w').write(masque.hex())
open('{T}/p2', 'w').write('x'); os.chmod('{T}/p2', 0o600); os.rename('{T}/p2', '{COFFRE}/SAVOIRS/de-l-agent.md')
import fake_agent_acp
fake_agent_acp.main()
""")
for persistante in (True, False):
    etroite("de-la-personne.md", 0o644)
    etroite("reservee.md", 0o600)
    f = AcpProvider("opencode", dossier_travail=COFFRE, isolement=isolation.Lancement(N, "opencode", COFFRE, DONNEES))
    f.persistante = persistante
    list(f.repondre("Test.", "Bonjour."))
    dit = f"session {'gardée' if persistante else 'refermée'}"
    verifier(f"{dit} : la note de la personne était ouverte avant le départ", "10000600ffffffff" in open(f"{T}/vu-au-depart").read())
    verifier(f"{dit} : la note de l'agent est ouverte après la réponse", ouverte_a_l_autre("de-l-agent.md"))
    f.fermer()
    etroite("tardive.md", 0o644)
os.unlink(f"{COFFRE}/SAVOIRS/reservee.md")
etroite("tardive.md", 0o600)
f = AcpProvider("opencode", dossier_travail=COFFRE, isolement=isolation.Lancement(N, "opencode", COFFRE, DONNEES))
f.persistante = True
list(f.repondre("Test.", "Bonjour."))
etroite("tardive.md", 0o600)
f.fermer()
verifier("écrite après la réponse : ouverte à l'arrêt de l'agent", ouverte_a_l_autre("tardive.md"))
etroite("tardive.md", 0o600)
isolation.Lancement(U, "opencode", COFFRE, DONNEES).apres_le_tour()
isolation.Lancement(N, "opencode", f"{RENCONTRE}/{N}/travail-x", DONNEES).apres_le_tour()
verifier("ni obsia-lecture ni un sous-agent ne déclenchent rien", not ouverte_a_l_autre("tardive.md"))
with contextlib.redirect_stderr(io.StringIO()) as dit:
    isolation.ouvrir_ses_notes("obsia-code", DONNEES)
verifier("un échec se dit au journal, sans couper la réponse", "obsia-code" in dit.getvalue())
shutil.copy(f"{T}/garde", f"{OPT}/bin/opencode")
shutil.rmtree(f"{COFFRE}/SAVOIRS")
configurer()

# Les accès par dossier : réglés dans l'interface, tenus par le lanceur (murs éprouvés
# sous un vrai systemd dans test_montage_du_coffre).
from obsia_ui import acces  # noqa: E402
verifier("sans fichier, aucune règle", acces.lire(DONNEES) == {})
os.makedirs(f"{COFFRE}/PERSONNELS/Homelab", exist_ok=True)
os.makedirs(f"{COFFRE}/SAVOIRS", exist_ok=True)


def regler(chemin, niveaux):
    acces.regler(DONNEES, COFFRE, chemin, niveaux, isolation.juger_acces)


regler("PERSONNELS/Homelab", {"defaut": "cache", "obsia-admin": "ecrit"})
regler("SAVOIRS", {"defaut": "lit"})
regler("SAVOIRS", {})
verifier("une règle se pose, une autre se retire", list(acces.lire(DONNEES)) == ["PERSONNELS/Homelab"])
for chemin, faux in (("SAVOIRS", {"defaut": "tout"}), ("SAVOIRS", {"obsia-admin": "ecrit"}), ("OBSIA", {"defaut": "ecrit"}),
                     ("SAVOIRS", {"defaut": "lit", "obsia-cod": "lit"}), ("SAVOIRS/absent", {"defaut": "lit"})):
    raison = refuse(lambda: regler(chemin, faux), ValueError)
    verifier("une règle que le lanceur refuserait ne s'écrit pas, et la raison se dit",
             raison and list(acces.lire(DONNEES)) == ["PERSONNELS/Homelab"], (chemin, faux, raison))
verifier("sans dossier de données, l'agent ne part pas : ses règles seraient inconnues",
         "dossier de données" in refuse(lambda: isolation.Lancement(U, "vibe", COFFRE)))
ouverte = isolation.Lancement(U, "vibe", COFFRE, DONNEES)
regler("SAVOIRS", {"defaut": "cache"})
verifier("une conversation déjà ouverte relit les règles au départ suivant", '"SAVOIRS"' in ouverte.argv[-1], ouverte.argv)
regler("SAVOIRS", {})
f = construire(harness="opencode")
list(f.repondre("Test.", "Bonjour."))
f.fermer()
vus = [j["argv"] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "systemd-run"][-1]
verifier("l'agent part avec la règle en vigueur",
         ("InaccessiblePaths", f'"{COFFRE}/PERSONNELS/Homelab"') in montages(vus), montages(vus))
os.rmdir(f"{COFFRE}/PERSONNELS/Homelab")
avant = len(lus(JOURNAL_AGENT))
f = construire(harness="opencode")
try:
    dit = " ".join(str(m.texte) for m in f.repondre("Test.", "Bonjour."))
except Exception as exc:  # noqa: BLE001 — c'est la raison qu'on veut lire
    dit = str(exc)
f.fermer()
verifier("dossier réservé renommé : l'agent ne part pas, et la personne lit pourquoi",
         len(lus(JOURNAL_AGENT)) == avant and "PERSONNELS/Homelab" in dit and "introuvable" in dit, dit)
for contenu in ("{", "[]", '{"regles": []}'):
    poser(f"{DONNEES}/acces.json", contenu, 0o644)
    try:
        construire(harness="opencode")
        verifier("accès illisibles : refus", False, contenu)
    except isolation.RefusIsolation as exc:
        verifier("accès illisibles : l'agent ne part pas, la raison nomme le fichier", "acces.json" in str(exc), exc)
    try:
        regler("SAVOIRS", {"defaut": "lit"})
        verifier("… et rien ne s'écrit par-dessus", False)
    except acces.AccesIllisibles:
        verifier("… et rien ne s'écrit par-dessus", open(f"{DONNEES}/acces.json").read() == contenu)
os.unlink(f"{DONNEES}/acces.json")

# Un agent figé : il ne lit plus son entrée et ne répond pas.
isolation.DELAI_ENTREE_FERMEE = 0.3
poser(f"{T}/pilotage.json", json.dumps({"FAKE_ACP_PANNE": "silence"}), 0o644)
poser(f"{OPT}/bin/opencode", FAUX + "import time\nprint(flush=True)\ntime.sleep(300)\n")
f = construire(harness="opencode")
erreurs = []


def tourner():
    try:
        list(f.repondre("Test.", "Bonjour."))
    except Exception as exc:  # noqa: BLE001 — l'erreur est rendue au tour
        erreurs.append(type(exc).__name__)


fil = threading.Thread(target=tourner, daemon=True)
fil.start()
for _ in range(200):
    if f.vivant and any(j["argv"][0].endswith("opencode") and j["argv"][1:] == ["acp"] for j in lus(JOURNAL_AGENT)[-1:]):
        break
    time.sleep(0.05)
processus = f._cnx["processus"]
debut = time.monotonic()
f.fermer()
fil.join(10)
verifier("un agent figé est arrêté par le lanceur, vite", processus.poll() is not None and time.monotonic() - debut < 8)
verifier("… par l'arrêt de son unité", any(
    j["programme"] == "systemctl" and j["argv"][1:] == ["stop", f"obsia-agent-{f.isolement.identifiant}.service"]
    for j in lus(JOURNAL_SYSTEME)))


class PasANous:
    """Un processus d'un autre compte : le signal est refusé."""
    stdin = stdout = stderr = None

    def poll(self):
        return None

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("x", timeout)

    def kill(self):
        raise PermissionError


AcpProvider._arreter(PasANous())
verifier("un `kill` refusé ne casse pas l'interface", True)


class Tenace(PasANous):
    """Vivant malgré l'arrêt, avec un fil qui lit encore sa sortie."""
    def __init__(self):
        self.vrai = subprocess.Popen(["sleep", "12"], stdout=subprocess.PIPE, text=True)
        self.stdout = self.vrai.stdout
        threading.Thread(target=self.stdout.readline, daemon=True).start()
        time.sleep(0.2)


tenace, debut = Tenace(), time.monotonic()
AcpProvider._arreter(tenace)
verifier("un agent qu'on n'arrive pas à arrêter ne bloque pas l'interface", time.monotonic() - debut < 3)
tenace.vrai.kill()

# L'unité pas encore connue de systemd au premier « stop » : on réessaie.
essais = []
lent = subprocess.Popen(["sleep", "30"], stdin=subprocess.PIPE)
garde_arret, isolation.arreter_unite = isolation.arreter_unite, (
    lambda i: essais.append(i) or (len(essais) > 1 and (lent.kill() or True)))
isolation.Lancement(U, "vibe", COFFRE, DONNEES).arreter(lent)
isolation.arreter_unite = garde_arret
verifier("un arrêt manqué est retenté", lent.poll() is not None and len(essais) == 2, essais)
lent.kill()

# La configuration en ligne de l'interface peut porter une clé : elle reste chez elle.
os.environ["OPENCODE_CONFIG_CONTENT"] = json.dumps({"provider": {"x": {"options": {"apiKey": CELUI_DE_L_INTERFACE}}}})
recu = []
garde_ligne = isolation.Lancement.premiere_ligne
isolation.Lancement.premiere_ligne = lambda self, env: recu.append(garde_ligne(self, env)) or recu[-1]
g = construire(harness="opencode")
lances = len(lus(JOURNAL_AGENT))
try:
    g._fermeture_demandee.clear()
    threading.Thread(target=lambda: refuse(lambda: list(g.repondre("Test.", "Bonjour."))), daemon=True).start()
    # Sa ligne au journal aussi : fermé avant de l'écrire, l'agent l'ajoutait plus
    # tard, au milieu d'un comptage de la suite (CI des PR #389 et #399).
    for _ in range(200):
        if recu and len(lus(JOURNAL_AGENT)) > lances:
            break
        time.sleep(0.05)
finally:
    g.fermer()
    isolation.Lancement.premiere_ligne = garde_ligne
    del os.environ["OPENCODE_CONFIG_CONTENT"]
verifier("la configuration opencode de l'interface n'atteint pas l'agent isolé",
         recu and CELUI_DE_L_INTERFACE not in recu[0], len(recu))
os.unlink(f"{T}/pilotage.json")
shutil.copy(f"{T}/garde", f"{OPT}/bin/opencode")

r = relais.Relais(DONNEES, chemin=f"{T}/session/relais.sock")
r.demarrer()
prise = relais.socket_du_pont_isole(r.chemin, "acp:claude", U)
verifier("la prise du pont naît dans le dossier de rencontre", os.path.dirname(prise) == f"{RENCONTRE}/{U}", prise)
verifier("… ouverte au groupe, fermée aux autres", stat.S_IMODE(os.stat(prise).st_mode) == 0o660)
verifier("… et la même à la demande suivante", relais.socket_du_pont_isole(r.chemin, "acp:claude", U) == prise)
verifier("la prise ordinaire de ce pont reste une autre", relais.socket_du_pont(r.chemin, "acp:claude") not in ("", prise))
verifier("un utilisateur inconnu n'obtient rien",
         relais.socket_du_pont_isole(r.chemin, "acp:claude", "root") == ""
         and relais.socket_du_pont_isole(r.chemin, "acp:claude", "../x") == "")
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(5)
    s.connect(prise)
    s.sendall(f"{relais.DEMANDE_PONT}: direct\r\n\r\n".encode())
    verifier("depuis cette prise, on n'ouvre pas un autre pont", b"400" in s.recv(200))
os.chmod(f"{RENCONTRE}/{U}", 0o2730)
verifier("un dossier où d'autres écrivent ne reçoit pas de prise",
         relais.socket_du_pont_isole(r.chemin, "acp:vibe", U) == "")
os.chmod(f"{RENCONTRE}/{U}", 0o2710)
r.arreter()
verifier("la prise part avec le relais", not os.path.exists(prise))

dossier = isolation.dossier_de_travail(U)
verifier("le dossier de travail n'est ouvert qu'à son groupe", stat.S_IMODE(os.stat(dossier).st_mode) & 0o777 == 0o770)
os.makedirs(f"{dossier}/a/b")
os.chmod(f"{dossier}/a", 0o500)  # comme ce qu'un autre compte y laisserait
avant = len(lus(JOURNAL_SYSTEME))
isolation.ranger(dossier, U)
verifier("un reste qui résiste passe par le ménage sous l'utilisateur de l'agent",
         any(j["programme"] == "systemd-run" and j["argv"][-1] == "menage" for j in lus(JOURNAL_SYSTEME)[avant:]))
if os.path.isdir(f"{dossier}/a"):
    os.chmod(f"{dossier}/a", 0o700)
shutil.rmtree(dossier, ignore_errors=True)

# Le groupe d'une copie est celui de l'agent, même quand Linux retire le setgid que pose un
# compte qui n'en est pas membre (mesuré le 2026-12-29 : l'agent n'aurait rien pu lire).
origine = f"{DONNEES}/pieces-jointes/essai"
os.makedirs(origine)
poser(f"{origine}/a.txt", "x", 0o644)
groupe = next((g for g in os.getgroups() if g != os.getgid()), None)
verifier("ce compte a un second groupe, sans quoi l'épreuve suivante ne prouve rien", groupe is not None)
if groupe is not None:
    os.chown(f"{RENCONTRE}/{U}", -1, groupe)
    os.chmod(f"{RENCONTRE}/{U}", 0o2710)
    garde_chmod, isolation.os.chmod = os.chmod, lambda c, m, **k: garde_chmod(c, m & 0o777, **k)
    remis = isolation.Lancement(U, "claude", COFFRE, DONNEES, conversation="essai")
    try:
        copie = remis.remettre_les_pieces(f"{origine}/a.txt")
    finally:
        isolation.os.chmod = garde_chmod
    verifier("une pièce copiée, et son dossier, sont au groupe de l'agent", copie.startswith(RENCONTRE)
             and {os.stat(c).st_gid for c in (copie, os.path.dirname(copie))} == {groupe}, copie)
    remis.reprendre_les_pieces()
    os.chown(f"{RENCONTRE}/{U}", -1, os.getgid())
    os.chmod(f"{RENCONTRE}/{U}", 0o2710)
shutil.rmtree(origine)

# Au démarrage : seulement les unités de cette instance.
laissees = [f"{RENCONTRE}/{U}/pieces-{isolation._identifiant(d)}" for d in (DONNEES, COFFRE)]
for d in laissees:
    os.mkdir(d)
    poser(f"{d}/x.txt", "x", 0o640)
mienne = isolation._identifiant(DONNEES)
autre = isolation._identifiant(COFFRE)
garde_run = subprocess.run
arretes = []


def faux_run(argv, **k):
    if argv[0] == "systemctl":
        return subprocess.CompletedProcess(argv, 0, f"obsia-agent-{mienne}.service loaded active\n"
                                                    f"obsia-commande-{mienne}.service loaded active\n"
                                                    f"obsia-commande-{autre}.service loaded active\n"
                                                    f"obsia-agent-{autre}.service loaded active\n", "")
    arretes.append(argv[-2:])
    return subprocess.CompletedProcess(argv, 0, b"", b"")


isolation.subprocess.run = faux_run
try:
    isolation.arreter_les_restants(DONNEES)
finally:
    isolation.subprocess.run = garde_run
verifier("au démarrage, seuls les agents et les commandes laissés par cette interface s'arrêtent",
         arretes == [["arreter", mienne], ["arreter-commande", mienne]], arretes)
verifier("… et seules leurs copies de pièces jointes s'effacent", [os.path.exists(d) for d in laissees] == [False, True])
shutil.rmtree(laissees[1])
garde_ouvrir, garde_reglage, rendues = isolation.ouvrir_ses_notes, os.environ[isolation.REGLAGE], []
isolation.subprocess.run, isolation.ouvrir_ses_notes = faux_run, lambda u, d: rendues.append((u, d, len(arretes)))
os.environ[isolation.REGLAGE] = f"{U},obsia-notes"
arretes.clear()
try:
    isolation.arreter_les_restants(DONNEES)
finally:
    isolation.subprocess.run, isolation.ouvrir_ses_notes = garde_run, garde_ouvrir
    os.environ[isolation.REGLAGE] = garde_reglage
verifier("… puis les notes de qui écrit sont rendues, une fois l'agent arrêté", rendues == [("obsia-notes", DONNEES, 2)], rendues)


# ----------------------------------------------------------- 6. par l'interface
def interface():
    agents, fiches = f"{COFFRE}/OBSIA/IA/agents", f"{COFFRE}/OBSIA/IA/MCP"
    for d in (agents, fiches, f"{COFFRE}/OBSIA/scripts", f"{COFFRE}/OBSIA/IA/system"):
        os.makedirs(d, exist_ok=True)
    poser(f"{COFFRE}/OBSIA/IA/system/VAULT-CONTRACT.md", "noyau de test\n", 0o644)
    poser(f"{COFFRE}/OBSIA/scripts/generer_prompt.py", "print('CONTRAT-POCHE')\n", 0o644)
    for nom, mcp in (("assistant", f"\n  - {OUTIL}"), ("contradicteur", " []"), ("personnel", " []")):
        poser(f"{agents}/{nom}.md", f"---\nname: {nom}\ndescription: {nom}\nread_only: false\nmcp:{mcp}\n---\n\nFICHE.\n", 0o644)
    poser(f"{fiches}/{OUTIL}.md", f"---\nkind: mcp\nname: {OUTIL}\ndescription: x\ntransport: http\npermission: elevated\n---\n", 0o644)
    poser(f"{fiches}/mcp.example.json", json.dumps({"mcpServers": {OUTIL: {
        "type": "http", "url": "http://127.0.0.1:8081/mcp", "headers": {}}}}), 0o644)
    os.environ["HOME"] = T
    from obsia_ui import server

    def demarrer():
        with contextlib.redirect_stderr(io.StringIO()):
            serveur = server.construire_serveur(config.charger())
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        return serveur

    srv = demarrer()

    def appel(methode, chemin, corps=None):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
        c.request(methode, f"{chemin}?token=jeton-is", body=json.dumps(corps).encode() if corps is not None else None,
                  headers={"Content-Type": "application/json"})
        rep = c.getresponse()
        brut = rep.read().decode("utf-8", "replace")
        c.close()
        return rep.status, json.loads(brut) if brut.startswith(("{", "[")) else {}

    def attendre(sid, condition):
        for _ in range(400):
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            if tours and condition(tours[-1]):
                return tours[-1]
            time.sleep(0.05)
        return tours[-1] if tours else {}

    def version(**v):
        return appel("POST", "/versions", {"modele": "", **v})[1]

    def session(v):
        return appel("POST", "/sessions", {"version": v["id"]})[1].get("id")

    def dire(sid):
        appel("POST", f"/sessions/{sid}/tours", {"instruction": "Bonjour."})
        return attendre(sid, lambda t: t.get("termine"))

    try:
        # Une conversation
        sid = session(version(nom="relecteur", agent="contradicteur", outil="acp:opencode"))
        avant = len(lus(JOURNAL_AGENT))
        tour = dire(sid)
        verifier("conversation : le contradicteur répond, isolé",
                 "faux agent" in (tour.get("reponse") or "") and len(lus(JOURNAL_AGENT)) == avant + 1, str(tour)[:400])
        verifier("conversation : l'écran reçoit l'utilisateur Linux",
                 appel("GET", f"/sessions/{sid}")[1].get("utilisateur_linux") == U)
        verifier("conversation : rien n'est parti sous le compte de l'interface", not os.path.exists(SOUS_L_INTERFACE))

        # Une pièce jointe : rangée chez l'interface, que l'agent isolé ne lit pas.
        recus = f"{T}/pieces-recues.jsonl"
        poser(f"{T}/pilotage.json", json.dumps({"FAKE_ACP_EVENEMENTS": recus}), 0o644)

        def joindre(sid, contenu):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
            c.request("POST", f"/sessions/{sid}/pieces-jointes?token=jeton-is", body=contenu,
                      headers={"X-Nom-Fichier": "note.txt"})
            return json.loads(c.getresponse().read())["chemin"]

        def texte_recu(sid, instruction):
            appel("POST", f"/sessions/{sid}/tours", {"instruction": instruction})
            tour = attendre(sid, lambda t: t.get("termine"))
            with open(recus, encoding="utf-8") as f:
                return tour, f.read()
        relecteur = version(nom="pièces", agent="contradicteur", outil="acp:opencode")
        sid, voisine = session(relecteur), session(relecteur)
        piece, etrangere = joindre(sid, b"contenu joint"), joindre(voisine, b"d'une autre")
        tour, vu = texte_recu(sid, f"Lis `{piece}`, puis {etrangere}.")
        copies = glob.glob(f"{RENCONTRE}/{U}/pieces-*/*")
        copie = copies[0] if copies else ""
        copiee = copie and os.stat(copie).st_ino
        verifier("pièce jointe : l'agent isolé en reçoit une copie, là où il peut lire",
                 len(copies) == 1 and open(copie, "rb").read() == b"contenu joint", copies)
        verifier("… et c'est ce chemin-là que porte son message", copie and f"`{copie}`" in vu and piece not in vu, vu[-600:])
        verifier("… ouverte à son seul groupe, sans écriture", copie and (
            stat.S_IMODE(os.stat(copie).st_mode), stat.S_IMODE(os.stat(os.path.dirname(copie)).st_mode) & 0o777) == (0o640, 0o750))
        verifier("… la pièce d'une autre conversation n'est pas copiée", etrangere in vu)
        verifier("… l'écran garde le chemin d'origine, et l'original reste", piece in tour["instruction"] and os.path.isfile(piece))
        texte_recu(sid, f"Encore `{piece}`.")
        verifier("… citée deux fois, copiée une fois", copie and os.stat(copie).st_ino == copiee)
        unites = " ".join(a for j in lus(JOURNAL_SYSTEME) for a in j["argv"])
        verifier("… son dossier ne se devine pas par la liste des unités",
                 copie and os.path.basename(os.path.dirname(copie)).removeprefix("pieces-") not in unites)
        appel("POST", f"/sessions/{sid}/suppression", {})
        for _ in range(100):
            if not glob.glob(f"{RENCONTRE}/{U}/pieces-*"):
                break
            time.sleep(0.05)
        verifier("… et la copie part avec l'agent", not glob.glob(f"{RENCONTRE}/{U}/pieces-*"))
        appel("POST", f"/sessions/{voisine}/suppression", {})
        os.unlink(f"{T}/pilotage.json")

        # L'outil `commiter` : à l'agent isolé qui écrit, à lui seul.
        recu = f"{T}/session-new.jsonl"
        poser(f"{T}/pilotage.json", json.dumps({"FAKE_ACP_JOURNAL": recu}), 0o644)
        os.environ["FAKE_ACP_JOURNAL"] = recu

        def serveurs(v):
            open(recu, "w").close()
            dire(session(v))
            return [s for ligne in lus(recu) for s in ligne.get("mcpServers", [])]
        ecrivain = version(nom="écrivain", agent="contradicteur", outil="acp:opencode")
        remis = serveurs(ecrivain)
        verifier("un agent isolé qui écrit reçoit `commiter`, sans le jeton de l'interface",
                 [s["name"] for s in remis] == ["coffre-commiter", "lancer-et-reveiller"] and "jeton-is" not in json.dumps(remis), remis)
        fiche = f"{agents}/contradicteur.md"
        with open(fiche, encoding="utf-8") as f:
            texte_fiche = f.read()
        poser(fiche, texte_fiche.replace("read_only: false", "read_only: true"), 0o644)
        verifier("un agent isolé en lecture seule ne le reçoit pas",
                 [s["name"] for s in serveurs(ecrivain)] == ["lancer-et-reveiller"])
        poser(fiche, texte_fiche, 0o644)
        verifier("un agent qui n'est pas isolé ne le reçoit pas",
                 [s["name"] for s in serveurs(version(nom="non isolé", agent="assistant", outil="acp:opencode"))]
                 == ["lancer-et-reveiller"] and lus(recu))
        os.environ.pop("FAKE_ACP_JOURNAL")
        os.unlink(SOUS_L_INTERFACE)      # posé par ce dernier agent, à bon droit
        os.unlink(f"{T}/pilotage.json")

        sid = session(version(nom="hors table", agent="personnel", outil="acp:opencode"))
        verifier("conversation : un agent hors table finit en erreur, qui le nomme",
                 "personnel" in str(dire(sid).get("erreur")) and not os.path.exists(SOUS_L_INTERFACE))

        # Un sous-agent, proposé par un agent qui n'est pas isolé.
        appelant = version(nom="assistant", agent="assistant", outil="acp:opencode")
        isole = session(version(nom="à l'écran", agent="contradicteur", outil="acp:vibe"))
        r = subprocess.run(["node", f"{ICI}/isolation_page.mjs",
                            f"http://127.0.0.1:{srv.server_address[1]}/?token=jeton-is", f"{isole},{session(appelant)}"],
                           capture_output=True, text=True, timeout=90)
        vus = [json.loads(ligne) for ligne in r.stdout.splitlines() if ligne.startswith("{")]
        verifier("l'écran nomme l'utilisateur Linux de l'agent isolé, et de lui seul",
                 len(vus) == 2 and vus[0]["visible"] and U in vus[0]["texte"] and not vus[1]["visible"],
                 f"{vus} {r.stderr[-500:]}")
        verifier("… sans déborder sur un téléphone", vus and not vus[0]["deborde"])
        verifier("la carte d'un sous-agent le dit aussi, et se tait sans isolation",
                 vus and U in vus[0]["bac"] and "utilisateur" not in vus[0]["ordinaire"], vus)
        appel("POST", f"/versions/{appelant['id']}/mcp", {"mcp": [OUTIL]})
        for nom, outil, niveau, au_bac in (("prudent claude", "acp:claude", "prudent", True),
                                           ("prudent opencode", "acp:opencode", "prudent", True),
                                           ("vibe", "acp:vibe", "confiance", True),
                                           ("confiance claude", "acp:claude", "confiance", False)):
            version(nom=nom, agent="contradicteur", outil=outil, niveau=niveau, catalogue="sous-agent")
            sid = session(appelant)
            avant, avant_sys = len(lus(JOURNAL_AGENT)), len(lus(JOURNAL_SYSTEME))
            os.environ["FAKE_ACP_APPEL"] = json.dumps({"tache": "Relis.", "chemins": [], "version": nom})
            appel("POST", f"/sessions/{sid}/tours", {"instruction": "Délègue."})
            tour = attendre(sid, lambda t: (t.get("sous_agent") or {}).get("statut") == "proposee")
            os.environ.pop("FAKE_ACP_APPEL")
            carte = tour.get("sous_agent") or {}
            proposee = next((v for v in carte.get("versions", []) if v["nom"] == nom), {})
            verifier(f"sous-agent {nom} : la carte dit son utilisateur, pas celui du demandeur",
                     proposee.get("utilisateur_linux") == U, proposee)
            appel("POST", f"/sessions/{sid}/sous-agent/{carte.get('id')}", {"decision": "valider"})

            def finie():
                for t in appel("GET", f"/sessions/{sid}")[1].get("tours", []):
                    c = t.get("sous_agent") or {}
                    if c.get("statut") in ("termine", "erreur", "limite"):
                        return c
                return {}
            for _ in range(400):
                if fin := finie():
                    break
                time.sleep(0.05)
            nouveaux = lus(JOURNAL_AGENT)[avant:]
            verifier(f"sous-agent {nom} : il rend son compte, isolé",
                     fin.get("statut") == "termine" and len(nouveaux) == 1, f"{str(fin)[:400]} {nouveaux}")
            # La fin s'annonce avant le ménage : on l'attend, sans durée fixe.
            limite = time.monotonic() + 10
            while nouveaux and os.path.exists(nouveaux[0]["cwd"]) and time.monotonic() < limite:
                time.sleep(0.05)
            verifier(f"sous-agent {nom} : dans son dossier de rencontre, jeté à la fin",
                     nouveaux and os.path.dirname(nouveaux[0]["cwd"]) == os.path.realpath(f"{RENCONTRE}/{U}")
                     and not os.path.exists(nouveaux[0]["cwd"]), nouveaux)
            murs = [j["argv"] for j in lus(JOURNAL_SYSTEME)[avant_sys:] if j["programme"] == "bwrap"]
            verifier(f"sous-agent {nom} : {'dans' if au_bac else 'hors'} le bac", bool(murs) == au_bac)
            if murs:
                texte = " ".join(murs[0])
                verifier(f"sous-agent {nom} : réseau coupé, seule la prise de son pont, rien de l'interface",
                         "--unshare-net" in murs[0] and texte.count(".sock") == 3
                         and relais.chemin_du_pont(relais.chemin_socket(DONNEES), outil, utilisateur=U) in texte
                         and f"--ro-bind {COFFRE} {COFFRE}" in texte and "relais.sock" not in texte, texte)
                verifier(f"sous-agent {nom} : son étiquette au relais porte sa version et son lancement",
                         any(relais.LANCEMENT.search(a) and a.startswith(f"{nom} #") for a in murs[0]), texte)

        # Un tour délégué dans la conversation d'un autre : l'utilisateur de SA fiche.
        sid, avant = session(appelant), len(lus(JOURNAL_AGENT))
        os.environ["FAKE_ACP_REPONSE"] = ("```delegation\n" + json.dumps(
            {"agent": "contradicteur", "fournisseur": "acp", "modele": "opencode", "instruction": "Relis."}) + "\n```")
        appel("POST", f"/sessions/{sid}/tours", {"instruction": "Délègue."})
        tour = attendre(sid, lambda t: t.get("agent") == "contradicteur" and t.get("termine"))
        os.environ.pop("FAKE_ACP_REPONSE")
        verifier("tour délégué : sous l'utilisateur de sa fiche, pas celui de la conversation",
                 tour.get("agent") == "contradicteur" and "faux agent" in (tour.get("reponse") or "")
                 and len(lus(JOURNAL_AGENT)) == avant + 1, str(tour)[:400])

        # Arrêté, puis relancé aussitôt.
        sid, avant = session(version(nom="relance", agent="contradicteur", outil="acp:opencode")), len(lus(JOURNAL_AGENT))
        poser(f"{T}/pilotage.json", json.dumps({"FAKE_ACP_PANNE": "muet_tour"}), 0o644)
        appel("POST", f"/sessions/{sid}/tours", {"instruction": "Bonjour."})
        for _ in range(200):
            if len(lus(JOURNAL_AGENT)) > avant:
                break
            time.sleep(0.05)
        # Le tour est vraiment en cours : opencode attend ses outils avant le premier message.
        attendre(sid, lambda t: t.get("raisonnement"))
        os.unlink(f"{T}/pilotage.json")
        appel("POST", f"/sessions/{sid}/arret", {})
        attendre(sid, lambda t: t.get("termine"))
        tour = dire(sid)
        verifier("arrêté puis relancé aussitôt : une unité neuve répond, sans erreur",
                 "faux agent" in (tour.get("reponse") or "") and not tour.get("erreur")
                 and len(lus(JOURNAL_AGENT)) == avant + 2, str(tour)[:400])

        # Une seconde interface lancée par erreur : elle échoue sans toucher aux agents.
        restes = isolation.dossier_de_travail(U, DONNEES)
        ailleurs = isolation.dossier_de_travail(U, COFFRE)
        arrets, garde_restants = [], isolation.arreter_les_restants
        isolation.arreter_les_restants = lambda d: arrets.append(d)
        os.environ["OBSIA_UI_PORT"], garde_port = str(srv.server_address[1]), os.environ.get("OBSIA_UI_PORT", "0")
        try:
            demarrer().server_close()
            seconde = "partie"
        except (OSError, RuntimeError) as exc:
            seconde = type(exc).__name__
        os.environ["OBSIA_UI_PORT"] = garde_port
        isolation.arreter_les_restants = garde_restants
        verifier("une seconde interface n'arrête pas les agents de la première", seconde != "partie" and not arrets,
                 f"{seconde} {arrets}")

        # Ouverte avant la mise en service : au redémarrage, elle passe sous l'utilisateur.
        srv.shutdown()
        srv.server_close()
        reglage = os.environ.pop(isolation.REGLAGE)
        srv = demarrer()
        sid = session(version(nom="ancienne", agent="contradicteur", outil="acp:opencode"))
        avant = len(lus(JOURNAL_AGENT))
        dire(sid)
        sans = len(lus(JOURNAL_AGENT)) == avant
        srv.shutdown()
        srv.server_close()
        os.environ[isolation.REGLAGE] = reglage
        srv = demarrer()
        verifier("au démarrage, les dossiers laissés par cette interface partent, et eux seuls",
                 not os.path.exists(restes) and os.path.exists(ailleurs))
        tour = dire(sid)
        verifier("conversation ouverte avant l'isolation : elle continue, isolée",
                 sans and "faux agent" in (tour.get("reponse") or "") and len(lus(JOURNAL_AGENT)) == avant + 1
                 and appel("GET", f"/sessions/{sid}")[1].get("utilisateur_linux") == U, str(tour)[:400])
    finally:
        srv.shutdown()
        srv.server_close()


bac.disponible = lambda: True
sous_agents.bac.disponible = bac.disponible
interface()

# --------------------------------------------------------- 7. non réglée
os.environ.pop(isolation.REGLAGE)
if os.path.exists(SOUS_L_INTERFACE):
    os.unlink(SOUS_L_INTERFACE)
avant = len(lus(JOURNAL_SYSTEME))
f = construire(harness="opencode")
list(f.repondre("Test.", "Bonjour."))
f.fermer()
verifier("isolation non réglée : l'agent part comme avant, sans lanceur",
         f.isolement is None and os.path.exists(SOUS_L_INTERFACE) and len(lus(JOURNAL_SYSTEME)) == avant)

shutil.rmtree(T, ignore_errors=True)
print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s) : " + " ; ".join(ECHECS))
sys.exit(1 if ECHECS else 0)
