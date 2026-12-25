"""Several chats, and you, in one folder: each reply shows and takes back only its own changes."""

from __future__ import annotations

import os
import time

import pytest

from codoh.engine import call_context, whose
from codoh.engine import checkpoints as cp
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401
from tests.codoh.test_checkpoints import git, make_repo


class Working:
    """A chat with an agent that says what it does, as the real ones."""

    def __init__(self, world, text="go"):
        self.world, self.id, self.n = world, world.new_chat(), 0
        self.folder = world.project
        self.asks(text)

    def asks(self, text):
        assert self.world.codoh.send(self.id, text)["ok"]
        self.agent = self.world.codoh._chat(self.id).proc

    def begins(self, name="Bash", **data):
        self.n += 1
        key = f"t{self.n}"
        self.agent.on_event({"type": "tool", "id": key, "name": name, "input": data})
        return lambda ok=True: self.agent.on_event(
            {"type": "tool_result", "id": key, "ok": ok, "output": ""}
        )

    def edits(self, name, text, tool="Edit"):
        done = self.begins(tool, file_path=str(self.folder / name))
        (self.folder / name).write_text(text)
        done()

    def ends(self):
        self.agent.on_event({"type": "done", "ok": True})
        return items_of(self.world.codoh, self.id, "changes")

    def first(self):
        return items_of(self.world.codoh, self.id, "user")[0]["id"]

    def peek(self):
        got = self.world.codoh.rewind_preview(self.id, self.first())
        return got["files"], {o["path"]: o["why"] for o in got["others"]}


@pytest.fixture
def repo(world):
    repo = make_repo(world.project)
    for name in ("b.txt", "c.txt"):
        (repo / name).write_text("one\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "more")
    return repo


def test_another_chats_changes_are_not_this_ones(world, repo):
    mine, other = Working(world), Working(world)
    mine.edits("a.txt", "mine\n")
    other.edits("b.txt", "theirs\n")
    other.edits("new.txt", "theirs\n", "Write")
    (repo / "c.txt").write_text("by hand\n")
    (line,) = mine.ends()
    assert (line["files"], line["added"], line.get("unsure")) == (1, 1, ["c.txt"])
    shown = git(repo, "show", "--name-only", "--format=", line["checkpoint"]).split()
    assert shown == ["a.txt"]  # what the card opens
    assert mine.peek() == (["a.txt"], {"c.txt": "unsure"})

    done = world.codoh.rewind(mine.id, mine.first(), files=True)
    assert done["files"] == ["a.txt"] and (repo / "a.txt").read_text() == "one\n"
    assert (repo / "b.txt").read_text() == "theirs\n" and (repo / "new.txt").exists()
    assert (repo / "c.txt").read_text() == "by hand\n"
    (repo / "b.txt").write_text("theirs, going on\n")  # meanwhile: Undo leaves it too
    assert world.codoh.rewind_undo(mine.id, done["undo"])["ok"]
    assert (repo / "a.txt").read_text() == "mine\n"
    assert (repo / "b.txt").read_text() == "theirs, going on\n"
    assert {f for (f,) in [(line["files"],) for line in other.ends()]} == {2}


def test_a_reply_that_only_talked_while_others_worked_shows_nothing(world, repo):
    mine, other = Working(world), Working(world)
    mine.begins("Read", file_path=str(repo / "a.txt"))()
    other.edits("a.txt", "theirs\n")
    (repo / "c.txt").write_text("by hand\n")
    assert mine.ends() == [] and mine.peek() == ([], {})


def test_the_same_file_changed_by_both_is_left_unless_ticked(world, repo):
    mine, other = Working(world), Working(world)
    mine.edits("a.txt", "mine\n")
    other.edits("a.txt", "mine and theirs\n")
    assert mine.ends()[0]["files"] == 1 and mine.peek() == ([], {"a.txt": "shared"})
    done = world.codoh.rewind(mine.id, mine.first(), files=True)
    assert done["ok"] and done["files"] == []
    assert (repo / "a.txt").read_text() == "mine and theirs\n"


def test_changed_again_later_by_another_chat(world, repo):
    mine = Working(world)
    mine.edits("a.txt", "mine\n")
    mine.edits("b.txt", "mine\n")
    mine.ends()
    other = Working(world)
    other.edits("a.txt", "theirs\n")
    other.edits("c.txt", "theirs\n")
    other.ends()
    assert mine.peek() == (["b.txt"], {"a.txt": "later"})
    done = world.codoh.rewind(mine.id, mine.first(), files=True, also=["a.txt", "c.txt"])
    assert done["files"] == ["a.txt", "b.txt"]  # c.txt was never its own: not even when asked
    assert (repo / "c.txt").read_text() == "theirs\n"


def test_a_file_goes_back_to_just_before_this_chat_changed_it(world, repo):
    mine = Working(world)
    mine.edits("a.txt", "mine\n")
    mine.ends()
    (repo / "b.txt").write_text("by hand, first\n")
    mine.asks("more")
    mine.edits("b.txt", "mine\n")
    mine.ends()
    assert mine.peek() == (["a.txt", "b.txt"], {})
    world.codoh.rewind(mine.id, mine.first(), files=True)
    assert (repo / "a.txt").read_text() == "one\n"
    assert (repo / "b.txt").read_text() == "by hand, first\n"  # not "one": that was you


def test_a_failed_edit_and_a_folder_with_brackets(world, repo):
    (repo / "[id]").mkdir()
    (repo / "i").mkdir()
    (repo / "i" / "x.txt").write_text("one\n")
    mine = Working(world)
    done = mine.begins("Edit", file_path=str(repo / "a.txt"))
    done(False)
    (repo / "a.txt").write_text("by hand\n")
    mine.edits("[id]/x.txt", "mine\n", "Write")
    assert mine.ends()[0]["files"] == 1
    (repo / "i" / "x.txt").write_text("by hand\n")
    assert world.codoh.rewind(mine.id, mine.first(), files=True)["files"] == ["[id]/x.txt"]
    assert not (repo / "[id]" / "x.txt").exists()
    assert (repo / "i" / "x.txt").read_text() == "by hand\n"
    assert (repo / "a.txt").read_text() == "by hand\n"


def test_chats_from_before_this_was_known(world, repo):
    mine = Working(world)
    mine.edits("a.txt", "mine\n")
    (repo / "b.txt").write_text("somebody\n")
    mine.ends()
    record = world.codoh._chat(mine.id).data["checkpoints"][0]
    for name in ("own", "shared", "unsure", "since"):
        record.pop(name, None)
    assert mine.peek() == (["a.txt"], {})
    mine.asks("run it")
    mine.begins()()
    (repo / "c.txt").write_text("somebody\n")
    mine.ends()
    world.codoh._chat(mine.id).data["checkpoints"][1].pop("own", None)
    assert mine.peek() == (["a.txt"], {"c.txt": "unsure"})


def test_a_call_hears_only_the_chats_own_changes(world, repo):
    mine, other = Working(world), Working(world)
    mine.edits("a.txt", "mine\n")
    other.edits("b.txt", "theirs\n")
    mine.ends()
    said = call_context._code(repo, world.codoh._chat(mine.id).data["checkpoints"])
    assert "a.txt" in said[0] and "b.txt" not in said[0]


# ----- commands: by the time a file was written -----


@pytest.fixture
def clock(tmp_path):
    class Clock:
        now = time.time() - 5000

        def __call__(self):
            return self.now

        def writes(self, name, at):
            (tmp_path / name).write_text("x")
            os.utime(tmp_path / name, (at, at))

    return Clock()


def ran(steps, clock, chat, key, start, end, kind="command", path="", text=""):
    clock.now = start
    steps.began(chat, key, str(clock.folder), {"kind": kind, "path": path, "title": text})
    if end:
        clock.now = end
        steps.ended(chat, key)


def test_commands_by_when_the_file_was_written(tmp_path, clock):
    clock.folder, start = tmp_path, clock.now
    steps = whose.Steps(clock)
    ran(steps, clock, "me", "1", start + 100, start + 200, text="echo > mine; echo > Named")
    ran(steps, clock, "you", "2", start + 150, start + 300, text="echo > theirs")
    ran(steps, clock, "me", "5", start + 700, start + 705)
    ran(steps, clock, "you", "3", start + 400, start + 410, "edit", "edited.txt")
    ran(steps, clock, "me", "4", start + 405, 0, text="> running")  # still going
    written = {"mine": 120, "long": 120, "both": 170, "named": 170, "theirs": 170, "short": 702,
               "yours": 250, "between": 350, "edited.txt": 406, "running": 900,
               "copied": -9000}  # fmt: skip
    for name, at in written.items():
        clock.writes(name, start + at)
    names = [*written, "deleted"]
    got = steps.judge("me", tmp_path, names, start)
    assert got == {"mine": "own", "long": "unsure", "both": "unsure", "named": "own",
                   "theirs": "other", "short": "own", "yours": "other", "between": "unsure",
                   "edited.txt": "other", "running": "own", "copied": "unsure",
                   "deleted": "unsure"}  # fmt: skip
    # Another project's commands say nothing here
    got = steps.judge("me", tmp_path, names, start, lambda folder: False)
    assert {n for n, v in got.items() if v == "own"} == {
        "mine", "named", "short", "running", "copied", "deleted"}  # fmt: skip


def test_saved_again_by_hand_during_the_reply(tmp_path, clock):
    clock.folder, start = tmp_path, clock.now
    steps = whose.Steps(clock)
    ran(steps, clock, "me", "1", start + 10, start + 11, "edit", "a.txt")
    clock.writes("a.txt", start + 11)
    assert steps.judge("me", tmp_path, ["a.txt"], start) == {"a.txt": "own"}
    clock.writes("a.txt", start + 60)
    assert steps.judge("me", tmp_path, ["a.txt"], start) == {"a.txt": "shared"}


def test_names_of_many_checkpoints_at_once(world, repo):
    shots = [cp.snapshot(repo, "")]
    for name in ("a.txt", "b.txt", "a.txt"):
        (repo / name).write_text(f"{len(shots)}\n")
        shots.append(cp.snapshot(repo, "", parent=shots[-1]))
    pairs = list(zip(shots, shots[1:], strict=False)) + [(shots[0], shots[-1])]
    pairs.insert(1, (shots[1], shots[1]))
    assert cp.names(repo, pairs) == [["a.txt"], [], ["b.txt"], ["a.txt"], ["a.txt", "b.txt"]]
