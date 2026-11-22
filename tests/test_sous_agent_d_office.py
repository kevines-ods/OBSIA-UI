#!/usr/bin/env python3
"""Tranche S8 (2026-11-21) — un sous-agent en lecture seule part sans clic.

Décision de l'utilisateur (reformulation validée le 2026-11-21) : le critère
est le **niveau prudent de la version** proposée ; le lancement d'office n'a
lieu que si la **conversation** qui propose est en autonome ou dangereux. Sinon
la carte attend le clic, comme avant. Garde-fou : si la version a changé de
niveau entre la pose et le départ, rien ne part et la carte redevient à
trancher.

Usage : python3 tests/test_sous_agent_d_office.py
"""

import os
import sys
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import sous_agents  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def attendre(condition, delai=3.0):
    limite = time.monotonic() + delai
    while time.monotonic() < limite:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def version(niveau="prudent", lancable=True):
    return {"id": "v1", "nom": "relecteur", "niveau": niveau, "lancable": lancable}


def main():
    # ------------------------------------------- 1. qui part d'office (critères 1-4)
    part = sous_agents.part_d_office
    verifier("autonome + version prudente : d'office", part("autonome", version()) is True)
    verifier("dangereux + version prudente : d'office", part("dangereux", version()) is True)
    verifier("confiance + version prudente : clic", part("confiance", version()) is False)
    verifier("prudent + version prudente : clic", part("prudent", version()) is False)
    verifier("autonome + version confiance : clic", part("autonome", version("confiance")) is False)
    verifier("autonome + version autonome : clic", part("autonome", version("autonome")) is False)
    verifier("autonome + aucune version proposée : clic", part("autonome", None) is False)
    verifier("autonome + version non lançable : clic",
             part("autonome", version(lancable=False)) is False)
    verifier("niveau de session inconnu : clic", part("", version()) is False)

    # ------------------------------------------- 2. la carte d'office part seule
    pupitre = sous_agents.Pupitre()
    poses, lances = [], []

    def lancer(*a, **k):
        lances.append(a)
        raise RuntimeError("lancement simulé")

    carte = {"tache": "relire", "version_id": "v1", "versions": [version()], "d_office": True}
    texte = pupitre.proposer("s1", poses.append, carte, lancer,
                             relire_niveau=lambda vid: "prudent")
    verifier("aucune carte « proposee » à cliquer",
             not any(c.get("statut") == "proposee" for c in poses),
             str([c.get("statut") for c in poses]))
    verifier("le sous-agent est lancé sans décision", attendre(lambda: bool(lances)))
    verifier("la carte porte d_office", poses and all(c.get("d_office") for c in poses))
    verifier("l'accusé ne promet pas une validation qui n'aura pas lieu",
             "sans sa validation" not in texte and "d'office" in texte, texte)

    # ------------------------------------------- 3. sans d_office : le clic attendu
    pupitre2 = sous_agents.Pupitre()
    poses2, lances2 = [], []
    carte2 = {"tache": "relire", "version_id": "v1", "versions": [version()]}
    texte2 = pupitre2.proposer("s2", poses2.append, carte2, lambda *a, **k: lances2.append(a),
                               relire_niveau=lambda vid: "prudent")
    time.sleep(0.3)
    verifier("sans d_office, la carte attend le clic",
             poses2 and poses2[-1].get("statut") == "proposee" and not lances2)
    verifier("sans d_office, l'accusé reste celui d'avant", texte2 == sous_agents.ACCUSE)
    pupitre2.arreter_session("s2")

    # ------------------------------------------- 4. garde-fou : niveau changé (critère 5)
    pupitre3 = sous_agents.Pupitre()
    poses3, lances3 = [], []
    carte3 = {"tache": "relire", "version_id": "v1", "versions": [version()], "d_office": True}
    pupitre3.proposer("s3", poses3.append, carte3, lambda *a, **k: lances3.append(a),
                      relire_niveau=lambda vid: "confiance")
    verifier("version passée en confiance : la carte redevient à trancher",
             attendre(lambda: poses3 and poses3[-1].get("statut") == "proposee"),
             str([c.get("statut") for c in poses3]))
    verifier("… sans rien lancer", not lances3)
    derniere = poses3[-1] if poses3 else {}
    verifier("… et dit pourquoi",
             "niveau" in str(derniere.get("raison_d_office", "")), str(derniere)[:300])
    verifier("… sans se dire encore d'office", not derniere.get("d_office"))
    # Redevenue à trancher, elle se décide comme une carte ordinaire.
    id3 = derniere.get("id")
    try:
        pupitre3.decider("s3", id3, "refuser", "v1")
        refusee = attendre(lambda: poses3[-1].get("statut") == "refusee")
    except ValueError as exc:
        refusee = False
        print(f"    décider : {exc}")
    verifier("la carte redevenue à trancher se refuse au clic", refusee)

    # Version disparue ou relecture impossible : rien ne part d'office non plus.
    for nom, relire in (("niveau relu vide", lambda vid: ""),
                        ("relecture en échec", lambda vid: 1 / 0),
                        ("niveau relu inconnu", lambda vid: "costaud")):
        p, vues, partis = sous_agents.Pupitre(), [], []
        p.proposer("s5", vues.append, dict(carte3), lambda *a, **k: partis.append(a),
                   relire_niveau=relire)
        verifier(f"{nom} : la carte redevient à trancher",
                 attendre(lambda: vues and vues[-1].get("statut") == "proposee") and not partis,
                 str([c.get("statut") for c in vues]))
        p.arreter_session("s5")

    # ------------------------------------------- 5. Arrêter une carte partie d'office (critère 6)
    pupitre4 = sous_agents.Pupitre()
    poses4 = []
    # Une autre demande tient la place : la carte d'office attend dans la file.
    occupante = pupitre4.ouvrir("autre")
    pupitre4._courant = occupante
    carte4 = {"tache": "relire", "version_id": "v1", "versions": [version()], "d_office": True}
    pupitre4.proposer("s4", poses4.append, carte4, lambda *a, **k: None,
                      relire_niveau=lambda vid: "prudent")
    en_file = attendre(lambda: poses4 and poses4[-1].get("statut") == "en_file")
    verifier("la carte d'office attend sa place dans la file", en_file,
             str([c.get("statut") for c in poses4]))
    id4 = poses4[-1].get("id") if poses4 else ""
    pupitre4.arreter("s4", id4)
    verifier("« Arrêter » arrête la carte partie d'office",
             attendre(lambda: poses4[-1].get("statut") == "arrete"))
    verifier("… et ne laisse rien dans la file", occupante is pupitre4._courant
             and not pupitre4._file)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
    else:
        print("Toutes les vérifications passent.")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
