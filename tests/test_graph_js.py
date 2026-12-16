"""ui/web/graph.js, the lines of Codoh's commit graph (ABDOH_EPIC_17.md, story 239)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "ui" / "web" / "graph.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")


def paths(row):
    code = f"const G = require({json.dumps(str(SRC))});\n"
    code += f"console.log(JSON.stringify(G.paths({json.dumps(row)}, 30)));"
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_straight_lines_and_bends():
    # a merge in lane 0: its line comes from above, goes on below, and a second parent bends
    # out to lane 1; lane 2 passes by
    got = paths({"lane": 0, "up": [[0, 0]], "down": [[0, 0], [1, 3]], "through": [[2, 5]]})
    assert got == [
        {"d": "M37 0V30", "colour": 5},
        {"d": "M9 0V15", "colour": 0},
        {"d": "M9 15V30", "colour": 0},
        {"d": "M9 15C9 24.75 23 19.5 23 30", "colour": 3},
    ]


def test_a_branch_tip_has_no_line_above_and_a_root_none_below():
    assert paths({"lane": 1, "up": [], "down": [], "through": []}) == []
    assert paths({"lane": 0, "up": [[1, 2]], "down": [], "through": []}) == [
        {"d": "M23 0C23 10.5 9 5.25 9 15", "colour": 2}
    ]
