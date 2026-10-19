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
#   1. lit le jeton dans .env (jamais versionné — .gitignore) — et refuse
#      AVANT de toucher à l'instance en cours si .env ne se lit pas ;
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
#   ./lancer-obsia-ui.sh nouveau-jeton
#                                   tire un jeton fort, l'écrit dans .env,
#                                   l'affiche avec l'adresse prête, et relance
#                                   — pour ne plus jamais éditer .env à la main
#
# Répartition : le jeton et les adresses des fournisseurs (modèles, voix)
# restent dans .env ; l'écoute réseau vit dans les réglages ci-dessous —
# ce sont eux qui s'appliquent. Le .env est SOURCÉ comme du shell : n'y
# mettre que des affectations — le serveur, lui, ne lit que l'environnement.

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
ZONE_PAREFEU="FedoraServer"     # zone firewalld où arrive le trafic du réseau privé
SOURCE_TAILNET="100.64.0.0/10"  # plage source des connexions à autoriser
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

# Tire un jeton au hasard du noyau : 43 caractères, 256 bits. Python d'abord
# (il est là dès que le venv existe), openssl en repli — jamais $RANDOM, qui
# n'est pas fait pour ça. Le repli garde l'alphabet [A-Za-z0-9_-] pour que la
# valeur reste une affectation shell sûre dans .env : ni espace, ni guillemet,
# ni $, ni fin de ligne.
tirer_jeton() {
    if [ -x "$VENV/bin/python" ]; then
        "$VENV/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))'
    elif command -v python3 >/dev/null; then
        python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
    elif command -v openssl >/dev/null; then
        # 48 octets du noyau ; il en reste au moins 43 caractères, très
        # au-dessus de 128 bits.
        openssl rand -base64 48 | tr -d '=+/' | tr -d '\n' | cut -c1-43
    else
        return 1
    fi
}

# Écrit le jeton dans .env : remplace la ligne OBSIA_UI_TOKEN, l'ajoute si elle
# manque, ne touche à rien d'autre. Le jeton ne passe par AUCUNE ligne de
# commande (ps la lirait) : tout se fait dans le shell, ligne par ligne. Le
# fichier neuf est renommé sur l'ancien — jamais de .env à moitié écrit, même
# si la machine s'arrête au mauvais moment.
ecrire_jeton_env() {
    local jeton=$1 tmp trouve="" ligne nu
    [ -w .env ] || return 1
    mkdir -p data
    tmp=$(mktemp data/.env.neuf.XXXXXX) || return 1
    while IFS= read -r ligne || [ -n "$ligne" ]; do
        # Une affectation peut s'écrire « OBSIA_UI_TOKEN=… », « export
        # OBSIA_UI_TOKEN=… » ou indentée : on reconnaît les trois formes et on
        # garde le préfixe de chaque ligne tel quel. Toutes les lignes trouvées
        # reçoivent le même jeton neuf : ne remplacer que la première laisserait
        # un ancien jeton dormir dans le fichier, en contradiction avec le neuf
        # — et l'écraser sans le remplacer laisserait le fichier se contredire.
        nu=${ligne#"${ligne%%[![:space:]]*}"}
        nu=${nu#export}
        nu=${nu#"${nu%%[![:space:]]*}"}
        if [[ $nu == "OBSIA_UI_TOKEN="* ]]; then
            printf '%sOBSIA_UI_TOKEN=%s\n' "${ligne%%OBSIA_UI_TOKEN=*}" "$jeton"
            trouve=1
        else
            printf '%s\n' "$ligne"
        fi
    done < .env > "$tmp"
    [ -n "$trouve" ] || printf 'OBSIA_UI_TOKEN=%s\n' "$jeton" >> "$tmp"
    chmod --reference=.env "$tmp" 2>/dev/null || true
    mv -f "$tmp" .env || { rm -f "$tmp"; return 1; }
}

# `nouveau-jeton` : tirer, écrire, afficher, relancer. C'est le seul endroit où
# le jeton s'affiche, et il y passe sur la sortie standard seulement — jamais
# dans data/serveur.log, qui ne reçoit que la sortie du serveur. .env étant
# relu à chaque lancement, l'afficher ne fait que rendre recopiable ce que
# .env contient déjà.
nouveau_jeton() {
    local jeton
    jeton=$(tirer_jeton) || jeton=""
    case "$jeton" in
    "" | *[!A-Za-z0-9_-]*)
        echo "Aucun jeton n'a pu être tiré ici (ni python3, ni openssl) — .env est intact." >&2
        echo "  Installer l'un des deux, puis relancer cette commande." >&2
        exit 1
        ;;
    esac
    # 43 caractères attendus ; en dessous de 32, le tirage n'est pas celui prévu.
    if [ "${#jeton}" -lt 32 ]; then
        echo "Le jeton tiré ne fait que ${#jeton} caractères — .env est intact." >&2
        exit 1
    fi
    ecrire_jeton_env "$jeton" || {
        echo "L'écriture dans .env a échoué — .env n'a pas été modifié." >&2
        exit 1
    }
    echo
    echo "Nouveau jeton — écrit dans .env (jamais versionné, jamais dans le journal) :"
    echo
    echo "    $jeton"
    echo
    echo "Adresse à ouvrir depuis un autre appareil :"
    echo "    http://$HOTE_PUBLIC:$PORT/?token=$jeton"
    echo
    echo "Il ne s'affiche qu'ici : le journal du serveur n'en garde rien. Un"
    echo "navigateur le retient au premier chargement de cette adresse — c'est"
    echo "ce qui remplace la saisie du jeton à la main sur un téléphone."
    echo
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
    if curl -m 2 -s -o /dev/null "http://127.0.0.1:$PORT/"; then
        echo "Quelque chose répond sur le port $PORT (jeton exigé)."
    else
        echo "Rien ne répond sur le port $PORT."
    fi
    exit 0
    ;;
lancer | nouveau-jeton)
    ;;
*)
    echo "Usage : $0 [lancer|stop|statut|nouveau-jeton]" >&2
    exit 1
    ;;
esac

# 1. Le .env d'abord — tout ce qui peut refuser sans rien toucher : une
#    instance qui tourne ne doit pas être coupée par un refus qui n'a
#    pas besoin d'elle.
[ -f .env ] || {
    echo ".env est absent — copier .env.example en .env et remplir OBSIA_UI_TOKEN." >&2
    exit 1
}
if grep -q $'\r' .env; then
    echo ".env contient des retours à la ligne Windows (CRLF) — chaque valeur en" >&2
    echo "serait faussée. Le convertir d'abord : dos2unix .env" >&2
    exit 1
fi

# 1 bis. Le jeton se tire à neuf AVANT la lecture de sa valeur : cette commande
#        existe précisément pour les cas où il est vide ou trop court, et
#        refuser pour cette raison serait un cercle. Elle réécrit .env, montre
#        le résultat, puis relance — un seul geste, celui qu'on peut taper
#        depuis un téléphone.
if [ "$commande" = nouveau-jeton ]; then
    nouveau_jeton
    echo "Redémarrage avec le nouveau jeton…"
    exec "$0" lancer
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

# Un jeton court se devine sur le réseau privé et laisse entrer dans le coffre :
# on le dit ici, sans l'afficher ni le remplacer — le choix reste à l'humain, et
# la commande qui le corrige tient en un mot.
if [ "${#OBSIA_UI_TOKEN}" -lt 24 ]; then
    echo "ATTENTION : le jeton de .env ne fait que ${#OBSIA_UI_TOKEN} caractères — trop court."
    echo "  En tirer un de 43, l'écrire dans .env et relancer, en une commande :"
    echo "    ./$(basename "$0") nouveau-jeton"
fi

# Une divergence entre .env et les réglages du script se dit — les réglages
# font foi, mais elle doit s'entendre au lieu de se découvrir. Une variable
# ABSENTE du .env n'est pas une divergence : c'est le cas normal, elle se
# tait ; seule une variable présente et différente s'annonce.
for paire in "OBSIA_UI_HOST:$HOTE" "OBSIA_UI_PORT:$PORT" "OBSIA_UI_PUBLIC_HOST:$HOTE_PUBLIC" "OBSIA_VAULT_PATH:$CHEMIN_COFFRE"; do
    var=${paire%%:*}
    valeur=${paire#*:}
    if [ -n "${!var+x}" ] && [ "${!var:-}" != "$valeur" ]; then
        echo ".env dit $var=${!var:-<vide>} — le script impose $valeur (réglages en tête du script)."
    fi
done

# Les deux variables où .env gagne : sans valeur dans .env, le repli du
# script s'applique — ça doit s'entendre aussi.
if [ -z "${OBSIA_UI_OPENAI_BASE_URL:-}" ]; then
    echo "OBSIA_UI_OPENAI_BASE_URL absent de .env — le script met son repli : $URL_MODELES"
fi
if [ -z "${OBSIA_UI_OPENAI_API_KEY:-}" ]; then
    echo "OBSIA_UI_OPENAI_API_KEY absent de .env — le script met une clé factice : $CLE_API"
fi

[ -d "$CHEMIN_COFFRE" ] || {
    echo "Le coffre $CHEMIN_COFFRE n'existe pas — corriger CHEMIN_COFFRE." >&2
    exit 1
}

# Les outils des contrôles : leur absence se nomme, elle ne se devine pas —
# et elle refuse avant d'avoir touché à quoi que ce soit.
for outil in ss curl; do
    command -v "$outil" >/dev/null || {
        echo "$outil est introuvable — le contrôle qui l'utilise ne peut pas se faire." >&2
        exit 1
    }
done

# 2. Arrêter l'instance précédente de ce script — relancer doit toujours marcher.
if pid=$(pid_enregistre); then
    kill "$pid"
    attendre_arret "$pid"
    rm -f "$PIDFILE"
    echo "Instance précédente arrêtée (pid $pid) — relance propre."
fi

# 3. Le port doit être libre.
if ss -tlnH "sport = :$PORT" | grep -q .; then
    echo "Le port $PORT est déjà occupé par un autre processus — voir :" >&2
    echo "  ss -tlnp 'sport = :$PORT'" >&2
    exit 1
fi

# 4. L'écoute réseau — les réglages en tête de ce script font foi.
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
# Le pidfile n'est écrit qu'une fois le serveur confirmé vivant et répondant
# (juste après la boucle) : deux lancements concurrents ne doivent pas pouvoir
# écraser le pid du survivant avec celui d'un perdant mort au bind.

# 8. Attendre la réponse locale — un serveur qui meurt doit dire pourquoi, et un
# 200 venu du processus d'un autre lancement ne doit pas compter pour le nôtre.
adresse="http://127.0.0.1:$PORT/"
repondu=""
for _ in $(seq 1 40); do
    if ! kill -0 "$pid" 2>/dev/null; then
        echo "Le serveur s'est arrêté en démarrant — fin du journal :" >&2
        tail -5 "$JOURNAL" >&2
        exit 1
    fi
    if curl -m 1 -s -o /dev/null "$adresse"; then
        # Qui écoute ? Le pid de l'écouteur est lisible par son propriétaire.
        notre_pid=$(ss -tlnpH "sport = :$PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2)
        if [ "$notre_pid" = "$pid" ]; then
            repondu=1
            break
        fi
    fi
    sleep 0.25
done
if [ -z "$repondu" ]; then
    echo "Le serveur ne répond pas sur $adresse — fin du journal :" >&2
    tail -5 "$JOURNAL" >&2
    # Le laisser vivre donnerait un serveur que ce script ne gère pas (aucun
    # pidfile) et un port que plus rien ne libère : c'est le pid connu, on arrête.
    if kill "$pid" 2>/dev/null; then
        echo "Il a été arrêté (pid $pid) : aucune instance ne reste en arrière." >&2
    else
        echo "Il n'a pas pu être arrêté (pid $pid) : arrêtez-le à la main." >&2
    fi
    exit 1
fi
echo "$pid" >"$PIDFILE"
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
    "")
        echo "Pare-feu non vérifié : $HOTE_TEST n'a rien répondu — curl y est-il installé ?"
        ;;
    000)
        echo "PAS joignable depuis l'extérieur : le pare-feu de cette machine bloque le port $PORT." >&2
        echo "Commande à lancer ici, une seule fois (elle demande les droits) :" >&2
        echo "  sudo firewall-cmd --zone=$ZONE_PAREFEU --add-rich-rule='rule family=ipv4 source address=$SOURCE_TAILNET port port=$PORT protocol=tcp accept' --permanent" >&2
        echo "  sudo firewall-cmd --reload" >&2
        ;;
    *)
        echo "Joignable depuis l'extérieur (HTTP $reponse via $HOTE_TEST) : le pare-feu laisse passer le port $PORT."
        ;;
    esac
fi

echo
echo "Interface :   http://$HOTE_PUBLIC:$PORT/?token=<le jeton de .env>"
echo "Jeton perdu ? ./$(basename "$0") nouveau-jeton en tire un, l'affiche et relance"
echo "Journal :     $JOURNAL"
echo "Arrêter :     ./$(basename "$0") stop"
