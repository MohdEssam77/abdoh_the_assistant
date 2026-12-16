"""ui/web/split.js, the draggable borders between Codoh's panes (ABDOH_EPIC_17.md, story 234)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "ui" / "web" / "split.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")


def run(script: str):
    code = f"const S = require({json.dumps(str(SRC))});\n" + script
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_clamp_keeps_a_size_between_its_limits():
    got = run(
        "console.log(JSON.stringify([S.clamp(50, 100, 400), S.clamp(500, 100, 400),"
        " S.clamp(250, 100, 400), S.clamp(250, 100, 50)]))"
    )
    # A max below the min (a tiny window) gives the min, never less.
    assert got == [100, 400, 250, 100]


def test_a_pane_on_the_right_grows_when_its_border_moves_left():
    got = run(
        "console.log(JSON.stringify(["
        "S.sized(300, 40, {min: 200, max: 600}),"
        "S.sized(480, -100, {min: 320, max: 900, grows: -1}),"
        "S.sized(480, 400, {min: 320, max: 900, grows: -1})]))"
    )
    assert got == [340, 580, 320]
