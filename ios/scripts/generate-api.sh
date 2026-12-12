#!/bin/bash
# Generează clientul API din contracts/openapi.yaml.
#   scripts/generate-api.sh          rescrie codul generat
#   scripts/generate-api.sh --check  verifică doar dacă este la zi cu contractul
set -euo pipefail
cd "$(dirname "$0")/.."

tool=Tools/APIGenerator
output=Packages/APIClient/Sources/APIClient/Generated
target=$output
if [[ "${1:-}" == "--check" ]]; then
    target=$(mktemp -d)
    trap 'rm -rf "$target"' EXIT
fi

swift run --package-path "$tool" swift-openapi-generator generate ../contracts/openapi.yaml \
    --config "$tool/openapi-generator-config.yaml" \
    --output-directory "$target"

if [[ "$target" != "$output" ]]; then
    diff -r "$output" "$target" || { echo "Clientul nu e la zi: rulează scripts/generate-api.sh"; exit 1; }
    echo "Clientul este la zi cu contractul."
fi
