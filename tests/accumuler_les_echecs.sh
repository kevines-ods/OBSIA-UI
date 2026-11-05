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
#: suites et met une douzaine de minutes : 20 min le laissent respirer, et une
#: suite qui pend ne consomme plus les six heures du job (relecture #132).
DELAI_SUITE="${DELAI_SUITE:-1200}"

# L'étiquette d'une suite est le dernier mot de sa commande, sans son chemin :
# `lancer python3 tests/test_voix.py` -> `test_voix.py`. Rien à recopier, donc
# rien à désynchroniser.
_libelle() {
  local dernier="${*: -1}"
  printf '%s' "${dernier##*/}"
}

# lancer <commande...> : exécute la suite, retient son échec, continue.
lancer() {
  local etiquette
  etiquette="$(_libelle "$@")"
  LANCEES=$((LANCEES + 1))
  echo "::group::$etiquette"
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
