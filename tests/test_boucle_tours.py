"""M1b-2b/3, étape 3 (boucle d'équipe) : les tours après l'approbation du plan.

  1. L'approbation lance un tour du gestionnaire (sans délégation par bloc)
     qui rend le registre de progression.
  2. TICKET : un tour du membre désigné part, avec la consigne du registre,
     sous le fournisseur et le modèle que l'équipe lui donne, sans délégation.
  3. Le tour du membre fini, le gestionnaire est relancé ; `demande_satisfaite`
     vrai : la boucle finit (phase `finie`), aucun tour de plus.
  5. Arrêt pendant le tour d'un membre : la boucle s'arrête, le gestionnaire
     n'est pas relancé.
  6. La limite vient de la configuration (`OBSIA_UI_BOUCLE_LIMITE`) : au-delà,
     arrêt avec la limite pour cause.
  7. Carnet disparu à l'approbation : 409, rien d'écrit, le plan reste en
     revue (on peut encore l'abandonner).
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
    equipes = os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes")
    os.makedirs(equipes)
    os.makedirs(os.path.join(coffre, "PROJETS", "OBSIA-UI", "carnets"))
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
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle", "OBSIA_UI_BOUCLE_LIMITE": "2",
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
        def liberer():
            # M3 (US-104) : toutes les équipes de la suite visent le même carnet ;
            # un scénario qui veut une conversation neuve supprime les autres.
            for s_ in [s_ for s_ in srv.dependances.magasin.lister() if s_.chantier == CARNET]:
                requete("POST", f"{base}/sessions/{s_.id}/suppression", {})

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
        # M3 : un tour de travail du gestionnaire précède chacun de ses registres.
        verifier("1-3. tours : plan, travail, registre, membre, travail, registre",
                 agents == ["assistant", "assistant", "assistant", "visionnaire", "assistant", "assistant"],
                 f"{agents}")
        verifier("2. le membre reçoit la consigne du registre",
                 len(tours) > 3 and "relis le cadrage" in tours[3]["instruction"], f"{tours[3:4]}")
        verifier("2. le membre tourne sous son modèle, sans délégation",
                 ("visionnaire", "test-model", False) in vus, f"{vus}")
        verifier("1. tout tour de gestionnaire sans délégation",
                 all(not d for a, _, d in vus if a == "assistant"), f"{vus}")
        verifier("1-3. les relances du gestionnaire sont étiquetées « boucle »",
                 [(t.get("affichage") or {}).get("qui") for t in tours] == ["vous", "boucle", "boucle", None,
                                                                             "boucle", "boucle"],
                 f"{[t.get('affichage') for t in tours]}")
        with open(os.path.join(coffre, CARNET)) as f:
            lignes = [l for l in f.read().splitlines() if l.startswith("- tour ")]
        verifier("M2-1. une ligne de tour par tour de la boucle, gestionnaire compris",
                 lignes == ["- tour 1 | assistant | termine | compteur 0",
                            "- tour 2 | visionnaire | termine | compteur 0",
                            "- tour 3 | assistant | termine | compteur 0"], f"{lignes}")
        import subprocess
        sujets = subprocess.run(["git", "-C", coffre, "log", "--format=%s"], capture_output=True, text=True).stdout
        verifier("M2-1. chaque ligne a son commit marqué, le registre approuvé le sien",
                 sujets.count("obsia-ui : ligne de tour") == 3 and "obsia-ui : registre approuvé" in sujets, sujets)
        verifier("3. la vue compte un tour de membre", b.get("tours") == 1, f"{b}")

        # 4. seconde demande puis arrêt
        n = len(vus)
        liberer()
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
        verifier("4. plan, travail, registre, seconde demande : quatre tours du gestionnaire",
                 [t.get("agent") for t in tours2] == ["assistant"] * 4, f"{[t.get('agent') for t in tours2]}")
        verifier("4. la seconde demande porte la cause, sans tour de travail avant elle",
                 len(tours2) == 4 and "pas un registre utilisable" in tours2[3]["instruction"], f"{tours2[-1:]}")
        verifier("4. aucun tour de membre", all(a == "assistant" for a, _, _ in vus[n:]), f"{vus[n:]}")

        def parcours_jusqu_a_revue(equipe):
            liberer()
            _, s_ = requete("POST", f"{base}/sessions", {"equipe": equipe})
            requete("POST", f"{base}/sessions/{s_['id']}/boucle", {"demande": "cadrer"})
            verifier(f"{equipe} en revue", attendre(lambda: phase(base, s_["id"])[1].get("phase") == "revue"))
            return s_["id"]

        # 5. arrêt pendant le tour d'un membre (modèle « boucle » : il pense sans fin)
        REPONSES[:] = ["1. [visionnaire] relire", registre_json(membre="visionnaire", consigne="relis")]
        sid5 = parcours_jusqu_a_revue("lent")
        requete("POST", f"{base}/sessions/{sid5}/revue", {"decision": "approuver"})
        verifier("5. le membre est en train de tourner",
                 attendre(lambda: any(t.get("agent") == "visionnaire" and not t.get("termine")
                                      for t in phase(base, sid5)[0].get("tours", []))))
        requete("POST", f"{base}/sessions/{sid5}/arret", {})
        verifier("5. la boucle s'arrête", attendre(lambda: phase(base, sid5)[1].get("phase") == "arretee"),
                 f"{phase(base, sid5)[1]}")
        e5, b5 = phase(base, sid5)
        verifier("5. cause : arrêtée par la personne", "personne" in (b5.get("cause") or ""), f"{b5}")
        verifier("5. aucun gestionnaire relancé après l'arrêt",
                 [t.get("agent") for t in e5.get("tours", [])] == ["assistant", "assistant", "assistant", "visionnaire"],
                 f"{[t.get('agent') for t in e5.get('tours', [])]}")

        # 5 bis. arrêt pendant un membre, mais la ligne du tour arrêté est refusée
        # (carnet modifié non commité) : c'est sa cause qui reste
        REPONSES[:] = ["1. [visionnaire] relire", registre_json(membre="visionnaire", consigne="relis")]
        sid5b = parcours_jusqu_a_revue("lent")
        requete("POST", f"{base}/sessions/{sid5b}/revue", {"decision": "approuver"})
        attendre(lambda: any(t.get("agent") == "visionnaire" and not t.get("termine")
                             for t in phase(base, sid5b)[0].get("tours", [])))
        with open(os.path.join(coffre, CARNET), "a") as f:
            f.write("- note non commitée\n")
        requete("POST", f"{base}/sessions/{sid5b}/arret", {})
        verifier("5 bis. arrêtée", attendre(lambda: phase(base, sid5b)[1].get("phase") == "arretee"))
        cause = phase(base, sid5b)[1].get("cause") or ""
        verifier("5 bis. la cause est le refus de la ligne, pas un arrêt prêté à la personne",
                 cause.startswith("ligne de tour refusée"), cause)
        import subprocess
        subprocess.run(["git", "-C", coffre, "commit", "-qam", "note"], capture_output=True)

        # 6. limite de configuration (2) : le troisième ticket n'part pas
        REPONSES[:] = ["1. [visionnaire] relire"] + [registre_json(membre="visionnaire", consigne="encore")] * 3
        sid6 = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid6}/revue", {"decision": "approuver"})
        verifier("6. arrêt à la limite", attendre(lambda: phase(base, sid6)[1].get("phase") == "arretee"),
                 f"{phase(base, sid6)[1]}")
        _, b6 = phase(base, sid6)
        verifier("6. cause : limite de 2 tours, deux tickets partis",
                 "limite de 2 tours" in (b6.get("cause") or "") and b6.get("tours") == 2, f"{b6}")

        # 7. carnet disparu à l'approbation
        REPONSES[:] = ["1. [visionnaire] relire"]
        sid7 = parcours_jusqu_a_revue("scripte")
        os.rename(os.path.join(coffre, CARNET), os.path.join(coffre, CARNET + ".ailleurs"))
        copies_avant = os.listdir(os.path.join(coffre, "_MAINTENANCE", "copies"))
        st, r = requete("POST", f"{base}/sessions/{sid7}/revue", {"decision": "approuver"})
        verifier("7. carnet absent : 409", st == 409 and r.get("code") == "carnet_refuse", f"HTTP {st} {r}")
        verifier("7. rien d'écrit", os.listdir(os.path.join(coffre, "_MAINTENANCE", "copies")) == copies_avant
                 and not os.path.exists(os.path.join(coffre, CARNET)))
        verifier("7. le plan reste en revue", phase(base, sid7)[1].get("phase") == "revue")
        st, r = requete("POST", f"{base}/sessions/{sid7}/revue", {"decision": "abandonner"})
        verifier("7. on peut l'abandonner", st == 200, f"HTTP {st} {r}")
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
