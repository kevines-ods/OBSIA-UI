"""Phase 20, tranche D — une disposition par chantier (US-53), tests du serveur d'abord.

Décision tranchée par l'utilisateur le 2026-10-24 (lecture A) : une session
**avec chantier** a sa copie keyed par le **chantier** (le carnet, chemin
relatif au coffre) — deux conversations du même chantier la partagent ; une
session **sans chantier** a sa copie keyed par la **session**. « Revenir au
défaut » efface la copie propre. Un chantier jamais réglé suit la disposition
par défaut (globale), y compris quand celle-ci change.

  1. GET /disposition?cible=chantier:<carnet> sans copie rend le défaut, propre=false.
  2. POST /disposition avec une cible enregistre la copie ; GET par cible la rend, propre=true.
  3. Deux chantiers réglés différemment gardent chacun leur disposition, après redémarrage.
  4. Un chantier jamais réglé suit le défaut global, y compris quand celui-ci change.
  5. POST /disposition/defaut efface la copie : GET rend le défaut, propre=false,
     et le fichier ne contient plus la cible.
  6. Effacer une cible sans copie est refusé (404) — précondition assertée.
  7. Une cible de forme invalide est refusée (400) — précondition assertée.
  8. Une cible chantier inexistant ou session inexistante est refusée (400).
  9. Une copie propre corrompue (entrée invalide, JSON valide) retombe sur le
     défaut, propre=false, avec une alerte — et le dit.
 10. Rien n'est écrit dans le coffre (critère 16) — instantané complet comparé.
 11. Le jeton protège les nouvelles routes.
 12. Rétrocompatibilité : un fichier d'avant D (sans « propres ») se lit.
 13. Une copie propre sans le fil est refusée (400).
 14. Une session sans chantier a sa copie keyed par la session.

Usage : python3 tests/test_disposition_par_chantier.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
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


CARNET = """---
projet: {projet}
agent: {agent}
statut: en cours
---

# Carnet — {projet}

Corps de carnet, sans importance pour la vérification.
"""

AGENT = """---
name: {nom}
description: un agent
read_only: true
---

Bonjour.
"""


def ecrire_carnet(coffre, dossier_chantier, nom_fichier, *, agent, projet, modifie_le):
    dossier = os.path.join(coffre, "0-PROJETS", dossier_chantier, "carnets")
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, nom_fichier)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(CARNET.format(agent=agent, projet=projet))
    os.utime(chemin, (modifie_le, modifie_le))
    return os.path.relpath(chemin, coffre)


def fabriquer_coffre():
    """Un coffre de test avec deux chantiers en cours (alpha et delta)."""
    coffre = tempfile.mkdtemp(prefix="obsia-20d-coffre-")
    dossier_agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))
    maintenant = time.time()
    carnet_alpha = ecrire_carnet(coffre, "alpha", "2026-09-01-alpha.md",
                                 agent="batisseur", projet="alpha", modifie_le=maintenant - 3000)
    carnet_delta = ecrire_carnet(coffre, os.path.join("gamma", "delta"), "2026-10-16-delta.md",
                                 agent="assistant", projet="delta", modifie_le=maintenant)
    return coffre, carnet_alpha, carnet_delta


def demarrer_serveur(coffre, donnees):
    """Démarre un serveur sur un coffre ; rend (srv, fil, port)."""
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
    coffre, carnet_alpha, carnet_delta = fabriquer_coffre()
    donnees = tempfile.mkdtemp(prefix="obsia-20d-donnees-")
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
            # 1. GET par cible sans copie rend le défaut global, propre=false.
            statut, corps = requete("GET", f"{base}/disposition?cible=chantier:{carnet_alpha}")
            verifier("1. GET par cible sans copie rend 200", statut == 200, f"statut={statut} corps={corps}")
            verifier("1. … avec la disposition par défaut",
                     corps and corps.get("preset") == "deux-fil-large", str(corps))
            verifier("1. … et propre=false (aucune copie)",
                     corps and corps.get("propre") is False, str(corps))

            # 2. POST avec une cible enregistre la copie propre.
            statut, corps = requete("POST", f"{base}/disposition", {
                "cible": f"chantier:{carnet_alpha}",
                "preset": "trois-egales",
                "colonnes": [["conversations"], ["fil"], ["mcp"]],
            })
            verifier("2. POST avec cible chantier rend 200", statut == 200, f"statut={statut} corps={corps}")
            statut, corps = requete("GET", f"{base}/disposition?cible=chantier:{carnet_alpha}")
            verifier("2. GET par cible rend la copie enregistrée",
                     statut == 200 and corps.get("preset") == "trois-egales"
                     and corps.get("colonnes") == [["conversations"], ["fil"], ["mcp"]], str(corps))
            verifier("2. … avec propre=true", corps and corps.get("propre") is True, str(corps))
            # Le défaut global n'a pas bougé.
            statut, corps = requete("GET", f"{base}/disposition")
            verifier("2. le défaut global est inchangé par l'enregistrement d'une copie",
                     statut == 200 and corps.get("preset") == "deux-fil-large", str(corps))

            # 3. Deux chantiers réglés différemment gardent chacun leur
            #    disposition — éprouvé après redémarrage.
            statut, _ = requete("POST", f"{base}/disposition", {
                "cible": f"chantier:{carnet_delta}",
                "preset": "une-colonne-fil-seul",
                "colonnes": [["conversations", "fil"]],
            })
            verifier("3. le second chantier est réglé (200)", statut == 200, f"statut={statut}")
            srv_redem, fil_redem, port_redem = demarrer_serveur(coffre, donnees)
            try:
                base_redem = f"http://127.0.0.1:{port_redem}"
                statut, corps = requete("GET", f"{base_redem}/disposition?cible=chantier:{carnet_alpha}")
                verifier("3. après redémarrage, le chantier alpha garde sa disposition",
                         statut == 200 and corps.get("preset") == "trois-egales"
                         and corps.get("propre") is True, str(corps))
                statut, corps = requete("GET", f"{base_redem}/disposition?cible=chantier:{carnet_delta}")
                verifier("3. … et le chantier delta garde la sienne",
                         statut == 200 and corps.get("preset") == "une-colonne-fil-seul"
                         and corps.get("propre") is True, str(corps))
            finally:
                srv_redem.shutdown()
                srv_redem.server_close()
                fil_redem.join(timeout=5)

            # 4. Un chantier jamais réglé suit le défaut global, y compris quand
            #    celui-ci change.
            statut, corps = requete("POST", f"{base}/disposition", {
                "preset": "trois-fil-centre",
                "colonnes": [["conversations"], ["fil"], ["mcp"]],
            })
            verifier("4. le défaut global change (200)", statut == 200, f"statut={statut}")
            # Un troisième chantier, jamais réglé.
            carnet_epsilon = ecrire_carnet(coffre, "epsilon", "2026-10-20-epsilon.md",
                                           agent="assistant", projet="epsilon",
                                           modifie_le=time.time() + 10)
            statut, corps = requete("GET", f"{base}/disposition?cible=chantier:{carnet_epsilon}")
            verifier("4. un chantier jamais réglé suit le nouveau défaut global",
                     statut == 200 and corps.get("preset") == "trois-fil-centre"
                     and corps.get("propre") is False, str(corps))
            # Les copies propres, elles, ne suivent pas.
            statut, corps = requete("GET", f"{base}/disposition?cible=chantier:{carnet_alpha}")
            verifier("4. … tandis qu'un chantier réglé garde sa copie",
                     statut == 200 and corps.get("preset") == "trois-egales"
                     and corps.get("propre") is True, str(corps))

            # 5. « Revenir au défaut » efface la copie.
            statut, corps = requete("POST", f"{base}/disposition/defaut", {
                "cible": f"chantier:{carnet_alpha}",
            })
            verifier("5. POST /disposition/defaut rend 200", statut == 200, f"statut={statut} corps={corps}")
            statut, corps = requete("GET", f"{base}/disposition?cible=chantier:{carnet_alpha}")
            verifier("5. … GET rend le défaut global, propre=false",
                     statut == 200 and corps.get("preset") == "trois-fil-centre"
                     and corps.get("propre") is False, str(corps))
            with open(os.path.join(donnees, "disposition.json"), encoding="utf-8") as f:
                document = json.load(f)
            verifier("5. … et le fichier ne contient plus la cible",
                     f"chantier:{carnet_alpha}" not in document.get("propres", {}),
                     str(sorted(document.get("propres", {}))))

            # 6. Effacer une cible sans copie est refusé (404) — la précondition
            #    est assertée : la cible n'a aucune copie (vérifié au point 5).
            statut, corps = requete("POST", f"{base}/disposition/defaut", {
                "cible": f"chantier:{carnet_alpha}",
            })
            verifier("6. effacer une cible sans copie est refusé (404)",
                     statut == 404, f"statut={statut} corps={corps}")
            verifier("6. … avec un message qui le dit",
                     corps and "propre" in (corps.get("erreur") or "").lower(), str(corps))

            # 7. Une cible de forme invalide est refusée (400) — précondition
            #    assertée : la cible n'a ni préfixe connu ni partie. Le message
            #    doit être celui de la **forme** (« Attendu ») et non de
            #    l'existence (« ne propose que ») : sinon le test passerait
            #    aussi avec la garde de forme retirée, la garde d'existence
            #    refusant de toute façon (falsifiabilité, point de vigilance
            #    du contradicteur après la tranche C2).
            for cible_invalide in ["chantier:", "nimporte-quoi", "chantier:/absolu.md",
                                   "chantier:../hors.md", "session:"]:
                statut, corps = requete("POST", f"{base}/disposition", {
                    "cible": cible_invalide,
                    "preset": "deux-fil-large",
                    "colonnes": [["conversations"], ["fil"]],
                })
                verifier(f"7. une cible invalide est refusée (400) : {cible_invalide!r}",
                         statut == 400, f"statut={statut} corps={corps}")
                verifier(f"7. … par la garde de forme, pas d'existence : {cible_invalide!r}",
                         corps and "ne propose que" not in (corps.get("erreur") or ""),
                         str(corps))
            # Même garde au GET.
            statut, corps = requete("GET", f"{base}/disposition?cible=nimporte-quoi")
            verifier("7. GET avec une cible invalide est refusé (400)",
                     statut == 400, f"statut={statut} corps={corps}")
            verifier("7. … par la garde de forme au GET",
                     corps and "ne propose que" not in (corps.get("erreur") or ""), str(corps))

            # 8. Une cible chantier inexistant ou session inexistante est refusée.
            statut, corps = requete("POST", f"{base}/disposition", {
                "cible": "chantier:0-PROJETS/inexistant/carnets/x.md",
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["fil"]],
            })
            verifier("8. un chantier inexistant est refusé (400)", statut == 400,
                     f"statut={statut} corps={corps}")
            statut, corps = requete("POST", f"{base}/disposition", {
                "cible": "session:inexistante",
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["fil"]],
            })
            verifier("8. une session inexistante est refusée (400)", statut == 400,
                     f"statut={statut} corps={corps}")
            # La garde d'existence couvre les trois routes.
            statut, corps = requete("GET", f"{base}/disposition?cible=chantier:0-PROJETS/inexistant/carnets/x.md")
            verifier("8. GET avec un chantier inexistant est refusé (400)", statut == 400,
                     f"statut={statut} corps={corps}")
            statut, corps = requete("POST", f"{base}/disposition/defaut",
                                    {"cible": "session:inexistante"})
            verifier("8. /disposition/defaut avec une session inexistante est refusé (400)",
                     statut == 400, f"statut={statut} corps={corps}")

            # 8-bis. Un document de session illisible n'est pas une 500 : la
            # cible n'existe pas, 400 (relecture #85, F5). Le dossier de
            # données porte d'autres fichiers (`mcp.json`…) : un nom de
            # session valide pointant sur un document corrompu ne doit pas
            # faire tomber la route.
            id_corrompu = "a" * 32
            with open(os.path.join(donnees, id_corrompu + ".json"), "w",
                      encoding="utf-8") as f:
                f.write("{ pas du json")
            statut, corps = requete("GET",
                                    f"{base}/disposition?cible=session:{id_corrompu}")
            verifier("8-bis. une session illisible est refusée (400), pas une 500",
                     statut == 400, f"statut={statut} corps={corps}")
            statut, corps = requete("POST", f"{base}/disposition", {
                "cible": f"session:{id_corrompu}",
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["fil"]],
            })
            verifier("8-bis. POST avec une session illisible est refusé (400)",
                     statut == 400, f"statut={statut} corps={corps}")
            os.unlink(os.path.join(donnees, id_corrompu + ".json"))

            # 13. Une copie propre sans le fil est refusée (400).
            statut, corps = requete("POST", f"{base}/disposition", {
                "cible": f"chantier:{carnet_delta}",
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["mcp"]],
            })
            verifier("13. une copie propre sans le fil est refusée (400)",
                     statut == 400, f"statut={statut} corps={corps}")
            verifier("13. … avec un message qui dit le fil",
                     corps and "fil" in (corps.get("erreur") or "").lower(), str(corps))

            # 14. Une session sans chantier a sa copie keyed par la session.
            statut, corps = requete("POST", f"{base}/sessions", {"agent": "assistant"})
            verifier("14. une session sans chantier est créée (201)", statut == 201,
                     f"statut={statut} corps={corps}")
            id_session = corps.get("id") if corps else None
            verifier("14. … sans chantier", corps and not corps.get("chantier"), str(corps))
            statut, corps = requete("POST", f"{base}/disposition", {
                "cible": f"session:{id_session}",
                "preset": "quatre-egales",
                "colonnes": [["conversations"], ["fil"], ["mcp"], ["equipes"]],
            })
            verifier("14. POST avec cible session rend 200", statut == 200,
                     f"statut={statut} corps={corps}")
            statut, corps = requete("GET", f"{base}/disposition?cible=session:{id_session}")
            verifier("14. GET par cible session rend la copie, propre=true",
                     statut == 200 and corps.get("preset") == "quatre-egales"
                     and corps.get("propre") is True, str(corps))
            # Une autre session n'a pas cette copie.
            statut, corps = requete("POST", f"{base}/sessions", {"agent": "assistant"})
            autre = corps.get("id") if corps else None
            statut, corps = requete("GET", f"{base}/disposition?cible=session:{autre}")
            verifier("14. une autre session n'hérite pas de la copie",
                     statut == 200 and corps.get("propre") is False, str(corps))

            # 10. Rien n'est écrit dans le coffre (critère 16). Le carnet epsilon
            # a été écrit dans le coffre *pendant* le test (point 4) : on compare
            # hors ce carnet ajouté volontairement.
            instantane_fin = instantane_coffre()
            delta = {k: v for k, v in instantane_fin.items()
                     if k != os.path.join("0-PROJETS", "epsilon", "carnets", "2026-10-20-epsilon.md")}
            verifier("10. le coffre est inchangé depuis le début des épreuves (critère 16)",
                     delta == instantane_debut, str(sorted(set(delta) ^ set(instantane_debut))))

            # 11. Le jeton protège les nouvelles routes.
            statut, _ = requete("GET", f"{base}/disposition?cible=chantier:{carnet_delta}", jeton="mauvais")
            verifier("11. GET par cible exige le jeton (401 sans)", statut == 401, f"statut={statut}")
            statut, _ = requete("POST", f"{base}/disposition/defaut",
                                {"cible": f"chantier:{carnet_delta}"}, jeton="mauvais")
            verifier("11. POST /disposition/defaut exige le jeton (401 sans)", statut == 401,
                     f"statut={statut}")

        finally:
            srv.shutdown()
            srv.server_close()
            fil.join(timeout=5)

        # 9. Une copie propre corrompue retombe sur le défaut, et le dit.
        with open(os.path.join(donnees, "disposition.json"), encoding="utf-8") as f:
            document = json.load(f)
        document.setdefault("propres", {})[f"chantier:{carnet_delta}"] = {"preset": "inconnu"}
        with open(os.path.join(donnees, "disposition.json"), "w", encoding="utf-8") as f:
            json.dump(document, f)
        srv2, fil2, port2 = demarrer_serveur(coffre, donnees)
        try:
            statut, corps = requete("GET", f"http://127.0.0.1:{port2}/disposition?cible=chantier:{carnet_delta}")
            verifier("9. une copie corrompue rend 200 (repli sur le défaut)",
                     statut == 200, f"statut={statut} corps={corps}")
            verifier("9. … avec le défaut global",
                     corps and corps.get("preset") == "trois-fil-centre", str(corps))
            verifier("9. … propre=false", corps and corps.get("propre") is False, str(corps))
            verifier("9. … et une alerte qui le dit",
                     corps and bool(corps.get("alerte")), str(corps))
            # L'alerte ne porte pas le chemin du fichier.
            verifier("9. … sans le chemin du fichier dans l'alerte",
                     corps and donnees not in (corps.get("alerte") or "")
                     and "disposition.json" not in (corps.get("alerte") or ""), str(corps))
        finally:
            srv2.shutdown()
            srv2.server_close()
            fil2.join(timeout=5)

        # 12. Rétrocompatibilité : un fichier d'avant D (sans « propres ») se lit.
        with open(os.path.join(donnees, "disposition.json"), "w", encoding="utf-8") as f:
            json.dump({"preset": "deux-fil-large", "colonnes": [["conversations"], ["fil"]]}, f)
        srv3, fil3, port3 = demarrer_serveur(coffre, donnees)
        try:
            base3 = f"http://127.0.0.1:{port3}"
            statut, corps = requete("GET", f"{base3}/disposition")
            verifier("12. un fichier d'avant D se lit (défaut global)",
                     statut == 200 and corps.get("preset") == "deux-fil-large", str(corps))
            statut, corps = requete("GET", f"{base3}/disposition?cible=chantier:{carnet_alpha}")
            verifier("12. … et une cible sans copie rend le défaut, propre=false",
                     statut == 200 and corps.get("propre") is False, str(corps))
            # Un POST global sur un fichier d'avant D ajoute « propres » sans
            # perdre le défaut.
            statut, _ = requete("POST", f"{base3}/disposition", {
                "preset": "trois-egales",
                "colonnes": [["conversations"], ["fil"], ["mcp"]],
            })
            verifier("12. POST global sur un fichier d'avant D rend 200", statut == 200,
                     f"statut={statut}")
            with open(os.path.join(donnees, "disposition.json"), encoding="utf-8") as f:
                document = json.load(f)
            verifier("12. … le fichier porte le nouveau défaut et un « propres » vide",
                     document.get("preset") == "trois-egales"
                     and document.get("propres") == {}, str(document))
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
    print("Tranche D (serveur) : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
