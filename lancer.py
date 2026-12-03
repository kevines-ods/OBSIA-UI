#!/usr/bin/env python3
"""Lance OBSIA-UI au premier plan, sous Linux comme sous Windows.

    python3 lancer.py            (Windows : py -3 lancer.py)
    python3 lancer.py --appairer affiche aussi l'adresse d'appairage

Détail : obsia_ui/lanceur.py. Le lanceur de service (systemd) reste
lancer-obsia-ui.sh.
"""
import sys

from obsia_ui import lanceur

if __name__ == "__main__":
    sys.exit(lanceur.main())
