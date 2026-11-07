"""Tranche 2 (équipe par tickets) : historique borné d'un membre d'équipe.

Chaque membre reçoit : son ticket (l'instruction du tour), ses propres tours
ENTiers (verbatim, décision du cadrage), et les comptes rendus bornés des
agents précédents (statut via la table de la tranche 1 + résumé tronqué), pas
leurs tours complets.

  1. `memoire.historique_equipe` : propres tours verbatim ; autres agents en
     compte rendu borné (statut + résumé tronqué) ; tour en vol non transmis.
  2. e2e : dans une session d'équipe, le messages envoyé au fournisseur pour
     le second membre contient le compte rendu borné du premier, pas son tour.

Usage : python3 tests/test_equipe_historique_borne.py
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
  - assistant | openai_compat | test-model | premier
  - visionnaire | openai_compat | test-model | relecteur
---

Une équipe de test.
"""


def verifier_unite():
    from obsia_ui import memoire, session as mod_session

    def tour(agent, instruction, reponse, termine=True, erreur=None):
        t = mod_session.Tour(instruction=instruction, agent=agent)
        t.reponse = reponse
        t.termine = termine
        t.erreur = erreur
        return t

    long = ("R" * 5000) + "  FIN-MARQUEUR CHEMINS: x.md NON-VÉRIFIÉ: test"
    t1 = tour("assistant", "ma consigne", "ma réponse entière")
    t2 = tour("visionnaire", "sa consigne", long)
    t3 = tour("visionnaire", "échec", "", termine=True, erreur="panne")
    t4 = tour("assistant", "en cours", "", termine=False)  # courant
    hist = memoire.historique_equipe([t1, t2, t3, t4], t4, "assistant")
    texte = json.dumps(hist, ensure_ascii=False)
    verifier("propre tour transmis verbatim (instruction + réponse entières)",
             "ma consigne" in texte and "ma réponse entière" in texte)
    verifier("compte rendu borné de l'autre agent, avec son statut",
             "visionnaire" in texte and "termine" in texte, texte[:200])
    verifier("le résumé de l'autre agent est tronqué (tête + queue, pas le texte entier)",
             long not in texte and "R" * 400 in texte, f"taille={len(texte)}")
    verifier("la queue du texte est conservée (chemins / non vérifié en fin de réponse)",
             "FIN-MARQUEUR CHEMINS: x.md" in texte and "NON-VÉRIFIÉ: test" in texte, texte[-300:])
    # coupe au dernier espace avant la borne, jamais au milieu d'un mot
    from obsia_ui import memoire as m
    t = m._tronquer("aaaa bbbb cccc dddd éeee", 12)
    verifier("la coupe se fait au dernier espace avant la borne (mot jamais coupé)",
             t == "aaaa bbbb\n[…]", repr(t))
    verifier("un texte sous la borne n'est pas coupé",
             m._tronquer("court", 600) == "court")
    verifier("un tour raté de l'autre agent est transmis avec statut erreur",
             "erreur" in texte, texte[:400])
    verifier("le tour courant n'est pas dans l'historique",
             "en cours" not in texte)


def verifier_e2e():
    import fake_openai
    racine = tempfile.mkdtemp(prefix="obsia-equipe-hist-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes"))
    os.makedirs(donnees)
    for nom in ("assistant", "visionnaire"):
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
        # un tour d'un AUTRE agent (visionnaire), terminé, posé avant le tour courant
        from obsia_ui import session as mod_session
        magasin = srv.dependances.magasin if hasattr(srv, "dependances") else None
        # on passe par l'état : on simule via une délégation ? non — on injecte via le magasin du serveur
        # (récupéré depuis les dépendances du gestionnaire)
        gest = None
        for attr in ("gestionnaire", "deps", "dependances"):
            gest = gest or getattr(srv, attr, None)
        magasin = srv.dependances.magasin
        session = magasin.obtenir(s["id"])
        t_autre = mod_session.Tour(instruction="consigne du relecteur", agent="visionnaire")
        t_autre.reponse = "RELECTURE " * 200
        t_autre.termine = True
        session.tours.append(t_autre)
        magasin._sauvegarder(session)
        # tour courant de assistant
        requete("POST", f"{base}/sessions/{s['id']}/tours", "j", {"instruction": "Au tour de assistant."})
        for _ in range(200):
            _, etat = requete("GET", f"{base}/sessions/{s['id']}", "j")
            if etat.get("tours") and etat["tours"][-1].get("termine"):
                break
            time.sleep(0.05)
        messages = fake_openai.DERNIER_CORPS.get("messages", [])
        texte = json.dumps(messages, ensure_ascii=False)
        verifier("e2e : le compte rendu borné du relecteur est envoyé (statut + résumé tronqué)",
                 "visionnaire" in texte and "termine" in texte and "RELECTURE " * 200 not in texte,
                 texte[-400:])
        verifier("e2e : la consigne du relecteur n'est pas renvoyée telle quelle",
                 "consigne du relecteur" not in texte, texte[-400:])
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)


def main():
    for nom, bloc in (("unité historique_equipe", verifier_unite), ("e2e session d'équipe", verifier_e2e)):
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
