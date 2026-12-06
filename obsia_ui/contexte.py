"""L'usage du contexte d'une session — compté par l'interface, sans service de plus.

Le cadrage (§10, critère 14) dit deux choses qui tiennent ensemble : l'usage « est
connu de l'interface **sans service supplémentaire** : elle compte ce qu'elle envoie
au modèle », et le repère « suit quand la session grandit ». Il n'y a donc ni
compteur de jetons ni appel de plus : on compte des caractères, et on les compte sur
ce que la session porte.

**Ce qui est compté.** Le corps de l'agent — le texte qui part comme message système à
chaque tour — puis, pour chaque tour, son instruction et sa réponse. Les tours délégués
comptent aussi : la session les a portés.

**Ce qui n'est pas compté.** Le raisonnement du modèle : il ne lui est pas renvoyé, il
n'occupe donc pas sa fenêtre.

**Ce que ce compte suit de près.** Depuis la phase 18 (tranche MÉMOIRE), l'interface
renvoie le fil à un fournisseur direct (compatible OpenAI) : le message système
— la fiche **et** le contexte OBSIA compact — puis les tours précédents. Le compte est
donc ce qui part au prochain envoi, à une approximation près : un tour en échec ou
délégué est compté ici mais ne repart pas. Pour un agent qui garde lui-même la
conversation (ACP), le compte est ce que le modèle a sous les yeux.

Compter sur la session entière plutôt que sur le dernier envoi est un choix, pas une
évidence : le dernier envoi donne un nombre **constant**, qui ne suivrait pas la
session et ne servirait à rien. Le test le fige, avec son coût, plutôt que de le
laisser dans un commentaire.
"""
from __future__ import annotations

from typing import Iterable, Protocol


class TourCompte(Protocol):
    """Ce que le comptage a besoin de lire dans un tour — et rien de plus."""

    instruction: str
    reponse: str
    agent: str
    tokens: int | None


def caracteres(corps_de_l_agent: str | None, tours: Iterable[TourCompte]) -> int | None:
    """Le nombre de caractères que la session porte.

    `None` quand le corps de l'agent n'a pas pu être lu : un zéro se lirait « contexte
    vide » et n'avertirait jamais, alors qu'on ne sait rien. Mieux vaut un trou déclaré
    qu'un chiffre faux.
    """
    if corps_de_l_agent is None:
        return None
    total = len(corps_de_l_agent)
    for tour in tours:
        total += len(tour.instruction or "") + len(tour.reponse or "")
    return total


def usage(corps_de_l_agent: str | None, tours: Iterable[TourCompte],
          version_id: str | None = None) -> dict:
    """L'usage, prêt pour la réponse de session : le compte et le nombre de tours.

    La forme est volontairement plate et sans unité dans les clés : c'est l'écran qui
    décide comment le lire (un nombre, un pourcentage du seuil), pas la machine qui
    héberge la session.
    """
    tous = list(tours)
    # Étape 1 (plan optimisation) : le compte en tokens réels, renvoyé par le
    # fournisseur. Définition retenue : un **niveau**, pas une consommation —
    # `used` (ACP) et `prompt_tokens` (OpenAI) représentent déjà le contexte
    # accumulé ENTIER de la requête, pas un volume par tour ; on garde donc la
    # valeur au DERNIER TOUR QUI RAPPORTE (taille réelle du contexte à ce tour),
    # on ne somme pas.
    # None quand aucun tour ne le rapporte : un zéro se lirait « contexte
    # vide ». `tours_sans_tokens` dit combien de tours ne rapportent pas, pour
    # que l'écran affiche un « ≈ » plutôt qu'un faux total certain.
    # Propre à chaque version (2026-12-06) : avec `version_id`, tokens et
    # fenêtre ne viennent que des tours de cette version.
    siens = tous if version_id is None else [
        t for t in tous if (getattr(t, "version_id", "") or "") == version_id]
    rapportes = [t.tokens for t in siens if getattr(t, "tokens", None) is not None]
    par_agent: dict[str, int] = {}
    for t in tous:
        tokens = getattr(t, "tokens", None)
        if tokens is not None and t.agent:
            par_agent[t.agent] = tokens  # dernier rapporté par agent
    # La fenêtre : la dernière que le fournisseur a rapportée (ACP) — la jauge
    # s'y rapporte ; sans elle, l'écran retombe sur le seuil de la personne.
    fenetres = [t.fenetre for t in siens if getattr(t, "fenetre", None)]
    return {
        "fenetre": fenetres[-1] if fenetres else None,
        "caracteres": caracteres(corps_de_l_agent, tous),
        "tours": len(tous),
        "tokens": rapportes[-1] if rapportes else None,
        "tokens_par_agent": par_agent or None,
        "tours_sans_tokens": len(tous) - len(rapportes),
    }
