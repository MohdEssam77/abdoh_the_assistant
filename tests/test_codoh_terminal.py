"""Tests for Codoh integrated per-chat terminal (Story 221)."""

import sys
import time

from abdoh.codoh.terminal import TerminalManager, TerminalSession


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
        if any("started" in line["text"] for line in snap["lines"]):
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
