#!/usr/bin/env bash
# Pe Pi, o singură dată:  bash network.sh
#
# 1. Arată numele sub care e găsit Pi-ul (<nume>.local). PI_NAME=alt-nume bash network.sh îl schimbă.
# 2. Salvează hotspotul telefonului ca rețea de rezervă, cu prioritate mai mică decât
#    Wi-Fi-ul principal: Pi-ul trece pe el când nu găsește altă rețea cunoscută.
#    Parola ajunge doar în NetworkManager, pe Pi (citită doar de root), nu în repo.
set -euo pipefail
NAME="${PI_NAME:-$(hostname)}"

if [ "$(hostname)" != "$NAME" ]; then
  sudo raspi-config nonint do_hostname "$NAME"
  echo "Numele Pi-ului devine $NAME (adresa $NAME.local) după repornire."
else
  echo "Pi-ul se găsește ca $NAME.local."
fi

echo
echo "Rețelele Wi-Fi salvate acum (prioritate mai mare = preferată):"
nmcli -f NAME,TYPE,AUTOCONNECT-PRIORITY connection show | awk 'NR == 1 || /wifi/'
echo
read -rp "Numele hotspotului telefonului (Enter = sari peste): " SSID
if [ -n "$SSID" ]; then
  read -rsp "Parola hotspotului: " PSK
  echo
  sudo nmcli connection delete festflow-hotspot >/dev/null 2>&1 || true
  sudo nmcli connection add type wifi ifname wlan0 con-name festflow-hotspot ssid "$SSID" \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PSK" \
    connection.autoconnect yes connection.autoconnect-priority -10 >/dev/null
  echo "Salvat ca festflow-hotspot. Pi-ul îl folosește când nu găsește altă rețea cunoscută."
  echo "Ca să treacă pe el acum:  sudo nmcli connection up festflow-hotspot"
fi
[ "$(hostname)" = "$NAME" ] || echo "Repornește Pi-ul ca să ia numele nou:  sudo reboot"
