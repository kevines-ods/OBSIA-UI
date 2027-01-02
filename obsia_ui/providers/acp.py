"""Fournisseur ACP — piloter un agent en ligne de commande (Phase 5, US-31).

L'interface est **cliente** ACP : elle lance le **pont** de l'agent en
sous-processus, lui parle le protocole relevé dans `docs/ACP.md` (JSON-RPC
2.0, un objet JSON par ligne sur stdin/stdout), et rend ce qu'il dit.

Le pont n'est pas toujours l'agent lui-même : `opencode acp` est une
sous-commande, `vibe-acp` est un **autre binaire**. C'est la fiche de
`obsia_ui/agents_cli.py` qui le dit, et ce module ne fait que la suivre.

Il n'est pas toujours **installé** non plus : quand le pont manque mais que son
interpréteur est là, l'interface le prend **à la demande** — `npx -y` sur le
paquet que `docs/CADRAGE.md` nomme, version épinglée. C'est la route d'aioncore,
relevée le 2026-10-15 : personne n'écrit d'adaptateur, on prend le pont public.
Rien n'est embarqué — l'interface nomme une commande que la machine exécuterait
de toute façon — et le pont **installé gagne toujours** sur ce repli. « Rien
n'est installé » se lit au sens strict : `npx -y` **met le paquet en cache**
(`~/.npm/_npx/<empreinte>/node_modules`) le temps de le servir. Rien n'est
déclaré, rien n'entre dans le `PATH`, rien ne survit à un cache vidé — mais le
mot est dit ici plutôt que supposé, parce que `docs/CADRAGE.md` écrit « n'en
installe aucun » et que deux textes qui se contredisent valent moins qu'un seul
qui précise.

Elle n'annonce **aucune** capacité de système de fichiers, ni en lecture ni en
écriture : les clés `readTextFile`/`writeTextFile` de `clientCapabilities`
sont à `False`. C'est l'agent qui agit, avec ses propres outils — l'interface
n'écrit rien et ne demande rien à écrire.

**Phase 6 (US-14)** : quand l'agent veut agir, il **demande**
(`session/request_permission`), le fil transmet la question à l'écran, et la
décision repart vers l'agent — dans **son** vocabulaire (`optionId`), traduite
par `_resultat_de_permission` ci-dessous. L'interface ne transmet qu'un accord
ou un refus ; c'est l'agent qui écrit. La forme de la demande et celle de la
réponse ne sont pas déduites : elles sont relevées dans `docs/ACP.md`, sur un
vrai agent, et la sonde a montré les deux issues — accordé, l'agent écrit
lui-même le fichier ; refusé, il rapporte « User refused permission to run
tool » et **rien n'est écrit**.

Cinq points que le relevé ne fixait pas, donc **choisis** et dits ici :

  - `prompt_systeme` et `instruction` partent dans **un seul** bloc de texte,
    corps de l'agent d'abord : ACP n'expose pas de champ « système » distinct
    à cette version, et un tableau de plusieurs blocs n'a pas été observé ;
  - **un tour = un sous-processus**, arrêté à la fin du tour. Garder l'agent
    vivant d'un tour à l'autre suppose de tenir sa session ACP et son cycle
    de vie — et surtout de décider qui l'arrête. Ce n'est pas nécessaire pour
    rendre un résultat, et ce n'est pas le sujet de la phase 5 ;
  - les morceaux de type `usage_update` (l'usage du contexte, qui nourrira la
    jauge de la phase 11) sont **ignorés** pour l'instant : ils sont lus, pas
    traduits. `available_commands_update` l'est aussi ;
  - un pont pris **à la demande** a son propre délai de poignée de main
    (`DELAI_POIGNEE_DE_MAIN_A_LA_DEMANDE`) : le premier lancement télécharge, et
    un téléchargement de 9,6 s mesurés n'est pas un silence. Voir le message
    comme un silence reviendrait à **accuser l'agent d'un retard qui n'est pas
    le sien** — la même faute que celle corrigée sur les demandes de l'agent ;
  - la **sortie d'erreur du pont est gardée**, pas jetée. Elle ne se mêle jamais
    au JSON-RPC (qui vit sur la sortie standard), et c'est elle qui porte la
    vraie raison quand un pont à la demande échoue — `npm error ENOTFOUND` si le
    registre est injoignable, `EACCES` si le cache est inaccessible. La jeter,
    c'est accuser l'agent d'un silence qui est en fait une erreur réseau : la
    troisième fois que ce module aurait commis la même faute.

Bibliothèque standard uniquement, comme les deux autres fournisseurs.
"""

from __future__ import annotations

import collections
import contextlib
import json
import os
import queue
import subprocess
import threading
from typing import Callable, FrozenSet, Iterator, Optional

from .. import agents_cli, bac as module_bac, isolation, mcp as module_mcp, mentions, profil_de_version, sous_agents as module_sous_agents
from .base import Fournisseur, FournisseurInjoignable, FournisseurMalConfigure, Morceau

#: La poignée de main (`initialize`, `session/new`) est locale et rapide ; une
#: minute de silence y serait déjà un blocage.
DELAI_POIGNEE_DE_MAIN = 15.0

#: Sauf quand le pont se prend **à la demande** : là, la première poignée de
#: main télécharge le paquet. Mesuré le 2026-10-15 : 9,6 s au premier
#: lancement, 1,4 s ensuite. Un téléchargement qui dure n'est pas un silence,
#: et l'annoncer comme tel accuserait l'agent d'un retard qui n'est pas le
#: sien. Le délai large ne coûte rien quand tout va bien : il ne se paie que
#: si l'agent ne répond jamais.
DELAI_POIGNEE_DE_MAIN_A_LA_DEMANDE = 120.0

#: Un tour, lui, travaille : il lit, il écrit, il appelle des outils. On lui
#: laisse du temps, mais pas l'éternité — un agent figé ne doit pas immobiliser
#: la session pour toujours.
DELAI_REPONSE = 300.0

#: opencode rend la main sur `session/new` une fois ses serveurs MCP connectés, mais un court
#: instant **avant** de montrer leurs outils au modèle, sans rien annoncer. Mesuré le 2027-01-02
#: (v2.0.32, recherche web) : outil vu 1 fois sur 3 sans attente, 5 sur 5 après une seconde,
#: serveur lent compris. Payé une fois, à l'ouverture, et seulement si des outils sont cochés.
ATTENTE_OUTILS_OPENCODE = 1.0


#: Ce que tout agent reçoit du serveur (2026-12-25) : de quoi tourner sur le
#: système, jamais un secret. La base est celle du bac ; s'y ajoutent l'identité
#: du compte, le bus de session (`systemctl --user`), le chemin du coffre et ce
#: sans quoi un programme ne démarre pas sous Windows.
ENV_COMMUNES = module_bac.ENV_GARDEES | {
    "USER", "LOGNAME", "SHELL", "TZ", "COLORTERM", "DBUS_SESSION_BUS_ADDRESS", "OBSIA_VAULT_PATH",
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "USERNAME",
    "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
}

#: Ce que chaque agent reçoit en plus : la connexion à son propre fournisseur et
#: l'emplacement de sa configuration. Jamais celles d'un autre agent.
ENV_PAR_AGENT: dict[str, frozenset[str]] = {
    "claude": frozenset({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                         "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"}),
    "vibe": frozenset({"MISTRAL_API_KEY", "VIBE_HOME"}),
    "opencode": frozenset({"OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"}),
}

#: Le réglage qui en ajoute : des noms séparés par des virgules, `PREFIXE_*` admis.
REGLAGE_ENV_AGENTS = "OBSIA_UI_ENV_AGENTS"


def _ajoutee_par_reglage(nom: str) -> bool:
    """`nom` est-il listé dans `OBSIA_UI_ENV_AGENTS` ? Un `*` seul n'ouvre rien :
    il rétablirait la transmission de tout l'environnement."""
    for motif in os.environ.get(REGLAGE_ENV_AGENTS, "").split(","):
        motif = motif.strip()
        prefixe = motif[:-1] if motif.endswith("*") else ""
        if motif and (nom == motif or (prefixe and nom.startswith(prefixe))):
            return True
    return False


def environnement_de_l_agent(supplement: Optional[dict] = None, agent: str = "") -> dict[str, str]:
    """L'environnement d'un agent lancé : une liste **permise**, pas celui du
    serveur moins quelques noms (2026-12-25). Le serveur porte les secrets du
    fichier commun, sans rapport avec l'agent, qui les lisait par `printenv`.
    Jamais un réglage de l'interface (`OBSIA_UI_*`), même listé : son jeton
    laisserait l'agent accepter ses propres demandes et monter son niveau."""
    permises = ENV_COMMUNES | ENV_PAR_AGENT.get(agent, frozenset())
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("OBSIA_UI_") and (k in permises or _ajoutee_par_reglage(k))}
    # Une configuration en ligne déjà présente dans le shell (OPENCODE_CONFIG_CONTENT
    # de l'opérateur) est fusionnée par clé, pas écrasée en bloc par le supplément.
    return profil_de_version.fusionner_environnement(env, supplement or {})


def _option_de(genre: str, options: list, une_seule_fois: bool = False) -> Optional[str]:
    """L'`optionId` que l'agent a lui-même offert pour ce genre de décision.

    On ne **fabrique** pas d'identifiant : on prend celui de la liste reçue.
    Relevé le 2026-10-15 (docs/ACP.md) : un vrai agent offre
    `allow-once` (`allow_once`), `allow-with-updates` (`allow_always`) et
    `reject` (`reject_once`). Les deux issues ont été mesurées de bout en bout —
    l'accord a écrit le fichier, le refus a fait échouer l'outil avec
    « User refused permission to run tool », sans rien écrire.

    **L'ordre de la liste ne fait pas foi.** On cherche explicitement l'option
    la plus étroite — `<genre>_once` — **avant** toute autre du même genre
    (`<genre>_always`, …), au lieu de prendre la première qui commence par le
    genre. Sans cela, un agent qui liste `allow_always` en premier ferait
    accorder, d'un seul clic, une permission valable pour toute la session. Le
    tiret et le souligné sont traités pareil (`allow-once` comme `allow_once`).

    `une_seule_fois` ferme la porte restante : dans la **voie déléguée**, nul ne
    clique, et un `allow_always` vaudrait laissez-passer pour toute la session
    au nom d'un sous-agent. Seul un accord valable pour *cette* demande est
    donc accepté ; si l'agent n'en offre pas, on rend `None` et le pont répondra
    `cancelled` — un refus, jamais un accord par défaut.
    """
    offertes = [option for option in options if isinstance(option, dict)]

    def _identifiant(option: dict) -> Optional[str]:
        identifiant = option.get("optionId")
        return identifiant if isinstance(identifiant, str) and identifiant else None

    etroite = f"{genre}_once"
    for option in offertes:
        if str(option.get("kind", "")).replace("-", "_") == etroite:
            identifiant = _identifiant(option)
            if identifiant is not None:
                return identifiant
    if une_seule_fois:
        return None
    for option in offertes:
        if str(option.get("kind", "")).replace("-", "_").startswith(genre):
            identifiant = _identifiant(option)
            if identifiant is not None:
                return identifiant
    return None


def _resultat_de_permission(
    demande: dict, decider: Optional[Callable[[dict], Optional[bool]]],
    une_seule_fois: bool = False,
) -> dict:
    """Traduit la décision de l'interface en résultat ACP.

    Le vocabulaire des deux côtés n'est pas le même : l'interface dit « accepté »
    ou « refusé », l'agent attend un `optionId` **de sa liste**. C'est ici, et
    nulle part ailleurs, que les deux se rejoignent — pas dans l'écran, pas dans
    le fil.

    Quand l'agent n'offre pas d'option du genre voulu (accord sans `allow_*`,
    refus sans `reject_*`), on rend `cancelled` : c'est la forme relevée pour
    dire « pas d'accord », et elle vaut mieux qu'un identifiant inventé que
    l'agent ne saurait pas lire.
    """
    options = demande.get("options") if isinstance(demande, dict) else None
    if not isinstance(options, list):
        options = []
    if une_seule_fois and _option_de("allow", options, une_seule_fois=True) is None:
        # L'agent n'offre aucun accord **ponctuel** : le seul accord possible
        # serait un laissez-passer de session. On refuse avant de déranger la
        # personne — T3b ne montre pas une carte qu'elle ne pourrait pas
        # honorer sans donner plus que ce qu'elle croit donner.
        return {"outcome": {"outcome": "cancelled"}}
    accepte = decider(demande) if decider is not None else None
    if accepte is True:
        identifiant = _option_de("allow", options, une_seule_fois=une_seule_fois)
    elif accepte is False:
        identifiant = _option_de("reject", options)
    else:
        identifiant = None  # personne n'a tranché, ou l'interface est absente
    if identifiant is None:
        return {"outcome": {"outcome": "cancelled"}}
    return {"outcome": {"outcome": "selected", "optionId": identifiant}}



def option_d_effort(options) -> Optional[dict]:
    """L'option de catégorie « thought_level », ou `None` : `{"id", "valeurs"}`
    (phase 21, tranche B — forme lue dans la source du pont de claude)."""
    if not isinstance(options, list):
        return None
    for option in options:
        if isinstance(option, dict) and option.get("category") == "thought_level" and option.get("id"):
            valeurs = []
            for entree in option.get("options") or []:
                groupe = entree.get("options") if isinstance(entree, dict) else None
                for v in groupe if isinstance(groupe, list) else [entree]:
                    if isinstance(v, dict) and isinstance(v.get("value"), str):
                        valeurs.append(v["value"])
            return {"id": option["id"], "valeurs": valeurs}
    return None


def option_de_modele(options) -> Optional[dict]:
    """L'option de catégorie « model » parmi les `configOptions` d'une
    session, ou `None` si le pont n'en expose pas : `{"id", "defaut",
    "modeles"}`. Les valeurs peuvent venir **groupées** (le protocole le
    permet) : elles sont mises à plat, dans l'ordre du pont."""
    if not isinstance(options, list):
        return None
    for option in options:
        if not isinstance(option, dict) or option.get("category") != "model" or not option.get("id"):
            continue
        valeurs: list[str] = []
        for entree in option.get("options") or []:
            if not isinstance(entree, dict):
                continue
            groupe = entree.get("options")
            for v in groupe if isinstance(groupe, list) else [entree]:
                if isinstance(v, dict) and isinstance(v.get("value"), str):
                    valeurs.append(v["value"])
        return {"id": option["id"], "defaut": str(option.get("currentValue") or ""), "modeles": valeurs}
    return None


class AcpProvider(Fournisseur):
    """Lance `nom_agent` et lui fait tenir un tour par ACP."""

    def __init__(
        self,
        nom_agent: str,
        dossier_travail: Optional[str] = None,
        demander_permission: Optional[Callable[[dict], Optional[bool]]] = None,
        serveurs_mcp: Optional[list[dict]] = None,
        modele_outil: str = "",
        environnement: Optional[dict[str, str]] = None,
        effort: str = "normal",
        noter_effort: Optional[Callable[[list[str]], None]] = None,
        outil: str = "",
        une_seule_fois: bool = False,
        delai_reponse: Optional[float] = None,
        # Bac à sable (2026-11-15) : ces deux réglages ne sont passés que par la
        # voie déléguée. Sans `imposer_mode`, le profil de l'outil décide.
        imposer_mode: str = "",
        bac: Optional[dict] = None,
        # Cache permanent du pont claude (2026-11-16) : binaire extrait du
        # cache préchauffé, lancé **à la place** de l'interpréteur à la
        # demande — mesuré, npx revalide son packument au registre à chaque
        # lancement, `--offline` compris ; le binaire extrait ne le joint
        # plus du tout. Vide : le repli habituel (`npx -y …`).
        argv_pont: Optional[list] = None,
        # Isolation (2026-12-25) : l'agent part sous un autre utilisateur Linux,
        # par le lanceur. Ses murs, s'il en a, sont alors dressés de l'autre côté.
        isolement: Optional[isolation.Lancement] = None,
    ):
        try:
            agent = agents_cli.trouver(nom_agent)
        except agents_cli.AgentInconnu as exc:
            # levée AVANT toute tentative de lancement (Phase 2) : on refuse de
            # lancer un binaire dont on ne sait rien
            raise FournisseurMalConfigure(str(exc)) from exc

        if not agent.present:
            raise FournisseurMalConfigure(
                f"L'agent « {nom_agent} » n'est pas installé sur cette machine : "
                f"rien de ce nom sur le PATH. GET /agents-cli dit lesquels le sont."
            )
        if not agent.pilotable:
            raise FournisseurMalConfigure(
                f"L'agent « {nom_agent} » est installé, mais rien ne peut le "
                f"piloter : son pont ACP « {agent.pont.commande} » n'est pas sur "
                f"le PATH, et aucun interpréteur à la demande (`npx`, `bun x`) "
                f"n'est là pour le prendre. GET /agents-cli dit lesquels se "
                f"pilotent."
            )

        self.nom = nom_agent
        self.isolement = isolement
        #: Les noms par lesquels **ce** harness délègue de lui-même — lus dans
        #: `profil_de_version`, jamais écrits ici (T1). Vide : on ne sait pas,
        #: donc rien ne se marque.
        self.delegations_natives = profil_de_version.delegations_natives(outil)
        #: Ajouté à l'environnement du pont (phase 21) : la coupure des MCP
        #: propres d'opencode passe par là, pas par le protocole. T4 : la
        #: barrière de la voie native y est posée aussi, au seul endroit où
        #: tous les ponts passent — session principale comme sous-agent.
        self.environnement = profil_de_version.barriere_environnement(
            outil, dict(environnement or {}))
        if nom_agent == "claude":
            self.environnement.update(mentions.REGLAGE_CLAUDE)
        #: Phase 21, tranche B : le niveau demandé, et à qui dire ce que le
        #: pont expose — pour que le panneau sache, sans deviner.
        self.effort = effort
        self.noter_effort = noter_effort
        #: Voie déléguée : personne ne clique derrière `demander_permission`.
        #: N'accepter qu'un accord valable pour cette demande (`*_once`) y évite
        #: qu'un `allow_always` devienne un laissez-passer de session.
        self.une_seule_fois = une_seule_fois
        # Bac à sable (décision 2026-11-15), voie déléguée seulement :
        #: Le mode de l'appelant, sinon celui du profil (claude : `default`),
        #: posé dans les conversations aussi.
        #: `imposer_mode` — vibe écrit sans demander en `accept-edits`, et ses
        #: demandes de permission n'existent qu'en mode « ask » ; le mode se
        #: pose à l'ouverture (`session/set_mode`) et se **vérifie** par les
        #: modes que le pont annonce, car vibe accepte un mode inconnu en
        #: silence (mesuré le 2026-11-14) — non annoncé, non vérifiable, pas de
        #: départ.
        self.imposer_mode = (imposer_mode or "").strip() or profil_de_version.mode_a_imposer(outil)
        #: `bac` — les murs de bubblewrap : `racine` du coffre (lecture
        #: seule), `ouvert` (le seul dossier inscriptible), et le reste le
        #: module `obsia_ui.bac` le sait. `None` : pas de bac (conversation).
        self.bac = dict(bac) if isinstance(bac, dict) else None
        #: Les `tool_call` vus passer (notification `session/update`), par
        #: `toolCallId` : la demande de vibe ne porte que `toolCallId` (mesuré
        #: le 2026-11-14) — le genre et le chemin s'y recoupent.
        self._appels: dict[str, dict] = {}
        self._options = None
        #: Le pont n'est pas toujours installé : quand l'interpréteur va le
        #: chercher, la poignée de main inclut un téléchargement (docs/ACP.md).
        self.a_la_demande = agent.mode_pont == "à la demande"
        self.delai_poignee = (
            DELAI_POIGNEE_DE_MAIN_A_LA_DEMANDE if self.a_la_demande else DELAI_POIGNEE_DE_MAIN
        )
        #: Le silence toléré pendant un tour, réglé par
        #: `OBSIA_UI_DELAI_REPONSE` (lu dans `config.py`) ; `None` = la constante
        #: du pont. Gardé distinct pour que la propriété ci-dessous retombe sur
        #: la constante **à chaque attente** — c'est ce qui permet au pont muet
        #: des tests de raccourcir `DELAI_REPONSE` en cours de tour.
        self._delai_reponse = delai_reponse
        #: Ce qu'on lance : **le pont**, qui n'est pas toujours l'agent. Pour
        #: `vibe`, c'est `vibe-acp`, un autre binaire ; pour `claude` sans son
        #: pont, c'est l'interpréteur qui va le prendre (docs/ACP.md).
        self.commande, *self.arguments = agent.commande_lancee
        # Cache permanent (2026-11-16) : le binaire extrait écrase argv du
        # pont — même binaire que npx l'aurait servi, sans son registre.
        if argv_pont:
            self.commande, self.arguments = argv_pont[0], list(argv_pont[1:])
        #: Le pont est-il une **sous-commande du binaire de l'agent**
        #: (aujourd'hui `opencode acp`, et lui seul) ? Alors la détection ne peut
        #: pas voir que la sous-commande manque : `shutil.which("opencode")`
        #: trouve exactement le même fichier que celui du pont, et « installé,
        #: pont absent » est un état qu'elle **ne peut pas produire** — alors
        #: qu'elle le produit très bien pour `vibe` et `claude`. C'est le prix de
        #: « constater ne lance rien ». Un échec de poignée de main est donc, pour
        #: lui, le premier et le seul signal — et il doit dire quoi regarder.
        self.pont_est_sous_commande = (
            agent.pont.commande == nom_agent and bool(agent.pont.arguments)
        )
        #: Le dossier transmis à l'agent — c'est lui qui décide ce que l'agent
        #: voit de la machine, **et ce qu'il charge comme contrat**. Les harness y
        #: remontent la hiérarchie pour trouver `CLAUDE.md` et `AGENTS.md`, qui
        #: portent le cerveau d'OBSIA. L'appelant lui donne donc la racine du
        #: coffre, et rien d'autre : un agent lancé plus bas travaille sans son
        #: contrat. Restreindre ce dossier au chantier en cours a été essayé à la
        #: phase 7, puis corrigé — la perte était entière, le gain nul.
        self.dossier_travail = dossier_travail or os.getcwd()
        #: Le seul chemin par lequel une décision humaine peut entrer dans un
        #: tour. L'agent demande (`session/request_permission`), on appelle ce
        #: rappel — qui **bloque** jusqu'à ce que l'écran tranche — et on lui
        #: rend « accepté », « refusé », ou `None` si personne n'a tranché.
        #: `None` en l'absence de rappel : un fournisseur monté sans interface
        #: (les tests, la ligne de commande) ne peut donc **que** refuser, ce
        #: qui est le bon défaut — une écriture non demandée n'est pas une
        #: écriture autorisée.
        self.demander_permission = demander_permission
        #: Les serveurs MCP à donner à l'agent à l'ouverture de sa session
        #: (phase 13). Déjà traduits depuis les fiches du coffre : ce
        #: fournisseur ne lit ni le coffre ni le gabarit, il transmet. `None`
        #: — le cas de tous les fournisseurs montés sans interface — vaut
        #: « aucun serveur », jamais « tous ».
        self.serveurs_mcp = list(serveurs_mcp or [])
        #: Le modèle demandé **au pont** (phase 18, tranche E, US-10) — à ne
        #: pas confondre avec `nom`, l'agent lancé. Vide : le défaut du pont.
        #: Il part par le protocole (`session/set_config_option`, catégorie
        #: « model »), relevé le 2026-10-20 sur `opencode acp` et `vibe-acp`.
        self.modele = (modele_outil or "").strip()
        #: Posé par `sonder_modeles` seulement : la poignée de main s'arrête
        #: après `session/new`, sans aucun prompt — donc sans aucun coût.
        self._sonde: Optional[dict] = None
        #: Phase 23 : la connexion gardée d'un tour à l'autre, et si on la garde.
        self._cnx: Optional[dict] = None
        self.persistante = False
        # Phase 22 avait posé ici `attente_externe`, une tolérance de silence :
        # vrai tant qu'un sous-agent travaillait pour ce tour, elle faisait
        # repartir la lecture pour un `DELAI_REPONSE` au lieu de conclure.
        # Retirée en T2 (relecture #130) : elle n'avait qu'une raison d'être —
        # l'appel `proposer_sous_agent` **bloquait** jusqu'à la décision, donc
        # le pont se taisait légitimement. Depuis T2 l'appel rend un accusé et
        # le travail se poursuit en arrière-plan : ce silence n'est plus à
        # personne d'autre qu'au pont, qui doit être déclaré injoignable.
        # Gardée, elle faisait tourner la boucle de `DELAI_REPONSE` en
        # `DELAI_REPONSE` tant qu'une carte vivait — jusqu'à 4 h — sur un pont
        # mort, sans message.
        #: Phase 22, tranche B1 (relecture #82, R1 ; corrigé sur le constat
        #: C1 de la 3e passe). La poignée de main elle-même (l'attente
        #: d'`initialize`) était déjà couverte — `fermer()` tue dès que `_cnx`
        #: existe. La vraie fenêtre, plus étroite, est celle de `Popen` lui-
        #: même (fork/exec, pas instantané) : `fermer()` appelé pendant cette
        #: fenêtre ne voyait encore aucun `_cnx` et ne faisait rien. Posé ici,
        #: lu avant `Popen` et revérifié juste après l'affectation de `_cnx`.
        self._fermeture_demandee = threading.Event()
        #: Phase 29 : un arrêt demandé pour le tour en cours (voir `annuler`).
        self._annulation = threading.Event()

    @property
    def _argv(self) -> str:
        """Ce qui sera lancé, lisible — pour les messages d'erreur."""
        return " ".join([self.commande, *self.arguments])

    @property
    def delai_reponse(self) -> float:
        """Le silence toléré pendant un tour, en secondes.

        Réglé par `OBSIA_UI_DELAI_REPONSE` quand il est posé, sinon la
        constante du pont. **Lue à chaque attente**, et non figée à la
        construction : le pont muet des tests raccourcit `DELAI_REPONSE` une
        fois le tour commencé, et ce raccourci doit continuer de l'attraper.
        """
        if self._delai_reponse is None:
            return DELAI_REPONSE
        return self._delai_reponse

    def _ou_regarder(self) -> str:
        """Un mot de plus quand le pont est une **sous-commande du même
        binaire** : la détection a dit « pilotable » sur la seule présence du
        fichier, donc l'échec de poignée de main est le premier endroit où
        l'absence de la sous-commande peut se voir. Autant le dire là plutôt que
        de laisser chercher."""
        if not self.pont_est_sous_commande:
            return ""
        return (
            f" Son pont est une **sous-commande du même binaire** "
            f"(« {self._argv} ») : ce binaire ne la connaît peut-être pas. La "
            f"détection ne pouvait pas le voir sans lancer quelque chose, et "
            f"elle ne lance rien."
        )

    # ------------------------------------------------------------- protocole

    def repondre(
        self, prompt_systeme: str, instruction: str, historique: list[dict] | None = None
    ) -> Iterator[Morceau]:
        # Phase 23 : la session ACP **survit au tour** quand `persistante` est
        # vrai — le serveur garde le fournisseur d'une conversation. Mesuré le
        # 2026-10-23 : un processus par tour ne gardait **rien** du tour d'avant
        # et repayait tout le bloc fixe du harness à chaque message.
        if self.isolement is not None:
            self.isolement.avant_le_tour()
        cnx = self._cnx
        if cnx is not None and cnx["processus"].poll() is not None:
            self.fermer()
            cnx = None
        ouverte_ici = cnx is None
        if ouverte_ici:
            if self._fermeture_demandee.is_set():
                raise FournisseurInjoignable(
                    f"L'agent « {self.nom} » n'a pas été lancé : l'arrêt a été "
                    f"demandé avant son démarrage."
                )
            try:
                # Bac à sable (2026-11-15), voie déléguée seulement : les murs
                # de bubblewrap autour du pont — coffre en lecture seule, le
                # dossier de travail inscriptible, `$HOME` jetable, `/proc` isolé.
                # L'environnement est épuré **avant** exec et n'entre jamais
                # par argv : `ps` ne dit que des chemins. Sans `bwrap`, aucun
                # sous-agent n'est lançable — `lancable` l'a déjà dit, et ce
                # refroidissement-ci ne fait que tenir la même ligne.
                corps = [self.commande, *self.arguments]
                env = environnement_de_l_agent(self.environnement, agent=self.nom)
                if self.bac is not None:
                    corps = module_bac.commande(
                        corps, racine=self.bac.get("racine", ""),
                        dossier_travail=self.dossier_travail,
                        outil=self.bac.get("outil", ""),
                        etiquete=self.bac.get("etiquete", ""),
                        socket_rela=self.bac.get("socket", ""),
                        cache_npm=self.bac.get("cache_npm", ""))
                    env = module_bac.epurer(env, supplement=self.environnement)
                    # Fail-closed (mesuré 2026-11-18) : pour opencode, la
                    # barrière vit dans la configuration en ligne — or
                    # `epurer` ne la garde que du supplément, et une absence
                    # rendrait le pont seul maître de ses droits (écritures
                    # sans demande, juge aveugle). L'environnement final la
                    # porte-t-il ? Non : pas de départ ; le message se dit
                    # sur la carte. Hors bac : réseau direct, le juge de la
                    # session reste sur le chemin, rien ne change ici.
                    if (str(self.bac.get("outil", "")).strip().lower()
                            == "acp:opencode"
                            and not module_sous_agents.barriere_opencode_presente(env)):
                        raise ValueError(module_sous_agents.REFUS_BARRIERE_OPENCODE)
                # 2026-12-16 : le pont claude recopie les `mcpServers` sur la
                # ligne de commande de claude ; leurs jetons passent donc par
                # l'environnement, que `ps` ne montre pas (`masquer_pour_claude`).
                serveurs_mcp, secrets_mcp = self.serveurs_mcp, {}
                if self.nom == "claude":
                    serveurs_mcp, secrets_mcp = module_mcp.masquer_pour_claude(self.serveurs_mcp)
                    env = {**env, **secrets_mcp}
                premiere_ligne = ""
                if self.isolement is not None:
                    # Tout ce que l'agent reçoit part sur l'entrée : ni `ps` ni
                    # l'unité ne le montrent. `sudo` ne reçoit rien du serveur.
                    # Rien de l'environnement du serveur : sa configuration
                    # opencode peut porter une clé.
                    env = {**self.environnement, **secrets_mcp}
                    premiere_ligne = self.isolement.premiere_ligne(env)
                    if (self.isolement.bac and self.nom == "opencode"
                            and not module_sous_agents.barriere_opencode_presente(env)):
                        raise ValueError(module_sous_agents.REFUS_BARRIERE_OPENCODE)
                    corps = self.isolement.argv
                    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
                processus = subprocess.Popen(
                    corps,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    # la sortie d'erreur de l'agent ne fait pas partie du dialogue :
                    # elle ne doit jamais se retrouver mêlée aux lignes JSON-RPC,
                    # qui vivent sur la sortie standard. On la **garde** pour
                    # autant (voir `ce_que_le_pont_dit`) : c'est elle qui porte la
                    # vraie raison quand un pont pris à la demande échoue.
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    # un octet non-UTF-8 dans une sortie d'agent ne doit pas se
                    # lire « l'agent s'est arrêté » : on remplace, on continue
                    errors="replace",
                    bufsize=1,
                    cwd=self.dossier_travail,
                    env=env,
                )
                if premiere_ligne:
                    try:
                        processus.stdin.write(premiere_ligne)  # type: ignore[union-attr]
                        processus.stdin.flush()  # type: ignore[union-attr]
                    except OSError:
                        pass  # déjà mort : la poignée de main dira pourquoi
            except OSError as exc:
                raise FournisseurInjoignable(
                    f"L'agent « {self.nom} » ({self._argv}) n'a pas pu être lancé : {exc}"
                ) from exc

            lignes: "queue.Queue[Optional[str]]" = queue.Queue()

            def lire() -> None:
                # lecture sur un fil à part : le générateur rend la main au fur et à
                # mesure, et un agent qui parle avant qu'on lui demande ne remplit
                # jamais le tuyau
                try:
                    for ligne in processus.stdout:  # type: ignore[union-attr]
                        lignes.put(ligne)
                except (OSError, ValueError):
                    pass
                finally:
                    lignes.put(None)  # la sortie s'est fermée — plus rien ne viendra

            threading.Thread(target=lire, daemon=True).start()

            #: Ce que le pont raconte sur sa sortie d'erreur, gardé au fil de l'eau.
            #: Borné : un pont bavard ne doit pas remplir la mémoire de l'interface,
            #: et seule la **fin** compte — c'est là qu'est la raison de l'échec.
            erreurs: "collections.deque[str]" = collections.deque(maxlen=20)

            def lire_erreurs() -> None:
                try:
                    for ligne in processus.stderr:  # type: ignore[union-attr]
                        erreurs.append(ligne)
                except (OSError, ValueError):
                    pass

            threading.Thread(target=lire_erreurs, daemon=True).start()

            def ce_que_le_pont_dit() -> str:
                """La raison que le pont a donnée, ou rien s'il n'a rien dit.

                `npx` écrit `npm error ENOTFOUND` là, pas sur sa sortie standard :
                accuser l'agent d'un silence quand le réseau est en cause serait la
                même faute que celle corrigée deux fois dans ce module.
                """
                dites = [ligne.strip() for ligne in erreurs if ligne.strip()]
                if not dites:
                    return ""
                return (
                    " Ce que son pont a écrit sur sa sortie d'erreur : "
                    + " / ".join(dites[-5:])
                )

            ecriture = threading.Lock()

            def envoyer(message: dict) -> None:
                try:
                    # Phase 29 : `annuler` écrit d'un autre fil — une ligne ne
                    # doit jamais se mêler à une autre.
                    with ecriture:
                        processus.stdin.write(json.dumps(message) + "\n")  # type: ignore[union-attr]
                        processus.stdin.flush()  # type: ignore[union-attr]
                except (OSError, ValueError) as exc:
                    raise FournisseurInjoignable(
                        f"L'agent « {self.nom} » a cessé d'écouter : {exc}"
                    ) from exc

            def prendre(delai: float, ou_regarder: str = "") -> Optional[str]:
                try:
                    return lignes.get(timeout=delai)
                except queue.Empty:
                    # `ou_regarder` est **fourni par l'appelant**, jamais décidé ici :
                    # cette fonction ne sait pas qui attend ni pourquoi — elle sert
                    # aussi bien une poignée de main qu'un tour en cours. Elle sait
                    # seulement dire « rien pendant N s. » et rapporter ce que le
                    # pont a écrit. Le mot se place **avant** ce rapport, comme sur
                    # les deux autres chemins d'échec de la poignée de main.
                    raise FournisseurInjoignable(
                        f"L'agent « {self.nom} » n'a rien dit pendant {delai:g} s."
                        f"{ou_regarder}{ce_que_le_pont_dit()}"
                    ) from None

            def message_valide(ligne: str) -> Optional[dict]:
                try:
                    message = json.loads(ligne)
                except json.JSONDecodeError:
                    return None  # une ligne parasite ne casse pas le tour
                return message if isinstance(message, dict) else None

            def repondre_requete(message: dict) -> None:
                """Répond à une demande de l'agent — et depuis la phase 6, l'écoute.

                Un agent peut **poser une question** au client : une demande ACP
                porte `method` *et* `id` (`session/request_permission` est la
                première du genre). Ne pas répondre serait le pire des choix :
                l'agent attend une réponse qui ne viendra jamais, nous attendons
                `DELAI_REPONSE`, et l'erreur finit par **accuser l'agent de s'être
                tu** alors qu'il a parlé le premier.

                Deux cas, et un seul est nouveau :

                - `session/request_permission` — l'agent demande le droit d'agir. On
                  transmet la question à l'interface, qui **décide**, et on lui rend
                  sa décision telle quelle. C'est ensuite **l'agent** qui écrit,
                  avec son propre outil : le client ne touche à aucun fichier.
                  Cet appel **bloque** le tour, et c'est voulu — l'agent attend
                  vraiment, et rien ne doit avancer pendant qu'une écriture est en
                  suspens.
                - toute autre demande — on ne la connaît pas. On répond « je ne sais
                  pas faire » plutôt que de laisser l'agent attendre, et on le dit
                  sans mentir sur la raison : l'interface ne la traite pas.
                """
                demandee = message.get("method")
                try:
                    if demandee == "session/request_permission":
                        demande = message.get("params")
                        if isinstance(demande, dict):
                            # Recoupement (bac à sable, 2026-11-15) : la demande
                            # de vibe ne porte que `toolCallId` (mesuré le
                            # 2026-11-14) — le genre et le chemin manquants se
                            # reprennent de la notification `tool_call` du même
                            # appel. Ce que la demande dit resteprioritaire :
                            # seul ce qu'elle tait se recopie.
                            appel = self._appels.get(
                                (demande.get("toolCall") or {}).get("toolCallId") or "")
                            if appel:
                                complet = {**appel, **(demande.get("toolCall") or {})}
                                demande["toolCall"] = complet
                        envoyer({
                            "jsonrpc": "2.0",
                            "id": message.get("id"),
                            "result": _resultat_de_permission(
                                demande if isinstance(demande, dict) else {},
                                self.demander_permission,
                                une_seule_fois=self.une_seule_fois,
                            ),
                        })
                        return
                    envoyer({
                        "jsonrpc": "2.0",
                        "id": message.get("id"),
                        "error": {
                            "code": -32601,
                            "message": f"« {demandee} » n'est pas traitée par "
                                       f"l'interface.",
                        },
                    })
                except FournisseurInjoignable:
                    pass  # l'agent est parti : il n'attend plus rien

            def attendre_reponse(identifiant: int, delai: float, tolerer_erreur: bool = False) -> dict:
                while True:
                    # **Le troisième visage du même échec, et le plus trompeur.**
                    # Les deux autres chemins de la poignée de main disent où
                    # regarder ; le délai ne le disait pas.
                    #
                    # Ce que ce chemin attrape n'est **pas** le binaire qui ne
                    # connaît pas sa sous-commande : celui-là **sort**, et il tombe
                    # déjà sur le chemin « s'est arrêté » ci-dessous, qui dit le mot
                    # depuis toujours. Le délai, lui, attrape le pont qui **démarre
                    # et se tait** — une attente d'authentification, une
                    # initialisation qui ne rend jamais la main. C'est là qu'on
                    # cherche le plus mal, parce que rien ne distingue encore un
                    # agent qui ne sait pas faire d'un agent qui n'est pas installé.
                    #
                    # Le mot est demandé **ici**, par le seul appelant qui sache
                    # qu'on attend une poignée de main : `prendre` sert aussi la
                    # lecture d'un tour en cours (`DELAI_REPONSE`), où l'agent a
                    # forcément parlé une fois et où « où regarder » serait **faux**.
                    ligne = prendre(delai, self._ou_regarder())
                    if ligne is None:
                        raise FournisseurInjoignable(
                            f"L'agent « {self.nom} » s'est arrêté avant de répondre "
                            f"à « {identifiant} ».{self._ou_regarder()}"
                            f"{ce_que_le_pont_dit()}"
                        )
                    message = message_valide(ligne)
                    if message is None:
                        continue
                    if "method" in message and "id" in message:
                        repondre_requete(message)  # une demande : elle ne restera pas sans réponse
                        continue
                    if message.get("id") != identifiant:
                        continue  # notification de mise en route, ou réponse d'un autre
                    if "error" in message:
                        detail = (message["error"] or {}).get("message", "sans détail")
                        if tolerer_erreur:
                            # Un refus attendu (un modèle inconnu du pont) : l'appelant
                            # le dit et continue, le tour n'est pas perdu pour autant.
                            return {"_erreur": str(detail)}
                        raise FournisseurInjoignable(
                            f"L'agent « {self.nom} » a répondu une erreur : "
                            f"{detail}.{self._ou_regarder()}{ce_que_le_pont_dit()}"
                        )
                    resultat = message.get("result")
                    return resultat if isinstance(resultat, dict) else {}

            cnx = self._cnx = {
                "processus": processus, "envoyer": envoyer, "prendre": prendre,
                "message_valide": message_valide, "repondre_requete": repondre_requete,
                "attendre_reponse": attendre_reponse, "ce_que_le_pont_dit": ce_que_le_pont_dit,
                "session": "", "prochain": 10,
            }
            # Relecture #82, R1 (constat C1, 3e passe) : entre le contrôle du
            # drapeau qui précède `Popen` et cette affectation, `Popen`
            # s'exécute — fork/exec, pas instantané, et plus long encore pour
            # un pont pris à la demande (téléchargement npx). Un `fermer()`
            # tombé pendant cette fenêtre laissait partir `initialize` vers
            # un processus qu'on voulait arrêté. Revérifié ici, juste après
            # que `_cnx` existe : à partir de ce point, `fermer()` (appelé
            # par n'importe quel autre fil) referme pour de bon, donc cette
            # seconde lecture ferme la fenêtre entièrement — prouvé par un
            # vrai `Popen`, seulement retenu sur un rendez-vous pendant qu'on
            # ferme (`tests/test_sous_agent_en_lecture.py`).
            if self._fermeture_demandee.is_set():
                self.fermer()
                raise FournisseurInjoignable(
                    f"L'agent « {self.nom} » a été lancé puis arrêté avant la "
                    f"poignée de main : l'arrêt était demandé."
                )
        processus = cnx["processus"]
        envoyer, prendre = cnx["envoyer"], cnx["prendre"]
        message_valide, repondre_requete = cnx["message_valide"], cnx["repondre_requete"]
        attendre_reponse, ce_que_le_pont_dit = cnx["attendre_reponse"], cnx["ce_que_le_pont_dit"]
        fini = False
        try:
            if ouverte_ici:
                envoyer(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": 1,
                            # aucune capacité : l'interface ne lit ni n'écrit de
                            # fichier pour l'agent — il a les siens
                            "clientCapabilities": {
                                "fs": {"readTextFile": False, "writeTextFile": False}
                            },
                        },
                    }
                )
                attendre_reponse(1, self.delai_poignee)

                envoyer(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "session/new",
                        "params": {
                            "cwd": self.dossier_travail,
                            # Phase 13 : les serveurs MCP que l'utilisateur a activés
                            # pour cette interface, déjà traduits depuis les fiches
                            # du coffre. Une liste vide n'est pas un oubli : c'est
                            # « aucun outil activé », l'état par défaut.
                            "mcpServers": serveurs_mcp,
                        },
                    }
                )
                ouverture = attendre_reponse(2, self.delai_poignee)
                id_session_acp = ouverture.get("sessionId")
                if not id_session_acp:
                    raise FournisseurInjoignable(
                        f"L'agent « {self.nom} » a ouvert une session sans identifiant."
                        f"{ce_que_le_pont_dit()}"
                    )

                option = option_de_modele(ouverture.get("configOptions"))
                if self._sonde is not None:
                    self._sonde.update(option or {})
                    return
                self._options = ouverture.get("configOptions")
                # Bac à sable (2026-11-15) : poser le mode « ask » du sous-agent
                # vibe — et le **vérifier**. Mesuré le 2026-11-14 : vibe accepte
                # un mode inconnu en silence (`session/set_mode` rend `{}` dans
                # tous les cas), donc la vérification se fait par les modes que
                # le pont annonce à `session/new` : un mode posé que le pont ne
                # dit pas offrir n'est pas vérifiable, et le sous-agent ne part
                # pas — fail-closed, comme pour `bwrap` absent.
                if self.imposer_mode:
                    modes = ouverture.get("modes")
                    annonces = ((modes or {}).get("availableModes")
                                if isinstance(modes, dict) else None)
                    connus = {m.get("id") for m in annonces or [] if isinstance(m, dict)}
                    if self.imposer_mode not in connus:
                        raise FournisseurInjoignable(
                            f"Le mode « {self.imposer_mode} » n'a pas pu être vérifié sur "
                            f"l'agent « {self.nom} » : il n'annonce pas ce mode, et poser "
                            f"un mode qu'il ne dit pas offrir ne prouve rien — "
                            f"l'agent ne part pas."
                        )
                    envoyer({
                        "jsonrpc": "2.0",
                        "id": cnx["prochain"],
                        "method": "session/set_mode",
                        "params": {"sessionId": id_session_acp,
                                   "modeId": self.imposer_mode},
                    })
                    # Attendue : un refus du mode lève ici, avant l'instruction.
                    attendre_reponse(cnx["prochain"], self.delai_poignee)
                    cnx["prochain"] += 1
                if self.modele:
                    yield from self._choisir_modele(option, id_session_acp, envoyer, attendre_reponse)
                yield from self._choisir_effort(id_session_acp, envoyer, attendre_reponse)

                cnx["session"] = id_session_acp
                if self.nom == "opencode" and serveurs_mcp:
                    # « Arrêter » n'attend pas : le contrôle avant l'envoi prend la suite.
                    self._annulation.wait(ATTENTE_OUTILS_OPENCODE)
            id_session_acp = cnx["session"]
            id_tour = cnx["prochain"]
            cnx["prochain"] += 1
            # La fiche de l'agent ne part qu'à l'ouverture : l'agent la garde.
            if not ouverte_ici:
                prompt_systeme = ""
            texte = f"{prompt_systeme.strip()}\n\n{instruction.strip()}".strip()
            if self.isolement is not None:
                texte = self.isolement.remettre_les_pieces(texte)
            # Seul point d'envoi : rien de ce qui est cité ne fait joindre un fichier.
            texte = mentions.neutraliser(texte, self.dossier_travail)
            # Phase 29 : un arrêt demandé pendant la poignée de main — le
            # prompt ne part pas, et la session ouverte reste pour le suivant.
            if self._annulation.is_set():
                fini = True
                return
            envoyer(
                {
                    "jsonrpc": "2.0",
                    "id": id_tour,
                    "method": "session/prompt",
                    "params": {
                        "sessionId": id_session_acp,
                        "prompt": [{"type": "text", "text": texte}],
                    },
                }
            )
            cnx["tour_en_cours"] = id_session_acp
            if self._annulation.is_set():
                self.annuler()  # tombé entre le contrôle et l'envoi

            while True:
                # Relecture #130 : plus de tolérance de silence. Un pont muet
                # au-delà de `DELAI_REPONSE` est injoignable, carte de
                # sous-agent vivante ou non. Le délai peut être réglé par
                # `OBSIA_UI_DELAI_REPONSE` (propriété `delai_reponse`).
                ligne = prendre(self.delai_reponse)
                if ligne is None:
                    raise FournisseurInjoignable(
                        f"L'agent « {self.nom} » s'est arrêté avant la fin du tour."
                        f"{ce_que_le_pont_dit()}"
                    )
                message = message_valide(ligne)
                if message is None:
                    continue

                if "method" in message and "id" in message:
                    repondre_requete(message)  # une demande : elle ne restera pas sans réponse
                    continue

                if message.get("id") == id_tour:
                    if "error" in message:
                        detail = (message["error"] or {}).get("message", "sans détail")
                        raise FournisseurInjoignable(
                            f"L'agent « {self.nom} » n'a pas tenu le tour : {detail}"
                            f"{ce_que_le_pont_dit()}"
                        )
                    fini = True
                    return  # `stopReason: end_turn` — le tour est fini

                # Recoupement (bac à sable, 2026-11-15) : retenir les
                # notifications `tool_call` qui passent — la demande de vibe ne
                # porte que `toolCallId`, c'est ici que son genre et son chemin
                # vivent (mesuré le 2026-11-14).
                if message.get("method") == "session/update":
                    mise_a_jour = (message.get("params") or {}).get("update")
                    if isinstance(mise_a_jour, dict) and mise_a_jour.get("sessionUpdate") == "tool_call":
                        self._appels[mise_a_jour.get("toolCallId") or ""] = {
                            k: mise_a_jour.get(k) for k in
                            ("toolCallId", "kind", "title", "name", "locations", "rawInput")
                        }
                morceau = self._morceau(message, self.delegations_natives)
                if morceau is not None:
                    yield morceau
        finally:
            if cnx is not None:
                cnx["tour_en_cours"] = ""
            if not (fini and self.persistante):
                self.fermer()
            elif self.isolement is not None:
                self.isolement.apres_le_tour()

    def nouveau_tour(self) -> None:
        """Phase 29 : oublie l'arrêt du tour précédent — appelé par le serveur
        **avant** de rendre le fournisseur arrêtable, jamais par `repondre`, qui
        effacerait un arrêt tombé avant sa première ligne."""
        self._annulation.clear()

    def annuler(self) -> None:
        """Phase 29 : `session/cancel`, la voie du protocole. Mesuré le
        2026-10-29 sur `opencode acp`, `vibe-acp` et `claude-agent-acp` : les
        trois rendent `stopReason: cancelled` en moins de 50 ms, et la session
        reste ouverte — le pont n'est pas tué, la conversation continue."""
        self._annulation.set()
        cnx = self._cnx
        if cnx is None or not cnx.get("tour_en_cours"):
            return
        with contextlib.suppress(FournisseurInjoignable):
            cnx["envoyer"]({"jsonrpc": "2.0", "method": "session/cancel",
                            "params": {"sessionId": cnx["tour_en_cours"]}})

    def fermer(self) -> None:
        """Referme la session gardée, s'il y en a une (phase 23). Pose aussi
        le drapeau qui empêche un lancement qui n'a pas encore commencé
        (relecture #82, R1) : fermer avant que `_cnx` existe reste efficace."""
        self._fermeture_demandee.set()
        cnx, self._cnx = self._cnx, None
        if cnx is not None:
            if self.isolement is not None:
                self.isolement.arreter(cnx["processus"])
            self._arreter(cnx["processus"])
            if self.isolement is not None:
                self.isolement.apres_le_tour()
        if self.isolement is not None:
            self.isolement.reprendre_les_pieces()

    @property
    def vivant(self) -> bool:
        return self._cnx is not None and self._cnx["processus"].poll() is None

    @property
    def pid(self) -> int:
        return self._cnx["processus"].pid if self._cnx is not None else 0

    def _choisir_modele(self, option, id_session_acp, envoyer, attendre_reponse) -> Iterator[Morceau]:
        """Demande au pont le modèle de la version. Rien de ce qui suit ne
        fait échouer le tour : un pont sans choix de modèle, ou qui refuse
        celui-ci, garde son défaut — et le tour **le dit** (un avis), au lieu
        de laisser croire que le choix a été tenu."""
        if option is None:
            yield Morceau("avis", (
                f"« {self.nom} » n'expose aucun choix de modèle : le modèle « {self.modele} » "
                "n'a pas pu lui être demandé, il travaille sur le sien."))
            return
        envoyer({
            "jsonrpc": "2.0", "id": 4, "method": "session/set_config_option",
            "params": {"sessionId": id_session_acp, "configId": option["id"], "value": self.modele},
        })
        resultat = attendre_reponse(4, self.delai_poignee, tolerer_erreur=True)
        if "_erreur" in resultat:
            yield Morceau("avis", (
                f"« {self.nom} » a refusé le modèle « {self.modele} » ({resultat['_erreur']}) : "
                f"ce tour tourne sur son modèle par défaut, « {option['defaut']} »."))
            return
        if isinstance(resultat.get("configOptions"), list):
            # Les options dépendent du modèle : l'effort se lit après ce choix.
            self._options = resultat["configOptions"]
        relu = option_de_modele(resultat.get("configOptions"))
        if relu is not None and relu["defaut"] != self.modele:
            # Le pont a répondu sans erreur mais n'a pas retenu la valeur :
            # on dit ce qu'il a gardé, on n'affirme pas ce qu'on a demandé.
            yield Morceau("avis", (
                f"« {self.nom} » a gardé le modèle « {relu['defaut']} » au lieu de « {self.modele} »."))

    def _choisir_effort(self, id_session_acp, envoyer, attendre_reponse) -> Iterator[Morceau]:
        """Dit ce que le pont expose, puis demande le niveau de la version.
        « Normal » ne demande rien. Comme pour le modèle, rien ne fait échouer
        le tour : un niveau que le pont n'expose pas, ou qu'il refuse, se dit."""
        option = option_d_effort(self._options)
        if self.noter_effort is not None:
            self.noter_effort(option["valeurs"] if option else [])
        valeur = {"aucun": "none", "faible": "low", "eleve": "high"}.get(self.effort)
        if valeur is None:
            return
        if option is None or valeur not in option["valeurs"]:
            yield Morceau("avis", (
                f"« {self.nom} » n'expose pas l'effort « {valeur} » pour ce modèle : "
                "ce tour tourne à son effort par défaut."))
            return
        envoyer({
            "jsonrpc": "2.0", "id": 5, "method": "session/set_config_option",
            "params": {"sessionId": id_session_acp, "configId": option["id"], "value": valeur},
        })
        resultat = attendre_reponse(5, self.delai_poignee, tolerer_erreur=True)
        if "_erreur" in resultat:
            yield Morceau("avis", (
                f"« {self.nom} » a refusé l'effort « {valeur} » ({resultat['_erreur']}) : "
                "ce tour tourne à son effort par défaut."))

    def sonder_modeles(self) -> dict:
        """Les modèles que le pont expose, sans lui envoyer de prompt :
        `{"expose": bool, "modeles": [...], "defaut": str}`. Lève
        FournisseurInjoignable si la poignée de main échoue."""
        self._sonde = {}
        try:
            for _ in self.repondre("", ""):
                pass
            option = self._sonde
        finally:
            self._sonde = None
        if not option:
            return {"expose": False, "modeles": [], "defaut": ""}
        return {"expose": True, "modeles": option["modeles"], "defaut": option["defaut"]}

    @staticmethod
    def _morceau(message: dict, delegations_natives: FrozenSet[str] = frozenset()) -> Optional[Morceau]:
        """Traduit une notification `session/update` en morceau, ou rien.

        `delegations_natives` vient du **profil de version** : ce module ne
        connaît aucun nom d'outil de harness, il reçoit ceux que la version
        installée expose (T1). Un `tool_call` dont le nom y figure est une
        délégation que l'interface n'a pas conduite — le harness a lancé son
        sous-agent lui-même. Le morceau garde son genre `outil` (les canaux qui
        filtrent dessus ne bougent pas) mais il porte
        `donnees["delegation_native"] = True`, pour que le fil la consigne à
        part, hors du compte, plutôt que de laisser croire qu'elle a passé la
        porte de l'interface.

        Rien n'est deviné — mais **rien ne casse non plus**. Le protocole laisse
        `content` tantôt **un** bloc, tantôt une **liste** de blocs, et c'est la
        seconde forme qu'un vrai `claude` a produite le jour où on l'a lancé
        pour de bon. Supposer la première faisait lever un `AttributeError` dans
        le fil qui portait le tour : le tour ne revenait **jamais** et rien ne
        le disait. Une forme qu'on ne connaît pas se laisse de côté — elle ne
        tue pas un tour.
        """
        if not isinstance(message, dict):
            return None
        if message.get("method") != "session/update":
            return None
        params = message.get("params")
        # Le garde est posé **sur `params` lui-même**, et pas seulement sur
        # `update`. Rien n'interdit à un agent d'envoyer `params` sous une autre
        # forme qu'un objet — une **liste** suffit — et l'appel `.get` levait
        # alors un `AttributeError` **avant** le garde qui suit. Le filet du
        # tour rattrapait bien la panne, mais il rendait « le tour s'est
        # interrompu côté interface » au lieu de lire ce qui était lisible :
        # la docstring ci-dessus promettait plus que le code ne faisait.
        if not isinstance(params, dict):
            return None
        mise_a_jour = params.get("update") or {}
        if not isinstance(mise_a_jour, dict):
            return None
        genre = mise_a_jour.get("sessionUpdate")
        if genre in ("tool_call", "tool_call_update"):
            # Phase 22, tranche B2 : le suivi en direct — un outil appelé,
            # puis sa mise à jour (même `toolCallId`). Le consommateur fusionne.
            # Le garde porte sur `locations[0]` lui-même : un pont non conforme
            # (`locations: [null]` ou `["chemin"]`) ne doit pas tuer le tour —
            # même promesse que la docstring, un niveau plus bas.
            locations = mise_a_jour.get("locations")
            premier = locations[0] if isinstance(locations, list) and locations else None
            # T1 vibe : le nom de l'outil n'est pas toujours dans `name` — chez
            # vibe il est dans `_meta.tool_name` (mesuré le 2026-11-05). Le nom
            # résolu est porté par le morceau, pour que la note consignée nomme
            # bien l'outil.
            meta = mise_a_jour.get("_meta")
            meta = meta if isinstance(meta, dict) else {}
            nom = mise_a_jour.get("name")
            if not (isinstance(nom, str) and nom):
                nom = meta.get("tool_name")
            donnees = {
                "id": mise_a_jour.get("toolCallId"),
                "kind": mise_a_jour.get("kind"),
                "status": mise_a_jour.get("status"),
                "title": mise_a_jour.get("title"),
                "name": nom if isinstance(nom, str) else mise_a_jour.get("name"),
                "chemin": premier.get("path") if isinstance(premier, dict) else None,
            }
            if profil_de_version.est_delegation_native(delegations_natives, donnees["name"]):
                # Délégation non conduite (T1) : le marquage ne change **pas**
                # le genre du morceau, il ajoute de quoi la distinguer à qui
                # veut la dire. Le filtrage se fait chez le lecteur, pas ici.
                donnees["delegation_native"] = True
            return Morceau(type="outil", texte="", donnees=donnees)
        if genre == "usage_update":
            return Morceau(type="usage", texte="", donnees={
                "used": mise_a_jour.get("used"),
                "size": mise_a_jour.get("size"),
                "cost": mise_a_jour.get("cost"),
            })
        if genre not in ("agent_thought_chunk", "agent_message_chunk"):
            return None
        texte = "".join(AcpProvider._textes(mise_a_jour.get("content")))
        if not texte:
            return None
        return Morceau(
            type="raisonnement" if genre == "agent_thought_chunk" else "reponse",
            texte=texte,
        )

    @staticmethod
    def _textes(contenu) -> list:
        """Le texte d'un contenu ACP, qu'il soit **un** bloc ou une **liste** de
        blocs. Le protocole autorise les deux ; seul le premier avait été vu, et
        c'est l'autre qu'un vrai agent a envoyé."""
        if isinstance(contenu, dict):
            blocs = [contenu]
        elif isinstance(contenu, list):
            blocs = contenu
        else:
            return []
        dits = []
        for bloc in blocs:
            if isinstance(bloc, dict) and bloc.get("type") == "text":
                texte = bloc.get("text")
                if texte:
                    dits.append(texte)
        return dits

    @staticmethod
    def _arreter(processus: subprocess.Popen) -> None:
        """Referme l'agent, quoi qu'il soit arrivé au tour."""
        try:
            if processus.stdin and not processus.stdin.closed:
                processus.stdin.close()  # un agent ACP s'arrête sur fin d'entrée
        except (OSError, ValueError):
            pass
        try:
            processus.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                processus.kill()
                processus.wait(timeout=5)
            except (PermissionError, subprocess.TimeoutExpired):
                pass  # un lanceur isolé n'est pas à nous : systemd l'a déjà arrêté
        if processus.poll() is None:
            return  # vivant : fermer un flux qu'un fil lit encore attendrait sa mort
        for flux in (processus.stdout, processus.stderr):
            if flux:
                try:
                    flux.close()
                except (OSError, ValueError):
                    pass
