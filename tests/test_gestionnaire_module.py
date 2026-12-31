"""Le gestionnaire sorti de `construire_serveur` : dépendances et méthodes figées.

Test de caractérisation du découpage de `server.py` (P1, étape 4), mesuré sur
le code d'avant le déplacement (`main` `daea3bf`). Là, `Gestionnaire` est une
classe locale à `construire_serveur`, base `BaseHTTPRequestHandler`, 84
méthodes, et elle capte par fermeture 12 objets de la fonction plus la fonction
locale `outils_connus`.

Après l'étape 4, la classe est au niveau du module et ne capte plus rien : ses
dépendances sont nommées et posées sur le serveur (`serveur.dependances`). Ce
qui est figé ici, c'est le jeu de méthodes — aucune ne doit se perdre — et les
réponses HTTP qui les traversent, mesurées avant comme après.
"""
import contextlib
import inspect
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


#: Les objets que le gestionnaire empruntait à `construire_serveur`, relevés à
#: l'exécution sur `main` : `inspect.getclosurevars` de chaque méthode.
DEPENDANCES = {
    "arretables", "config", "efforts_exposes", "env_fournisseurs", "magasin",
    "pupitre", "registre_disposition", "registre_fournisseurs",
    "registre_versions", "reserve", "reveils", "terminaux", "verrou_arretables",
    "file_demandes",  # T4-2
    "journal_demandes",  # T4-5
    "refus_office", "verrou_refus_office",  # relecture de la PR #283 : motif de refus ACP
    "mise_a_jour",  # tranche U1 : le lecteur du clone, construit au démarrage
    "redemarrage",  # tranche U2 : la voie de redémarrage, établie au démarrage
    "deploiement",  # tranche U3 : l'unité du déployeur, vue de l'interface
    "tests",  # la section « Tests » : l'unité des suites, vue de l'interface
    "commandes_longues",  # RG2 : les commandes confiées à l'interface
    "orchestrateur",  # O4b : le guetteur des carnets, posé par le serveur
}

#: Les 84 méthodes du gestionnaire sur `main`, avant l'étape 4 — moins les trois
#: que le retrait du rappel d'équipe a emportées (O0, 2026-12-22) :
#: `_equipe_json`, `_get_equipes`, `_presence_des_agents`.
METHODES = {
    "_appel_sous_agent", "_arreter_tour", "_autorise", "_changer_version", "_chantier_json",
    "_cible_existe", "_corps_brut", "_corps_json", "_decider_permission",
    "_demander_permission", "_demarrer_tour", "_dicter", "_envoyer_evenement",
    "_erreur_imprevue", "_executer_tour", "_flux_du_terminal", "_flux_sse", "_fournisseurs",
    "_fournisseurs_geste", "_get_agents", "_get_agents_cli", "_get_appairage", "_get_chantiers",
    "_get_coffre", "_get_disposition", "_get_flux_session", "_get_fournisseurs",
    "_get_mcp", "_get_modeles_des_outils", "_get_session", "_get_sessions",
    "_get_sortie_terminal", "_get_terminal", "_get_versions", "_get_voix", "_json", "_lire",
    "_mcp_interface", "_modeles_d_un_outil", "_octets", "_outil_valide", "_ouvrir_terminal",
    "_pilotage_du_terminal", "_post_activation_mcp", "_post_arret", "_post_disposition",
    "_post_disposition_defaut", "_post_ecoute", "_post_fournisseurs", "_post_mcp_interface",
    "_post_niveau", "_post_nom", "_post_permission", "_post_pilotage_terminal",
    "_post_reinitialisation", "_post_sessions", "_post_sous_agent", "_post_suppression",
    "_post_terminal", "_post_tours", "_post_version", "_post_versions",
    "_regler_effort", "_regler_mcp", "_regler_niveau", "_reinitialiser", "_renommer",
    "_servir_sans_jeton", "_session_json", "_supprimer", "_traiter_delegation", "_traiter_get",
    "_traiter_post", "_usage_du_contexte", "_version_json", "_version_pour_agent", "_versions",
    "do_GET", "do_POST", "log_message", "send_response",
}

racine = tempfile.mkdtemp(prefix="obsia-gestionnaire-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"),
                   "OBSIA_UI_TERMINAL": ""})
from obsia_ui import config, server  # noqa: E402

reglages = config.charger()
with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(reglages)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def demander(chemin, corps=None, jeton=True, methode="GET"):
    url = f"{base}{chemin}" + ("?token=j" if jeton else "")
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, method=methode)
    try:
        with urllib.request.urlopen(req) as reponse:
            return reponse.status, reponse.read()
    except urllib.error.HTTPError as erreur:
        return erreur.code, erreur.read()


try:
    # 1. Ce que la classe est devenue : une classe du module, sans fermeture.
    classe = getattr(server, "Gestionnaire", None)
    verifier("le gestionnaire est une classe du module", inspect.isclass(classe), classe)
    verifier("le serveur emploie bien cette classe", srv.RequestHandlerClass is classe,
             srv.RequestHandlerClass)
    verifier("elle n'est plus locale à une fonction",
             classe is not None and "<locals>" not in classe.__qualname__,
             getattr(classe, "__qualname__", None))

    if classe is not None:
        # Depuis l'étape 5, les méthodes vivent dans les mixins : on les cherche
        # partout dans la classe, pas seulement dans son propre `__dict__`.
        definies = {}
        for origine in classe.__mro__:
            for nom, valeur in vars(origine).items():
                if inspect.isfunction(valeur):
                    definies.setdefault(nom, valeur)
        perdues = sorted(METHODES - set(definies))
        verifier("les 81 méthodes d'avant (84 moins les trois d'O0) sont toutes là", not perdues, perdues)
        fermees = {}
        for nom, valeur in definies.items():
            nonlocaux = set(inspect.getclosurevars(valeur).nonlocals) - {"__class__"}
            if nonlocaux:
                fermees[nom] = sorted(nonlocaux)
        verifier("aucune méthode ne capte plus rien par fermeture", not fermees, list(fermees)[:5])

    # 2. Les dépendances sont nommées sur le serveur.
    dependances = getattr(srv, "dependances", None)
    verifier("le serveur porte ses dépendances nommées", dependances is not None)
    if dependances is not None:
        posees = {n for n in dir(dependances) if not n.startswith("_")}
        verifier("ce sont exactement celles que le gestionnaire captait",
                 posees == DEPENDANCES, sorted(posees ^ DEPENDANCES))
        verifier("la configuration est bien celle qu'on a passée",
                 dependances.config is reglages)

    # 3. Les réponses HTTP traversent toujours le même code (mesurées sur main).
    st, corps = demander("/")
    verifier("GET / : la page, sans jeton", st == 200 and b"<!doctype html" in corps, (st, corps[:60]))
    st, corps = demander("/versions")
    verifier("GET /versions : 200 et les versions", st == 200 and b'"versions"' in corps, (st, corps[:60]))
    st, corps = demander("/sessions")
    verifier("GET /sessions : 200 et les sessions", st == 200 and b'"sessions"' in corps, (st, corps[:60]))
    st, corps = demander("/versions", jeton=False)
    verifier("GET /versions sans jeton : 401", st == 401 and b"jeton manquant" in corps, (st, corps[:60]))
    st, corps = demander("/sessions/inconnue/tours", {"instruction": "x"}, methode="POST")
    verifier("POST d'une action de session : 404 « session introuvable »",
             st == 404 and b"session introuvable" in corps, (st, corps[:60]))
    st, corps = demander("/inconnue", {}, methode="POST")
    verifier("POST d'une route inconnue : 404 « route inconnue »",
             st == 404 and b"route inconnue" in corps, (st, corps[:60]))
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
