"""Les routes des demandes (T4-2) : déposer, lire la file, suivre une demande.

`POST /demandes` crée la session **par le chemin de `POST /sessions`**
(`_creer_session`) et poste le premier tour **par celui de
`POST /sessions/<id>/tours`** (`_preparer_tour`, `_lancer_tour`) : aucune
logique de création n'est recopiée ici. Ce n'est pas une route d'écriture :
la demande fait tourner un agent, qui écrit avec ses propres outils, aux
conditions du niveau de sa session — plafonné (`demandes.plafonner`).

Les erreurs portent un `code` stable (`{"erreur", "code"}`) : l'assistant
vocal qui les reçoit doit pouvoir dire autre chose que « je n'ai pas compris ».
"""
from __future__ import annotations

import traceback

from .. import demandes as module_demandes, niveaux as module_niveaux
from ..session import ElevationRefusee
from .commun import RefusHttp


def _defaire_creation(magasin, session, tour=None) -> None:
    """Défait une création interrompue : le tour, puis la session.

    La file n'a rien à défaire : `ajouter` en est la dernière écriture et
    n'est atteinte qu'une fois tout le reste prêt. Mais `_preparer_tour` a
    déjà inscrit le tour dans `_tours_en_vol`, et `supprimer` refuse alors la
    session (`FilOccupe`) : sans clore le tour d'abord, l'échec laisserait une
    session bloquée à jamais (2e relecture, point A).

    Le nettoyage est best-effort — il ne doit pas remplacer l'erreur qu'on
    rapporte. Fonction de module et non méthode : `test_domaines_gestionnaire`
    exige que toute méthode d'un mixin appartienne à un domaine déclaré.
    """
    if session is None:
        return
    if tour is not None:
        try:
            magasin.terminer_tour(session, tour, erreur="la demande n'a pas pu être créée")
        except Exception:  # noqa: BLE001 — voir la docstring
            pass
    try:
        magasin.supprimer(session.id)
    except Exception:  # noqa: BLE001 — voir la docstring
        pass


class DemandesMixin:
    def _demande_json(self, demande: dict, detail: bool = False) -> dict:
        session = self.deps.magasin.obtenir(demande["session"])
        rendu = {**demande, "etat": module_demandes.etat(session)}
        if detail:
            rendu["dernier_message"] = module_demandes.dernier_message(session)
            rendu["accord"] = module_demandes.accord_en_attente(session)
        return rendu

    def _get_demandes(self, chemin: str, morceaux: list[str]) -> None:
        self._json(200, {"demandes": [self._demande_json(d) for d in self.deps.file_demandes.lister()]})

    def _get_demande(self, chemin: str, morceaux: list[str]) -> None:
        demande = self.deps.file_demandes.obtenir(morceaux[1])
        if demande is None:
            self._json(404, {"erreur": "demande inconnue", "code": "demande_inconnue"})
            return
        self._json(200, self._demande_json(demande, detail=True))

    def _post_demandes(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        instruction = corps.get("instruction")
        if not isinstance(instruction, str) or not instruction.strip():
            self._json(400, {"erreur": "l'instruction manque : envoyez {\"instruction\": \"…\"}",
                             "code": "instruction_manquante"})
            return
        origine = corps.get("origine")
        if not isinstance(origine, str) or not origine.strip():
            self._json(400, {"erreur": "l'origine manque : dites d'où vient la demande (« voix »…)",
                             "code": "origine_manquante"})
            return
        origine = origine.strip()
        if origine not in module_demandes.ORIGINES:
            self._json(400, {"erreur": "origine inconnue : "
                                       f"{', '.join(module_demandes.ORIGINES)}",
                             "code": "origine_inconnue"})
            return
        niveau = corps.get("niveau")
        if niveau is not None and niveau not in module_niveaux.NIVEAUX:
            self._json(400, {"erreur": f"niveau inconnu : choisissez parmi {', '.join(module_niveaux.NIVEAUX)}",
                             "code": "niveau_inconnu"})
            return
        niveau = module_demandes.plafonner(niveau, origine)
        # Le corps de la session ne porte que des chaînes : un nombre n'a pas
        # de `.strip()` et finissait en 500 (relecture, point 6), ou passait
        # tel quel jusqu'au fournisseur (2e relecture, point C).
        for cle, code in (("agent", "agent_invalide"), ("fournisseur", "fournisseur_invalide"),
                          ("modele", "modele_invalide")):
            if corps.get(cle) is not None and not isinstance(corps[cle], str):
                self._json(400, {"erreur": f"{cle} doit être une chaîne de caractères",
                                 "code": code})
                return
        file_ = self.deps.file_demandes
        # Le rôle est porté par la session : `assistant` quand la voix ne
        # nomme personne — jamais la version par défaut de l'écran.
        agent = corps.get("agent") or "assistant"
        with file_.verrou:
            # Une seule lecture de la file par POST : le contrôle d'idempotence
            # et le dépôt partagent la liste lue ici (relecture T4-2, point 4).
            base = file_.lister()
            existante = file_.recente(instruction, origine, agent, niveau, base)
            if existante is not None:
                self._json(200, {"demande": existante["id"], "session": existante["session"],
                                 "etat": self._demande_json(existante)["etat"]})
                return
            corps_session = {"agent": agent}
            for cle in ("fournisseur", "modele"):
                if corps.get(cle) is not None:
                    corps_session[cle] = corps[cle]
            session = None
            tour = None
            try:
                session = self._creer_session(corps_session)
                self.deps.magasin.fixer_origine(session, origine)
                self.deps.magasin.regler_niveau(session, niveau, a_la_creation=True)
                session, tour, agent = self._preparer_tour(session.id, instruction)
                demande = file_.ajouter(session.id, instruction, session.agent, niveau, origine, base)
            except RefusHttp as refus:
                _defaire_creation(self.deps.magasin, session, tour)
                self._json(refus.statut, {**refus.corps, "code": "session_refusee"})
                return
            except ElevationRefusee as refus:
                # Ne devrait pas arriver : la route a déjà plafonné le niveau.
                # Le domaine reste seul juge, et le 409 dit pourquoi — jamais 500.
                _defaire_creation(self.deps.magasin, session, tour)
                self._json(409, {"erreur": str(refus), "code": "elevation_refusee"})
                return
            except Exception as erreur:  # noqa: BLE001 — tout échec défait la création
                _defaire_creation(self.deps.magasin, session, tour)
                # La pile part sur stderr : sans elle, le 500 ne laisse rien à
                # lire dans le journal (2e relecture, point B).
                traceback.print_exc()
                self._json(500, {"erreur": f"la demande n'a pas pu être créée : {erreur}",
                                 "code": "creation_impossible"})
                return
        # Le journal est une trace, pas l'état : si la ligne ne s'écrit pas, la
        # demande est déposée et tourne quand même — seule la trace manque, et
        # la pile le dit sur stderr. Défaire une demande qui tourne déjà pour
        # un journal en échec serait payer la trace du prix du travail.
        try:
            self.deps.journal_demandes.noter(demande)
        except Exception:  # noqa: BLE001 — voir ci-dessus
            traceback.print_exc()
        self._json(201, {"demande": demande["id"], "session": session.id, "etat": "lancee"})
        self._lancer_tour(session, tour, agent)

