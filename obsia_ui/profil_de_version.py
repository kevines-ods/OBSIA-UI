r"""Ce qu'un harness expose comme outils, **par version d'outil**.

Une délégation que l'interface n'a pas conduite se reconnaît à un nom d'outil :
le harness lance son propre sous-agent, et ce qui arrive à l'interface est un
`tool_call` ordinaire, avec le nom de l'outil dans `name`. Ce nom n'est pas
écrit dans la logique (`providers/acp.py`, `gestionnaire/sessions.py`) : il est
lu **ici**. Deux raisons, et la seconde est la vraie :

1. un nom de harness dans le code de l'interface, c'est l'interface qui prend
   parti pour un agent — elle en pilote plusieurs ;
2. ces noms **changent d'une version à l'autre**. opencode a renommé le sien :
   le renommage est mesuré ci-dessous. Une table datée se corrige en un endroit
   et se relit ; une chaîne au milieu d'une fonction se découvre par accident.

**Provenance — mesuré le 2026-11-03 sur cette machine**, `opencode v2.0.32`
(`/usr/local/bin/opencode`, binaire compilé) :

    $ strings -n 8 /usr/local/bin/opencode | grep -o 'bash:"shell",task:"subagent",apply_patch:"patch"'
    bash:"shell",task:"subagent",apply_patch:"patch"
    $ strings -n 8 /usr/local/bin/opencode | grep -o 'The `subagent` tool takes.\{0,60\}'
    The `subagent` tool takes `agent` instead of `subagent_type` and `sessionID` instead

Le binaire renomme donc `task` en `subagent` (et `bash` en `shell`), et porte
encore le message de migration de l'ancien nom. Les deux sont retenus : une
session ouverte avant la mise à jour continue d'appeler `task`, et une
délégation non conduite ne doit pas dépendre de la version installée.

**Limite dite** : le `name` d'un `tool_call` est facultatif dans ACP. Quand un
pont ne le transmet pas, le nom est inconnu, rien n'est reconnu — la délégation
reste un outil ordinaire. C'est le sens du choix : on ne devine pas un appel à
partir de son `title` ou de son `kind`, qui sont libres.

Un nom inconnu n'est **pas** une délégation : le profil d'un outil absent de la
table est vide, et rien ne se marque. Une version qui ajouterait un nom le
déclare ici, avec la mesure qui le prouve.
"""

from __future__ import annotations

from typing import FrozenSet, Mapping

#: Pour chaque identifiant d'outil (`versions.PREFIXE_ACP + nom de l'agent`),
#: les noms d'outils par lesquels ce harness délègue **de lui-même**.
#:
#: `proposer-un-sous-agent` (le MCP de l'interface) n'y figure pas et ne doit
#: jamais y figurer : cette délégation-là est conduite par l'interface, elle
#: passe sa porte et occupe sa place. L'inscrire ici la ferait passer pour ce
#: qu'elle n'est pas.
DELEGATIONS_NATIVES: Mapping[str, FrozenSet[str]] = {
    "acp:opencode": frozenset({"subagent", "task"}),
}


def delegations_natives(outil: str) -> FrozenSet[str]:
    """Les noms d'outils natifs de `outil` — vide si l'outil n'est pas profilé.

    `outil` est l'identifiant de la version (`acp:opencode`), pas le nom de
    l'agent : deux agents peuvent partager un pont et différer d'une version à
    l'autre. Vide veut dire « on ne sait pas », donc « on ne marque rien ».
    """
    return DELEGATIONS_NATIVES.get((outil or "").strip().lower(), frozenset())
