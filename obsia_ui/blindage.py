"""Ce que le service cache aux processus de son propre utilisateur.

Un agent ACP tourne sous le même compte que le serveur. Son environnement est
débarrassé des `OBSIA_UI_*` (`providers.acp.environnement_de_l_agent`), mais il
pouvait relire ceux du **serveur** dans `/proc/<pid>/environ` — donc prendre le
jeton et accepter ses propres demandes. Reproduit le 2026-12-22.

Ce que ce module ne ferme pas : un agent hors bac, sous le même compte, peut
encore lancer `sops` avec la clé age de l'utilisateur. Seul un compte séparé, ou
un bac, ferme cette voie-là.
"""

from __future__ import annotations

import ctypes
import os
import sys

#: `PR_SET_DUMPABLE` de `<sys/prctl.h>`.
_PR_SET_DUMPABLE = 4


def fermer_le_processus() -> bool:
    """Rend l'environnement et la mémoire de ce processus illisibles aux autres
    processus du même utilisateur (root garde l'accès). Rend `False`, et le dit,
    si Linux refuse ; sans objet ailleurs.

    Le réglage tombe à l'`exec` : les agents et les bacs lancés d'ici n'en
    héritent pas. Contrepartie : `ss -p` ne montre plus le pid du service à son
    propriétaire — `lancer-obsia-ui.sh` le reconnaît donc par son cgroup."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        ferme = ctypes.CDLL(None, use_errno=True).prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0) == 0
    except (OSError, AttributeError):
        ferme = False
    if not ferme:
        print("ATTENTION : l'environnement du service reste lisible par les agents "
              "du même utilisateur (prctl refusé).", file=sys.stderr)
    return ferme


def oublier_le_jeton() -> None:
    """Retire le jeton de l'environnement une fois la configuration lue : aucun
    processus lancé ensuite — le terminal, un script du coffre — n'en hérite."""
    os.environ.pop("OBSIA_UI_TOKEN", None)
