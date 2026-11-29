#!/usr/bin/env bash
# =============================================================================
# tester.sh — relance les suites de tests d'OBSIA-UI quand `main` avance
# =============================================================================
#
# Le déployeur (deployer.sh) surveille `origin/main` et met le service à jour
# toutes les cinq minutes ; il ne tourne jamais les suites : elles prennent une
# grosse quinzaine de minutes et ne doivent pas bloquer un déploiement. Ce
# script les rattrape, dans un clone séparé, dès que le déploiement a fait
# avancer `main` — et il alerte (trace + ntfy) quand elles échouent, pour qu'un
# retour en arrière ne soit pas découvert des jours plus tard, faute de CI.
#
# Pourquoi un clone séparé : le déployeur fait parfois `git reset --hard`
# (retour en arrière) dans le dépôt servi ; une suite en train d'y tourner serait
# piétinée, et ses traces (`__pycache__`, `.pytest_cache`) saliraient l'arbre que
# le déployeur veut propre. Un clone jetable règle les deux.
#
# Rien n'est deviné :
#   OBSIA_UI_CLONE_TESTS   le clone où tournent les suites (obligatoire).
#   OBSIA_UI_TRACE_TESTS   le journal Markdown de chaque tentative (obligatoire).
#   OBSIA_UI_DATA_TESTS    le dossier des demandes déposées par l'interface
#                          (« Lancer les tests ») ; l'unité le porte.
#   python3 du PATH        le python des suites (avec segno, comme la CI). Jamais
#                          le venv : sous $HOME, le bac des serveurs MCP le masque.
#   OBSIA_UI_NTFY_URL / _JETON / _SUJET  la notification de secours, lue de
#                          l'environnement comme le fait l'application ; absente,
#                          pas de notification. Le _JETON est décrypté à la volée
#                          (sops) au moment d'alerter, jamais avant.
#   OBSIA_UI_SECRETS_COMMUN le fichier sops qui porte le jeton (défaut : le même
#                          que lancer-obsia-ui.sh).
#   OBSIA_UI_DEPOT         le clone de service, lu par l'installeur pour cloner
#                          (défaut : le dossier parent, comme deployer.sh).
#
# Deux commandes, comme le déployeur :
#   installer-timer  — pose l'unité obsia-ui-tests.{service,timer}.
#   passer           — un passage : fetch, détecte du neuf, tourne les suites.
#
# La liste des suites n'est jamais recopiée ici : elle est lue à chaque passage
# dans `.github/workflows/verifier.yml` (le même bloc que la CI), pour qu'une
# suite ajoutée au dépôt soit testée sans qu'on pense à ce script.

set -euo pipefail

DEPOT="${OBSIA_UI_DEPOT:-$(cd "$(dirname "$0")/.." && pwd)}"
CLONE_TESTS="${OBSIA_UI_CLONE_TESTS:-}"
TRACE_TESTS="${OBSIA_UI_TRACE_TESTS:-}"
SECRETS_COMMUN="${OBSIA_UI_SECRETS_COMMUN:-${XDG_CONFIG_HOME:-$HOME/.config}/obsia/secrets.enc.yaml}"
# Le verrou interdit deux passages simultanés (les suites sont longues) ; il est
# distinct de celui du déployeur : les deux ne se marchent pas dessus.
VERROU="${OBSIA_UI_VERROU_TESTS:-${XDG_RUNTIME_DIR:-/tmp}/obsia-ui-tests.lock}"
CHEMIN_UNITES="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
NOM_TIMER="${OBSIA_UI_TESTS_UNITE:-obsia-ui-tests}"
# Les demandes que l'interface dépose pour « Lancer les tests » (même régime que
# le déployeur : un fichier atomique, un identifiant, un verdict dans la trace).
DONNEES_TESTS="${OBSIA_UI_DATA_TESTS:-${XDG_DATA_HOME:-$HOME/.local/share}/obsia-ui-tests/data}"
DEMANDE="$DONNEES_TESTS/demande-de-tests"
EN_COURS="$DEMANDE.en-cours"
DEMANDE_ID=""
VERDICT=""

commande="${1:-passer}"

# ── Le journal, jamais deviné ────────────────────────────────────────────────
# Même régime que le déployeur : sans trace, une tentative ne laisse rien à
# relire — refus net plutôt qu'un passage muet.
resoudre_trace() {
    if [ -z "$TRACE_TESTS" ]; then
        echo "OBSIA_UI_TRACE_TESTS est vide : sans journal, une tentative ne laisse rien à relire." >&2
        echo "  Régler OBSIA_UI_TRACE_TESTS (ex. /srv/mon-coffre/_MAINTENANCE/tests-ia.md), puis relancer." >&2
        return 1
    fi
    local parent
    parent=$(dirname "$TRACE_TESTS")
    if [ ! -d "$parent" ]; then
        echo "Le dossier de la trace ($parent) n'existe pas : la tentative ne pourrait rien consigner." >&2
        return 1
    fi
    printf '%s' "$TRACE_TESTS"
}

# Best-effort : une trace qui ne s'écrit pas ne casse pas le passage (comme le
# déployeur), mais elle ne se tait pas.
consigner() {
    local trace
    trace=$(resoudre_trace) || return 0
    printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$trace"
}

# ── La demande déposée par l'interface ───────────────────────────────────────
# Même protocole que le déployeur : le fichier `demande-de-tests` porte `id=` et
# `date=` ; le passage qui le trouve le consomme (renomme en `.en-cours`), et le
# verdict est tracé sous la forme « demande <id> : <verdict> », que l'interface
# relit par `?demande=<id>`.
identifiant_de() {
    sed -n 's/^id=\([0-9a-f]\{12\}\)$/\1/p' "$1" 2>/dev/null | tail -1
}

consommer_demande() {
    [ -f "$DEMANDE" ] || return 0
    mkdir -p "$(dirname "$EN_COURS")"
    mv -f "$DEMANDE" "$EN_COURS" 2>/dev/null || return 0
    DEMANDE_ID=$(identifiant_de "$EN_COURS")
    if [ -z "$DEMANDE_ID" ]; then
        rm -f "$EN_COURS"
    fi
}

clore_demande() {
    if [ -n "${DEMANDE_ID:-}" ]; then
        consigner "demande $DEMANDE_ID : ${VERDICT:-sortie}"
        rm -f "$EN_COURS"
    fi
}

# La barrière anti-secret de la trace (mêmes formes que deployer.sh) : la trace
# masque au lieu de refuser — le diagnostic ne doit pas coûter une alerte.
masquer_formes_de_secret() {
    sed -E \
        -e 's/age-secret-key-1[^[:space:]]*/[secret masqué]/g' \
        -e 's/-----BEGIN [A-Z ]*PRIVATE KEY-----.*/[secret masqué]/g' \
        -e 's/(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}/[secret masqué]/g' \
        -e 's/sk-[A-Za-z0-9_-]{20,}/[secret masqué]/g' \
        -e 's/AKIA[0-9A-Z]{16}/[secret masqué]/g'
}

# Une valeur pour une ligne Environment= de l'unité (mêmes échappements que
# deployer.sh) : backslash, guillemet, et dollar double.
valeur_pour_unite() {
    printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\$/\$\$/g'
}

# Le python des suites : python3 du PATH, jamais celui du venv. Le venv vit sous
# $HOME, que le bac des serveurs MCP masque ; `sys.executable` y deviendrait
# introuvable et les suites MCP échoueraient (FileNotFoundError). python3 du
# système, lui, vit sous /usr : il reste visible dans le bac. On exige aussi
# segno (seule dépendance), installé pour python3 comme le fait la CI.
python_pour_suites() {
    if ! command -v python3 >/dev/null 2>&1; then
        echo "python3 est absent du PATH : l'installer pour tourner les suites." >&2
        return 1
    fi
    if ! python3 -c "import segno" >/dev/null 2>&1; then
        echo "segno (seule dépendance) est absent pour python3." >&2
        echo "  L'installer : python3 -m pip install --user -r requirements.txt" >&2
        return 1
    fi
    command -v python3
}

# ── La liste des suites, lue dans le workflow (jamais recopiée) ─────────────
# Le bloc « run: | » de l'étape des suites de .github/workflows/verifier.yml est
# l'unique source de vérité (la CI le tourne aussi) : on l'extrait à chaque
# passage, pour qu'une suite ajoutée au dépôt soit testée sans qu'on pense ici.
extraire_les_suites() {
    local chemin="$1" python
    python=$(python_pour_suites) || return 1
    "$python" - "$chemin" <<'PY'
import sys

chemin = sys.argv[1]
lignes = open(chemin, encoding="utf-8").read().splitlines()
i = 0
while i < len(lignes):
    if lignes[i].strip() == "run: |":
        base = len(lignes[i]) - len(lignes[i].lstrip())
        contenu = []
        indent = None
        j = i + 1
        while j < len(lignes):
            ligne = lignes[j]
            if not ligne.strip():
                contenu.append("")
                j += 1
                continue
            profondeur = len(ligne) - len(ligne.lstrip())
            if profondeur <= base:
                break
            if indent is None:
                indent = profondeur
            contenu.append(ligne[indent:])
            j += 1
        sys.stdout.write("\n".join(contenu).rstrip("\n") + "\n")
        raise SystemExit(0)
    i += 1
sys.stderr.write("« run: | » introuvable dans " + chemin + "\n")
raise SystemExit(1)
PY
}

# ── L'alerte de secours ──────────────────────────────────────────────────────
# Réutilise obsia_ui.ntfy (mêmes adresse, jeton, sujet que l'application) : on
# ne recopie pas la logique de notification. Jamais fatale : un téléphone muet ne
# défait pas un verdict déjà tracé. Le jeton est décrypté à la volée par sops.
notifier_echec() {
    local titre="$1" message="$2" python
    if [ -z "${OBSIA_UI_NTFY_URL:-}" ]; then
        return 0  # adresse absente : comme l'application, pas de notification
    fi
    python=$(python_pour_suites) || return 0
    if command -v sops >/dev/null 2>&1 && [ -f "$SECRETS_COMMUN" ]; then
        sops exec-env "$SECRETS_COMMUN" "$python" - "$CLONE_TESTS" "$titre" "$message" <<'PY' || return 0
import os, sys, types
sys.path.insert(0, sys.argv[1])
from obsia_ui import ntfy
config = types.SimpleNamespace(
    ntfy_url=os.environ.get("OBSIA_UI_NTFY_URL", ""),
    ntfy_jeton=os.environ.get("OBSIA_UI_NTFY_JETON", ""),
    ntfy_sujet=os.environ.get("OBSIA_UI_NTFY_SUJET", ""),
    ntfy_delai=os.environ.get("OBSIA_UI_NTFY_DELAI", ""),
)
ok = ntfy.notifier(config, sys.argv[3], "OBSIA-UI (tests)", "erreur", titre=sys.argv[2])
raise SystemExit(0 if ok else 2)
PY
    else
        "$python" - "$CLONE_TESTS" "$titre" "$message" <<'PY' || return 0
import os, sys, types
sys.path.insert(0, sys.argv[1])
from obsia_ui import ntfy
config = types.SimpleNamespace(
    ntfy_url=os.environ.get("OBSIA_UI_NTFY_URL", ""),
    ntfy_jeton=os.environ.get("OBSIA_UI_NTFY_JETON", ""),
    ntfy_sujet=os.environ.get("OBSIA_UI_NTFY_SUJET", ""),
    ntfy_delai=os.environ.get("OBSIA_UI_NTFY_DELAI", ""),
)
ok = ntfy.notifier(config, sys.argv[3], "OBSIA-UI (tests)", "erreur", titre=sys.argv[2])
raise SystemExit(0 if ok else 2)
PY
    fi
    return 0
}

# ── Le passage ───────────────────────────────────────────────────────────────
tester() {
    local trace actuel distant bloc journal code resume
    trace=$(resoudre_trace) || exit 1
    if [ -z "$CLONE_TESTS" ]; then
        echo "OBSIA_UI_CLONE_TESTS est vide : sans clone séparé, les suites saliraient l'arbre du service." >&2
        echo "  Régler OBSIA_UI_CLONE_TESTS (ex. ~/.local/share/obsia-ui/essais), puis relancer." >&2
        exit 1
    fi

    # Un seul passage à la fois : les suites sont longues, un doublon ne ferait
    # que se disputer le processeur sans apporter d'information neuve.
    exec 9>"$VERROU"
    if ! flock -n 9; then
        consigner "passage sauté : un autre passage tourne déjà"
        exit 0
    fi

    # La demande déposée par l'interface (s'il y en a une) est servie par ce
    # passage : consommée, son verdict est tracé sous son identifiant à la sortie.
    consommer_demande
    trap clore_demande EXIT

    if [ ! -d "$CLONE_TESTS/.git" ]; then
        VERDICT="clone absent"
        consigner "échec : le clone $CLONE_TESTS n'existe pas — relancer « $0 installer-timer » pour le créer"
        notifier_echec "tests impossibles" "le clone de tests n'existe pas ($CLONE_TESTS)"
        exit 1
    fi

    if ! git -C "$CLONE_TESTS" fetch --quiet origin; then
        VERDICT="fetch refusé"
        consigner "échec : le fetch de origin a refusé"
        notifier_echec "tests impossibles" "le fetch de origin a refusé ($CLONE_TESTS)"
        exit 1
    fi
    actuel=$(git -C "$CLONE_TESTS" rev-parse HEAD)
    distant=$(git -C "$CLONE_TESTS" rev-parse origin/main)
    if [ "$actuel" = "$distant" ]; then
        VERDICT="déjà au sommet"
        exit 0  # rien de neuf : un passage muet, comme le déployeur
    fi

    # Avance le clone au sommet distant. ff-only d'abord (l'usage du déployeur) ;
    # si l'arbre a été sali, un reset --hard du clone jetable est sans danger.
    if ! git -C "$CLONE_TESTS" merge --ff-only --quiet origin/main; then
        git -C "$CLONE_TESTS" checkout --quiet main 2>/dev/null || true
        if ! git -C "$CLONE_TESTS" reset --hard --quiet origin/main; then
            VERDICT="avance impossible"
            consigner "échec : impossible d'avancer le clone à origin/main"
            notifier_echec "tests impossibles" "impossible d'avancer le clone à origin/main"
            exit 1
        fi
    fi

    bloc=$(extraire_les_suites "$CLONE_TESTS/.github/workflows/verifier.yml") || {
        VERDICT="suites illisibles"
        consigner "échec : la liste des suites est illisible dans .github/workflows/verifier.yml"
        notifier_echec "tests impossibles" "la liste des suites est illisible dans verifier.yml"
        exit 1
    }

    journal=$(mktemp)
    code=0
    (
        cd "$CLONE_TESTS"
        # Les suites s'appellent « python3 » (celui du PATH, comme la CI) et
        # « node » : ni venv, ni chemin deviné. python3 du système porte déjà
        # segno, et reste visible du bac (contrairement à un venv sous $HOME).
        printf '%s\n' "$bloc" | bash
    ) >"$journal" 2>&1 || code=$?

    # Le dernier mot du bilan : « Toutes les suites ont réussi (N) » ou la ligne
    # « ::error::N suites …, K en échec : … » — masqué avant la trace.
    resume=$(grep -E 'Toutes les suites ont réussi|::error::[0-9]+ suite' "$journal" | tail -1 | masquer_formes_de_secret)
    if [ "$code" -eq 0 ]; then
        VERDICT="réussi : $resume"
        consigner "testé ${actuel:0:9} → ${distant:0:9} : $resume"
    else
        VERDICT="échec : $resume"
        consigner "échec ${actuel:0:9} → ${distant:0:9} : $resume"
        notifier_echec "suites en échec" "$resume"
    fi
    rm -f "$journal"
    return "$code"
}

# ── L'installation du timer ──────────────────────────────────────────────────
installer_timer() {
    # Garde sops, arbitrage à deux filets (comme deployer.sh) : l'une attrape
    # l'installation où sops n'existe nulle part, l'autre celle où sops vit hors
    # du PATH que systemd --user accorde à l'unité (~/.local/bin n'y figure pas).
    if ! command -v sops >/dev/null 2>&1; then
        echo "sops est absent du PATH — l'alerte de secours ne saurait lire le jeton ntfy. L'installer, ou fixer le PATH, avant d'installer le timer." >&2
        exit 1
    fi
    case "$PATH" in
    *%*)
        echo "Le PATH contient « % », que systemd interpréterait dans Environment= : l'unité ne démarrerait pas sur ce PATH." >&2
        echo "  Régler un PATH sans ce caractère, puis relancer : $0 installer-timer" >&2
        exit 1
        ;;
    esac
    if [ -z "$CLONE_TESTS" ]; then
        echo "OBSIA_UI_CLONE_TESTS est vide : l'unité ne saurait pas où tourner les suites." >&2
        echo "  Régler OBSIA_UI_CLONE_TESTS (ex. ~/.local/share/obsia-ui/essais), puis relancer : $0 installer-timer" >&2
        exit 1
    fi
    if [ -z "$TRACE_TESTS" ]; then
        echo "OBSIA_UI_TRACE_TESTS est vide : l'unité ne saurait pas où consigner les verdicts." >&2
        echo "  Régler OBSIA_UI_TRACE_TESTS (ex. /srv/mon-coffre/_MAINTENANCE/tests-ia.md), puis relancer : $0 installer-timer" >&2
        exit 1
    fi
    # La condition même de la mesure : python3 (du système) avec segno. Vérifiée
    # dès l'installation, plutôt qu'une suite qui échouerait des heures plus tard.
    if ! python3 -c "import segno" >/dev/null 2>&1; then
        echo "python3 du PATH ne voit pas segno (seule dépendance)." >&2
        echo "  L'installer : python3 -m pip install --user -r requirements.txt" >&2
        exit 1
    fi

    # Le clone de tests, créé une seule fois : depuis le clone de service (local,
    # rapide), puis l'origine est repointée sur GitHub pour que « fetch origin »
    # des passages suive le même jeton gh que le déployeur.
    if [ ! -d "$CLONE_TESTS/.git" ]; then
        if [ ! -d "$DEPOT/.git" ]; then
            echo "Le clone de service $DEPOT est introuvable : impossible de cloner depuis lui." >&2
            echo "  Régler OBSIA_UI_DEPOT, puis relancer : $0 installer-timer" >&2
            exit 1
        fi
        mkdir -p "$(dirname "$CLONE_TESTS")"
        git clone --quiet "$DEPOT" "$CLONE_TESTS" || exit 1
        local origine
        origine=$(git -C "$DEPOT" remote get-url origin 2>/dev/null || true)
        if [ -n "$origine" ]; then
            git -C "$CLONE_TESTS" remote set-url origin "$origine"
        fi
        echo "Clone de tests créé : $CLONE_TESTS"
    fi

    # Le dossier des demandes, créé une fois pour toutes : l'interface y dépose
    # « Lancer les tests » (demande-de-tests), l'unité le lit.
    mkdir -p "$DONNEES_TESTS"

    mkdir -p "$CHEMIN_UNITES"
    # L'adresse ntfy suit l'installation : lue du fichier de réglages de
    # l'application (le même que l'interface), elle est portée par l'unité —
    # jamais écrite en dur, et son absence ne casse rien (pas de notification).
    IMPLICITES=""
    local env_interface
    env_interface="${XDG_CONFIG_HOME:-$HOME/.config}/obsia-ui/.env"
    if [ -f "$env_interface" ]; then
        local url_ntfy
        url_ntfy=$(sed -n 's/^[[:space:]]*\(export[[:space:]]\+\)\?OBSIA_UI_NTFY_URL=["'"'"']\{0,1\}\([^"'"'"'[:space:]]*\).*/\2/p' "$env_interface" | tail -1)
        if [ -n "$url_ntfy" ]; then
            IMPLICITES="$IMPLICITES
Environment=\"OBSIA_UI_NTFY_URL=$(valeur_pour_unite "$url_ntfy")\""
        fi
    fi
    IMPLICITES="$IMPLICITES
Environment=\"OBSIA_UI_CLONE_TESTS=$(valeur_pour_unite "$CLONE_TESTS")\"
Environment=\"OBSIA_UI_TRACE_TESTS=$(valeur_pour_unite "$TRACE_TESTS")\"
Environment=\"OBSIA_UI_DATA_TESTS=$(valeur_pour_unite "$DONNEES_TESTS")\"
Environment=\"OBSIA_UI_SECRETS_COMMUN=$(valeur_pour_unite "$SECRETS_COMMUN")\"
Environment=\"PATH=$(valeur_pour_unite "$PATH")\""
    cat >"$CHEMIN_UNITES/$NOM_TIMER.service" <<UNITE
# OBSIA-UI — les suites de tests relancées quand main avance (écrit par tester.sh).
[Unit]
Description=OBSIA-UI — tourner les suites de tests au sommet de main (deploiement/tester.sh)

[Service]
Type=oneshot
WorkingDirectory=$CLONE_TESTS
ExecStart=$DEPOT/deploiement/tester.sh$IMPLICITES
UNITE
    cat >"$CHEMIN_UNITES/$NOM_TIMER.timer" <<UNITE
# OBSIA-UI — les suites se relancent seules, après chaque déploiement. Le
# déclenchement se mesure à la fin du passage précédent (OnUnitInactiveSec) :
# les suites sont longues, on ne veut pas deux passages dos à dos. Chaque
# passage sans nouveau sommet ne fait qu'un fetch, muet.
[Unit]
Description=OBSIA-UI — vérifier les suites après chaque sommet de main

[Timer]
OnBootSec=10min
OnUnitInactiveSec=30min
RandomizedDelaySec=120
Persistent=true

[Install]
WantedBy=timers.target
UNITE
    systemctl --user daemon-reload
    systemctl --user enable --now "$NOM_TIMER.timer"
    echo "Timer installé : systemctl --user list-timers $NOM_TIMER.timer"
    echo "Arrêter les tests automatiques : systemctl --user disable --now $NOM_TIMER.timer"
    echo "Un passage immédiat (sans attendre le timer) : $DEPOT/deploiement/tester.sh passer"
}

case "$commande" in
installer-timer)
    installer_timer
    exit 0
    ;;
passer)
    tester
    exit 0
    ;;
*)
    echo "Usage : $0 {installer-timer|passer}" >&2
    echo "  installer-timer  pose obsia-ui-tests.{service,timer} (une fois)." >&2
    echo "  passer           un passage : fetch, détecte du neuf, tourne les suites." >&2
    exit 2
    ;;
esac
