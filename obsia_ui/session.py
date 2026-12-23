"""Le modèle de session — décidé à la porte 6 (docs/PLAN.md) : une session
est une suite ORDONNÉE de tours, jamais un état unique qui s'écraserait.
Cette tranche (1a) n'affiche que le dernier tour, mais le stocke déjà en
liste : la tranche 3 du plan (le fil des tours précédents) n'aura qu'un
écran à ajouter, pas ce modèle à réécrire.

Persistance : un fichier JSON par session (pas de base de données, cf.
docs/STACK.md), écrit après chaque tour terminé — suffisant pour survivre à
un redémarrage du service, pas conçu pour rejouer un historique entre
sessions différentes (hors périmètre du cadrage).
"""

from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field

from . import limites

#: Combien de temps un tour accepte d'attendre une décision humaine avant de
#: la dire expirée — la valeur par défaut ; le serveur passe
#: `config.delai_permission` (`OBSIA_UI_DELAI_PERMISSION`, 2026-11-20). Le
#: silence du pont ACP (`DELAI_REPONSE`) ne court pas pendant cette attente :
#: la réponse à `session/request_permission` se fait dans la boucle de
#: lecture, qui ne compte rien tant qu'elle attend la personne.
DELAI_PERMISSION = 180.0


@dataclass
class Tour:
    instruction: str
    # Identifiant stable du tour (persistant) : sert à distinguer un tour en
    # vol d'un tour abandonné, par identité et non par position dans la liste.
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    agent: str = ""  # agent qui EXÉCUTE ce tour — le sien pour un tour normal,
    # celui du délégataire pour un tour né d'une délégation (Phase 4, US-10) ;
    # jamais mis en cache ailleurs que sur le tour lui-même, pour la même
    # raison qu'au §2 (permissions.py) : la zone d'écriture se recalcule
    # toujours à partir de CE champ, jamais de celui de la session.
    reponse: str = ""
    raisonnement: str | None = None  # None = ce modèle n'en fournit pas (US-8)
    # Étape 1 (plan optimisation) : tokens de contexte renvoyés par le
    # fournisseur pour ce tour — None quand il ne les rapporte pas (ACP sans
    # usage_update, API sans include_usage, ou session d'avant ce champ).
    tokens: int | None = None
    # Jauge en tokens (2026-12-04) : la taille du contexte du modèle, quand le
    # fournisseur la rapporte (`size` d'un usage_update ACP) ; None sinon.
    fenetre: int | None = None
    # La version de la session quand le tour est parti : la jauge est propre à
    # chaque version (Kev, 2026-12-06) — un tour d'une autre version ne prête
    # pas ses chiffres.
    version_id: str = ""
    # R1 (quotas et relais) : la reprise d'un relais partie avec ce tour vers
    # un modèle direct — l'historique des tours suivants la renvoie avec sa
    # demande, sans quoi le modèle l'oublierait dès le deuxième message. Jamais
    # envoyée à la page.
    reprise: str = ""
    horodatage: float = field(default_factory=time.time)
    termine: bool = False
    erreur: str | None = None  # message distinct si le modèle est injoignable (US-7)
    # R2 (quotas et relais, US-97) : la limite du fournisseur lue dans
    # `erreur` (`limites.lire_limite`) — l'heure de reprise que la page dit.
    limite: dict | None = None
    # 2026-11-19 : coupé par un redémarrage de l'interface — la page offre
    # « Reprendre » (un tour neuf, décidé par la personne, jamais rejoué seul).
    interrompu: bool = False
    # Phase 29 (US-86) : l'utilisateur a arrêté ce tour. Ce n'est pas une
    # erreur — ce qui a été produit reste, et le fil le dit.
    arrete: bool = False
    permission: dict | None = None
    # Ce que l'interface dit du tour sans que ce soit la parole de l'agent
    # (phase 18, tranche E) : un modèle refusé par le pont, et celui retenu.
    avis: list[str] = field(default_factory=list)
    # Demande d'agir d'un agent (phase 6, US-14) — l'agent demande, l'interface
    # transmet la décision, l'agent agit lui-même. Le dict porte `id` (pour que
    # la décision retrouve son tour), `titre`, `genre`, `chemins`, `apercu`,
    # `options`, et un `statut` posé par le SERVEUR — "en_attente" (les chemins
    # se pose) | "acceptee" | "acceptee_auto" (accordée d'office par le niveau
    # de la session) | "refusee" | "hors_zone"
    # (refusée d'office, jamais montrée comme acceptable) | "expiree" (personne
    # n'a tranché). Rien de non sérialisable ici : l'attente vit dans le
    # magasin, pas sur le tour, sinon `asdict()` emporterait un verrou.
    # La carte d'un sous-agent proposé pendant ce tour (phase 22, tranche B1) :
    # tâche, chemins, versions, et un `statut` — en_file | proposee | en_cours |
    # termine | refusee | arrete | expiree | erreur | interrompu.
    sous_agent: dict | None = None
    delegation: dict | None = None
    # statut de la délégation : "acceptee" (l'agent existe, un tour a été
    # lancé pour elle) | "agent_inconnu" (refusée d'office, aucun tour créé —
    # aucun rôle n'est inventé, VAULT-CONTRACT.md §1)
    #
    # T1 : les délégations que l'interface n'a **pas** conduites — le harness a
    # lancé son propre sous-agent, et l'interface ne l'a appris qu'en lisant son
    # flux. Chacune est un dict `{id, outil, titre}` : `id` est le `toolCallId`
    # (la même délégation revient en `tool_call` puis en `tool_call_update`),
    # `outil` le nom que le harness a donné — d'où vient la reconnaissance.
    # Hors du compte : ni `sous_agent`, ni `permission`, ni place réservée ; une
    # phrase à l'écran, rien de plus. Jamais confondu avec `delegation`, qui est
    # celle que l'interface a conduite.
    delegations_non_conduites: list[dict] = field(default_factory=list)
    # H4 (harnais d'outils) : la commande que le harnais fait tourner pour ce
    # tour, suivie pendant qu'elle tourne — `{commande, sortie, en_cours, code,
    # cause}`. `None` sans commande.
    terminal: dict | None = None
    # H5 : une trace par appel d'outil du harnais — `{nom, cible, issue}` —, et
    # la marque d'un tour arrêté au plafond (l'écran y offre « continuer »).
    appels_harnais: list[dict] = field(default_factory=list)
    plafond_harnais: bool = False
    boucle_harnais: bool = False
    # T2b : ce tour existe parce qu'un sous-agent a fini — il porte son compte
    # rendu, et `reveil` dit d'où il vient : `{carte, tache, statut, agent}`.
    # `None` pour un tour venu de la personne. Ce champ est la seule marque
    # durable de l'origine : l'écran s'en sert pour étiqueter la bulle, et
    # l'instruction, elle, le dit en clair à l'agent (il ne doit jamais croire
    # que la personne vient de parler).
    reveil: dict | None = None
    # M1b : ce que l'écran montre à la place de l'instruction, pour un tour de
    # la boucle d'équipe : `{qui: "vous"|"boucle", texte}`. L'instruction reste
    # la consigne complète envoyée au modèle ; la bulle dit la demande de la
    # personne, ou que la boucle a relancé le gestionnaire. `None` ailleurs.
    affichage: dict | None = None
    # T2 du courrier : la carte du message que ce tour propose d'envoyer —
    # `{statut, refus, de, date, pour, projet, sujet, corps, nom, apercu,
    # chemin, bloc}`. `statut` vaut "en_attente" | "refuse" | "envoye" |
    # "renonce" ; le `bloc` brut y est gardé pour que l'envoi le **relise** au
    # lieu de croire la carte, et pour que `de:` ne vienne jamais de l'écran.
    # `None` pour un tour qui ne propose pas de message.
    courrier: dict | None = None
    # M4 (US-105) : ce que la fin de ce tour a décidé du rattachement de la
    # conversation — `{carnet, projet, titre}` quand elle a été rattachée au
    # carnet que le tour a créé, `{refus, carnets}` quand on n'a pas su lequel.
    # `None` ailleurs. L'écran en fait une ligne sous le tour.
    rattachement: dict | None = None
    # T3 de la carte réseau (`docs/CADRAGE-identite-session-relais.md`, D5) :
    # les cartes réseau posées pendant ce tour — une liste, pas un emplacement :
    # elles coexistent entre elles et avec une carte d'écriture. Chacune :
    # `{id, destination ("hôte:port"), pont, outil, pose, statut}`, `statut`
    # "en_attente" | "autorisee" | "refusee" | "expiree". L'accord « une fois »
    # se lit ici, et nulle part ailleurs : rien n'entre dans la liste blanche.
    cartes_reseau: list[dict] = field(default_factory=list)


#: D4 : un accord « une fois » vaut au plus ce délai après la pose de sa carte.
DUREE_ACCORD_RESEAU = 30 * 60


@dataclass
class Session:
    id: str
    agent: str
    fournisseur: str
    modele: str
    tours: list[Tour] = field(default_factory=list)
    # Le chantier que la session sert, quand elle est née d'un chantier ou d'une
    # équipe rappelée : le carnet du chantier, en chemin relatif au coffre. Il est
    # **affiché**, et il ne dit rien de l'endroit où l'agent travaille — c'est la
    # racine du coffre, toujours (cf. `gestionnaire.commun._construire_fournisseur`).
    chantier: str = ""
    # Le nom du projet de ce chantier (champ `projet:` du carnet), rangé à la
    # création pour que l'en-tête du fil le montre sans relire le coffre (US-77).
    projet: str = ""
    # US-83 (phase 27) : au changement de version, « repartir avec un contexte
    # vierge » fait commencer ici ce qui repart vers un fournisseur direct ; et
    # « continuer » vers un pont ACP qui repart à neuf laisse une reprise en
    # attente — la transcription du fil, jointe à son premier tour.
    debut_contexte: int = 0
    # M2-2 : la remise à zéro d'une boucle d'équipe — d'où repart l'historique
    # de chaque membre (agent → index de tour). Le gestionnaire n'y figure pas :
    # il garde son contexte. Vidé avec le fil.
    debut_membres: dict = field(default_factory=dict)
    # M2-3 : d'où part la boucle en cours dans le carnet — `{demande,
    # registres_avant}` — posé à la première approbation, effacé à la clôture.
    # C'est ce qui permet, après un redémarrage, de la relire au carnet.
    boucle_origine: dict = field(default_factory=dict)
    reprise_en_attente: bool = False
    # Quotas et relais, R1 (US-95, US-96) : la reprise d'un relais, écrite au
    # clic — transcription et carnet relus à ce moment-là — et jointe au tour
    # suivant ; elle reste tant qu'aucun tour n'a abouti avec elle. L'avis
    # qu'elle laisse au fil l'accompagne.
    relais_en_attente: str = ""
    relais_avis: str = ""
    # D'où part la transcription du relais en attente : un second relais (le
    # tour relayé a échoué à son tour) la reprend du même point, au lieu de
    # repartir du bout du fil, où il n'y a plus rien d'abouti.
    relais_depuis: int = 0
    # La composition d'une équipe rappelée (phase 8) : `{"nom": …, "agents": […]}`,
    # les agents dans l'ordre du fichier, chacun avec son fournisseur, son modèle
    # et son rôle. None pour une session ouverte à la main ou depuis un chantier :
    # une session sans équipe n'a pas de composition, elle a un agent.
    equipe: dict | None = None
    # Le nom de la conversation (phase 18, US-40) : libre et modifiable. Une
    # conversation neuve reçoit un nom par défaut **distinct** — agent, date et
    # heure —, pour que deux conversations du même agent ne se confondent plus.
    # Un document d'avant la tranche n'en a pas : il le reçoit à la lecture.
    nom: str = ""
    # Quand la conversation a été ouverte (secondes depuis l'époque). 0 pour un
    # document d'avant la tranche, que `lister` date alors par son premier tour.
    cree: float = 0.0
    # La version d'agent sur laquelle la conversation est ouverte (phase 18,
    # tranche E, US-43) : son **nom**, pour l'écran, et le modèle qu'elle
    # demande au pont ACP (`modele` y porte l'agent lancé, docs/ACP.md). Vides
    # pour une session ouverte sans version. Copiés ici, et non relus de la
    # version : renommer ou supprimer une version ne change pas une
    # conversation déjà ouverte.
    version: str = ""
    #: L'identifiant de la version (phase 21) : ses MCP se relisent à chaque
    #: tour — décocher agit au tour suivant. Vide : aucune version, aucun MCP.
    version_id: str = ""
    modele_outil: str = ""
    #: Le niveau d'autorisation de la session (`niveaux.NIVEAUX`) : ce qui
    #: s'accorde d'office, se demande ou se refuse. Prudent par défaut, et pour
    #: une session d'avant les niveaux.
    niveau: str = "prudent"
    #: D'où vient la conversation (T4-2) : vide pour l'écran, « voix » pour une
    #: demande dictée. Le serveur s'en sert pour refuser d'élever le niveau.
    origine: str = ""
    #: L'échéance ISO du cran « sorties assumées » (2026-11-22) : posé par son
    #: mot écrit sur une session Autonome, il vit deux heures et retombe tout
    #: seul. Vide : pas de cran. Jamais posé à la naissance d'une session —
    #: une session nouvelle repart sans lui, le mot se retape.
    sorties_assumees: str = ""
    # Pas de `dossier_travail` ici, et c'est délibéré : où l'agent travaille ne
    # dépend pas de la session, mais du cerveau qu'il doit charger. La réponse est
    # unique — la racine du coffre — et elle est écrite une seule fois, dans
    # `gestionnaire.commun._construire_fournisseur`. Une session née d'un chantier travaille
    # donc au même endroit qu'une autre : le chantier est un contexte, pas une
    # clôture.

    def vers_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def depuis_dict(d: dict) -> "Session":
        tours = [Tour(**t) for t in d.get("tours", [])]
        # Phase 23 : un tour relu `termine: false` n'a plus personne derrière lui
        # (l'interface a redémarré). Il est dit **interrompu** — et ce qu'il
        # attendait, une permission comprise, est abandonné, jamais rejoué.
        for tour in tours:
            if not tour.termine:
                tour.termine = True
                tour.interrompu = True
                tour.erreur = tour.erreur or (
                    "Interrompu par un redémarrage de l'interface : ce qui était en "
                    "attente (une permission comprise) est abandonné, pas rejoué.")
                if isinstance(tour.permission, dict) and tour.permission.get("statut") == "en_attente":
                    tour.permission = {**tour.permission, "statut": "abandonnee"}
            if isinstance(tour.sous_agent, dict) and tour.sous_agent.get("statut") in (
                "en_file", "proposee", "en_cours"
            ):
                tour.sous_agent = {**tour.sous_agent, "statut": "interrompu",
                                   "compte_rendu": "Interrompu par un redémarrage de l'interface."}
        return Session(
            id=d["id"],
            agent=d["agent"],
            fournisseur=d["fournisseur"],
            modele=d["modele"],
            tours=tours,
            chantier=d.get("chantier", ""),
            projet=d.get("projet", ""),
            debut_contexte=d.get("debut_contexte", 0),
            debut_membres=d.get("debut_membres") or {},
            boucle_origine=d.get("boucle_origine") or {},
            reprise_en_attente=d.get("reprise_en_attente", False),
            relais_en_attente=d.get("relais_en_attente", ""),
            relais_avis=d.get("relais_avis", ""),
            relais_depuis=d.get("relais_depuis", 0),
            equipe=d.get("equipe"),
            nom=d.get("nom", ""),
            cree=d.get("cree") or (tours[0].horodatage if tours else 0.0),
            version=d.get("version", ""),
            version_id=d.get("version_id", ""),
            modele_outil=d.get("modele_outil", ""),
            # Seuls les niveaux qu'un geste de l'utilisateur peut poser se
            # relisent ; Dangereux attend sa confirmation (tranche D).
            niveau=d.get("niveau") if d.get("niveau") in ("prudent", "confiance", "autonome") else "prudent",
            origine=d.get("origine", "") if isinstance(d.get("origine", ""), str) else "",
            sorties_assumees=d.get("sorties_assumees", "") if isinstance(d.get("sorties_assumees", ""), str) else "",
        )


class Reveils:  # noqa: D101 — l'état de T2b, décrit ci-dessous
    """T2b — l'état des comptes rendus qui doivent revenir à leur agent.

    Six choses, et une seule serrure :

    - `file` : par conversation, les comptes rendus en attente de réveil, **dans
      l'ordre où les sous-agents ont fini**. Une file par conversation plutôt
      qu'un fil par carte : deux sous-agents qui finissent rapprochés doivent se
      réveiller l'un après l'autre, jamais ensemble (un seul tour à la fois).
    - `actifs` : les conversations qui ont déjà un fil de réveil en train de
      vider leur file. Sans cet ensemble, deux cartes simultanées lanceraient
      deux fils qui se disputeraient la même file.
    - `arrets` : l'horloge du dernier « Arrêter » de chaque conversation. Un
      arrêt plus récent que la pose d'une carte l'emporte : un arrêt qui relance
      tout seul un tour n'est plus un arrêt.
    - `cartes` : par conversation, les cartes déjà réveillées — une même carte
      republiée ne réveille pas deux fois.
    - `decidees` : par conversation, les cartes que **la personne** a tranchées
      (validées, refusées, arrêtées). Leur compte rendu est la suite d'un clic :
      il ne compte pas dans le plafond (relecture #131, point 2).
    - `compteur` : par conversation, les réveils consécutifs de cartes que
      **personne** n'a tranchées — expirées, interrompues, en erreur. C'est la
      boucle à craindre : elle n'a pas besoin d'un clic pour tourner. Un message
      de la personne le remet aussi à zéro.

    En mémoire seulement : un redémarrage perd les réveils en attente, comme il
    perd les cartes (la carte dit « interrompu », l'agent ne reçoit rien).
    """

    def __init__(self) -> None:
        self.verrou = threading.Lock()
        self.file: dict[str, list] = {}
        self.actifs: set[str] = set()
        self.arrets: dict[str, float] = {}
        self.cartes: dict[str, set[str]] = {}
        self.decidees: dict[str, set[str]] = {}
        self.consecutifs: dict[str, int] = {}


class ElevationRefusee(Exception):
    """Une session d'origine `voix` ne s'élève pas (T4-4).

    Le canal tranche avant le mot écrit : Dangereux ne lui est jamais accordé,
    même confirmé. Le refus vit dans le domaine — `regler_niveau` le lève —
    pour que la règle tienne sans passer par la route, qui le traduit en 409.
    """


class TourNonRelayable(Exception):
    """Le tour qu'un relais vise n'est plus le dernier tour en erreur (R1) :
    la conversation a avancé depuis l'écran qui l'a demandé — un vieil écran
    d'un autre appareil rejouerait une demande déjà traitée."""

    def __init__(self):
        super().__init__("Ce tour n'est plus le dernier tour en erreur de la conversation : elle a "
                         "avancé depuis. Rechargez-la avant de relayer.")


class FilOccupe(Exception):
    """« Repartir à zéro » est refusé : un tour tourne encore sur cette session.

    Pourquoi refuser plutôt que vider quand même : vider le fil pendant qu'un agent
    écrit perdrait sa réponse sans un mot. Le fil d'exécution garde l'objet du tour,
    le terminerait sur un document où il n'est plus, et son texte ne se relirait
    nulle part — l'écran se serait vidé, puis la réponse serait arrivée dans le vide.
    Le refus est donc bruyant, et il dit combien de tours attendre.
    """

    def __init__(self, en_cours: int, geste: str = "vider"):
        self.en_cours = en_cours
        tours = f"{en_cours} tour{'s' if en_cours > 1 else ''} encore en cours sur cette session"
        if geste == "supprimer":
            # Même règle pour la suppression (phase 18, US-41) : supprimer sous
            # une réponse en train de s'écrire la perdrait de la même façon.
            message = (f"{tours} : la conversation ne se supprime pas pendant qu'un agent "
                       "écrit sa réponse. Attendez qu'il ait terminé, puis supprimez-la.")
        elif geste == "changer de version":
            # US-78 (phase 27) : changer de version sous une réponse en cours
            # mêlerait deux modèles dans un même tour.
            message = (f"{tours} : la version ne change pas pendant qu'un agent écrit sa réponse. "
                       "Attendez qu'il ait terminé, puis changez-la.")
        elif geste == "changer de modèle":
            # Cadrage des versions d'agent (2026-12-09) : même raison.
            message = (f"{tours} : le modèle ne change pas pendant qu'un agent écrit sa réponse. "
                       "Attendez qu'il ait terminé, puis changez-le.")
        else:
            message = (f"{tours} : le fil ne se vide pas pendant qu'un agent écrit sa réponse. "
                       "Attendez qu'il ait terminé, puis repartez à zéro.")
        super().__init__(message)


class CarnetDejaPris(Exception):
    """Une conversation existe déjà sur ce carnet (US-104, M3).

    Une conversation par carnet : la création n'a pas lieu, et la route rend
    `session` — l'existante — au lieu de refuser (« rediriger, jamais
    refuser », cadrage du 2026-12-18)."""

    def __init__(self, session: "Session"):
        self.session = session
        super().__init__(f"le carnet {session.chantier} a déjà sa conversation")


#: Au-delà, un nom ne tient plus dans le choix des conversations d'un téléphone.
NOM_MAX = 120


class MagasinDeSessions:
    """Garde les sessions en mémoire (accès concurrent depuis plusieurs
    appareils, US-2/US-11) et les persiste sur disque après chaque tour.
    """

    def __init__(self, dossier_donnees: str):
        self.dossier_donnees = dossier_donnees
        os.makedirs(dossier_donnees, exist_ok=True)
        self._sessions: dict[str, Session] = {}
        self._abonnes: dict[str, list[queue.Queue]] = {}
        #: Les tours qui attendent une décision humaine, rangés par identifiant
        #: de demande. Une demande y vit le temps de l'attente seule : elle est
        #: retirée dès que la décision arrive, ou dès que le délai expire.
        self._attentes: dict[str, dict] = {}
        #: Combien de tours **tournent maintenant**, par session — et non ceux qu'un
        #: document prétend inachevés. Ce compte vit en mémoire seule : un tour resté
        #: `termine: false` après un redémarrage n'a plus personne derrière lui, et le
        #: compter bloquerait « repartir à zéro » exactement quand cette remise à zéro
        #: est la seule issue (session coincée). Incrémenté dans `demarrer_tour`,
        #: décrémenté dans `terminer_tour` — que tous les chemins d'exécution
        #: traversent, erreurs et fournisseur mal configuré compris.
        self._tours_en_vol: dict[str, set[str]] = {}
        #: T4 (D9 bis) : les sous-agents en marche, identité du relais
        #: (`session/sa-<version>-<jeton>`) → niveau et nom affiché. Inscrits
        #: au lancement, retirés à la fin — erreur et arrêt compris. Ce que le
        #: processus sait, jamais persisté : une identité inconnue est refusée.
        self._sous_agents_reseau: dict[str, dict] = {}
        self._verrou = threading.Lock()
        #: US-104 (M3) : la lecture « ce carnet a-t-il déjà sa conversation ? »
        #: et l'inscription de la neuve se font sous ce verrou — sans lui, deux
        #: demandes simultanées liraient toutes deux « aucune » et créeraient
        #: deux conversations. Distinct de `_verrou`, que `lister` reprend.
        self._verrou_creation = threading.Lock()
        #: L'ordre des écritures, par session : le dernier numéro pris, et celui
        #: du document en place (voir `_sauvegarder`).
        self._numeros: dict[str, int] = {}
        self._ecrits: dict[str, int] = {}

    def inscrire_sous_agent_reseau(self, qui: str, niveau: str, nom: str) -> None:
        """T4 : déclare le niveau et le nom d'un sous-agent qui part."""
        with self._verrou:
            self._sous_agents_reseau[qui] = {"niveau": niveau, "nom": nom}

    def retirer_sous_agent_reseau(self, qui: str) -> None:
        """T4 : le sous-agent a fini (ou n'est pas parti) — l'arbitre l'oublie."""
        with self._verrou:
            self._sous_agents_reseau.pop(qui, None)

    def sous_agent_reseau(self, qui: str) -> dict | None:
        """T4 : ce que l'arbitre lit — `None` pour une identité inconnue."""
        with self._verrou:
            inscrit = self._sous_agents_reseau.get(qui)
            return dict(inscrit) if inscrit else None

    def tour_en_cours(self, id_session: str) -> bool:
        """Un tour tourne-t-il **maintenant** dans cette session (phase 23) ? Ce
        que le processus sait, pas un `termine: false` relu dans un document."""
        with self._verrou:
            return bool(self._tours_en_vol.get(id_session))

    def _chemin(self, id_session: str) -> str:
        return os.path.join(self.dossier_donnees, f"{id_session}.json")

    def creer(
        self,
        agent: str,
        fournisseur: str,
        modele: str,
        chantier: str = "",
        equipe: dict | None = None,
        version: str = "",
        modele_outil: str = "",
        version_id: str = "",
        projet: str = "",
        niveau: str = "prudent",
    ) -> Session:
        """`projet` (US-77, phase 27) : le nom du projet du chantier — il devient
        le nom par défaut de la conversation, à la place de « agent — date ».

        `chantier` et `equipe` sont facultatifs : une session ouverte à la main
        n'en a pas. Quand ils sont là, ils sont **ce que l'écran affiche** — le
        chantier servi et la composition rangée — jamais l'endroit où l'agent
        travaille, qui reste la racine du coffre.

        Un `chantier` qui a déjà sa conversation lève `CarnetDejaPris`, qui la
        porte : une conversation par carnet (US-104, M3).
        """
        with self._verrou_creation:
            return self._creer(agent, fournisseur, modele, chantier, equipe, version,
                               modele_outil, version_id, projet, niveau)

    def _creer(self, agent, fournisseur, modele, chantier, equipe, version,
               modele_outil, version_id, projet, niveau) -> Session:
        # Les conversations du disque d'abord : juste après un redémarrage, la
        # mémoire est vide, et le nom par défaut doit être distinct de **tous**
        # les noms pris, pas seulement de ceux déjà relus (constat n°4). La même
        # lecture dit si le carnet a déjà sa conversation (M3).
        toutes = self.lister()
        if chantier:
            prises = [s for s in toutes if s.chantier == chantier]
            if prises:
                raise CarnetDejaPris(max(prises, key=lambda s: s.cree))
        maintenant = time.time()
        session = Session(
            id=uuid.uuid4().hex,
            agent=agent,
            fournisseur=fournisseur,
            modele=modele,
            chantier=chantier,
            projet=projet.strip(),
            equipe=equipe,
            cree=maintenant,
            version=version,
            modele_outil=modele_outil,
            version_id=version_id,
            niveau=niveau,
        )
        with self._verrou:
            session.nom = self._nom_par_defaut(agent, maintenant, projet)
            self._sessions[session.id] = session
        self._sauvegarder(session)
        return session

    def obtenir(self, id_session: str) -> Session | None:
        with self._verrou:
            if id_session in self._sessions:
                return self._sessions[id_session]
        # pas encore en mémoire : tenter de la relire (survit à un redémarrage)
        chemin = self._chemin(id_session)
        if not os.path.isfile(chemin):
            return None
        with open(chemin, "r", encoding="utf-8") as f:
            session = Session.depuis_dict(json.load(f))
        with self._verrou:
            # Deux lectures simultanées rendent le **même** objet : sinon les
            # tours ajoutés au premier se perdraient à l'écriture du second.
            return self._sessions.setdefault(session.id, session)

    def lister(self) -> list[Session]:
        """Toutes les conversations du dossier de données, de la plus ancienne à
        la plus récente.

        Lues **sur le disque** autant qu'en mémoire : avant la phase 18, seule la
        mémoire comptait, et la liste revenait vide après chaque redémarrage du
        serveur — les conversations existaient encore, mais plus rien ne les
        montrait. Un document illisible est sauté, pas fatal : une conversation
        abîmée ne doit pas cacher toutes les autres.
        """
        for nom in sorted(os.listdir(self.dossier_donnees)):
            # Seuls les documents nommés par un identifiant de session (32
            # chiffres hexadécimaux) en sont : le dossier porte aussi l'état
            # d'autres réglages (`mcp.json`…), qu'il ne faut jamais adopter
            # comme conversation (relecture de la PR #55, constat n°3).
            id_session = nom[: -len(".json")] if nom.endswith(".json") else ""
            if len(id_session) != 32 or any(c not in "0123456789abcdef" for c in id_session):
                continue
            with self._verrou:
                connue = id_session in self._sessions
            if not connue:
                try:
                    self.obtenir(id_session)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        a_nommer = []
        with self._verrou:
            for session in self._sessions.values():
                if not session.nom:
                    if not session.cree:
                        try:
                            session.cree = os.path.getmtime(self._chemin(session.id))
                        except OSError:
                            session.cree = time.time()
                    session.nom = self._nom_par_defaut(session.agent, session.cree)
                    a_nommer.append(session)
            sessions = sorted(self._sessions.values(), key=lambda s: s.cree)
        # Le nom donné à un document d'avant la tranche est écrit tout de suite :
        # sinon il pourrait changer d'un redémarrage à l'autre.
        for session in a_nommer:
            self._sauvegarder(session)
        return sessions

    def _nom_par_defaut(self, agent: str, instant: float, projet: str = "") -> str:
        """Le nom du projet s'il y en a un (US-77), sinon « agent — jj/mm hh:mm » ;
        suivi de « (2) », « (3) »… si ce nom est déjà porté. À appeler sous le
        verrou : la liste des noms pris doit être celle du moment où l'on choisit."""
        base = projet.strip() or f"{agent} — {time.strftime('%d/%m %H:%M', time.localtime(instant))}"
        pris = {s.nom for s in self._sessions.values()}
        nom, rang = base, 2
        while nom in pris:
            nom, rang = f"{base} ({rang})", rang + 1
        return nom

    def renommer(self, session: Session, nom: str) -> str:
        """Donne un nom libre à la conversation (US-40) et le rend nettoyé.

        N'agit que sur l'état de l'interface : aucune note du coffre n'est
        renommée (critère 16). Un nom vide ou trop long est refusé
        (`ValueError`), avec sa raison.
        """
        propre = " ".join(str(nom).split())
        if not propre:
            raise ValueError("le nom est vide : écrivez au moins un caractère")
        if len(propre) > NOM_MAX:
            raise ValueError(f"le nom dépasse {NOM_MAX} caractères ({len(propre)})")
        with self._verrou:
            session.nom = propre
        self._sauvegarder(session)
        self._publier(session.id, {"type": "session_renommee", "nom": propre})
        return propre

    def elevation_refusee(self, session: Session, niveau: str) -> bool:
        """Cette session refuse-t-elle cette élévation ?

        La règle du canal `voix` tient en une ligne, mais elle se consulte :
        la route doit la lire **avant** de demander la confirmation de
        Dangereux, sans quoi elle inviterait à écrire un mot qui n'ouvrira
        rien (T4-4, relecture du complément). `regler_niveau` s'en sert pour
        lever `ElevationRefusee` — une seule définition, deux usages.
        """
        from . import demandes, niveaux

        return (session.origine == demandes.ORIGINE_VOIX
                and niveaux.est_une_elevation(session.niveau, niveau))

    def poser_sorties_assumees(self, session: Session, confirmation, maintenant=None) -> str:
        """Pose le cran « sorties assumées » sur **cette** session et rend son
        échéance (2026-11-22, chantier du garde-fou).

        Une seule définition, deux portes (`regler_niveau` et la route du
        niveau). Le mot s'écrit exact — insensible à la casse et aux espaces —
        comme « dangereux » s'écrit. Le cran ne se pose que sur une session
        **Autonome** : au-dessous il n'a pas de sens, au-dessus c'est
        Dangereux qui décide. Une session dictée ne s'élève pas, le cran compris.
        Le retaper le **renouvelle** : nouvelle échéance, pas de prolongation
        en place. Un niveau réel posé ensuite fait tomber le cran, dans
        `regler_niveau`."""
        from . import demandes, niveaux

        if session.origine == demandes.ORIGINE_VOIX:
            raise ElevationRefusee(
                "À la voix, une session ne s'élève pas : demandez le cran « sorties assumées » à l'écran.")
        if " ".join(str(confirmation or "").split()).lower() != niveaux.CONFIRMATION_SORTIES_ASSUMEES:
            raise ValueError(
                "Le cran « sorties assumées » se confirme en écrivant « sorties assumées » : "
                "pendant deux heures, plus aucune carte ne se posera — écritures, commandes et accès "
                "à une autre machine compris — et les sorties partiront chez le fournisseur du modèle. "
                "Seuls les secrets restent refusés ou masqués.")
        expiration = niveaux.expiration_des_sorties_assumees(maintenant)
        # Le niveau se lit **sous le verrou** : un `regler_niveau("prudent")`
        # concurrent intercalé plus tôt laisserait le cran posé sur une session
        # Prudent — inerte dans `decider` (il n'y lit qu'Autonome), mais un
        # cran fantôme qu'un retour à Autonome réveillerait. La restauration
        # après échec d'écriture relit l'ancienne valeur sous le même verrou.
        with self._verrou:
            au_niveau = session.niveau == "autonome"
            ancien = session.sorties_assumees
            if au_niveau:
                session.sorties_assumees = expiration
        if not au_niveau:
            raise ValueError(
                "Le cran « sorties assumées » se pose sur une session au niveau Autonome : "
                "choisissez Autonome, puis retapez le mot.")
        try:
            self._sauvegarder(session)
        except Exception:
            with self._verrou:
                session.sorties_assumees = ancien
            raise
        self._publier(session.id, {"type": "sorties_assumees", "expiration": expiration})
        return expiration

    def regler_niveau(self, session: Session, niveau: str, *, a_la_creation: bool = False,
                      confirmation=None) -> str:
        """Règle le niveau d'autorisation de **cette** session seulement — le
        défaut d'une version ne se change que dans le menu Agents.

        Une session d'origine `voix` ne s'élève pas (`ElevationRefusee`) : le
        domaine le refuse lui-même, la route n'a qu'à traduire en 409. Le canal
        tranche avant le mot écrit — Dangereux compris.

        `a_la_creation=True` n'est pas une élévation demandée : c'est le niveau
        de naissance que le canal a déjà plafonné (`demandes.plafonner`), posé
        par la route des demandes avant que la session n'existe pour personne.
        Le drapeau ne croit pas l'appelant : un niveau au-dessus du plafond du
        canal est refusé comme une élévation — c'est ce qui empêcherait
        Dangereux d'entrer par la porte de derrière.

        Le cran « sorties assumées » s'entre **ici** aussi (`niveau == son nom`,
        `confirmation == son mot`) : c'est une élévation au-dessus d'Autonome,
        plafonnée comme les autres à la naissance. À la création, il exige
        déjà Autonome — une session qui naît plus bas le refuse (échec
        fermé), il se posera après un premier regler_niveau("autonome").
        Poser un niveau réel fait
        tomber le cran : le tableau qui décide change, l'horloge ne doit pas
        garder un cran au-dessus d'un niveau qui n'est plus le sien ni
        rabattre un niveau posé après lui."""
        from . import demandes, niveaux

        if niveau == niveaux.NOM_SORTIES_ASSUMEES:
            if a_la_creation and demandes.plafonner("autonome", session.origine) != "autonome":
                raise ElevationRefusee(
                    "Ce cran dépasse le plafond du canal : une demande ne naît pas au-dessus.")
            return self.poser_sorties_assumees(session, confirmation)
        if niveau not in niveaux.NIVEAUX:
            raise ValueError(f"niveau inconnu : choisissez parmi {', '.join(niveaux.NIVEAUX)}")
        if a_la_creation:
            if niveau != demandes.plafonner(niveau, session.origine):
                raise ElevationRefusee(
                    "Ce niveau dépasse le plafond du canal : une demande ne naît pas au-dessus.")
        elif self.elevation_refusee(session, niveau):
            raise ElevationRefusee(
                "À la voix, une session ne s'élève pas : demandez le niveau à l'écran.")
        with self._verrou:
            ancien = session.niveau
            ancien_cran = session.sorties_assumees
            session.niveau = niveau
            session.sorties_assumees = ""
        try:
            self._sauvegarder(session)
        except Exception:
            # Un niveau qui ne s'écrit pas ne s'applique pas : l'écran ne doit
            # pas montrer une erreur et un niveau changé.
            with self._verrou:
                session.niveau = ancien
                session.sorties_assumees = ancien_cran
            raise
        self._publier(session.id, {"type": "niveau_regle", "niveau": niveau})
        return niveau

    def fixer_origine(self, session: Session, origine: str) -> None:
        """Retient d'où vient la conversation (T4-2), avant son premier tour."""
        with self._verrou:
            session.origine = origine
        self._sauvegarder(session)

    def fixer_modele(self, session: Session, modele: str) -> None:
        """Retient le modèle choisi au premier tour d'une session ouverte sans
        modèle (phase 18) : le premier que le serveur annonçait alors."""
        with self._verrou:
            session.modele = modele
        self._sauvegarder(session)

    def changer_version(self, session: Session, version: dict, fournisseur: str, modele: str,
                        modele_outil: str, reprise: str = "vierge") -> None:
        """Passe la conversation sur une autre version (US-78) pour les tours
        suivants ; le fil reste. Refuse tant qu'un tour tourne (`FilOccupe`).
        Que la version soit du même agent et du même outil, c'est à
        l'appelant de l'avoir vérifié. Le moteur redevient celui de la
        version : un modèle choisi à la volée est abandonné."""
        def poser():
            session.version, session.version_id = version["nom"], version["id"]
        self._changer_moteur(session, fournisseur, modele, modele_outil, reprise, "changer de version", poser)
        self._publier(session.id, {"type": "version_changee", "version": version["nom"]})

    def changer_modele(self, session: Session, fournisseur: str, modele: str,
                       modele_outil: str, reprise: str = "vierge") -> None:
        """Change le seul moteur de la conversation (cadrage des versions
        d'agent, 2026-12-09) : la version reste, avec sa configuration. Même
        reprise et même refus qu'un changement de version. Les gardes (équipe,
        outil disponible, MCP réservé sans shell) sont à l'appelant. Qu'il
        diffère de celui de la version ne se range pas : il se calcule à la
        lecture (`versions.moteur_libre`), contre la version telle qu'elle est."""
        self._changer_moteur(session, fournisseur, modele, modele_outil, reprise, "changer de modèle", lambda: None)
        # Les trois champs, nommés : pour un pont, `modele` est l'agent lancé
        # et `modele_outil` le modèle (relecture M1, n° 5).
        self._publier(session.id, {"type": "modele_change", "fournisseur": fournisseur,
                                   "modele": modele, "modele_outil": modele_outil})

    def _changer_moteur(self, session: Session, fournisseur: str, modele: str, modele_outil: str,
                        reprise: str, geste: str, poser) -> None:
        with self._verrou:
            en_vol = len(self._tours_en_vol.get(session.id, ()))
            if en_vol:
                raise FilOccupe(en_vol, geste=geste)
            session.fournisseur, session.modele, session.modele_outil = fournisseur, modele, modele_outil
            poser()
            if reprise == "continuer":
                session.reprise_en_attente = fournisseur == "acp"
            else:
                session.debut_contexte = len(session.tours)
                session.reprise_en_attente = False
                # Un contexte vierge demandé l'emporte sur un relais en attente.
                session.relais_en_attente = session.relais_avis = ""
        self._sauvegarder(session)

    def relayer(self, session: Session, version: dict, fournisseur: str, modele: str,
                modele_outil: str, tour_vise: str, depuis: int, reprise: str, avis: str) -> None:
        """Relaie la conversation après un tour en erreur (R1, US-95) : vers
        `version`, la même ou une autre, dans une session d'agent neuve. Le fil
        reste ; le contexte repart de son bout, et `reprise` — écrite au clic,
        transcription prise depuis `depuis` — part avec le tour suivant. Un
        relais en attente est remplacé : le tour relayé a pu échouer à son tour.
        Refuse pendant un tour (`FilOccupe`) et quand `tour_vise` n'est plus le
        dernier tour, en erreur (`TourNonRelayable`)."""
        with self._verrou:
            en_vol = len(self._tours_en_vol.get(session.id, ()))
            if en_vol:
                raise FilOccupe(en_vol, geste="relayer")
            dernier = session.tours[-1] if session.tours else None
            if dernier is None or dernier.id != tour_vise or not dernier.erreur:
                raise TourNonRelayable()
            session.fournisseur, session.modele, session.modele_outil = fournisseur, modele, modele_outil
            session.version, session.version_id = version["nom"], version["id"]
            session.debut_contexte = len(session.tours)
            session.reprise_en_attente = False
            session.relais_en_attente, session.relais_avis = reprise, avis
            session.relais_depuis = depuis
        self._sauvegarder(session)
        self._publier(session.id, {"type": "version_changee", "version": version["nom"]})

    def supprimer(self, id_session: str) -> bool:
        """Retire la conversation du dossier de données de l'interface (US-41)
        et rend `False` si elle n'existe pas.

        **Rien d'autre** n'est touché : ni le coffre (critère 16), ni les autres
        conversations. Refuse tant qu'un tour tourne (`FilOccupe`), pour la même
        raison que « repartir à zéro ». Ni archive ni corbeille : la confirmation
        est demandée par l'écran, avant.
        """
        if self.obtenir(id_session) is None:
            return False
        with self._verrou:
            en_vol = len(self._tours_en_vol.get(id_session, ()))
            if en_vol:
                raise FilOccupe(en_vol, geste="supprimer")
            self._sessions.pop(id_session, None)
            self._numeros.pop(id_session, None)
            self._ecrits.pop(id_session, None)
            try:
                os.remove(self._chemin(id_session))
            except FileNotFoundError:
                pass
        # Tranche 2 de la carte réseau : les sockets de cette conversation se
        # ferment avec elle (posé par le serveur ; absent dans les tests).
        fermeture = getattr(self, "fermeture_reseau", None)
        if fermeture is not None:
            try:
                fermeture(id_session)
            except Exception:
                pass
        self._publier(id_session, {"type": "session_supprimee"})
        return True

    def _sauvegarder(self, session: Session) -> None:
        chemin = self._chemin(session.id)
        # Un temporaire **à nom unique par écriture**, et non `chemin + ".tmp"`.
        # Deux fils — ou deux processus — qui enregistrent la même session se
        # disputaient ce même fichier : le premier `os.replace` l'emportait, le
        # second le cherchait en vain (`FileNotFoundError`), et rien n'empêchait
        # leurs deux écritures de s'entrelacer dans le même temporaire avant
        # cela. `mkstemp` donne à chaque écriture un nom que personne d'autre ne
        # vise — ce qu'un verrou tenu pendant l'écriture ne ferait pas pour deux
        # processus.
        #
        # Le temporaire naît dans le **dossier de destination** : `os.replace`
        # n'est atomique qu'à l'intérieur d'un même système de fichiers.
        #
        # Le numéro se prend **avant** de lire la session : un numéro plus grand
        # a donc tout vu de ce qui précédait un plus petit. À la publication, une
        # écriture doublée par une plus récente s'efface au lieu de l'écraser —
        # sinon le disque gardait l'état d'avant, et le tour se perdait au
        # redémarrage (reproduit le 2026-12-22).
        with self._verrou:
            if session.id not in self._sessions:
                return
            numero = self._numeros[session.id] = self._numeros.get(session.id, 0) + 1
        descripteur, temporaire = tempfile.mkstemp(
            dir=self.dossier_donnees, prefix=f"{session.id}.", suffix=".tmp"
        )
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump(session.vers_dict(), f, ensure_ascii=False, indent=2)
            # Sous le verrou, et seulement si la session est encore au magasin :
            # une conversation supprimée pendant qu'un tour finissait, ou pendant
            # un renommage, ne doit pas être **recréée** par l'écriture qui
            # suit (relecture de la PR #55, constat n°1). `supprimer` retire la
            # session et son fichier sous ce même verrou.
            with self._verrou:
                if session.id not in self._sessions or numero < self._ecrits.get(session.id, 0):
                    os.remove(temporaire)
                    return
                os.replace(temporaire, chemin)  # atomique : jamais de fichier à moitié écrit
                self._ecrits[session.id] = numero
        except BaseException:
            # Un temporaire ne doit pas survivre à une écriture avortée : ce
            # serait un fichier de plus, invisible, dans le dossier des sessions.
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise

    def tours_en_vol_ids(self, id_session: str) -> set[str]:
        """Les identifiants des tours qui tournent maintenant dans la session —
        par identité, pas par position (une délégation ajoute un tour après
        celui du délégant, qui reste en vol)."""
        with self._verrou:
            return set(self._tours_en_vol.get(id_session, ()))

    def tours_en_vol(self, id_session: str) -> int:
        """Combien de tours tournent en ce moment sur cette conversation (T2b).

        Le réveil d'un sous-agent s'en sert pour **attendre** la fin du tour en
        cours plutôt que de l'interrompre — la règle « un seul tour à la fois »
        ne se contourne pas parce que le message vient d'un sous-agent.
        """
        with self._verrou:
            return len(self._tours_en_vol.get(id_session, ()))

    def demarrer_tour(self, session: Session, instruction: str, agent: str | None = None,
                      seul: bool = False, reveil: dict | None = None,
                      affichage: dict | None = None) -> Tour:
        """`agent` par défaut à celui de la session (un tour lancé par
        l'utilisateur) ; explicite pour un tour né d'une délégation (Phase 4)
        — c'est ce champ, jamais celui de la session, qui décide ensuite des
        zones d'écriture et du prompt de base utilisés pour CE tour.

        `reveil` (T2b) marque un tour né du compte rendu d'un sous-agent : il
        n'est pas la parole de la personne, et l'écran comme le contexte de
        l'agent doivent pouvoir le dire.
        """
        tour = Tour(instruction=instruction, agent=agent or session.agent, reveil=reveil,
                    affichage=affichage, version_id=session.version_id or "")
        with self._verrou:
            # Phase 23 : `seul` refuse, **sous le même verrou**, un tour lancé
            # pendant qu'un autre tourne — deux messages presque simultanés ne
            # passent pas tous deux une vérification faite à part.
            en_vol = len(self._tours_en_vol.get(session.id, ()))
            if seul and en_vol:
                raise FilOccupe(en_vol, geste="envoyer")
            session.tours.append(tour)
            self._tours_en_vol.setdefault(session.id, set()).add(tour.id)
            # D5 : un tour de plus peut rendre inutile l'accord d'une carte.
            self._expirer_cartes_reseau(session, time.time())
        self._publier(session.id, {"type": "tour_demarre", "tour": asdict(tour)})
        return tour

    def ajouter_raisonnement(self, session: Session, tour: Tour, morceau: str) -> None:
        with self._verrou:
            tour.raisonnement = (tour.raisonnement or "") + morceau
        self._publier(
            session.id, {"type": "raisonnement", "morceau": morceau}
        )

    def solder_reprise(self, session: Session) -> None:
        with self._verrou:
            session.reprise_en_attente = False
            session.relais_en_attente = session.relais_avis = ""
        self._sauvegarder(session)

    def noter_appel_harnais(self, session: Session, tour: Tour, donnees: dict) -> None:
        """H5 : la trace d'un appel du harnais, ou la marque du plafond ou de la boucle."""
        with self._verrou:
            if donnees.get("plafond"):
                tour.plafond_harnais = True
            elif donnees.get("boucle"):
                tour.boucle_harnais = True
            else:
                tour.appels_harnais.append({k: donnees.get(k, "") for k in ("nom", "cible", "issue")})
        self._publier(session.id, {"type": "appel_harnais"})

    def suivre_commande(self, session: Session, tour: Tour, etat: dict) -> None:
        """H4 : l'état de la commande du harnais, poussé à l'écran (qui relit)."""
        with self._verrou:
            tour.terminal = dict(etat)
        self._publier(session.id, {"type": "terminal"})

    def ajouter_avis(self, session: Session, tour: Tour, avis: str) -> None:
        with self._verrou:
            tour.avis.append(avis)
        self._publier(session.id, {"type": "avis", "avis": avis})

    def ajouter_delegation_non_conduite(self, session: Session, tour: Tour, delegation: dict) -> bool:
        """Consigne une délégation que l'interface n'a **pas** conduite (T1).

        Le harness a lancé son sous-agent lui-même : l'interface ne l'apprend
        qu'en lisant son flux, après coup. Elle n'a donc rien conduit — pas de
        carte, pas de porte, pas de place dans « un à la fois » — et elle le
        consigne pour pouvoir le dire, hors du compte.

        Le même appel revient deux fois (`tool_call`, puis `tool_call_update`) :
        c'est `toolCallId` qui fait la note, une seule par appel. Rend `True`
        quand la note est nouvelle, `False` quand l'appel était déjà consigné —
        sans quoi le fil afficherait deux fois la même phrase.
        """
        note = {
            "id": delegation.get("id"),
            "outil": delegation.get("name"),
            "titre": delegation.get("title"),
        }
        with self._verrou:
            if note["id"] is not None:
                if any(n.get("id") == note["id"] for n in tour.delegations_non_conduites):
                    return False
            elif any(n.get("id") is None and n.get("outil") == note["outil"]
                     and n.get("titre") == note["titre"]
                     for n in tour.delegations_non_conduites):
                # Aucun identifiant dans le flux : deux notes identiques sont la
                # même délégation répétée, pas deux délégations.
                return False
            tour.delegations_non_conduites.append(note)
        self._publier(session.id, {"type": "delegation_non_conduite", "delegation": dict(note)})
        return True

    def ajouter_usage(self, session: Session, tour: Tour, donnees: dict) -> None:
        """Pose le compte de tokens renvoyé par le fournisseur sur le tour
        (étape 1) : `used` côté ACP, `prompt_tokens` côté API compatible."""
        used = donnees.get("used")
        if not isinstance(used, int) or used < 0:
            return
        fenetre = donnees.get("size")
        with self._verrou:
            tour.tokens = used
            if isinstance(fenetre, int) and fenetre > 0:
                tour.fenetre = fenetre
        self._publier(session.id, {"type": "usage", "tokens": used})

    def ajouter_reponse(self, session: Session, tour: Tour, morceau: str) -> None:
        with self._verrou:
            tour.reponse += morceau
        self._publier(session.id, {"type": "reponse", "morceau": morceau})

    def finaliser_reponse(self, session: Session, tour: Tour, texte_final: str) -> None:
        """Remplace la réponse accumulée par sa version définitive — appelé une
        fois le tour terminé, jamais pendant le direct (cf. commentaire dans
        server.py).
        """
        with self._verrou:
            tour.reponse = texte_final

    def refuser_permissions(self, id_session: str) -> None:
        """Phase 29 : un arrêt refuse toute demande de permission en attente
        dans cette conversation — l'agent attend, on lui répond « non »."""
        with self._verrou:
            attentes = [a for a in self._attentes.values() if a["session"] == id_session]
            for attente in attentes:
                if not attente["choix"]:
                    attente["choix"].append(False)
        for attente in attentes:
            attente["evenement"].set()

    def terminer_tour(self, session: Session, tour: Tour, erreur: str | None = None,
                      arrete: bool = False, outil: str | None = None) -> None:
        """`outil` (R2) : la clé du fournisseur qui a tenu **ce** tour
        (`limites.cle_fournisseur`) — un tour délégué n'a pas celui de la
        session, qui ne sert que faute de mieux."""
        # Hors du verrou, et rien de ce qu'elle lève ne retient le tour « en
        # vol » : la limite est un plus, la fin du tour ne l'attend pas.
        try:
            limite = limites.lire_limite(
                erreur, outil or limites.cle_fournisseur(session.fournisseur, session.modele), time.time())
        except Exception:  # noqa: BLE001 — volontairement large, cf. ci-dessus
            limite = None
        with self._verrou:
            tour.arrete = arrete
            tour.termine = True
            tour.erreur = erreur
            tour.limite = limite
            # Ce tour ne tourne plus : c'est ce qui lève le refus de « repartir à zéro ».
            en_vol = self._tours_en_vol.get(session.id)
            if en_vol is not None:
                en_vol.discard(tour.id)
                if not en_vol:
                    self._tours_en_vol.pop(session.id, None)
        try:
            self._sauvegarder(session)
        except Exception as exc:  # noqa: BLE001 — volontairement large, cf. ci-dessous
            # L'enregistrement peut échouer sans que ce soit une panne de
            # l'agent : dossier de données plein, montage qui hoquette, chemin
            # remplacé par autre chose. Cet échec ne doit **pas** sauter la
            # publication qui suit : un abonné SSE qui n'entend jamais
            # `tour_termine` attend sans fin, et l'exception, levée ici dans un
            # fil de travail qui est un démon, tuait ce fil **en silence** —
            # exactement le symptôme que cette tranche vient de fermer. Il ne
            # rentre pas par la porte de l'écriture.
            #
            # La publication a donc lieu quand même, et l'échec **voyage dans
            # l'événement** : l'utilisateur lit ce qui n'a pas pu être gardé au
            # lieu d'un silence, et le tour reste terminé côté interface — la
            # prochaine écriture réussie remet le document d'aplomb.
            #
            # Seul `terminer_tour` est protégé de la sorte, et c'est
            # délibéré : les autres écritures (demander_permission,
            # decider_permission, proposer_delegation) sont appelées dans le
            # chemin d'une requête, où lever est la bonne réponse — il y a
            # quelqu'un pour la lire. Ici, la seule chose qui compte est que la
            # fin du tour **parvienne** à qui l'attend.
            erreur = self._echec_d_enregistrement(erreur, exc)
            with self._verrou:
                tour.erreur = erreur
        self._publier(
            session.id, {"type": "tour_termine", "erreur": erreur, "arrete": arrete}
        )

    @staticmethod
    def _echec_d_enregistrement(erreur: str | None, exc: Exception) -> str:
        """Le message d'un tour terminé quand c'est **l'écriture** qui a échoué.
        L'erreur de l'agent, quand il y en avait une, n'est pas écrasée : les
        deux sont dites, dans l'ordre où elles sont arrivées.
        """
        detail = (
            "Le document de la session n'a pas pu être enregistré après la fin "
            f"du tour ({type(exc).__name__} : {exc}). Le tour est bien terminé "
            "côté interface ; c'est l'écriture sur le disque qui a échoué."
        )
        return f"{erreur}\n{detail}" if erreur else detail

    def remettre_membres(self, session: Session, agents) -> None:
        """M2-2 : l'historique de ces membres repart d'ici (sessions vierges) ;
        persisté, pour survivre au redémarrage."""
        with self._verrou:
            for agent in agents:
                session.debut_membres[agent] = len(session.tours)
        self._sauvegarder(session)

    def signaler_boucle(self, id_session: str) -> None:
        """La boucle d'équipe a avancé après la fin d'un tour : l'écran se relit
        (le `tour_termine` est parti avant que la boucle change de phase)."""
        self._publier(id_session, {"type": "boucle"})

    def poser_origine(self, session: Session, origine: dict) -> None:
        """M2-3 : pose (ou efface, avec {}) l'origine de la boucle, persistée."""
        with self._verrou:
            session.boucle_origine = dict(origine)
        self._sauvegarder(session)

    def oublier_reperes(self, session: Session) -> None:
        """M2-2 : une nouvelle boucle repart sans les repères d'une ancienne."""
        with self._verrou:
            session.debut_membres = {}
        self._sauvegarder(session)

    def reinitialiser(self, session: Session) -> int:
        """Vide le fil et rend le nombre de tours retirés (US-27, phase 12).

        **Ce n'est pas une fermeture** : la session, son agent, son chantier et ses
        droits ne sont pas touchés — seul le fil s'efface, et avec lui tout ce que le
        contexte portait. L'identifiant reste le même, donc l'écran, le téléphone et le
        tour suivant retrouvent exactement la même session, sans rien redéclarer.

        Le document est réécrit **avant** de rendre la main : sans cela, un redémarrage
        juste après ramènerait les tours qu'on vient de retirer, et la personne
        verrait revenir le fil qu'elle a vidé.

        Refuse tant qu'un tour tourne (`FilOccupe`). Le refus porte sur ce que le
        processus sait vraiment — un tour vivant **maintenant** — et non sur un
        `termine: false` relu dans un document, qui n'a plus personne derrière lui
        après un redémarrage : le compter condamnerait la remise à zéro précisément
        dans le cas où plus rien ne peut terminer ce tour.

        Ce qui n'est **pas** fait ici, volontairement : ni archive, ni corbeille. Le
        cadrage est explicite — « rien n'en est conservé à l'écran » ; c'est le carnet
        du chantier, pas ce fil, qui garde ce qui compte.
        """
        with self._verrou:
            en_vol = len(self._tours_en_vol.get(session.id, ()))
            if en_vol:
                raise FilOccupe(en_vol)
            retires = len(session.tours)
            session.tours.clear()
            # Relecture PR #101, BLOQUANT : le fil vidé, le contexte repart de son
            # début — un `debut_contexte` resté plus loin couperait tout l'historique.
            session.debut_contexte = 0
            session.debut_membres = {}
            session.reprise_en_attente = False
            session.relais_en_attente = session.relais_avis = ""
        self._sauvegarder(session)
        # Publié : un second appareil garderait sinon un fil qui n'existe plus.
        self._publier(session.id, {"type": "fil_reinitialise", "tours_retires": retires})
        return retires

    def demander_permission(
        self,
        session: Session,
        tour: Tour,
        demande: dict,
        statut: str,
        delai: float = DELAI_PERMISSION,
    ) -> bool | None:
        """Publie une demande de permission et **attend** la décision humaine.

        `statut` est déjà tranché par l'appelant (permissions.py) avant d'arriver
        ici : "en_attente" (tous les chemins sont dans les zones de CET agent) ou
        "hors_zone" (refusée d'office — la question n'est même pas posée).

        Rend `True` à l'accord, `False` au refus, `None` si personne n'a tranché
        dans le délai. `None` **n'est pas** un accord : c'est un refus qui repart
        vers l'agent, parce qu'une écriture que personne n'a autorisée n'est pas
        une écriture autorisée.

        Cette méthode **bloque** volontairement — elle est appelée depuis le fil
        du tour, celui qui parle à l'agent, et l'agent attend vraiment. La
        décision, elle, arrive par une requête HTTP, donc d'un **autre** fil
        (`decider_permission`) : c'est pourquoi le verrou n'est jamais tenu
        pendant l'attente. Le tenir bloquerait la requête qui doit le prendre,
        et personne ne pourrait plus jamais trancher.
        """
        identifiant = demande.get("id") or uuid.uuid4().hex
        permission = {**demande, "id": identifiant, "statut": statut}
        if statut == "acceptee_auto":
            # Accordée d'office par le niveau de la session : personne n'attend,
            # mais la demande reste écrite au fil.
            self._poser_permission(session, tour, permission)
            return True
        if statut != "en_attente":
            self._poser_permission(session, tour, permission)
            return False
        decidee = threading.Event()
        choix: list[bool] = []
        with self._verrou:
            tour.permission = permission
            self._attentes[identifiant] = {
                "session": session.id,
                "evenement": decidee,
                "choix": choix,
            }
        self._sauvegarder(session)
        self._publier(
            session.id, {"type": "permission_demandee", "permission": permission}
        )
        tranchee = decidee.wait(delai)
        with self._verrou:
            self._attentes.pop(identifiant, None)
        if not tranchee:
            # Personne n'a tranché : on refuse, et on le **dit sur la demande**
            # plutôt que de laisser un "en_attente" que plus rien ne résoudra.
            self._poser_permission(
                session, tour, {**permission, "statut": "expiree"}
            )
            return None
        self._poser_permission(
            session,
            tour,
            {**permission, "statut": "acceptee" if choix[0] else "refusee"},
        )
        return choix[0]

    def _poser_permission(self, session: Session, tour: Tour, permission: dict) -> None:
        """Consigne la demande et son sort, et l'annonce aux écrans."""
        with self._verrou:
            tour.permission = permission
        self._sauvegarder(session)
        self._publier(
            session.id, {"type": "permission_decidee", "permission": permission}
        )

    def decider_permission(
        self, session: Session, identifiant: str, accepte: bool
    ) -> None:
        """Transmet la décision de l'utilisateur au tour qui l'attend.

        La demande est retrouvée par son identifiant **et** vérifiée contre la
        session de l'appelant : une décision ne peut pas s'appliquer au tour
        d'une autre session (§2, et la leçon d'AIo de la phase 4 — c'est le tour
        qui porte l'agent, donc la zone, et jamais la session).
        """
        with self._verrou:
            attente = self._attentes.get(identifiant)
            if attente is None or attente["session"] != session.id:
                raise ValueError("aucune demande de permission en attente ici")
            attente["choix"].append(accepte)
            decidee = attente["evenement"]
        decidee.set()

    def poser_sous_agent(self, session: Session, tour: Tour, carte: dict) -> None:
        """Consigne la carte d'un sous-agent et l'annonce aux écrans."""
        with self._verrou:
            # R3 : le pupitre republie une carte finie (un réveil non remis) sans
            # savoir qu'elle a été relancée ; la marque reste, et le bouton aussi
            # reste parti.
            ancienne = tour.sous_agent if isinstance(tour.sous_agent, dict) else {}
            if ancienne.get("relancee") and ancienne.get("id") == carte.get("id"):
                carte = {**carte, "relancee": True}
            tour.sous_agent = carte
        self._sauvegarder(session)
        self._publier(session.id, {"type": "sous_agent", "sous_agent": carte})

    # Invariant sur lequel repose D4 : pendant qu'un tour vole, **un seul**
    # autre tour peut s'ajouter à la session — le délégué que
    # `_traiter_delegation` lance sans `seul=True`. Tout autre tour (personne,
    # réveil, boucle) attend la fin du tour en vol (`seul=True`, `FilOccupe`).
    # C'est ce qui permet de dire « le tour de la carte, ou au plus un tour
    # après lui » sans confondre le délégué avec le tour suivant de la personne.

    @staticmethod
    def _carte_reseau_sert(carte: dict, maintenant: float) -> bool:
        """D4, le délai : jamais plus de 30 minutes après la pose. Le « tour
        de pose ou le suivant » se règle à l'appelant, par index."""
        return maintenant - carte.get("pose", 0) <= DUREE_ACCORD_RESEAU

    def _carte_tranchable(self, session: Session, index_pose: int, carte: dict,
                          maintenant: float) -> bool:
        """Une carte se tranche tant que son accord peut servir : dans le délai,
        et son tour encore en vol ou suivi d'au plus un tour (l'invariant
        ci-dessus). Appelé sous le verrou."""
        en_vol = self._tours_en_vol.get(session.id, set())
        # Trois cas : le tour de pose vole ; le tour suivant vole (un délégué a
        # pu s'ajouter derrière lui — contre-relecture de #293) ; ou rien ne
        # vole et au plus un tour a suivi (la personne tranche entre deux tours).
        return (self._carte_reseau_sert(carte, maintenant)
                and (session.tours[index_pose].id in en_vol
                     or (index_pose + 1 < len(session.tours)
                         and session.tours[index_pose + 1].id in en_vol)
                     or len(session.tours) <= index_pose + 2))

    def carte_reseau_attend(self, session: Session, maintenant: float | None = None) -> bool:
        """Une carte réseau de la conversation attend encore la personne (M2) :
        en attente **et** tranchable. Le statut rangé ne suffit pas — une carte
        dont le délai est passé reste « en_attente » jusqu'au tour suivant."""
        maintenant = time.time() if maintenant is None else maintenant
        with self._verrou:
            return any(carte.get("statut") == "en_attente"
                       and self._carte_tranchable(session, i, carte, maintenant)
                       for i, tour in enumerate(session.tours) for carte in tour.cartes_reseau)

    def _expirer_cartes_reseau(self, session: Session, maintenant: float) -> bool:
        """Marque « expirée » chaque carte dont l'accord ne peut plus servir —
        en attente comme autorisée — pour que l'écran ne propose plus ses
        boutons ni ne dise « autorisée une fois » à tort (D5). La décision prise
        reste lisible dans `decision`. Appelé sous le verrou ; dit si quelque
        chose a changé."""
        change = False
        for i, tour in enumerate(session.tours):
            for carte in tour.cartes_reseau:
                if carte.get("statut") in ("en_attente", "autorisee") \
                        and not self._carte_tranchable(session, i, carte, maintenant):
                    if carte["statut"] == "autorisee":
                        carte["decision"] = "autorisee"
                    carte["statut"] = "expiree"
                    change = True
        return change

    def carte_reseau(self, session: Session, agent: str, pont: str, destination: str,
                     outil: str, maintenant: float | None = None) -> tuple[str, dict | None]:
        """Le jugement d'une destination hors liste, pour un tour de cet agent
        (D3, D4, D5) — sous le verrou : quarante connexions simultanées ne
        posent qu'une carte. Rend `(etat, carte)` :

        - `sans_tour` : aucun tour de cet agent ne tourne (carte None) ;
        - `autorisee` / `refusee` : la personne a déjà tranché, et l'accord sert ;
        - `deja_posee` : une carte attend déjà pour (pont, destination) ;
        - `posee` : une carte neuve vient d'être posée sur le tour de l'agent.

        `agent` est la partie agent de l'identité du relais, déjà normalisée :
        on compare à l'identité normalisée de chaque tour.

        T4 (D9 bis) : pour un sous-agent (`sa-…`), la carte va sur le tour en vol
        de l'agent **principal** (`session.agent`) — jamais sur celui d'un
        délégué ; elle porte le nom du sous-agent. Partout, la carte garde son
        `identite`, et un accord ne sert qu'à la même (pont, destination,
        identité) : celui du parent ne sert pas au sous-agent, ni l'inverse."""
        from . import arbitre_reseau  # import local : arbitre_reseau importe niveaux
        maintenant = time.time() if maintenant is None else maintenant
        with self._verrou:
            en_vol = self._tours_en_vol.get(session.id, set())
            inscrit = None
            if agent.startswith("sa-"):
                inscrit = self._sous_agents_reseau.get(f"{session.id}/{agent}")
                if inscrit is None:
                    return "sans_tour", None
                tour = next((t for t in reversed(session.tours) if t.id in en_vol
                             and (t.agent or session.agent) == session.agent), None)
            else:
                tour = next((t for t in reversed(session.tours) if t.id in en_vol
                             and self._identite_du_tour(session, t) == agent), None)
            if tour is None:
                return "sans_tour", None
            index = session.tours.index(tour)
            # Le tour de l'agent et celui qui le précède : c'est l'index du tour
            # **courant** qui borne l'accord à « ce tour et le suivant » — jamais
            # la longueur de la session, qu'un délégué allonge (relecture de #293).
            for i in range(index, max(index - 2, -1), -1):
                for carte in reversed(session.tours[i].cartes_reseau):
                    ident = carte.get("identite") or self._identite_du_tour(session, session.tours[i])
                    if (carte.get("pont") != pont or carte.get("destination") != destination
                            or ident != agent
                            or carte.get("statut") == "expiree"
                            or not self._carte_reseau_sert(carte, maintenant)):
                        continue
                    etat = carte["statut"]
                    return ("deja_posee" if etat == "en_attente" else etat), dict(carte)
            carte = {"id": uuid.uuid4().hex[:12], "destination": destination, "pont": pont,
                     "outil": outil, "pose": maintenant, "statut": "en_attente",
                     "identite": agent}
            if inscrit is not None:
                carte["sous_agent"] = inscrit.get("nom") or agent
            tour.cartes_reseau.append(carte)
        self._sauvegarder(session)
        self._publier(session.id, {"type": "carte_reseau", "tour": tour.id, "carte": dict(carte)})
        return "posee", dict(carte)

    @staticmethod
    def _identite_du_tour(session: Session, tour: Tour) -> str:
        """La partie agent de l'identité du relais pour ce tour."""
        from . import arbitre_reseau
        return arbitre_reseau.identite(session.id, tour.agent or session.agent).partition("/")[2]

    def decider_carte_reseau(self, session: Session, id_tour: str, id_carte: str,
                             autoriser: bool, maintenant: float | None = None) -> tuple[str, dict | None]:
        """La personne tranche une carte réseau. Rend `(code, carte)` : `ok`,
        `introuvable`, `deja_tranchee`, ou `expiree` (son accord ne pourrait
        plus servir — elle se marque alors expirée, comme une carte d'écriture
        sans réponse)."""
        maintenant = time.time() if maintenant is None else maintenant
        with self._verrou:
            index, carte = next(((i, c) for i, t in enumerate(session.tours) if t.id == id_tour
                                 for c in t.cartes_reseau if c.get("id") == id_carte), (-1, None))
            if carte is None:
                return "introuvable", None
            if carte.get("statut") == "expiree":
                return "expiree", dict(carte)
            if carte.get("statut") != "en_attente":
                return "deja_tranchee", dict(carte)
            if not self._carte_tranchable(session, index, carte, maintenant):
                carte["statut"] = "expiree"
                code = "expiree"
            else:
                carte["statut"] = "autorisee" if autoriser else "refusee"
                code = "ok"
            rendu = dict(carte)
        self._sauvegarder(session)
        self._publier(session.id, {"type": "carte_reseau", "tour": id_tour, "carte": rendu})
        return code, rendu

    def rattacher(self, session: Session, tour: Tour, decision: dict) -> bool:
        """M4 : pose ce que la fin du tour a décidé. Un rattachement ne prend
        que si la conversation est encore sans carnet et que le carnet n'a pas
        de conversation — vérifié sous le verrou de création, celui de
        l'unicité (M3). Rend vrai si la conversation a été rattachée."""
        carnet = decision.get("carnet")
        with self._verrou_creation:
            if carnet:
                if session.chantier or any(s.chantier == carnet for s in self.lister()):
                    return False
                with self._verrou:
                    session.chantier = carnet
                    session.projet = str(decision.get("projet") or "").strip()
                    tour.rattachement = dict(decision)
            else:
                with self._verrou:
                    tour.rattachement = dict(decision)
            self._sauvegarder(session)
        self._publier(session.id, {"type": "rattachement", "rattachement": dict(decision)})
        return bool(carnet)

    def poser_courrier(self, session: Session, tour: Tour, carte: dict) -> None:
        """Pose la carte d'un message (T2 du courrier) et l'annonce aux écrans.

        La carte est le seul endroit où l'écran apprend ce que le bloc disait :
        les champs lus, le nom du fichier, l'aperçu — ou le refus et sa phrase.
        Le `bloc` brut y reste, pour que l'envoi relise au lieu de croire.
        """
        with self._verrou:
            tour.courrier = carte
        self._sauvegarder(session)
        self._publier(session.id, {"type": "courrier", "courrier": carte})

    def poser_courrier_traite(self, session: Session, tour: Tour, nom: str) -> None:
        """Retient que ce message a été traité, pour que la carte le dise (T3b).

        Sans cette trace, l'écran reproposerait « Traiter » à chaque relecture et
        la personne croirait n'avoir rien fait. Le nom entre dans
        `reveil.traites` du tour qui l'avait reçu — le seul tour où il pouvait
        l'être. La vérité reste le coffre : ici, on ne fait que ne pas mentir à
        l'écran.
        """
        with self._verrou:
            reveil = dict(tour.reveil or {})
            traites = list(reveil.get("traites") or [])
            if nom not in traites:
                traites.append(nom)
            reveil["traites"] = traites
            tour.reveil = reveil
        self._sauvegarder(session)
        self._publier(session.id, {"type": "courrier", "traite": {"nom": nom}})

    #: Statuts d'une carte de sous-agent qui ne sont plus « en cours ».
    STATUTS_SOUS_AGENT_TERMINAUX = (
        "refusee", "arrete", "expiree", "termine", "erreur", "limite", "interrompu",
    )

    def reserver_relance(self, session: Session, id_carte: str) -> Tour | None:
        """R3 : marque relancée la carte `limite` de ce nom — un seul geste sous
        le verrou, si bien que deux clics n'en relancent qu'un. `None` si la
        carte n'est pas un sous-agent à sa limite, ou l'est déjà."""
        with self._verrou:
            tour = next((t for t in session.tours
                         if isinstance(t.sous_agent, dict) and t.sous_agent.get("id") == id_carte), None)
            if tour is None or tour.sous_agent.get("statut") != "limite" or tour.sous_agent.get("relancee"):
                return None
            tour.sous_agent = {**tour.sous_agent, "relancee": True}
            carte = tour.sous_agent
        self._sauvegarder(session)
        self._publier(session.id, {"type": "sous_agent", "sous_agent": carte})
        return tour

    def liberer_relance(self, session: Session, tour: Tour) -> None:
        """R3 : la relance n'a pas pu partir — la carte retrouve son bouton."""
        with self._verrou:
            carte = {k: v for k, v in (tour.sous_agent or {}).items() if k != "relancee"}
            tour.sous_agent = carte
        self._sauvegarder(session)
        self._publier(session.id, {"type": "sous_agent", "sous_agent": carte})

    def reserver_sous_agent(self, tour: Tour) -> bool:
        """Réserve ce tour pour une proposition de sous-agent — atomiquement
        (relecture #82, R2 : deux appels `execute` simultanés, par exemple un
        `Promise.all`, lisaient tous deux « rien en cours » avant qu'aucun
        n'ait publié sa carte, et passaient tous les deux). Lire
        `tour.sous_agent` puis le poser sont désormais **un seul geste**, sous
        le même verrou que `poser_sous_agent` : le second appelant voit la
        réservation du premier, jamais un entre-deux vide."""
        with self._verrou:
            en_cours = tour.sous_agent
            if isinstance(en_cours, dict) and en_cours.get("statut") not in self.STATUTS_SOUS_AGENT_TERMINAUX:
                return False
            tour.sous_agent = {"statut": "en_file"}
            return True

    def liberer_sous_agent(self, tour: Tour) -> None:
        """Défait une réservation qui n'a jamais abouti à une carte publiée
        (relecture #82, C2) : sans ce chemin, une exception entre
        `reserver_sous_agent` et la première carte réelle laissait
        `tour.sous_agent` bloqué sur « en_file » pour toujours — plus aucune
        proposition n'était possible sur ce tour, et aucune carte à trancher
        ne permettait de s'en sortir."""
        with self._verrou:
            if isinstance(tour.sous_agent, dict) and tour.sous_agent.get("statut") == "en_file":
                tour.sous_agent = None

    def proposer_delegation(self, session: Session, tour: Tour, delegation: dict, statut: str) -> None:
        """`statut` est déjà tranché par l'appelant (server.py) avant
        d'arriver ici : "acceptee" (l'agent visé existe dans le coffre) ou
        "agent_inconnu" (refusée d'office — aucun tour n'est créé pour elle).
        """
        with self._verrou:
            tour.delegation = {**delegation, "statut": statut}
        self._sauvegarder(session)
        self._publier(session.id, {"type": "delegation_proposee", "delegation": tour.delegation})

    # --- diffusion en direct (SSE) ---------------------------------------

    def abonner(self, id_session: str) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._verrou:
            self._abonnes.setdefault(id_session, []).append(q)
        return q

    def desabonner(self, id_session: str, q: queue.Queue) -> None:
        with self._verrou:
            abonnes = self._abonnes.get(id_session, [])
            if q in abonnes:
                abonnes.remove(q)

    def _publier(self, id_session: str, evenement: dict) -> None:
        with self._verrou:
            abonnes = list(self._abonnes.get(id_session, []))
        for q in abonnes:
            q.put(evenement)
