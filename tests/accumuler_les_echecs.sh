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
  echo "::group::$etiquette"
  if "$@"; then
    echo "OK   $etiquette"
  else
    local code=$?
    ECHECS+=("$etiquette")
    echo "::error::$etiquette a échoué (code $code)"
  fi
  echo "::endgroup::"
}

# bilan : nomme les suites en échec, et fait échouer l'étape s'il y en a.
# Dernière commande du bloc — c'est elle, et elle seule, qui décide du sort du
# job.
bilan() {
  if [ "${#ECHECS[@]}" -eq 0 ]; then
    echo "Toutes les suites ont réussi."
    return 0
  fi
  local combien=${#ECHECS[@]}
  echo "::error::$combien suite(s) en échec : ${ECHECS[*]}"
  # Le résumé d'étape se lit sans dérouler les journaux ; hors GitHub, la
  # variable est absente et il n'y a rien à écrire.
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    {
      echo "### Suites en échec ($combien)"
      printf -- '- `%s`\n' "${ECHECS[@]}"
    } >> "$GITHUB_STEP_SUMMARY"
  fi
  return 1
}
