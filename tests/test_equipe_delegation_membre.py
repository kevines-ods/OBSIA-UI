"""Tranche 3 (équipe par tickets) : inclusion nommée des délégués hors équipe.

Dans une session d'équipe, une délégation qui vise un agent HORS de
l'équipe est acceptée et nommée dans le compte rendu transmis aux membres
suivants. Pas de rotation : la consigne de l'utilisateur est exécutée par le
premier membre (déjà le cas, figé ici).

  1. Délégation vers un membre de l'équipe : acceptée.
  2. Délégation vers un agent hors équipe : exécutée, tour nommé par l'agent
     réel, et compte rendu borné transmis au membre suivant.
  3. La consigne utilisateur d'une session d'équipe vise le premier membre.

Usage : python3 tests/test_equipe_delegation_membre.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error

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


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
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
  - assistant | openai_compat | test-model-delegation-zone-propre | premier
  - visionnaire | openai_compat | test-model | relecteur
---

Une équipe de test.
"""


def main():
    import fake_openai
    racine = tempfile.mkdtemp(prefix="obsia-equipe-t3-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes"))
    os.makedirs(donnees)
    for nom in ("assistant", "visionnaire", "etranger"):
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
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "duo"})
        verifier("session d'équipe créée", st == 201, f"HTTP {st} {s}")
        verifier("la session démarre sur le premier membre (pas de rotation)",
                 s.get("agent") == "assistant", f"agent={s.get('agent')}")

        # délégation vers un membre puis hors équipe, via _traiter_delegation directement
        import types
        from obsia_ui.gestionnaire.sessions import SessionsMixin
        magasin = srv.dependances.magasin
        session = magasin.obtenir(s["id"])
        executes = []
        # Signature exacte de SessionsMixin._executer_tour (dette #157 : plus
        # de `**kw`, qui aurait avalé un changement de signature en silence).
        def faux_executer(sess, tour, agent, fournisseur, modele, autoriser_delegation,
                          modele_outil="", mcp_demandes=None):
            # Plus long que memoire.RESUME_BORNE, queue reconnaissable : la
            # borne tête + queue du compte rendu s'éprouve ici.
            tour.reponse = "fait " + "x" * 900 + " QUEUE-RECONNAISSABLE"
            tour.termine = True
            executes.append(tour.agent)
        faux_gestionnaire = types.SimpleNamespace(deps=srv.dependances, _executer_tour=faux_executer,
                                                  _version_du_membre=lambda session, agent: None)

        t1 = magasin.demarrer_tour(session, "délègue à un membre", agent="assistant")
        SessionsMixin._traiter_delegation(
            faux_gestionnaire, session, t1,
            {"agent": "visionnaire", "fournisseur": "openai_compat", "modele": "test-model",
             "instruction": "relit"})
        _, etat = requete("GET", f"{base}/sessions/{s['id']}", "j")
        deleg = [t.get("delegation") for t in etat.get("tours", []) if t.get("delegation")]
        verifier("délégation vers un membre de l'équipe acceptée",
                 any(d.get("statut") == "acceptee" and d.get("agent") == "visionnaire" for d in deleg),
                 f"{deleg}")
        verifier("le tour délégué porte l'agent membre", "visionnaire" in executes, f"{executes}")

        t2 = magasin.demarrer_tour(session, "délègue hors équipe", agent="assistant")
        SessionsMixin._traiter_delegation(
            faux_gestionnaire, session, t2,
            {"agent": "etranger", "fournisseur": "openai_compat", "modele": "test-model",
             "instruction": "hors équipe"})
        _, etat = requete("GET", f"{base}/sessions/{s['id']}", "j")
        agents_tours = [t.get("agent") for t in etat.get("tours", [])]
        deleg = [t.get("delegation") for t in etat.get("tours", []) if t.get("delegation")]
        verifier("délégation hors équipe incluse nommée (acceptée, tour créé pour l'agent réel)",
                 "etranger" in agents_tours
                 and any(d.get("statut") == "acceptee" and d.get("agent") == "etranger" for d in deleg),
                 f"agents={agents_tours} delegations={deleg}")
        # le tour du délégué hors équipe est transmis au membre suivant comme
        # compte rendu borné nommé (mécanisme des tranches 1 et 2)
        # Dette #157 : vu du membre SUIVANT (pas du délégant), sur un vrai tour
        # courant — ce que ce membre recevra réellement à son tour.
        from obsia_ui import memoire
        t3 = magasin.demarrer_tour(session, "à toi", agent="visionnaire")
        session2 = magasin.obtenir(s["id"])
        hist = memoire.historique_equipe(session2.tours, t3, "visionnaire")
        texte = json.dumps(hist, ensure_ascii=False)
        verifier("le compte rendu borné de l'agent hors équipe est transmis au membre suivant",
                 "etranger" in texte and "termine" in texte and "fait" in texte, texte[-300:])
        cr_etranger = [m["content"] for m in hist if "etranger" in m.get("content", "")]
        verifier("le compte rendu d'un autre agent est borné (tête + queue, marque de coupe)",
                 bool(cr_etranger) and "[… …]" in cr_etranger[0]
                 and "QUEUE-RECONNAISSABLE" in cr_etranger[0]
                 and len(cr_etranger[0]) < memoire.RESUME_BORNE + 200, f"{cr_etranger[:1]}")
        verifier("le tour courant est bien dans la session (l'exclusion n'est pas vide)",
                 any(t is t3 for t in session2.tours))
        verifier("le membre suivant ne reçoit pas son propre tour courant",
                 "à toi" not in texte, texte[-300:])
        verifier("le membre suivant reçoit son propre tour précédent en entier (consigne comprise)",
                 any(m.get("role") == "user" and m.get("content") == "relit" for m in hist), texte[:300])
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
