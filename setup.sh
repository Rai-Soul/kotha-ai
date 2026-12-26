#!/usr/bin/env bash
# One-shot installer for Ubuntu 22.04/24.04 (tested on Oracle Cloud Always Free).
# Usage: bash setup.sh        Safe to run again.
#        CALLBOT_HOST=bot.example.com WEB_ORIGIN=https://www.example.com bash setup.sh
#        (WEB_ORIGIN: your website, for the AI CALL button; it can also stand in ~/callbot/.env.
#        Leave it out to keep website calls off)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd -P)"
DIR="$HOME/callbot"

# Never overwrite a different bot that lives in the same folder.
if [ -f "$DIR/bot.py" ] && ! grep -q "Kotha AI" "$DIR/bot.py" && [ "${REPLACE_BOT:-}" != yes ]; then
  echo ">>> $DIR already holds a different bot, so nothing was changed."
  echo ">>> To replace it with Kotha AI:  REPLACE_BOT=yes bash setup.sh"
  exit 1
fi

# One value from .env, without inline "  # comments" and quotes.
envget() {
  { grep -E "^$1=" "$DIR/.env" 2>/dev/null || true; } | tail -n 1 | cut -d= -f2- \
    | sed -E 's/(^|[[:space:]])#.*$//; s/^[[:space:]]+//; s/[[:space:]]+$//; s/^"(.*)"$/\1/'
}

echo "== 1/6 Copy files to $DIR =="
mkdir -p "$DIR"
if [ "$SRC" != "$(cd "$DIR" && pwd -P)" ]; then
  cp -f "$SRC"/{bot.py,prompt.py,integrations.py,wa_compat.py,knowledge.json,requirements.txt,healthcheck.sh,.env.example} "$DIR"/
  cp -rf "$SRC"/examples "$DIR"/
fi
[ -f "$DIR/.env" ] || cp "$DIR/.env.example" "$DIR/.env"
chmod +x "$DIR/healthcheck.sh"

echo "== 2/6 Swap (helps 1 GB machines) =="
if ! swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "== 3/6 Python 3.12 + packages (uv) =="
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
cd "$DIR"
[ -d .venv ] || uv venv -p 3.12 .venv
uv pip install -p .venv/bin/python -r requirements.txt

echo "== 4/6 Firewall: HTTPS + UDP for call audio (saved across reboots) =="
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent >/dev/null
# At the top of the list: works with Oracle's default rules and with an empty list.
sudo iptables -C INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p tcp -m multiport --dports 80,443 -j ACCEPT
sudo iptables -C INPUT -p udp --dport 32768:60999 -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p udp --dport 32768:60999 -j ACCEPT
sudo netfilter-persistent save >/dev/null

echo "== 5/6 Caddy (free HTTPS reverse proxy) =="
if ! command -v caddy >/dev/null; then
  sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl >/dev/null
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update >/dev/null && sudo apt-get install -y caddy >/dev/null
fi
CADDYFILE=/etc/caddy/Caddyfile
ORIGIN="${WEB_ORIGIN:-$(envget WEB_ORIGIN)}"
HOST="${CALLBOT_HOST:-}"
if [ -z "$HOST" ] && [ ! -f "$CADDYFILE.callbot-done" ]; then
  IP=$(curl -fsS https://api.ipify.org) || { echo "Couldn't find this server's public IP. Run: CALLBOT_HOST=your.domain bash setup.sh"; exit 1; }
  HOST="${IP//./-}.sslip.io"
fi
NEW=$(mktemp)
rc=0
bash "$SRC/deploy/make-caddyfile.sh" "$SRC/deploy/Caddyfile" "$CADDYFILE" "$HOST" "$ORIGIN" > "$NEW" || rc=$?
if [ "$rc" = 3 ]; then
  echo "   $CADDYFILE has your own changes, so it was left as it is."
  echo "   Compare it with $SRC/deploy/Caddyfile: /api/offer must only accept your own website."
elif [ "$rc" != 0 ]; then
  exit "$rc"
elif ! caddy validate --config "$NEW" --adapter caddyfile >/dev/null 2>&1; then
  echo "   The new Caddyfile didn't pass Caddy's check, so $CADDYFILE was left as it is."
else
  if ! sudo cmp -s "$NEW" "$CADDYFILE"; then
    [ ! -f "$CADDYFILE" ] || sudo cp "$CADDYFILE" "$CADDYFILE.bak-$(date +%Y%m%d-%H%M%S)"
    sudo cp "$NEW" "$CADDYFILE" && sudo chmod 644 "$CADDYFILE"
    sudo systemctl reload caddy || sudo systemctl restart caddy
  fi
  sudo touch "$CADDYFILE.callbot-done"
  echo "   Webhook URL: https://$(grep -oE '^[A-Za-z0-9.-]+ \{' "$NEW" | cut -d' ' -f1)/whatsapp"
  if grep -q 'your-website.example$' "$NEW"; then
    echo "   Website calls: off. To turn them on, put WEB_ORIGIN=https://www.your-site.com in $DIR/.env and run setup.sh again."
  else
    echo "   Website calls allowed from: $(sed -nE 's/^[[:space:]]*header Origin //p' "$NEW")"
  fi
fi
rm -f "$NEW"

echo "== 6/6 Services (bot + 10-minute self-check) =="
sudo cp "$SRC"/deploy/callbot.service "$SRC"/deploy/callbot-health.service "$SRC"/deploy/callbot-health.timer /etc/systemd/system/
sudo sed -i "s#/home/ubuntu#$HOME#g; s#User=ubuntu#User=$USER#" /etc/systemd/system/callbot.service /etc/systemd/system/callbot-health.service
sudo systemctl daemon-reload
sudo systemctl enable callbot callbot-health.timer >/dev/null
if [ -z "$(envget GEMINI_API_KEY)" ] || [ -z "$(envget WHATSAPP_TOKEN)" ]; then
  echo; echo ">>> The bot needs your own keys. Free Gemini key: https://aistudio.google.com/apikey"
  echo ">>> Fill them in:  nano $DIR/.env   then:  sudo systemctl restart callbot && sudo systemctl start callbot-health.timer"
else
  sudo systemctl restart callbot && sudo systemctl start callbot-health.timer
  sleep 6; systemctl is-active callbot
fi
echo "Done."
