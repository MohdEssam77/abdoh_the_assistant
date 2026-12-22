"""Claude Code, Codex and Antigravity kept new, so new models show in Codoh (the owner,
2026-12-21: a new Opus was out and Codoh didn't list it)."""

import io
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace

from abdoh_core.ai.agents import codex_setup, updates
from abdoh_core.ai.agents.updates import Agent, Updates


class Cli:
    """A program whose `update` moves it from one version to the next."""

    def __init__(self, before="2.1.353", after="2.1.360", code=0, fails=False):
        self.version, self.after, self.code, self.fails = before, after, code, fails
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append(args[1:])
        assert kwargs["stdin"] == subprocess.DEVNULL  # it never waits for a key
        if args[1] == "update":
            self.timeout = kwargs["timeout"]
            if self.fails:
                raise subprocess.TimeoutExpired(args, 1)
            self.version = self.after
            return SimpleNamespace(stdout="", stderr="", returncode=self.code)
        return SimpleNamespace(stdout=f"{self.version} (Claude Code)", stderr="", returncode=0)


def test_an_update_is_seen_by_the_version_changing():
    cli = Cli()
    assert updates.self_update(Path("claude.exe"), "Claude Code", run=cli)
    assert cli.calls == [["--version"], ["update"], ["--version"]]
    assert not updates.self_update(Path("claude.exe"), "Claude Code", run=Cli(after="2.1.353"))
    assert not updates.self_update(Path("claude.exe"), "Claude Code", run=Cli(fails=True))
    assert not updates.self_update(Path("agy.exe"), "Antigravity", run=Cli(after="2.1.353", code=1))


def test_a_slow_download_has_time_to_finish():
    """The owner's line, 2026-12-22: Claude Code's update (~330 MB) took 9 minutes 50 seconds,
    just inside the first 10-minute limit. Slower still, it would never have finished."""
    cli = Cli()
    assert updates.self_update(Path("claude.exe"), "Claude Code", run=cli)
    assert cli.timeout >= 25 * 60


def test_the_editors_copy_of_claude_code_is_left_to_the_editor():
    home = Path("C:/Users/me")
    assert updates.in_editor(
        home
        / ".vscode/extensions/anthropic.claude-code-2.1.353-win32-x64/resources/native-binary"
        / "claude.exe"
    )
    assert not updates.in_editor(home / ".local/bin/claude.exe")


def test_each_agent_is_checked_when_due_and_never_while_it_works():
    done, after = [], []
    working = {"codex": True}
    agents = [
        Agent("Claude Code", lambda: done.append("claude") or True, after=lambda: after.append(1)),
        Agent("Codex", lambda: done.append("codex") or False, lambda: working["codex"]),
    ]
    up = Updates(agents, every=100.0, busy_wait=10.0)
    assert up.check() == 10.0  # Codex is at work: asked again sooner
    assert done == ["claude"] and after == [1]  # updated: its models asked again
    up._pass(10.0)
    working["codex"] = False
    assert up.check() == 90.0
    assert done == ["claude", "codex"]
    up._pass(90.0)
    up.check()
    assert done == ["claude", "codex", "claude"]


def test_turned_off_nothing_is_updated_and_a_failure_is_not_in_the_way():
    done = []

    def broken():
        raise RuntimeError("no internet")

    on = {"value": False}
    up = Updates(
        [Agent("Claude Code", lambda: done.append(1) or True), Agent("Codex", broken)],
        enabled=lambda: on["value"],
        every=5.0,
    )
    assert up.check() == 5.0 and done == []
    on["value"] = True
    up._pass(5.0)
    up.check()
    assert done == [1]


def _package() -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        info = tarfile.TarInfo("bin/codex.exe")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"MZ"))
    return data.getvalue()


def _codex(tmp_path, newest="0.175.0", have=("0.170.0", "0.174.0")):
    for version in have:
        exe = tmp_path / "agents" / "codex" / version / "bin" / "codex.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
    package, fetched = _package(), []

    def latest():
        files = ((codex_setup.package_name(), len(package), ""),)
        return newest, codex_setup.Asset(
            folder="agents/codex/download",
            repo="openai/codex",
            revision=f"rust-v{newest}",
            files=files,
            base="x",
        )

    def fetch(asset, where, progress):
        fetched.append(asset.revision)
        where.mkdir(parents=True, exist_ok=True)
        (where / asset.files[0][0]).write_bytes(package)

    setup = codex_setup.CodexSetup(tmp_path, find_on_path=lambda: None, latest_release=latest,
                                   fetch=fetch, run_later=lambda fn: None)  # fmt: skip
    return setup, fetched


def test_a_newer_codex_comes_next_to_the_one_in_use(tmp_path):
    setup, fetched = _codex(tmp_path)
    assert setup.update()
    assert setup.exe().parent.parent.name == "0.175.0"  # new chats take it
    assert setup.status()["state"] != "downloading"  # Codex stayed ready meanwhile
    kept = sorted(d.name for d in (tmp_path / "agents" / "codex").iterdir())
    assert kept == ["0.174.0", "0.175.0"]  # the one a chat may still run is kept
    assert not setup.update() and fetched == ["rust-v0.175.0"]  # nothing newer now


def test_your_own_codex_is_left_to_you(tmp_path):
    setup, fetched = _codex(tmp_path, have=())
    assert not setup.update() and fetched == []
