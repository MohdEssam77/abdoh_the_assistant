"""abdoh_core/web/goto.js: where a quoted part of a message is from (the page's side of it is
tried in scripts/check_quotes.py)."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")

ITEMS = [
    {"id": "a1", "kind": "assistant", "text": "It gets the **whole array** as `Math.max(temps)`."},
    {"id": "u1", "kind": "user", "text": "whole array"},
    {"id": "a2", "kind": "assistant", "text": "Do it:\n\n1. Read [the file](src/a.ts)\n2. Fix it"},
    {"id": "b1", "kind": "thread", "text": "", "talk": [{"who": "agent", "text": "Every *hour*."}]},
]


def js(what: str) -> object:
    path = json.dumps(str(SHARED_WEB_DIR / "goto.js"))
    code = f"const G = require({path}); console.log(JSON.stringify({what}));"
    done = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_answer_the_words_are_from():
    def found(quote):
        return js(f"G.itemWith({json.dumps(ITEMS)}, {json.dumps(quote)})")

    assert found("whole array as Math.max(temps)") == "a1"  # not the user's own message
    assert found("Read the file\nFix it") == "a2"  # as it's drawn: no numbers, no address
    assert found("It gets the whole …") == "a1"
    assert found("Every hour.") == "b1"
    assert found("something else entirely") == ""
    assert found("…") == ""


def test_a_part_of_a_file_is_found_where_it_is_now():
    lines = ["import a", "", "  const x = 1;", "  const y = 2;", "}", "  const x = 1;"]

    def now(part, lines=lines):
        return js(f"G.linesNow({json.dumps(part)}, {json.dumps(lines)})")

    part = {"from": 1, "to": 2, "text": "const x = 1;\n  const y = 2;"}
    assert now(part) == {"from": 3, "to": 4, "moved": False}
    assert now({"from": 6, "to": 6, "text": "x = 1"}) == {"from": 6, "to": 6, "moved": False}
    assert now({"from": 2, "to": 2, "text": "gone"}) == {"from": 2, "to": 2, "moved": True}
