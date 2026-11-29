"""La section « Tests » du menu de configuration : l'état de l'unité des
suites, et « Lancer les tests » (une demande déposée, servie par l'unité).

Le geste passe par **la même garde** que « Mise à jour », `_garde_geste`
(définie dans `mise_a_jour.py`) : jeton en en-tête, mot de confirmation dans le
corps, refus consignés — sans la recopier. Le mot du geste « passer » est
`lancer-les-tests`.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from .. import tests_suites as module_tests
from .mise_a_jour import consigner_geste


class TestsMixin:
    """La section « Tests » du menu de configuration."""

    def _get_tests(self, chemin: str, morceaux: list[str]) -> None:
        """GET /tests — l'état de l'unité des suites ; une supposition qui
        échoue se rend en refus nommé (`raisons`), en 200 : c'est un état à
        afficher, pas une erreur de la requête. La demande s'y suit par son
        identifiant (`?demande=<id>`) — sa ligne de trace, ou « en attente »."""
        etat = self.deps.tests.etat()
        identifiant = parse_qs(urlparse(self.path).query).get("demande", [""])[0]
        if module_tests.FORME_IDENTIFIANT.match(identifiant):
            ligne = self.deps.tests.ligne_de_trace(identifiant)
            etat["demande"] = {"id": identifiant, "ligne": ligne, "en_attente": ligne is None}
        self._json(200, etat)

    def _post_tests_passer(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """POST /tests/passer — « Lancer les tests » : une demande déposée,
        l'unité lancée dans la sienne. 202 : la réponse dit « en attente » ; la
        trace dira le verdict, sous cet identifiant."""
        if not self._garde_geste("passer", corps):
            return
        dossier = self.deps.config.dossier_donnees
        tests = self.deps.tests
        etat = tests.etat()
        if not etat["disponible"]:
            consigner_geste(dossier, "passer", "refusé", ", ".join(etat["raisons"]))
            self._json(409, {"erreur": "« Lancer les tests » n'est pas possible d'ici", "code": "tests-indisponible",
                             "raisons": etat["raisons"]})
            return
        try:
            identifiant = tests.demander()
        except OSError as exc:
            consigner_geste(dossier, "passer", "échec", type(exc).__name__)
            self._json(500, {"erreur": f"la demande n'a pas pu être déposée ({type(exc).__name__})",
                             "code": "demande-impossible"})
            return
        consigner_geste(dossier, "passer", "accepté", f"demande {identifiant}")
        self._json(202, {"id": identifiant, "etat": "en-attente"})
