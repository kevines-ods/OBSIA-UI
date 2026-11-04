"""T2b — le compte rendu d'un sous-agent réveille l'agent qui l'a lancé.

Sur les **vraies** méthodes de décision (`SessionsMixin._reveiller_sur_sous_agent`
et sa file), avec un vrai `MagasinDeSessions` et un `self` d'emprunt qui remplace
le seul maillon non mesurable ici — le lancement d'un vrai agent :

  1. un compte rendu terminé ouvre un tour neuf, avec le compte rendu dedans ;
  2. le message de réveil dit à l'agent qu'il ne vient pas de la personne, et
     nomme la tâche et l'état ;
  3. un tour en cours n'est pas interrompu : le réveil attend, puis démarre ;
  4. session supprimée : aucun tour, aucune erreur, rien à publier ;
  5. un « Arrêter » plus récent que la proposition annule le réveil, et la carte
     le dit ;
  6. deux comptes rendus rapprochés se réveillent l'un après l'autre, dans
     l'ordre, jamais ensemble ;
  7. plafond : au-delà de 3 réveils consécutifs, plus de réveil, la carte le dit ;
  8. un message de la personne remet le compte à zéro ;
  9. tous les états finaux réveillent — refusé, arrêté, expiré, erreur,
     interrompu — et un état non final ne réveille pas ;
 10. un agent disparu du coffre ne se réveille pas, et la carte le dit ;
 11. l'accusé de l'outil annonce bien un prochain tour.

Usage : python3 tests/test_reveil_sous_agent.py
"""

import io
import os
import sys
import tempfile
import threading
import time
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import sous_agents  # noqa: E402
from obsia_ui.gestionnaire.sessions import SessionsMixin  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Reveils  # noqa: E402

ECHECS = []
ATTENTE = 3.0


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def attendre(condition, limite=ATTENTE):
    """Attend qu'une condition devienne vraie — jamais un `sleep` fixe : le
    réveil décide dans un fil de fond, sa durée n'est pas au contrat."""
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


_COFFRE = None


def coffre_de_test():
    """Un coffre minimal, réel : le réveil relit la fiche de l'agent au coffre
    (`vault.lire_agent`) avant d'ouvrir le tour — on ne double pas ce maillon,
    sinon on ne mesurerait plus que l'agent existe encore."""
    global _COFFRE
    if _COFFRE is None:
        coffre = tempfile.mkdtemp(prefix="obsia-t2b-coffre-")
        agents = os.path.join(coffre, "OBSIA", "IA", "agents")
        os.makedirs(agents, exist_ok=True)
        with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: assistant\ndescription: assistant\nread_only: false\n"
                    "---\n\nFICHE-ASSISTANT-31.\n")
        _COFFRE = coffre
    return _COFFRE


class FauxServeur(SessionsMixin):
    """Le `self` que réclament les méthodes de réveil : `deps` et
    `_executer_tour`. Le vrai serveur HTTP n'a aucun rôle dans cette décision ;
    le faire tourner cacherait ce qu'on mesure sous du réseau et des agents.
    On hérite du mixin pour que ce soient **ses** méthodes qui décident."""

    def __init__(self, magasin, tenir=0.0, coffre=None):
        self.deps = types.SimpleNamespace(
            magasin=magasin, reveils=Reveils(),
            config=types.SimpleNamespace(chemin_coffre=coffre or coffre_de_test()))
        self.tenir = tenir
        self.lances = []
        self.en_cours = 0
        self.pire = 0
        self.verrou = threading.Lock()

    def _executer_tour(self, session, tour, agent, fournisseur, modele, autoriser, modele_outil):
        with self.verrou:
            self.en_cours += 1
            self.pire = max(self.pire, self.en_cours)
            self.lances.append(tour)
        try:
            if self.tenir:
                time.sleep(self.tenir)
        finally:
            with self.verrou:
                self.en_cours -= 1
            self.deps.magasin.terminer_tour(session, tour)


def carte(statut="termine", tache="relire le plan", compte_rendu="42 lignes relues.",
          posee_le=None, **autres):
    etat = {"id": f"carte-{tache}-{statut}", "statut": statut, "tache": tache,
            "compte_rendu": compte_rendu, "agent": "contradicteur",
            "_posee_le": time.monotonic() if posee_le is None else posee_le}
    etat.update(autres)
    return etat


def reveiller(faux, id_session, etat):
    """Appelle la vraie décision, comme le fait le pupitre en fin de carte."""
    publies = []
    faux._reveiller_sur_sous_agent(id_session, etat, publies.append)
    return publies


def main():
    racine = tempfile.mkdtemp(prefix="obsia-t2b-")
    magasin = MagasinDeSessions(os.path.join(racine, "donnees"))
    session = magasin.creer("assistant", "acp", "opencode")

    # -- 1 et 2. le compte rendu ouvre un tour, et le tour dit d'où il vient ---
    faux = FauxServeur(magasin)
    publies = reveiller(faux, session.id, carte())
    demarre = attendre(lambda: faux.lances)
    verifier("un compte rendu terminé ouvre un tour neuf de l'agent", demarre,
             f"{[t.instruction[:40] for t in faux.lances]}")
    tour = faux.lances[0] if faux.lances else None
    verifier("le tour porte d'où il vient : carte, tâche, état et agent",
             bool(tour) and (tour.reveil or {}).get("carte") == "carte-relire le plan-termine"
             and (tour.reveil or {}).get("tache") == "relire le plan"
             and (tour.reveil or {}).get("statut") == "termine"
             and (tour.reveil or {}).get("agent") == "contradicteur",
             f"{getattr(tour, 'reveil', None)}")
    texte = tour.instruction if tour else ""
    verifier("le message de réveil dit à l'agent qu'il ne vient pas de la personne",
             "ne vient pas de la personne" in texte, f"{texte[:80]!r}")
    verifier("et il porte le compte rendu et la tâche, pour que l'agent enchaîne",
             "42 lignes relues." in texte and "relire le plan" in texte, f"{texte[:120]!r}")
    verifier("le tour est bien dans le fil de la conversation",
             any(t.reveil is not None for t in session.tours), f"{[t.reveil for t in session.tours]}")
    verifier("un compte rendu qui revient ne réécrit pas la carte d'un manquement",
             publies == [], f"{publies}")

    # -- 3. un tour en cours n'est pas interrompu : le réveil attend -----------
    session3 = magasin.creer("assistant", "acp", "opencode")
    en_cours = magasin.demarrer_tour(session3, "une longue réponse", seul=True)
    faux3 = FauxServeur(magasin)
    reveiller(faux3, session3.id, carte(tache="trois"))
    time.sleep(0.6)
    verifier("un tour en cours n'est pas interrompu par un réveil", faux3.lances == [],
             f"{[t.instruction[:30] for t in faux3.lances]}")
    magasin.terminer_tour(session3, en_cours)
    verifier("le réveil démarre dès que la conversation est libre",
             attendre(lambda: faux3.lances), f"{faux3.lances}")

    # -- 4. session supprimée : personne à réveiller ---------------------------
    session4 = magasin.creer("assistant", "acp", "opencode")
    magasin.supprimer(session4.id)
    faux4 = FauxServeur(magasin)
    publies4 = reveiller(faux4, session4.id, carte(tache="quatre"))
    time.sleep(0.3)
    verifier("session supprimée : aucun tour, aucune erreur, rien à publier",
             faux4.lances == [] and publies4 == [], f"{faux4.lances} {publies4}")

    # -- 4bis. un agent disparu du coffre ne se réveille pas -------------------
    # Le tour de réveil a besoin du **corps** de l'agent, relu au coffre : une
    # fiche supprimée pendant que le sous-agent travaillait ne se réveille pas.
    session4b = magasin.creer("assistant", "acp", "opencode")
    faux4b = FauxServeur(magasin, coffre=tempfile.mkdtemp(prefix="obsia-t2b-vide-"))
    publies4b = reveiller(faux4b, session4b.id, carte(tache="quatre-bis"))
    time.sleep(0.3)
    verifier("un agent disparu du coffre ne se réveille pas", faux4b.lances == [],
             f"{faux4b.lances}")
    verifier("et la carte dit que l'agent n'est plus dans le coffre",
             bool(publies4b) and "plus dans le coffre" in (publies4b[-1].get("reveil") or ""),
             f"{publies4b}")
    verifier("et l'état republié ne porte aucune clé interne",
             bool(publies4b) and not [k for k in publies4b[-1] if k.startswith("_")],
             f"{publies4b[-1] if publies4b else None}")

    # -- 5. un Arrêter plus récent que la proposition annule le réveil ---------
    session5 = magasin.creer("assistant", "acp", "opencode")
    faux5 = FauxServeur(magasin)
    posee = time.monotonic()
    with faux5.deps.reveils.verrou:
        faux5.deps.reveils.arrets[session5.id] = posee + 0.5
    publies5 = reveiller(faux5, session5.id, carte(tache="cinq", posee_le=posee))
    time.sleep(0.3)
    verifier("un Arrêter plus récent que la proposition annule le réveil",
             faux5.lances == [], f"{faux5.lances}")
    verifier("et la carte dit que le compte rendu n'est pas revenu",
             bool(publies5) and "arrêté" in (publies5[-1].get("reveil") or ""), f"{publies5}")

    # -- 6. deux comptes rendus : l'un après l'autre, dans l'ordre -------------
    session6 = magasin.creer("assistant", "acp", "opencode")
    faux6 = FauxServeur(magasin, tenir=0.25)  # le premier réveil dure un peu
    reveiller(faux6, session6.id, carte(tache="premier"))
    reveiller(faux6, session6.id, carte(tache="second"))
    attendre(lambda: len(faux6.lances) >= 2)
    verifier("deux comptes rendus rapprochés font deux réveils", len(faux6.lances) == 2,
             f"{[t.reveil and t.reveil.get('tache') for t in faux6.lances]}")
    verifier("dans l'ordre où les sous-agents ont fini",
             [t.reveil.get("tache") for t in faux6.lances] == ["premier", "second"],
             f"{[t.reveil.get('tache') for t in faux6.lances]}")
    verifier("et jamais deux à la fois", faux6.pire == 1, f"pire={faux6.pire}")

    # -- 7 et 8. le plafond, et le message de la personne qui le remet à zéro --
    session7 = magasin.creer("assistant", "acp", "opencode")
    for i in range(sous_agents.MAX_REVEILS):
        t = magasin.demarrer_tour(session7, f"réveil {i}", seul=True,
                                  reveil={"carte": f"c{i}", "tache": f"t{i}", "statut": "termine"})
        magasin.terminer_tour(session7, t)
    faux7 = FauxServeur(magasin)
    publies7 = reveiller(faux7, session7.id, carte(tache="un de trop"))
    time.sleep(0.3)
    verifier(f"au-delà de {sous_agents.MAX_REVEILS} réveils consécutifs, plus de réveil",
             faux7.lances == [], f"{faux7.lances}")
    verifier("et la carte dit le plafond", bool(publies7) and "plafond" in (publies7[-1].get("reveil") or ""),
             f"{publies7}")
    humain = magasin.demarrer_tour(session7, "la personne reprend la main", seul=True)
    magasin.terminer_tour(session7, humain)
    faux7b = FauxServeur(magasin)
    reveiller(faux7b, session7.id, carte(tache="après un mot de la personne"))
    verifier("un message de la personne remet le compte à zéro : le réveil repart",
             attendre(lambda: faux7b.lances), f"{faux7b.lances}")

    # -- 9. tous les états finaux réveillent, un état non final non ------------
    for statut in sorted(sous_agents.STATUTS_FINAUX):
        s = magasin.creer("assistant", "acp", "opencode")
        f = FauxServeur(magasin)
        reveiller(f, s.id, carte(statut=statut, tache=statut))
        verifier(f"l'état « {statut} » réveille l'agent", attendre(lambda: f.lances), f"{f.lances}")
    # un état non final ne réveille pas : le filtre est dans le pupitre, à la
    # source (c'est lui qui sait quels états closent une carte).
    pupitre = sous_agents.Pupitre()
    appels = []
    for statut, attendu in (("en_cours", False), ("proposee", False), ("termine", True)):
        demande = pupitre.ouvrir("session-filtre")
        demande["reveiller"] = lambda s, e, p, _appels=appels: _appels.append(e["statut"])
        demande["etat"] = {"statut": statut, "tache": "filtre"}
        pupitre._reveiller(demande)
        verifier(f"le pupitre ne réveille pas sur l'état « {statut} »" if not attendu
                 else "le pupitre réveille sur l'état « termine »",
                 (statut in appels) is attendu, f"{appels}")
    verifier("un état non final ne déclenche aucun réveil", appels == ["termine"], f"{appels}")

    # -- le chaînon complet : une carte qui se ferme réveille vraiment --------
    # C'est le seul critère qui prouve le **branchement** : le pupitre publie
    # l'état final, il appelle le réveil, et un tour naît. Sans cela, toutes les
    # décisions ci-dessus pourraient être justes sans que rien ne les déclenche.
    session_chaine = magasin.creer("assistant", "acp", "opencode")
    faux_chaine = FauxServeur(magasin)
    pupitre_chaine = sous_agents.Pupitre()
    cartes = []
    texte = pupitre_chaine.proposer(
        session_chaine.id, cartes.append,
        {"tache": "relire le plan", "agent": "contradicteur", "version_id": "v1"},
        lambda demande, version_id: None,
        reveiller=faux_chaine._reveiller_sur_sous_agent,
    )
    verifier("l'outil rend un accusé et pose la carte",
             "prochain tour" in texte and len(cartes) == 1, f"{texte!r} {cartes}")
    pupitre_chaine.decider(session_chaine.id, cartes[0]["id"], "refuser", None)
    verifier("une carte qui se ferme (ici refusée) déclenche le réveil",
             attendre(lambda: faux_chaine.lances)
             and cartes[-1].get("statut") == "refusee",
             f"{faux_chaine.lances} {cartes[-1].get('statut')}")
    verifier("et le réveil porte le compte rendu du refus, pas un silence",
             bool(faux_chaine.lances) and "refus" in faux_chaine.lances[0].instruction.lower(),
             f"{faux_chaine.lances[0].instruction[:120]!r}" if faux_chaine.lances else "")

    # -- 10. l'accusé annonce un prochain tour ---------------------------------
    verifier("l'accusé annonce un compte rendu dans un prochain tour",
             "prochain tour" in sous_agents.ACCUSE, f"{sous_agents.ACCUSE!r}")
    verifier("et il ne promet pas le compte rendu dans l'appel",
             "pas dans cet appel" in sous_agents.ACCUSE, f"{sous_agents.ACCUSE!r}")

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
