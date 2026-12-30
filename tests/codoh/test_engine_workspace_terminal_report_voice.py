"""Tests for ``codoh.engine.workspace``, ``terminal``, ``report``, and ``voice``."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from codoh.engine import report, voice, workspace
from codoh.engine.terminal import TerminalManager, TerminalSession
from tests.codoh._helpers import codoh_world  # noqa: F401


def _wait_idle(session: TerminalSession, timeout: float = 45.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = session.poll(0)
        if not snap["running"]:
            return snap
        time.sleep(0.05)
    raise AssertionError("Terminal command did not finish in time")


def test_workspace_tree_search_preview_document_and_traversal_guard(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "hello.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Title\nHello\n", encoding="utf-8")

    listed = workspace.list_dir(tmp_path)
    assert listed["ok"]
    names = [e["name"] for e in listed["entries"]]
    assert "src" in names and "README.md" in names

    found = workspace.find_files(tmp_path, "hello")
    assert found["ok"] and any(f["path"] == "src/hello.py" for f in found["files"])

    preview = workspace.read_file_preview(tmp_path, "src/hello.py")
    assert preview["ok"] and any("x = 1" in ln for ln in preview["lines"])

    doc = workspace.read_document(tmp_path, "README.md")
    assert doc["ok"] and "# Title" in doc["text"]

    escaped = workspace.read_file_preview(tmp_path, "../outside.txt")
    assert escaped["ok"] is False


def test_terminal_session_and_manager_tabs(tmp_path: Path):
    sub = tmp_path / "sub"
    sub.mkdir()
    mgr = TerminalManager()
    tabs = mgr.list_sessions("c1", tmp_path)
    assert len(tabs) == 1 and tabs[0]["id"] == "t1"

    s1 = mgr.session("c1", tmp_path, term_id="t1")
    assert s1.run("echo codoh-standalone")["ok"]
    snap = _wait_idle(s1)
    assert snap["exit_code"] == 0
    assert any("codoh-standalone" in line["text"] for line in snap["lines"])

    assert s1.run("cd sub")["ok"]
    assert s1.cwd == sub.resolve()

    created = mgr.new_session("c1", tmp_path)
    assert created["ok"] and len(created["terminals"]) == 2
    assert mgr.close_session("c1", created["terminal"]["id"])["ok"]
    mgr.close_all()


def test_exit_closes_the_terminal_its_typed_in(world, tmp_path: Path):
    cid = world.new_chat()
    other = world.codoh.term_new(cid)["terminal"]["id"]
    # Also while something runs there: it's stopped, like when a terminal window closes
    session = world.codoh.terminals.session(cid, world.codoh._terminal_folder(cid), other)
    session.run("ping -n 30 127.0.0.1" if sys.platform == "win32" else "sleep 30")
    assert session.running
    closed = world.codoh.term_run(cid, "exit", other)
    assert closed["ok"] and closed["closed"] and closed["term_id"] == other
    assert [t["id"] for t in closed["terminals"]] == ["t1"] and closed["active_id"] == "t1"
    assert not _wait_idle(session)["running"]
    # Not a program that only begins like it
    assert "closed" not in world.codoh.term_run(cid, "exiting", "t1")
    _wait_idle(world.codoh.terminals.session(cid, world.codoh._terminal_folder(cid), "t1"))
    closed = world.codoh.term_run(cid, " EXIT 0 ", "t1")
    assert closed["closed"] and closed["terminals"] == [] and closed["active_id"] == ""
    again = world.codoh.term_list(cid)["terminals"]  # opened again: a new one
    assert [t["name"] for t in again] == ["Terminal 1"]
    assert world.codoh.term_poll(cid, 0, "t1")["lines"] == []


def test_report_describes_chats_with_standalone_codoh_wording(world):
    empty_txt = report.report(world.codoh, "what is Codoh doing?", now=world.clock())
    assert "no chats yet" in empty_txt
    assert "Abdoh's coding" not in empty_txt

    cid = world.new_chat()
    world.codoh.viewing = cid
    world.codoh.send(cid, "fix tests")
    eng = world.engines[-1]
    eng.on_event({"type": "text", "delta": "All 12 tests now pass."})
    eng.on_event({"type": "done"})

    rep = report.report(world.codoh, "status?", now=world.clock())
    assert "All 12 tests now pass." in rep
    assert "Abdoh's coding assistant" not in rep
    assert report.ago(world.clock() - 120, world.clock()) == "2 minutes ago"
    assert report.todo_list(
        [{"kind": "tool", "kind_of": "todo", "detail": '[{"text": "Ship", "status": "completed"}]'}]
    ) == [("Ship", "done")]


def test_voice_act_and_spoken_summary_helpers(world, tmp_path: Path):
    roots = [tmp_path]
    portfolio = tmp_path / "my_portfolio"
    portfolio.mkdir()

    assert voice.find_folder("my portfolio", [], roots) == portfolio

    res = voice.act(world.codoh, "new | my portfolio | add dark mode", roots=roots)
    assert res.said == "" and res.chat and res.show is True
    assert len(world.engines) == 1
    eng = world.engines[-1]
    assert eng.sent == ["add dark mode"]

    # Approval via voice command
    eng.on_event(
        {
            "type": "approval",
            "id": "r1",
            "tool": "Edit",
            "input": {"file_path": "styles.css", "old_string": "a", "new_string": "b"},
        }
    )
    unsure = voice.act(world.codoh, "answer | absolutely, go for it", roots=roots)
    assert unsure.said == "Should I allow it?" and eng.answers == []  # it isn't taken for a no
    allow_res = voice.act(world.codoh, "allow", roots=roots)
    assert allow_res.said == ""
    assert eng.answers[-1][:2] == ("r1", True)

    eng.on_event({"type": "text", "delta": "Added dark mode cleanly."})
    eng.on_event({"type": "done"})

    # Spoken helpers strip paths/markdown cleanly
    assert voice.notice("done", "Demo", text="Updated `src/app.py` cleanly.") == (
        "Codoh is done: Updated app.py cleanly."
    )
    assert voice.wants_summary("See `C:\\proj\\src\\main.py` for details") is True
    assert voice.clean_summary('Summary: "All tests pass."') == "All tests pass."
