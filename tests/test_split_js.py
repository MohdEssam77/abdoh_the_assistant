"""ui/web/split.js, the draggable borders between Codoh's panes (ABDOH_EPIC_17.md, story 234),
and where its floating terminal is after a drag."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

SRC = SHARED_WEB_DIR / "split.js"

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


def test_a_card_is_dragged_and_stays_on_the_page():
    got = run(
        "const box = {x: 100, y: 100, w: 400, h: 200}, page = {w: 1000, h: 700};"
        "const min = {w: 300, h: 150};"
        "const at = (edge, dx, dy) => Object.values(S.dragged(box, edge, dx, dy, page, min));"
        "console.log(JSON.stringify([at('', 50, -20), at('', -900, 900), at('e', 40, 99),"
        " at('nw', -60, -40), at('nw', 900, 900), at('se', 9000, 9000), at('s', 0, -900)]))"
    )
    assert got == [
        [150, 80, 400, 200],
        [8, 492, 400, 200],  # never out of the page
        [100, 100, 440, 200],
        [40, 60, 460, 240],  # the corner across from it stays
        [200, 150, 300, 150],  # not smaller than this, and it isn't pushed along
        [100, 100, 892, 592],
        [100, 100, 400, 150],
    ]


def test_a_pane_on_the_right_grows_when_its_border_moves_left():
    got = run(
        "console.log(JSON.stringify(["
        "S.sized(300, 40, {min: 200, max: 600}),"
        "S.sized(480, -100, {min: 320, max: 900, grows: -1}),"
        "S.sized(480, 400, {min: 320, max: 900, grows: -1})]))"
    )
    assert got == [340, 580, 320]
