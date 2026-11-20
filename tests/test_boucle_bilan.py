"""M1b-4 (boucle d'équipe) : le bilan.

  1. À la clôture (finie, arrêtée, abandonnée) : une ligne au journal, et un
     bilan en attente hors coffre (`bilans.json`), signalé par GET /sessions
     et GET /sessions/<id> ; le carnet n'est pas touché.
  2. `POST /sessions/<id>/bilan` : `apercu` rend diff + empreinte ; `ecrire`
     exige l'empreinte, refuse un carnet qui a bougé (409), sinon écrit
     (copie, preview, journal) et purge ; `refuser` purge et le journalise.
  3. Réinitialisation : elle clôt la boucle ouverte ; avec `{accord: true,
     empreinte}` le bilan s'écrit avant la remise à zéro, avec `accord: false`
     il se purge, sans `accord` il reste en attente.
  4. Supprimer la session purge son bilan.
  5. Un `bilans.json` illisible est mis de côté, jamais écrasé.

Usage : python3 tests/test_boucle_bilan.py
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


def bilans_illisibles():
    """5. Un bilans.json illisible est mis de côté, jamais écrasé."""
    from obsia_ui import boucle
    dossier = tempfile.mkdtemp(prefix="obsia-bilans-illisibles-")
    with open(os.path.join(dossier, "bilans.json"), "w") as f:
        f.write("{pas du json")
    b = boucle.Bilans(dossier)
    b.ranger("s1", "texte", "c.md")
    mis_de_cote = [n for n in os.listdir(dossier) if n.startswith("bilans.json.illisible-")]
    verifier("5. fichier illisible mis de côté, contenu gardé", len(mis_de_cote) == 1
             and open(os.path.join(dossier, mis_de_cote[0])).read() == "{pas du json", f"{os.listdir(dossier)}")
    verifier("5. le nouveau bilan est rangé", b.obtenir("s1") == {"texte": "texte", "chantier": "c.md"})


def main():
    import fake_openai
    fake_openai.SCENARIOS["gest-boucle"] = _sequence_scriptee
    racine = tempfile.mkdtemp(prefix="obsia-boucle-bilan-")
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
        def parcours_jusqu_a_revue(equipe):
            _, s_ = requete("POST", f"{base}/sessions", {"equipe": equipe})
            requete("POST", f"{base}/sessions/{s_['id']}/boucle", {"demande": "cadrer"})
            verifier(f"{equipe} en revue", attendre(lambda: phase(base, s_["id"])[1].get("phase") == "revue"))
            return s_["id"]

        def carnet():
            with open(os.path.join(coffre, CARNET)) as f:
                return f.read()

        def journal():
            with open(os.path.join(coffre, "_MAINTENANCE", "journal.md")) as f:
                return f.read()

        def bilans_json():
            try:
                with open(os.path.join(donnees, "bilans.json")) as f:
                    return json.load(f)
            except OSError:
                return {}

        # 1. clôture d'une boucle finie
        REPONSES[:] = ["1. [visionnaire] relire", registre_json(membre="visionnaire", consigne="relis"),
                       registre_json(satisfaite=True, membre="", consigne="")]
        sid = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("1. finie", attendre(lambda: phase(base, sid)[1].get("phase") == "finie"))
        verifier("1. bilan en attente au GET", attendre(lambda: phase(base, sid)[0].get("bilan_en_attente")))
        e, _ = phase(base, sid)
        texte = e.get("bilan_en_attente") or ""
        verifier("1. le bilan dit l'issue, les tours et le membre",
                 "finie" in texte and "Tours de membres : 1 (visionnaire)" in texte, texte)
        _, liste = requete("GET", f"{base}/sessions")
        verifier("1. la liste des sessions le signale",
                 any(x["id"] == sid and x.get("bilan_en_attente") for x in liste["sessions"]), f"{liste}")
        verifier("1. une ligne au journal", "boucle d'équipe" in journal() and ": finie" in journal(), journal())
        verifier("1. rangé hors coffre", sid in bilans_json())
        verifier("1. le carnet n'a pas le bilan", "Bilan de la boucle" not in carnet())
        verifier("M2-1. le bilan reprend les lignes du carnet",
                 "- Lignes de tour :" in texte and "  - tour 2 | visionnaire | termine | compteur 0" in texte, texte)

        # 2. aperçu, empreinte, écriture
        st, r = requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "ecrire"})
        verifier("2. écrire sans empreinte : 400", st == 400, f"HTTP {st} {r}")
        st, ap = requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "apercu"})
        verifier("2. aperçu : diff et empreinte",
                 st == 200 and "Bilan de la boucle" in ap.get("diff", "") and ap.get("empreinte"), f"HTTP {st} {ap}")
        with open(os.path.join(coffre, CARNET), "a") as f:
            f.write("- une ligne écrite entre-temps\n")
        st, r = requete("POST", f"{base}/sessions/{sid}/bilan",
                        {"decision": "ecrire", "empreinte": ap["empreinte"], "empreinte_texte": "autre"})
        verifier("2. texte différent de l'aperçu : 409 bilan_change", st == 409 and r.get("code") == "bilan_change", f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "ecrire", "empreinte": ap["empreinte"], "empreinte_texte": ap["empreinte_texte"]})
        verifier("2. carnet changé depuis l'aperçu : 409, rien d'écrit",
                 st == 409 and "Bilan de la boucle" not in carnet(), f"HTTP {st} {r}")
        _, ap = requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "apercu"})
        st, r = requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "ecrire", "empreinte": ap["empreinte"], "empreinte_texte": ap["empreinte_texte"]})
        verifier("2. écrire : 200, bilan au carnet", st == 200 and "Bilan de la boucle" in carnet(), f"HTTP {st} {r}")
        verifier("2. purgé après écriture", phase(base, sid)[0].get("bilan_en_attente") is None and sid not in bilans_json())
        verifier("2. l'écriture est au journal", "bilan écrit au carnet" in journal(), journal())
        st, r = requete("POST", f"{base}/sessions/{sid}/bilan", {"decision": "apercu"})
        verifier("2. plus rien n'attend : 409", st == 409, f"HTTP {st} {r}")

        # 2. refus
        REPONSES[:] = ["1. [visionnaire] relire"]
        sid2 = parcours_jusqu_a_revue("scripte")
        requete("POST", f"{base}/sessions/{sid2}/revue", {"decision": "abandonner"})
        avant = carnet()
        verifier("2. abandon : bilan en attente", phase(base, sid2)[0].get("bilan_en_attente"))
        st, r = requete("POST", f"{base}/sessions/{sid2}/bilan", {"decision": "refuser"})
        verifier("2. refuser : 200, purgé, carnet intact",
                 st == 200 and sid2 not in bilans_json() and carnet() == avant, f"HTTP {st} {r}")
        verifier("2. le refus est au journal", "bilan refusé" in journal())

        # 3. réinitialisation avec accord, boucle encore en revue
        REPONSES[:] = ["1. [visionnaire] relire"]
        sid3 = parcours_jusqu_a_revue("scripte")
        st, ap = requete("POST", f"{base}/sessions/{sid3}/bilan", {"decision": "apercu"})
        verifier("3. aperçu d'une boucle ouverte : le bilan qu'elle laissera",
                 st == 200 and "contexte réinitialisé" in ap.get("texte", ""), f"HTTP {st} {ap}")
        st, r = requete("POST", f"{base}/sessions/{sid3}/reinitialisation", {"accord": True, "empreinte": ap["empreinte"], "empreinte_texte": ap["empreinte_texte"]})
        verifier("3. réinitialiser avec accord : 200, bilan écrit",
                 st == 200 and r.get("bilan") == "ecrit" and carnet().count("contexte réinitialisé") == 1, f"HTTP {st} {r}")
        e3, b3 = phase(base, sid3)
        verifier("3. fil vidé, boucle close", not e3.get("tours") and b3.get("phase") == "arretee", f"{b3}")

        # 3. accord refusé
        REPONSES[:] = ["1. [visionnaire] relire"]
        sid4 = parcours_jusqu_a_revue("scripte")
        avant = carnet()
        st, r = requete("POST", f"{base}/sessions/{sid4}/reinitialisation", {"accord": False})
        verifier("3. réinitialiser sans accord : purgé, rien d'écrit, fil vidé",
                 st == 200 and r.get("bilan") == "refuse" and carnet() == avant and sid4 not in bilans_json()
                 and not phase(base, sid4)[0].get("tours"), f"HTTP {st} {r}")

        # 3. sans corps : le bilan reste en attente
        REPONSES[:] = ["1. [visionnaire] relire"]
        sid5 = parcours_jusqu_a_revue("scripte")
        st, r = requete("POST", f"{base}/sessions/{sid5}/reinitialisation", {})
        verifier("3. réinitialiser sans accord donné : bilan en attente",
                 st == 200 and sid5 in bilans_json() and phase(base, sid5)[0].get("bilan_en_attente"), f"HTTP {st} {r}")

        # 4. suppression
        st, r = requete("POST", f"{base}/sessions/{sid5}/suppression", {})
        verifier("4. supprimer purge le bilan", st == 200 and sid5 not in bilans_json(), f"HTTP {st} {r}")
    finally:
        SessionsMixin._executer_tour = origine
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant_env)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
    else:
        print("Tout est vert.")


if __name__ == "__main__":
    bilans_illisibles()
    main()
    sys.exit(1 if ECHECS else 0)
