"""Chantier « le menu Conversations », tranche M5 (US-106) — les projets en
attente : les projets sans carnet ouvert, et la conversation qui naît rattachée
à l'un d'eux.

Sur un vrai serveur et un faux fournisseur compatible OpenAI :

  1. `GET /chantiers` rend `projets_en_attente` : les dossiers de premier niveau
     de `PROJETS/` sans carnet en cours, par leur nom, triés ; un dossier sans
     résumé y est ; un fichier, un dossier caché ou en `_`, et les registres
     `tâches-planifiées` et `skills-personnels` n'y sont pas.
  2. Aucun projet en attente → une liste vide.
  3. `POST /sessions` avec `projet` (agent nommé, ou version) → 201, la
     conversation porte le projet et aucun carnet.
  4. Un projet inconnu — renommé entre deux affichages —, un chemin, ou un
     projet avec un chantier → 400, rien de créé.
  5. Une conversation née d'un projet qui crée un carnet **de ce projet** y est
     rattachée (M4) ; le projet quitte alors les projets en attente.
  6. Une conversation née d'un projet qui crée un carnet d'**un autre** projet
     n'est pas rattachée.
  7. La page, dans un vrai Chromium (`tests/projets_en_attente.mjs`), au bureau
     puis au téléphone : la section « Projets en attente » après « Chantiers
     en cours », repliée par défaut, son compte ; un clic la déplie ; un clic
     sur un projet ouvre sa page (M7) : l'agent d'abord, puis sa version ;
     « Changer » rend les agents ; une version → la conversation
     naît sur ce projet, avec cette version, et s'ouvre, une seule même au
     double toucher ; un projet renommé entre deux affichages → refus dit dans
     la page, rien de créé, liste relue ; aucune version → dit ; aucune
     section sans projet en attente ; au téléphone, page pleine largeur,
     cibles de 44 px, et ‹ rend les conversations.

Usage : python3 tests/test_projets_en_attente.py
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



def verifier_la_page(srv, version):
    import subprocess
    node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
    if not verifier("7. node est disponible pour l'épreuve de la page", bool(node)):
        return
    ici = os.path.dirname(os.path.abspath(__file__))
    sortie = subprocess.run(
        [node, os.path.join(ici, "projets_en_attente.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j", version],
        capture_output=True, text=True, timeout=240)
    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    verifier("7. la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "creee-telephone" in vu,
             sortie.stderr[-500:])
    r = vu.get("bureau-replie", {})
    verifier("7. bureau : « Projets en attente » vient après « Chantiers en cours »",
             r.get("sections", [])[-2:] == ["Chantiers en cours", "Projets en attente 2"], r.get("sections"))
    verifier("7. bureau : repliée par défaut (▸, aria-expanded, aria-controls), le compte dit 2",
             r.get("deplie") == "false" and r.get("chevron") == "▸" and r.get("controle")
             and r.get("compte") == "2" and not r.get("listeVisible"), r)
    d = vu.get("bureau-deplie", {})
    verifier("7. bureau : un clic la déplie — les projets par leur nom seul",
             vu.get("clic-section", {}).get("trouve") and d.get("deplie") == "true" and d.get("chevron") == "▾"
             and [p["nom"] for p in d.get("projets", [])] == ["beta", "Idées"], d)
    m = vu.get("page-agents", {})
    pm = m.get("page") or {}
    verifier("7. bureau : un clic sur un projet ouvre sa page — son nom, l'agent seul demandé, les réglages dessous (O1)",
             vu.get("clic-projet", {}).get("trouve") and pm.get("nom") == "beta" and pm.get("questions") == ["Avec quel agent ?", "Réglages du projet"]
             and [a["nom"] for a in pm.get("agents", [])] == ["assistant"] and not pm.get("versions"), pm)
    verifier("7. bureau : … le nombre de versions se dit, un agent sans version aussi, sans bouton",
             "1 version" in " ".join(a["texte"] for a in pm.get("agents", [])) and pm.get("sansVersion") == ["veilleur"], pm)
    verifier("7. bureau : … et le menu ne porte plus ni agent ni version", m.get("dansLeMenu") == 0, m.get("dansLeMenu"))
    pv = vu.get("page-versions", {}).get("page") or {}
    verifier("7. bureau : l'agent choisi reste en haut avec « Changer », ses versions dessous",
             vu.get("clic-agent", {}).get("trouve") and [v["nom"] for v in pv.get("versions", [])] == ["assistant (essai)"]
             and len(pv.get("changer", [])) == 1 and "Changer" in pv["changer"][0]["texte"] and not pv.get("agents"), pv)
    verifier("7. bureau : la version dit son outil et son modèle, et le focus reste dans la page",
             "openai_compat · test-model" in " ".join(v["texte"] for v in pv.get("versions", [])) and pv.get("focusDedans"), pv)
    pc = vu.get("page-changer", {}).get("page") or {}
    verifier("7. bureau : « Changer » rend les agents",
             vu.get("clic-changer", {}).get("trouve") and [a["nom"] for a in pc.get("agents", [])] == ["assistant"]
             and not pc.get("versions"), pc)
    c = vu.get("creee", {})
    neuves = [i for i in (c.get("apres") or {}).get("details", {}) if i not in (c.get("avant") or {}).get("details", {})]
    detail = (c.get("apres") or {}).get("details", {}).get(neuves[0], {}) if len(neuves) == 1 else {}
    verifier("7. bureau : une version, touchée deux fois → une seule conversation, sur ce projet, avec cette version, sans carnet",
             vu.get("clic-version", {}).get("trouve") and len(neuves) == 1 and detail.get("projet") == "beta"
             and detail.get("version_id") == version and not detail.get("chantier"), f"{neuves} {detail}")
    verifier("7. bureau : … elle s'ouvre, et aucun tour ne part",
             len(neuves) == 1 and (c.get("apres") or {}).get("courante") == neuves[0] and detail.get("tours") == 0,
             f"{(c.get('apres') or {}).get('courante')} {detail}")
    verifier("7. bureau : … et la page du projet se referme", "page" in c and c["page"] is None, c.get("page"))
    p = vu.get("perime", {})
    verifier("7. bureau : un projet renommé entre deux affichages → refus dit, rien de créé, liste relue",
             vu.get("clic-perime", {}).get("trouve") and "Projet inconnu" in (p.get("refus") or "")
             and (p.get("apres") or {}).get("total") == (p.get("avant") or {}).get("total")
             and "gamma" not in [x["nom"] for x in p.get("projets", [])], p)
    verifier("7. bureau : … le refus se lit dans la page, là où l'on a touché",
             "Projet inconnu" in ((p.get("page") or {}).get("erreur") or ""), p.get("page"))
    sv = vu.get("sans-version", {}).get("page") or {}
    verifier("7. bureau : aucune version utilisable → la page le dit",
             "Aucune version" in (sv.get("erreur") or "") and not sv.get("agents"), sv)
    v = vu.get("vide", {})
    verifier("7. bureau : aucun projet en attente → aucune section",
             not v.get("titreVisible") and "Projets en attente" not in " ".join(v.get("sections", [])), v)
    t = vu.get("telephone-menu", {})
    ta, tv = (vu.get(k, {}).get("page") or {} for k in ("telephone-agents", "telephone-versions"))
    touches = ta.get("agents", []) + tv.get("versions", []) + tv.get("changer", [])
    verifier("7. téléphone : titre, projets, agents, versions et « Changer » sont des cibles de 44 px",
             t.get("hautTitre", 0) >= 44 and t.get("projets") and all(x["haut"] >= 44 for x in t["projets"])
             and ta.get("agents") and tv.get("versions") and tv.get("changer") and all(x["haut"] >= 44 for x in touches), touches)
    verifier("7. téléphone : la page et ses lignes prennent la largeur de l'écran, le tiroir des conversations refermé",
             ta.get("large", 0) >= 350 and touches and all(x["large"] >= 320 for x in touches)
             and not vu.get("telephone-agents", {}).get("tiroir"), f"{ta.get('large')} {touches}")
    verifier("7. téléphone : l'onglet actif reste Conversations", vu.get("telephone-agents", {}).get("onglet") == "conversations",
             vu.get("telephone-agents", {}).get("onglet"))
    tr = vu.get("telephone-retour", {})
    verifier("7. téléphone : ‹ rend les conversations, pas le fil",
             tr.get("tiroir") and "page" in tr and tr["page"] is None and tr.get("listeVisible"), tr)
    ct = vu.get("creee-telephone", {})
    neuves_t = [i for i in (ct.get("apres") or {}).get("details", {}) if i not in (ct.get("avant") or {}).get("details", {})]
    verifier("7. téléphone : une version → la conversation naît sur ce projet et s'ouvre, le tiroir refermé",
             len(neuves_t) == 1 and (ct.get("apres") or {}).get("details", {}).get(neuves_t[0], {}).get("projet") == "Idées"
             and (ct.get("apres") or {}).get("courante") == neuves_t[0] and not ct.get("tiroir"), f"{neuves_t} {ct.get('tiroir')}")


def main():
    import fake_openai

    racine = tempfile.mkdtemp(prefix="obsia-m5-attente-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
           "---\nname: assistant\ndescription: l'agent assistant\nread_only: true\n---\n\nBonjour.\n")
    ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "veilleur.md"),
           "---\nname: veilleur\ndescription: un agent sans version\nread_only: true\n---\n\nBonjour.\n")
    # Le coffre d'essai : alpha a un carnet en cours ; beta n'a qu'un carnet
    # clos et son résumé ; « Idées » n'a ni carnet ni résumé ; le reste ne
    # sont pas des projets.
    carnet(coffre, "alpha", "2026-12-22-alpha-ouvert.md")
    carnet(coffre, "beta", "2026-11-01-beta-ancien.md", statut="clos")
    ecrire(os.path.join(coffre, "PROJETS", "beta", "beta — résumé.md"), "# beta\n")
    os.makedirs(os.path.join(coffre, "PROJETS", "Idées"))
    for exclu in ("tâches-planifiées", "skills-personnels", ".cache", "_brouillons"):
        os.makedirs(os.path.join(coffre, "PROJETS", exclu))
    ecrire(os.path.join(coffre, "PROJETS", "sommaire.md"), "# sommaire\n")

    def prevoir(modele, geste):
        def fabrique():
            geste()
            return fake_openai.SEQUENCE
        fake_openai.SCENARIOS[modele] = fabrique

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

    def en_attente():
        return appel("GET", "/chantiers")[1].get("projets_en_attente")

    def session(sid):
        return appel("GET", f"/sessions/{sid}")[1]

    def tour(sid):
        n = len(session(sid).get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": "Ouvre ton carnet."})
        attendre(lambda: len(session(sid).get("tours", [])) > n and session(sid)["tours"][-1].get("termine"))
        time.sleep(0.3)
        return session(sid)["tours"][-1]

    try:
        st, version = appel("POST", "/versions", {"nom": "assistant (essai)", "agent": "assistant",
                                                  "outil": "openai_compat", "modele": "test-model"})
        verifier_la_page(srv, version.get("id", ""))

        # -- 1. la liste ---------------------------------------------------------
        verifier("1. les projets sans carnet en cours, par leur nom, triés — sans fichier, caché, `_` ni registre",
                 en_attente() == ["beta", "Idées"], en_attente())

        # -- 3. une conversation née d'un projet ---------------------------------
        st, s3 = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat",
                                             "modele": "test-model", "projet": "beta"})
        verifier("3. POST /sessions avec un projet → 201, le projet porté, aucun carnet",
                 st == 201 and s3.get("projet") == "beta" and not s3.get("chantier"), f"HTTP {st} {s3}")
        st, s3v = appel("POST", "/sessions", {"version": version.get("id"), "agent": "assistant", "projet": "Idées"})
        verifier("3. et par une version, comme le sous-menu agents → versions",
                 st == 201 and s3v.get("projet") == "Idées" and s3v.get("version_id") == version.get("id")
                 and not s3v.get("chantier"), f"HTTP {st} {s3v}")

        # -- 4. les refus --------------------------------------------------------
        avant_n = len(appel("GET", "/sessions")[1].get("sessions", []))
        for nom, corps in (
            ("un projet renommé entre deux affichages", {"agent": "assistant", "projet": "gamma"}),
            ("un chemin à la place d'un nom", {"agent": "assistant", "projet": "../alpha"}),
            ("un registre qui n'est pas un projet", {"agent": "assistant", "projet": "tâches-planifiées"}),
            ("un projet et un chantier ensemble", {"agent": "assistant", "projet": "beta",
                                                   "chantier": "PROJETS/alpha/carnets/2026-12-22-alpha-ouvert.md"}),
            ("un projet qui n'est pas une chaîne", {"agent": "assistant", "projet": ["beta"]}),
        ):
            st, r = appel("POST", "/sessions", corps)
            verifier(f"4. {nom} → 400, dit", st == 400 and bool(r.get("erreur")), f"HTTP {st} {r}")
        verifier("4. et rien n'est créé",
                 len(appel("GET", "/sessions")[1].get("sessions", [])) == avant_n)

        # -- 6. un carnet d'un autre projet ne rattache pas ------------------------
        prevoir("cree-ailleurs", lambda: carnet(coffre, "alpha", "2026-12-22-alpha-ailleurs.md"))
        st, s6 = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat",
                                             "modele": "cree-ailleurs", "projet": "Idées"})
        t6 = tour(s6["id"])
        verifier("6. une conversation née d'un projet qui crée le carnet d'un autre projet n'est pas rattachée",
                 not session(s6["id"]).get("chantier") and not t6.get("rattachement"),
                 f"{session(s6['id']).get('chantier')!r} {t6.get('rattachement')}")

        # -- 5. un carnet de ce projet rattache -----------------------------------
        prevoir("cree-ici", lambda: carnet(coffre, "beta", "2026-12-22-beta-reprise.md"))
        srv.dependances.magasin.obtenir(s3["id"]).modele = "cree-ici"
        t5 = tour(s3["id"])
        verifier("5. une conversation née d'un projet qui crée un carnet de ce projet y est rattachée",
                 session(s3["id"]).get("chantier") == "PROJETS/beta/carnets/2026-12-22-beta-reprise.md"
                 and (t5.get("rattachement") or {}).get("projet") == "beta",
                 f"{session(s3['id']).get('chantier')!r} {t5.get('rattachement')}")
        verifier("5. et beta quitte les projets en attente", en_attente() == ["Idées"], en_attente())

        # -- 2. aucun projet en attente ------------------------------------------
        carnet(coffre, "Idées", "2026-12-22-Idées-une.md")
        verifier("2. aucun projet en attente → une liste vide", en_attente() == [], en_attente())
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
