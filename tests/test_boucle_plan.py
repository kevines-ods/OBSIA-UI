"""M1b-2b/3, étape 1 (boucle d'équipe) : le départ et la pause sur le plan.

  1. `POST /sessions/<id>/boucle {demande}` sur une session d'équipe : 202,
     un tour du gestionnaire part, porteur de la demande, phase `plan`.
  2. Ce tour ne peut pas déléguer par bloc (`autoriser_delegation=False`) :
     un seul ticket, celui du registre (garde-fou 6).
  3. Le tour fini, la boucle passe en `revue`, le plan = la réponse ; aucun
     tour de membre n'est parti (rien avant l'approbation).
  4. `GET /sessions/<id>` montre la boucle.
  5. Refus : session sans équipe (409), demande vide (400), boucle déjà
     ouverte (409), session inconnue (404).

Usage : python3 tests/test_boucle_plan.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def requete(methode, url, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(url, data=data, method=methode,
                                 headers={"Authorization": "Bearer j", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


AGENT = """---
schema: 1
kind: agent
name: {nom}
description: agent de test
read_only: false
---
# {nom} de test
"""

EQUIPE = """---
nom: duo
chantier: ""
agents:
  - assistant | openai_compat | test-model | gestionnaire
  - visionnaire | openai_compat | test-model | relecteur
---
Une équipe de test.
"""


def attendre(condition, delai=10.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.05)
    return False


def main():
    import fake_openai
    racine = tempfile.mkdtemp(prefix="obsia-boucle-plan-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes"))
    os.makedirs(donnees)
    for nom in ("assistant", "visionnaire"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w") as f:
            f.write(AGENT.format(nom=nom))
    with open(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes", "duo.md"), "w") as f:
        f.write(EQUIPE)
    serveur_openai, port = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server
    from obsia_ui.gestionnaire.sessions import SessionsMixin
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    # On observe les appels à `_executer_tour` sans les remplacer.
    vus = []
    origine = SessionsMixin._executer_tour

    def espion(self, session, tour, agent, fournisseur, modele, autoriser_delegation, *a, **k):
        vus.append((tour.agent or session.agent, autoriser_delegation))
        return origine(self, session, tour, agent, fournisseur, modele, autoriser_delegation, *a, **k)

    SessionsMixin._executer_tour = espion
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        _, s = requete("POST", f"{base}/sessions", {"equipe": "duo"})
        sid = s["id"]

        # 5. refus
        st, _ = requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "   "})
        verifier("5. demande vide : 400", st == 400, f"HTTP {st}")
        st, _ = requete("POST", f"{base}/sessions/inconnue/boucle", {"demande": "x"})
        verifier("5. session inconnue : 404", st == 404, f"HTTP {st}")
        _, seule = requete("POST", f"{base}/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"})
        st, r = requete("POST", f"{base}/sessions/{seule['id']}/boucle", {"demande": "x"})
        verifier("5. session sans équipe : 409", st == 409, f"HTTP {st} {r}")

        # 1. départ
        st, r = requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "rédiger la note de cadrage"})
        verifier("1. départ : 202", st == 202, f"HTTP {st} {r}")
        verifier("1. phase plan", r.get("boucle", {}).get("phase") == "plan", f"{r}")
        st, r2 = requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "autre"})
        verifier("5. boucle déjà ouverte : 409", st == 409, f"HTTP {st} {r2}")

        # 3. revue
        def en_revue():
            _, e = requete("GET", f"{base}/sessions/{sid}")
            return (e.get("boucle") or {}).get("phase") == "revue"
        verifier("3. le tour fini, la boucle passe en revue", attendre(en_revue))
        _, e = requete("GET", f"{base}/sessions/{sid}")
        b = e.get("boucle") or {}
        verifier("4. GET montre la boucle et le plan", "la complète" in (b.get("plan") or ""), f"{b}")
        tours = e.get("tours", [])
        verifier("1. le tour du gestionnaire porte la demande",
                 len(tours) == 1 and "rédiger la note de cadrage" in tours[0]["instruction"], f"{tours}")
        verifier("3. aucun tour de membre avant l'approbation",
                 all(t.get("agent") in ("", "assistant") for t in tours), f"{tours}")
        # 2. pas de délégation par bloc
        verifier("2. le tour du gestionnaire tourne sans délégation par bloc",
                 vus == [("assistant", False)], f"{vus}")
    finally:
        SessionsMixin._executer_tour = origine
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
