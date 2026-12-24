"""Les sessions d'agents : création, tours, permissions, délégation, flux
SSE, et l'état que l'interface affiche.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import queue
import threading
import time
import traceback
import urllib.parse
from typing import Callable
from .. import pieces_jointes as module_pieces_jointes
from .. import rattachement as module_rattachement
from .. import arbitre_reseau, bornes, boucle as module_boucle, chantiers, etats, client_mcp, courrier, ligne_de_tour, limites, contexte, delegation as delegation_module, ecritures, equipes, harnais, memoire, mcp, niveaux as module_niveaux, ntfy, permissions, registre, relais as module_relais, ssh_admin as module_ssh_admin, reserve_acp, sous_agents, versions as module_versions, vault
from .commun import CorpsInvalide
from ..providers.base import FournisseurInjoignable, FournisseurMalConfigure
from ..session import CarnetDejaPris, FilOccupe, MagasinDeSessions, Session
from . import commun
from .commun import DELAI_ARRET, RefusHttp, _agent_equipe_json, _mcp_de_version_detail, _projet_du_carnet, modele_local, version_de_ligne, zones_de_lecture


def _borner_mcp(valides: list, demandes: list | None) -> list:
    """Tranche 4b-b : le champ `mcp` d'un ticket ne fait que restreindre les
    MCP de la version — jamais en ajouter. `None` (champ absent) : tout."""
    if demandes is None:
        return valides
    return [serveur for serveur in valides if serveur.nom in demandes]


def _liste_de_noms(valeur) -> list[str] | None:
    """Une liste de chaînes, ou None si le champ est absent ou mal formé."""
    if isinstance(valeur, list) and all(isinstance(v, str) for v in valeur):
        return valeur
    return None


def reveil_en_attente(reveils, id_session: str) -> bool:
    """Reste-t-il un compte rendu à dérouler pour cette conversation ?

    Lu sous la serrure de la file : entre le moment où le fil de réveil vient
    de rendre un tour et celui où il regarde s'il en reste un, un compte rendu
    peut arriver — il ne doit pas être annoncé comme une fin de chaîne.
    """
    with reveils.verrou:
        return bool(reveils.file.get(id_session))


def titre_de_fin(tour, autoriser_delegation: bool,
                 reveils_en_attente: bool = False) -> str:
    """Le titre de l'annonce de fin de tour, ou "" s'il n'y a rien à annoncer.

    Le tour **venu de la personne** s'annonce toujours (« tour terminé », ou
    « tour en échec » s'il a échoué).

    Un tour **délégué** reste muet : une boucle d'équipe en enchaîne jusqu'à
    vingt (M1b) et aura sa propre annonce de fin — un téléphone qui sonne vingt
    fois par tâche ne sert plus à rien.

    Un tour de **réveil** (le compte rendu d'un sous-agent) ne parle qu'à la
    fin de sa chaîne : « suite terminée » — ou « suite en échec » — quand plus
    aucun compte rendu n'attend pour sa conversation, muet tant qu'il en reste
    un, puisque le suivant finira par le dire.
    """
    if not autoriser_delegation:
        return ""
    if tour.reveil is not None:
        if reveils_en_attente:
            return ""
        return "suite en échec" if tour.erreur else "suite terminée"
    return "tour en échec" if tour.erreur else "tour terminé"




def _fermer_apres(flux, boite):
    """Les morceaux du tour, puis les serveurs MCP fermés — même arrêté."""
    try:
        yield from flux
    finally:
        boite.fermer()


class SessionsMixin:
    """Les sessions d'agents : création, tours, permissions, délégation, flux"""

    def _post_piece_jointe(self, id_session: str) -> None:
        """Une pièce jointe (2026-12-13) : vérifiée (liste fermée, premiers
        octets, 20 Mo), rangée — `documents/` du projet pour un chantier,
        dossier de données sinon —, commitée seule dans le coffre. Rend le
        chemin absolu, que la page ajoute au message."""
        # La connexion ne survit pas à un envoi (relecture #328) : un corps plus
        # long que sa longueur annoncée ne devient pas la requête suivante. Le
        # serveur parle HTTP/1.0 et ferme déjà ; ceci tient si cela change.
        self.close_connection = True
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        try:
            nom = urllib.parse.unquote(self.headers.get("X-Nom-Fichier", ""))
            octets = self._corps_brut(module_pieces_jointes.TAILLE_MAX)
        except CorpsInvalide as exc:
            if "trop gros" in str(exc):
                self._json(413, {"erreur": "Fichier trop gros : 20 Mo au plus."})
            else:
                self._json(400, {"erreur": f"Envoi illisible : {exc}."})
            return
        try:
            module_pieces_jointes.verifier(nom, octets)
            coffre = self.deps.config.chemin_coffre
            dossier, dans_coffre = module_pieces_jointes.dossier_de_rangement(
                coffre, self.deps.config.dossier_donnees, session)
            chemin = module_pieces_jointes.ranger(dossier, nom, octets)
        except module_pieces_jointes.PieceRefusee as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except OSError as exc:
            self._json(500, {"erreur": f"Le fichier n'a pas pu être rangé : {exc.strerror or exc}."})
            return
        reponse = {"chemin": chemin, "commit": ""}
        if dans_coffre:
            relatif = os.path.relpath(chemin, os.path.realpath(coffre))
            try:
                reponse["commit"] = ligne_de_tour.commiter_ecriture(
                    coffre, [chemin], f"obsia-ui : pièce jointe — {relatif}", cible=chemin, attendu=octets)
            except ligne_de_tour.LigneRefusee as exc:
                reponse["avis"] = f"Fichier rangé, non commité : {exc}."
            try:
                ecritures.journaliser(os.path.realpath(coffre), f"interface : pièce jointe rangée — {relatif}")
            except OSError:
                pass
        self._json(201, reponse)

    def _get_sessions(self, chemin: str, morceaux: list[str]) -> None:
        donnees = self.deps.config.dossier_donnees
        lus = etats.lus(donnees).tous()
        toutes = self.deps.magasin.lister()
        # M6 (US-107) : une conversation dont le carnet est clos a sa section.
        clos = chantiers.carnets_clos(self.deps.config.chemin_coffre, [s.chantier for s in toutes if s.chantier])
        sessions = []
        for s in toutes:
            # M1b-4 : un bilan de boucle attend la personne.
            bilan = module_boucle.bilans(donnees).obtenir(s.id) is not None
            boucle = module_boucle.REGISTRE.obtenir(s.id)
            sessions.append({
                "id": s.id, "nom": s.nom, "agent": s.agent, "modele": s.modele,
                "fournisseur": s.fournisseur, "cree": s.cree, "version": s.version,
                "chantier": s.chantier, "carnet_clos": s.chantier in clos, "bilan_en_attente": bilan,
                # M2 (US-101) : le symbole du menu, le plus urgent.
                "etat": etats.etat_de_conversation(
                    s, self.deps.magasin.tours_en_vol_ids(s.id), lu=lus.get(s.id, ""), bilan=bilan,
                    phase_boucle=boucle.phase if boucle else None,
                    carte_reseau=self.deps.magasin.carte_reseau_attend(s)),
            })
        self._json(200, {"sessions": sessions})
        return

    def _post_lu(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """M2 (US-102) : un écran a montré ce tour — il est lu sur tous."""
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        id_tour = corps.get("tour")
        tour = next((t for t in session.tours if t.id == id_tour), None)
        if tour is None:
            self._json(400, {"erreur": "tour inconnu dans cette conversation", "code": "tour_inconnu"})
            return
        # Relecture #349, n° 4 : un tour en vol n'est pas lu — son échec à venir
        # ne s'afficherait sur aucun appareil.
        if not tour.termine or tour.id in self.deps.magasin.tours_en_vol_ids(session.id):
            self._json(400, {"erreur": "ce tour n'est pas fini", "code": "tour_en_cours"})
            return
        try:
            lu = etats.lus(self.deps.config.dossier_donnees).marquer(session, id_tour)
        except ValueError:  # le fil a été remis à zéro entre-temps
            self._json(400, {"erreur": "tour inconnu dans cette conversation", "code": "tour_inconnu"})
            return
        except OSError:
            self._json(503, {"erreur": "le registre du « lu » ne se lit pas"})
            return
        self._json(200, {"lu": lu})

    def _get_session(self, chemin: str, morceaux: list[str]) -> None:
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        self._json(200, self._session_json(session))
        return

    def _get_flux_session(self, chemin: str, morceaux: list[str]) -> None:
        self._flux_sse(self.deps.magasin, morceaux[1])
        return

    def _session_json(self, session: Session) -> dict:
        """L'état d'une session tel que l'interface le reçoit — **une seule
        forme, pour tous les chemins qui en envoient une**.

        Pourquoi une fonction plutôt que `session.vers_dict()` semé dans les
        routes : la session ne sait pas ce que le **coffre** dit de ses agents,
        et c'est exactement ce que la phase 9 fait voir (« chaque agent de
        l'équipe est visible avec son état », US-19 : « un agent absent du
        coffre est nommé comme manquant »). Deux formes d'un même état, c'est
        une qui se corrige un jour et l'autre qui reste fausse.

        La présence est **relue du coffre à chaque appel**, jamais rangée dans
        la session : un agent retiré pendant que la session est ouverte doit
        apparaître manquant au rendu suivant, sans rien redémarrer — même règle
        que les chantiers et les équipes (« ce qu'un agent vient d'écrire se
        montre », et ici : ce qui disparaît du coffre se voit).
        """
        etat = session.vers_dict()
        # R1 : la reprise d'un relais (jusqu'à 12 000 caractères et le carnet)
        # reste au serveur ; la page sait seulement qu'un relais attend.
        etat["relais_attendu"] = bool(etat.pop("relais_en_attente", ""))
        etat.pop("relais_depuis", None)
        for t_json in etat.get("tours", []):
            t_json.pop("reprise", None)
        # Tranche 1 (équipe par tickets) : chaque tour porte le statut de son
        # compte rendu, pour les membres suivants (un tour sans agent est
        # étiqueté avec l'agent de la session, pas perdu). Un tour en vol
        # publie « en_cours » (état transitoire, hors STATUTS_FINAUX), pas
        # « interrompu » — réservé à un tour abandonné en mémoire (le
        # redémarrage réécrit de toute façon le tour en erreur).
        ids_en_vol = self.deps.magasin.tours_en_vol_ids(session.id)
        for t, t_json in zip(session.tours, etat.get("tours", [])):
            t_json["statut"] = sous_agents.statut_affiche(t, ids_en_vol)
            if not t_json.get("agent"):
                t_json["agent"] = session.agent
        etat["presence_agents"] = self._presence_des_agents(session)
        etat["usage_contexte"] = self._usage_du_contexte(session)
        etat["modele_local"] = modele_local(self.deps.config, session.fournisseur)
        # Calculé contre la version telle qu'elle est maintenant (relecture M1, n° 3).
        try:
            version = self.deps.registre_versions.obtenir(session.version_id) if session.version_id else None
        except module_versions.VersionsIllisibles:
            version = None
        etat["moteur_libre"] = module_versions.moteur_libre(
            session.fournisseur, session.modele, session.modele_outil, version)
        # Lecture pure : une boucle relue au carnet se montre, sans être installée.
        boucle = module_boucle.REGISTRE.obtenir(session.id) or self._boucle_restauree(session, installer=False)
        etat["boucle"] = boucle.vue() if boucle else None
        bilan = module_boucle.bilans(self.deps.config.dossier_donnees).obtenir(session.id)
        etat["bilan_en_attente"] = bilan["texte"] if bilan else None
        return etat

    def _flux_sse(self, magasin: MagasinDeSessions, id_session: str) -> None:
        session = magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")  # cf. AIo — traverse un proxy sans tampon
        self.end_headers()

        # snapshot immédiat : un appareil qui rejoint en cours de route
        # voit l'état déjà là, pas seulement les prochains morceaux (US-4).
        # Même projection que la lecture et le rappel : l'instantané d'un
        # appareil n'a pas à en dire moins que le reste (phase 9).
        self._envoyer_evenement(self._session_json(session))

        q = magasin.abonner(id_session)
        try:
            while True:
                try:
                    evenement = q.get(timeout=15)
                except queue.Empty:
                    # Un battement **nommé** (2026-11-18) : un commentaire `: ping`
                    # gardait la connexion mais n'atteignait jamais la page, qui
                    # ne pouvait donc pas voir un flux mort. `event: ping` ne
                    # passe pas par `onmessage` : il ne relit rien, il rassure.
                    self.wfile.write(b"event: ping\ndata: {}\n\n")
                    self.wfile.flush()
                    continue
                self._envoyer_evenement(evenement)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            magasin.desabonner(id_session, q)

    def _envoyer_evenement(self, contenu: dict) -> None:
        donnee = json.dumps(contenu, ensure_ascii=False)
        self.wfile.write(f"data: {donnee}\n\n".encode("utf-8"))
        self.wfile.flush()

    def _post_sessions(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        try:
            session = self._creer_session(corps)
        except RefusHttp as refus:
            self._json(refus.statut, refus.corps)
            return
        except CarnetDejaPris as pris:
            # US-104 (M3) : une conversation par carnet — la demande amène à
            # l'existante (200), rien n'est créé ; `existante` dit à la page de
            # ne pas y envoyer l'amorce d'un premier tour.
            self._json(200, {**self._session_json(pris.session), "existante": True})
            return
        self._json(201, self._session_json(session))

    def _creer_session(self, corps: dict) -> Session:
        """Crée la session que `corps` désigne, ou lève `RefusHttp`.

        Le chemin unique de création : `POST /sessions` et `POST /demandes`
        (T4-2) le partagent — aucune des deux routes n'en a une copie.
        """
        # Une **équipe rappelée** (phase 8) range une session telle qu'elle
        # a été enregistrée : ses agents, leurs fournisseurs et modèles,
        # dans l'ordre, sur le chantier qu'elle vise. L'équipe **fait
        # foi** : ce qu'une requête proposerait en plus (`agent`,
        # `fournisseur`, `modele`, `chantier`) ne la corrige pas. Pour la
        # modifier, on corrige son fichier dans le coffre, puis on la
        # rappelle (DESIGN.md §12 : « Pour la modifier, on corrige le
        # fichier, puis on la rappelle. ») — rien ici ne le fait à votre
        # place.
        nom_equipe = corps.get("equipe")
        if nom_equipe is not None:
            # Un nom porté par deux fichiers ne se rappelle pas : on ne
            # choisit pas à la place de l'auteur du coffre. Rendre la
            # première par ordre alphabétique rappellerait **une équipe en
            # croyant en rappeler une autre**, en 201 et sans un mot —
            # l'erreur la plus coûteuse, parce qu'elle a l'air de marcher.
            try:
                equipe = (
                    equipes.resoudre(self.deps.config.chemin_coffre, nom_equipe)
                    if isinstance(nom_equipe, str)
                    else None
                )
            except equipes.EquipeAmbigue as exc:
                raise RefusHttp(400, {"erreur": str(exc)})
            if equipe is None:
                raise RefusHttp(
                    400,
                    {
                        "erreur": (
                            f"Équipe inconnue : {nom_equipe!r}. L'interface "
                            "ne propose que les équipes du coffre."
                        )
                    },
                )
            # Chaque agent de l'équipe doit exister dans le coffre, et
            # c'est **ici** qu'on s'en assure — pas au premier tour.
            # Les agents parlent chacun leur tour : un agent renommé ou
            # supprimé ne fait pas échouer le rappel, il fait mourir la
            # session **plus tard**, quand vient son tour — et sans
            # réponse HTTP, donc sans rien à montrer à l'écran. On refuse
            # d'emblée, en nommant le fautif : c'est une ligne du fichier
            # d'équipe qu'il faut corriger, et on dit laquelle.
            membres = []
            version_du_gestionnaire = None
            for a in equipe.agents:
                # Une ligne `version:<nom>` se résout ici, au rappel : une
                # version introuvable ne ferait mourir la session qu'au tour
                # du membre, sans rien à montrer (même raison que l'agent).
                version = None
                if a.version:
                    try:
                        version = version_de_ligne(self.deps.registre_versions, a.version)
                    except module_versions.VersionsIllisibles as exc:
                        # Le fichier est en cause, pas la ligne : on le dit en
                        # nommant l'équipe, comme le panneau Agents (500).
                        raise RefusHttp(500, {"erreur": f"Équipe « {equipe.nom} » : {exc}"}) from exc
                    if version is None:
                        raise RefusHttp(400, {"erreur": (
                            f"Équipe « {equipe.nom} » : la version « {a.version} » n'existe pas au panneau "
                            "Agents. Corrigez la ligne dans le fichier de l'équipe, ou créez la version.")})
                    if version.get("catalogue") == "sous-agent":
                        raise RefusHttp(400, {"erreur": (
                            f"Équipe « {equipe.nom} » : la version « {version['nom']} » est une version de "
                            "sous-agent ; une ligne d'équipe nomme une version d'agent.")})
                    if not self._outil_valide(version["outil"]):
                        raise RefusHttp(400, {"erreur": (
                            f"Équipe « {equipe.nom} » : la version « {version['nom']} » vise un outil qui n'est "
                            f"plus disponible sur cette machine (« {version['outil']} »).")})
                membre = _agent_equipe_json(a, version)
                if not membres:
                    version_du_gestionnaire = version
                membres.append(membre)
                if membre["fournisseur"] == "ollama":
                    # US-80 : refusé ici, en nommant la ligne, plutôt qu'à
                    # chaque tour (relecture PR #98, BLOQUANT).
                    raise RefusHttp(400, {"erreur": (
                        f"Équipe « {equipe.nom} » : la ligne de « {membre['agent']} » vise Ollama, qui n'est "
                        "plus pris en charge. Corrigez son fournisseur dans le fichier de l'équipe "
                        "(openai_compat ou acp).")})
                try:
                    vault.lire_agent(self.deps.config.chemin_coffre, membre["agent"])
                except vault.AgentIntrouvable as exc:
                    raise RefusHttp(400, {"erreur": f"Équipe « {equipe.nom} » : {exc}"})
                except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                    # Le coffre ne se lit pas : ce n'est pas une faute de
                    # la requête (400), c'est une panne côté coffre (500)
                    # — et la réponse nomme le fichier à corriger.
                    raise RefusHttp(500, {"erreur": f"Équipe « {equipe.nom} » : {exc}"})
            premier = membres[0]  # le fil s'ouvre sur le premier de l'ordre
            # Le premier est le gestionnaire : sa version devient celle de la
            # session — ses MCP, son harnais, le modèle de son pont, et son
            # niveau, qui juge les tours de tous les membres (le niveau des
            # versions des membres ne compte pas en équipe). Une première
            # ligne de l'ancienne forme laisse la session sans version, au
            # niveau prudent, comme avant.
            reglages = {}
            if version_du_gestionnaire is not None:
                reglages = {
                    "version": version_du_gestionnaire["nom"],
                    "modele_outil": module_versions.vers_session(version_du_gestionnaire)[2],
                    "version_id": version_du_gestionnaire["id"],
                    "niveau": version_du_gestionnaire.get("niveau", "prudent"),
                }
            session = self.deps.magasin.creer(
                premier["agent"],
                premier["fournisseur"],
                premier["modele"],
                chantier=equipe.chantier,
                # US-77 : le projet du chantier de l'équipe nomme aussi la
                # conversation (relecture PR #97, FAIBLE 1).
                projet=_projet_du_carnet(self.deps.config.chemin_coffre, equipe.chantier),
                equipe={
                    "nom": equipe.nom,
                    "agents": membres,
                },
                **reglages,
            )
            return session

        # Une **version** d'agent (tranche E) apporte tout : l'agent de
        # base, l'outil et le modèle. Elle fait foi, comme une équipe.
        id_version = corps.get("version")
        # Un fil neuf sans rien de désigné s'ouvre sur la version par
        # défaut, si l'utilisateur en a choisi une (US-59).
        if id_version is None and not any(
            k in corps for k in ("agent", "chantier", "equipe", "fournisseur", "modele")
        ):
            id_version = self.deps.registre_versions.defaut() or None
        if id_version is not None:
            version = self.deps.registre_versions.obtenir(id_version) if isinstance(id_version, str) else None
            if version is None:
                raise RefusHttp(400, {"erreur": "Version d'agent inconnue : elle a peut-être été supprimée du panneau Agents."})
            if version.get("catalogue") == "sous-agent":
                raise RefusHttp(400, {"erreur": (
                    f"La version « {version['nom']} » est une version de sous-agent : elle ne peut pas "
                    "ouvrir de conversation. Choisissez une version d'agent.")})
            try:
                vault.lire_agent(self.deps.config.chemin_coffre, version["agent"])
            except vault.AgentIntrouvable:
                raise RefusHttp(400, {"erreur": (
                    f"La version « {version['nom']} » est orpheline : l'agent « {version['agent']} » "
                    "n'est plus déclaré par le coffre. Elle reste au panneau Agents, où vous pouvez lui réaffecter un agent déclaré, ou la supprimer.")})
            except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
                raise RefusHttp(500, {"erreur": str(exc)})
            # L'outil aussi peut avoir disparu — un fournisseur supprimé, un
            # pont désinstallé : refusé ici en le disant, plutôt qu'un 201
            # suivi d'un premier tour en échec (relecture de la PR #67).
            if not self._outil_valide(version["outil"]):
                raise RefusHttp(400, {"erreur": (
                    f"La version « {version['nom']} » vise un outil qui n'est plus disponible sur "
                    f"cette machine (« {version['outil']} »). Corrigez-la ou supprimez-la au panneau Agents.")})
            # Choix agent/version (2026-12-04) : une version désignée avec un
            # chantier s'y rattache — c'est ainsi qu'un carnet ouvert avec le
            # mauvais agent se reprend sur un autre. Le chantier se résout
            # comme plus bas : ce qui n'est pas un carnet en cours est refusé.
            chantier_version = None
            identifiant = corps.get("chantier")
            if identifiant not in (None, ""):
                if isinstance(identifiant, str):
                    chantier_version = chantiers.resoudre(self.deps.config.chemin_coffre, identifiant)
                if chantier_version is None:
                    raise RefusHttp(400, {"erreur": (
                        f"Chantier inconnu : {identifiant!r}. L'interface "
                        "ne propose que les chantiers en cours du coffre.")})
            projet = self._projet_demande(corps, bool(chantier_version))
            fournisseur, modele, modele_outil = module_versions.vers_session(version)
            session = self.deps.magasin.creer(
                version["agent"], fournisseur, modele,
                chantier=chantier_version.carnet if chantier_version else "",
                projet=chantier_version.nom if chantier_version else projet,
                version=version["nom"], modele_outil=modele_outil,
                version_id=version["id"], niveau=version.get("niveau", "prudent"),
            )
            return session

        # Le chantier, s'il est donné, apporte l'**agent** — lu dans le
        # carnet, donc sans qu'on ait à le nommer (US-3). Il est
        # identifié par son carnet, l'un des carnets en cours du coffre
        # — y compris ceux que /chantiers replie sous leur projet
        # (US-88) : ce qui n'est pas un carnet en cours ne résout rien.
        #
        # Le dossier de travail, lui, ne se déduit **pas** du chantier :
        # il reste la racine du coffre, où vit le cerveau de l'agent
        # (cf. `_construire_fournisseur`). Rien, dans une requête, ne le
        # désigne — et l'US-4 porte sur le geste de l'utilisateur, pas sur
        # la portée du dossier.
        identifiant = corps.get("chantier")
        chantier = None
        if identifiant is not None:
            if isinstance(identifiant, str):
                chantier = chantiers.resoudre(self.deps.config.chemin_coffre, identifiant)
            if chantier is None:
                raise RefusHttp(
                    400,
                    {
                        "erreur": (
                            f"Chantier inconnu : {identifiant!r}. L'interface "
                            "ne propose que les chantiers en cours du coffre."
                        )
                    },
                )
        projet = self._projet_demande(corps, bool(chantier))
        agent = corps.get("agent") or (chantier.agent if chantier else "assistant")
        # US-72 (phase 24, tranche E6) : le fournisseur par défaut à la
        # création d'une session sans version est openai_compat (llama-swap
        # en local), pas ollama. Ce défaut ne s'applique que quand aucune
        # version par défaut n'a été choisie (US-59) : une version par
        # défaut reste prioritaire, c'est un choix explicite de
        # l'utilisateur. `or` plutôt que `.get(clé, défaut)` : un client
        # qui envoie explicitement `"fournisseur": null` retombe sur le
        # défaut au lieu de créer une session au fournisseur nul.
        fournisseur = corps.get("fournisseur") or "openai_compat"
        # Plus de modèle écrit en dur (phase 18) : vide, il sera le
        # premier que le serveur annonce, cherché au premier tour —
        # créer une session ne dépend pas d'un serveur qui répond.
        modele = (corps.get("modele") or "").strip()
        if fournisseur == "ollama":
            # US-80 (phase 27) : plus de session neuve sur Ollama.
            raise RefusHttp(400, {"erreur": "Ollama n'est plus pris en charge : choisissez opencode (ACP) ou l'API compatible OpenAI (llama-swap)."})
        if fournisseur == "acp" and not modele:
            # Pour ACP, le « modèle » est le nom de l'agent à lancer : sans
            # lui, il n'y a rien à lancer (relecture de la PR #57, n°2).
            raise RefusHttp(400, {"erreur": "Un agent en ligne de commande se lance par son nom : choisissez-le dans la liste (claude, vibe, opencode…)."})
        try:
            vault.lire_agent(self.deps.config.chemin_coffre, agent)
        except vault.AgentIntrouvable as exc:
            raise RefusHttp(400, {"erreur": str(exc)})
        except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            raise RefusHttp(500, {"erreur": str(exc)})
        # US-81 (phase 27) : une conversation de chantier, sans rien de
        # désigné, part sur une version de l'agent du carnet — sa version
        # étoilée (défaut par agent, 2026-12-10), sinon la version
        # par défaut si elle est de cet agent, sinon la première de cet
        # agent dont l'outil est disponible. Sans version, elle part comme
        # avant, et la page le dit.
        version = None
        # 2026-11-25 : un agent choisi à l'ouverture depuis le carnet garde
        # la version de **cet** agent ; seul un fournisseur ou un modèle
        # imposés s'en passent.
        if chantier and not any(k in corps for k in ("fournisseur", "modele")):
            version = self._version_pour_agent(agent)
        if version is not None:
            fournisseur, modele, modele_outil = module_versions.vers_session(version)
            session = self.deps.magasin.creer(
                agent, fournisseur, modele,
                chantier=chantier.carnet, projet=chantier.nom,
                version=version["nom"], modele_outil=modele_outil, version_id=version["id"],
                niveau=version.get("niveau", "prudent"),
            )
        else:
            session = self.deps.magasin.creer(
                agent,
                fournisseur,
                modele,
                chantier=chantier.carnet if chantier else "",
                projet=chantier.nom if chantier else projet,
            )
        return session

    def _projet_demande(self, corps: dict, avec_chantier: bool) -> str:
        """US-106 (M5) : le projet où naît une conversation sans carnet — un
        projet du coffre, par son nom. Un chantier porte déjà son projet : les
        deux ensemble se refusent ; un nom qui n'est pas (ou plus) un projet
        aussi, renommé entre deux affichages compris."""
        projet = corps.get("projet")
        if projet in (None, ""):
            return ""
        if avec_chantier:
            raise RefusHttp(400, {"erreur": "Un projet ou un chantier, pas les deux : le chantier porte déjà son projet."})
        if not isinstance(projet, str) or projet not in chantiers.projets(self.deps.config.chemin_coffre):
            raise RefusHttp(400, {"erreur": (
                f"Projet inconnu : {projet!r}. Il a peut-être été renommé ou déplacé : "
                "la liste des projets en attente va se relire.")})
        return projet

    def _demarrer_tour(self, id_session: str, instruction: str) -> None:
        try:
            session, tour, agent = self._preparer_tour(id_session, instruction)
        except RefusHttp as refus:
            self._json(refus.statut, refus.corps)
            return
        self._json(202, {"tour": {"instruction": instruction}})
        self._lancer_tour(session, tour, agent)

    def _preparer_tour(self, id_session: str, instruction: str):
        """Valide et crée le tour de la personne, ou lève `RefusHttp` —
        sans répondre : `POST /sessions/<id>/tours` et `POST /demandes`
        (T4-2) le partagent. Rend `(session, tour, agent)` pour `_lancer_tour`."""
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            raise RefusHttp(404, {"erreur": "session introuvable"})
        if not instruction.strip():
            raise RefusHttp(400, {"erreur": "instruction vide"})

        # L'agent qui parle est celui de la session (un tour délégué, lui,
        # passe par `_executer_tour` avec le sien). On le résout **avant**
        # de créer le tour, et non après : un agent disparu du coffre entre
        # la création de la session et ce tour doit se voir ici, en 400 —
        # et ne rien laisser derrière lui. Résoudre après coup faisait
        # remonter `AgentIntrouvable` hors de `do_POST` : la connexion se
        # fermait sans réponse, l'écran ne montrait rien, et un tour
        # attendait dans la session un résultat qui n'arriverait jamais.
        try:
            agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
        except vault.AgentIntrouvable as exc:
            raise RefusHttp(400, {"erreur": str(exc)})
        except (vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            # Un fichier mal formé ne dit pas que l'agent n'existe pas, il
            # dit que **le coffre ne se lit pas** : la requête n'y est pour
            # rien, donc 500 — et la réponse nomme le fichier fautif, seul
            # moyen pour son auteur de savoir quoi corriger.
            raise RefusHttp(500, {"erreur": str(exc)})

        # Phase 23 : un tour à la fois par conversation — un second lancé
        # pendant le premier ouvrirait un second pont pour la même session.
        try:
            tour = self.deps.magasin.demarrer_tour(session, instruction, seul=True)
        except FilOccupe:
            raise RefusHttp(409, {"erreur": (
                "Un message est encore en cours dans cette conversation : "
                "attendez sa réponse avant d'en envoyer un autre.")})
        return session, tour, agent

    def _post_boucle(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """M1b : ouvre la boucle d'équipe — le gestionnaire rédige le plan.

        Le tour du gestionnaire tourne sans délégation par bloc : dans la
        boucle, le registre est le seul ticket (garde-fou 6). Rien ne part
        vers un membre avant l'accord de la personne sur le plan.
        """
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        demande = corps.get("demande")
        if not isinstance(demande, str) or not demande.strip():
            self._json(400, {"erreur": "demande vide", "code": "demande_vide"})
            return
        membres = [a.get("agent") for a in (session.equipe or {}).get("agents", [])]
        if not [m for m in membres if m and m != session.agent]:
            self._json(409, {"erreur": "une boucle demande une équipe d'au moins un membre", "code": "sans_equipe"})
            return
        if not session.chantier:
            # Le plan approuvé s'écrit au carnet : sans chantier, une boucle
            # resterait en revue sans issue (relecture M1b, point 1).
            self._json(409, {"erreur": "une boucle écrit au carnet : la session ne sert aucun chantier",
                             "code": "sans_chantier"})
            return
        try:
            agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
        except vault.AgentIntrouvable as exc:
            self._json(400, {"erreur": str(exc)})
            return
        # M2-3 : une boucle suspendue se reprend ou s'abandonne d'abord ; et un
        # carnet ne porte qu'une boucle ouverte à la fois — c'est ce qui rend la
        # relecture au carnet décidable.
        if module_boucle.REGISTRE.obtenir(session.id) is None and self._boucle_restauree(session, installer=False):
            self._json(409, {"erreur": "une boucle suspendue attend : la reprendre ou l'abandonner d'abord",
                             "code": "boucle_suspendue"})
            return
        autre = self._autre_boucle_sur_le_carnet(session)
        if autre is not None:
            self._json(409, {"erreur": f"une autre conversation conduit déjà une boucle sur ce carnet ({autre.id})",
                             "code": "carnet_occupe"})
            return
        boucle = module_boucle.REGISTRE.ouvrir(session.id, demande.strip())
        if boucle is None:
            self._json(409, {"erreur": "une boucle est déjà ouverte", "code": "boucle_ouverte"})
            return
        try:
            tour = self.deps.magasin.demarrer_tour(
                session, module_boucle.consigne_du_plan(boucle.demande), seul=True,
                affichage={"qui": "vous", "texte": boucle.demande})
        except FilOccupe:
            module_boucle.REGISTRE.oublier(session.id)
            self._json(409, {"erreur": "un message est encore en cours", "code": "fil_occupe"})
            return
        # Une origine restée d'une boucle précédente ne vaut pas pour celle-ci.
        if session.boucle_origine:
            self.deps.magasin.poser_origine(session, {})
        # Les repères d'une boucle précédente ne coupent pas le fil de celle-ci —
        # vidés une fois le tour parti seulement (un refus les laisse intacts).
        if session.debut_membres:
            self.deps.magasin.oublier_reperes(session)
        boucle.tour, boucle.depart = tour.id, time.monotonic()
        self._json(202, {"boucle": boucle.vue()})
        self._personne_a_agi(session.id)
        self._executer_tour(session, tour, agent, session.fournisseur, session.modele,
                            autoriser_delegation=False, modele_outil=session.modele_outil)

    def _boucle_apres_tour(self, session, tour) -> None:
        """Un tour vient de finir : la boucle de la session avance s'il était le sien.

        En phase `plan`, le plan attend la revue. En phase `en_cours` : après
        le gestionnaire, `boucle.decider` tranche (ticket, seconde demande,
        fin, arrêt) ; après un membre, le gestionnaire est relancé. Tout tour
        de la boucle tourne sans délégation par bloc (garde-fou 6).
        """
        boucle = module_boucle.REGISTRE.obtenir(session.id)
        if boucle is None or boucle.tour != tour.id:
            return
        with self.deps.reveils.verrou:
            arret = self.deps.reveils.arrets.get(session.id, 0.0)
        # Un arrêt cliqué entre deux tours, ou juste avant la fin de celui-ci,
        # ne laisse pas repartir la boucle (relecture M1b, point 2).
        arrete = tour.arrete or arret > boucle.depart
        if arrete or tour.erreur or (boucle.phase == module_boucle.PLAN and not tour.reponse):
            # La trace du tour interrompu ; si elle est refusée, c'est sa cause qui
            # reste (relecture M2-1, point 5), jamais un arrêt prêté à la personne.
            if boucle.phase == module_boucle.EN_COURS and not self._boucle_ligne_de_tour(session, boucle, tour):
                return
            boucle.phase = module_boucle.ARRETEE
            boucle.cause = "arrêtée par la personne" if arrete else (
                tour.erreur or "le gestionnaire n'a rendu aucun plan")
            return
        if boucle.phase == module_boucle.PLAN:
            # Un replan (M2-2) suit un registre déjà au carnet : il a sa ligne,
            # pour que le nombre de remises se relise au carnet à la reprise.
            if (boucle.remises or boucle.reprise) and not self._boucle_ligne_de_tour(session, boucle, tour):
                return
            boucle.phase, boucle.plan = module_boucle.REVUE, tour.reponse
            return
        if boucle.phase != module_boucle.EN_COURS:
            return
        if (tour.agent or session.agent) != session.agent:
            if not self._boucle_ligne_de_tour(session, boucle, tour):
                return
            # M3 : le registre se rend outils interdits ; la part du gestionnaire
            # se fait d'abord, dans un tour de travail libre (essai du 2026-11-20).
            boucle.travail = True
            self._boucle_tour_du_gestionnaire(
                session, boucle, module_boucle.consigne_de_travail(boucle.demande, tour.agent),
                f"« {tour.agent} » a rendu son compte rendu : au gestionnaire de faire sa part.")
            return
        if boucle.travail:
            # M3 : le travail fait, le registre suit, schéma imposé. Le travail
            # n'a pas de ligne : sa trace est le registre qu'il précède.
            boucle.travail = False
            self._boucle_tour_du_gestionnaire(
                session, boucle, module_boucle.consigne_de_progression(boucle.demande),
                "Registre de progression demandé.", registre_attendu=True)
            return
        membres = {a.get("agent"): a for a in (session.equipe or {}).get("agents", []) if a.get("agent")}
        try:
            schema = registre.charger_schema(self.deps.config.chemin_coffre)
        except (registre.SchemaIntrouvable, ValueError) as exc:
            boucle.phase, boucle.cause = module_boucle.ARRETEE, f"schéma du registre inutilisable : {exc}"
            return
        decision = module_boucle.decider(tour.reponse or "", schema,
                                         [m for m in membres if m != session.agent], session.agent, boucle.etat,
                                         limite=self.deps.config.boucle_limite)
        boucle.etat = decision.etat
        # Sans ligne au carnet, pas de tour suivant (OBSIA #267).
        if not self._boucle_ligne_de_tour(session, boucle, tour):
            return
        # M2-2 : au-delà du seuil, la boucle refait faits et plan plutôt que de
        # continuer (skill §6) ; la fin et l'arrêt gardent la priorité.
        if (decision.action in (module_boucle.TICKET, module_boucle.REDEMANDER)
                and boucle.etat.compteur > self.deps.config.boucle_blocage):
            self._boucle_remettre_a_zero(session, boucle, ticket_annule=decision.action == module_boucle.TICKET)
            return
        if decision.action == module_boucle.FINIR:
            boucle.phase = module_boucle.FINIE
        elif decision.action == module_boucle.ARRETER:
            boucle.phase, boucle.cause = module_boucle.ARRETEE, decision.cause or ""
        elif decision.action == module_boucle.REDEMANDER:
            self._boucle_tour_du_gestionnaire(
                session, boucle, module_boucle.consigne_de_redemande(boucle.demande, decision.cause or ""),
                f"Seconde demande du registre : {decision.cause or ''}", registre_attendu=True)
        else:
            fiche = membres[decision.membre]
            try:
                agent = vault.lire_agent(self.deps.config.chemin_coffre, decision.membre)
                suivant = self.deps.magasin.demarrer_tour(session, decision.consigne, agent=decision.membre, seul=True)
            except (vault.AgentIntrouvable, vault.CoffreIntrouvable, FilOccupe) as exc:
                boucle.phase, boucle.cause = module_boucle.ARRETEE, f"ticket vers « {decision.membre} » impossible : {exc}"
                self._boucle_cloturer(session)
                return
            boucle.tour, boucle.depart = suivant.id, time.monotonic()
            boucle.membres.append(decision.membre)
            # Une ligne `version:` donne aussi au pont le modèle de sa version.
            version = self._version_du_membre(session, decision.membre)
            modele_outil = module_versions.vers_session(version)[2] if version else ""
            self._executer_tour(session, suivant, agent, fiche.get("fournisseur"), fiche.get("modele"),
                                autoriser_delegation=False, modele_outil=modele_outil)

    def _boucle_remettre_a_zero(self, session, boucle, ticket_annule: bool = False) -> None:
        """M2-2 : blocage — cause en une phrase, membres remis à zéro, compteur
        à 0, nouveau plan du gestionnaire puis revue par la personne. Au-delà
        des remises permises : arrêt avec « où on en est »."""
        blocage = (f"compteur de blocage à {boucle.etat.compteur}, au-delà du seuil de "
                   f"{self.deps.config.boucle_blocage}")
        if boucle.remises >= self.deps.config.boucle_remises:
            if ticket_annule:
                boucle.etat = dataclasses.replace(boucle.etat, tours=boucle.etat.tours - 1)
            boucle.phase = module_boucle.ARRETEE
            boucle.cause = (f"{blocage} ; limite de {self.deps.config.boucle_remises} remise(s) à zéro "
                            f"atteinte — où on en est : {boucle.etat.tours} tour(s) de membres, "
                            f"{len(boucle.lignes)} ligne(s) au carnet")
            self._boucle_cloturer(session)
            return
        membres = [a.get("agent") for a in (session.equipe or {}).get("agents", [])
                   if a.get("agent") and a.get("agent") != session.agent]
        self.deps.magasin.remettre_membres(session, membres)
        boucle.remises += 1
        boucle.blocage = blocage
        # Le ticket que `decider` venait de compter ne part pas : il ne compte pas.
        tours = boucle.etat.tours - (1 if ticket_annule else 0)
        boucle.etat = dataclasses.replace(boucle.etat, compteur=0, redemande=False, tours=tours)
        plan = boucle.plan
        boucle.phase, boucle.plan = module_boucle.PLAN, ""
        self._boucle_tour_du_gestionnaire(
            session, boucle, module_boucle.consigne_de_replan(boucle.demande, plan, blocage),
            f"Blocage ({blocage}) : remise à zéro n°{boucle.remises}, nouveau plan demandé.")

    def _boucle_ligne_de_tour(self, session, boucle, tour) -> bool:
        """M2-1 : la ligne du tour au carnet du chantier (OBSIA #267). Refusée,
        elle arrête la boucle, cause dite — et rend False."""
        # Le gestionnaire est l'agent de la session, qu'il figure ou non dans `agents:`.
        equipe = [session.agent] + [a.get("agent") for a in (session.equipe or {}).get("agents", []) if a.get("agent")]
        try:
            ligne = ligne_de_tour.formater(len(boucle.lignes) + 1, tour.agent or session.agent,
                                           sous_agents.statut_du_tour(tour), boucle.etat.compteur, equipe)
            ligne_de_tour.inscrire(self.deps.config.chemin_coffre, session.chantier, ligne,
                                   precedente=boucle.lignes[-1] if boucle.lignes else None)
        except ligne_de_tour.LigneRefusee as exc:
            if boucle.phase in (module_boucle.EN_COURS, module_boucle.PLAN):
                boucle.phase, boucle.cause = module_boucle.ARRETEE, f"ligne de tour refusée : {exc}"
            return False
        boucle.lignes.append(ligne)
        return True

    def _boucle_tour_du_gestionnaire(self, session, boucle, consigne: str, resume: str,
                                     registre_attendu: bool = False) -> None:
        """Relance le gestionnaire dans la boucle ; un échec l'arrête, cause dite.

        `resume` est ce que montre la bulle : la consigne complète ne va qu'au modèle.
        `registre_attendu` (M3) : ce tour rend un registre, son schéma est imposé
        au modèle — un plan, lui, reste libre. Un schéma illisible n'est pas
        imposé : au retour du tour, son rechargement arrête la boucle, cause dite.
        """
        format_reponse = None
        if registre_attendu:
            try:
                format_reponse = registre.charger_schema(self.deps.config.chemin_coffre)
            except registre.SchemaIntrouvable:
                pass
        try:
            agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
            tour = self.deps.magasin.demarrer_tour(session, consigne, seul=True,
                                                   affichage={"qui": "boucle", "texte": resume})
        except (vault.AgentIntrouvable, vault.CoffreIntrouvable, FilOccupe) as exc:
            boucle.phase, boucle.cause = module_boucle.ARRETEE, f"relance du gestionnaire impossible : {exc}"
            self._boucle_cloturer(session)  # relecture M1b-4, point 3 : jamais close sans trace
            return
        boucle.tour, boucle.depart = tour.id, time.monotonic()
        self._executer_tour(session, tour, agent, session.fournisseur, session.modele,
                            autoriser_delegation=False, modele_outil=session.modele_outil,
                            format_reponse=format_reponse)

    def _boucle_cloturer(self, session) -> None:
        """M1b-4 : une boucle close laisse une ligne au journal et un bilan en attente.

        La ligne de journal est une action consignée (§7.4), sans preview ; le
        bilan attend hors coffre (`bilans.json`) que la personne soit là pour
        l'accepter au carnet ou le refuser. Une seule fois par boucle.
        """
        boucle = module_boucle.REGISTRE.marquer_cloturee(session.id)
        if boucle is None:
            return
        try:
            ecritures.journaliser(
                self.deps.config.chemin_coffre,
                f"boucle d'équipe ({session.chantier or 'sans chantier'}) : {boucle.phase}, "
                f"{boucle.etat.tours} tour(s) de membres, compteur {boucle.etat.compteur}"
                + (f" — {boucle.cause}" if boucle.cause else ""))
        except OSError:
            traceback.print_exc()
        if session.chantier:
            lecture = self._lecture_de_boucle(session)
            if lecture is not None:
                boucle.remises = lecture["remises"]  # M2-3 : dérivé du carnet, survit au redémarrage
            module_boucle.bilans(self.deps.config.dossier_donnees).ranger(
                session.id, module_boucle.texte_du_bilan(boucle, ecritures.maintenant(), self._lignes_du_carnet(session),
                                                     session.agent), session.chantier)
        if session.boucle_origine:
            self.deps.magasin.poser_origine(session, {})

    def _post_bilan(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """M1b-4 : le bilan en attente — `apercu`, `ecrire` (avec l'empreinte du
        preview) ou `refuser`. On n'accorde pas un texte non lu : écrire exige
        l'empreinte rendue par l'aperçu, et refuse si le carnet a bougé."""
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        decision = corps.get("decision")
        if decision not in ("apercu", "ecrire", "refuser"):
            self._json(400, {"erreur": "décision attendue : apercu, ecrire ou refuser", "code": "decision_inconnue"})
            return
        bilan = self._bilan_de(session, pour_apercu=decision == "apercu")
        if bilan is None:
            self._json(409, {"erreur": "aucun bilan n'attend", "code": "sans_bilan"})
            return
        resultat = self._appliquer_bilan(session, bilan, decision, corps.get("empreinte"),
                                         corps.get("empreinte_texte"))
        if resultat is not None:
            self._json(*resultat)

    def _post_courrier(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """T2 du courrier : la décision de la personne sur un message annoncé.

        `envoyer` écrit le message dans la boîte ; `renoncer` n'écrit rien et
        le dit. Le `de:` vient d'ici — l'agent du tour — jamais de l'écran ni
        du bloc : la requête ne porte qu'un identifiant de tour et un mot. Le
        bloc est relu au moment d'écrire, et rejugé : un projet disparu ou un
        nom déjà pris entre la carte et le clic se refuse là, pas plus tard.
        """
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        decision = corps.get("decision")
        if decision not in ("envoyer", "renoncer"):
            self._json(400, {"erreur": "décision attendue : envoyer ou renoncer", "code": "decision_inconnue"})
            return
        tour = next((t for t in session.tours if t.id == corps.get("tour")), None)
        if tour is None or not tour.courrier:
            self._json(409, {"erreur": "aucun message n'attend dans ce tour", "code": "sans_courrier"})
            return
        if tour.courrier.get("statut") == "refuse":
            refus = tour.courrier.get("refus") or {}
            self._json(409, {"erreur": refus.get("motif", "ce message est refusé"),
                             "code": refus.get("code", "refuse"), "courrier": tour.courrier})
            return
        if tour.courrier.get("statut") != "en_attente":
            self._json(409, {"erreur": "ce message a déjà été tranché", "code": "deja_tranche"})
            return
        if decision == "renoncer":
            carte = dict(tour.courrier, statut="renonce")
            self.deps.magasin.poser_courrier(session, tour, carte)
            self._personne_a_agi(session.id)
            self._json(200, {"courrier": carte})
            return
        de = tour.agent or session.agent
        refus, ecrit = courrier.ecrire(self.deps.config.chemin_coffre,
                                       tour.courrier.get("bloc") or {}, de)
        if refus is not None:
            carte = dict(tour.courrier, statut="refuse", refus=refus)
            self.deps.magasin.poser_courrier(session, tour, carte)
            self._json(409, {"erreur": refus["motif"], "code": refus["code"], "courrier": carte})
            return
        carte = dict(tour.courrier, statut="envoye", refus=None,
                     nom=ecrit["nom"], chemin=ecrit["chemin"])
        self.deps.magasin.poser_courrier(session, tour, carte)
        self._personne_a_agi(session.id)
        self._json(200, {"courrier": carte})

    def _post_carte_reseau(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """T3 de la carte réseau : la personne autorise une fois, ou refuse,
        une destination hors liste. La requête ne porte qu'un tour, une carte
        et un mot ; le magasin dit si la carte peut encore servir (D4)."""
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        decision = corps.get("decision")
        if decision not in ("autoriser", "refuser"):
            self._json(400, {"erreur": "décision attendue : autoriser ou refuser",
                             "code": "decision_inconnue"})
            return
        code, carte = self.deps.magasin.decider_carte_reseau(
            session, str(corps.get("tour") or ""), str(corps.get("carte") or ""),
            decision == "autoriser")
        if code == "introuvable":
            self._json(409, {"erreur": "aucune carte réseau de ce nom dans ce tour",
                             "code": "sans_carte"})
            return
        if code == "deja_tranchee":
            self._json(409, {"erreur": "cette carte a déjà été tranchée", "code": code,
                             "carte": carte})
            return
        if code == "expiree":
            self._json(409, {"erreur": "cette carte a expiré : son accord ne pourrait plus "
                             "servir", "code": code, "carte": carte})
            return
        self._personne_a_agi(session.id)
        self._json(200, {"carte": carte})

    def _post_courrier_traite(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """T3b du courrier : le geste de la personne qui traite un message reçu.

        La requête ne porte qu'un identifiant de tour et un **nom de fichier**, et
        ce nom doit figurer dans `reveil.courrier` de ce tour : la liste blanche
        est le tour lui-même. Elle sert deux fois — elle interdit un nom venu de
        l'écran sans être passé par une injection réelle (`../../etc/…`), et elle
        garantit que la marque laissée sur le message dit vrai.

        La loi — la marque `traité:` datée et signée, l'aperçu, la copie datée,
        le déplacement, le journal — est dans `courrier.traiter`. Ici, on ne
        décide rien : on vérifie que le geste est possible, on le laisse faire,
        et on le dit à l'écran.
        """
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        nom = str(corps.get("nom") or "").strip()
        if not nom:
            self._json(400, {"erreur": "nom de message attendu", "code": "nom_manquant"})
            return
        tour = next((t for t in session.tours if t.id == corps.get("tour")), None)
        if tour is None:
            self._json(409, {"erreur": "ce tour n'appartient pas à cette conversation",
                             "code": "sans_tour"})
            return
        recus = [str(un) for un in ((tour.reveil or {}).get("courrier") or [])]
        if nom not in recus:
            self._json(409, {"erreur": "ce message n'a pas été reçu par cette conversation",
                             "code": "non_injecte"})
            return
        traites = [str(un) for un in ((tour.reveil or {}).get("traites") or [])]
        if nom in traites:
            self._json(409, {"erreur": "ce message est déjà traité et rangé",
                             "code": "deja_traite"})
            return
        refus, infos = courrier.traiter(self.deps.config.chemin_coffre, nom)
        if refus is not None:
            self._json(409, {"erreur": refus["motif"], "code": refus["code"]})
            return
        self.deps.magasin.poser_courrier_traite(session, tour, nom)
        self._personne_a_agi(session.id)
        self._json(200, {"courrier": dict(infos, statut="traite")})

    def _bilan_de(self, session, pour_apercu: bool = False) -> dict | None:
        """Le bilan en attente ; pour un aperçu avant réinitialisation, celui
        qu'une boucle encore ouverte laissera si on la réinitialise maintenant.
        Si elle bouge d'ici là, l'empreinte du texte ne correspond plus et
        l'écriture est refusée (409 `bilan_change`)."""
        bilan = module_boucle.bilans(self.deps.config.dossier_donnees).obtenir(session.id)
        if bilan is not None or not pour_apercu:
            return bilan
        boucle = module_boucle.REGISTRE.obtenir(session.id)
        if boucle is None or boucle.phase not in module_boucle.OUVERTES or not session.chantier:
            return None
        projete = dataclasses.replace(boucle, phase=module_boucle.ARRETEE, cause=module_boucle.CAUSE_REINITIALISATION)
        return {"texte": module_boucle.texte_du_bilan(projete, ecritures.maintenant(), self._lignes_du_carnet(session),
                                                      session.agent), "chantier": session.chantier}

    def _lignes_du_carnet(self, session) -> list:
        """Les lignes de tour du carnet depuis le dernier registre (M2-1)."""
        if not session.chantier:
            return []
        lecture = self._lecture_de_boucle(session)
        if lecture is not None:
            return lecture["lignes"]  # depuis le début de la boucle, replans et reprises compris
        relatif, zone = ecritures.chemin_lisible(self.deps.config.chemin_coffre, session.chantier)
        if zone == "hors coffre":
            return []
        texte = ecritures.lire(os.path.join(os.path.realpath(self.deps.config.chemin_coffre), relatif))
        return ligne_de_tour.lignes_depuis_registre(texte or "")

    def _autre_boucle_sur_le_carnet(self, session):
        """Une autre conversation qui conduit une boucle sur le même carnet —
        origine posée, ou boucle ouverte en mémoire — ou None."""
        for autre in self.deps.magasin.lister():
            if autre.id == session.id or autre.chantier != session.chantier:
                continue
            ouverte = module_boucle.REGISTRE.obtenir(autre.id)
            if autre.boucle_origine or (ouverte is not None and ouverte.phase in module_boucle.OUVERTES):
                return autre
        return None

    def _lecture_de_boucle(self, session) -> dict | None:
        """M2-3 : la boucle en cours relue au carnet depuis son origine (None sans origine)."""
        if not session.boucle_origine or not session.chantier:
            return None
        relatif, zone = ecritures.chemin_lisible(self.deps.config.chemin_coffre, session.chantier)
        if zone == "hors coffre":
            return None
        texte = ecritures.lire(os.path.join(os.path.realpath(self.deps.config.chemin_coffre), relatif)) or ""
        return ligne_de_tour.lecture_de_boucle(texte, int(session.boucle_origine.get("registres_avant", 0)))

    def _boucle_restauree(self, session, installer: bool = True):
        """M2-3 : après un redémarrage, une boucle que le carnet montre ouverte —
        un registre et des lignes depuis son origine, aucun bilan au carnet ni en
        attente — revient en mémoire, `suspendue`. Sinon None."""
        lecture = self._lecture_de_boucle(session)
        if (lecture is None or not lecture["blocs"] or not lecture["lignes"] or lecture["bilan"]
                or module_boucle.bilans(self.deps.config.dossier_donnees).obtenir(session.id) is not None):
            return None
        champs = [l.split("|") for l in lecture["lignes"]]
        membres = [c[1].strip() for c in champs if len(c) >= 4 and c[1].strip() != session.agent]
        try:
            compteur = int(champs[-1][3].replace("compteur", "").strip())
        except (IndexError, ValueError):
            compteur = 0
        boucle = module_boucle.Boucle(
            demande=str(session.boucle_origine.get("demande", "")), phase=module_boucle.SUSPENDUE,
            plan=lecture["plan"], cause="interface redémarrée : la boucle attend Reprendre ou Abandonner",
            etat=module_boucle.Etat(tours=len(membres), compteur=compteur),
            membres=membres, lignes=lecture["lignes"], remises=lecture["remises"])
        return module_boucle.REGISTRE.installer(session.id, boucle) if installer else boucle

    def _post_reprise(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """M2-3 : une boucle suspendue — `reprendre` (le gestionnaire relit le
        carnet et rend un plan, qui passe en revue) ou `abandonner` (clôture et
        bilan). Un membre sollicité absent de l'équipe ou du coffre interdit la
        reprise, et cela se dit."""
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        decision = corps.get("decision")
        if decision not in ("reprendre", "abandonner"):
            self._json(400, {"erreur": "décision attendue : reprendre ou abandonner", "code": "decision_inconnue"})
            return
        boucle = module_boucle.REGISTRE.obtenir(session.id) or self._boucle_restauree(session)
        if boucle is None or boucle.phase != module_boucle.SUSPENDUE:
            self._json(409, {"erreur": "aucune boucle suspendue", "code": "sans_suspendue"})
            return
        if decision == "abandonner":
            boucle.phase, boucle.cause = module_boucle.ABANDONNEE, "boucle suspendue abandonnée par la personne"
            self._boucle_cloturer(session)
            self._personne_a_agi(session.id)
            self._json(200, {"boucle": boucle.vue()})
            return
        equipe = {a.get("agent") for a in (session.equipe or {}).get("agents", [])}
        absents = []
        # Les membres déjà sollicités (lignes) et ceux que l'équipe déclare : la
        # reprise peut leur confier un ticket, ils doivent tous être là.
        for membre in dict.fromkeys([*boucle.membres, *(m for m in equipe if m and m != session.agent)]):
            try:
                if membre not in equipe:
                    raise vault.AgentIntrouvable(membre)
                vault.lire_agent(self.deps.config.chemin_coffre, membre)
            except (vault.AgentIntrouvable, vault.CoffreIntrouvable, vault.FicheIllisible):
                absents.append(membre)
        if absents:
            self._json(409, {"erreur": f"reprise impossible : membre(s) absent(s) de l'équipe ou du coffre — "
                                       f"{', '.join(absents)}", "code": "membres_absents"})
            return
        boucle.phase, boucle.reprise, boucle.plan, boucle.cause = module_boucle.PLAN, True, boucle.plan, ""
        self._json(202, {"boucle": boucle.vue()})
        self._personne_a_agi(session.id)
        self._boucle_tour_du_gestionnaire(
            session, boucle, module_boucle.consigne_de_reprise(boucle.demande, boucle.plan, boucle.lignes),
            "Reprise après redémarrage : le gestionnaire relit le carnet.")

    def _clore_pour_reinitialiser(self, session) -> None:
        """La réinitialisation clôt la boucle ouverte (cadrage (e), Visionnaire)."""
        boucle = module_boucle.REGISTRE.obtenir(session.id)
        if boucle is not None and boucle.phase in module_boucle.OUVERTES:
            boucle.phase, boucle.cause = module_boucle.ARRETEE, module_boucle.CAUSE_REINITIALISATION
            self._boucle_cloturer(session)

    def _appliquer_bilan(self, session, bilan: dict, decision: str, empreinte,
                         empreinte_texte=None) -> tuple | None:
        """Aperçu, écriture ou refus d'un bilan ; rend (code, corps) à répondre."""
        coffre = self.deps.config.chemin_coffre
        magasin_bilans = module_boucle.bilans(self.deps.config.dossier_donnees)
        if decision == "refuser":
            magasin_bilans.purger(session.id)
            try:
                ecritures.journaliser(coffre, f"boucle d'équipe ({bilan['chantier']}) : bilan refusé, non écrit au carnet")
            except OSError:
                traceback.print_exc()
            return 200, {"bilan": "refuse"}
        try:
            if decision == "apercu":
                diff, emp = module_boucle.apercu_au_carnet(coffre, bilan["chantier"], bilan["texte"])
                return 200, {"texte": bilan["texte"], "diff": diff, "empreinte": emp,
                             "empreinte_texte": ecritures.empreinte_texte(bilan["texte"])}
            if not isinstance(empreinte, str) or not empreinte or not isinstance(empreinte_texte, str) or not empreinte_texte:
                return 400, {"erreur": "écrire demande les empreintes de l'aperçu", "code": "sans_empreinte"}
            # On n'écrit que le texte montré : une boucle qui a bougé, ou un jour
            # qui a changé, depuis l'aperçu, se revoit (relecture M1b-4, point 1).
            if ecritures.empreinte_texte(bilan["texte"]) != empreinte_texte:
                return 409, {"erreur": "le bilan a changé depuis l'aperçu : revoir avant d'écrire", "code": "bilan_change"}
            module_boucle.ecrire_au_carnet(coffre, bilan["chantier"], session.agent, bilan["texte"],
                                           empreinte=empreinte, objet="bilan")
        except (ValueError, OSError) as exc:
            return 409, {"erreur": f"bilan non écrit : {exc}", "code": "carnet_refuse"}
        magasin_bilans.purger(session.id)
        return 200, {"bilan": "ecrit"}

    def _post_revue(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """M1b : la personne tranche le plan — `reviser`, `approuver` ou `abandonner`.

        Réviser relance le gestionnaire avec ses remarques, toujours sans
        délégation par bloc. Approuver fait écrire par le serveur le registre
        et la revue au carnet du chantier (cadrage (e)), puis ouvre la phase
        `en_cours` ; aucun ticket ne part encore ici.
        """
        session = self.deps.magasin.obtenir(morceaux[1])
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        decision = corps.get("decision")
        remarques = corps.get("remarques") or ""
        if decision not in ("reviser", "approuver", "abandonner") or not isinstance(remarques, str):
            self._json(400, {"erreur": "décision attendue : reviser, approuver ou abandonner",
                             "code": "decision_inconnue"})
            return
        remarques = remarques.strip()
        if decision == "reviser" and not remarques:
            self._json(400, {"erreur": "réviser demande des remarques", "code": "remarques_vides"})
            return
        boucle = module_boucle.REGISTRE.obtenir(session.id)
        if boucle is None or boucle.phase != module_boucle.REVUE:
            self._json(409, {"erreur": "aucun plan n'attend de revue", "code": "hors_revue"})
            return
        if decision == "abandonner":
            boucle.phase = module_boucle.ABANDONNEE
            boucle.cause = "plan refusé par la personne" + (f" — {remarques}" if remarques else "")
            self._boucle_cloturer(session)
            self._personne_a_agi(session.id)
            self._json(200, {"boucle": boucle.vue()})
            return
        if decision == "approuver":
            if not session.chantier:
                self._json(409, {"erreur": "approuver écrit au carnet : la session ne sert aucun chantier",
                                 "code": "sans_chantier"})
                return
            # Un carnet ne porte qu'une boucle : vérifié aussi ici, où il s'écrit.
            autre = self._autre_boucle_sur_le_carnet(session)
            if autre is not None:
                self._json(409, {"erreur": f"une autre conversation conduit déjà une boucle sur ce carnet ({autre.id})",
                                 "code": "carnet_occupe"})
                return
            # M2-3 : la première approbation pose l'origine de la boucle au carnet.
            texte_avant = ecritures.lire(os.path.join(os.path.realpath(self.deps.config.chemin_coffre),
                                                      ecritures.chemin_lisible(self.deps.config.chemin_coffre,
                                                                               session.chantier)[0])) or ""
            ajout = module_boucle.texte_au_carnet(boucle.demande, boucle.plan, remarques,
                                                  ecritures.maintenant(), reprise=boucle.reprise)
            # L'origine se pose avant l'écriture : une panne entre les deux ne laisse
            # jamais un registre que rien ne rattache à sa boucle.
            premiere = not session.boucle_origine
            if premiere:
                self.deps.magasin.poser_origine(session, {
                    "demande": boucle.demande,
                    "registres_avant": texte_avant.count(ligne_de_tour.TITRE_REGISTRE)})
            try:
                module_boucle.ecrire_au_carnet(self.deps.config.chemin_coffre, session.chantier,
                                               session.agent, ajout)
            except (ValueError, OSError) as exc:
                if premiere:
                    self.deps.magasin.poser_origine(session, {})
                self._json(409, {"erreur": f"écriture au carnet refusée : {exc}", "code": "carnet_refuse"})
                return
            boucle.phase, boucle.reprise = module_boucle.EN_COURS, False
            self._personne_a_agi(session.id)
            self._json(200, {"boucle": boucle.vue()})
            boucle.travail = True  # M3 : la part du gestionnaire avant son registre
            self._boucle_tour_du_gestionnaire(
                session, boucle, module_boucle.consigne_de_travail(boucle.demande),
                "Plan approuvé : au gestionnaire de faire sa part.")
            return
        try:
            agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
        except vault.AgentIntrouvable as exc:
            self._json(400, {"erreur": str(exc)})
            return
        try:
            tour = self.deps.magasin.demarrer_tour(
                session, module_boucle.consigne_de_revision(boucle.demande, boucle.plan, remarques), seul=True,
                affichage={"qui": "vous", "texte": f"Réviser le plan : {remarques}"})
        except FilOccupe:
            self._json(409, {"erreur": "un message est encore en cours", "code": "fil_occupe"})
            return
        boucle.phase, boucle.tour, boucle.plan = module_boucle.PLAN, tour.id, ""
        boucle.depart = time.monotonic()
        self._json(202, {"boucle": boucle.vue()})
        self._personne_a_agi(session.id)
        self._executer_tour(session, tour, agent, session.fournisseur, session.modele,
                            autoriser_delegation=False, modele_outil=session.modele_outil)

    def _lancer_tour(self, session, tour, agent) -> None:
        """Fait tourner un tour préparé par `_preparer_tour`, une fois la
        réponse HTTP partie."""
        # T2b : la personne a écrit — c'est un acte, comme une décision sur une
        # carte : le plafond des réveils repart à zéro (relecture #131, point 2).
        self._personne_a_agi(session.id)
        self._executer_tour(
            session, tour, agent, session.fournisseur, session.modele, autoriser_delegation=True,
            modele_outil=session.modele_outil,
        )

    def _executer_tour(
        self, session, tour, agent, fournisseur: str, modele: str, autoriser_delegation: bool,
        modele_outil: str = "", mcp_demandes: list[str] | None = None,
        format_reponse: dict | None = None,
    ) -> None:
        """Fait vraiment tourner un tour — sur son propre thread, pour
        l'appel direct (un tour lancé par l'utilisateur) comme pour un
        tour né d'une délégation (Phase 4, US-10) : même code, seul
        change ce qui l'a déclenché. `tour.agent` (jamais session.agent)
        décide des zones d'écriture — c'est ce qui permet à un
        délégataire de n'écrire que dans SA propre zone, même si la
        session appartient à un autre agent. `agent` (déjà résolu par
        l'appelant, cf. vault.AgentIntrouvable) porte le prompt de base.

        `autoriser_delegation=False` pour un tour déjà né d'une
        délégation : une seule sous-tâche par délégation, jamais de
        chaîne — hors du périmètre décrit par le cadrage (US-10 parle
        d'UN agent confiant une sous-tâche à UN autre), et ça évite
        d'emblée toute boucle A délègue à B qui délègue à A.
        """
        # Tranche 2b du carnet bornes : le réglage des bornes se lit une
        # fois, ici — une coupe au milieu d'un tour laisserait la
        # conversation moitié bornée, moitié non. Prise d'effet au tour
        # suivant, jamais au milieu.
        bornes.activer(self.deps.config.dossier_donnees)
        # R2 : la limite d'un tour se lit chez le fournisseur qui l'a tenu —
        # celui du délégataire pour un tour délégué, pas celui de la session.
        outil = limites.cle_fournisseur(fournisseur, modele)

        def demander_permission(demande: dict) -> bool | None:
            # Passé au fournisseur ACP : c'est par ici, et par ici
            # seulement, qu'un agent obtient le droit d'agir. Ça bloque le
            # tour — l'agent attend vraiment sa réponse.
            # Phase 29 : un tour arrêté ne pose plus de question — une
            # demande partie avant l'arrêt reçoit « non » sans attendre.
            if arretable["arret"].is_set():
                return False
            verdict = self._demander_permission(session, tour, demande, fournisseur=fournisseur)
            # ACP ne porte pas de motif de refus : l'agent prendrait un refus
            # d'office pour un « non » de la personne. La raison attend le
            # prochain message, sur le pont qui la recevra (2026-11-25).
            if fournisseur == "acp" and demande.get("refus_office"):
                with self.deps.verrou_refus_office:
                    # Par session ET par agent : un délégataire ne lit pas
                    # les refus du principal (contre-relecture de #283).
                    self.deps.refus_office.setdefault(
                        (session.id, tour.agent or session.agent), []).append(demande["refus_office"])
            return verdict

        etat_reserve = {"garde": None}
        # La note de refus partie avec un message qui n'a pas pu partir est
        # rendue à la file (contre-relecture de #283).
        refus_envoyes: list[str] = []
        reprise_neuve = {"avis": ""}
        # R1 (quotas et relais) : la reprise écrite au clic part avec le premier
        # tour de l'agent de la conversation ; elle prime sur les deux autres.
        relais = session.relais_en_attente if tour.agent in ("", session.agent) else ""
        if relais:
            # L'avis et le solde attendent que le tour ait abouti, comme US-83 :
            # un relais dont le tour échoue reste en attente pour le suivant.
            reprise_neuve["avis"] = session.relais_avis or "Relais : reprise transmise."
        # Phase 29 : ce tour est arrêtable dès maintenant — même avant que
        # son fournisseur existe (l'arrêt est alors appliqué à sa naissance).
        arretable = {"arret": threading.Event(), "fournisseur": None, "commande": threading.Event()}
        with self.deps.verrou_arretables:
            self.deps.arretables.setdefault(session.id, []).append(arretable)

        def rendre_arretable(fournisseur_obj) -> None:
            # Tout `Fournisseur` sait s'arrêter ; un objet qui n'en hérite
            # pas (un double de test) reste arrêtable par le drapeau seul.
            if not hasattr(fournisseur_obj, "annuler"):
                return
            fournisseur_obj.nouveau_tour()
            arretable["fournisseur"] = fournisseur_obj
            if arretable["arret"].is_set():
                fournisseur_obj.annuler()

        def travailler():
            try:
                _travailler()
            finally:
                with self.deps.verrou_arretables:
                    liste = self.deps.arretables.get(session.id, [])
                    if arretable in liste:
                        liste.remove(arretable)
                    if not liste:
                        self.deps.arretables.pop(session.id, None)
                if etat_reserve["garde"] is not None:
                    self.deps.reserve.rendre(session.id, etat_reserve["garde"])
                # T4-3 : le tour est fini — le téléphone le sait, s'il vient de
                # la personne, ou si c'est la fin d'une suite de réveils
                # (cf. `titre_de_fin`). `prevenir` lance un fil et ne lève pas :
                # rien à attendre, le tour est déjà rendu.
                titre = titre_de_fin(
                    tour, autoriser_delegation,
                    reveil_en_attente(self.deps.reveils, session.id))
                if titre:
                    ntfy.prevenir(self.deps.config, tour.instruction, session.agent,
                                  session.niveau, titre=titre,
                                  journal=self.deps.journal_demandes)

        def _travailler():
            choisi = modele
            if fournisseur == "acp" and not choisi:
                # Même refus qu'à la création, pour un tour né d'une
                # délégation : sans nom, il n'y a pas d'agent à lancer.
                self.deps.magasin.terminer_tour(session, tour, outil=outil, erreur=(
                    "Un agent en ligne de commande se lance par son nom : "
                    "la délégation n'en donnait aucun."))
                return
            try:
                if not choisi and memoire.est_direct(fournisseur):
                    # Le modèle par défaut réglé dans l'environnement, sinon
                    # le premier que le serveur annonce ; retenu dans la
                    # session pour les tours suivants (phase 18).
                    annonces = commun._construire_fournisseur(self.deps.config, fournisseur, "").modeles()
                    if self.deps.config.modele_par_defaut:
                        # Le défaut réglé n'est retenu que si le serveur
                        # l'annonce : une coquille dans `.env` ne doit pas
                        # devenir une session bloquée sur un modèle qui
                        # n'existe pas (relecture de la PR #59).
                        if annonces and self.deps.config.modele_par_defaut not in annonces:
                            self.deps.magasin.terminer_tour(session, tour, outil=outil, erreur=(
                                f"OBSIA_UI_MODELE_PAR_DEFAUT vaut « {self.deps.config.modele_par_defaut} », "
                                "que le serveur de modèles n'annonce pas. Modèles annoncés : "
                                + ", ".join(annonces) + "."))
                            return
                        choisi = self.deps.config.modele_par_defaut
                    elif annonces:
                        choisi = annonces[0]
                    else:
                        self.deps.magasin.terminer_tour(session, tour, outil=outil, erreur=(
                            "Le serveur de modèles n'annonce aucun modèle : "
                            "ouvrez une session en en précisant un, ou réglez "
                            "OBSIA_UI_MODELE_PAR_DEFAUT."))
                        return
                    # Seul un tour de l'agent de la session fixe le modèle de
                    # la session : un tour délégué porte le sien, et ne doit
                    # jamais l'écrire à sa place.
                    if session.modele == "" and tour.agent in ("", session.agent):
                        self.deps.magasin.fixer_modele(session, choisi)
                serveurs_mcp = []
                if tour.agent in ("", session.agent):
                    version = (self.deps.registre_versions.obtenir(session.version_id)
                               if session.version_id else None)
                else:
                    # 4b-c : un tour délégué (membre d'équipe ou agent hors
                    # équipe — comportement choisi) charge la version de SON
                    # agent, pas None : ses MCP et son effort s'appliquent.
                    # Un membre dont la ligne nomme sa version prend celle-là
                    # (tranche 3) ; sinon, elle est devinée — la version
                    # étoilée de l'agent d'abord (2026-12-10).
                    version = (self._version_du_membre(session, tour.agent)
                               or self._version_pour_agent(tour.agent))
                if version is not None and fournisseur == "acp":
                    valides, disparus, a_regler = _mcp_de_version_detail(self.deps.config, version)
                    valides = _borner_mcp(valides, mcp_demandes)
                    # Un pont ACP a toujours un terminal : un MCP réservé sans
                    # shell ne part jamais vers lui, quelle que soit la version
                    # chargée — moteur changé à la volée, version éditée après
                    # l'ouverture, version devinée d'un tour délégué (relecture
                    # M1, n° 1). Sa coche reste : la version la garde pour son
                    # propre moteur ; le tour le dit.
                    for serveur in [v for v in valides if v.nom in module_versions.RESERVES_SANS_SHELL]:
                        valides.remove(serveur)
                        a_regler[serveur.nom] = ("réservé à une session sans shell, et ce tour passe "
                                                "par un pont ACP, qui a un terminal")
                    self.deps.registre_versions.noter_disparus(version["id"], disparus)
                    # Dit une fois, pas à chaque message : seulement si le tour
                    # précédent ne le disait pas déjà (PR #107, n° 7).
                    precedent = next((t for t in reversed(session.tours) if t is not tour), None)
                    for nom, raison in a_regler.items():
                        avis = f"MCP « {nom} » non envoyé : {raison}."
                        if precedent is None or avis not in (precedent.avis or []):
                            self.deps.magasin.ajouter_avis(session, tour, avis)
                    # L'outil de l'interface part à sa vraie adresse, avec une
                    # clé propre à la conversation — jamais le gabarit fictif.
                    if any(e["name"] == sous_agents.NOM_OUTIL_MCP for e in mcp.configurer(valides)) \
                            and self.deps.pupitre.propositions(session.id) is None:
                        # Ce que l'outil peut lancer est figé au premier tour de
                        # la conversation (T5, 2026-11-05) : le schéma ne bouge
                        # plus ensuite, une version créée après coup apparaît à
                        # la conversation suivante.
                        self.deps.pupitre.fixer_propositions(session.id, self._propositions_de_sous_agent())
                    # 4b-c : un tour délégué ne reçoit jamais l'outil de
                    # délégation (proposer-un-sous-agent) — un tour délégué ne
                    # délègue pas. Le signal est `autoriser_delegation` (False
                    # pour tout tour né d'une délégation, même nommée sur
                    # l'agent de la session), pas la comparaison des agents.
                    est_delegue = not autoriser_delegation
                    serveurs_mcp = [
                        self.deps.pupitre.entree_mcp(session.id) if e["name"] == sous_agents.NOM_OUTIL_MCP else e
                        for e in mcp.configurer(valides)
                        if not (est_delegue and e["name"] == sous_agents.NOM_OUTIL_MCP)
                    ]
                # Ce qu'un pont expose en effort se retient par (agent,
                # modèle), à chaque session — y compris sans version.
                noter_effort = None
                if fournisseur == "acp":
                    agent_cli, modele_pont = choisi, modele_outil
                    noter_effort = lambda valeurs: self.deps.efforts_exposes.noter(agent_cli, modele_pont, valeurs)
                effort = version.get("effort", "normal") if version else "normal"

                def fabriquer():
                    return commun._construire_fournisseur(
                        self.deps.config,
                        fournisseur,
                        choisi,
                        demander_permission=demander_permission,
                        modele_outil=modele_outil,
                        serveurs_mcp=serveurs_mcp,
                        effort=effort,
                        noter_effort=noter_effort,
                        format_reponse=format_reponse,
                    )

                # Phase 23 : le tour de l'agent d'une conversation reprend sa
                # session ACP ; un tour délégué garde son pont d'un tour.
                if fournisseur == "acp" and tour.agent in ("", session.agent):
                    signature = json.dumps([choisi, modele_outil, serveurs_mcp, effort], sort_keys=True)
                    a_deja_parle = any(
                        t is not tour and t.agent in ("", session.agent) for t in session.tours
                    )
                    fournisseur_obj, avis_session, jeton_reserve = self.deps.reserve.prendre(
                        session.id, signature, fabriquer, a_deja_parle)
                    etat_reserve["garde"] = jeton_reserve
                    fournisseur_obj.demander_permission = demander_permission
                    fournisseur_obj.noter_effort = noter_effort
                    # Phase 30 (US-87) : une session neuve subie reprend le fil ;
                    # « continuer » d'US-83 garde sa propre transcription.
                    if self.deps.reserve.fil_a_reprendre(session.id) and not session.reprise_en_attente:
                        # Transcription brute, jamais un résumé (garde du
                        # visionnaire : l'interface relaie, elle n'interprète pas).
                        texte, transmis, total = memoire.transcription(
                            session.tours[session.debut_contexte:], tour, agent.nom,
                            motif="dont ta session précédente s'est refermée")
                        if texte:
                            reprise_neuve.update(auto=texte, avis_auto=(
                                f"Reprise : {transmis} échange{'s' if transmis > 1 else ''} sur {total} "
                                "transmis à la session neuve (transcription, sans le raisonnement)."))
                    if avis_session and (reprise_neuve.get("auto") or relais):
                        # Le fil part (reprise subie ou relais) : « sans le
                        # contexte » serait faux.
                        avis_session = avis_session.replace(reserve_acp.SANS_CONTEXTE, "")
                    if avis_session and not session.reprise_en_attente:
                        self.deps.magasin.ajouter_avis(session, tour, avis_session)
                else:
                    fournisseur_obj = fabriquer()
                # Relecture #130 : plus de `attente_externe` ici. Cette tolérance
                # (vrai tant qu'un sous-agent travaillait pour ce tour) datait du
                # temps où `proposer_sous_agent` bloquait jusqu'à la décision.
                # Depuis T2 l'appel rend un accusé : un pont muet au-delà de
                # `DELAI_REPONSE` n'attend plus personne, il est mort.
                rendre_arretable(fournisseur_obj)
            except mcp.McpIllisible as exc:
                self.deps.magasin.terminer_tour(session, tour, outil=outil, erreur=str(exc))
                return
            except (FournisseurMalConfigure, FournisseurInjoignable) as exc:
                self.deps.magasin.terminer_tour(session, tour, outil=outil, erreur=str(exc))
                return
            try:
                if memoire.est_direct(fournisseur):
                    # Un fournisseur direct ne garde rien : l'historique et le
                    # contexte OBSIA lui sont renvoyés à chaque tour (US-46).
                    # US-83 : un contexte vierge commence au changement de version.
                    historique_direct = (
                        # Tranche 2 (équipe par tickets) : un membre d'équipe
                        # reçoit ses propres tours entiers + les comptes
                        # rendus bornés des autres agents.
                        # M2-2 : un membre remis à zéro repart de son repère.
                        memoire.historique_equipe(
                            session.tours[max(session.debut_contexte,
                                              session.debut_membres.get(agent.nom, 0)):], tour, agent.nom)
                        if session.equipe else
                        memoire.historique(session.tours[session.debut_contexte:], tour, agent.nom,
                                           avec_reprise=True)
                    )
                    if relais:
                        # R1 : la reprise reste dans l'historique des tours suivants.
                        tour.reprise = relais
                    natifs = bool(version) and version.get("outils_harnais") is True
                    # Retour du 2026-11-17 : un MCP coché suffit — sans la case,
                    # le modèle ne reçoit que les outils MCP.
                    boite_mcp = (self._ouvrir_mcp_direct(session, tour, version, arretable, fournisseur,
                                                         autoriser_delegation)
                                 if version else None)
                    # La consigne de tête suit ce qui part vraiment : « pas
                    # d'outils » à un modèle qui en reçoit le fait décrire au
                    # lieu d'agir (constat du 2026-11-17) ; à l'inverse, une
                    # boîte ouverte sans aucun outil n'en promet pas (relecture #235).
                    outils_mcp = boite_mcp is not None and bool(boite_mcp.carte)
                    prompt_direct = memoire.prompt_systeme(self.deps.config.chemin_coffre, agent,
                                                           outils="natifs" if natifs else ("mcp" if outils_mcp else ""))
                    if natifs or boite_mcp is not None:
                        # Harnais d'outils (H1) : l'interface exécute les
                        # outils du modèle, chaque appel passant par la même
                        # décision qu'une demande d'agent ACP.
                        # H2 : ce qu'un outil rend part masqué chez un modèle
                        # distant ; un modèle local le reçoit tel quel.
                        # H4 : la commande s'arrête au bouton de sa carte ou
                        # à l'arrêt du tour, et sa sortie se suit à l'écran.
                        arret_commande = harnais.ArretMultiple(arretable["arret"], arretable["commande"])
                        # Pont `admin` (2026-11-24) : lu sur la version du
                        # tour — la demande d'un modèle ne peut pas le poser.
                        acces_admin = bool(version) and version.get("acces_distant") is True

                        def demander_harnais(demande: dict) -> bool | None:
                            if arretable["arret"].is_set():
                                return False
                            return self._demander_permission(session, tour, demande,
                                                             fournisseur=fournisseur,
                                                             acces_admin=acces_admin)
                        # Une fiche illisible : aucun worktree accordé plutôt
                        # qu'un tour qui meurt (contre-relecture de #283).
                        try:
                            noms_agents = [a.nom for a in vault.lister_agents(self.deps.config.chemin_coffre)]
                        except Exception:
                            noms_agents = None
                        terminal_du_tour = harnais.ContexteTerminal(
                            identite_relais=arbitre_reseau.identite(session.id, tour.agent or session.agent),
                            dossier=harnais.dossier_de_travail(self.deps.config.chemin_coffre, session.chantier),
                            arret=arret_commande,
                            suivi=lambda etat: self.deps.magasin.suivre_commande(session, tour, etat),
                            zones=zones_de_lecture(self.deps.config),
                            zones_ecriture=tuple(permissions.zones_autorisees(
                                self.deps.config.chemin_coffre, tour.agent or session.agent,
                                self.deps.config.dossier_worktrees,
                                noms_agents)),
                            socket_relais=module_relais.chemin_socket(
                                self.deps.config.dossier_donnees),
                            acces_distant=acces_admin)
                        flux = harnais.boucle(fournisseur_obj, prompt_direct, relais + tour.instruction,
                                              historique_direct, demander_harnais,
                                              self.deps.config.chemin_coffre,
                                              masquer=not modele_local(self.deps.config, fournisseur),
                                              agent=tour.agent or session.agent,
                                              terminal=terminal_du_tour,
                                              mcp=boite_mcp, natifs=natifs)
                        if boite_mcp is not None:
                            flux = _fermer_apres(flux, boite_mcp)
                    else:
                        flux = fournisseur_obj.repondre(prompt_direct, relais + tour.instruction,
                                                        historique=historique_direct)
                else:
                    instruction = tour.instruction
                    if relais:
                        instruction = relais + instruction
                    elif (fournisseur == "acp" and session.reprise_en_attente
                            and tour.agent in ("", session.agent)):
                        # US-83 : « continuer » vers un pont (qui repart toujours à
                        # neuf, cf. _changer_version) — la transcription du fil part
                        # avec ce premier tour ; l'avis et le solde attendent que le
                        # tour ait abouti (relecture PR #101, FAIBLE 2).
                        texte, transmis, total = memoire.transcription(
                            session.tours[session.debut_contexte:], tour, agent.nom)
                        instruction = texte + instruction
                        reprise_neuve["avis"] = (
                            f"Reprise : {transmis} échange{'s' if transmis > 1 else ''} sur {total} "
                            "transmis à la nouvelle version (transcription, sans le raisonnement)."
                            if texte else "Reprise : aucun échange abouti à transmettre à la nouvelle version.")
                    elif reprise_neuve.get("auto"):
                        # Phase 30 (US-87) : le fil part avec ce message ; l'avis
                        # attend que le message soit parti (comme US-83).
                        instruction = reprise_neuve["auto"] + instruction
                        reprise_neuve["avis"] = reprise_neuve["avis_auto"]
                    if fournisseur == "acp" and not getattr(fournisseur_obj, "consigne_langue_donnee", False):
                        # US-84 : la consigne de langue part au premier message de
                        # chaque session du pont.
                        instruction = memoire.CONSIGNE_LANGUE + "\n\n" + instruction
                        fournisseur_obj.consigne_langue_donnee = True
                    if fournisseur == "acp" and not getattr(fournisseur_obj, "consigne_delegation_donnee", False):
                        # T5 (2026-11-05) : la délégation ne passe que par le MCP
                        # de l'interface. La mesure a montré que les harnais
                        # démarrent bien ce serveur (opencode et vibe, stdio et
                        # http) ; ce qui manquait est la règle : sans elle, l'agent
                        # prend l'outil de sous-agent de son harnais et la
                        # délégation sort de la voie que la personne voit.
                        # Carnet : 2026-11-05-OBSIA-UI-t5-consigne-delegation.md.
                        instruction = memoire.CONSIGNE_DELEGATION + "\n\n" + instruction
                        fournisseur_obj.consigne_delegation_donnee = True
                    if fournisseur == "acp":
                        with self.deps.verrou_refus_office:
                            refus = self.deps.refus_office.pop((session.id, tour.agent or session.agent), [])
                        refus_envoyes[:] = refus
                        if refus:
                            instruction = memoire.note_refus_office(refus) + "\n\n" + instruction
                    flux = fournisseur_obj.repondre(agent.corps, instruction)
                for morceau in flux:
                    # Phase 29 : arrêté — en direct, on cesse de lire (la
                    # connexion est déjà coupée) ; un pont ACP, lui, finit
                    # son tour de lui-même en rendant `cancelled`.
                    if arretable["arret"].is_set() and memoire.est_direct(fournisseur):
                        break
                    if morceau.type == "raisonnement":
                        self.deps.magasin.ajouter_raisonnement(session, tour, morceau.texte)
                    elif morceau.type == "avis":
                        self.deps.magasin.ajouter_avis(session, tour, morceau.texte)
                    elif morceau.type == "reponse":
                        self.deps.magasin.ajouter_reponse(session, tour, morceau.texte)
                    elif morceau.type == "outil":
                        # Phase 22 : un outil appelé par l'agent lui-même n'est
                        # ni du raisonnement ni de la réponse — il est passé.
                        #
                        # T1, sauf une fois : si le profil de version dit que ce
                        # nom est celui par lequel **le harness délègue de
                        # lui-même**, alors ce n'est pas un outil ordinaire mais
                        # une délégation que l'interface n'a pas conduite. Elle
                        # est consignée pour être dite, et rien d'autre : hors du
                        # compte (aucune carte, aucune permission, aucune place
                        # réservée), aucune validation rétroactive. Le nom n'est
                        # pas écrit ici — il vient du marquage du pont.
                        if morceau.donnees.get("harnais"):
                            # H5 : la trace d'un appel du harnais d'outils.
                            self.deps.magasin.noter_appel_harnais(session, tour, morceau.donnees)
                        elif morceau.donnees.get("delegation_native"):
                            self.deps.magasin.ajouter_delegation_non_conduite(
                                session, tour, morceau.donnees)
                    elif morceau.type == "usage":
                        # Étape 1 (plan optimisation) : le compte de tokens
                        # réel renvoyé par le fournisseur, posé sur le tour.
                        self.deps.magasin.ajouter_usage(session, tour, morceau.donnees or {})

                # Le bloc ```delegation ne peut être reconnu qu'une fois la
                # réponse entière assemblée — un modèle en streaming peut le
                # couper en plein milieu d'un morceau. Simplification
                # connue : il reste visible tel quel pendant le direct, et
                # disparaît du texte seulement à cette relecture finale.
                # (Le bloc ```action, lui, a disparu avec la phase 6 : ce
                # n'est plus à l'interface d'écrire, et il n'y a plus rien
                # à extraire — cf. docs/ACP.md, relevé du 2026-10-15.)
                # Un appel d'outil écrit par un modèle sans outils se lit comme
                # tel, au lieu d'un marqueur brut — et il est neutralisé
                # **avant** d'extraire la délégation : un bloc de délégation
                # glissé dans un faux appel d'outil ne doit pas partir pour de
                # vrai pendant que l'écran dit « rien n'a été fait »
                # (relecture de la PR #61). Une délégation écrite à côté reste.
                if arretable["arret"].is_set():
                    with contextlib.suppress(Exception):
                        flux.close()
                    if reprise_neuve.get("auto"):
                        # Le message est parti, la transcription avec lui.
                        self.deps.magasin.ajouter_avis(session, tour, reprise_neuve["avis_auto"])
                    self.deps.magasin.terminer_tour(session, tour, arrete=True)
                    return
                brut = tour.reponse
                if memoire.est_direct(fournisseur):
                    brut = memoire.neutraliser_appels_outils(brut)
                texte_propre, delegation_brute = delegation_module.extraire_delegation(brut)
                # T2 du courrier : le bloc `message` quitte le fil et devient
                # une carte ; il ne reste rien de lui sous la bulle de l'agent.
                texte_propre, blocs_message = courrier.extraire(texte_propre)
                self.deps.magasin.finaliser_reponse(session, tour, texte_propre)

                if delegation_brute is not None and autoriser_delegation:
                    self._traiter_delegation(session, tour, delegation_brute)
                if blocs_message:
                    self._carte_de_courrier(session, tour, blocs_message)

                if reprise_neuve.get("avis"):
                    self.deps.magasin.ajouter_avis(session, tour, reprise_neuve["avis"])
                    self.deps.magasin.solder_reprise(session)
                self.deps.magasin.terminer_tour(session, tour)
            except FournisseurInjoignable as exc:
                # Phase 29 : un pont fermé faute d'avoir obéi à l'arrêt —
                # c'est l'arrêt demandé, pas une panne.
                if arretable["arret"].is_set():
                    self.deps.magasin.terminer_tour(session, tour, arrete=True)
                else:
                    if reprise_neuve.get("auto"):
                        # Phase 30 : le fil n'a pas pu partir — le message
                        # suivant le reprendra (relecture PR #106, constat 1).
                        self.deps.reserve.rearmer(session.id)
                    self.deps.magasin.terminer_tour(session, tour, outil=outil, erreur=str(exc))
                if refus_envoyes:
                    with self.deps.verrou_refus_office:
                        cle = (session.id, tour.agent or session.agent)
                        self.deps.refus_office[cle] = refus_envoyes + self.deps.refus_office.get(cle, [])
            except Exception as exc:  # noqa: BLE001
                # Un tour **revient toujours** : c'est ce que la phase 5
                # promet. Ce fil est un démon, personne ne l'attend, et une
                # exception qu'on ne rattrape pas le tue en silence — le tour
                # reste alors « en cours » pour toujours, sans erreur à
                # montrer, et l'attente n'a plus de fin. Une forme de message
                # inattendue a fait exactement ça le jour où un vrai `claude`
                # a été lancé pour de bon (`content` en **liste** de blocs,
                # que le protocole autorise). Le défaut est corrigé à la
                # source ; ce filet-ci est là pour que le prochain ne se
                # paie pas en attente muette.
                if reprise_neuve.get("auto"):
                    self.deps.reserve.rearmer(session.id)
                self.deps.magasin.terminer_tour(
                    session, tour,
                    erreur=(
                        f"Le tour s'est interrompu côté interface "
                        f"({type(exc).__name__} : {exc}). Le modèle "
                        f"« {session.modele} » a bien été lancé ; "
                        f"l'interface n'a pas su lire ce qu'il a renvoyé."
                    ),
                )

        # M4 (US-105) : une conversation sans carnet relève les carnets en
        # cours au départ du tour ; la fin du tour dira si elle en a créé un.
        fenetre = None
        if not session.chantier:
            try:
                fenetre = module_rattachement.FENETRES.ouvrir(
                    self.deps.config.chemin_coffre, session.id, session.agent, session.projet)
            except Exception:  # noqa: BLE001 — le rattachement ne tue jamais un tour
                traceback.print_exc()

        def travailler_puis_boucle():
            try:
                travailler()
            finally:
                if fenetre is not None:
                    try:
                        self._rattacher_apres_tour(session, tour, fenetre)
                    except Exception:  # noqa: BLE001 — le rattachement ne tue jamais un tour
                        traceback.print_exc()
                try:
                    self._boucle_apres_tour(session, tour)
                except Exception as exc:  # noqa: BLE001 — la boucle ne tue pas le fil
                    traceback.print_exc()
                    # Une boucle ne reste jamais `en_cours` sans tour : elle
                    # s'arrête, cause dite (relecture M1b, point 3).
                    boucle = module_boucle.REGISTRE.obtenir(session.id)
                    if boucle is not None and boucle.tour == tour.id:
                        boucle.phase = module_boucle.ARRETEE
                        boucle.cause = f"erreur interne de la boucle : {type(exc).__name__}: {exc}"
                self._boucle_cloturer(session)
                if module_boucle.REGISTRE.obtenir(session.id) is not None:
                    self.deps.magasin.signaler_boucle(session.id)
                # T3a du courrier : la boîte est relue en fin de tour, et les
                # non-lus ouvrent un tour neuf — éteint par défaut en service.
                self._courrier_apres_tour(session)

        threading.Thread(target=travailler_puis_boucle, daemon=True).start()

    def _rattacher_apres_tour(self, session, tour, fenetre) -> None:
        """M4 : la fenêtre du tour se ferme ; un carnet en cours apparu pendant
        le tour, attribué à l'agent de la conversation et sans conversation,
        devient le sien — sauf si l'on ne sait pas lequel (`rattachement`)."""
        voisine = module_rattachement.FENETRES.fermer(fenetre)
        if session.chantier:
            return
        pris = {s.chantier for s in self.deps.magasin.lister() if s.chantier}
        decision = module_rattachement.decider(
            self.deps.config.chemin_coffre, fenetre, voisine, pris)
        if decision is not None:
            self.deps.magasin.rattacher(session, tour, decision)

    def _propositions_de_sous_agent(self) -> list[dict]:
        """Les versions qu'un sous-agent peut **réellement** lancer, et leur rôle.

        Le juge est `sous_agents.lancable`, le même que pour la carte : une
        version `acp:vibe` (lecture seule non mesurée, 2026-11-05) n'entre donc
        jamais dans le schéma de l'outil. Le rôle vient de la description de la
        fiche de l'agent, ramenée sur une ligne — c'est ce qui permet à l'agent
        de choisir sans deviner (T5, lot 2).
        """
        propositions = []
        for version in self.deps.registre_versions.lister():
            # Cadrage 2026-11-06 : seules les versions du catalogue « sous-agent"
            # sont proposées, et toujours filtrées par `lancable` (juge unique).
            if version.get("catalogue") != "sous-agent":
                continue
            if not sous_agents.lancable(version)[0]:
                continue
            try:
                role = vault.lire_agent(self.deps.config.chemin_coffre, version["agent"]).description
            except Exception:  # fiche absente ou illisible : la version part sans rôle
                role = ""
            propositions.append({"nom": version["nom"], "role": role})
        return propositions

    def _arreter_tour(self, id_session: str) -> None:
        """Phase 29 (US-86) : arrête les tours en cours de la conversation.

        ACP : `session/cancel`, et le pont rend `cancelled` (mesuré sur les
        trois ponts) ; direct : la connexion coupée. Une permission en
        attente est refusée. Si un pont ignore l'annulation, il est fermé au
        bout de `DELAI_ARRET` s : un arrêt qui n'arrête pas n'en est pas un.
        """
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "conversation inconnue"})
            return
        with self.deps.verrou_arretables:
            entrees = list(self.deps.arretables.get(id_session, []))
        if not entrees:
            # Rien n'a été arrêté : on n'éteint donc pas le réveil (relecture #131,
            # point 4 — l'arrêt était posé avant cette garde, et la carte, ensuite,
            # affirmait une chose fausse). Et on dit ce qui reste : ce bouton
            # n'arrête que les tours de l'agent, pas le travail de fond.
            fond = self.deps.pupitre.en_cours(id_session)
            self._json(409, {"erreur": "Aucun tour en cours dans cette conversation : rien à arrêter."
                             + (f" {fond} sous-agent(s) de fond travaillent encore ;"
                                " leur carte dit leur état, et leur compte rendu"
                                " rouvrira un tour." if fond else "")})
            return
        # T2b : l'arrêt l'emporte sur un compte rendu encore en attente — un
        # arrêt qui relance tout seul un tour n'en serait plus un. L'horloge est
        # la même que celle de la pose des cartes (`monotonic`), et on ne l'écrit
        # qu'ici : après la garde, quand quelque chose a vraiment été arrêté.
        with self.deps.reveils.verrou:
            self.deps.reveils.arrets[id_session] = time.monotonic()
        self._personne_a_agi(id_session)  # la personne a repris la main
        for entree in entrees:
            entree["arret"].set()
            fournisseur_obj = entree.get("fournisseur")
            if fournisseur_obj is not None:
                fournisseur_obj.annuler()

                def forcer(entree=entree, fournisseur_obj=fournisseur_obj):
                    # Sous le verrou : le tour ne peut pas rendre son pont
                    # (et un tour suivant le reprendre) entre le constat et
                    # la fermeture. Une permission demandée après le premier
                    # balayage est refusée ici aussi.
                    with self.deps.verrou_arretables:
                        if entree in self.deps.arretables.get(id_session, []):
                            self.deps.magasin.refuser_permissions(id_session)
                            if hasattr(fournisseur_obj, "fermer"):
                                fournisseur_obj.fermer()

                minuterie = threading.Timer(DELAI_ARRET, forcer)
                minuterie.daemon = True
                minuterie.start()
        self.deps.magasin.refuser_permissions(id_session)
        self._json(200, {"arretes": len(entrees)})

    # ------------------------------------- T2b : le réveil par compte rendu
    def _reveiller_sur_sous_agent(self, id_session: str, etat: dict,
                                  publier: Callable[[dict], None]) -> None:
        """T2b — un sous-agent a fini : son compte rendu revient à l'agent.

        Non bloquant **pour l'appelant** (le fil du pupitre, qui vient de clore
        la carte) : on met le compte rendu dans la file de sa conversation et on
        rend la main. Une file par conversation, vidée par un seul fil : deux
        sous-agents qui finissent rapprochés se réveillent l'un après l'autre,
        dans l'ordre où ils ont fini.

        `publier` réécrit la carte : c'est par elle que se dit un compte rendu
        qui n'a **pas** pu revenir (session supprimée, arrêt, plafond, délai).
        """
        with self.deps.reveils.verrou:
            self.deps.reveils.file.setdefault(id_session, []).append((etat, publier))
            deja_actif = id_session in self.deps.reveils.actifs
            if not deja_actif:
                self.deps.reveils.actifs.add(id_session)
        if not deja_actif:
            threading.Thread(target=self._derouler_reveils, args=(id_session,),
                             daemon=True).start()

    def _derouler_reveils(self, id_session: str) -> None:
        """Vide la file des réveils d'une conversation, un par un, puis se retire.

        Un compte rendu qui lève — une sauvegarde qui lâche, par exemple — ne doit
        ni emporter les suivants de la file, ni laisser `actifs` posé : ce serait
        la conversation privée de réveil jusqu'au redémarrage, sans un mot. On le
        dit donc sur sa carte, on passe au suivant, et le `finally` rend le fil
        Se retirer et « plus rien à faire » doivent être **le même geste** : le
        relâchement de `actifs` se fait dans le bloc qui voit la file vide, pas
        après. Sinon un compte rendu arrivé entre le `return` et le relâchement est
        empilé sans dérouleur, et perdu sans un mot (re-vérification #131, point A).
        """
        try:
            while True:
                with self.deps.reveils.verrou:
                    attente = self.deps.reveils.file.get(id_session) or []
                    if not attente:
                        self.deps.reveils.file.pop(id_session, None)
                        # Sous la même serrure que le test : un compte rendu qui
                        # arrive maintenant ne verra plus `actifs` et ouvrira son
                        # propre fil ; un compte rendu arrivé avant aura rempli la
                        # file, et on continue.
                        self.deps.reveils.actifs.discard(id_session)
                        return
                    etat, publier = attente.pop(0)
                try:
                    self._reveiller_un_compte_rendu(id_session, etat, publier)
                except Exception as erreur:  # noqa: BLE001 — un fil mort est pire
                    self._reveil_en_echec(etat, publier, erreur)
        except BaseException:
            # Une interruption (Ctrl-C, arrêt du serveur) ne doit pas laisser la
            # conversation sans fil : on relâche, puis on relève.
            with self.deps.reveils.verrou:
                self.deps.reveils.actifs.discard(id_session)
            raise

    @staticmethod
    def _reveil_en_echec(etat: dict, publier: Callable[[dict], None], erreur: Exception) -> None:
        """L'échec d'un réveil se dit sur la carte, et rien d'autre ne tombe.

        `publier` peut être justement ce qui a échoué : on ne le rappelle qu'une
        fois, sous garde, et son échec ne remonte pas — il n'y a plus personne à
        prévenir, et la file doit continuer.
        """
        try:
            publier({**{k: v for k, v in etat.items() if not k.startswith("_")},
                     "reveil": f"compte rendu non remis : {type(erreur).__name__}"})
        except Exception:  # noqa: BLE001 — publier vient peut-être de lâcher
            pass

    def _reveiller_un_compte_rendu(self, id_session: str, etat: dict,
                                   publier: Callable[[dict], None]) -> None:
        """Un compte rendu : attends que la conversation soit libre, puis
        ouvre un tour neuf qui le porte.

        On n'interrompt jamais un tour en cours — « un seul tour à la fois »
        vaut aussi quand le message vient d'un sous-agent ; on attend
        (`tours_en_vol`), avec le plafond de fond pour ne pas attendre sans fin.
        """
        carte = str(etat.get("id") or "")
        with self.deps.reveils.verrou:
            vues = self.deps.reveils.cartes.setdefault(id_session, set())
            if carte and carte in vues:
                return  # une carte ne réveille qu'une fois, même republiée
            vues.add(carte)
        limite = time.monotonic() + sous_agents.DELAI_REVEIL
        raison = "la conversation n'a pas été libre dans le délai"
        while True:
            session = self.deps.magasin.obtenir(id_session)
            if session is None:
                return  # supprimée : la carte est partie avec elle, personne à réveiller
            with self.deps.reveils.verrou:
                arret = self.deps.reveils.arrets.get(id_session)
                consecutifs = self.deps.reveils.consecutifs.get(id_session, 0)
                tranchee = carte in self.deps.reveils.decidees.get(id_session, ())
            if arret is not None and arret > float(etat.get("_posee_le") or 0.0):
                raison = "vous avez arrêté cette conversation après la proposition"
                break
            # Le plafond ne compte que les cartes que personne n'a tranchées : la
            # boucle qui tourne toute seule (proposition expirée, compte rendu,
            # nouvelle proposition) n'a pas de clic, celle qu'un clic fait avancer
            # est du travail voulu (relecture #131, point 2).
            if not tranchee and consecutifs >= sous_agents.MAX_REVEILS:
                raison = (f"plafond de {sous_agents.MAX_REVEILS} réveils consécutifs "
                          "atteint : la personne doit reprendre la main")
                break
            if self.deps.magasin.tours_en_vol(id_session) == 0:
                # `_executer_tour` veut l'**agent** (son corps, ses zones), pas son
                # nom : on le relit au coffre au dernier moment, comme le fait un
                # tour lancé par la personne. Un agent disparu du coffre pendant
                # que le sous-agent travaillait ne se réveille pas.
                try:
                    agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
                except (vault.AgentIntrouvable, vault.CoffreIntrouvable):
                    raison = f"l'agent « {session.agent} » n'est plus dans le coffre"
                    break
                try:
                    tour = self.deps.magasin.demarrer_tour(
                        session,
                        sous_agents.message_de_reveil(etat),
                        seul=True,
                        reveil={
                            "carte": etat.get("id"),
                            "tache": etat.get("tache"),
                            "statut": etat.get("statut"),
                            "agent": etat.get("agent"),
                        },
                    )
                except FilOccupe:
                    tour = None  # un tour est parti entre-temps : on réessaie
                if tour is not None:
                    if not tranchee:
                        with self.deps.reveils.verrou:
                            self.deps.reveils.consecutifs[id_session] = consecutifs + 1
                    self._executer_tour(session, tour, agent, session.fournisseur,
                                        session.modele, True, session.modele_outil)
                    return
            if time.monotonic() >= limite:
                break
            time.sleep(0.25)
        # Les clés `_` sont internes au réveil (l'heure de la pose) : elles ne
        # retournent pas sur la carte, qui est publiée et relue telle quelle.
        publier({**{k: v for k, v in etat.items() if not k.startswith("_")},
                 "reveil": f"compte rendu non remis : {raison}"})

    def _personne_a_agi(self, id_session: str, carte: str | None = None) -> None:
        """La personne vient d'agir dans cette conversation.

        Un message remet le plafond des réveils à zéro. Une décision sur une carte
        (`carte` son identifiant) fait plus : elle marque **cette** carte comme
        tranchée, et son compte rendu ne comptera plus dans le plafond — c'est la
        différence entre une boucle qui tourne toute seule et un agent qui travaille
        sur des délégations qu'on lui a validées (relecture #131, point 2).
        """
        with self.deps.reveils.verrou:
            self.deps.reveils.consecutifs.pop(id_session, None)
            if carte:
                decidees = self.deps.reveils.decidees.setdefault(id_session, set())
                if len(decidees) > 500:  # une conversation très longue ne s'accumule pas
                    decidees.clear()
                decidees.add(carte)

    def _post_tours(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._demarrer_tour(morceaux[1], corps.get("instruction", ""))

    # ------------------------------------------------ T3a : le courrier reçu
    def _courrier_apres_tour(self, session) -> None:
        """T3a du courrier — en fin de tour, la boîte est relue.

        **Éteint par défaut** (`OBSIA_UI_COURRIER_INJECTION=1` l'allume) : la
        tranche se livre sans mise en service, puisque marquer `lu:` sans le
        geste qui traite enfermerait les messages dans un état que rien ne
        dénoue (cadrage T3, règle de mise en service). Rien ne part tant que la
        personne n'a pas allumé le réglage.

        Ne lève jamais : le courrier ne tue pas le fil. Un tour en vol, un
        plafond atteint, une boîte illisible ou un agent disparu arrêtent
        simplement la tentative — la boîte sera relue au tour suivant, et les
        messages non marqués y seront encore.
        """
        try:
            self._courrier_un_tour(session)
        except Exception:  # noqa: BLE001 — un tour ne meurt pas d'un message
            traceback.print_exc()

    def _courrier_un_tour(self, session) -> None:
        """Le détail de la décision, mesurable sans réseau ni modèle.

        L'ordre est celui du cadrage et il compte : on filtre, on borne, on
        ouvre le tour, **puis** on marque. Marquer d'abord et échouer à ouvrir
        le tour perdrait le message pour cette conversation ; ouvrir puis
        échouer à marquer le fait réinjecter au tour suivant, jamais le perdre
        (marque prématurée assumée, décision Q2).
        """
        if not getattr(self.deps.config, "courrier_injection", False):
            return
        if self.deps.magasin.tours_en_vol(session.id):
            return
        with self.deps.reveils.verrou:
            consecutifs = self.deps.reveils.consecutifs.get(session.id, 0)
        if consecutifs >= sous_agents.MAX_REVEILS:
            # Le même plafond que les comptes rendus : une conversation qui
            # n'est plus menée par la personne s'arrête, courrier compris.
            return
        projet = session.projet or courrier.projet_du_chantier(
            getattr(session, "chantier", ""))
        lus, _ = courrier.messages(self.deps.config.chemin_coffre)
        choix, reste = courrier.selectionner(courrier.concernes(
            lus, agent=session.agent, projet=projet, conversation=session.id))
        if not choix:
            return
        try:
            agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
        except (vault.AgentIntrouvable, vault.CoffreIntrouvable):
            return
        try:
            tour = self.deps.magasin.demarrer_tour(
                session,
                courrier.message_d_injection(choix, reste),
                seul=True,
                reveil={"courrier": [message["nom"] for message in choix]},
            )
        except FilOccupe:
            return  # un tour est parti entre-temps : le prochain relira la boîte
        courrier.marquer_lus(self.deps.config.chemin_coffre,
                             [message["nom"] for message in choix],
                             agent=session.agent, conversation=session.id)
        with self.deps.reveils.verrou:
            self.deps.reveils.consecutifs[session.id] = consecutifs + 1
        self._executer_tour(session, tour, agent, session.fournisseur,
                            session.modele, False, session.modele_outil)

    def _post_arret(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._arreter_tour(morceaux[1])

    def _post_arret_commande(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """H4 : arrête la commande du harnais en cours — le tour continue, et le
        modèle apprend que la personne l'a arrêtée."""
        if self.deps.magasin.obtenir(morceaux[1]) is None:
            self._json(404, {"erreur": "conversation inconnue"})
            return
        with self.deps.verrou_arretables:
            entrees = list(self.deps.arretables.get(morceaux[1], []))
        for entree in entrees:
            if "commande" in entree:
                entree["commande"].set()
        self._json(200, {"arretee": bool(entrees)})

    def _carte_de_courrier(self, session, tour, blocs: list[str]) -> None:
        """T2 du courrier : le bloc `message` d'un tour devient une carte.

        Rien n'est écrit ici — la carte ne fait que montrer ce que le bloc
        demandait, l'aperçu complet, ou le refus et sa phrase. Le `de:` de la
        carte est celui du tour : la conversation le pose, le bloc ne le dit pas.
        """
        carte = courrier.analyser(self.deps.config.chemin_coffre, blocs, tour.agent or session.agent)
        self.deps.magasin.poser_courrier(session, tour, carte)

    def _traiter_delegation(self, session, tour_delegant, delegation_brute: dict) -> None:
        """Vérifie que l'agent visé existe déjà dans le coffre (aucun
        rôle n'est inventé, VAULT-CONTRACT.md §1) avant de lancer quoi
        que ce soit pour lui. Le tour délégué est ajouté à LA MÊME
        session — il y apparaît comme un tour distinct, attribuable à
        l'agent délégataire (US-10) — pas dans une session séparée.

        `tour_delegant` est passé explicitement, jamais déduit de
        `session.tours[-1]` : plusieurs tours peuvent tourner en
        parallèle sur une même session (Phase 3), et le dernier de la
        liste au moment de l'appel n'est pas forcément celui qui délègue.
        """
        # Tranche 3 (équipe par tickets), décision de Kev : inclusion nommée,
        # pas de refus — une délégation hors équipe s'exécute normalement et son
        # tour apparaît, nommé par l'agent réel, dans le contexte des membres
        # suivants (même mécanisme que pour un membre, tranches 1 et 2).
        try:
            agent_delegue = vault.lire_agent(self.deps.config.chemin_coffre, delegation_brute["agent"])
        except vault.AgentIntrouvable:
            # aucun tour créé pour un agent qui n'existe pas — seule la
            # délégation elle-même est marquée refusée, sur le tour qui
            # l'a proposée.
            self.deps.magasin.proposer_delegation(session, tour_delegant, delegation_brute, "agent_inconnu")
            return

        self.deps.magasin.proposer_delegation(session, tour_delegant, delegation_brute, "acceptee")
        # Tranche 4b-a : `compte_rendu_attendu`, champ facultatif, reste à part
        # dans le bloc publié ; le délégué le reçoit, réinjecté ici seulement.
        instruction = delegation_brute["instruction"]
        attente = delegation_brute.get("compte_rendu_attendu")
        if isinstance(attente, str) and attente.strip():
            instruction = f"{instruction}\n\nCompte rendu attendu : {attente.strip()}"
        # Tranche 4b-b : `skills` et `mcp`, facultatifs, ne font que
        # restreindre ce que le membre charge déjà ; `budget` n'est lu nulle
        # part (indicatif, non appliqué).
        skills = _liste_de_noms(delegation_brute.get("skills"))
        # Tranche 3, Q1 : un membre dont la ligne nomme sa version tourne sur
        # l'outil et le modèle de celle-ci, quoi que le ticket écrive ; hors
        # équipe, le ticket décide.
        fournisseur, modele, modele_outil = (delegation_brute["fournisseur"], delegation_brute["modele"], "")
        version = self._version_du_membre(session, delegation_brute["agent"])
        if version is not None:
            fournisseur, modele, modele_outil = module_versions.vers_session(version)
        direct = memoire.est_direct(fournisseur)
        if skills is not None and direct:
            agent_delegue = dataclasses.replace(
                agent_delegue, skills=[s for s in agent_delegue.skills if s in skills]
            )
        tour_delegue = self.deps.magasin.demarrer_tour(
            session, instruction, agent=delegation_brute["agent"]
        )
        # Un ticket qui ne restreint pas ce qu'il annonce le dit, sur le tour :
        # un pont n'envoie pas la liste des skills (seul le fournisseur direct
        # la compose), et un champ mal formé est ignoré — tout est chargé.
        if skills and direct and not agent_delegue.skills:
            self.deps.magasin.ajouter_avis(
                session, tour_delegue,
                "skills du ticket absents de la fiche du membre : il tourne sans aucun skill.",
            )
        if skills is not None and not direct:
            self.deps.magasin.ajouter_avis(
                session, tour_delegue,
                "skills du ticket non appliqués : ce fournisseur charge la fiche entière.",
            )
        for champ in ("skills", "mcp"):
            if champ in delegation_brute and _liste_de_noms(delegation_brute[champ]) is None:
                self.deps.magasin.ajouter_avis(
                    session, tour_delegue,
                    f"champ « {champ} » du ticket mal formé (liste de noms attendue) : ignoré, tout est chargé.",
                )
        self._executer_tour(
            session,
            tour_delegue,
            agent_delegue,
            fournisseur,
            modele,
            autoriser_delegation=False,
            modele_outil=modele_outil,
            mcp_demandes=_liste_de_noms(delegation_brute.get("mcp")),
        )

    def _usage_du_contexte(self, session: Session) -> dict:
        """Le contexte que la session porte, compté ici et **jamais rangé** dans la
        session : il est recalculé à chaque lecture, donc il ne peut pas mentir.

        Le corps de l'agent est relu du coffre, comme la présence : c'est le texte
        qui part vraiment comme message système à chaque tour — à la consigne de
        tête près : la jauge compte celle « sans outils », alors qu'un tour qui
        joint des outils en sert une autre, de quelques dizaines de mots
        (relecture #235 ; ce qui part n'est connu qu'à l'ouverture des MCP). S'il ne se lit pas
        — agent retiré, fiche cassée, coffre absent — le compte vaut `None` plutôt
        que zéro : un zéro se lirait « contexte vide » et n'avertirait jamais.

        Le raisonnement n'est pas compté, et c'est voulu : il ne repart pas au
        modèle. Ce qui est compté, et pourquoi la session entière plutôt que le
        dernier envoi, est écrit dans `obsia_ui/contexte.py` — un seul endroit.
        """
        try:
            agent = vault.lire_agent(self.deps.config.chemin_coffre, session.agent)
        except (vault.AgentIntrouvable, vault.FicheIllisible,
                vault.CoffreIntrouvable):
            return contexte.usage(None, session.tours[session.debut_contexte:], session.version_id or "")
        # Ce qui part vraiment comme message système : pour un fournisseur
        # direct, la fiche **et** le contexte OBSIA compact (phase 18).
        if memoire.est_direct(session.fournisseur):
            corps = memoire.prompt_systeme(self.deps.config.chemin_coffre, agent)
        else:
            corps = agent.corps
        # US-83 : la jauge compte ce qui part — depuis un contexte vierge.
        return contexte.usage(corps, session.tours[session.debut_contexte:], session.version_id or "")

    def _presence_des_agents(self, session: Session) -> dict:
        """Ce que le coffre dit **maintenant** de chaque agent que la session
        utilise : le sien d'abord, puis ceux de son équipe, dans l'ordre où ils
        travaillent.

        « present » ou « manquant », jamais rien d'autre : ce n'est pas un avis
        sur l'agent, c'est une réponse à une question qu'on peut reposer — le
        fichier de l'agent est-il là, oui ou non. Une équipe dont un agent n'est
        plus dans le coffre se voit donc **nommée**, au lieu de démarrer
        tronquée en silence.

        « manquant » veut dire « on ne peut pas compter sur lui », pas
        seulement « son fichier est absent ». `lire_agent` passe par
        `lister_agents`, qui lit **tout** le dossier : un seul fichier mal formé
        — frontmatter jamais refermé, champ `name` ou `description` absent —
        fait lever pour **tous** les noms, y compris ceux dont la fiche est
        intacte. C'est le bon verdict : aucun de ces agents ne recevrait un tour
        (`_demarrer_tour` refuse pareil), et une équipe ne doit pas se croire
        complète quand le coffre ne se lit plus.

        Et si le dossier des agents a disparu, c'est encore « manquant » : on ne
        peut pas compter sur eux davantage. Les trois pannes du coffre —
        `AgentIntrouvable`, `FicheIllisible`, `CoffreIntrouvable` — se lisent
        donc ici de la même façon, parce qu'elles veulent dire la même chose
        **pour l'écran**. Les autres chemins, eux, les distinguent : ils
        répondent 400 quand l'agent manque, 500 quand le coffre ne se lit pas,
        et les nomment quand ils savent quoi nommer.
        """
        noms = [session.agent]
        for a in (session.equipe or {}).get("agents", []):
            if a["agent"] not in noms:
                noms.append(a["agent"])
        presence = {}
        for nom in noms:
            try:
                vault.lire_agent(self.deps.config.chemin_coffre, nom)
                presence[nom] = "present"
            except (vault.AgentIntrouvable, vault.FicheIllisible,
                    vault.CoffreIntrouvable):
                presence[nom] = "manquant"
        return presence

    def _post_permission(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._decider_permission(morceaux[1], corps=corps)

    def _decider_permission(self, id_session: str, corps: dict) -> None:
        """Transmet la décision de l'utilisateur à l'agent qui l'attend.

        **Cette route n'écrit rien**, et c'est tout le point de la phase 6
        (US-14, critère 16) : l'interface transmet un accord ou un refus, et
        c'est l'agent qui agit ensuite, avec ses propres outils. Il n'y a
        donc plus ici ni chemin, ni contenu, ni `open()` : la seule chose
        qui entre est `accepte`, la seule qui sorte est l'accusé.

        La demande est désignée par son **identifiant** (`{"id": …}`) et non
        par la position du tour : dès que deux tours vivent en parallèle
        (US-16), un index désignerait le mauvais tour à la première
        rotation d'un autre.
        """
        session = self.deps.magasin.obtenir(id_session)
        if session is None:
            self._json(404, {"erreur": "session introuvable"})
            return
        identifiant = corps.get("id")
        if not isinstance(identifiant, str) or not identifiant:
            self._json(400, {"erreur": "identifiant de demande manquant"})
            return
        accepte = corps.get("accepte")
        if not isinstance(accepte, bool):
            self._json(400, {"erreur": "« accepte » doit être un booléen"})
            return
        try:
            self.deps.magasin.decider_permission(session, identifiant, accepte)
        except ValueError as exc:
            self._json(409, {"erreur": str(exc)})
            return
        self._json(200, {"permission": {"id": identifiant, "accepte": accepte}})

    def _serveur_de_l_interface(self):
        """La fiche de l'outil de l'interface, si le coffre la déclare : ses
        classes d'outils servent au harnais. Son entrée de lancement, elle,
        ne vaut rien ici — c'est l'instance qui sert sa vraie adresse."""
        try:
            return next((s for s in mcp.lister(self.deps.config.chemin_coffre,
                                              self.deps.config.dossier_donnees)
                         if s.nom == sous_agents.NOM_OUTIL_MCP), None)
        except mcp.McpIllisible:
            return None

    def _ouvrir_mcp_direct(self, session, tour, version: dict, arretable: dict, fournisseur: str,
                           autoriser_delegation: bool = True):
        """Les serveurs MCP cochés sur la version d'un modèle direct, ouverts
        pour ce tour (T4), ou None. Un serveur qui ne s'ouvre pas est dit et
        laissé de côté ; l'écran dit la liste exacte des outils envoyés."""
        if not version.get("mcp"):
            return None
        valides, disparus, a_regler = _mcp_de_version_detail(self.deps.config, version)
        self.deps.registre_versions.noter_disparus(version["id"], disparus)
        for nom, raison in a_regler.items():
            self.deps.magasin.ajouter_avis(session, tour, f"MCP « {nom} » non envoyé : {raison}.")
        ouverts = {}
        for serveur in valides:
            if serveur.nom == sous_agents.NOM_OUTIL_MCP:
                continue  # l'outil de l'interface se joint par son entrée réelle, ci-dessous
            try:
                ouverts[serveur.nom] = (serveur, client_mcp.ouvrir(
                    serveur.nom, serveur.lancement,
                    confinement=client_mcp.Confinement(
                        module_relais.chemin_socket(self.deps.config.dossier_donnees),
                        identite=arbitre_reseau.identite(session.id, tour.agent or session.agent),
                        coffre=self.deps.config.chemin_coffre,
                        # Le dépôt produit porte le gabarit des déclarations :
                        # jamais en écriture, même sous un coffre déclaré.
                        proteges=(os.path.join(self.deps.config.chemin_coffre, "OBSIA"),
                                  # `.git` peut s'ouvrir (un écrivain commite),
                                  # pas ce qui y fait exécuter un programme.
                                  os.path.join(self.deps.config.chemin_coffre, ".git", "config"),
                                  os.path.join(self.deps.config.chemin_coffre, ".git", "hooks"),
                                  self.deps.config.dossier_donnees))))
            except client_mcp.McpInjoignable as exc:
                self.deps.magasin.ajouter_avis(session, tour, f"MCP non ouvert — {exc}")
        # L'outil de l'interface aux modèles directs (2026-11-22, décision de
        # l'utilisateur) : une version de modèle direct cochée
        # « proposer-un-sous-agent » reçoit l'outil, et l'appel suit
        # EXACTEMENT le même chemin que l'agent ACP — propositions figées au
        # premier tour de la conversation, carte à valider, sous-agent lancé
        # selon son niveau, compte rendu rendu au modèle. L'entrée part de
        # l'instance avec sa clé propre à la conversation, jamais du gabarit
        # fictif : c'est la même que `entree_mcp` sert au pont ACP. Un tour
        # délégué ne le reçoit jamais (`autoriser_delegation`), un délégué
        # ne délègue pas.
        if (autoriser_delegation
                and sous_agents.NOM_OUTIL_MCP in (version.get("mcp") or [])):
            if self.deps.pupitre.propositions(session.id) is None:
                self.deps.pupitre.fixer_propositions(
                    session.id, self._propositions_de_sous_agent())
            lancement = self.deps.pupitre.entree_harnais_mcp(session.id)
            serveur = dataclasses.replace(
                self._serveur_de_l_interface() or mcp.ServeurMcp(
                    nom=sous_agents.NOM_OUTIL_MCP, description="",
                    transport="http", permission="elevated", lancement=None),
                lancement=lancement)
            try:
                ouverts[sous_agents.NOM_OUTIL_MCP] = (
                    serveur, client_mcp.ouvrir(sous_agents.NOM_OUTIL_MCP, lancement))
            except client_mcp.McpInjoignable as exc:
                # Un message de `client_mcp` ne porte jamais le chemin de
                # l'URL (relecture #272) : l'URL de l'outil contient la clé
                # propre à la conversation, et une panne ne la rend pas à
                # l'écran — ni dans un journal.
                self.deps.magasin.ajouter_avis(session, tour, f"MCP non ouvert — {exc}")

        def decider(demande: dict, categorie: str) -> bool | None:
            if arretable["arret"].is_set():
                return False
            return self._demander_permission(session, tour, demande, categorie_imposee=categorie,
                                             fournisseur=fournisseur)

        boite = harnais.OutilsMcp.ouvrir_avec(ouverts, decider)
        for echec in boite.echecs:
            self.deps.magasin.ajouter_avis(session, tour, f"MCP non ouvert — {echec}")
        if not boite.clients:
            return None
        noms = ", ".join(o["function"]["name"] for o in boite.carte) or "aucun"
        self.deps.magasin.ajouter_avis(session, tour, f"Outils MCP envoyés au modèle : {noms}.")
        return boite

    def _demander_permission(self, session, tour, demande: dict,
                             categorie_imposee: str | None = None,
                             fournisseur: str | None = None,
                             acces_admin: bool = False) -> bool | None:
        """Une demande d'agir d'un agent : le serveur la juge, l'écran la tranche.

        Trois responsabilités, dans cet ordre, et pas une de plus :

        1. **Juger les chemins, ici et nulle part ailleurs.** La demande
           vient d'un modèle : c'est une *prétention*, et un modèle n'a
           aucune autorité sur les zones. On vérifie donc chaque chemin
           demandé pour `tour.agent` — **son** agent, jamais celui de la
           session : un délégataire n'écrit que chez lui (phase 4).
           `permissions.classer` range la demande (lecture du coffre ou
           hors, écriture en zone ou hors, secret, commande), puis le
           **niveau de la session** (`niveaux.decider`) l'accorde d'office,
           la pose à l'écran ou la refuse. Au niveau Prudent, une écriture
           hors zone est refusée d'office ; en Autonome elle se demande, en
           Dangereux elle s'accorde. Un secret ne s'accorde jamais d'office.
        2. **Montrer sans exécuter.** On publie de quoi juger sur pièces —
           titre, genre, chemins, et le texte que l'agent se propose
           d'écrire — puis on attend la décision, jusqu'à `DELAI_PERMISSION`.
        3. **Rendre un verdict net.** `True` accordé, `False` refusé, `None`
           personne n'a tranché — et `None` vaut refus, parce qu'une écriture
           sans réponse n'est pas une écriture autorisée.

        **Aucun fichier n'est ouvert ici**, et c'est tout le point : l'écriture
        appartient à l'agent. Cette méthode ne fait que juger, montrer et
        attendre.

        Limite connue, écrite ici pour ne pas être découverte en production :
        un agent peut demander à *exécuter* un programme plutôt qu'à écrire
        un fichier. On ne vérifie alors que les chemins qu'il annonce — et il
        n'en annonce aucun. La règle des zones ne s'applique pas à du code
        qui tourne : ce que le coffre contrôle à cette porte, c'est
        l'écriture de fichier, pas l'exécution (docs/ACP.md).
        """
        outil = demande.get("toolCall")
        outil = outil if isinstance(outil, dict) else {}
        genre = str(outil.get("kind") or "")
        chemins = permissions.chemins_demandes(demande)
        # Un agent dont la fiche ne se lit pas est tenu pour lecture seule :
        # dans le doute, on n'élargit rien.
        # Le niveau se lit **une fois** : c'est celui qui juge et celui
        # qu'on écrit au fil, même si l'utilisateur le change entre-temps.
        niveau = session.niveau
        try:
            lecture_seule = vault.lire_agent(self.deps.config.chemin_coffre, tour.agent).read_only
        except Exception:
            lecture_seule = True
        try:
            noms_agents = [a.nom for a in vault.lister_agents(self.deps.config.chemin_coffre)]
        except Exception:
            noms_agents = None  # inconnus : aucun worktree accordé
        try:
            if categorie_imposee is not None:
                # Outil MCP d'un modèle direct (T4) : la classe vient de la
                # fiche, par la boucle du harnais — jamais de la demande, qu'un
                # agent ACP pourrait remplir à sa guise. Inconnue : non déclaré.
                categorie, raison = (categorie_imposee if categorie_imposee in mcp.CATEGORIES
                                     else mcp.NON_DECLARE), ""
            else:
                categorie, raison = permissions.classer(
                    self.deps.config.chemin_coffre, tour.agent, lecture_seule,
                    self.deps.config.dossier_worktrees, chemins, genre,
                    ecrit=permissions.porte_une_ecriture(demande),
                    noms_agents=noms_agents,
                    interdits=[self.deps.config.dossier_donnees],
                )
            # Le modèle local (niveau Dangereux, secrets) : tranche D.
            verdict = module_niveaux.decider(
                niveau, categorie, lecture_seule=lecture_seule,
                # Le cran « sorties assumées » de la session (2026-11-22), lu à
                # chaque demande : celui qui expire pendant un tour fait
                # repousser les cartes du même tour, à l'heure et pas au tour.
                sorties_assumees=module_niveaux.sorties_assumees_en_vigueur(
                    getattr(session, "sorties_assumees", "")),
                # Local ou distant se juge sur le modèle **du tour** : en
                # équipe, un membre sur pont ACP d'une session au gestionnaire
                # local reste distant (vision, Q9 ; relecture de cap, PR #268).
                modele_local=modele_local(self.deps.config, fournisseur or session.fournisseur),
                harnais=demande.get("harnais") is True,
                commande=str(((demande.get("toolCall") or {}).get("rawInput") or {}).get("command") or ""),
                # Un dépôt qui déclare un filtre git exécutant : pas de liste blanche.
                git_executant=demande.get("git_executant") is True,
                zones=zones_de_lecture(self.deps.config),
                acces_admin=acces_admin,
                destinations=(module_ssh_admin.agent().destinations
                              if acces_admin and module_ssh_admin.agent() else ()),
            )
        except Exception:
            # Une demande qui ne se juge pas est refusée, jamais laissée
            # sans réponse ni accordée.
            categorie, verdict = "refus", module_niveaux.REFUSER
            raison = "la demande n'a pas pu être jugée : refusée par précaution."
        # Le motif d'une demande qui se pose (écriture hors zone en
        # autonome…) reste à l'écran : c'est ce qui la distingue d'une autre.
        motif = raison
        if verdict == module_niveaux.REFUSER:
            raison = raison or "le niveau de la session refuse ce genre de demande."
        else:
            raison = ""
        options = demande.get("options")
        options = [o for o in options if isinstance(o, dict)] if isinstance(options, list) else []
        # Un accord se donne une fois : un accord « toujours » ferait que
        # l'agent ne demande plus, et le serveur ne verrait plus aucun
        # chemin — filtre des secrets et zones compris.
        if not raison and permissions.toujours_seul(options):
            raison = "la demande n'offre pas d'accord valable une seule fois."
        titre = outil.get("title")
        permission = {
            "titre": titre if isinstance(titre, str) and titre else "Action de l'agent",
            "genre": genre,
            "chemins": chemins,
            "apercu": permissions.apercu_de_la_demande(demande),
            "commande": permissions.commande_de(demande),
            "options": options,
            "raison": raison,
        }
        # Le harnais le dit au modèle : c'est l'interface qui refuse, pas la
        # personne (séance du 2026-11-25). Seule la session pose la marque :
        # celle qu'une demande apporterait est d'abord retirée.
        demande.pop("refus_office", None)
        if raison:
            statut = "hors_zone"
            demande["refus_office"] = raison
        elif verdict == module_niveaux.ACCORDER and permissions.une_fois_offerte(options):
            # Sans option « une fois » offerte, rien ne s'accorde d'office :
            # le fil dirait « accordée » quand l'agent recevrait un refus.
            statut = "acceptee_auto"
        else:
            statut = "en_attente"
        permission["categorie"] = categorie
        permission["motif"] = motif if statut == "en_attente" else ""
        permission["niveau"] = niveau
        if statut == "en_attente":
            # T4-3 : le tour va attendre un accord — le téléphone sonne
            # maintenant, car `demander_permission` ne rend la main qu'une fois
            # l'accord tranché. `prevenir` lance un fil et ne lève pas.
            ntfy.prevenir(self.deps.config,
                          tour.instruction or permission["commande"] or permission["titre"],
                          session.agent, niveau, titre="accord attendu",
                          journal=self.deps.journal_demandes)
        return self.deps.magasin.demander_permission(session, tour, permission, statut,
                                                      delai=self.deps.config.delai_permission)

