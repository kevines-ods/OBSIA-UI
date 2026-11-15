"""Harnais d'outils — tranche H1 : lire, de bout en bout (2026-11-15).

Un modèle direct (API compatible OpenAI) n'a aucun outil : l'interface lui en
donne. Ce que cette suite prouve, pour l'outil « lire » :

  1. le fournisseur envoie `tools` quand on lui en donne, rien sinon, et rend
     les appels du flux assemblés (morceaux de `tool_calls` recollés) ;
  2. la boucle du harnais passe chaque appel par la décision (`demander`, la
     même que pour un agent ACP), lit, renvoie le résultat au modèle, et
     relance jusqu'à une réponse sans appel ;
  3. un chemin secret est refusé même si la décision l'accorde ; une lecture
     refusée n'ouvre rien ; un appel mal formé ne pose aucune question ;
  4. la lecture est bornée, et la troncature est dite ;
  5. le modèle ne reçoit jamais le niveau.
"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import harnais  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402
from obsia_ui.providers.openai_compat import OpenAICompatProvider  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


# --- 1. le fournisseur : `tools` envoyé, appels assemblés --------------------
corps_recus = []


class FauxAvecOutils(BaseHTTPRequestHandler):
    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        corps_recus.append(corps)
        morceaux = [
            {"choices": [{"delta": {"content": "Je lis. "}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a1", "type": "function",
                                                    "function": {"name": "lire", "arguments": "{\"chem"}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "in\": \"x.md\"}"}}]}}]},
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for m in morceaux:
            self.wfile.write(f"data: {json.dumps(m)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


class FauxIndexBizarre(FauxAvecOutils):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        m = {"choices": [{"delta": {"tool_calls": [
            {"index": "x", "function": {"name": "lire", "arguments": "{}"}},
            {"function": {"name": "lire", "arguments": "{}"}}]}}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(f"data: {json.dumps(m)}\n\ndata: [DONE]\n\n".encode())


serveur = HTTPServer(("127.0.0.1", 0), FauxAvecOutils)
threading.Thread(target=serveur.serve_forever, daemon=True).start()
f = OpenAICompatProvider(f"http://127.0.0.1:{serveur.server_address[1]}/v1", "", "m", cle_requise=False)

rendus = list(f.repondre("sys", "lis x.md", outils=harnais.OUTILS, suite=[{"role": "tool", "tool_call_id": "z", "content": "r"}]))
verifier("`tools` part quand on en donne", corps_recus[-1].get("tools") == harnais.OUTILS, corps_recus[-1].get("tools"))
verifier("la suite part après l'instruction", corps_recus[-1]["messages"][-1] == {"role": "tool", "tool_call_id": "z", "content": "r"},
         corps_recus[-1]["messages"][-1])
appels = [m for m in rendus if m.type == "appel"]
verifier("un seul morceau d'appel, assemblé", len(appels) == 1 and appels[0].donnees["appels"] == [
    {"id": "a1", "nom": "lire", "arguments": "{\"chemin\": \"x.md\"}"}], [m.donnees for m in appels])
verifier("le texte reste du texte", [m.texte for m in rendus if m.type == "reponse"] == ["Je lis. "])
list(f.repondre("sys", "bonjour"))
verifier("sans outils, aucun `tools`", "tools" not in corps_recus[-1], list(corps_recus[-1]))
serveur.shutdown()

bizarre = HTTPServer(("127.0.0.1", 0), FauxIndexBizarre)
threading.Thread(target=bizarre.serve_forever, daemon=True).start()
fb = OpenAICompatProvider(f"http://127.0.0.1:{bizarre.server_address[1]}/v1", "", "m", cle_requise=False)
try:
    rendus = list(fb.repondre("sys", "i", outils=harnais.OUTILS))
    recus = [a for m in rendus if m.type == "appel" for a in m.donnees["appels"]]
    verifier("un index invalide ne fait pas tomber le tour", len(recus) == 2, recus)
    verifier("chaque appel a un identifiant, même absent du flux",
             all(a["id"] for a in recus) and len({a["id"] for a in recus}) == 2, recus)
except Exception as exc:  # noqa: BLE001
    verifier("un index invalide ne fait pas tomber le tour", False, repr(exc))
bizarre.shutdown()


# --- 2 à 5. la boucle, avec un fournisseur scénarisé -------------------------
class Scenario:
    """Rend, à chaque appel de `repondre`, la réponse suivante du scénario ;
    garde ce qu'on lui a envoyé."""

    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.recus = []

    def repondre(self, prompt_systeme, instruction, historique=None, outils=None, suite=None):
        self.recus.append({"outils": outils, "suite": [dict(m) for m in (suite or [])]})
        for m in self.reponses.pop(0):
            yield m


def appel(chemin=None, brut=None, ident="c1"):
    arguments = brut if brut is not None else json.dumps({"chemin": chemin})
    return Morceau(type="appel", texte="", donnees={"appels": [{"id": ident, "nom": "lire", "arguments": arguments}]})


base = os.path.realpath(tempfile.mkdtemp(prefix="obsia-harnais-"))
coffre = os.path.join(base, "coffre")
os.makedirs(os.path.join(coffre, "0-PROJETS", "demo"))
note = os.path.join(coffre, "0-PROJETS", "demo", "demo — résumé.md")
open(note, "w", encoding="utf-8").write("Le mot de passe du jour est banane.")
gros = os.path.join(coffre, "gros.txt")
open(gros, "w").write("x" * (harnais.LIMITE_LECTURE + 5000))

demandes = []


def accorder(demande):
    demandes.append(demande)
    return True


def refuser(demande):
    demandes.append(demande)
    return False


def resultat(scenario, rang=1):
    return scenario.recus[rang]["suite"][-1]["content"]


# 2. bout à bout
s = Scenario([[appel("0-PROJETS/demo/demo — résumé.md")], [Morceau(type="reponse", texte="Banane.")]])
rendus = list(harnais.boucle(s, "sys", "lis la note", [], accorder, coffre))
verifier("l'outil est offert au modèle", s.recus[0]["outils"] == harnais.OUTILS)
verifier("la demande a la forme ACP (lecture, chemin absolu)",
         demandes[-1]["toolCall"]["kind"] == "read" and demandes[-1]["toolCall"]["locations"] == [{"path": note}],
         demandes[-1])
verifier("… et offre un accord valable une fois",
         any(o.get("kind") == "allow_once" for o in demandes[-1]["options"]), demandes[-1]["options"])
verifier("le contenu revient au modèle", "banane" in resultat(s), resultat(s))
verifier("l'appel précède son résultat", s.recus[1]["suite"][0]["role"] == "assistant"
         and s.recus[1]["suite"][0]["tool_calls"][0]["id"] == "c1", s.recus[1]["suite"])
verifier("la réponse finale sort", [m.texte for m in rendus if m.type == "reponse"] == ["Banane."])
verifier("aucun morceau d'appel brut ne sort", not [m for m in rendus if m.type == "appel"])

# 3. refus
demandes.clear()
s = Scenario([[appel(os.path.expanduser("~/.ssh/id_rsa"))], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("un secret est refusé même accordé", resultat(s).startswith("Refusé") and "BEGIN" not in resultat(s), resultat(s))

s = Scenario([[appel("0-PROJETS/demo/demo — résumé.md")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], refuser, coffre))
verifier("une lecture refusée n'ouvre rien", resultat(s).startswith("Refusé") and "banane" not in resultat(s), resultat(s))

demandes.clear()
s = Scenario([[appel(brut="{pas du json")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("un appel mal formé : erreur rendue, aucune question", resultat(s).startswith("Erreur") and not demandes,
         (resultat(s), demandes))

s = Scenario([[Morceau(type="appel", texte="", donnees={"appels": [{"id": "c1", "nom": "effacer", "arguments": "{}"}]})],
              [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("un outil inconnu : erreur rendue", resultat(s).startswith("Erreur"), resultat(s))

s = Scenario([[appel("0-PROJETS/demo/absent.md")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("un fichier absent : erreur rendue", resultat(s).startswith("Erreur"), resultat(s))
verifier("… avec les fichiers du dossier, pour corriger le chemin", "demo — résumé.md" in resultat(s), resultat(s))
open(os.path.join(coffre, "0-PROJETS", "demo", ".cache"), "w").write("x")
s = Scenario([[appel("0-PROJETS/demo/absent.md")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("… sans les éléments cachés", ".cache" not in resultat(s), resultat(s))
s = Scenario([[appel("0-PROJETS/nulle-part/absent.md")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("un dossier absent : erreur sans liste", resultat(s).startswith("Erreur") and "Fichiers" not in resultat(s), resultat(s))
hors = os.path.join(base, "hors-coffre")
os.makedirs(hors)
open(os.path.join(hors, "prive.txt"), "w").write("x")
s = Scenario([[appel(os.path.join(hors, "absent.md"))], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("hors du coffre, aucun nom de fichier ne part", "prive.txt" not in resultat(s), resultat(s))

# 4. borne
s = Scenario([[appel("gros.txt")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
verifier("la lecture est bornée et la troncature dite",
         len(resultat(s)) < harnais.LIMITE_LECTURE + 500 and "tronqué" in resultat(s), len(resultat(s)))

# 5. le niveau ne part jamais
s = Scenario([[appel("0-PROJETS/demo/demo — résumé.md")], [Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(s, "sys", "i", [], accorder, coffre))
envoye = json.dumps(s.recus, ensure_ascii=False).lower()
verifier("le modèle ne reçoit jamais le niveau",
         not any(n in envoye for n in ("prudent", "confiance", "autonome", "dangereux", "niveau")), envoye[:300])

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
