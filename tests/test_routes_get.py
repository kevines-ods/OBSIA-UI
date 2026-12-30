"""Le routage GET : chaque route connue répond, sous jeton, et rien d'autre.

Test de caractérisation du découpage de `server.py` (P1, étape 2) : la liste
des routes GET exactes est figée ici. Une route perdue en chemin rendrait
« route inconnue » (404) ; une route ajoutée sans décision ferait tomber la
comparaison avec `server.ROUTES_GET`.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-routes-get-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"), "OBSIA_UI_TERMINAL": ""})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def lire(chemin, jeton=True):
    # Jeton en en-tête : les flux refusent le jeton dans l'URL (2026-12-16).
    requete = urllib.request.Request(f"{base}{chemin}", headers={"Authorization": "Bearer j"} if jeton else {})
    try:
        with urllib.request.urlopen(requete, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


CONNUES = {
    ("mcp",), ("coffre",), ("coffre", "fichier"), ("agents",), ("versions",), ("versions", "mcp"), ("disposition",),
    ("outils", "modeles"), ("agents-cli",), ("appairage",), ("terminal",), ("terminal", "sortie"),
    # Tranche 2b du carnet bornes : le réglage des bornes de sortie.
    ("bornes",),
    ("chantiers",), ("chantiers", "carnet"), ("fournisseurs",), ("sessions",), ("voix",),
    ("voix", "reglages"),
    ("coffre", "recherche"),
    ("demandes",),
    ("relais-journal",),
    ("mise-a-jour",),
    ("mise-a-jour", "redemarrage"),
    ("mise-a-jour", "mode"),
    ("mise-a-jour", "demande"),
    # La section Tests (#304) : l'état des suites, et la relance — un geste, jamais en GET.
    ("tests",),
    ("tests", "passer"),
    # Les modèles favoris (versions d'agent M2a, 2026-12-09) : la liste courte du « + ».
    ("favoris",),
    # O1 (US-111) : la configuration d'un projet ; sans projet, 404 qui le dit.
    ("projets", "configuration"),
    # O4a (US-123) : l'interrupteur de l'orchestration.
    ("orchestration",),
    # O4b (US-116) : son modèle et son journal.
    ("orchestrateur",),
}
#: Les statuts mesurés avant le découpage, sur ce coffre de test : 400 quand
#: un paramètre manque, 404 pour le terminal éteint, 200 sinon. Un corps qui
#: lèverait (nom disparu) rendrait 500 et ferait tomber la suite.
STATUTS = {r: 200 for r in CONNUES}
STATUTS.update({("coffre", "fichier"): 400, ("outils", "modeles"): 400, ("versions", "mcp"): 400, ("terminal",): 404,
                ("terminal", "sortie"): 404, ("chantiers", "carnet"): 404,
                ("projets", "configuration"): 404,
                ("coffre", "recherche"): 400,
                # Tranche U2 : un geste ne se fait jamais en GET.
                ("mise-a-jour", "redemarrage"): 405,
                # Tranche U3 : le mode et la demande non plus.
                ("mise-a-jour", "mode"): 405, ("mise-a-jour", "demande"): 405,
                # La section Tests : la relance ne se fait pas en GET non plus.
                ("tests", "passer"): 405})

try:
    verifier("les routes GET exactes du serveur sont celles figées ici",
             set(server.ROUTES_GET) == CONNUES, sorted(set(server.ROUTES_GET) ^ CONNUES))
    for route in sorted(CONNUES):
        chemin = "/" + "/".join(route)
        st, corps = lire(chemin)
        verifier(f"{chemin} : répond {STATUTS[route]}, comme avant le découpage", st == STATUTS[route],
                 (st, corps[:100]))
        verifier(f"{chemin} : fermée sans jeton", lire(chemin, jeton=False)[0] == 401)
    st, corps = lire("/terminal")
    verifier("terminal éteint : 404 qui le dit", st == 404 and b"terminal est" in corps, (st, corps[:80]))
    st, corps = lire("/sessions/inconnue")
    verifier("une session inconnue : 404 « session introuvable »", st == 404 and b"route inconnue" not in corps, st)
    st, corps = lire("/sessions/inconnue/events")
    verifier("le flux d'une session inconnue : 404 « session introuvable », pas « route inconnue »",
             st == 404 and b"route inconnue" not in corps, (st, corps[:80]))
    st, corps = lire("/n-importe")
    verifier("une route inconnue : 404 « route inconnue »", st == 404 and b"route inconnue" in corps, st)
    verifier("une route inconnue sans jeton : 401", lire("/n-importe", jeton=False)[0] == 401)
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
