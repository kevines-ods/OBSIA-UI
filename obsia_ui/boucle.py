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
