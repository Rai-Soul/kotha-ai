#!/usr/bin/env bash
# Kotha AI call bot self-check (runs every 10 min via callbot-health.timer).
# Auto-fixes: bot not subscribed to the WhatsApp account, service stopped.
# Read status: cat ~/callbot/health.log | tail
set -u
cd "$(dirname "$0")"
# Read only the values we need from .env (sourcing it with bash breaks on values with spaces,
# e.g. FOLLOWUP_MESSAGE=Thanks for calling ...). Strips inline "  # comments" and quotes.
envget() {
  grep -E "^$1=" .env 2>/dev/null | tail -n 1 | cut -d= -f2- \
    | sed -E 's/[[:space:]]+#.*$//; s/^[[:space:]]+//; s/[[:space:]]+$//; s/^"(.*)"$/\1/; s/^'"'"'(.*)'"'"'$/\1/'
}
WHATSAPP_TOKEN=$(envget WHATSAPP_TOKEN)
WHATSAPP_PHONE_NUMBER_ID=$(envget WHATSAPP_PHONE_NUMBER_ID)
WHATSAPP_WABA_ID=$(envget WHATSAPP_WABA_ID)
WHATSAPP_PIN=$(envget WHATSAPP_PIN)
META_APP_ID=$(envget META_APP_ID)
G=https://graph.facebook.com/v23.0
A="Authorization: Bearer $WHATSAPP_TOKEN"
PID="$WHATSAPP_PHONE_NUMBER_ID"
WABA="${WHATSAPP_WABA_ID:?set WHATSAPP_WABA_ID in .env}"
APP_ID="${META_APP_ID:?set META_APP_ID in .env}"
out=()

# 1. Token valid?
info=$(curl -s "$G/$PID?fields=display_phone_number" -H "$A")
if echo "$info" | grep -q '"error"'; then out+=("TOKEN=BAD"); else out+=("token=ok"); fi

# 1b. Number still registered? (it got signed off once and calls stuck on "Connecting")
if curl -s "$G/$PID?fields=status" -H "$A" | grep -q '"status":"DISCONNECTED"'; then
  curl -s -X POST "$G/$PID/register" -H "$A" -d messaging_product=whatsapp -d "pin=${WHATSAPP_PIN:?set WHATSAPP_PIN in .env}" >/dev/null && out+=("number=REREGISTERED")
else
  out+=("number=connected")
fi

# 2. WABA id (from phone number) + our app subscribed?
[ -z "$WABA" ] && WABA=$(curl -s "$G/$PID?fields=whatsapp_business_account" -H "$A" | grep -o '"whatsapp_business_account":{"id":"[0-9]*' | grep -o '[0-9]*$')
subs=$(curl -s "$G/$WABA/subscribed_apps" -H "$A")
if echo "$subs" | grep -q "\"id\":\"$APP_ID\""; then
  out+=("subscribed=ok")
else
  curl -s -X POST "$G/$WABA/subscribed_apps" -H "$A" >/dev/null && out+=("subscribed=FIXED")
fi
echo "$subs" | grep -q override_callback_uri && out+=("WARN=other-app-redirects-calls")

# 3. Calling enabled?
if curl -s "$G/$PID/settings" -H "$A" | grep -q '"status":"ENABLED"'; then out+=("calling=on"); else out+=("CALLING=OFF"); fi

# 4. Service running?
if systemctl is-active --quiet callbot; then out+=("bot=running"); else sudo systemctl restart callbot; out+=("bot=RESTARTED"); fi

echo "$(date -u +%F' '%H:%MZ) ${out[*]}" >> health.log
tail -n 500 health.log > health.log.tmp && mv health.log.tmp health.log
