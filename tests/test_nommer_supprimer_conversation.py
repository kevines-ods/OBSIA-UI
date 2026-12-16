"""Phase 18, tranche B — nommer et supprimer une conversation (US-40, US-41).

Ce que cette suite prouve :

  1. **Deux conversations neuves ne portent jamais le même nom**, et le nom par
     défaut dit quel agent et quand.
  2. **Renommer tient après redémarrage** — un serveur neuf sur le même dossier
     de données liste la conversation sous son nouveau nom — et n'écrit **rien**
     dans le coffre (empreintes avant et après).
  3. **Une conversation d'avant la tranche** (document sans nom) est listée sans
     erreur, garde son fil et reçoit un nom par défaut.
  4. **Supprimer refuse en 409**, avec la raison, une conversation dont un tour
     tourne ; sinon elle disparaît du dossier de données et de la liste, et
     **elle seule** : les autres restent, le coffre est intact.
  5. Les refus sont nommés : nom vide ou trop long (400), conversation inconnue
     (404).
  6. **La page, dans un vrai Chromium** : le choix des conversations affiche le
     nom, renommer et supprimer marchent, supprimer la conversation ouverte
     bascule sur une autre, puis sur l'état vide quand il n'en reste aucune.

Usage : python3 tests/test_nommer_supprimer_conversation.py
"""

import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def empreintes(dossier):
    """Chemin → somme de chaque fichier : un coffre touché se voit ici."""
    resultat = {}
    for racine, _, fichiers in os.walk(dossier):
        for nom in fichiers:
            chemin = os.path.join(racine, nom)
            with open(chemin, "rb") as f:
                resultat[os.path.relpath(chemin, dossier)] = hashlib.sha256(f.read()).hexdigest()
    return resultat


class Client:
    def __init__(self, port, jeton):
        self.port, self.jeton = port, jeton

    def __call__(self, methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
        conn.request(methode, f"{chemin}?token={self.jeton}", body=donnees,
                     headers={"Content-Type": "application/json"} if donnees else {})
        reponse = conn.getresponse()
        brut = reponse.read()
        conn.close()
        return reponse.status, (json.loads(brut) if brut else {})


def demarrer(cfg):
    from obsia_ui import server

    srv = server.construire_serveur(cfg)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    time.sleep(0.2)
    return srv, fil


def arreter(srv, fil):
    srv.shutdown()
    srv.server_close()
    fil.join(timeout=5)


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-18b-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-18b-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent pour la suite\nread_only: true\n---\n\nBonjour.\n")
    # Une conversation d'avant la tranche : son document n'a ni nom ni date.
    ancienne = {
        "id": "a" * 32, "agent": "assistant", "fournisseur": "openai_compat", "modele": "m",
        "tours": [{"instruction": "Un tour d'avant.", "reponse": "Une réponse d'avant.", "termine": True}],
    }
    with open(os.path.join(donnees, f"{'a' * 32}.json"), "w", encoding="utf-8") as f:
        json.dump(ancienne, f)

    jeton = "jeton-tranche-18b"
    os.environ.update({
        "OBSIA_UI_TOKEN": jeton, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
    })
    from obsia_ui import config, session as module_session

    cfg = config.charger()
    avant = empreintes(coffre)
    srv, fil = demarrer(cfg)
    try:
        appel = Client(srv.server_address[1], jeton)

        # -- 3. la conversation d'avant la tranche ---------------------------
        statut, liste = appel("GET", "/sessions")
        anciennes = [s for s in liste.get("sessions", []) if s["id"] == "a" * 32]
        verifier("une conversation d'avant la tranche est listée dès le démarrage", statut == 200 and len(anciennes) == 1,
                 f"statut {statut}, {liste}")
        verifier("elle reçoit un nom par défaut qui nomme son agent",
                 bool(anciennes) and "assistant" in anciennes[0].get("nom", ""), str(anciennes))
        statut, etat = appel("GET", f"/sessions/{'a' * 32}")
        verifier("elle garde son fil", statut == 200 and len(etat.get("tours", [])) == 1)

        # -- 1. deux conversations neuves, deux noms -------------------------
        _, une = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
        _, deux = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
        _, liste = appel("GET", "/sessions")
        noms = {s["id"]: s.get("nom", "") for s in liste["sessions"]}
        verifier("deux conversations neuves du même agent ne portent pas le même nom",
                 noms.get(une["id"]) and noms.get(deux["id"]) and noms[une["id"]] != noms[deux["id"]], str(noms))
        verifier("le nom par défaut dit quel agent", "assistant" in noms.get(une["id"], ""))
        verifier("le nom par défaut dit quand (une heure hh:mm)",
                 any(c.isdigit() for c in noms.get(une["id"], "")) and ":" in noms.get(une["id"], ""))
        verifier("tous les noms de la liste sont distincts", len(set(noms.values())) == len(noms), str(noms))

        # -- 2. renommer -----------------------------------------------------
        statut, rep = appel("POST", f"/sessions/{une['id']}/nom", {"nom": "  Préparer la réunion  "})
        verifier("renommer répond 200 et rend le nom nettoyé", statut == 200 and rep.get("nom") == "Préparer la réunion",
                 f"{statut} {rep}")
        for corps, attendu in [({"nom": "   "}, 400), ({"nom": "x" * 121}, 400), ({}, 400)]:
            statut, rep = appel("POST", f"/sessions/{une['id']}/nom", corps)
            verifier(f"un nom refusé répond {attendu} avec la raison ({str(corps)[:20]})",
                     statut == attendu and bool(rep.get("erreur")), f"{statut} {rep}")
        statut, _ = appel("POST", f"/sessions/{'f' * 32}/nom", {"nom": "x"})
        verifier("renommer une conversation inconnue répond 404", statut == 404)
    finally:
        arreter(srv, fil)

    # Redémarrage : un serveur neuf, sur le même dossier de données.
    srv, fil = demarrer(config.charger())
    try:
        appel = Client(srv.server_address[1], jeton)
        _, liste = appel("GET", "/sessions")
        noms = {s["id"]: s.get("nom", "") for s in liste.get("sessions", [])}
        verifier("le nouveau nom survit à un redémarrage du serveur", noms.get(une["id"]) == "Préparer la réunion", str(noms))
        verifier("toutes les conversations sont relistées après redémarrage", len(noms) == 3, str(noms))

        # -- 4. supprimer ----------------------------------------------------
        statut, rep = appel("POST", f"/sessions/{deux['id']}/suppression")
        verifier("supprimer répond 200", statut == 200, f"{statut} {rep}")
        verifier("le document de la conversation supprimée a quitté le dossier de données",
                 not os.path.exists(os.path.join(donnees, f"{deux['id']}.json")))
        _, liste = appel("GET", "/sessions")
        restantes = {s["id"] for s in liste["sessions"]}
        verifier("seule la conversation visée a disparu", restantes == {une["id"], "a" * 32}, str(restantes))
        statut, _ = appel("GET", f"/sessions/{deux['id']}")
        verifier("la conversation supprimée répond 404 ensuite", statut == 404)
        statut, _ = appel("POST", f"/sessions/{deux['id']}/suppression")
        verifier("supprimer une conversation inconnue répond 404", statut == 404)
    finally:
        arreter(srv, fil)

    # Un tour qui tourne : le magasin refuse, avec la raison.
    magasin = module_session.MagasinDeSessions(tempfile.mkdtemp(prefix="obsia-18b-magasin-"))
    occupee = magasin.creer(agent="assistant", fournisseur="openai_compat", modele="m")
    magasin.demarrer_tour(occupee, "Un tour qui n'a pas fini.")
    try:
        magasin.supprimer(occupee.id)
        refuse, raison = False, ""
    except module_session.FilOccupe as exc:
        refuse, raison = True, str(exc)
    verifier("supprimer une conversation dont un tour tourne est refusé (FilOccupe → 409)", refuse)
    verifier("le refus dit pourquoi", "en cours" in raison, raison)
    verifier("la conversation occupée est toujours là", magasin.obtenir(occupee.id) is not None)

    # Une conversation supprimée ne revient pas : ni la fin d'un tour, ni un
    # renommage arrivé trop tard ne recréent son document (constat n°1).
    dossier_m = tempfile.mkdtemp(prefix="obsia-18b-resurrection-")
    magasin = module_session.MagasinDeSessions(dossier_m)
    vivante = magasin.creer(agent="assistant", fournisseur="openai_compat", modele="m")
    tour = magasin.demarrer_tour(vivante, "Un tour qui finira après la suppression.")
    magasin.terminer_tour(vivante, tour)
    magasin.supprimer(vivante.id)
    magasin._sauvegarder(vivante)  # l'écriture d'un tour qui finissait
    try:
        magasin.renommer(vivante, "trop tard")
    except ValueError:
        pass
    verifier("une écriture tardive ne recrée pas une conversation supprimée",
             not os.path.exists(os.path.join(dossier_m, f"{vivante.id}.json")), str(os.listdir(dossier_m)))
    verifier("aucun temporaire n'est laissé derrière", not [n for n in os.listdir(dossier_m) if n.endswith(".tmp")])

    # Un autre état du dossier, qui ressemble à une session, n'est pas adopté
    # (constat n°3).
    with open(os.path.join(dossier_m, "mcp.json"), "w", encoding="utf-8") as f:
        json.dump({"id": "x", "agent": "a", "fournisseur": "openai_compat", "modele": "m"}, f)
    verifier("un autre document JSON du dossier n'est pas pris pour une conversation",
             all(s.id != "x" for s in module_session.MagasinDeSessions(dossier_m).lister()))

    # Juste après un redémarrage, avant toute liste : le nom par défaut reste
    # distinct de ceux du disque (constat n°4).
    # L'heure est figée : à cheval sur deux minutes, les deux noms différeraient
    # même sans le correctif, et le test passerait pour rien.
    vraie_heure = module_session.time.time
    module_session.time.time = lambda: 1_790_000_000.0
    try:
        premier = module_session.MagasinDeSessions(dossier_m).creer(agent="assistant", fournisseur="openai_compat", modele="m")
        second = module_session.MagasinDeSessions(dossier_m).creer(agent="assistant", fournisseur="openai_compat", modele="m")
    finally:
        module_session.time.time = vraie_heure
    verifier("après un redémarrage, une conversation neuve ne reprend pas le nom d'une conversation du disque",
             premier.nom != second.nom, f"{premier.nom!r} / {second.nom!r}")
    shutil.rmtree(dossier_m, ignore_errors=True)

    verifier("le coffre n'a pas changé (empreintes avant et après)", empreintes(coffre) == avant)

    # -- 6. la page --------------------------------------------------------
    srv, fil = demarrer(config.charger())
    try:
        port = srv.server_address[1]
        sortie = subprocess.run(
            ["node", os.path.join(RACINE, "tests", "conversations.mjs"), f"http://127.0.0.1:{port}/?token={jeton}"],
            capture_output=True, text=True, timeout=240,
        )
        mesures = {m["scenario"]: m for m in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        if verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and mesures, sortie.stderr.strip()[-300:]):
            m = mesures.get("ouverture", {})
            verifier("le choix des conversations affiche les noms, pas « agent · modèle »",
                     "Préparer la réunion" in m.get("options", []) and not any(" · m" in o for o in m.get("options", [])),
                     str(m.get("options")))
            verifier("dans un vrai navigateur, le flux de la conversation s'ouvre sans jeton dans l'URL",
                     m.get("courante") and m.get("flux") == 1, f"courante={m.get('courante')!r} flux={m.get('flux')}")
            m = mesures.get("renommee", {})
            verifier("renommer depuis la page change le nom affiché", "Nom choisi à l'écran" in m.get("options", []),
                     str(m.get("options")))
            m = mesures.get("suppression-refusee-sans-confirmation", {})
            verifier("sans confirmation, rien n'est supprimé", m.get("nombre") == 2, str(m))
            m = mesures.get("supprimee-ouverte", {})
            verifier("supprimer la conversation ouverte bascule sur une autre",
                     m.get("nombre") == 1 and m.get("courante") and m.get("courante") != m.get("supprimee"), str(m))
            m = mesures.get("plus-aucune", {})
            verifier("quand il n'en reste aucune, l'état vide s'affiche", m.get("nombre") == 0 and m.get("etatVide"), str(m))
            verifier("aucune erreur de console", not any(mm.get("console") for mm in mesures.values()),
                     str([mm.get("console") for mm in mesures.values() if mm.get("console")]))
    finally:
        arreter(srv, fil)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nTranche 18B : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
