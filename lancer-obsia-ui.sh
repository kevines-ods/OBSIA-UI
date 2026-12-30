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
# Qui sert, qui relance : une unité systemd **utilisateur** (aucun sudo, la
# session persiste par linger). L'unité appelle ce script en mode `service`,
# qui sert au premier plan — et systemd la relance si elle meurt
# (Restart=on-failure). Le serveur vit ainsi dans **son propre cgroup**,
# pas dans celui d'un terminal ni d'un autre service : une fin de session ne
# l'emporte plus, et une mort silencieuse se voit dans `systemctl --user`.
#
# Ce qu'il fait :
#   1. lit le jeton dans .env (jamais versionné — .gitignore) — et refuse
#      AVANT de toucher à l'instance en cours si .env ne se lit pas ;
#   2. fixe l'écoute réseau (réglages ci-dessous) ;
#   3. s'assure que le venv existe — il vit dans les données de l'utilisateur
#      et y survit au redémarrage ; s'il manque, il est recréé ici via uv
#      (quelques secondes) ;
#   4. vérifie que le service de modèles répond, et le dit sinon ;
#   5. (re)démarre l'unité utilisateur — relancer doit toujours marcher ;
#   6. attend qu'elle réponde, puis la teste depuis une autre machine : sans
#      droits, c'est le seul moyen de voir le pare-feu — la commande à
#      lancer est affichée s'il bloque.
#
# Usage :
#   ./lancer-obsia-ui.sh            démarre, ou redémarre proprement
#   ./lancer-obsia-ui.sh stop       arrête l'unité
#   ./lancer-obsia-ui.sh statut     dit si elle tourne, sur quel port
#   ./lancer-obsia-ui.sh installer-unite
#                                   écrit l'unité utilisateur (dans
#                                   ~/.config/systemd/user), l'active au
#                                   démarrage de la session, et la lance —
#                                   une fois par installation ; elle y
#                                   reporte OBSIA_UI_VENV s'il est réglé
#   ./lancer-obsia-ui.sh service    (interne) sert au premier plan : c'est
#                                   ce que l'unité lance
#   ./lancer-obsia-ui.sh nouveau-jeton
#                                   tire un jeton fort, l'écrit dans le fichier
#                                   COMMUN chiffré, le retire de .env, l'affiche
#                                   avec l'adresse prête, et relance — pour ne
#                                   jamais éditer un secret à la main
#   ./lancer-obsia-ui.sh migrer-secrets
#                                   verse dans le fichier commun chiffré le jeton
#                                   et la clé des modèles qu'un .env porte encore,
#                                   puis en retire les lignes — après avoir relu
#                                   le fichier. Une valeur vide arrête tout, et le
#                                   fichier commun existant n'est jamais recréé
#
# Répartition : .env ne porte que la configuration NON secrète (adresses des
# fournisseurs, chemins, réglages propres à la machine). Le jeton de l'interface
# et la clé des modèles sont des secrets : ils vivent dans le fichier commun
# chiffré (sops+age, contrat §4), que le lanceur fait déchiffrer dans
# l'environnement du service — jamais dans .env, jamais dans l'unité, jamais
# dans le journal. L'écoute réseau vit dans les réglages ci-dessous — ce sont
# eux qui s'appliquent. Le .env est SOURCÉ comme du shell : n'y mettre que des
# affectations — le serveur, lui, ne lit que l'environnement.

set -euo pipefail
cd "$(dirname "$0")"

# Le fichier des réglages et du jeton. Hors du dépôt — et hors du coffre, où
# une commande d'agent pourrait le lire : par défaut
# ~/.config/obsia-ui/.env. `OBSIA_UI_ENV` en désigne un autre ; un `.env` posé
# à côté du script est encore lu (ancien emplacement), en le disant.
ENV_NOUVEAU="${XDG_CONFIG_HOME:-${HOME:?HOME non défini : impossible de trouver ~/.config/obsia-ui/.env}/.config}/obsia-ui/.env"
if [ -n "${OBSIA_UI_ENV:-}" ]; then
    FICHIER_ENV="$OBSIA_UI_ENV"
elif [ -f "$ENV_NOUVEAU" ] && [ -f .env ]; then
    # Deux fichiers : on ne choisit pas en silence — un jeton tourné dans le
    # mauvais resterait dans le coffre, l'autre servirait.
    echo "Deux fichiers de réglages : $ENV_NOUVEAU et $(pwd)/.env." >&2
    echo "  Garder le premier et effacer le second : rm $(pwd)/.env" >&2
    exit 1
elif [ -f .env ]; then
    FICHIER_ENV="$(pwd)/.env"
else
    FICHIER_ENV="$ENV_NOUVEAU"
fi
# On écrit dans la cible d'un lien (gestionnaire de dotfiles), pas sur le lien.
if [ -L "$FICHIER_ENV" ]; then
    FICHIER_ENV="$(readlink -f "$FICHIER_ENV")"
fi

# --- Réglages — tout ce qui change d'une machine à l'autre est ici --------
HOTE=""                   # vide : l'écoute vient de OBSIA_UI_HOST (.env) ; défaut sûr 127.0.0.1
PORT="8081"                # 8080 reste à llama.cpp (llama-server)
# Les valeurs propres à une installation ne s'écrivent pas ici : vides, elles
# se reprennent de .env (jamais versionné) — OBSIA_UI_HOST, OBSIA_UI_PUBLIC_HOST,
# OBSIA_VAULT_PATH, OBSIA_UI_HOTE_TEST, OBSIA_UI_PUBLIC_URL.
HOTE_PUBLIC=""             # le nom sous lequel le coffre se connaît dehors (tailnet)
URL_PUBLIQUE=""            # l'adresse publique complète qu'on affiche et qu'on éprouve
CHEMIN_COFFRE=""
URL_MODELES="http://127.0.0.1:8080/v1"   # llama.cpp, sur son propre port
CLE_API="llama-cpp-local"  # factice — llama.cpp n'en vérifie aucune
# Où vit le venv : dans les données de l'utilisateur par défaut, pour qu'il
# survive au redémarrage. `OBSIA_UI_VENV` le pose ailleurs, sans toucher à ce
# script.
#
# La spec XDG ignore un `XDG_DATA_HOME` **relatif** : il ne désigne aucun
# dossier, donc il ne décide de rien, et l'on retombe sur `~/.local/share`.
# S'il ne reste ni l'un ni l'autre, le venv n'a plus de défaut — un refus net
# vaut mieux qu'un `/.local/share` écrit à la racine du système.
DONNEES=""
case "${XDG_DATA_HOME:-}" in
/*) DONNEES="$XDG_DATA_HOME" ;;                       # absolu : il fait foi
*)
    if [ -n "${HOME:-}" ]; then
        DONNEES="$HOME/.local/share"
    elif [ -z "${OBSIA_UI_VENV:-}" ]; then
        echo "Ni HOME ni un XDG_DATA_HOME absolu : le venv n'a pas d'emplacement par défaut." >&2
        echo "  Le poser à la main, en chemin absolu : OBSIA_UI_VENV=/chemin/absolu/venv ./$(basename "$0")" >&2
        exit 1
    fi
    ;;
esac
VENV="${OBSIA_UI_VENV:-$DONNEES/obsia-ui/venv}"
HOTE_TEST=""               # alias SSH d'une autre machine du réseau privé, pour
                           # tester le pare-feu depuis l'extérieur ; vide = pas de test
ZONE_PAREFEU="FedoraServer"     # zone firewalld où arrive le trafic du réseau privé
SOURCE_TAILNET="100.64.0.0/10"   # plage source des connexions à autoriser
JOURNAL="data/serveur.log"
# L'unité systemd qui sert l'interface (utilisateur, pas système) : le
# déploiement la pilote par lancer/stop/statut, systemd la relance.
NOM_UNITE="obsia-ui"
# Les secrets (contrat §4) : deux fichiers chiffrés sops+age, hors du dépôt.
# Le lanceur ne détient la clé que pour comparer leurs NOMS et pour les faire
# déchiffrer par sops dans l'environnement du service — jamais pour lire une
# valeur. `OBSIA_UI_FICHIER_SECRETS_COMMUN` et `OBSIA_UI_FICHIER_SECRETS`
# déplacent ces chemins (autre installation, tests) ; .env peut aussi les poser.
DOSSIER_SECRETS="${XDG_CONFIG_HOME:-$HOME/.config}/obsia"
SECRETS_COMMUN="$DOSSIER_SECRETS/secrets.enc.yaml"          # commun à la machine
SECRETS_SERVICE="$DOSSIER_SECRETS/obsia-ui.secrets.enc.yaml" # propre au service
# Le sops employé : celui que la vérification trouve dans le PATH, retenu pour
# que le PATH du service ne puisse pas en faire passer un autre devant.
SOPS_BIN="sops"
# Le nom du service et le témoin qui le porte : le fichier de service dit à qui
# il appartient, et le lanceur refuse celui d'un voisin. Les clés de fournisseurs
# ne vivent que dans le fichier du service, jamais dans le commun.
NOM_SERVICE="obsia-ui"
TEMOIN_DU_SERVICE="OBSIA_FICHIER_DE_SERVICE"
PREFIXE_CLE="OBSIA_UI_CLE_"
# Les deux secrets qui ne sont pas propres au service : le jeton de l'interface et
# la clé des modèles vivent dans le fichier COMMUN, celui que l'utilisateur
# range. Ce sont des noms de variables, jamais des valeurs.
VARIABLE_JETON="OBSIA_UI_TOKEN"
VARIABLE_CLE_MODELES="OBSIA_UI_OPENAI_API_KEY"
# -------------------------------------------------------------------------

REPERTOIRE="$(pwd)"
CHEMIN_UNITES="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

commande="${1:-lancer}"

# L'unité est-elle installée ? `cat` rend 4 quand le fichier n'existe pas.
unite_installee() {
    systemctl --user cat "$NOM_UNITE.service" >/dev/null 2>&1
}

# Tire un jeton au hasard du noyau : 43 caractères, 256 bits. Python d'abord
# (il est là dès que le venv existe), openssl en repli — jamais $RANDOM, qui
# n'est pas fait pour ça. Le repli garde l'alphabet [A-Za-z0-9_-] pour que
# la valeur reste une affectation shell sûre dans .env : ni espace, ni guillemet,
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

# Écrit un secret dans le fichier COMMUN chiffré — le seul endroit où un secret
# vit. La valeur passe par l'ENTRÉE STANDARD, jamais par une ligne de commande
# (`ps` la lirait) et aucun clair ne touche le disque : le fichier absent se crée
# d'un seul chiffrement, sinon `sops set` remplace cette clé et laisse intactes
# celles que la machine y range déjà — il ne le recrée donc jamais. Les droits
# sont resserrés ensuite, quels qu'ils soient.
ecrire_secret_secrets() {
    local nom=$1 valeur=$2 regles cle tmp
    regles="$(dirname "$FICHIER_SECRETS_COMMUN")/.sops.yaml"
    cle=$(grep -oE 'age1[0-9a-z]{20,}' "$regles" 2>/dev/null | head -1 || true)
    mkdir -p "$(dirname "$FICHIER_SECRETS_COMMUN")" || return 1
    if [ -f "$FICHIER_SECRETS_COMMUN" ]; then
        # La valeur vient de l'entrée standard, mais sops l'attend encodée en
        # JSON (`--set` parle JSON) : d'où les guillemets. L'alphabet d'un jeton
        # n'en contient aucun, il n'y a rien à échapper.
        printf '"%s"' "$valeur" |
            "$SOPS_BIN" set --value-stdin "$FICHIER_SECRETS_COMMUN" "[\"$nom\"]" >/dev/null 2>&1 ||
            return 1
    else
        # Rien à préserver : un premier chiffrement suffit. La clé publique vient
        # des règles du dossier — c'est elle qui chiffre, et elle seule : le
        # lanceur n'a jamais eu besoin de la clé privée pour écrire. Le chiffré
        # part dans un temporaire, posé par `ln` : un fichier commun apparu entre
        # le test et l'écriture ferait échouer la pose au lieu d'être tronqué —
        # une redirection `>` l'aurait vidé, avec tous les secrets de la machine.
        [ -n "$cle" ] || return 1
        tmp=$(mktemp "$(dirname "$FICHIER_SECRETS_COMMUN")/.secrets.neuf.XXXXXX") || return 1
        if ! printf '%s: "%s"\n' "$nom" "$valeur" |
            "$SOPS_BIN" --encrypt --age "$cle" --filename-override "$(basename "$FICHIER_SECRETS_COMMUN")" \
                --input-type yaml --output-type yaml /dev/stdin >"$tmp"; then
            rm -f "$tmp"
            return 1
        fi
        chmod 600 "$tmp" 2>/dev/null || true
        if ! ln "$tmp" "$FICHIER_SECRETS_COMMUN" 2>/dev/null; then
            # Apparu entre-temps : s'y ajouter plutôt que le remplacer.
            rm -f "$tmp"
            printf '"%s"' "$valeur" |
                "$SOPS_BIN" set --value-stdin "$FICHIER_SECRETS_COMMUN" "[\"$nom\"]" >/dev/null 2>&1 ||
                return 1
        else
            rm -f "$tmp"
        fi
    fi
    chmod 600 "$FICHIER_SECRETS_COMMUN" 2>/dev/null || true
}

# Retire des noms de .env — la migration, au moment où on la demande, et pas
# dans le dos de qui lance. Toutes les formes d'écriture y passent (« X=… »,
# « export X=… », indentée, et la ligne commentée qui porte la même valeur) :
# n'en reconnaître qu'une laisserait un ancien secret dormir en clair, en
# contradiction avec celui qu'on vient d'écrire. Le fichier neuf est renommé sur
# l'ancien — jamais de .env à moitié écrit.
retirer_noms_du_env() {
    local tmp ligne nu nom retirer
    [ -f "$FICHIER_ENV" ] || return 0
    [ -w "$FICHIER_ENV" ] || return 1
    tmp=$(mktemp "$(dirname "$FICHIER_ENV")/.env.neuf.XXXXXX") || return 1
    while IFS= read -r ligne || [ -n "$ligne" ]; do
        nu=${ligne#"${ligne%%[![:space:]]*}"}
        # Une ligne commentée compte aussi : « # OBSIA_UI_TOKEN=… » porte
        # exactement la même valeur en clair, et l'annonce « plus dans .env »
        # serait fausse si elle restait.
        nu=${nu#\#}
        nu=${nu#"${nu%%[![:space:]]*}"}
        nu=${nu#export}
        nu=${nu#"${nu%%[![:space:]]*}"}
        retirer=""
        for nom in "$@"; do
            if [[ $nu == "$nom="* ]]; then
                retirer=1
                break
            fi
        done
        [ -z "$retirer" ] || continue
        printf '%s\n' "$ligne"
    done <"$FICHIER_ENV" >"$tmp"
    chmod 600 "$tmp" 2>/dev/null || true
    mv -f "$tmp" "$FICHIER_ENV" || {
        rm -f "$tmp"
        return 1
    }
}

# `nouveau-jeton` : tirer, écrire dans le fichier chiffré, retirer de .env,
# afficher, relancer. C'est le seul endroit où le jeton s'affiche, et il y passe
# sur la sortie standard seulement — jamais dans data/serveur.log, qui ne reçoit
# que la sortie du serveur.
nouveau_jeton() {
    local jeton
    jeton=$(tirer_jeton) || jeton=""
    case "$jeton" in
    "" | *[!A-Za-z0-9_-]*)
        echo "Aucun jeton n'a pu être tiré ici (ni python3, ni openssl) — rien n'a été modifié." >&2
        echo "  Installer l'un des deux, puis relancer cette commande." >&2
        exit 1
        ;;
    esac
    # 43 caractères attendus ; en dessous de 32, le tirage n'est pas celui prévu.
    if [ "${#jeton}" -lt 32 ]; then
        echo "Le jeton tiré ne fait que ${#jeton} caractères — rien n'a été modifié." >&2
        exit 1
    fi
    ecrire_secret_secrets "$VARIABLE_JETON" "$jeton" || {
        echo "L'écriture dans $FICHIER_SECRETS_COMMUN a échoué — le fichier n'a pas été modifié." >&2
        echo "  Vérifier que sops voit la clé age, et que les règles .sops.yaml de $(dirname "$FICHIER_SECRETS_COMMUN") portent sa clé publique." >&2
        exit 1
    }
    retirer_noms_du_env "$VARIABLE_JETON" || {
        echo "ATTENTION : la ligne $VARIABLE_JETON n'a pas pu être retirée de $FICHIER_ENV." >&2
        echo "  Elle est désormais ignorée — le fichier chiffré fait foi — mais elle reste en clair : la supprimer à la main." >&2
    }
    echo
    echo "Nouveau jeton — écrit dans $FICHIER_SECRETS_COMMUN (chiffré ; ni .env, ni le journal) :"
    echo
    echo "    $jeton"
    echo
    echo "Adresse à ouvrir depuis un autre appareil :"
    echo "    $URL_PUBLIQUE/?token=$jeton"
    echo
    echo "Il ne s'affiche qu'ici : le journal du serveur n'en garde rien. Un"
    echo "navigateur le retient au premier chargement de cette adresse — c'est"
    echo "ce qui remplace la saisie du jeton à la main sur un téléphone."
    echo
}

# ── les secrets : deux fichiers chiffrés, jamais une valeur lue ─────────────
# Un secret vit dans un fichier sops+age et s'injecte par l'environnement
# (contrat §4, solution §5). Il y en a deux — un commun à la machine, un propre
# à l'interface — et c'est le lanceur qui les fait cohabiter, parce que lui seul
# détient la clé. Il n'en lit que les NOMS : de quoi refuser un doublon avant
# que sops n'en écrase un en silence, et jamais de quoi afficher une valeur.

# Les noms de variables d'un fichier chiffré, jamais les valeurs : sops rend le
# fichier déchiffré sur la sortie standard, on n'en garde que ce qui précède
# « = ». Le `pipefail` du script fait échouer la fonction quand sops refuse
# (clé absente, fichier illisible) : un refus ne doit pas passer pour un vide.
noms_de_secrets() {
    "$SOPS_BIN" decrypt --output-type dotenv "$1" 2>/dev/null | cut -d= -f1 | LC_ALL=C sort -u
}

# Pourquoi sops refuse un fichier, dit sans jamais montrer une valeur : seule
# l'erreur de sops est gardée, la sortie standard part dans /dev/null. Une clé
# imbriquée (un bloc YAML) n'a pas de forme `nom=valeur` : sops la refuse alors
# que la clé age est bonne, et accuser la clé enverrait chercher ailleurs.
raison_du_refus() {
    local erreur cle
    erreur=$("$SOPS_BIN" decrypt --output-type dotenv "$1" 2>&1 >/dev/null || true)
    cle=$(printf '%s\n' "$erreur" | sed -n 's/.*cannot use complex value in dotenv file; offending key \([^ ]*\).*/\1/p' | head -1)
    if [ -n "$cle" ]; then
        echo "la clé « $cle » est un bloc imbriqué — un secret s'écrit en clé de premier niveau (ex. ${cle^^}_…), à aplatir avec « sops edit $1 »."
    else
        echo "la clé age de ce compte est-elle la bonne ?"
    fi
}

# La valeur du témoin d'installation — seul contenu du fichier de service qui ne
# soit pas un secret : elle dit à quel service il appartient.
temoin_du_fichier() {
    "$SOPS_BIN" decrypt --output-type dotenv "$1" 2>/dev/null |
        sed -n 's/^'"$TEMOIN_DU_SERVICE"'=//p' | head -1
}

# La commande qui crée le fichier de service — le témoin seul, chiffré par flux,
# aucun clair sur le disque. La clé age publique se lit dans les règles sops
# voisines (`.sops.yaml`), celles qui chiffrent déjà le fichier commun.
creation_du_fichier_service() {
    local regles cle
    regles="$(dirname "$FICHIER_SECRETS_SERVICE")/.sops.yaml"
    cle=$(grep -oE 'age1[0-9a-z]{20,}' "$regles" 2>/dev/null | head -1 || true)
    [ -n "$cle" ] || cle="<clé age publique de $regles>"
    echo "  mkdir -p '$(dirname "$FICHIER_SECRETS_SERVICE")'"
    echo "  printf '$TEMOIN_DU_SERVICE: \"$NOM_SERVICE\"\n' | \\"
    echo "    sops --encrypt --age $cle --filename-override '$(basename "$FICHIER_SECRETS_SERVICE")' --input-type yaml --output-type yaml /dev/stdin > '$FICHIER_SECRETS_SERVICE'"
    echo "  Le témoin porte le nom du service : une unité qui injecterait le fichier"
    echo "  d'un voisin est ainsi reconnue, et la saisie refusée."
}

# Le nom est-il dans l'un des deux fichiers ? On ne consulte que les noms déjà
# déchiffrés par verifier_les_secrets : aucune valeur n'est relue, et sops n'est
# pas rappelé pour rien.
nom_dans_les_secrets() {
    printf '%s\n%s\n' "${NOMS_COMMUNS:-}" "${NOMS_SERVICE:-}" | grep -qx -- "$1"
}

# La commande de migration d'un secret resté dans .env : une seule, celle du
# dépôt. `migrer-secrets` verse la valeur par l'entrée standard — jamais en
# argument, `ps` la lirait —, ne recrée pas le fichier commun (elle s'y ajoute),
# RELIT le nom écrit, puis retire la ligne du .env, commentée comprise. Des
# one-liners recopiés ne tenaient pas ces trois gardes : on ne recopie plus rien.
commande_de_migration() {
    echo "    ./$(basename "$0") migrer-secrets" >&2
    echo "    (elle ajoute $1 à $FICHIER_SECRETS_COMMUN — sans le recréer —, vérifie que le nom y est, puis retire la ligne de $FICHIER_ENV)" >&2
}

# La variable est-elle AFFECTÉE par .env, hors commentaire ? Le fichier est sourcé
# plus haut, donc sa valeur est déjà là — mais « # X=… » n'affecte rien, et
# prétendre migrer une valeur qui ne vient pas de .env serait faux.
variable_affectee_dans_env() {
    grep -qE "^[[:space:]]*(export[[:space:]]+)?[[:space:]]*$1=" "$FICHIER_ENV"
}

# Ce nom est-il dans la liste (une par ligne) ? Un nom entier, jamais un préfixe.
nom_parmi() {
    printf '%s\n' "$1" | grep -qx -- "$2"
}

# Les noms du fichier commun, ou rien s'il n'existe pas encore. Un échec de sops
# n'est PAS un fichier vide : il remonte.
noms_du_fichier_commun() {
    [ -f "$FICHIER_SECRETS_COMMUN" ] || return 0
    noms_de_secrets "$FICHIER_SECRETS_COMMUN"
}

# `migrer-secrets` : verser dans le fichier commun les secrets qu'un .env porte
# encore, puis en retirer les lignes — dans cet ordre, et sous trois gardes :
#   1. une valeur lue VIDE se SAUTE, en le disant, et sa ligne reste en place :
#      un secret vide rangé dans le fichier, puis effacé du .env, serait la seule
#      copie perdue — et rien ne le signalerait. Sortir en erreur serait trop :
#      la configuration livrée (`.env` copié de `.env.example`) porte une clé
#      vide, et le jeton, lui, valide ;
#   2. un nom DÉJÀ dans le fichier chiffré n'est pas réécrit (le fichier fait
#      foi) : seule la ligne périmée du .env s'en va ;
#   3. le retrait attend que le nom soit RELU après l'écriture : un `sops set`
#      qui réussit sans écrire laisserait sinon le .env sans sa seule copie.
migrer_les_secrets() {
    local variable noms deja a_verser vide
    noms=$(noms_du_fichier_commun) || {
        echo "$FICHIER_SECRETS_COMMUN ne se déchiffre pas — rien n'a été écrit, rien n'a été retiré." >&2
        exit 1
    }
    deja=""
    a_verser=""
    vide=""
    for variable in "$VARIABLE_JETON" "$VARIABLE_CLE_MODELES"; do
        variable_affectee_dans_env "$variable" || continue
        if nom_parmi "$noms" "$variable"; then
            deja="$deja $variable"
            continue
        fi
        if [ -z "${!variable:-}" ]; then
            vide="$vide $variable"
            continue
        fi
        a_verser="$a_verser $variable"
    done
    for variable in $vide; do
        echo "rien à verser pour $variable : la valeur lue dans $FICHIER_ENV est vide — sa ligne reste en place, et rien n'est écrit dans $FICHIER_SECRETS_COMMUN."
    done
    if [ -z "$deja" ] && [ -z "$a_verser" ]; then
        if [ -n "$vide" ]; then
            echo "Rien à verser : ce que $FICHIER_ENV affecte l'est à vide — les autres secrets s'écrivent avec ./$(basename "$0") nouveau-jeton."
        else
            echo "Rien à migrer dans $FICHIER_ENV : ni $VARIABLE_JETON ni $VARIABLE_CLE_MODELES n'y sont affectés."
        fi
        echo "  Les lignes commentées ne sont pas lues — « # $VARIABLE_JETON=… » n'est pas une affectation — et rien n'est recopié d'un commentaire."
        return 0
    fi
    for variable in $deja; do
        echo "$variable est déjà dans $FICHIER_SECRETS_COMMUN — la valeur de $FICHIER_ENV n'a pas été recopiée (le fichier chiffré fait foi)."
    done
    for variable in $a_verser; do
        if ! ecrire_secret_secrets "$variable" "${!variable}"; then
            echo "L'écriture de $variable dans $FICHIER_SECRETS_COMMUN a échoué — rien n'a été retiré de $FICHIER_ENV, qui en garde la copie." >&2
            exit 1
        fi
        noms=$(noms_du_fichier_commun 2>/dev/null) || noms=""
        if ! nom_parmi "$noms" "$variable"; then
            echo "$variable n'a pas été retrouvé dans $FICHIER_SECRETS_COMMUN après l'écriture — rien n'a été retiré de $FICHIER_ENV, qui en garde la seule copie." >&2
            exit 1
        fi
        echo "$variable : versé dans $FICHIER_SECRETS_COMMUN — sa valeur est passée par l'entrée standard."
    done
    if ! retirer_noms_du_env $deja $a_verser; then
        echo "ATTENTION : les lignes n'ont pas pu être retirées de $FICHIER_ENV — elles restent en clair, à supprimer à la main." >&2
        exit 1
    fi
    echo "Lignes retirées de $FICHIER_ENV :$(printf ' %s' $deja $a_verser) — le fichier chiffré fait foi."
    echo "Relancer : ./$(basename "$0")"
}

# Le jeton, contrôlé LÀ OÙ LE SERVICE LE LIRA : dans l'environnement que sops
# construit, avec le même empilement que le service — fichier commun d'abord,
# fichier du service dedans. Le lanceur n'en reçoit qu'un NOMBRE, la longueur :
# de quoi refuser sans jamais lire, afficher ni journaliser la valeur, et de quoi
# ne plus dépendre de .env pour ce contrôle.
controler_le_jeton() {
    local interne longueur
    interne=$(printf 't=${%s:-}; printf "%%s" "${#t}"' "$VARIABLE_JETON")
    interne=$(printf 'exec bash -c %q' "$interne")
    interne=$(printf 'exec %q exec-env %q %q' "$SOPS_BIN" "$FICHIER_SECRETS_SERVICE" "$interne")
    if [ -f "$FICHIER_SECRETS_COMMUN" ]; then
        interne=$(printf 'exec %q exec-env %q %q' "$SOPS_BIN" "$FICHIER_SECRETS_COMMUN" "$interne")
    fi
    longueur=$(bash -c "$interne" 2>/dev/null) || longueur=""
    case "$longueur" in
    "")
        echo "$SOPS_BIN n'a pas rendu l'environnement du service — le jeton n'a pas pu être contrôlé. Rien n'a été lancé." >&2
        exit 1
        ;;
    *[!0-9]*)
        echo "Le contrôle du jeton a rendu autre chose qu'une longueur — rien n'a été lancé." >&2
        exit 1
        ;;
    0)
        echo "$VARIABLE_JETON est absent des secrets : ni $FICHIER_SECRETS_COMMUN ni $FICHIER_SECRETS_SERVICE ne le portent. Rien n'a été lancé." >&2
        echo "  En tirer un, l'écrire dans le fichier chiffré et afficher l'adresse, en une commande :" >&2
        echo "    ./$(basename "$0") nouveau-jeton" >&2
        exit 1
        ;;
    esac
    JETON_LONGUEUR=$longueur
}

# Quel sops ? Celui que l'unité a retenu à l'installation (`Environment=
# OBSIA_UI_SOPS=…`), sinon celui du PATH. Ce n'est pas une coquetterie : une
# unité utilisateur systemd démarre avec un PATH minimal (`/usr/local/bin:/usr/bin`),
# où `~/.local/bin` — l'emplacement habituel du binaire de github.com/getsops/sops
# — n'est pas. Le terminal le trouvait, le service non, et l'unité bouclait sur
# « sops est introuvable » dans data/serveur.log. Le chemin absolu noté par
# `installer-unite` est la seule réponse que le service puisse relire.
resoudre_sops() {
    local note=${OBSIA_UI_SOPS:-}
    if [ -n "$note" ]; then
        if [ ! -x "$note" ]; then
            echo "OBSIA_UI_SOPS vaut « $note », qui n'est pas un exécutable : sops a été déplacé ou désinstallé depuis l'installation." >&2
            echo "  Réécrire l'unité avec le chemin qui répond : ./$(basename "$0") installer-unite" >&2
            exit 1
        fi
        SOPS_BIN=$note
        return 0
    fi
    SOPS_BIN=$(command -v sops) || {
        echo "sops est introuvable — c'est lui qui déchiffre les fichiers de secrets du service." >&2
        echo "  L'installer (paquet « sops », ou binaire de github.com/getsops/sops), puis relancer." >&2
        exit 1
    }
}

# Les deux fichiers chiffrés ne peuvent pas cohabiter avec les mêmes clés
# (contrat §4, §7) : un nom de secret doit vivre dans UN fichier, et un fichier
# préfixé (`OBSIA_UI_CLE_*`) appartient au service. Ce contrôle se fait sur les
# NOMS, jamais sur les valeurs. La vérification refuse net plutôt que de lancer
# un service aux secrets ambigus : deux sources pour une même variable, et l'on
# ne saurait plus laquelle fait foi. Elle nomme le fichier, la variable et les
# deux chemins ; ne dit jamais une valeur.
verifier_les_secrets() {
    local intrus temoin
    # Retenus pour la suite : les noms déjà déchiffrés servent à savoir, sans
    # rappeler sops ni lire une valeur, si un secret est dans les fichiers.
    NOMS_COMMUNS=""
    NOMS_SERVICE=""
    resoudre_sops
    if [ ! -f "$FICHIER_SECRETS_SERVICE" ]; then
        echo "Le fichier de service $FICHIER_SECRETS_SERVICE est absent — sans lui le service n'a pas ses secrets (contrat §4)." >&2
        echo "  Le créer, chiffré, avec le seul témoin :" >&2
        creation_du_fichier_service >&2
        echo "  Les secrets de l'interface (fournisseurs, messagerie) s'y ajoutent ensuite." >&2
        exit 1
    fi
    if [ -f "$FICHIER_SECRETS_COMMUN" ]; then
        NOMS_COMMUNS=$(noms_de_secrets "$FICHIER_SECRETS_COMMUN") || {
            echo "$FICHIER_SECRETS_COMMUN ne se déchiffre pas — $(raison_du_refus "$FICHIER_SECRETS_COMMUN") Rien n'a été lancé." >&2
            exit 1
        }
    fi
    NOMS_SERVICE=$(noms_de_secrets "$FICHIER_SECRETS_SERVICE") || {
        echo "$FICHIER_SECRETS_SERVICE ne se déchiffre pas — $(raison_du_refus "$FICHIER_SECRETS_SERVICE") Rien n'a été lancé." >&2
        exit 1
    }
    # Le témoin est nominatif : le fichier d'un autre service ne sert pas.
    temoin=$(temoin_du_fichier "$FICHIER_SECRETS_SERVICE")
    if [ "$temoin" != "$NOM_SERVICE" ]; then
        echo "Le fichier $FICHIER_SECRETS_SERVICE est celui de « ${temoin:-<aucun témoin>} », pas celui de $NOM_SERVICE — l'unité injecte le fichier d'un autre service, rien n'a été lancé." >&2
        echo "  Son témoin $TEMOIN_DU_SERVICE doit valoir « $NOM_SERVICE »." >&2
        exit 1
    fi
    # Le fichier commun n'est pas celui du service : une clé d'interface y serait
    # recopiée à la réécriture, et le démarrage suivant échouerait pour doublon.
    intrus=$(printf '%s\n' "$NOMS_COMMUNS" | grep -E "^${PREFIXE_CLE}[A-Za-z0-9_]*$" || true)
    [ -z "$intrus" ] || {
        echo "Une clé de fournisseur est dans le fichier commun, qui n'est pas le sien :" >&2
        while IFS= read -r nom; do
            echo "  $nom : $FICHIER_SECRETS_COMMUN" >&2
        done <<<"$intrus"
        echo "  La saisir au panneau Fournisseurs (elle ira dans $FICHIER_SECRETS_SERVICE), puis la retirer du fichier commun — sinon la réécriture la recopie et le démarrage suivant échoue pour doublon." >&2
        exit 1
    }
    verifier_les_doublons
}

# Un nom présent dans les deux fichiers serait écrasé en silence par le second :
# refusé partout où les noms sont lus, y compris par `installer-unite`, qui n'a
# pas besoin des valeurs mais ne doit pas installer une unité qui refusera de
# démarrer.
verifier_les_doublons() {
    local doublons nom
    doublons=$(printf '%s\n%s\n' "${NOMS_COMMUNS:-}" "${NOMS_SERVICE:-}" | grep -v '^$' | LC_ALL=C sort | uniq -d || true)
    [ -n "$doublons" ] || return 0
    echo "Un nom de variable est dans les deux fichiers — le second écraserait le premier en silence :" >&2
    while IFS= read -r nom; do
        echo "  $nom : $FICHIER_SECRETS_COMMUN et $FICHIER_SECRETS_SERVICE" >&2
    done <<<"$doublons"
    echo "  Garder chaque nom dans un seul des deux fichiers, puis relancer." >&2
    exit 1
}

# Pour `installer-unite`, qui n'a pas besoin des valeurs : lire les NOMS des deux
# fichiers, en tolérant l'échec. Un fichier illisible ne doit pas empêcher
# d'écrire l'unité — mais il interdit d'affirmer ce qu'il porte, et donc
# d'imprimer une commande de migration qui recopierait une valeur périmée
# par-dessus la valeur courante du fichier.
lire_les_noms_sans_echouer() {
    NOMS_COMMUNS=""
    NOMS_SERVICE=""
    NOMS_ILLISIBLES=""
    if [ -f "$FICHIER_SECRETS_COMMUN" ]; then
        NOMS_COMMUNS=$(noms_de_secrets "$FICHIER_SECRETS_COMMUN" 2>/dev/null) || NOMS_ILLISIBLES=1
    fi
    if [ -f "$FICHIER_SECRETS_SERVICE" ]; then
        NOMS_SERVICE=$(noms_de_secrets "$FICHIER_SECRETS_SERVICE" 2>/dev/null) || NOMS_ILLISIBLES=1
    fi
    [ -z "$NOMS_ILLISIBLES" ] || NOMS_COMMUNS="" NOMS_SERVICE=""
    return 0
}


case "$commande" in
stop)
    if unite_installee; then
        systemctl --user stop "$NOM_UNITE.service"
        echo "Arrêté (unité $NOM_UNITE.service)."
    else
        echo "Rien à arrêter : l'unité $NOM_UNITE.service n'est pas installée."
    fi
    exit 0
    ;;
statut)
    if unite_installee; then
        # is-active rend un code non nul sur « inactive » : c'est une réponse,
        # pas un échec de la commande.
        etat="$(systemctl --user is-active "$NOM_UNITE.service" || true)"
        pid="$(systemctl --user show "$NOM_UNITE.service" -p MainPID --value)"
        if [ "$etat" = "active" ] && [ -n "$pid" ] && [ "$pid" != "0" ]; then
            echo "En cours (unité $NOM_UNITE.service, pid $pid)."
        else
            echo "Arrêté (unité $NOM_UNITE.service, état : $etat)."
        fi
    else
        echo "Arrêté — l'unité $NOM_UNITE.service n'est pas installée ici."
        echo "  ./$(basename "$0") installer-unite l'écrit, puis la lance."
    fi
    if curl -m 2 -s -o /dev/null "http://127.0.0.1:$PORT/"; then
        echo "Quelque chose répond sur le port $PORT (jeton exigé pour les données)."
    else
        echo "Rien ne répond sur le port $PORT."
    fi
    # La branche se signale, jamais ne refuse ici : c'est au prochain
    # `lancer` de refuser, pas à un constat de couper l'information.
    branche="$(git -C "$REPERTOIRE" rev-parse --abbrev-ref HEAD 2>/dev/null)" || branche=""
    if [ -z "$branche" ]; then
        echo "ATTENTION : $REPERTOIRE n'est pas un dépôt git lisible — le prochain lancement refusera."
    elif [ "$branche" = "main" ]; then
        echo "Dépôt : branche main."
    else
        echo "ATTENTION : le dépôt est sur la branche « $branche » — le prochain « lancer » refusera (hors de main, incident du 2026-11-16)."
    fi
    exit 0
    ;;
lancer | nouveau-jeton | migrer-secrets | installer-unite | service)
    ;;
*)
    echo "Usage : $0 [lancer|stop|statut|installer-unite|service|nouveau-jeton|migrer-secrets]" >&2
    exit 1
    ;;
esac

# 0bis. Le garde-fou du déploiement : `lancer` et `installer-unite`
#       redémarrent le service depuis l'arbre où ce script vit — y
#       déployerait telle quelle la branche qui s'y trouve. Incident du
#       2026-11-16 : une séance avait basculé l'arbre principal sur une
#       branche de travail, le prochain redémarrage l'aurait déployée.
#       D'où le refus hors de `main`, ou sur des fichiers suivis modifiés,
#       AVANT tout le reste : il ne touche à rien, ni l'unité ni les
#       secrets, il peut se dire d'abord. Un dépôt git illisible refuse
#       lui aussi — on ne déploie pas sans savoir quelle version part.
#       `nouveau-jeton` relance par `lancer` : le garde-fou le couvre.
#       `migrer-secrets` ne redémarre rien ; `service` reste libre —
#       c'est systemd qui le lance, le refuser ne ferait que boucler.
case "$commande" in
lancer | installer-unite)
    branche="$(git -C "$REPERTOIRE" rev-parse --abbrev-ref HEAD 2>/dev/null)" || branche=""
    if [ -z "$branche" ]; then
        echo "Refus : $REPERTOIRE n'est pas un dépôt git lisible — on ne déploie pas sans savoir quelle version part (incident du 2026-11-16)." >&2
        echo "  Le retrouver : git -C \"$REPERTOIRE\" status" >&2
        exit 1
    fi
    if [ "$branche" != "main" ]; then
        echo "Refus : le dépôt est sur la branche « $branche », pas sur main — redémarrer déploierait cette branche (incident du 2026-11-16, une séance avait basculé l'arbre principal)." >&2
        echo "  Revenir au déployé : git -C \"$REPERTOIRE\" checkout main" >&2
        exit 1
    fi
    if [ -n "$(git -C "$REPERTOIRE" status --porcelain -uno 2>/dev/null)" ]; then
        echo "Refus : des fichiers suivis sont modifiés sans être commités — redémarrer déployerait un arbre dont personne ne connaît l'état (incident du 2026-11-16, une séance avait basculé l'arbre principal)." >&2
        echo "  Les voir : git -C \"$REPERTOIRE\" status --porcelain -uno" >&2
        exit 1
    fi
    ;;
esac

# 1. Le .env d'abord — tout ce qui peut refuser sans rien toucher : une
#    instance qui tourne ne doit pas être coupée par un refus qui n'a
#    pas besoin d'elle.
[ -f "$FICHIER_ENV" ] || {
    echo "$FICHIER_ENV est absent — copier .env.example à cet endroit (chmod 600) et y mettre les réglages non secrets ; le jeton, lui, se range dans le fichier commun chiffré (./$(basename "$0") nouveau-jeton)." >&2
    exit 1
}
if grep -q $'\r' "$FICHIER_ENV"; then
    echo ".env contient des retours à la ligne Windows (CRLF) — chaque valeur en" >&2
    echo "serait faussée. Le convertir d'abord : dos2unix $FICHIER_ENV" >&2
    exit 1
fi

erreur_env=$(mktemp)
set -a
if ! . "$FICHIER_ENV" 2>"$erreur_env"; then
    set +a
    echo ".env ne se source pas — souvent une valeur avec un espace non protégé :" >&2
    sed 's/^/  /' "$erreur_env" >&2
    echo 'Une valeur qui contient un espace se cite : CLE="valeur avec espace".' >&2
    rm -f "$erreur_env"
    exit 1
fi
set +a
rm -f "$erreur_env"

if [ "$FICHIER_ENV" = "$(pwd)/.env" ]; then
    echo "NOTE : le .env est lu à côté du script (ancien emplacement, dans le dépôt) :"
    echo "  le déplacer : mkdir -p \"$(dirname "$ENV_NOUVEAU")\" && mv \"$(pwd)/.env\" \"$ENV_NOUVEAU\" && chmod 600 \"$ENV_NOUVEAU\""
fi
if [ -n "$(find "$FICHIER_ENV" -perm /077 2>/dev/null)" ]; then
    echo "ATTENTION : $FICHIER_ENV est lisible par d'autres comptes que le tien — chmod 600 \"$FICHIER_ENV\""
fi

# 1 bis. Les valeurs propres à l'installation viennent de .env quand le script
#        n'en impose pas ; l'adresse et le coffre sont exigés, le test du
#        pare-feu non. Contrôlées AVANT nouveau-jeton : un jeton tourné que le
#        redémarrage refuserait ensuite laisserait l'ancien en service.
[ -n "$HOTE_PUBLIC" ] || HOTE_PUBLIC="${OBSIA_UI_PUBLIC_HOST:-}"
[ -n "$CHEMIN_COFFRE" ] || CHEMIN_COFFRE="${OBSIA_VAULT_PATH:-}"
[ -n "$HOTE_TEST" ] || HOTE_TEST="${OBSIA_UI_HOTE_TEST:-}"
# L'écoute vient du .env : sans OBSIA_UI_HOST, le défaut sûr est la boucle
# locale — toutes les interfaces est une décision qui s'écrit, pas un pli du
# script. Une valeur gravée ici écraserait le .env APRÈS son sourçage : c'est
# le défaut que cette ligne replace.
[ -n "$HOTE" ] || HOTE="${OBSIA_UI_HOST:-127.0.0.1}"
# L'adresse publique est une URL complète, pas une concaténaison
# scheme+hôte+port : le chemin réel passe par un proxy et son schéma, qui ne
# se composent pas. Valeur : OBSIA_UI_PUBLIC_URL ; défaut : le nom public
# dont le certificat est reconnu par les téléphones (pas l'IP interne, signée
# par une CA qu'aucun navigateur mobile ne connaît).
[ -n "$URL_PUBLIQUE" ] || URL_PUBLIQUE="${OBSIA_UI_PUBLIC_URL:-https://kevinesobsia.duckdns.org:8443}"
case "$URL_PUBLIQUE" in
    https://*|http://*) ;;
    *)
        echo "OBSIA_UI_PUBLIC_URL n'est pas une adresse : elle commence par https:// ou http:// — un exemple non remplacé ?" >&2
        exit 1
        ;;
esac
for paire in "OBSIA_UI_PUBLIC_HOST:$HOTE_PUBLIC" "OBSIA_VAULT_PATH:$CHEMIN_COFFRE"; do
    [ -n "${paire#*:}" ] || {
        echo "${paire%%:*} est absente ou vide dans .env — c'est là que vit cette valeur propre à la machine." >&2
        exit 1
    }
done
# Un nom d'hôte ou une adresse, rien d'autre : ces deux valeurs passent dans
# une URL et dans une commande ssh — un exemple recopié (<…>), un blanc, un
# port ou un « ; » y feraient autre chose que ce qu'on croit.
for paire in "OBSIA_UI_PUBLIC_HOST:$HOTE_PUBLIC" "OBSIA_UI_HOTE_TEST:$HOTE_TEST"; do
    case "${paire#*:}" in
    *[!A-Za-z0-9._-]*)
        echo "${paire%%:*} n'est pas un nom d'hôte ni une adresse (lettres, chiffres, « . », « - », « _ ») — un exemple non remplacé ?" >&2
        exit 1
        ;;
    esac
done

# 1 bis b. Les secrets : refusés ici, avant nouveau-jeton et avant toute
#          écriture, pour la même raison que l'adresse — les deux fichiers
#          doivent pouvoir cohabiter pour que le service démarre. Leurs chemins
#          se règlent par variables (tests, autre installation) ; celui du
#          service est exporté pour que l'application écrive dans le fichier que
#          le lanceur relit. Ils se résolvent toujours, même pour
#          `installer-unite` : c'est ce qui lui permet, plus bas, de dire qu'un
#          secret dort encore dans .env.
FICHIER_SECRETS_COMMUN="${OBSIA_UI_FICHIER_SECRETS_COMMUN:-$SECRETS_COMMUN}"
FICHIER_SECRETS_SERVICE="${OBSIA_UI_FICHIER_SECRETS:-$SECRETS_SERVICE}"
if [ "$commande" != installer-unite ]; then
    export OBSIA_UI_FICHIER_SECRETS="$FICHIER_SECRETS_SERVICE"
    verifier_les_secrets
else
    # `installer-unite` n'écrit que des chemins : elle n'a pas besoin de
    # déchiffrer, mais elle lit les noms pour ne rien dire de faux plus bas — et
    # pour refuser un doublon comme partout ailleurs.
    lire_les_noms_sans_echouer
    verifier_les_doublons
fi

# 1 bis c. `migrer-secrets` : la migration des lignes restées dans .env, en une
#          commande — verser, relire, retirer. Elle sort ici : ce n'est pas un
#          lancement, elle n'a pas de jeton à contrôler ni de service à démarrer.
if [ "$commande" = migrer-secrets ]; then
    migrer_les_secrets
    exit 0
fi

# 1 ter. Le jeton se tire à neuf AVANT le contrôle de sa valeur : cette commande
#         existe précisément pour les cas où il est absent ou trop court, et
#         refuser pour cette raison serait un cercle. Elle écrit le jeton dans le
#         fichier commun chiffré, le retire de .env, montre l'adresse, puis
#         relance — un seul geste, celui qu'on peut taper depuis un téléphone.
if [ "$commande" = nouveau-jeton ]; then
    nouveau_jeton
    echo "Redémarrage avec le nouveau jeton…"
    exec "$0" lancer
fi

# 1 quater. Un secret resté dans .env n'est plus servi. .env étant sourcé, sa
#           valeur serait héritée par le service : on la retire de
#           l'environnement pour que le fichier chiffré soit la seule source, on
#           le dit sans l'afficher, et on donne la commande de migration — le
#           lanceur ne recopie jamais un secret dans le dos de qui lance.
JETON_RESTE_DANS_ENV=""
[ -z "${OBSIA_UI_TOKEN:-}" ] || JETON_RESTE_DANS_ENV=1
CLE_RESTE_DANS_ENV=""
[ -z "${OBSIA_UI_OPENAI_API_KEY:-}" ] || CLE_RESTE_DANS_ENV=1
unset OBSIA_UI_TOKEN OBSIA_UI_OPENAI_API_KEY

if [ -n "$JETON_RESTE_DANS_ENV" ]; then
    if [ -n "${NOMS_ILLISIBLES:-}" ]; then
        # Rien n'a pu être lu : affirmer « absent » ou imprimer la migration
        # reviendrait à écraser peut-être une valeur courante par une périmée.
        echo "$VARIABLE_JETON est encore dans $FICHIER_ENV, mais les fichiers chiffrés n'ont pas pu être lus ici ($FICHIER_SECRETS_COMMUN / $FICHIER_SECRETS_SERVICE) : je n'affirme rien sur ce qu'ils portent, et je ne donne aucune commande de migration." >&2
        echo "  Le mode service refusera de démarrer tant que ces fichiers ne se déchiffrent pas." >&2
    elif nom_dans_les_secrets "$VARIABLE_JETON"; then
        echo "$VARIABLE_JETON est encore dans $FICHIER_ENV : il n'y est plus lu — le fichier chiffré fait foi — mais la ligne y reste en clair." >&2
        echo "  La retirer, avec le reste de ce qui traîne :" >&2
        commande_de_migration "$VARIABLE_JETON" >&2
    else
        echo "$VARIABLE_JETON est encore dans $FICHIER_ENV, et absent des deux fichiers chiffrés : il n'y est plus lu." >&2
        echo "  Le verser sans le taper ni l'afficher, puis retirer la ligne :" >&2
        commande_de_migration "$VARIABLE_JETON" >&2
        echo "  Ou en tirer un neuf d'un coup : ./$(basename "$0") nouveau-jeton" >&2
        if [ "$commande" = installer-unite ]; then
            echo "  L'unité refusera de démarrer tant que le jeton n'est pas dans le fichier chiffré." >&2
        else
            exit 1
        fi
    fi
fi
if [ -n "$CLE_RESTE_DANS_ENV" ]; then
    echo "$VARIABLE_CLE_MODELES est encore dans $FICHIER_ENV : les secrets ne s'y lisent plus." >&2
    if [ -n "${NOMS_ILLISIBLES:-}" ]; then
        echo "  Les fichiers chiffrés n'ont pas pu être lus ici : je n'affirme rien sur ce qu'ils portent, et je ne donne aucune commande de migration." >&2
    elif nom_dans_les_secrets "$VARIABLE_CLE_MODELES"; then
        echo "  Le fichier chiffré le porte déjà et l'emporte — retirer la ligne du .env :" >&2
        commande_de_migration "$VARIABLE_CLE_MODELES" >&2
    else
        echo "  S'il s'agit d'une vraie clé, la verser dans le fichier chiffré :" >&2
        commande_de_migration "$VARIABLE_CLE_MODELES" >&2
        echo "  S'il s'agit du repli factice ($CLE_API), ne pas la verser — la retirer à la main de $FICHIER_ENV." >&2
    fi
fi

# 1 quinquies. Le jeton, contrôlé là où le service le lira : après l'injection.
#              .env ne décide plus ni de sa présence, ni de sa longueur.
if [ "$commande" != installer-unite ]; then
    controler_le_jeton
    # Un jeton court se devine sur le réseau privé et laisse entrer dans le
    # coffre : on le dit ici, sans l'afficher ni le remplacer — le choix reste à
    # l'humain, et la commande qui le corrige tient en un mot.
    if [ "$JETON_LONGUEUR" -lt 24 ]; then
        echo "ATTENTION : le jeton des secrets ne fait que $JETON_LONGUEUR caractères — trop court."
        echo "  En tirer un de 43, l'écrire dans le fichier chiffré et relancer, en une commande :"
        echo "    ./$(basename "$0") nouveau-jeton"
    fi
fi

# Une divergence entre .env et les réglages du script se dit — les réglages
# font foi, mais elle doit s'entendre au lieu de se découvrir. Une variable
# ABSENTE du .env n'est pas une divergence : c'est le cas normal, elle se
# tait ; seule une variable présente et différente s'annonce. L'adresse et
# le coffre, repris de .env quand l'en-tête est vide, ne divergent que si
# l'en-tête en impose un (c'est ce que font les tests).
for paire in "OBSIA_UI_HOST:$HOTE" "OBSIA_UI_PORT:$PORT" "OBSIA_UI_PUBLIC_HOST:$HOTE_PUBLIC" "OBSIA_VAULT_PATH:$CHEMIN_COFFRE"; do
    var=${paire%%:*}
    valeur=${paire#*:}
    if [ -n "${!var+x}" ] && [ "${!var:-}" != "$valeur" ]; then
        echo ".env dit $var=${!var:-<vide>} — le script impose $valeur (réglages en tête du script)."
    fi
done

# Les variables où le repli du script s'applique : sans valeur ailleurs, ça doit
# s'entendre aussi. La clé des modèles n'est plus cherchée dans .env — elle y a
# été retirée plus haut : c'est le fichier chiffré qui la porte, ou le repli.
if [ -z "${OBSIA_UI_OPENAI_BASE_URL:-}" ]; then
    echo "OBSIA_UI_OPENAI_BASE_URL absent de .env — le script met son repli : $URL_MODELES"
fi
if [ -z "${NOMS_ILLISIBLES:-}" ] && ! nom_dans_les_secrets "$VARIABLE_CLE_MODELES"; then
    echo "$VARIABLE_CLE_MODELES n'est dans aucun fichier chiffré — le script met une clé factice : $CLE_API"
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

# L'écoute réseau et le venv : communes au mode `service` (ce que l'unité
# lance) et à ce qui prépare un démarrage.
export OBSIA_UI_HOST="$HOTE"
export OBSIA_UI_PORT="$PORT"
export OBSIA_UI_PUBLIC_HOST="$HOTE_PUBLIC"
export OBSIA_VAULT_PATH="$CHEMIN_COFFRE"
export OBSIA_UI_OPENAI_BASE_URL="${OBSIA_UI_OPENAI_BASE_URL:-$URL_MODELES}"
export OBSIA_UI_OPENAI_API_KEY="${OBSIA_UI_OPENAI_API_KEY:-$CLE_API}"

# Le venv — dans les données de l'utilisateur, il survit au redémarrage ; s'il
# manque (première installation, dossier effacé), il se recrée ici une fois.
if [ ! -x "$VENV/bin/python" ]; then
    echo "Le venv $VENV est absent — recréation via uv, quelques secondes…"
    command -v uv >/dev/null || {
        echo "uv est introuvable — le venv est à recréer à la main :" >&2
        echo "  uv venv $VENV && uv pip install --python $VENV/bin/python -r requirements.txt" >&2
        exit 1
    }
    # Le venv peut être demandé plus profond que le défaut
    # (`/srv/venvs/obsia-ui`) : l'emplacement se prépare ici, sinon `uv venv`
    # bute sur un dossier absent.
    mkdir -p "$(dirname "$VENV")"
    uv venv "$VENV"
    uv pip install --python "$VENV/bin/python" -r requirements.txt
fi

# Le service de modèles — prévenu avant de lancer, pas après.
if curl -m 4 -s -o /dev/null "$OBSIA_UI_OPENAI_BASE_URL/models"; then
    echo "Service de modèles joignable : $OBSIA_UI_OPENAI_BASE_URL"
else
    echo "ATTENTION : rien ne répond à $OBSIA_UI_OPENAI_BASE_URL — llama.cpp est-il lancé ?" >&2
    echo "  (l'adresse se corrige dans .env, ligne OBSIA_UI_OPENAI_BASE_URL)" >&2
fi

# Le journal existe avant tout démarrage : l'unité y écrit en `append:`,
# qui crée le fichier mais pas son dossier.
mkdir -p data
: >>"$JOURNAL"

# ── service : servir au premier plan — c'est ce que l'unité lance ─────────
# Aucun arrêt, aucun pidfile, aucun pare-feu ici : systemd possède le cycle
# de vie de l'unité ; les contrôles de pare-feu sont l'affaire de `lancer`.
if [ "$commande" = service ]; then
    echo "Écoute : $HOTE:$PORT — adresse publique : $URL_PUBLIQUE"
    echo "Coffre : $CHEMIN_COFFRE — modèles : $OBSIA_UI_OPENAI_BASE_URL"
    # PYTHONUNBUFFERED : sans lui, la sortie redirigée attend son tampon
    # plein — un journal qui ne dit rien pendant qu'on le lit.
    export PYTHONUNBUFFERED=1
    # systemd donne un PATH réduit (/usr/local/bin:/usr/bin) : `claude`, `vibe`
    # et `vibe-acp` s'installent dans ~/.local/bin, et la détection des agents
    # ACP ne voyait plus qu'opencode. On y ajoute les dossiers de l'utilisateur.
    for dossier in "$HOME/bin" "$HOME/.local/bin"; do
        case ":$PATH:" in *":$dossier:"*) ;; *) PATH="$dossier:$PATH" ;; esac
    done
    export PATH
    # Les secrets, empilés : le fichier commun d'abord, celui du service
    # dedans — sops les déchiffre dans l'environnement du serveur, et aucun
    # clair ne touche le disque. `printf %q` protège les chemins ; le sops
    # employé est celui que la vérification a trouvé, pas un autre que le PATH
    # du service aurait fait passer devant.
    #
    # Aucun intermédiaire ne doit survivre entre le déchiffrement et le serveur :
    # un shell, ou le sops du dedans, garderait le jeton dans un environnement
    # que tout agent du même utilisateur peut lire (`/proc/<pid>/environ`). D'où
    # les `exec`, et `--same-process` : sops se remplace au lieu d'attendre.
    meme_processus=""
    if "$SOPS_BIN" exec-env --help 2>/dev/null | grep -e --same-process >/dev/null; then
        meme_processus="--same-process "
    else
        echo "ATTENTION : ce sops ne connaît pas --same-process — il reste entre systemd et le serveur, et un agent du même utilisateur peut y lire le jeton. Mettre sops à jour." >&2
    fi
    interne=$(printf 'exec %q exec-env %s%q %q' "$SOPS_BIN" "$meme_processus" "$FICHIER_SECRETS_SERVICE" "exec $VENV/bin/python -m obsia_ui")
    if [ -f "$FICHIER_SECRETS_COMMUN" ]; then
        interne=$(printf 'exec %q exec-env %s%q %q' "$SOPS_BIN" "$meme_processus" "$FICHIER_SECRETS_COMMUN" "$interne")
    fi
    exec bash -c "$interne"
fi

# Une valeur pour une ligne Environment= de l'unité (épreuve VM du 2026-11-18,
# même mécanisme que le installer-timer de deployer.sh, PR #241) : entre
# guillemets doubles, avec les échappements que systemd y honore — antislash,
# guillemet, et le dollar doublé (`$` seul subirait l'expansion systemd).
valeur_pour_unite() {
    printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\$/\$\$/g'
}

# ── installer-unite : écrire l'unité, l'activer, la lancer ────────────────
# Aucun secret n'y entre : le mode `service` relit .env à chaque démarrage.
# Régénérer au même endroit après un démarrage du dossier — l'unité garde les
# chemins d'installation.
if [ "$commande" = installer-unite ]; then
    # Le chemin ABSOLU de sops, résolu ici, dans l'environnement où il répond
    # (`command -v`) : celui de l'unité ne voit pas `~/.local/bin`. Sans sops,
    # pas d'unité — une unité qui bouclera sur « sops est introuvable » est pire
    # qu'un refus, et c'est le bug qu'on répare.
    if [ -n "${OBSIA_UI_SOPS:-}" ] && [ -x "${OBSIA_UI_SOPS:-}" ]; then
        SOPS_ABSOLU=$OBSIA_UI_SOPS
    else
        SOPS_ABSOLU=$(command -v sops) || {
            echo "sops est introuvable — sans lui, l'unité ne pourrait pas déchiffrer les secrets et bouclerait au démarrage." >&2
            echo "  L'installer (paquet « sops », ou binaire de github.com/getsops/sops), puis relancer :" >&2
            echo "    ./$(basename "$0") installer-unite" >&2
            exit 1
        }
    fi
    # Un `command -v` peut rendre un nom nu si sops est une fonction du shell :
    # l'unité, elle, n'en hérite pas — seul un chemin absolu compte.
    case "$SOPS_ABSOLU" in
    /*) ;;
    *)
        echo "Le chemin de sops résolu (« $SOPS_ABSOLU ») n'est pas absolu — l'unité ne saurait pas le suivre." >&2
        echo "  Le régler à la main : OBSIA_UI_SOPS=/chemin/absolu/sops ./$(basename "$0") installer-unite" >&2
        exit 1
        ;;
    esac
    # `Environment=` est recopié par systemd : `%` y est un spécificateur (`%i`
    # deviendrait le nom de l'instance), un guillemet y casserait la ligne, et un
    # antislash y est une échappement. Une unité qui démarrerait sur un autre
    # chemin — ou pas du tout — vaut moins qu'un refus, au moment où l'on peut
    # déplacer sops.
    case "$SOPS_ABSOLU" in
    *%* | *\"* | *\\*)
        echo "Le chemin de sops (« $SOPS_ABSOLU ») contient « % », un guillemet ou un antislash, que systemd interpréterait dans Environment= : l'unité ne démarrerait pas sur ce chemin." >&2
        echo "  Déplacer sops vers un chemin simple (par exemple /usr/local/bin), puis relancer :" >&2
        echo "    ./$(basename "$0") installer-unite" >&2
        exit 1
        ;;
    esac
    # Le venv entre dans `Environment=` aussi, quand il est réglé : les mêmes
    # caractères y sont refusés pour la même raison (`%` spécificateur, guillemet
    # qui casse la ligne, antislash qui échappe). Ce refus n'existait que pour
    # sops : un `OBSIA_UI_VENV` à `%` s'écrivait dans l'unité et le service ne
    # démarrait pas sur le chemin demandé.
    case "${OBSIA_UI_VENV:-}" in
    *%* | *\"* | *\\*)
        echo "Le chemin du venv (« $OBSIA_UI_VENV ») contient « % », un guillemet ou un antislash, que systemd interpréterait dans Environment= : l'unité ne démarrerait pas sur ce chemin." >&2
        echo "  Poser le venv ailleurs (sans ces caractères), puis relancer :" >&2
        echo "    OBSIA_UI_VENV=/chemin/absolu/venv ./$(basename "$0") installer-unite" >&2
        exit 1
        ;;
    esac
    # Le PATH porté suit le même régime (épreuve VM du 2026-11-18) : `%` y est
    # un spécificateur systemd qui ne s'échappe pas dans Environment= — un PATH
    # qui en porte un se refuse, il ne s'écrit pas. L'antislash et le guillemet,
    # eux, s'échappent par valeur_pour_unite.
    case "$PATH" in
    *%*)
        echo "Le PATH contient « % », que systemd interpréterait dans Environment= : l'unité ne démarrerait pas sur ce PATH." >&2
        echo "  Régler un PATH sans ce caractère, puis relancer : ./$(basename "$0") installer-unite" >&2
        exit 1
        ;;
    esac
    mkdir -p "$CHEMIN_UNITES"
    # Ce que l'unité porte comme environnement. `OBSIA_UI_VENV` n'y entre que
    # s'il est réglé : un venv posé ailleurs que le défaut (`/srv/venvs/obsia-ui`)
    # doit voyager avec l'unité, sinon réinstaller renverrait le service sur
    # `${XDG_DATA_HOME:-~/.local/share}/obsia-ui/venv` — un autre emplacement que
    # celui que la machine a choisi, et le changement serait silencieux. Non
    # réglé, rien n'est écrit : le défaut du script reste le seul, et une unité
    # existante ne change pas.
    #
    # Toutes les valeurs sont ENTRE GUILLEMETS : un `$HOME` qui contient une
    # espace couperait la ligne en deux mots, et systemd lirait le second comme
    # une variable de plus — `.env` introuvable, service en boucle.
    lignes_env="Environment=\"OBSIA_UI_ENV=${FICHIER_ENV}\"
# Le sops du shell, noté en absolu : le PATH de l'unité est minimal. Entre
# guillemets, il peut porter des espaces sans se couper ; le pour-cent, le
# guillemet et l'antislash sont refusés plus haut, systemd les interpréterait.
Environment=\"OBSIA_UI_SOPS=${SOPS_ABSOLU}\""
    if [ -n "${OBSIA_UI_VENV:-}" ]; then
        lignes_env="${lignes_env}
Environment=\"OBSIA_UI_VENV=${OBSIA_UI_VENV}\""
    fi
    # Le service ne doit son PATH à personne d'extérieur (épreuve VM du
    # 2026-11-18 : le DefaultEnvironment du user.conf était la seule raison que
    # l'unité trouvait sops) : le PATH du shell qui installe suit l'unité —
    # `claude`, `vibe`, `vibe-acp` et `sops` vivent dans ~/.local/bin,
    # invisible d'une unité --user. Même mécanisme que le installer-timer de
    # deployer.sh : la valeur échappée pour systemd.
    lignes_env="${lignes_env}
Environment=\"PATH=$(valeur_pour_unite "$PATH")\""
    neuve=$(mktemp "$CHEMIN_UNITES/.$NOM_UNITE.XXXXXX")
    cat >"$neuve" <<FIN
# OBSIA-UI — unité utilisateur, générée par lancer-obsia-ui.sh installer-unite.
# Les secrets vivent dans les fichiers chiffrés (sops + age) que le mode
# « service » déchiffre à chaque démarrage — aucun secret n'est écrit ici, et
# .env ne porte que des réglages. Après un déménagement du dossier, relancer
# installer-unite : l'unité garde les chemins d'installation.
[Unit]
Description=OBSIA-UI — interface du coffre

[Service]
Type=simple
WorkingDirectory=${REPERTOIRE}
ExecStart=${REPERTOIRE}/lancer-obsia-ui.sh service
# Le fichier de réglages choisi à l'installation (un chemin, pas un secret) —
# et, s'il est réglé, l'emplacement du venv : le gestionnaire systemd n'a pas
# l'environnement du shell.
${lignes_env}
# Une mort inattendue se relance ; un arrêt demandé (systemctl stop) ne boucle pas.
Restart=on-failure
RestartSec=2
# Dernier filet mémoire (2026-12-18, 12,7 Go le 2026-12-15) : la garde de
# l'interface ferme et refuse dès 5 Go ; au-delà, systemd freine à 6 Go et
# coupe à 10 Go — le service se relance alors (Restart=on-failure).
MemoryHigh=6G
MemoryMax=10G
# Le journal du serveur reste data/serveur.log — ses bannières sont horodatées.
StandardOutput=append:${REPERTOIRE}/${JOURNAL}
StandardError=append:${REPERTOIRE}/${JOURNAL}

[Install]
WantedBy=default.target
FIN
    mv -f "$neuve" "$CHEMIN_UNITES/$NOM_UNITE.service"
    systemctl --user daemon-reload
    # Active au démarrage de la session utilisateur (linger fait vivre la
    # session même déconnecté) — puis lance tout de suite.
    systemctl --user enable "$NOM_UNITE.service"
    systemctl --user restart "$NOM_UNITE.service"
    echo "Unité $NOM_UNITE.service écrite dans $CHEMIN_UNITES — activée au démarrage de la session, et lancée."
    echo "La piloter : ./$(basename "$0") statut | stop | lancer"
    exit 0
fi

# ── lancer : (re)démarrer l'unité, attendre qu'elle réponde, éprouver le pare-feu ──
if ! unite_installee; then
    echo "L'unité utilisateur $NOM_UNITE.service n'est pas installée — rien n'a été lancé." >&2
    echo "Une seule commande l'écrit (dans $CHEMIN_UNITES, sans sudo) et démarre l'interface :" >&2
    echo "  ./$(basename "$0") installer-unite" >&2
    exit 1
fi

# `restart` et pas `start` : relancer doit toujours marcher, y compris sur une
# unité déjà active (elle repart proprement) ou en échec (elle repart quand même).
systemctl --user restart "$NOM_UNITE.service"

echo "Écoute : $HOTE:$PORT — adresse publique : $URL_PUBLIQUE"
echo "Coffre : $CHEMIN_COFFRE — modèles : $OBSIA_UI_OPENAI_BASE_URL"

# Attendre la réponse locale — une unité qui meurt doit dire pourquoi, et un
# 200 venu du processus d'un autre démarrage ne doit pas compter pour le nôtre.
# L'adresse éprouvée est celle qui est écoutée : l'écoute peut être hors de la
# boucle locale (OBSIA_UI_HOST, ex. une IP du tailnet), et 127.0.0.1 y
# répondrait « ne répond pas » même service en marche (vu le 2026-11-16).
adresse="http://$HOTE:$PORT/"
repondu=""
for _ in $(seq 1 160); do
    etat="$(systemctl --user is-active "$NOM_UNITE.service" 2>/dev/null || true)"
    if [ "$etat" = "failed" ] || [ "$etat" = "inactive" ]; then
        echo "L'unité $NOM_UNITE.service est « $etat » — fin du journal :" >&2
        tail -5 "$JOURNAL" >&2
        exit 1
    fi
    if curl -m 1 -s -o /dev/null "$adresse"; then
        # Qui écoute ? Le cgroup de la socket le dit. Le pid ne se lit plus :
        # le service ferme son `/proc` aux processus de l'utilisateur
        # (`obsia_ui/blindage.py`) ; il ne sert plus que si le noyau a refusé
        # cette fermeture. Un `ss` sans `--cgroup` n'a donc pas de repli : le
        # service marche, et l'échec dit plus bas de mettre iproute2 à jour. MainPID ne suffit pas : le service
        # passe par `sops exec-env`, MainPID est l'intermédiaire tandis que
        # c'est son petit-fils qui écoute (constat du 2026-11-16 : jamais
        # égaux, donc « Le serveur ne répond pas » même service en marche,
        # HTTP 200). Le cgroup, lui, est le même pour toute la descendance.
        if ss -tlnH --cgroup "sport = :$PORT" 2>/dev/null | grep -F "/$NOM_UNITE.service" >/dev/null; then
            repondu=1
            break
        fi
        notre_pid="$(ss -tlnpH "sport = :$PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)"
        if [ -n "$notre_pid" ] && grep -qF "$NOM_UNITE.service" "/proc/$notre_pid/cgroup" 2>/dev/null; then
            repondu=1
            break
        fi
    fi
    sleep 0.25
done
if [ -z "$repondu" ]; then
    if ! ss -tlnH --cgroup >/dev/null 2>&1; then
        echo "ss ne connaît pas --cgroup : le service n'a pas pu être reconnu, même s'il marche. Mettre iproute2 à jour." >&2
    fi
    echo "Le serveur ne répond pas sur $adresse — état de l'unité :" >&2
    systemctl --user status "$NOM_UNITE.service" --no-pager -l 2>&1 | head -10 >&2
    echo "Fin du journal :" >&2
    tail -5 "$JOURNAL" >&2
    exit 1
fi
echo "Le serveur répond sur $adresse (jeton exigé sur chaque requête de données ; la page seule s'ouvre sans)."

# Le pare-feu, éprouvé depuis l'extérieur.
if [ -n "$HOTE_TEST" ] && command -v ssh >/dev/null; then
    reponse=$(ssh -o ConnectTimeout=4 -o BatchMode=yes "$HOTE_TEST" \
        "curl -m 5 -s -o /dev/null -w '%{http_code}' $URL_PUBLIQUE/ || true" \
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
echo "Interface :   $URL_PUBLIQUE/?token=<le jeton du fichier chiffré, affiché par nouveau-jeton>"
echo "Jeton perdu ? ./$(basename "$0") nouveau-jeton en tire un, l'affiche et relance"
echo "Unité :       $NOM_UNITE.service (systemctl --user) — statut : ./$(basename "$0") statut"
echo "Journal :     $JOURNAL"
echo "Arrêter :     ./$(basename "$0") stop"
