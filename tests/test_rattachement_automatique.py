"""Chantier « le menu Conversations », tranche M4 (US-105) — une conversation
sans carnet est rattachée d'elle-même au carnet qu'elle crée.

Sur un vrai serveur et un faux fournisseur compatible OpenAI dont certains
« modèles » écrivent dans le coffre **pendant** leur tour, comme le ferait un
agent qui ouvre son carnet :

  1. Conversation sans carnet, tour qui crée un carnet en cours de son agent →
     rattachée : `chantier` et `projet` posés, `rattachement` sur le tour fini
     (projet, carnet, titre), visible dans `GET /sessions`.
  2. Une conversation déjà rattachée qui crée un autre carnet reste où elle est.
  3. Un carnet créé pendant le tour mais attribué à un autre agent → aucun
     rattachement, aucune ligne.
  4. Un carnet apparu **hors** du tour (entre deux tours) → aucun rattachement.
  5. Deux carnets créés dans le même tour → aucun rattachement, la ligne dit
     pourquoi (jamais deviné).
  6. Un carnet créé puis supprimé dans le tour → rien.
  7. Deux conversations sans carnet du même agent, tours simultanés, l'une crée
     un carnet → aucune des deux n'est rattachée, la ligne dit pourquoi.
  8. Un carnet illisible créé pendant le tour → rien.
  9. Après un redémarrage, le rattachement tient, et une demande de
     conversation sur ce carnet amène à la conversation rattachée (M3).
 10. La page (harnais `tests/harnais_page.mjs`, scénario « rattachement ») :
     la ligne du rattachement, celle du refus, le titre échappé, et rien sur
     un tour sans rattachement.

Usage : python3 tests/test_rattachement_automatique.py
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
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ECHECS = []
JOURNAL = io.StringIO()


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def attendre(condition, delai=15.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def carnet(coffre, projet, nom, agent="assistant", statut="en cours", titre=""):
    relatif = os.path.join("PROJETS", projet, "carnets", nom)
    ligne_titre = f"titre: {titre}\n" if titre else ""
    ecrire(os.path.join(coffre, relatif),
           f"---\nagent: {agent}\nprojet: {projet}\nstatut: {statut}\n{ligne_titre}---\n\n# {nom}\n")
    return relatif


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


SCENARIO_DE_LA_PAGE = "rattachement"
VERIFICATIONS_DE_LA_PAGE = [
    "un tour qui a rattaché la conversation porte la ligne « Conversation rattachée au chantier … — carnet … »",
    "le titre du carnet est échappé : aucune balise du coffre n'entre dans le fil",
    "un refus de rattachement dit pourquoi et nomme les carnets",
    "un tour sans rattachement n'a pas de ligne",
]


def verifier_la_page():
    import shutil as _shutil
    import subprocess
    node = _shutil.which("node")
    if not verifier("10. node est disponible pour le harnais de page", bool(node)):
        return
    ici = os.path.dirname(os.path.abspath(__file__))
    page = os.path.join(RACINE, "obsia_ui", "static", "app.html")
    sortie = subprocess.run([node, os.path.join(ici, "harnais_page.mjs"), page],
                            capture_output=True, text=True, timeout=300, check=False)
    if not verifier("10. le harnais de page tourne", sortie.returncode == 0, sortie.stderr.strip()[-600:]):
        return
    rapport = json.loads(sortie.stdout)
    verifications = {v["nom"]: v for v in rapport.get("verifications", [])
                     if v.get("scenario") == SCENARIO_DE_LA_PAGE}
    for nom in VERIFICATIONS_DE_LA_PAGE:
        v = verifications.get(nom)
        verifier(f"10. {nom}", bool(v and v.get("ok")), (v or {}).get("detail", "absente du rapport"))


def main():
    verifier_la_page()
    import fake_openai

    racine = tempfile.mkdtemp(prefix="obsia-m4-rattachement-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    for agent in ("assistant", "contradicteur"):
        ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", f"{agent}.md"),
               f"---\nname: {agent}\ndescription: l'agent {agent}\nread_only: true\n---\n\nBonjour.\n")

    # Les « modèles » qui écrivent dans le coffre pendant leur tour : la
    # fabrique de séquence est appelée pendant la requête, donc pendant le tour.
    def scenario(geste, pause=0.0):
        def fabrique():
            geste()
            if pause:
                time.sleep(pause)
            return fake_openai.SEQUENCE
        return fabrique

    prevus = {}

    def prevoir(modele, geste, pause=0.0):
        prevus[modele] = geste
        fake_openai.SCENARIOS[modele] = scenario(lambda: prevus[modele](), pause)

    serveur_modeles, port_modeles = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_modeles}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server

    srv = demarrer(config, server)
    appel = client(srv)

    def nouvelle(modele, agent="assistant", chantier=""):
        corps = {"agent": agent, "fournisseur": "openai_compat", "modele": modele}
        if chantier:
            corps["chantier"] = chantier
        st, s = appel("POST", "/sessions", corps)
        return s.get("id", ""), st

    def session(sid):
        return appel("GET", f"/sessions/{sid}")[1]

    def lancer(sid, texte="Ouvre ton carnet."):
        n = len(session(sid).get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        return n

    def tour_fini(sid, n):
        attendre(lambda: len(session(sid).get("tours", [])) > n and session(sid)["tours"][-1].get("termine"))
        time.sleep(0.3)  # le rattachement se pose juste après la fin du tour
        return session(sid)["tours"][-1]

    def tour(sid, texte="Ouvre ton carnet."):
        return tour_fini(sid, lancer(sid, texte))

    def dans_la_liste(sid):
        _, liste = appel("GET", "/sessions")
        return next((s for s in liste.get("sessions", []) if s["id"] == sid), {})

    try:
        # -- 1. le cas nominal --------------------------------------------------
        cree = {}
        prevoir("cree-carnet", lambda: cree.setdefault("c", carnet(
            coffre, "alpha", "2026-12-22-alpha-premier.md", titre="Premier chantier")))
        s1, st = nouvelle("cree-carnet")
        t1 = tour(s1)
        rel1 = cree.get("c", "")
        verifier("1. une conversation sans carnet est rattachée au carnet qu'elle crée",
                 session(s1).get("chantier") == rel1 and session(s1).get("projet") == "alpha",
                 f"{session(s1).get('chantier')!r} / {session(s1).get('projet')!r}")
        r1 = t1.get("rattachement") or {}
        verifier("1. le tour fini porte le rattachement : projet, carnet, titre",
                 r1.get("carnet") == rel1 and r1.get("projet") == "alpha"
                 and r1.get("titre") == "Premier chantier" and not r1.get("refus"), r1)
        verifier("1. GET /sessions la range sous le chantier",
                 dans_la_liste(s1).get("chantier") == rel1, dans_la_liste(s1))

        # -- 2. déjà rattachée : ne change jamais ---------------------------------
        prevoir("cree-carnet-b", lambda: carnet(coffre, "alpha", "2026-12-22-alpha-second.md"))
        # La même conversation, sur un modèle qui crée un second carnet : posé
        # au magasin, le changement de modèle n'étant pas ce qu'on éprouve.
        s2 = s1
        srv.dependances.magasin.obtenir(s2).modele = "cree-carnet-b"
        t2 = tour(s2)
        verifier("2. une conversation rattachée qui crée un autre carnet reste où elle est",
                 session(s2).get("chantier") == rel1 and not t2.get("rattachement"),
                 f"{session(s2).get('chantier')!r} {t2.get('rattachement')}")

        # -- 3. carnet d'un autre agent ------------------------------------------
        prevoir("cree-carnet-autre", lambda: carnet(
            coffre, "beta", "2026-12-22-beta-contra.md", agent="contradicteur"))
        s3, _ = nouvelle("cree-carnet-autre")
        t3 = tour(s3)
        verifier("3. un carnet d'un autre agent ne rattache pas, et rien ne s'affiche",
                 not session(s3).get("chantier") and not t3.get("rattachement"),
                 f"{session(s3).get('chantier')!r} {t3.get('rattachement')}")

        # -- 4. carnet apparu hors du tour ---------------------------------------
        s4, _ = nouvelle("test-model")
        tour(s4)
        carnet(coffre, "gamma", "2026-12-22-gamma-dehors.md")
        t4 = tour(s4)
        verifier("4. un carnet apparu entre deux tours ne rattache pas",
                 not session(s4).get("chantier") and not t4.get("rattachement"),
                 f"{session(s4).get('chantier')!r} {t4.get('rattachement')}")

        # -- 5. deux carnets dans le même tour -----------------------------------
        prevoir("cree-deux", lambda: (carnet(coffre, "delta", "2026-12-22-delta-un.md"),
                                      carnet(coffre, "delta", "2026-12-22-delta-deux.md")))
        s5, _ = nouvelle("cree-deux")
        t5 = tour(s5)
        r5 = t5.get("rattachement") or {}
        verifier("5. deux carnets créés dans le même tour : aucun rattachement",
                 not session(s5).get("chantier"), session(s5).get("chantier"))
        verifier("5. et la ligne dit pourquoi, en nommant les deux carnets",
                 bool(r5.get("refus")) and "delta-un" in json.dumps(r5) and "delta-deux" in json.dumps(r5), r5)

        # -- 6. créé puis supprimé -----------------------------------------------
        def cree_puis_supprime():
            rel = carnet(coffre, "epsilon", "2026-12-22-epsilon-ephemere.md")
            os.remove(os.path.join(coffre, rel))
        prevoir("cree-supprime", cree_puis_supprime)
        s6, _ = nouvelle("cree-supprime")
        t6 = tour(s6)
        verifier("6. un carnet créé puis supprimé dans le tour : rien",
                 not session(s6).get("chantier") and not t6.get("rattachement"),
                 f"{session(s6).get('chantier')!r} {t6.get('rattachement')}")

        # -- 7. deux conversations du même agent en même temps -------------------
        prevoir("cree-lent", lambda: carnet(coffre, "zeta", "2026-12-22-zeta-qui.md"), pause=1.0)
        prevoir("lent", lambda: None, pause=0.5)
        s7a, _ = nouvelle("cree-lent")
        s7b, _ = nouvelle("lent")
        na = lancer(s7a)
        nb = lancer(s7b)
        t7a, t7b = tour_fini(s7a, na), tour_fini(s7b, nb)
        verifier("7. deux conversations sans carnet du même agent en même temps : aucune rattachée",
                 not session(s7a).get("chantier") and not session(s7b).get("chantier"),
                 f"{session(s7a).get('chantier')!r} {session(s7b).get('chantier')!r}")
        verifier("7. et la ligne de celle qui voit le carnet dit pourquoi",
                 bool((t7a.get("rattachement") or {}).get("refus")
                      or (t7b.get("rattachement") or {}).get("refus")),
                 f"{t7a.get('rattachement')} {t7b.get('rattachement')}")

        # -- 8. carnet illisible -------------------------------------------------
        def illisible():
            chemin = os.path.join(coffre, "PROJETS", "eta", "carnets", "2026-12-22-eta-casse.md")
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, "wb") as f:
                f.write(b"---\nagent: [assistant\nstatut: \xff\xfe en cours\n")
        prevoir("cree-illisible", illisible)
        s8, _ = nouvelle("cree-illisible")
        t8 = tour(s8)
        verifier("8. un carnet illisible ne rattache pas, et le tour finit sans erreur",
                 not session(s8).get("chantier") and not t8.get("rattachement") and not t8.get("erreur"),
                 f"{session(s8).get('chantier')!r} {t8.get('rattachement')} {t8.get('erreur')}")

        # -- 9. redémarrage, puis M3 ---------------------------------------------
        srv.shutdown()
        srv.server_close()
        srv = demarrer(config, server)
        appel = client(srv)
        verifier("9. après un redémarrage, le rattachement tient",
                 session(s1).get("chantier") == rel1 and (session(s1)["tours"][0].get("rattachement") or {}).get("carnet") == rel1,
                 session(s1).get("chantier"))
        sid, st = nouvelle("test-model", chantier=rel1)
        verifier("9. une demande sur ce carnet amène à la conversation rattachée (M3)",
                 st == 200 and sid == s1, f"HTTP {st} {sid} ≠ {s1}")
    finally:
        with contextlib.suppress(Exception):
            srv.shutdown()
        serveur_modeles.shutdown()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
