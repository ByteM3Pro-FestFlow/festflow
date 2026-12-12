#!/bin/zsh
# Face o poză PNG a unei planșe HTML, cu Chrome fără fereastră, la densitate dublă.
# Folosire: kit/shot.sh planse/ceva.html [poze/ceva.png]
# Mărimea se ia din <meta name="shot" content="LĂȚIMExÎNĂLȚIME"> din pagină (în px CSS).
set -e
html="${1:A}"
out="${2:-${html:r}.png}"
out="${out:A}"
size=$(grep -o 'name="shot" content="[0-9]*x[0-9]*"' "$html" | grep -o '[0-9]*x[0-9]*' | head -1)
[[ -z "$size" ]] && { echo "Lipsește <meta name=\"shot\" content=\"LxÎ\"> în $html" >&2; exit 1; }
profile=$(mktemp -d)
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --hide-scrollbars --no-first-run --no-default-browser-check \
  --allow-file-access-from-files --user-data-dir="$profile" \
  --force-device-scale-factor=2 --window-size="${size/x/,}" --virtual-time-budget=3000 \
  --screenshot="$out" "file://$html" >/dev/null 2>&1
rm -rf "$profile"
echo "$out (${size})"
