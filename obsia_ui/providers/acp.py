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
n'écrit rien et ne demande rien à écrire. L'accord et le refus d'une écriture
sont le sujet de la phase 6, pas de celle-ci.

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
import json
import os
import queue
import subprocess
import threading
from typing import Iterator, Optional

from .. import agents_cli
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


class AcpProvider(Fournisseur):
    """Lance `nom_agent` et lui fait tenir un tour par ACP."""

    def __init__(self, nom_agent: str, dossier_travail: Optional[str] = None):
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
        #: Le pont n'est pas toujours installé : quand l'interpréteur va le
        #: chercher, la poignée de main inclut un téléchargement (docs/ACP.md).
        self.a_la_demande = agent.mode_pont == "à la demande"
        self.delai_poignee = (
            DELAI_POIGNEE_DE_MAIN_A_LA_DEMANDE if self.a_la_demande else DELAI_POIGNEE_DE_MAIN
        )
        #: Ce qu'on lance : **le pont**, qui n'est pas toujours l'agent. Pour
        #: `vibe`, c'est `vibe-acp`, un autre binaire ; pour `claude` sans son
        #: pont, c'est l'interpréteur qui va le prendre (docs/ACP.md).
        self.commande, *self.arguments = agent.commande_lancee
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
        #: voit de la machine. La phase 7 l'affinera par chantier.
        self.dossier_travail = dossier_travail or os.getcwd()

    @property
    def _argv(self) -> str:
        """Ce qui sera lancé, lisible — pour les messages d'erreur."""
        return " ".join([self.commande, *self.arguments])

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

    def repondre(self, prompt_systeme: str, instruction: str) -> Iterator[Morceau]:
        try:
            processus = subprocess.Popen(
                [self.commande, *self.arguments],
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
            )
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

        def envoyer(message: dict) -> None:
            try:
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
            """Répond « je ne sais pas faire » à une demande de l'agent.

            Un agent peut **poser une question** au client : une demande ACP
            porte `method` *et* `id` (`session/request_permission` est la
            première du genre, et son sujet est la phase 6). Ne pas répondre
            serait le pire des choix : l'agent attend une réponse qui ne
            viendra jamais, nous attendons `DELAI_REPONSE`, et l'erreur finit
            par **accuser l'agent de s'être tu** alors qu'il a parlé le
            premier. On répond donc, en disant la vérité — la demande est
            reçue, pas encore traitée.
            """
            demandee = message.get("method")
            try:
                envoyer({
                    "jsonrpc": "2.0",
                    "id": message.get("id"),
                    "error": {
                        "code": -32601,
                        "message": f"« {demandee} » n'est pas encore traitée par "
                                   f"l'interface (phase 6).",
                    },
                })
            except FournisseurInjoignable:
                pass  # l'agent est parti : il n'attend plus rien

        def attendre_reponse(identifiant: int, delai: float) -> dict:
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
                    raise FournisseurInjoignable(
                        f"L'agent « {self.nom} » a répondu une erreur : "
                        f"{detail}.{self._ou_regarder()}{ce_que_le_pont_dit()}"
                    )
                resultat = message.get("result")
                return resultat if isinstance(resultat, dict) else {}

        try:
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
                    "params": {"cwd": self.dossier_travail, "mcpServers": []},
                }
            )
            ouverture = attendre_reponse(2, self.delai_poignee)
            id_session_acp = ouverture.get("sessionId")
            if not id_session_acp:
                raise FournisseurInjoignable(
                    f"L'agent « {self.nom} » a ouvert une session sans identifiant."
                    f"{ce_que_le_pont_dit()}"
                )

            texte = f"{prompt_systeme.strip()}\n\n{instruction.strip()}".strip()
            envoyer(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "session/prompt",
                    "params": {
                        "sessionId": id_session_acp,
                        "prompt": [{"type": "text", "text": texte}],
                    },
                }
            )

            while True:
                ligne = prendre(DELAI_REPONSE)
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

                if message.get("id") == 3:
                    if "error" in message:
                        detail = (message["error"] or {}).get("message", "sans détail")
                        raise FournisseurInjoignable(
                            f"L'agent « {self.nom} » n'a pas tenu le tour : {detail}"
                            f"{ce_que_le_pont_dit()}"
                        )
                    return  # `stopReason: end_turn` — le tour est fini

                morceau = self._morceau(message)
                if morceau is not None:
                    yield morceau
        finally:
            self._arreter(processus)

    @staticmethod
    def _morceau(message: dict) -> Optional[Morceau]:
        """Traduit une notification `session/update` en morceau, ou rien.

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
            processus.kill()
            try:
                processus.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        for flux in (processus.stdout, processus.stderr):
            if flux:
                try:
                    flux.close()
                except (OSError, ValueError):
                    pass
