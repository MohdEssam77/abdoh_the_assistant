"""Checkpoints around each reply, "Changes in this reply", and Edit from here (story 309)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from abdoh_core.ai.agents.claude import ClaudeChat
from abdoh_core.ai.agents.codex import CodexChat
from codoh.engine import checkpoints as cp
from tests.codoh._helpers import codoh_world, items_of  # noqa: F401


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True,
                          check=True).stdout  # fmt: skip


def make_repo(folder: Path) -> Path:
    folder.mkdir(exist_ok=True)
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.email", "sam@example.com")
    git(folder, "config", "user.name", "Sam")
    (folder / ".gitignore").write_text("*.log\n")
    (folder / "a.txt").write_text("one\n")
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "first")
    return folder


def state_of(repo: Path) -> tuple:
    """What a checkpoint must never change: the branch, the index, the stash."""
    return (git(repo, "rev-parse", "HEAD"), git(repo, "diff", "--cached"),
            git(repo, "stash", "list"), git(repo, "branch", "--show-current"))  # fmt: skip


def test_checkpoints_leave_branch_index_and_stash_alone_and_put_files_back(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / "a.txt").write_text("two\n")
    git(repo, "stash", "-q")
    (repo / "a.txt").write_text("staged\n")
    git(repo, "add", "a.txt")  # something in the user's index
    (repo / "b.txt").write_text("untracked\n")
    (repo / "c.log").write_text("ignored\n")
    kept = state_of(repo)
    before = cp.snapshot(repo, f"{cp.PREFIX}/c1/1-before")
    (repo / "a.txt").write_text("changed by the reply\n")
    (repo / "b.txt").unlink()
    (repo / "sub").mkdir()
    (repo / "sub" / "d.txt").write_text("new\n")
    after = cp.snapshot(repo, f"{cp.PREFIX}/c1/1-after", parent=before)
    assert state_of(repo) == kept
    assert git(repo, "rev-parse", f"{cp.PREFIX}/c1/1-after").strip() == after
    assert git(repo, "rev-parse", f"{after}^").strip() == before  # git show = the reply
    assert {f["path"]: f["state"] for f in cp.changed(repo, before, after)} == {
        "a.txt": "changed", "b.txt": "deleted", "sub/d.txt": "added"}  # fmt: skip
    undo_at, back = cp.restore(repo, before, f"{cp.PREFIX}/c1/undo")
    assert sorted(f["path"] for f in back) == ["a.txt", "b.txt", "sub/d.txt"]
    assert (repo / "a.txt").read_text() == "staged\n" and (repo / "b.txt").exists()
    assert not (repo / "sub" / "d.txt").exists() and (repo / "c.log").read_text() == "ignored\n"
    assert state_of(repo) == kept  # the index still has what the user staged
    cp.restore(repo, undo_at, f"{cp.PREFIX}/c1/redo")
    assert (repo / "sub" / "d.txt").read_text() == "new\n" and not (repo / "b.txt").exists()
    assert cp.drop(repo, "c1") == 4
    assert git(repo, "for-each-ref", cp.PREFIX) == ""
    assert cp.root(tmp_path / "plain") is None


def test_a_project_without_git_has_no_checkpoints(tmp_path):
    (tmp_path / "plain").mkdir()
    with pytest.raises(cp.CheckpointError):
        cp.snapshot(tmp_path / "plain", f"{cp.PREFIX}/x/1")


def reply(world, cid, text, change=None, uuid=""):
    assert world.codoh.send(cid, text)["ok"]
    eng = world.engines[-1]
    if change:
        change()
    eng.on_event({"type": "session", "id": "s-1"})
    eng.on_event({"type": "text", "delta": f"Did: {text}"})
    eng.on_event({"type": "done", "ok": True, "uuid": uuid})
    return eng


def test_each_reply_says_what_it_changed_and_edit_from_here_takes_it_back(world):
    repo = make_repo(world.project)
    cid = world.new_chat()
    reply(world, cid, "make it blue", lambda: (repo / "a.txt").write_text("blue\n"), uuid="u-1")
    reply(world, cid, "add a footer", lambda: (repo / "f.txt").write_text("footer\n"), uuid="u-2")
    reply(world, cid, "just tell me the time")  # changed nothing: no line
    lines = items_of(world.codoh, cid, "changes")
    assert [(c["files"], c["added"]) for c in lines] == [(1, 1), (1, 1)]
    shown = git(repo, "show", "--name-only", "--format=", lines[1]["checkpoint"]).split()
    assert shown == ["f.txt"]

    users = items_of(world.codoh, cid, "user")
    peek = world.codoh.rewind_preview(cid, users[1]["id"])
    assert peek["can_files"] and peek["files"] == ["f.txt"] and peek["by_hand"] == []
    (repo / "f.txt").write_text("footer, by hand\n")
    assert world.codoh.rewind_preview(cid, users[1]["id"])["by_hand"] == ["f.txt"]

    done = world.codoh.rewind(cid, users[1]["id"], files=True)
    assert done["ok"] and done["text"] == "add a footer" and done["files"] == ["f.txt"]
    assert not (repo / "f.txt").exists() and (repo / "a.txt").read_text() == "blue\n"
    assert [u["text"] for u in items_of(world.codoh, cid, "user")] == ["make it blue"]
    sess = world.codoh._chat(cid).data["sessions"]["claude:claude"]
    assert sess == {"session": "s-1", "cut": {"at": "u-1"}}  # resumes up to the first reply

    assert world.codoh.rewind_undo(cid, done["undo"]) == {"ok": True}
    assert (repo / "f.txt").read_text() == "footer, by hand\n"
    assert len(items_of(world.codoh, cid, "user")) == 3
    assert not world.codoh.rewind_undo(cid, done["undo"])["ok"]  # once

    kept = world.codoh.rewind(cid, users[1]["id"], files=False)
    assert kept["ok"] and kept["files"] == [] and (repo / "f.txt").exists()
    eng = reply(world, cid, "add a header")
    assert "cut" not in world.codoh._chat(cid).data["sessions"]["claude:claude"]
    assert eng.sent == ["add a header"]  # no summary: its own session was cut
    eng.on_event({"type": "text", "delta": "…"})
    assert world.codoh.send(cid, "and more")["ok"]
    assert not world.codoh.rewind(cid, users[0]["id"])["ok"]  # never while a reply runs


def test_other_agents_cut_their_own_way(world):
    world.gemini = True
    cid = world.new_chat(account="gemini", model="gemini-4-neon-high")
    reply(world, cid, "first")
    reply(world, cid, "second")
    second = items_of(world.codoh, cid, "user")[1]["id"]
    assert world.codoh.rewind(cid, second)["ok"]
    data = world.codoh._chat(cid).data
    assert data["sessions"] == {} and "first" in data["handoff"]  # a fresh one, with a summary


def test_claude_code_resumes_a_copy_up_to_a_reply_and_codex_rolls_back(tmp_path):
    claude = ClaudeChat(Path("claude"), tmp_path, lambda e: None, session_id="s-1")
    claude.resume_at = "u-1"
    args = claude.command()
    assert args[args.index("--resume") :][:5] == ["--resume", "s-1", "--resume-session-at", "u-1",
                                                  "--fork-session"]  # fmt: skip

    calls = []

    class Server:
        def request(self, method, params):
            calls.append((method, params))
            return {"thread": {"id": "t-1"}} if method.startswith("thread/") else {}

        def notify(self, method):
            pass

    codex = CodexChat(Path("codex"), tmp_path, lambda e: None, session_id="t-1")
    codex._windows_sandbox = False
    codex.rollback_turns = 2
    codex._prepare(Server())
    assert ("thread/rollback", {"threadId": "t-1", "numTurns": 2}) in calls
    assert codex.rollback_turns == 0 and json.dumps(calls)
