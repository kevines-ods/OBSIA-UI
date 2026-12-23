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
| `claude` | `claude` (2.1.282) | `claude-agent-acp` (nommé par `docs/CADRAGE.md`) | pont **absent** — pris **à la demande** par `npx` |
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

Un pont peut aussi **ne pas être installé sans que l'agent soit hors d'atteinte** :
si l'interpréteur qui sait le prendre à la demande est là (`npx`, `bun x`), le
pont vient au premier tour. Mesuré le 2026-10-15 sur cette machine :
`npx -y @agentclientprotocol/claude-agent-acp@0.91.0` parle ACP et rend un tour
réel — 9,6 s au premier lancement (le téléchargement), 1,4 s ensuite. C'est la
route d'**aioncore**, relevée à la demande de Kev : **personne n'écrit
d'adaptateur**, on prend le pont public et on le laisse venir. L'interface
n'embarque donc toujours rien : elle nomme une commande que la machine
exécuterait de toute façon. Et le pont **installé gagne toujours** — le repli
n'est qu'un secours, jamais un détour.

C'est ce que `tests/test_agents_cli_acp.py` met à l'épreuve en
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
class Repli:
    """Le pont **pris à la demande**, sans l'avoir installé.

    `interpreteur` va le chercher (`npx`, `bun x`) et `arguments` le nomment —
    **version épinglée**. Choisir la version est une décision : une dépendance
    qui se met à jour toute seule n'est pas une dépendance, c'est une surprise.
    Le paquet reste celui du cadrage ; on ne fait que dire comment le prendre.
    """

    interpreteur: str
    arguments: tuple[str, ...]

    @property
    def commande(self) -> tuple[str, ...]:
        """L'argv du repli : l'interpréteur, puis de quoi nommer le paquet."""
        return (self.interpreteur, *self.arguments)


#: La version du pont de `claude` que l'interface sait prendre à la demande.
#: Relevée le 2026-10-15 (`npm view` → 0.91.0) et **éprouvée le même jour** :
#: `initialize` puis un tour réel sont passés par elle. Jamais `latest`.
#:
#: Deux choses à dire à côté de ce numéro, plutôt que de le laisser orphelin :
#:
#:  - **Qui l'écrit.** Le paquet est publié par l'**organisation du protocole
#:    ACP**, pas par Anthropic. Ce n'est pas un paquet anonyme — mais ce n'est
#:    pas l'éditeur de l'agent non plus, et un pont peut donc prendre du retard
#:    sur Claude Code. C'est le risque à surveiller, et il n'est pas dans le
#:    numéro : il est dans la confiance qu'on accorde à qui le publie.
#:  - **Qui le relève.** Relevé de nouveau le 2026-12-23 (`npm view` →
#:    0.119.2, éprouvé le même jour : `initialize` et `session/new`, dont la
#:    liste de modèles) — la 0.91.0 n'annonçait plus les modèles du jour.
#:    `0.91.0` était `latest` le jour où il a été épinglé :
#:    l'épinglage protège de la dérive, pas de la péremption. Le relevé se
#:    refait à chaque montée de version du projet (`montee-de-version`), et une
#:    ligne de `docs/ACP.md` dit où et quand.
VERSION_PONT_CLAUDE = "0.119.2"


@dataclass(frozen=True)
class Pont:
    """Comment faire parler ACP à un agent — le pont **connu**, qu'il soit
    installé ou non.

    `commande` est un **nom** cherché sur le `PATH`, pas forcément celui de
    l'agent : pour `vibe`, le pont est `vibe-acp`, un autre binaire.

    `obtention` dit comment ce pont s'obtient, quand il manque. C'est de la
    connaissance, pas un embarquement : l'interface ne l'installe pas, elle
    dit où on le prend — sans quoi « pont absent » serait un cul-de-sac.

    `replis` dit par quoi l'interpréteur le prendrait **à la demande**, si
    aucun des deux n'est installé — dans l'ordre où on les essaie, le premier
    dont l'interpréteur est là gagnant. Vide quand il n'y en a pas.
    """

    commande: str
    arguments: tuple[str, ...] = ()
    obtention: Optional[str] = None
    replis: tuple[Repli, ...] = ()


#: Le pont ACP de chaque agent. Relevé dans `docs/ACP.md` le 2026-10-15 ;
#: celui de `claude` est nommé par `docs/CADRAGE.md` (l. 301) : l'interface
#: ne l'installe pas, elle dit seulement qu'il n'est pas là — et, s'il n'y est
#: pas, comment son interpréteur le prendrait sans rien installer non plus.
#: « Rien installer » au sens du cadrage — `npx` **met une copie en cache**
#: (`~/.npm/_npx/<empreinte>`), hors du `PATH`, que vider ramène à l'état
#: initial. Le mot mérite ce détail : `docs/CADRAGE.md` (l. 301) écrit « n'en
#: installe aucun », et deux textes qui se contredisent valent moins qu'un seul
#: qui précise.
PONT_ACP: dict[str, Pont] = {
    "claude": Pont(
        "claude-agent-acp",
        obtention="npm i -g @agentclientprotocol/claude-agent-acp",
        replis=(
            Repli("npx", ("-y", f"@agentclientprotocol/claude-agent-acp@{VERSION_PONT_CLAUDE}")),
            Repli("bun", ("x", f"@agentclientprotocol/claude-agent-acp@{VERSION_PONT_CLAUDE}")),
        ),
    ),
    "opencode": Pont("opencode", ("acp",)),
    "vibe": Pont(
        "vibe-acp",
        obtention="installé avec `vibe` (porté par la même distribution)",
    ),
}

#: **Une limite connue, et elle n'est pas cachée.** Pour `opencode`, le pont est
#: une **sous-commande du binaire de l'agent lui-même** (`opencode acp`) :
#: `Pont.commande` et le nom de l'agent sont donc le même mot, et les deux
#: `shutil.which` sont le **même appel**. Conséquence : « installé, pont absent »
#: est un état que cette détection **ne peut pas produire** pour `opencode`,
#: alors qu'elle le produit très bien pour `vibe` (un autre binaire) et `claude`
#: (un paquet à part). Un `opencode` d'une version antérieure à la sous-commande
#: sera donc dit **pilotable** et échouera à la poignée de main.
#:
#: C'est le prix de « constater ne lance rien » : savoir si un binaire connaît
#: une sous-commande demande de le lancer, et la détection ne lance rien. Le
#: signal n'est donc pas supprimé, il est **déplacé** — le message d'échec du
#: fournisseur nomme la sous-commande et la raison, pour que l'utilisateur sache
#: où regarder (`providers/acp.py`, `_ou_regarder`).


class AgentInconnu(Exception):
    """Nom d'agent hors des trois du cadrage — on ne devine pas un binaire."""


@dataclass(frozen=True)
class AgentCli:
    """Ce qu'on sait d'un agent : où il est, et par quoi il se piloterait."""

    nom: str
    chemin: Optional[str]
    pont: Pont
    chemin_pont: Optional[str]
    #: Le repli retenu, et le chemin de son interpréteur — tous deux nuls si
    #: le pont est installé, ou si aucun interpréteur n'est là.
    repli: Optional[Repli] = None
    chemin_repli: Optional[str] = None

    @property
    def present(self) -> bool:
        return self.chemin is not None

    @property
    def mode_pont(self) -> Optional[str]:
        """Comment le pont serait pris : `"installé"`, `"à la demande"`, ou
        rien du tout. Le pont installé gagne — un repli ne le remplace pas,
        il le supplée quand il n'y est pas."""
        if self.chemin_pont is not None:
            return "installé"
        if self.repli is not None and self.chemin_repli is not None:
            return "à la demande"
        return None

    @property
    def pilotable(self) -> bool:
        """L'agent **et** un pont, installé ou pris à la demande. Un pont
        joignable alors que l'agent manque serait un état que personne ne sait
        lire — on ne le produit pas."""
        return self.present and self.mode_pont is not None

    @property
    def commande_lancee(self) -> list[str]:
        """Ce qui serait réellement exécuté — le pont installé s'il est là, son
        repli sinon, et à défaut le nom du pont tel qu'il s'obtiendrait. C'est
        ce dont le fournisseur a besoin ; `commande_pont`, lui, ne dit que
        **quel** pont."""
        if self.chemin_pont is not None:
            return [self.chemin_pont, *self.pont.arguments]
        if self.repli is not None and self.chemin_repli is not None:
            return [self.chemin_repli, *self.repli.arguments]
        return [self.pont.commande, *self.pont.arguments]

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
            "mode_pont": self.mode_pont,
            # l'argv réel : quand le pont n'est pas installé, ce n'est ni le nom
            # de l'agent ni celui du pont qui sera lancé, mais son interpréteur
            "commande_lancee": self.commande_lancee,
            # dit seulement quand il manque : c'est là que ça sert (US-32)
            "obtention": self.pont.obtention if not self.pilotable else None,
        }


def _repli_disponible(pont: Pont) -> tuple[Optional[Repli], Optional[str]]:
    """Le premier repli dont l'interpréteur est là, dans l'ordre déclaré.

    Choisi par `shutil.which` **seulement** : rien n'est lancé, et surtout rien
    n'est téléchargé pour savoir si ça marcherait. Constater ne doit avoir aucun
    effet — un `GET /agents-cli` qui tirerait 500 Mo serait une trahison.
    """
    for repli in pont.replis:
        chemin = shutil.which(repli.interpreteur)
        if chemin is not None:
            return repli, chemin
    return None, None


def _chercher(nom: str) -> AgentCli:
    pont = PONT_ACP[nom]
    repli, chemin_repli = _repli_disponible(pont)
    return AgentCli(
        nom=nom,
        chemin=shutil.which(nom),
        pont=pont,
        chemin_pont=shutil.which(pont.commande),
        repli=repli,
        chemin_repli=chemin_repli,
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
