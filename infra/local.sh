#!/usr/bin/env bash
# Rezerva locală: tot demo-ul pe laptop, fără tunel (infra/README.md, „Rezerva locală”).
#   infra/local.sh porneste | opreste | stare
# Atinge doar proiectul Compose `festflow` de pe Docker-ul acestui laptop. Nu pornește și nu
# oprește niciodată Docker Desktop și refuză orice Docker de la distanță (de exemplu serverul).
set -euo pipefail

# Directorul real al scriptului, și când e chemat printr-o legătură simbolică.
script=${BASH_SOURCE[0]}
if real=$(readlink -f -- "$script" 2>/dev/null) && [ -n "$real" ]; then
  script=$real
else
  while [ -L "$script" ]; do
    tinta=$(readlink -- "$script")
    case $tinta in
      /*) script=$tinta ;;
      *) script=$(dirname -- "$script")/$tinta ;;
    esac
  done
fi
cd -- "$(dirname -- "$script")"
INFRA_DIR=$(pwd -P)
ENV_FILE="$INFRA_DIR/.env"
COMPOSE=(docker compose -p festflow -f compose.yaml -f compose.local.yaml)
IMAGINI=(festflow-api festflow-web festflow-simulator)
VARIABILE=(POSTGRES_PASSWORD MCP_TOKEN CONTROL_PIN)

folosire() {
  cat <<'EOF'
Folosire: infra/local.sh <comandă>

  porneste    creează infra/.env dacă lipsește, construiește și pornește tot demo-ul local
  opreste     oprește containerele festflow; datele (volumele) rămân
  stare       arată containerele și verifică API-ul local
  --doar-env  doar creează infra/.env dacă lipsește, fără Docker (pentru pregătire și teste)
EOF
}

eroare() {
  echo "EROARE: $*" >&2
  exit 1
}

# Docker-ul folosit trebuie să fie cel de pe acest laptop: cu un context spre server,
# `opreste` ar opri proiectul de acolo.
verifica_docker_local() {
  if [ -n "${DOCKER_HOST:-}" ]; then
    case $DOCKER_HOST in
      unix://*) return 0 ;;
      *) eroare "DOCKER_HOST=$DOCKER_HOST duce la alt Docker decât cel de pe acest laptop. Rezerva rulează doar local: deschide un terminal nou sau rulează „unset DOCKER_HOST”, apoi încearcă din nou." ;;
    esac
  fi
  local gazda
  gazda=$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null) \
    || eroare "nu pot citi contextul Docker curent (docker context ls). Rezerva rulează doar pe Docker-ul local: „docker context use default” sau „desktop-linux”, apoi încearcă din nou."
  case $gazda in
    unix://*) ;;
    *) eroare "contextul Docker curent duce la „${gazda}”, nu la Docker-ul de pe acest laptop. Rezerva rulează doar local: „docker context use default” sau „desktop-linux”, apoi încearcă din nou." ;;
  esac
}

# !override din compose.local.yaml cere Compose 2.24.4 sau mai nou.
verifica_versiune_compose() {
  local v maj min pat
  v=$(docker compose version --short 2>/dev/null) \
    || eroare "nu găsesc Docker Compose (docker compose version). Instalează sau actualizează Docker Desktop."
  v=${v#v}
  case $v in
    [0-9]*.[0-9]*) ;;
    *) eroare "nu pot citi versiunea Docker Compose: „${v}”. Rezerva cere 2.24.4 sau mai nou; verifică cu docker compose version." ;;
  esac
  IFS=. read -r maj min pat _ <<<"$v.0.0"
  maj=${maj%%[!0-9]*}; min=${min%%[!0-9]*}; pat=${pat%%[!0-9]*}
  # Baza 10 forțată: o parte cu zero în față nu se citește ca număr octal.
  maj=$((10#${maj:-0})); min=$((10#${min:-0})); pat=$((10#${pat:-0}))
  if (( maj < 2 || (maj == 2 && (min < 24 || (min == 24 && pat < 4))) )); then
    eroare "Docker Compose $v este prea vechi: rezerva cere 2.24.4 sau mai nou. Actualizează Docker Desktop."
  fi
}

verifica_docker() {
  command -v docker >/dev/null 2>&1 \
    || eroare "nu găsesc comanda docker. Instalează Docker Desktop și deschide-l, apoi rulează din nou."
  verifica_docker_local
  verifica_versiune_compose
  docker info >/dev/null 2>&1 \
    || eroare "Docker nu răspunde. Deschide Docker Desktop, așteaptă să scrie „Engine running”, apoi rulează din nou. Scriptul nu pornește Docker singur."
}

# .env trebuie să fie un fișier obișnuit sau o legătură spre unul; altfel nu se atinge nimic.
verifica_tip_env() {
  if [ -L "$ENV_FILE" ] && [ ! -e "$ENV_FILE" ]; then
    eroare "$ENV_FILE este o legătură simbolică spre un fișier care nu există. Refă legătura sau șterge-o; nu creez nimic."
  fi
  if [ -e "$ENV_FILE" ] && [ ! -f "$ENV_FILE" ]; then
    eroare "$ENV_FILE există, dar nu este un fișier (poate un director). Mută-l de acolo; nu creez nimic."
  fi
}

# Adevărat dacă variabila lipsește sau e goală în .env. Nu afișează nicio valoare.
lipseste() {
  awk -v nume="$1" -v q="'" '
    {
      linie = $0
      sub(/^[[:space:]]*(export[[:space:]]+)?/, "", linie)
      if (index(linie, nume "=") != 1) next
      v = substr(linie, length(nume) + 2)
      sub(/[[:space:]]+#.*$/, "", v)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", v)
      c = substr(v, 1, 1)
      if ((c == q || c == "\"") && substr(v, length(v), 1) == c) v = substr(v, 2, length(v) - 2)
      gasit = v
    }
    END { exit (gasit == "" ? 0 : 1) }
  ' "$ENV_FILE"
}

# Un .env existent nu se rescrie: dacă îi lipsește ceva, scriptul spune ce linie trebuie adăugată.
verifica_valori_env() {
  verifica_tip_env
  [ -f "$ENV_FILE" ] || eroare "lipsește $ENV_FILE. Rulează întâi: infra/local.sh porneste"
  local lipsa=() nume
  for nume in "${VARIABILE[@]}"; do
    if lipseste "$nume"; then lipsa+=("$nume"); fi
  done
  [ "${#lipsa[@]}" -eq 0 ] && return 0
  {
    echo "EROARE: în $ENV_FILE lipsesc sau sunt goale: ${lipsa[*]}."
    echo "Scriptul nu schimbă un infra/.env existent. Adaugă în el, de mână:"
    for nume in "${lipsa[@]}"; do
      case $nume in
        POSTGRES_PASSWORD) echo "  POSTGRES_PASSWORD=<rezultatul comenzii: openssl rand -hex 24; dacă baza există deja, parola cu care a fost creată>" ;;
        MCP_TOKEN) echo "  MCP_TOKEN=<rezultatul comenzii: openssl rand -hex 32>" ;;
        CONTROL_PIN) echo "  CONTROL_PIN=<10 cifre sau mai multe, de exemplu rezultatul comenzii: LC_ALL=C tr -dc 0-9 < /dev/urandom | head -c 10; echo>" ;;
      esac
    done
  } >&2
  exit 1
}

# PIN din 10 cifre, din 7 octeți aleatori (56 de biți: rămân pozitivi în aritmetica bash, iar
# restul împărțirii la 10^10 este practic uniform). Doar cifre: câmpul PIN-ului din camera de
# control a simulatorului deschide pe iPhone tastatura numerică.
pin_nou() {
  local hex
  hex=$(openssl rand -hex 7)
  printf '%010d' $(( 16#$hex % 10000000000 ))
}

# Creează .env din .env.example cu valori aleatoare. Un .env existent nu se rescrie niciodată.
# Fișierul se scrie întâi alături, cu drepturi 600, și apare sub numele .env abia complet.
pregateste_env() {
  verifica_tip_env
  if [ -f "$ENV_FILE" ]; then
    echo "infra/.env există deja; nu îl schimb."
    return 0
  fi
  command -v openssl >/dev/null 2>&1 || eroare "lipsește openssl, necesar pentru valorile din infra/.env."
  [ -f .env.example ] || eroare "lipsește infra/.env.example."

  # Cu `bash -x`, valorile nu trebuie să apară în urmă.
  local urmarire=0
  case $- in *x*) urmarire=1; set +x ;; esac

  local tmp
  tmp=$(umask 077 && mktemp "$INFRA_DIR/.env.nou.XXXXXX")
  # shellcheck disable=SC2064 # calea se fixează acum, intenționat.
  trap "rm -f -- '$tmp'" EXIT

  # Valorile trec prin mediu, nu prin argumente, ca să nu apară în lista proceselor.
  FF_POSTGRES_PASSWORD=$(openssl rand -hex 24) \
  FF_MCP_TOKEN=$(openssl rand -hex 32) \
  FF_CONTROL_PIN=$(pin_nou) \
  awk '
    /^POSTGRES_PASSWORD=$/ { print "POSTGRES_PASSWORD=" ENVIRON["FF_POSTGRES_PASSWORD"]; next }
    /^MCP_TOKEN=$/         { print "MCP_TOKEN=" ENVIRON["FF_MCP_TOKEN"]; next }
    /^CONTROL_PIN=$/       { print "CONTROL_PIN=" ENVIRON["FF_CONTROL_PIN"]; next }
    { print }
  ' .env.example > "$tmp"
  chmod 600 "$tmp"

  local nume
  for nume in "${VARIABILE[@]}"; do
    grep -Eq "^${nume}=.+" "$tmp" || eroare "nu am putut completa $nume; infra/.env nu a fost creat."
  done

  # ln nu suprascrie: dacă între timp a apărut un .env, îl lasă neatins și se oprește.
  ln -- "$tmp" "$ENV_FILE" 2>/dev/null || eroare "infra/.env a apărut între timp; nu îl schimb."
  rm -f -- "$tmp"
  trap - EXIT
  if [ "$urmarire" = 1 ]; then set -x; fi
  echo "Am creat infra/.env (drepturi 600) cu POSTGRES_PASSWORD, MCP_TOKEN și CONTROL_PIN aleatoare."
  echo "Valorile nu se afișează; le găsești în $ENV_FILE."
}

nume_retea() {
  local nume=""
  if command -v scutil >/dev/null 2>&1; then
    nume=$(scutil --get LocalHostName 2>/dev/null || true)
  fi
  [ -n "$nume" ] || nume=$(hostname -s 2>/dev/null || hostname 2>/dev/null || true)
  printf '%s' "${nume%.local}"
}

imagini_exista() {
  local imagine
  for imagine in "${IMAGINI[@]}"; do
    docker image inspect "$imagine" >/dev/null 2>&1 || return 1
  done
}

avertisment_imagini_vechi() {
  echo "ATENȚIE: build-ul a picat; rulează imaginile construite înainte, poate fără ultimele schimbări din repo:"
  local imagine
  for imagine in "${IMAGINI[@]}"; do
    echo "  $imagine, construită la $(docker image inspect -f '{{.Created}}' "$imagine" 2>/dev/null || echo '?')"
  done
}

porneste() {
  verifica_docker
  pregateste_env
  verifica_valori_env
  local inceput=$SECONDS vechi=0

  echo "Construiesc imaginile (prima dată cere internet)..."
  if ! "${COMPOSE[@]}" build; then
    imagini_exista || eroare "build-ul a picat și nu există imagini construite înainte. Prima construire cere internet: fă-o înainte de prezentare (infra/README.md, „Rezerva locală”)."
    vechi=1
    avertisment_imagini_vechi >&2
  fi

  echo "Pornesc containerele și aștept să fie sănătoase..."
  "${COMPOSE[@]}" up -d --no-build --wait \
    || eroare "pornirea nu s-a terminat. Vezi: infra/local.sh stare, apoi docker compose -p festflow logs <serviciu>"

  local gazda adresa_telefoane
  gazda=$(nume_retea)
  if [ -n "$gazda" ]; then
    adresa_telefoane="http://${gazda}.local:8000"
  else
    adresa_telefoane="nu am găsit numele laptopului în rețea; folosește IP-ul lui (ipconfig getifaddr en0): http://<IP>:8000"
  fi
  echo
  echo "Demo-ul local rulează (pornit în $(( SECONDS - inceput )) s)."
  if [ "$vechi" = 1 ]; then
    echo
    avertisment_imagini_vechi
  fi
  cat <<EOF

  Panoul:             http://localhost:3000
  Starea API-ului:    http://localhost:8000/health
  Camera de control:  http://localhost:3000/simulare
  Adresa pentru iPhone-uri (aceeași rețea Wi-Fi): $adresa_telefoane

PIN-ul camerei de control este CONTROL_PIN din $ENV_FILE.
Tokenul pentru iPhone-uri și pentru web/.env.local este MCP_TOKEN din același fișier.
EOF
}

opreste() {
  verifica_docker
  verifica_valori_env
  "${COMPOSE[@]}" down
  echo "Containerele festflow sunt oprite. Volumele (baza de date și Redis) rămân; la următoarea pornire datele sunt tot acolo."
}

stare() {
  verifica_docker
  verifica_valori_env
  "${COMPOSE[@]}" ps
  echo
  echo "API, http://127.0.0.1:8000/health:"
  if curl -fsS --max-time 3 http://127.0.0.1:8000/health; then
    echo
  else
    echo "API-ul nu răspunde." >&2
    return 1
  fi
}

case "${1:-}" in
  porneste) porneste ;;
  opreste) opreste ;;
  stare) stare ;;
  --doar-env) pregateste_env ;;
  -h | --help | ajutor) folosire ;;
  *) folosire >&2; exit 2 ;;
esac
