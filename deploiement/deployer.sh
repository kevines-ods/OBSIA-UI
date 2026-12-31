#!/usr/bin/env bash
# OBSIA-UI — déployer la VM `ia` au sommet de `main`, sans GitHub Actions.
#
# Décision de Kev (2026-11-18) : chaque fusion sur `main` d'OBSIA-UI doit être
# servie par la VM **automatiquement**, sans réflexe d'équipe. Le déclencheur
# est une unité **timer systemd utilisateur** qui interroge le sommet distant
# de `main` et ne déploie que s'il diffère du HEAD du clone de service **et si
# la CI GitHub de ce commit est verte** (2026-12-24). La machine interroge
# GitHub ; GitHub n'a aucun accès à la machine.
#
# Le clone de service est celui où vit ce script — sur `ia`,
# `/srv/mon-coffre/PROJETS/OBSIA-UI/code` (méthode constante depuis la
# première trace de déploiement). Le service, l'écoute, le venv et les
# vérifications relèvent de `lancer-obsia-ui.sh`, qui reste l'unique pilotage :
# ce script ne fait que décider **si** l'instance doit suivre `main`, et
# l'atteindre par le chemin le plus court : ff-only.
#
# Ce qu'il fait à chaque passage :
#   1. lit le sommet distant (`git fetch` + `rev-parse origin/main`) — égal au
#      HEAD local : rien, sortie 0, aucune trace ;
#   2. refuse de déployer un arbre sale ou sur une autre branche : le clone de
#      service n'est pas un espace de travail, et un ff par-dessus une modification
#      locale serait une perte silencieuse ;
#      puis lit les contrôles GitHub du commit visé : en cours → le passage
#      suivant ; rouge, ou GitHub illisible → pas de déploiement, et c'est dit ;
#   3. avance en ff-only, note les commits franchis ;
#   4. `requirements.txt` a changé sur le saut → les dépendances du venv sont
#      réinstallées (le venv survit au redéploiement, il ne se recrée pas) ;
#   5. redémarre par `./lancer-obsia-ui.sh lancer` (unité `--user`, jeton par
#      sops : ce script ne touche à aucun secret) ;
#   6. vérifie le minimum : l'unité **active**, la page racine en **200** ;
#   7. échec à l'une de ces deux conditions : **retour arrière** — `reset --hard`
#      au sommet d'avant, dépendances réinstallées si elles l'avaient été,
#      redémarrage — le tout consigné dans la trace, sortie 1.
#
# La trace : une ligne par tentative (déploiement ou retour arrière), ajoutée
# à $OBSIA_UI_TRACE — par défaut `_MAINTENANCE/deploiements-ia.md` du coffre.
# Aucun jeton, aucune adresse ne s'y écrit : des sommets Git et un verdict.
#
# Usage :
#   ./deploiement/deployer.sh                contrôle et déploie s'il y a lieu
#   ./deploiement/deployer.sh forcer         déploie sans lire la CI (urgence, à
#                                           la main) ; la trace dit « forcé »
#   ./deploiement/deployer.sh installer-timer
#                                           écrit les deux unités --user
#                                           (service oneshot + timer 5 min),
#                                           active le timer et le montre —
#                                           une fois par installation
#
# Règle de la PR qui suit #239 : **le script ne devine plus rien**. L'installation
# de la VM `ia` (aperçu du 2026-11-18) a montré trois suppositions fausses —
# l'adresse de vérification, la racine du coffre de la trace, et le pip du venv —
# qui ne tenaient que par un drop-in systemd. Ce qui ne se sait pas d'avance se
# lit, ou se refuse :
#   - l'adresse éprouvée : `OBSIA_UI_URL_TEST` d'abord, sinon **le .env du
#     service** (`OBSIA_UI_HOST`/`OBSIA_UI_PORT`, défauts 127.0.0.1/8080) —
#     jamais une boucle locale supposée : `ia` n'écoute que son adresse tailnet ;
#   - la trace : `OBSIA_UI_TRACE`, **exigée** — une racine de coffre déduite
#     du chemin du clone est fausse dès que le clone vit hors du coffre
#     (le service de `ia` tourne depuis ~/.local/share) ; sans elle : refus
#     net, jamais une ligne écrite hors du coffre ;
#   - les dépendances : le venv peut être un venv **uv**, sans pip — uv
#     essaie pip, puis `uv pip install --python`, puis `python -m pip` ;
#     aucuns des trois : refus bruyant, retour arrière — jamais un échec
#     silencieux au milieu d'une fusion.
#
# Tout ce qui est propre à une installation se règle par l'environnement :
#   OBSIA_UI_LANCEUR   le pilotage (défaut : ./lancer-obsia-ui.sh du dépôt)
#   OBSIA_UI_UNIT      l'unité à éprouver (défaut : obsia-ui)
#   OBSIA_UI_VENV      le venv dont on réinstalle les dépendances
#   OBSIA_UI_URL_TEST  l'adresse à éprouver en 200 (sinon : le .env du service)
#   OBSIA_UI_ENV       le .env du service, lu pour l'adresse (défaut : cf. lancer-obsia-ui.sh)
#   OBSIA_UI_TRACE     le fichier de trace — exigé, aucune valeur devinée
#   OBSIA_UI_UV        le binaire uv des dépendances (défaut : celui du PATH)
#   OBSIA_UI_VERROU    le fichier-verrou qui interdit deux runs (défaut : cf. plus bas)
#   OBSIA_UI_DEPOT     le clone de service (défaut : le dossier parent)
#   OBSIA_UI_DATA      le dossier de données de l'interface, où elle dépose une
#                      demande de mise à jour (défaut : $DEPOT/data, comme config.py)
#   OBSIA_UI_CI_API    la racine de l'API du dépôt, où lire les contrôles (sinon
#                      déduite de l'amont : https://api.github.com/repos/<qui>/<quoi>)
#   OBSIA_UI_CI_ATTENTE_MAX  au-delà (secondes, défaut 10800), une CI toujours en
#                      cours fait sortir le passage en échec, et la trace le dit
#   OBSIA_UI_DEPLOIEMENT  le nom des unités du déployeur (défaut : obsia-ui-deploiement)
#
# Le mode (cadrage du menu « Mise à jour », M2) : OBSIA_UI_MISE_A_JOUR=auto|manuel,
# lu dans le fichier de réglages résolu (le même que l'interface), auto par
# défaut — le comportement d'avant. En manuel, le passage fait son fetch mais
# n'avance que si une **demande** déposée par l'interface a été consommée
# ($OBSIA_UI_DATA/demande-de-mise-a-jour, renommée « …en-cours » juste après le
# verrou ; chaque sortie qui suit la consigne avec son identifiant, puis la
# retire ; une demande de plus de 24 h est balayée et consignée). Une valeur
# illisible vaut manuel : jamais un déploiement qu'on n'a pas choisi.

set -euo pipefail

DEPOT="${OBSIA_UI_DEPOT:-$(cd "$(dirname "$0")/.." && pwd)}"
LANCEUR="${OBSIA_UI_LANCEUR:-$DEPOT/lancer-obsia-ui.sh}"
UNITE="${OBSIA_UI_UNIT:-obsia-ui}"
VENV="${OBSIA_UI_VENV:-${XDG_DATA_HOME:-$HOME/.local/share}/obsia-ui/venv}"
# Après l'aperçu d'installation du 2026-11-18 : ni l'adresse, ni la trace ne se
# devinent — les deux se résolvent dans « passer », avec refus net si rien ne se
# laisse lire. L'installation ne tient plus à un drop-in de rattrapage.
URL_TEST=""
TRACE=""
VERROU="${OBSIA_UI_VERROU:-${XDG_RUNTIME_DIR:-/tmp}/obsia-ui-deploiement.lock}"
CHEMIN_UNITES="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
NOM_TIMER="${OBSIA_UI_DEPLOIEMENT:-obsia-ui-deploiement}"
DONNEES="${OBSIA_UI_DATA:-$DEPOT/data}"
DEMANDE="$DONNEES/demande-de-mise-a-jour"
EN_COURS="$DEMANDE.en-cours"
#: Au-delà (minutes), une demande ou un « …en-cours » est balayé.
EXPIRATION_DEMANDE_MIN=1440
DEMANDE_ID=""
VERDICT=""
FICHIER_REGLAGES=""
# Les contrôles exigés : les tâches de .github/workflows/verifier.yml, sauf
# `plancher`, qui ne tourne que sur les PR et se dit « sauté » sur main.
# Séparés par « | » : le nom d'un contrôle peut porter une espace.
# tests/test_deploiement.py refuse que les deux listes divergent.
CONTROLES_CI="verifier|couverture|systemd|windows-lanceur"

commande="${1:-passer}"

# L'adresse éprouvée en 200 : OBSIA_UI_URL_TEST d'abord (surcharge prioritaire),
# sinon elle se compose — mais **sans rien deviner** (relecture de #240) :
#   - le fichier des réglages se choisit comme lancer-obsia-ui.sh le refuse
#     lui-même : OBSIA_UI_ENV fait foi ; deux fichiers à la fois (celui de
#     ~/.config et celui du clone) refusent — le lanceur ne choisit pas en
#     silence, le déploiement non plus ; sinon .env du clone, sinon ~/.config ;
#   - l'hôte vient du .env (OBSIA_UI_HOST, défaut 127.0.0.1 comme config.py) :
#     c'est le seul des deux que le lanceur laisse à .env ;
#   - le **port effectif** se lit du réglage du lanceur (`PORT="…"` en tête de
#     $LANCEUR) : le lanceur écrase OBSIA_UI_PORT, le .env n'y fait qu'avertir
#     de sa divergence — lire le .env ferait éprouver 8080 à un service qui
#     écoute 8081, et le retour ar battre à chaque sonnerie. Port illisible :
#     refus net, le fixer par OBSIA_UI_URL_TEST.
# Le fichier de réglages, résolu comme le lanceur le résout (et l'interface le
# relit, pour vérifier qu'elle écrit le même) : OBSIA_UI_ENV fait foi ; deux
# fichiers à la fois refusent ; sinon .env du clone, sinon ~/.config.
resoudre_fichier_reglages() {
    local xdg="${XDG_CONFIG_HOME:-$HOME/.config}/obsia-ui/.env"
    if [ -n "${OBSIA_UI_ENV:-}" ]; then
        FICHIER_REGLAGES="$OBSIA_UI_ENV"
    elif [ -f "$xdg" ] && [ -f "$DEPOT/.env" ]; then
        echo "Deux fichiers de réglages : $xdg et $DEPOT/.env — comme le lanceur, le déploiement refuse de choisir en silence." >&2
        return 1
    elif [ -f "$DEPOT/.env" ]; then
        FICHIER_REGLAGES="$DEPOT/.env"
    else
        FICHIER_REGLAGES="$xdg"
    fi
    return 0
}

resoudre_url() {
    if [ -n "${OBSIA_UI_URL_TEST:-}" ]; then
        URL_TEST="$OBSIA_UI_URL_TEST"
        return 0
    fi
    resoudre_fichier_reglages || return 1
    local fichier="$FICHIER_REGLAGES"
    if [ ! -r "$fichier" ]; then
        echo "Ni OBSIA_UI_URL_TEST, ni un .env lisible ($fichier) : le déploiement refuse d'éprouver une adresse devinée." >&2
        return 1
    fi
    local hote port
    hote=$(sed -n 's/^[[:space:]]*\(export[[:space:]]\+\)\?OBSIA_UI_HOST=["\'"'"']\{0,1\}\([^"'"'"'[:space:]]*\).*/\2/p' "$fichier" | tail -1)
    [ -n "$hote" ] || hote=127.0.0.1
    port=$(grep -oE '^PORT="[0-9]+"' "$LANCEUR" | head -1 | grep -oE '[0-9]+')
    if [ -z "$port" ]; then
        echo "Le port effectif ne se laisse pas lire du lanceur ($LANCEUR, réglage PORT=\"…\") : le déploiement refuse de deviner — le fixer par OBSIA_UI_URL_TEST." >&2
        return 1
    fi
    URL_TEST="http://$hote:$port"
    return 0
}

# La trace vit dans le coffre, et le coffre ne se déduit pas du chemin du clone —
# le service de ia tourne depuis ~/.local/share. Sans OBSIA_UI_TRACE : refus net.
# Jamais une ligne écrite hors du coffre d'après un ../../.. deviné.
resoudre_trace() {
    if [ -z "${OBSIA_UI_TRACE:-}" ]; then
        echo "OBSIA_UI_TRACE manque : le déploiement ne peut pas consigner sans écrire hors du coffre." >&2
        echo "  La régler dans l'unité (ou son drop-in), par exemple vers _MAINTENANCE/deploiements-ia.md du coffre." >&2
        return 1
    fi
    TRACE="$OBSIA_UI_TRACE"
    return 0
}

# Une ligne de trace : jamais un secret (un sommet, un verdict), et si le
# fichier ne se laisse pas écrire, le déploiement reste acquitté — il a réussi.
consigner() {
    if printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$TRACE" 2>/dev/null; then
        return 0
    fi
    echo "Déploiement fait, mais la trace $TRACE ne se laisse pas écrire." >&2
    return 0
}

# Les dépendances du venv : réinstallées quand requirements.txt a changé sur le
# saut. Le venv ne se recrée pas — il survit (lancer-obsia-ui.sh le crée s'il
# manque, par uv).
reinstaller_dependances() {
    # Un venv uv n'a pas de pip (aperçu du 2026-11-18) : pip s'il est là, sinon
    # uv vers ce même venv, sinon le python du venv et son module pip. Aucun des
    # trois : refus bruyant — l'appelant fait le retour arrière.
    if [ -x "$VENV/bin/pip" ]; then
        "$VENV/bin/pip" install --quiet --disable-pip-version-check -r "$DEPOT/requirements.txt"
        return $?
    fi
    local uv_bin="${OBSIA_UI_UV:-}"
    if [ -z "$uv_bin" ]; then
        uv_bin="$(command -v uv 2>/dev/null || true)"
    fi
    if [ -n "$uv_bin" ] && [ -x "$uv_bin" ]; then
        "$uv_bin" pip install --quiet --python "$VENV/bin/python" -r "$DEPOT/requirements.txt"
        return $?
    fi
    if [ -x "$VENV/bin/python" ] && "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
        "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check -r "$DEPOT/requirements.txt"
        return $?
    fi
    echo "Ni pip dans le venv ($VENV), ni uv, ni python -m pip : les dépendances de requirements.txt ne peuvent pas être installées." >&2
    return 1
}

# Les deux conditions du déploiement : l'unité active, la page servie. Le « / »
# se lit sans jeton (les statiques ne le demandent pas) — c'est l'épreuve la
# plus proche de « l'interface est là ».
verification() {
    if ! systemctl --user is-active "$UNITE.service" >/dev/null 2>&1; then
        echo "L'unité $UNITE.service n'est pas active." >&2
        return 1
    fi
    if ! curl -fsS --max-time 10 "$URL_TEST/" >/dev/null 2>&1; then
        echo "La page $URL_TEST/ ne répond pas en 200." >&2
        return 1
    fi
    return 0
}

# Le pilotage du service passe par le lanceur — lui seul sait le venv, le jeton
# (sops) et l'unité. Le relancement échoué n'est pas fatal ici : la
# vérification qui suit décide du retour arrière. L'échec muet, si : le lanceur
# dit pourquoi (l'aperçu de vérification du 2026-11-18 a coûté six essais pour
# un sops absent du PATH de l'unité) — sa sortie va sur stderr, et la trace
# retient au moins sa première ligne.
RELANCE_SORTIE=""
relancer() {
    if ! RELANCE_SORTIE="$("$LANCEUR" lancer 2>&1)"; then
        echo "relance échouée — le lanceur a dit :" >&2
        printf '%s\n' "$RELANCE_SORTIE" >&2
        DERNIERE_PAROLE_LANCEUR=$(printf '%s\n' "$RELANCE_SORTIE" | head -n 1 | masquer_formes_de_secret)
        return 1
    fi
    DERNIERE_PAROLE_LANCEUR=""
    return 0
}

# La barrière anti-secret de la trace (relecture de #241) : le serveur refuse
# d'écrire ce qui porte une forme de secret (garde_des_secrets.py) ; la trace
# de déploiement, elle, **masque** au lieu de refuser — le diagnostic ne doit
# pas coûter un déploiement. Mêmes formes que la garde du serveur, par un
# équivalent shell : clé d'âge, clé privée PEM, jeton GitHub, clé sk-, clé AWS.
masquer_formes_de_secret() {
    sed -E \
        -e 's/age-secret-key-1[^[:space:]]*/[secret masqué]/g' \
        -e 's/-----BEGIN [A-Z ]*PRIVATE KEY-----.*/[secret masqué]/g' \
        -e 's/(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}/[secret masqué]/g' \
        -e 's/sk-[A-Za-z0-9_-]{20,}/[secret masqué]/g' \
        -e 's/AKIA[0-9A-Z]{16}/[secret masqué]/g'
}

# Une valeur pour une ligne Environment= de l'unité (relecture de #240) :
# entre guillemets doubles — un chemin avec espace casse l'unité sans eux — et
# avec les trois échappements que systemd y honore : backslash, guillemet,
# et le dollar double (\$ subit l'expansion systemd).
valeur_pour_unite() {
    printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\$/\$\$/g'
}

# Le mode : la dernière affectation OBSIA_UI_MISE_A_JOUR du fichier de réglages
# résolu. Absent ou fichier illisible : auto (le comportement d'avant). Une
# valeur autre qu'auto/manuel : manuel, et on le dit.
MODE="auto"
resoudre_mode() {
    MODE="auto"
    local pourquoi
    if [ -z "$FICHIER_REGLAGES" ] && ! pourquoi=$(resoudre_fichier_reglages 2>&1); then
        # Le repli en auto ne se tait pas : la trace dit qu'il a eu lieu, et pourquoi.
        consigner "mode : fichier de réglages non résolu ($pourquoi) — mode auto par défaut"
        return 0
    fi
    [ -n "$FICHIER_REGLAGES" ] || resoudre_fichier_reglages 2>/dev/null || true
    if [ -e "$FICHIER_REGLAGES" ] && [ ! -r "$FICHIER_REGLAGES" ]; then
        consigner "mode : $FICHIER_REGLAGES illisible — mode auto par défaut"
        return 0
    fi
    [ -r "$FICHIER_REGLAGES" ] || return 0
    local lu
    lu=$(sed -n 's/^[[:space:]]*\(export[[:space:]]\+\)\?OBSIA_UI_MISE_A_JOUR=["\'"'"']\{0,1\}\([^"\'"'"'[:space:]]*\).*/\2/p' "$FICHIER_REGLAGES" | tail -1)
    case "$lu" in
    "" | auto) MODE="auto" ;;
    manuel) MODE="manuel" ;;
    *)
        echo "OBSIA_UI_MISE_A_JOUR=« $lu » n'est ni auto ni manuel ($FICHIER_REGLAGES) : traité comme manuel." >&2
        MODE="manuel"
        ;;
    esac
}

# La demande de l'interface : balayée si elle a plus de 24 h, sinon consommée
# par renommage — juste après le verrou, avant toute autre vérification. Le
# trap de sortie consigne alors le verdict avec son identifiant.
identifiant_de() {
    sed -n 's/^id=\([A-Za-z0-9_-]\{1,64\}\)$/\1/p' "$1" 2>/dev/null | head -1
}
balayer_demandes() {
    local f id
    for f in "$DEMANDE" "$EN_COURS"; do
        [ -f "$f" ] || continue
        if [ -n "$(find "$f" -maxdepth 0 -mmin +"$EXPIRATION_DEMANDE_MIN" 2>/dev/null)" ]; then
            id=$(identifiant_de "$f")
            consigner "demande ${id:-sans-identifiant} : expirée (plus de 24 h), balayée sans être servie"
            rm -f "$f"
        fi
    done
}
consommer_demande() {
    [ -f "$DEMANDE" ] || return 0
    mv -f "$DEMANDE" "$EN_COURS" 2>/dev/null || return 0
    DEMANDE_ID=$(identifiant_de "$EN_COURS")
    [ -n "$DEMANDE_ID" ] || DEMANDE_ID="sans-identifiant"
}
fin_de_demande() {
    local code=$?
    if [ -n "$DEMANDE_ID" ] && [ "${REMETTRE_DEMANDE:-0}" = "1" ]; then
        # Un report n'est pas une réponse : la demande retourne en place, et
        # le passage suivant la servira (en manuel, sinon, plus rien n'avancerait).
        if [ ! -e "$DEMANDE" ] && mv -f "$EN_COURS" "$DEMANDE" 2>/dev/null; then
            consigner "demande $DEMANDE_ID : ${VERDICT}, reprise au passage suivant"
            return
        fi
    fi
    if [ -n "$DEMANDE_ID" ]; then
        consigner "demande $DEMANDE_ID : ${VERDICT:-sortie (code $code)}"
        rm -f "$EN_COURS"
    fi
}

# L'environnement de l'unité de l'interface : une valeur, déséchappée par
# shlex (systemd la rend entre guillemets si elle porte une espace).
# Le python qui déséchappe : celui du venv, sinon python3 ; aucun des deux, un
# refus bruyant — jamais une sortie muette sous set -e.
python_pour_installer() {
    if [ -x "$VENV/bin/python" ]; then
        printf '%s' "$VENV/bin/python"
    elif command -v python3 >/dev/null 2>&1; then
        command -v python3
    else
        return 1
    fi
}
valeur_env_unite() {
    local unite="$1" cle="$2" python
    if ! python=$(python_pour_installer); then
        echo "Ni le python du venv ($VENV/bin/python), ni python3 : l'environnement de $unite ne peut pas être lu (déséchappement)." >&2
        echo "  Installer python3, ou régler OBSIA_UI_VENV, puis relancer : $0 installer-timer" >&2
        return 1
    fi
    local brut
    brut=$(systemctl --user show -p Environment --value "$unite" 2>/dev/null || true)
    printf '%s' "$brut" | "$python" -c 'import shlex, sys
cle = sys.argv[1]
for mot in shlex.split(sys.stdin.read()):
    if mot.startswith(cle + "="):
        print(mot[len(cle) + 1:])' "$cle" | tail -1
}

# L'état de la CI du commit $1 : CI_ETAT vaut vert, en-cours, rouge ou illisible,
# CI_DETAIL dit pourquoi. Seul « vert » autorise le déploiement : un contrôle
# exigé absent de la réponse (CI pas encore créée) compte comme en cours.
# Lecture sans jeton (dépôt public) : 60 requêtes par heure, le timer en fait
# douze au plus, et seulement tant qu'un sommet attend.
CI_ETAT=""
CI_DETAIL=""
lire_ci() {
    local commit="$1" api="${OBSIA_UI_CI_API:-}" amont python reponse verdict
    CI_ETAT="illisible"
    if [ -z "$api" ]; then
        amont=$(git config --get remote.origin.url || true)
        if [[ "$amont" =~ ^(https://([^/@]+@)?github\.com/|(ssh://)?git@github\.com[:/])([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/?$ ]]; then
            api="https://api.github.com/repos/${BASH_REMATCH[4]%.git}"
        else
            CI_DETAIL="l'amont n'est pas sur GitHub"
            return 0
        fi
    fi
    if ! python=$(python_pour_installer); then
        CI_DETAIL="ni le python du venv, ni python3 pour lire la réponse"
        return 0
    fi
    if ! reponse=$(curl -fsS --max-time 15 -H "Accept: application/vnd.github+json" \
        "$api/commits/$commit/check-runs?per_page=100" 2>/dev/null); then
        CI_DETAIL="GitHub ne répond pas ou refuse"
        return 0
    fi
    if ! verdict=$(printf '%s' "$reponse" | "$python" -c 'import json, sys
exiges = sys.argv[1].split("|")
controles = [c for c in json.load(sys.stdin)["check_runs"] if c["name"] in exiges]
finis = [c for c in controles if c["status"] == "completed"]
rouges = {c["name"] for c in finis if c["conclusion"] != "success"}
attendus = set(exiges) - {c["name"] for c in finis} | {c["name"] for c in controles if c["status"] != "completed"}
etat, noms = ("rouge", rouges) if rouges else ("en-cours", attendus) if attendus else ("vert", ())
print(etat, ", ".join(n for n in exiges if n in noms))' "$CONTROLES_CI" 2>/dev/null); then
        CI_DETAIL="réponse de GitHub incompréhensible"
        return 0
    fi
    CI_ETAT="${verdict%% *}"
    CI_DETAIL="${verdict#* }"
}

# Une retenue se dit une fois par sommet et par état : le timer repasse toutes
# les cinq minutes, et une CI rouge y laisserait trois cents lignes par jour.
# La marque « <sommet>:<état> <depuis> » vit dans les données, jamais dans /tmp.
MARQUE_CI="$DONNEES/retenue-par-la-ci"
CI_ATTENTE_MAX="${OBSIA_UI_CI_ATTENTE_MAX:-10800}"
consigner_une_fois() {
    local cle="$1" lu=""
    read -r lu _ 2>/dev/null <"$MARQUE_CI" || true
    [ "$lu" = "$cle" ] && return 0
    consigner "$2"
    { mkdir -p "$DONNEES" && printf '%s %s\n' "$cle" "$(date +%s)" >"$MARQUE_CI"; } 2>/dev/null || true
}
# Vrai si le commit $1 attend sa CI depuis plus de CI_ATTENTE_MAX : une CI qui
# ne finit jamais gèlerait sinon les déploiements en sortie 0, sans signal.
ci_sans_verdict() {
    local lu="" depuis=""
    read -r lu depuis 2>/dev/null <"$MARQUE_CI" || true
    [ "$lu" = "$1:sans-verdict" ] && return 0
    [ "$lu" = "$1:en-cours" ] && [[ "$depuis" =~ ^[0-9]+$ ]] \
        && [ $(( $(date +%s) - depuis )) -ge "$CI_ATTENTE_MAX" ]
}

installer_timer() {
    # Garde sops, arbitrage à deux filets (aperçu de vérification du
    # 2026-11-18) : la garde attrape ici l'installation où sops n'existe
    # nulle part — refus bruyant avant même d'écrire l'unité ; le PATH porté
    # ci-dessous attrape l'installation où sops existe, mais hors du PATH
    # que systemd --user accorde à l'unité — ~/.local/bin n'y figure pas,
    # c'était le cas d'ia, mesuré. Aucun des deux ne laisse l'unité mourir
    # en silence.
    if ! command -v sops >/dev/null 2>&1; then
        echo "sops est absent du PATH — le lanceur du déploiement ne saurait pas relancer le service (jeton illisible). L'installer, ou fixer le PATH, avant d'installer le timer." >&2
        exit 1
    fi
    # Même garde que le lanceur (relecture de #242) : le PATH porté à
    # l'unité suit le même régime que les chemins qui y voyagent — `%` est un
    # spécificateur systemd qui ne s'échappe pas dans Environment= ; un PATH
    # qui en porte un se refuse bruyamment, il ne s'écrit pas. Sans cette
    # garde, une unité timer invalide attendrait son premier passage.
    case "$PATH" in
    *%*)
        echo "Le PATH contient « % », que systemd interpréterait dans Environment= : l'unité ne démarrerait pas sur ce PATH." >&2
        echo "  Régler un PATH sans ce caractère, puis relancer : $0 installer-timer" >&2
        exit 1
        ;;
    esac
    mkdir -p "$CHEMIN_UNITES"
    # La trace (et l'adresse, si l'installeur la fixe) suit l'installation :
    # réglées dans le shell qui installe, elles sont portées par l'unité —
    # la trace n'y est jamais écrite en dur si elle manque : le passage la
    # réclamera bruyamment, et l'unité reste celle du dépôt.
    IMPLICITES=""
    # M3 : le déployeur et l'interface lisent les mêmes chemins. Le fichier de
    # réglages est celui que l'unité de l'interface porte (jamais recalculé) ;
    # les données sont le défaut de config.py, que l'interface ne porte pas.
    local env_interface
    env_interface=$(valeur_env_unite "$UNITE.service" OBSIA_UI_ENV) || exit 1
    if [ -n "$env_interface" ]; then
        IMPLICITES="$IMPLICITES
Environment=\"OBSIA_UI_ENV=$(valeur_pour_unite "$env_interface")\""
    fi
    IMPLICITES="$IMPLICITES
Environment=\"OBSIA_UI_DATA=$(valeur_pour_unite "$DEPOT/data")\""
    if [ -n "${OBSIA_UI_TRACE:-}" ]; then
        IMPLICITES="$IMPLICITES
Environment=\"OBSIA_UI_TRACE=$(valeur_pour_unite "$OBSIA_UI_TRACE")\""
    fi
    if [ -n "${OBSIA_UI_URL_TEST:-}" ]; then
        IMPLICITES="$IMPLICITES
Environment=\"OBSIA_UI_URL_TEST=$(valeur_pour_unite "$OBSIA_UI_URL_TEST")\""
    fi
    # Le PATH du shell qui installe suit l'unité : systemd --user n'accorde
    # pas ~/.local/bin, où vit souvent sops — sans ce portage, le lanceur
    # mourait en silence à chaque passage (aperçu du 2026-11-18).
    IMPLICITES="$IMPLICITES
Environment=\"PATH=$(valeur_pour_unite "$PATH")\""
    cat >"$CHEMIN_UNITES/$NOM_TIMER.service" <<UNITE
# OBSIA-UI — déploiement automatique au sommet de main (écrit par deployer.sh).
[Unit]
Description=OBSIA-UI — déployer le sommet de main sur la VM (deploiement/deployer.sh)

[Service]
Type=oneshot
WorkingDirectory=$DEPOT
ExecStart=$DEPOT/deploiement/deployer.sh$IMPLICITES
UNITE
    cat >"$CHEMIN_UNITES/$NOM_TIMER.timer" <<UNITE
# OBSIA-UI — le déploiement se déclenche seul à chaque fusion sur main
# (décision du 2026-11-18). Le contrôle ne déploie que si le sommet distant
# diffère du HEAD du clone de service et que sa CI est verte : les cinq autres
# passages sur six ne font qu'un fetch.
[Unit]
Description=OBSIA-UI — contrôler le sommet de main toutes les cinq minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
RandomizedDelaySec=60
Persistent=true

[Install]
WantedBy=timers.target
UNITE
    systemctl --user daemon-reload
    systemctl --user enable --now "$NOM_TIMER.timer"
    echo "Timer installé : systemctl --user list-timers $NOM_TIMER.timer"
    echo "Arrêter le déploiement automatique : systemctl --user disable --now $NOM_TIMER.timer"
}

case "$commande" in
installer-timer)
    installer_timer
    exit 0
    ;;
passer | forcer)
    # Rien ne se devine (aperçu d'installation du 2026-11-18) : résoudre
    # l'adresse et la trace AVANT le verrou et tout geste — un refus ici ne
    # laisse ni trace, ni déploiement à moitié fait.
    resoudre_url || exit 1
    resoudre_trace || exit 1
    # Relecture b : sans flock, refus bruyant — un déploiement qui tournerait
    # sans verrou pourrait se chevaucher avec son propre retour arrière, et
    # l'absence de l'outil ne doit jamais passer pour un déploiement désactivé
    # calmement : la sonnerie suivante échouerait pareil, et personne ne le
    # verrait. Pas de trace : rien n'a été tenté, il n'y a rien à consigner.
    if ! command -v flock >/dev/null 2>&1; then
        echo "flock est absent — le déploiement automatique refuse de courir sans verrou." >&2
        exit 1
    fi
    # Relecture de la PR #239 : un run manuel peut démarrer pendant que le timer
    # déploye — ou pire, pendant son retour arrière. Deux runs qui se
    # chevauchent feraient dire à la trace « déployé » d'un état annulé
    # aussitôt après. Le verrou est pris AVANT tout geste, et un passage qui
    # le trouve pris s'en va : le run en cours voit le même sommet à la
    # prochaine sonnerie, cinq minutes plus tard — il ne perd rien, il
    # n'empêche rien. Non-bloquant : attendre son tour ne sert personne.
    exec 9>"$VERROU" || exit 1
    if ! flock -n 9; then
        # La demande n'est pas lue : elle reste, servie au passage suivant.
        consigner "contrôle abandonné : un déploiement est déjà en cours"
        exit 0
    fi
    balayer_demandes
    consommer_demande
    trap fin_de_demande EXIT
    resoudre_mode
    ;;
*)
    echo "Usage : $0 [passer|forcer|installer-timer]" >&2
    exit 2
    ;;
esac

cd "$DEPOT"

# Passer par un fichier de trace et un venv avant de toucher à Git : le dépôt
# de service se tient là où il est — un appel à la mode locale ne doit pas
# déployer autre chose.
# Un fetch en échec se capture (plus laissé à set -e) : une demande en cours
# doit le voir consigné avec son identifiant.
if ! git fetch --quiet origin; then
    echo "Le fetch de origin a échoué — pas de déploiement." >&2
    VERDICT="fetch en échec — rien n'a bougé"
    exit 1
fi

BRANCHE=$(git rev-parse --abbrev-ref HEAD)
if [ "$BRANCHE" != "main" ]; then
    echo "Le clone de service est sur « $BRANCHE », pas « main » — pas de déploiement." >&2
    VERDICT="refus : le clone de service est sur « $BRANCHE », pas main"
    exit 1
fi
if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "L'arbre du clone de service n'est pas propre — pas de déploiement." >&2
    VERDICT="refus : l'arbre du clone de service est modifié"
    exit 1
fi

ICI=$(git rev-parse HEAD)
LOIN=$(git rev-parse origin/main)
if [ "$ICI" = "$LOIN" ]; then
    # Rien à faire : le cas le plus fréquent, et il ne laisse pas de trace —
    # sauf pour une demande, qui doit voir sa réponse.
    VERDICT="déjà à jour ($ICI)"
    exit 0
fi
if [ "$MODE" = "manuel" ] && [ -z "$DEMANDE_ID" ] && [ "$commande" != "forcer" ]; then
    # Manuel : le sommet se voit (fetch fait), il ne se déploie qu'à la demande.
    echo "Mode manuel : $LOIN est disponible, il attend une demande." >&2
    exit 0
fi

# Seulement si la CI du commit visé est verte (2026-12-24). « forcer » est la
# sortie de secours : à la main, sans lire la CI, et la trace le dit.
if [ "$commande" = "forcer" ]; then
    consigner "forcé $LOIN : la CI n'a pas été lue"
else
    lire_ci "$LOIN"
    if [ "$CI_ETAT" = "en-cours" ] && ci_sans_verdict "$LOIN"; then
        CI_ETAT="sans-verdict"
    fi
    case "$CI_ETAT" in
    vert) ;;
    en-cours)
        consigner_une_fois "$LOIN:en-cours" "reporté $LOIN : CI en cours ($CI_DETAIL)"
        VERDICT="reportée : CI en cours ($CI_DETAIL)"
        REMETTRE_DEMANDE=1
        exit 0
        ;;
    sans-verdict)
        echo "La CI de $LOIN n'a toujours pas fini ($CI_DETAIL) — pas de déploiement. En urgence : $0 forcer" >&2
        consigner_une_fois "$LOIN:sans-verdict" "refus $LOIN : CI sans verdict depuis plus de $CI_ATTENTE_MAX s ($CI_DETAIL)"
        VERDICT="refus : CI sans verdict ($CI_DETAIL)"
        exit 1
        ;;
    rouge)
        echo "La CI de $LOIN est rouge ($CI_DETAIL) — pas de déploiement." >&2
        consigner_une_fois "$LOIN:rouge" "refus $LOIN : CI rouge ($CI_DETAIL)"
        VERDICT="refus : CI rouge ($CI_DETAIL)"
        exit 1
        ;;
    *)
        echo "La CI de $LOIN ne se lit pas ($CI_DETAIL) — pas de déploiement. En urgence : $0 forcer" >&2
        consigner_une_fois "$LOIN:illisible" "refus $LOIN : CI illisible ($CI_DETAIL)"
        VERDICT="refus : CI illisible ($CI_DETAIL)"
        exit 1
        ;;
    esac
fi
rm -f "$MARQUE_CI"

# Ne pas redémarrer sous un tour en cours (2026-11-19, retour de Kev : la
# fusion de #250 a coupé un tour en plein travail). Le service dit s'il est
# occupé (GET /occupation, sans jeton, rien d'autre que ce booléen) ; tant
# qu'il l'est, le passage se reporte au suivant — cinq minutes plus tard — et
# le dit. Un tour bloqué ne fige pas les déploiements : passé
# OBSIA_UI_ATTENTE_MAX (une heure par défaut), on déploie quand même, et on le
# dit. Un service qui ne répond pas à la route (version d'avant, ou à
# l'arrêt) ne retient rien : c'est la vérification qui suit qui tranche.
ATTENTE_MAX="${OBSIA_UI_ATTENTE_MAX:-3600}"
# La marque vit dans les données, comme celle de la CI : le verrou peut être
# dans /tmp. Son contenu ne vaut que s'il est un nombre — un calcul du shell
# exécuterait autre chose — et une date passée — une horloge reculée rendrait
# l'attente négative, jamais dépassée —, sinon l'attente repart de maintenant.
MARQUE_ATTENTE="$DONNEES/attente-d-un-tour"
OCCUPATION=$(curl -fsS --max-time 5 "$URL_TEST/occupation" 2>/dev/null || true)
if printf '%s' "$OCCUPATION" | grep -q '"occupe": *true'; then
    DEPUIS=""
    MAINTENANT=$(date +%s)
    SANS_MARQUE=""
    read -r DEPUIS 2>/dev/null <"$MARQUE_ATTENTE" || true
    if ! [[ "$DEPUIS" =~ ^[1-9][0-9]{0,11}$ ]] || [ "$DEPUIS" -gt "$MAINTENANT" ]; then
        DEPUIS=$MAINTENANT
        # Sans marque, chaque passage repart de zéro : la limite ne s'atteint
        # plus, et cela doit se lire dans la trace.
        { mkdir -p "$DONNEES" && printf '%s\n' "$DEPUIS" >"$MARQUE_ATTENTE"; } 2>/dev/null \
            || SANS_MARQUE=" — marque d'attente non écrite ($MARQUE_ATTENTE) : la limite ne compte plus"
    fi
    ATTENDU=$(( MAINTENANT - DEPUIS ))
    if [ "$ATTENDU" -lt "$ATTENTE_MAX" ]; then
        consigner "reporté $LOIN : un tour est en cours (attente ${ATTENDU} s sur ${ATTENTE_MAX} s)$SANS_MARQUE"
        VERDICT="reportée : un tour est en cours"
        REMETTRE_DEMANDE=1
        exit 0
    fi
    consigner "attente dépassée (${ATTENDU} s) : déploiement de $LOIN malgré un tour en cours"
fi
# Une marque qui ne s'enlève pas n'arrête pas un déploiement déjà annoncé.
rm -f "$MARQUE_ATTENTE" || consigner "marque d'attente non retirée ($MARQUE_ATTENTE)"

# L'échec du ff-only ne déplace rien (arbre non tenu, untracked en travers) :
# rien n'est à rattraper, mais le refus se dit — une fusion non déployée doit se
# voir, même quand c'est l'arbre local qui l'empêche.
if ! git merge --ff-only origin/main >/dev/null; then
    echo "La fusion ff-only de origin/main a échoué (arbre non tenu) — pas de déploiement." >&2
    consigner "refus $LOIN (fusion ff-only impossible : arbre du clone non tenu)"
    VERDICT="refus : fusion ff-only impossible"
    exit 1
fi

DEPENDANCES_CHANGEES=0
if ! git diff --quiet "$ICI" "$LOIN" -- requirements.txt; then
    DEPENDANCES_CHANGEES=1
fi

if [ "$DEPENDANCES_CHANGEES" = "1" ]; then
    # Échec d'installation des dépendances : retour arrière tout de suite —
    # partir sur un redémarrage qui s'appuierait sur des
    # dépendances non installées serait déployer un état non tenu.
    if ! reinstaller_dependances; then
        # Le reset se garde aussi ici (relecture de #241) : un reset qui échoue
        # sous set -euo pipefail interromprait sans rien consigner.
        if git reset --hard --quiet "$ICI"; then
            consigner "retour arrière $LOIN → $ICI (dépendances : le venv n'a pas suivi requirements.txt)"
            VERDICT="retour arrière $LOIN → $ICI (dépendances)"
        else
            echo "Le retour arrière n'a pas rejoint $ICI — l'arbre est resté sur $LOIN : à la main : git -C $DEPOT reset --hard $ICI" >&2
            consigner "retour arrière IMPOSSIBLE $LOIN → $ICI (le reset a échoué) — l'arbre est resté sur $LOIN"
        fi
        exit 1
    fi
fi

if ! relancer || ! verification; then
    # Le reset se garde (relecture de #241) : sous set -euo pipefail, un reset
    # qui échoue (verrou Git, disque plein) interromprait sans rien consigner
    # — l'arbre resterait déployé et la trace muette.
    if ! git reset --hard --quiet "$ICI"; then
        echo "Le retour arrière n'a pas rejoint $ICI — l'arbre est resté sur $LOIN : à la main : git -C $DEPOT reset --hard $ICI, puis relancer : $LANCEUR lancer" >&2
        consigner "retour arrière IMPOSSIBLE $LOIN → $ICI (le reset a échoué) — l'arbre est resté sur $LOIN"
        VERDICT="retour arrière IMPOSSIBLE $LOIN → $ICI"
        exit 1
    fi
    [ "$DEPENDANCES_CHANGEES" = "1" ] && reinstaller_dependances || true
    # Le retour arrière se vérifie lui-même (relecture de #241) : reset,
    # relance, puis les deux épreuves de verification(). Un retour arrière
    # qui échoue laisse la VM à moitié déployée — jamais en silence : trace
    # distincte (« INCOMPLET ») et sortie non nulle. Quand il réussit, la
    # trace le dit : le sommet d'avant est servi, pas seulement atteint.
    MOTIF_INCOMPLET=""
    if ! relancer; then
        MOTIF_INCOMPLET="relance échouée — le lanceur a dit : $DERNIERE_PAROLE_LANCEUR"
    elif ! verification; then
        MOTIF_INCOMPLET="le service relancé ne vérifie pas sur le sommet d'avant"
    fi
    if [ -n "$MOTIF_INCOMPLET" ]; then
        echo "Retour arrière INCOMPLET ($MOTIF_INCOMPLET) — à la main : $LANCEUR lancer, puis reprendre." >&2
        consigner "retour arrière INCOMPLET $LOIN → $ICI (échec du retour arrière lui-même : $MOTIF_INCOMPLET)"
        VERDICT="retour arrière INCOMPLET $LOIN → $ICI"
        exit 1
    fi
    consigner "retour arrière $LOIN → $ICI (vérification de service échouée) — service relancé et vérifié sur le sommet d'avant"
    VERDICT="retour arrière $LOIN → $ICI (vérification de service échouée)"
    exit 1
fi

SOMMETS=$(git rev-list --count "$ICI".."$LOIN")
consigner "déployé $ICI → $LOIN ($SOMMETS commit(s) franchi(s), dépendances $([ "$DEPENDANCES_CHANGEES" = "1" ] && echo réinstallées || echo intactes))"
VERDICT="déployé $ICI → $LOIN ($SOMMETS commit(s))"
echo "Déployé : $ICI → $LOIN ($SOMMETS commits)."
