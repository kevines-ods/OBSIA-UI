"""Bornes des résultats MCP et des comptes rendus de sous-agent.

Ce que ce fichier prouve, et rien de plus :

- l'aide commune `bornes.tronquer` coupe en tête 3/4 + queue 1/4, mentionne
  les caractères tronqués, et ne touche pas un texte sous la borne ;
- le résultat MCP est borné à `OBSIA_UI_LIMITE_MCP` (défaut 16 000) au point
  unique qui alimente le modèle ;
- le compte rendu de sous-agent rendu au parent est borné à
  `OBSIA_UI_LIMITE_SOUS_AGENT` (défaut 8 000), et la **même** version tronquée
  part à l'agent (retour) et à l'écran (carte) — pas de coupe d'un seul côté ;
- le réglage depuis l'écran (tranche 2b) : `bornes.json` dans le dossier de
  données, niveaux Serré/Normal/Large et Personnalisé (1 000 – 64 000,
  le reste refusé sans rien écrire), lu **une fois** au début du tour —
  jamais au milieu.
"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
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


# --- le réglage depuis l'écran (tranche 2b) : bornes.json ---------------

_tmp_reglage = tempfile.mkdtemp(prefix="obsia-ui-bornes-reglage-")
registre = bornes.Registre(_tmp_reglage)

verifier("réglage : sans fichier, rien à lire", registre.lire() == {})
with open(registre.chemin, "w", encoding="utf-8") as _f:
    _f.write("{ illisible")
verifier("réglage : fichier illisible, sans planter", registre.lire() == {})
with open(registre.chemin, "w", encoding="utf-8") as _f:
    _f.write("[1, 2]")
verifier("réglage : fichier qui n'est pas un objet, sans planter", registre.lire() == {})
os.unlink(registre.chemin)

for _niveau, _attendu in [("serre", (8000, 4000)), ("normal", (16000, 8000)),
                          ("large", (32000, 16000))]:
    verifier(f"niveau {_niveau} : {_attendu[0]} / {_attendu[1]}",
             bornes.valeurs({"niveau": _niveau}) == _attendu, f"{bornes.valeurs({'niveau': _niveau})!r}")
verifier("niveau personnalisé dans la plage",
         bornes.valeurs({"niveau": "personnalise", "mcp": 20000, "sous_agent": 10000}) == (20000, 10000))
for _mauvais in [{"niveau": "aucune-coupe"},
                 {"niveau": "personnalise", "mcp": 999, "sous_agent": 4000},
                 {"niveau": "personnalise", "mcp": 64001, "sous_agent": 4000},
                 {"niveau": "personnalise", "mcp": 20000},
                 {"niveau": "personnalise", "mcp": True, "sous_agent": 4000},
                 {}, "pas un objet"]:
    verifier(f"réglage lu hors règles : rien — {str(_mauvais)[:40]}",
             bornes.valeurs(_mauvais) is None, f"{bornes.valeurs(_mauvais)!r}")

for _refus in [{"niveau": "aucune-coupe"},
               {"niveau": "personnalise", "mcp": 999, "sous_agent": 4000},
               {"niveau": "personnalise", "mcp": 64001, "sous_agent": 4000},
               {"niveau": "personnalise", "mcp": 20000},
               {"niveau": "normal", "inconnu": 1}, {}]:
    _refuse = False
    try:
        registre.enregistrer(_refus)
    except bornes.ReglageRefuse:
        _refuse = True
    verifier(f"enregistrement refusé : {str(_refus)[:40]}",
             _refuse and not os.path.exists(registre.chemin),
             f"refusé : {_refuse}, écrit : {os.path.exists(registre.chemin)}")

propres = registre.enregistrer({"niveau": "personnalise", "mcp": 20000, "sous_agent": 10000})
verifier("enregistrement : le réglage est renvoyé tel qu'écrit",
         propres == {"niveau": "personnalise", "mcp": 20000, "sous_agent": 10000}, f"{propres!r}")
verifier("bornes.json en 600", (os.stat(registre.chemin).st_mode & 0o777) == 0o600,
         oct(os.stat(registre.chemin).st_mode))

# Prise d'effet au tour suivant, jamais au milieu : `activer` lit une fois,
# ce qui est en service ne bouge plus même si le fichier change dessous.
bornes.desactiver()
with _avec_env("OBSIA_UI_LIMITE_MCP", "12000"), _avec_env("OBSIA_UI_LIMITE_SOUS_AGENT", "6000"):
    bornes.activer(_tmp_reglage)
    verifier("réglage enregistré : l'emporte sur l'environnement au tour suivant",
             (bornes.limite_mcp(), bornes.limite_sous_agent()) == (20000, 10000),
             f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
    with open(registre.chemin, "w", encoding="utf-8") as _f:
        json.dump({"niveau": "serre"}, _f)
    verifier("le tour en cours ne voit pas le fichier changer dessous",
             (bornes.limite_mcp(), bornes.limite_sous_agent()) == (20000, 10000),
             f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
    bornes.activer(_tmp_reglage)
    verifier("au tour suivant, le nouveau réglage s'applique",
             (bornes.limite_mcp(), bornes.limite_sous_agent()) == (8000, 4000),
             f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
    os.unlink(registre.chemin)
    bornes.activer(_tmp_reglage)
    verifier("sans fichier : l'environnement fait foi",
             (bornes.limite_mcp(), bornes.limite_sous_agent()) == (12000, 6000),
             f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
    with open(registre.chemin, "w", encoding="utf-8") as _f:
        _f.write("{ illisible")
    bornes.activer(_tmp_reglage)
    verifier("fichier illisible : l'environnement fait foi, sans planter",
             (bornes.limite_mcp(), bornes.limite_sous_agent()) == (12000, 6000),
             f"{bornes.limite_mcp()} / {bornes.limite_sous_agent()}")
bornes.desactiver()
shutil.rmtree(_tmp_reglage, ignore_errors=True)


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


def _compte_rendu(texte: str, pupitre=None, demande=None):
    """Fait partir un compte rendu de bout en bout, sans vrai modèle. Renvoie
    ``(texte rendu au parent, carte posée)``.

    ``pupitre`` et ``demande`` sont injectables : le dossier de données du
    pupitre (donc le compte rendu intégral) et l'id de la demande sont ceux de
    la demande réelle."""
    if pupitre is None:
        pupitre = sous_agents.Pupitre(
            dossier_donnees=tempfile.mkdtemp(prefix="obsia-ui-compte-rendu-"))
    if demande is None:
        demande = {"id": "test-0000000001",
                  "arret": threading.Event(), "ecritures": [], "etat": None}
    captures: list[dict] = []

    def poser_carte(carte: dict) -> None:
        captures.append(dict(carte))

    fournisseur = _FournisseurGrand(texte)
    lancer = lambda dossier, version_id, demande=None: (fournisseur, "ps", "instr")
    texte_retourne = pupitre._executer(demande, {"nom": "test"}, "v1", poser_carte, lancer)
    return texte_retourne, captures[-1]


rendu_grand, carte_grand = _compte_rendu("S" * 10000)
verifier("compte rendu sous-agent grand : borné dans la carte",
         len(carte_grand["compte_rendu"]) < 10000, f"{len(carte_grand['compte_rendu'])}")
verifier("compte rendu sous-agent grand : mention du compte rendu intégral",
         "compte rendu intégral" in carte_grand["compte_rendu"], f"{carte_grand['compte_rendu']!r}")
verifier("compte rendu sous-agent grand : tête conservée",
         carte_grand["compte_rendu"].startswith("S" * 6000), f"{carte_grand['compte_rendu'][:30]!r}")
verifier("même version tronquée : agent (retour) == écran (carte)",
         rendu_grand == carte_grand["compte_rendu"], f"{rendu_grand!r} vs {carte_grand['compte_rendu']!r}")

rendu_petit, carte_petit = _compte_rendu("P" * 1000)
verifier("la carte dit la coupe, et seulement quand il y en a une (O2)",
         carte_grand.get("tronque") is True and "tronque" not in carte_petit, f"{carte_petit!r}")
verifier("compte rendu sous-agent petit (sous la borne) : inchangé",
         rendu_petit == "P" * 1000 and carte_petit["compte_rendu"] == "P" * 1000,
         f"{rendu_petit!r} / {carte_petit['compte_rendu']!r}")

# --- le compte rendu intégral est rangé dans un fichier ---------------

# Au-delà de la borne : le texte intégral est écrit dans
# <dossier de données>/comptes-rendus/<id de la demande>.md (dossier créé
# s'il manque, même dossier que bilans.json), et la mention porte le chemin.
_tmp = tempfile.mkdtemp(prefix="obsia-ui-compte-rendu-")
demande_grand = {"id": "test-0000000001", "arret": threading.Event(),
                 "ecritures": [], "etat": None}
pupitre_grand = sous_agents.Pupitre(dossier_donnees=_tmp)
captures_grand: list[dict] = []
poser_carte_grand = lambda carte: captures_grand.append(dict(carte))
fournisseur_grand = _FournisseurGrand("S" * 10000)
lancer_grand = lambda dossier, version_id, demande=None: (fournisseur_grand, "ps", "instr")
rendu_fichier = pupitre_grand._executer(
    demande_grand, {"nom": "test"}, "v1", poser_carte_grand, lancer_grand)
carte_fichier = captures_grand[-1]
chemin_grand = os.path.join(_tmp, "comptes-rendus", "test-0000000001.md")
verifier("compte rendu intégral : fichier écrit au-delà de la borne",
         os.path.isfile(chemin_grand), f"{chemin_grand} absent")
verifier("compte rendu intégral : le fichier porte le texte intégral",
         os.path.isfile(chemin_grand)
         and open(chemin_grand, encoding="utf-8").read() == "S" * 10000,
         f"contenu divergent de {chemin_grand}")
verifier("compte rendu intégral : la mention porte le chemin",
         os.path.isfile(chemin_grand) and str(chemin_grand) in carte_fichier["compte_rendu"],
         f"{carte_fichier['compte_rendu']!r}")
verifier("compte rendu intégral : la mention garde le nombre de caractères tronqués",
         os.path.isfile(chemin_grand) and "car. tronqués" in carte_fichier["compte_rendu"],
         f"{carte_fichier['compte_rendu']!r}")
verifier("compte rendu intégral : version tronquée (agent == écran)",
         rendu_fichier == carte_fichier["compte_rendu"],
         f"{rendu_fichier!r} vs {carte_fichier['compte_rendu']!r}")

# Sous la borne : aucun fichier, texte inchangé, mention absente.
_tmp_sans = tempfile.mkdtemp(prefix="obsia-ui-compte-rendu-")
demande_sans = {"id": "test-0000000002", "arret": threading.Event(),
                "ecritures": [], "etat": None}
pupitre_sans = sous_agents.Pupitre(dossier_donnees=_tmp_sans)
captures_sans: list[dict] = []
poser_carte_sans = lambda carte: captures_sans.append(dict(carte))
fournisseur_sans = _FournisseurGrand("P" * 1000)
lancer_sans = lambda dossier, version_id, demande=None: (fournisseur_sans, "ps", "instr")
rendu_sans = pupitre_sans._executer(
    demande_sans, {"nom": "test"}, "v1", poser_carte_sans, lancer_sans)
carte_sans = captures_sans[-1]
dossier_comptes_rendus_sans = os.path.join(_tmp_sans, "comptes-rendus")
verifier("compte rendu intégral : aucun fichier sous la borne",
         not os.path.exists(dossier_comptes_rendus_sans),
         f"{dossier_comptes_rendus_sans} a été créé")
verifier("compte rendu intégral : texte sous la borne inchangé, pas de mention",
         rendu_sans == "P" * 1000 and carte_sans["compte_rendu"] == "P" * 1000,
         f"{rendu_sans!r} / {carte_sans['compte_rendu']!r}")

# Écriture impossible (dossier non inscriptible) : pas d'exception, la carte
# « terminé » est toujours posée, et la mention retombe sur l'ancienne note.
# On simule l'échec en posant un **fichier** `comptes-rendus` là où un dossier
# doit être créé : `os.makedirs(exist_ok=True)` lève alors `FileExistsError`
# (sous-classe de `OSError`), indépendamment des droits.
_tmp_panne = tempfile.mkdtemp(prefix="obsia-ui-compte-rendu-")
dossier_panne = os.path.join(_tmp_panne, "comptes-rendus")
with open(dossier_panne, "w") as _f:
    _f.write("un fichier, pas un dossier")
demande_panne = {"id": "test-0000000003", "arret": threading.Event(),
                 "ecritures": [], "etat": None}
pupitre_panne = sous_agents.Pupitre(dossier_donnees=_tmp_panne)
captures_panne: list[dict] = []
poser_carte_panne = lambda carte: captures_panne.append(dict(carte))
fournisseur_panne = _FournisseurGrand("S" * 10000)
lancer_panne = lambda dossier, version_id, demande=None: (fournisseur_panne, "ps", "instr")
rendu_panne = pupitre_panne._executer(
    demande_panne, {"nom": "test"}, "v1", poser_carte_panne, lancer_panne)
carte_panne = captures_panne[-1]
verifier("compte rendu intégral : dossier non inscriptible → carte terminée posée",
         carte_panne.get("statut") == "termine", f"{carte_panne!r}")
verifier("compte rendu intégral : dossier non inscriptible → pas d'exception, "
         "repli sur l'ancienne note",
         "le compte rendu intégral n'est pas conservé" in carte_panne["compte_rendu"]
         and "car. tronqués" in carte_panne["compte_rendu"]
         and f"compte rendu intégral : {dossier_panne}" not in carte_panne["compte_rendu"],
         f"{carte_panne['compte_rendu']!r}")
verifier("compte rendu intégral : dossier non inscriptible → pas de fichier créé",
         not os.path.isfile(os.path.join(_tmp_panne, "comptes-rendus",
                                        "test-0000000003.md")),
         f"un fichier a quand même été écrit")

shutil.rmtree(_tmp, ignore_errors=True)
shutil.rmtree(_tmp_sans, ignore_errors=True)
shutil.rmtree(_tmp_panne, ignore_errors=True)


# --- deux tours simultanés : chacun garde ses bornes (relecture 2b) ---
import threading as _threading
_tmp_conc = tempfile.mkdtemp(prefix="obsia-ui-bornes-conc-")
_reg_conc = bornes.Registre(_tmp_conc)
_reg_conc.enregistrer({"niveau": "large"})
_premier_actif, _second_fait, _vu = _threading.Event(), _threading.Event(), {}

def _tour_long():
    bornes.activer(_tmp_conc)
    _premier_actif.set()
    _second_fait.wait(5)
    _vu["premier"] = bornes.limite_mcp()

def _tour_court():
    _premier_actif.wait(5)
    _reg_conc.enregistrer({"niveau": "serre"})
    bornes.activer(_tmp_conc)
    _vu["second"] = bornes.limite_mcp()
    _second_fait.set()

_fils = [_threading.Thread(target=_tour_long), _threading.Thread(target=_tour_court)]
for _f in _fils: _f.start()
for _f in _fils: _f.join(10)
verifier("tour commencé en Large : un tour concurrent passé à Serré ne le coupe pas",
         _vu.get("premier") == 32000, f"{_vu!r}")
verifier("le tour suivant prend Serré", _vu.get("second") == 8000, f"{_vu!r}")
bornes.desactiver()
shutil.rmtree(_tmp_conc, ignore_errors=True)


print()
if echecs:
    print(f"{echecs} échec(s)")
else:
    print("OK — toutes les bornes des sorties d'outils passent.")
sys.exit(1 if echecs else 0)
