#!/usr/bin/env bash
# Verifică tot contractul. Rulează din orice director:
#     contracts/scripts/check.sh
# Are nevoie de `uv` și de `npx` (Node 20+).
set -euo pipefail
cd "$(dirname "$0")/.."
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

echo "== Scheme, exemple, unelte MCP"
uv run scripts/build.py --check

echo "== OpenAPI (Redocly)"
npx --yes @redocly/cli@2 lint openapi.yaml

echo "== Client TypeScript (openapi-typescript)"
npx --yes openapi-typescript@7 openapi.yaml -o "$out/schema.d.ts"
npx --yes -p typescript@5 tsc --noEmit --strict "$out/schema.d.ts"
echo "OK: $(wc -l < "$out/schema.d.ts" | tr -d ' ') linii de tipuri"
