#!/usr/bin/env bash
# Proba cap-coadă: backend nou, pe o bază goală, plus simulatorul care publică „Seară mică”;
# cifrele API-ului pentru seara 2025-07-12 se compară cu simulator/tests/golden/seara-mica-expected.json.
#
#   bash .github/scripts/e2e-smoke.sh <port-backend> <port-simulator>
#
# Descrierea, variabilele de mediu și ce nu atinge niciodată: .github/README.md, „Proba cap-coadă”.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/../.." && pwd)
SCRIPTS="$REPO/.github/scripts"
POSTGRES_IMAGE="imresamu/postgis:17-3.6.1-alpine3.22" # aceeași ca backend/tests/conftest.py
RESERVED_PORTS="3000 8000 8765 5432 6379"
EXPECTED="${SMOKE_EXPECTED:-$REPO/simulator/tests/golden/seara-mica-expected.json}"
SIM_TIMEOUT="${SMOKE_SIM_TIMEOUT:-150}"
SPEED=3600 # cea mai mare viteză pe care o primește `festflow-sim run --speed`

say() { printf '[smoke %3ds] %s\n' "$SECONDS" "$*"; }
fail() {
  printf '[smoke %3ds] EROARE: %s\n' "$SECONDS" "$*" >&2
  exit 2
}

if [ "$#" -ne 2 ]; then
  echo "Folosire: bash .github/scripts/e2e-smoke.sh <port-backend> <port-simulator>" >&2
  echo "Ambele porturi sunt obligatorii: fiecare echipă are intervalul ei." >&2
  exit 2
fi
BACKEND_PORT=$1
SIM_PORT=$2
for port in "$BACKEND_PORT" "$SIM_PORT"; do
  case "$port" in '' | *[!0-9]*) fail "portul $port nu este un număr" ;; esac
  if [ "$port" -lt 1024 ] || [ "$port" -gt 65535 ]; then
    fail "portul $port nu este între 1024 și 65535"
  fi
  for reserved in $RESERVED_PORTS; do
    if [ "$port" -eq "$reserved" ]; then
      fail "portul $port este al stivei demo (rezervate: $RESERVED_PORTS); alege unul din intervalul echipei tale"
    fi
  done
done
[ "$BACKEND_PORT" -ne "$SIM_PORT" ] || fail "backend-ul și simulatorul nu pot avea același port"
[ -f "$EXPECTED" ] || fail "nu găsesc cifrele așteptate: $EXPECTED"

# Rulează o comandă cel mult $1 secunde; 124 dacă nu a terminat (macOS nu are `timeout`).
with_timeout() {
  local seconds=$1 pid ticks=0
  shift
  "$@" &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if [ "$ticks" -ge $((seconds * 5)) ]; then
      kill -KILL "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
      return 124
    fi
    sleep 0.2
    ticks=$((ticks + 1))
  done
  wait "$pid"
}

DOCKER_OK=0
if command -v docker >/dev/null && with_timeout 5 docker info >/dev/null 2>&1; then
  DOCKER_OK=1
fi

# Rămășițe ale unei rulări oprite forțat (SIGKILL, timeout): containere festflow-smoke-<pid> al
# căror script nu mai rulează. Doar se arată: altă echipă poate rula proba chiar acum.
if [ "$DOCKER_OK" -eq 1 ]; then
  leftovers=$(with_timeout 5 docker ps --all --filter name=festflow-smoke- \
    --format '{{.ID}} {{.Names}}' 2>/dev/null || true)
  printf '%s\n' "$leftovers" | while read -r id name; do
    owner=${name#festflow-smoke-}
    case "$owner" in '' | *[!0-9]*) continue ;; esac
    if ! ps -p "$owner" -o command= 2>/dev/null | grep -q e2e-smoke; then
      say "ATENȚIE: containerul $name ($id) a rămas de la o rulare oprită forțat; nu îl ating."
      say "         Dacă știi că nu mai rulează nicio probă cu pid-ul $owner: docker rm --force $id"
    fi
  done
fi

# Răspunde ceva pe port? Și un serviciu legat pe 0.0.0.0 răspunde pe 127.0.0.1.
listening() { (: <"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
for port in "$BACKEND_PORT" "$SIM_PORT"; do
  if listening "$port"; then
    say "Portul $port poate fi ținut de o rulare anterioară oprită forțat. Vezi cine ascultă:"
    say "    lsof -nP -iTCP:$port -sTCP:LISTEN"
    fail "portul $port este deja folosit pe 127.0.0.1; oprește ce ascultă acolo (doar dacă este al tău) sau alege alt port"
  fi
done

# Pid-urile care ascultă pe un port local, cu lsof sau, pe Linux fără lsof, cu ss.
listeners() {
  if command -v lsof >/dev/null; then
    lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true
  elif command -v ss >/dev/null; then
    ss -Hltnp "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 || true
  else
    return 1
  fi
}

# Pe port ascultă procesul pornit aici ($2) sau un copil al lui, și nimeni altcineva?
owns_port() {
  local port=$1 expected=$2 found pid parent
  found=$(listeners "$port") || fail "lipsesc și lsof, și ss: nu pot verifica cine ascultă pe portul $port"
  [ -n "$found" ] || return 1
  for pid in $found; do
    parent=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
    [ "$pid" = "$expected" ] || [ "$parent" = "$expected" ] || return 1
  done
}

UV="${UV:-$(command -v uv || true)}"
[ -n "$UV" ] || UV="$HOME/.local/bin/uv"
[ -x "$UV" ] || fail "nu găsesc uv (pune-l în PATH sau dă calea în UV)"
command -v curl >/dev/null || fail "lipsește curl"

# Valorile care schimbă comportamentul backend-ului sau al simulatorului rămân la implicit:
# nicio variabilă de agent, de funcție sau a stivei demo nu ajunge la procesele pornite aici.
for name in $(env | awk -F= '/^(AGENT_|FESTFLOW_|FEATURE_|FLAG_)/ { print $1 }'); do
  unset "$name"
done
unset DATABASE_URL REDIS_URL MCP_TOKEN API_PUBLIC_HOST VISIT_SILENCE_MINUTES CONTROL_PIN \
  ANTHROPIC_API_KEY TEST_POSTGRES_DSN

random_hex() { od -An -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }
TOKEN=$(random_hex 24) # doar în mediul proceselor pornite aici, nicăieri pe disc

WORK=$(mktemp -d "${TMPDIR:-/tmp}/festflow-smoke.XXXXXX")
PIDS=""
CONTAINERS=""

stop_pid() {
  local pid=$1 waited=0
  kill -TERM "$pid" 2>/dev/null || return 0
  while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 50 ]; do
    sleep 0.2
    waited=$((waited + 1))
  done
  if kill -0 "$pid" 2>/dev/null; then kill -KILL "$pid" 2>/dev/null || true; fi
  wait "$pid" 2>/dev/null || true
}

forget_pid() {
  local kept="" pid
  for pid in $PIDS; do [ "$pid" = "$1" ] || kept="$kept $pid"; done
  PIDS=$kept
}

cleanup() {
  local status=$? pid id
  trap - EXIT INT TERM
  for pid in $PIDS; do stop_pid "$pid" 2>/dev/null; done
  for id in $CONTAINERS; do
    docker stop --time 0 "$id" >/dev/null 2>&1 || true
    docker rm --force "$id" >/dev/null 2>&1 || true
  done
  rm -rf "$WORK"
  if [ -n "$CONTAINERS" ]; then
    say "curățat: procesele și containerul pornite de probă sunt oprite ($SECONDS s în total)"
  else
    say "curățat: procesele pornite de probă sunt oprite; niciun container pornit ($SECONDS s în total)"
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

show_log() {
  echo "--- ultimele linii din $1 ---" >&2
  tail -n 25 "$WORK/$1" >&2 || true
}

say "mediile Python ale backend-ului și simulatorului (uv sync --locked)"
BACKEND_PY=$(cd "$REPO/backend" && "$UV" run --locked python -c 'import sys; print(sys.executable)') ||
  fail "uv nu a putut pregăti mediul backend-ului"
SIM_PY=$(cd "$REPO/simulator" && "$UV" run --locked python -c 'import sys; print(sys.executable)') ||
  fail "uv nu a putut pregăti mediul simulatorului"
SIM_BIN="$(dirname "$SIM_PY")/festflow-sim"
[ -x "$SIM_BIN" ] || fail "nu găsesc festflow-sim în mediul simulatorului: $SIM_BIN"
"$SIM_PY" "$SCRIPTS/e2e_compare.py" selftest || fail "autotestul comparației a picat"

# --- 1. PostgreSQL cu PostGIS ---
if [ -n "${SMOKE_POSTGRES_DSN:-}" ]; then
  DSN=$SMOKE_POSTGRES_DSN
  say "PostgreSQL: baza din SMOKE_POSTGRES_DSN, fără container"
else
  command -v docker >/dev/null || fail "lipsește docker; pornește Docker sau dă SMOKE_POSTGRES_DSN"
  [ "$DOCKER_OK" -eq 1 ] || fail "Docker nu răspunde în 5 s; pornește Docker sau dă SMOKE_POSTGRES_DSN"
  PG_PASSWORD=$(random_hex 16)
  say "PostgreSQL: container festflow-smoke-$$ din $POSTGRES_IMAGE"
  PG_ID=$(docker run --detach --rm --name "festflow-smoke-$$" --publish 127.0.0.1::5432 \
    --env "POSTGRES_PASSWORD=$PG_PASSWORD" "$POSTGRES_IMAGE") ||
    fail "containerul PostgreSQL nu a pornit"
  CONTAINERS="$CONTAINERS $PG_ID"
  PG_ADDRESS=$(docker port "$PG_ID" 5432/tcp | head -n 1)
  [ -n "$PG_ADDRESS" ] || fail "containerul PostgreSQL nu are port publicat"
  DSN="postgresql://postgres:$PG_PASSWORD@$PG_ADDRESS/postgres"
fi
case "$DSN" in
  postgresql://*) DATABASE_URL="postgresql+psycopg://${DSN#postgresql://}" ;;
  postgresql+psycopg://*) DATABASE_URL=$DSN ;;
  *) fail "SMOKE_POSTGRES_DSN trebuie să înceapă cu postgresql://" ;;
esac
DSN="postgresql://${DATABASE_URL#postgresql+psycopg://}"
export DATABASE_URL
# Redis este folosit doar de /health și de unealta MCP de stare; nicio cifră nu trece prin el.
# Proba rulează fără Redis, pe o adresă pe care nu răspunde nimic, ca în backend/tests/conftest.py.
export REDIS_URL="redis://127.0.0.1:1/0"

say "aștept PostgreSQL"
SMOKE_DSN=$DSN "$BACKEND_PY" -c '
import os, time, psycopg
deadline = time.monotonic() + 60
while True:
    try:
        psycopg.connect(os.environ["SMOKE_DSN"], connect_timeout=2).close()
        break
    except psycopg.OperationalError:
        if time.monotonic() > deadline:
            raise SystemExit("PostgreSQL nu a răspuns în 60 s")
        time.sleep(0.3)
' || fail "PostgreSQL nu a pornit"

# --- 2. Migrare, date demo, backend ---
say "alembic upgrade head și festflow.seed, ca în backend/tests/conftest.py"
(cd "$REPO/backend" && "$BACKEND_PY" -m alembic upgrade head) >"$WORK/migrate.log" 2>&1 ||
  { show_log migrate.log; fail "migrarea a picat"; }
(cd "$REPO/backend" && "$BACKEND_PY" -m festflow.seed) >"$WORK/seed.log" 2>&1 ||
  { show_log seed.log; fail "încărcarea datelor demo a picat"; }

BACKEND_PID=""
start_backend() { # $1: contract (aplicația, așa cum este) sau exact (pragul de 10 coborât la 1)
  local log="backend-$1.log" waited=0
  if [ "$1" = exact ]; then
    # Ca trecerea `exact` din test_golden_evening.py: estimates.MIN_GROUP = 1, nimic altceva.
    (cd "$REPO/backend" && exec env MCP_TOKEN="$TOKEN" "$BACKEND_PY" -c '
import sys, uvicorn
from festflow.services import estimates
estimates.MIN_GROUP = 1
uvicorn.run("festflow.main:app", host="127.0.0.1", port=int(sys.argv[1]))
' "$BACKEND_PORT") >"$WORK/$log" 2>&1 &
  else
    (cd "$REPO/backend" && exec env MCP_TOKEN="$TOKEN" "$BACKEND_PY" -m uvicorn festflow.main:app \
      --host 127.0.0.1 --port "$BACKEND_PORT") >"$WORK/$log" 2>&1 &
  fi
  BACKEND_PID=$!
  PIDS="$PIDS $BACKEND_PID"
  # /health dă 503 fără Redis; baza de date trebuie să fie „ok”.
  until curl -s --max-time 2 "http://127.0.0.1:$BACKEND_PORT/health" 2>/dev/null |
    grep -q '"database": *"ok"'; do
    if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
      show_log "$log"
      if grep -q -i 'address already in use' "$WORK/$log"; then
        fail "portul $BACKEND_PORT a fost ocupat între timp; backend-ul nu a pornit"
      fi
      fail "backend-ul nu a pornit"
    fi
    [ "$waited" -lt 300 ] || { show_log "$log"; fail "backend-ul nu a răspuns la /health în 60 s"; }
    sleep 0.2
    waited=$((waited + 1))
  done
  # Înainte ca simulatorul să trimită `--reset-api`: pe port ascultă chiar uvicorn-ul pornit aici.
  owns_port "$BACKEND_PORT" "$BACKEND_PID" ||
    fail "pe portul $BACKEND_PORT ascultă alt proces decât backend-ul pornit de probă (pid $BACKEND_PID): $(listeners "$BACKEND_PORT" | tr '\n' ' ')"
}

stop_backend() {
  stop_pid "$BACKEND_PID" 2>/dev/null
  forget_pid "$BACKEND_PID"
}

say "backend pe 127.0.0.1:$BACKEND_PORT, fără Redis, cu valorile implicite"
start_backend contract

# --- 3. Simulatorul ---
say "simulatorul: seara-mica, --publish --reset-api --start, ${SPEED}×, pe 127.0.0.1:$SIM_PORT"
(cd "$REPO/simulator" && exec env FESTFLOW_API_URL="http://127.0.0.1:$BACKEND_PORT" \
  FESTFLOW_API_TOKEN="$TOKEN" "$SIM_BIN" run --scenario seara-mica --publish --reset-api \
  --start --speed "$SPEED" --host 127.0.0.1 --port "$SIM_PORT") >"$WORK/simulator.log" 2>&1 &
SIM_PID=$!
PIDS="$PIDS $SIM_PID"
waited=0
until listening "$SIM_PORT"; do
  kill -0 "$SIM_PID" 2>/dev/null || { show_log simulator.log; fail "simulatorul nu a pornit"; }
  [ "$waited" -lt 150 ] || { show_log simulator.log; fail "camera de control nu a deschis portul $SIM_PORT în 30 s"; }
  sleep 0.2
  waited=$((waited + 1))
done
owns_port "$SIM_PORT" "$SIM_PID" ||
  fail "pe portul $SIM_PORT ascultă alt proces decât simulatorul pornit de probă (pid $SIM_PID): $(listeners "$SIM_PORT" | tr '\n' ' ')"
# În fundal, cu `wait`: un Ctrl-C ajunge imediat la curățare, iar între timp se vede dacă
# backend-ul sau simulatorul au căzut.
"$SIM_PY" "$SCRIPTS/e2e_wait.py" "$SIM_PORT" "$WORK/delivered.json" "$SIM_TIMEOUT" &
WAIT_PID=$!
PIDS="$PIDS $WAIT_PID"
while kill -0 "$WAIT_PID" 2>/dev/null; do
  kill -0 "$BACKEND_PID" 2>/dev/null ||
    { show_log backend-contract.log; fail "backend-ul s-a oprit în timpul serii"; }
  kill -0 "$SIM_PID" 2>/dev/null ||
    { show_log simulator.log; fail "simulatorul s-a oprit înainte de sfârșitul serii"; }
  sleep 0.5
done
wait_status=0
wait "$WAIT_PID" || wait_status=$?
forget_pid "$WAIT_PID"
if [ "$wait_status" -ne 0 ]; then
  show_log simulator.log
  fail "simulatorul nu a terminat seara sau nu a livrat tot"
fi
# Gata: oprit înainte de citiri, ca nimic să nu mai scrie în API.
stop_pid "$SIM_PID" 2>/dev/null
forget_pid "$SIM_PID"

# --- 4. Comparația ---
compare() { # $1: trecerea; restul: argumente în plus
  local threshold=$1
  shift
  SMOKE_TOKEN=$TOKEN "$UV" run --locked --project "$REPO/simulator" python \
    "$SCRIPTS/e2e_compare.py" check --url "http://127.0.0.1:$BACKEND_PORT" --pass "$threshold" \
    --expected "$EXPECTED" --out "$WORK/result-$threshold.json" "$@" ||
    fail "comparația ($threshold) nu a putut citi cifrele"
}
say "cifrele serii $(basename "$EXPECTED"), cu pragul de 10 din contract"
compare contract --delivered "$WORK/delivered.json"
say "backend repornit cu pragul coborât la 1 (trecerea exact din test_golden_evening.py)"
stop_backend
start_backend exact
compare exact
stop_backend

say "durata: $SECONDS s"
"$UV" run --locked --project "$REPO/simulator" python "$SCRIPTS/e2e_compare.py" summary \
  "$WORK/result-contract.json" "$WORK/result-exact.json"
