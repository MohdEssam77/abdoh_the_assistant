"""Tests for Codoh integrated per-chat terminal (Story 221)."""

import sys
import time

from codoh.engine.terminal import TerminalManager, TerminalSession


def _wait_idle(session: TerminalSession, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snap = session.poll(0)
        if not snap["running"]:
            return snap
        time.sleep(0.05)
    raise AssertionError("Terminal command did not finish in time")


def test_terminal_runs_command_and_streams_output(tmp_path):
    session = TerminalSession(tmp_path)
    res = session.run("echo hello-codoh-term")
    assert res["ok"] is True
    snap = _wait_idle(session)
    assert snap["exit_code"] == 0
    texts = [line["text"] for line in snap["lines"]]
    assert any("hello-codoh-term" in t for t in texts)


def test_terminal_persists_cwd_across_cd_and_clears(tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    session = TerminalSession(tmp_path)

    res = session.run("cd sub")
    assert res["ok"] is True
    assert session.cwd == sub.resolve()

    snap = session.poll(0)
    assert snap["cwd"].endswith("/sub")

    assert session.clear()["ok"] is True
    assert session.poll(0)["lines"] == []


def test_terminal_stop_terminates_running_process(tmp_path):
    session = TerminalSession(tmp_path)
    prefix = "& " if sys.platform == "win32" else ""
    snippet = "import time; print('started', flush=True); time.sleep(30)"
    cmd = f'{prefix}"{sys.executable}" -c "{snippet}"'
    res = session.run(cmd)
    assert res["ok"] is True
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        snap = session.poll(0)
        # its output, not the command's own line: stopped earlier, Python hasn't started yet
        if any(line["kind"] == "out" and "started" in line["text"] for line in snap["lines"]):
            break
        time.sleep(0.05)
    assert session.stop()["ok"] is True
    snap = _wait_idle(session, timeout=5.0)
    assert snap["running"] is False
    assert any("[Stopped]" in line["text"] for line in snap["lines"])


def test_terminal_manager_closes_sessions(tmp_path):
    mgr = TerminalManager()
    s1 = mgr.session("chat-1", tmp_path)
    assert mgr.session("chat-1", tmp_path) is s1
    mgr.close("chat-1")
    s2 = mgr.session("chat-1", tmp_path)
    assert s2 is not s1
    mgr.close_all()


def test_terminal_manager_multiple_tabs_independent_cwd_and_close(tmp_path):
    sub_a = tmp_path / "alpha"
    sub_b = tmp_path / "beta"
    sub_a.mkdir()
    sub_b.mkdir()

    mgr = TerminalManager()
    tabs = mgr.list_sessions("chat-1", tmp_path)
    assert len(tabs) == 1 and tabs[0]["id"] == "t1" and tabs[0]["name"] == "Terminal 1"

    created = mgr.new_session("chat-1", tmp_path)
    assert created["ok"] is True
    t2_id = created["terminal"]["id"]
    assert t2_id == "t2"
    assert len(created["terminals"]) == 2

    s1 = mgr.session("chat-1", tmp_path, term_id="t1")
    s2 = mgr.session("chat-1", tmp_path, term_id=t2_id)
    assert s1 is not s2

    assert s1.run("cd alpha")["ok"] is True
    assert s2.run("cd beta")["ok"] is True
    assert s1.cwd == sub_a.resolve()
    assert s2.cwd == sub_b.resolve()
    assert s1.poll(0)["id"] == "t1"
    assert s2.poll(0)["id"] == "t2"

    closed = mgr.close_session("chat-1", t2_id)
    assert closed["ok"] is True and closed["closed"] is True
    assert [t["id"] for t in closed["terminals"]] == ["t1"]
    assert closed["active_id"] == "t1"

    # Enforces tab cap cleanly
    for _ in range(10):
        res = mgr.new_session("chat-1", tmp_path)
        if not res["ok"]:
            assert "up to" in res["error"].lower()
            break
    else:
        raise AssertionError("Expected MAX_TABS limit to trigger")

    mgr.close_all()
