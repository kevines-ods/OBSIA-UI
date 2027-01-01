"""Le départ d'un agent isolé, sous son utilisateur Linux.

Lit la première ligne de l'entrée (JSON), octet par octet, sans rien prendre de la
suite ; construit l'environnement depuis une liste permise ; puis laisse sa place à
l'agent, qui reçoit l'entrée directement. Lancé par `lanceur`, jamais à la main.
"""
import json
import os
import pwd
import re
import subprocess
import sys

CONFIGURATION = "/etc/obsia-ui/isolation.json"
LIBEXEC = "/usr/local/libexec/obsia-ui"
PROGRAMMES = "/opt/obsia-agents"
RENCONTRE = "/run/obsia-agents"
PYTHON = "/usr/bin/python3"
LIGNE_MAX = 1024 * 1024

COMMANDES = {
    "claude": ["/usr/bin/node", f"{PROGRAMMES}/pont-claude/node_modules/@agentclientprotocol/"
               "claude-agent-acp/dist/index.js"],
    "vibe": [f"{PROGRAMMES}/vibe/bin/python", f"{PROGRAMMES}/vibe/bin/vibe-acp"],
    "opencode": [f"{PROGRAMMES}/bin/opencode", "acp"],
    "menage": ["/usr/bin/find", ".", "-mindepth", "1", "-delete"],
    "ouvrir": [PYTHON, "-I", f"{LIBEXEC}/ouverture.py", "ouvrir", "."],
}
PERMISES = {"claude": {"CLAUDE_CODE_OAUTH_TOKEN"}, "vibe": {"VIBE_ENABLE_SUBAGENTS"},
            "opencode": {"OPENCODE_CONFIG_CONTENT"}, "menage": set(), "ouvrir": set(), "commande": set()}
SECRET_MCP = re.compile(r"OBSIA_MCP_SECRET_[0-9]+")
PRISE = re.compile(r"pont-[0-9a-f]{16}\.sock")
SILENCE = {"DISABLE_AUTOUPDATER": "1", "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1",
           "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
           # Une arobase collée à un chemin ne joint aucun fichier (`obsia_ui.mentions`).
           "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1"}
MANDATAIRE = "http://127.0.0.1:3128"


def abandonner(raison):
    sys.stderr.write(f"départ de l'agent isolé : {raison}\n")
    sys.exit(65)


def premiere_ligne():
    recu = bytearray()
    while True:
        octet = os.read(0, 1)
        if not octet:
            abandonner("entrée fermée avant la première ligne")
        if octet == b"\n":
            return bytes(recu)
        recu += octet
        if len(recu) > LIGNE_MAX:
            abandonner("première ligne trop longue")


def bac(harness, demande, compte, coffre, cible):
    """Les murs d'`obsia_ui.bac`, avec le dossier personnel de cet utilisateur
    (`tests/test_isolation.py` compare les deux listes)."""
    prise, etiquette = demande.get("prise"), demande.get("etiquette", "")
    if not isinstance(prise, str) or not PRISE.fullmatch(prise) or not isinstance(etiquette, str):
        abandonner("prise du relais absente ou mal formée")
    prise = f"{RENCONTRE}/{compte.pw_name}/{prise}"
    travail, maison = os.getcwd(), compte.pw_dir
    murs = ["/usr/bin/bwrap", "--ro-bind", "/usr", "/usr", "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/lib64", "/lib64", "--ro-bind-try", "/etc", "/etc", "--tmpfs", "/run",
            "--ro-bind-try", "/bin", "/bin", "--ro-bind-try", "/sbin", "/sbin",
            "--ro-bind-try", "/usr/local/bin", "/usr/local/bin",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--tmpfs", "/var/tmp",
            "--tmpfs", maison, "--unshare-pid", "--unshare-net", "--die-with-parent",
            "--ro-bind", PROGRAMMES, PROGRAMMES, "--ro-bind", LIBEXEC, LIBEXEC,
            "--ro-bind", prise, prise]
    if harness == "vibe":
        murs += ["--ro-bind-try", f"{maison}/.vibe/.env", f"{maison}/.vibe/.env"]
    if harness == "opencode":
        connexion = f"{maison}/.local/share/opencode/auth.json"
        murs += ["--ro-bind-try", connexion, connexion]
    murs += ["--ro-bind", coffre, coffre, "--bind", travail, travail, "--chdir", travail]
    return [*murs, PYTHON, "-I", f"{LIBEXEC}/transfereur.py", prise, etiquette,
            f"acp:{harness}", "3128", *cible]


def commande_longue(demande, env):
    """Une commande de l'agent, sans l'agent ni l'interface pour l'attendre. Tout ce qu'elle
    dit va sur la sortie ; l'erreur ne porte que son code, ou la raison d'un départ manqué."""
    commande, dossier = demande.get("commande"), demande.get("dossier", os.getcwd())
    if not isinstance(commande, str) or not commande.strip() or "\0" in commande:
        abandonner("commande absente ou mal formée")
    if not isinstance(dossier, str) or not os.path.isabs(dossier) or "\0" in dossier:
        abandonner("dossier de la commande mal formé")
    try:
        os.chdir(dossier)  # déjà sous l'utilisateur de l'agent, derrière ses murs
        # Tout compte lit les arguments d'un processus ; son environnement, lui seul.
        code = subprocess.run(["/bin/bash", "-c", 'eval "unset OBSIA_COMMANDE; $OBSIA_COMMANDE"'],
                              stdin=subprocess.DEVNULL, stderr=1, env=env | {"OBSIA_COMMANDE": commande}).returncode
    except (OSError, ValueError) as exc:
        abandonner(f"la commande n'est pas partie ({type(exc).__name__})")
    sys.stderr.write(json.dumps({"code": code if code >= 0 else 128 - code}))


def main():
    programme = sys.argv[1]
    harness = programme.removesuffix("-bac")
    try:
        demande = json.loads(premiere_ligne())
        variables = demande.get("variables", {})
        if not all(isinstance(v, str) for v in variables.values()):
            raise ValueError
    except (ValueError, AttributeError):
        abandonner("première ligne mal formée")
    if [n for n in variables if n not in PERMISES[harness]
            and (programme == "commande" or not SECRET_MCP.fullmatch(n))]:
        abandonner("variable hors de la liste permise")
    with open(CONFIGURATION, encoding="utf-8") as f:
        coffre = json.load(f)["coffre"]
    compte = pwd.getpwuid(os.getuid())
    # Le dossier réel, liens suivis : le ménage efface, le bac y ouvre l'écriture.
    if (programme == "menage" or programme != harness) and (
            os.path.dirname(os.getcwd()) != f"{RENCONTRE}/{compte.pw_name}"):
        abandonner("dossier de travail inattendu")
    env = {"PATH": f"{PROGRAMMES}/bin:/usr/local/bin:/usr/bin:/bin", "HOME": compte.pw_dir,
           "USER": compte.pw_name, "LOGNAME": compte.pw_name, "SHELL": "/bin/bash",
           "LANG": "C.UTF-8", "OBSIA_VAULT_PATH": coffre,
           # Git refuse un dépôt d'un autre compte, qui peut lui faire exécuter un programme.
           # Seul `OBSIA/` est déclaré sûr : aucun agent n'y écrit. La valeur vide efface
           # d'abord ce que la machine ou l'agent a déclaré.
           "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": "",
           "GIT_CONFIG_KEY_1": "safe.directory", "GIT_CONFIG_VALUE_1": f"{coffre}/OBSIA"}
    if programme == "commande":
        return commande_longue(demande, env)
    if harness == "claude":
        env |= SILENCE
    argv = COMMANDES[harness]
    if programme != harness:
        env |= {"HTTP_PROXY": MANDATAIRE, "HTTPS_PROXY": MANDATAIRE, "http_proxy": MANDATAIRE,
                "https_proxy": MANDATAIRE, "NO_PROXY": "127.0.0.1,localhost",
                "no_proxy": "127.0.0.1,localhost"}
        if harness == "claude":
            env["NODE_USE_ENV_PROXY"] = "1"
        argv = bac(harness, demande, compte, coffre, argv)
    os.execve(argv[0], argv, env | variables)


main()
