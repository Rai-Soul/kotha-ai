<p align="center">
  <img src="docs/banner.png" alt="Kotha AI — AI that picks up your WhatsApp calls" width="100%">
</p>

<h1 align="center">Kotha AI · কথা</h1>

<p align="center">
  <b>Open-source AI receptionist that answers your WhatsApp Business calls</b><br>
  Natural Bangla + English · self-hosted · runs on free cloud · MIT
</p>

<p align="center">
  <a href="https://github.com/Rai-Soul/kotha-ai/actions/workflows/ci.yml"><img src="https://github.com/Rai-Soul/kotha-ai/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-25D366" alt="MIT"></a>
  <img src="https://img.shields.io/badge/python-3.12-3776AB" alt="Python 3.12">
  <a href="https://github.com/pipecat-ai/pipecat"><img src="https://img.shields.io/badge/Pipecat-1.19-6E56CF" alt="Pipecat"></a>
  <img src="https://img.shields.io/badge/Gemini-Live-4285F4" alt="Gemini Live">
  <a href="https://github.com/Rai-Soul/kotha-ai/stargazers"><img src="https://img.shields.io/github/stars/Rai-Soul/kotha-ai?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#use-it-for-your-business">Your business</a> ·
  <a href="#integrations">Integrations</a> ·
  <a href="#roadmap">Roadmap</a> ·
  <a href="#support-the-project">Support</a>
</p>

---

A customer taps 📞 in WhatsApp → **Kotha AI picks up in a second**, greets them in Bangla,
switches to English if they speak English, answers from *your* price list, takes their details,
and pings you on Telegram. No call centre, no per-minute platform fees, no app to install.

Built for [Travel Team Ltd.](https://www.travelteam.bd) (travel & visa agency, Dhaka) and
running on its real WhatsApp line. Open-sourced so any business can do the same.

## Why Kotha AI
| | Kotha AI | Typical hosted voice-agent platforms |
|---|---|---|
| Cost to run | **Free**: Oracle Always Free VM + Gemini free tier | Per-minute fees + subscription |
| Bangla (বাংলা) | **Native**, Dhaka-style spoken Bangla, auto-switch to English | Usually English-first |
| Your data | **Self-hosted**: calls, leads and logs stay on your server | Stored by the vendor |
| WhatsApp calling | **Direct** WhatsApp Cloud API Calling | Often phone numbers / SIP only |
| Code | **MIT**, ~700 lines of Python you can read in an hour | Closed |

## Features
**Conversation**
- 🗣️ Speech-to-speech with **Gemini Live** (native audio, natural voice, 8+ voices)
- 🇧🇩 **Strict Bangla-first** rule (Bangla with English words stays Bangla; English only for real English speakers; never Hindi/Urdu)
- 🔇 **Background-noise filter** (RNNoise) + stricter voice detection, so horns, TV and coughs don't cut the bot off
- ⏱️ **Smart Turn v3** turn detection (knows when a Bangla sentence is really finished) or Gemini VAD
- 🙋 Barge-in: stop talking the moment the caller interrupts
- 🕘 Knows the local day and time, so it can say "we're closed now, the team will call you back"

**Business**
- 📚 Answers **only** from your data (`knowledge.json`), never invents prices
- 🧩 **Any business**: swap in your own prompt and knowledge file, no code changes
- 📝 Lead capture tool (name, need, date, people) with custom categories
- 📞 Call length limit with a polite wrap-up; handles abusive callers (warns, **really hangs up** the WhatsApp call, sends a WhatsApp warning)
- 💬 Optional WhatsApp follow-up message after each call

**Website calls** (new)
- 🌐 One `<script>` tag adds an **AI CALL** button to any website: visitors talk to the same bot in the browser
- 🧭 The bot can **open pages of your site** during the call ("I can take you to the booking page, shall I?"), and the call keeps going
- 🔴 Call panel folds into a red **ON CALL** button; leads from logged-in visitors come with their phone number

**Integrations** (all optional, all free)
- 🔔 **Telegram** alert for every new lead
- 🔗 **Webhook** on every lead and call → n8n, Make, Zapier, Google Sheets, your CRM
- 🗄️ Supabase table for leads
- 📒 JSON-lines call log (`calls.jsonl`)

**Operations**
- 🩺 **Self-healing** health check every 10 minutes: re-registers a disconnected number,
  re-subscribes the app, restarts the bot
- 🧯 Fixes for real-world Meta payloads (`wa_compat.py`): BSUID callers, odd error objects,
  **duplicate call events**, fresh ICE checks + public-IP candidate for calls that connect with no audio
- 🐳 Docker Compose with automatic HTTPS (Caddy), or a one-shot `setup.sh`
- 🌐 Browser test page: talk to the bot without WhatsApp

## How it works
```
Caller taps 📞 in WhatsApp
  → Meta sends a "calls" webhook ──► https://<your-host>/whatsapp   (Caddy, free HTTPS)
  → bot.py accepts the call (WebRTC audio over UDP)
  → Gemini Live listens and speaks; Smart Turn v3 decides when the caller has finished
  → save_lead → Supabase / webhook / Telegram;  call summary → calls.jsonl

Visitor taps AI CALL on your website (web/kotha-call.js)
  → POST https://<your-host>/api/offer  (WebRTC, same bot)
  → bot can send "open this page" over the call's data channel → your site opens it
```

## Quick start
Two ways to run it. Both need the WhatsApp setup in [Connect WhatsApp](#connect-whatsapp-meta).

**First, get your own Gemini key (free).** This repo contains no key, and the bot won't start without yours:
1. Open https://aistudio.google.com/apikey and sign in with your Google account.
2. Press **Create API key** and copy it.
3. Paste it into `.env` as `GEMINI_API_KEY=...`. Keep `.env` private and never commit it.

The free limits belong to your own Google account, so nobody else's calls use them.

**Docker** (any Linux server with a public IP; the Docker setup is new, so please report any problems)
```bash
git clone https://github.com/Rai-Soul/kotha-ai.git && cd kotha-ai
cp .env.example .env && nano .env            # GEMINI_API_KEY + WhatsApp values
CALLBOT_HOST=your.domain docker compose up -d   # or <ip-with-dashes>.sslip.io
```
Open TCP 80/443 and UDP 32768-60999. Your webhook URL is `https://your.domain/whatsapp`.

**One script on a free Oracle VM**: see [the steps below](#install-on-a-free-oracle-vm-setupsh).

## What you need (all free)
| Item | Where |
|---|---|
| Linux VM with a public IP (1 GB RAM works; more is better) | Oracle Cloud Always Free (E2.1.Micro or Ampere A1) |
| Your own Gemini API key | https://aistudio.google.com/apikey |
| Meta app with WhatsApp product + a **Cloud-API-only** number | https://developers.facebook.com |
| Calling eligibility | Meta requires a messaging limit of **≥ 2,000/day** for real numbers (test numbers are exempt) |

> A number used in the WhatsApp Business **app** (coexistence) cannot take API calls.

## Install on a free Oracle VM (setup.sh)

### 1. Create the server
1. Oracle Cloud → Compute → Create instance → **Ubuntu 24.04**, shape **VM.Standard.A1.Flex**
   (2 OCPU / 12 GB) or **VM.Standard.E2.1.Micro**. Assign a public IPv4, download the SSH key.
2. Networking → your VCN → Security List → **Add ingress rules**:
   - TCP `80` and `443` from `0.0.0.0/0`
   - UDP `32768-60999` from `0.0.0.0/0` (call audio)

### 2. Install
```bash
ssh -i <key> ubuntu@<server-ip>
git clone https://github.com/Rai-Soul/kotha-ai.git && cd kotha-ai
bash setup.sh                 # swap, Python 3.12 (uv), packages, firewall, Caddy, services
nano ~/callbot/.env           # fill the values (see .env.example)
sudo systemctl restart callbot && sudo systemctl start callbot-health.timer
```
`setup.sh` prints your webhook URL, e.g. `https://203-0-113-10.sslip.io/whatsapp`
(set `CALLBOT_HOST=your.domain` before running it to use your own domain).

**Update later:** `git pull && bash setup.sh`. It keeps your `.env` and your Caddy host, and adds the website lock
from `WEB_ORIGIN`. If your Caddyfile has other sites or your own edits, it leaves the file alone and tells you.
It also stops, without changing anything, if `~/callbot` holds a different bot.

## Connect WhatsApp (Meta)
1. **Permanent token**: Business Settings → Users → System users → add (Admin) → Assign assets:
   your app + WhatsApp account (full control) → **Generate token** → expiry **Never** → permissions
   `whatsapp_business_messaging`, `whatsapp_business_management` → put it in `WHATSAPP_TOKEN`.
2. **Webhook**: Meta app → WhatsApp → Configuration → Callback URL = your webhook URL,
   Verify token = `WHATSAPP_WEBHOOK_VERIFICATION_TOKEN` → Verify and save → subscribe the
   **`calls`** field.
3. **Subscribe the app to your WhatsApp account** (on the server):
   ```bash
   cd ~/callbot && set -a && . ./.env
   curl -X POST "https://graph.facebook.com/v23.0/$WHATSAPP_WABA_ID/subscribed_apps" -H "Authorization: Bearer $WHATSAPP_TOKEN"
   ```
4. **Enable calling** on the number:
   ```bash
   curl -X POST "https://graph.facebook.com/v23.0/$WHATSAPP_PHONE_NUMBER_ID/settings" \
     -H "Authorization: Bearer $WHATSAPP_TOKEN" -H "Content-Type: application/json" \
     -d '{"calling":{"status":"ENABLED","call_icon_visibility":"DEFAULT"}}'
   ```
5. Call the number from WhatsApp. 🎉

> Only subscribe your app to the WhatsApp account that owns the number. If the number shows up
> under two accounts, Meta sends every call twice (the bot ignores duplicates, but keep it clean).

## Test in the browser (no WhatsApp)
```bash
ssh -i <key> -L 7860:127.0.0.1:7860 ubuntu@<server-ip>
```
Open http://localhost:7860/client and talk.

## Website calls (AI CALL button)
Visitors can call your bot from your website, no WhatsApp needed. Add one line before `</body>`
(served free from jsDelivr, or copy `web/kotha-call.js` to your own site):
```html
<script src="https://cdn.jsdelivr.net/gh/Rai-Soul/kotha-ai@main/web/kotha-call.js"
        data-server="https://your.domain" data-label="AI CALL" defer></script>
```
`data-server` is your bot's host (the one in your Caddyfile). Website calls are **off until you set
`WEB_ORIGIN`** to your site (e.g. `https://www.your-site.com`): Caddy then lets only pages on that site
start a call. Put `WEB_ORIGIN` in `.env`, then run `bash setup.sh` again (or `docker compose up -d` for Docker).
`MAX_WEB_CALLS` (default 3 at once) and `WEB_CALLS_PER_HOUR` (default 30) keep strangers from using up
your Gemini quota; they count every browser call, the `/client` test page included. Try it with `web/demo.html` (serve it from your `WEB_ORIGIN`).

**Let the bot open pages.** List them in your knowledge file; the bot offers them when they
fit the conversation and opens one after the caller says yes:
```json
"website": {
  "url": "https://sunrisedental.example",
  "pages": [
    {"id": "prices", "path": "/prices", "title": "Treatment prices"},
    {"id": "book", "path": "/book", "title": "Book an appointment", "about": "pick a date and time"}
  ]
}
```
Only paths on your own site are opened. React / Vue / Svelte sites: add `data-navigate="spa"`
(the page changes in place and the call keeps going). Other sites open the page in a new tab, so
the call isn't cut. Or handle it yourself:
```js
window.addEventListener('kotha:navigate', (e) => { e.preventDefault(); router.push(e.detail.path); });
```
**Know who's calling.** For logged-in visitors, call `KothaCall.identify({ name, phone })`; the
lead then has their number, and the bot won't ask for their name again.

## Operate
| Task | Command |
|---|---|
| Status / health | `systemctl is-active callbot` · `tail -5 ~/callbot/health.log` |
| Live logs | `sudo journalctl -u callbot -f` |
| Call errors only | `sudo journalctl -u callbot --since "10 min ago" \| grep -E "ERROR\|whatsapp.client"` |
| Change voice | `GEMINI_VOICE=Kore` in `.env` → `sudo systemctl restart callbot` |
| Turn detection | `TURN_MODE=smart` or `gemini` in `.env` → restart |

## Troubleshooting
| Symptom | Cause → fix |
|---|---|
| `Authentication Error, code 190` | Token expired → System User token with expiry **Never** |
| Call stuck on "Connecting", nothing in logs | Number **DISCONNECTED** → `POST /{phone_id}/register` (health check does this) |
| Rings, no audio, `media_update_failed` | Call answered twice (duplicate webhooks) or UDP blocked → check subscriptions and both firewalls |
| `422 Validation error` | New Meta payload shape → see `wa_compat.py` |
| "Calling cannot be enabled" (138015) | Messaging limit below 2,000/day → verify business, add payment method, grow volume |
| Bot slow to answer | Lower `GEMINI_SILENCE_MS`, or use `TURN_MODE=smart`; a bigger VM (Ampere A1) helps |
| Bot stops talking when there's noise | Keep `NOISE_FILTER=rnnoise`; raise `VAD_CONFIDENCE` / `VAD_START_SECS` |
| Bot answers in English to Bangla callers | Keep `LANGUAGE_RULE=bangla` (default) |
| First call after a pause has no audio, redial works | Set `PUBLIC_IP` in `.env`; `ICE_LOG_LEVEL=INFO` shows the ICE checks in the log |
| Bot stops with "GEMINI_API_KEY is empty" | Put your own key in `.env` ([how](#quick-start)), then restart |
| Trouble with the new voice model | Set `GEMINI_LIVE_MODEL=models/gemini-3.8-live` in `.env` (the previous model) and restart |
| Website button: "Could not connect" | `/api/offer` not proxied → set `WEB_ORIGIN` in `.env` and run `setup.sh` again (see `deploy/Caddyfile`) |


## Use it for your business
No code changes. Copy the two example files and edit them:
```bash
cp examples/prompt.example.md my-prompt.md          # how the bot talks + rules
cp examples/knowledge.example.json my-data.json     # your services, prices, hours, FAQ
```
```ini
# .env
PROMPT_FILE=my-prompt.md
KNOWLEDGE_FILE=my-data.json
BUSINESS_NAME=Sunrise Dental Clinic
LEAD_PRODUCTS=checkup,scaling,filling,braces
GEMINI_VOICE=Kore
```
`{business}` and `{knowledge}` in the prompt file are filled in automatically. Clinics,
restaurants, schools, shops, real estate, service centres: anything that gets phone calls.

## Integrations
| `.env` | What you get |
|---|---|
| `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` | Instant Telegram message for every lead |
| `WEBHOOK_URL` | `POST` JSON for each lead and each finished call |
| `FOLLOWUP_MESSAGE` | WhatsApp text to the caller after a call with a lead, e.g. `Thanks for calling {business}! We noted: {summary}` |
| `CALL_LOG` | Path of the JSON-lines call log (default `calls.jsonl`, `off` to disable) |
| `SUPABASE_URL` + `SUPABASE_PUBLISHABLE_KEY` | Leads saved to a Supabase table (`docs/supabase.sql`) |

Webhook payload when a call ends:
```json
{"event": "call_ended", "source": "kotha-ai", "caller": "8801XXXXXXXXX",
 "started_at": "2026-12-06T21:19:38+06:00", "duration_sec": 74, "end_reason": "done",
 "leads": [{"product": "visa", "summary": "Thailand tourist visa, 2 people, January", "customer_name": "Rahim"}]}
```

## Files
| File | Purpose |
|---|---|
| `bot.py` | Pipecat app: WhatsApp transport, Gemini Live, tools, call timer |
| `prompt.py` | System prompt (Travel Team default, or your `PROMPT_FILE`) |
| `integrations.py` | Webhook, Telegram, call log, follow-up, local time |
| `wa_compat.py` | Compatibility patches for current Meta call webhooks, ICE fixes |
| `web/kotha-call.js` · `web/demo.html` | Website call button (drop-in script) and a demo page |
| `examples/` | Prompt + knowledge templates for your own business |
| `setup.sh` · `deploy/` | One-shot installer, systemd units, Caddyfile |
| `Dockerfile` · `docker-compose.yml` | Container setup with automatic HTTPS |
| `healthcheck.sh` | 10-minute self-check and auto-repair |
| `docs/supabase.sql` | Optional lead table |

## Roadmap
- [x] WhatsApp Cloud API calling (inbound)
- [x] Bangla + English, Smart Turn v3
- [x] Self-healing health check
- [x] Webhook, Telegram alerts, call log, follow-up message
- [x] Any-business prompt + knowledge files
- [x] Docker Compose
- [x] Website calls with page navigation (`web/kotha-call.js`)
- [x] Background-noise filter, real hang-up, strict Bangla rule
- [ ] Full call transcripts (caller + bot) in the call log
- [ ] Call recording (opt-in, with consent message)
- [ ] Outbound calls (call back a lead)
- [ ] Simple web dashboard for calls and leads
- [ ] More language presets (Hindi, Urdu, Arabic, Indonesian ...)
- [ ] Google Sheets integration without a webhook tool
- [ ] Knowledge from a website URL or PDF

Want one of these? 👍 the issue, or pick it up: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Contributing
PRs welcome, especially examples for new business types and languages.
Start with issues labelled [`good first issue`](https://github.com/Rai-Soul/kotha-ai/labels/good%20first%20issue).
Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Support the project
Kotha AI is free and MIT-licensed. If it saves you a receptionist's salary:
- ⭐ **Star the repo**: it helps others find it
- 💚 **Sponsor**: use the **Sponsor** button at the top of the repo
- 🛠️ **Hire me to set it up for your business** (WhatsApp, Meta approval, custom prompt, your data):
  [message on WhatsApp](https://wa.me/8801407121121?text=Kotha%20AI%20-%20I%20want%20it%20set%20up%20for%20my%20business)

## Star history
[![Star History Chart](https://api.star-history.com/svg?repos=Rai-Soul/kotha-ai&type=Date)](https://star-history.com/#Rai-Soul/kotha-ai&Date)

## License
[MIT](LICENSE) © 2026 MD Raisul Asad Ridoy (Travel Team Ltd.)
