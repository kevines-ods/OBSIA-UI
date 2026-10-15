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

Il ne touche à rien — il répond, c'est tout.
"""
import json
import os
import sys

REPONSE = "Bonjour, c'est le faux agent."
RAISONNEMENT = "Je réfléchis à la demande."

#: La panne demandée, ou la chaîne vide (comportement normal).
PANNE = os.environ.get("FAKE_ACP_PANNE", "")


def erreur(identifiant, code: int, message: str) -> None:
    envoyer({"jsonrpc": "2.0", "id": identifiant, "error": {"code": code, "message": message}})


def envoyer(objet: dict) -> None:
    sys.stdout.write(json.dumps(objet) + "\n")
    sys.stdout.flush()


def attendre_reponse_a(identifiant: int) -> bool:
    """Lit l'entrée **jusqu'à** la réponse à `identifiant`. Rend `False` si le
    client ferme l'entrée sans avoir répondu.

    C'est la seule chose qui rende l'épreuve falsifiable : un agent qui a posé
    une question n'agit plus avant qu'on lui réponde. Tout ce qui n'est pas la
    réponse attendue est ignoré — on ne parle pas par-dessus la question."""
    while True:
        ligne = sys.stdin.readline()
        if ligne == "":
            return False
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            message = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if message.get("id") == identifiant:
            return True


def traiter(message: dict) -> None:
    methode = message.get("method")
    identifiant = message.get("id")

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
        envoyer({
            "jsonrpc": "2.0", "id": identifiant,
            "result": {"sessionId": "faux-session-1", "configOptions": []},
        })
    elif methode == "session/prompt":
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
        if PANNE == "permission":
            # une DEMANDE, pas une notification : elle porte `method` ET `id`.
            # L'agent attend la réponse **pour de bon** — c'est le client qui
            # doit rompre le silence, ne serait-ce que pour dire « je ne sais
            # pas faire ». Le premier jet de ce fichier envoyait la demande et
            # poursuivait son tour sans attendre : le critère passait alors avec
            # **et sans** le correctif du client, c'est-à-dire qu'il ne prouvait
            # rien. Une épreuve qui ne peut pas tomber est pire qu'une épreuve
            # absente : elle ressemble à une preuve.
            envoyer({
                "jsonrpc": "2.0", "id": 99, "method": "session/request_permission",
                "params": {"sessionId": session, "toolCall": {"title": "écrire un fichier"}},
            })
            if not attendre_reponse_a(99):
                return  # le client a fermé sans répondre : plus personne à qui parler
        if PANNE == "octet":
            # un octet non-UTF-8 dans une ligne : ça ne doit pas ressembler à
            # un agent qui s'est arrêté
            sys.stdout.buffer.write(
                b'{"jsonrpc":"2.0","method":"inconnu","params":{"t":"\xff"}}\n'
            )
            sys.stdout.flush()
        # l'usage du contexte est bien émis, comme le fait le vrai agent : ce qui
        # est vérifié, c'est que l'interface ne le prend PAS pour une réponse
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "usage_update", "used": 1200, "size": 200000,
                "cost": {"amount": 0.0, "currency": "EUR"}}},
        })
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
            else {"type": "text", "text": REPONSE}
        )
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
