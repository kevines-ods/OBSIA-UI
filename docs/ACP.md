# ACP — ce que le protocole est réellement

Relevé le **2026-10-15** en parlant à un agent qui l'implémente, pas en lisant
un souvenir. La source qui fait autorité ici est **`opencode acp`** (installé
sur le poste), interrogé par trois sondes jetables décrites plus bas. Le site
`agentclientprotocol.com` n'était pas joignable depuis cette machine : ce
document dit ce qui a été **observé**, et rien d'autre.

## Qui parle ACP, et qui ne parle pas

Vérifié par `--help` et par une sonde réelle sur chacun. Attention à la
dernière colonne : **un pont ACP n'est pas toujours une sous-commande.**

| agent | installé | son pont ACP | ici |
|---|---|---|---|
| `opencode` | oui | `opencode acp` — une **sous-commande** du même binaire | pont présent |
| `vibe` (Rust TUI) | oui | `vibe-acp` — un **autre binaire** (`vibe --help` ne montre, lui, que `mcp` et `help`) | pont présent |
| `claude` (Claude Code 2.1.282) | oui | `claude-agent-acp` — **nommé par `docs/CADRAGE.md`** (l. 301) | pont **absent** |

**C'est le fait le plus important de cette page.** Le cadrage écrit qu'« aucun
de ces agents n'est nécessaire : l'interface les convoque comme des invités »
et que « les agents parlent ACP par un pont fourni avec eux : l'interface
n'embarque aucun pont et n'adapte aucun agent ». C'est vrai — et cela laisse
trois états distincts, qu'il ne faut pas confondre :

1. **installé et pilotable** — le pont est là (`opencode`, `vibe`) ;
2. **installé, pont absent** — l'agent est là, son pont non (`claude` ici) :
   l'interface ne l'installe pas, elle le dit ;
3. **manquant** — ni l'un ni l'autre.

Le deuxième état n'est pas le troisième. L'un se complète en installant un
outil, l'autre en installant l'agent — et un écran qui les confondrait
enverrait chercher au mauvais endroit.

**On s'est trompé deux fois avant d'y arriver**, et les deux fois de la même
façon : en déduisant au lieu de mesurer.

- D'abord on a écrit `vibe` **non pilotable**, sur la foi de `vibe --help` qui
  ne montre que `mcp` et `help`. Faux : `vibe-acp` est un binaire à part, et il
  parle ACP (« Run Mistral Vibe in ACP mode »). *« Pas de sous-commande » ne
  veut pas dire « pas de pont ». *
- Ensuite on a écrit `claude` **sans pont connu**. Faux aussi : le cadrage le
  nomme, `claude-agent-acp` — il n'est simplement pas installé ici. *« Pas sur
  le PATH » ne veut pas dire « pas prévu ». *

D'où la forme de la fiche dans `agents_cli.py` : **chaque agent a un pont
connu** (`Pont(commande, arguments)`), et on dit **séparément** si ce pont est
là. Les deux erreurs venaient de la même mauvaise forme — un pont réduit à des
arguments, ou à rien du tout.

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
4. `probe_vibe.py` — `initialize` seul sur **`vibe-acp`**, pour vérifier qu'un
   pont qui n'est pas une sous-commande parle bien le même protocole. C'est
   cette sonde qui a fait tomber la première version du tableau ci-dessus.

## Ce que la phase 5 en a fait

`obsia_ui/agents_cli.py` constate, `obsia_ui/providers/acp.py` lance. Deux
modules, jamais de mélange : `agents_cli` ne démarre aucun processus.

**Trois points que le relevé ne fixait pas**, donc choisis ici et dit dans le
module :

1. `prompt_systeme` et `instruction` partent dans **un seul bloc de texte**,
   le corps de l'agent d'abord. ACP n'expose pas de champ « système » distinct
   à cette version, et un envoi de plusieurs blocs n'a pas été observé : on
   n'invente pas une forme qu'on n'a pas vue.
2. **Un tour = un sous-processus**, arrêté à la fin du tour (entrée fermée,
   puis `kill` si l'agent s'attarde). Le garder vivant d'un tour à l'autre
   suppose de tenir sa session ACP et de décider qui l'arrête — ce n'est pas
   nécessaire pour rendre un résultat, et la phase 6 est le bon endroit pour
   trancher.
3. `usage_update` et `available_commands_update` sont **lus et ignorés** :
   ils ne deviennent pas des morceaux. La jauge est la phase 11.

**Ce que `GET /agents-cli` dit**, dans l'ordre `claude`, `opencode`, `vibe` :
`present` et `chemin` (l'agent lui-même), `commande_pont` (toujours su — c'est
la fiche), `chemin_pont` (dit si le pont est **là**), et `pilotable`
(l'agent **et** son pont). Un agent dont le pont manque n'est ni « manquant »
ni « pilotable » : c'est le deuxième état du tableau plus haut, et le seul qui
se répare en installant un outil que le cadrage nomme déjà.

Le `cwd` transmis à `session/new` est **la racine du coffre** ([`Config.chemin_coffre`]).

[`Config.chemin_coffre`]: ../obsia_ui/config.py

Le faux agent de `tests/fake_agent_acp.py` parle **exactement** ce protocole :
ce qui passe contre lui est ce qui a été observé contre un vrai agent. Et il
sait **se comporter mal** sur demande (`FAKE_ACP_PANNE`) : c'est ainsi qu'on
vérifie qu'un agent qui meurt, se tait ou répond une erreur fait échouer le
tour proprement, au lieu d'immobiliser la session.

