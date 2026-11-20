"""M1b-2a — le moteur de la boucle d'équipe : que faire après le gestionnaire.

Le skill `orchestration-equipe` dit la règle : à chaque tour, le gestionnaire
rend un registre de progression ; s'il juge la demande satisfaite, la boucle
finit ; sinon un ticket part vers un membre de l'équipe déclarée. Un registre
illisible, un membre inconnu (ou le gestionnaire lui-même) valent **une**
seconde demande, puis l'arrêt avec sa cause — jamais une réponse inventée.
La limite de tours est une **valeur** du harness (défaut 10, décision de Kev).

Ce module ne connaît ni la session ni le serveur : une réponse, un schéma,
une équipe, un état donnent une décision. Le compteur de blocage est tenu ici ;
ce qu'on en fait (remise à zéro) est M2.
"""

from dataclasses import dataclass, field, replace

from . import registre

#: Tours de membres permis par boucle, faute d'autre valeur en configuration.
LIMITE_TOURS_DEFAUT = 10

FINIR = "finir"
TICKET = "ticket"
REDEMANDER = "redemander"
ARRETER = "arreter"


@dataclass(frozen=True)
class Etat:
    tours: int = 0  # tickets déjà partis
    compteur: int = 0  # compteur de blocage (skill, §6)
    redemande: bool = False  # la dernière réponse a déjà valu une seconde demande


@dataclass(frozen=True)
class Decision:
    action: str
    etat: Etat
    membre: str | None = None
    consigne: str | None = None
    cause: str | None = None


def decider(reponse: str, schema: dict, equipe: list[str], gestionnaire: str,
            etat: Etat, limite: int = LIMITE_TOURS_DEFAUT) -> Decision:
    try:
        lu = registre.valider(registre.extraire(reponse), schema)
    except registre.SchemaIntrouvable as exc:
        return Decision(ARRETER, etat, cause=f"schéma du registre inutilisable : {exc}")
    except registre.RegistreInvalide as exc:
        return _faute(etat, str(exc))

    # Le compteur suit tout registre valide, même suivi d'une faute de ticket :
    # un gestionnaire qui se trompe de membre ne cache pas son blocage.
    etat = replace(etat, compteur=registre.compteur(etat.compteur, lu))
    if lu["demande_satisfaite"]["answer"]:
        return Decision(FINIR, etat)
    # La limite avant le ticket : à la limite, aucune seconde demande n'est
    # payée, et la cause lue est la limite, pas une faute du modèle (skill, §7).
    if etat.tours >= limite:
        return Decision(ARRETER, etat, cause=f"limite de {limite} tours atteinte")

    membre = lu["prochain_membre"]["answer"].strip()
    consigne = lu["consigne"]["answer"].strip()
    if membre == gestionnaire:
        return _faute(etat, f"« {membre} » est le gestionnaire : il fait lui-même, il ne se désigne pas")
    if membre not in equipe:
        return _faute(etat, f"« {membre} » n'est pas un membre de l'équipe ({', '.join(equipe)})")
    if not consigne:
        return _faute(etat, "consigne vide : le membre ne saurait pas quoi faire")
    return Decision(TICKET, Etat(tours=etat.tours + 1, compteur=etat.compteur, redemande=False),
                    membre=membre, consigne=consigne)


def _faute(etat: Etat, cause: str) -> Decision:
    """Une réponse inutilisable : une seconde demande, puis l'arrêt."""
    if etat.redemande:
        return Decision(ARRETER, etat, cause=f"seconde réponse inutilisable : {cause}")
    return Decision(REDEMANDER, replace(etat, redemande=True), cause=cause)


# --------------------------------------------- M1b-2b/3 : l'état d'une boucle
# L'état de boucle vit en mémoire et ne survit pas à l'interface (garde-fou 2) :
# ce qui doit durer s'écrit au carnet, aux moments où la personne est là.

PLAN = "plan"  # le gestionnaire rédige le registre des tâches
REVUE = "revue"  # le plan attend la personne : aucun ticket avant son accord
EN_COURS = "en_cours"  # plan approuvé et écrit au carnet
FINIE = "finie"
ARRETEE = "arretee"
ABANDONNEE = "abandonnee"  # plan refusé par la personne
SUSPENDUE = "suspendue"  # M2-3 : relue au carnet après un redémarrage, attend Reprendre / Abandonner
OUVERTES = (PLAN, REVUE, EN_COURS, SUSPENDUE)
CLOSES = (FINIE, ARRETEE, ABANDONNEE)
CAUSE_REINITIALISATION = "contexte réinitialisé par la personne"


@dataclass
class Boucle:
    demande: str
    phase: str = PLAN
    tour: str = ""  # identifiant du tour attendu (gestionnaire ou membre)
    depart: float = 0.0  # time.monotonic() au départ de ce tour : un arrêt postérieur l'emporte
    plan: str = ""
    cause: str = ""
    etat: Etat = Etat()
    membres: list = field(default_factory=list)  # membres sollicités, dans l'ordre des tickets
    cloturee: bool = False  # bilan déjà rangé : la clôture ne se fait qu'une fois
    lignes: list = field(default_factory=list)  # M2-1 : lignes de tour écrites au carnet
    remises: int = 0  # M2-2 : remises à zéro déjà faites
    blocage: str = ""  # M2-2 : la cause du dernier blocage, en une phrase
    reprise: bool = False  # M2-3 : le plan en cours est celui d'une reprise
    travail: bool = False  # M3 : le tour attendu est le travail du gestionnaire, son registre suit

    def vue(self) -> dict:
        return {"phase": self.phase, "demande": self.demande, "plan": self.plan,
                "cause": self.cause, "tours": self.etat.tours, "compteur": self.etat.compteur,
                "remises": self.remises, "blocage": self.blocage, "lignes": len(self.lignes)}


class Boucles:
    """Les boucles en cours, une par conversation, sous un seul verrou."""

    def __init__(self):
        import threading
        self.verrou = threading.Lock()
        self._par_session: dict[str, Boucle] = {}

    def obtenir(self, id_session: str) -> Boucle | None:
        with self.verrou:
            return self._par_session.get(id_session)

    def ouvrir(self, id_session: str, demande: str) -> Boucle | None:
        """Ouvre une boucle, ou rend None s'il y en a déjà une d'ouverte."""
        with self.verrou:
            courante = self._par_session.get(id_session)
            if courante is not None and courante.phase in OUVERTES:
                return None
            boucle = Boucle(demande=demande)
            self._par_session[id_session] = boucle
            return boucle

    def marquer_cloturee(self, id_session: str) -> Boucle | None:
        """Rend la boucle close à clôturer, une seule fois, sous le verrou ;
        None si elle est ouverte, absente ou déjà clôturée (relecture M1b-4, 4)."""
        with self.verrou:
            boucle = self._par_session.get(id_session)
            if boucle is None or boucle.phase not in CLOSES or boucle.cloturee:
                return None
            boucle.cloturee = True
            return boucle

    def installer(self, id_session: str, boucle: Boucle) -> Boucle:
        """M2-3 : pose une boucle relue au carnet, si aucune n'est en mémoire."""
        with self.verrou:
            return self._par_session.setdefault(id_session, boucle)

    def oublier(self, id_session: str) -> None:
        with self.verrou:
            self._par_session.pop(id_session, None)


#: Le registre du processus : un état de boucle n'a pas à survivre à l'interface.
REGISTRE = Boucles()


def consigne_de_revision(demande: str, plan: str, remarques: str) -> str:
    """Ce que reçoit le gestionnaire quand la personne demande de réviser le plan."""
    return (
        f"{consigne_du_plan(demande)}\n\n"
        f"Ton plan précédent :\n{plan}\n\n"
        f"La personne demande de le réviser : {remarques}\n"
        "Rends le registre révisé, en entier."
    )


def consigne_de_progression(demande: str) -> str:
    """Ce que reçoit le gestionnaire à chaque tour de la boucle en cours."""
    return (
        f"Demande : {demande}\n\n"
        "Le plan est approuvé. Rends le registre de progression (skill "
        "orchestration-equipe) : un seul bloc ```json``` aux cinq clés "
        "demande_satisfaite, en_boucle, progres, prochain_membre, consigne, "
        "chacune {\"reason\", \"answer\"}. Ne délègue rien d'autre : le "
        "registre est le seul ticket."
    )


def consigne_de_travail(demande: str, membre: str = "") -> str:
    """M3 : le tour de travail du gestionnaire, avant son registre. Le registre
    se rend outils interdits (schéma imposé) : ce que le plan confie au
    gestionnaire se fait ici, avec ses outils (skill : « ce qui relève de lui,
    il le fait »)."""
    rendu = f"« {membre} » a rendu son compte rendu.\n\n" if membre else ""
    return (
        f"{rendu}Demande : {demande}\n\n"
        "Le plan est approuvé. Fais maintenant, avec tes outils, ce que le plan te "
        "confie à toi à ce stade ; s'il ne te confie rien, dis-le en une ligne. Pas "
        "encore de registre : il te sera demandé au tour suivant, sans outils."
    )


def consigne_de_replan(demande: str, plan: str, blocage: str) -> str:
    """Au-delà du seuil de blocage (skill §6) : refaire faits **et** plan."""
    return (
        f"{consigne_du_plan(demande)}\n\n"
        f"La boucle est bloquée : {blocage}.\n"
        f"Le plan précédent :\n{plan}\n\n"
        "Refais les faits puis le plan, en entier, en tenant compte de ce qui a bloqué. "
        "Les membres repartent d'un contexte vierge."
    )


def consigne_de_reprise(demande: str, plan: str, lignes: list) -> str:
    """M2-3 : la boucle reprend après un redémarrage — le gestionnaire relit le carnet."""
    return (
        f"{consigne_du_plan(demande)}\n\n"
        "L'interface a redémarré pendant la boucle. Ce que le carnet en garde :\n"
        f"Le dernier plan approuvé :\n{plan}\n\n"
        "Les lignes de tour :\n" + "\n".join(lignes) + "\n\n"
        "Rends le registre (faits, puis plan) pour reprendre là où la boucle s'est arrêtée."
    )


def consigne_de_redemande(demande: str, cause: str) -> str:
    """La seconde demande, unique, après une réponse inutilisable."""
    return f"Ta réponse précédente n'est pas un registre utilisable : {cause}.\n\n{consigne_de_progression(demande)}"


def texte_au_carnet(demande: str, plan: str, remarques: str, quand: str, reprise: bool = False) -> str:
    """Le bloc ajouté à la fin du carnet à l'approbation : registre et revue.
    Le registre d'une reprise (M2-3) se marque : il ne compte pas comme une remise."""
    revue = "approuvé par la personne" + (f" — {remarques}" if remarques else "")
    titre = "## Registre de la boucle d'équipe" + (" (reprise)" if reprise else "")
    # La demande tient sur une ligne : la relecture au carnet (M2-3) la sépare du plan.
    demande = " ".join(demande.split())
    return (
        f"\n{titre} — {quand}\n\n"
        f"Demande : {demande}\n\n{plan.strip()}\n\n"
        f"Revue du plan : {revue}.\n"
    )


def ecrire_au_carnet(coffre: str, carnet: str, agent: str, ajout: str, empreinte: str = "",
                     objet: str = "registre approuvé") -> str:
    """Écrit `ajout` à la fin du carnet, par le serveur (cadrage (e)).

    Témoin d'abord (§7.4) : copie datée, preview conservé ; puis l'écriture,
    puis la ligne au journal. Rend le chemin relatif écrit. Lève ValueError
    pour un carnet hors coffre ou absent, OSError si le disque refuse.
    """
    import os
    from . import ecritures
    relatif, zone = ecritures.chemin_lisible(coffre, carnet)
    if zone == "hors coffre":
        raise ValueError("le carnet est hors du coffre")
    absolu = os.path.join(os.path.realpath(coffre), relatif)
    avant = ecritures.lire(absolu)
    if avant is None:
        raise ValueError("carnet introuvable")
    # Un preview accordé ne vaut que pour le carnet qu'on a montré.
    if empreinte and ecritures.empreinte(absolu) != empreinte:
        raise ValueError("le carnet a changé depuis le preview : revoir le bilan")
    nouveau = avant + ajout
    ecritures.copie_datee(coffre, absolu)
    ecritures.ecrire_preview(coffre, absolu, agent, ecritures.diff_de(absolu, nouveau))
    # Temporaire puis `os.replace` : une coupure laisse l'ancien carnet entier,
    # jamais un carnet tronqué (relecture M1b, point 4).
    temporaire = f"{absolu}.boucle-tmp"
    try:
        with open(temporaire, "w", encoding="utf-8") as f:
            f.write(nouveau)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaire, absolu)
    finally:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
    ecritures.journaliser(coffre, f"boucle d'équipe : {objet} écrit au carnet {relatif}")
    # M2-1 : le carnet écrit se commite seul, pour rester propre pour la ligne
    # de tour suivante. Un refus se consigne ; l'écriture, elle, a eu son preview.
    from . import ligne_de_tour
    try:
        ligne_de_tour.commiter_carnet(coffre, relatif, objet, attendu=nouveau)
    except ligne_de_tour.LigneRefusee as exc:
        ecritures.journaliser(coffre, f"boucle d'équipe : {objet} écrit mais non commité ({relatif}) — {exc}")
    return relatif


def consigne_du_plan(demande: str) -> str:
    """Ce que reçoit le gestionnaire au départ (skill `orchestration-equipe`, §2)."""
    return (
        f"{demande}\n\n"
        "Tu conduis l'équipe selon le skill orchestration-equipe. Rends d'abord le "
        "registre des tâches : les faits (donnés ou vérifiés, à chercher, à déduire, "
        "suppositions) puis le plan, une ligne par étape "
        "« <n>. [<membre>] <ce qu'il fait> -> <ce qu'il rend> ». "
        "Ne délègue rien : le plan attend l'accord de la personne."
    )


# ------------------------------------------------------- M1b-4 : le bilan
# Option (e) : à la clôture, la personne est peut-être absente. Le bilan — les
# faits du serveur, jamais un récit — attend donc hors coffre, dans le dossier
# de données, et ne s'écrit au carnet qu'en sa présence, preview montré.

def texte_du_bilan(boucle: Boucle, quand: str, lignes_du_carnet: list | None = None,
                   gestionnaire: str = "") -> str:
    """Le bloc ajouté au carnet : faits du serveur seulement.

    M2-1 : quand le carnet porte des lignes de tour, le bilan les reprend (elles
    s'y replient) et compte les tours de membres sur elles, non sur la mémoire —
    une boucle reprise après redémarrage garde ainsi le compte juste."""
    issues = {FINIE: "finie, demande satisfaite", ARRETEE: "arrêtée", ABANDONNEE: "abandonnée",
              EN_COURS: "interrompue en cours", REVUE: "interrompue en revue", PLAN: "interrompue au plan"}
    lignes = [
        f"\n## Bilan de la boucle d'équipe — {quand}\n",
        f"- Demande : {boucle.demande}",
        f"- Issue : {issues.get(boucle.phase, boucle.phase)}" + (f" — {boucle.cause}" if boucle.cause else ""),
    ]
    if lignes_du_carnet:
        membres = [l.split("|")[1].strip() for l in lignes_du_carnet if l.count("|") >= 3]
        des_membres = [m for m in membres if m != gestionnaire]
        lignes.append(f"- Tours de membres : {len(des_membres)}"
                      + (f" ({', '.join(des_membres)})" if des_membres else ""))
        lignes.append(f"- Compteur de blocage : {boucle.etat.compteur}")
        lignes.append(f"- Remises à zéro : {boucle.remises}")
        lignes.append("- Lignes de tour :")
        lignes.extend(f"  {l}" for l in lignes_du_carnet)
    else:
        lignes.append(f"- Tours de membres : {boucle.etat.tours}"
                      + (f" ({', '.join(boucle.membres)})" if boucle.membres else ""))
        lignes.append(f"- Compteur de blocage : {boucle.etat.compteur}")
    return "\n".join(lignes) + "\n"


class Bilans:
    """Les bilans en attente, un par session, dans `bilans.json` (hors coffre)."""

    def __init__(self, dossier_donnees: str):
        import os
        import threading
        self.chemin = os.path.join(dossier_donnees, "bilans.json")
        self.verrou = threading.Lock()

    def _lire(self) -> dict:
        """Les bilans ; un fichier illisible est mis de côté, jamais écrasé
        (les autres sessions y ont peut-être le leur)."""
        import json
        import os
        import time
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            donnees = None
        if isinstance(donnees, dict):
            return donnees
        try:
            os.replace(self.chemin, f"{self.chemin}.illisible-{int(time.time())}")
        except OSError:
            pass
        return {}

    def _ecrire(self, donnees: dict) -> None:
        import json
        import os
        os.makedirs(os.path.dirname(self.chemin) or ".", exist_ok=True)
        temporaire = f"{self.chemin}.tmp"
        with open(temporaire, "w", encoding="utf-8") as f:
            json.dump(donnees, f, ensure_ascii=False, indent=1)
        os.replace(temporaire, self.chemin)

    def obtenir(self, id_session: str) -> dict | None:
        with self.verrou:
            entree = self._lire().get(id_session)
        return entree if isinstance(entree, dict) else None

    def ranger(self, id_session: str, texte: str, chantier: str) -> None:
        """Range le bilan d'une session ; un bilan plus récent remplace l'ancien."""
        with self.verrou:
            donnees = self._lire()
            donnees[id_session] = {"texte": texte, "chantier": chantier}
            self._ecrire(donnees)

    def purger(self, id_session: str) -> None:
        with self.verrou:
            donnees = self._lire()
            if donnees.pop(id_session, None) is not None:
                self._ecrire(donnees)


_BILANS: dict[str, Bilans] = {}
_VERROU_BILANS = __import__("threading").Lock()


def bilans(dossier_donnees: str) -> Bilans:
    """Le magasin des bilans de ce dossier de données (un seul par processus)."""
    import os
    cle = os.path.abspath(dossier_donnees)
    with _VERROU_BILANS:
        if cle not in _BILANS:
            _BILANS[cle] = Bilans(cle)
        return _BILANS[cle]


def apercu_au_carnet(coffre: str, carnet: str, ajout: str) -> tuple[str, str]:
    """(diff, empreinte du carnet) : ce que montre le preview d'un bilan."""
    import os
    from . import ecritures
    relatif, zone = ecritures.chemin_lisible(coffre, carnet)
    if zone == "hors coffre":
        raise ValueError("le carnet est hors du coffre")
    absolu = os.path.join(os.path.realpath(coffre), relatif)
    avant = ecritures.lire(absolu)
    if avant is None:
        raise ValueError("carnet introuvable")
    return ecritures.diff_de(absolu, avant + ajout), ecritures.empreinte(absolu)
