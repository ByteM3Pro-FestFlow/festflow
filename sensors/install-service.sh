#!/usr/bin/env bash
# Pornire automată la boot (și repornire dacă se oprește):  bash install-service.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$HOME/festflow-sensor-env/bin/python"
sed -e "s|@USER@|$USER|g" -e "s|@DIR@|$DIR|g" -e "s|@PY@|$PY|g" "$DIR/festflow-sensor.service" \
  | sudo tee /etc/systemd/system/festflow-sensor.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now festflow-sensor
echo "Pornit. Jurnal:  journalctl -u festflow-sensor -f"
echo "Oprire:          sudo systemctl disable --now festflow-sensor"
