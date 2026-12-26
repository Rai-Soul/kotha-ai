"""Call routing in bot.py, with the network parts replaced. Needs the packages from requirements.txt."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("pipecat.runner.utils")

ROOT = Path(__file__).parent.parent


@pytest.fixture
def bot(monkeypatch):
    import bot as b
    import integrations as ig

    calls = []

    async def fake_run_bot(transport, phone, call_id=None, web_page=None, caller_name=None):
        calls.append(call_id or web_page or "test page")
        await asyncio.sleep(0.01)

    async def fake_refuse(transport):
        calls.append("refused")

    async def fake_transport(*_):
        return None

    monkeypatch.setattr(b, "run_bot", fake_run_bot)
    monkeypatch.setattr(b, "refuse_call", fake_refuse)
    monkeypatch.setattr(b, "create_transport", fake_transport)
    monkeypatch.setattr(b, "WEB_GATE", ig.WebCallGate(max_live=2, per_hour=100))
    b.test_calls = calls
    return b


def _call(b, body, times):
    async def go():
        await asyncio.gather(*[b.bot(SimpleNamespace(body=body)) for _ in range(times)])

    asyncio.run(go())
    return b.test_calls


@pytest.mark.parametrize("body", [{"source": "website", "page": "/"}, {}, None, {"page": "/visa"}, {"source": "x", "id": "1"}])
def test_every_browser_call_counts_towards_the_limit(bot, body):
    assert _call(bot, body, 5).count("refused") == 3
    assert bot.WEB_GATE.live == 0


def test_whatsapp_calls_are_never_limited(bot):
    assert _call(bot, SimpleNamespace(id="wacid.1", from_="8801000000000"), 5) == ["wacid.1"] * 5


def _run_python(tmp_path, env_text, code):
    """A copy of the app with its own .env, as setup.sh installs it (nothing set in the shell)."""
    for f in ("bot.py", "prompt.py", "integrations.py", "wa_compat.py", "knowledge.json"):
        (tmp_path / f).write_bytes((ROOT / f).read_bytes())
    (tmp_path / "examples").symlink_to(ROOT / "examples")
    (tmp_path / ".env").write_text(env_text)
    env = {k: v for k, v in os.environ.items() if k not in ("KNOWLEDGE_FILE", "PROMPT_FILE", "PUBLIC_IP", "GEMINI_API_KEY")}
    return subprocess.run([sys.executable, *code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)


def test_env_file_is_read_before_the_settings_are_used(tmp_path):
    r = _run_python(tmp_path, "KNOWLEDGE_FILE=examples/knowledge.example.json\nPUBLIC_IP=203.0.113.10\n",
                    ["-c", "import bot, wa_compat; print(bot.BUSINESS, wa_compat._PUBLIC_IP)"])
    assert "Sunrise Dental Clinic 203.0.113.10" in r.stdout, r.stderr[-2000:]


def test_no_gemini_key_stops_with_a_clear_message(tmp_path):
    r = _run_python(tmp_path, "GEMINI_API_KEY=\n", ["bot.py", "-t", "webrtc"])
    assert r.returncode != 0 and "aistudio.google.com/apikey" in r.stderr
