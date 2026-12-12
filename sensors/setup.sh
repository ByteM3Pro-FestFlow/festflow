#!/usr/bin/env bash
# Pregătirea Pi-ului, o singură dată:  bash setup.sh   apoi repornește Pi-ul.
# Pornește I2C și portul serial, dă radarului UART-ul complet (oprește Bluetooth-ul
# Pi-ului) și instalează pachetele Python în ~/festflow-sensor-env.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$HOME/festflow-sensor-env"

echo "== I2C și portul serial, fără consolă de login pe el =="
sudo raspi-config nonint do_i2c 0
sudo raspi-config nonint do_serial_cons 1
sudo raspi-config nonint do_serial_hw 0

echo "== UART complet (PL011) pe GPIO 14/15, pentru cei 256000 baud ai radarului =="
CFG=/boot/firmware/config.txt
[ -f "$CFG" ] || CFG=/boot/config.txt
if ! grep -q '^dtoverlay=disable-bt' "$CFG"; then
  printf '\n[all]\ndtoverlay=disable-bt\n' | sudo tee -a "$CFG" >/dev/null
  echo "Adăugat dtoverlay=disable-bt în $CFG"
fi
sudo systemctl disable hciuart 2>/dev/null || true

echo "== Acces serial și I2C pentru $USER =="
sudo usermod -aG dialout,i2c "$USER"

echo "== Pachete Python =="
sudo apt-get update
sudo apt-get install -y python3-venv python3-serial i2c-tools
python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install -r "$DIR/requirements.txt"

echo
echo "Gata. Repornește Pi-ul:  sudo reboot"
echo "Apoi verifică cablajul:  $VENV/bin/python $DIR/festflow_sensor.py --check"
