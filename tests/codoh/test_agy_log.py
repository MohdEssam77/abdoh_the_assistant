"""Antigravity's own records on the Spending page (codoh/engine/agy_log.py)."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing

import pytest

from codoh.engine import agy_log, spending
from tests.codoh.test_spending import NOW, desk, plan  # noqa: F401

HOUR = 3600


def number(value: int) -> bytes:
    out = b""
    while value > 127:
        out, value = out + bytes([value & 127 | 128]), value >> 7
    return out + bytes([value])


def message(*fields) -> bytes:
    out = b""
    for field, value in fields:
        if isinstance(value, int):
            out += number(field << 3) + number(value)
        else:
            value = value.encode() if isinstance(value, str) else value
            out += number(field << 3 | 2) + number(len(value)) + value
    return out


def answer(name, step, given=1000, output=100, cached=0, shown="Gemini 4 Neon (High)",
           inner="gemini-4-neon"):  # fmt: skip
    """A row of gen_metadata, as Antigravity writes it."""
    used = message((1, 1535), (2, given), (3, output), (5, cached), (6, 24), (7, name),
                   (9, output), (10, 0))  # fmt: skip
    inside = [(3, 1535), (4, used), (21, shown)] + ([(19, inner)] if inner else [])
    return message((2, number(step) + number(step + 1)), (4, "some-id"), (1, message(*inside)))


def talk(home, *answers, name="one", ago=1.0, folder="file:///C:/work/my%20site",
         place="antigravity-cli"):  # fmt: skip
    """A conversation's database, its steps `ago` hours old."""
    path = home / ".gemini" / place / "conversations" / f"{name}.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE gen_metadata (idx integer PRIMARY KEY, data blob, size integer)")
        db.execute("CREATE TABLE steps (idx integer PRIMARY KEY, metadata blob)")
        db.execute("CREATE TABLE trajectory_metadata_blob (id text, data blob)")
        db.executemany("INSERT INTO gen_metadata VALUES (?, ?, 0)", enumerate(answers))
        at = message((1, message((1, int(NOW - ago * HOUR)), (2, 5))))
        db.executemany("INSERT INTO steps VALUES (?, ?)", [(n, at) for n in range(20)])
        root = message((1, message((1, folder))))
        db.execute("INSERT INTO trajectory_metadata_blob VALUES ('main', ?)", (root,))
    return path


def said(desk, ago=1.0):  # noqa: F811
    """A reply as Codoh itself writes it down."""
    file = desk.tmp / "spending" / "replies.jsonl"
    file.parent.mkdir(exist_ok=True)
    line = {"at": NOW - ago * HOUR, "id": os.urandom(4).hex(), "account": "gemini",
            "model": "gemini-4-neon-high", "folder": "", "input": 7, "output": 1}  # fmt: skip
    with file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def test_geminis_answers_from_before_and_outside_codoh_are_there(desk):  # noqa: F811
    talk(desk.home, answer("a", 0, cached=5000), answer("b", 2))
    talk(desk.home, answer("c", 0), name="app", place="antigravity", ago=50)
    report = desk.read(desk.make())
    gemini = plan(report, "gemini")
    assert (gemini["replies"], gemini["tokens"]) == (2, 1100 + 5000 + 1100)
    (model,) = gemini["models"]
    assert (model["model"], model["known"]) == ("gemini-4-neon-high", True)
    assert (model["input"], model["cached"], model["output"]) == (2000, 5000, 200)
    assert plan(report, "gemini", "week")["replies"] == 3
    assert report["day"]["projects"][0]["name"] == "my site"


def test_only_what_is_new_counts_also_after_a_restart(desk, monkeypatch):  # noqa: F811
    talk(desk.home, answer("a", 0))
    one = desk.make()
    assert plan(desk.read(one), "gemini")["replies"] == 1
    reads = []
    real = agy_log.read
    monkeypatch.setattr(agy_log, "read", lambda p: reads.append(p) or real(p))
    one = desk.make()
    assert plan(desk.read(one), "gemini")["replies"] == 1 and not reads
    talk(desk.home, answer("a", 0), answer("b", 2), answer("c", 4))
    talk(desk.home, answer("a", 0), name="copy")  # a copied conversation has it again
    assert plan(desk.read(one), "gemini")["replies"] == 3 and len(reads) == 2


def test_an_answer_still_in_the_wal_file_is_read(desk):  # noqa: F811
    path = talk(desk.home, answer("a", 0))
    with closing(sqlite3.connect(path)) as db:  # Antigravity has it open
        db.execute("PRAGMA journal_mode=WAL")
        one = desk.make()
        assert plan(desk.read(one), "gemini")["replies"] == 1
        db.execute("INSERT INTO gen_metadata VALUES (1, ?, 0)", (answer("b", 2),))
        db.commit()
        assert plan(desk.read(one), "gemini")["replies"] == 2


def test_a_reply_codoh_wrote_down_too_counts_once(desk):  # noqa: F811
    said(desk)
    said(desk, ago=72)  # a day Antigravity's records say nothing about
    one = desk.make()
    assert plan(desk.read(one), "gemini", "week")["replies"] == 2
    talk(desk.home, answer("a", 0))
    report = desk.read(one)
    assert plan(report, "gemini")["tokens"] == 1100
    assert plan(report, "gemini", "week")["tokens"] == 1100 + 8


def test_what_an_earlier_version_kept_stays(desk):  # noqa: F811
    hour = int(NOW // HOUR) - 2
    counts = [10, 0, 0, 0, 5, 0, 1, 0.0]
    models = {"claude": "claude-opus-5-6", "gemini": "gemini-4-neon-high"}
    rows = [[hour, account, model, "", 0, False, *counts] for account, model in models.items()]
    kept = {"version": 2, "files": {}, "seen": {}, "rows": rows}
    (desk.tmp / "spending").mkdir()
    (desk.tmp / "spending" / "index.json").write_text(json.dumps(kept), encoding="utf-8")
    talk(desk.home, answer("a", 0))
    report = desk.read(desk.make())
    assert plan(report, "claude")["tokens"] == 15  # its log is long gone
    assert plan(report, "gemini")["tokens"] == 1100  # not the same reply twice
    kept = json.loads((desk.tmp / "spending" / "index.json").read_text(encoding="utf-8"))
    assert kept["version"] == spending.VERSION == 3


def test_what_it_does_not_know_is_left_out(desk):  # noqa: F811
    folder = desk.home / ".gemini" / "antigravity-cli" / "conversations"
    talk(desk.home, b"\xff\xff", message((1, "x")), message((2, 0), (1, message((3, 5)))),
         answer("late", 90), answer("good", 0))  # fmt: skip
    (folder / "broken.db").write_bytes(b"not a database, but long enough to look at" * 40)
    with closing(sqlite3.connect(folder / "other.db")) as db, db:
        db.execute("CREATE TABLE something (x integer)")
    assert plan(desk.read(desk.make()), "gemini")["replies"] == 1


@pytest.mark.parametrize(("shown", "inner", "wanted"), [
    ("Gemini 4 Neon (XHigh)", "gemini-4-neon-control", "gemini-4-neon-xhigh"),
    ("Gemini Neon (High)", "gemini-4-neon", "gemini-4-neon-high"),
    ("Claude Opus 5.5 (Low)", "claude-opus-5-5-low", "claude-opus-5-5-low"),
    ("Gemini Neon (High)", "", "gemini-neon-high"),
    ("Gemini 4 Neon", "", "gemini-4-neon"), ("", "gemini-4-neon", "gemini-4-neon"), ("", "", ""),
])  # fmt: skip
def test_the_models_name(shown, inner, wanted):
    assert agy_log.model_name(shown, inner) == wanted


def test_an_answer_without_its_inner_name_gets_its_neighbours(desk):  # noqa: F811
    path = talk(desk.home, answer("a", 0, shown="Gemini Neon (High)", inner=""),
                answer("b", 2, shown="Gemini Neon (High)"))  # fmt: skip
    assert {a["model"] for a in agy_log.read(path)} == {"gemini-4-neon-high"}
