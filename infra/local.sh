#!/usr/bin/env bash
# Rezerva locală: tot demo-ul pe laptop, fără tunel (infra/README.md, „Rezerva locală”).
#   infra/local.sh porneste | opreste | stare
# Atinge doar proiectul Compose `festflow`. Nu pornește și nu oprește niciodată Docker Desktop.
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
INFRA_DIR=$(pwd -P)
ENV_FILE="$INFRA_DIR/.env"
COMPOSE=(docker compose -p festflow -f compose.yaml -f compose.local.yaml)
IMAGINI=(festflow-api festflow-web festflow-simulator)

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

verifica_docker() {
  command -v docker >/dev/null 2>&1 \
    || eroare "nu găsesc comanda docker. Instalează Docker Desktop și deschide-l, apoi rulează din nou."
  docker info >/dev/null 2>&1 \
    || eroare "Docker nu răspunde. Deschide Docker Desktop, așteaptă să scrie „Engine running”, apoi rulează din nou. Scriptul nu pornește Docker singur."
}

verifica_env() {
  [ -f "$ENV_FILE" ] || eroare "lipsește $ENV_FILE. Rulează întâi: infra/local.sh porneste"
}

# PIN din 6 cifre, din octeți aleatori.
pin_nou() {
  local hex
  hex=$(openssl rand -hex 4)
  printf '%06d' $(( 16#$hex % 1000000 ))
}

# Creează .env din .env.example cu valori aleatoare. Un .env existent nu se rescrie niciodată.
# Fișierul se scrie întâi alături, cu drepturi 600, și apare sub numele .env abia complet.
pregateste_env() {
  if [ -f "$ENV_FILE" ]; then
    echo "infra/.env există deja; nu îl schimb."
    return 0
  fi
  command -v openssl >/dev/null 2>&1 || eroare "lipsește openssl, necesar pentru valorile din infra/.env."
  [ -f .env.example ] || eroare "lipsește infra/.env.example."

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
  for nume in POSTGRES_PASSWORD MCP_TOKEN CONTROL_PIN; do
    grep -Eq "^${nume}=.+" "$tmp" || eroare "nu am putut completa $nume; infra/.env nu a fost creat."
  done

  # ln nu suprascrie: dacă între timp a apărut un .env, îl lasă neatins și se oprește.
  ln -- "$tmp" "$ENV_FILE" 2>/dev/null || eroare "infra/.env a apărut între timp; nu îl schimb."
  rm -f -- "$tmp"
  trap - EXIT
  echo "Am creat infra/.env (drepturi 600) cu POSTGRES_PASSWORD, MCP_TOKEN și CONTROL_PIN aleatoare."
  echo "Valorile nu se afișează; le găsești în $ENV_FILE."
}

nume_retea() {
  local nume=""
  if command -v scutil >/dev/null 2>&1; then
    nume=$(scutil --get LocalHostName 2>/dev/null || true)
  fi
  [ -n "$nume" ] || nume=$(hostname -s 2>/dev/null || hostname)
  printf '%s' "${nume%.local}"
}

imagini_exista() {
  local imagine
  for imagine in "${IMAGINI[@]}"; do
    docker image inspect "$imagine" >/dev/null 2>&1 || return 1
  done
}

porneste() {
  verifica_docker
  pregateste_env
  local inceput=$SECONDS

  echo "Construiesc imaginile (fără internet merge doar dacă au fost construite o dată înainte)..."
  if ! "${COMPOSE[@]}" build; then
    imagini_exista || eroare "build-ul a picat și nu există imagini construite înainte. Prima construire cere internet: fă-o înainte de prezentare (infra/README.md, „Rezerva locală”)."
    echo "ATENȚIE: build-ul a picat (probabil fără internet). Pornesc cu imaginile construite ultima dată." >&2
  fi

  echo "Pornesc containerele și aștept să fie sănătoase..."
  "${COMPOSE[@]}" up -d --no-build --wait \
    || eroare "pornirea nu s-a terminat. Vezi: infra/local.sh stare, apoi docker compose -p festflow logs <serviciu>"

  local gazda
  gazda=$(nume_retea)
  cat <<EOF

Demo-ul local rulează (pornit în $(( SECONDS - inceput )) s).

  Panoul:             http://localhost:3000
  Starea API-ului:    http://localhost:8000/health
  Camera de control:  http://localhost:3000/simulare
  Adresa pentru iPhone-uri (aceeași rețea Wi-Fi): http://${gazda}.local:8000

PIN-ul camerei de control este CONTROL_PIN din $ENV_FILE.
Tokenul pentru iPhone-uri și pentru web/.env.local este MCP_TOKEN din același fișier.
EOF
}

opreste() {
  verifica_docker
  verifica_env
  "${COMPOSE[@]}" down
  echo "Containerele festflow sunt oprite. Volumele (baza de date și Redis) rămân; la următoarea pornire datele sunt tot acolo."
}

stare() {
  verifica_docker
  verifica_env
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
