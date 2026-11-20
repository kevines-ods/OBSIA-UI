"""M2-2 (boucle d'équipe) : blocage et remise à zéro.

Seuil 1, une remise permise (`OBSIA_UI_BOUCLE_BLOCAGE`, `OBSIA_UI_BOUCLE_REMISES`).

  1. Compteur au-delà du seuil : pas de ticket ; le gestionnaire refait faits et
     plan (tour sans délégation), la boucle repasse en `revue` — rien ne part
     vers un membre sans nouvel accord.
  2. La cause du blocage est dite ; compteur à 0 ; remises = 1 ; les membres
     repartent d'un contexte vierge (repère persisté dans la session), pas le
     gestionnaire.
  3. Le replan a sa ligne de tour au carnet ; les lignes se suivent.
  4. Approuvé, la boucle reprend ; un nouveau blocage au-delà de la limite de
     remises l'arrête, avec « où on en est ».
  5. Une valeur illisible de OBSIA_UI_BOUCLE_BLOCAGE est refusée au démarrage.
  6. FINIR l emporte sur le blocage.
  7. Abandon pendant une revue de replan ; une nouvelle boucle oublie les repères.
  8. Réinitialiser vide les repères.

Usage : python3 tests/test_boucle_blocage.py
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
  - visionnaire | openai_compat | {membre} | relecteur
---
Une équipe de test.
"""

# Le gestionnaire scripté : le plan, puis un ticket, puis « satisfaite ».
REPONSES = []


def _sequence_scriptee():
    import fake_openai
    if fake_openai.tour_de_travail(fake_openai.DERNIER_CORPS):
        return [{"choices": [{"delta": {"content": fake_openai.TRAVAIL}}]}]
    texte = REPONSES.pop(0) if REPONSES else "plus rien de prévu"
    return [{"choices": [{"delta": {"content": texte}}]}]


def phase(base, sid):
    _, e = requete("GET", f"{base}/sessions/{sid}")
    return e, (e.get("boucle") or {})


def main():
    import fake_openai
    fake_openai.SCENARIOS["gest-boucle"] = _sequence_scriptee
    racine = tempfile.mkdtemp(prefix="obsia-boucle-blocage-")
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
        f.write(EQUIPE.format(nom="scripte", carnet=CARNET, modele="gest-boucle", membre="test-model"))
    with open(os.path.join(equipes, "bavard.md"), "w") as f:
        f.write(EQUIPE.format(nom="bavard", carnet=CARNET, modele="test-model", membre="test-model"))
    with open(os.path.join(equipes, "lent.md"), "w") as f:
        f.write(EQUIPE.format(nom="lent", carnet=CARNET, modele="gest-boucle", membre="boucle"))
    # M2-1 : le coffre est un dépôt de données Git (la ligne de tour s'y commite).
    import subprocess
    for commande in (["init", "-q", "-b", "main"], ["config", "user.name", "essai"],
                     ["config", "user.email", "essai@exemple.invalid"], ["add", "-A"], ["commit", "-qm", "départ"]):
        subprocess.run(["git", "-C", coffre, *commande], capture_output=True)
    serveur_openai, port = fake_openai.demarrer()
    avant_env = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle", "OBSIA_UI_BOUCLE_LIMITE": "10", "OBSIA_UI_BOUCLE_BLOCAGE": "1", "OBSIA_UI_BOUCLE_REMISES": "1",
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
    from obsia_ui.session import MagasinDeSessions
    signaux = []
    origine_signal = MagasinDeSessions.signaler_boucle
    MagasinDeSessions.signaler_boucle = lambda self, ident: (signaux.append(ident), origine_signal(self, ident))
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        def parcours_jusqu_a_revue(equipe):
            _, s_ = requete("POST", f"{base}/sessions", {"equipe": equipe})
            requete("POST", f"{base}/sessions/{s_['id']}/boucle", {"demande": "cadrer"})
            verifier(f"{equipe} en revue", attendre(lambda: phase(base, s_["id"])[1].get("phase") == "revue"))
            return s_["id"]

        bloque = registre_json(membre="visionnaire", consigne="relis", progres=False)
        REPONSES[:] = ["1. [visionnaire] relire", bloque, bloque, "2. [visionnaire] autre approche", bloque, bloque]
        sid = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})

        def remise_en_revue():
            b = phase(base, sid)[1]
            return b.get("phase") == "revue" and b.get("remises") == 1
        verifier("1. blocage : nouveau plan en revue", attendre(remise_en_revue), f"{phase(base, sid)[1]}")
        e, b = phase(base, sid)
        verifier("1. l'écran est prévenu quand la boucle avance (événement « boucle »)", sid in signaux, f"{signaux}")
        verifier("1. le plan en revue est le replan", "autre approche" in (b.get("plan") or ""), f"{b}")
        verifier("2. la cause du blocage est dite", "au-delà du seuil de 1" in (b.get("blocage") or ""), f"{b}")
        verifier("2. compteur remis à 0", b.get("compteur") == 0, f"{b}")
        verifier("2. les tours de membres ne repartent pas à zéro (la limite compte toute la boucle)",
                 b.get("tours") == 1, f"{b}")
        agents = [t.get("agent") for t in e.get("tours", [])]
        # M3 : un tour de travail du gestionnaire précède chacun de ses registres.
        verifier("1. tours : plan, travail, registre, membre, travail, registre, replan "
                 "(aucun ticket après le blocage)",
                 agents == ["assistant", "assistant", "assistant", "visionnaire", "assistant", "assistant",
                            "assistant"], f"{agents}")
        verifier("1. le replan tourne sans délégation", vus[-1] == ("assistant", "gest-boucle", False), f"{vus}")
        with open(os.path.join(donnees, f"{sid}.json")) as f:
            stockee = json.load(f)
        verifier("2. membres remis à zéro, repère persisté ; pas le gestionnaire",
                 stockee.get("debut_membres") == {"visionnaire": 6}, f"{stockee.get('debut_membres')}")
        with open(os.path.join(coffre, CARNET)) as f:
            lignes = [l for l in f.read().splitlines() if l.startswith("- tour ")]
        verifier("3. le replan a sa ligne, les lignes se suivent",
                 lignes == ["- tour 1 | assistant | termine | compteur 1",
                            "- tour 2 | visionnaire | termine | compteur 1",
                            "- tour 3 | assistant | termine | compteur 2",
                            "- tour 4 | assistant | termine | compteur 0"], f"{lignes}")

        # 4. approuvé : la boucle reprend, puis bloque au-delà de la limite de remises
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("4. second blocage : arrêt", attendre(lambda: phase(base, sid)[1].get("phase") == "arretee"),
                 f"{phase(base, sid)[1]}")
        cause = phase(base, sid)[1].get("cause") or ""
        verifier("4. cause : limite de remises, où on en est",
                 "limite de 1 remise" in cause and "où on en est" in cause, cause)

        # 6. FINIR l'emporte sur le blocage
        REPONSES[:] = ["1. [visionnaire] relire", bloque, registre_json(satisfaite=True, membre="", consigne="", progres=False)]
        sid6 = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid6}/revue", {"decision": "approuver"})
        verifier("6. demande satisfaite malgré le compteur : la boucle finit, pas de remise",
                 attendre(lambda: phase(base, sid6)[1].get("phase") == "finie")
                 and phase(base, sid6)[1].get("remises") == 0, f"{phase(base, sid6)[1]}")

        # 7. abandon pendant une revue de replan ; une nouvelle boucle oublie les repères
        REPONSES[:] = ["1. [visionnaire] relire", bloque, bloque, "2. replan"]
        sid7 = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid7}/revue", {"decision": "approuver"})
        verifier("7. replan en revue", attendre(lambda: phase(base, sid7)[1].get("remises") == 1
                                                 and phase(base, sid7)[1].get("phase") == "revue"))
        st, r = requete("POST", f"{base}/sessions/{sid7}/revue", {"decision": "abandonner"})
        verifier("7. abandon pendant la revue de replan", st == 200 and r["boucle"]["phase"] == "abandonnee", f"{r}")
        REPONSES[:] = ["1. nouveau"]
        requete("POST", f"{base}/sessions/{sid7}/bilan", {"decision": "refuser"})
        requete("POST", f"{base}/sessions/{sid7}/boucle", {"demande": "autre chose"})
        attendre(lambda: phase(base, sid7)[1].get("phase") == "revue")
        with open(os.path.join(donnees, f"{sid7}.json")) as f:
            verifier("7. nouvelle boucle : repères des membres oubliés", json.load(f).get("debut_membres") == {})
        # Un carnet ne porte qu'une boucle ouverte : on referme celle-ci.
        requete("POST", f"{base}/sessions/{sid7}/revue", {"decision": "abandonner"})
        requete("POST", f"{base}/sessions/{sid7}/bilan", {"decision": "refuser"})

        # 8. réinitialiser vide les repères
        REPONSES[:] = ["1. [visionnaire] relire", bloque, bloque, "2. replan"]
        sid8 = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid8}/revue", {"decision": "approuver"})
        attendre(lambda: phase(base, sid8)[1].get("remises") == 1 and phase(base, sid8)[1].get("phase") == "revue")
        requete("POST", f"{base}/sessions/{sid8}/reinitialisation", {"accord": False})
        with open(os.path.join(donnees, f"{sid8}.json")) as f:
            verifier("8. réinitialiser vide les repères", json.load(f).get("debut_membres") == {})
    finally:
        SessionsMixin._executer_tour = origine
        MagasinDeSessions.signaler_boucle = origine_signal
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant_env)

    # 5. valeur illisible refusée au démarrage
    import subprocess
    sortie = subprocess.run([sys.executable, "-c", "from obsia_ui import config; config.charger()"],
                            cwd=RACINE, capture_output=True, text=True,
                            env={**os.environ, "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": tempfile.mkdtemp(),
                                 "OBSIA_UI_BOUCLE_BLOCAGE": "zéro"})
    verifier("5. OBSIA_UI_BOUCLE_BLOCAGE illisible : refus au démarrage",
             sortie.returncode != 0 and "OBSIA_UI_BOUCLE_BLOCAGE" in sortie.stderr, sortie.stderr[-200:])

    print()
    print(f"{len(ECHECS)} échec(s)" if ECHECS else "Tout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
