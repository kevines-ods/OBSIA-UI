"""Bornes des résultats MCP et des comptes rendus de sous-agent.

Ce que ce fichier prouve, et rien de plus :

- l'aide commune `bornes.tronquer` coupe en tête 3/4 + queue 1/4, mentionne
  les caractères tronqués, et ne touche pas un texte sous la borne ;
- le résultat MCP est borné à `OBSIA_UI_LIMITE_MCP` (défaut 16 000) au point
  unique qui alimente le modèle ;
- le compte rendu de sous-agent rendu au parent est borné à
  `OBSIA_UI_LIMITE_SOUS_AGENT` (défaut 8 000), et la **même** version tronquée
  part à l'agent (retour) et à l'écran (carte) — pas de coupe d'un seul côté.
"""
import contextlib
import os
import sys
import threading

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import bornes, harnais, mcp, sous_agents  # noqa: E402
from obsia_ui import client_mcp  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


# --- l'aide commune bornes.tronquer ----------------------------------

LONG = "T" * 20000  # 20 000 caractères
NOTE = "relancer l'outil avec un filtre ou relire la source"

tronque = bornes.tronquer(LONG, 16000, NOTE)
tete = 16000 * 3 // 4   # 12 000
queue = 16000 - tete    # 4 000
tronques = len(LONG) - tete - queue

verifier("sous la borne : inchangé", bornes.tronquer("court", 16000, NOTE) == "court")
verifier("vide : inchangé", bornes.tronquer("", 16000, NOTE) == "")
verifier("la tête est les 3/4 de la borne", tronque.startswith(LONG[:tete]), f"{tronque[:30]!r}")
verifier("la queue est les 1/4 de la borne", tronque.endswith(LONG[-queue:]), f"{tronque[-30:]!r}")
verifier("la mention porte le nombre de caractères tronqués",
         f"… {tronques} car. tronqués" in tronque, f"{tronque!r}")
verifier("la mention porte l'indice d'action", NOTE in tronque, f"{tronque!r}")
verifier("la mention est entre la tête et la queue",
         tronque.index("car. tronqués") > tete - 10
         and tronque.index("car. tronqués") < len(tronque) - queue, f"{tronque!r}")
verifier("le texte borné ne gonfle pas démesurément", len(tronque) <= 16000 + 200, f"{len(tronque)}")


# --- la lecture des bornes par l'environnement -----------------------

verifier("borne MCP par défaut 16 000", bornes.limite_mcp() == 16000, f"{bornes.limite_mcp()}")
verifier("borne sous-agent par défaut 8 000", bornes.limite_sous_agent() == 8000, f"{bornes.limite_sous_agent()}")


@contextlib.contextmanager
def _avec_env(var: str, valeur: str):
    ancien = os.environ.get(var)
    os.environ[var] = valeur
    yield
    if ancien is None:
        os.environ.pop(var, None)
    else:
        os.environ[var] = ancien


for var, valeur, lecture, attendu in [
    ("OBSIA_UI_LIMITE_MCP", "12000", bornes.limite_mcp, 12000),
    ("OBSIA_UI_LIMITE_SOUS_AGENT", "9000", bornes.limite_sous_agent, 9000),
    ("OBSIA_UI_LIMITE_MCP", "aberrant", bornes.limite_mcp, 16000),
    ("OBSIA_UI_LIMITE_MCP", "0", bornes.limite_mcp, 16000),
]:
    with _avec_env(var, valeur):
        verifier(f"{var}={valeur!r} → {attendu}", lecture() == attendu, f"{lecture()}")


# --- le résultat MCP est borné (OutilsMcp.executer) ------------------


class _ClientGrand(client_mcp.Client):
    """Un client qui rend un résultat de taille choisie, sans serveur réel."""

    def __init__(self, resultat: str):
        super().__init__("faux", 5.0)
        self._resultat = resultat

    def outils(self) -> list[dict]:
        return [{"name": "grand", "description": "rend beaucoup",
                "inputSchema": {"type": "object"}}]

    def appeler(self, outil: str, valeurs: dict) -> str:
        return self._resultat

    def fermer(self) -> None:
        pass


def _boite(resultat: str):
    serveur = mcp.ServeurMcp(nom="faux", description="", transport="stdio",
                             permission="normal", lancement={}, classes={})
    return harnais.OutilsMcp.ouvrir_avec(
        {"faux": (serveur, _ClientGrand(resultat))}, lambda demande, categorie: True)


res_grand = _boite("R" * 20000).executer("faux__grand", {})
verifier("résultat MCP grand : borné sous la taille brute", len(res_grand) < 20000, f"{len(res_grand)}")
verifier("résultat MCP grand : mention présente", "car. tronqués" in res_grand, f"{res_grand!r}")
verifier("résultat MCP grand : tête conservée", res_grand.startswith("R" * 12000), f"{res_grand[:30]!r}")
verifier("résultat MCP grand : queue conservée", res_grand.rstrip().endswith("R" * 4000), f"{res_grand[-30:]!r}")

res_petit = _boite("P" * 1000).executer("faux__grand", {})
verifier("résultat MCP petit (sous la borne) : inchangé", res_petit == "P" * 1000, f"{res_petit!r}")


# --- le compte rendu de sous-agent est borné (Pupitre._executer) -----


class _FournisseurGrand:
    """Un fournisseur qui rend une seule réponse de taille choisie."""

    def __init__(self, texte: str):
        self._texte = texte
        self.fermé = False

    def repondre(self, prompt_systeme, instruction, **kw):
        yield Morceau(type="reponse", texte=self._texte)

    def fermer(self) -> None:
        self.fermé = True


def _compte_rendu(texte: str):
    pupitre = sous_agents.Pupitre()
    captures: list[dict] = []

    def poser_carte(carte: dict) -> None:
        captures.append(dict(carte))

    demande = {"arret": threading.Event(), "ecritures": [], "etat": None}
    fournisseur = _FournisseurGrand(texte)
    lancer = lambda dossier, version_id, demande=None: (fournisseur, "ps", "instr")
    texte_retourne = pupitre._executer(demande, {"nom": "test"}, "v1", poser_carte, lancer)
    return texte_retourne, captures[-1]


rendu_grand, carte_grand = _compte_rendu("S" * 10000)
verifier("compte rendu sous-agent grand : borné dans la carte",
         len(carte_grand["compte_rendu"]) < 10000, f"{len(carte_grand['compte_rendu'])}")
verifier("compte rendu sous-agent grand : mention présente",
         "car. tronqués" in carte_grand["compte_rendu"], f"{carte_grand['compte_rendu']!r}")
verifier("compte rendu sous-agent grand : tête conservée",
         carte_grand["compte_rendu"].startswith("S" * 6000), f"{carte_grand['compte_rendu'][:30]!r}")
verifier("même version tronquée : agent (retour) == écran (carte)",
         rendu_grand == carte_grand["compte_rendu"], f"{rendu_grand!r} vs {carte_grand['compte_rendu']!r}")

rendu_petit, carte_petit = _compte_rendu("P" * 1000)
verifier("compte rendu sous-agent petit (sous la borne) : inchangé",
         rendu_petit == "P" * 1000 and carte_petit["compte_rendu"] == "P" * 1000,
         f"{rendu_petit!r} / {carte_petit['compte_rendu']!r}")


print()
if echecs:
    print(f"{echecs} échec(s)")
else:
    print("OK — toutes les bornes des sorties d'outils passent.")
sys.exit(1 if echecs else 0)
