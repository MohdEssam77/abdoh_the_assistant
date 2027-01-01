"""Computers over SSH, the phone page's public address, and `codoh serve`."""

import io
import shutil
import subprocess
import time
import urllib.request
from types import SimpleNamespace

import pytest

from codoh import cli
from codoh.config import CodohConfig
from codoh.engine import ssh_remote
from codoh.phone import tunnel
from codoh.phone.server import CodohPhoneServer

# ----- ssh -----


def host(tmp_path, **kw):
    return ssh_remote.save_host(tmp_path, **{"target": "dev@box", **kw})["host"]


def ran(code=0, out="", err=""):
    calls = []

    def run(argv, **how):
        calls.append(argv)
        return SimpleNamespace(returncode=code, stdout=out, stderr=err)

    return {"runner": run, "which": lambda _: "ssh"}, calls


@pytest.mark.parametrize("target", ["", "-oProxyCommand=calc", "a b", "x;calc"])
def test_no_target_can_be_an_option(tmp_path, target):
    assert not ssh_remote.save_host(tmp_path, target=target)["ok"]


def test_what_it_runs(tmp_path):
    there = host(tmp_path, port="2222", name="Box")
    how, calls = ran(out="Linux build-01\n")
    found = ssh_remote.test_connection(there, **how)
    assert found == {"ok": True, "os": "Linux", "hostname": "build-01"}
    assert calls[0][-2:] == ["dev@box", "uname -sn"] and "2222" in calls[0]
    made = ssh_remote.create_remote_worktree(there, "~/my app", "feat/x", **how)
    assert made["path"] == "~/my app-feat-x"
    assert calls[1][-1] == "git -C ~/'my app' worktree add -b feat/x ~/'my app-feat-x'"
    for branch in ("-d", "a..b", "a b", "x.lock", ""):
        assert not ssh_remote.create_remote_worktree(there, "~/app", branch, **how)["ok"]
    terminal = ssh_remote.terminal_command(there, which=lambda _: "ssh")
    assert terminal[1] == "-t" and terminal[-1].startswith("cd ~ && ")
    assert "BatchMode=yes" not in terminal


def test_it_says_what_to_do(tmp_path):
    there = host(tmp_path)
    how, _ = ran(255, err="Host key verification failed.")
    assert "Open its terminal once" in ssh_remote.test_connection(there, **how)["error"]
    how, _ = ran(255, err="dev@box: Permission denied (publickey).")
    assert "set up a key" in ssh_remote.test_connection(there, **how)["error"]


def test_worktrees_there(tmp_path):
    how, _ = ran(out="worktree /a\nHEAD 1\nbranch refs/heads/main\n\nworktree /b\ndetached\n")
    found = ssh_remote.list_remote_worktrees(host(tmp_path), "/a", **how)["worktrees"]
    assert found == [{"path": "/a", "branch": "main"}, {"path": "/b", "branch": ""}]


@pytest.mark.skipif(not shutil.which("bash"), reason="needs a shell")
def test_home_still_means_home_in_a_shell():
    line = f"HOME=/h; printf %s {ssh_remote.there('~/my app; echo no')}"
    done = subprocess.run([shutil.which("bash"), "-c", line], capture_output=True, text=True)
    assert done.stdout == "/h/my app; echo no"


# ----- the public address -----


class Cloudflared:
    def __init__(self, said):
        self.stdout, self.code = io.StringIO(said), None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0

    def wait(self, seconds):
        return 0


def test_the_tunnel_finds_its_address():
    proc = Cloudflared("INF Requesting\nINF |  https://swift-otter-42.trycloudflare.com  |\n")
    made = tunnel.QuickTunnel(which=lambda _: "cloudflared", popen=lambda *a, **kw: proc)
    assert made.start(1)["url"] == "https://swift-otter-42.trycloudflare.com"
    assert made.stop()["running"] is False and proc.code == 0


def test_an_error_is_no_address():
    proc = Cloudflared('ERR Post "https://api.trycloudflare.com/tunnel": no such host\n')
    made = tunnel.QuickTunnel(which=lambda _: "cloudflared", popen=lambda *a, **kw: proc)
    found = made.start(1)
    assert not found["ok"] and proc.code == 0 and found["url"] == ""
    assert not tunnel.QuickTunnel(which=lambda _: None).start(1)["ok"]


def test_the_phone_is_paired_at_that_address_and_it_ends_with_the_phone_app(tmp_path):
    stopped = []
    manager = SimpleNamespace(tunnel=SimpleNamespace(stop=lambda: stopped.append(1)))
    phone = CodohPhoneServer(CodohConfig(app_dir=tmp_path), manager)
    pair = phone.pair_code("https://x.trycloudflare.com")
    assert pair["url"] == f"https://x.trycloudflare.com/#pair={pair['code']}"
    phone._running = True
    phone.stop()
    assert stopped


# ----- codoh serve -----


def test_serve_runs_the_real_codoh_without_a_window(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "migrate_from_abdoh", lambda app_dir: {"migrated": False})
    monkeypatch.setattr(cli, "LOCK_DIR", tmp_path / "lock")
    monkeypatch.setattr(cli, "_default_ipc_server", lambda *args: None)
    monkeypatch.setattr(cli.CodohManager, "keep_agents_new", lambda *args: None)
    seen = {}
    real = CodohPhoneServer.pair_code

    def look(self, base=""):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=10) as page:
            seen["page"] = page.status
        seen["manager"] = self.manager
        return {**real(self), "url": "the link"}

    monkeypatch.setattr(CodohPhoneServer, "pair_code", look)
    monkeypatch.setattr(cli.Bus, "next_request", lambda self, timeout: ("quit",))
    monkeypatch.setattr("abdoh_core.phone.tailscale.Tailscale.state", lambda *a: {})
    cfg = CodohConfig(app_dir=tmp_path / "app")
    args = cli.build_parser().parse_args(["serve", "--port", "0"])
    args.broken, args.port = [], 47899
    assert cli.cmd_serve(cfg, args) == 0
    said = capsys.readouterr().out
    assert seen["page"] == 200 and "http://127.0.0.1:47899" in said and "the link" in said


def test_serve_says_when_codoh_is_open(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "LOCK_DIR", tmp_path)
    lock = cli.InstanceLock(tmp_path, name="codoh")
    assert lock.acquire()
    try:
        args = cli.build_parser().parse_args(["serve"])
        args.broken = []
        began = time.monotonic()
        assert cli.cmd_serve(CodohConfig(app_dir=tmp_path), args) == 1
        assert "open already" in capsys.readouterr().out and time.monotonic() - began < 10
    finally:
        lock.release()
