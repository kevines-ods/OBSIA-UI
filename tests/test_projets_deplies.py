"""Chantier « le menu Conversations », repli par projet (US-110) — les projets
de « Chantiers en cours » se replient ; ceux qu'on a dépliés sont retenus au
serveur, partagés entre appareils comme le « lu ».

Sur un vrai serveur :

  1. Par défaut, tout projet est replié : `GET /chantiers` rend
     `deplie: false` pour chacun.
  2. `POST /chantiers/deplie {"carnet", "deplie": true}` déplie le projet du
     carnet ; un autre client le lit déplié, et lui seul.
  3. Le dépli tient au projet, pas au carnet : un autre carnet du même projet
     le déplie et le replie aussi.
  4. `deplie: false` le replie ; le même geste deux fois rend la même chose.
  5. Refusés, sans rien écrire : un carnet qui n'est pas en cours (404), un
     `deplie` qui n'est pas un booléen (400), un carnet absent (400).
  6. Le dépli survit au redémarrage du service.
  7. Un projet dont tous les carnets sont clos sort du registre au premier
     dépli suivant : le registre ne grossit pas des projets finis.
  8. Un registre illisible est mis de côté, jamais écrasé : tout est replié,
     rien ne tombe.

Usage : python3 tests/test_projets_deplies.py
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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()

ALPHA_UN = "PROJETS/Alpha/carnets/2026-12-20-alpha-un.md"
ALPHA_DEUX = "PROJETS/Alpha/carnets/2026-12-20-alpha-deux.md"
BETA = "PROJETS/Beta/carnets/2026-12-20-beta.md"


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def carnet(coffre, relatif, titre, statut="en cours"):
    chemin = os.path.join(coffre, relatif)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"---\ntitre: {titre}\nagent: assistant\nprojet: {relatif.split('/')[1]}\nstatut: {statut}\n---\n\n"
                f"# {titre}\n\n## Étapes\n\n- 2026-12-20 : **Étape en cours** : essai.\n")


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
    racine = tempfile.mkdtemp(prefix="obsia-repli-projets-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: true\n---\n\nBonjour.\n")
    carnet(coffre, ALPHA_UN, "Alpha — un")
    carnet(coffre, ALPHA_DEUX, "Alpha — deux")
    carnet(coffre, BETA, "Beta — seul")
    registre = os.path.join(donnees, "projets_deplies.json")

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
    })
    from obsia_ui import config, server

    srv = demarrer(config, server)
    appel = client(srv)

    def deplies():
        st, corps = appel("GET", "/chantiers")
        return {c["nom"]: c.get("deplie") for c in corps.get("chantiers", [])} if st == 200 else {"HTTP": st}

    def sur_disque():
        try:
            with open(registre, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return None

    try:
        # -- 1. défaut ------------------------------------------------------------
        verifier("1. par défaut, tout est replié", deplies() == {"Alpha": False, "Beta": False}, f"{deplies()}")

        # -- 2. déplier -------------------------------------------------------------
        st, corps = appel("POST", "/chantiers/deplie", {"carnet": ALPHA_UN, "deplie": True})
        verifier("2. déplier : 200", st == 200, f"HTTP {st} {corps}")
        verifier("2. … rend l'état retenu", corps.get("deplie") is True, f"{corps}")
        verifier("2. un autre client lit Alpha déplié, et lui seul",
                 client(srv)("GET", "/chantiers")[1].get("chantiers") is not None
                 and deplies() == {"Alpha": True, "Beta": False}, f"{deplies()}")

        # -- 3. par projet ------------------------------------------------------------
        st, _ = appel("POST", "/chantiers/deplie", {"carnet": ALPHA_DEUX, "deplie": False})
        verifier("3. l'autre carnet d'Alpha replie le projet",
                 st == 200 and deplies() == {"Alpha": False, "Beta": False}, f"HTTP {st} {deplies()}")
        appel("POST", "/chantiers/deplie", {"carnet": ALPHA_DEUX, "deplie": True})
        verifier("3. … et le déplie", deplies() == {"Alpha": True, "Beta": False}, f"{deplies()}")

        # -- 4. replier, idempotence ----------------------------------------------------
        appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": True})
        st1, c1 = appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": True})
        verifier("4. déplier deux fois rend la même chose",
                 st1 == 200 and c1.get("deplie") is True and deplies() == {"Alpha": True, "Beta": True}, f"{deplies()}")
        appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": False})
        st2, c2 = appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": False})
        verifier("4. replier deux fois rend la même chose",
                 st2 == 200 and c2.get("deplie") is False and deplies() == {"Alpha": True, "Beta": False}, f"{deplies()}")

        # -- 5. refus -------------------------------------------------------------------
        avant_refus = sur_disque()
        st, corps = appel("POST", "/chantiers/deplie", {"carnet": "PROJETS/Nulle/carnets/x.md", "deplie": True})
        verifier("5. un carnet qui n'est pas en cours : 404", st == 404 and corps.get("erreur"), f"HTTP {st} {corps}")
        st, corps = appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": "oui"})
        verifier("5. un « deplie » qui n'est pas un booléen : 400", st == 400 and corps.get("erreur"), f"HTTP {st} {corps}")
        st, corps = appel("POST", "/chantiers/deplie", {"deplie": True})
        verifier("5. sans carnet : 400", st == 400 and corps.get("erreur"), f"HTTP {st} {corps}")
        verifier("5. … rien n'est écrit", sur_disque() == avant_refus)
        verifier("5. aucun chemin absolu du serveur au registre",
                 avant_refus is not None and racine not in avant_refus, f"{avant_refus}")

        # -- 6. redémarrage ---------------------------------------------------------------
        srv.shutdown()
        srv.server_close()
        srv = demarrer(config, server)
        appel = client(srv)
        verifier("6. après redémarrage, le dépli survit", deplies() == {"Alpha": True, "Beta": False}, f"{deplies()}")

        # -- 7. projet fini ------------------------------------------------------------------
        carnet(coffre, ALPHA_UN, "Alpha — un", statut="clos")
        carnet(coffre, ALPHA_DEUX, "Alpha — deux", statut="clos")
        appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": True})
        verifier("7. le projet fini sort du registre", "PROJETS/Alpha" not in (sur_disque() or ""), f"{sur_disque()}")
        verifier("7. … le projet en cours y reste", "PROJETS/Beta" in (sur_disque() or ""), f"{sur_disque()}")

        # -- 8. registre illisible -------------------------------------------------------------
        with open(registre, "w", encoding="utf-8") as f:
            f.write("{pas du json")
        verifier("8. registre illisible : tout est replié, rien ne tombe", deplies() == {"Beta": False}, f"{deplies()}")
        st, _ = appel("POST", "/chantiers/deplie", {"carnet": BETA, "deplie": True})
        mis_de_cote = [n for n in os.listdir(donnees) if n.startswith("projets_deplies.json.illisible-")]
        verifier("8. … il est mis de côté, pas écrasé", st == 200 and len(mis_de_cote) == 1, f"HTTP {st} {os.listdir(donnees)}")
        verifier("8. … et le registre repart", deplies() == {"Beta": True}, f"{deplies()}")
    finally:
        srv.shutdown()
        srv.server_close()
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
