"""MCP pour modèles directs — tranche 4, à travers le vrai serveur.

Une version directe cochée « outils du harnais » **avec un MCP coché** : le
serveur est ouvert pour le tour, l'écran dit la liste exacte des outils envoyés
(celle que le modèle reçoit), un outil classé `lecture` est accordé d'office en
Confiance, un outil **non déclaré** se demande même en **Dangereux** — refusé,
le serveur n'est pas appelé. Une version sans MCP n'ouvre rien.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)
FAUX = os.path.join(RACINE, "tests", "faux_serveur_mcp.py")

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


corps_recus = []


class FauxModele(BaseHTTPRequestHandler):
    """Appelle l'outil MCP nommé par l'instruction, puis répond avec son résultat."""

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "m"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        corps_recus.append(corps)
        resultats = [m["content"] for m in corps["messages"] if m.get("role") == "tool"]
        demande = next((m["content"] for m in corps["messages"] if m.get("role") == "user"), "")
        if corps.get("tools") and not resultats and demande.startswith("Appelle "):
            delta = {"tool_calls": [{"index": 0, "id": "m1", "type": "function",
                                     "function": {"name": demande.split(" ", 1)[1],
                                                  "arguments": json.dumps({"nom": "n"})}}]}
        else:
            delta = {"content": "Résultat : " + (resultats[0] if resultats else "rien")}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


def requete(methode, url, corps=None):
    req = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None, method=methode,
                                 headers={"Authorization": "Bearer jeton-de-test", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def tour(base, id_version, instruction, pendant=None):
    _, s = requete("POST", f"{base}/sessions", {"version": id_version})
    requete("POST", f"{base}/sessions/{s['id']}/tours", {"instruction": instruction})
    if pendant:
        pendant(s["id"])
    fin = time.time() + 15
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{s['id']}")
        if etat["tours"] and etat["tours"][-1]["termine"]:
            return etat["tours"][-1]
        time.sleep(0.1)
    raise TimeoutError("le tour ne finit pas")



def attendre_puis(geste):
    def _(id_session):
        fin = time.time() + 8
        while time.time() < fin:
            _, etat = requete("GET", f"{base}/sessions/{id_session}")
            dernier = etat["tours"][-1] if etat["tours"] else {}
            if geste(id_session, dernier):
                return
            time.sleep(0.2)
    return _


vue = {}


def refuser_la_demande(id_session, dernier):
    p = dernier.get("permission") or {}
    if p.get("statut") == "en_attente":
        vue.update(p)
        requete("POST", f"{base}/sessions/{id_session}/permission", {"id": p["id"], "accepte": False})
        return True
    return False


temp = tempfile.mkdtemp(prefix="obsia-mcp-session-")
fiches = os.path.join(temp, "OBSIA", "IA", "MCP")
os.makedirs(os.path.join(temp, "OBSIA", "IA", "agents"))
os.makedirs(fiches)
with open(os.path.join(temp, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: agent\nname: assistant\ndescription: test\nskills: []\n"
            "mcp:\n  - faux\n  - vide\n  - range\nread_only: false\n---\n\nAgent.\n")
with open(os.path.join(fiches, "faux.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: mcp\nname: faux\ndescription: Faux.\ntype: tool\n"
            "transport: stdio\npermission: normal\noutils_lecture:\n  - lire_note\n---\n\nCorps.\n")
with open(os.path.join(fiches, "vide.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: mcp\nname: vide\ndescription: Vide.\ntype: tool\n"
            "transport: stdio\npermission: normal\n---\n\nCorps.\n")
with open(os.path.join(fiches, "range.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: mcp\nname: range\ndescription: Range.\ntype: tool\n"
            "transport: stdio\npermission: normal\noutils_lecture:\n  - lire_note\n---\n\nCorps.\n")
# Ce serveur-là vit dans le coffre : son dossier réservé, il ne peut plus se lire.
reserve = os.path.join(os.path.realpath(temp), "PROJETS", "reserve")
os.makedirs(reserve)
shutil.copy(FAUX, reserve)
with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
    # Le faux serveur vit dans le dépôt, souvent sous `$HOME` que le bac des
    # serveurs MCP masque : il est déclaré en lecture (2026-11-24).
    bac = {"lecture": [os.path.dirname(FAUX)]}
    json.dump({"mcpServers": {"faux": {"type": "stdio", "command": sys.executable, "args": [FAUX], "bac": bac},
                              "range": {"type": "stdio", "command": sys.executable,
                                        "args": [os.path.join(reserve, os.path.basename(FAUX))],
                                        "bac": {"lecture": [os.path.realpath(temp)]}},
                              "vide": {"type": "stdio", "command": sys.executable, "args": [FAUX, "vide"],
                                       "bac": bac}}}, f)

modele = HTTPServer(("127.0.0.1", 0), FauxModele)
threading.Thread(target=modele.serve_forever, daemon=True).start()
donnees = os.path.join(temp, "data")
os.makedirs(donnees)
with open(os.path.join(donnees, "fournisseurs.json"), "w", encoding="utf-8") as f:
    json.dump({"fournisseurs": [{"id": "loc", "nom": "local", "adresse": f"http://127.0.0.1:{modele.server_address[1]}/v1"}]}, f)

os.environ.update(OBSIA_UI_TOKEN="jeton-de-test", OBSIA_VAULT_PATH=temp, OBSIA_UI_HOST="127.0.0.1",
                  OBSIA_UI_PORT="0", OBSIA_UI_DATA=donnees)
os.environ.pop("OBSIA_UI_OPENAI_API_KEY", None)
from obsia_ui import config, server, versions  # noqa: E402

registre = versions.Registre(donnees)
confiance = registre.creer("confiance", "assistant", "enregistre:loc", "m", niveau="confiance", outils_harnais=True)
registre.regler_mcp(confiance["id"], ["faux"])
autonome = registre.creer("autonome", "assistant", "enregistre:loc", "m", niveau="autonome", outils_harnais=True)
registre.regler_mcp(autonome["id"], ["faux"])
sans = registre.creer("sans MCP", "assistant", "enregistre:loc", "m", niveau="confiance", outils_harnais=True)
seuls = registre.creer("MCP sans la case", "assistant", "enregistre:loc", "m", niveau="confiance")
registre.regler_mcp(seuls["id"], ["faux"])
aucun = registre.creer("ni case ni MCP", "assistant", "enregistre:loc", "m", niveau="confiance")
vide = registre.creer("MCP sans outil", "assistant", "enregistre:loc", "m", niveau="confiance")
registre.regler_mcp(vide["id"], ["vide"])
dans_le_coffre = registre.creer("MCP du coffre", "assistant", "enregistre:loc", "m", niveau="confiance")
registre.regler_mcp(dans_le_coffre["id"], ["range"])


def systeme_recu() -> str:
    """Le message système du premier envoi au modèle pour ce tour."""
    return next((m["content"] for m in corps_recus[0]["messages"] if m.get("role") == "system"), "")

srv = server.construire_serveur(config.charger())
base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.2)

t = tour(base, confiance["id"], "Appelle faux__lire_note")
envoyes = [o["function"]["name"] for o in corps_recus[0].get("tools") or []]
verifier("le tour finit sans erreur", t.get("erreur") is None, t.get("erreur"))
verifier("le modèle reçoit les outils natifs et ceux du serveur coché",
         envoyes == ["lire", "ecrire", "terminal", "faux__lire_note", "faux__envoyer",
                     "lancer-et-reveiller__lancer_et_reveiller", "lancer-et-reveiller__surveiller_ci"], f"{envoyes}")
avis = " ".join(t.get("avis") or [])
verifier("l'écran dit la liste exacte des outils MCP envoyés",
         "Outils MCP envoyés au modèle : faux__lire_note, faux__envoyer, "
         "lancer-et-reveiller__lancer_et_reveiller, lancer-et-reveiller__surveiller_ci." in avis, avis)
verifier("lecture déclarée, niveau Confiance : accordée, le résultat revient",
         'lire_note {"nom": "n"}' in (t.get("reponse") or ""), t.get("reponse"))
# Constat du 2026-11-17 (qwen3.8-27b sur ia) : les outils partaient, mais le
# message système disait « tu n'as pas d'outils » — le modèle obéissait.
from obsia_ui import memoire  # noqa: E402
verifier("outils natifs et MCP : le message système ne dit plus « pas d'outils »",
         "pas d'outils" not in systeme_recu() and systeme_recu().startswith(memoire.CONSIGNE_AVEC_OUTILS),
         systeme_recu()[:160])

corps_recus.clear()
t = tour(base, autonome["id"], "Appelle faux__envoyer", pendant=attendre_puis(refuser_la_demande))
verifier("non déclaré, niveau Autonome : la demande se pose quand même",
         vue.get("statut") == "en_attente", f"{vue}")
verifier("refusé : le serveur n'est pas appelé, le modèle lit un refus",
         "Refusé" in (t.get("reponse") or "") and "envoyer {" not in (t.get("reponse") or ""), t.get("reponse"))

corps_recus.clear()
t = tour(base, sans["id"], "Appelle faux__lire_note")
envoyes = [o["function"]["name"] for o in corps_recus[0].get("tools") or []]
verifier("une version sans MCP n'envoie que les outils natifs, et celui de l'interface",
         envoyes == ["lire", "ecrire", "terminal", "lancer-et-reveiller__lancer_et_reveiller", "lancer-et-reveiller__surveiller_ci"], f"{envoyes}")
verifier("… et ne dit rien des MCP", "MCP" not in " ".join(t.get("avis") or []), t.get("avis"))
verifier("outils natifs seuls : la consigne dit aussi qu'il a des outils",
         systeme_recu().startswith(memoire.CONSIGNE_AVEC_OUTILS), systeme_recu()[:160])
verifier("… sans la précision réservée aux MCP seuls",
         not systeme_recu().startswith(memoire.CONSIGNE_MCP_SEULS), systeme_recu()[:300])

# Retour de l'utilisateur (2026-11-17) : cocher un MCP suffit, sans la case
# « outils du harnais » — et ne donne alors QUE les outils MCP, jamais écrire
# ni le terminal en douce.
corps_recus.clear()
t = tour(base, seuls["id"], "Appelle faux__lire_note")
envoyes = [o["function"]["name"] for o in corps_recus[0].get("tools") or []]
verifier("un MCP coché sans la case : le modèle ne reçoit que les outils MCP",
         envoyes == ["faux__lire_note", "faux__envoyer"], f"{envoyes}")
verifier("… et l'appel aboutit", 'lire_note {"nom": "n"}' in (t.get("reponse") or ""), t.get("reponse"))
verifier("MCP seuls : la consigne dit qu'il a des outils, et qu'il n'a ni fichiers ni terminal à lui",
         systeme_recu().startswith(memoire.CONSIGNE_MCP_SEULS), systeme_recu()[:300])

corps_recus.clear()
t = tour(base, aucun["id"], "Bonjour")
verifier("ni case ni MCP : aucun outil envoyé", not corps_recus[0].get("tools"), f"{corps_recus[0].get('tools')}")
verifier("… et la consigne « pas d'outils » reste",
         systeme_recu().startswith(memoire.CONSIGNE_SANS_OUTILS), systeme_recu()[:160])

# Accès par dossier (2026-12-26) : les serveurs d'une conversation suivent les règles.
t = tour(base, dans_le_coffre["id"], "Appelle range__lire_note")
verifier("sans règle, le serveur lit le coffre", 'lire_note {"nom": "n"}' in (t.get("reponse") or ""), t.get("avis"))
for chemin, attendu in (("PROJETS/reserve", "MCP non ouvert"), ("PROJETS/parti", "PROJETS/parti")):
    with open(os.path.join(donnees, "acces.json"), "w", encoding="utf-8") as f:
        json.dump({"regles": {chemin: {"defaut": "cache", "inode": os.stat(reserve).st_ino}}}, f)
    t = tour(base, dans_le_coffre["id"], "Appelle range__lire_note")
    verifier(f"règle sur « {chemin} » : le serveur ne lit plus rien, l'écran le dit",
             "lire_note {" not in (t.get("reponse") or "") and attendu in " ".join(t.get("avis") or []), t.get("avis"))
voisin = os.path.join(os.path.dirname(reserve), "voisin")
os.makedirs(voisin)
with open(os.path.join(donnees, "acces.json"), "w", encoding="utf-8") as f:
    json.dump({"regles": {"PROJETS/voisin": {"defaut": "cache", "inode": os.stat(voisin).st_ino}}}, f)
for essai in ("premier", "second"):
    t = tour(base, dans_le_coffre["id"], "Appelle range__lire_note")
    verifier(f"règle inchangée, sur un autre dossier : le serveur répond ({essai} message)",
             'lire_note {"nom": "n"}' in (t.get("reponse") or ""), t.get("reponse"))
os.unlink(os.path.join(donnees, "acces.json"))

# Relecture de la PR 380 : une règle posée pendant que la demande attend vaut pour l'appel.
prudente = registre.creer("MCP du coffre, prudent", "assistant", "enregistre:loc", "m", niveau="prudent")
registre.regler_mcp(prudente["id"], ["range"])


def reserver_puis_accorder(id_session, dernier):
    p = dernier.get("permission") or {}
    if p.get("statut") != "en_attente":
        return False
    with open(os.path.join(donnees, "acces.json"), "w", encoding="utf-8") as f:
        json.dump({"regles": {"PROJETS/reserve": {"defaut": "cache", "inode": os.stat(reserve).st_ino}}}, f)
    requete("POST", f"{base}/sessions/{id_session}/permission", {"id": p["id"], "accepte": True})
    return True


t = tour(base, prudente["id"], "Appelle range__lire_note", pendant=attendre_puis(reserver_puis_accorder))
verifier("règle posée pendant la question : le serveur déjà ouvert n'est pas appelé",
         "lire_note {" not in (t.get("reponse") or "") and "ont changé" in (t.get("reponse") or ""), t.get("reponse"))
os.unlink(os.path.join(donnees, "acces.json"))

# Relecture #235 : un serveur qui s'ouvre sans publier d'outil laisse une
# boîte non nulle mais vide — la consigne ne doit pas promettre d'outils.
corps_recus.clear()
t = tour(base, vide["id"], "Bonjour")
verifier("MCP coché qui ne publie aucun outil : la boîte s'est bien ouverte, vide",
         "Outils MCP envoyés au modèle : aucun." in " ".join(t.get("avis") or []), t.get("avis"))
verifier("MCP coché qui ne publie aucun outil : aucun outil envoyé",
         not corps_recus[0].get("tools"), f"{corps_recus[0].get('tools')}")
verifier("… et la consigne « pas d'outils » reste",
         systeme_recu().startswith(memoire.CONSIGNE_SANS_OUTILS), systeme_recu()[:160])

print(f"\n{'Tranche 4 MCP (session) : tout passe' if not echecs else f'{echecs} échec(s).'}")
srv.shutdown()
sys.exit(1 if echecs else 0)
