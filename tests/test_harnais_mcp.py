"""MCP pour modèles directs — tranche 4 : les outils MCP dans la boucle du harnais.

Ce que ce fichier prouve, et rien de plus :

- la carte part au modèle **avec** les trois outils natifs, et seulement les
  outils des serveurs remis à la boucle ;
- chaque appel MCP passe par **un seul** point de décision, avec la classe que
  la fiche déclare pour cet outil (non déclaré par défaut) ; refusé, il ne
  touche pas le serveur ;
- le résultat suit les règles des outils natifs : masqué vers un modèle
  distant, compté dans le même plafond, une trace par appel ;
- un serveur qui tombe en plein tour rend une erreur au modèle, le tour continue.

Le branchement dans une session réelle : `tests/test_harnais_mcp_session.py`.
"""
import json
import os
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import client_mcp, harnais, mcp  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402

FAUX = os.path.join(RACINE, "tests", "faux_serveur_mcp.py")
echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


class Scenario:
    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.outils_vus = []

    def repondre(self, prompt_systeme, instruction, historique=None, outils=None, suite=None):
        self.outils_vus.append([o["function"]["name"] for o in outils or []])
        self.suite = suite
        for m in (self.reponses.pop(0) if self.reponses else [Morceau(type="reponse", texte="fin")]):
            yield m


def appel(nom, arguments, ident="c1"):
    return Morceau(type="appel", texte="", donnees={"appels": [
        {"id": ident, "nom": nom, "arguments": json.dumps(arguments)}]})


serveur = mcp.ServeurMcp(nom="faux", description="", transport="stdio", permission="normal",
                         lancement={}, classes={"lire_note": "mcp_lecture"})


def outils(decider, mode="normal"):
    client = client_mcp.ouvrir("faux", {"type": "stdio", "command": sys.executable, "args": [FAUX, mode]}, confinement=client_mcp.HORS_BAC)
    return harnais.OutilsMcp.ouvrir_avec({"faux": (serveur, client)}, decider)


decisions = []


def accorder(demande, categorie):
    decisions.append((demande, categorie))
    return True


# --- la carte et la décision -------------------------------------------------
boite = outils(accorder)
modele = Scenario([[appel("faux__lire_note", {"nom": "n"})], [appel("faux__envoyer", {"texte": "t"}, "c2")]])
rendus = list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/", mcp=boite))
boite.fermer()
verifier("la carte part avec les outils natifs",
         modele.outils_vus[0] == ["lire", "ecrire", "terminal", "faux__lire_note", "faux__envoyer"],
         f"{modele.outils_vus[0]}")
verifier("chaque appel MCP passe une fois par la décision", len(decisions) == 2, f"{decisions}")
verifier("… avec la classe de la fiche", decisions[0][1] == "mcp_lecture", f"{decisions[0][1]}")
verifier("… et non déclaré pour un outil que la fiche ne classe pas",
         decisions[1][1] == "mcp_non_declare", f"{decisions[1][1]}")
verifier("la demande nomme le serveur et l'outil",
         "faux" in decisions[0][0]["toolCall"]["title"] and "lire_note" in decisions[0][0]["toolCall"]["title"])
resultats = [m["content"] for m in modele.suite if m.get("role") == "tool"]
verifier("le résultat du serveur revient au modèle", resultats[:1] == ['lire_note {"nom": "n"}'], f"{resultats}")
traces = [m.donnees for m in rendus if m.type == "outil" and (m.donnees or {}).get("harnais")]
verifier("une trace par appel MCP, avec l'outil et son issue",
         [(t["nom"], t["issue"]) for t in traces] == [("faux__lire_note", "fait"), ("faux__envoyer", "fait")],
         f"{traces}")

# --- refus : le serveur n'est pas touché -------------------------------------
boite = outils(lambda d, c: False, mode="env")
modele = Scenario([[appel("faux__lire_note", {"nom": "n"})]])
rendus = list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/", mcp=boite))
boite.fermer()
rendu = [m["content"] for m in modele.suite if m.get("role") == "tool"][0]
verifier("refusé : le modèle lit un refus, pas la réponse du serveur",
         rendu.startswith("Refusé") and "PATH" not in rendu, rendu)

# --- masquage et plafond -----------------------------------------------------
jeton = "ghp_A1b2C3d4E5f6G7h8I9j0KlMnOpQr"
boite = outils(accorder)
modele = Scenario([[appel("faux__lire_note", {"nom": jeton})]])
list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/", mcp=boite, masquer=True))
rendu = [m["content"] for m in modele.suite if m.get("role") == "tool"][0]
verifier("masqué vers un modèle distant", jeton not in rendu, rendu)
modele = Scenario([[Morceau(type="appel", texte="", donnees={"appels": [
    {"id": f"c{i}", "nom": "faux__lire_note", "arguments": json.dumps({"nom": f"n{i}"})} for i in range(5)]})]])
decisions.clear()
list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/", mcp=boite, plafond=3))
boite.fermer()
verifier("le même plafond compte les appels MCP", len(decisions) == 3, f"{len(decisions)}")

# --- un outil inconnu, un serveur qui tombe ----------------------------------
boite = outils(accorder, mode="meurt_appel")
modele = Scenario([[appel("faux__lire_note", {})], [appel("autre__x", {}, "c2")]])
list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/", mcp=boite))
boite.fermer()
rendus_outils = [m["content"] for m in modele.suite if m.get("role") == "tool"]
verifier("un serveur tombé rend une erreur au modèle, le tour continue",
         len(rendus_outils) == 2 and rendus_outils[0].startswith("Erreur") and "faux" in rendus_outils[0],
         f"{rendus_outils}")
verifier("un serveur absent de la carte est un outil inconnu",
         rendus_outils[1].startswith("Erreur") and "inconnu" in rendus_outils[1], f"{rendus_outils}")

# --- MCP sans les outils natifs (retour du 2026-11-17) ------------------------
boite = outils(accorder)
modele = Scenario([[appel("terminal", {"commande": "id"})]])
list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/", mcp=boite, natifs=False))
boite.fermer()
verifier("sans les natifs, la carte n'a que les outils MCP",
         modele.outils_vus[0] == ["faux__lire_note", "faux__envoyer"], f"{modele.outils_vus[0]}")
rendu = [m["content"] for m in modele.suite if m.get("role") == "tool"][0]
verifier("… et un outil natif appelé quand même est inconnu", "inconnu" in rendu, rendu)

# --- sans MCP : rien ne change -----------------------------------------------
modele = Scenario([[Morceau(type="reponse", texte="ok")]])
list(harnais.boucle(modele, "s", "i", [], lambda d: True, "/"))
verifier("sans MCP, la carte reste les trois outils natifs",
         modele.outils_vus[0] == ["lire", "ecrire", "terminal"], f"{modele.outils_vus}")

print(f"\n{'Tranche 4 MCP (harnais) : tout passe' if not echecs else f'{echecs} échec(s).'}")
sys.exit(1 if echecs else 0)
