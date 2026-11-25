"""La socket principale du relais reste hors des bacs, où que vive
`XDG_RUNTIME_DIR` (relecture adverse de la PR #284, constat C3).

Les bacs du harnais et des MCP montent `/` en lecture seule puis masquent
`/run` et `/tmp`. Un `XDG_RUNTIME_DIR` ailleurs (ex. `/var/tmp`) laissait voir
et joindre la socket principale, les sockets des autres ponts et celles des
autres instances. Ce que cette suite fige, sur un vrai bwrap :

  1. dans le bac, seule la socket du pont est visible sous `obsia-bac/` ;
  2. la socket principale et celle d'un autre pont n'y sont pas ;
  3. pour les deux bacs (harnais, MCP).
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import client_mcp, harnais  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


bwrap = shutil.which("bwrap")
verifier("bwrap présent (le bac en dépend)", bool(bwrap), "bwrap introuvable")
# /var/tmp est essentiel : sous /tmp, le bac masque déjà tout (`--tmpfs /tmp`).
verifier("/var/tmp inscriptible (hors des dossiers que le bac masque déjà)",
         os.access("/var/tmp", os.W_OK), "/var/tmp absent ou en lecture seule")
if echecs:
    sys.exit(1 if echecs else 0)

# Un XDG_RUNTIME_DIR hors de /run et de /tmp : le cas que les masques ratent.
xdg = os.path.realpath(tempfile.mkdtemp(prefix="obsia-xdg-", dir="/var/tmp"))
instance = os.path.join(xdg, "obsia-bac", "empreinte1")
autre_instance = os.path.join(xdg, "obsia-bac", "empreinte2")
os.makedirs(instance)
os.makedirs(autre_instance)
# Les autres sockets de la session (relecture de #285) : bus, trousseau, gpg.
for d in ("keyring", "gnupg"):
    os.makedirs(os.path.join(xdg, d))
sockets = {}
for nom, chemin in (("principale", os.path.join(instance, "relais.sock")),
                    ("pont", os.path.join(instance, "pont-aaaa.sock")),
                    ("autre_pont", os.path.join(instance, "pont-bbbb.sock")),
                    ("autre_instance", os.path.join(autre_instance, "relais.sock")),
                    ("bus", os.path.join(xdg, "bus")),
                    ("keyring", os.path.join(xdg, "keyring", "control")),
                    ("gpg", os.path.join(xdg, "gnupg", "S.gpg-agent"))):
    s = socket.socket(socket.AF_UNIX)
    s.bind(chemin)
    s.listen(1)
    sockets[nom] = (chemin, s)
pont = sockets["pont"][0]
dossier = os.path.realpath(tempfile.mkdtemp(prefix="obsia-travail-", dir="/var/tmp"))
# `stat` sur chaque entrée : `find -type s` se fie au type de l'entrée de
# dossier et ne voit pas une socket montée par-dessus un tmpfs (mesuré).
PYTHON = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else "python3"  # comme le produit
VOIR = [PYTHON, "-c",
        "import os,stat,sys\n"
        "for r,_,f in os.walk(sys.argv[1]):\n"
        "    for n in f:\n"
        "        p=os.path.join(r,n)\n"
        "        if stat.S_ISSOCK(os.stat(p).st_mode): print(p)",
        xdg]


def vues(argv: list[str]):
    """Les sockets vues dans le bac, et ce que la sonde a dit sur stderr :
    une sonde qui ne part pas ne doit pas passer pour un masque."""
    sortie = subprocess.run(argv + VOIR, capture_output=True, text=True, timeout=20)
    return sorted(l for l in sortie.stdout.splitlines() if l), sortie.stderr.strip()


bacs = {
    "harnais": harnais.argv_du_bac(bwrap, dossier, os.path.expanduser("~"), socket_relais=pont),
}
mcp = client_mcp.argv_du_bac(bwrap, "sonde", {"ecriture": [], "lecture": []}, pont,
                             os.path.expanduser("~"))
bacs["mcp"] = mcp[:mcp.index("-c") - 1]  # sans le transféreur : la commande de sonde à sa place

for nom, argv in bacs.items():
    vu, erreur = vues(argv)
    verifier(f"{nom} : seule la socket du pont est visible", vu == [pont], f"{vu} {erreur}")
    for autre in ("principale", "autre_pont", "autre_instance", "bus", "keyring", "gpg"):
        verifier(f"{nom} : la socket « {autre} » n'est pas dans le bac",
                 sockets[autre][0] not in vu, vu)

# Le masque n'est jamais la racine : à défaut d'un dossier de session, obsia-bac/.
from obsia_ui import relais  # noqa: E402

verifier("masque de session : XDG_RUNTIME_DIR entier", relais.masque_de_session(pont) == xdg,
         relais.masque_de_session(pont))
verifier("masque des sockets : obsia-bac/", relais.masque_des_sockets(pont) == os.path.join(xdg, "obsia-bac"),
         relais.masque_des_sockets(pont))
for chemin in ("/relais.sock", "/obsia-bac/relais.sock"):
    verifier(f"jamais / ({chemin})", "/" not in (relais.masque_des_sockets(chemin), relais.masque_de_session(chemin)),
             (relais.masque_des_sockets(chemin), relais.masque_de_session(chemin)))

# Une zone déclarée sous XDG_RUNTIME_DIR reste visible (relecture de la PR #287),
# sans réexposer les sockets.
zone = os.path.join(xdg, "projets")
os.makedirs(zone)
temoin = os.path.join(zone, "temoin.txt")
open(temoin, "w").write("x")
avec_zone = {
    "harnais": harnais.argv_du_bac(bwrap, dossier, os.path.expanduser("~"), lectures=(zone,), socket_relais=pont),
}
m = client_mcp.argv_du_bac(bwrap, "sonde", {"ecriture": [], "lecture": [zone]}, pont, os.path.expanduser("~"))
avec_zone["mcp"] = m[:m.index("-c") - 1]
for nom, argv in avec_zone.items():
    vu_temoin = subprocess.run(argv + ["/usr/bin/test", "-e", temoin], timeout=20).returncode == 0
    verifier(f"{nom} : une zone déclarée sous XDG reste visible", vu_temoin)
    vu, erreur = vues(argv)
    verifier(f"{nom} : … sans réexposer les sockets", vu == [pont], f"{vu} {erreur}")

# Une zone qui CONTIENT tout XDG : les sockets de session reviennent (c'est
# déclaré), jamais celles du relais (masque d'obsia-bac/ posé après les zones).
h = harnais.argv_du_bac(bwrap, dossier, os.path.expanduser("~"), lectures=(xdg,), socket_relais=pont)
vu, erreur = vues(h)
relais_vus = [p for p in vu if os.sep + "obsia-bac" + os.sep in p]
verifier("zone contenant XDG : des sockets du relais, seule celle du pont", relais_vus == [pont], f"{vu} {erreur}")

for _, s in sockets.values():
    s.close()
shutil.rmtree(xdg, ignore_errors=True)
shutil.rmtree(dossier, ignore_errors=True)
print(f"\n{echecs} échec(s)." if echecs else "\nToutes les vérifications passent.")
sys.exit(1 if echecs else 0)
