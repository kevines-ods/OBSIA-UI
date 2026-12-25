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


def refuse(geste):
    """Le texte du refus, ou vide si rien n'a été refusé."""
    try:
        geste()
    except FournisseurMalConfigure as exc:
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
    "root": ("lancer", "root", "vibe", "coffre", BON),
    "un utilisateur connu mais pas installé": ("lancer", "obsia-admin", "vibe", "coffre", BON),
    "un programme hors liste": ("lancer", U, "bash", "coffre", BON),
    "un chemin de programme": ("lancer", U, "/bin/sh", "coffre", BON),
    "un chemin de dossier": ("lancer", U, "vibe", "/home", BON),
    "un dossier qui remonte": ("lancer", U, "vibe", "travail-../../x", BON),
    "le bac sans dossier de travail": ("lancer", U, "vibe-bac", "coffre", BON),
    "le ménage dans le coffre": ("lancer", U, "menage", "coffre", BON),
    "un identifiant piégé": ("lancer", U, "vibe", "coffre", "x --uid=root"),
    "un identifiant suivi d'un saut de ligne": ("lancer", U, "vibe", "coffre", BON + "\n"),
    "un argument en trop": ("lancer", U, "vibe", "coffre", BON, "--uid=root"),
    "l'arrêt d'un autre service": ("arreter", "sshd.service"),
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
r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "opencode", "coffre", BON],
                   input=b'{"variables": {"OPENCODE_CONFIG_CONTENT": "{}"}}\n' + suite, capture_output=True, timeout=20)
verifier("le premier message arrive entier après la première ligne",
         r.stdout.strip() == f"{len(suite)} {suite[-4:]!r}".encode(), (r.stdout + r.stderr)[-300:])
for nom, ligne in {"une variable hors liste": b'{"variables": {"LD_PRELOAD": "/x"}}\n',
                   "la connexion d'un autre harness": b'{"variables": {"CLAUDE_CODE_OAUTH_TOKEN": "x"}}\n',
                   "une ligne illisible": b"pas du json\n", "une valeur qui n'est pas un texte": b'{"variables": {"A": 1}}\n',
                   "une entrée fermée trop tôt": b'{"variables"'}.items():
    r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "opencode", "coffre", BON], input=ligne,
                       capture_output=True, timeout=20)
    verifier(f"le départ refuse {nom}", r.returncode == 65, f"{r.returncode} {r.stderr[-200:]}")
shutil.copy(f"{T}/garde", f"{OPT}/bin/opencode")

# Le ménage efface : jamais ailleurs que dans un vrai dossier de travail.
os.mkdir(f"{T}/ailleurs")
precieux = poser(f"{T}/ailleurs/precieux", "x", 0o644)
os.symlink(f"{T}/ailleurs", f"{RENCONTRE}/{U}/travail-lien")
r = subprocess.run([f"{LIB}/lanceur", "lancer", U, "menage", "travail-lien", BON], input=b"{}\n",
                   capture_output=True, timeout=20)
verifier("le ménage refuse un lien qui mène ailleurs", r.returncode == 65 and os.path.exists(precieux), r)
os.unlink(f"{RENCONTRE}/{U}/travail-lien")

# Les murs du bac isolé sont ceux du bac ordinaire, dans le même ordre.
travail = isolation.dossier_de_travail(U)
prise = f"{RENCONTRE}/{U}/pont-0123456789abcdef.sock"
subprocess.run([f"{LIB}/lanceur", "lancer", U, "vibe-bac", os.path.basename(travail), BON],
               input=json.dumps({"variables": {}, "prise": os.path.basename(prise), "etiquette": "x"}).encode() + b"\n",
               capture_output=True, timeout=20)
isole = [j["argv"] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "bwrap"][-1]
maison = pwd.getpwuid(os.getuid()).pw_dir
gardes = relais.vivant, relais.socket_du_pont
relais.vivant, relais.socket_du_pont = lambda *a: True, lambda *a, **k: prise
ordinaire = bac.commande(["x"], COFFRE, travail, outil="acp:vibe", maison=maison, socket_rela=prise)
relais.vivant, relais.socket_du_pont = gardes


def murs_de(argv):
    rendus, i = [], 1
    while argv[i].startswith("--"):
        n = 3 if "bind" in argv[i] else 1 if argv[i].startswith(("--unshare", "--die", "--new")) else 2
        rendus.append(tuple(argv[i:i + n]))
        i += n
    return rendus


a_lui = {OPT, LIB, f"{maison}/.vibe/.env"}
communs = [m for m in murs_de(isole) if m[0] != "--chdir" and m[-1] not in a_lui]
attendus = [m for m in murs_de(ordinaire) if list(m) not in bac._touches_de_maison("acp:vibe", maison=maison)]
verifier("le bac isolé a exactement les murs du bac ordinaire", len(communs) > 15 and communs == attendus,
         f"en trop {set(communs) - set(attendus)} ; manquants {set(attendus) - set(communs)}")
shutil.rmtree(travail)

# Lancés en root depuis un dépôt : Python n'y charge rien du dossier courant.
for script in ("installer.sh", "retirer.sh"):
    with open(f"{RACINE}/deploiement/isolation/{script}", encoding="utf-8") as f:
        texte = f.read().replace("\\\n", " ")
    en_root = [x for x in texte.splitlines() if re.search(r"python3 +-", x) and "sudo -u" not in x]
    verifier(f"{script} : Python isolé du dossier courant", en_root and all("python3 -I " in x for x in en_root)
             and "\ncd /\n" in texte, en_root)

unite = next(j["argv"] for j in lus(JOURNAL_SYSTEME) if j["programme"] == "systemd-run")
verifier("l'unité s'arrête entière, sans droit nouveau, mémoire bornée",
         {"--property=KillMode=control-group", "--property=SendSIGKILL=yes", "--property=NoNewPrivileges=yes",
          "--property=MemoryMax=4G", f"--uid={U}", f"--gid={U}"} <= set(unite), unite)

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

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("x", timeout)

    def kill(self):
        raise PermissionError


AcpProvider._arreter(PasANous())
verifier("un `kill` refusé ne casse pas l'interface", True)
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

# Au démarrage : seulement les unités de cette instance.
mienne = isolation._identifiant(DONNEES)
autre = isolation._identifiant(COFFRE)
garde_run = subprocess.run
arretes = []


def faux_run(argv, **k):
    if argv[0] == "systemctl":
        return subprocess.CompletedProcess(argv, 0, f"obsia-agent-{mienne}.service loaded active\n"
                                                    f"obsia-agent-{autre}.service loaded active\n", "")
    arretes.append(argv[-1])
    return subprocess.CompletedProcess(argv, 0, b"", b"")


isolation.subprocess.run = faux_run
try:
    isolation.arreter_les_restants(DONNEES)
finally:
    isolation.subprocess.run = garde_run
verifier("au démarrage, seuls les agents laissés par cette interface s'arrêtent", arretes == [mienne], arretes)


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
            verifier(f"sous-agent {nom} : dans son dossier de rencontre, jeté à la fin",
                     nouveaux and os.path.dirname(nouveaux[0]["cwd"]) == os.path.realpath(f"{RENCONTRE}/{U}")
                     and not os.path.exists(nouveaux[0]["cwd"]), nouveaux)
            murs = [j["argv"] for j in lus(JOURNAL_SYSTEME)[avant_sys:] if j["programme"] == "bwrap"]
            verifier(f"sous-agent {nom} : {'dans' if au_bac else 'hors'} le bac", bool(murs) == au_bac)
            if murs:
                texte = " ".join(murs[0])
                verifier(f"sous-agent {nom} : réseau coupé, seule la prise de son pont, rien de l'interface",
                         "--unshare-net" in murs[0] and texte.count(".sock") == 3
                         and f"--ro-bind {COFFRE} {COFFRE}" in texte and "relais.sock" not in texte, texte)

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
        time.sleep(0.5)
        os.unlink(f"{T}/pilotage.json")
        appel("POST", f"/sessions/{sid}/arret", {})
        attendre(sid, lambda t: t.get("termine"))
        tour = dire(sid)
        verifier("arrêté puis relancé aussitôt : une unité neuve répond, sans erreur",
                 "faux agent" in (tour.get("reponse") or "") and not tour.get("erreur")
                 and len(lus(JOURNAL_AGENT)) == avant + 2, str(tour)[:400])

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
