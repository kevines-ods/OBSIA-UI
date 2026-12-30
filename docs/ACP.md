# ACP — ce que le protocole est réellement

Relevé le **2026-10-15** en parlant à un agent qui l'implémente, pas en lisant
un souvenir. La source qui fait autorité ici est **`opencode acp`**, interrogé
par six sondes jetables décrites plus bas. Le site
`agentclientprotocol.com` n'était pas joignable depuis cette machine : ce
document dit ce qui a été **observé**, et rien d'autre.

**Sur quelle machine, et pourquoi ça compte.** Tout ce qui suit est relevé sur
**la machine d'hébergement** — la machine où le service tourne,
donc celle dont `detecter()` lit le `PATH` et celle que verra le navigateur du
téléphone par le tailnet. Ce n'est pas un détail de rédaction : `/agents-cli`
répond l'état du `PATH` **de la machine qui exécute l'interface**. Relevé
ailleurs, ce tableau décrirait une autre machine, et l'interface annoncerait
des agents que celle-ci n'a pas — sans que rien n'avertisse que c'est le relevé
qui parle d'ailleurs.

## Qui parle ACP, et qui ne parle pas

Vérifié par `--help` et par une sonde réelle sur chacun **sur la machine d'hébergement** le
2026-10-15. Attention à la dernière colonne : **un pont ACP n'est pas toujours
une sous-commande.**

| agent | installé | son pont ACP | ici |
|---|---|---|---|
| `opencode` | oui | `opencode acp` — une **sous-commande** du même binaire | pont présent |
| `vibe` (Rust TUI) | oui | `vibe-acp` — un **autre binaire** (`vibe --help` ne montre, lui, que `mcp` et `help`) | pont présent |
| `claude` (Claude Code 2.1.282) | oui | `claude-agent-acp` — **nommé par `docs/CADRAGE.md`** (l. 301) | pont **absent** du PATH — pris **à la demande** par `npx` |

**C'est le fait le plus important de cette page.** Le cadrage écrit, à deux
endroits :

- l. 312 : « Les agents en ligne de commande installés parlent **ACP** par un
  pont fourni avec eux : l'interface n'embarque aucun pont et n'adapte aucun
  agent. »
- l. 156 : « **Les piloter n'est pas en dépendre** : elle les convoque comme des
  invités, elle ne s'y installe pas, et **aucun d'eux ne lui est nécessaire** ».

*(Ces deux citations ont remplacé un composite fautif, le 2026-10-15 : la
première était recousue depuis ces deux phrases, et présentée comme une seule.
Le lecteur qui cherchait « aucun de ces agents n'est nécessaire » mot à mot ne
trouvait rien. La règle est de citer, pas d'assembler.)*

C'est vrai — et cela laisse trois états distincts, qu'il ne faut pas confondre :

1. **installé et pilotable** — le pont est là (`opencode`, `vibe`) ;
2. **installé, pont absent du PATH** — l'agent est là, son pont non (`claude`
   ici). L'interface ne l'installe pas, elle le dit. **Mais** cet état se
   dédouble selon qu'il y a ou non de quoi le prendre à la demande (voir la
   section suivante) ;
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
connu** (`Pont(commande, arguments, obtention, replis)`), et on dit
**séparément** si ce pont est là. Les deux erreurs venaient de la même mauvaise
forme — un pont réduit à des arguments, ou à rien du tout.

## Un pont absent n'est pas toujours un pont à installer

Kev a demandé de regarder comment **AionUi** s'en sort, puisque son aioncore
pilote déjà `claude` et `vibe` aujourd'hui. Réponse, lue dans ses migrations :
il ne fabrique **aucun adaptateur**. Il emploie les mêmes ponts publics, et
son installateur les **fait venir** — `npx -y` / `bun x` sur
`@agentclientprotocol/claude-agent-acp` pour `claude` ; pour l'autre, le binaire
`vibe-acp` livré avec `vibe` (ses mots : « *vibe is the interactive TUI and does
not speak ACP. The installer ships a dedicated `vibe-acp` binary that serves the
ACP* »).

La seule chose qu'AionUi a en plus est sa « *direct CLI connection* » pour
`claude` : son propre adaptateur posé sur la CLI de l'agent, qui « ne fait
jamais de poignée de main ACP ». C'est exactement ce que le cadrage refuse
(« l'interface n'embarque aucun pont et n'adapte aucun agent », cadrage l. 312) — et ce n'est
pas nécessaire : **le pont public suffit, à condition de le laisser venir.**

Mesuré le 2026-10-15 **sur la machine d'hébergement**, **sans
rien installer** — au sens strict, et ce mot est précisé plus bas, parce que
`npx` en met une copie en cache :

```
npx -y @agentclientprotocol/claude-agent-acp@0.91.0
→ initialize      : agentInfo {"title":"Claude Agent","version":"0.91.0"}   (9,6 s : le téléchargement)
→ session/new     : sessionId
→ session/prompt  : agent_message_chunk « Bonjour », stopReason « end_turn »
```

9,6 s au tout premier lancement, **1,4 s** ensuite (le paquet est en cache).
D'où trois choses dans le code :

- `Repli(interpreteur, arguments)` dans `agents_cli.py` : le pont **tel qu'on le
  prendrait** quand il n'est pas là. **La version est épinglée** (`VERSION_PONT_CLAUDE`,
  jamais `latest`) — une dépendance qu'on ne choisit pas est une surprise ;
- ce repli n'est **jamais** choisi en lançant quoi que ce soit : la détection ne
  fait que `shutil.which` sur l'interpréteur. Un `GET /agents-cli` qui tirerait
  500 Mo pour savoir si ça marcherait serait une trahison ;
- le pont **installé gagne toujours** : le repli est un secours, jamais un
  détour. Si `claude-agent-acp` est sur le `PATH`, c'est lui qui est lancé.

Rien n'est embarqué pour autant : l'interface ne fait que **nommer** une
commande que la machine exécuterait de toute façon. Elle dit où l'on prend le
pont (`obtention`) et, quand son interpréteur est là, le prend à la demande.

« Elle n'installe rien » se lit au sens strict — rien n'entre dans le `PATH`,
rien n'est déclaré, rien ne survit à un cache vidé — mais **le mot mérite sa
précision, parce que le mécanisme n'est pas exactement le mot** : `npx -y`
*met une copie du paquet en cache* (`~/.npm/_npx/<empreinte>/node_modules`), et
c'est ce cache qui fait passer le premier tour de 9,6 s à 1,4 s. Aucun paquet
n'est choisi ni ajouté par l'interface : elle nomme celui que le cadrage cite
déjà depuis le premier jour. Comme `docs/CADRAGE.md` (l. 301) écrit « n'en
installe aucun », une **précision datée** a été ajoutée à côté de cette ligne
plutôt que de laisser deux textes se contredire.

**Qui publie ce paquet compte aussi, et ça n'est pas dans le numéro** : il vient
de l'**organisation du protocole ACP**, pas d'Anthropic. Ce n'est pas un paquet
anonyme — mais ce n'est pas l'éditeur de l'agent non plus, donc le pont peut
prendre du retard sur Claude Code, et c'est ce risque-là qu'il faut regarder.
Et `0.91.0` **était `latest`** le jour de l'épinglage : l'épinglage protège de
la dérive, pas de la péremption. Le relevé se refait à chaque montée de version
du projet, et cette phrase dit **où et quand** — pour que le numéro ne reste pas
orphelin.

**Relevés** :

- 2026-10-15 — `0.91.0`, `latest` ce jour-là, éprouvée (ci-dessus).
- 2026-12-23 — `0.119.2` (`npm view`). Cause : la 0.91.0 n'annonçait plus les
  modèles du jour (ni Opus 5.6, ni Sonnet 5.6) — la liste vient du pont, pas
  de l'interface. Éprouvée le même jour : `initialize` puis `session/new`, dont
  l'option `model` liste les nouveaux. Deux écarts relevés au passage : le mode
  de permission par défaut annoncé passe de `default` à `auto`, et l'option
  `agent` disparaît au profit de `fast`. En `auto`, claude tranche lui-même ses
  permissions sans toujours les demander à l'interface : elle pose donc
  `default` à l'ouverture (`profil_de_version.MODES_A_IMPOSER`), et rien ne part
  si le pont ne l'annonce pas ou le refuse (`tests/test_mode_claude.py`). Le cache du bac
  (`obsia_ui/cache_npm.py`) ne tient plus une entrée d'une autre version pour
  chaude : la montée repréchauffe, le binaire d'avant ne sert plus.

Un corollaire, et c'est un défaut trouvé avant d'exister : la poignée de main
d'un pont pris à la demande **n'est pas une poignée de main**, c'est un
téléchargement. Le délai ordinaire de 15 s aurait annoncé « l'agent n'a rien
dit » au bout de 15 s alors qu'il téléchargeait — la même faute que celle
corrigée sur les demandes de l'agent, un faux diagnostic qui accuse le
mauvais camp. Il a donc son propre délai
(`DELAI_POIGNEE_DE_MAIN_A_LA_DEMANDE = 120 s`), large parce qu'il ne se paie
que si l'agent ne répond jamais.

## Le transport

JSON-RPC 2.0, **un objet JSON par ligne**, sur l'entrée et la sortie standard
du sous-processus. Pas de trame de longueur, pas de séparateur nul : une ligne
= un message. Le serveur (nous) écrit sur `stdin`, lit sur `stdout` ; `stderr`
est pour les journaux de l'agent — **gardé et cité**, pas jeté (voir le
cinquième point plus bas).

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

### Une arobase collée à un chemin joint le fichier

Mesuré le 2026-12-28 par les vrais ponts, avec un fichier témoin cité dans le
message et aucun outil appelé, donc ni carte ni juge :

| Agent | Fichier hors du dossier de travail | Dans le dossier | Réglage pour couper |
| --- | --- | --- | --- |
| claude 2.1.282, 2.1.300, 2.1.355 | joint | non mesuré | `CLAUDE_CODE_DISABLE_FILE_MENTIONS`, dès 2.1.299 |
| vibe | texte : non ; image : oui (lu dans son code) | joint | aucun |
| opencode | non | non | sans objet |

L'interface coupe la mention dans tout ce qu'elle envoie (`obsia_ui/mentions.py`) :
une espace est glissée après l'arobase. Elle pose aussi le réglage de claude.
L'agent ouvre le fichier par ses outils s'il en a besoin, et cet appel est jugé.
Un nom relatif n'est coupé que s'il existe, pour laisser `@dataclass` intact.

### Où l'agent travaille, et où il ne travaille pas

`cwd` de `session/new` est le **dossier de travail de l'agent** : c'est lui qui
décide de ce que l'agent voit du coffre.

**Il vaut la racine du coffre, et rien d'autre.** Ce n'est pas un réglage de
commodité : les harness chargent le cerveau d'OBSIA — `CLAUDE.md`, `AGENTS.md`,
donc le contrat et les index — en **remontant la hiérarchie depuis le dossier de
travail**. Un `cwd` plus bas ne prive pas seulement l'agent du reste du coffre,
il le prive de son contrat, et en fait un agent non conforme.

La phase 7 a essayé de restreindre ce dossier au chantier en cours, en croyant
que l'US-4 (« ne jamais avoir à désigner un dossier de travail ») le demandait.
L'US-4 porte en réalité sur le **geste de l'utilisateur** : c'est l'interface qui
doit trouver le dossier seule, pas l'agent qui doit travailler plus étroit. Le
choix a été corrigé, et `tests/test_chantiers.py` le garde : il vérifie
que le dossier de travail est celui qui porte `CLAUDE.md`, et qu'il n'est jamais
celui du chantier.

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

**`content` a deux formes, et les deux arrivent.** Le protocole le laisse être
**un bloc** (`{"type":"text","text":…}`) ou une **liste de blocs** — et c'est la
seconde qu'un vrai `claude` a envoyée le jour où il a été lancé pour de bon,
mêlant un bloc qui n'est pas du texte et le texte de sa réponse. Le client ne
connaissait que la première : supposer l'autre faisait lever un `AttributeError`
**dans le fil qui portait le tour**, donc le tour ne revenait **jamais** et rien
ne le disait. Les deux formes sont lues maintenant, et les blocs qui ne sont pas
du texte sont laissés de côté **sans emporter le tour**.

*La leçon vaut au-delà de ce champ* : une forme qu'on ne connaît pas se laisse
de côté, elle ne tue pas un tour. Et un tour qui ne revient pas est un échec
**muet** — le pire des échecs, parce qu'il n'y a rien à lire.

`usage` et `usage_update` **sortent du périmètre de la phase 5** — notés ici
pour que la phase 11 n'ait pas à les redécouvrir.

## Ce que ça change dans le plan

- **Phase 5** n'a besoin que des trois appels et des deux premiers flux.
- **Phase 6** (l'écriture appartient à l'agent) touche `session/request_permission`,
  **relevé depuis** — voir la section suivante.
- **Phase 11** prendra `usage_update` pour la jauge plutôt que de la calculer.

## `session/request_permission` — relevé le 2026-10-15

Cette section n'existait pas : la demande de permission était le seul appel du
protocole que le client **devinait**. Ici on ne devine plus, on a mesuré — deux
tours dans un bac à sable jetable, contre un vrai agent (le repli `claude` sous
sa version épinglée), dont les deux issues ont été observées de bout en bout.
Rien n'est repris d'une spécification : ce qui suit est ce que l'agent a envoyé.

**La demande** est une requête JSON-RPC ordinaire — elle porte `method` **et**
`id`, donc elle **attend une réponse** :

```json
{"jsonrpc": "2.0", "id": 0, "method": "session/request_permission",
 "params": {
   "sessionId": "…",
   "toolCall": {
     "toolCallId": "toolu_…", "name": "Write", "status": "pending",
     "title": "Write cible.txt", "kind": "edit",
     "rawInput": {"file_path": "/tmp/…/cible.txt", "content": "bonjour"},
     "content": [{"type": "diff", "path": "/tmp/…/cible.txt",
                  "oldText": null, "newText": "bonjour"}],
     "locations": [{"path": "/tmp/…/cible.txt"}]},
   "options": [
     {"optionId": "allow-once",         "name": "Yes",                              "kind": "allow_once"},
     {"optionId": "allow-with-updates", "name": "Yes, allow all edits during this session", "kind": "allow_always"},
     {"optionId": "reject",             "name": "No",                               "kind": "reject_once"}]}}
```

Trois choses à retenir, et l'ordre compte :

1. **Le chemin est dans `toolCall`**, pas dans les `options` — et il y en a
   **deux** sources : `locations[].path` (la bonne) et `rawInput.file_path` (celle
   que cet agent-là a réellement remplie). `kind: "edit"` dit qu'il s'agit d'une
   écriture. C'est là que le serveur applique la règle des zones : la demande
   est une **prétention** du modèle, pas un droit (`permissions.chemin_autorise`).
2. **Les options sont offertes par l'agent** — on ne fabrique pas d'`optionId`.
   L'agent en propose trois, dont un accord **large** (`allow_always`, « toute la
   session ») : le client choisit l'accord le **plus étroit**, une écriture à la
   fois. **Et il ne se fie pas à l'ordre reçu.** L'agent ci-dessus offre
   `allow-once` en premier, mais rien ne le lui impose : prendre la première
   option « allow » ferait accorder, d'un seul clic, une permission valable pour
   **toute la session** — l'étendue de ce qu'on accorde serait alors décidée par
   l'agent, pas par celui qui accorde. Le client cherche donc **explicitement**
   `allow_once`. *(Relevé à la relecture du contradicteur sur la PR #28 : le code
   affirmait ce choix sans le tenir, il prenait la première option venue. La
   sonde ne l'avait pas vu parce que l'agent réel a offert `allow_once` en tête
   ce jour-là ; l'épreuve fait désormais offrir `allow_always` **en premier**, et
   vérifie l'option réellement transmise.)*
3. **`content` porte le diff** de ce qui sera écrit : de quoi montrer sur pièces
   avant d'accorder, sans jamais écrire soi-même.

**La réponse** est un résultat, et les deux issues ont été mesurées :

| Ce qu'on répond | Ce que l'agent fait |
| --- | --- |
| `{"outcome": {"outcome": "selected", "optionId": "allow-once"}}` | il **écrit lui-même** le fichier, puis continue son tour |
| `{"outcome": {"outcome": "selected", "optionId": "reject"}}` | l'outil passe à `failed`, `rawOutput` = *« User refused permission to run tool »* ; **rien n'est écrit**, le tour continue |
| `{"outcome": {"outcome": "cancelled"}}` | l'outil passe à `failed` (*« Tool use aborted »*), **rien n'est écrit**, le tour continue |

Le troisième cas est le repli : il sert quand l'agent n'offre aucune option du
genre demandé, ou quand personne n'a tranché. Les trois ont été vus, aucun n'est
supposé. L'agent ne peut donc pas savoir, pendant son tour, que sa demande a
**expiré** : l'interface le lui dit au message suivant (2026-12-29).

**Ce que ça a appris au-delà du protocole.** *(1)* L'écriture est bien celle de
l'agent : après l'accord, le fichier apparaît dans le bac à sable **sans que le
client ait ouvert quoi que ce soit** — c'est la démonstration d'US-14, et c'est
pourquoi la vérification du projet fait écrire le faux agent lui-même : une
épreuve où l'écriture viendrait du serveur passerait sans rien prouver. *(2)* La
demande arrive **pendant** le tour, sur le même fil : le client doit donc
répondre depuis un autre fil que celui qui lit — sinon il s'attend lui-même.
*(3)* Un agent en **mode lecture seule** (l'autre pont installé, par défaut) n'a
jamais rien demandé : il a refusé d'écrire sans même poser la question. La
permission n'est pas un chemin qu'on peut supposer exister parce que l'outil
existe.

**Limite connue, écrite pour ne pas être découverte en production.** La règle des
zones porte sur les **chemins de fichiers annoncés**. Un agent peut demander à
*exécuter* un programme (`kind` d'exécution) : il n'annonce alors aucun chemin,
et rien n'est vérifié. Ce que cette porte contrôle, c'est l'écriture de fichier,
pas l'exécution. Le combler demanderait une autre règle que celles du contrat —
ce n'est pas le sujet de la phase 6, et le dire vaut mieux que le laisser croire.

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
5. `probe_claude_bridge.py` — `initialize` seul sur
   `npx -y @agentclientprotocol/claude-agent-acp@<VERSION_PONT_CLAUDE>`, **sans l'installer** :
   elle a montré la poignée de main en 9,6 s (le téléchargement).
6. `probe_claude_turn.py` — `initialize` + `session/new` + un vrai
   `session/prompt` par ce même repli, pour savoir si « à la demande » veut
   seulement dire « ça démarre » ou « ça travaille ». Réponse : ça travaille.
7. Trois sondes de plus, écrites pour cette passe : l'**interface vivante**
   (le serveur, un vrai tour par agent, lu par l'API HTTP), le **fournisseur en
   cours de processus** (avec le vrai corps d'agent, donc le chemin exact de
   `server.py`), et le **pont seul** (le même tour en direct, pour séparer ce
   qui vient du pont de ce qui vient de l'interface). C'est en comparant les
   trois que le défaut a été localisé : le pont répondait en 5,8 s, le
   fournisseur en 6,2 s, et l'interface **jamais** — l'écart désignait le fil
   du tour, pas le protocole.
8. `probe_permission.py` — écrite pour la **phase 6**, et la première à ne pas
   s'arrêter à la poignée de main : `initialize` + `session/new` +
   `session/prompt`, mais l'invite demande à l'agent d'**écrire un fichier** dans
   un bac à sable jetable. C'est ce qui a fait apparaître
   `session/request_permission`, et la sonde rejoue l'issue qu'on lui demande
   (`selected`/`reject`/`cancelled`/erreur/silence) pour observer la suite. Trois
   exécutions ont suffi : l'accord, le refus, et — pour rien laisser supposer —
   l'état du fichier après chaque issue. Un agent **en mode lecture seule** a
   aussi été essayé le premier : il n'a rien demandé du tout, ce qui est une
   leçon en soi (cf. ci-dessus).

## Ce que la phase 5 en a fait

`obsia_ui/agents_cli.py` constate, `obsia_ui/providers/acp.py` lance. Deux
modules, jamais de mélange : `agents_cli` ne démarre aucun processus.

**Cinq points que le relevé ne fixait pas**, donc choisis ici et dit dans le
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
4. La poignée de main d'un pont pris **à la demande** a son **propre délai**
   (`DELAI_POIGNEE_DE_MAIN_A_LA_DEMANDE = 120 s`, contre 15 s pour un pont
   installé) : elle inclut un téléchargement, et un téléchargement de 9,6 s
   n'est pas un silence. L'annoncer comme tel accuserait l'agent d'un retard
   qui n'est pas le sien.
5. **La sortie d'erreur du pont est gardée, pas jetée.** Elle ne se mêle jamais
   au JSON-RPC, qui vit sur la sortie standard : rien ne s'y perd, donc rien ne
   justifiait de l'envoyer au néant. C'est pourtant là qu'un pont pris à la
   demande écrit sa **vraie raison d'échouer** — `npm error ENOTFOUND` quand le
   registre est injoignable, `EACCES` quand le cache est inaccessible — et un
   pont qui meurt sans avoir parlé ACP ressemble, vu du dialogue, à un agent
   muet. La jeter, c'était accuser l'agent d'un silence qui n'est pas le sien :
   la **troisième** fois que ce module aurait commis cette faute, et la première
   qu'un relecteur la voit avant qu'elle soit écrite. L'échec cite maintenant
   les dernières lignes de la sortie d'erreur, et un critère l'éprouve avec un
   faux interpréteur qui échoue en s'expliquant.
6. **Un tour revient toujours.** Le fil qui porte un tour est un **démon** :
   personne ne l'attend, et une exception qu'on ne rattrape pas le tue en
   silence — le tour reste alors « en cours » pour toujours, sans erreur à
   montrer. C'est arrivé exactement une fois, et c'est ce qui a fait trouver le
   défaut du point précédent : le `content` en liste levait un
   `AttributeError` **dans ce fil**, le tour ne revenait jamais, et l'interface
   n'en disait pas un mot. Le défaut est corrigé à la source ; le filet
   (`except Exception` dans `server.py`, qui termine le tour avec une erreur qui
   dit d'où ça vient) est là pour que le prochain ne se paie pas en attente
   muette. Les deux sont éprouvés par un critère.

## Ce qu'un vrai agent a appris au code

Les huit suites et les critères ne suffisaient pas : le défaut le plus grave de
cette phase n'a été trouvé qu'en **lançant l'agent pour de bon**, avec le corps
d'agent réel et le coffre comme dossier de travail.

- **`claude`, par l'interface vivante** : 10,0 s pour un tour, réponse reçue —
  et sa réponse dit pourquoi elle est brève : *« la commande a été bloquée : le
  client ne prend pas encore en charge le type de question
  `RequestPermission` »*. C'était **exactement** le sujet de la phase 6 : la
  phase 5 se comportait comme prévu (elle ne laissait pas l'agent sans réponse,
  son tour revenait, rien ne se perdait), mais l'interface ne savait pas encore
  ce que la question demandait. Depuis la phase 6, elle le sait : la question
  part à l'écran, l'utilisateur tranche, et la décision revient à l'agent dans
  **son** vocabulaire (`optionId`).
- **`opencode`, pourtant installé, n'a jamais rien demandé** : en mode lecture
  seule par défaut, il a refusé d'écrire *sans poser la question*. Deux ponts,
  deux comportements — c'est pourquoi la phase 6 a été relevée sur celui qui
  demande, et pourquoi le comportement de l'autre est écrit ici.
- **Avant la correction de `content` en liste, ce même tour ne revenait
  jamais** : plus de 300 s, aucune erreur, une attente sans fin. C'est la
  différence entre « ça n'a pas marché » et « personne ne saura jamais ce qui
  s'est passé ».
- `opencode` et `vibe` répondent aussi par l'interface vivante (23,1 s et 7,5 s
  sur les mêmes tours), et la sonde directe du pont de `claude` confirme la
  mesure du point 6 de la liste des sondes : **5,8 s** pour la même poignée de
  main, réponse comprise.

**Ce que `GET /agents-cli` dit**, dans l'ordre `claude`, `opencode`, `vibe` :
`present` et `chemin` (l'agent lui-même), `commande_pont` (toujours su — c'est
la fiche), `chemin_pont` (dit si le pont est **là**), **`mode_pont`** (`"installé"`,
`"à la demande"`, ou nul), **`commande_lancee`** (l'argv exact qui serait
exécuté — ce n'est ni le nom de l'agent ni toujours celui du pont), `pilotable`
(l'agent **et** un pont, installé ou pris à la demande), et `obtention`
(seulement quand il manque — c'est là que ça sert). Un agent dont le pont manque
n'est ni « manquant » ni « pilotable » : c'est le deuxième état du tableau plus
haut, le seul qui se répare en installant un outil que le cadrage nomme déjà —
et qui devient **pilotable sans rien installer** dès qu'un interpréteur peut le
prendre à la demande.

Le `cwd` transmis à `session/new` est **la racine du coffre** ([`Config.chemin_coffre`]).

[`Config.chemin_coffre`]: ../obsia_ui/config.py

Le faux agent de `tests/fake_agent_acp.py` parle **exactement** ce protocole :
ce qui passe contre lui est ce qui a été observé contre un vrai agent. Et il
sait **se comporter mal** sur demande (`FAKE_ACP_PANNE`) : c'est ainsi qu'on
vérifie qu'un agent qui meurt, se tait ou répond une erreur fait échouer le
tour proprement, au lieu d'immobiliser la session.

