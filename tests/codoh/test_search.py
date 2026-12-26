"""Search inside every chat and in a project's files (ABDOH_EPIC_27.md)."""

import json
import subprocess
import time

import pytest

from codoh.engine import search
from codoh.engine.search import ChatSearch, TextSearch, around, hits_in, in_files, words_of
from codoh.engine.store import CodohStore
from codoh.machines import Desk, mark
from codoh.phone import views
from tests.codoh._helpers import codoh_world  # noqa: F401


def said(*texts, kind="assistant"):
    return [{"id": f"i{n}", "kind": kind, "text": t} for n, t in enumerate(texts)]


@pytest.fixture
def kept(tmp_path):
    store = CodohStore(tmp_path)
    store.live = {}

    def add(chat_id, items, updated, **more):
        store.save({"id": chat_id, "title": chat_id, "folder": "C:\\x", "agent": "claude",
                    "account": "claude", "updated": updated, "items": items, **more})  # fmt: skip

    store.add = add
    store.look = ChatSearch(store, store.live.get)
    store.found = lambda typed, **how: [c["chat"] for c in store.look.find(typed, **how)["chats"]]
    return store


def test_all_words_in_one_message_in_any_order_and_case(kept):
    kept.add("old", said("The Dark mode toggle", "something else"), 1)
    kept.add("new", said("dark", "mode"), 2)  # not in one message
    kept.add("tool", [{"id": "a", "kind": "tool", "text": "dark mode"}], 3)  # not what was said
    assert kept.found("mode DARK") == ["old"]
    assert kept.found("dark") == ["new", "old"]  # the latest first
    assert kept.found("  ") == []


def test_what_looks_different_in_the_file_is_found(kept):
    kept.add("a", said('Say "hello"\nfrom C:\\code\\app'), 1)
    kept.add("b", said("Größe ändern, ÜBUNG, مرحبا بالعالم, Straße"), 2)
    assert kept.found('"hello" c:\\code') == ["a"]
    assert kept.found('hello" from') == ["a"]
    for typed in ("grösse", "größe", "übung", "بالعالم", "straße", "Ändern"):
        assert kept.found(typed) == ["b"], typed


def test_three_hits_the_latest_first_with_the_words_around(kept):
    kept.add("a", said(*[f"{n} " + "left " * 40 + "Needle" + " right" * 60 for n in range(5)]), 1)
    hits = kept.look.find("needle")["chats"][0]["hits"]
    assert [h["item"] for h in hits] == ["i4", "i3", "i2"]
    assert hits[0]["text"].startswith("…left ") and hits[0]["text"].endswith("…")
    assert "Needle right" in hits[0]["text"] and len(hits[0]["text"]) < 200
    assert around("ẞ " * 3 + "x needle", ["needle"]).endswith("needle")


def test_a_longer_word_looks_only_where_the_shorter_one_was(kept, monkeypatch):
    kept.add("a", said("dark"), 1)
    kept.add("b", said("light"), 2)
    read = []
    real = search.read_bytes
    monkeypatch.setattr(search, "read_bytes", lambda p: read.append(p.stem) or real(p))
    assert kept.found("dar") == ["a"] and sorted(read) == ["a", "b"]
    read.clear()
    assert kept.found("dark") == ["a"] and read == ["a"]
    time.sleep(0.02)
    kept.add("b", said("now darker"), 3)  # changed since: looked at again
    assert kept.found("dark") == ["b", "a"]
    assert kept.found("lig") == [] and kept.found("light") == []
    assert kept.found("da") == ["b", "a"]  # a shorter one starts over


def test_after_its_time_it_stops_and_goes_on_from_there(kept):
    now = [0.0]
    kept.look._clock = lambda: now.__setitem__(0, now[0] + 1) or now[0]  # a second each time
    for n in range(1, 8):
        kept.add(f"c{n}", said("word"), n)
    first = kept.look.find("word", seconds=2.5)
    assert first["older"] and len(first["chats"]) < 7
    rest, older = [c["chat"] for c in first["chats"]], first["older"]
    while older:
        more = kept.look.find("word", before=older, seconds=2.5)
        rest, older = rest + [c["chat"] for c in more["chats"]], more["older"]
    assert rest == [f"c{n}" for n in range(7, 0, -1)]


def test_an_open_chat_is_searched_as_it_is_now(kept):
    kept.add("a", said("before"), 1)
    kept.live["a"] = said("before", "not saved yet")
    assert kept.found("saved yet") == ["a"]


def test_a_damaged_or_missing_chat_doesnt_stop_it(kept):
    for n, name in enumerate(("a", "b", "c")):
        kept.add(name, said("word"), n + 1)
    kept.chat_path("b").write_text('{"word": ')
    kept.chat_path("c").unlink()
    assert kept.found("word") == ["a"]


def test_only_files_that_have_the_words_are_parsed(kept, monkeypatch):
    for n in range(5):
        kept.add(f"c{n}", said("hello there" if n else "needle"), n)
    parsed = []
    real = json.loads
    monkeypatch.setattr(search.json, "loads", lambda data: parsed.append(1) or real(data))
    kept.store_rows = kept.chats()
    monkeypatch.setattr(kept, "chats", lambda: kept.store_rows)
    assert kept.found("needle") == ["c0"] and len(parsed) == 1


def test_words(kept):
    assert words_of("  Dark  dark MODE ") == ["dark", "mode"]
    assert len(words_of(" ".join(map(str, range(50))))) == search.WORDS
    assert hits_in([None, {"kind": "user"}, *said("a")], ["a"])[0]["kind"] == "assistant"


def test_from_the_phone_and_of_another_computer(world):  # noqa: F811
    chat = world.new_chat()
    world.codoh._chats[chat].items += said("Where is the needle?", kind="user")
    got = views.get(world.codoh, "/api/codoh/search", {"q": "needle"}, False)
    assert [c["chat"] for c in got["chats"]] == [chat]

    class There:
        def call(self, machine, name, *args):
            assert (machine, name) == ("0a0b0c0d", "search_chats")
            return world.codoh.search_chats(*args)

    desk = Desk(world.codoh, There())
    there = desk.search_chats("needle", 0, "0a0b0c0d")["chats"][0]
    assert there["chat"] == mark("0a0b0c0d", chat)
    assert there["folder"] == mark("0a0b0c0d", str(world.project))


# ----- files -----


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


def fill(root):
    (root / "src").mkdir()
    (root / "src" / "übung.py").write_text("a = 1\n    Needle = 2\n", encoding="utf-8")
    (root / "new.txt").write_text("a [needle] here\nneedle\n")
    (root / "photo.png").write_bytes(b"\0\1needle")
    (root / "long.js").write_text("x" * 5000 + "needle" + "y" * 5000)
    (root / "secret.log").write_text("needle")
    (root / ".gitignore").write_text("*.log\n")


def places(found):
    return sorted((x["path"], x["line"]) for x in found["lines"])


WANTED = [("long.js", 1), ("new.txt", 1), ("new.txt", 2), ("src/übung.py", 2)]


def test_in_files_with_git_and_without(tmp_path):
    fill(tmp_path)
    look, names = TextSearch(), lambda: [p.relative_to(tmp_path).as_posix() for p in
                                         tmp_path.rglob("*") if p.is_file()]  # fmt: skip
    plain = look.find(tmp_path, "needle", names)
    assert places(plain) == [*WANTED[:3], ("secret.log", 1), WANTED[3]]
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "src")
    with_git = look.find(tmp_path, " needle ", lambda: pytest.fail("git knows"))
    assert places(with_git) == WANTED
    texts = {x["path"]: x["text"] for x in with_git["lines"]}
    assert texts["src/übung.py"] == "Needle = 2"
    assert "needle" in texts["long.js"] and len(texts["long.js"]) < 300
    assert look.find(tmp_path / "src", "needle", list)["lines"][0]["path"] == "übung.py"
    assert look.find(tmp_path, "[needle]", list)["lines"][0]["line"] == 1  # no pattern
    assert look.find(tmp_path, "--needle", list) == {"ok": True, "lines": [], "more": False}
    assert look.find(tmp_path, "", list)["lines"] == []


def test_two_hundred_lines_are_enough_and_a_new_search_ends_the_old(tmp_path):
    (tmp_path / "many.txt").write_text("needle\n" * 900)
    found = in_files(tmp_path, ["many.txt", "gone.txt"], "needle", lambda: False)
    assert len(found) >= 200
    for _ in range(2):  # without git, then with it
        got = TextSearch().find(tmp_path, "needle", lambda: ["many.txt"])
        assert len(got["lines"]) == 200 and got["more"]
        git(tmp_path, "init", "-q")
    assert in_files(tmp_path, ["many.txt"], "needle", lambda: True) == []


def test_only_a_project_codoh_knows_is_searched_from_the_phone(world, tmp_path):  # noqa: F811
    world.new_chat()
    (world.project / "a.txt").write_text("needle")
    ask = {"folder": str(world.project), "q": "needle"}
    got = views.get(world.codoh, "/api/codoh/search_text", ask, False)
    assert got["lines"] == [{"path": "a.txt", "line": 1, "text": "needle"}]
    with pytest.raises(LookupError):
        views.get(world.codoh, "/api/codoh/search_text", {**ask, "folder": str(tmp_path)}, False)
    assert not world.codoh.search_text(str(tmp_path / "gone"), "x")["ok"]


def test_the_words_around_come_without_the_messages_marks():
    text = "### What changed 1. **`dailySummary`** spreads"
    assert around(text, ["spreads"]) == "What changed 1. dailySummary spreads"
    assert around("run `a**b` now", ["a**b"]) == "run `a**b` now"  # what was looked for stays
