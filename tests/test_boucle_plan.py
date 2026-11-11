"""M1b-2b/3, étapes 1-2 (boucle d'équipe) : le départ, la pause et la revue du plan.

  1. `POST /sessions/<id>/boucle {demande}` sur une session d'équipe : 202,
     un tour du gestionnaire part, porteur de la demande, phase `plan`.
  2. Ce tour ne peut pas déléguer par bloc (`autoriser_delegation=False`) :
     un seul ticket, celui du registre (garde-fou 6).
  3. Le tour fini, la boucle passe en `revue`, le plan = la réponse ; aucun
     tour de membre n'est parti (rien avant l'approbation).
  4. `GET /sessions/<id>` montre la boucle.
  5. Refus : session sans équipe (409), demande vide (400), boucle déjà
     ouverte (409), session inconnue (404).

  6. `POST /sessions/<id>/revue {decision: "reviser", remarques}` : un nouveau
     tour du gestionnaire (sans délégation) porte plan et remarques ; phase
     `plan` puis `revue` ; remarques vides refusées (400).
  8. `{decision: "abandonner"}` ferme la boucle (cause dite) ; une boucle
     sans chantier est refusée dès le départ (409).
  7. `{decision: "approuver"}` : le serveur écrit le registre et la revue à la
     fin du carnet du chantier (copie datée, preview conservé, journal),
     phase `en_cours` ; décision inconnue
     400 ; hors phase `revue`, 409 ; le gestionnaire repart (étape 3).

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

CARNET = "0-PROJETS/OBSIA-UI/carnets/2026-11-10-OBSIA-UI-essai.md"
CARNET_TEXTE = """---
statut: en cours
agent: assistant
projet: OBSIA-UI
---
# Carnet d'essai

## Fil

- 2026-11-10 — départ.
"""

EQUIPE = """---
nom: duo
{chantier}agents:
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
    os.makedirs(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "carnets"))
    os.makedirs(os.path.join(coffre, "_MAINTENANCE"))
    with open(os.path.join(coffre, CARNET), "w") as f:
        f.write(CARNET_TEXTE)
    for nom in ("assistant", "visionnaire"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w") as f:
            f.write(AGENT.format(nom=nom))
    equipes = os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes")
    with open(os.path.join(equipes, "duo.md"), "w") as f:
        f.write(EQUIPE.format(chantier=f"chantier: {CARNET}\n"))
    with open(os.path.join(equipes, "sans.md"), "w") as f:
        f.write(EQUIPE.format(chantier="").replace("nom: duo", "nom: sans"))
    with open(os.path.join(equipes, "trio.md"), "w") as f:
        f.write(EQUIPE.format(chantier=f"chantier: {CARNET}\n").replace("nom: duo", "nom: trio"))
    # M2-1 : le coffre est un dépôt de données Git (la ligne de tour s'y commite).
    import subprocess
    for commande in (["init", "-q", "-b", "main"], ["config", "user.name", "essai"],
                     ["config", "user.email", "essai@exemple.invalid"], ["add", "-A"], ["commit", "-qm", "départ"]):
        subprocess.run(["git", "-C", coffre, *commande], capture_output=True)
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

        _, sans = requete("POST", f"{base}/sessions", {"equipe": "sans"})
        st, r = requete("POST", f"{base}/sessions/{sans['id']}/boucle", {"demande": "x"})
        verifier("5. boucle sans chantier : 409, aucun tour",
                 st == 409 and r.get("code") == "sans_chantier" and not vus, f"HTTP {st} {r} {vus}")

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
        verifier("1. la bulle montre la demande seule, pas la consigne",
                 tours and tours[0].get("affichage") == {"qui": "vous", "texte": "rédiger la note de cadrage"},
                 f"{tours[:1]}")
        verifier("1. le tour du gestionnaire porte la demande",
                 len(tours) == 1 and "rédiger la note de cadrage" in tours[0]["instruction"], f"{tours}")
        verifier("3. aucun tour de membre avant l'approbation",
                 all(t.get("agent") in ("", "assistant") for t in tours), f"{tours}")
        # 2. pas de délégation par bloc
        verifier("2. le tour du gestionnaire tourne sans délégation par bloc",
                 vus == [("assistant", False)], f"{vus}")

        # 7. décisions mal formées
        st, r = requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "peut-etre"})
        verifier("7. décision inconnue : 400", st == 400, f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "reviser", "remarques": " "})
        verifier("6. réviser sans remarques : 400", st == 400, f"HTTP {st} {r}")

        # 6. révision
        st, r = requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "reviser", "remarques": "ajoute une relecture"})
        verifier("6. réviser : 202, phase plan", st == 202 and r.get("boucle", {}).get("phase") == "plan", f"HTTP {st} {r}")
        verifier("6. de nouveau en revue après le tour", attendre(en_revue))
        _, e = requete("GET", f"{base}/sessions/{sid}")
        tours = e.get("tours", [])
        verifier("6. le second tour porte les remarques",
                 len(tours) == 2 and "ajoute une relecture" in tours[1]["instruction"], f"{tours}")
        verifier("6. la bulle montre les remarques",
                 len(tours) == 2 and (tours[1].get("affichage") or {}).get("texte") == "Réviser le plan : ajoute une relecture",
                 f"{tours[1:]}")
        verifier("6. révision sans délégation par bloc", vus[-1] == ("assistant", False), f"{vus}")

        # 8. abandonner : la boucle se ferme, une nouvelle peut s'ouvrir
        st, r = requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "abandonner", "remarques": "hors sujet"})
        verifier("8. abandonner : 200, phase abandonnee, cause dite",
                 st == 200 and r.get("boucle", {}).get("phase") == "abandonnee"
                 and "hors sujet" in r["boucle"].get("cause", ""), f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("8. plus rien à trancher : 409", st == 409, f"HTTP {st} {r}")

        # 7. approbation avec chantier
        _, s3 = requete("POST", f"{base}/sessions", {"equipe": "trio"})
        sid3 = s3["id"]
        st, r = requete("POST", f"{base}/sessions/{sid3}/revue", {"decision": "approuver"})
        verifier("7. hors revue : 409", st == 409, f"HTTP {st} {r}")
        requete("POST", f"{base}/sessions/{sid3}/boucle", {"demande": "cadrer l'essai"})

        def en_revue3():
            _, e = requete("GET", f"{base}/sessions/{sid3}")
            return (e.get("boucle") or {}).get("phase") == "revue"
        verifier("7. trio en revue", attendre(en_revue3))
        n_tours = len(vus)
        st, r = requete("POST", f"{base}/sessions/{sid3}/revue", {"decision": "approuver", "remarques": "ok pour moi"})
        verifier("7. approuver : 200, phase en_cours",
                 st == 200 and r.get("boucle", {}).get("phase") == "en_cours", f"HTTP {st} {r}")
        with open(os.path.join(coffre, CARNET)) as f:
            texte = f.read()
        verifier("7. le carnet garde son début", texte.startswith(CARNET_TEXTE), texte[:200])
        ajout = texte[len(CARNET_TEXTE):]
        verifier("7. le carnet porte la demande, le plan et la revue",
                 "cadrer l'essai" in ajout and "la complète" in ajout and "ok pour moi" in ajout, ajout)
        copies = os.listdir(os.path.join(coffre, "_MAINTENANCE", "copies"))
        previews = os.listdir(os.path.join(coffre, "_MAINTENANCE", "previews"))
        verifier("7. copie datée du carnet", len(copies) == 1, f"{copies}")
        verifier("7. preview conservé", len(previews) == 1, f"{previews}")
        with open(os.path.join(coffre, "_MAINTENANCE", "journal.md")) as f:
            journal = f.read()
        verifier("7. l'écriture est au journal", CARNET in journal, journal)
        verifier("7. l'approbation lance le gestionnaire, sans délégation (étape 3)",
                 attendre(lambda: len(vus) > n_tours) and vus[n_tours] == ("assistant", False), f"{vus}")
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
    main()
    sys.exit(1 if ECHECS else 0)
