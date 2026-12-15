"""ui/web/markdown.js, the Markdown of Codoh's window and phone (ABDOH_EPIC_17.md, story 232):
lists nest by indentation and keep their numbers, so a step's sub-points are never numbered as
the next steps."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "ui" / "web" / "markdown.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")

# A tiny stand-in for the page's document: enough for render() to build a tree we can read.
FAKE_DOM = r"""
class Node {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.childNodes = []; this.nodeType = 1; }
  append(...kids) { for (const k of kids) {
    if (k && k.tag === "#frag") { this.childNodes.push(...k.childNodes); k.childNodes = []; }
    else this.childNodes.push(k);
  } }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener() {}
  set className(v) { this.attrs.class = v; }
  set id(v) { this.attrs.id = v; }
}
global.document = {
  createElement: (t) => new Node(t),
  createDocumentFragment: () => new Node("#frag"),
};
const show = (n) => (typeof n === "string" ? n : n.tag === "#frag" ? n.childNodes.map(show)
  : [n.tag, n.attrs, ...n.childNodes.map(show)]);
"""


def run(script: str):
    code = FAKE_DOM + f"const md = require({json.dumps(str(SRC))});\n" + script
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def parse(text: str):
    return run(f"console.log(JSON.stringify(md.parse({json.dumps(text)})));")


def html(text: str):
    return run(f"console.log(JSON.stringify(show(md.render(md.parse({json.dumps(text)})))));")


def test_sub_points_nest_under_their_step_and_never_take_its_number():
    blocks = parse("1. **Head**\n   - a\n   - b\n2. Next\n   1. one\n   2. two\n3. Last")
    assert len(blocks) == 1
    steps = blocks[0]
    assert steps["ordered"] and steps["start"] == 1 and len(steps["items"]) == 3
    sub = steps["items"][0]["blocks"][1]
    assert sub["type"] == "list" and not sub["ordered"] and len(sub["items"]) == 2
    nested = steps["items"][1]["blocks"][1]
    assert nested["ordered"] and len(nested["items"]) == 2


def test_bullets_written_without_indenting_between_steps_join_the_step_above():
    blocks = parse("1. Step one\n- detail a\n- detail b\n2. Step two\n3. Step three")
    assert len(blocks) == 1
    assert [len(i["blocks"]) for i in blocks[0]["items"]] == [2, 1, 1]


def test_a_loose_list_with_blank_lines_and_code_stays_one_list():
    text = "1. First\n\n   ```py\n   x = 1\n   ```\n\n2. Second\n\n3. Third"
    blocks = parse(text)
    assert len(blocks) == 1 and len(blocks[0]["items"]) == 3
    assert blocks[0]["items"][0]["blocks"][1] == {"type": "code", "lang": "py", "text": "x = 1"}


def test_a_list_after_text_keeps_its_first_number():
    blocks = parse("Intro\n\n3. Third\n4. Fourth\n\nSome text\n\n5. Fifth")
    assert blocks[1]["start"] == 3
    assert blocks[3]["start"] == 5
    out = html("3. Third\n4. Fourth")
    assert out[0][0] == "ol" and out[0][1]["start"] == "3"


def test_three_levels_and_tabs():
    blocks = parse("- a\n\t- b\n\t\t- c\n- d")
    a = blocks[0]["items"][0]["blocks"]
    assert a[1]["items"][0]["blocks"][1]["items"][0]["blocks"][0]["text"] == "c"
    assert len(blocks[0]["items"]) == 2


def test_tasks_tables_quotes_headings_and_math():
    blocks = parse(
        "# Title\n\n- [x] done\n- [ ] todo\n\n| a | b |\n|:--|--:|\n| 1 | 2 |\n\n"
        "> said\n\n$$\nx^2\n$$"
    )
    kinds = [b["type"] for b in blocks]
    assert kinds == ["heading", "list", "table", "quote", "math"]
    assert [i["task"] for i in blocks[1]["items"]] == [True, False]
    assert blocks[2]["align"] == ["left", "right"]


def test_a_tight_item_renders_without_a_paragraph():
    out = html("1. one\n   - sub")
    li = out[0][2]
    assert li[0] == "li" and li[2] == "one" and li[3][0] == "ul"
