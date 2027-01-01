#!/bin/bash
# Installe l'isolation des agents (Linux, systemd, sudo). À relancer pour mettre à
# jour claude, vibe ou opencode, ou pour ajouter un utilisateur.
#
#   sudo bash deploiement/isolation/installer.sh [--joindre <adresses>] <coffre> <utilisateur> [<utilisateur>…]
#
# Le réseau privé est fermé aux agents, sauf à obsia-admin. `--joindre` y ouvre des adresses
# IP, séparées par des virgules : celle d'une recherche web locale, par exemple. Sans elle, celles
# du passage d'avant restent ; `--joindre aucune` les referme.
# Utilisateurs connus : obsia-admin, obsia-code, obsia-notes, obsia-lecture.
# Se défait par retirer.sh. Ne lit et n'écrit aucun secret.
set -euo pipefail

ICI=$(cd "$(dirname "$0")" && pwd)
LIB=/usr/local/libexec/obsia-ui
OPT=/opt/obsia-agents
CONF=/etc/obsia-ui/isolation.json
RENCONTRE=/run/obsia-agents
TMPFILES=/etc/tmpfiles.d/obsia-agents.conf
REGLE=/etc/sudoers.d/obsia-agents

arret() { echo "$1" >&2; exit 1; }
[ "$(id -u)" = 0 ] || arret "À lancer avec sudo."
COMPTE=${SUDO_USER:-}
[ -n "$COMPTE" ] && [ "$COMPTE" != root ] || arret "À lancer par sudo depuis le compte de l'interface."
JOINDRE=
if [ "${1:-}" = --joindre ]; then JOINDRE=${2:-vide}; shift; shift || true; fi
[ $# -ge 2 ] || arret "Usage : installer.sh [--joindre <adresses>] <coffre> <utilisateur> [<utilisateur>…]"
COFFRE=$(realpath -e "$1"); shift
# En root, rien ne se charge du dossier d'où l'on appelle.
cd /
# Ceux déjà installés le restent, même non renommés.
DEJA=$(python3 -I -c 'import json, sys; print(*json.load(open(sys.argv[1]))["utilisateurs"])' "$CONF" 2>/dev/null || true)
for u in $DEJA; do case " $* " in *" $u "*) ;; *) set -- "$@" "$u" ;; esac; done
[ -d "$COFFRE" ] || arret "Coffre introuvable."
for u in "$@"; do
    case "$u" in obsia-admin|obsia-code|obsia-notes|obsia-lecture) ;; *) arret "Utilisateur inconnu : $u" ;; esac
done
JOINDRE=$(python3 -I -c '
import ipaddress, json, sys
dit, pose = sys.argv[1:]
if dit:
    adresses = [] if dit == "aucune" else [str(ipaddress.ip_address(a.strip())) for a in dit.split(",")]
else:
    try:
        adresses = json.load(open(pose)).get("joindre", [])
    except FileNotFoundError:
        adresses = []
    except (OSError, ValueError):
        sys.exit(3)
print(json.dumps(adresses))' "$JOINDRE" "$CONF" 2>/dev/null) || { [ $? = 3 ] && arret "Configuration illisible : $CONF. Dire quelles adresses ouvrir, par --joindre <adresses> ou --joindre aucune."
    arret "--joindre attend des adresses IP séparées par des virgules, ou « aucune »."; }
for outil in bwrap systemd-run visudo node getfacl ip; do
    command -v "$outil" >/dev/null || arret "Il manque : $outil"
done
[ -z "$(systemctl list-units --plain --no-legend 'obsia-agent-*.service' 'obsia-commande-*.service')" ] \
    || arret "Des agents isolés ou leurs commandes tournent : arrêter l'interface, attendre la fin des commandes, puis relancer."
MAISON=$(getent passwd "$COMPTE" | cut -d: -f6)
# Les programmes tels que le compte de l'interface les voit.
sien() { sudo -u "$COMPTE" -H bash -lc "$1"; }

# Avant tout changement : l'état des droits du coffre, si un utilisateur y écrira. Relevé
# en root, en lecture seule et sans suivre de lien : un dossier fermé au compte passe aussi.
SAUVE=
for u in "$@"; do [ "$u" = obsia-lecture ] || SAUVE="$MAISON/.local/share/obsia-ui/droits-du-coffre-$(date +%Y%m%d-%H%M%S).acl"; done
if [ -n "$SAUVE" ]; then
    (cd "$COFFRE" && getfacl -RP .) | sudo -u "$COMPTE" -H bash -c 'umask 077; mkdir -p "$(dirname "$1")"; cat > "$1"' _ "$SAUVE" \
        || arret "Les droits du coffre n'ont pas pu être relevés : rien n'est installé ni changé."
fi

echo "1/5 programmes, dans $OPT"
PONT=$(ls -dt "$MAISON"/.local/share/obsia-ui/donnees/npm-claude/_npx/*/node_modules/@agentclientprotocol/claude-agent-acp \
              "$MAISON"/.npm/_npx/*/node_modules/@agentclientprotocol/claude-agent-acp 2>/dev/null | head -1 || true)
VIBE=$(sien 'readlink -f "$(command -v vibe-acp)"' || true); VIBE=${VIBE%/bin/vibe-acp}
OPENCODE=$(sien 'readlink -f "$(command -v opencode)"' || true)
NEUF=$(mktemp -d /opt/.obsia-agents.XXXXXX); mkdir "$NEUF/bin"
copier() { cp -r --no-dereference --preserve=mode,timestamps,links "$1" "$2"; }
if [ -n "$PONT" ]; then
    mkdir "$NEUF/pont-claude"; copier "${PONT%/node_modules/*}/node_modules" "$NEUF/pont-claude/"
    for b in "$NEUF"/pont-claude/node_modules/@anthropic-ai/claude-agent-sdk-linux-*/claude; do
        [ -x "$b" ] && ln -sf "..${b#"$NEUF"}" "$NEUF/bin/claude"
    done
    echo "    claude"
fi
if [ -n "$VIBE" ] && [ -d "$VIBE" ]; then
    copier "$VIBE" "$NEUF/vibe"
    grep -rlI "$VIBE" "$NEUF/vibe/bin" | xargs -r sed -i "s#$VIBE#$OPT/vibe#g"
    echo "    vibe"
fi
if [ -f "$OPENCODE" ]; then cp "$OPENCODE" "$NEUF/bin/opencode"; echo "    opencode"; fi
chown -hR root:root "$NEUF"; chmod -R a+rX,go-w "$NEUF"; chmod 755 "$NEUF"
rm -rf "$OPT"; mv "$NEUF" "$OPT"

echo "2/5 lanceur, dans $LIB"
install -d -o root -g root -m 755 "$LIB" "$(dirname "$CONF")"
install -o root -g root -m 755 "$ICI/lanceur" "$LIB/lanceur"
install -o root -g root -m 644 "$ICI/depart.py" "$ICI/connecter-vibe.py" "$ICI/../../obsia_ui/ouverture.py" "$LIB/"
T=$(mktemp)
sudo -u "$COMPTE" env -C "$ICI/../.." PYTHONDONTWRITEBYTECODE=1 python3 -c \
    'from obsia_ui import relais; print(relais.SOURCE_TRANSFEREUR.format(python="/usr/bin/python3"))' > "$T"
install -o root -g root -m 644 "$T" "$LIB/transfereur.py"
python3 -I -c 'import json, sys; print(json.dumps({"coffre": sys.argv[1], "joindre": json.loads(sys.argv[2]), "utilisateurs": sys.argv[3:]}))' "$COFFRE" "$JOINDRE" "$@" > "$T"
install -o root -g root -m 644 "$T" "$CONF"

echo "3/5 utilisateurs : $*"
printf 'd %s 0755 root root -\n' "$RENCONTRE" > "$TMPFILES"
for u in "$@"; do
    id "$u" >/dev/null 2>&1 || useradd --system --user-group --create-home --home-dir "/home/$u" \
        --shell /usr/sbin/nologin --comment "OBSIA, agents isolés" "$u"
    chmod 700 "/home/$u"
    # À l'interface ; traversable par ce seul utilisateur ; setgid : le groupe s'hérite.
    printf 'd %s/%s 2710 %s %s -\n' "$RENCONTRE" "$u" "$COMPTE" "$u" >> "$TMPFILES"
done

# Qui écrit dans le coffre y reçoit ses droits, posés sous le compte de l'interface et
# jamais en root : les noms du coffre viennent des agents.
ECRIVENT=()
for u in "$@"; do [ "$u" = obsia-lecture ] || ECRIVENT+=("$(id -u "$u")"); done
if [ ${#ECRIVENT[@]} -gt 0 ]; then
    N=$(sudo -u "$COMPTE" /usr/bin/python3 -I "$LIB/ouverture.py" poser "$COFFRE" "$(id -u "$COMPTE")" "${ECRIVENT[@]}") \
        || arret "Les droits du coffre n'ont pas pu être posés."
    echo "    coffre ouvert en écriture ($N droits changés) ; l'état d'avant : $SAUVE"
fi

echo "4/5 dossiers de rencontre, sous $RENCONTRE"
systemd-tmpfiles --create "$TMPFILES"
if command -v restorecon >/dev/null; then restorecon -RF "$OPT" "$LIB" "$(dirname "$CONF")"; fi

echo "5/5 règle sudo, pour $COMPTE et ce lanceur seulement"
printf 'Defaults!%s/lanceur !use_pty\n%s ALL=(root) NOPASSWD: %s/lanceur\n' "$LIB" "$COMPTE" "$LIB" > "$T"
visudo -cqf "$T"
install -o root -g root -m 440 "$T" "$REGLE"
rm -f "$T"
echo "Réseau privé fermé aux agents, sauf obsia-admin. Adresses ouvertes en plus de cette machine : $JOINDRE"
echo "Installé. Reste à connecter les agents et à régler OBSIA_UI_ISOLATION (docs/DEPLOIEMENT.md)."
