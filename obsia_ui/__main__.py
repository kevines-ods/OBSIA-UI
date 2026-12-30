"""Point d'entrée : `python3 -m obsia_ui`.

Tranche 1a de la Phase 1 (docs/PLAN.md) : une session, l'agent `assistant`,
un modèle local (Ollama à l'époque, retiré en phase 27), l'état suivi en direct (SSE) et persistant. Rien d'autre
— voir obsia_ui/server.py pour le détail des routes et ce qui manque
encore (multi-sessions, QR : tranche 1c).
"""

from datetime import datetime

from . import blindage, config, server


def main() -> None:
    blindage.fermer_le_processus()
    cfg = config.charger()
    blindage.oublier_le_jeton()
    serveur = server.construire_serveur(cfg)
    # Horodatée, la bannière date aussi les arrêts : rien n'écrit la mort d'un
    # serveur, mais la bannière suivante borne la fenêtre dans le journal.
    instant = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{instant} — OBSIA-UI (tranche 1a) à l'écoute sur http://{cfg.hote}:{cfg.port}")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()


if __name__ == "__main__":
    main()
