#!/usr/bin/env bash
# Prints the Caddyfile for this bot. Used by setup.sh; changes nothing itself.
#   make-caddyfile.sh TEMPLATE CURRENT HOST ORIGIN
# HOST and ORIGIN may be empty: the values already in CURRENT are kept.
# Exit 3 = CURRENT has something setup.sh didn't write (another site, your own edits): leave it alone.
set -euo pipefail
TEMPLATE="$1" CURRENT="$2" HOST="$3" ORIGIN="${4%/}"
PLACEHOLDER="https://www.your-website.example"

if [ -s "$CURRENT" ] && ! grep -q '/usr/share/caddy' "$CURRENT"; then  # that path = Caddy's own welcome page
  body=$(sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//; /^(#|$)/d' "$CURRENT")
  host_line='^[A-Za-z0-9.-]+ \{$'
  extra=$(grep -vE "$host_line" <<<"$body" | grep -vxE \
    'handle /whatsapp\* \{|handle /api/offer\* \{|handle @webcall \{|@webcall \{|path /api/offer\*|header Origin [^ ]+|reverse_proxy 127\.0\.0\.1:7860|respond 404|\}' || true)
  hosts=$(grep -cE "$host_line" <<<"$body" || true)
  # "@webcall {" doesn't match host_line because of the @.
  if [ -n "$extra" ] || [ "$hosts" != 1 ]; then exit 3; fi
  [ -n "$HOST" ] || HOST=$(grep -E "$host_line" <<<"$body" | cut -d' ' -f1)
  [ -n "$ORIGIN" ] || ORIGIN=$(sed -nE 's/^header Origin ([^ ]+)$/\1/p' <<<"$body" | head -n 1)
fi
[ -n "$HOST" ] || { echo "make-caddyfile.sh: no host" >&2; exit 2; }
case "$HOST$ORIGIN" in *[!A-Za-z0-9.:/-]*) echo "make-caddyfile.sh: unexpected character in host or origin" >&2; exit 2 ;; esac
sed -e "s#callbot.example.com#$HOST#" -e "s#$PLACEHOLDER#${ORIGIN:-$PLACEHOLDER}#" "$TEMPLATE"
