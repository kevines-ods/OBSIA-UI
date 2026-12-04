"""Les bornes de sortie, réglées depuis l'écran (tranche 2b du carnet bornes).

Routes :

  GET  /bornes   le réglage en service : niveau, bornes (MCP, sous-agent),
                 source (fichier ou environnement), les niveaux proposés et
                 la plage d'un réglage personnalisé
  POST /bornes   enregistre le réglage : {"niveau": "serre"|"normal"|"large"
                 |"personnalise", "mcp"?, "sous_agent"?} — un refus est dit
                 en 400 et rien n'est écrit

Le réglage vaut pour tout le service et prend effet **au tour suivant** :
la lecture, elle, se fait une fois par tour (``bornes.activer``, appelé au
début de chaque tour par le domaine des sessions).
"""

from __future__ import annotations

from .. import bornes


class BornesMixin:
    """Le domaine « bornes de sortie » du gestionnaire HTTP."""

    def _get_bornes(self, chemin: str, morceaux: list[str]) -> None:
        self._json(200, bornes.decrire(
            bornes.Registre(self.deps.config.dossier_donnees)))

    def _post_bornes(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        registre = bornes.Registre(self.deps.config.dossier_donnees)
        try:
            registre.enregistrer(corps)
        except bornes.ReglageRefuse as exc:
            self._json(400, {"erreur": str(exc)})
            return
        self._json(200, bornes.decrire(registre))
