#!/usr/bin/env bash
# Spune ce joburi din ci.yml trebuie să ruleze pentru o schimbare: câte o linie `job=true|false`,
# în forma pe care o citește $GITHUB_OUTPUT, plus `scripts=true|false` pentru autotestele din
# jobul `changes`. Pe stderr arată fișierele și alegerea.
#
#     .github/scripts/changed-areas.sh <bază>...<vârf>   # un PR: ce s-a schimbat pe ramură
#     .github/scripts/changed-areas.sh <înainte>..<după> # un push
#     .github/scripts/changed-areas.sh --all             # totul (push cu `before` necunoscut)
#
# Un job rulează când se schimbă un fișier pe care verificările lui îl citesc; regulile sunt
# mai jos și în .github/README.md. Orice schimbare în .github/ rulează tot, inclusiv autotestele
# scripturilor (`scripts=true`). Dacă diferența nu se poate calcula, rulează tot: mai bine un
# minut în plus decât un job sărit. Autotestul: .github/scripts/test-changed-areas.sh.
set -uo pipefail
# Numele se compară ca octeți: un nume care nu e UTF-8 valid se potrivește la fel pe macOS și Linux.
export LC_ALL=C

AREAS="contracts-map backend simulator web design sensors"

# Un director se scrie `dir(/|$)`: o intrare cu exact acel nume (legătură simbolică, submodul,
# fișier pus în locul directorului) pornește jobul ca un fișier din el.
pattern_for() {
  # Doar pentru autotest: CHANGED_AREAS_TEST_PATTERN='<job>=<tipar>' înlocuiește tiparul unui
  # job, ca să se poată verifica ce se întâmplă cu un tipar stricat. ci.yml nu o setează.
  if [ -n "${CHANGED_AREAS_TEST_PATTERN:-}" ] && [ "${CHANGED_AREAS_TEST_PATTERN%%=*}" = "$1" ]; then
    echo "${CHANGED_AREAS_TEST_PATTERN#*=}"
    return
  fi
  case "$1" in
    # contracts/scripts/check.sh citește doar contracts/; map/copiaza-in-backend.sh compară
    # map/demo-map.geojson cu backend/festflow/seed_data/; `festflow-sim map check` citește map/
    # și codul hărții din simulator.
    contracts-map) echo '^(contracts(/|$)|map(/|$)|backend/festflow/seed_data(/|$)|backend/festflow/mcp_tools\.json$|simulator/src/festflow_sim/(demo_map(/|$)|cli\.py$|cli_paths\.py$|__init__\.py$)|simulator/(pyproject\.toml|uv\.lock)$)' ;;
    # Testele backend-ului citesc contracts/, map/, programul din aplicația iOS (test_content.py)
    # și seara de aur a simulatorului (test_golden_evening.py).
    backend) echo '^(backend(/|$)|contracts(/|$)|map(/|$)|simulator/tests/golden(/|$)|ios/FestFlow/Resources/beach-please-2025\.json$)' ;;
    # Testele simulatorului citesc map/, design/generated/, contracts/schemas/ și seed-ul backend-ului.
    simulator) echo '^(simulator(/|$)|map(/|$)|design(/|$)|contracts(/|$)|backend/festflow/seed\.py$|backend/festflow/seed_data(/|$))' ;;
    # Panoul importă harta, jetoanele de design și tipurile generate din contract.
    web) echo '^(web(/|$)|contracts(/|$)|design(/|$)|map(/|$))' ;;
    # design/build.mjs --check compară doar design/generated/ cu design/tokens.json.
    design) echo '^design(/|$)' ;;
    sensors) echo '^sensors(/|$)' ;;
  esac
}

# Lista fișierelor schimbate, câte unul pe înregistrare, separate prin NUL (git diff -z): un nume
# cu ghilimele, diacritice sau un rând nou ajunge întreg, necitat.
list="$(mktemp)" || exit 2
trap 'rm -f "$list"' EXIT

# 0: un fișier din listă se potrivește tiparului; 1: niciunul; 2: tiparul e stricat. Tiparul
# se încearcă întâi pe un text gol, ca un tipar stricat să dea 2 și când lista e goală. În
# [[ =~ ]], `^` și `$` sunt doar începutul și sfârșitul numelui, chiar dacă numele are un rând nou.
matches() { # tipar
  local file rc
  [[ "" =~ $1 ]]
  [ $? -eq 2 ] && return 2
  while IFS= read -r -d '' file; do
    [[ $file =~ $1 ]]
    rc=$?
    [ "$rc" -eq 1 ] || return "$rc"
  done < "$list"
  return 1
}

all=false
if [ "${1:-}" = "--all" ]; then
  all=true
  echo "rulează tot: --all" >&2
elif [ $# -ne 1 ]; then
  echo "folosire: $0 <bază>...<vârf> | <înainte>..<după> | --all" >&2
  exit 2
# O diferență care începe cu `-` ar ajunge la git diff ca opțiune (`--output=<fișier>`): nu se
# rulează, ci rulează tot.
elif [ "${1#-}" != "$1" ]; then
  all=true
  echo "::warning::diferența $1 începe cu -, deci nu se dă lui git diff; rulează tot" >&2
# --no-renames: o redenumire apare cu ambele căi, altfel calea veche, pe care o citește poate
# un test, nu ar ajunge la reguli. -z: nume separate prin NUL, fără ghilimele și escape-uri.
elif ! git diff --no-renames --name-only -z "$1" -- > "$list"; then
  all=true
  echo "::warning::diferența $1 nu se poate calcula; rulează tot" >&2
fi

if [ "$all" = false ]; then
  echo "fișiere schimbate ($1):" >&2
  while IFS= read -r -d '' file; do
    printf '  %s\n' "$file" >&2
  done < "$list"
  matches '^\.github(/|$)'
  case $? in
    0) all=true; echo "rulează tot: s-a schimbat .github/" >&2 ;;
    1) ;;
    *) all=true; echo "::warning::tiparul pentru .github/ nu se poate aplica; rulează tot" >&2 ;;
  esac
fi

for area in $AREAS; do
  run=false
  if [ "$all" = true ]; then
    run=true
  else
    matches "$(pattern_for "$area")"
    # 0: un fișier se potrivește; 1: niciunul; 2 sau mai mult: tiparul e stricat, deci rulează.
    case $? in
      0) run=true ;;
      1) ;;
      *) run=true; echo "::warning::tiparul jobului $area nu se poate aplica; jobul rulează" >&2 ;;
    esac
  fi
  echo "$area=$run"
  echo "  $area: $run" >&2
done
# Autotestele scripturilor din .github/ (pașii de la sfârșitul jobului `changes`).
echo "scripts=$all"
echo "  scripts: $all" >&2
