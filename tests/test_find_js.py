"""find.js: what a search finds, how it's sorted, and what it marks."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")

START = """
const Find = (0, eval)(require("fs").readFileSync(process.argv[1], "utf8") + "; Find");
globalThis.document = { createElement: () => ({ marked: true, textContent: "" }) };
const show = (text, typed) => Find.mark(text, typed)
  .map((p) => (p.marked ? `[${p.textContent}]` : p)).join("");
const out = (value) => console.log(JSON.stringify(value));
"""


def run(script: str):
    done = subprocess.run(
        ["node", "-e", START + script, str(SHARED_WEB_DIR / "find.js")],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_best_answer_comes_first():
    scores = run("""out(["Voice", "Voice speed", "Backup voice", "Invoice", "Vox Offline Ice",
  "Mail"]
  .map((t) => Find.score(t, "voice")))""")
    assert scores == [100, 80, 60, 40, 15, 0]
    assert run('out([Find.score("anything", ""), Find.score("abc", "ac")])') == [1, 0]


def test_several_words_in_any_order_without_accents_and_case():
    assert run('out(Find.score("Keep listening after a reply", "reply LISTENING"))') == 50
    assert run('out(Find.score("Keep listening after a reply", "reply tractor"))') == 0
    assert run('out([Find.score("Überblick", "uber"), Find.score("أَحمد", "احمد")])') == [80, 100]


def test_what_was_found_is_marked_in_the_text_as_it_is_written():
    assert run('out(show("Kind of voice", "voice kind"))') == "[Kind] of [voice]"
    assert run('out(show("Der Überblick 👍🏽 über", "uber"))') == "Der [Über]blick 👍🏽 [über]"
    assert run('out([show("Mail", "voice"), show("", "a"), show("Mail", "")])') == [
        "Mail",
        "",
        "Mail",
    ]


def test_letters_in_order_count_only_when_nothing_fits_better():
    best = """const items = ["Vox Offline Ice", "Voice", "Speed"].map((title) => ({ title }));
out(Find.best(items, %s).map((i) => i.title))"""
    assert run(best % '"voice"') == ["Voice"]
    assert run(best % '"vofice"') == ["Vox Offline Ice"]
    more = """const mic = { title: "Microphone", w: "mic headset" };
out(Find.best([mic], "headset", { more: (i) => i.w }).length)"""
    assert run(more) == 1
