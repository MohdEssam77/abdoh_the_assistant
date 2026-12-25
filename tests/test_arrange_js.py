"""web/arrange.js: arranging in both apps' pages (ABDOH_EPIC_26.md, story 334). Moving with the
mouse and the keyboard is tried in a real page by scripts/check_pages.py."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.layout import arranged
from abdoh_core.web import SHARED_WEB_DIR

SRC = SHARED_WEB_DIR / "arrange.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")


def run(script: str):
    code = f"const A = require({json.dumps(str(SRC))});\n" + script
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_page_and_the_app_arrange_alike():
    cases = [
        ([], ["a", "b"], False),
        (["c", "a"], ["a", "b", "c", "d"], False),
        (["b"], ["a", "b", "c"], False),
        (["gone", "c", "c"], ["a", "c", "a", "d"], False),
        (["d", "a"], ["a", "b", "c", "d"], True),
    ]
    got = run(
        f"console.log(JSON.stringify({json.dumps(cases)}.map(([o, n, l]) => A.arranged(o, n, l))))"
    )
    assert got == [arranged(o, n, last) for o, n, last in cases]


def test_a_list_without_what_you_hid():
    got = run(
        "A.setup({view: {turn: 1, places: {p: {order: ['c', 'a'], hidden: ['a']}}}});"
        "const items = ['a', 'b', 'c'].map((n) => ({n}));"
        "const names = (o) => A.list('p', items, (x) => x.n, o).map((x) => x.n);"
        "console.log(JSON.stringify([names(), names({all: true}), names({newLast: true}),"
        " A.list('other', ['x', 'y'])]))"
    )
    assert got == [["c", "b"], ["c", "a", "b"], ["c", "b"], ["x", "y"]]


def test_zones_take_in_what_is_new():
    got = run(
        "const usual = {left: ['model', 'mode', 'attach'], right: ['call', 'mic'], menu: []};"
        "console.log(JSON.stringify([A.inZones(null, usual),"
        " A.inZones({left: ['mic', 'model', 'gone'], right: [], menu: ['mode', 'mic']}, usual)]))"
    )
    assert got[0] == {"left": ["model", "mode", "attach"], "right": ["call", "mic"], "menu": []}
    # attach and call weren't there when it was arranged: each goes to its usual side
    assert got[1] == {"left": ["mic", "model", "attach"], "right": ["call"], "menu": ["mode"]}


def test_older_news_does_not_undo_a_newer_change():
    got = run(
        "const saved = []; let answer;"
        "A.setup({view: {turn: 3, places: {}}, save: (p, v) => { saved.push([p, v]);"
        " return new Promise((r) => { answer = r; }); }});"
        "A.set('p', {order: ['b', 'a']});"
        "const during = A.changed({turn: 4, places: {}});"
        "answer({turn: 5, places: {p: {order: ['b', 'a']}}});"
        "setTimeout(() => { const late = A.changed({turn: 4, places: {}});"
        " const voice = A.changed({turn: 6, places: {p: {order: ['a', 'b']}}});"
        " A.setOption('p', 'by', 'mine');"
        " console.log(JSON.stringify([during, late, voice, A.value('p'), saved.length])); }, 5);"
    )
    assert got == [False, False, True, {"order": ["a", "b"], "options": {"by": "mine"}}, 2]
