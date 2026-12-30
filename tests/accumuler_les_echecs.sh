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

#: Combien de suites à la fois. 1 (défaut) : l'une après l'autre, comme avant
#: le 2026-12-22. Au-delà, `lancer` les met en fond — la CI en tourne 4, les
#: cœurs du runner d'un dépôt public — et `bilan` les attend toutes.
PARALLELE="${PARALLELE:-1}"

# Le dossier des journaux et des échecs du mode parallèle, créé à la première
# suite mise en fond : une suite en fond ne peut pas toucher à `ECHECS`, qui
# vit dans le shell parent.
_DOSSIER_PARALLELE=""

# L'étiquette d'une suite est son script, sans son chemin :
# `lancer python3 tests/test_voix.py` -> `test_voix.py`. Rien à recopier, donc
# rien à désynchroniser. Le script est le dernier mot qui porte un chemin : les
# options qui le suivent n'en portent pas (`… mesurer_couverture.py
# --parallele 4` s'appelait « 4 », CI de la #355) ; à défaut, le dernier mot.
_libelle() {
  local mot choisi="${*: -1}"
  for mot in "$@"; do
    case "$mot" in
      */*) choisi="$mot" ;;
    esac
  done
  printf '%s' "${choisi##*/}"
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

# _executer <étiquette> <commande...> : la suite sous son XDG jetable et son
# délai ; dit OK ou pourquoi elle a échoué, et rend 1 si elle a échoué.
_executer() {
  local etiquette="$1"
  shift
  local xdg garde code
  garde="${XDG_RUNTIME_DIR-}"
  xdg="$(_xdg_jetable)"
  if [ -n "$xdg" ]; then
    chmod 700 "$xdg"
    export XDG_RUNTIME_DIR="$xdg"
  else
    unset XDG_RUNTIME_DIR
  fi
  timeout "$DELAI_SUITE" "$@" && code=0 || code=$?
  if [ "$code" -eq 0 ]; then
    echo "OK   $etiquette"
  elif [ "$code" -eq 124 ]; then
    echo "::error::$etiquette a dépassé le délai de ${DELAI_SUITE}s"
  else
    echo "::error::$etiquette a échoué (code $code)"
  fi
  if [ -n "$xdg" ]; then
    rm -rf "$xdg"
  fi
  if [ -n "${garde-}" ]; then
    export XDG_RUNTIME_DIR="$garde"
  else
    unset XDG_RUNTIME_DIR
  fi
  [ "$code" -eq 0 ]
}

# _en_fond <étiquette> <commande...> : la suite part en fond dès qu'une place
# se libère. Sa sortie va dans son journal, imprimée d'un bloc sous verrou
# quand elle finit : deux suites ne mêlent jamais leurs lignes.
_en_fond() {
  local etiquette="$1"
  shift
  if [ -z "$_DOSSIER_PARALLELE" ]; then
    _DOSSIER_PARALLELE="$(mktemp -d)"
  fi
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLELE" ]; do
    wait -n || true
  done
  local rang="$LANCEES"
  (
    journal="$_DOSSIER_PARALLELE/$rang.log"
    if _executer "$etiquette" "$@" >"$journal" 2>&1; then
      echouee=""
    else
      echouee=1
    fi
    {
      flock 9
      # L'échec d'abord : une sortie illisible ne doit pas l'effacer.
      if [ -n "$echouee" ]; then
        printf '%s %s\n' "$rang" "$etiquette" >>"$_DOSSIER_PARALLELE/echecs"
      fi
      echo "::group::$etiquette"
      cat "$journal" || echo "::error::$etiquette : journal illisible"
      echo "::endgroup::"
    } 9>"$_DOSSIER_PARALLELE/verrou"
  ) &
}

# lancer <commande...> : exécute la suite, retient son échec, continue.
lancer() {
  local etiquette
  etiquette="$(_libelle "$@")"
  LANCEES=$((LANCEES + 1))
  if [ "$PARALLELE" -gt 1 ]; then
    _en_fond "$etiquette" "$@"
    return 0
  fi
  echo "::group::$etiquette"
  if ! _executer "$etiquette" "$@"; then
    ECHECS+=("$etiquette")
  fi
  echo "::endgroup::"
}

# bilan : nomme les suites en échec, et fait échouer l'étape s'il y en a.
# Dernière commande du bloc — c'est elle, et elle seule, qui décide du sort du
# job.
bilan() {
  # En parallèle, juger avant que la plus lente ait fini rendrait un vert
  # faux : on les attend toutes, puis on relit leurs échecs dans l'ordre où
  # elles ont été lancées.
  if [ -n "$_DOSSIER_PARALLELE" ]; then
    wait || true
    if [ -f "$_DOSSIER_PARALLELE/echecs" ]; then
      mapfile -t ECHECS < <(sort -n "$_DOSSIER_PARALLELE/echecs" | cut -d' ' -f2-)
    fi
    rm -rf "$_DOSSIER_PARALLELE"
    _DOSSIER_PARALLELE=""
  fi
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
