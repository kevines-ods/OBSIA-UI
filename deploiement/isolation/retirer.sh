#!/bin/bash
# Défait installer.sh : sudo bash deploiement/isolation/retirer.sh [--utilisateurs]
# Vider d'abord OBSIA_UI_ISOLATION et redémarrer l'interface.
# --utilisateurs : supprime aussi les comptes et leurs connexions (sans retour).
set -uo pipefail
[ "$(id -u)" = 0 ] || { echo "À lancer avec sudo." >&2; exit 1; }
# En root, rien ne se charge du dossier d'où l'on appelle.
cd /
systemctl stop 'obsia-agent-*.service'
UTILISATEURS=$(python3 -I -c 'import json; print(*json.load(open("/etc/obsia-ui/isolation.json"))["utilisateurs"])' 2>/dev/null)
rm -f /etc/sudoers.d/obsia-agents /etc/tmpfiles.d/obsia-agents.conf /etc/obsia-ui/isolation.json
rm -rf /usr/local/libexec/obsia-ui /opt/obsia-agents /run/obsia-agents
if [ "${1:-}" = --utilisateurs ]; then
    for u in $UTILISATEURS; do
        case "$u" in obsia-admin|obsia-code|obsia-notes|obsia-lecture) userdel -r "$u" ;; esac
    done
fi
echo "Retiré."
