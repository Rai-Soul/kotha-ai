# Contributing to Kotha AI

Thanks for helping! Kotha AI is small on purpose: one Python app, a few files, free to run.

## Quick start (no WhatsApp needed)
```bash
git clone https://github.com/Rai-Soul/kotha-ai.git && cd kotha-ai
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # only GEMINI_API_KEY is needed for the browser test
python bot.py -t webrtc --host 127.0.0.1 --port 7860
```
Open http://localhost:7860/client and talk to the bot.

## Good first contributions
Look for issues labelled **`good first issue`**. Ideas that are always welcome:
- A prompt + knowledge example for another business type (clinic, restaurant, school, shop) in `examples/`
- A new language preset (Hindi, Urdu, Arabic, Tamil, Indonesian ...)
- Docs: screenshots of the Meta setup, a video walkthrough, translations of the README
- Integrations in `integrations.py` (keep them optional and never let them break a call)

## Rules of thumb
- Every new feature is **off by default** and switched on with a `.env` value.
- Nothing may raise inside a call: log the error and carry on.
- Keep it free: no paid services required.
- Run `ruff check --select E9,F63,F7,F82 .`, `python -m pytest -q` and `python -c "import bot"` before opening a PR.
- Never commit `.env`, tokens, phone numbers of real customers or call logs.

## Pull requests
1. Fork → branch → commit with a clear message.
2. Explain **what** and **why**, and how you tested it (browser test or a real call).
3. One feature per PR.

By contributing you agree your work is released under the MIT license.
