"""La section « Mise à jour » (tranche U1) — lire l'état du clone, rien d'autre.

Le lecteur est construit au démarrage (`server.construire_serveur`) et la
route ne fait que le relire : aucun fetch, aucune écriture. Les gestes de U2
(redémarrer) et U3 (mode, mettre à jour) s'ajouteront ici, en POST.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations


class MiseAJourMixin:
    """La section « Mise à jour » du menu de configuration."""

    def _get_mise_a_jour(self, chemin: str, morceaux: list[str]) -> None:
        """GET /mise-a-jour — l'état du clone qui sert l'interface ; une
        supposition qui échoue se rend en refus nommé (`refus`), en 200 :
        c'est un état à afficher, pas une erreur de la requête."""
        self._json(200, self.deps.mise_a_jour.etat())
