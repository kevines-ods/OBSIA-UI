"""Tranche 2 du chantier « carte réseau » (docs/CADRAGE-identite-session-relais.md).

Le relais sait quel pont parle, par la socket ; il apprend désormais **quelle
conversation** parle, par la même voie : une socket par identité (pont,
session/agent), demandée par l'interface, jamais affirmée depuis le bac.
Ce que cette suite fige :

  1. une identité donne sa propre socket, distincte du pont nu et des autres
     identités ; une identité mal formée est refusée ;
  2. compteur de détenteurs : la socket se ferme quand le dernier la rend,
     `fermer_ponts(session)` vide une session, le pont nu ne se ferme jamais ;
  3. hors liste, avec identité : l'arbitre décide (accorde → tunnel, refuse →
     403 avec sa raison) ; sans arbitre ou sans identité : 403 comme avant ;
  4. les ponts ACP ne consultent jamais l'arbitre (liste fixe) ;
  5. le journal porte la session ;
  6. le plafond des sockets est recalé (256).
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time

FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-ident-")
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import relais  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


def connect(chemin: str, cible: str) -> bytes:
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.settimeout(6)
    try:
        c.connect(chemin)
        c.sendall(b"X-Obsia-Sous-Agent: essai\r\n" + f"CONNECT {cible} HTTP/1.1\r\n\r\n".encode())
        bout = c.recv(200)
        if not bout.startswith(b"HTTP/1.1 200"):
            while len(bout) < 4000:
                suite = c.recv(1000)
                if not suite:
                    break
                bout += suite
        return bout
    except OSError as exc:
        return str(exc).encode()
    finally:
        c.close()


donnees = os.path.join(FAUX_XDG, "donnees")
os.makedirs(donnees)
r = relais.Relais(donnees)
r.demarrer()
principal = r.chemin

# une cible locale joignable, hors de toute liste
ecoute = socket.socket()
ecoute.bind(("127.0.0.1", 0))
ecoute.listen(8)
port = ecoute.getsockname()[1]
threading.Thread(target=lambda: [ecoute.accept() for _ in range(8)], daemon=True).start()
cible = f"127.0.0.1:{port}"

# 1. identités
nu = relais.socket_du_pont(principal, "direct")
s1 = relais.socket_du_pont(principal, "direct", identite="sess1/principal")
s2 = relais.socket_du_pont(principal, "direct", identite="sess2/principal")
verifier("une identité a sa socket, distincte du pont nu et des autres",
         nu and s1 and s2 and len({nu, s1, s2}) == 3, (nu, s1, s2))
verifier("le nom de la socket reste un condensé court (< 108 octets)",
         os.path.basename(s1).startswith("pont-") and len(s1) < 108, s1)
for mauvaise in ("../x", "a b/principal", "x" * 200, "sess1/prin\ncipal"):
    verifier(f"identité mal formée refusée : {mauvaise[:20]!r}",
             relais.socket_du_pont(principal, "direct", identite=mauvaise) == "")

# 3. arbitre
verifier("sans arbitre : hors liste avec identité → 403 comme avant",
         connect(s1, cible).startswith(b"HTTP/1.1 403"))
appels = []


def arbitre(identite, pont, hote, port_):
    appels.append((identite, pont, hote, port_))
    if identite.startswith("sess1/"):
        return "accorde", ""
    return "refuse", "le niveau de cette conversation refuse les destinations hors liste"


r.arbitre = arbitre
rep = connect(s1, cible)
verifier("arbitre « accorde » : le tunnel s'ouvre (200)", rep.startswith(b"HTTP/1.1 200"), rep[:80])
verifier("… l'arbitre a reçu l'identité, le pont et la cible",
         ("sess1/principal", "direct", "127.0.0.1", port) in appels, appels)
rep = connect(s2, cible).decode("utf-8", "replace")
verifier("arbitre « refuse » : 403 qui porte sa raison",
         rep.startswith("HTTP/1.1 403") and "niveau de cette conversation" in rep, rep[:300])
n = len(appels)
rep = connect(nu, cible)
verifier("pont nu (sans identité) : l'arbitre n'est pas consulté, 403",
         rep.startswith(b"HTTP/1.1 403") and len(appels) == n, rep[:60])

# 4. ponts ACP
acp = relais.socket_du_pont(principal, "acp:claude", identite="sess1/principal")
rep = connect(acp, cible)
verifier("pont ACP avec identité : liste fixe, l'arbitre n'est pas consulté",
         rep.startswith(b"HTTP/1.1 403") and len(appels) == n, rep[:60])

# 5. journal
def lire_le_journal():
    with open(r.journal, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.endswith("\n")]


# La ligne d'une connexion accordée s'écrit à la **fermeture** du tunnel, par le
# fil du relais : la lire aussitôt la manquait parfois (CI du 2026-12-22).
lignes, fin = lire_le_journal(), time.monotonic() + 10
while not any(l.get("session") == "sess1/principal" and not l.get("refus") for l in lignes) \
        and time.monotonic() < fin:
    time.sleep(0.05)
    lignes = lire_le_journal()
verifier("le journal porte la session de la connexion accordée",
         any(l.get("session") == "sess1/principal" and l.get("hote") == "127.0.0.1"
             and not l.get("refus") for l in lignes), lignes[-3:])
verifier("… et celle d'un refus d'arbitre",
         any(l.get("session") == "sess2/principal" and l.get("refus") for l in lignes), lignes[-3:])

# 2. compteur de détenteurs
encore = relais.socket_du_pont(principal, "direct", identite="sess1/principal")
verifier("redemander la même identité rend la même socket", encore == s1)
relais.liberer_pont(principal, "direct", identite="sess1/principal")
verifier("rendue une fois sur deux : la socket reste", os.path.exists(s1))
relais.liberer_pont(principal, "direct", identite="sess1/principal")
verifier("rendue par le dernier détenteur : la socket se ferme", not os.path.exists(s1))
r.fermer_ponts("sess2")
verifier("fermer_ponts(session) ferme les sockets de cette session",
         not os.path.exists(s2) and os.path.exists(nu))
relais.liberer_pont(principal, "direct")
verifier("le pont nu ne se ferme jamais par liberer_pont", os.path.exists(nu))

# 6. plafond
verifier("plafond des sockets recalé à 256", relais.PLAFOND_PONTS == 256, relais.PLAFOND_PONTS)

# 7. de bout en bout : une commande du harnais dans un vrai bac, identité de
# la conversation, arbitre de l'interface (`arbitre_reseau`).
import shutil  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from obsia_ui import arbitre_reseau, harnais  # noqa: E402

#: « ouv » : la personne a accepté la carte réseau de cette conversation.
sessions = {"ouv": SimpleNamespace(niveau="autonome"), "prud": SimpleNamespace(niveau="prudent")}
r.arbitre = arbitre_reseau.fabriquer(SimpleNamespace(
    obtenir=sessions.get, carte_reseau=lambda *a: ("autorisee", None)))
verifier("arbitre : un sous-agent inconnu du magasin ne sort pas hors liste (D9 bis)",
         r.arbitre("ouv/sa-1", "direct", "x", 443)[0] == "refuse")
verifier("arbitre : conversation inconnue refusée",
         r.arbitre("inconnue/agent", "direct", "x", 443)[0] == "refuse")
if shutil.which("bwrap"):
    travail = tempfile.mkdtemp(prefix="obsia-ident-travail-", dir="/var/tmp")
    sonde = (f"python3 -c \"import socket; s=socket.create_connection(('127.0.0.1',3128));"
             f" s.sendall(b'CONNECT {cible} HTTP/1.1\\r\\n\\r\\n'); print('REPONSE', s.recv(300).decode())\"")

    def commande(qui):
        ctx = harnais.ContexteTerminal(dossier=travail, socket_relais=principal, identite_relais=qui)
        return harnais.lancer(json.dumps({"commande": sonde}), lambda d: True, ctx)

    rep = commande("ouv/batisseur")
    verifier("bac, carte acceptée : la destination hors liste passe (200)",
             "REPONSE HTTP/1.1 200" in rep, rep[-300:])
    rep = commande("prud/batisseur")
    verifier("bac, conversation Prudent : 403 qui dit le niveau",
             "REPONSE HTTP/1.1 403" in rep and "prudent" in rep, rep[-400:])
    rep = commande(arbitre_reseau.identite("ouv", "v1", sous_agent=True))
    verifier("bac, sous-agent d'une conversation Autonome : inconnu du magasin, refusé (D9 bis)",
             "REPONSE HTTP/1.1 403" in rep and "sous-agent" in rep, rep[-300:])
    # Relecture de #292 : la place se rend même quand la commande lève.
    def suivi_qui_casse(etat):
        raise RuntimeError("suivi cassé")  # dès le premier suivi, commande en cours
    ctx = harnais.ContexteTerminal(dossier=travail, socket_relais=principal,
                                   identite_relais="ouv/casse", suivi=suivi_qui_casse)
    try:
        harnais.lancer(json.dumps({"commande": "echo un; sleep 0.3; echo deux"}), lambda d: True, ctx)
    except RuntimeError:
        pass
    verifier("une commande qui lève rend quand même sa place",
             not [c for c in r._ponts if c[1] == "ouv/casse"], list(r._ponts))
    restantes = [c for c in r._ponts if c[1] in ("ouv/batisseur", "prud/batisseur", "ouv/sa-v1")]
    verifier("après chaque commande, la place est rendue : plus de socket d'identité",
             restantes == [], restantes)
    shutil.rmtree(travail, ignore_errors=True)
else:
    verifier("bwrap absent : la preuve de bout en bout est sautée", True)

# Relecture de #292 : identité normalisée (une fiche « Mon Agent »).
ident = arbitre_reseau.identite("sess9", "Mon Agent Bâtisseur")
verifier("un agent principal nommé « SA Truc » n'est pas pris pour un sous-agent",
         not arbitre_reseau.identite("s", "SA Truc").split("/", 1)[1].startswith("sa-"),
         arbitre_reseau.identite("s", "SA Truc"))
verifier("un sous-agent porte toujours le préfixe sa-",
         arbitre_reseau.identite("s", "v1", sous_agent=True) == "s/sa-v1")
verifier("une identité tirée d'un nom libre est acceptée par le relais",
         relais.socket_du_pont(principal, "direct", identite=ident) != "", ident)
relais.liberer_pont(principal, "direct", identite=ident)

# Relecture de #292 : un bac MCP qui ne se construit pas rend sa place.
from obsia_ui import client_mcp  # noqa: E402
vrai = client_mcp.argv_du_bac


def casse(*a, **k):
    raise client_mcp.McpInjoignable("bac impossible (épreuve)")


client_mcp.argv_du_bac = casse
try:
    client_mcp.ouvrir("epreuve", {"type": "stdio", "command": "/bin/true", "args": []},
                      confinement=client_mcp.Confinement(principal, identite="sessmcp/batisseur"))
except Exception:
    pass
finally:
    client_mcp.argv_du_bac = vrai
verifier("MCP : bac impossible → place et déclaration rendues",
         not [c for c in r._ponts if c[1] == "sessmcp/batisseur"]
         and "mcp:epreuve" not in relais._PONTS_DECLARES, (list(r._ponts), list(relais._PONTS_DECLARES)))

r.arreter()
print(f"\n{echecs} échec(s)." if echecs else "\nToutes les vérifications passent.")
sys.exit(1 if echecs else 0)
