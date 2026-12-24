#!/usr/bin/env python3
"""2026-11-14 — les niveaux de sous-agent remplacent la case « peut écrire ».

Décisions de l'utilisateur (carnet 2026-11-14, tranche 3) :

  - prudent       = lecture seule ;
  - confiance     = écriture de fichiers, chaque écriture validée sur la carte ;
  - autonome      = écriture + terminal, chaque commande validée sur la carte ;
  - dangereux     = écriture + terminal sans validation, sur confirmation
                   écrite (« dangereux », comme les sessions — niveaux.py).

Et : claude devient lançable (mesuré : il demande avant d'écrire, de
commander et de lire hors dossier, et respecte les refus) ; vibe ne l'est pas
encore (mode « ask » à imposer + bac à sable, tranche suivante) ; les versions
existantes migrent **à la lecture** : `ecrire: false` → prudent, `ecrire:
true` et niveau prudent → confiance, sinon le niveau seul.

Usage : python3 tests/test_niveaux_sous_agent.py
"""

import io
import json
import os
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import niveaux, sous_agents, versions  # noqa: E402
from obsia_ui.gestionnaire.agents import juge_la_demande  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


class ConfigBidon:
    def __init__(self, coffre):
        self.chemin_coffre = coffre
        self.dossier_worktrees = os.path.join(os.path.dirname(coffre), "worktrees")
        self.dossier_donnees = os.path.join(coffre, "donnees")


def registre(dossier, versions_initiales=None, defaut=""):
    os.makedirs(dossier, exist_ok=True)
    if versions_initiales is not None:
        with open(os.path.join(dossier, versions.FICHIER), "w", encoding="utf-8") as f:
            json.dump({"versions": versions_initiales, "defaut": defaut}, f, ensure_ascii=False)
    return versions.Registre(dossier)


def demande_de(genre, chemin=None, commande=None):
    """Une demande de permission ACP, la forme relevée sur claude (mesure
    2026-11-14 : `kind`, `locations[].path`, `rawInput`)."""
    raw = {}
    if chemin:
        raw["file_path"] = chemin
    if commande:
        raw["command"] = commande
    return {"toolCall": {"toolCallId": "t1", "kind": genre, "title": "t",
                         "rawInput": raw, "locations": ([{"path": chemin}] if chemin else [])}}


def main():
    racine = tempfile.mkdtemp(prefix="obsia-niveaux-sa-")
    coffre = os.path.join(racine, "coffre")
    en_vrac = os.path.join(coffre, "EN-VRAC")
    for d in (en_vrac, os.path.join(coffre, "OBSIA", "IA", "agents")):
        os.makedirs(d, exist_ok=True)
    config = ConfigBidon(coffre)

    # ------------------------------------------------ 1. niveaux des versions
    verifier("dangereux est un niveau de version",
             "dangereux" in versions.NIVEAUX_DE_VERSION)
    reg = registre(os.path.join(racine, "d1"))
    v = reg.creer("sous-ac", "assistant", "acp:claude", "",
                  niveau="confiance", catalogue="sous-agent")
    verifier("créer ne connaît plus « ecrire »",
             "ecrire" not in v and v.get("niveau") == "confiance")

    # Dangereux ne se pose pas sans son mot écrit (aligné sur les sessions).
    try:
        reg.creer("danger", "assistant", "acp:claude", "",
                  niveau="dangereux", catalogue="sous-agent")
        verifier("dangereux sans confirmation refusé", False)
    except versions.VersionInvalide as exc:
        verifier("dangereux sans confirmation refusé", "dangereux" in str(exc), str(exc))
    d = reg.creer("danger", "assistant", "acp:claude", "", niveau="dangereux",
                  catalogue="sous-agent", confirmation=niveaux.CONFIRMATION_DANGEREUX)
    verifier("dangereux confirmé accepté", d.get("niveau") == "dangereux")
    # Tranche D, conservée : le Dangereux confirmé se relit dangereux (c'est la
    # marque de confirmation qui le dit), et l'API ne publie pas la marque.
    relues = {v["nom"]: v for v in reg.lister()}
    verifier("un dangereux confirmé se relit dangereux",
             relues["danger"].get("niveau") == "dangereux" and "confirmation" not in relues["danger"],
             f"{relues['danger']}")
    a_la_main = os.path.join(racine, "d3")
    reg3 = registre(a_la_main, [
        {"id": "m1", "nom": "à la main", "agent": "assistant", "outil": "acp:opencode",
         "niveau": "dangereux", "catalogue": "sous-agent"}])
    m = reg3.lister()[0]
    verifier("un « dangereux » écrit à la main dans le fichier se relit prudent",
             m.get("niveau") == "prudent", f"{m}")

    # Relecture des constats de la revue de la PR #203 : la marque de
    # confirmation doit tenir à travers **tous** les gestes qui réécrivent le
    # fichier — un renommage ou un MCP coché ne doit pas faire retomber un
    # Dangereux confirmé en prudent. Une seule voie l'écrit : `_ecrire`.
    gestes = [
        ("renommer", lambda: reg.renommer(d["id"], "menace")),
        ("regler_mcp", lambda: reg.regler_mcp(d["id"], ["un-mcp"])),
        ("noter_disparus", lambda: reg.noter_disparus(d["id"], {"un-mcp": "plus là"})),
        ("regler_effort", lambda: reg.regler_effort(d["id"], "eleve")),
        ("fixer_defaut", lambda: reg.fixer_defaut(d["id"])),
    ]
    for nom_geste, geste in gestes:
        geste()
        relue = reg.obtenir(d["id"])
        verifier(f"un dangereux confirmé reste dangereux après {nom_geste}",
                 relue is not None and relue.get("niveau") == "dangereux"
                 and "confirmation" not in relue,
                 f"{relue}")
        # Le fichier lui-même porte encore la marque : c'est elle qui
        # distingue le Dangereux posé par l'API d'un « dangereux » édité.
        with open(os.path.join(racine, "d1", "versions.json"), encoding="utf-8") as f:
            brutes = {v["id"]: v for v in json.load(f)["versions"]}
        verifier(f"la marque de confirmation tient dans le fichier après {nom_geste}",
                 brutes[d["id"]].get("niveau") == "dangereux"
                 and brutes[d["id"]].get("confirmation") == niveaux.CONFIRMATION_DANGEREUX,
                 f"{brutes[d['id']]}")

    # ------------------------------------------- 2. migration à la lecture
    migre = [
        {"id": "a1", "nom": "ancien faux", "agent": "assistant", "outil": "acp:opencode",
         "ecrire": False, "catalogue": "sous-agent"},                                  # → prudent
        {"id": "a2", "nom": "ancien vrai", "agent": "assistant", "outil": "acp:opencode",
         "ecrire": True, "niveau": "prudent", "catalogue": "sous-agent"},             # → confiance
        {"id": "a3", "nom": "ancien autonome", "agent": "assistant", "outil": "acp:opencode",
         "ecrire": True, "niveau": "autonome", "catalogue": "sous-agent"},           # → autonome
        {"id": "a4", "nom": "version agent", "agent": "assistant", "outil": "acp:opencode",
         "ecrire": True, "catalogue": "agent"},                                       # → prudent
    ]
    dossier_migre = os.path.join(racine, "d2")
    reg2 = registre(dossier_migre, migre)
    lues = {v["id"]: v for v in reg2.lister()}
    verifier("ecrire:false → prudent", lues["a1"]["niveau"] == "prudent")
    verifier("ecrire:true + prudent → confiance", lues["a2"]["niveau"] == "confiance")
    verifier("ecrire:true + autonome → autonome", lues["a3"]["niveau"] == "autonome")
    verifier("version d'agent non concernée : prudent", lues["a4"]["niveau"] == "prudent")
    verifier("le champ ecrire disparaît à la lecture",
             all("ecrire" not in v for v in lues.values()))
    # Le fichier n'est pas réécrit à la main : il garde ses données, et une
    # relecture redonne la même chose.
    avec = json.load(open(os.path.join(dossier_migre, versions.FICHIER), encoding="utf-8"))
    verifier("le fichier garde ses données (migration à la lecture seulement)",
             avec["versions"][1].get("ecrire") is True)

    # -------------------------------------------------- 3. lançable par outil
    verifier("opencode lançable",
             sous_agents.lancable({"outil": "acp:opencode"})[0] is True)
    ok, raison = sous_agents.lancable({"outil": "acp:claude"})
    verifier("claude lançable", ok is True)
    ok, raison = sous_agents.lancable({"outil": "acp:vibe"})
    # Bac à sable (2026-11-15) : vibe devient lançable — « ask » posé et
    # vérifié à l'ouverture (le faux pont qui n'annonce pas ses modes ne
    # part pas), sa demande recoupée avec la notification tool_call.
    verifier("vibe lançable dans le bac (ask vérifié à l'ouverture)", ok is True, raison)
    ok, raison = sous_agents.lancable({"outil": "acp:brume"})
    verifier("pont inconnu non lançable", ok is False)
    # 2026-11-25 : un modèle direct est lançable (lecture seule structurelle :
    # chaque appel d'outil passe par le juge) — test_sous_agent_direct.py.

    # ------------------------------------------------ 4. le juge, par niveau
    # O2 : la seule zone d'écriture d'un sous-agent est un worktree de son agent.
    zone = os.path.join(config.dossier_worktrees, "assistant-essai", "note.md")
    os.makedirs(os.path.dirname(zone))
    note = os.path.join(coffre, "EN-VRAC", "note.md")
    hors = os.path.join(racine, "hors-coffre.txt")
    verifier("prudent refuse une écriture en zone",
             juge_la_demande(config, "assistant", "prudent", demande_de("edit", zone))[0] is False)
    verifier("confiance accorde une écriture en zone",
             juge_la_demande(config, "assistant", "confiance", demande_de("edit", zone))[0] is True)
    verifier("confiance refuse une commande",
             juge_la_demande(config, "assistant", "confiance",
                             demande_de("execute", commande="touch x"))[0] is False)
    verifier("autonome accorde une commande",
             juge_la_demande(config, "assistant", "autonome",
                             demande_de("execute", commande="touch x"))[0] is True)
    verifier("dangereux accorde une lecture hors coffre",
             juge_la_demande(config, "assistant", "dangereux", demande_de("read", hors))[0] is True)
    verifier("dangereux refuse quand même les zones interdites à cette voie",
             juge_la_demande(config, "assistant", "dangereux",
                             demande_de("edit", os.path.join(coffre, "PROJETS", "x.md")))[0] is False)
    verifier("chaque niveau garde la lecture du coffre",
             all(juge_la_demande(config, "assistant", n, demande_de("read", note))[0]
                 for n in niveaux.NIVEAUX))

    # ---------------------------------------------- 5. barrières opencode
    env0 = {"OPENCODE_CONFIG_CONTENT": "{}"}
    def perm(env):
        return json.loads(env.get("OPENCODE_CONFIG_CONTENT") or "{}").get("permission", {})
    verifier("barrière prudent : tout deny",
             perm(sous_agents.barriere_opencode_depuis_niveau(env0, "prudent"))
             == {"write": "deny", "edit": "deny", "patch": "deny", "shell": "deny",
                 "execute": "deny",
                 # décision 2026-11-16 : la recherche web, bloquée à tous les
                 # niveaux, paraît aussi dans le deny de prudent
                 "webfetch": "deny", "websearch": "deny"})
    verifier("barrière confiance : écriture ask, shell deny",
             perm(sous_agents.barriere_opencode_depuis_niveau(env0, "confiance")).get("shell") == "deny"
             and perm(sous_agents.barriere_opencode_depuis_niveau(env0, "confiance")).get("write") == "ask")
    verifier("barrière autonome : shell ask",
             perm(sous_agents.barriere_opencode_depuis_niveau(env0, "autonome")).get("shell") == "ask")
    # Constat de la revue : en `allow`, opencode n'envoie **aucune** demande —
    # le juge (zones, secrets, dossier de données) ne tournait pas. L'écriture
    # reste en `ask` : c'est le juge qui l'accorde sans carte (2026-11-15).
    verifier("barrière autonome : l'écriture reste ask (jugée sans carte)",
             all(perm(sous_agents.barriere_opencode_depuis_niveau(env0, "autonome")).get(k) == "ask"
                 for k in ("write", "edit", "patch")))
    # O2 : en `allow`, opencode ne demande rien et le juge ne pourrait pas
    # refuser le coffre.
    verifier("barrière dangereux : l'écriture reste ask (jugée, sans carte)",
             all(perm(sous_agents.barriere_opencode_depuis_niveau(env0, "dangereux")).get(k) == "ask"
                 for k in ("write", "edit", "patch")))
    verifier("barrière dangereux : shell allow",
             perm(sous_agents.barriere_opencode_depuis_niveau(env0, "dangereux")).get("shell") == "allow")
    verifier("le terminal n'est jamais accordé en prudent ni confiance",
             sous_agents.GENRES_DE_COMMANDE == ("execute",)
             and "execute" not in sous_agents.GENRES_DE_LECTURE
             and "execute" not in sous_agents.GENRES_D_ECRITURE)
    # Décision du 2026-11-16 (option A) : la recherche web d'opencode est
    # bloquée pour les sous-agents — `webfetch` et `websearch` (les deux
    # catégories que la version installée connaît, v2.0.32 : deux chaînes
    # du binaire) à `deny` à **tous** les niveaux, dangereux compris : le
    # niveau ouvre l'écriture et le terminal, pas Internet.
    for niveau_fermier in ("prudent", "confiance", "autonome", "dangereux"):
        for cle_web in ("webfetch", "websearch"):
            verifier(f"barrière {niveau_fermier} : {cle_web} deny "
                     f"(recherche web désactivée)",
                     perm(sous_agents.barriere_opencode_depuis_niveau(
                         env0, niveau_fermier)).get(cle_web) == "deny")

    # --------------------------------------------------- 6. consignes par niveau
    for n, attendu in (("prudent", "lecture"), ("confiance", "écrire"),
                       ("autonome", "terminal"), ("dangereux", "sans validation")):
        _, instruction = sous_agents.consigne("F", "appelant", "tâche", [], coffre, n)
        verifier(f"consigne {n} dit {attendu}", attendu in instruction, instruction[:120])
    # Décision 2026-11-15 : en autonome l'écriture est **libre**, seule la
    # commande se valide — la consigne doit le dire, et ne plus annoncer
    # « chaque écriture validée ».
    _, instruction_autonome = sous_agents.consigne("F", "appelant", "tâche", [], coffre, "autonome")
    verifier("la consigne autonome dit l'écriture libre",
             "librement" in instruction_autonome and "validée par la personne" in instruction_autonome,
             instruction_autonome[:200])
    verifier("la consigne autonome ne promet plus chaque écriture validée",
             "chaque écriture et chaque commande" not in instruction_autonome,
             instruction_autonome[:200])

    # ------------------------------ 7. carte : plus de « ecrire », le niveau dit
    pupitre = sous_agents.Pupitre()
    carte = {"versions": [{"id": "v1", "nom": "s", "niveau": "confiance"}]}
    poser = []
    pupitre.proposer("s1", lambda c: poser.append(c), {**carte, "tache": "t"}, lambda *a, **k: None)
    # La carte posée porte l'identifiant de la demande qu'elle décide.
    id_carte = next(c["id"] for c in poser if c.get("id"))
    pupitre.decider("s1", id_carte, "valider", "v1")
    time.sleep(0.5)
    # La carte publiée après décision porte le niveau, jamais « ecrire ».
    publiees = [c for c in poser if c.get("statut")]
    verifier("la carte porte le niveau de la version choisie",
             publiees and publiees[-1].get("niveau") == "confiance",
             json.dumps(publiees[-1] if publiees else {}, ensure_ascii=False)[:200])
    verifier("la carte ne connaît plus « ecrire »",
             all("ecrire" not in c for c in publiees))
    pupitre.arreter_session("s1")

    # ------------------------------------ 8. une commande validée sur la carte
    pupitre2 = sous_agents.Pupitre()
    demande2 = pupitre2.ouvrir("s2")
    for champ in ("decidee", "place", "arret"):
        demande2[champ] = threading.Event()
    demande2["pos"] = threading.Event()

    def trancher(accorde):
        def fil():
            time.sleep(0.15)
            for e in demande2["ecritures"]:
                if e.get("id") == "cmd-1":
                    e["accorde"] = accorde
                    e["etat"] = "accordee" if accorde else "refusee"
                    e["reponse"].set()
        threading.Thread(target=fil, daemon=True).start()

    vues = []
    trancher(True)
    accorde = pupitre2.demander_commande(
        demande2, demande_de("execute", commande="touch ok.txt"),
        racine=racine, agent="assistant", delai=5,
        publier=lambda d: vues.append(d))
    verifier("commande accordée sur la carte", accorde is True)
    verifier("la carte affiche la commande comme écrite",
             demande2["ecritures"][0]["chemin"] == "touch ok.txt")
    verifier("une commande n'est jamais « constatée » comme un fichier",
             pupitre2.constater_ecritures(demande2) is False
             and demande2["ecritures"][0]["etat"] == "accordee")
    trancher(False)
    refuse = pupitre2.demander_commande(demande2, demande_de("execute", commande="rm -rf /"),
        racine=racine, agent="assistant", delai=5, publier=lambda d: None)
    verifier("commande refusée sur la carte", refuse is False)

    # ------------------------------------------------------------------ bilan
    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
    else:
        print("Toutes les vérifications passent.")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
