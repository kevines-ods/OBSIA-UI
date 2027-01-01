#!/usr/bin/env python3
"""P5 (US-129, critère 23) — la relecture d'une PR part sans carte, deux fois au plus.

L'agent déclare la PR (`relecture_pr`), l'interface vérifie : dépôt du coffre,
PR ouverte, version pas encore relue, deux départs au plus. Au moindre doute, la
carte ordinaire. Un faux GitHub local répond, et retient ce qu'on lui demande.

Usage : python3 tests/test_relecture_pr.py
"""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import configuration_projets, relectures_pr, sous_agents  # noqa: E402
from obsia_ui.gestionnaire.agents import AgentsMixin  # noqa: E402

ECHECS = []
DEPOT = "exemple/projet"
PR = f"{DEPOT}#12"
V1, V2, V3 = "a" * 40, "b" * 40, "c" * 40


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def fiche(coffre, nom, lecture_seule):
    dossier = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nschema: 1\nkind: agent\nname: {nom}\ndescription: Essai.\n"
                f"read_only: {'true' if lecture_seule else 'false'}\nskills: []\nmcp: []\n---\n\n# {nom}\n")


def version(identifiant, agent):
    return {"id": identifiant, "nom": identifiant, "agent": agent, "outil": "acp:opencode",
            "catalogue": "sous-agent", "niveau": "prudent", "mcp": []}


class FauxGitHub(http.server.BaseHTTPRequestHandler):
    reponse = None  # (code, corps) ; None : panne
    demandes = []  # (chemin, Authorization)

    def do_GET(self):
        FauxGitHub.demandes.append((self.path, self.headers.get("Authorization")))
        code, corps = FauxGitHub.reponse or (500, "")
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "/ailleurs")
        self.end_headers()
        self.wfile.write(corps.encode())

    def log_message(self, *a):
        pass


class Banc:
    """Un coffre jetable, le faux GitHub, et l'outil appelé comme par le pont."""

    def __init__(self, dossier, lecture_seule=True, reglee="relecteur"):
        self.coffre = os.path.join(dossier, "coffre")
        self.donnees = os.path.join(dossier, "donnees")
        FauxGitHub.reponse = None
        FauxGitHub.demandes.clear()
        code = os.path.join(self.coffre, "PROJETS", "essai", "code")
        os.makedirs(code)
        os.makedirs(self.donnees)
        subprocess.run(["git", "init", "-q", code], check=True)
        subprocess.run(["git", "-C", code, "remote", "add", "origin",
                        f"https://github.com/{DEPOT}.git"], check=True)
        fiche(self.coffre, "contradicteur", lecture_seule)
        fiche(self.coffre, "assistant", False)
        self.versions = [version("relecteur", "contradicteur"), version("aide", "assistant")]
        self.config = types.SimpleNamespace(chemin_coffre=self.coffre, dossier_donnees=self.donnees, github_jeton="")
        # Une relecture ne part seule qu'avec la version réglée dans le menu du projet.
        if reglee:
            configuration_projets.Registre(self.donnees).regler("essai", "contradicteur", reglee, "sous-agent")
        self.numero = 0
        self.liberes = []  # les tours rendus après un refus

    def pr(self, etat="open", sha=V1, brut=None, code=200):
        FauxGitHub.reponse = None if etat is None else (
            code, brut if brut is not None else json.dumps({"state": etat, "head": {"sha": sha}}))

    def proposer(self, reference=PR, nom="relecteur", niveau="autonome", clic=False, projet="essai", **plus):
        """Rend (texte, erreur, cartes posées, lancements)."""
        self.numero += 1
        poses, lances = [], []
        pupitre = sous_agents.Pupitre(self.donnees)
        magasin = types.SimpleNamespace(reserver_sous_agent=lambda t: True, liberer_sous_agent=self.liberes.append,
                                        poser_sous_agent=lambda s, t, c: poses.append(dict(c)))
        registre = types.SimpleNamespace(lister=lambda: self.versions,
                                         obtenir=lambda i: next((v for v in self.versions if v["id"] == i), None))

        def proposer(sid, poser, carte, lancer, **k):
            def espion(dossier, version_id, demande=None):
                lances.append(version_id)
                # Le vrai lanceur, jusqu'à ce qu'il cherche un pont : ce qui
                # s'y consigne doit l'être par lui.
                lancer(dossier, version_id, demande=None)
                raise RuntimeError("lancement simulé")
            return pupitre.proposer(sid, poser, carte, espion, **k)

        faux = types.SimpleNamespace(
            _reveiller_sur_sous_agent=lambda *a, **k: None,
            deps=types.SimpleNamespace(registre_versions=registre, magasin=magasin, config=self.config,
                                       pupitre=types.SimpleNamespace(proposer=proposer)))
        session = types.SimpleNamespace(id=f"s{self.numero}", agent="batisseur", niveau=niveau, carnet="",
                                        tours=[types.SimpleNamespace(termine=False, agent="batisseur")])
        session.projet = projet
        arguments = {"tache": "Relis la PR.", "version": nom, **plus}
        if reference is not None:
            arguments["relecture_pr"] = reference
        texte, erreur = AgentsMixin._appel_sous_agent(faux, session, arguments)
        if clic:
            pupitre.decider(session.id, poses[-1]["id"], "valider", nom)
        fin = time.monotonic() + (10 if clic or texte == sous_agents.ACCUSE_SANS_CARTE else 0.15)
        while time.monotonic() < fin and not (poses and poses[-1]["statut"] in sous_agents.STATUTS_FINAUX):
            time.sleep(0.01)
        pupitre.arreter_session(session.id)
        return texte, erreur, poses, lances


def sans_carte(r):
    texte, erreur, poses, lances = r
    return (not erreur and texte == sous_agents.ACCUSE_SANS_CARTE and lances == ["relecteur"]
            and all(c["statut"] != "proposee" for c in poses))


def une_carte(r):
    texte, erreur, poses, lances = r
    return not erreur and texte == sous_agents.ACCUSE and not lances and poses[0]["statut"] == "proposee"


def raison(r):
    return ((r[2][0] if r[2] else {}).get("relecture") or {}).get("raison", "")


def banc(**k):
    return Banc(tempfile.mkdtemp(dir=BASE), **k)


def main():
    # 1. Première version : départ visible, sans carte — sauf en Prudent.
    for niveau in ("prudent", "inconnu", ""):
        b = banc()
        b.pr()
        r = b.proposer(niveau=niveau)
        verifier(f"niveau {niveau!r} : tout se demande, une carte qui le dit, GitHub n'est pas interrogé",
                 une_carte(r) and "Prudent" in raison(r) and not FauxGitHub.demandes, str(r))
        verifier("… et rien n'est compté", sans_carte(b.proposer(niveau="autonome")))
    for niveau in ("confiance", "autonome"):
        b = banc()
        b.pr()
        r = b.proposer(niveau=niveau)
        verifier(f"{niveau} : la première relecture part sans carte", sans_carte(r), str(r))
        verifier(f"{niveau} : la carte publiée dit la PR et la version",
                 PR in raison(r) and V1[:7] in raison(r), raison(r))

    # 2. Même version : une carte. Version neuve : sans carte. Troisième : une carte.
    r = b.proposer()
    verifier("une version déjà relue pose une carte", une_carte(r), str(r))
    verifier("… et la carte dit pourquoi", "déjà" in raison(r), raison(r))
    b.pr(sha=V2)
    verifier("une version neuve part sans carte", sans_carte(b.proposer()))
    b.pr(sha=V3)
    r = b.proposer()
    verifier("la troisième relecture de la PR pose une carte", une_carte(r), str(r))
    verifier("… et la carte dit pourquoi", "deux" in raison(r), raison(r))
    r = b.proposer(reference="https://github.com/Exemple/Projet/pull/12")
    verifier("une autre écriture de la même PR ne remet pas le compte à zéro",
             une_carte(r) and "deux" in raison(r), str(r))
    verifier("une autre PR du dépôt a son propre compte", sans_carte(b.proposer(reference=f"{DEPOT}#13")))

    # Un `code/` à un autre compte (isolation) : git refuse d'y entrer, l'adresse se lit quand même.
    b = banc()
    b.pr()
    code = os.path.join(b.coffre, "PROJETS", "essai", "code")
    # Sans les réglages de la machine : elle peut déclarer tous les dépôts sûrs.
    autre_compte = {"GIT_TEST_ASSUME_DIFFERENT_OWNER": "1", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    avant = {n: os.environ.get(n) for n in autre_compte}
    os.environ.update(autre_compte)
    try:
        temoin = subprocess.run(["git", "-C", code, "status"], capture_output=True, text=True)
        verifier("témoin : git refuse ce dépôt", temoin.returncode == 128 and "safe.directory" in temoin.stderr, temoin.stderr)
        verifier("dépôt d'un autre compte : la relecture part toujours sans carte", sans_carte(r := b.proposer()), str(r))
    finally:
        for n, valeur in avant.items():
            os.environ.pop(n) if valeur is None else os.environ.update({n: valeur})
    config = os.path.join(code, ".git", "config")
    os.unlink(config)
    os.mkfifo(config)
    debut = time.monotonic()
    r = b.proposer(reference=f"{DEPOT}#13")
    verifier("un tube à la place du fichier : dépôt inconnu, donc une carte, sans attendre",
             une_carte(r) and "dépôt du coffre" in raison(r) and time.monotonic() - debut < 3, str(r))

    # 3. Au moindre doute, la carte.
    for nom, etat, sha, brut in (
            ("PR fermée ou fusionnée", "closed", V1, None),
            ("GitHub ne répond pas", None, V1, None), ("réponse illisible", "open", V1, "<html>"),
            ("réponse qui n'est pas un objet", "open", V1, "[]"),
            ("version absente", "open", "", None), ("version mal formée", "open", "x; rm", None)):
        b = banc()
        b.pr(etat, sha, brut)
        r = b.proposer()
        verifier(f"{nom} : une carte, avec sa raison", une_carte(r) and bool(raison(r)), str(r))
    for reference in ("12", "exemple/projet", "exemple/projet#0", "--repo/x#1", f"{PR} --web", f"{PR}\n--web", 12, ["x"]):
        b = banc()
        b.pr()
        r = b.proposer(reference=reference)
        verifier(f"référence {reference!r} : une carte, GitHub n'est pas interrogé",
                 une_carte(r) and bool(raison(r)) and not FauxGitHub.demandes, str(r))
    b = banc()
    b.pr()
    r = b.proposer(reference="ailleurs/projet#1")
    verifier("dépôt étranger au coffre : une carte, GitHub n'est pas interrogé",
             une_carte(r) and not FauxGitHub.demandes, str(r))
    verifier("un autre agent que le contradicteur : une carte, GitHub n'est pas interrogé",
             une_carte(b.proposer(nom="aide")) and not FauxGitHub.demandes)
    for vide in (None, "", {}):
        verifier(f"`relecture_pr` {vide!r} : une carte ordinaire, sans mention",
                 une_carte(r := b.proposer(reference=vide)) and "relecture" not in r[2][0], str(r))
    b.pr(code=302)
    verifier("une redirection n'est pas suivie : une carte",
             une_carte(b.proposer()) and len(FauxGitHub.demandes) == 1, str(FauxGitHub.demandes))
    b = banc()
    b.pr()
    b.proposer()
    b.config.github_jeton = "jeton-d-essai"
    b.proposer(reference=f"{DEPOT}#13")
    verifier("GitHub est interrogé sur cette PR, avec le jeton de l'interface s'il existe, sinon aucun",
             FauxGitHub.demandes == [(f"/repos/{DEPOT}/pulls/12", None),
                                     (f"/repos/{DEPOT}/pulls/13", "Bearer jeton-d-essai")], str(FauxGitHub.demandes))
    b = banc(lecture_seule=False)
    b.pr()
    verifier("un contradicteur qui peut écrire : une carte", une_carte(b.proposer()))
    b = banc()
    b.pr()
    with open(os.path.join(b.donnees, relectures_pr.FICHIER), "w", encoding="utf-8") as f:
        f.write("{abîmé")
    verifier("compte illisible : une carte", une_carte(b.proposer()))
    b.proposer(clic=True)
    with open(os.path.join(b.donnees, relectures_pr.FICHIER), encoding="utf-8") as f:
        verifier("… et le fichier abîmé n'est pas écrasé", f.read() == "{abîmé")

    # 4. Un départ validé à la main compte aussi ; une carte refusée, non.
    b = banc()
    b.pr(None)
    b.proposer()  # carte restée sans réponse
    r = b.proposer(clic=True)
    verifier("la carte validée part", r[3] == ["relecteur"], str(r))
    b.pr(sha=V1)
    verifier("après un départ à la main, il en reste un", sans_carte(b.proposer()))
    b.pr(sha=V2)
    verifier("… et un seul", une_carte(b.proposer()))
    b = banc()
    b.pr("closed", V1)
    b.proposer(clic=True)
    b.pr("open", V1)
    verifier("une version relue à la main est déjà relue", une_carte(b.proposer()))

    # 5. Deux demandes simultanées : un seul départ, et le compte survit.
    b = banc()
    b.pr()
    resultats, ensemble = [], threading.Barrier(6)

    def demander():
        ensemble.wait()
        resultats.append(relectures_pr.juger(b.config, "autonome", b.versions[0], PR, reglee=True).sans_carte)

    fils = [threading.Thread(target=demander) for _ in range(6)]
    [f.start() for f in fils]
    [f.join() for f in fils]
    verifier("six demandes simultanées : un seul départ sans carte", sorted(resultats) == [False] * 5 + [True],
             str(resultats))
    with open(os.path.join(b.donnees, relectures_pr.FICHIER), encoding="utf-8") as f:
        verifier("le compte est sur le disque", json.load(f)["relectures"] == {PR: [V1]})

    # 6. Un arrêt tombé avant le départ l'emporte, sans lever.
    pupitre, vues, partis = sous_agents.Pupitre(b.donnees), [], []
    ouvrir = pupitre.ouvrir

    def ouvrir_puis_couper(sid):
        demande = ouvrir(sid)
        pupitre.arreter_session(sid)
        return demande

    pupitre.ouvrir = ouvrir_puis_couper
    pupitre.proposer("s-arret", vues.append, {"version_id": "relecteur", "versions": b.versions},
                     lambda *a, **k: partis.append(a), sans_carte=True)
    fin = time.monotonic() + 5
    while time.monotonic() < fin and vues[-1]["statut"] != "arrete":
        time.sleep(0.01)
    verifier("un arrêt pendant le départ : rien ne part, la carte le dit",
             not partis and vues[-1]["statut"] == "arrete", str(vues))

    # 7. O3 : sans version, l'agent nommé arrive sur celle que le projet a réglée.
    def origine(r):
        return (r[2][0] if r[2] else {}).get("origine_version", "")

    def choisie(r):
        return (r[2][0] if r[2] else {}).get("version_id")

    b = banc(reglee=None)
    b.versions += [version("relecteur-2", "contradicteur"), version("x-mort", "assistant")]
    b.versions[-1]["outil"] = "acp:inconnu"
    reglages = configuration_projets.Registre(b.donnees)
    r = b.proposer(reference=None, nom=None, agent="contradicteur")
    verifier("agent sans version ni réglage : sa première version lançable, et la carte le dit",
             une_carte(r) and choisie(r) == "relecteur" and "par défaut" in origine(r), str(r))
    reglages.regler("essai", "contradicteur", "relecteur-2", "sous-agent")
    r = b.proposer(reference=None, nom=None, agent="contradicteur")
    verifier("agent sans version : la version réglée, et la carte le dit",
             une_carte(r) and choisie(r) == "relecteur-2" and "réglée" in origine(r) and "par défaut" not in origine(r), str(r))
    r = b.proposer(reference=None, agent="contradicteur")
    verifier("une version nommée l'emporte sur le réglage, sans mention", choisie(r) == "relecteur" and not origine(r), str(r))
    b.versions = [v for v in b.versions if v["id"] != "relecteur-2"]
    r = b.proposer(reference=None, nom=None, agent="contradicteur")
    verifier("version réglée puis supprimée : la version par défaut, et la carte dit pourquoi",
             choisie(r) == "relecteur" and "par défaut" in origine(r) and "supprimée" in origine(r), str(r))
    reglages.regler("essai", "assistant", "x-mort", "sous-agent")
    r = b.proposer(reference=None, nom=None, agent="assistant")
    verifier("version réglée devenue non lançable : la version par défaut, avec la raison",
             choisie(r) == "aide" and "non mesurée" in origine(r), str(r))
    r = b.proposer(reference=None, nom=None)
    verifier("ni version ni agent : la personne choisit, comme avant", une_carte(r) and choisie(r) == "" and not origine(r), str(r))
    r = b.proposer(reference=None, nom=None, agent="inconnu")
    verifier("un agent sans version lançable : une erreur qui dit quoi proposer, aucune carte",
             r[1] and not r[2] and "inconnu" in r[0] and "contradicteur" in r[0], str(r))
    verifier("… et le tour est libéré : une autre proposition reste possible", len(b.liberes) == 1, str(b.liberes))
    r = b.proposer(reference=None, nom=None, agent=["contradicteur"])
    verifier("un agent qui n'est pas un texte est ignoré", une_carte(r) and choisie(r) == "", str(r))
    with open(os.path.join(b.donnees, configuration_projets.FICHIER), "w", encoding="utf-8") as f:
        f.write("{abîmé")
    r = b.proposer(reference=None, nom=None, agent="contradicteur")
    verifier("configuration illisible : la version par défaut, et la carte le dit",
             choisie(r) == "relecteur" and "illisible" in origine(r), str(r))
    b = banc()
    r = b.proposer(reference=None, nom=None, agent="contradicteur", projet="")
    verifier("conversation sans projet : la version par défaut, sans parler d'un projet qui n'existe pas",
             choisie(r) == "relecteur" and "pas de projet" in origine(r) and "ce projet" not in origine(r), str(r))
    lire_les_versions = configuration_projets.Registre.versions
    configuration_projets.Registre.versions = lambda *a: 1 / 0
    try:
        b.proposer(reference=None, nom=None, agent="contradicteur")
        leve = False
    except ZeroDivisionError:
        leve = True
    finally:
        configuration_projets.Registre.versions = lire_les_versions
    verifier("une panne pendant le choix de la version libère le tour", leve and len(b.liberes) == 1, str((leve, b.liberes)))
    os.remove(os.path.join(b.coffre, "OBSIA", "IA", "agents", "assistant.md"))
    r = b.proposer(reference=None, nom=None, agent="assistant")
    verifier("un agent que le coffre ne déclare plus : aucune carte, comme sur la page du projet, et le tour est libéré",
             r[1] and not r[2] and "déclaré" in r[0] and len(b.liberes) == 2, str(r))
    b.versions = [dict(v, outil="acp:inconnu") for v in b.versions]
    with open(os.path.join(b.donnees, configuration_projets.FICHIER), "w", encoding="utf-8") as f:
        f.write("{abîmé")
    r = b.proposer(reference=None, nom=None, agent="contradicteur")
    verifier("aucune version lançable et configuration illisible : les deux se disent",
             r[1] and not r[2] and "aucune version lançable" in r[0] and "illisible" in r[0], str(r))
    b = banc()
    with open(os.path.join(b.coffre, "OBSIA", "IA", "agents", "abimee.md"), "w", encoding="utf-8") as f:
        f.write("sans frontmatter")
    r = b.proposer(reference=None, nom=None, agent="contradicteur")
    verifier("une fiche abîmée : le refus la nomme, sans prétendre que l'agent n'existe pas, et le tour est libéré",
             r[1] and not r[2] and "abimee" in r[0] and "déclaré" not in r[0] and len(b.liberes) == 1, str(r))
    b = banc()
    b.pr()
    verifier("la relecture d'une PR part aussi sans carte avec l'agent seul",
             sans_carte(b.proposer(nom=None, agent="contradicteur")))
    b = banc()
    b.pr()
    verifier("… mais pas pour un autre agent, ni en Prudent",
             une_carte(b.proposer(nom=None, agent="assistant"))
             and une_carte(b.proposer(nom=None, agent="contradicteur", niveau="prudent")))

    # 8. Décision du 2026-12-28 : une relecture part seule avec la version réglée
    # dans le menu, et elle seule ; tout autre appel demande.
    def part_avec(r, attendue):
        return r[0] == sous_agents.ACCUSE_SANS_CARTE and r[3] == [attendue] and all(c["statut"] != "proposee" for c in r[2])

    def deux_relecteurs(**k):
        b = banc(**k)
        b.versions.append(version("relecteur-2", "contradicteur"))
        b.pr()
        return b

    b = deux_relecteurs(reglee="relecteur-2")
    r = b.proposer(nom=None, agent="contradicteur")
    verifier("relecture par l'agent seul : elle part avec la version réglée", part_avec(r, "relecteur-2"), str(r))
    b = deux_relecteurs(reglee="relecteur-2")
    r = b.proposer(nom="relecteur")
    verifier("relecture qui nomme une autre version : c'est la version réglée qui part, et la carte le dit",
             part_avec(r, "relecteur-2") and choisie(r) == "relecteur-2" and "réglée" in origine(r), str(r))
    r = b.proposer(nom="relecteur")
    verifier("… et si elle doit demander, la carte arrive aussi sur la version réglée",
             une_carte(r) and choisie(r) == "relecteur-2" and "déjà" in raison(r), str(r))
    for nom, plus in (("version nommée", {"nom": "relecteur"}), ("agent seul", {"nom": None, "agent": "contradicteur"})):
        b = deux_relecteurs(reglee=None)
        r = b.proposer(**plus)
        verifier(f"rien de réglé, {nom} : une carte qui le dit, GitHub n'est pas interrogé",
                 une_carte(r) and choisie(r) == "relecteur" and "réglée" in raison(r) and not FauxGitHub.demandes, str(r))
        configuration_projets.Registre(b.donnees).regler("essai", "contradicteur", "relecteur", "sous-agent")
        verifier("… et rien n'est compté", sans_carte(b.proposer(**plus)))
    b = deux_relecteurs(reglee=None)
    r = b.proposer(nom="relecteur-2")
    verifier("rien de réglé : la carte garde la version nommée, pas celle par défaut",
             une_carte(r) and choisie(r) == "relecteur-2", str(r))
    b = deux_relecteurs(reglee="relecteur-2")
    b.versions[-1]["outil"] = "acp:inconnu"
    verifier("version réglée devenue non lançable : une carte, jamais un départ sur une autre", une_carte(r := b.proposer()), str(r))
    b = deux_relecteurs()
    verifier("conversation sans projet : une carte", une_carte(r := b.proposer(projet="")), str(r))
    with open(os.path.join(b.donnees, configuration_projets.FICHIER), "w", encoding="utf-8") as f:
        f.write("{abîmé")
    verifier("configuration illisible : une carte", une_carte(r := b.proposer()), str(r))
    b = deux_relecteurs()
    configuration_projets.Registre.versions = lambda *a: 1 / 0
    try:
        b.proposer()
        leve = False
    except ZeroDivisionError:
        leve = True
    finally:
        configuration_projets.Registre.versions = lire_les_versions
    verifier("une panne pendant la lecture du réglage : rien ne part, le tour est libéré", leve and len(b.liberes) == 1, str((leve, b.liberes)))
    for niveau in ("prudent", "confiance", "autonome"):
        b = deux_relecteurs()
        verifier(f"{niveau}, sans PR annoncée : une carte, même avec une version réglée",
                 une_carte(b.proposer(reference=None, niveau=niveau))
                 and une_carte(b.proposer(reference=None, nom=None, agent="contradicteur", niveau=niveau)))

    # 9. L'outil le dit à l'agent.
    schema = sous_agents.schema_avec_versions([{"nom": "relecteur", "agent": "contradicteur"}, {"nom": "r2", "agent": "contradicteur"}])
    verifier("le schéma porte `agent`, facultatif, borné aux agents lançables, chacun une fois",
             schema["properties"].get("agent", {}).get("enum") == ["contradicteur"] and "agent" not in schema["required"], str(schema["properties"].get("agent")))
    verifier("… et sans version lançable, aucune borne vide",
             "enum" not in sous_agents.schema_avec_versions([])["properties"]["agent"])
    schema = sous_agents.schema_avec_versions([{"nom": "relecteur"}])
    verifier("le schéma porte `relecture_pr`, facultatif",
             "relecture_pr" in schema["properties"] and "relecture_pr" not in schema["required"])

    print()
    print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}" if ECHECS else "Toutes les vérifications passent.")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="obsia-relecture-") as BASE:
        github = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxGitHub)
        threading.Thread(target=github.serve_forever, daemon=True).start()
        relectures_pr.API_GITHUB = f"http://127.0.0.1:{github.server_address[1]}"
        main()
        github.shutdown()
    sys.exit(1 if ECHECS else 0)
