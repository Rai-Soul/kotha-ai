"""Optional integrations. Every feature here is OFF unless its .env value is set,
and none of them can break a call (all errors are logged and swallowed).

  WEBHOOK_URL           POST JSON on every lead and every finished call
                        (n8n, Make, Zapier, Google Apps Script, your CRM ...)
  TELEGRAM_BOT_TOKEN    + TELEGRAM_CHAT_ID: instant Telegram alert for each new lead
  CALL_LOG              path of a JSON-lines file, one line per finished call
                        (default: calls.jsonl next to bot.py; set CALL_LOG=off to disable)
  FOLLOWUP_MESSAGE      WhatsApp text sent to the caller after the call
                        ({business} and {summary} are filled in)
  TIMEZONE              IANA zone for "now" given to the bot (default Asia/Dhaka),
                        so it knows if the office is open
  MAX_WEB_CALLS         browser calls allowed at the same time (default 3; 0 = off, test page included)
  WEB_CALLS_PER_HOUR    browser calls allowed per hour, all visitors together (default 30)
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp
from loguru import logger

HERE = Path(__file__).parent


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def local_now() -> datetime:
    try:
        return datetime.now(ZoneInfo(_env("TIMEZONE") or "Asia/Dhaka"))
    except Exception:
        return datetime.now()


def time_context() -> str:
    """One line appended to the system prompt so the bot knows the day and time."""
    now = local_now()
    return (
        f"\nCURRENT LOCAL TIME: {now:%A %d %B %Y, %I:%M %p} ({now.tzname() or ''}). "
        "If the office is closed right now, say so and that the team will follow up "
        "when it opens.\n"
    )


async def _post_json(url: str, payload: dict, what: str) -> None:
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status >= 300:
                    logger.error(f"{what} failed {r.status}: {(await r.text())[:300]}")
    except Exception as e:
        logger.error(f"{what} error: {e}")


async def send_webhook(event: str, data: dict) -> None:
    url = _env("WEBHOOK_URL")
    if url:
        await _post_json(url, {"event": event, "source": "kotha-ai", **data}, "webhook")


async def notify_telegram(text: str) -> None:
    token, chat = _env("TELEGRAM_BOT_TOKEN"), _env("TELEGRAM_CHAT_ID")
    if token and chat:
        await _post_json(
            f"https://api.telegram.org/bot{token}/sendMessage",
            {"chat_id": chat, "text": text, "disable_web_page_preview": True},
            "telegram",
        )


def write_call_log(record: dict) -> None:
    path = _env("CALL_LOG") or str(HERE / "calls.jsonl")
    if path.lower() in ("off", "0", "false", "none"):
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error(f"call log error: {e}")


def followup_text(business: str, summary: str) -> str | None:
    tpl = _env("FOLLOWUP_MESSAGE")
    if not tpl:
        return None
    tpl = tpl.replace("\\n", "\n")
    return tpl.replace("{business}", business).replace("{summary}", summary or "")


class CallRecord:
    """Collects what happened on one call; flushed once when the call ends."""

    def __init__(self, phone: str | None, channel: str = "whatsapp", page: str | None = None):
        self.phone = phone
        self.channel = channel  # "whatsapp" or "website"
        self.page = page  # website calls: the page the caller started on
        self.pages_opened: list[str] = []
        self.started = time.time()
        self.started_at = local_now().isoformat(timespec="seconds")
        self.leads: list[dict] = []
        self.end_reason = "hangup"
        self.closed = False

    def as_dict(self) -> dict:
        return {
            "caller": self.phone,
            "channel": self.channel,
            **({"page": self.page, "pages_opened": self.pages_opened} if self.channel == "website" else {}),
            "started_at": self.started_at,
            "duration_sec": round(time.time() - self.started),
            "end_reason": self.end_reason,
            "leads": self.leads,
        }


# --- Website calls: clean what the browser sends -----------------------------
# Anyone can POST to /api/offer, so everything in request_data is untrusted. These
# values end up in the system prompt, the lead and the Telegram alert, so keep them
# short and plain (no new lines or markup that could smuggle instructions to the bot).

_PAGE_RE = re.compile(r"^/[A-Za-z0-9/_.~%+-]{0,120}$")


def clean_page(page) -> str:
    """A same-site path like /visa/thailand, or "/" if it looks like anything else."""
    if isinstance(page, str):
        page = page.split("?", 1)[0].split("#", 1)[0]
        if _PAGE_RE.match(page) and not page.startswith("//"):
            return page
    return "/"


def clean_name(name) -> str | None:
    """Letters (any script, Bangla included), digits, spaces and . ' - only, at most
    40 characters; None if nothing is left."""
    if not name:
        return None
    text = "".join(c if unicodedata.category(c)[0] in "LMN" or c in ".'-" else " " for c in str(name))
    text = re.sub(r"\s+", " ", text).strip()[:40].strip()
    return text or None


def clean_phone(phone) -> str | None:
    """Digits with an optional leading +, 6 to 15 digits; None otherwise."""
    if not phone:
        return None
    text = str(phone).strip()
    digits = re.sub(r"[\s().-]", "", text)
    if re.fullmatch(r"\+?[0-9]{6,15}", digits):
        return digits
    return None


class WebCallGate:
    """Caps website calls so strangers can't use up your Gemini quota.

    max_live: calls at the same time (0 turns website calls off).
    per_hour: calls started in the last 60 minutes, all visitors together.
    """

    def __init__(self, max_live: int, per_hour: int, clock=time.monotonic):
        self.max_live = max_live
        self.per_hour = per_hour
        self.live = 0
        self._starts: list[float] = []
        self._clock = clock

    @classmethod
    def from_env(cls) -> "WebCallGate":
        def num(name: str, default: int) -> int:
            try:
                return max(int(_env(name) or default), 0)
            except ValueError:
                return default

        return cls(num("MAX_WEB_CALLS", 3), num("WEB_CALLS_PER_HOUR", 30))

    def try_start(self) -> bool:
        now = self._clock()
        self._starts = [t for t in self._starts if now - t < 3600]
        if self.max_live <= 0 or self.live >= self.max_live or len(self._starts) >= self.per_hour:
            return False
        self.live += 1
        self._starts.append(now)
        return True

    def finish(self) -> None:
        self.live = max(self.live - 1, 0)
