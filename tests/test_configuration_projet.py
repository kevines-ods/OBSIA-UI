"""La configuration d'un projet, côté serveur (O1 ; US-111, US-112).

`GET /projets/configuration?projet=…` rend l'équipe du projet, agent par agent :
la version réglée, celle sur laquelle un carnet s'ouvrira vraiment, et pourquoi.
`POST /projets/configuration` {projet, agent, version} règle **un** agent (""
le retire). Un carnet du projet s'ouvre sur la version de son agent ; hors
équipe, ou si la version réglée n'est plus utilisable, il s'ouvre sur la version
de départ de l'agent, et la réponse le dit (`origine_version`). Tout vit au
dossier de données : rien n'est écrit dans le coffre.

Usage : python3 tests/test_configuration_projet.py
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-config-projet-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-config-projet-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
for nom in ("batisseur", "visionnaire"):
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")


def poser_carnet(chemin, projet, agent="batisseur"):
    complet = os.path.join(coffre, chemin)
    os.makedirs(os.path.dirname(complet), exist_ok=True)
    with open(complet, "w", encoding="utf-8") as f:
        f.write(f"---\nprojet: {projet}\nagent: {agent}\nstatut: en cours\n---\n\n# Carnet\n")
    return chemin


# Le champ `projet:` diffère du dossier : la clé est le dossier, pas le champ.
CARNET = poser_carnet("PROJETS/alpha/carnets/2026-12-24-alpha.md", "Projet Alpha")
CARNET_SOUS = poser_carnet("PROJETS/alpha/lot un/carnets/2026-12-24-lot.md", "lot un")
CARNET_BETA = poser_carnet("PROJETS/beta/carnets/2026-12-24-beta.md", "beta")
os.makedirs(os.path.join(coffre, "PROJETS", "en attente"))
os.makedirs(os.path.join(coffre, "PROJETS", "skills-personnels"))


def photo_du_coffre():
    vus = {}
    for dossier, _, fichiers in os.walk(coffre):
        vus[dossier] = None
        for nom in fichiers:
            with open(os.path.join(dossier, nom), "rb") as f:
                vus[os.path.join(dossier, nom)] = f.read()
    return vus


def demarrer():
    from obsia_ui import config, server
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                       "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            serveur = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur


srv = demarrer()


def arreter():
    srv.shutdown()
    srv.server_close()


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{chemin}", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer j"})
    try:
        with urllib.request.urlopen(requete, timeout=10) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def version(nom, agent, catalogue="agent"):
    return appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": "openai_compat", "modele": "m",
                                       "niveau": "prudent", "catalogue": catalogue})[1]


def lire(projet="alpha"):
    return appel("GET", "/projets/configuration?projet=" + urllib.parse.quote(projet))


def regler(agent, identifiant, projet="alpha"):
    return appel("POST", "/projets/configuration", {"projet": projet, "agent": agent, "version": identifiant})


def ligne(agent, projet="alpha"):
    _, r = lire(projet)
    return next((m for m in r.get("equipe", []) if m["agent"] == agent), {})


def ouvrir(carnet, **plus):
    """Ouvre une conversation sur le carnet, puis la supprime (une par carnet)."""
    code, s = appel("POST", "/sessions", {"chantier": carnet, **plus})
    if s.get("id"):
        appel("POST", f"/sessions/{s['id']}/suppression", {})
    return code, s


fichier = os.path.join(donnees, "configuration-projets.json")
try:
    avant_coffre = photo_du_coffre()
    vb = version("batisseur (b)", "batisseur")
    vc = version("batisseur (c)", "batisseur")
    vv = version("visionnaire (v)", "visionnaire")
    vs = version("batisseur (sous)", "batisseur", catalogue="sous-agent")
    appel("POST", "/versions/defaut-agent", {"agent": "batisseur", "version": vb["id"]})

    # --- Sans réglage ---
    code, r = lire()
    verifier("un projet jamais réglé : tous les agents du coffre, aucun dans l'équipe",
             code == 200 and [(m["agent"], m["version"], m["etat"]) for m in r["equipe"]]
             == [("batisseur", "", "hors_equipe"), ("visionnaire", "", "hors_equipe")], f"{code} {r}")
    verifier("… et la version sur laquelle chacun partira", ligne("batisseur").get("effective") == {"id": vb["id"], "nom": "batisseur (b)"},
             str(ligne("batisseur")))
    code, s = ouvrir(CARNET)
    verifier("hors équipe : le carnet s'ouvre sur la version de départ, et la réponse le dit",
             code == 201 and s["version_id"] == vb["id"] and s["origine_version"]["source"] == "defaut"
             and "équipe" in s["origine_version"]["raison"], f"{code} {s.get('origine_version')}")

    # --- Régler, ouvrir ---
    code, r = regler("batisseur", vc["id"])
    verifier("régler la version d'un agent rend la configuration à jour",
             code == 200 and ligne("batisseur")["version"] == vc["id"] and ligne("batisseur")["etat"] == "reglee"
             and r["equipe"] == lire()[1]["equipe"], f"{code} {r}")
    code, s = ouvrir(CARNET)
    verifier("un carnet du projet s'ouvre sur la version réglée",
             code == 201 and s["version_id"] == vc["id"] and s["origine_version"] == {"source": "equipe", "raison": ""},
             f"{code} {s.get('version_id')} {s.get('origine_version')}")
    code, s = ouvrir(CARNET_SOUS)
    verifier("un carnet de sous-projet suit l'équipe de son projet", code == 201 and s["version_id"] == vc["id"], str(s.get("version_id")))
    code, s = ouvrir(CARNET_BETA)
    verifier("un autre projet n'est pas touché", code == 201 and s["version_id"] == vb["id"], str(s.get("version_id")))
    code, s = ouvrir(CARNET, version=vb["id"])
    verifier("une version choisie à la main l'emporte sur l'équipe, sans mention d'origine",
             code == 201 and s["version_id"] == vb["id"] and "origine_version" not in s, f"{code} {s.get('origine_version')}")
    regler("visionnaire", vv["id"])
    code, s = ouvrir(CARNET, agent="visionnaire")
    verifier("un autre agent choisi pour le carnet prend sa version de l'équipe",
             code == 201 and s["version_id"] == vv["id"], f"{code} {s.get('version_id')}")
    code, _ = regler("batisseur", vc["id"], "en attente")
    verifier("un projet sans carnet se règle", code == 200 and ligne("batisseur", "en attente")["version"] == vc["id"], str(code))

    # --- La version par défaut de chaque agent en sous-agent (O3) ---
    def version_sous(nom, agent, outil="openai_compat"):
        return appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": outil, "modele": "m",
                                           "niveau": "confiance", "catalogue": "sous-agent"})[1]

    def regler_sous(agent, identifiant, projet="alpha"):
        return appel("POST", "/projets/configuration",
                     {"projet": projet, "agent": agent, "version": identifiant, "catalogue": "sous-agent"})

    def sous(agent, projet="alpha"):
        return next((m for m in lire(projet)[1].get("sous_agents", []) if m["agent"] == agent), {})

    s1, s2 = version_sous("visionnaire (s1)", "visionnaire"), version_sous("visionnaire (s2)", "visionnaire")
    m = sous("visionnaire")
    verifier("sous-agents : sans réglage, la première version lançable de l'agent",
             m.get("etat") == "hors_equipe" and m.get("effective") == {"id": s1["id"], "nom": "visionnaire (s1)"}, str(m))
    equipe_avant = lire()[1]["equipe"]
    code, r = regler_sous("visionnaire", s2["id"])
    verifier("sous-agents : régler une version, et l'équipe ne bouge pas",
             code == 200 and sous("visionnaire").get("etat") == "reglee" and sous("visionnaire")["effective"]["id"] == s2["id"]
             and r["equipe"] == equipe_avant, f"{code} {r}")
    verifier("sous-agents : un autre projet n'est pas touché", sous("visionnaire", "beta").get("etat") == "hors_equipe")
    regler("batisseur", vc["id"])
    verifier("sous-agents : régler l'équipe ne les efface pas", sous("visionnaire").get("version") == s2["id"])
    appel("POST", f"/versions/{s2['id']}/suppression", {})
    m = sous("visionnaire")
    verifier("sous-agents : une version supprimée se dit, avec celle qui la remplace",
             m.get("etat") == "indisponible" and "supprimée" in m.get("raison", "") and m["effective"]["id"] == s1["id"], str(m))
    code, _ = regler_sous("visionnaire", "")
    verifier("sous-agents : le réglage se retire", code == 200 and sous("visionnaire").get("etat") == "hors_equipe", str(code))
    tenu = open(fichier, encoding="utf-8").read()
    for libelle, corps in (
            ("une version de conversation", {"agent": "visionnaire", "version": vv["id"], "catalogue": "sous-agent"}),
            ("la version d'un autre agent", {"agent": "batisseur", "version": s1["id"], "catalogue": "sous-agent"}),
            ("un catalogue inconnu", {"agent": "visionnaire", "version": s1["id"], "catalogue": "autre"}),
            ("un catalogue qui n'est pas un texte", {"agent": "visionnaire", "version": s1["id"], "catalogue": ["sous-agent"]})):
        code, r = appel("POST", "/projets/configuration", {"projet": "alpha", **corps})
        verifier(f"sous-agents, refus : {libelle} (400, rien ne change)",
                 code == 400 and r.get("erreur") and open(fichier, encoding="utf-8").read() == tenu, f"{code} {r}")

    # --- Le seuil de réinitialisation (O3b) ---
    def regler_seuil(valeur, projet="alpha"):
        return appel("POST", "/projets/configuration", {"projet": projet, "seuil_reinitialisation": valeur})

    verifier("seuil : aucun par défaut", "seuil_reinitialisation" in lire()[1] and lire()[1]["seuil_reinitialisation"] is None)
    equipe_avant = lire()[1]["equipe"]
    code, r = regler_seuil(70)
    verifier("seuil : réglé pour ce projet seul, sans toucher l'équipe",
             code == 200 and r.get("seuil_reinitialisation") == 70 and r["equipe"] == equipe_avant
             and lire("beta")[1].get("seuil_reinitialisation") is None, f"{code} {r}")
    tenu = open(fichier, encoding="utf-8").read()
    for mauvais in (0, 101, -5, 50.5, "70", True, [70]):
        code, r = regler_seuil(mauvais)
        verifier(f"seuil refusé : {mauvais!r} (400, rien ne change)",
                 code == 400 and "seuil" in r.get("erreur", "") and open(fichier, encoding="utf-8").read() == tenu, f"{code} {r}")
    verifier("seuil : un projet inconnu est un 404", regler_seuil(70, "absent")[0] == 404)
    code, r = regler_seuil(None)
    verifier("seuil : vide, il se retire", code == 200 and r.get("seuil_reinitialisation") is None, f"{code} {r}")

    # --- Les réglages de l'orchestrateur (O4a ; US-117) ---
    def regler_orchestrateur(projet="alpha", **champs):
        return appel("POST", "/projets/configuration", {"projet": projet, **champs})

    def reglages(projet="alpha"):
        r = lire(projet)[1]
        return r.get("niveau"), r.get("priorite"), r.get("carnets_actifs_max", "absent")

    verifier("orchestrateur : non suivi, priorité 0, sans limite, par défaut", reglages() == ("non_suivi", 0, None), str(reglages()))
    equipe_avant = lire()[1]["equipe"]
    code, r = regler_orchestrateur(niveau="observateur", priorite=7, carnets_actifs_max=2)
    verifier("orchestrateur : les trois réglages s'enregistrent ensemble, pour ce projet seul, sans toucher l'équipe",
             code == 200 and reglages() == ("observateur", 7, 2) and r["equipe"] == equipe_avant
             and reglages("beta") == ("non_suivi", 0, None), f"{code} {r}")
    code, _ = regler_orchestrateur(priorite=3)
    verifier("orchestrateur : un seul champ envoyé ne change que lui", code == 200 and reglages() == ("observateur", 3, 2), str(reglages()))
    regler_seuil(60)
    verifier("orchestrateur : le seuil se règle à côté, sans rien effacer",
             reglages() == ("observateur", 3, 2) and lire()[1]["seuil_reinitialisation"] == 60, str(reglages()))
    regler_seuil(None)
    tenu = open(fichier, encoding="utf-8").read()
    for champ, mauvais in (("niveau", "autonome"), ("niveau", "x"), ("niveau", ["observateur"]), ("niveau", 1),
                           ("priorite", -1), ("priorite", 10), ("priorite", "3"), ("priorite", True), ("priorite", 1.5),
                           ("carnets_actifs_max", 0), ("carnets_actifs_max", 100), ("carnets_actifs_max", "2"), ("carnets_actifs_max", True)):
        code, r = regler_orchestrateur(**{champ: mauvais})
        verifier(f"orchestrateur, refus : {champ} = {mauvais!r} (400, rien ne change)",
                 code == 400 and r.get("erreur") and open(fichier, encoding="utf-8").read() == tenu, f"{code} {r}")
    verifier("orchestrateur : un niveau pas encore livré se dit tel",
             "pas encore" in regler_orchestrateur(niveau="autonome")[1].get("erreur", ""), str(regler_orchestrateur(niveau="autonome")))
    code, _ = regler_orchestrateur(priorite=9, carnets_actifs_max=0)
    verifier("orchestrateur : un seul mauvais champ refuse tout l'envoi",
             code == 400 and open(fichier, encoding="utf-8").read() == tenu, str(code))
    verifier("orchestrateur : un projet inconnu est un 404", regler_orchestrateur("absent", niveau="observateur")[0] == 404)
    regler_orchestrateur(niveau="prudent")
    verifier("orchestrateur : « prudent » se règle depuis O6", reglages()[0] == "prudent", str(reglages()))
    regler_orchestrateur(niveau="observateur")
    a_la_main = json.loads(tenu)
    a_la_main["projets"]["alpha"].update(niveau="autonome", priorite="haute", carnets_actifs_max=-4)
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(a_la_main, f)
    verifier("orchestrateur : des valeurs fausses écrites à la main valent le défaut, jamais un suivi",
             reglages() == ("non_suivi", 0, None), str(reglages()))
    with open(fichier, "w", encoding="utf-8") as f:
        f.write(tenu)
    code, _ = regler_orchestrateur(niveau=None, priorite=None, carnets_actifs_max=None)
    verifier("orchestrateur : vides, ils reviennent au défaut", code == 200 and reglages() == ("non_suivi", 0, None), str(reglages()))

    # --- L'interrupteur de l'orchestration (O4a ; US-123) ---
    interrupteur = os.path.join(donnees, "orchestration.json")
    code, r = appel("GET", "/orchestration")
    verifier("interrupteur : allumé par défaut, sans fichier", code == 200 and r == {"active": True, "erreur": ""}
             and not os.path.exists(interrupteur), f"{code} {r}")
    verifier("interrupteur : la page du projet le sait", lire()[1].get("orchestration_active") is True)
    tenu = open(fichier, encoding="utf-8").read()
    code, r = appel("POST", "/orchestration", {"active": False})
    verifier("interrupteur : éteint, dit partout, les configurations intactes",
             code == 200 and r.get("active") is False and appel("GET", "/orchestration")[1].get("active") is False
             and lire()[1].get("orchestration_active") is False and open(fichier, encoding="utf-8").read() == tenu, f"{code} {r}")
    for mauvais in ({}, {"active": "non"}, {"active": 0}, {"active": None}):
        code, r = appel("POST", "/orchestration", mauvais)
        verifier(f"interrupteur, refus : {mauvais} (400, il reste éteint)",
                 code == 400 and r.get("erreur") and appel("GET", "/orchestration")[1].get("active") is False, f"{code} {r}")
    for casse in ("{ cassé", "[]", '{"active": "oui"}'):
        with open(interrupteur, "w", encoding="utf-8") as f:
            f.write(casse)
        code, r = appel("GET", "/orchestration")
        verifier(f"interrupteur illisible ({casse}) : tenu pour éteint, et dit",
                 code == 200 and r.get("active") is False and "illisible" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", "/orchestration", {"active": True})
    verifier("interrupteur : le rallumer répare le fichier", code == 200 and r == {"active": True, "erreur": ""}, f"{code} {r}")
    appel("POST", "/orchestration", {"active": False})
    arreter()
    srv = demarrer()
    verifier("interrupteur : éteint, il le reste au redémarrage", appel("GET", "/orchestration")[1].get("active") is False)
    appel("POST", "/orchestration", {"active": True})

    # --- Refus : rien ne change ---
    tenu = open(fichier, encoding="utf-8").read()
    for libelle, attendu, corps in (
            ("une version d'un autre agent", 400, {"projet": "alpha", "agent": "batisseur", "version": vv["id"]}),
            ("une version de sous-agent", 400, {"projet": "alpha", "agent": "batisseur", "version": vs["id"]}),
            ("une version inconnue", 400, {"projet": "alpha", "agent": "batisseur", "version": "inconnue"}),
            ("une version qui n'est pas un texte", 400, {"projet": "alpha", "agent": "batisseur", "version": None}),
            ("un agent absent", 400, {"projet": "alpha", "version": vc["id"]}),
            ("un agent que le coffre ne déclare pas", 400, {"projet": "alpha", "agent": "parti", "version": vc["id"]}),
            ("un projet inconnu", 404, {"projet": "absent", "agent": "batisseur", "version": vc["id"]}),
            ("un registre, qui n'est pas un projet", 404, {"projet": "skills-personnels", "agent": "batisseur", "version": vc["id"]}),
            ("un chemin au lieu d'un nom", 404, {"projet": "../alpha", "agent": "batisseur", "version": vc["id"]}),
            ("un projet qui n'est pas un texte", 404, {"projet": ["alpha"], "agent": "batisseur", "version": vc["id"]})):
        code, r = appel("POST", "/projets/configuration", corps)
        verifier(f"refus : {libelle} ({attendu}, rien ne change)",
                 code == attendu and r.get("erreur") and open(fichier, encoding="utf-8").read() == tenu, f"{code} {r}")
    verifier("lire un projet inconnu : 404 qui le dit", lire("absent")[0] == 404 and "absent" in lire("absent")[1]["erreur"])

    # --- Deux appareils en même temps ---
    # La lecture traîne : sans le verrou, chacun écrirait sur ce qu'il a lu
    # avant l'autre, et l'un des deux réglages se perdrait à coup sûr.
    from obsia_ui import configuration_projets
    lire_vite = configuration_projets.Registre._lire

    def lire_lentement(self):
        lu = lire_vite(self)
        time.sleep(0.2)
        return lu

    vues = []
    configuration_projets.Registre._lire = lire_lentement
    try:
        fils = [threading.Thread(target=lambda a=a, v=v: vues.append(regler(a, v, "beta")[0]))
                for a, v in (("batisseur", vc["id"]), ("visionnaire", vv["id"]))]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
    finally:
        configuration_projets.Registre._lire = lire_vite
    verifier("deux appareils règlent deux agents en même temps : les deux réglages restent",
             vues == [200, 200] and ligne("batisseur", "beta")["version"] == vc["id"]
             and ligne("visionnaire", "beta")["version"] == vv["id"], str(vues))

    # --- Redémarrage ---
    arreter()
    srv = demarrer()
    verifier("la configuration survit au redémarrage", ligne("batisseur")["version"] == vc["id"])

    # --- La version réglée disparaît ---
    appel("POST", f"/versions/{vc['id']}/suppression", {})
    m = ligne("batisseur")
    verifier("une version supprimée après réglage : dite indisponible, avec la version qui la remplace",
             m["etat"] == "indisponible" and m["version"] == vc["id"] and "supprimée" in m["raison"]
             and m["effective"]["id"] == vb["id"], str(m))
    code, s = ouvrir(CARNET)
    verifier("… le carnet s'ouvre quand même, sur la version de départ, et la réponse dit pourquoi",
             code == 201 and s["version_id"] == vb["id"] and s["origine_version"]["source"] == "defaut"
             and "supprimée" in s["origine_version"]["raison"], f"{code} {s.get('origine_version')}")
    code, _ = regler("batisseur", "")
    verifier("retirer un agent de l'équipe (version vide)", code == 200 and ligne("batisseur")["etat"] == "hors_equipe", str(code))

    # --- Un agent parti du coffre reste visible, pour être retiré ---
    os.rename(os.path.join(coffre, "OBSIA", "IA", "agents", "visionnaire.md"), os.path.join(donnees, "visionnaire.md"))
    m = ligne("visionnaire")
    verifier("un agent réglé puis parti du coffre : indisponible, sans version de remplacement",
             m.get("etat") == "indisponible" and m.get("effective") is None and "déclaré" in m.get("raison", ""), str(m))
    code, _ = regler("visionnaire", "")
    verifier("… et se retire", code == 200 and ligne("visionnaire") == {}, str(code))
    os.rename(os.path.join(donnees, "visionnaire.md"), os.path.join(coffre, "OBSIA", "IA", "agents", "visionnaire.md"))

    # --- Projet renommé ---
    regler("batisseur", vb["id"], "en attente")
    os.rename(os.path.join(coffre, "PROJETS", "en attente"), os.path.join(coffre, "PROJETS", "renomme"))
    verifier("un projet renommé : l'ancien nom est un 404, le nouveau part sans équipe",
             lire("en attente")[0] == 404 and ligne("batisseur", "renomme")["etat"] == "hors_equipe")
    os.rename(os.path.join(coffre, "PROJETS", "renomme"), os.path.join(coffre, "PROJETS", "en attente"))

    # --- Fichier abîmé ---
    regler("batisseur", vb["id"])
    with open(fichier, encoding="utf-8") as f:
        contenu = json.load(f)
    contenu["projets"]["alpha"]["equipe"]["visionnaire"] = 3
    contenu["projets"]["alpha"]["priorite"] = 2
    contenu["projets"]["beta"] = "abîmé"
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(contenu, f)
    verifier("une entrée incohérente écrite à la main est ignorée, les autres restent",
             ligne("batisseur")["version"] == vb["id"] and ligne("visionnaire")["etat"] == "hors_equipe"
             and ligne("batisseur", "beta")["etat"] == "hors_equipe")
    regler("visionnaire", vv["id"])
    with open(fichier, encoding="utf-8") as f:
        verifier("un champ d'une tranche à venir survit à un réglage", json.load(f)["projets"]["alpha"].get("priorite") == 2)

    for libelle, texte in (("qui n'est pas du JSON", "{"), ("sans la forme attendue", "[]")):
        arreter()
        with open(fichier, "w", encoding="utf-8") as f:
            f.write(texte)
        srv = demarrer()
        code, r = lire()
        verifier(f"fichier {libelle} : le service démarre, la configuration dit qu'elle est illisible",
                 code == 500 and "configuration-projets.json" in r.get("erreur", ""), f"{code} {r}")
        verifier("… un réglage est refusé et le fichier reste tel quel",
                 regler("batisseur", vb["id"])[0] == 500 and open(fichier, encoding="utf-8").read() == texte)
        code, s = ouvrir(CARNET)
        verifier("… un carnet s'ouvre quand même sur la version de départ, et la réponse le dit",
                 code == 201 and s["version_id"] == vb["id"] and "illisible" in s["origine_version"]["raison"],
                 f"{code} {s.get('origine_version')}")

    verifier("rien n'est écrit dans le coffre", photo_du_coffre() == avant_coffre)
finally:
    arreter()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
