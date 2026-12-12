#!/usr/bin/env bash
# Pune pe server tokenul tunelului din panoul Cloudflare și pornește conectorul.
#   infra/cloudflared/install-token.sh -p <port> <user>@<server>
# Cere tokenul la tastatură, fără să-l afișeze; merge lipită și toată comanda de
# instalare din panou. Tokenul nu apare în argumente sau în istoricul shell-ului.
set -euo pipefail
[ $# -gt 0 ] || { echo "Folosire: $0 [opțiuni ssh] user@server" >&2; exit 2; }

read -rsp "Lipește tokenul tunelului și apasă Enter (nu se afișează): " line
echo
token=$(printf '%s' "$line" | grep -oE 'eyJ[A-Za-z0-9+/_=-]{80,}' | head -n 1 || true)
[ -n "$token" ] || { echo "Nu am găsit un token de tunel în textul lipit." >&2; exit 1; }

printf '%s' "$token" | ssh "$@" '
  set -eu
  umask 077
  mkdir -p ~/.config/cloudflared
  cat > ~/.config/cloudflared/festflow.token
  chmod 600 ~/.config/cloudflared/festflow.token
  systemctl --user restart cloudflared-festflow.service
  sleep 4
  systemctl --user is-active cloudflared-festflow.service
'
echo "Token instalat."
