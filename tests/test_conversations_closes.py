"""Chantier « le menu Conversations », tranche M6 (US-107) — les conversations
closes : celles dont le carnet est clos, rangées dans leur propre section au
lieu de retomber dans « Sessions ».

Sur un vrai serveur et un faux fournisseur compatible OpenAI :

  1. `GET /sessions` rend `carnet_clos` : faux pour une conversation sans
     carnet ou sur un carnet en cours.
  2. Carnet passé à `clos`, à sa place → vrai.
  3. Carnet rouvert (`en cours`) → faux, et il revient dans les chantiers.
  4. Carnet clos gelé sous `MEMOIRES/` → vrai : il s'y retrouve par son nom,
     unique dans le coffre (§6).
  5. Ce qui ne se devine pas → faux, la conversation reste dans « Sessions » :
     carnet introuvable, statut autre que `clos` (`en attente`), nom trouvé
     deux fois sous `MEMOIRES/`.
  6. On écrit dans une conversation close : le tour passe, elle garde son
     carnet et reste close.
  7. La page, dans un vrai Chromium (`tests/conversations_closes.mjs`), au
     bureau puis au téléphone : la section « Conversations closes » en dernier,
     repliée par défaut, son compte ; la conversation close n'est ni dans
     « Sessions » ni dans « Chantiers en cours » ; un clic déplie la section ;
     un clic sur le nom ouvre la conversation (relire) ; renommer et supprimer
     y sont ; supprimer la retire ; aucune section sans conversation close ;
     cibles de 44 px au téléphone.

Usage : python3 tests/test_conversations_closes.py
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


def contenu(projet, nom, statut, agent="assistant"):
    return f"---\nagent: {agent}\nprojet: {projet}\nstatut: {statut}\n---\n\n# {nom}\n"


def carnet(coffre, projet, nom, statut="en cours", racine="PROJETS"):
    relatif = os.path.join(racine, projet, "carnets", nom)
    ecrire(os.path.join(coffre, relatif), contenu(projet, nom, statut))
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


def verifier_la_page(srv, ids):
    import subprocess
    node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
    if not verifier("7. node est disponible pour l'épreuve de la page", bool(node)):
        return
    ici = os.path.dirname(os.path.abspath(__file__))
    sortie = subprocess.run(
        [node, os.path.join(ici, "conversations_closes.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j",
         ids["close"], ids["gelee"]],
        capture_output=True, text=True, timeout=240)
    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    verifier("7. la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "telephone" in vu,
             sortie.stderr[-500:])
    r = vu.get("bureau-replie", {})
    verifier("7. bureau : « Conversations closes » vient en dernier, après « Chantiers en cours »",
             (r.get("sections") or [])[-1:] == ["Conversations closes 2"]
             and "Chantiers en cours" in (r.get("sections") or []), r.get("sections"))
    verifier("7. bureau : repliée par défaut (▸, aria-expanded, aria-controls), le compte dit 2",
             r.get("deplie") == "false" and r.get("chevron") == "▸" and r.get("controle")
             and r.get("compte") == "2" and not r.get("listeVisible"), r)
    verifier("7. bureau : les conversations closes ne sont ni dans « Sessions » ni dans « Chantiers en cours »",
             r.get("sessions") == ["simple"] and r.get("dansChantiers") == [], r)
    d = vu.get("bureau-deplie", {})
    verifier("7. bureau : un clic la déplie — la plus récente d'abord, avec renommer et supprimer",
             vu.get("clic-section", {}).get("trouve") and d.get("deplie") == "true" and d.get("chevron") == "▾"
             and [c["nom"] for c in d.get("closes", [])] == ["gelée", "close"]
             and all(c["renommer"] and c["supprimer"] for c in d.get("closes", [])), d)
    o = vu.get("ouverte", {})
    verifier("7. bureau : un clic sur le nom ouvre la conversation close (relire)",
             vu.get("clic-nom", {}).get("trouve") and vu.get("avant-clic", {}).get("courante") != ids["gelee"]
             and o.get("courante") == ids["gelee"]
             and any(c["nom"] == "gelée" and c["courante"] for c in o.get("closes", [])), o)
    s = vu.get("supprimee", {})
    verifier("7. bureau : supprimer la conversation ouverte la retire de la section et du serveur",
             vu.get("clic-supprimer", {}).get("trouve") and [c["nom"] for c in s.get("closes", [])] == ["close"]
             and s.get("compte") == "1" and ids["gelee"] not in (s.get("restantes") or []), s)
    v = vu.get("vide", {})
    verifier("7. bureau : aucune conversation close → aucune section",
             not v.get("titreVisible") and "Conversations closes" not in " ".join(v.get("sections", [])), v)
    t = vu.get("telephone", {})
    verifier("7. téléphone : titre, noms et gestes sont des cibles de 44 px",
             t.get("hautTitre", 0) >= 44 and t.get("closes")
             and all(c["haut"] >= 44 for c in t["closes"]), t)


def main():
    import fake_openai

    racine = tempfile.mkdtemp(prefix="obsia-m6-closes-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
           "---\nname: assistant\ndescription: l'agent assistant\nread_only: true\n---\n\nBonjour.\n")
    noms = {
        "ouvert": "2026-12-23-alpha-ouvert.md", "close": "2026-12-23-alpha-close.md",
        "gelee": "2026-12-23-beta-gelee.md", "perdu": "2026-12-23-alpha-perdu.md",
        "attente": "2026-12-23-alpha-attente.md", "double": "2026-12-23-beta-double.md",
    }
    chemins = {k: carnet(coffre, "alpha" if "alpha" in n else "beta", n) for k, n in noms.items()}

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

    def ouvrir(**corps):
        st, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat",
                                            "modele": "test-model", **corps})
        assert st == 201, (st, s)
        return s["id"]

    def clos():
        return {s["id"]: s.get("carnet_clos") for s in appel("GET", "/sessions")[1].get("sessions", [])}

    def ouverts():
        return {k["carnet"] for c in appel("GET", "/chantiers")[1].get("chantiers", []) for k in c.get("carnets", [])}

    def statut(cle, valeur, racine_="PROJETS"):
        projet = "alpha" if "alpha" in noms[cle] else "beta"
        ecrire(os.path.join(coffre, racine_, projet, "carnets", noms[cle]), contenu(projet, noms[cle], valeur))

    try:
        ids = {k: ouvrir(chantier=v) for k, v in chemins.items()}
        ids["simple"] = ouvrir()
        appel("POST", f"/sessions/{ids['simple']}/nom", {"nom": "simple"})

        # -- 1. rien de clos -----------------------------------------------------
        c = clos()
        verifier("1. sans carnet ou sur un carnet en cours → carnet_clos faux",
                 all(c.get(i) is False for i in ids.values()), c)

        # -- 2. clos à sa place --------------------------------------------------
        statut("close", "clos")
        verifier("2. carnet passé à `clos`, à sa place → carnet_clos vrai", clos().get(ids["close"]) is True)

        # -- 3. rouvert ----------------------------------------------------------
        statut("close", "en cours")
        verifier("3. carnet rouvert → carnet_clos faux", clos().get(ids["close"]) is False)
        verifier("3. … et il revient dans les chantiers", chemins["close"] in ouverts(), ouverts())
        statut("close", "clos")

        # -- 4. gelé sous MEMOIRES/ ----------------------------------------------
        os.remove(os.path.join(coffre, chemins["gelee"]))
        statut("gelee", "clos", racine_="MEMOIRES")
        verifier("4. carnet clos gelé sous MEMOIRES/ → retrouvé par son nom, carnet_clos vrai",
                 clos().get(ids["gelee"]) is True)

        # -- 5. ce qui ne se devine pas ------------------------------------------
        os.remove(os.path.join(coffre, chemins["perdu"]))
        statut("attente", "en attente")
        os.remove(os.path.join(coffre, chemins["double"]))
        for dossier in ("beta", "gamma"):
            ecrire(os.path.join(coffre, "MEMOIRES", dossier, "carnets", noms["double"]),
                   contenu(dossier, noms["double"], "clos"))
        c = clos()
        verifier("5. carnet introuvable → carnet_clos faux", c.get(ids["perdu"]) is False, c)
        verifier("5. statut `en attente` → carnet_clos faux", c.get(ids["attente"]) is False, c)
        verifier("5. nom trouvé deux fois sous MEMOIRES/ → carnet_clos faux, rien deviné",
                 c.get(ids["double"]) is False, c)
        verifier("5. une conversation sans carnet → carnet_clos faux", c.get(ids["simple"]) is False, c)

        # -- 6. écrire dans une conversation close --------------------------------
        def tours():
            return appel("GET", f"/sessions/{ids['close']}")[1].get("tours", [])
        st, _ = appel("POST", f"/sessions/{ids['close']}/tours", {"instruction": "Encore un mot."})
        attendre(lambda: tours() and tours()[-1].get("termine"))
        session = appel("GET", f"/sessions/{ids['close']}")[1]
        verifier("6. on écrit dans une conversation close : le tour passe",
                 st in (200, 201, 202) and tours() and tours()[-1].get("termine") and not tours()[-1].get("erreur"),
                 f"HTTP {st} {tours()[-1:] }")
        verifier("6. … elle garde son carnet et reste close",
                 session.get("chantier") == chemins["close"] and clos().get(ids["close"]) is True,
                 f"{session.get('chantier')!r} {clos().get(ids['close'])}")

        # -- 7. la page ----------------------------------------------------------
        for cle in ("perdu", "attente", "double"):
            appel("POST", f"/sessions/{ids[cle]}/suppression", {})
        appel("POST", f"/sessions/{ids['close']}/nom", {"nom": "close"})
        appel("POST", f"/sessions/{ids['gelee']}/nom", {"nom": "gelée"})
        # La plus récente d'abord : « gelée » est née après « close ».
        verifier_la_page(srv, ids)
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
