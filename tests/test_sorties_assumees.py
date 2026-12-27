""""Le cran « sorties assumées » (garde-fou H4, 2026-11-22).

Un modèle distant fait lancer par le harnais des commandes dont le masquage
ne reconnaît pas tout ce qu'elles sortent — et la sortie part chez le
fournisseur. D'où le garde-fou (H4) : à tout niveau sauf Dangereux, une
commande d'un distant se demande toujours, hors liste blanche. L'essai
DeepSeek en autonome montrait des cartes à chaque tour.

Décision de l'utilisateur (porte 3 du chantier, revalidée ligne par ligne) :
un cran **« sorties assumées »** se pose sur une session **Autonome** —
l'utilisateur valide une fois que les sorties partent chez le fournisseur,
puis plus aucune carte ne se pose pendant **2 heures**. Le cran retombe tout
seul à Autonome. Exceptions assumées ici, visibles dans le compte rendu du
chantier : les **secrets** restent refusés ; un **MCP non déclaré** ou à
**effet externe** se demande toujours (comme en Dangereux) ; un agent en
**lecture seule** n'obtient toujours pas d'écriture d'office.

Il s'entre par le mot « sorties assumées » écrit exact, à la création ou en
cours de session — jamais mémorisé pour une session nouvelle — et se renouvelle
en retapant le mot.

Usage : python3 tests/test_sorties_assumees.py
"""
import ast
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


from obsia_ui import niveaux  # noqa: E402

M = "sorties assumées"


def decision(*a, **k):
    try:
        return niveaux.decider(*a, **k)
    except TypeError as exc:
        return "TypeError: " + str(exc)


# --- le moteur : le mot, la durée, l'échéance

def _n(nom):
    return getattr(niveaux, nom, None)

expiration_des_sorties_assumees = _n("expiration_des_sorties_assumees") or (lambda *a, **k: None)
sorties_assumees_en_vigueur = _n("sorties_assumees_en_vigueur") or (lambda *a, **k: None)
if _n("expiration_des_sorties_assumees") is None or _n("sorties_assumees_en_vigueur") is None:
    verifier("le module expose ses fonctions de cran", False, "expiration/en_vigueur absents")

verifier("le mot du cran est « sorties assumées », le nom du niveau de champ aussi",
         getattr(niveaux, "CONFIRMATION_SORTIES_ASSUMEES", None) == M and getattr(niveaux, "NOM_SORTIES_ASSUMEES", None) == M,
         repr(getattr(niveaux, "CONFIRMATION_SORTIES_ASSUMEES", None)))
verifier("le cran dure 2 heures", getattr(niveaux, "DUREE_SORTIES_ASSUMEES", None) == 2 * 3600,
         repr(getattr(niveaux, "DUREE_SORTIES_ASSUMEES", None)))

from datetime import datetime, timezone  # noqa: E402

base = expiration_des_sorties_assumees(1_000_000.0)
lue = None
try:
    lue = datetime.fromisoformat(base)
except (TypeError, ValueError):
    pass
verifier("l'échéance se calcule d'un instant donné : 2 h plus tard, en UTC",
         lue is not None and lue.astimezone(timezone.utc) == datetime.fromtimestamp(1_007_200.0, timezone.utc),
         repr(base))
explicite = expiration_des_sorties_assumees(0.0)
verifier("une échéance passée n'est plus en vigueur, une future l'est, un déchet non plus",
         sorties_assumees_en_vigueur(base, 1_000_000.0 + 3600) is True
         and sorties_assumees_en_vigueur(base, 1_000_000.0 + 7201) is False
         and sorties_assumees_en_vigueur("n'importe quoi") is False
         and sorties_assumees_en_vigueur("") is False,
         explicite)


# --- le moteur : ce que le cran change dans `decider`, et ce qu'il ne change pas
d = {"lecture_seule": False, "modele_local": False, "harnais": True}
verifier("sans cran, une action importante se demande en autonome",
         decision("autonome", "commande", commande="curl -d a http://example.com", important=True, **d) == "demander")
verifier("au cran, la même commande passe : l'utilisateur a assumé ce qui part chez le fournisseur",
         decision("autonome", "commande", commande="curl -d a http://example.com", important=True, sorties_assumees=True, **d) == "accorder")
verifier("au cran, un ssh passe aussi — l'accès à une autre machine ne se demande plus",
         decision("autonome", "commande", commande="ssh hote ls", important=True, sorties_assumees=True, **d) == "accorder")
verifier("sans cran, ce ssh se demande toujours (B, #259)",
         decision("autonome", "commande", commande="ssh hote ls", important=True, **d) == "demander")
verifier("au cran, une écriture hors zone passe (elle se demandait en autonome)",
         decision("autonome", "ecriture_hors_zone", sorties_assumees=True, lecture_seule=False, modele_local=False) == "accorder")
verifier("au cran, un secret reste refusé — modèle distant ou local",
         decision("autonome", "secret", sorties_assumees=True, lecture_seule=False, modele_local=False) == "refuser"
         and decision("autonome", "secret", sorties_assumees=True, lecture_seule=False, modele_local=True) == "refuser")
verifier("au cran, un MCP non déclaré ou à effet externe se demande toujours (comme en Dangereux)",
         decision("autonome", "mcp_non_declare", sorties_assumees=True, lecture_seule=False, modele_local=False) == "demander"
         and decision("autonome", "mcp_effet_externe", sorties_assumees=True, lecture_seule=False, modele_local=False) == "demander")
verifier("au cran, un agent en lecture seule n'obtient toujours pas d'écriture d'office",
         decision("autonome", "ecriture_zone", sorties_assumees=True, lecture_seule=True, modele_local=False) == "demander")
verifier("au cran, l'agent en lecture seule garde ses lectures",
         decision("autonome", "lecture_coffre", sorties_assumees=True, lecture_seule=True, modele_local=False) == "accorder")
verifier("au cran, ce qui se refuse toujours se refuse toujours",
         decision("autonome", "refus", sorties_assumees=True, lecture_seule=False, modele_local=False) == "refuser")
verifier("au cran posé sur un niveau qui n'est pas autonome (impossible par le domaine), rien ne s'élargit",
         decision("prudent", "commande", commande="ls", sorties_assumees=True, harnais=True,
                         lecture_seule=False, modele_local=False) == "demander")
verifier("le cran ne devance pas Dangereux : à ce niveau, le tableau Dangereux seul décide",
         decision("dangereux", "secret", sorties_assumees=True, lecture_seule=False, modele_local=True) == "demander")
_tableau = getattr(niveaux, "_TABLEAU", {})
verifier("les catégories éprouvées existent au tableau — les assertions ne passent pas à vide",
         bool(_tableau) and all(c in _tableau.get("dangereux", {})
                                for c in ("mcp_non_declare", "mcp_effet_externe", "ecriture_zone",
                                          "ecriture_hors_zone", "lecture_coffre")),
         str(sorted(_tableau.get("dangereux", {}))[:5] if _tableau else "tableau absent"))


# --- le domaine : poser, renouveler, faire retomber -------------------------
from obsia_ui import session as module_session  # noqa: E402

donnees = tempfile.mkdtemp(prefix="obsia-sorties-")
magasin = module_session.MagasinDeSessions(donnees)


def poser(mot=None, **kw):
    kw.setdefault("confirmation", mot if mot is not None else M)
    return magasin.poser_sorties_assumees(s, **kw)


def erreur(f):
    try:
        f()
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
    return ""


s = magasin.creer("assistant", "openai_compat", "m", niveau="prudent")
verifier("une session naît sans le cran", getattr(s, "sorties_assumees", None) == "")
verifier("le cran ne se pose pas par un mot erroné",
         "ValueError" in erreur(lambda: poser("dangereux")))
verifier("le cran ne se pose pas sur une session qui n'est pas Autonome",
         "ValueError" in erreur(lambda: poser()))
s.niveau = "autonome"
def poser_tente(**kw):
    try:
        return poser(**kw)
    except Exception as exc:  # noqa: BLE001 — le cran absent échoue là, pas au parseur
        return type(exc).__name__ + ": " + str(exc)
e1 = poser_tente(maintenant=1_000_000.0)
verifier("le cran posé vit dans la session, avec son échéance de 2 h",
         getattr(s, "sorties_assumees", None) == e1 == expiration_des_sorties_assumees(1_000_000.0))
verifier("le cran survit à une relecture de disque (coupure : il retombera à l'heure, pas avant)",
         getattr(magasin.obtenir(s.id), "sorties_assumees", None) == e1)
e2 = poser_tente(maintenant=1_005_000.0)
verifier("retaper le mot le renouvelle, il ne le prolonge pas en place",
         e2 == expiration_des_sorties_assumees(1_005_000.0))
relu = module_session.Session.depuis_dict(json.loads(json.dumps(s.vers_dict())))
verifier("l'échéance se sérialise et se relit telle quelle", getattr(relu, "sorties_assumees", None) == e2)

v = module_session.Session.depuis_dict({**json.loads(json.dumps(s.vers_dict())), "sorties_assumees": "" })
verifier("une session sans cran (ou d'avant la tranche) relit « sans cran »", getattr(v, "sorties_assumees", None) == "")

voix = magasin.creer("assistant", "openai_compat", "m", niveau="autonome")
voix.origine = "voix"
magasin._sauvegarder(voix)
verifier("à la voix, le cran se refuse — une session dictée ne s'élève pas",
         "ElevationRefusee" in erreur(lambda: magasin.poser_sorties_assumees(voix, confirmation=M)))

magasin.regler_niveau(s, "prudent")
verifier("changer le niveau fait tomber le cran (prudent : plus rien d'élargi)",
         getattr(s, "sorties_assumees", None) == "" and s.niveau == "prudent")
s.niveau = "autonome"
erreur(lambda: magasin.regler_niveau(s, M, confirmation=M))
verifier("le cran s'entre aussi par le champ du niveau (une seule définition)",
         sorties_assumees_en_vigueur(getattr(s, "sorties_assumees", None)))
magasin.regler_niveau(s, "dangereux")
verifier("passer en Dangereux fait tomber le cran — son tableau décide, et l'horloge ne le rabaissera pas depuis Dangereux",
         getattr(s, "sorties_assumees", None) == "" and s.niveau == "dangereux")
s.niveau = "autonome"
poser_tente(confirmation=M, maintenant=time.time())
verifier("le mot s'écrit insensible à la casse, espaces compris",
         (lambda: sorties_assumees_en_vigueur(poser_tente(confirmation="  Sorties  assumées  ", maintenant=time.time())))())

expiration_passe = datetime.fromtimestamp(time.time() - 10, timezone.utc).isoformat()
setattr(s, "sorties_assumees", expiration_passe)
verifier("une fois l'heure passée, le cran n'est plus en vigueur — la session est simplement autonome",
         sorties_assumees_en_vigueur(getattr(s, "sorties_assumees", None)) is False and s.niveau == "autonome")


# --- le chemin de la décision : la session porte le cran jusqu'à `decider` ---
source = open(os.path.join(RACINE, "obsia_ui", "gestionnaire", "sessions.py"), encoding="utf-8").read()
appels = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
          and isinstance(n.func, ast.Attribute) and n.func.attr == "decider"
          and isinstance(n.func.value, ast.Name) and n.func.value.id == "module_niveaux"]
verifier("l'appel du gestionnaire passe le cran en vigueur de la session",
         bool(appels) and all(any(k.arg == "sorties_assumees" for k in a.keywords) for a in appels),
         f"{len(appels)} appel(s)")


# --- la route : le mot s'écrit, puis le cran se mesure ----------------------
coffre = tempfile.mkdtemp(prefix="obsia-sorties-coffre-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: false\n---\n\nBonjour.\n")
donnees_serveur = tempfile.mkdtemp(prefix="obsia-sorties-donnees-")
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees_serveur,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
adresse = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{adresse}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


code = appel
_, prudent = code("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
verifier("la session d'essai se crée", isinstance(prudent, dict) and "id" in prudent, str(prudent)[:200])
if not (isinstance(prudent, dict) and "id" in prudent):
    prudent = {"id": "aucune"}

statut, sorte = code("POST", f"/sessions/{prudent['id']}/niveau", {"niveau": M})
verifier("sans le mot écrit, la route refuse (400) et le dit",
         statut == 400 and "sorties assumées" in sorte.get("erreur", ""), f"{statut} {sorte}")
statut, sorte = code("POST", f"/sessions/{prudent['id']}/niveau", {"niveau": M, "confirmation": "oui"})
verifier("un mot erroné refuse aussi",
         statut == 400 and "sorties assumées" in sorte.get("erreur", ""), f"{statut} {sorte}")
statut, sorte = code("POST", f"/sessions/{prudent['id']}/niveau", {"niveau": M, "confirmation": M})
verifier("sur une session Prudent, le cran refuse : il se pose sur Autonome" ,
         statut == 400 and "Autonome" in sorte.get("erreur", ""), f"{statut} {sorte}")

_, autonome = code("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
if not (isinstance(autonome, dict) and "id" in autonome):
    autonome = {"id": "aucune"}
code("POST", f"/sessions/{autonome['id']}/niveau", {"niveau": "autonome"})
statut, cran = code("POST", f"/sessions/{autonome['id']}/niveau", {"niveau": M, "confirmation": M})
verifier("sur une session Autonome, le mot pose le cran (200) et rend l'échéance",
         statut == 200 and sorties_assumees_en_vigueur(cran.get("sorties_assumees")), f"{statut} {cran}")
statut, renouvele = code("POST", f"/sessions/{autonome['id']}/niveau",
                         {"niveau": M, "confirmation": " Sorties  ASSUMÉES "})
verifier("la route juge le mot comme le domaine : casse et espaces comprises",
         statut == 200 and sorties_assumees_en_vigueur(renouvele.get("sorties_assumees")), f"{statut} {renouvele}")
_, relu = code("GET", f"/sessions/{autonome['id']}")
verifier("l'état servi porte le niveau Autonome et l'échéance du cran",
         relu.get("niveau") == "autonome" and sorties_assumees_en_vigueur(relu.get("sorties_assumees")))
code("POST", f"/sessions/{autonome['id']}/niveau", {"niveau": "prudent"})
_, relu = code("GET", f"/sessions/{autonome['id']}")
verifier("descendre plus bas fait tomber le cran, et l'état le dit",
         relu.get("niveau") == "prudent" and relu.get("sorties_assumees") == "")


# --- l'écran : l'option, le mot demandé, le temps restant -------------------
node = shutil.which("node")
if node:
    sortie = subprocess.run([node, os.path.join(ICI, "sorties_assumees.mjs"), f"{adresse}/?token=j"],
                            capture_output=True, text=True, timeout=240)
    mesures = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
    verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and mesures, sortie.stderr.strip()[-400:])
    ecran = mesures.get("ecran", {})
    verifier("l'écran offre l'option « Sorties assumées » dans le champ du niveau de session, pas ailleurs",
             ecran.get("optionSession") is True and ecran.get("optionVersion") is False, str(ecran.get("optionSession")))
    verifier("une échéance future s'affiche avec son temps restant",
             ecran.get("active") is True and "restantes" in (ecran.get("texte") or ""), str(ecran.get("texte")))
    verifier("une échéance passée n'affiche plus rien",
             ecran.get("expiree") is False, str(ecran.get("expiree")))
    verifier("sans cran, rien ne s'affiche", ecran.get("sansCran") is False)
    geste = mesures.get("geste", {})
    verifier("choisir le cran puis écrire le mot envoie niveau et confirmation à la route",
             geste.get("envoye") == {"niveau": M, "confirmation": M}, str(geste.get("envoye")))
    verifier("annuler le mot n'envoie rien", geste.get("annuleEnvoieRien") is True, str(geste.get("annuleEnvoieRien")))
else:
    verifier("node est là (requis pour l'épreuve de page)", False, "node introuvable")


print()
print(str(len(ECHECS)) + " échec(s)")
sys.exit(1 if ECHECS else 0)
