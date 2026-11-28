"""Harnais d'outils — tranche H5 : plafond, boucle, « continuer » et une trace
par appel (2026-11-15).

  1. chaque appel exécuté laisse une trace (outil, cible, issue) — plus
     seulement la dernière permission du tour ;
  2. le même appel répété s'arrête à la boucle (3 fois), avant le plafond ;
     au-delà du plafond (appels tous différents), rien ne s'exécute : 30 appels
     dans un message n'en font tourner que 25 ; une rafale d'appels mal formés
     atteint le plafond ;
  3. le tour arrêté le dit, le marque (pour « continuer ») et laisse dans sa
     réponse la liste des appels faits — le contexte du tour suivant.
"""
import json
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import harnais  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402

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

    def repondre(self, prompt_systeme, instruction, historique=None, outils=None, suite=None):
        for m in (self.reponses.pop(0) if self.reponses else [Morceau(type="reponse", texte="fin")]):
            yield m


coffre = os.path.realpath(tempfile.mkdtemp(prefix="obsia-plafond-"))
open(os.path.join(coffre, "a.md"), "w").write("contenu a")


def appels(n, arguments=None):
    return Morceau(type="appel", texte="", donnees={"appels": [
        {"id": f"c{i}", "nom": "lire", "arguments": arguments or json.dumps({"chemin": "a.md"})} for i in range(n)]})


def appels_variés(n):
    """n appels tous différents (pour le plafond, pas la boucle)."""
    return Morceau(type="appel", texte="", donnees={"appels": [
        {"id": f"c{i}", "nom": "lire", "arguments": json.dumps({"chemin": f"a-{i}.md"})} for i in range(n)]})


demandes = []


def accorder(d):
    demandes.append(d)
    return True


rendus = list(harnais.boucle(Scenario([[appels(1)], [Morceau(type="appel", texte="", donnees={"appels": [
    {"id": "x", "nom": "lire", "arguments": json.dumps({"chemin": "absent.md"})}]})]]), "s", "i", [], accorder, coffre))
traces = [m.donnees for m in rendus if m.type == "outil" and (m.donnees or {}).get("harnais")]
verifier("une trace par appel", len(traces) == 2, traces)
verifier("… avec l'outil, la cible et l'issue",
         traces[0].get("nom") == "lire" and traces[0].get("cible") == "a.md" and traces[0].get("issue") == "fait"
         and traces[1].get("issue") == "erreur", traces)

# La boucle : le même appel répété s'arrête avant le plafond, sans l'exécuter
# une troisième fois.
demandes.clear()
rendus = list(harnais.boucle(Scenario([[appels(30)]]), "s", "i", [], accorder, coffre, plafond=25))
traces = [m.donnees for m in rendus if m.type == "outil" and (m.donnees or {}).get("harnais") and not m.donnees.get("boucle")]
verifier("le même appel répété s'arrête à la boucle, pas au plafond",
         any((m.donnees or {}).get("boucle") for m in rendus if m.type == "outil")
         and len(demandes) == 2 and len(traces) == 2, (len(demandes), len(traces)))
verifier("la boucle se dit", any("Boucle détectée" in m.texte for m in rendus if m.type == "avis"))
fin = "".join(m.texte for m in rendus if m.type == "reponse")
verifier("la réponse garde la liste des appels faits", "lire a.md" in fin and "Appels faits (2)" in fin, fin[-300:])

demandes.clear()
rendus = list(harnais.boucle(Scenario([[appels_variés(30)]]), "s", "i", [], accorder, coffre, plafond=25))
traces = [m.donnees for m in rendus if m.type == "outil" and (m.donnees or {}).get("harnais") and not m.donnees.get("plafond")]
verifier("30 appels tous différents dans un message : 25 exécutés", len(demandes) == 25 and len(traces) == 25, (len(demandes), len(traces)))
verifier("le plafond se marque", any((m.donnees or {}).get("plafond") for m in rendus if m.type == "outil"))
verifier("… et se dit", any("Plafond" in m.texte for m in rendus if m.type == "avis"))
fin = "".join(m.texte for m in rendus if m.type == "reponse")
verifier("la réponse garde la liste des appels faits", "lire a-0.md" in fin and "25" in fin, fin[-300:])

# Revue H5 : la liste part masquée vers un modèle distant.
jeton = "ghp_A1b2C3d4E5f6G7h8I9j0KlMnOpQr"
rendus = list(harnais.boucle(Scenario([[appels(2, json.dumps({"chemin": jeton}))]]), "s", "i", [],
                             accorder, coffre, plafond=1, masquer=True))
fin = "".join(m.texte for m in rendus if m.type == "reponse")
verifier("distant : la liste du plafond part masquée", jeton not in fin and "[masqué" in fin, fin[-200:])
rendus = list(harnais.boucle(Scenario([[appels(2, json.dumps({"chemin": jeton}))]]), "s", "i", [],
                             accorder, coffre, plafond=1, masquer=False))
verifier("local : telle quelle", jeton in "".join(m.texte for m in rendus if m.type == "reponse"))

demandes.clear()
rafale = [[Morceau(type="appel", texte="", donnees={"appels": [
    {"id": f"c{i}", "nom": "lire", "arguments": f"{{cassé{i}"}]})] for i in range(30)]
rendus = list(harnais.boucle(Scenario(rafale), "s", "i", [], accorder, coffre, plafond=5))
verifier("une rafale d'appels mal formés atteint le plafond, sans question",
         any((m.donnees or {}).get("plafond") for m in rendus if m.type == "outil") and not demandes)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
