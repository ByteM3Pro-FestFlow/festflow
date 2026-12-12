#!/usr/bin/env sh
# Aduce la zi copia hărții din backend: backend/festflow/seed_data/demo-map.geojson.
# Backend-ul nu vede map/ în imaginea Docker, deci ține o copie identică; testul
# backend/tests/test_content.py pică dacă cele două diferă.
#
#   map/copiaza-in-backend.sh           copiază harta peste copia din backend
#   map/copiaza-in-backend.sh --check   doar verifică, fără să scrie (ieșire 1 dacă diferă)
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
original="$root/map/demo-map.geojson"
copy="$root/backend/festflow/seed_data/demo-map.geojson"

if cmp -s "$original" "$copy"; then
  echo "copia din backend este la zi"
  exit 0
fi
if [ "${1:-}" = "--check" ]; then
  echo "copia din backend diferă de map/demo-map.geojson: rulează map/copiaza-in-backend.sh" >&2
  exit 1
fi
cp "$original" "$copy"
echo "copiat: $copy"
