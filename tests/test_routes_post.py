"""Le routage POST : chaque route connue répond, sous jeton, et rien d'autre.

Test de caractérisation du découpage de `server.py` (P1, étape 3) : le statut
de chaque route POST est figé ici, mesuré sur le code d'avant le découpage.
Une route perdue en chemin rendrait « route inconnue » (404) ; une route
déplacée avant la lecture du corps (la dictée) rendrait 400 sur un corps qui
n'est pas du JSON ; la garde du terminal éteint rendrait 201 ou 400 au lieu
de 404.

Le statut seul ne prouve rien : le repli et la garde rendent le même 404.
Chaque route qu'ils pourraient masquer est donc tenue par le fragment de corps
qu'elle rend (`FRAGMENTS`), et la table par son gel, **valeurs comprises** —
une méthode mal orthographiée ne lèverait qu'à l'appel, donc en production.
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
    # Tranche 2b du carnet bornes : sans niveau, le réglage est refusé.
    "/bornes": 400,
    # O4a (US-123) : sans « active », l'interrupteur ne bouge pas.
    "/orchestration": 400,
    "/orchestrateur": 400,
    # O6 (US-118) : un lot vide ne tranche rien.
    "/orchestrateur/messages": 400,
    "/sessions": 201,
    "/sessions/inconnue/tours": 404,
    "/voix/ecoute": 400,
    "/voix/reglages": 200,
    "/voix/test": 200,
    "/sessions/inconnue/permission": 404,
    "/sessions/inconnue/version": 404,
    "/sessions/inconnue/relais": 404,
    "/sessions/inconnue/modele": 404,
    "/sessions/inconnue/arret": 404,
    "/sessions/inconnue/reinitialisation": 404,
    "/versions": 400,
    "/disposition": 400,
    "/disposition/defaut": 400,
    # Tranche U2 : sans confirmation, le geste est refusé — jamais lancé ici.
    "/mise-a-jour/redemarrage": 400,
    # Tranche U3 : sans confirmation, refusés — jamais écrits ni lancés ici.
    "/mise-a-jour/mode": 400,
    "/mise-a-jour/demande": 400,
    "/fournisseurs": 400,
    "/sessions/inconnue/niveau": 404,
    "/sessions/inconnue/nom": 404,
    "/sessions/inconnue/suppression": 404,
    "/sessions/inconnue/boucle": 404,
    "/sessions/inconnue/revue": 404,
    "/sessions/inconnue/bilan": 404,
    "/sessions/inconnue/reprise": 404,
    "/sessions/inconnue/courrier": 404,
    "/mcp-interface/cle": 202,
    "/sessions/inconnue/sous-agent/prop": 400,
    "/sessions/inconnue/sous-agent/prop/arret": 409,
    "/n-importe": 404,
}
CORPS = {
    "/sessions/inconnue/tours": {"instruction": "x"},
    "/sessions/inconnue/version": {"version": "x"},
    "/sessions/inconnue/relais": {"version": "x"},
    "/sessions/inconnue/modele": {"outil": "openai_compat", "modele": "x"},
    "/sessions/inconnue/nom": {"nom": "x"},
    "/disposition/defaut": {"cible": "session:inconnue"},
    "/sessions/inconnue/courrier": {"tour": "x", "decision": "envoyer"},
}

#: Le fragment de corps qui **distingue** la route du repli. Un 404 ne prouve rien
#: seul : le repli « route inconnue » et la garde « terminal éteint » en rendent
#: aussi. Pour les 4 routes `terminal/*`, la garde (ligne « morceaux[0] == terminal »,
#: avant la lecture du corps) répond à leur place sur ce serveur : leur fragment
#: est celui de la garde, et c'est le gel de `ROUTES_POST` ci-dessous, pas le
#: statut, qui tient réellement ces quatre lignes de la table.
FRAGMENTS = {
    "/terminal": b"terminal est",
    "/terminal/frappe": b"terminal est",
    "/terminal/taille": b"terminal est",
    "/terminal/fermeture": b"terminal est",
    "/sessions/inconnue/tours": b"session introuvable",
    "/sessions/inconnue/permission": b"session introuvable",
    "/sessions/inconnue/version": b"session introuvable",
    "/sessions/inconnue/relais": b"session introuvable",
    "/sessions/inconnue/modele": b"session introuvable",
    "/sessions/inconnue/arret": b"conversation inconnue",  # `_post_arret` le dit ainsi, pas « session introuvable »
    "/sessions/inconnue/reinitialisation": b"session introuvable",
    "/sessions/inconnue/niveau": b"session introuvable",
    "/sessions/inconnue/nom": b"session introuvable",
    "/sessions/inconnue/suppression": b"session introuvable",
    # O0 (2026-12-22) : les routes de la boucle d'équipe sont retirées — c'est
    # le repli qui répond, et il le dit.
    "/sessions/inconnue/boucle": b"route inconnue",
    "/sessions/inconnue/revue": b"route inconnue",
    "/sessions/inconnue/bilan": b"route inconnue",
    "/sessions/inconnue/reprise": b"route inconnue",
    "/sessions/inconnue/courrier": b"session introuvable",
}

#: Le routage figé, valeurs comprises — pas seulement les clés : une méthode mal
#: orthographiée (`_post_niveau_`) ne lèverait qu'à l'appel, donc en production,
#: en 500 « panne imprévue ».
METHODES_POST = {
    # Les modèles favoris (cadrage des versions d'agent, 2026-12-09).
    ("favoris",): "_post_favoris",
    ("favoris", "retrait"): "_post_favoris",
    ("bornes",): "_post_bornes",
    # Le cookie de flux (2026-12-16) : les flux sans jeton dans l'URL.
    ("flux", "cookie"): "_post_flux_cookie",
    ("terminal",): "_post_terminal",
    ("terminal", "frappe"): "_post_pilotage_terminal",
    ("terminal", "taille"): "_post_pilotage_terminal",
    ("terminal", "fermeture"): "_post_pilotage_terminal",
    ("sessions",): "_post_sessions",
    ("demandes",): "_post_demandes",
    ("voix", "ecoute"): "_post_ecoute",
    ("voix", "reglages"): "_post_reglages_voix",
    ("voix", "test"): "_post_test_voix",
    ("chantiers", "deplie"): "_post_deplie",
    # O1 (US-112) : régler l'équipe d'un projet.
    ("projets", "configuration"): "_post_configuration_projet",
    ("orchestration",): "_post_orchestration",
    ("orchestrateur",): "_post_orchestrateur",
    ("orchestrateur", "messages"): "_post_messages_orchestrateur",
    ("disposition",): "_post_disposition",
    ("disposition", "defaut"): "_post_disposition_defaut",
    ("mise-a-jour", "redemarrage"): "_post_redemarrage",
    ("mise-a-jour", "mode"): "_post_mode",
    ("tests", "passer"): "_post_tests_passer",
    ("mise-a-jour", "demande"): "_post_demande",
}
METHODES_SESSIONS = {
    "tours": "_post_tours",
    "permission": "_post_permission",
    "version": "_post_version",
    "relais": "_post_relais",
    "modele": "_post_modele",
    "arret": "_post_arret",
    "arret-commande": "_post_arret_commande",
    "reinitialisation": "_post_reinitialisation",
    "niveau": "_post_niveau",
    "nom": "_post_nom",
    "suppression": "_post_suppression",
    "courrier": "_post_courrier",
    "courrier-traite": "_post_courrier_traite",
    "tache": "_post_tache",
    "carte-reseau": "_post_carte_reseau",
    "lu": "_post_lu",
}
#: Le gestionnaire réellement en service : ses méthodes sont celles que la table
#: doit nommer.
GESTIONNAIRE = srv.RequestHandlerClass

try:
    verifier("les routes POST exactes et la méthode qui les sert sont celles figées ici",
             server.ROUTES_POST == METHODES_POST,
             {c: (server.ROUTES_POST.get(c), m) for c, m in METHODES_POST.items()
              if server.ROUTES_POST.get(c) != m})
    verifier("les actions de session et la méthode qui les sert sont celles figées ici",
             server.SESSIONS_POST == METHODES_SESSIONS,
             {a: (server.SESSIONS_POST.get(a), m) for a, m in METHODES_SESSIONS.items()
              if server.SESSIONS_POST.get(a) != m})
    orphelines = [m for m in list(METHODES_POST.values()) + list(METHODES_SESSIONS.values())
                  if not callable(getattr(GESTIONNAIRE, m, None))]
    verifier("chaque méthode nommée par la table existe sur le gestionnaire", not orphelines, orphelines)
    for chemin, attendu in sorted(STATUTS.items()):
        st, corps = poster(chemin, CORPS.get(chemin))
        verifier(f"POST {chemin} : répond {attendu}, comme avant le découpage",
                 st == attendu, (st, corps[:100]))
        if chemin in FRAGMENTS:
            verifier(f"POST {chemin} : c'est bien sa route qui répond ({FRAGMENTS[chemin]!r}), pas le repli",
                     FRAGMENTS[chemin] in corps, corps[:120])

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
