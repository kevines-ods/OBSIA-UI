#!/usr/bin/env python3
"""Retrait de S8 (2026-11-27) — aucun sous-agent ne part sans clic.

Décision de l'utilisateur : le lancement d'office d'une version prudente depuis
une conversation en autonome ou plus (S8, 2026-11-21) est retiré. Tout
sous-agent passe par la carte de choix et le clic de la personne, à **tous**
les niveaux de conversation — Autonome et Dangereux compris, même pour une
version Prudent —, pour qu'elle maîtrise le coût du fournisseur. Le niveau de
la version choisie borne toujours ses droits.

Compatibilité : une carte persistée avant le retrait, marquée `d_office`, ne
lance rien non plus.

Usage : python3 tests/test_sous_agent_d_office.py
"""

import os
import sys
import time
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import sous_agents  # noqa: E402
from obsia_ui.gestionnaire.agents import AgentsMixin  # noqa: E402

ECHECS = []
NIVEAUX = ("prudent", "confiance", "autonome", "dangereux")


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def version_enregistree(niveau="prudent"):
    # Une version du catalogue « sous-agent », lançable hors bac.
    return {"id": "v1", "nom": "relecteur", "agent": "assistant", "outil": "acp:opencode",
            "catalogue": "sous-agent", "niveau": niveau, "mcp": []}


def proposer_depuis(niveau_session, niveau_version="prudent"):
    """Appelle `proposer_sous_agent` comme le pont, depuis une conversation au
    niveau donné ; rend (accusé, poses, lancements, pupitre)."""
    poses, lances = [], []
    pupitre = sous_agents.Pupitre()
    v = version_enregistree(niveau_version)
    registre = types.SimpleNamespace(lister=lambda: [v], obtenir=lambda i: v if i == "v1" else None)
    magasin = types.SimpleNamespace(reserver_sous_agent=lambda tour: True,
                                   liberer_sous_agent=lambda tour: None,
                                   poser_sous_agent=lambda s, t, c: poses.append(dict(c)))
    faux = types.SimpleNamespace(
        _reveiller_sur_sous_agent=lambda *a, **k: None,
        deps=types.SimpleNamespace(registre_versions=registre, magasin=magasin, pupitre=pupitre,
                                   config=types.SimpleNamespace(chemin_coffre=RACINE)))
    session = types.SimpleNamespace(id=f"s-{niveau_session}", agent="assistant",
                                    niveau=niveau_session,
                                    tours=[types.SimpleNamespace(termine=False, agent="assistant")])
    pupitre_proposer = pupitre.proposer

    def proposer(sid, poser, carte, lancer, **k):
        def espion(*a, **kw):
            lances.append(a)
            raise RuntimeError("lancement simulé")
        return pupitre_proposer(sid, poser, carte, espion, **k)

    faux.deps.pupitre = types.SimpleNamespace(proposer=proposer)
    texte, erreur = AgentsMixin._appel_sous_agent(faux, session, {"tache": "Relis.", "version": "relecteur"})
    return texte, erreur, poses, lances, pupitre


def main():
    # ------------------------------------------- 1. aucun niveau ne lance sans clic
    for niveau in NIVEAUX:
        texte, erreur, poses, lances, pupitre = proposer_depuis(niveau)
        time.sleep(0.2)
        verifier(f"{niveau} : l'appel aboutit", erreur is False, texte)
        verifier(f"{niveau} : l'accusé est ACCUSE (validation attendue)",
                 texte == sous_agents.ACCUSE, texte)
        verifier(f"{niveau} : la carte attend le clic",
                 bool(poses) and poses[-1].get("statut") == "proposee",
                 str([c.get("statut") for c in poses]))
        verifier(f"{niveau} : rien n'est lancé", not lances)
        verifier(f"{niveau} : la carte ne porte aucune marque d'office",
                 all("d_office" not in c and "raison_d_office" not in c for c in poses))
        pupitre.arreter_session(f"s-{niveau}")

    # Une version de niveau plus haut ne part pas non plus.
    texte, _, poses, lances, pupitre = proposer_depuis("dangereux", "autonome")
    time.sleep(0.2)
    verifier("dangereux + version autonome : la carte attend le clic",
             texte == sous_agents.ACCUSE and poses and poses[-1].get("statut") == "proposee"
             and not lances)
    pupitre.arreter_session("s-dangereux")

    # ------------------------------------------- 2. le clic lance, au niveau de la version
    texte, _, poses, lances, pupitre = proposer_depuis("autonome")
    id_carte = poses[-1]["id"]
    pupitre.decider("s-autonome", id_carte, "valider", "v1")
    limite = time.monotonic() + 3
    while not lances and time.monotonic() < limite:
        time.sleep(0.02)
    verifier("après le clic « valider », le sous-agent part", bool(lances))
    verifier("… au niveau de la version choisie",
             any(c.get("niveau") == "prudent" for c in poses), str(poses[-1])[:200])

    # ------------------------------------------- 3. compatibilité : carte ancienne d_office
    for marque in ({"d_office": True}, {"d_office": True, "raison_d_office": "ancienne raison"}):
        pupitre, vues, partis = sous_agents.Pupitre(), [], []
        carte = {"tache": "relire", "version_id": "v1",
                 "versions": [{"id": "v1", "niveau": "prudent"}], **marque}
        texte = pupitre.proposer("s-ancienne", vues.append, carte,
                                 lambda *a, **k: partis.append(a))
        time.sleep(0.3)
        verifier(f"carte persistée {sorted(marque)} : rien ne part",
                 not partis and vues and vues[-1].get("statut") == "proposee",
                 str([c.get("statut") for c in vues]))
        verifier(f"carte persistée {sorted(marque)} : marque retirée, accusé ACCUSE",
                 texte == sous_agents.ACCUSE
                 and all("d_office" not in c and "raison_d_office" not in c for c in vues))
        pupitre.arreter_session("s-ancienne")

    # ------------------------------------------- 4. plus aucun reste de S8 dans le module
    for nom in ("part_d_office", "NIVEAUX_D_OFFICE", "ACCUSE_D_OFFICE"):
        verifier(f"sous_agents n'expose plus {nom}", not hasattr(sous_agents, nom))
    verifier("la description de l'outil ne promet plus de départ d'office",
             "d'office" not in sous_agents.DESCRIPTION_OUTIL)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
    else:
        print("Toutes les vérifications passent.")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
