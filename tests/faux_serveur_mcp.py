"""Faux serveur MCP pour les tests : JSON-RPC ligne par ligne sur stdio.

Deux outils : `lire_note` (lecture) et `envoyer` (effet externe). Le mode,
premier argument, fait mal se conduire le serveur : `muet` ne répond jamais,
`meurt` s'arrête après l'initialisation, `meurt_lentement` aussi, mais ferme son entrée une demi-seconde avant, `meurt_appel` au premier appel, `erreur` rend une erreur à l'appel,
`vide` ne publie aucun outil.
"""
import json
import os
import sys
import time

MODE = sys.argv[1] if len(sys.argv) > 1 else "normal"
OUTILS = [
    {"name": "lire_note", "description": "Lit une note.",
     "inputSchema": {"type": "object", "properties": {"nom": {"type": "string"}},
                     "required": ["nom"]}},
    {"name": "envoyer", "description": "Envoie un message.",
     "inputSchema": {"type": "object", "properties": {"texte": {"type": "string"}}}},
]


def repondre(ident, resultat=None, erreur=None):
    message = {"jsonrpc": "2.0", "id": ident}
    message["error" if erreur else "result"] = erreur or resultat
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


for ligne in sys.stdin:
    if MODE == "muet":
        continue
    requete = json.loads(ligne)
    methode, ident = requete.get("method"), requete.get("id")
    if ident is None:
        continue  # notification
    if methode == "initialize":
        if MODE == "meurt_lentement":
            os.close(0)  # avant de répondre : la prochaine écriture du client échoue à coup sûr
        repondre(ident, {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                         "serverInfo": {"name": "faux", "version": "1"}})
        if MODE in ("meurt", "meurt_lentement"):
            time.sleep(0.5 if MODE == "meurt_lentement" else 0)
            sys.stderr.write("cle API absente\n")
            sys.stderr.flush()
            os._exit(3)
    elif methode == "tools/list":
        repondre(ident, {"tools": [] if MODE == "vide" else OUTILS})
    elif methode == "tools/call":
        p = requete.get("params") or {}
        if MODE == "meurt_appel":
            sys.exit(4)
        if MODE == "env":
            repondre(ident, {"content": [{"type": "text", "text": " ".join(sorted(os.environ))}]})
            continue
        if MODE == "geant":
            sys.stdout.write("x" * 9_000_000)
            sys.stdout.flush()
            continue
        if MODE == "erreur":
            repondre(ident, erreur={"code": -32000, "message": "panne simulée"})
        else:
            repondre(ident, {"content": [{"type": "text",
                                          "text": f"{p.get('name')} {json.dumps(p.get('arguments'), sort_keys=True)}"}]})
    else:
        repondre(ident, erreur={"code": -32601, "message": "inconnu"})
