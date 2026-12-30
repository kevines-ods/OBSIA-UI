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

**vibe — mesuré le 2026-11-05** (`vibe-acp` v2.26.1, sonde ACP, carnet
`2026-11-05-OBSIA-UI-vibe-sous-agent-natif.md`) : la délégation native arrive
comme un `tool_call` ordinaire dont le nom n'est **pas** dans `name` mais dans
`_meta.tool_name`, et la famille est `subagent.*` (`subagent.spawn`,
`subagent.wait`). Un nom en `*` final désigne toute la famille. Chez vibe, cette
voie ne passe pas par `session/request_permission` : la fermer se fait par
l'environnement (`VIBE_ENABLE_SUBAGENTS=false`), pas par un outil retiré.

**T4** : la voie native est coupée au lancement du pont, par la barrière
`barriere_environnement` ci-dessous — posée une seule fois dans
`AcpProvider.__init__`, donc pour la session principale comme pour le sous-agent.
"""

from __future__ import annotations

import json
from typing import FrozenSet, Mapping

#: Pour chaque identifiant d'outil (`versions.PREFIXE_ACP + nom de l'agent`),
#: les noms d'outils par lesquels ce harness délègue **de lui-même**. Un nom
#: terminé par `*` désigne toute la famille (`subagent.*` chez vibe).
#:
#: `proposer-un-sous-agent` (le MCP de l'interface) n'y figure pas et ne doit
#: jamais y figurer : cette délégation-là est conduite par l'interface, elle
#: passe sa porte et occupe sa place. L'inscrire ici la ferait passer pour ce
#: qu'elle n'est pas.
DELEGATIONS_NATIVES: Mapping[str, FrozenSet[str]] = {
    "acp:opencode": frozenset({"subagent", "task"}),
    "acp:vibe": frozenset({"subagent.*"}),
}


#: Le mode de permission à poser à l'ouverture, pour un pont dont le défaut
#: contourne l'interface. `claude-agent-acp` 0.119.2 ouvre en `auto` : claude y
#: tranche lui-même ses permissions (mesuré le 2026-12-23, `docs/ACP.md`).
MODES_A_IMPOSER: Mapping[str, str] = {"acp:claude": "default"}


def mode_a_imposer(outil: str) -> str:
    """Le mode que l'interface pose pour `outil`, ou `""` : rien à poser."""
    return MODES_A_IMPOSER.get((outil or "").strip().lower(), "")


def delegations_natives(outil: str) -> FrozenSet[str]:
    """Les noms d'outils natifs de `outil` — vide si l'outil n'est pas profilé.

    `outil` est l'identifiant de la version (`acp:opencode`), pas le nom de
    l'agent : deux agents peuvent partager un pont et différer d'une version à
    l'autre. Vide veut dire « on ne sait pas », donc « on ne marque rien ».
    """
    return DELEGATIONS_NATIVES.get((outil or "").strip().lower(), frozenset())


def est_delegation_native(noms: FrozenSet[str], outil_appel: str) -> bool:
    """`outil_appel` est-il l'un des noms natifs de la famille ? Correspondance
    exacte, ou par préfixe quand le nom du profil finit par `*`."""
    if not isinstance(outil_appel, str):
        return False
    nom = outil_appel.strip().lower()
    if not nom:
        return False
    if nom in noms:
        return True
    return any(nom.startswith(p[:-1]) for p in noms if p.endswith("*"))


def barriere_environnement(outil: str, environnement: dict[str, str]) -> dict[str, str]:
    """T4 — coupe la voie native du harness **dans l'environnement du pont**,
    sans toucher à la configuration de la machine (`~/.vibe/config.toml` reste
    intacte : la variable est portée par la session, réversible et invisible
    hors de l'interface).

    - `acp:vibe` : `VIBE_ENABLE_SUBAGENTS=false`, mesuré le 2026-11-05 — aucun
      `tool_call` de la famille `subagent.*` ne part plus ;
    - `acp:opencode` : les outils natifs du profil passent à `deny` dans
      `permission` de la configuration en ligne (`OPENCODE_CONFIG_CONTENT`,
      même porteur que la barrière mesurée en B0 — même clé et même
      vocabulaire `deny`, pas la clé `tools` dont l'effet n'a jamais été
      mesuré sur cet hôte), en fusionnant par clé pour garder ce qui s'y
      trouve déjà ;
    - tout autre outil : l'environnement est rendu tel quel.
    """
    cle = (outil or "").strip().lower()
    env = dict(environnement or {})
    if cle == "acp:vibe":
        env["VIBE_ENABLE_SUBAGENTS"] = "false"
    elif cle == "acp:opencode":
        contenu = _config_en_ligne(env)
        permission = contenu.get("permission")
        permission = permission if isinstance(permission, dict) else {}
        permission.update({nom: "deny" for nom in DELEGATIONS_NATIVES[cle]})
        contenu["permission"] = permission
        env["OPENCODE_CONFIG_CONTENT"] = json.dumps(contenu, ensure_ascii=False)
    return env


def _config_en_ligne(env: dict[str, str]) -> dict:
    """Le JSON de `OPENCODE_CONFIG_CONTENT`, ou un objet vide."""
    try:
        contenu = json.loads(env.get("OPENCODE_CONFIG_CONTENT") or "{}")
    except ValueError:
        return {}
    return contenu if isinstance(contenu, dict) else {}


def _fusion_profonde(base: dict, sur: dict) -> dict:
    """Fusion récursive par clé : quand la valeur et l'existant sont tous deux
    des dict, on fusionne leurs clés au lieu de remplacer le dict entier."""
    for cle, valeur in sur.items():
        if cle in base and isinstance(base[cle], dict) and isinstance(valeur, dict):
            _fusion_profonde(base[cle], valeur)
        else:
            base[cle] = valeur
    return base


def fusionner_environnement(env: dict[str, str], supplement: dict[str, str]) -> dict[str, str]:
    """Fusionne `supplement` dans `env` : les clés ordinaires écrasent, mais
    `OPENCODE_CONFIG_CONTENT` est **fusionné par clé en profondeur** — une
    configuration en ligne déjà présente dans le shell de l'opérateur (sa
    propre config, y compris son propre `permission`) ne doit pas être
    écrasée en bloc par le supplément de l'interface."""
    resultat = dict(env)
    supplement = dict(supplement or {})
    if "OPENCODE_CONFIG_CONTENT" in supplement and "OPENCODE_CONFIG_CONTENT" in resultat:
        fusion = _fusion_profonde(_config_en_ligne(resultat), _config_en_ligne(supplement))
        supplement = {**supplement,
                      "OPENCODE_CONFIG_CONTENT": json.dumps(fusion, ensure_ascii=False)}
    resultat.update(supplement)
    return resultat
