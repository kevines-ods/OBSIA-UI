"""Le routage POST : chaque route connue répond, sous jeton, et rien d'autre.

Test de caractérisation du découpage de `server.py` (P1, étape 3) : le statut
de chaque route POST est figé ici, mesuré sur le code d'avant le découpage.
Une route perdue en chemin rendrait « route inconnue » (404) ; une route
déplacée avant la lecture du corps (la dictée) rendrait 400 sur un corps qui
n'est pas du JSON ; la garde du terminal éteint rendrait 201 ou 400 au lieu
de 404.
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


racine = tempfile.mkdtemp(prefix="obsia-routes-post-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"),
                   "OBSIA_UI_TERMINAL": ""})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def poster(chemin, corps=None, jeton=True, brut=b""):
    url = f"{base}{chemin}" + ("?token=j" if jeton else "")
    donnees = brut if brut else json.dumps(corps or {}).encode()
    req = urllib.request.Request(url, data=donnees, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


#: Les statuts mesurés avant le découpage, sur ce coffre de test : la dictée
#: n'a pas de service vocal configuré (503), le terminal est éteint (404),
#: `/sessions` crée une conversation (201), une session inconnue est refusée
#: (404), un corps vide reçoit la faute du client (400), et le serveur MCP de
#: l'interface répond 202 sans identifiant.
STATUTS = {
    "/voix/dictee": 503,
    "/terminal": 404,
    "/terminal/frappe": 404,
    "/terminal/taille": 404,
    "/terminal/fermeture": 404,
    "/mcp/xyz/activation": 410,
    "/mcp/xyz/desactivation": 410,
    "/sessions": 201,
    "/sessions/inconnue/tours": 404,
    "/voix/ecoute": 400,
    "/sessions/inconnue/permission": 404,
    "/sessions/inconnue/version": 404,
    "/sessions/inconnue/arret": 404,
    "/sessions/inconnue/reinitialisation": 404,
    "/versions": 400,
    "/disposition": 400,
    "/disposition/defaut": 400,
    "/fournisseurs": 400,
    "/sessions/inconnue/niveau": 404,
    "/sessions/inconnue/nom": 404,
    "/sessions/inconnue/suppression": 404,
    "/mcp-interface/cle": 202,
    "/sessions/inconnue/sous-agent/prop": 400,
    "/sessions/inconnue/sous-agent/prop/arret": 409,
    "/n-importe": 404,
}
CORPS = {
    "/sessions/inconnue/tours": {"instruction": "x"},
    "/sessions/inconnue/version": {"version": "x"},
    "/sessions/inconnue/nom": {"nom": "x"},
    "/disposition/defaut": {"cible": "session:inconnue"},
}

EXACTES = {
    ("terminal",), ("terminal", "frappe"), ("terminal", "taille"), ("terminal", "fermeture"),
    ("sessions",), ("voix", "ecoute"), ("disposition",), ("disposition", "defaut"),
}
ACTIONS = {"tours", "permission", "version", "arret", "reinitialisation",
           "niveau", "nom", "suppression"}

try:
    verifier("les routes POST exactes du serveur sont celles figées ici",
             set(server.ROUTES_POST) == EXACTES, sorted(set(server.ROUTES_POST) ^ EXACTES))
    verifier("les actions de session du serveur sont celles figées ici",
             set(server.SESSIONS_POST) == ACTIONS, sorted(set(server.SESSIONS_POST) ^ ACTIONS))
    for chemin, attendu in sorted(STATUTS.items()):
        st, corps = poster(chemin, CORPS.get(chemin))
        verifier(f"POST {chemin} : répond {attendu}, comme avant le découpage",
                 st == attendu, (st, corps[:100]))

    st, corps = poster("/voix/dictee", brut=b"ni du json, un son")
    verifier("la dictée lit un corps brut, pas du JSON : 503 (service absent), pas 400",
             st == 503, (st, corps[:80]))
    st, corps = poster("/terminal")
    verifier("terminal éteint : 404 qui le dit", st == 404 and b"terminal est" in corps, (st, corps[:80]))
    st, corps = poster("/mcp/xyz/activation")
    verifier("l'activation des MCP pour toute l'interface : 410 qui dit où elle vit",
             st == 410 and b"version d'agent" in corps, (st, corps[:80]))
    st, corps = poster("/mcp-interface/cle", {"id": "x"})
    verifier("le serveur MCP de l'interface, clé inconnue : 200 et l'erreur JSON-RPC",
             st == 200 and b"-32001" in corps, (st, corps[:80]))
    st, corps = poster("/sessions/inconnue/sous-agent/prop", {"decision": "valider"})
    verifier("une décision de sous-agent sur une session inconnue : 409, pas 500",
             st == 409, (st, corps[:80]))
    verifier("une route POST inconnue sans jeton : 401", poster("/n-importe", jeton=False)[0] == 401)
    verifier("une route POST connue sans jeton : 401", poster("/sessions", jeton=False)[0] == 401)
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
