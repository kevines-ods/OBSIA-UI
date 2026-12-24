"""Chantier « le menu Conversations », tranche M3 (US-104) — une conversation
par carnet : demander une nouvelle conversation sur un carnet qui en a déjà une
amène à l'existante, sans refus et sans rien créer.

Sur un vrai serveur :

  1. Première demande sur un carnet → 201, une conversation sur ce carnet.
  2. Seconde demande sur le même carnet → 200, la même conversation,
     `existante: true` ; rien n'est créé.
  3. Même redirection quand la demande nomme un agent, un fournisseur et un
     modèle : le carnet fait l'unicité, pas le chemin de création.
  4. Un rappel d'équipe sur un carnet pris est refusé (rappel retiré en O0),
     et rien n'est créé.
  5. Un autre carnet du même projet → sa propre conversation (201).
  6. Deux conversations sans carnet restent deux (201, 201).
  7. Huit demandes simultanées sur un carnet neuf → une seule conversation.
  8. Un carnet clos entre l'affichage et le clic → refusé (400), rien créé.
  9. Après un redémarrage du service, la redirection tient (conversation lue
     sur le disque).
 10. Une conversation supprimée libère son carnet : la demande suivante crée.

Usage : python3 tests/test_une_conversation_par_carnet.py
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

ECHECS = []
JOURNAL = io.StringIO()


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def carnet(coffre, projet, nom, agent="assistant", statut="en cours"):
    relatif = os.path.join("PROJETS", projet, "carnets", nom)
    ecrire(os.path.join(coffre, relatif),
           f"---\nagent: {agent}\nprojet: {projet}\nstatut: {statut}\n---\n\n# {nom}\n")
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


def main():
    racine = tempfile.mkdtemp(prefix="obsia-m3-carnet-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(donnees)
    ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
           "---\nname: assistant\ndescription: l'agent assistant\nread_only: true\n---\n\nBonjour.\n")
    ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "batisseur.md"),
           "---\nname: batisseur\ndescription: l'agent batisseur\nread_only: false\n---\n\nBonjour.\n")
    a = carnet(coffre, "Alpha", "2026-12-20-alpha-un.md")
    b = carnet(coffre, "Alpha", "2026-12-20-alpha-deux.md", agent="batisseur")
    c = carnet(coffre, "Beta", "2026-12-20-beta.md")
    d = carnet(coffre, "Gamma", "2026-12-20-gamma.md")
    e = carnet(coffre, "Delta", "2026-12-20-delta.md")
    ecrire(os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes", "revue.md"),
           f"---\nnom: Revue\nchantier: {a}\nagents:\n  - assistant | openai_compat | m | relire\n---\n\nÉquipe de test.\n")

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:9", "OBSIA_UI_OPENAI_API_KEY": "cle",
    })
    from obsia_ui import config, server

    srv = demarrer(config, server)
    appel = client(srv)

    def sur(carnet_):
        _, liste = appel("GET", "/sessions")
        return [s["id"] for s in liste.get("sessions", []) if s.get("chantier") == carnet_]

    def total():
        _, liste = appel("GET", "/sessions")
        return len(liste.get("sessions", []))

    try:
        # 1
        statut, s1 = appel("POST", "/sessions", {"chantier": a})
        verifier("1. première demande sur un carnet → 201", statut == 201, f"{statut} {s1}")
        id1 = s1.get("id")
        verifier("1. la conversation porte le carnet", s1.get("chantier") == a, str(s1.get("chantier")))
        verifier("1. une conversation neuve n'est pas `existante`", not s1.get("existante"), str(s1.get("existante")))

        # 2
        n = total()
        statut, s2 = appel("POST", "/sessions", {"chantier": a})
        verifier("2. seconde demande → 200", statut == 200, f"{statut} {s2}")
        verifier("2. … la même conversation", s2.get("id") == id1, f"{s2.get('id')} ≠ {id1}")
        verifier("2. … marquée `existante`", s2.get("existante") is True, str(s2.get("existante")))
        verifier("2. … rien n'est créé", total() == n and sur(a) == [id1], f"{total()} / {n}, {sur(a)}")

        # 3
        statut, s3 = appel("POST", "/sessions", {"chantier": a, "agent": "batisseur",
                                                  "fournisseur": "openai_compat", "modele": "m"})
        verifier("3. agent, fournisseur et modèle nommés → la même conversation",
                 statut == 200 and s3.get("id") == id1, f"{statut} {s3.get('id')}")

        # 4
        statut, s4 = appel("POST", "/sessions", {"equipe": "Revue"})
        verifier("4. un rappel d'équipe (retiré en O0) sur un carnet pris → 400 qui le dit",
                 statut == 400 and "retiré" in s4.get("erreur", ""), f"{statut} {s4}")
        verifier("4. … rien n'est créé", sur(a) == [id1], str(sur(a)))

        # 5
        statut, s5 = appel("POST", "/sessions", {"chantier": b})
        verifier("5. autre carnet du même projet → 201, sa conversation",
                 statut == 201 and s5.get("id") not in (None, id1) and s5.get("chantier") == b, f"{statut} {s5}")

        # 6
        r1 = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
        r2 = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
        verifier("6. deux conversations sans carnet restent deux",
                 r1[0] == 201 and r2[0] == 201 and r1[1].get("id") != r2[1].get("id"), f"{r1[0]} {r2[0]}")

        # 7 — la lecture des conversations est ralentie, pour que les huit
        # demandes se croisent à coup sûr entre « aucune sur ce carnet » et
        # l'inscription de la neuve : sans verrou, plusieurs passeraient.
        magasin = srv.dependances.magasin
        lister = magasin.lister

        def lister_lent():
            toutes = lister()
            time.sleep(0.05)
            return toutes
        magasin.lister = lister_lent
        resultats = []
        depart = threading.Barrier(8)

        def demande():
            depart.wait()
            resultats.append(appel("POST", "/sessions", {"chantier": c}))
        fils = [threading.Thread(target=demande) for _ in range(8)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        magasin.lister = lister
        ids = {r[1].get("id") for r in resultats}
        crees = [r for r in resultats if r[0] == 201]
        verifier("7. huit demandes simultanées → une seule conversation",
                 len(sur(c)) == 1 and len(ids) == 1, f"sur le carnet : {len(sur(c))}, ids rendus : {len(ids)}")
        verifier("7. … une seule création (201), les autres redirigées (200)",
                 len(crees) == 1 and all(r[0] in (200, 201) for r in resultats),
                 str(sorted(r[0] for r in resultats)))

        # 8
        carnet(coffre, "Gamma", "2026-12-20-gamma.md", statut="clos")
        n = total()
        statut, s8 = appel("POST", "/sessions", {"chantier": d})
        verifier("8. carnet clos entre l'affichage et le clic → 400, rien créé",
                 statut == 400 and total() == n, f"{statut} {s8}")

        # 9
        srv.shutdown()
        srv.server_close()
        srv = demarrer(config, server)
        appel = client(srv)
        statut, s9 = appel("POST", "/sessions", {"chantier": a})
        verifier("9. après redémarrage, la redirection tient",
                 statut == 200 and s9.get("id") == id1, f"{statut} {s9.get('id')}")

        # 10
        statut, s10 = appel("POST", "/sessions", {"chantier": e})
        id10 = s10.get("id")
        appel("POST", f"/sessions/{id10}/suppression", {})
        statut, s11 = appel("POST", "/sessions", {"chantier": e})
        verifier("10. conversation supprimée → la demande suivante crée",
                 statut == 201 and s11.get("id") not in (None, id10), f"{statut} {s11.get('id')}")
    finally:
        srv.shutdown()
        srv.server_close()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
    else:
        print("\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
