"""Quotas et relais, tranche R3 (US-98, US-99) — le sous-agent à sa limite.

Un sous-agent claude qui tombe sur sa limite prend le statut `limite`, distinct
d'`erreur`, avec l'heure de reprise lue par R2 ; le délégant est réveillé avec
« État : limite, reprise à <heure> ». Un clic relance la même tâche sur une
autre version : un tour d'affichage au nom de la personne porte une carte
neuve, déjà validée par ce clic, qui compte comme un nouveau sous-agent pour
les cartes et les réveils.

Sur les vraies méthodes : `Pupitre` (carte, décision, file, travail), le
`SessionsMixin` (réveil) et l'`AgentsMixin` (carte de la relance, route), avec
un vrai `MagasinDeSessions` et un vrai registre de versions. Seul le lancement
d'un vrai agent est remplacé : un faux fournisseur, qui rend ou échoue.

Usage : python3 tests/test_sous_agent_a_sa_limite.py
"""

import os
import shutil
import sys
import tempfile
import threading
import time
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import sous_agents, versions as module_versions  # noqa: E402
from obsia_ui.gestionnaire.agents import AgentsMixin  # noqa: E402
from obsia_ui.gestionnaire.sessions import SessionsMixin  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Reveils  # noqa: E402

ECHECS = []
LIMITE = ("L'agent « claude » n'a pas tenu le tour : Internal error: You've hit your session limit · "
          "resets 10:50pm (Europe/Paris) Ce que son pont a écrit sur sa sortie d'erreur : rien")
#: Relecture de R3 (F4) : une tâche de plusieurs milliers de caractères.
TACHE_LONGUE = ("relire le plan " + "et vérifier chaque tranche contre le cadrage " * 80).strip()


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def attendre(condition, limite=5.0):
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


class FauxFournisseur:
    """Le sous-agent : il échoue avec `erreur`, ou rend `texte`."""

    def __init__(self, erreur=None, texte="Fait."):
        self.erreur, self.texte = erreur, texte

    def repondre(self, prompt, instruction):
        if self.erreur:
            raise RuntimeError(self.erreur)
        yield Morceau(type="reponse", texte=self.texte)

    def fermer(self):
        pass


class FauxServeur(AgentsMixin, SessionsMixin):
    """Le `self` des mixins : leurs méthodes décident, rien n'est doublé sauf le
    lancement d'un agent (`lancer`) et le tour d'agent du réveil."""

    def __init__(self, coffre, donnees, issues):
        self.deps = types.SimpleNamespace(
            magasin=MagasinDeSessions(donnees), reveils=Reveils(),
            config=types.SimpleNamespace(chemin_coffre=coffre, dossier_donnees=donnees, delai_reponse=60),
            pupitre=sous_agents.Pupitre(donnees),
            registre_versions=module_versions.Registre(donnees),
            arretables={}, verrou_arretables=threading.Lock())
        #: version → ce que son faux sous-agent fera (une erreur, ou rien).
        self.issues = issues
        self.lances = []
        self.reveils = []
        self.reponses = []

    def _json(self, statut, corps):
        self.reponses.append((statut, corps))

    def _executer_tour(self, session, tour, agent, fournisseur, modele,
                       autoriser_delegation, modele_outil=""):
        self.reveils.append(tour.instruction)
        self.deps.magasin.terminer_tour(session, tour)


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-r3-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-r3-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    for nom in ("assistant", "contradicteur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: {nom}\nread_only: false\n---\n\nFICHE.\n")
    try:
        issues = {}
        serveur = FauxServeur(coffre, donnees, issues)
        registre = serveur.deps.registre_versions
        claude = registre.creer("contra (claude)", "contradicteur", "acp:claude", "", niveau="confiance",
                                catalogue="sous-agent")
        opencode = registre.creer("contra (opencode)", "contradicteur", "acp:opencode", "", niveau="confiance",
                                  catalogue="sous-agent")

        # Le lancement réel est le seul maillon remplacé : le pupitre appelle
        # `lancer(dossier, version_id)` ; on rend le faux sous-agent de la version.
        vrai_executer = sous_agents.Pupitre._executer

        def executer(pupitre, demande, carte, version_id, poser_carte, lancer):
            serveur.lances.append(version_id)

            def faux_lancer(dossier, vid, demande=None):
                return FauxFournisseur(issues.get(vid)), "prompt", "instruction"
            return vrai_executer(pupitre, demande, carte, version_id, poser_carte, faux_lancer)
        sous_agents.Pupitre._executer = executer

        magasin = serveur.deps.magasin
        session = magasin.creer(agent="assistant", fournisseur="acp", modele="claude")

        def proposer(tache, version):
            tour = magasin.demarrer_tour(session, f"Délègue : {tache}")
            texte, erreur = serveur._appel_sous_agent(
                session, {"tache": tache, "chemins": ["EN-VRAC"], "version": version["nom"]})
            assert not erreur, texte
            carte = tour.sous_agent
            serveur.deps.pupitre.decider(session.id, carte["id"], "valider", version["id"])
            magasin.terminer_tour(session, tour)
            return tour

        def finie(tour):
            return lambda: (tour.sous_agent or {}).get("statut") in sous_agents.STATUTS_FINAUX

        # S1 — la limite d'un sous-agent claude : statut `limite`, heure lue.
        issues[claude["id"]] = LIMITE
        t1 = proposer(TACHE_LONGUE, claude)
        attendre(finie(t1))
        c1 = t1.sous_agent or {}
        verifier("S1 sous-agent claude à sa limite → statut « limite »", c1.get("statut") == "limite", f"{c1.get('statut')}")
        verifier("S1b la carte porte l'heure de reprise lue par R2",
                 (c1.get("limite") or {}).get("heure", "").startswith("22:50"), f"{c1.get('limite')}")
        verifier("S1c « limite » est un état final (le réveil part)", "limite" in sous_agents.STATUTS_FINAUX)

        # S2 — le délégant est réveillé avec « limite, reprise à … ».
        attendre(lambda: any("relire le plan" in r for r in serveur.reveils))
        reveil = next((r for r in serveur.reveils if "relire le plan" in r), "")
        verifier("S2 le délégant est réveillé : « État : limite, reprise à 22:50 »",
                 "État : limite, reprise à 22:50" in reveil, reveil[:300])
        verifier("S2b … et non « État : erreur »", "État : erreur" not in reveil)
        sans_heure = sous_agents.message_de_reveil({"tache": "x", "statut": "limite",
                                                    "limite": {"heure": None, "texte": "You've hit your limit"}})
        verifier("S2c sans heure lue : « État : limite, heure de reprise non lue »",
                 "État : limite, heure de reprise non lue" in sans_heure, sans_heure[:200])

        # S3 — une erreur ordinaire reste `erreur`.
        issues[opencode["id"]] = "connexion refusée"
        t2 = proposer("compter les notes", opencode)
        attendre(finie(t2))
        verifier("S3 erreur ordinaire → statut « erreur », sans limite",
                 (t2.sous_agent or {}).get("statut") == "erreur" and not (t2.sous_agent or {}).get("limite"),
                 f"{t2.sous_agent}")
        # Même message de limite chez opencode : pas une limite claude.
        issues[opencode["id"]] = LIMITE
        t3 = proposer("compter encore", opencode)
        attendre(finie(t3))
        verifier("S3b le message de claude chez opencode → « erreur »",
                 (t3.sous_agent or {}).get("statut") == "erreur", f"{(t3.sous_agent or {}).get('statut')}")

        # R — la relance d'un clic, sur une autre version, même ticket.
        issues[opencode["id"]] = None
        attendre(lambda: len(serveur.reveils) >= 3)
        avant_tours, avant_reveils = len(session.tours), len(serveur.reveils)
        chemin = f"/sessions/{session.id}/sous-agent/{c1['id']}/relance"
        morceaux = chemin.strip("/").split("/")
        serveur.reponses.clear()
        # La course vue en CI parallèle (2026-12-22), rendue certaine : le
        # sous-agent relancé finit **avant** que la validation rende la main.
        # Le plafond de 3 réveils est atteint (S1, S3, S3b) ; si la carte n'est
        # pas encore dite tranchée par la personne à cet instant, son réveil
        # est refusé et le compte rendu ne revient jamais (R6 : []).
        decider = serveur.deps.pupitre.decider

        def decider_puis_finir(id_session, id_carte, *args, **kwargs):
            retour = decider(id_session, id_carte, *args, **kwargs)
            attendre(lambda: any(isinstance(t.sous_agent, dict)
                                 and t.sous_agent.get("id") == id_carte
                                 and t.sous_agent.get("statut") == "termine"
                                 for t in session.tours))
            time.sleep(0.3)  # le réveil a le temps de juger la carte
            return retour

        serveur.deps.pupitre.decider = decider_puis_finir
        serveur._post_sous_agent(chemin, morceaux, {"version": opencode["id"]})
        serveur.deps.pupitre.decider = decider
        verifier("R1 la relance répond 200", serveur.reponses[-1:] and serveur.reponses[-1][0] == 200,
                 f"{serveur.reponses}")
        # Le **premier** tour ajouté : le réveil du délégant en ajoute un autre
        # juste après, et le dernier était parfois celui-là (CI du 2026-12-22).
        nouveau = session.tours[avant_tours] if len(session.tours) > avant_tours else None
        verifier("R2 un tour d'affichage au nom de la personne porte la relance",
                 nouveau is not None and (nouveau.affichage or {}).get("qui") == "vous"
                 and "relire le plan" in (nouveau.affichage or {}).get("texte", "")
                 and "contra (opencode)" in (nouveau.affichage or {}).get("texte", ""),
                 f"{nouveau and nouveau.affichage}")
        texte_relance = (nouveau.affichage or {}).get("texte", "") if nouveau else ""
        verifier("R2b la ligne au nom de la personne ne recopie pas une longue tâche (≤ 200 car.)",
                 len(texte_relance) <= 200 and len(nouveau.instruction) <= 200, f"{len(texte_relance)} car.")
        cn = (nouveau.sous_agent if nouveau else None) or {}
        verifier("R3 une carte neuve, même tâche et mêmes chemins, sur la version choisie",
                 cn.get("id") and cn.get("id") != c1.get("id") and cn.get("tache") == TACHE_LONGUE
                 and cn.get("chemins") == ["EN-VRAC"] and cn.get("version_id") == opencode["id"], f"{cn}")
        attendre(lambda: (nouveau.sous_agent or {}).get("statut") == "termine")
        verifier("R4 validée par le clic : elle part sans autre décision et se termine",
                 (nouveau.sous_agent or {}).get("statut") == "termine", f"{(nouveau.sous_agent or {}).get('statut')}")
        verifier("R5 l'ancienne carte reste « limite » et se dit relancée",
                 (t1.sous_agent or {}).get("statut") == "limite" and (t1.sous_agent or {}).get("relancee"),
                 f"{t1.sous_agent}")
        attendre(lambda: len(serveur.reveils) > avant_reveils)
        verifier("R6 la relance réveille le délégant comme un nouveau sous-agent",
                 len(serveur.reveils) == avant_reveils + 1 and "État : termine" in serveur.reveils[-1],
                 f"{serveur.reveils[avant_reveils:]}")
        verifier("R7 le tour d'affichage est terminé, sans erreur", nouveau.termine and not nouveau.erreur)
        # Le pupitre republie une carte finie (réveil non remis) sans la marque.
        sans_marque = {k: v for k, v in t1.sous_agent.items() if k != "relancee"}
        magasin.poser_sous_agent(session, t1, {**sans_marque, "reveil": "compte rendu non remis"})
        verifier("R8 une carte republiée par le pupitre reste relancée",
                 t1.sous_agent.get("relancee") is True and t1.sous_agent.get("reveil"), f"{t1.sous_agent}")

        # Q — ce qui se refuse.
        serveur.reponses.clear()
        n = len(session.tours)
        serveur._post_sous_agent(chemin, morceaux, {"version": opencode["id"]})
        verifier("Q1 une seconde relance de la même carte → 409, aucun tour",
                 serveur.reponses[-1][0] == 409 and len(session.tours) == n, f"{serveur.reponses}")
        issues[claude["id"]] = LIMITE
        t4 = proposer("relire encore", claude)
        attendre(finie(t4))
        c4 = t4.sous_agent
        attendre(lambda: len(serveur.reveils) >= avant_reveils + 2)
        n = len(session.tours)
        # Relecture de R3 (F1) : un refus sur la version ne publie jamais la
        # marque — un autre écran ne la voit pas passer.
        publies = []
        vrai_publier = magasin._publier
        magasin._publier = lambda sid, ev: (publies.append(ev), vrai_publier(sid, ev))
        for corps, nom in (({"version": claude["id"]}, "la même version"),
                           ({"version": "inconnue"}, "une version inconnue"),
                           ({}, "sans version")):
            serveur.reponses.clear()
            chemin4 = f"/sessions/{session.id}/sous-agent/{c4['id']}/relance"
            serveur._post_sous_agent(chemin4, chemin4.strip("/").split("/"), corps)
            verifier(f"Q2 relance sur {nom} → refus, aucun tour",
                     serveur.reponses[-1][0] in (400, 409) and len(session.tours) == n, f"{serveur.reponses}")
        magasin._publier = vrai_publier
        verifier("Q2b la carte refusée garde son bouton (non relancée)", not (t4.sous_agent or {}).get("relancee"))
        verifier("Q2c aucun refus de version ne publie la marque « relancee »",
                 not any((ev.get("sous_agent") or {}).get("relancee") for ev in publies), f"{publies}")
        serveur.reponses.clear()
        chemin2 = f"/sessions/{session.id}/sous-agent/{t2.sous_agent['id']}/relance"
        serveur._post_sous_agent(chemin2, chemin2.strip("/").split("/"), {"version": claude["id"]})
        verifier("Q3 une carte en « erreur » ordinaire ne se relance pas → 409",
                 serveur.reponses[-1][0] == 409 and len(session.tours) == n, f"{serveur.reponses}")
        # Un tour en vol : la relance attend son tour plutôt que de s'y glisser.
        en_vol = magasin.demarrer_tour(session, "Un message en cours.")
        serveur.reponses.clear()
        serveur._post_sous_agent(chemin4, chemin4.strip("/").split("/"), {"version": opencode["id"]})
        verifier("Q4 relance pendant un tour en vol → 409, la carte garde son bouton",
                 serveur.reponses[-1][0] == 409 and not (t4.sous_agent or {}).get("relancee"),
                 f"{serveur.reponses}")
        magasin.terminer_tour(session, en_vol)

        # P — la carte relue du disque garde sa limite et sa relance.
        relue = MagasinDeSessions(donnees).obtenir(session.id)
        r1 = next((t.sous_agent for t in relue.tours if (t.sous_agent or {}).get("id") == c1["id"]), {})
        verifier("P1 relue du disque : statut « limite », heure et marque de relance",
                 r1.get("statut") == "limite" and r1.get("limite") and r1.get("relancee"), f"{r1}")
    finally:
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)
