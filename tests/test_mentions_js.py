"""ui/web/mentions.js, Codoh's @ picker for files and folders (ABDOH_EPIC_17.md, story 236)."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

SRC = SHARED_WEB_DIR / "mentions.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")


def run(script: str):
    code = f"const M = require({json.dumps(str(SRC))});\n" + script
    done = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


ENTRIES = [
    {"path": p, "kind": "folder" if p.endswith("/") else "file"}
    for p in [
        "src/",
        "src/abdoh/",
        "src/abdoh/codoh/",
        "src/abdoh/codoh/gitops.py",
        "src/abdoh/codoh/git.py",
        "src/abdoh/ui/web/codoh.js",
        "tests/test_codoh_gitops.py",
        "README.md",
        "docs/",
    ]
]


def test_the_picker_ranks_the_file_name_first_then_letters_in_order():
    got = run(
        f"const e = {json.dumps(ENTRIES)};\n"
        "const paths = (q, b) => M.rank(q, e, b).map((x) => x.path);\n"
        "console.log(JSON.stringify([paths('gitops'), paths('gtps'), paths('codoh/'),"
        " paths('', {'src/abdoh/ui/web/codoh.js': 300}).slice(0, 2), paths('zzz')]))"
    )
    gitops, fuzzy, folder, empty, none = got
    assert gitops[:2] == ["src/abdoh/codoh/gitops.py", "tests/test_codoh_gitops.py"]
    assert fuzzy[0] == "src/abdoh/codoh/gitops.py"
    assert folder[0] == "src/abdoh/codoh/"
    assert empty[0] == "src/abdoh/ui/web/codoh.js"  # changed or recent first
    assert none == []


def test_every_changed_line_of_a_diff_shows():
    """A removed SQL comment is "--- note" in a diff, like the line that names the file."""
    part = "@@ -1,4 +1,4 @@\n select 1;\n--- old note\n----\n+++count;\n+-- new note\n end\n"
    names = "diff --git a/q.sql b/q.sql\nindex 1..2 100644\n--- a/q.sql\n+++ b/q.sql\n"
    several = names + part + "--- a/r.sql\n+++ b/r.sql\n@@ -9 +9 @@\n--- x\n+++ y\n"
    got = run(
        f"const [part, one, two] = {json.dumps([part, names + part, several])};\n"
        "console.log(JSON.stringify([M.diffLines(one).join('\\n') === part,"
        " M.diffLines(part).join('\\n') === part, M.diffCounts(one),"
        " M.diffLines(two).slice(-4), M.diffCounts(two), M.diffCounts(''), M.diffCounts(null)]))"
    )
    last = ["@@ -9 +9 @@", "--- x", "+++ y", ""]
    assert got == [True, True, [2, 2], last, [3, 3], [0, 0], [0, 0]]


def test_the_token_at_the_caret_and_the_mentions_in_a_message():
    got = run(
        "const t = 'Fix @src/ab and mail a@b.com';\n"
        "const known = (p) => ['src/a.py', 'docs/'].includes(p);\n"
        "console.log(JSON.stringify([M.tokenAt(t, 11), M.tokenAt(t, 3), M.tokenAt('a@b', 3),"
        " M.spans('see @src/a.py:3-9, @docs/ and @nope or x@src/a.py', known),"
        " M.token('src/a.py', 3, 9), M.token('docs/')]))"
    )
    tok, none, email, spans, ranged, folder = got
    assert tok == {"start": 4, "end": 11, "query": "src/ab"}
    assert none is None and email is None
    assert [(s["path"], s["from"], s["to"]) for s in spans] == [("src/a.py", 3, 9), ("docs/", 0, 0)]
    assert spans[0]["start"] == 4 and spans[0]["end"] == 4 + len("@src/a.py:3-9")
    assert ranged == "@src/a.py:3-9" and folder == "@docs/"


def test_a_changed_file_above_or_in_the_chats_folder():
    """Git names files from the repository's top; the chat may be in one folder of it."""
    got = run(
        "const at = (p, top) => M.fromTop(p, top, 'C:\\\\code\\\\shop\\\\web\\\\');\n"
        "console.log(JSON.stringify([at('web/src/a.ts', 'c:/code/shop'),"
        " at('api/b.py', 'c:/code/shop'), at('src/a.ts', undefined)]))"
    )
    assert got == ["src/a.ts", "c:/code/shop/api/b.py", "src/a.ts"]


def test_links_in_a_markdown_file_resolve_inside_the_project():
    got = run(
        "const r = (h) => M.resolveLink('docs/guide/intro.md', h);\n"
        "console.log(JSON.stringify([r('../setup.md'), r('../../README.md#install'), r('#usage'),"
        " r('./img/a%20b.png'), r('/CHANGELOG.md'), r('https://x.org'), r('mailto:a@b.c'),"
        " r('../../../outside.md')]))"
    )
    assert got == [
        {"path": "docs/setup.md", "hash": ""},
        {"path": "README.md", "hash": "install"},
        {"path": "docs/guide/intro.md", "hash": "usage"},
        {"path": "docs/guide/img/a b.png", "hash": ""},
        {"path": "CHANGELOG.md", "hash": ""},
        None,
        None,
        None,
    ]
