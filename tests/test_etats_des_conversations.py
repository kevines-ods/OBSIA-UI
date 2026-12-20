"""Chantier « le menu Conversations », tranche M2 (US-101, US-102) — l'état
de chaque conversation, calculé au serveur et rendu par `GET /sessions`, et le
« lu » rangé au serveur.

Sur un vrai serveur et un faux fournisseur compatible OpenAI :

  1. Une conversation jamais lancée (vide) est au repos.
  2. Un tour qui tourne → `travaille` ; arrêté, ce qu'il a produit est
     `nouvelle`.
  3. Un tour fini, jamais ouvert → `nouvelle` ; marqué lu par un client
     (`POST /sessions/<id>/lu`), un autre client lit `repos` (US-102). Le même
     geste deux fois rend la même chose.
  4. Un client en retard qui marque lu un tour plus ancien ne fait pas
     revenir « nouvelle » en arrière, ni ne cache un tour plus récent.
  5. Un tour inconnu est refusé (400), une session inconnue aussi (404).
  6. Un tour en erreur, ou arrêté par la limite du fournisseur → `echec`, tant
     qu'il n'a pas été lu.
  7. Ce qui attend la personne → `attend` : une permission, une carte de
     sous-agent proposée, une carte réseau, un message à envoyer, un plan de
     boucle en revue, un bilan de boucle ; et `attend` l'emporte sur
     `travaille` et sur `echec`.
  8. Une carte de sous-agent en cours → `travaille`, même sans tour en vol.
  9. Le « lu » survit au redémarrage du service.
 10. La priorité, sur l'état pur : attend > echec > travaille > nouvelle > repos.

Usage : python3 tests/test_etats_des_conversations.py
"""

import contextlib
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []
JOURNAL = io.StringIO()

LIMITE = "You've hit your session limit · resets 10:50pm (Europe/Paris)"


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def attendre(condition, delai=10.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.05)
    return False


def demarrer(config, server):
    with contextlib.redirect_stderr(JOURNAL):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def client(srv):
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})
    return appel


def etat_pur():
    """10. La table de priorité, sans serveur."""
    try:
        from obsia_ui import etats
        from obsia_ui.session import Session, Tour
    except ImportError as exc:
        verifier("10. le module des états existe", False, str(exc))
        return

    def session(*tours):
        return Session(id="s", agent="assistant", fournisseur="openai_compat", modele="m", tours=list(tours))

    def fini(**champs):
        return Tour(instruction="x", termine=True, reponse="ok", **champs)

    erreur = fini(erreur="injoignable")
    attente = Tour(instruction="x", permission={"id": "p", "statut": "en_attente"})
    cas = [
        ("vide → repos", session(), set(), {}, "repos"),
        ("fini non lu → nouvelle", session(fini(id="a")), set(), {}, "nouvelle"),
        ("fini lu → repos", session(fini(id="a")), set(), {"lu": "a"}, "repos"),
        ("en vol → travaille", session(Tour(instruction="x", id="v")), {"v"}, {}, "travaille"),
        ("en vol après un tour non lu → travaille", session(fini(id="a"), Tour(instruction="x", id="v")), {"v"}, {}, "travaille"),
        ("erreur non lue → echec", session(erreur), set(), {}, "echec"),
        ("erreur lue → repos", session(erreur), set(), {"lu": erreur.id}, "repos"),
        ("permission en attente, en vol → attend", session(attente), {attente.id}, {}, "attend"),
        ("bilan + erreur → attend", session(fini(erreur="x")), set(), {"bilan": True}, "attend"),
        ("revue de plan → attend", session(fini(id="a")), set(), {"lu": "a", "phase_boucle": "revue"}, "attend"),
        ("boucle suspendue → attend", session(), set(), {"phase_boucle": "suspendue"}, "attend"),
        ("boucle en cours entre deux tours → travaille", session(fini(id="a")), set(), {"lu": "a", "phase_boucle": "en_cours"}, "travaille"),
        ("boucle finie → nouvelle", session(fini(id="a")), set(), {"phase_boucle": "finie"}, "nouvelle"),
        ("sous-agent proposé → attend", session(fini(id="a", sous_agent={"statut": "proposee"})), set(), {"lu": "a"}, "attend"),
        ("sous-agent en cours → travaille", session(fini(id="a", sous_agent={"statut": "en_cours"})), set(), {"lu": "a"}, "travaille"),
        ("sous-agent en erreur → rien", session(fini(id="a", sous_agent={"statut": "erreur"})), set(), {"lu": "a"}, "repos"),
        ("carte réseau tranchable → attend", session(fini(id="a")), set(), {"lu": "a", "carte_reseau": True}, "attend"),
        # Relecture #349, n° 1 : le statut rangé ne suffit pas — une carte
        # « en_attente » que plus rien ne peut trancher ne fige pas le menu.
        ("carte réseau en_attente mais plus tranchable → rien", session(fini(id="a", cartes_reseau=[{"statut": "en_attente"}])), set(), {"lu": "a"}, "repos"),
        ("message à envoyer → attend", session(fini(id="a", courrier={"statut": "en_attente"})), set(), {"lu": "a"}, "attend"),
        ("message envoyé → rien", session(fini(id="a", courrier={"statut": "envoye"})), set(), {"lu": "a"}, "repos"),
        ("permission tranchée → rien", session(fini(id="a", permission={"statut": "acceptee"})), set(), {"lu": "a"}, "repos"),
    ]
    for nom, s, en_vol, options, attendu in cas:
        obtenu = etats.etat_de_conversation(s, en_vol, **options)
        verifier(f"10. {nom}", obtenu == attendu, f"obtenu {obtenu}")
    verifier("10. l'ordre des états est celui de l'urgence",
             tuple(etats.ETATS) == ("attend", "echec", "travaille", "nouvelle", "repos"), f"{etats.ETATS}")


def registre_abime():
    """12. Le registre au disque (relecture #349, n° 2) : seul un fichier
    illisible se met de côté ; une erreur de lecture ne perd aucun « lu »."""
    from obsia_ui import etats
    from obsia_ui.session import Session, Tour

    dossier = tempfile.mkdtemp(prefix="lus-")
    try:
        registre = etats.Lus(dossier)
        chemin = registre.chemin
        with open(chemin, "w", encoding="utf-8") as f:
            f.write("{pas du json")
        verifier("12. JSON abîmé → aucun lu", registre.tous() == {})
        mis_de_cote = [n for n in os.listdir(dossier) if n.startswith("lus.json.illisible-")]
        verifier("12. JSON abîmé → mis de côté, pas écrasé", len(mis_de_cote) == 1 and not os.path.exists(chemin),
                 f"{os.listdir(dossier)}")

        sain = {"s": "a"}
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(sain, f)
        if os.geteuid() == 0:
            print("  (12. lecture refusée : sautée sous root)")
            return
        os.chmod(chemin, 0)
        try:
            verifier("12. lecture refusée → aucun lu, sans erreur", registre.tous() == {})
            session = Session(id="s", agent="assistant", fournisseur="openai_compat", modele="m",
                              tours=[Tour(instruction="x", id="a", termine=True), Tour(instruction="y", id="b", termine=True)])
            try:
                registre.marquer(session, "b")
                leve = False
            except OSError:
                leve = True
            verifier("12. lecture refusée → marquer échoue au lieu d'écraser", leve)
        finally:
            os.chmod(chemin, 0o600)
        with open(chemin, encoding="utf-8") as f:
            verifier("12. lecture refusée → le fichier sain reste en place, intact", json.load(f) == sain)
        verifier("12. lecture refusée → rien mis de côté",
                 len([n for n in os.listdir(dossier) if n.startswith("lus.json.illisible-")]) == 1, f"{os.listdir(dossier)}")
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def main():
    import fake_openai

    etat_pur()
    registre_abime()

    racine = tempfile.mkdtemp(prefix="obsia-m2-etats-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: true\n---\n\nBonjour.\n")

    serveur_modeles, port_modeles = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_modeles}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import boucle as module_boucle
    from obsia_ui import config, server

    srv = demarrer(config, server)
    appel = client(srv)
    magasin = srv.dependances.magasin

    def etat(sid):
        _, liste = appel("GET", "/sessions")
        return next((s.get("etat") for s in liste.get("sessions", []) if s["id"] == sid), "absente")

    def tours(sid):
        return appel("GET", f"/sessions/{sid}")[1].get("tours", [])

    def nouvelle_session(modele="test-model"):
        _, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": modele})
        return s["id"]

    def tour_fini(sid, texte="Bonjour."):
        n = len(tours(sid))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        attendre(lambda: len(tours(sid)) > n and tours(sid)[-1].get("termine"))
        return tours(sid)[-1]["id"]

    def poser(sid, **champs):
        """Pose une carte sur le dernier tour, comme le magasin le fait en vrai."""
        session = magasin.obtenir(sid)
        for cle, valeur in champs.items():
            setattr(session.tours[-1], cle, valeur)
        magasin._sauvegarder(session)

    try:
        # -- 1. vide -------------------------------------------------------------
        vide = nouvelle_session()
        verifier("1. conversation vide → repos", etat(vide) == "repos", etat(vide))

        # -- 2. un tour qui tourne, puis arrêté ----------------------------------
        b = nouvelle_session("boucle")
        appel("POST", f"/sessions/{b}/tours", {"instruction": "Réfléchis."})
        verifier("2. tour en cours → travaille", attendre(lambda: etat(b) == "travaille"), etat(b))
        # Relecture #349, n° 4 : un tour en vol n'est pas lu — sinon son échec
        # à venir ne s'afficherait sur aucun appareil.
        st, r = appel("POST", f"/sessions/{b}/lu", {"tour": tours(b)[-1]["id"]})
        verifier("2. marquer lu un tour en cours → 400", st == 400 and r.get("code") == "tour_en_cours", f"HTTP {st} {r}")
        appel("POST", f"/sessions/{b}/arret", {})
        attendre(lambda: tours(b) and tours(b)[-1].get("termine"))
        verifier("2. tour arrêté, jamais ouvert → nouvelle", etat(b) == "nouvelle", etat(b))

        # -- 3. fini, puis lu ailleurs -------------------------------------------
        s = nouvelle_session()
        t1 = tour_fini(s)
        verifier("3. tour fini jamais ouvert → nouvelle", etat(s) == "nouvelle", etat(s))
        st, r = appel("POST", f"/sessions/{s}/lu", {"tour": t1})
        verifier("3. marquer lu : 200", st == 200, f"HTTP {st} {r}")
        verifier("3. lu par un client → repos pour tous (US-102)", etat(s) == "repos", etat(s))
        st2, r2 = appel("POST", f"/sessions/{s}/lu", {"tour": t1})
        verifier("3. le même geste deux fois rend la même chose", st2 == st and r2 == r and etat(s) == "repos", f"{st2} {r2}")

        # -- 4. un client en retard ----------------------------------------------
        t2 = tour_fini(s, "Encore.")
        appel("POST", f"/sessions/{s}/lu", {"tour": t1})
        verifier("4. un lu plus ancien ne cache pas le tour récent", etat(s) == "nouvelle", etat(s))
        appel("POST", f"/sessions/{s}/lu", {"tour": t2})
        appel("POST", f"/sessions/{s}/lu", {"tour": t1})
        verifier("4. un lu plus ancien ne fait pas revenir « nouvelle »", etat(s) == "repos", etat(s))

        # -- 5. refus ------------------------------------------------------------
        st, _ = appel("POST", f"/sessions/{s}/lu", {"tour": "inconnu"})
        verifier("5. tour inconnu → 400", st == 400, f"HTTP {st}")
        st, r = appel("POST", "/sessions/inconnue/lu", {"tour": t1})
        verifier("5. session inconnue → 404", st == 404 and r.get("erreur") == "session introuvable", f"HTTP {st} {r}")

        # -- 6. échec ------------------------------------------------------------
        e = nouvelle_session()
        session = magasin.obtenir(e)
        tour = magasin.demarrer_tour(session, "x")
        magasin.terminer_tour(session, tour, erreur="Le modèle est injoignable.")
        verifier("6. tour en erreur → echec", etat(e) == "echec", etat(e))
        appel("POST", f"/sessions/{e}/lu", {"tour": tour.id})
        verifier("6. erreur lue → repos", etat(e) == "repos", etat(e))
        tour = magasin.demarrer_tour(session, "y")
        magasin.terminer_tour(session, tour, erreur=LIMITE, outil="claude")
        verifier("6. tour arrêté par la limite → echec",
                 magasin.obtenir(e).tours[-1].limite is not None and etat(e) == "echec", etat(e))

        # -- 7. attend -----------------------------------------------------------
        a = nouvelle_session()
        session = magasin.obtenir(a)
        tour = magasin.demarrer_tour(session, "x")
        poser(a, permission={"id": "p", "statut": "en_attente"})
        verifier("7. permission en attente, tour en vol → attend (pas travaille)", etat(a) == "attend", etat(a))
        poser(a, permission={"id": "p", "statut": "refusee"})
        verifier("7. permission tranchée, tour en vol → travaille", etat(a) == "travaille", etat(a))
        magasin.terminer_tour(session, tour, erreur="refusé")
        appel("POST", f"/sessions/{a}/lu", {"tour": tour.id})
        for nom, champs in (("carte de sous-agent proposée", {"sous_agent": {"statut": "proposee"}}),
                            ("carte réseau", {"cartes_reseau": [{"id": "c", "statut": "en_attente", "pose": time.time()}]}),
                            ("message à envoyer", {"courrier": {"statut": "en_attente"}})):
            poser(a, **champs)
            verifier(f"7. {nom} → attend", etat(a) == "attend", etat(a))
            poser(a, sous_agent=None, cartes_reseau=[], courrier=None)
        verifier("7. cartes retirées → repos", etat(a) == "repos", etat(a))
        poser(a, cartes_reseau=[{"id": "c", "statut": "en_attente", "pose": time.time() - 31 * 60}])
        verifier("7. carte réseau dont le délai est passé → repos (relecture #349, n° 1)", etat(a) == "repos", etat(a))
        poser(a, cartes_reseau=[])
        boucle = module_boucle.REGISTRE.ouvrir(a, "demande")
        boucle.phase = module_boucle.REVUE
        verifier("7. plan de boucle en revue → attend", etat(a) == "attend", etat(a))
        boucle.phase = module_boucle.FINIE
        module_boucle.bilans(donnees).ranger(a, "bilan", "")
        tour = magasin.demarrer_tour(session, "z")
        magasin.terminer_tour(session, tour, erreur="x")
        verifier("7. bilan de boucle, même avec une erreur → attend", etat(a) == "attend", etat(a))
        module_boucle.bilans(donnees).purger(a)
        verifier("7. bilan purgé → echec revient", etat(a) == "echec", etat(a))

        # -- 8. sous-agent en cours ----------------------------------------------
        appel("POST", f"/sessions/{a}/lu", {"tour": tour.id})
        poser(a, sous_agent={"statut": "en_cours"})
        verifier("8. sous-agent en cours, aucun tour en vol → travaille", etat(a) == "travaille", etat(a))
        poser(a, sous_agent={"statut": "termine"})

        # -- 9. redémarrage ------------------------------------------------------
        srv.shutdown()
        srv.server_close()
        srv = demarrer(config, server)
        appel = client(srv)
        verifier("9. après redémarrage, le lu survit", etat(s) == "repos", etat(s))
        verifier("9. après redémarrage, le non-lu reste nouvelle", etat(b) == "nouvelle", etat(b))

        # -- 11. suppression (relecture #349, n° 3) ------------------------------
        def lus_sur_disque():
            with open(os.path.join(donnees, "lus.json"), encoding="utf-8") as f:
                return json.load(f)
        verifier("11. le lu d'une conversation est rangé", s in lus_sur_disque(), f"{lus_sur_disque()}")
        st, _ = appel("POST", f"/sessions/{s}/suppression", {})
        verifier("11. supprimer la conversation : 200", st == 200, f"HTTP {st}")
        verifier("11. son lu est oublié", s not in lus_sur_disque(), f"{lus_sur_disque()}")
    finally:
        srv.shutdown()
        srv.server_close()
        serveur_modeles.shutdown()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        print(JOURNAL.getvalue()[-2000:])
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
