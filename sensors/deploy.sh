#!/usr/bin/env bash
# Trimite codul din sensors/ pe Pi și repornește serviciul. Îl rulează un om, de pe laptop:
#
#   bash sensors/deploy.sh <utilizator>@<pi>           de exemplu  pi@festflow-senzor.local
#   PI_DIR=alt-dosar bash sensors/deploy.sh pi@...      dacă pe Pi codul stă în altă parte
#
# Prima dată, pe Pi: setup.sh, repornire, install-service.sh (vezi README.md). După aceea
# fiecare reglaj ajunge pe Pi cu această singură comandă.
set -euo pipefail

TARGET="${1:-}"
if [ -z "$TARGET" ] || [ "$TARGET" = "-h" ] || [ "$TARGET" = "--help" ]; then
  sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
  exit 2
fi
HERE="$(cd "$(dirname "$0")" && pwd)"
PI_DIR="${PI_DIR:-festflow-sensor}"      # relativ la home-ul de pe Pi

echo "== Copiez sensors/ pe $TARGET:~/$PI_DIR =="
# Aplicația de iPhone, testele, reglajele salvate și fișierele de mediu nu pleacă pe Pi;
# ce e exclus nici nu se șterge de acolo.
rsync -az --delete -e "ssh -o ConnectTimeout=8" \
  --exclude ios/ --exclude tests/ --exclude __pycache__/ \
  --exclude settings.json --exclude '*.env' --exclude .gitignore \
  "$HERE/" "$TARGET:$PI_DIR/"

REMOTE=$(cat <<'EOF'
set -euo pipefail
cd "$HOME/$PI_DIR"
VENV="$HOME/festflow-sensor-env"
if [ ! -x "$VENV/bin/python" ]; then
  echo "Pi-ul nu e pregătit: rulează o dată pe Pi  bash $PWD/setup.sh  și repornește-l."
  exit 1
fi
echo "== Pachete Python =="
"$VENV/bin/pip" install -q -r requirements.txt
if ! systemctl cat festflow-sensor >/dev/null 2>&1; then
  echo "Serviciul nu e instalat: rulează o dată pe Pi  bash $PWD/install-service.sh"
  exit 1
fi
echo "== Repornesc serviciul =="
if ! sudo -n systemctl restart festflow-sensor 2>/dev/null; then
  echo "Repornirea cere parola. O dată, pe Pi:  bash $PWD/install-service.sh  (după asta deploy-ul repornește singur)."
  exit 1
fi
for _ in $(seq 1 20); do
  if DATA=$(curl -fsS --max-time 2 http://127.0.0.1:8080/data 2>/dev/null); then
    echo "$DATA" | "$VENV/bin/python" -c "
import json, sys
d = json.load(sys.stdin)
yes = lambda ok: 'da' if ok else 'NU'
up = d.get('uplink')
if up is None:
    server = 'nu e configurat'
elif up['ok'] is None:
    server = 'încă nimic trimis'
else:
    server = 'da' if up['ok'] else 'NU, ' + up['error']
print('Mod:', d['cfg']['mode'], '| Radar:', yes(d['radar']['ok']), d['radar']['fps'], 'cadre/s',
      '| Laser:', yes(d['laser']['ok']), '| Server:', server)
"
    echo "Gata."
    exit 0
  fi
  sleep 1
done
echo "Serviciul nu răspunde pe portul 8080. Ultimele linii din jurnal:"
sudo journalctl -u festflow-sensor -n 30 --no-pager
exit 1
EOF
)

# -t: dacă sudo pe Pi cere parola, o poți scrie aici.
ssh -t -o ConnectTimeout=8 "$TARGET" "PI_DIR=$(printf %q "$PI_DIR") bash -c $(printf %q "$REMOTE")"
