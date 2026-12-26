"""The installer's Caddyfile builder: keeps the host, locks website calls, never touches other sites."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
TEMPLATE = ROOT / "deploy" / "Caddyfile"
OLD_OPEN = """# comment
bot.example.com {
	handle /whatsapp* {
		reverse_proxy 127.0.0.1:7860
	}
	handle /api/offer* {
		reverse_proxy 127.0.0.1:7860
	}
	respond 404
}
"""


def build(current, host="", origin=""):
    p = subprocess.run(["bash", str(ROOT / "deploy" / "make-caddyfile.sh"), str(TEMPLATE), str(current), host, origin],
                       capture_output=True, text=True)
    return p.returncode, re.sub(r"(?m)^\s*#.*\n", "", p.stdout)


def test_new_server(tmp_path):
    rc, out = build(tmp_path / "missing", "bot.example.com", "https://www.shop.example/")
    assert rc == 0 and out.startswith("bot.example.com {")
    assert "header Origin https://www.shop.example\n" in out


def test_caddy_welcome_page_is_replaced(tmp_path):
    f = tmp_path / "Caddyfile"
    f.write_text(":80 {\n\troot * /usr/share/caddy\n\tfile_server\n}\n")
    assert build(f, "bot.example.com")[0] == 0


def test_update_keeps_the_host_and_locks_website_calls(tmp_path):
    f = tmp_path / "Caddyfile"
    f.write_text(OLD_OPEN)
    rc, out = build(f)
    assert rc == 0 and out.startswith("bot.example.com {")
    assert "handle /api/offer*" not in out and "header Origin https://www.your-website.example" in out


def test_second_update_keeps_the_website(tmp_path):
    f = tmp_path / "Caddyfile"
    f.write_text(OLD_OPEN)
    f.write_text(build(f, origin="https://www.shop.example")[1])
    rc, out = build(f)
    assert rc == 0 and out == f.read_text()


def test_your_own_changes_are_left_alone(tmp_path):
    f = tmp_path / "Caddyfile"
    for text in (OLD_OPEN + "blog.example.com {\n\trespond 404\n}\n",
                 OLD_OPEN.replace("respond 404", "file_server"),
                 OLD_OPEN.replace("bot.example.com {", "bot.example.com, call.example.com {")):
        f.write_text(text)
        assert build(f, "new.example.com", "https://www.shop.example") == (3, "")
