"""The website button (web/kotha-call.js), run in Node with a fake browser."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_end_call_really_ends_it():
    out = subprocess.run(["node", str(Path(__file__).parent / "widget_end_call.js")], capture_output=True, text=True, check=True)
    r = json.loads(out.stdout)
    assert r["normal"]["offers"] == 1
    assert r["normal"]["url"] == "https://bot.example/api/offer"
    assert r["normal"]["body"]["request_data"] == {
        "source": "website", "page": "/visa", "name": "Rina", "phone": "01700000000"}
    assert r["ended"]["offers"] == 0 and r["ended"]["micStopped"] == 1
    assert r["again"]["offers"] == 1  # End, then Start again: one call, not two
