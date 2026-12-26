# Changelog

## Unreleased
**Security**
- Website calls are now **off until you set `WEB_ORIGIN`**: Caddy only proxies `/api/offer` for requests from
  your own site. If you use the AI CALL button, set `WEB_ORIGIN` in `.env`, then run `setup.sh` or `docker compose up -d` again.
- New limits `MAX_WEB_CALLS` (3 at once) and `WEB_CALLS_PER_HOUR` (30); calls over the limit are refused
  without opening a Gemini session.
- The page, name and phone a website sends are cleaned before they reach the prompt, the lead or Telegram.
- The limits now cover every browser call, and WhatsApp messages are only sent for real WhatsApp calls.
  A browser call that never connects is closed after 45 seconds.
- Pipecat 1.19.0 and newer minimum versions of three libraries, for their security fixes.

**Changed**
- Default voice model is now Gemini Live 1 (`models/gemini-live-1`). A `GEMINI_LIVE_MODEL` line already in your `.env` still wins.
- The bot stops with a clear message if `GEMINI_API_KEY` is empty: everyone uses their own free key.

**Fixes**
- `KNOWLEDGE_FILE`, `PUBLIC_IP` and the `ICE_*` settings in `.env` now work with `setup.sh` (they were read too late).
- `setup.sh`: updates the Caddyfile on servers that are already installed, reads `WEB_ORIGIN` from `.env`, works on
  servers with an empty firewall list, and never overwrites a different bot in `~/callbot` or a Caddyfile you changed.
- `web/kotha-call.js`: pressing End while the browser asks for the microphone now really cancels the call.
- `setup.sh` now copies `integrations.py` and `examples/` (a fresh install crashed on start).
- The call-limit timer stops when the caller hangs up early.
- `healthcheck.sh` no longer breaks on `.env` values with spaces (e.g. `FOLLOWUP_MESSAGE`).
- Docs use a reserved example address (`203-0-113-10.sslip.io`).
- CI runs unit tests (`tests/`) and validates the Caddyfile.

## v1.2 — 2026-12-07
Everything learned running Kotha AI on real calls at Travel Team Ltd.

**New: website calls**
- `web/kotha-call.js`: one `<script>` tag adds an AI CALL button to any website (no build step, no dependencies).
- The bot can open pages of your site during a call (`website.pages` in the knowledge file, `open_page` tool).
  It offers first and opens after the caller agrees; only same-site paths are allowed.
- The call panel folds into a red ON CALL button; `KothaCall.identify({ name, phone })` attaches the visitor to the lead.
- Website leads are titled "Website call", logged with `channel: "website"` and the pages opened; no WhatsApp
  follow-up or warning is sent to website callers (WhatsApp would refuse it).
- Caddy (`deploy/Caddyfile`, `docker-compose.yml`) now proxies `/api/offer`.

**Calls**
- Real hang-up: `end_call` now terminates the WhatsApp call through the Graph API (before, the caller heard silence).
- Background noise: RNNoise filter on the caller's audio (`NOISE_FILTER`) and stricter Silero VAD (`VAD_*`).
- Language: a strict Bangla-first rule at the top and bottom of the prompt; Bangla with English words stays Bangla,
  never Hindi/Urdu (`LANGUAGE_RULE=off` for other languages).
- ICE: fresh STUN checks when Meta's media server ignores the first ones, public-IP candidate in the SDP (`PUBLIC_IP`),
  readable ICE log (`ICE_LOG_LEVEL`).

## v1.1
Any-business prompts, webhook / Telegram / call log / follow-up, Docker, CI, community files.

## v1.0
WhatsApp AI call bot: Pipecat + Gemini Live.
