"""A chat saved as a document (ABDOH_EPIC_27.md, story 369): Markdown and a web page."""

import base64
import tracemalloc
from html.parser import HTMLParser
from pathlib import Path

import pytest
from PIL import Image

from codoh.engine import export, markdown
from tests.codoh._helpers import codoh_world  # noqa: F401
from tests.codoh.test_trash import talked

SAID = "See ![the page](big.png) and ![gone](no.png).\n\n- one\n- two"
BY = {"agent": "claude", "account": "claude", "model": "opus"}


class Page(HTMLParser):
    """The page's words, tags and addresses; fails on a tag that isn't closed."""

    VOID = {"meta", "img", "hr", "br"}

    def __init__(self, text: str):
        super().__init__()
        self.words, self.tags, self.links, self._open = "", [], [], []
        self.feed(text)
        assert self._open == []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.links += [v for k, v in attrs if k in ("href", "src")]
        assert not any(k.startswith("on") for k, _ in attrs)
        if tag not in self.VOID:
            self._open.append(tag)

    def handle_endtag(self, tag):
        assert self._open.pop() == tag

    def handle_data(self, data):
        self.words += data


@pytest.fixture
def chat(world):  # noqa: F811
    """A chat with a bit of everything, and pictures in its project."""
    world.cid = talked(world, "Look at <b>this</b> & fix it")
    found = world.codoh._chat(world.cid)
    folder = Path(found.data["folder"])
    Image.new("RGB", (3000, 2000), "red").save(folder / "big.png")
    found.add("assistant", by=BY, text=SAID)
    found.add("tool", by=BY, tool="Bash", title="Ran npm test", detail="npm test", diff="",
              output="48 passed <ok>\n```", ok=True, status="done", kind_of="command")  # fmt: skip
    found.add("changes", files=2, added=8, removed=3)
    found.add("user", text="With a picture", attachments=[
        {"id": "", "name": "big.png", "rel": "big.png", "kind": "image", "size": 9},
        {"id": "", "name": "notes.pdf", "rel": "", "kind": "file", "size": 9}])  # fmt: skip
    found.add("user", text="Never went", state="queued")
    world.save = lambda kind, steps=False: _saved(world, kind, steps)
    return world


def _saved(world, kind, steps):
    target = world.tmp / f"out.{kind}"
    done = world.codoh.export_chat(world.cid, kind, steps, target)
    assert done["ok"], done
    assert [p.name for p in world.tmp.glob("out*")] == [target.name]  # nothing half left
    target_text = target.read_text(encoding="utf-8")
    target.unlink()
    return target_text


@pytest.fixture(autouse=True)
def _tmp(request, tmp_path):
    if "world" in request.fixturenames:
        request.getfixturevalue("world").tmp = tmp_path


def test_the_web_page_has_everything_inside(chat):
    text = chat.save("html")
    page = Page(text)
    assert "Look at <b>this</b> & fix it" in page.words  # what you typed, not a tag
    assert "[Picture: gone]" in page.words and "2 files changed (+8" in page.words
    pictures = [x for x in page.links if x.startswith("data:image/")]
    assert len(pictures) == 2  # the answer's, and the one attached to a message
    data = base64.b64decode(pictures[0].split(",")[1])
    assert len(data) < 200_000
    assert "Attached: notes.pdf" in page.words
    assert "script" not in page.tags and "default-src 'none'" in text
    assert "npm test" not in text and "Never went" not in text


def test_the_steps_only_when_you_want_them(chat):
    page = Page(chat.save("html", steps=True))
    assert "Ran npm test" in page.words and "48 passed <ok>" in page.words
    assert "details" in page.tags
    assert "48 passed" not in chat.save("md")
    text = chat.save("md", steps=True)
    assert "- Ran npm test" in text
    assert "````\n48 passed <ok>\n```\n````" in text  # its ``` doesn't end the block


def test_markdown_is_what_was_written(chat):
    text = chat.save("md")
    assert text.startswith("# ")
    assert "## You" in text and "### Claude Code (opus)" in text
    assert "- one\n- two" in text and "Attached: big.png, notes.pdf" in text
    assert chat.codoh.export_text(chat.cid) == {"ok": True, "text": text}


def test_an_older_file_stays_when_it_cant_be_written(chat, monkeypatch):
    target = chat.tmp / "kept.html"
    target.write_text("before", encoding="utf-8")

    def broken(*a):
        yield "half"
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(export, "as_page", broken)
    done = chat.codoh.export_chat(chat.cid, "html", False, target)
    assert "No space left" in done["error"]
    assert target.read_text(encoding="utf-8") == "before"
    assert not list(chat.tmp.glob("*.part"))
    assert not chat.codoh.export_chat("nope", "html", False, target)["ok"]


def test_a_chat_that_isnt_open_stays_closed(chat):
    chat.codoh._save(chat.codoh._chat(chat.cid))
    chat.codoh._chats.clear()
    assert "- one" in chat.save("md")
    assert not chat.codoh._chats


def test_a_long_chat_doesnt_fill_the_memory(tmp_path):
    """25 MB of steps: written as they come, never the whole page at once."""
    big = "x" * 250_000
    items = [{"kind": "tool", "title": f"Step {n}", "output": big} for n in range(100)]
    parts = export.as_page({"title": "Long"}, items, True, str, lambda p: "", lambda i: [])
    tracemalloc.start()
    with open(tmp_path / "long.html", "w", encoding="utf-8") as file:
        file.writelines(parts)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert (tmp_path / "long.html").stat().st_size > 25_000_000
    assert peak < 6_000_000


@pytest.mark.parametrize(("title", "want"), [
    ("Fix login.html / signup?", "Fix login.html signup.md"), ("", "Chat.md"), ("...", "Chat.md"),
    ("a" * 200, "a" * 80 + ".md"), ("Räume\nzählen", "Räume zählen.md")])  # fmt: skip
def test_the_files_name(title, want):
    assert export.file_name(title, "md") == want


@pytest.mark.parametrize(("text", "want"), [
    ("**b** and *i* and ~~s~~", "<p><strong>b</strong> and <em>i</em> and <del>s</del></p>"),
    ("snake_case_name, 2 * 3 * 4", "<p>snake_case_name, 2 * 3 * 4</p>"),
    ("`a < b` **x**", "<p><code>a &lt; b</code> <strong>x</strong></p>"),
    ("[![CI](https://a.b/c.svg)](https://a.b) [**x**](https://c.d)",
     '<p><a href="https://a.b" rel="noopener noreferrer">CI</a> '
     '<a href="https://c.d" rel="noopener noreferrer"><strong>x</strong></a></p>'),
    ("[f](src/a.ts:4)", "<p>f</p>"), ("[x](javascript:alert)", "<p>x</p>"),
    ("<script>alert(1)</script>", "<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>"),
    ("3. three\n4. four", '<ol start="3"><li>three</li>\n<li>four</li></ol>'),
    ("- a\n  - b\n- c", "<ul><li>a\n<ul><li>b</li></ul></li>\n<li>c</li></ul>"),
    ("```py\na = 1\n```\nx", "<pre><code>a = 1</code></pre>\n<p>x</p>"),
    ("```\nnever closed", "<pre><code>never closed</code></pre>"),
    ("> q\n\nx", "<blockquote><p>q</p></blockquote>\n<p>x</p>"),
    ("| a |\n|---|\n| b |", "<table><tr><th>a</th></tr>\n<tr><td>b</td></tr></table>"),
    ("\x000\x00 and \x007\x00", "<p>0 and 7</p>"), ("", ""),
    ("- ", "<ul><li></li></ul>")])  # fmt: skip
def test_markdown_as_html(text, want):
    assert markdown.html(text) == want
