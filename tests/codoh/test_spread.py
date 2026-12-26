""" "Let Codoh choose" among your computers (codoh/spread.py): a new chat begins on the one with
more room, and nothing changes while the setting is off."""

from __future__ import annotations

import pytest

from abdoh_core import awake
from abdoh_core.ai.runner import CLOUD, LOCAL
from codoh import spread
from codoh.engine import digests, parcel
from tests.codoh.test_machines import (  # noqa: F401
    Computer,
    items_of,
    mark,
    needs_git,
    pair,
    project,
    until,
)

LONG = "Please go through the settings page and make every label shorter, then look at them all."
IDLE = {"working": 0, "cores": 8, "battery": False}
DESK = {"id": "d", "name": "Studio PC", **IDLE}
MINI = {"id": "m", "name": "Mini", **IDLE, "cores": 4}


def test_a_computer_named_in_the_message():
    known = [DESK, MINI, {"id": "x", "name": "Studio"}]
    for text, want in (
        ("Run the tests on Studio PC", "d"),
        ("on my studio pc, fix the login", "d"),
        ("Lass das auf dem Mini laufen", "m"),
        ("on Studio please", "x"),
        ("The Mini cart is broken", None),
        ("on Minimal screens it breaks", None),
        ('He wrote:\n\n> do it on Mini\n\nWhat does it mean?', None),
    ):  # fmt: skip
        found = spread.named(text, known)
        assert (found or {}).get("id") == want, text


def test_a_quick_request_stays_here_and_nobody_is_asked():
    ask = lambda *a: pytest.fail("asked")  # noqa: E731
    assert spread.choose("Fix the typo", IDLE, [DESK], True, ask) == (LOCAL, "")
    assert spread.choose("Take a screenshot " + LONG, IDLE, [DESK], True, ask) == (LOCAL, "")


def test_the_orchestrator_chooses():
    asked = []

    def says(word):
        return lambda prompt, seconds: asked.append(prompt) or word

    busy = {**IDLE, "working": 1}
    assert spread.choose(LONG, busy, [DESK, MINI], True, says("2")) == (
        "m", "1 other chat works on this one")  # fmt: skip
    assert "HERE: the user's own computer (1 chat working, 8 processor cores)" in asked[0]
    assert "1: Studio PC" in asked[0] and "CLOUD" in asked[0] and LONG in asked[0]
    assert spread.choose(LONG, busy, [DESK], True, says("Here."))[0] == LOCAL
    assert spread.choose(LONG, busy, [DESK], True, says("cloud"))[0] == CLOUD
    assert spread.choose(LONG, busy, [DESK], False, says("cloud"))[0] == LOCAL  # it can't
    assert "CLOUD" not in asked[-1]
    assert spread.choose(LONG, busy, [DESK], True, says("7"))[0] == LOCAL


def test_without_an_ai_only_a_strained_computer_gives_work_away():
    assert spread.choose(LONG, IDLE, [DESK], True) == (LOCAL, "")
    assert spread.choose("Fix the typo", {**IDLE, "battery": True}, [MINI, DESK], True) == (
        "d", "this computer runs on battery")  # fmt: skip
    two = {**IDLE, "working": 2}
    assert spread.choose(LONG, two, [{**DESK, "working": 1}, MINI], True)[0] == "m"
    assert spread.choose("Migrate the whole project", two, [DESK], True)[0] == CLOUD
    assert spread.choose("Migrate the whole project", IDLE, [DESK], False) == (
        "d", "this looks like a longer job")  # fmt: skip


def test_only_a_computer_with_less_to_do_is_offered():
    one, two = {**DESK, "working": 1}, {**MINI, "working": 2}
    assert spread.freer(IDLE, [DESK, one]) == [DESK]
    assert spread.freer({**IDLE, "working": 2}, [DESK, one, two]) == [DESK, one]
    assert spread.freer({**IDLE, "working": 1, "battery": True}, [one, two]) == [one]
    assert spread.freer({**IDLE, "working": 3}, [{**DESK, "battery": True}]) == []


@pytest.fixture(name="two")
def two_computers(pair, monkeypatch):  # noqa: F811
    here, there = pair
    here.cfg.auto_computers = True
    project(here)
    (here.project / ".env").unlink()
    monkeypatch.setattr("codoh.engine.manager.on_battery", lambda: False)
    until(lambda: "load" in here.links.list()[0]["can"])
    return here, there


def begin(here: Computer, text: str, where: str = "auto") -> tuple[str, dict]:
    chat = here.new_chat()
    here.codoh.configure(chat, {"where": where})
    return chat, here.desk.send(chat, text)


def ended(here: Computer, got: dict) -> dict:
    jobs = lambda: here.links.moving()  # noqa: E731
    return until(lambda: next((j for j in jobs() if j["id"] == got["move"]
                               and j["state"] in ("done", "failed")), None))  # fmt: skip


@needs_git
def test_a_new_chat_begins_on_the_computer_it_names(two):
    here, there = two
    chat, got = begin(here, "Fix the login on Desktop")
    assert got["ok"] and got["queued"] and got["to_name"] == "Desktop"
    job = ended(here, got)
    assert job["state"] == "done" and job["new"] == mark(there.id, chat)
    eng = until(lambda: there.engines and there.engines[-1].sent and there.engines[-1])
    assert eng.sent[-1].rstrip().endswith("Fix the login on Desktop") and not here.engines
    notes = [i["text"] for i in items_of(there.codoh, chat, "note")]
    assert "Codoh picked Desktop for this: you asked for it." in notes
    there.end("Fixed.")
    assert here.desk.send(job["new"], "And the logout")["ok"]  # it stays there
    assert until(lambda: eng.sent[-1] == "And the logout")


@needs_git
def test_a_busy_computer_gives_a_new_chat_away(two):
    here, there = two
    for n in range(2):
        assert here.codoh.send(here.new_chat(), f"Job {n}")["ok"]  # both work now
    chat, got = begin(here, "Fix the typo")
    job = ended(here, got)
    assert job["state"] == "done", job
    until(lambda: there.engines and there.engines[-1].sent)
    notes = [i["text"] for i in items_of(there.codoh, chat, "note")]
    assert "Codoh picked Desktop for this: 2 other chats work on this one." in notes


@needs_git
def test_what_happened_in_the_other_chats_goes_along(two):
    here, there = two
    here.cfg.chat_summaries = True
    here.codoh.digests.after = lambda work, wait: None
    other = here.new_chat()
    here.reply(other, "Add dark mode", answer="It's in theme.css.")
    _, got = begin(here, "Fix the login on Desktop")
    assert ended(here, got)["state"] == "done"
    eng = until(lambda: there.engines and there.engines[-1].sent and there.engines[-1])
    assert "It's in theme.css." in eng.sent[0] and "what happened in the other" in eng.sent[0]
    assert not digests.path_of(there.project).exists()


@needs_git
def test_a_move_that_fails_lets_it_run_here(two, monkeypatch):
    here, there = two

    def full(*_args):
        raise OSError("full")

    monkeypatch.setattr(there.links.moves, "_save_chat", full)
    chat, got = begin(here, "Fix the login on Desktop")
    assert ended(here, got)["state"] == "failed"
    eng = until(lambda: here.engines and here.engines[-1].sent and here.engines[-1])
    assert "Fix the login on Desktop" in eng.sent[-1] and not there.engines
    until(lambda: here.codoh.store.load(chat)["where"] == "auto")
    assert any("It runs here after all." in i["text"] for i in items_of(here.codoh, chat, "note"))


@needs_git
def test_it_stays_here_when_it_should(two, monkeypatch):
    here, there = two
    busy = {**here.codoh.load(), "working": 3}
    monkeypatch.setattr(here.codoh, "load", lambda: busy)

    def stays(text="Fix the typo", where="auto"):
        chat, got = begin(here, text, where)
        assert got["ok"] and not got.get("move"), got
        here.end("Done.")
        return [i["text"] for i in items_of(here.codoh, chat, "note")]

    assert stays(where="local") == []  # it isn't left to Codoh
    here.cfg.auto_computers = False
    assert stays("Fix it on Desktop") == []
    here.cfg.auto_computers = True

    (here.project / ".env").write_text("KEY=1")  # it hardly runs there without it
    stays()
    (here.project / ".env").unlink()
    monkeypatch.setattr(parcel, "weight", lambda folder: spread.BIG + 1)
    stays()
    monkeypatch.undo()
    monkeypatch.setattr("codoh.engine.manager.on_battery", lambda: False)
    there.claude_ok = False  # not signed in there
    assert "Desktop can't do this now, so it runs here." in stays("Fix it on Desktop")

    chat = here.new_chat()
    here.reply(chat, "hello", answer="Hi")
    here.codoh.configure(chat, {"where": "auto"})
    assert not here.desk.send(chat, "Now on Desktop please").get("move")  # it has begun already


@needs_git
def test_private_files_are_named_when_you_ask_for_that_computer(two):
    here, there = two
    (here.project / ".env").write_text("KEY=1")
    chat, got = begin(here, "Fix the login on Desktop")
    job = ended(here, got)
    assert job["state"] == "done"
    notes = [i["text"] for i in items_of(there.codoh, chat, "note")]
    assert any("Private files stay here: .env." in n for n in notes)


def test_how_heavy_a_project_is(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"x" * 5000)
    assert parcel.weight(tmp_path) == 5000
    assert awake.on_battery() in (True, False)
