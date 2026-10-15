"""Les agents en ligne de commande installés sur la machine (Phase 5, US-32).

Trois noms sont cherchés sur le `PATH`, dans cet ordre : `claude`, `opencode`,
`vibe`. Ce qu'on en dit distingue **trois états**, pas deux :

  - **installé et pilotable** — le binaire est là *et* il existe un pont ACP ;
  - **installé, sans pont** — le binaire est là, mais aucun pont ACP connu :
    il n'est pas « manquant », il ne se pilote simplement pas par ce chemin ;
  - **manquant** — rien sur le `PATH`.

**Les trois ponts ne se ressemblent pas**, et c'est le fait qu'on a failli
écrire de travers. Relevé le 2026-10-15 sur cette machine, en interrogeant
les binaires eux-mêmes et non en supposant que « ACP » se prend de la même
façon partout :

| Agent | Son binaire | Son pont ACP | Ici |
|---|---|---|---|
| `claude` | `claude` (2.1.282) | `claude-agent-acp` (nommé par `docs/CADRAGE.md`) | pont **absent** |
| `opencode` | `opencode` | `opencode acp` — une **sous-commande** | présent |
| `vibe` | `vibe` | `vibe-acp` — un **autre binaire** | présent |

Un pont est donc un **nom de commande** et ses arguments, jamais des
arguments seuls : `Pont("vibe-acp")` et non `Pont("vibe", ("acp",))`, qui
aurait été faux deux fois — la sous-commande n'existe pas, et la commande
n'est pas `vibe`. Deux pièges se sont refermés l'un après l'autre :

  - croire que tout agent installé a un pont : `claude` n'en a pas ici ;
  - croire qu'un pont est forcément une sous-commande : `vibe-acp` en est un,
    et `vibe --help` ne le montre pas.

D'où la fiche : **chaque agent a un pont connu**, et on dit séparément si ce
pont est là. Un agent sans pont installé n'est pas « manquant » — il est
**installé et non pilotable par ce chemin**, ce qui ne se répare pas de la
même façon (l'un s'installe, l'autre se complète).

C'est ce que `tests/test_phase5_agents_cli.py` met à l'épreuve en
**empoisonnant** le binaire `vibe` : si le fournisseur lançait `vibe` au lieu
de `vibe-acp`, le tour échouerait au lieu de rendre un résultat.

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
from typing import Optional

#: Les trois agents du cadrage, dans l'ordre où l'interface les nomme.
ORDRE: tuple[str, ...] = ("claude", "opencode", "vibe")


@dataclass(frozen=True)
class Pont:
    """Comment faire parler ACP à un agent — le pont **connu**, qu'il soit
    installé ou non.

    `commande` est un **nom** cherché sur le `PATH`, pas forcément celui de
    l'agent : pour `vibe`, le pont est `vibe-acp`, un autre binaire.

    `obtention` dit comment ce pont s'obtient, quand il manque. C'est de la
    connaissance, pas un embarquement : l'interface ne l'installe pas, elle
    dit où on le prend — sans quoi « pont absent » serait un cul-de-sac.
    """

    commande: str
    arguments: tuple[str, ...] = ()
    obtention: Optional[str] = None


#: Le pont ACP de chaque agent. Relevé dans `docs/ACP.md` le 2026-10-15 ;
#: celui de `claude` est nommé par `docs/CADRAGE.md` (l. 301) : l'interface
#: ne l'installe pas, elle dit seulement qu'il n'est pas là.
PONT_ACP: dict[str, Pont] = {
    "claude": Pont(
        "claude-agent-acp",
        obtention="npm i -g @agentclientprotocol/claude-agent-acp",
    ),
    "opencode": Pont("opencode", ("acp",)),
    "vibe": Pont(
        "vibe-acp",
        obtention="installé avec `vibe` (porté par la même distribution)",
    ),
}


class AgentInconnu(Exception):
    """Nom d'agent hors des trois du cadrage — on ne devine pas un binaire."""


@dataclass(frozen=True)
class AgentCli:
    """Ce qu'on sait d'un agent : où il est, et par quoi il se piloterait."""

    nom: str
    chemin: Optional[str]
    pont: Pont
    chemin_pont: Optional[str]

    @property
    def present(self) -> bool:
        return self.chemin is not None

    @property
    def pilotable(self) -> bool:
        """Les deux, jamais l'un sans l'autre : l'agent **et** son pont. Un
        pont joignable alors que l'agent manque serait un état que personne
        ne sait lire — on ne le produit pas."""
        return self.present and self.chemin_pont is not None

    def vers_dict(self) -> dict:
        # Les chemins sont dits même quand ils sont nuls : un client qui lit la
        # réponse n'a pas à interpréter une clé absente comme un « je ne sais
        # pas ». `commande_pont` est toujours su ; `chemin_pont` dit si le pont
        # est **là** — et pour `vibe`, ce qui serait lancé n'est pas `vibe`.
        return {
            "nom": self.nom,
            "present": self.present,
            "chemin": self.chemin,
            "pilotable": self.pilotable,
            "commande_pont": [self.pont.commande, *self.pont.arguments],
            "chemin_pont": self.chemin_pont,
            # dit seulement quand il manque : c'est là que ça sert (US-32)
            "obtention": self.pont.obtention if not self.pilotable else None,
        }


def _chercher(nom: str) -> AgentCli:
    pont = PONT_ACP[nom]
    return AgentCli(
        nom=nom,
        chemin=shutil.which(nom),
        pont=pont,
        chemin_pont=shutil.which(pont.commande),
    )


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
