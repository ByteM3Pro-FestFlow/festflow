#!/usr/bin/env bash
# Pornire automată la boot (și repornire dacă se oprește):  bash install-service.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$HOME/festflow-sensor-env/bin/python"
ENV_FILE=/etc/festflow-sensor.env

# Cheia cu care aplicația schimbă reglajele și resetează contoarele.
# Se face o singură dată, pe Pi; nu intră în repo.
if ! sudo grep -q '^FESTFLOW_KEY=' "$ENV_FILE" 2>/dev/null; then
  KEY=$(python3 -c 'import secrets; a="abcdefghjkmnpqrstuvwxyz23456789"; print("-".join("".join(secrets.choice(a) for _ in range(4)) for _ in range(3)))')
  echo "FESTFLOW_KEY=$KEY" | sudo tee -a "$ENV_FILE" >/dev/null
  echo "Cheia pentru aplicație (Reglaje → Cheia pentru reglaje):  $KEY"
fi
sudo chown root:root "$ENV_FILE"
sudo chmod 600 "$ENV_FILE"

sed -e "s|@USER@|$USER|g" -e "s|@DIR@|$DIR|g" -e "s|@PY@|$PY|g" "$DIR/festflow-sensor.service" \
  | sudo tee /etc/systemd/system/festflow-sensor.service >/dev/null
sudo systemctl daemon-reload

# Aplicația primește cadrele radar pe loc (/stream). Cu economia de energie a Wi-Fi-ului pornită,
# Pi-ul le trimite în rafale, cu pauze de până la 1,5 s. O oprim acum și la fiecare conectare.
printf '[connection]\nwifi.powersave = 2\n' | sudo tee /etc/NetworkManager/conf.d/festflow-wifi.conf >/dev/null
sudo nmcli general reload conf 2>/dev/null || true      # citește setarea fără să rupă conexiunea
sudo iw dev wlan0 set power_save off 2>/dev/null || true

# deploy.sh repornește serviciul de pe laptop, unde nu se poate scrie parola.
# Regula permite fără parolă doar pornirea, oprirea și repornirea acestui serviciu.
SYSTEMCTL=$(command -v systemctl)
RULE=$(mktemp)
printf '%s ALL=(root) NOPASSWD: %s start festflow-sensor, %s stop festflow-sensor, %s restart festflow-sensor\n' \
  "$USER" "$SYSTEMCTL" "$SYSTEMCTL" "$SYSTEMCTL" > "$RULE"
sudo visudo -cqf "$RULE"                 # o regulă greșită ar bloca tot sudo-ul, deci se verifică întâi
sudo install -m 0440 -o root -g root "$RULE" /etc/sudoers.d/festflow-sensor
rm -f "$RULE"

sudo systemctl enable --now festflow-sensor
sudo systemctl restart festflow-sensor
echo "Pornit. Jurnal:  journalctl -u festflow-sensor -f"
echo "Cheia, mai târziu:  sudo grep FESTFLOW_KEY $ENV_FILE"
echo "Oprire:          sudo systemctl disable --now festflow-sensor"
