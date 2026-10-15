"""Les agents en ligne de commande installés sur la machine (Phase 5, US-32).

Trois noms sont cherchés sur le `PATH`, dans cet ordre : `claude`, `opencode`,
`vibe`. Ce qu'on en dit distingue **trois états**, pas deux :

  - **installé et pilotable** — le binaire est là *et* parle le protocole ACP ;
  - **installé, sans pont** — le binaire est là, mais aucun pont ACP connu :
    il n'est pas « manquant », il ne se pilote simplement pas par ce chemin ;
  - **manquant** — rien sur le `PATH`.

Lequel des trois parle ACP n'est pas deviné : c'est relevé dans `docs/ACP.md`,
et au 2026-10-15 **un seul** l'implémente (`opencode`, sous-commande `acp`).
Les deux autres n'exposent aucune sous-commande ACP — les annoncer comme
« pilotables » parce qu'ils existent serait un mensonge de plus, pas une
commodité.

La détection est **relue à chaque appel**, jamais figée au démarrage : un
agent installé (ou retiré) pendant que le service tourne doit apparaître (ou
disparaître) sans qu'on relance quoi que ce soit. C'est ce que la phase 5
met à l'épreuve en retirant un agent du `PATH`.

Ce module ne lance rien : il constate. Lancer est le travail du fournisseur
(`providers/acp.py`).
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass

#: Les trois agents du cadrage, dans l'ordre où l'interface les nomme.
ORDRE: tuple[str, ...] = ("claude", "opencode", "vibe")

#: Les arguments qui font parler ACP à un agent, ou `None` s'il n'a pas de pont
#: ACP — relevé dans docs/ACP.md le 2026-10-15, jamais supposé.
PONT_ACP: dict[str, tuple[str, ...] | None] = {
    "claude": None,
    "opencode": ("acp",),
    "vibe": None,
}


class AgentInconnu(Exception):
    """Nom d'agent hors des trois du cadrage — on ne devine pas un binaire."""


@dataclass(frozen=True)
class AgentCli:
    """Ce qu'on sait d'un agent : où il est, et s'il sait parler ACP."""

    nom: str
    chemin: str | None
    pont: tuple[str, ...] | None

    @property
    def present(self) -> bool:
        return self.chemin is not None

    @property
    def pilotable(self) -> bool:
        """Présent *et* doté d'un pont : les deux, jamais l'un sans l'autre."""
        return self.present and self.pont is not None

    def vers_dict(self) -> dict:
        # `chemin` est dit même quand il est nul : un client qui lit la réponse
        # n'a pas à interpréter une clé absente comme un « je ne sais pas ».
        return {
            "nom": self.nom,
            "present": self.present,
            "chemin": self.chemin,
            "pilotable": self.pilotable,
        }


def _chercher(nom: str) -> AgentCli:
    return AgentCli(nom, shutil.which(nom), PONT_ACP[nom])


def detecter() -> list[AgentCli]:
    """L'état des trois agents, lu maintenant — jamais mis en cache."""
    return [_chercher(nom) for nom in ORDRE]


def trouver(nom: str) -> AgentCli:
    """Un agent par son nom, ou `AgentInconnu` s'il n'est pas des trois."""
    if nom not in PONT_ACP:
        raise AgentInconnu(
            f"« {nom} » n'est pas un des agents du cadrage "
            f"({', '.join(ORDRE)})."
        )
    return _chercher(nom)
