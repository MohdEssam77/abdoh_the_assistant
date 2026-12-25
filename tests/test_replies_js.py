"""abdoh_core/web/replies.js: one message that replies to several parts of an answer (Codoh's
window and the phone), as text and as the message box."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR
from codoh.engine import replies

SRC = SHARED_WEB_DIR / "replies.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")

# A message box, as far as replies.js needs one.
PAGE = """
class Node { constructor(cls) { this.className = cls; this.kids = []; this.on = {}; }
  replaceChildren(...kids) { this.kids = kids; }
  get classList() { return { toggle() {}, add: (name) => { this.className += ` ${name}`; } }; }
  get text() { return this.kids.map((k) => (typeof k === "string" ? k : k.text)).join(""); } }
const el = (tag, attrs = {}, ...kids) => {
  const node = new Node(attrs.class || "");
  for (const [k, v] of Object.entries(attrs)) if (k.startsWith("on")) node.on[k.slice(2)] = v;
  node.kids = kids.flat().filter((k) => k !== null && k !== undefined && k !== false);
  return node;
};
global.document = { activeElement: null };
global.window = { getSelection: () => null };
const box = { value: "", selectionStart: 0, selectionEnd: 0, classList: { toggle() {} },
  focus() { document.activeElement = box; }, scrollIntoView() {},
  setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; } };
const above = new Node(""), below = new Node("");
let locked = false, left = 0;
const r = R.attach(box, { el, icon: () => new Node("icon"), before: above, after: below, cls: "cx",
  locked: () => locked, leave: () => { left += 1; } });
const type = (text) => { box.value += text; box.setSelectionRange(box.value.length, box.value.length); };
const rows = () => [...above.kids, "[box] " + box.value, ...below.kids]
  .map((k) => (typeof k === "string" ? k : `${k.className.split(" ")[0].replace("cx-part-", "")}: ${k.text}`));
const press = (key, more = {}) => { let kept = true; r.key({ key, preventDefault() { kept = false; }, ...more }); return kept; };
const soon = () => new Promise((done) => setTimeout(done, 5));
"""  # noqa: E501


def run(script: str, page: bool = False):
    code = f"const R = require({json.dumps(str(SRC))});\n" + (PAGE if page else "")
    code += f"(async () => {{ {script} }})()"
    code += ".catch((e) => { console.error(e); process.exit(1); });"
    done = subprocess.run(
        ["node", "-e", code], capture_output=True, encoding="utf-8", timeout=60, check=False
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


MESSAGE = "> point A\n> its second line\n\nWhy?\n\nTell me more.\n\n> point B\n\nYes, do it."


def test_several_parts_each_with_the_words_on_it():
    got = run(
        "const parts = [{quote: 'point A\\nits second line', text: 'Why?\\n\\nTell me more.'},"
        " {quote: 'point B', text: ' Yes, do it. '}];\n"
        "const m = R.join(parts);\n"
        "console.log(JSON.stringify([m, R.split(m), R.join(R.split(m)) === m, R.brief(m)]))"
    )
    message, parts, same, brief = got
    assert message.replace("\n\n Yes", "\n\nYes") == MESSAGE and same
    assert [(p["quote"], p["text"].strip()) for p in parts] == [
        ("point A\nits second line", "Why?\n\nTell me more."),
        ("point B", "Yes, do it."),
    ]
    assert brief == {"quotes": 2, "words": "Why? Tell me more. · Yes, do it."}


def test_a_message_comes_back_as_its_parts_with_their_places():
    got = run(
        f"const m = {json.dumps(MESSAGE)};\n"
        "const where = (t) => R.split(t).map((p) => [p.quote, p.text,"
        " t.slice(p.at, p.at + p.text.length) === p.text]);\n"
        "console.log(JSON.stringify([where(m), where('first this\\n\\n> then\\n\\nthat'),"
        " where('plain\\n  text '), where('a > b\\n> c'), where('> only'), where(''),"
        " where('> a\\n\\n> b\\n\\nboth')]))"
    )
    both, intro, plain, not_one, only, nothing, two = got
    assert [p[1] for p in both] == ["Why?\n\nTell me more.", "Yes, do it."]
    assert all(p[2] for p in both + intro + two)
    assert intro == [["", "first this", True], ["then", "that", True]]
    assert plain == [["", "plain\n  text ", True]]  # as it is
    assert not_one == [["", "a > b\n> c", True]]  # a line in the middle of a text
    assert [p[:2] for p in only] == [["only", ""]] and nothing == [["", "", True]]
    assert [p[:2] for p in two] == [["a", ""], ["b", "both"]]


def test_a_long_part_is_cut_and_says_so():
    got = run("const q = R.quoted('x'.repeat(4000)); console.log(JSON.stringify([q.length, q]))")
    assert got[0] == 1500 + 3 and got[1].startswith("> xxx") and got[1].endswith("x…")


def test_a_part_of_a_file_says_where_its_from():
    got = run(
        "const code = 'if (a) {\\n  b();\\n\\n  c();';\n"
        "const part = R.filePart({ path: 'src/a b.ts', from: 18, to: 21, text: code });\n"
        "const back = R.split(R.quoted(part) + '\\n\\nWhy?')[0];\n"
        "const one = R.filePart({ path: 'a.py', from: 7, to: 7, text: 'x' });\n"
        "const none = R.filePart({ path: 'README.md', text: 'x' });\n"
        "const text = 'x'.repeat(9000);\n"
        "const long = R.quoted(R.filePart({ path: 'a.py', from: 1, to: 99, text }));\n"
        "const place = (p) => R.placeOf(R.source(p));\n"
        "const not = ['From the file you sent', 'It is\\nFrom the file a.py:\\nx', ''];\n"
        "console.log(JSON.stringify([part, R.source(back.quote), back.text, place(part),\n"
        "  one, place(one), none, R.source(none), long.length, ...not.map(R.source)]))"
    )
    code = "if (a) {\n  b();\n\n  c();"
    assert got[0] == f"From the file src/a b.ts, lines 18-21:\n{code}"
    assert got[1] == {"path": "src/a b.ts", "from": 18, "to": 21, "text": code}
    assert got[2:4] == ["Why?", "a b.ts:18–21"]
    assert got[4:6] == ["From the file a.py, line 7:\nx", "a.py:7"]
    assert got[6] == "From the file README.md:\nx"
    assert got[7] == {"path": "README.md", "from": 0, "to": 0, "text": "x"}
    assert 6000 < got[8] < 6100  # more of a file's than of an answer's
    assert got[9:] == [None, None, None]


def test_the_lines_of_words_picked_in_a_document():
    doc = (
        "# Weather app\n\nA small [forecast](docs/a.md) for the next **seven days**.\n\n"
        "## Getting started\n\n1. Install the `packages`\n2. Start it\n\nStart it\n"
    )
    asked = [
        "forecast for the next seven days",
        "seven days.\n\nGetting started\nInstall the",
        "Weather",
        "Start it",  # there twice: it can't be told which
        "not in it",
        "  \n",
    ]
    got = run(
        f"const doc = {json.dumps(doc)};\n"
        f"console.log(JSON.stringify({json.dumps(asked)}.map((w) => R.linesIn(doc, w))))"
    )
    assert [(g["from"], g["to"]) for g in got] == [(3, 3), (3, 7), (1, 1), (0, 0), (0, 0), (0, 0)]


def test_a_part_of_a_file_in_the_box_shows_its_place_and_opens_it():
    got = run(
        "const opened = [], open = (p) => opened.push([p.path, p.from, p.to]);\n"
        "const words = (text) => el('span', { class: 'words' }, text);\n"
        "const show = (quote) => R.shownPart(quote, { el, cls: 'cx', open }, words);\n"
        "const text = '    a {\\n\\n      b';\n"
        "const [code, doc] = ['src/a.ts', 'README.md'].map((path) =>\n"
        "  show(R.filePart({ path, from: 4, to: 6, text })));\n"
        "const plain = show('an answer');\n"
        "code.kids[0].on.click({ stopPropagation() {} });\n"
        "r.add(R.filePart({ path: 'src/a.ts', from: 4, to: 6, text: 'a' })); type('Why?');\n"
        "console.log(JSON.stringify([code.text, code.kids[1].className,\n"
        "  doc.kids[1].className, plain.text, opened, rows(), r.message()]))",
        page=True,
    )
    assert got[0] == "a.ts:4–6a {\n\n  b"  # without the indentation all of it has
    assert got[1:4] == ["words cx-part-code", "words", "an answer"]
    assert got[4] == [["src/a.ts", 4, 6]]
    assert got[5][0] == "quote: a.ts:4–6a" and got[5][-1] == "[box] Why?"
    assert got[6] == "> From the file src/a.ts, lines 4-6:\n> a\n\nWhy?"


def test_the_engine_reads_the_same_parts():
    texts = [MESSAGE, "first\n\n> then\n\nthat", "a > b\n> c", "> a\n\n> b\n\nboth", "plain"]
    split = run(
        f"console.log(JSON.stringify({json.dumps(texts)}.map((t) => R.split(t).map((p) => p.text)"
        ".filter(Boolean).join('\\n'))))"
    )
    assert split == [replies.own_words(t) for t in texts]


def test_the_second_part_goes_below_what_you_wrote_on_the_first():
    got = run(
        "r.add('point A'); type('why?'); const one = rows();\n"
        "r.add('point B'); const two = rows(); type('yes');\n"
        "console.log(JSON.stringify([one, two, r.message(), r.words(), box.selectionStart]))",
        page=True,
    )
    one, two, message, words, caret = got
    assert one == ["quote: point A", "[box] why?"]
    assert two == ["quote: point A", "words: why?", "quote: point B", "[box] "]
    assert message == "> point A\n\nwhy?\n\n> point B\n\nyes"
    assert words == ["why?", "yes"] and caret == 3


def test_what_was_typed_first_stays_above():
    got = run(
        "type('Two things.'); r.add('point A'); type('why?');\n"
        "console.log(JSON.stringify([rows(), r.message()]))",
        page=True,
    )
    assert got[0] == ["words: Two things.", "quote: point A", "[box] why?"]
    assert got[1] == "Two things.\n\n> point A\n\nwhy?"


def test_the_same_part_again_goes_back_to_it():
    got = run(
        "r.add('A'); type('one'); r.add('B'); type('two'); r.add(' A ');\n"
        "console.log(JSON.stringify([rows(), box.selectionStart]))",
        page=True,
    )
    assert got == [["quote: A", "[box] one", "quote: B", "words: two"], 3]


def test_the_arrow_keys_go_from_part_to_part_at_the_edge():
    got = run(
        "r.add('A'); type('one'); r.add('B'); type('two');\n"
        "press('ArrowUp'); box.setSelectionRange(0, 0); await soon(); const moved = rows();\n"
        "press('ArrowUp'); await soon(); const up = [rows(), box.selectionStart];\n"
        "press('ArrowDown'); await soon(); const down = [rows(), box.selectionStart];\n"
        "press('ArrowDown', { shiftKey: true }); await soon();\n"
        "console.log(JSON.stringify([moved, up, down, box.value]))",
        page=True,
    )
    moved, up, down, last = got
    assert moved[-1] == "[box] two"  # the key moved the cursor: it stays in its part
    assert up == [["quote: A", "[box] one", "quote: B", "words: two"], 3]
    assert down == [["quote: A", "words: one", "quote: B", "[box] two"], 0]
    assert last == "two"


def test_a_part_goes_but_your_words_stay():
    got = run(
        "r.add('A'); type('one'); r.add('B'); type('two');\n"
        "above.kids[2].kids[2].on.click(); const second = [r.message(), box.selectionStart];\n"
        "box.setSelectionRange(0, 0);\n"
        "const same = () => r.message() === '> A\\n\\none\\ntwo';\n"
        "const held = press('Backspace', { repeat: true }) && same();\n"
        "const kept = press('Backspace');\n"
        "console.log(JSON.stringify([second, held, kept, r.message(), r.any()]))",
        page=True,
    )
    second, held, kept, message, any_ = got
    assert second == ["> A\n\none\ntwo", 7]
    assert held  # holding Backspace to empty the box doesn't take the part away too
    assert not kept and message == "one\ntwo" and not any_


def test_a_draft_comes_back_as_its_parts_and_goes():
    got = run(
        "r.set('> A\\n\\none\\n\\n> B\\n\\ntwo'); const back = [rows(), r.message()];\n"
        "r.clear(); const gone = [rows(), r.message(), r.any()];\n"
        "console.log(JSON.stringify([back, gone]))",
        page=True,
    )
    assert got[0] == [
        ["quote: A", "words: one", "quote: B", "[box] two"],
        "> A\n\none\n\n> B\n\ntwo",
    ]
    assert got[1] == [["[box] "], "", False]


def test_each_chats_draft_is_kept_with_its_files():
    got = run(
        "const kept = {}; let writes = 0;\n"
        "global.localStorage = { getItem: (k) => kept[k] ?? null,\n"
        "  setItem: (k, v) => { writes += 1; kept[k] = v; } };\n"
        "kept.d = JSON.stringify({ old: 'from before' });  // as it was kept until 0.24\n"
        "const d = R.drafts('d', 3), file = { id: 'f1', name: 'a.png' };\n"
        "const before = d.get('old');\n"
        "d.keep('one', '> A\\n\\nwhy', [file]); d.keep('one', '> A\\n\\nwhy', [file]);\n"
        "const once = writes;\n"
        "d.add('one', 'like this', [{ id: 'f2' }]);  // said or read after it was left\n"
        "d.keep('two', 'later'); d.back('two', 'the first', [file]);  // it couldn't be sent\n"
        "d.add('three', '', [file]); d.keep('four', '  ');\n"
        "const all = ['old', 'one', 'two', 'three', 'four'].map((id) => d.get(id));\n"
        "d.keep('two'); d.keep('three');\n"
        "global.localStorage.setItem = () => { throw new Error('full'); }; d.keep('one', 'x');\n"
        "console.log(JSON.stringify([before, once, all, Object.keys(JSON.parse(kept.d))]))"
    )
    before, once, all_, left = got
    assert before == {"text": "from before", "files": []}
    assert once == 1  # nothing new: not written again
    f1 = {"id": "f1", "name": "a.png"}
    assert all_ == [
        {"text": "", "files": []},  # the oldest went: 3 at most
        {"text": "> A\n\nwhy like this", "files": [f1, {"id": "f2"}]},
        {"text": "the first\n\nlater", "files": [f1]},
        {"text": "", "files": [f1]},
        {"text": "", "files": []},
    ]
    assert left == ["one"]


def test_words_that_come_later_go_to_their_part():
    got = run(
        "r.add('A'); type('um one'); const part = r.current(); r.add('B'); type('two');\n"
        "const put = r.put(part, (t) => (t === 'um one' ? 'One.' : null));\n"
        "const not = r.put(part, () => null);\n"
        "locked = true; r.add('C'); r.go(0); locked = false;\n"
        "console.log(JSON.stringify([put, not, r.message(), left, box.value]))",
        page=True,
    )
    assert got[:3] == [True, False, "> A\n\nOne.\n\n> B\n\ntwo"]
    assert got[4] == "two"  # while it's dictated into, the box stays where it is


def test_earlier_messages_with_the_arrow_keys():
    script = """
      let box = "";
      const said = ["third", "second", "second", "first"];
      const r = R.recall({ list: () => said, typed: () => box, show: (text) => { box = text; } });
      const press = (key, more = {}) => {
        let taken = false;
        const mine = r.key({ key, preventDefault() { taken = true; }, ...more });
        return [mine && taken, box];
      };
      const all = [press("ArrowDown"), press("ArrowUp"), press("ArrowUp"),
        press("ArrowUp"), press("ArrowUp"), press("ArrowDown"), press("ArrowDown"),
        press("ArrowDown"), press("ArrowDown")];
      press("ArrowUp");
      box += " more";
      all.push(press("ArrowUp"), press("ArrowDown"));
      box = "";
      all.push(press("ArrowUp", { shiftKey: true }));
      press("ArrowUp"); r.stop();
      all.push(press("ArrowUp"));
      console.log(JSON.stringify(all));
    """
    assert run(script) == [
        [False, ""], [True, "third"], [True, "second"], [True, "first"], [True, "first"],
        [True, "second"], [True, "third"], [True, ""], [False, ""],
        [False, "third more"], [False, "third more"],
        [False, ""],
        [False, "third"],
    ]  # fmt: skip
