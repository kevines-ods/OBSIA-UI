#!/usr/bin/env python3
"""Faux agent ACP — pour la suite de la phase 5.

Il parle le protocole **relevé sur `opencode acp` le 2026-10-15** (sondes
`/tmp/probe_acp*.py`, décrites dans `docs/ACP.md`), et rien de plus :

  - JSON-RPC 2.0, **un objet JSON par ligne**, sur l'entrée et la sortie
    standard ;
  - `initialize` → `{protocolVersion, agentCapabilities, authMethods, agentInfo}` ;
  - `session/new` → `{sessionId, configOptions}` ;
  - `session/prompt` → des notifications `session/update`
    (`agent_thought_chunk`, `agent_message_chunk`) puis
    `{stopReason: "end_turn"}`.

Lancé comme `opencode acp`, il ignore ses arguments : c'est le binaire qui
compte, pas ce qu'on lui passe.

**Il sait aussi se comporter mal**, sur demande : la variable d'environnement
`FAKE_ACP_PANNE` choisit la panne (`poignee`, `sans_session`, `erreur_tour`,
`crash`, `silence`, `bruit`, `permission`, `octet`). C'est ce qui permet de
vérifier qu'un agent qui échoue échoue **proprement** — un tour marqué en
erreur, nommant l'agent, au lieu d'une session qui attend pour toujours. Le
mode nominal ne change pas : ce qui passe sans `FAKE_ACP_PANNE` est le
protocole relevé, rien de autre.

`permission` est le cas qui a failli passer inaperçu : un agent peut **poser
une question** au client (`session/request_permission`, une demande qui porte
`method` *et* `id`). Le faux agent attend alors la réponse pour de bon : si le
client se tait, le tour ne finit jamais, et un test qui se contenterait de
« ça n'a pas planté » ne verrait rien.

Avec `FAKE_ACP_CIBLE` (phase 6), la demande prend la forme complète relevée le
même jour — outil `edit`, chemins dans `locations` et `rawInput`, options
`allow_once`/`reject_once` — et l'agent **écrit lui-même** la cible si la
réponse accorde. C'est indispensable pour que l'épreuve prouve ce qu'elle
prétend : si l'écriture venait du serveur, le fichier apparaîtrait tout autant,
et le critère « c'est l'agent qui agit » passerait sans être tenu.

Hors de ce mode, il ne touche à rien : il répond, c'est tout.
"""
import contextlib
import json
import os
import re
import sys

#: Le texte du tour. `FAKE_ACP_REPONSE` le remplace pour une suite qui a besoin
#: d'un tour porteur d'un bloc (le ```message du courrier) ; la variable
#: absente, rien ne change pour les autres suites.
REPONSE = os.environ.get("FAKE_ACP_REPONSE") or "Bonjour, c'est le faux agent."
RAISONNEMENT = "Je réfléchis à la demande."

#: 2026-11-18 — silence visible : `FAKE_ACP_SANS_REPONSE` fait un tour qui
#: clôt **sans aucun** `agent_message_chunk` — le sous-agent meurt de faim de
#: texte, avec ou sans outils appelés (`FAKE_ACP_SOUS_OUTILS` décide). La
#: variable absente change rien.
SANS_REPONSE = bool(os.environ.get("FAKE_ACP_SANS_REPONSE"))

#: La panne demandée, ou la chaîne vide (comportement normal).
PANNE = os.environ.get("FAKE_ACP_PANNE", "")

#: Phase 18, tranche E : les modèles que ce faux pont **expose**, séparés par
#: des virgules, le premier étant son défaut. La forme est celle relevée le
#: 2026-10-20 sur `opencode acp` et `vibe-acp` : une option `category: "model"`
#: dans `configOptions`, changée par `session/set_config_option`, une valeur
#: inconnue refusée en `-32602`. Sans la variable, aucune option n'est exposée
#: et rien ne change pour les autres suites. Avec elle, la réponse **nomme le
#: modèle courant** : c'est ce qui permet de prouver que le choix agit.
MODELES = [m for m in os.environ.get("FAKE_ACP_MODELES", "").split(",") if m]
ETAT = {"modele": MODELES[0] if MODELES else "", "effort": ""}

#: Phase 21, tranche B : les niveaux d'effort que ce faux pont **expose**, sous
#: une option `category: "thought_level"` — la forme lue dans la source du pont
#: de claude (`src/session-effort.ts`). Sans la variable, aucune option d'effort.
#: `FAKE_ACP_SANS_EFFORT_POUR` nomme un modèle pour lequel l'option disparaît :
#: les options dépendent du modèle, et l'interface doit le voir.
EFFORTS = [e for e in os.environ.get("FAKE_ACP_EFFORTS", "").split(",") if e]
SANS_EFFORT_POUR = os.environ.get("FAKE_ACP_SANS_EFFORT_POUR", "")

#: Bac selon le niveau (2026-11-16) : les modes que ce faux pont annonce dans
#: sa réponse `initialize` (`availableModes`) — la forme que vibe présente et
#: que l'interface vérifie en posant `session/set_mode` (un pont qui accepte
#: un mode inconnu en silence ne prouve rien). Sans la variable : pas de
#: `modes` — un pont qui n'annonce rien, comme opencode.
MODES = [m for m in os.environ.get("FAKE_ACP_MODES", "").split(",") if m]


def options_de_config() -> list:
    options = []
    if MODELES:
        options.append({
            "id": "model", "name": "Model", "category": "model", "type": "select",
            "currentValue": ETAT["modele"],
            "options": [{"value": m, "name": m} for m in MODELES],
        })
    if EFFORTS and not (SANS_EFFORT_POUR and ETAT["modele"] == SANS_EFFORT_POUR):
        options.append({
            "id": "effort", "name": "Effort", "category": "thought_level", "type": "select",
            "currentValue": ETAT["effort"] or "default",
            "options": [{"value": "default", "name": "Default"}] + [{"value": e, "name": e} for e in EFFORTS],
        })
    return options


def erreur(identifiant, code: int, message: str) -> None:
    envoyer({"jsonrpc": "2.0", "id": identifiant, "error": {"code": code, "message": message}})


def envoyer(objet: dict) -> None:
    sys.stdout.write(json.dumps(objet) + "\n")
    sys.stdout.flush()


def attendre_reponse_a(identifiant: int):
    """Lit l'entrée **jusqu'à** la réponse à `identifiant`, et la rend.
    Rend `None` si le client ferme l'entrée sans avoir répondu.

    C'est la seule chose qui rende l'épreuve falsifiable : un agent qui a posé
    une question n'agit plus avant qu'on lui réponde. Tout ce qui n'est pas la
    réponse attendue est ignoré — on ne parle pas par-dessus la question.

    Rend la **réponse entière** et non un simple oui/non (phase 6) : l'agent
    doit regarder ce qu'on lui a répondu pour décider s'il agit, exactement
    comme le fait un vrai agent. Un booléen suffisait tant que la seule chose
    vérifiée était « le client n'a pas laissé l'agent sans réponse ».
    """
    while True:
        ligne = sys.stdin.readline()
        if ligne == "":
            return None
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            message = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if message.get("id") == identifiant:
            return message


def accordee(reponse: dict) -> bool:
    """Vrai si la réponse du client **accorde** la permission.

    C'est la lecture du protocole relevé (docs/ACP.md, 2026-10-15) :
    `{"outcome": {"outcome": "selected", "optionId": "allow-once"}}` accorde,
    `{"outcome": {"outcome": "cancelled"}}` ou une option `reject*` refuse.
    """
    if not isinstance(reponse, dict):
        return False
    issue = (reponse.get("result") or {}).get("outcome") or {}
    return issue.get("outcome") == "selected" and str(
        issue.get("optionId", "")
    ).startswith("allow")


#: Phase 23 : `FAKE_ACP_EVENEMENTS` nomme un fichier où chaque processus écrit
#: ses `initialize`, `session/new` et `session/prompt`, avec son pid et le texte
#: reçu — c'est ce qui prouve qu'une conversation garde **le même** processus.
EVENEMENTS = os.environ.get("FAKE_ACP_EVENEMENTS", "")
TOURS = {"n": 0}

#: Phase 22, tranche B1. `FAKE_ACP_APPEL` (arguments JSON) : si la session a
#: reçu l'outil « proposer-un-sous-agent », le tour l'appelle **par HTTP**,
#: comme opencode par `execute`, et sa réponse porte le résultat de l'outil.
#: Sans l'outil — c'est le sous-agent —, `FAKE_ACP_LENT` le fait traîner et
#: `FAKE_ACP_SOUS_ECRIT` lui fait demander d'écrire ce fichier.
OUTIL = "proposer-un-sous-agent"
SERVEURS = {"liste": []}

#: T2b — le début de l'en-tête que porte un **message de réveil**
#: (`sous_agents.ENTETE_REVEIL` : le compte rendu d'un sous-agent, remis à
#: l'agent dans un tour suivant). Un agent qui lit ce message reçoit un compte
#: rendu, pas une commande de la personne : il répond, il ne relance pas la même
#: délégation. Sans cette règle, le faux agent reproposait à chaque réveil, et
#: les épreuves de la carte lisaient la proposition du réveil au lieu de celle
#: qu'elles venaient de décider — un bruit de fixture, pas un défaut du produit.
REVEIL = "Ce message ne vient pas de la personne"


def appeler_outil(arguments: dict) -> str:
    import urllib.request
    entree = next((s for s in SERVEURS["liste"] if s.get("name") == OUTIL), None)
    entetes = {h["name"]: h["value"] for h in entree.get("headers", [])}
    entetes["Content-Type"] = "application/json"

    def poster(message: dict) -> dict:
        requete = urllib.request.Request(entree["url"], data=json.dumps(message).encode(), headers=entetes)
        with urllib.request.urlopen(requete, timeout=600) as r:
            brut = r.read()
        return json.loads(brut) if brut else {}

    poster({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
    poster({"jsonrpc": "2.0", "method": "notifications/initialized"})
    outils = poster({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    evenement("tools/list", json.dumps([o["name"] for o in outils["result"]["tools"]]))
    reponse = poster({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                      "params": {"name": "proposer_sous_agent", "arguments": arguments}})
    if "error" in reponse:
        return "ERREUR " + reponse["error"].get("message", "")
    return "".join(b.get("text", "") for b in reponse["result"].get("content", []))


def appeler_mcp_http(nom: str, outil: str, arguments: dict) -> str:
    """Liste les outils d'un serveur http reçu à l'ouverture, puis appelle
    `outil` : « outils=a,b | <texte rendu> », ou « ERREUR … »."""
    import urllib.error
    import urllib.request
    entree = next((s for s in SERVEURS["liste"] if s.get("name") == nom), None)
    if entree is None or not entree.get("url"):
        return f"ERREUR pas de serveur http « {nom} »"
    entetes = {h["name"]: h["value"] for h in entree.get("headers", [])}
    entetes["Content-Type"] = "application/json"

    def poster(message: dict) -> dict:
        requete = urllib.request.Request(entree["url"], data=json.dumps(message).encode(), headers=entetes)
        with urllib.request.urlopen(requete, timeout=120) as r:
            brut = r.read()
        return json.loads(brut) if brut else {}

    try:
        poster({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
        poster({"jsonrpc": "2.0", "method": "notifications/initialized"})
        outils = poster({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        noms = ",".join(o["name"] for o in (outils.get("result") or {}).get("tools", []))
        reponse = poster({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                          "params": {"name": outil, "arguments": arguments}})
    except urllib.error.HTTPError as exc:
        return f"ERREUR http {exc.code}"
    if "error" in reponse:
        return f"outils={noms} | ERREUR " + reponse["error"].get("message", "")
    resultat = reponse.get("result") or {}
    texte = "".join(b.get("text", "") for b in resultat.get("content", []))
    return f"outils={noms} | " + ("isError " if resultat.get("isError") else "") + texte


def evenement(nature: str, texte: str = "") -> None:
    if not EVENEMENTS:
        return
    try:
        with open(EVENEMENTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pid": os.getpid(), "nature": nature, "texte": texte}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def journaliser(params) -> None:
    """Écrit les `params` de `session/new` dans le fichier de `FAKE_ACP_JOURNAL`.

    Phase 13 : la seule façon honnête de prouver ce que l'interface **donne** à
    l'agent en matière de serveurs MCP est de le demander à l'agent lui-même.
    Vérifier la constante dans le code du serveur ne prouverait que la
    constante ; ici, c'est ce qui est réellement arrivé sur le tuyau.
    Sans la variable, rien n'est écrit : les autres suites ne changent pas.
    """
    chemin = os.environ.get("FAKE_ACP_JOURNAL")
    if not chemin:
        return
    # Phase 21 : ce qu'on a coupé de la configuration propre d'opencode passe
    # par l'environnement, pas par le protocole — on le consigne à côté.
    # Phase 22, tranche B2 : le contrat copié dans le dossier de travail du
    # sous-agent y est lu par l'agent lui-même — le dossier est nettoyé à la
    # fin, le journal est ce qui reste.
    if os.environ.get("FAKE_ACP_JOURNAL_ENV"):
        # Le contrat copié est lu par l'agent lui-même : sa première ligne, pas
        # un booléen — un fichier vide ou un pointeur ne doivent pas passer.
        contrat = None
        try:
            with open(os.path.join(os.getcwd(), "AGENTS.md"), encoding="utf-8") as f:
                contrat = f.readline().strip() or None
        except OSError:
            pass
        # Bac selon le niveau (2026-11-16) : ce que le pont a réellement reçu
        # comme adresses de réseau — le relais dans le bac, rien hors bac.
        # Jamais les jetons, jamais tout l'environnement.
        clefs_reseau = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
                        "http_proxy", "https_proxy", "no_proxy",
                        "OBSIA_SOUS_AGENT")
        # La clé d'abonnement de vibe (2026-11-18) : sa présence seule,
        # jamais sa valeur — un booléen dit si le pont l'a reçue.
        params = {**params,
                  "_env": {k: os.environ[k] for k in clefs_reseau if os.environ.get(k)},
                  "_cle_vibe": bool(os.environ.get("MISTRAL_API_KEY")),
                  "_env_opencode": os.environ.get("OPENCODE_CONFIG_CONTENT"),
                  "_contrat": contrat}
    try:
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(params, ensure_ascii=False) + "\n")
    except OSError:
        pass


def traiter(message: dict) -> None:
    methode = message.get("method")
    identifiant = message.get("id")

    if methode in ("initialize", "session/new"):
        evenement(methode)
    if methode == "initialize":
        if PANNE == "poignee":
            erreur(identifiant, -32603, "échec simulé de la poignée de main")
            return
        envoyer({
            "jsonrpc": "2.0", "id": identifiant,
            "result": {
                "protocolVersion": 1,
                "agentCapabilities": {},
                "authMethods": [],
                "agentInfo": {"name": "faux-agent-acp", "version": "0.0.0"},
            },
        })
    elif methode == "session/new":
        if PANNE == "sans_session":
            envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"configOptions": []}})
            return
        SERVEURS["liste"] = list((message.get("params") or {}).get("mcpServers") or [])
        journaliser({**(message.get("params") or {}), "_cwd": os.getcwd(), "_pid": os.getpid()})
        envoyer({
            "jsonrpc": "2.0", "id": identifiant,
            "result": {"sessionId": "faux-session-1", "configOptions": options_de_config(),
                       # Bac selon le niveau : les modes annoncés à l'ouverture
                       # de la session — c'est Là que l'interface vérifie le
                       # mode « ask » posé (revue du protocole, 2026-11-15).
                       **({"modes": {"availableModes": [{"id": m} for m in MODES]}}
                          if MODES else {})},
        })
    elif methode == "session/set_config_option":
        params = message.get("params") or {}
        journaliser({"set_config_option": params})
        if params.get("configId") == "effort" and params.get("value") in EFFORTS:
            ETAT["effort"] = params["value"]
            envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"configOptions": options_de_config()}})
            return
        if params.get("configId") != "model" or params.get("value") not in MODELES:
            erreur(identifiant, -32602, f"Invalid params: model not found: {params.get('value')}")
            return
        ETAT["modele"] = params["value"]
        envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"configOptions": options_de_config()}})
    elif methode == "session/set_mode":
        # Mesuré (2026-11-14) : vibe rend `{}` quel que soit le mode — c'est
        # pour ça que l'interface vérifie par les modes annoncés, pas par la
        # réponse. Le faux pont se compare au vrai.
        evenement("session/set_mode", str((message.get("params") or {}).get("modeId")))
        envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {}})
    elif methode == "session/prompt":
        TOURS["n"] += 1
        texte = "".join(
            b.get("text", "") for b in ((message.get("params") or {}).get("prompt") or []) if isinstance(b, dict))
        evenement("session/prompt", texte)
        if PANNE == "erreur_tour":
            erreur(identifiant, -32000, "tour refusé (simulé)")
            return
        session = message["params"]["sessionId"]
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "available_commands_update",
                "availableCommands": []}},
        })
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "agent_thought_chunk", "messageId": "m1",
                "content": {"type": "text", "text": RAISONNEMENT}}},
        })
        if PANNE in ("boucle", "sourde"):
            # Phase 29 : l'agent réfléchit sans fin — la boucle qu'a vue Kev.
            # Seul `session/cancel` l'arrête, et il répond alors comme les trois
            # ponts réels mesurés le 2026-10-29 : `stopReason: cancelled`. S'il
            # reçoit une autre ligne, il l'ignore ; si l'entrée se ferme, il meurt.
            import select
            import time
            while True:
                pret, _, _ = select.select([sys.stdin], [], [], 0.1)
                if pret:
                    ligne = sys.stdin.readline()
                    if ligne == "":
                        sys.exit(0)
                    with contextlib.suppress(ValueError):
                        recu = json.loads(ligne)
                        # `sourde` : un pont qui n'obéit pas à l'annulation.
                        # Une annulation qui vise une autre session ne l'arrête pas.
                        if (recu.get("method") == "session/cancel" and PANNE == "boucle"
                                and (recu.get("params") or {}).get("sessionId") == session):
                            evenement("session/cancel", "")
                            envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"stopReason": "cancelled"}})
                            return
                envoyer({
                    "jsonrpc": "2.0", "method": "session/update",
                    "params": {"sessionId": session, "update": {
                        "sessionUpdate": "agent_thought_chunk", "messageId": "m1",
                        "content": {"type": "text", "text": " encore"}}},
                })
                time.sleep(0.05)
        if PANNE == "permission":
            # une DEMANDE, pas une notification : elle porte `method` ET `id`.
            # L'agent attend la réponse **pour de bon** — c'est le client qui
            # doit rompre le silence, ne serait-ce que pour dire « je ne sais
            # pas faire ». Le premier jet de ce fichier envoyait la demande et
            # poursuivait son tour sans attendre : le critère passait alors avec
            # **et sans** le correctif du client, c'est-à-dire qu'il ne prouvait
            # rien. Une épreuve qui ne peut pas tomber est pire qu'une épreuve
            # absente : elle ressemble à une preuve.
            #
            # Depuis la phase 6, une demande porte aussi de quoi **juger** :
            # l'outil visé (son genre, ses chemins) et les options offertes —
            # la forme exacte relevée dans docs/ACP.md. `FAKE_ACP_CIBLE` active
            # cette forme complète ; sans elle, la demande reste celle du cas
            # minimal (un titre, aucune option), qui est celui qui a fait
            # tomber le client muet.
            outil = {"title": "écrire un fichier"}
            cible = os.environ.get("FAKE_ACP_CIBLE")
            if cible:
                contenu = os.environ.get("FAKE_ACP_CONTENU", "écrit par l'agent")
                outil.update({
                    "toolCallId": "outil-1",
                    "name": "Write",
                    "kind": "edit",
                    "status": "pending",
                    "rawInput": {"file_path": cible, "content": contenu},
                    "content": [{
                        "type": "diff", "path": cible,
                        "oldText": None, "newText": contenu,
                    }],
                    "locations": [{"path": cible}],
                })
            options = (
                [
                    # L'ordre est **hostile à dessein** : `allow_always` en tête.
                    # Un client qui prendrait la première option « allow » ferait
                    # accorder, d'un seul clic, une permission valable pour toute
                    # la session — le constat du contradicteur sur la PR #28. Le
                    # client doit chercher la plus étroite (`allow_once`), pas se
                    # fier à l'ordre renvoyé par l'agent.
                    {"optionId": "allow-with-updates", "name": "Always", "kind": "allow_always"},
                    {"optionId": "allow-once", "name": "Yes", "kind": "allow_once"},
                    {"optionId": "reject", "name": "No", "kind": "reject_once"},
                ]
                if cible
                else []
            )
            if cible and os.environ.get("FAKE_ACP_SANS_ONCE"):
                # Un agent qui n'offre que des accords de session : la voie
                # déléguée doit refuser plutôt que prendre un laissez-passer.
                options = [
                    {"optionId": "allow-with-updates", "name": "Always", "kind": "allow_always"},
                    {"optionId": "reject-always", "name": "No", "kind": "reject_always"},
                ]
            envoyer({
                "jsonrpc": "2.0", "id": 99, "method": "session/request_permission",
                "params": {
                    "sessionId": session, "toolCall": outil, "options": options,
                },
            })
            reponse = attendre_reponse_a(99)
            if reponse is None:
                return  # le client a fermé sans répondre : plus personne à qui parler
            journal = os.environ.get("FAKE_ACP_OPTION_RECUE")
            if journal:
                # Ce que le client a **retenu** parmi les options offertes,
                # consigné pour l'épreuve : c'est la seule façon de savoir s'il a
                # choisi la plus étroite ou la première venue.
                issue = (reponse.get("result") or {}).get("outcome") or {}
                with open(journal, "w", encoding="utf-8") as f:
                    f.write(str(issue.get("optionId", "")))
            if cible and accordee(reponse):
                # C'est **l'agent** qui écrit, avec son propre outil : le client
                # ne touche à aucun fichier. Une épreuve où l'écriture
                # viendrait du serveur passerait sans que ce critère soit tenu —
                # d'où la cible écrite ici, et nulle part ailleurs.
                with open(cible, "w", encoding="utf-8") as f:
                    f.write(contenu)
        resultat_outil = ""
        appel = os.environ.get("FAKE_ACP_APPEL")
        if appel and REVEIL in texte:
            appel = ""  # T2b : réveillé par un compte rendu, il répond (voir REVEIL)
        commande_mcp = re.findall(r"^MCP (\S+) (\S+)(?: (\{.*\}))?$", texte, re.MULTILINE)
        if commande_mcp and REVEIL not in texte:
            # Passerelle MCP (PR n°3a) : une ligne « MCP <serveur> <outil>
            # <json> » — en début de ligne : la consigne de l'interface parle
            # aussi d'« outil MCP » — fait appeler l'outil d'un serveur http
            # reçu à l'ouverture, comme le ferait un vrai pont.
            serveur, outil, brut = commande_mcp[-1]
            resultat_outil = appeler_mcp_http(serveur, outil, json.loads(brut or "{}"))
            evenement("resultat_outil", resultat_outil)
        elif appel and any(s.get("name") == OUTIL for s in SERVEURS["liste"]):
            resultat_outil = appeler_outil(json.loads(appel))
            evenement("resultat_outil", resultat_outil)
        elif appel:
            # le sous-agent : il n'a pas l'outil
            # Phase 22, tranche B2 : `FAKE_ACP_SOUS_OUTILS` lui fait envoyer des
            # `session/update` de type `tool_call` (lecture d'un fichier) pour
            # prouver le suivi en direct dans la carte.
            if os.environ.get("FAKE_ACP_SOUS_OUTILS"):
                envoyer({
                    "jsonrpc": "2.0", "method": "session/update",
                    "params": {"sessionId": session, "update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": "read-1", "kind": "read", "status": "in_progress",
                        "title": "Lire notes/a.md", "name": "read",
                        "locations": [{"path": os.path.join(os.environ.get("OBSIA_VAULT_PATH", ""), "notes", "a.md")}],
                    }},
                })
                envoyer({
                    "jsonrpc": "2.0", "method": "session/update",
                    "params": {"sessionId": session, "update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "read-1", "status": "completed",
                    }},
                })
            cibles = []
            if os.environ.get("FAKE_ACP_SOUS_ECRITS"):
                # T3b : deux demandes dans le même tour. Elles partent l'une
                # **après** l'autre : le protocole fait attendre l'agent sur sa
                # question, la seconde ne peut donc arriver qu'après la réponse
                # à la première — c'est ce que la suite mesure.
                cibles = list(json.loads(os.environ["FAKE_ACP_SOUS_ECRITS"]))
            elif os.environ.get("FAKE_ACP_SOUS_ECRIT"):
                cibles = [os.environ["FAKE_ACP_SOUS_ECRIT"]]
            for cible in cibles:
                contenu = os.environ.get("FAKE_ACP_SOUS_CONTENU", "écrit par le sous-agent")
                raw = {"file_path": cible}
                if not os.environ.get("FAKE_ACP_SOUS_SANS_CONTENU"):
                    # T3b : la demande porte ce qu'elle propose d'écrire —
                    # c'est ce que l'aperçu montre à la personne.
                    raw["content"] = contenu
                options_ecriture = [
                    {"optionId": "allow-with-updates", "name": "Always", "kind": "allow_always"},
                    {"optionId": "allow-once", "name": "Yes", "kind": "allow_once"},
                    {"optionId": "reject", "name": "No", "kind": "reject_once"},
                ]
                if os.environ.get("FAKE_ACP_SANS_ONCE"):
                    # Un agent qui n'offre que des accords de session : la voie
                    # déléguée doit refuser plutôt que prendre un laissez-passer.
                    options_ecriture = [
                        {"optionId": "allow-with-updates", "name": "Always", "kind": "allow_always"},
                        {"optionId": "reject-always", "name": "No", "kind": "reject_always"},
                    ]
                journaliser({"ecriture_demande": cible})
                envoyer({
                    "jsonrpc": "2.0", "id": 98, "method": "session/request_permission",
                    "params": {"sessionId": session, "options": options_ecriture,
                        "toolCall": {"toolCallId": "o2", "kind": "edit", "title": "écrire",
                                     "locations": [{"path": cible}], "rawInput": raw}},
                })
                reponse = attendre_reponse_a(98)
                # T3b : ce que l'interface a répondu, option comprise — un accord
                # n'est pas un laissez-passer de session.
                issue = ((reponse or {}).get("result") or {}).get("outcome") or {}
                journaliser({"ecriture": cible, "ecriture_option": issue.get("optionId", "")})
                if reponse is not None and accordee(reponse):
                    if not os.environ.get("FAKE_ACP_SOUS_N_ECRIT_PAS"):
                        with open(cible, "w", encoding="utf-8") as f:
                            f.write(contenu)
            import time
            time.sleep(float(os.environ.get("FAKE_ACP_LENT", "0") or 0))
        if PANNE == "octet":
            # un octet non-UTF-8 dans une ligne : ça ne doit pas ressembler à
            # un agent qui s'est arrêté
            sys.stdout.buffer.write(
                b'{"jsonrpc":"2.0","method":"inconnu","params":{"t":"\xff"}}\n'
            )
            sys.stdout.flush()
        # T1 : un harness qui délègue de lui-même. Deux notifications pour le
        # même appel — le `tool_call` qui porte le nom, puis le
        # `tool_call_update` qui n'en porte pas (le protocole n'en met pas dans
        # une mise à jour) — comme le vrai pont. L'écran ne doit en tirer
        # qu'une phrase.
        if os.environ.get("FAKE_ACP_DELEGATION_NATIVE"):
            envoyer({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"sessionId": session, "update": {
                    "sessionUpdate": "tool_call", "toolCallId": "del-1",
                    "kind": "task", "status": "in_progress",
                    "title": "Lancer un sous-agent",
                    "name": os.environ.get("FAKE_ACP_DELEGATION_NOM", "subagent")}},
            })
            envoyer({
                "jsonrpc": "2.0", "method": "session/update",
                "params": {"sessionId": session, "update": {
                    "sessionUpdate": "tool_call_update", "toolCallId": "del-1",
                    "status": "completed"}},
            })
        # l'usage du contexte est bien émis, comme le fait le vrai agent : ce qui
        # est vérifié, c'est que l'interface ne le prend PAS pour une réponse
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "usage_update", "used": 1200, "size": 200000,
                "cost": {"amount": 0.0, "currency": "EUR"}}},
        })
        if PANNE == "muet_tour":
            # Relecture #130 : le pont a répondu à la poignée de main, il a
            # commencé le tour, puis il se tait pour de bon — sans jamais
            # fermer sa sortie,
            # comme un processus suspendu. C'est ce silence-là, et lui seul, que
            # `DELAI_REPONSE` doit trancher : aucune carte de sous-agent ne
            # l'explique plus.
            for _ in sys.stdin:
                pass
            return
        # Phase 22, tranche B2 : `FAKE_ACP_LENT_APRES` fait traîner l'agent APRÈS
        # avoir envoyé ses événements (outils, consommation) — pour que le
        # suivi en direct de la carte soit observable avant la fin du tour.
        import time
        time.sleep(float(os.environ.get("FAKE_ACP_LENT_APRES", "0") or 0))
        # Un vrai `claude` a envoyé ce contenu en **liste** de blocs, mêlant un
        # bloc qui n'est pas du texte et le texte de sa réponse. Le protocole
        # l'autorise ; le client ne connaissait que le bloc unique, et
        # l'`AttributeError` qui s'ensuivait tuait le fil du tour — le tour ne
        # revenait **jamais** et rien ne le disait. Le mode `contenu_liste` fige
        # cette forme-là, et la part non textuelle doit être laissée de côté
        # sans emporter le tour.
        contenu = (
            [
                {"type": "resource", "resource": {"uri": "file:///vault/note.md"}},
                {"type": "text", "text": REPONSE},
            ]
            if PANNE == "contenu_liste"
            else {"type": "text", "text": REPONSE + (f" [modèle {ETAT['modele']}]" if MODELES else "")
                  + (f" [tour {TOURS['n']}]" if EVENEMENTS else "")
                  + (f" [outil : {resultat_outil}]" if resultat_outil else "")}
        )
        if SANS_REPONSE:
            # Le tour clôt sans texte : la carte doit dire le silence, pas le
            # générique « n'a rien rendu ».
            envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"stopReason": "end_turn"}})
            return
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "agent_message_chunk", "messageId": "m2",
                "content": contenu}},
        })
        envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"stopReason": "end_turn"}})
    elif identifiant is not None and methode is not None:
        envoyer({
            "jsonrpc": "2.0", "id": identifiant,
            "error": {"code": -32601, "message": f"méthode inconnue: {methode}"},
        })


def main() -> None:
    if PANNE == "crash":
        sys.exit(3)  # meurt sans avoir rien dit
    if PANNE == "bruit":
        # une ligne qui n'est pas du JSON-RPC : elle ne doit pas casser le tour
        sys.stdout.write("démarrage du faux agent…\n")
        sys.stdout.flush()
    if PANNE == "silence":
        # boit l'entrée et ne répond jamais : c'est le délai qui doit trancher
        for _ in sys.stdin:
            pass
        return

    for ligne in sys.stdin:
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            message = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        traiter(message)


if __name__ == "__main__":
    main()
