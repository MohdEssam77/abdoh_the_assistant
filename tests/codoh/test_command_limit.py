"""Commands an agent runs that never end are stopped (abdoh_core/proc_tree.py, the manager)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from abdoh_core import proc_tree
from codoh.config import CodohConfig, load_config, save_config
from codoh.engine.manager import CodohManager


def snapshot(procs, times):
    return lambda: (procs, lambda pid: times.get(pid, 0.0))


def test_only_the_commands_own_shell_is_stuck_never_an_older_one():
    P = proc_tree.Proc
    procs = [
        P(10, 1, "claude.exe", 0), P(11, 10, "bash.exe", 0), P(12, 11, "node.exe", 0),  # dev server
        P(20, 10, "powershell.exe", 0), P(21, 20, "cmd.exe", 0),  # the stuck command
        P(30, 99, "powershell.exe", 0),  # not the agent's
    ]  # fmt: skip
    times = {11: 100.0, 12: 101.0, 20: 1003.0, 21: 1004.0, 30: 1002.0}
    stuck = proc_tree.stuck_shells(10, 1000.0, snapshot=snapshot(procs, times))
    assert [p.pid for p in stuck] == [20]  # the outermost one, which kill_tree ends with its own


def test_agent_pid_is_found_in_each_kind_of_session():
    proc = SimpleNamespace(pid=42)
    assert proc_tree.agent_pid(SimpleNamespace(_proc=proc)) == 42
    assert proc_tree.agent_pid(SimpleNamespace(_server=SimpleNamespace(_proc=proc))) == 42
    assert (
        proc_tree.agent_pid(
            SimpleNamespace(agent=SimpleNamespace(server=SimpleNamespace(_proc=proc)))
        )
        == 42
    )
    assert proc_tree.agent_pid(SimpleNamespace()) is None


class FakeTree:
    def __init__(self):
        self.killed = []

    agent_pid = staticmethod(lambda agent: 7)

    def stuck_shells(self, root, since):
        return [proc_tree.Proc(70, root, "powershell.exe", since + 1)]

    def kill_tree(self, pid):
        self.killed.append(pid)
        return True


def test_a_command_past_the_limit_is_stopped_once_and_said(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, command_limit_minutes=5)
    manager = CodohManager(cfg)
    manager.proc_tree = tree = FakeTree()
    chat_id = manager.new_chat(str(tmp_path))["chat"]["id"]
    chat = manager._chat(chat_id)
    chat.running = True
    chat.proc = object()
    item = chat.add("tool", kind_of="command", status="running", title="Get-Content x")
    item["at"] = 1000.0
    assert manager.stop_stuck_commands(now=1000.0 + 4 * 60) == 0  # not yet
    assert manager.stop_stuck_commands(now=1000.0 + 6 * 60) == 1
    assert tree.killed == [70] and item["timed_out"]
    assert any(i["kind"] == "note" and "5 min" in i["text"] for i in chat.items)
    assert manager.stop_stuck_commands(now=1000.0 + 9 * 60) == 0  # only once


def test_never_means_never_and_the_setting_is_kept(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path)
    save_config(cfg, {"command_limit_minutes": "0"})
    assert load_config(app_dir=tmp_path).command_limit_minutes == 0
    manager = CodohManager(cfg)
    manager.proc_tree = FakeTree()
    assert manager.stop_stuck_commands(now=10**10) == 0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process snapshots")
def test_a_real_stuck_shell_is_found_and_stopped():
    began = time.time()
    shell = subprocess.Popen(["powershell", "-NoProfile", "-Command", "Start-Sleep 60"])
    try:
        time.sleep(1.0)
        stuck = proc_tree.stuck_shells(os.getpid(), began)
        assert [p.pid for p in stuck] == [shell.pid]
        assert proc_tree.kill_tree(shell.pid)
        assert shell.wait(10) != 0
    finally:
        shell.kill()
