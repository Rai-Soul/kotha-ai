# Changelog

## Unreleased
**Security**
- Website calls are now **off until you set `WEB_ORIGIN`**: Caddy only proxies `/api/offer` for requests from
  your own site. If you use the AI CALL button, set `WEB_ORIGIN` (Docker: `.env`; setup.sh: `WEB_ORIGIN=... bash setup.sh`,
  or edit `/etc/caddy/Caddyfile`).
- New limits `MAX_WEB_CALLS` (3 at once) and `WEB_CALLS_PER_HOUR` (30); calls over the limit are refused
  without opening a Gemini session.
- The page, name and phone a website sends are cleaned before they reach the prompt, the lead or Telegram.

**Fixes**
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
