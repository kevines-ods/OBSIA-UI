#!/usr/bin/env bash
# OBSIA-UI — lancer, relancer, arrêter, en une commande.
#
# Pourquoi ce script : le serveur lit sa configuration dans l'environnement
# (obsia_ui/config.py) — un lancement à la main oublie une variable, source
# un .env périmé, ou perd l'export en changeant de shell, et l'interface
# démarre alors sur la boucle locale sans le dire plus fort. Ce script est
# l'endroit où l'écoute réseau se règle : il la fixe, la vérifie, et la
# teste depuis l'extérieur.
#
# Ce qu'il fait, dans l'ordre :
#   1. lit le jeton dans .env (jamais versionné — .gitignore) ;
#   2. fixe l'écoute réseau (réglages ci-dessous) ;
#   3. s'assure que le venv existe — /tmp est vidé à chaque redémarrage,
#      il est recréé ici via uv (quelques secondes) ;
#   4. vérifie que le service de modèles répond, et le dit sinon ;
#   5. (re)démarre le serveur en arrière-plan — journal data/serveur.log,
#      pid data/serveur.pid ;
#   6. attend qu'il réponde, puis le teste depuis une autre machine : sans
#      droits, c'est le seul moyen de voir le pare-feu — la commande à
#      lancer est affichée s'il bloque.
#
# Usage :
#   ./lancer-obsia-ui.sh            démarre, ou redémarre proprement
#   ./lancer-obsia-ui.sh stop       arrête l'instance lancée par ce script
#   ./lancer-obsia-ui.sh statut     dit s'il tourne, sur quel port
#
# Répartition : le jeton et les adresses des fournisseurs (modèles, voix)
# restent dans .env ; l'écoute réseau vit dans les réglages ci-dessous —
# ce sont eux qui s'appliquent.

set -euo pipefail
cd "$(dirname "$0")"

# --- Réglages — tout ce qui change d'une machine à l'autre est ici --------
HOTE="0.0.0.0"             # écouter toutes les interfaces, pas seulement la boucle
PORT="8081"                # 8080 reste à llama.cpp (llama-server)
HOTE_PUBLIC="100.64.0.6"   # l'adresse qu'un autre appareil compose (tailnet)
CHEMIN_COFFRE="/srv/mon-coffre"
URL_MODELES="http://127.0.0.1:8080/v1"   # llama.cpp, sur son propre port
CLE_API="llama-cpp-local"  # factice — llama.cpp n'en vérifie aucune
VENV="/tmp/venv-obsia-ui"
HOTE_TEST="proxmox"        # alias SSH d'une autre machine du réseau privé, pour
                           # tester le pare-feu depuis l'extérieur ; vide = pas de test
JOURNAL="data/serveur.log"
PIDFILE="data/serveur.pid"
# -------------------------------------------------------------------------

commande="${1:-lancer}"

# Le pid enregistré tourne-t-il encore, et est-ce bien le serveur ?
pid_enregistre() {
    [ -f "$PIDFILE" ] || return 1
    local pid
    pid=$(cat "$PIDFILE" 2>/dev/null) || return 1
    kill -0 "$pid" 2>/dev/null || return 1
    ps -p "$pid" -o cmd= 2>/dev/null | grep -q obsia_ui || return 1
    echo "$pid"
}

attendre_arret() {
    local pid=$1 _
    for _ in $(seq 1 20); do
        kill -0 "$pid" 2>/dev/null || return 0
        sleep 0.25
    done
    kill -9 "$pid" 2>/dev/null || true
}

case "$commande" in
stop)
    if pid=$(pid_enregistre); then
        kill "$pid"
        attendre_arret "$pid"
        echo "Arrêté (pid $pid)."
    else
        echo "Rien à arrêter."
    fi
    rm -f "$PIDFILE"
    exit 0
    ;;
statut)
    if pid=$(pid_enregistre); then
        echo "En cours (pid $pid)."
    else
        echo "Arrêté."
    fi
    ss -tlnH "sport = :$PORT" || true
    exit 0
    ;;
lancer)
    ;;
*)
    echo "Usage : $0 [lancer|stop|statut]" >&2
    exit 1
    ;;
esac

# 1. Arrêter l'instance précédente de ce script — relancer doit toujours marcher.
if pid=$(pid_enregistre); then
    kill "$pid"
    attendre_arret "$pid"
    rm -f "$PIDFILE"
    echo "Instance précédente arrêtée (pid $pid) — relance propre."
fi

# 2. Le port doit être libre.
command -v ss >/dev/null || {
    echo "ss est introuvable (iproute2) — le contrôle du port ne peut pas se faire." >&2
    exit 1
}
if ss -tlnH "sport = :$PORT" | grep -q .; then
    echo "Le port $PORT est déjà occupé par un autre processus — voir :" >&2
    echo "  ss -tlnp 'sport = :$PORT'" >&2
    exit 1
fi

# 3. Le jeton — jamais dans le dépôt, jamais affiché.
[ -f .env ] || {
    echo ".env est absent — copier .env.example en .env et remplir OBSIA_UI_TOKEN." >&2
    exit 1
}
if grep -q $'\r' .env; then
    echo ".env contient des retours à la ligne Windows (CRLF) — chaque valeur en" >&2
    echo "serait faussée. Le convertir d'abord : dos2unix .env" >&2
    exit 1
fi
erreur_env=$(mktemp)
set -a
if ! . ./.env 2>"$erreur_env"; then
    set +a
    echo ".env ne se source pas — souvent une valeur avec un espace non protégé :" >&2
    sed 's/^/  /' "$erreur_env" >&2
    echo "Une valeur qui contient un espace se cite : CLE=\"valeur avec espace\"." >&2
    rm -f "$erreur_env"
    exit 1
fi
set +a
rm -f "$erreur_env"
[ -n "${OBSIA_UI_TOKEN:-}" ] || {
    echo "OBSIA_UI_TOKEN est vide dans .env." >&2
    exit 1
}

# Une divergence entre .env et les réglages du script se dit — les réglages
# font foi, mais elle doit s'entendre au lieu de se découvrir.
for paire in "OBSIA_UI_HOST:$HOTE" "OBSIA_UI_PORT:$PORT" "OBSIA_UI_PUBLIC_HOST:$HOTE_PUBLIC" "OBSIA_VAULT_PATH:$CHEMIN_COFFRE"; do
    var=${paire%%:*}
    valeur=${paire#*:}
    if [ "${!var:-}" != "$valeur" ]; then
        echo ".env dit $var=${!var:-<vide>} — le script impose $valeur (réglages en tête du script)."
    fi
done

# 4. L'écoute réseau — les réglages en tête de ce script font foi.
[ -d "$CHEMIN_COFFRE" ] || {
    echo "Le coffre $CHEMIN_COFFRE n'existe pas — corriger CHEMIN_COFFRE." >&2
    exit 1
}
export OBSIA_UI_HOST="$HOTE"
export OBSIA_UI_PORT="$PORT"
export OBSIA_UI_PUBLIC_HOST="$HOTE_PUBLIC"
export OBSIA_VAULT_PATH="$CHEMIN_COFFRE"
export OBSIA_UI_OPENAI_BASE_URL="${OBSIA_UI_OPENAI_BASE_URL:-$URL_MODELES}"
export OBSIA_UI_OPENAI_API_KEY="${OBSIA_UI_OPENAI_API_KEY:-$CLE_API}"

echo "Écoute : $HOTE:$PORT — adresse publique : http://$HOTE_PUBLIC:$PORT/"
echo "Coffre : $CHEMIN_COFFRE — modèles : $OBSIA_UI_OPENAI_BASE_URL"

# 5. Le venv — /tmp est vidé à chaque redémarrage.
if [ ! -x "$VENV/bin/python" ]; then
    echo "Le venv $VENV est absent (effacé au redémarrage ?) — recréation via uv, quelques secondes…"
    command -v uv >/dev/null || {
        echo "uv est introuvable — le venv est à recréer à la main :" >&2
        echo "  uv venv $VENV && uv pip install --python $VENV/bin/python -r requirements.txt" >&2
        exit 1
    }
    uv venv "$VENV"
    uv pip install --python "$VENV/bin/python" -r requirements.txt
fi

# 6. Le service de modèles — prévenu avant de lancer, pas après.
if curl -m 4 -s -o /dev/null "$OBSIA_UI_OPENAI_BASE_URL/models"; then
    echo "Service de modèles joignable : $OBSIA_UI_OPENAI_BASE_URL"
else
    echo "ATTENTION : rien ne répond à $OBSIA_UI_OPENAI_BASE_URL — llama.cpp est-il lancé ?" >&2
    echo "  (l'adresse se corrige dans .env, ligne OBSIA_UI_OPENAI_BASE_URL)" >&2
fi

# 7. Lancement en arrière-plan — le SSH peut se fermer, le serveur reste.
# PYTHONUNBUFFERED : sans lui, la sortie redirigée attend son tampon plein —
# un journal qui ne dit rien pendant qu'on le lit.
export PYTHONUNBUFFERED=1
mkdir -p data
: >>"$JOURNAL"
nohup "$VENV/bin/python" -m obsia_ui >>"$JOURNAL" 2>&1 &
pid=$!
echo "$pid" >"$PIDFILE"

# 8. Attendre la réponse locale — un serveur qui meurt doit dire pourquoi.
adresse="http://127.0.0.1:$PORT/"
repondu=""
for _ in $(seq 1 40); do
    if curl -m 1 -s -o /dev/null "$adresse"; then
        repondu=1
        break
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
        echo "Le serveur s'est arrêté en démarrant — fin du journal :" >&2
        tail -5 "$JOURNAL" >&2
        rm -f "$PIDFILE"
        exit 1
    fi
    sleep 0.25
done
if [ -z "$repondu" ]; then
    echo "Le serveur ne répond pas sur $adresse — fin du journal :" >&2
    tail -5 "$JOURNAL" >&2
    exit 1
fi
echo "Le serveur répond sur $adresse (jeton exigé sur chaque requête)."

# 9. Le pare-feu, éprouvé depuis l'extérieur.
if [ -n "$HOTE_TEST" ] && command -v ssh >/dev/null; then
    reponse=$(ssh -o ConnectTimeout=4 -o BatchMode=yes "$HOTE_TEST" \
        "curl -m 5 -s -o /dev/null -w '%{http_code}' http://$HOTE_PUBLIC:$PORT/ || true" \
        2>/dev/null || echo echec_ssh)
    case "$reponse" in
    echec_ssh)
        echo "Pare-feu non vérifié : $HOTE_TEST est injoignable ou refuse la clé."
        ;;
    000)
        echo "PAS joignable depuis l'extérieur : le pare-feu de cette machine bloque le port $PORT." >&2
        echo "Commande à lancer ici, une seule fois (elle demande les droits) :" >&2
        echo "  sudo firewall-cmd --zone=FedoraServer --add-rich-rule='rule family=ipv4 source address=100.64.0.0/10 port port=$PORT protocol=tcp accept' --permanent" >&2
        echo "  sudo firewall-cmd --reload" >&2
        ;;
    *)
        echo "Joignable depuis l'extérieur (HTTP $reponse via $HOTE_TEST) : le pare-feu laisse passer le port $PORT."
        ;;
    esac
fi

echo
echo "Interface :   http://$HOTE_PUBLIC:$PORT/?token=<le jeton de .env>"
echo "Journal :     $JOURNAL"
echo "Arrêter :     ./$(basename "$0") stop"
