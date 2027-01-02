"""Les commandes longues d'une conversation (réveil général, US-137, US-138) : l'outil
qu'un agent appelle, le clic de la personne, la vie de la commande, puis le réveil.
"""

from __future__ import annotations

import math
import os
import sys
import threading
import time

from .. import (client_mcp, commandes_gardees, commandes_longues, harnais, isolation, memoire, ntfy,
               relais as module_relais, reveil_de_commande as reveil, surveillance_ci, verification)
from . import commun

#: Ce qu'une commande d'agent en ligne de commande reçoit : de quoi joindre la session de
#: la personne, comme lui, mais rien des secrets du service.
_ENV_SESSION = (*client_mcp.ENV_PERMIS, "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "SSH_AUTH_SOCK")


class CommandesMixin:
    """« Lance et réveille-moi »."""

    def _post_mcp_commande_longue(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._servir_des_outils(self.deps.pupitre.session_de(morceaux[1]), corps, {
            reveil.NOM_FONCTION: (lambda: {"name": reveil.NOM_FONCTION, "description": reveil.DESCRIPTION,
                                           "inputSchema": reveil.SCHEMA}, self._appel_commande_longue),
            surveillance_ci.NOM_FONCTION: (lambda: {
                "name": surveillance_ci.NOM_FONCTION, "description": surveillance_ci.DESCRIPTION,
                "inputSchema": surveillance_ci.SCHEMA}, self._appel_surveiller_ci)})

    def _appel_commande_longue(self, session, arguments: dict) -> tuple[str, bool]:
        """Juge, pose la carte, et rend la main : l'agent n'attend jamais ici."""
        texte = arguments.get("commande")
        if not isinstance(texte, str) or not texte.strip() or "\0" in texte:
            return "« commande » est obligatoire : la commande shell à lancer.", True
        if harnais._SUDO.search(texte):
            return "Refusé : jamais de sudo — une commande qui demande des droits se donne à la personne.", True
        echeance = reveil.lire_echeance(arguments.get("echeance_heures"))
        if echeance is None:
            return reveil.ECHEANCE_REFUSEE, True
        repetee = arguments.get("jusqu_au_succes", False)
        if not isinstance(repetee, bool):
            return reveil.REPETER_REFUSE, True
        if repetee and not verification.sans_effet(texte):
            return verification.REFUS, True
        tour = next((t for t in reversed(session.tours)
                     if not t.termine and t.agent in ("", session.agent)), None)
        if tour is None:
            return "Aucun tour en cours dans cette conversation : rien n'est lancé.", True
        demande, dossier = self._demande_longue(session, texte, arguments.get("explication"))
        permission, statut, a_ouvrir = self._juger_demande(session, tour, demande)
        if statut == "hors_zone":
            return harnais._refus(demande, False, "la commande"), True
        try:
            entree = self.deps.commandes_longues.ouvrir(session.id, texte)
        except reveil.Plafond:
            return reveil.PLAFOND, True
        if entree is None:
            return "Cette commande est déjà confiée à l'interface : attends son réveil.", True
        carte = {"id": entree["id"], "statut": "a_valider" if statut == "en_attente" else "en_cours",
                 "dossier": dossier, "posee_le": time.time(), "echeance_heures": echeance,
                 **{k: permission.get(k) for k in ("commande", "commande_longueur", "explication", "motif",
                                                   "consequences", "niveau")}}
        if repetee:  # à qui et comment l'accord s'est donné : relu avant chaque essai
            carte |= {"jusqu_au_succes": True, "pour": [session.agent, session.fournisseur], "par_clic": statut == "en_attente"}
        if statut != "en_attente":
            self.deps.commandes_longues.decider(session.id, entree["id"], True)
        try:
            self.deps.magasin.poser_commande_longue(session, tour, carte)
            threading.Thread(target=self._derouler_commande_longue, daemon=True,
                             args=(session, tour, entree, carte, a_ouvrir)).start()
        except BaseException:
            self.deps.commandes_longues.fermer(entree)
            raise
        lancee = reveil.REPETEE if repetee else reveil.LANCEE
        return (f"{reveil.A_VALIDER if statut == 'en_attente' else lancee} Si elle n'a pas fini, elle sera arrêtée "
                f"au bout de {reveil.duree_en_clair(echeance)}."), False

    def _demande_longue(self, session, texte: str, explication) -> tuple[dict, str]:
        """La demande telle que le juge la lit, et le dossier d'où elle part."""
        direct = memoire.est_direct(session.fournisseur)
        dossier = (harnais.dossier_de_travail(self.deps.config.chemin_coffre, session.chantier)
                   if direct else self.deps.config.chemin_coffre)
        return harnais.demande_de_commande(texte, explication, dossier) | ({"harnais": True} if direct else {}), dossier

    def _derouler_commande_longue(self, session, tour, entree: dict, carte: dict, a_ouvrir: dict) -> None:
        """La vie d'une commande, dans son fil : accord, départ, fin, réveil."""
        depart = time.monotonic()
        clic = carte["statut"] == "a_valider"

        def publier(etat: dict) -> None:
            if not entree["oubliee"]:
                self.deps.magasin.poser_commande_longue(session, tour, etat)

        def lancer(quand: float) -> dict:
            nonlocal carte
            publier(carte := {**carte, "statut": "en_cours", "lancee_le": quand,
                              "echeance_le": quand + carte["echeance_heures"] * 3600})
            limite = time.monotonic() + carte["echeance_heures"] * 3600
            if carte.get("jusqu_au_succes"):
                return self._repeter(session, tour, entree, carte, limite)
            return self._mener_commande_longue(session, tour, entree, carte, limite, self._signal_de(session, tour, entree, carte, depart))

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
                    issue = lancer(time.time())
            else:
                issue = lancer(carte["posee_le"])
        except Exception as exc:  # noqa: BLE001 — une carte ne reste jamais « en cours » pour rien
            issue = {"statut": "non_partie", "raison": str(exc) if isinstance(
                exc, (commandes_longues.RefusCommande, isolation.RefusIsolation)) else type(exc).__name__}
        finally:
            self.deps.commandes_longues.fermer(entree)
        self._conclure_commande_longue(session, tour, entree, {**carte, **issue, "finie_le": time.time()}, depart)

    # ------------------------------------------------ RG5 : « vérifie jusqu'à »
    def _repeter(self, session, tour, entree: dict, carte: dict, limite: float, issue: dict | None = None) -> dict:
        """Un essai par minute, jamais deux à la fois, jusqu'au premier code 0. `issue` : celle
        de l'essai retrouvé après un redémarrage."""
        suivant = 0.0
        while True:
            if issue is not None:
                echoue = issue["statut"] == "interrompue" or issue["statut"] == "echeance" \
                    or issue["statut"] == "finie" and issue["code"] != 0
                if not echoue:
                    return issue
                while time.monotonic() < min(suivant, limite) and not entree["arret"]:
                    time.sleep(0.2)
                if entree["arret"]:
                    return {**issue, "statut": "arretee", "raison": entree["arret"]}
                if time.monotonic() >= limite:
                    return {**issue, "statut": "echeance", "raison": reveil.JAMAIS_REUSSIE}
                if raison := self._droit_perdu(session, tour, entree["texte"], carte):
                    return {**issue, "statut": "arretee", "raison": raison}
            suivant = time.monotonic() + reveil.PAS_VERIFICATION
            issue = self._mener_commande_longue(session, tour, entree, carte, limite, essai_max=reveil.ESSAI_MAX)

    def _droit_perdu(self, session, tour, texte: str, carte: dict) -> str:
        """Pourquoi l'essai suivant ne part pas ; vide s'il peut. Un clic vaut pour tous les
        essais, un accord d'office seulement tant qu'il se redonnerait."""
        demande, dossier = self._demande_longue(session, texte, carte.get("explication"))
        if [session.agent, session.fournisseur] != carte["pour"] or dossier != carte["dossier"]:
            return reveil.AGENT_CHANGE
        statut = self._juger_demande(session, tour, demande)[1]
        return reveil.DROITS_CHANGES if statut == "hors_zone" or statut == "en_attente" and not carte["par_clic"] else ""

    def _conclure_commande_longue(self, session, tour, entree: dict, carte: dict, depart: float,
                                  muette: bool = False) -> None:
        """L'issue au fil, puis le réveil. Ce qui permet de reprendre s'efface en dernier : une
        coupure avant recommence cette étape, et n'en perd rien."""
        donnees = self.deps.config.dossier_donnees

        def oublier() -> None:
            if entree["commande"] is not None:
                commandes_longues.oublier(entree["commande"])
            commandes_gardees.oublier(donnees, carte["id"])

        def publier(etat: dict) -> None:
            if not entree["oubliee"]:
                self.deps.magasin.poser_commande_longue(session, tour, etat)
                if etat.get("reveil"):  # il ne sera pas remis, et la carte le dit
                    oublier()

        def remis() -> None:
            self.deps.magasin.enregistrer(session)
            oublier()

        if entree["oubliee"]:
            oublier()
            return
        publier(carte)
        # Le fil garde le journal ; le réveil porte la commande entière, pas l'extrait montré.
        self._reveiller_sur_sous_agent(session.id, {
            **carte, "_posee_le": depart, "_remis": remis, "_muette": muette,
            "_message": reveil.message_de_reveil({**carte, "commande": entree["texte"]}),
            "_reveil": {"commande": carte["id"], "tache": carte.get("explication") or "", "statut": carte["statut"],
                        **({"ci": True} if carte.get("ci") else {})},
        }, publier)

    def _signal_de(self, session, tour, entree: dict, carte: dict, depart: float, muette: bool = False):
        """RG4 : ce que `commandes_longues.attendre` signale en route."""
        def signaler(signal: str) -> None:
            if signal == commandes_longues.ECHEANCE:
                # Avant l'arrêt : coupée entre les deux, l'interface dirait « interrompue ».
                commandes_gardees.marquer(self.deps.config.dossier_donnees, carte["id"], arret=signal)
                return
            if entree["oubliee"]:
                return
            silence = time.monotonic() - entree["commande"].derniere_sortie
            self.deps.magasin.poser_commande_longue(session, tour, {**carte, "silence_signale_le": time.time()})
            self._reveiller_sur_sous_agent(session.id, {
                "id": carte["id"], "_avis": True, "_posee_le": depart, "_muette": muette,
                "_perime": lambda: entree["fermee"], "_remis": lambda: self.deps.magasin.enregistrer(session),
                "_message": reveil.message_de_silence(
                    {**carte, "commande": entree["texte"], "fin": commandes_longues.fin_du_journal(entree["commande"])},
                    int(silence / 60)),
                "_reveil": {"commande": carte["id"], "tache": carte.get("explication") or "", "silence": True},
            }, lambda etat: print(f"commandes longues : {carte['id']}, avis de silence : {etat['reveil']}", file=sys.stderr))
        return signaler

    # ------------------------------------------------ RG6 : « surveille la CI »
    def _appel_surveiller_ci(self, session, arguments: dict) -> tuple[str, bool]:
        """Vérifie chez GitHub, pose la ligne au fil, et rend la main. Sans carte d'accord : il
        ne fait que lire, et la personne peut arrêter."""
        jeton = self.deps.config.github_jeton
        if not jeton:
            return surveillance_ci.SANS_JETON, True
        try:
            depot, numero, commit = surveillance_ci.verifier_demande(arguments, jeton)
        except surveillance_ci.Refus as exc:
            return f"Refusé : {exc}. Rien n'est armé.", True
        tour = next((t for t in reversed(session.tours) if not t.termine and t.agent in ("", session.agent)), None)
        if tour is None:
            return "Aucun tour en cours dans cette conversation : rien n'est armé.", True
        texte = f"CI de {depot}#{numero}, commit {commit}"
        try:
            entree = self.deps.commandes_longues.ouvrir(session.id, texte)
        except reveil.Plafond:
            return reveil.PLAFOND, True
        if entree is None:
            return surveillance_ci.DEJA, True
        self.deps.commandes_longues.decider(session.id, entree["id"], True)
        maintenant, donnees = time.time(), self.deps.config.dossier_donnees
        carte = {"id": entree["id"], "statut": "en_cours", "ci": {"depot": depot, "pr": numero, "commit": commit},
                 "commande": texte, "explication": f"PR {depot}#{numero}, commit {commit[:7]}", "posee_le": maintenant,
                 "lancee_le": maintenant, "echeance_le": maintenant + surveillance_ci.ECHEANCE * 3600}
        try:
            # L'état d'abord : sans sa carte, il s'efface au redémarrage ; l'inverse la laisserait « en cours ».
            commandes_gardees.garder(donnees, carte=carte["id"], session=session.id, tour=tour.id, texte=texte,
                                     identifiant=isolation._identifiant(donnees), ci=True)
            self.deps.magasin.poser_commande_longue(session, tour, carte)
            threading.Thread(target=self._suivre_la_ci, name="surveillance-ci", daemon=True, args=(session, tour, entree, carte)).start()
        except BaseException:
            self.deps.commandes_longues.fermer(entree)
            commandes_gardees.oublier(donnees, carte["id"])
            if any(c.get("id") == carte["id"] for c in tour.commandes_longues):
                self.deps.magasin.poser_commande_longue(session, tour, {
                    **carte, "statut": "interrompue", "raison": "la surveillance n'a pas pu démarrer", "finie_le": time.time()})
            raise
        return surveillance_ci.ARMEE, False

    def _suivre_la_ci(self, session, tour, entree: dict, carte: dict, muette: bool = False) -> None:
        """La vie d'une surveillance, dans son fil, d'ici ou après un redémarrage."""
        depart = time.monotonic()

        def montrer(texte: str) -> None:
            if not entree["oubliee"]:
                self.deps.magasin.poser_commande_longue(session, tour, {**carte, "fin": texte})

        try:
            issue = surveillance_ci.suivre(carte["ci"], self.deps.config.github_jeton, carte["lancee_le"],
                                           carte["echeance_le"], lambda: entree["arret"], montrer)
        except Exception as exc:  # noqa: BLE001 — une carte ne reste jamais « en cours » pour rien
            issue = {"statut": "interrompue", "raison": f"la surveillance a échoué ({type(exc).__name__})"}
        finally:
            self.deps.commandes_longues.fermer(entree)
        self._conclure_commande_longue(session, tour, entree, {**carte, **issue, "finie_le": time.time()}, depart, muette)

    def _reprendre_la_ci(self, session, tour, carte: dict, garde: dict) -> None:
        entree = self.deps.commandes_longues.ouvrir(session.id, garde["texte"], garde["carte"])
        self.deps.commandes_longues.decider(session.id, entree["id"], True)
        entree["arret"] = garde["arret"]
        if carte.get("finie_le"):  # réglée avant la coupure, son réveil n'était pas remis
            self.deps.commandes_longues.fermer(entree)
            self._conclure_commande_longue(session, tour, entree, carte, time.monotonic(), garde["muette"])
            return
        carte = {c: v for c, v in carte.items() if c != "raison"} | {"statut": "en_cours"}
        try:
            self.deps.magasin.poser_commande_longue(session, tour, carte)
            threading.Thread(target=self._suivre_la_ci, name="surveillance-ci", daemon=True, args=(session, tour, entree, carte, garde["muette"])).start()
        except Exception as exc:  # noqa: BLE001 — l'agent attend ce réveil : il saura qu'elle s'est arrêtée là
            self.deps.commandes_longues.fermer(entree)
            self._conclure_commande_longue(session, tour, entree, {
                **carte, "statut": "interrompue", "raison": f"la surveillance n'a pas pu reprendre ({type(exc).__name__})",
                "finie_le": time.time()}, time.monotonic(), garde["muette"])

    # ------------------------------------------------ RG3 : après un redémarrage
    def _reprendre_les_commandes(self, gardees: list[dict]) -> None:
        """Au démarrage : chaque commande gardée retrouve sa carte, son bouton et son réveil.
        Une qui échoue ne retient ni les autres ni le service."""
        for garde in gardees:
            try:
                self._reprendre_une_commande(garde)
            except Exception as exc:  # noqa: BLE001 — le service démarre quand même
                print(f"commandes longues : {garde['carte']} n'a pas pu être reprise ({type(exc).__name__})", file=sys.stderr)
                threading.Thread(target=self._abandonner_commande, args=(garde,), daemon=True).start()

    def _abandonner_commande(self, garde: dict) -> None:
        """Plus personne ne l'attend : elle s'arrête, et rien n'en reste."""
        if garde["ci"]:
            commandes_gardees.oublier(self.deps.config.dossier_donnees, garde["carte"])
            return
        commande = commandes_longues.CommandeLongue(garde["identifiant"], isolee=garde["isolee"])
        if commandes_longues.arreter(commande, "conversation disparue"):
            self._prise_de(garde)()
            commandes_longues.oublier(commande)
            commandes_gardees.oublier(self.deps.config.dossier_donnees, garde["carte"])

    def _prise_de(self, garde: dict):
        """Rouvre le réseau du bac de cette commande ; rend de quoi le refermer."""
        if not garde["pont"]:
            return lambda: None
        return harnais.rouvrir_la_prise(
            module_relais.chemin_socket(self.deps.config.dossier_donnees), garde["pont"], garde["identite"], garde["identifiant"])

    def _reprendre_une_commande(self, garde: dict) -> None:
        session = self.deps.magasin.obtenir(garde["session"])
        tour, carte = next(((t, c) for t in (session.tours if session else ()) for c in t.commandes_longues
                            if t.id == garde["tour"] and c.get("id") == garde["carte"]), (None, None))
        recus = [t.reveil for t in (session.tours if session else ())
                 if isinstance(t.reveil, dict) and t.reveil.get("commande") == garde["carte"]]
        # Un avis de silence n'est pas la remise du résultat.
        remise = carte and (carte.get("reveil") or any(not r.get("silence") for r in recus))
        if carte is None or remise:
            threading.Thread(target=self._abandonner_commande, args=(garde,), daemon=True).start()
            return
        if garde["ci"]:
            self._reprendre_la_ci(session, tour, carte, garde)
            return
        # Sans échéance gardée (un état d'avant RG4), elle repart du retour ; jamais au-delà du plafond.
        maintenant = time.monotonic()
        if not garde["limite"]:
            garde["limite"] = maintenant + reveil.ECHEANCE_DEFAUT * 3600
            commandes_gardees.marquer(self.deps.config.dossier_donnees, garde["carte"], limite=garde["limite"])
        entree = self.deps.commandes_longues.ouvrir(session.id, garde["texte"], garde["carte"])
        self.deps.commandes_longues.decider(session.id, entree["id"], True)
        commande = commandes_longues.CommandeLongue(garde["identifiant"], isolee=garde["isolee"], arret=garde["arret"])
        commande.limite = min(garde["limite"], maintenant + reveil.ECHEANCE_MAX * 3600)
        commande.derniere_sortie = maintenant - commandes_longues.silence_avant_reprise(commande)
        commande.signalee = bool(recus)
        if carte.get("jusqu_au_succes"):  # cet essai-là seul ; la répétition tient l'échéance
            commande.limite, commande.signalee = min(commande.limite, maintenant + reveil.ESSAI_MAX), True
            entree["arret"] = garde["arret"]
        self.deps.commandes_longues.attacher(entree, commande)
        finie = bool(carte.get("finie_le"))
        try:
            liberer = self._prise_de(garde)  # avant de servir : la commande attend peut-être son réseau
            if not finie:
                carte = {c: v for c, v in carte.items() if c != "raison"} | {"statut": "en_cours"}
                self.deps.magasin.poser_commande_longue(session, tour, carte)
            threading.Thread(target=self._suivre_commande_reprise, daemon=True,
                             args=(session, tour, entree, carte, garde, liberer, finie)).start()
        except BaseException:
            self.deps.commandes_longues.fermer(entree)
            raise

    def _suivre_commande_reprise(self, session, tour, entree: dict, carte: dict, garde: dict, liberer, finie: bool) -> None:
        depart = time.monotonic()
        try:
            if not finie:
                if garde["arret"]:  # demandé avant la coupure : l'ordre n'est peut-être pas parti
                    commandes_longues.arreter(entree["commande"], garde["arret"])
                repetee = carte.get("jusqu_au_succes")
                issue = commandes_longues.attendre(entree["commande"], commandes_longues.PAS_REPRISE, *(
                    () if repetee else (self._signal_de(session, tour, entree, carte, depart, garde["muette"]),)))
                issue = {"statut": issue.pop("etat"), **issue}
                poste_redemarre = garde["poste"] != commandes_gardees.demarrage_du_poste()
                if poste_redemarre and (issue["statut"] == "interrompue" or repetee and issue["code"] != 0):
                    issue |= {"statut": "interrompue", "raison": reveil.POSTE_REDEMARRE}
                elif repetee:
                    issue = self._repeter(session, tour, entree, carte, garde["limite"], issue)
                carte = {**carte, **issue, "finie_le": time.time()}
        except Exception as exc:  # noqa: BLE001 — une carte ne reste jamais « en cours » pour rien
            carte = {**carte, "statut": "interrompue", "raison": f"{reveil.SANS_SUIVI} ({type(exc).__name__})",
                     "finie_le": time.time()}
        finally:
            liberer()
            self.deps.commandes_longues.fermer(entree)
        self._conclure_commande_longue(session, tour, entree, carte, depart, garde["muette"])

    def _mener_commande_longue(self, session, tour, entree: dict, carte: dict, limite: float,
                               signaler=lambda _: None, essai_max: float = math.inf) -> dict:
        """Lance derrière les murs de cet agent, attend la fin, rend l'issue. Un essai de plus
        (`entree` porte le précédent) garde l'état déjà écrit : la personne a pu y toucher."""
        texte, donnees = entree["texte"], self.deps.config.dossier_donnees
        identifiant = isolation._identifiant(donnees)
        precedente = entree["commande"]

        def garder(**etat) -> None:
            # Avant le départ : coupée entre les deux, l'interface chercherait une unité absente,
            # jamais l'inverse, une commande que personne ne connaît.
            if precedente is not None:
                commandes_gardees.marquer(donnees, carte["id"], identifiant=identifiant, **etat)
                commandes_longues.oublier(precedente)
                return
            commandes_gardees.garder(donnees, carte=carte["id"], session=session.id, tour=tour.id,
                                     identifiant=identifiant, texte=texte, limite=limite, **etat)

        liberer = lambda: None  # noqa: E731
        if entree["arret"]:
            return {"statut": "arretee", "raison": entree["arret"]}
        try:
            if memoire.est_direct(session.fournisseur):
                version = self.deps.registre_versions.obtenir(session.version_id) if session.version_id else None
                contexte = self._contexte_terminal(
                    session, session.agent, session.fournisseur, bool(version) and version.get("acces_distant") is True,
                    commun.noms_des_agents(self.deps.config), commun.projet_de(session))
                prete = harnais.preparer(contexte, texte, identifiant)
                if isinstance(prete, str):
                    return {"statut": "non_partie", "raison": prete}
                liberer = prete.liberer
                garder(pont=prete.pont, identite=contexte.identite_relais)
                commande = commandes_longues.lancer(prete.commande, contexte.dossier, donnees, prete.env, murs=prete.murs,
                                                    identifiant=identifiant)
            else:
                utilisateur = isolation.utilisateur_de(session.agent)
                if utilisateur:
                    isolation.exiger(utilisateur, self.deps.config.chemin_coffre)
                env = {k: v for k, v in os.environ.items() if k in _ENV_SESSION}
                garder(isolee=bool(utilisateur))
                commande = commandes_longues.lancer(texte, carte["dossier"], donnees, {**env, "TERM": "dumb"},
                                                    utilisateur=utilisateur, identifiant=identifiant)
            commande.limite = min(limite, time.monotonic() + essai_max)
            if raison := self.deps.commandes_longues.attacher(entree, commande):
                commandes_longues.arreter(commande, raison)
            issue = commandes_longues.attendre(commande, signaler=signaler)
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
            commandes_gardees.marquer(self.deps.config.dossier_donnees, identifiant, arret="arrêtée par la personne")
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
