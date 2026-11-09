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

from dataclasses import dataclass, replace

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
FINIE = "finie"
ARRETEE = "arretee"
OUVERTES = (PLAN, REVUE)


@dataclass
class Boucle:
    demande: str
    phase: str = PLAN
    tour: str = ""  # identifiant du tour du gestionnaire attendu
    plan: str = ""
    cause: str = ""
    etat: Etat = Etat()

    def vue(self) -> dict:
        return {"phase": self.phase, "demande": self.demande, "plan": self.plan,
                "cause": self.cause, "tours": self.etat.tours, "compteur": self.etat.compteur}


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

    def oublier(self, id_session: str) -> None:
        with self.verrou:
            self._par_session.pop(id_session, None)


#: Le registre du processus : un état de boucle n'a pas à survivre à l'interface.
REGISTRE = Boucles()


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
