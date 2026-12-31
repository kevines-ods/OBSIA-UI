"""Les commandes longues d'une conversation (réveil général, US-137, US-138) : l'outil
qu'un agent appelle, le clic de la personne, la vie de la commande, puis le réveil.
"""

from __future__ import annotations

import os
import threading
import time

from .. import client_mcp, commandes_longues, harnais, isolation, memoire, ntfy, reveil_de_commande as reveil
from . import commun

#: Ce qu'une commande d'agent en ligne de commande reçoit : de quoi joindre la session de
#: la personne, comme lui, mais rien des secrets du service.
_ENV_SESSION = (*client_mcp.ENV_PERMIS, "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "SSH_AUTH_SOCK")


class CommandesMixin:
    """« Lance et réveille-moi »."""

    def _post_mcp_commande_longue(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._servir_un_outil(self.deps.pupitre.session_de(morceaux[1]), corps, reveil.NOM_FONCTION, lambda: {
            "name": reveil.NOM_FONCTION, "description": reveil.DESCRIPTION,
            "inputSchema": reveil.SCHEMA}, self._appel_commande_longue)

    def _appel_commande_longue(self, session, arguments: dict) -> tuple[str, bool]:
        """Juge, pose la carte, et rend la main : l'agent n'attend jamais ici."""
        texte = arguments.get("commande")
        if not isinstance(texte, str) or not texte.strip() or "\0" in texte:
            return "« commande » est obligatoire : la commande shell à lancer.", True
        if harnais._SUDO.search(texte):
            return "Refusé : jamais de sudo — une commande qui demande des droits se donne à la personne.", True
        tour = next((t for t in reversed(session.tours)
                     if not t.termine and t.agent in ("", session.agent)), None)
        if tour is None:
            return "Aucun tour en cours dans cette conversation : rien n'est lancé.", True
        direct = memoire.est_direct(session.fournisseur)
        dossier = (harnais.dossier_de_travail(self.deps.config.chemin_coffre, session.chantier)
                   if direct else self.deps.config.chemin_coffre)
        demande = harnais.demande_de_commande(texte, arguments.get("explication"), dossier)
        if direct:
            demande["harnais"] = True
        permission, statut, a_ouvrir = self._juger_demande(session, tour, demande)
        if statut == "hors_zone":
            return harnais._refus(demande, False, "la commande"), True
        entree = self.deps.commandes_longues.ouvrir(session.id, texte)
        if entree is None:
            return "Cette commande est déjà confiée à l'interface : attends son réveil.", True
        carte = {"id": entree["id"], "statut": "a_valider" if statut == "en_attente" else "en_cours",
                 "dossier": dossier, "posee_le": time.time(),
                 **{k: permission.get(k) for k in ("commande", "commande_longueur", "explication", "motif",
                                                   "consequences", "niveau")}}
        if statut != "en_attente":
            self.deps.commandes_longues.decider(session.id, entree["id"], True)
        try:
            self.deps.magasin.poser_commande_longue(session, tour, carte)
            threading.Thread(target=self._derouler_commande_longue, daemon=True,
                             args=(session, tour, entree, carte, a_ouvrir)).start()
        except BaseException:
            self.deps.commandes_longues.fermer(entree)
            raise
        return (reveil.A_VALIDER if statut == "en_attente" else reveil.LANCEE), False

    def _derouler_commande_longue(self, session, tour, entree: dict, carte: dict, a_ouvrir: dict) -> None:
        """La vie d'une commande, dans son fil : accord, départ, fin, réveil."""
        depart = time.monotonic()
        clic = carte["statut"] == "a_valider"

        def publier(etat: dict) -> None:
            if not entree["oubliee"]:
                self.deps.magasin.poser_commande_longue(session, tour, etat)

        try:
            if clic:
                ntfy.prevenir(self.deps.config, carte.get("explication") or carte["commande"], session.agent,
                              carte["niveau"], titre="accord attendu", journal=self.deps.journal_demandes)
                entree["tranchee"].wait(self.deps.config.delai_permission)
                accord = self.deps.commandes_longues.expirer(entree)
                depart = time.monotonic()  # un « Arrêter » d'avant le clic ne tait pas le réveil
                if entree["oubliee"]:
                    return
                if accord is not True:
                    issue = {"statut": "expiree" if accord is None else "refusee"}
                else:
                    if a_ouvrir:
                        self.deps.magasin.ouvrir_machines(session, a_ouvrir)
                    publier(carte := {**carte, "statut": "en_cours", "lancee_le": time.time()})
                    issue = self._mener_commande_longue(session, entree, carte)
            else:
                carte = {**carte, "lancee_le": carte["posee_le"]}
                issue = self._mener_commande_longue(session, entree, carte)
        except Exception as exc:  # noqa: BLE001 — une carte ne reste jamais « en cours » pour rien
            issue = {"statut": "non_partie", "raison": str(exc) if isinstance(
                exc, (commandes_longues.RefusCommande, isolation.RefusIsolation)) else type(exc).__name__}
        finally:
            self.deps.commandes_longues.fermer(entree)
        if entree["oubliee"]:
            return
        carte = {**carte, **issue, "finie_le": time.time()}
        publier(carte)
        # Le fil garde le journal ; le réveil porte la commande entière, pas l'extrait montré.
        self._reveiller_sur_sous_agent(session.id, {
            **carte, "_posee_le": depart,
            "_message": reveil.message_de_reveil({**carte, "commande": entree["texte"]}),
            "_reveil": {"commande": carte["id"], "tache": carte.get("explication") or "", "statut": carte["statut"]},
        }, publier)

    def _mener_commande_longue(self, session, entree: dict, carte: dict) -> dict:
        """Lance derrière les murs de cet agent, attend la fin, rend l'issue."""
        texte, donnees = entree["texte"], self.deps.config.dossier_donnees
        liberer = lambda: None  # noqa: E731
        if entree["arret"]:
            return {"statut": "arretee", "raison": entree["arret"]}
        try:
            if memoire.est_direct(session.fournisseur):
                version = self.deps.registre_versions.obtenir(session.version_id) if session.version_id else None
                contexte = self._contexte_terminal(
                    session, session.agent, session.fournisseur, bool(version) and version.get("acces_distant") is True,
                    commun.noms_des_agents(self.deps.config), commun.projet_de(session))
                prete = harnais.preparer(contexte, texte)
                if isinstance(prete, str):
                    return {"statut": "non_partie", "raison": prete}
                liberer = prete.liberer
                commande = commandes_longues.lancer(prete.commande, contexte.dossier, donnees, prete.env, murs=prete.murs)
            else:
                utilisateur = isolation.utilisateur_de(session.agent)
                if utilisateur:
                    isolation.exiger(utilisateur, self.deps.config.chemin_coffre)
                env = {k: v for k, v in os.environ.items() if k in _ENV_SESSION}
                commande = commandes_longues.lancer(texte, carte["dossier"], donnees, {**env, "TERM": "dumb"},
                                                    utilisateur=utilisateur)
            if raison := self.deps.commandes_longues.attacher(entree, commande):
                commandes_longues.arreter(commande, raison)
            try:
                issue = commandes_longues.attendre(commande)
            finally:
                commandes_longues.oublier(commande)
            return {"statut": issue["etat"], "code": issue["code"], "raison": issue["raison"], "fin": issue["fin"]}
        finally:
            liberer()

    def _post_commande_longue(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """`/sessions/<id>/commande-longue/<id>` : trancher ; `…/arret` : arrêter."""
        id_session, identifiant = morceaux[1], morceaux[3]
        if len(morceaux) == 5:
            if morceaux[4] != "arret":
                self._json(404, {"erreur": "route inconnue"})
                return
            trouvee, commande = self.deps.commandes_longues.arreter(id_session, identifiant, "arrêtée par la personne")
            if not trouvee:
                self._json(409, {"erreur": "cette commande ne tourne plus"})
                return
            self._personne_a_agi(id_session, identifiant)
            if commande is not None and not commandes_longues.arreter(commande):
                self._json(502, {"erreur": "la commande ne s'est pas arrêtée : réessayez"})
                return
            self._json(200, {"ok": True})
            return
        accord = corps.get("accorde")
        if not isinstance(accord, bool):
            self._json(400, {"erreur": "« accorde » attendu : true ou false"})
            return
        # Avant de trancher : une commande brève finirait avant, et buterait sur le plafond.
        self._personne_a_agi(id_session, identifiant)
        if not self.deps.commandes_longues.decider(id_session, identifiant, accord):
            self._json(409, {"erreur": "cette demande n'attend plus de réponse"})
            return
        self._json(200, {"ok": True})

    def _oublier_commandes_longues(self, id_session: str) -> None:
        """La conversation est supprimée ou vidée : ses commandes n'ont plus ni carte ni
        bouton. Arrêtées à part : la réponse n'attend pas."""
        for commande in self.deps.commandes_longues.oublier_session(id_session):
            threading.Thread(target=commandes_longues.arreter, args=(commande, "conversation effacée"),
                             daemon=True).start()
