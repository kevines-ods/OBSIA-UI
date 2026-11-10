"""M1b-2b/3, étape 3 (boucle d'équipe) : les tours après l'approbation du plan.

  1. L'approbation lance un tour du gestionnaire (sans délégation par bloc)
     qui rend le registre de progression.
  2. TICKET : un tour du membre désigné part, avec la consigne du registre,
     sous le fournisseur et le modèle que l'équipe lui donne, sans délégation.
  3. Le tour du membre fini, le gestionnaire est relancé ; `demande_satisfaite`
     vrai : la boucle finit (phase `finie`), aucun tour de plus.
  4. Une réponse sans registre vaut une seconde demande (tour du gestionnaire
     qui en porte la cause), puis l'arrêt (phase `arretee`, cause dite).

Usage : python3 tests/test_boucle_tours.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

from test_boucle_plan import AGENT, CARNET, CARNET_TEXTE, attendre, requete  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition

from test_boucle_moteur import reponse as registre_json  # noqa: E402
from test_registre_de_progression import SCHEMA  # noqa: E402

EQUIPE = """---
nom: {nom}
chantier: {carnet}
agents:
  - assistant | openai_compat | {modele} | gestionnaire
  - visionnaire | openai_compat | test-model | relecteur
---
Une équipe de test.
"""

# Le gestionnaire scripté : le plan, puis un ticket, puis « satisfaite ».
REPONSES = []


def _sequence_scriptee():
    texte = REPONSES.pop(0) if REPONSES else "plus rien de prévu"
    return [{"choices": [{"delta": {"content": texte}}]}]


def phase(base, sid):
    _, e = requete("GET", f"{base}/sessions/{sid}")
    return e, (e.get("boucle") or {})


def main():
    import fake_openai
    fake_openai.SCENARIOS["gest-boucle"] = _sequence_scriptee
    REPONSES.extend([
        "1. [visionnaire] relire -> un avis",
        registre_json(membre="visionnaire", consigne="relis le cadrage"),
        registre_json(satisfaite=True, membre="", consigne=""),
    ])
    racine = tempfile.mkdtemp(prefix="obsia-boucle-tours-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    from obsia_ui import registre
    os.makedirs(os.path.join(coffre, *registre.CHEMIN_SCHEMA[:-1]))
    with open(os.path.join(coffre, *registre.CHEMIN_SCHEMA), "w") as f:
        json.dump(SCHEMA, f)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    equipes = os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes")
    os.makedirs(equipes)
    os.makedirs(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "carnets"))
    os.makedirs(os.path.join(coffre, "_MAINTENANCE"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, CARNET), "w") as f:
        f.write(CARNET_TEXTE)
    for nom in ("assistant", "visionnaire"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w") as f:
            f.write(AGENT.format(nom=nom))
    with open(os.path.join(equipes, "scripte.md"), "w") as f:
        f.write(EQUIPE.format(nom="scripte", carnet=CARNET, modele="gest-boucle"))
    with open(os.path.join(equipes, "bavard.md"), "w") as f:
        f.write(EQUIPE.format(nom="bavard", carnet=CARNET, modele="test-model"))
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
    vus = []
    origine = SessionsMixin._executer_tour

    def espion(self, session, tour, agent, fournisseur, modele, autoriser_delegation, *a, **k):
        vus.append((tour.agent or session.agent, modele, autoriser_delegation))
        return origine(self, session, tour, agent, fournisseur, modele, autoriser_delegation, *a, **k)

    SessionsMixin._executer_tour = espion
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        # 1-3. le parcours complet
        _, s = requete("POST", f"{base}/sessions", {"equipe": "scripte"})
        sid = s["id"]
        requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "cadrer"})
        verifier("plan en revue", attendre(lambda: phase(base, sid)[1].get("phase") == "revue"))
        st, r = requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("approuver : 200", st == 200, f"HTTP {st} {r}")
        verifier("3. la boucle finit", attendre(lambda: phase(base, sid)[1].get("phase") == "finie"),
                 f"{phase(base, sid)[1]}")
        e, b = phase(base, sid)
        tours = e.get("tours", [])
        agents = [t.get("agent") for t in tours]
        verifier("1-3. tours : plan, registre, membre, registre",
                 agents == ["assistant", "assistant", "visionnaire", "assistant"], f"{agents}")
        verifier("2. le membre reçoit la consigne du registre",
                 len(tours) > 2 and "relis le cadrage" in tours[2]["instruction"], f"{tours[2:3]}")
        verifier("2. le membre tourne sous son modèle, sans délégation",
                 ("visionnaire", "test-model", False) in vus, f"{vus}")
        verifier("1. tout tour de gestionnaire sans délégation",
                 all(not d for a, _, d in vus if a == "assistant"), f"{vus}")
        verifier("3. la vue compte un tour de membre", b.get("tours") == 1, f"{b}")

        # 4. seconde demande puis arrêt
        n = len(vus)
        _, s2 = requete("POST", f"{base}/sessions", {"equipe": "bavard"})
        sid2 = s2["id"]
        requete("POST", f"{base}/sessions/{sid2}/boucle", {"demande": "cadrer"})
        verifier("bavard en revue", attendre(lambda: phase(base, sid2)[1].get("phase") == "revue"))
        requete("POST", f"{base}/sessions/{sid2}/revue", {"decision": "approuver"})
        verifier("4. la boucle s'arrête", attendre(lambda: phase(base, sid2)[1].get("phase") == "arretee"),
                 f"{phase(base, sid2)[1]}")
        e2, b2 = phase(base, sid2)
        verifier("4. la cause est dite", "seconde réponse inutilisable" in (b2.get("cause") or ""), f"{b2}")
        tours2 = e2.get("tours", [])
        verifier("4. plan, registre, seconde demande : trois tours du gestionnaire",
                 [t.get("agent") for t in tours2] == ["assistant"] * 3, f"{[t.get('agent') for t in tours2]}")
        verifier("4. la seconde demande porte la cause",
                 len(tours2) == 3 and "registre" in tours2[2]["instruction"].lower(), f"{tours2[-1:]}")
        verifier("4. aucun tour de membre", all(a == "assistant" for a, _, _ in vus[n:]), f"{vus[n:]}")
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
