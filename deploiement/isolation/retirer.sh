#!/bin/bash
# Défait installer.sh : sudo bash deploiement/isolation/retirer.sh [--utilisateurs]
# Vider d'abord OBSIA_UI_ISOLATION et redémarrer l'interface.
# --utilisateurs : supprime aussi les comptes et leurs connexions (sans retour).
set -uo pipefail
[ "$(id -u)" = 0 ] || { echo "À lancer avec sudo." >&2; exit 1; }
# En root, rien ne se charge du dossier d'où l'on appelle.
cd /
systemctl stop 'obsia-agent-*.service' 'obsia-commande-*.service'
COMPTE=${SUDO_USER:-}
COFFRE=$(python3 -I -c 'import json; print(json.load(open("/etc/obsia-ui/isolation.json"))["coffre"])' 2>/dev/null || true)
OUVERTURE=/usr/local/libexec/obsia-ui/ouverture.py
if [ -n "$COMPTE" ] && [ "$COMPTE" != root ] && [ -d "$COFFRE" ] && [ -f "$OUVERTURE" ]; then
    for u in obsia-admin obsia-code obsia-notes; do
        n=$(id -u "$u" 2>/dev/null) || continue
        # Ses notes reviennent à la personne, puis ses droits disparaissent.
        find "$COFFRE" -xdev -uid "$n" -exec chown -h "$COMPTE:" {} +
        sudo -u "$COMPTE" /usr/bin/python3 -I "$OUVERTURE" retirer "$COFFRE" "$n" >/dev/null \
            || echo "Les droits de $u sur le coffre n'ont pas pu être retirés." >&2
    done
fi
rm -f /etc/sudoers.d/obsia-agents /etc/tmpfiles.d/obsia-agents.conf /etc/obsia-ui/isolation.json
rm -rf /usr/local/libexec/obsia-ui /opt/obsia-agents /run/obsia-agents
if [ "${1:-}" = --utilisateurs ]; then
    for u in obsia-admin obsia-code obsia-notes obsia-lecture; do
        id "$u" >/dev/null 2>&1 || continue
        userdel -r "$u" || { echo "Le compte $u n'a pas pu être supprimé." >&2; exit 1; }
    done
fi
echo "Retiré."
