![Kotha AI — AI that picks up your WhatsApp calls](docs/banner.png)

# Kotha AI · কথা

**AI that picks up your WhatsApp calls** — Bangla + English.

An AI that **answers WhatsApp voice calls** for a business — in natural Bangla by default,
switching to English when the caller speaks English. Built with
[Pipecat](https://github.com/pipecat-ai/pipecat) + **Gemini Live** (native audio) and the
**WhatsApp Cloud API Calling** feature. Runs 24/7 on a **free Oracle Cloud** VM.

Made for [Travel Team Ltd.](https://www.travelteam.bd) (travel & visa agency, Dhaka). The prompt
and `knowledge.json` are Travel Team's — replace them with your own business data.

```
Caller taps 📞 in WhatsApp
  → Meta sends a "calls" webhook ──► https://<your-host>/whatsapp  (Caddy, free HTTPS)
  → bot.py pre-accepts + accepts the call (WebRTC audio, UDP)
  → Gemini Live listens and speaks; Smart Turn v3 decides when the caller has finished
  → save_lead tool records what the caller wants (optional Supabase table)
```

## Features
- Bangla-first greeting, auto-switch to English, short natural replies (`prompt.py`)
- Answers only from your data (`knowledge.json`) — never invents prices
- Smart Turn v3 turn detection (23 languages incl. Bengali) or Gemini's own VAD (`TURN_MODE`)
- 3-minute call limit, polite wrap-up, ends calls on abusive language (+ WhatsApp warning text)
- Lead capture tool (`save_lead`) → Supabase (optional)
- **Self-healing**: a 10-minute health check re-registers a disconnected number, re-subscribes the
  app, restarts the bot, and logs to `~/callbot/health.log`
- Fixes for current Meta payloads (`wa_compat.py`): BSUID callers (`from_user_id`), error objects
  without `href`, and **de-duplication** of call events delivered twice
- Browser test page — talk to the bot without WhatsApp

## What you need (all free)
| Item | Where |
|---|---|
| Linux VM with a public IP (1 GB RAM works; more is better) | Oracle Cloud Always Free (E2.1.Micro or Ampere A1) |
| Gemini API key | https://aistudio.google.com/apikey |
| Meta app with WhatsApp product + a **Cloud-API-only** number | https://developers.facebook.com |
| Calling eligibility | Meta requires a messaging limit of **≥ 2,000/day** for real numbers (test numbers are exempt) |

> A number used in the WhatsApp Business **app** (coexistence) cannot take API calls.

## 1. Create the server
1. Oracle Cloud → Compute → Create instance → **Ubuntu 24.04**, shape **VM.Standard.A1.Flex**
   (2 OCPU / 12 GB) or **VM.Standard.E2.1.Micro**. Assign a public IPv4, download the SSH key.
2. Networking → your VCN → Security List → **Add ingress rules**:
   - TCP `80` and `443` from `0.0.0.0/0`
   - UDP `32768-60999` from `0.0.0.0/0` (call audio)

## 2. Install
```bash
ssh -i <key> ubuntu@<server-ip>
git clone https://github.com/Rai-Soul/kotha-ai.git && cd kotha-ai
bash setup.sh                 # swap, Python 3.12 (uv), packages, firewall, Caddy, services
nano ~/callbot/.env           # fill the values (see .env.example)
sudo systemctl restart callbot && sudo systemctl start callbot-health.timer
```
`setup.sh` prints your webhook URL, e.g. `https://84-12-151-237.sslip.io/whatsapp`
(set `CALLBOT_HOST=your.domain` before running it to use your own domain).

## 3. Connect WhatsApp (Meta)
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

## 4. Test in the browser (no WhatsApp)
```bash
ssh -i <key> -L 7860:127.0.0.1:7860 ubuntu@<server-ip>
```
Open http://localhost:7860/client and talk.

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

## Files
| File | Purpose |
|---|---|
| `bot.py` | Pipecat app: WhatsApp transport, Gemini Live, tools, call timer |
| `prompt.py` | System prompt built from `knowledge.json` |
| `wa_compat.py` | Compatibility patches for current Meta call webhooks |
| `healthcheck.sh` + `deploy/callbot-health.*` | 10-minute self-check |
| `deploy/callbot.service` | systemd unit |
| `deploy/Caddyfile` | HTTPS reverse proxy |
| `docs/supabase.sql` | Optional lead table |

## License
[MIT](LICENSE) © 2026 MD Raisul Asad Ridoy (Travel Team Ltd.)
