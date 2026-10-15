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

Il ne touche à rien — il répond, c'est tout.
"""
import json
import sys

REPONSE = "Bonjour, c'est le faux agent."
RAISONNEMENT = "Je réfléchis à la demande."


def envoyer(objet: dict) -> None:
    sys.stdout.write(json.dumps(objet) + "\n")
    sys.stdout.flush()


def traiter(message: dict) -> None:
    methode = message.get("method")
    identifiant = message.get("id")

    if methode == "initialize":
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
        envoyer({
            "jsonrpc": "2.0", "id": identifiant,
            "result": {"sessionId": "faux-session-1", "configOptions": []},
        })
    elif methode == "session/prompt":
        session = message["params"]["sessionId"]
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "agent_thought_chunk", "messageId": "m1",
                "content": {"type": "text", "text": RAISONNEMENT}}},
        })
        envoyer({
            "jsonrpc": "2.0", "method": "session/update",
            "params": {"sessionId": session, "update": {
                "sessionUpdate": "agent_message_chunk", "messageId": "m2",
                "content": {"type": "text", "text": REPONSE}}},
        })
        envoyer({"jsonrpc": "2.0", "id": identifiant, "result": {"stopReason": "end_turn"}})
    elif identifiant is not None:
        envoyer({
            "jsonrpc": "2.0", "id": identifiant,
            "error": {"code": -32601, "message": f"méthode inconnue: {methode}"},
        })


def main() -> None:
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
