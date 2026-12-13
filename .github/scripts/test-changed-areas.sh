#!/usr/bin/env bash
# Autotestul alegerii joburilor: construiește un depozit git de unică folosință într-un director
# temporar, face câte o schimbare pentru fiecare caz și verifică ce joburi pornește
# changed-areas.sh. La sfârșit citește tabelul de reguli din .github/README.md și verifică,
# pentru fiecare cale din el, că scriptul pornește exact joburile pe care le spune tabelul.
#
#     bash .github/scripts/test-changed-areas.sh
set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
script="$here/changed-areas.sh"
readme="$here/../README.md"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Configurarea globală a omului (hook-uri, semnare, redenumiri) nu intră în test.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME="Ana Pop" GIT_AUTHOR_EMAIL="ana.pop@example.com"
export GIT_COMMITTER_NAME="Ana Pop" GIT_COMMITTER_EMAIL="ana.pop@example.com"
unset CHANGED_AREAS_TEST_PATTERN

AREAS="contracts-map backend simulator web design sensors"
# Ce scrie scriptul, în ordine: joburile, apoi autotestele scripturilor.
KEYS="$AREAS scripts"

repo="$work/repo"
git init -q -b main "$repo"
cd "$repo" || exit 1
# Fișiere de pornire, pentru mutări și ștergeri. Conținutul are mai multe rânduri, ca git să
# recunoască mutarea drept redenumire când --no-renames lipsește.
mkdir -p backend/festflow web/src docs
printf 'import os\n\ndef main():\n    print("festflow")\n    return os.getcwd()\n' > backend/festflow/app.py
printf 'export const a = 1;\n' > web/src/old.ts
printf '# FestFlow\n' > README.md
git add -A
git commit -q -m "Initial commit"
git tag base

passed=0
failed=0

# Transformă ieșirea scriptului în lista cheilor cu `true`, în ordinea din KEYS, sau „nimic”.
# Pică (întoarce 1) dacă o cheie lipsește, apare de două ori sau nu are true/false.
true_keys() { # ieșire
  local key list="" n
  for key in $KEYS; do
    n="$(printf '%s\n' "$1" | grep -cE "^$key=(true|false)$")"
    [ "$n" -eq 1 ] || return 1
    if printf '%s\n' "$1" | grep -qx "$key=true"; then
      list="$list $key"
    fi
  done
  list="${list# }"
  echo "${list:-nimic}"
}

# Forma canonică a așteptării: „tot” înseamnă toate joburile și autotestele.
normalize() { # așteptare
  local key list=""
  if [ "$1" = tot ]; then
    echo "$KEYS"
    return
  fi
  for key in $KEYS; do
    case " $1 " in *" $key "*) list="$list $key" ;; esac
  done
  list="${list# }"
  echo "${list:-nimic}"
}

report() { # nume bun detalii
  if [ "$2" = yes ]; then
    passed=$((passed + 1))
    printf 'ok    %s\n' "$1"
  else
    failed=$((failed + 1))
    printf 'GREȘIT %s: %s\n' "$1" "$3"
  fi
}

# Rulează scriptul cu argumentele date și compară joburile pornite cu așteptarea.
run_case() { # nume așteptare argumente...
  local name="$1" want got out err code
  want="$(normalize "$2")"
  shift 2
  out="$(bash "$script" "$@" 2> "$work/stderr")"
  code=$?
  err="$(cat "$work/stderr")"
  if [ "$code" -ne 0 ]; then
    report "$name" no "ieșire $code"$'\n'"$err"
  elif ! got="$(true_keys "$out")"; then
    report "$name" no "ieșire fără toate cheile"$'\n'"$out"
  elif [ "$got" != "$want" ]; then
    report "$name" no "așteptat [$want], primit [$got]"$'\n'"$err"
  else
    report "$name" yes
  fi
}

# O schimbare peste `base` care creează (sau modifică) fișierele date.
files_case() { # nume așteptare fișier...
  local name="$1" want="$2" file
  shift 2
  git checkout -q --detach base
  for file in "$@"; do
    mkdir -p "$(dirname "$file")"
    printf 'schimbat: %s\n' "$name" >> "$file"
  done
  git add -A
  git commit -q -m "$name"
  run_case "$name" "$want" base...HEAD
}

echo "== Fără joburi"
files_case "doar documentație" nimic docs/plan.md README.md CLAUDE.md
files_case "ios/ fără programul festivalului" nimic ios/FestFlow/App.swift ios/project.yml
files_case "infra/" nimic infra/compose.yaml
run_case "diferență goală" nimic base...base

echo "== Câte un fișier în fiecare director"
files_case "contracts/" "contracts-map backend simulator web" contracts/openapi.yaml
files_case "map/" "contracts-map backend simulator web" map/demo-map.geojson
files_case "backend/" backend backend/festflow/api.py
files_case "simulator/" simulator simulator/src/festflow_sim/engine.py
files_case "web/" web web/src/app/page.tsx
files_case "design/" "simulator web design" design/tokens.json
files_case "sensors/" sensors sensors/bridge.py

echo "== Reguli între directoare"
files_case "seara de aur a simulatorului" "backend simulator" simulator/tests/golden/evening.json
files_case "programul din aplicația iOS" backend ios/FestFlow/Resources/beach-please-2025.json
files_case "seed.py din backend" "backend simulator" backend/festflow/seed.py
files_case "seed_data/ din backend" "contracts-map backend simulator" backend/festflow/seed_data/demo-map.geojson
files_case "mcp_tools.json din backend" "contracts-map backend" backend/festflow/mcp_tools.json
files_case "codul hărții din simulator" "contracts-map simulator" simulator/src/festflow_sim/demo_map/zones.py
files_case "cli.py din simulator" "contracts-map simulator" simulator/src/festflow_sim/cli.py
files_case "cli_paths.py din simulator" "contracts-map simulator" simulator/src/festflow_sim/cli_paths.py
files_case "__init__.py din simulator" "contracts-map simulator" simulator/src/festflow_sim/__init__.py
files_case "pyproject.toml din simulator" "contracts-map simulator" simulator/pyproject.toml
files_case "uv.lock din simulator" "contracts-map simulator" simulator/uv.lock
files_case "seed.py.bak: doar backend" backend backend/festflow/seed.py.bak
files_case "mcp_tools.json.orig: doar backend" backend backend/festflow/mcp_tools.json.orig
files_case "cli.pyc: doar simulator" simulator simulator/src/festflow_sim/cli.pyc
files_case "programul iOS cu alt sufix" nimic ios/FestFlow/Resources/beach-please-2025.json.orig

echo "== Mutări și ștergeri"
git checkout -q --detach base
mkdir -p docs/vechi
git mv backend/festflow/app.py docs/vechi/app.py
git commit -q -m "Move out of backend"
run_case "mutare din backend/ în docs/" backend base...HEAD
git checkout -q --detach base
git rm -q web/src/old.ts
git commit -q -m "Delete from web"
run_case "ștergere din web/" web base...HEAD

echo "== Nume neobișnuite"
files_case "diacritice și spații" backend "backend/fișier cu spații și ț.py"
files_case "ghilimele" web 'web/src/a"b.ts'
files_case "rând nou în nume" sensors $'sensors/linie\nnouă.py'
files_case "rând nou urmat de backend/" nimic $'docs/a\nbackend/b.md'
files_case "ghilimele și diacritice în .github/" tot '.github/ș"x.md'

echo "== .github/"
files_case ".github/ singur" tot .github/workflows/ci.yml
files_case ".github/ cu documentație" tot .github/README.md docs/plan.md

echo "== Prefixe asemănătoare"
files_case "backend-old/, webhooks/, designer.txt" nimic backend-old/x webhooks/x designer.txt
files_case "contracts-old/, mapping/, sensors.md, simulator-v2/" nimic contracts-old/x mapping/x sensors.md simulator-v2/x
files_case ".github-old/ și docs/.github/" nimic .github-old/x docs/.github/x
files_case "directoare cu același nume, mai adânc" nimic docs/backend/a.md docs/web/a.md docs/design/a.md \
  docs/sensors/a.md docs/contracts/a.md docs/map/a.md docs/simulator/a.md docs/simulator/tests/golden/a.json

echo "== Argumente și erori"
run_case "--all" tot --all
run_case "revizie necunoscută: tot" tot nu-exista...HEAD
if grep -F "::warning::" "$work/stderr" >/dev/null; then
  report "revizie necunoscută: avertisment" yes
else
  report "revizie necunoscută: avertisment" no "lipsește ::warning:: din"$'\n'"$(cat "$work/stderr")"
fi
usage_case() { # nume argumente...
  local name="$1" code
  shift
  bash "$script" "$@" > /dev/null 2>&1
  code=$?
  if [ "$code" -eq 2 ]; then report "$name" yes; else report "$name" no "ieșire $code, nu 2"; fi
}
usage_case "fără argumente: ieșire 2"
usage_case "două argumente: ieșire 2" base HEAD

echo "== Tipar stricat: jobul rulează"
CHANGED_AREAS_TEST_PATTERN='web=(' files_case "tipar stricat la web, doar documentație" web docs/plan.md
CHANGED_AREAS_TEST_PATTERN='sensors=[' run_case "tipar stricat la sensors, diferență goală" sensors base...base
CHANGED_AREAS_TEST_PATTERN='backend=(' files_case "tipar stricat la backend, cu web/" "backend web" web/src/x.ts
if CHANGED_AREAS_TEST_PATTERN='web=(' bash "$script" base...HEAD 2>&1 >/dev/null | grep -F "::warning::tiparul jobului web" >/dev/null; then
  report "tipar stricat: avertisment" yes
else
  report "tipar stricat: avertisment" no "lipsește avertismentul"
fi

echo "== Tabelul din .github/README.md și scriptul spun același lucru"
# Rândurile tabelului „Ce joburi rulează pentru o schimbare”: job, apoi căile dintre backtick-uri.
rules="$(awk -F'|' '
  /^### Ce joburi rulează pentru o schimbare/ { section = 1; next }
  section && /^### / { exit }
  section && /^\|/ { job = $2; gsub(/[ `]/, "", job); print job "\t" $3 }
' "$readme")"
# Desface `prefix/{a,b}` în `prefix/a` și `prefix/b`.
expand() { # cale
  local pre mid post item
  if [[ $1 =~ ^([^{]*)\{([^}]*)\}(.*)$ ]]; then
    pre="${BASH_REMATCH[1]}" mid="${BASH_REMATCH[2]}" post="${BASH_REMATCH[3]}"
    printf '%s\n' "$mid" | tr ',' '\n' | while IFS= read -r item; do echo "$pre$item$post"; done
  else
    echo "$1"
  fi
}
# shellcheck disable=SC2016  # backtick-urile sunt caractere căutate, nu comenzi
paths_of() { # job
  printf '%s\n' "$rules" | awk -F'\t' -v job="$1" '$1 == job { print $2 }' |
    grep -oE '`[^`]+`' | tr -d '`' | while IFS= read -r path; do expand "$path"; done
}
covers() { # cale fișier
  case "$1" in
    */) [[ $2 == "$1"* ]] ;;
    *) [ "$2" = "$1" ] ;;
  esac
}
for area in $AREAS toate; do
  if [ -z "$(paths_of "$area")" ]; then
    report "README: rândul pentru $area" no "lipsește din tabel sau nu are căi"
  fi
done
all_paths="$(for area in $AREAS toate; do paths_of "$area"; done | sort -u)"
while IFS= read -r path; do
  [ -n "$path" ] || continue
  case "$path" in */) sample="${path}proba-readme.txt" ;; *) sample="$path" ;; esac
  want=""
  for area in $AREAS; do
    while IFS= read -r rule; do
      if covers "$rule" "$sample"; then want="$want $area"; break; fi
    done <<< "$(paths_of "$area")"
  done
  while IFS= read -r rule; do
    covers "$rule" "$sample" && want=tot
  done <<< "$(paths_of toate)"
  files_case "README: $sample" "${want:-nimic}" "$sample"
done <<< "$all_paths"

echo
echo "$passed trecute, $failed greșite"
[ "$failed" -eq 0 ]
