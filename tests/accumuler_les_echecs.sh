# shellcheck shell=bash
# Accumuler les échecs des suites, plutôt que de s'arrêter à la première.
#
# Sourcé par le bloc `run:` des suites dans .github/workflows/verifier.yml, et
# éprouvé par tests/test_ci_accumule_les_echecs.py — sourcé là pour de vrai, avec
# de fausses suites dont une échoue.
#
# Pourquoi ce fichier existe : un mécanisme qui avale un échec serait exactement
# le défaut qu'il corrige (le bloc s'arrêtait à la 23e suite, et les suivantes
# n'ont jamais tourné en CI). Il se rejoue donc dans une suite, il ne se relit
# pas seulement.
#
# Le shell de GitHub exécute le bloc avec `bash -e` : un `if "$@"` ne déclenche
# pas l'arrêt, c'est ce qui permet d'enchaîner les suites.

#: Les étiquettes des suites qui ont échoué, dans l'ordre d'exécution.
ECHECS=()

#: Combien de suites ont été lancées — le bilan le dit, sinon « 0 en échec »
#: ne distingue pas « tout va bien » de « rien n'a tourné ».
LANCEES=0

#: Plafond d'une suite, en secondes. `mesurer_couverture.py` relance les autres
#: suites : une douzaine de minutes au départ, 1243 s mesurées sur `main`
#: (b1d8738, 2026-11-27) — 20 min ne suffisaient plus. 30 min le laissent
#: respirer, et une suite qui pend ne consomme plus les six heures du job
#: (relecture #132) : le job garde son propre plafond, 90 min. 45 min depuis
#: le 2026-12-19 : 1605 s sur `main` (2993aac), 1661 s sur la #344, puis un
#: dépassement des 30 min sur la même #344.
DELAI_SUITE="${DELAI_SUITE:-2700}"

# L'étiquette d'une suite est le dernier mot de sa commande, sans son chemin :
# `lancer python3 tests/test_voix.py` -> `test_voix.py`. Rien à recopier, donc
# rien à désynchroniser.
_libelle() {
  local dernier="${*: -1}"
  printf '%s' "${dernier##*/}"
}

# Sockets mortes (2026-11-16) : le XDG jetable d'une suite. Une suite qui
# construit un serveur y démarre un relais, dont la socket vit sous
# `$XDG_RUNTIME_DIR` ; tuée par `timeout` (SIGTERM), son `atexit` ne court
# jamais et la socket reste dans le tmpfs **réel** de l'utilisateur. Chaque
# suite reçoit donc un dossier temporaire à elle, en 0700, jamais sous le
# coffre (`TMPDIR` peut y vivre, revue #205 — `/tmp` alors), retiré après la
# suite — y compris tuée : c'est `lancer` qui tient le balai, il survit au
# `timeout` qui a tué son enfant. Sans dossier possible : pas de XDG du tout
# (fail-closed) plutôt que celui de l'utilisateur.
_xdg_jetable() {
  local xdg base
  if ! xdg="$(mktemp -d 2>/dev/null)"; then
    printf '%s\n' ""
    return 0
  fi
  if [ -n "${OBSIA_VAULT_PATH:-}" ] && [ -d "${OBSIA_VAULT_PATH}" ]; then
    local reel coffre
    reel="$(cd "$xdg" 2>/dev/null && pwd -P)" || reel=""
    coffre="$(cd "${OBSIA_VAULT_PATH}" 2>/dev/null && pwd -P)" || coffre=""
    if [ -n "$reel" ] && [ -n "$coffre" ] \
       && { [ "$reel" = "$coffre" ] || [ "${reel#"$coffre"/}" != "$reel" ]; }; then
      rm -rf "$xdg"
      if ! xdg="$(mktemp -d -p /tmp 2>/dev/null)"; then
        printf '%s\n' ""
        return 0
      fi
    fi
  fi
  printf '%s\n' "$xdg"
}

# lancer <commande...> : exécute la suite, retient son échec, continue.
lancer() {
  local etiquette xdg garde
  etiquette="$(_libelle "$@")"
  LANCEES=$((LANCEES + 1))
  echo "::group::$etiquette"
  garde="${XDG_RUNTIME_DIR-}"
  xdg="$(_xdg_jetable)"
  if [ -n "$xdg" ]; then
    chmod 700 "$xdg"
    export XDG_RUNTIME_DIR="$xdg"
  else
    unset XDG_RUNTIME_DIR
  fi
  if timeout "$DELAI_SUITE" "$@"; then
    echo "OK   $etiquette"
  else
    local code=$?
    ECHECS+=("$etiquette")
    if [ "$code" -eq 124 ]; then
      echo "::error::$etiquette a dépassé le délai de ${DELAI_SUITE}s"
    else
      echo "::error::$etiquette a échoué (code $code)"
    fi
  fi
  if [ -n "$xdg" ]; then
    rm -rf "$xdg"
  fi
  if [ -n "${garde-}" ]; then
    export XDG_RUNTIME_DIR="$garde"
  else
    unset XDG_RUNTIME_DIR
  fi
  echo "::endgroup::"
}

# bilan : nomme les suites en échec, et fait échouer l'étape s'il y en a.
# Dernière commande du bloc — c'est elle, et elle seule, qui décide du sort du
# job.
bilan() {
  if [ "${#ECHECS[@]}" -eq 0 ]; then
    echo "Toutes les suites ont réussi ($LANCEES lancée(s))."
    return 0
  fi
  local combien=${#ECHECS[@]}
  echo "::error::$LANCEES suite(s) lancée(s), $combien en échec : ${ECHECS[*]}"
  # Le résumé d'étape se lit sans dérouler les journaux ; hors GitHub, la
  # variable est absente et il n'y a rien à écrire.
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    {
      echo "### Suites en échec ($combien sur $LANCEES)"
      printf -- '- `%s`\n' "${ECHECS[@]}"
    } >> "$GITHUB_STEP_SUMMARY"
  fi
  return 1
}
