"""Tranche 1 (équipe par tickets) : le statut de chaque tour transmis aux
membres suivants.

Vocabulaire unique : `STATUTS_FINAUX` (`sous_agents.py`). Table de
correspondance état du tour → statut du compte rendu :

- tour terminé sans erreur → `termine` (écrit par le membre, vrai rapport) ;
- tour terminé avec erreur → `erreur` (posé par la session) ;
- tour arrêté → `arrete` (posé par la session) ;
- tour non terminé (interrompu) → `interrompu` ;
- `refusee` / `expiree` sont des états de CARTE, pas de tour : exclus.

Un tour sans agent est étiqueté avec l'agent de la session, pas perdu.

  1. `statut_du_tour` couvre la table ci-dessus.
  2. L'état de session expose `statut` sur chaque tour.
  3. Un tour raté (erreur) apparaît `erreur` pour les membres suivants.

Usage : python3 tests/test_statut_tours_equipe.py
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
name: assistant
description: un agent
read_only: false
---

# assistant de test
"""


def verifier_table():
    from obsia_ui import sous_agents, session as mod_session

    def tour(termine=False, erreur=None, arrete=False, agent="assistant"):
        t = mod_session.Tour(instruction="x")
        t.termine = termine
        t.erreur = erreur
        t.arrete = arrete
        t.agent = agent
        return t

    verifier("terminé sans erreur → termine",
             sous_agents.statut_du_tour(tour(termine=True)) == "termine")
    verifier("terminé avec erreur → erreur",
             sous_agents.statut_du_tour(tour(termine=True, erreur="panne")) == "erreur")
    verifier("arrêté → arrete",
             sous_agents.statut_du_tour(tour(termine=True, arrete=True)) == "arrete")
    verifier("non terminé → interrompu",
             sous_agents.statut_du_tour(tour()) == "interrompu")
    verifier("le statut produit est dans STATUTS_FINAUX",
             sous_agents.statut_du_tour(tour(termine=True)) in sous_agents.STATUTS_FINAUX)
    verifier("refusee/expiree exclus de la table (états de carte, pas de tour)",
             "refusee" not in {sous_agents.statut_du_tour(t) for t in
                               [tour(termine=True), tour(termine=True, erreur="e"),
                                tour(termine=True, arrete=True), tour()]}
             and "expiree" not in {sous_agents.statut_du_tour(t) for t in
                                   [tour(termine=True), tour(termine=True, erreur="e"),
                                    tour(termine=True, arrete=True), tour()]})


def verifier_etat_session():
    import fake_openai
    racine = tempfile.mkdtemp(prefix="obsia-statut-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w") as f:
        f.write(AGENT)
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
        st, s = requete("POST", f"{base}/sessions", "j",
                        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"})
        # tour 1 : réussi
        requete("POST", f"{base}/sessions/{s['id']}/tours", "j", {"instruction": "Un."})
        # tour 2 : modèle en panne (boucle infinie -> non, modèle 'boucle' bloque ; utiliser un modèle inconnu côté faux serveur ?)
        for _ in range(200):
            _, etat = requete("GET", f"{base}/sessions/{s['id']}", "j")
            if etat.get("tours") and etat["tours"][-1].get("termine"):
                break
            time.sleep(0.05)
        statuts = [t.get("statut") for t in etat.get("tours", [])]
        verifier("l'état de session expose le statut de chaque tour",
                 statuts == ["termine"], f"{statuts} etat tours={etat.get('tours')}")
        # tour 2 arrêté : modèle « boucle » (le faux serveur boucle), on arrête le tour
        st, s2 = requete("POST", f"{base}/sessions", "j",
                         {"agent": "assistant", "fournisseur": "openai_compat", "modele": "boucle"})
        requete("POST", f"{base}/sessions/{s2['id']}/tours", "j", {"instruction": "Deux."})
        time.sleep(0.5)
        _, etat_vol = requete("GET", f"{base}/sessions/{s2['id']}", "j")
        verifier("un tour en vol publie en_cours, pas interrompu",
                 etat_vol["tours"][-1].get("statut") == "en_cours",
                 f"{etat_vol['tours'][-1].get('statut')}")
        requete("POST", f"{base}/sessions/{s2['id']}/arret", "j", {})
        for _ in range(200):
            _, etat2 = requete("GET", f"{base}/sessions/{s2['id']}", "j")
            if etat2.get("tours") and etat2["tours"][-1].get("termine"):
                break
            time.sleep(0.05)
        statuts2 = [t.get("statut") for t in etat2.get("tours", [])]
        verifier("un tour arrêté apparaît arrete pour les membres suivants",
                 statuts2 == ["arrete"], f"{statuts2}")

    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)


def verifier_delegation_en_vol():
    """Pendant une délégation, le tour délégant (ajouté avant celui du délégué)
    reste « en_cours » — identifié par son id, pas par sa position."""
    import tempfile
    from obsia_ui import session as mod_session, sous_agents

    magasin = mod_session.MagasinDeSessions(tempfile.mkdtemp(prefix="obsia-vol-"))
    session = magasin.creer("s-vol", "assistant", "acp", "opencode")
    t1 = magasin.demarrer_tour(session, "Je délègue.", agent="assistant")   # délégant
    t2 = magasin.demarrer_tour(session, "Je travaille.", agent="contradicteur")  # délégué, ajouté après
    ids = magasin.tours_en_vol_ids(session.id)
    verifier("les deux tours en vol sont suivis par id",
             ids == {t1.id, t2.id}, f"{ids} vs {t1.id},{t2.id}")
    verifier("le délégant (pas le dernier de la liste) publie en_cours",
             sous_agents.statut_affiche(t1, ids) == "en_cours")
    verifier("le délégué (dernier) publie aussi en_cours",
             sous_agents.statut_affiche(t2, ids) == "en_cours")
    magasin.terminer_tour(session, t2)
    ids = magasin.tours_en_vol_ids(session.id)
    verifier("après la fin du délégué (terminé), le délégant reste en_cours",
             sous_agents.statut_affiche(t1, ids) == "en_cours"
             and sous_agents.statut_affiche(t2, ids) == "termine",
             f"t1={sous_agents.statut_affiche(t1, ids)} t2={sous_agents.statut_affiche(t2, ids)}")
    magasin.terminer_tour(session, t1)
    verifier("terminé sans erreur → termine après sortie du vol",
             sous_agents.statut_affiche(t1, magasin.tours_en_vol_ids(session.id)) == "termine")


def main():
    for nom, bloc in (("la table", verifier_table), ("l'état de session", verifier_etat_session), ("délégation en vol", verifier_delegation_en_vol)):
        try:
            bloc()
        except Exception as erreur:
            verifier(nom, False, f"{type(erreur).__name__}: {erreur}")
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
