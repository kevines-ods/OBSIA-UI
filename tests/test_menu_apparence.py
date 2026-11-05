"""Phase 20, tranche C2 — le menu Apparence, tests du serveur d'abord.

  1. GET /disposition rend la disposition par défaut quand rien n'est enregistré.
  2. POST /disposition enregistre une disposition valide (preset + colonnes).
  3. La disposition enregistrée survit à un redémarrage du serveur (relue depuis le disque).
  4. Une disposition sans le fil est refusée (400) — la conversation ne disparaît jamais sans un mot.
  5. Une disposition avec un preset inconnu est refusée (400).
  6. Le serveur accepte tout nom de module (c'est la page qui connaît les modules).
  7. Une disposition avec un module en double est refusée (400), et un nombre
     de colonnes qui ne correspond pas au preset aussi (relecture #84, F6).
  8. Rien n'est écrit dans le coffre (critère 16) — instantané complet comparé (F4).
  9. Un fichier illisible est signalé (500), jamais lu comme vide, et le POST
     refusé ne l'écrase pas — le contenu est vérifié intact (F5). Le message
     ne porte pas le chemin du fichier : il va dans le journal du serveur
     (relecture #84, 5e passe, FAIBLE-1).
 10. Les cinq dispositions toutes faites sont connues du serveur.

Usage : python3 tests/test_menu_apparence.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.request
import urllib.error

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def requete(methode, url, corps=None, jeton="j"):
    """Une requête HTTP avec le jeton ; rend (statut, corps JSON ou None)."""
    data = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=data, method=methode)
    req.add_header("Authorization", f"Bearer {jeton}")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as rep:
            return rep.status, json.loads(rep.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except ValueError:
            return e.code, None


def demarrer_serveur(coffre, donnees):
    """Démarre un serveur sur un coffre neuf ; rend (srv, fil, port)."""
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    return srv, fil, srv.server_address[1]


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-20c2-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-20c2-donnees-")
    try:
        srv, fil, port = demarrer_serveur(coffre, donnees)
        base = f"http://127.0.0.1:{port}"
        # Instantané du coffre au départ : le critère 16 se vérifie par comparaison
        # complète, pas par recherche de nom (relecture #84, F4).
        def instantane_coffre():
            vu = {}
            for racine, _, fichiers in os.walk(coffre):
                for f in fichiers:
                    chemin = os.path.join(racine, f)
                    vu[os.path.relpath(chemin, coffre)] = open(chemin, "rb").read()
            return vu
        instantane_debut = instantane_coffre()
        try:
            # 1. GET /disposition rend la disposition par défaut.
            statut, corps = requete("GET", f"{base}/disposition")
            verifier("1. GET /disposition rend 200", statut == 200, f"statut={statut}")
            verifier("1. … avec la disposition par défaut (deux-fil-large)",
                     corps and corps.get("preset") == "deux-fil-large", str(corps))
            verifier("1. … et les colonnes par défaut (conversations à gauche, fil à droite)",
                     corps and corps.get("colonnes") == [["conversations"], ["fil"]], str(corps))

            # 10. Les cinq dispositions toutes faites sont connues.
            verifier("10. les cinq dispositions toutes faites sont connues du serveur",
                     corps and set(corps.get("presets", [])) == {
                         "deux-fil-large", "trois-fil-centre", "trois-egales", "quatre-egales", "une-colonne-fil-seul"
                     }, str(corps.get("presets")))

            # 2. POST /disposition enregistre une disposition valide.
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "trois-fil-centre",
                "colonnes": [["conversations"], ["fil"], ["mcp"]]
            })
            verifier("2. POST /disposition avec une disposition valide rend 200", statut == 200, f"statut={statut} corps={corps}")
            verifier("2. … et rend la disposition enregistrée",
                     corps and corps.get("preset") == "trois-fil-centre", str(corps))

            # 1b. GET rend maintenant la disposition enregistrée.
            statut, corps = requete("GET", f"{base}/disposition")
            verifier("1b. GET rend la disposition enregistrée après POST",
                     statut == 200 and corps.get("preset") == "trois-fil-centre"
                     and corps.get("colonnes") == [["conversations"], ["fil"], ["mcp"]], str(corps))

            # 3. La disposition survit à un redémarrage du serveur (testé ici,
            # avant les refus qui écrasent la disposition enregistrée).
            srv_redem, fil_redem, port_redem = demarrer_serveur(coffre, donnees)
            try:
                statut, corps = requete("GET", f"http://127.0.0.1:{port_redem}/disposition")
                verifier("3. après redémarrage, la disposition enregistrée est relue depuis le disque",
                         statut == 200 and corps.get("preset") == "trois-fil-centre"
                         and corps.get("colonnes") == [["conversations"], ["fil"], ["mcp"]], str(corps))
            finally:
                srv_redem.shutdown()
                srv_redem.server_close()
                fil_redem.join(timeout=5)

            # 4. Une disposition sans le fil est refusée.
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["mcp"]]
            })
            verifier("4. une disposition sans le fil est refusée (400)", statut == 400, f"statut={statut} corps={corps}")
            verifier("4. … avec un message qui dit pourquoi",
                     corps and "fil" in (corps.get("erreur") or "").lower(), str(corps))

            # 5. Un preset inconnu est refusé.
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "preset-inconnu",
                "colonnes": [["conversations"], ["fil"]]
            })
            verifier("5. un preset inconnu est refusé (400)", statut == 400, f"statut={statut} corps={corps}")

            # 6. Le serveur ne connaît pas les modules — c'est la page qui les
            # déclare. Il accepte tout nom tant que la forme est bonne (le refus
            # d'un module inconnu est éprouvé côté page, dans le harnais).
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["fil", "module-inconnu"]]
            })
            verifier("6. le serveur accepte tout nom de module (la page valide les modules connus)",
                     statut == 200, f"statut={statut} corps={corps}")

            # 7. Un module en double est refusé.
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "trois-egales",
                "colonnes": [["conversations"], ["fil"], ["mcp", "mcp"]]
            })
            verifier("7. un module en double est refusé (400)", statut == 400, f"statut={statut} corps={corps}")

            # 7b. Un nombre de colonnes qui ne correspond pas au preset est refusé
            # (relecture #84, F6 : avant, ce contrôle n'avait aucun test).
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["fil"], ["mcp"]]
            })
            verifier("7. un nombre de colonnes faux est refusé (400)", statut == 400, f"statut={statut} corps={corps}")
            verifier("7. … avec un message qui dit le nombre attendu",
                     corps and "2 colonne" in (corps.get("erreur") or ""), str(corps))

            # 8. Rien n'est écrit dans le coffre — le fichier vit au dossier de données.
            chemin_disposition = os.path.join(donnees, "disposition.json")
            verifier("8. le fichier de disposition existe au dossier de données",
                     os.path.isfile(chemin_disposition), chemin_disposition)
            # L'instantané complet du coffre est comparé à celui du début (relecture
            # #84, F4 : avant, on ne vérifiait que les noms contenant « disposition »,
            # une écriture sous un autre nom serait passée).
            verifier("8. le coffre est inchangé depuis le début des épreuves (critère 16)",
                     instantane_coffre() == instantane_debut, str(sorted(instantane_coffre())))
            verifier("8. … dont aucun fichier de disposition",
                     not any("disposition" in f for f in instantane_coffre()), "")

            # Le jeton protège la route.
            statut, _ = requete("GET", f"{base}/disposition", jeton="mauvais")
            verifier("la route /disposition exige le jeton (401 sans)", statut == 401, f"statut={statut}")

        finally:
            srv.shutdown()
            srv.server_close()
            fil.join(timeout=5)

        # 9. Un fichier illisible est signalé (500), jamais lu comme vide.
        with open(os.path.join(donnees, "disposition.json"), "w", encoding="utf-8") as f:
            f.write("{ pas du json")
        srv3, fil3, port3 = demarrer_serveur(coffre, donnees)
        try:
            statut, corps = requete("GET", f"http://127.0.0.1:{port3}/disposition")
            verifier("9. un fichier illisible est signalé (500)", statut == 500, f"statut={statut} corps={corps}")
            verifier("9. … avec un message qui dit de réparer ou retirer",
                     corps and ("répar" in (corps.get("erreur") or "").lower()
                                or "retir" in (corps.get("erreur") or "").lower()), str(corps))
            # Le message ne porte pas le chemin du fichier : c'est une affaire
            # de serveur, le chemin va dans le journal (relecture #84, 5e passe,
            # FAIBLE-1 : un chemin avec une espace fuyait le masquage côté page).
            verifier("9. … sans le chemin du fichier dans le message",
                     corps and donnees not in (corps.get("erreur") or "")
                     and "disposition.json" not in (corps.get("erreur") or ""),
                     str(corps))
            # POST refuse d'écraser un fichier illisible.
            statut, corps = requete("POST", f"http://127.0.0.1:{port3}/disposition", {
                "preset": "deux-fil-large", "colonnes": [["conversations"], ["fil"]]
            })
            verifier("9. POST refuse d'écrire sur un fichier illisible (500)", statut == 500, f"statut={statut} corps={corps}")
            verifier("9. … sans le chemin du fichier dans le message (POST)",
                     corps and donnees not in (corps.get("erreur") or "")
                     and "disposition.json" not in (corps.get("erreur") or ""),
                     str(corps))
            # Le fichier est intact après le refus (relecture #84, F5 : avant, on ne
            # vérifiait que le 500 — « refusé sans écrire » et « refusé après avoir
            # écrasé » étaient indistinguables).
            with open(os.path.join(donnees, "disposition.json"), encoding="utf-8") as f:
                contenu = f.read()
            verifier("9. … et le fichier illisible est intact après le POST refusé",
                     contenu == "{ pas du json", repr(contenu))
        finally:
            srv3.shutdown()
            srv3.server_close()
            fil3.join(timeout=5)

    finally:
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("Tranche C2 (serveur) : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
