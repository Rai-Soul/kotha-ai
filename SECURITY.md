# Security Policy

Please **do not** open a public issue for security problems (leaked tokens, webhook signature bypass, ways to make the bot reveal data or call out).

Report privately with **GitHub → Security → Report a vulnerability** on this repo. You'll get a reply within 7 days.

Running your own copy safely:
- Keep `.env` out of git; use a System User token and rotate it if it leaks.
- Keep `WHATSAPP_APP_SECRET` set so webhook signatures are checked.
- The bot listens on `127.0.0.1` only; Caddy is the only public entry: `/whatsapp`, and `/api/offer`
  for website calls only when the request comes from your own site (`WEB_ORIGIN`).
- Website calls are capped (`MAX_WEB_CALLS`, `WEB_CALLS_PER_HOUR`) so strangers can't use up your Gemini quota.
  An Origin check stops other websites, not scripts, so keep these limits on.
- Never put secrets or card/OTP handling in the prompt.
