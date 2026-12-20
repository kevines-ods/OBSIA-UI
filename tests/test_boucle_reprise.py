"""M2-3 (boucle d'équipe) : la reprise après un redémarrage de l'interface.

Le redémarrage se simule en oubliant l'état de boucle en mémoire
(`boucle.REGISTRE`) : la session, le carnet et `bilans.json` restent.

  1. Une boucle dont le carnet porte, depuis son repère, un registre et des
     lignes de tour sans bilan — et sans bilan en attente — se présente
     `suspendue` : demande, plan, lignes et remises relus au carnet.
  2. Reprendre refuse (409) si un membre sollicité n'est plus dans le coffre,
     en le nommant.
  3. Reprendre : un tour du gestionnaire porteur des lignes relues, sans
     délégation, avec sa ligne de tour ; puis revue — rien ne repart vers un
     membre sans nouvel accord.
  4. Approuvé, le registre de reprise est marqué « (reprise) » et ne compte pas
     comme une remise ; le bilan reprend toutes les lignes depuis le début de
     la boucle.
  5. Abandonner une boucle suspendue la clôt avec un bilan en attente ; elle
     n'est plus suspendue ensuite.

Usage : python3 tests/test_boucle_reprise.py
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
    racine = tempfile.mkdtemp(prefix="obsia-boucle-reprise-")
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

    def doublon(id_session):
        """M3 (US-104) : l'interface ne crée plus deux conversations sur un
        carnet ; un doublon d'avant M3 peut pourtant rester sur le disque, et la
        garde « carnet occupé » des boucles doit toujours le tenir. Il se
        fabrique donc à la main : une conversation vierge, même équipe, même
        carnet."""
        import uuid
        from obsia_ui.session import Session
        magasin = srv.dependances.magasin
        source = magasin.obtenir(id_session)
        copie = Session(id=uuid.uuid4().hex, agent=source.agent, fournisseur=source.fournisseur,
                        modele=source.modele, chantier=source.chantier, projet=source.projet,
                        equipe=source.equipe, nom="doublon d'avant M3")
        with magasin._verrou:
            magasin._sessions[copie.id] = copie
        magasin._sauvegarder(copie)
        return {"id": copie.id}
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
        from obsia_ui import boucle as module_boucle

        def liberer():
            # M3 (US-104) : toutes les équipes de la suite visent le même carnet ;
            # un scénario qui veut une conversation neuve supprime les autres.
            for s_ in [s_ for s_ in srv.dependances.magasin.lister() if s_.chantier == CARNET]:
                requete("POST", f"{base}/sessions/{s_.id}/suppression", {})

        def parcours_jusqu_a_revue(equipe):
            liberer()
            _, s_ = requete("POST", f"{base}/sessions", {"equipe": equipe})
            requete("POST", f"{base}/sessions/{s_['id']}/boucle", {"demande": "cadrer"})
            verifier(f"{equipe} en revue", attendre(lambda: phase(base, s_["id"])[1].get("phase") == "revue"))
            return s_["id"]

        def coupure(sid_):
            """Le membre « lent » tourne ; l'interface « redémarre » : la mémoire de
            boucle est perdue, le tour est arrêté."""
            attendre(lambda: any(t.get("agent") == "visionnaire" and not t.get("termine")
                                 for t in phase(base, sid_)[0].get("tours", [])))
            module_boucle.REGISTRE.oublier(sid_)
            requete("POST", f"{base}/sessions/{sid_}/arret", {})
            attendre(lambda: all(t.get("termine") for t in phase(base, sid_)[0].get("tours", [])))

        # 1. boucle coupée pendant un membre
        REPONSES[:] = ["1. [visionnaire] relire", registre_json(membre="visionnaire", consigne="relis")]
        sid = parcours_jusqu_a_revue("lent")
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        coupure(sid)
        e, b = phase(base, sid)
        verifier("1. la boucle se présente suspendue", b.get("phase") == "suspendue", f"{b}")
        verifier("1. demande et plan relus au carnet",
                 b.get("demande") == "cadrer" and "[visionnaire] relire" in (b.get("plan") or ""), f"{b}")
        verifier("1. lignes et remises relues", b.get("lignes") == 1 and b.get("remises") == 0, f"{b}")
        verifier("1. compteur relu à la dernière ligne", b.get("compteur") == 0, f"{b}")
        # Lecture pure : rien n'est installé en mémoire par un GET.
        verifier("1. GET n'installe pas la boucle", module_boucle.REGISTRE.obtenir(sid) is None)
        st, r = requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "autre"})
        verifier("1. nouvelle boucle refusée tant qu'une est suspendue", st == 409 and r.get("code") == "boucle_suspendue", f"HTTP {st} {r}")
        autre_session = doublon(sid)
        st, r = requete("POST", f"{base}/sessions/{autre_session['id']}/boucle", {"demande": "x"})
        verifier("1. une autre conversation ne peut ouvrir une boucle sur le même carnet",
                 st == 409 and r.get("code") == "carnet_occupe", f"HTTP {st} {r}")

        # 2. membre absent du coffre
        agent_v = os.path.join(coffre, "OBSIA", "IA", "agents", "visionnaire.md")
        os.rename(agent_v, agent_v + ".parti")
        st, r = requete("POST", f"{base}/sessions/{sid}/reprise", {"decision": "reprendre"})
        verifier("2. membre absent : 409 qui le nomme",
                 st == 409 and r.get("code") == "membres_absents" and "visionnaire" in r.get("erreur", ""), f"HTTP {st} {r}")
        os.rename(agent_v + ".parti", agent_v)

        # 3. reprendre
        REPONSES[:] = ["1. [visionnaire] relire autrement"]
        n = len(vus)
        st, r = requete("POST", f"{base}/sessions/{sid}/reprise", {"decision": "reprendre"})
        verifier("3. reprendre : 202", st == 202, f"HTTP {st} {r}")
        verifier("3. revue après la reprise", attendre(lambda: phase(base, sid)[1].get("phase") == "revue"),
                 f"{phase(base, sid)[1]}")
        e, b = phase(base, sid)
        dernier = e["tours"][-1]
        verifier("3. le gestionnaire reçoit les lignes relues", "- tour 1 | assistant" in dernier["instruction"], dernier["instruction"][-300:])
        verifier("3. sans délégation, aucun membre lancé", vus[n:] == [("assistant", "gest-boucle", False)], f"{vus[n:]}")
        with open(os.path.join(coffre, CARNET)) as f:
            texte = f.read()
        lignes = [l for l in texte.splitlines() if l.startswith("- tour ")]
        verifier("3. le tour de reprise a sa ligne", lignes[-1].startswith("- tour 2 | assistant"), f"{lignes}")

        # 4. approuvé : registre de reprise, puis fin ; bilan complet
        REPONSES[:] = [registre_json(satisfaite=True, membre="", consigne="")]
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("4. la boucle reprise finit", attendre(lambda: phase(base, sid)[1].get("phase") == "finie"),
                 f"{phase(base, sid)[1]}")
        with open(os.path.join(coffre, CARNET)) as f:
            texte = f.read()
        verifier("4. registre de reprise marqué", "## Registre de la boucle d'équipe (reprise)" in texte)
        bilan = phase(base, sid)[0].get("bilan_en_attente") or ""
        verifier("4. bilan : toutes les lignes depuis le début de la boucle, aucune remise",
                 "  - tour 1 | assistant" in bilan and "  - tour 3 | assistant" in bilan
                 and "Remises à zéro : 0" in bilan, bilan)
        requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "refuser"})

        # 6. deux conversations ouvrent une boucle sur le même carnet avant toute approbation :
        # la seconde approbation est refusée
        REPONSES[:] = ["1. plan A", "1. plan B", registre_json(satisfaite=True, membre="", consigne="")]
        liberer()
        _, sa = requete("POST", f"{base}/sessions", {"equipe": "scripte"})
        sb = doublon(sa["id"])
        requete("POST", f"{base}/sessions/{sa['id']}/boucle", {"demande": "A"})
        attendre(lambda: phase(base, sa["id"])[1].get("phase") == "revue")
        st, r = requete("POST", f"{base}/sessions/{sb['id']}/boucle", {"demande": "B"})
        verifier("6. une seconde boucle ouverte sur le même carnet est refusée dès l'ouverture",
                 st == 409 and r.get("code") == "carnet_occupe", f"HTTP {st} {r}")
        requete("POST", f"{base}/sessions/{sa['id']}/revue", {"decision": "abandonner"})
        requete("POST", f"{base}/sessions/{sa['id']}/bilan", {"decision": "refuser"})

        # 5. abandonner une boucle suspendue
        REPONSES[:] = ["1. [visionnaire] relire", registre_json(membre="visionnaire", consigne="relis")]
        sid5 = parcours_jusqu_a_revue("lent")
        requete("POST", f"{base}/sessions/{sid5}/revue", {"decision": "approuver"})
        coupure(sid5)
        verifier("5. suspendue", phase(base, sid5)[1].get("phase") == "suspendue")
        st, r = requete("POST", f"{base}/sessions/{sid5}/reprise", {"decision": "abandonner"})
        verifier("5. abandonner : 200, bilan en attente",
                 st == 200 and phase(base, sid5)[0].get("bilan_en_attente"), f"HTTP {st} {r}")
        module_boucle.REGISTRE.oublier(sid5)
        verifier("5. ensuite, plus de boucle suspendue", phase(base, sid5)[1].get("phase") != "suspendue",
                 f"{phase(base, sid5)[1]}")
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

    print()
    print(f"{len(ECHECS)} échec(s)" if ECHECS else "Tout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
