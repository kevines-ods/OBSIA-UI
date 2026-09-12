"""Point d'entrée : `python3 -m obsia_link`.

Tranche 1a de la Phase 1 (docs/PLAN.md) : une session, l'agent `assistant`,
un modèle Ollama, l'état suivi en direct (SSE) et persistant. Rien d'autre
— voir obsia_link/server.py pour le détail des routes et ce qui manque
encore (validation d'actions, multi-sessions, QR : tranches 1b et 1c).
"""

from . import config, server


def main() -> None:
    cfg = config.charger()
    serveur = server.construire_serveur(cfg)
    print(f"obsia-link (tranche 1a) à l'écoute sur http://{cfg.hote}:{cfg.port}")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()
