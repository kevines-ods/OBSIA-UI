"""O6 (US-118, US-119) : la décision de la personne sur les messages de
l'orchestrateur, et leur départ dans la conversation de leur carnet."""

from __future__ import annotations

import threading
import time
import traceback

from .. import orchestrateur, sous_agents, vault
from ..messages_orchestrateur import ligne_de_journal, message_pour_l_agent, propre
from ..session import FilOccupe

DECISIONS_MAX = 100
#: Secondes entre deux regards sur une conversation occupée.
PAS_D_ATTENTE = 0.25


def _refus_du_lot(decisions: object) -> str:
    """Pourquoi ce lot ne se lit pas, ou "" : tout est jugé avant le premier départ."""
    if not isinstance(decisions, list) or not 0 < len(decisions) <= DECISIONS_MAX:
        return f"Attendu : de 1 à {DECISIONS_MAX} décisions."
    for d in decisions:
        if not isinstance(d, dict) or not isinstance(d.get("id"), str) or d.get("decision") not in ("envoyer", "refuser"):
            return "Chaque décision porte un message et « envoyer » ou « refuser »."
        texte = d.get("texte")
        if texte is not None and (not isinstance(texte, str) or not 0 < len(texte.strip()) <= orchestrateur.TEXTE_MAX):
            return f"Un message corrigé ne peut être vide ni dépasser {orchestrateur.TEXTE_MAX} caractères."
    if len({d["id"] for d in decisions}) != len(decisions):
        return "Un message ne se tranche qu'une fois par lot."
    return ""


class MessagesMixin:
    """Les messages proposés par l'orchestrateur, à valider en lot"""

    def _post_messages_orchestrateur(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """{decisions: [{id, decision: "envoyer"|"refuser", texte?}]} ; `texte` :
        le message réécrit par la personne. Rend la page de l'orchestrateur, et
        `resultats`, un par décision."""
        decisions = (corps or {}).get("decisions")
        refus = _refus_du_lot(decisions)
        if refus:
            self._json(400, {"erreur": refus})
            return
        resultats = []
        for d in decisions:
            try:
                statut, raison = self._trancher_message(d["id"], d["decision"], d.get("texte"))
            except OSError:
                traceback.print_exc()
                statut, raison = "en_attente", "Les messages de l'orchestrateur ne s'écrivent pas."
            resultats.append({"id": d["id"], "statut": statut, "raison": raison})
        self._json(200, {**self._vue_orchestrateur(), "resultats": resultats})

    def _trancher_message(self, identifiant: str, decision: str, texte: str | None) -> tuple[str, str]:
        guetteur = self.deps.orchestrateur
        if decision == "refuser":
            message = guetteur.messages.retirer(identifiant, "en_attente")
            if message is not None:
                return "refuse", self._journaliser(message, "refuse")
        else:
            message = guetteur.messages.valider(identifiant, propre(texte) if texte else None)
        if message is None:
            return "deja_tranche", "Ce message n'attend plus : déjà tranché, ou remplacé par un plus récent."
        rendu = self._rendre_si_empeche(message)
        if rendu:
            return rendu
        self._personne_a_agi(message["conversation"])
        threading.Thread(target=self._envoyer_message, args=(message, time.monotonic()), daemon=True).start()
        return "valide", ""

    def _journaliser(self, message: dict, statut: str, **plus) -> str:
        """Le message est déjà tranché : un journal qui ne s'écrit pas ne change pas
        sa décision, il se dit."""
        try:
            self.deps.orchestrateur.journal.noter([ligne_de_journal(message, statut, **plus)])
        except OSError:
            traceback.print_exc()
            return "Le journal de l'orchestrateur ne s'écrit pas : cette décision n'y figure pas."
        return ""

    def _rendre_si_empeche(self, message: dict) -> tuple[str, str] | None:
        """Ce qui interdit le départ, vérifié au clic puis juste avant d'envoyer."""
        guetteur = self.deps.orchestrateur
        raison, definitif = guetteur.empechement(message)
        if not raison:
            return None
        if definitif:
            guetteur.messages.retirer(message["id"], "valide")
            return "non_remis", " ".join(filter(None, (raison, self._journaliser(message, "non_remis", raison=raison))))
        guetteur.messages.rendre(message["id"], raison)
        return "en_attente", raison

    def _envoyer_message(self, message: dict, valide_le: float) -> None:
        """Attend que la conversation soit libre, puis y joue un tour signé. Une panne
        ne rend le message à valider qu'avant le départ : après, il partirait deux fois."""
        try:
            parti = self._ouvrir_le_tour(message, valide_le)
        except Exception as exc:  # noqa: BLE001 — un fil mort laisserait le message « validé » sans départ
            traceback.print_exc()
            self.deps.orchestrateur.messages.rendre(message["id"], f"Erreur de l'interface ({type(exc).__name__}).")
            return
        if parti is None:
            return
        session, tour, agent = parti
        try:
            self.deps.orchestrateur.solder(message)
        except Exception:  # noqa: BLE001 — le tour est ouvert : il se joue, quoi qu'il arrive au rangement
            # S'il est resté au fichier, le cycle suivant ou un redémarrage le
            # reconnaîtra à son tour et le soldera.
            traceback.print_exc()
        self._executer_tour(session, tour, agent, session.fournisseur, session.modele, True, session.modele_outil)

    def _ouvrir_le_tour(self, message: dict, valide_le: float):
        """`(session, tour, agent)`, ou `None` si le message est revenu à valider."""
        guetteur, magasin, id_session = self.deps.orchestrateur, self.deps.magasin, message["conversation"]
        while True:
            session = magasin.obtenir(id_session)
            libre = session is None or not guetteur.occupee(session)
            # Lu après : un arrêt n'existe que pendant un tour, donc une conversation
            # vue libre a déjà posé le sien.
            with self.deps.reveils.verrou:
                arret = self.deps.reveils.arrets.get(id_session)
            if arret is not None and arret > valide_le:
                guetteur.messages.rendre(message["id"], "Vous avez arrêté cette conversation après avoir validé.")
                return None
            if libre:
                if self._rendre_si_empeche(message):
                    return None
                try:
                    agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
                except (vault.AgentIntrouvable, vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                    guetteur.messages.rendre(message["id"], str(exc))
                    return None
                try:
                    tour = magasin.demarrer_tour(session, message_pour_l_agent(message), seul=True, reveil={"orchestrateur": {
                        **{c: message[c] for c in ("id", "texte", "cause", "evenement", "niveau")}, "corrige": "texte_propose" in message}})
                    return session, tour, agent
                except FilOccupe:
                    pass  # un tour est parti entre-temps : on attend encore
            if time.monotonic() - valide_le >= sous_agents.DELAI_REVEIL:
                guetteur.messages.rendre(message["id"], "La conversation n'a pas été libre dans le délai.")
                return None
            time.sleep(PAS_D_ATTENTE)
