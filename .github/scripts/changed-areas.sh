#!/usr/bin/env bash
# Spune ce joburi din ci.yml trebuie să ruleze pentru o schimbare: câte o linie `job=true|false`,
# în forma pe care o citește $GITHUB_OUTPUT. Pe stderr arată fișierele și alegerea.
#
#     .github/scripts/changed-areas.sh <bază>...<vârf>   # un PR: ce s-a schimbat pe ramură
#     .github/scripts/changed-areas.sh <înainte>..<după> # un push
#     .github/scripts/changed-areas.sh --all             # totul (push cu `before` necunoscut)
#
# Un job rulează când se schimbă un fișier pe care verificările lui îl citesc; regulile sunt
# mai jos și în .github/README.md. Orice schimbare în .github/ rulează tot. Dacă diferența nu
# se poate calcula, rulează tot: mai bine un minut în plus decât un job sărit.
set -uo pipefail

AREAS="contracts-map backend simulator web design sensors"

pattern_for() {
  case "$1" in
    # contracts/scripts/check.sh citește doar contracts/; map/copiaza-in-backend.sh compară
    # map/demo-map.geojson cu backend/festflow/seed_data/; `festflow-sim map check` citește map/
    # și codul hărții din simulator.
    contracts-map) echo '^(contracts/|map/|backend/festflow/seed_data/|backend/festflow/mcp_tools\.json$|simulator/src/festflow_sim/(demo_map/|cli\.py$|cli_paths\.py$|__init__\.py$)|simulator/(pyproject\.toml|uv\.lock)$)' ;;
    # Testele backend-ului citesc contracts/, map/, programul din aplicația iOS (test_content.py)
    # și seara de aur a simulatorului (test_golden_evening.py).
    backend) echo '^(backend/|contracts/|map/|simulator/tests/golden/|ios/FestFlow/Resources/beach-please-2025\.json$)' ;;
    # Testele simulatorului citesc map/, design/generated/, contracts/schemas/ și seed-ul backend-ului.
    simulator) echo '^(simulator/|map/|design/|contracts/|backend/festflow/seed\.py$|backend/festflow/seed_data/)' ;;
    # Panoul importă harta, jetoanele de design și tipurile generate din contract.
    web) echo '^(web/|contracts/|design/|map/)' ;;
    # design/build.mjs --check compară doar design/generated/ cu design/tokens.json.
    design) echo '^design/' ;;
    sensors) echo '^sensors/' ;;
  esac
}

all=false
files=""
if [ "${1:-}" = "--all" ]; then
  all=true
  echo "rulează tot: --all" >&2
elif [ $# -ne 1 ]; then
  echo "folosire: $0 <bază>...<vârf> | <înainte>..<după> | --all" >&2
  exit 2
# --no-renames: o redenumire apare cu ambele căi, altfel calea veche, pe care o citește poate
# un test, nu ar ajunge la reguli. core.quotePath=false: numele cu diacritice rămân necitate.
elif ! files="$(git -c core.quotePath=false diff --no-renames --name-only "$1" --)"; then
  all=true
  echo "::warning::diferența $1 nu se poate calcula; rulează tot" >&2
fi

if [ "$all" = false ]; then
  echo "fișiere schimbate ($1):" >&2
  printf '%s\n' "$files" | sed 's/^/  /' >&2
  if printf '%s\n' "$files" | grep -E '^\.github/' >/dev/null; then
    all=true
    echo "rulează tot: s-a schimbat .github/" >&2
  fi
fi

for area in $AREAS; do
  run=false
  if [ "$all" = true ]; then
    run=true
  else
    printf '%s\n' "$files" | grep -E "$(pattern_for "$area")" >/dev/null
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
