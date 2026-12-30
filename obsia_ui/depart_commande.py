"""Le départ d'une commande longue sous le compte de l'interface, dans sa propre unité.

Le pendant de `deploiement/isolation/depart.py`, sans changement d'utilisateur : une ligne
JSON sur l'entrée, tout ce que dit la commande sur la sortie, son code seul sur l'erreur.
"""
import json
import subprocess
import sys


def main():
    try:
        demande = json.loads(sys.stdin.buffer.readline())
        code = subprocess.run(demande["argv"], cwd=demande["dossier"], env=demande["env"],
                              stdin=subprocess.DEVNULL, stderr=1).returncode
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"la commande n'est pas partie ({type(exc).__name__})")
    sys.stderr.write(json.dumps({"code": code if code >= 0 else 128 - code}))


main()
