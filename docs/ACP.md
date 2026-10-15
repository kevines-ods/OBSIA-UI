# ACP — ce que le protocole est réellement

Relevé le **2026-10-15** en parlant à un agent qui l'implémente, pas en lisant
un souvenir. La source qui fait autorité ici est **`opencode acp`** (installé
sur le poste), interrogé par trois sondes jetables décrites plus bas. Le site
`agentclientprotocol.com` n'était pas joignable depuis cette machine : ce
document dit ce qui a été **observé**, et rien d'autre.

## Qui parle ACP, et qui ne parle pas

Vérifié par `--help` et par une sonde réelle sur chacun :

| agent | présent | parle ACP ? |
|---|---|---|
| `opencode` | oui | **oui** — sous-commande `opencode acp` |
| `claude` (Claude Code 2.1.282) | oui | **non** — aucune sous-commande ACP |
| `vibe` (Rust TUI) | oui | **non** — pas d'ACP, mais un mode sans interface (`-p`) |

**C'est le fait le plus important de cette page.** Le cadrage dit que les
agents se pilotent « par leur protocole commun » ; mesuré, **un seul des trois
l'a aujourd'hui**. Un agent installé sans pont ACP n'est donc pas
« manquant » — il est **présent et non pilotable par ce chemin**, ce qui n'est
pas la même chose et ne doit pas être affiché de la même façon.

## Le transport

JSON-RPC 2.0, **un objet JSON par ligne**, sur l'entrée et la sortie standard
du sous-processus. Pas de trame de longueur, pas de séparateur nul : une ligne
= un message. Le serveur (nous) écrit sur `stdin`, lit sur `stdout` ; `stderr`
est pour les journaux de l'agent.

## Les trois appels d'un tour

```
→ {"jsonrpc":"2.0","id":1,"method":"initialize",
   "params":{"protocolVersion":1,
             "clientCapabilities":{"fs":{"readTextFile":false,"writeTextFile":false}}}}
← {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":1,"agentCapabilities":{…},
                                    "authMethods":[…],"agentInfo":{"name":…,"version":…}}}

→ {"jsonrpc":"2.0","id":2,"method":"session/new",
   "params":{"cwd":"/chemin","mcpServers":[]}}
← {"jsonrpc":"2.0","id":2,"result":{"sessionId":"…","configOptions":[…]}}

→ {"jsonrpc":"2.0","id":3,"method":"session/prompt",
   "params":{"sessionId":"…","prompt":[{"type":"text","text":"…"}]}}
← …des notifications… puis
← {"jsonrpc":"2.0","id":3,"result":{"stopReason":"end_turn","usage":{…}}}
```

`cwd` de `session/new` est le **dossier de travail de l'agent** : c'est lui qui
décide de ce que l'agent voit du coffre.

## Les notifications pendant un tour

Elles arrivent **entre** l'envoi de `session/prompt` et sa réponse, sur la même
sortie, sans `id` :

| `update.sessionUpdate` | ce qu'elle porte | à quoi ça sert ici |
|---|---|---|
| `agent_thought_chunk` | `{messageId, content:{type:"text",text}}` | le **raisonnement de l'agent** — à replier, comme le prévoit le design |
| `agent_message_chunk` | `{messageId, content:{type:"text",text}}` | la **réponse** — c'est le tour |
| `usage_update` | `{used, size, cost:{amount,currency}}` | **la jauge de contexte de la phase 11** : l'agent la donne lui-même, inutile de la calculer |
| `available_commands_update` | `{availableCommands:[…]}` | les commandes propres à l'agent |

Le raisonnement et la réponse sont **deux flux distincts** : les confondre
mettrait la réflexion de l'agent dans le fil, ce que le design interdit.

`usage` et `usage_update` **sortent du périmètre de la phase 5** — notés ici
pour que la phase 11 n'ait pas à les redécouvrir.

## Ce que ça change dans le plan

- **Phase 5** n'a besoin que des trois appels et des deux premiers flux.
- **Phase 6** (l'écriture appartient à l'agent) touchera `session/request_permission`,
  non observé à ce stade : un agent qui veut écrire **demande**, et le fil
  transmet l'accord ou le refus. À relever le moment venu, pas à supposer.
- **Phase 11** prendra `usage_update` pour la jauge plutôt que de la calculer.

## Les sondes

Jetables, gardées hors du dépôt (dans `/tmp`) ; ce qu'elles ont appris est ici :

1. `probe_acp.py` — `initialize` seul, pour voir la poignée de main.
2. `probe_acp2.py` — `initialize` + `session/new` + un vrai `session/prompt`
   (invite minuscule, dossier `/tmp`), pour obtenir `stopReason` et `usage`.
3. `probe_acp3.py` — le même tour en gardant tout le flux, pour relever les
   variantes de `session/update`.

Le faux agent de `tests/fake_agent_acp.py` parle **exactement** ce protocole :
ce qui passe contre lui est ce qui a été observé contre un vrai agent.
