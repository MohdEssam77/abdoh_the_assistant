"""Cloud tasks with a local "GitHub" (a bare repository) and fake programs: no network."""

import io
import json
import subprocess
import threading
import time
from pathlib import Path

import pytest

from codoh.engine import cloud
from codoh.engine.cloud import CloudAgent, CloudError
from tests.codoh._helpers import codoh_world  # noqa: F401


def git(folder, *args) -> str:
    done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def setup_user(folder):
    git(folder, "config", "user.name", "Test")
    git(folder, "config", "user.email", "test@example.com")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    folder = tmp_path / "project"
    subprocess.run(["git", "init", "-q", "-b", "main", str(folder)], check=True)
    setup_user(folder)
    (folder / "app.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (folder / ".gitignore").write_text("build/\n", encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "first")
    git(folder, "remote", "add", "origin", str(origin))
    git(folder, "push", "-q", "origin", "main")
    return folder


def cloud_works(project: Path, branch: str, push_to: str = "", **files) -> None:
    """What an agent in the cloud does: clone, change, commit, push."""
    place = project.parent / f"cloud-{time.monotonic_ns()}"
    origin = project.parent / "origin.git"
    subprocess.run(["git", "clone", "-q", "-b", branch, str(origin), str(place)], check=True)
    setup_user(place)
    for name, text in files.items():
        (place / name.replace("_", ".")).write_bytes(text.encode())
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "Work done in the cloud")
    git(place, "push", "-q", "origin", f"HEAD:refs/heads/{push_to or branch}")


# ----- the copy -----


def test_the_copy_has_your_unsaved_work_but_no_keys_and_touches_nothing(project):
    (project / "app.py").write_text("one\nTWO\nthree\n", encoding="utf-8")
    (project / "new.py").write_text("new\n", encoding="utf-8")
    (project / ".env").write_text("KEY=1", encoding="utf-8")
    (project / "sub").mkdir()
    (project / "sub" / ".ENV.local").write_text("KEY=2", encoding="utf-8")
    (project / "sub" / "server.pem").write_text("key", encoding="utf-8")
    (project / "build").mkdir()
    (project / "build" / "out.bin").write_text("x", encoding="utf-8")
    git(project, "add", "new.py")  # something staged: it stays staged
    before = git(project, "status", "--porcelain=v2", "--branch")
    made = cloud.snapshot(project / "sub", "codoh/cloud-1", "a copy")
    assert git(project, "status", "--porcelain=v2", "--branch") == before
    names = git(project, "ls-tree", "-r", "--name-only", made["base"]).split()
    assert sorted(names) == [".gitignore", "app.py", "new.py"]
    assert "TWO" in git(project, "show", f"{made['base']}:app.py")
    assert cloud.heads(project, "codoh/*") == {"codoh/cloud-1": made["base"]}
    assert not list((project / ".git").glob("codoh-*"))


def test_a_key_file_git_already_has_stays_as_it_was_committed(project):
    (project / ".env").write_text("SAMPLE=", encoding="utf-8")
    git(project, "add", "-f", ".env")
    git(project, "commit", "-q", "-m", "sample")
    (project / ".env").write_text("SAMPLE=secret", encoding="utf-8")
    made = cloud.snapshot(project, "codoh/cloud-1", "a copy")
    assert git(project, "show", f"{made['base']}:.env") == "SAMPLE="


def test_a_folder_that_cant_go_says_why(tmp_path, project):
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(CloudError, match="git repository"):
        cloud.repo(plain)
    subprocess.run(["git", "init", "-q", str(plain)], check=True)
    with pytest.raises(CloudError, match="no commit"):
        cloud.repo(plain)
    git(project, "remote", "remove", "origin")
    with pytest.raises(CloudError, match="GitHub"):
        cloud.repo(project)


def test_github_addresses_lose_their_token():
    for remote in (
        "https://github.com/me/app.git",
        "https://me:ghp_secret@github.com/me/app",
        "git@github.com:me/app.git",
        "ssh://git@ssh.github.com:443/me/app.git",
    ):
        assert cloud.web_url(remote) == "https://github.com/me/app", remote
    assert cloud.web_url("https://gitlab.com/me/app.git") == ""


# ----- bringing it back -----


def task_of(project, branch="codoh/cloud-1") -> dict:
    made = cloud.snapshot(project, branch, "a copy")
    return {"root": str(project), "branch": branch, "base": made["base"]}


def test_the_changes_come_back_uncommitted_on_top_of_yours(project):
    (project / "mine.txt").write_text("mine\n", encoding="utf-8")
    task = task_of(project)
    with pytest.raises(CloudError, match="Nothing new"):
        cloud.bring_back(task)
    cloud_works(project, task["branch"], app_py="one\ntwo\nTHREE\n", pic_bin="\0\1\2é")
    (project / "later.txt").write_text("later\n", encoding="utf-8")
    head = git(project, "rev-parse", "HEAD")
    got = cloud.bring_back(task)
    assert "2 files changed" in got["stat"]
    assert (project / "app.py").read_text(encoding="utf-8").split() == ["one", "two", "THREE"]
    assert (project / "pic.bin").read_bytes() == "\0\1\2é".encode()
    assert (project / "mine.txt").exists() and (project / "later.txt").exists()
    assert git(project, "rev-parse", "HEAD") == head
    with pytest.raises(CloudError, match="Nothing new"):
        cloud.bring_back({**task, **got})


def test_windows_line_ends_are_no_conflict(project):
    git(project, "config", "core.autocrlf", "true")
    (project / "app.py").write_bytes(b"one\r\ntwo\r\nthree\r\n")
    task = task_of(project)
    cloud_works(project, task["branch"], app_py="one\ntwo\nTHREE\n")
    cloud.bring_back(task)
    assert b"THREE" in (project / "app.py").read_bytes()


def test_a_conflict_changes_nothing(project):
    task = task_of(project)
    cloud_works(project, task["branch"], app_py="one\nCLOUD\nthree\n", new_txt="new")
    (project / "app.py").write_text("one\nMINE\nthree\n", encoding="utf-8")
    with pytest.raises(CloudError, match="same places"):
        cloud.bring_back(task)
    assert "MINE" in (project / "app.py").read_text(encoding="utf-8")
    assert not (project / "new.txt").exists()


# ----- the agents -----


class Events(list):
    def __init__(self):
        super().__init__()
        self.done = threading.Event()

    def __call__(self, event):
        self.append(event)
        if event["type"] == "done":
            self.done.set()

    def text(self):
        return "".join(e["delta"] for e in self if e["type"] == "text")

    def last(self):
        assert self.done.wait(20), list(self)
        return self[-1]


def agent(kind, project, events, **kw):
    kw.setdefault("poll_seconds", 0.05)
    kw.setdefault("settle_seconds", 0.1)
    return CloudAgent(kind, Path("prog.exe"), project, events, chat_id="chat12345", env={}, **kw)


SAID = """Created cloud session: Fix it
View: https://claude.ai/code/session_01AbCdEf
Resume with: claude --teleport session_01AbCdEf
"""


def test_claude_starts_in_a_terminal_and_is_done_when_its_work_arrives(project):
    seen = {}

    def terminal(command, cwd, env=None, seconds=0, enough=None, stop=None, keys=None):
        seen.update(command=command, cwd=Path(cwd), status=git(cwd, "status", "--porcelain"))
        seen["head"] = git(cwd, "rev-parse", "HEAD").strip()
        assert not enough("Starting…")
        return SAID

    events = Events()
    a = agent("claude", project, events, terminal=terminal)
    a.send("Fix the app")
    while not a.task.get("id") and not events.done.is_set():
        time.sleep(0.01)
    assert a.task["url"] == "https://claude.ai/code/session_01AbCdEf"
    assert seen["command"][1] == "--cloud" and seen["command"][2].endswith("Fix the app")
    assert a.task["branch"] in seen["command"][2] and a.task["branch"].startswith("claude/")
    assert seen["head"] == a.task["base"] and seen["status"] == ""
    assert not seen["cwd"].exists() and git(project, "worktree", "list").count("\n") == 1
    cloud_works(project, a.task["branch"], app_py="done\n")
    assert events.last() == {"type": "done"}
    assert a.task["state"] == "ready" and a.task["commits"][0]["title"] == "Work done in the cloud"
    assert "Back from the cloud: 1 file changed" in events.text()


def test_claudes_own_branch_counts_when_it_goes_on_from_the_copy(project):
    git(project, "push", "-q", "origin", "main:refs/heads/claude/older")
    a = agent("claude", project, Events(), terminal=lambda *x, **k: SAID)
    a.send("Fix the app")
    while not a.task.get("id"):
        time.sleep(0.01)
    # another session's branch, made meanwhile: not ours
    cloud_works(project, "main", push_to="claude/other", other_py="x")
    time.sleep(0.5)
    assert not a.on_event.done.is_set()
    cloud_works(project, a.task["branch"], push_to="claude/fix-app", app_py="done\n")
    assert a.on_event.last() == {"type": "done"}
    assert a.task["branch"] == "claude/fix-app" and a.task["state"] == "ready"


def test_a_start_that_fails_says_why_and_leaves_no_branch(project):
    events = Events()
    a = agent(
        "claude", project, events, terminal=lambda *x, **k: "Do you trust this folder?\n1. Yes"
    )
    a.send("Fix the app")
    assert "trust it" in events.last()["error"] and a.task["state"] == "failed"
    assert cloud.heads(project, "*") == {"main": git(project, "rev-parse", "HEAD").strip()}
    assert not cloud.going(a.task, "claude")


def test_mark_done_stop_and_close(project):
    for act, last in (
        ("mark_done", {"type": "done"}),
        ("interrupt", {"type": "done", "stopped": True}),
    ):
        events = Events()
        a = agent("claude", project, events, terminal=lambda *x, **k: SAID)
        a.send("Explain the app")
        while not a.task.get("id"):
            time.sleep(0.01)
        getattr(a, act)()
        assert events.last() == last
        assert a.task["state"] == ("done" if act == "mark_done" else "stopped")
        assert cloud.going(a.task, "claude")  # a follow-up goes on there
    events = Events()
    a = agent("claude", project, events, terminal=lambda *x, **k: SAID)
    a.send("Explain the app")
    while not a.task.get("id"):
        time.sleep(0.01)
    a.close()  # Codoh closes: the task stays running, and is watched again next time
    time.sleep(0.3)
    assert not events.done.is_set() and a.task["state"] == "running"
    again = agent("claude", project, events, task=a.task)
    again.watch()
    cloud_works(project, a.task["branch"], app_py="done\n")
    assert events.last() == {"type": "done"} and again.task["state"] == "ready"


class Program:
    """A fake process: what it prints, and what it was given."""

    def __init__(self, lines=(), code=0, errors="", hold=None):
        self.hold, self.code, self.lines = hold, code, list(lines)
        self.stdin, self.stderr = io.StringIO(), io.StringIO(errors)
        self.stdin.close = lambda: None
        self.stdout = self._read()
        self.returncode = None

    def _read(self):
        for line in self.lines:
            yield line if isinstance(line, str) else json.dumps(line) + "\n"
        if self.hold is not None:
            self.hold.wait(10)
        self.returncode = self.code

    def communicate(self, timeout=None):
        return "".join(self.stdout), self.stderr.read()

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = 1
        if self.hold is not None:
            self.hold.set()


def test_a_follow_up_goes_to_the_same_claude_session(project):
    base = git(project, "rev-parse", "HEAD").strip()
    task = {"agent": "claude", "id": "session_old123", "url": "u", "branch": "main", "base": base,
            "seen": base, "root": str(project), "state": "done", "commits": []}  # fmt: skip
    ran = []

    def popen(command, **kw):
        ran.append(command)
        return Program([{"ok": True, "session_id": "session_old123", "url": "u2"}])

    events = Events()
    a = agent("claude", project, events, task=task, popen=popen)
    a.send("Also add a test")
    while a.task["url"] != "u2":
        time.sleep(0.01)
    a.mark_done()
    assert events.last() == {"type": "done"}
    assert ran[0][1] == "-p" and ran[0][3:] == [
        "--cloud",
        "session_old123",
        "--output-format",
        "json",
    ]
    assert ran[0][2].startswith("Also add a test")

    a = agent("claude", project, events := Events(), task=task,
              popen=lambda c, **k: Program([{"ok": False, "error": "gone"}], code=1))  # fmt: skip
    a.send("Also add a test")
    assert "gone" in events.last()["error"]


def test_codex_streams_its_answer_and_its_work_is_counted(project):
    ran, programs = [], []

    def popen(command, **kw):
        ran.append(command)
        branch = next(iter(cloud.heads(project, "codoh/*")))
        cloud_works(project, branch, app_py=f"codex {len(ran)}\n")
        programs.append(Program([
            {"type": "thread.started", "thread_id": "task_1"}, "not json\n",
            {"type": "error", "message": "reconnecting"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "I fixed it."}},
            {"type": "turn.completed"},
        ]))  # fmt: skip
        return programs[-1]

    events = Events()
    a = agent("codex", project, events, popen=popen, model="gpt-6.2-codex")
    a.send("Fix it")
    assert events.last() == {"type": "done"}
    assert ran[0][1:] == ["exec", "--cloud", "--json", "--model", "gpt-6.2-codex", "-"]
    assert programs[0].stdin.getvalue().endswith("Fix it")
    assert "I fixed it." in events.text() and "Back from the cloud" in events.text()
    assert a.task["id"] == "task_1" and a.task["state"] == "ready"
    events.done.clear()
    a.send("And more")
    assert events.last() == {"type": "done"}
    assert ran[1][1:6] == ["exec", "resume", "task_1", "--cloud", "--json"]
    assert len(a.task["commits"]) == 2


def test_codex_that_fails_says_its_reason(project):
    for program, words in (
        (
            Program([{"type": "turn.failed", "error": {"message": "No environment"}}]),
            "No environment",
        ),
        (
            Program([], code=1, errors="error: not signed in to ChatGPT\n"),
            "not signed in to ChatGPT",
        ),
    ):
        events = Events()
        agent("codex", project, events, popen=lambda c, p=program, **k: p).send("Fix it")
        assert words in events.last()["error"]
        assert cloud.heads(project, "codoh/*") == {}


def test_antigravity_works_in_a_terminal_that_stays_open(project):
    uid = "0f0e0d0c-1111-2222-3333-444455556666"
    commands = []

    def terminal(command, cwd, env=None, seconds=0, enough=None, stop=None, keys=None):
        commands.append(command)
        said = "remote\n? for shortcuts\n"
        assert not enough(said)  # it hasn't started yet
        log_file = Path(next(c for c in command if c.startswith("--log-file=")).split("=", 1)[1])
        log_file.write_text(f"I1220 Created conversation {uid}\n", encoding="utf-8")
        said += "working… esc to cancel\n"
        assert not enough(said)
        cloud_works(project, next(iter(cloud.heads(project, "codoh/*"))), app_py="agy\n")
        said += "All done.\n? for shortcuts\n"
        while not enough(said) and not stop.is_set():
            time.sleep(0.02)
        return said

    events = Events()
    a = agent("antigravity", project, events, terminal=terminal)
    a.send("Fix it")
    assert events.last() == {"type": "done"}
    assert a.task["id"] == uid and a.task["state"] == "ready"
    assert commands[0][1] == "--remote-agent" and commands[0][-2] == "-i"


def test_antigravity_that_asks_its_first_questions_says_what_to_do(project):
    events = Events()

    def terminal(command, cwd, enough=None, **kw):
        assert enough("Welcome to Antigravity CLI!\nChoose your color scheme:")
        return "Welcome to Antigravity CLI!\nChoose your color scheme:"

    agent("antigravity", project, events, terminal=terminal).send("Fix it")
    assert "Antigravity's first questions" in events.last()["error"]


def test_choices_reach_a_new_cloud_task():
    assert cloud.flags("claude", "opus", "xhigh", "plan") == [
        "--model", "opus", "--effort", "xhigh", "--permission-mode", "plan"]  # fmt: skip
    # a cloud session refuses bypassPermissions: Full access is Accept edits there
    assert cloud.flags("claude", "", "minimal", "full") == [
        "--effort", "low", "--permission-mode", "acceptEdits"]  # fmt: skip
    assert cloud.flags("claude", "", "", "ask") == []  # its own default
    assert cloud.flags("codex", "gpt-5", "high", "plan") == ["--model", "gpt-5"]
    assert cloud.flags("antigravity", "gemini", "minimal") == ["--model=gemini", "--effort=low"]
    assert cloud.can_stop("antigravity") and not cloud.can_stop("claude")
    assert "claude.ai" in cloud.cant_stop_words("claude")


def test_claude_starts_with_the_chats_choices_and_trusts_its_own_checkout(project):
    seen = {}

    def terminal(command, cwd, env=None, seconds=0, enough=None, stop=None, keys=None):
        seen["command"] = command
        asked = "Trust this folder?\n> No, exit\n  Yes, I trust this folder"
        assert not enough(asked)  # it isn't a failure: Codoh answers it
        seen["typed"] = keys(asked)
        assert keys(asked) is None  # once
        return asked + "\n" + SAID

    events = Events()
    a = agent("claude", project, events, terminal=terminal, model="sonnet", effort="high",
              mode="auto_edit")  # fmt: skip
    a.send("Fix the app")
    while not a.task.get("id") and not events.done.is_set():
        time.sleep(0.01)
    assert seen["command"][3:] == ["--model", "sonnet", "--effort", "high",
                                   "--permission-mode", "acceptEdits"]  # fmt: skip
    assert seen["typed"] == "\x1b[B\r"
    a.close()


def test_stop_ends_antigravitys_turn_with_esc(project):
    uid = "0f0e0d0c-1111-2222-3333-444455556666"
    pressed = []
    started = threading.Event()
    agents = []

    def terminal(command, cwd, env=None, seconds=0, enough=None, stop=None, keys=None):
        log_file = Path(next(c for c in command if c.startswith("--log-file=")).split("=", 1)[1])
        log_file.write_text(f"I1220 Created conversation {uid}\n", encoding="utf-8")
        said = "remote\n? for shortcuts\nworking… esc to cancel\n"
        started.set()
        while not enough(said):
            typed = keys(said)
            if typed:
                pressed.append(typed)
                said += "Interrupted.\n? for shortcuts\n"
            time.sleep(0.05)
        return said

    events = Events()
    a = agent("antigravity", project, events, terminal=terminal)
    agents.append(a)
    a.send("Fix it")
    assert started.wait(10)
    while not a.task.get("id"):
        time.sleep(0.01)
    a.interrupt()
    assert events.last() == {"type": "done", "stopped": True}
    assert pressed == ["\x1b"]
    assert cloud.STOPPED_THERE in [e.get("text") for e in events if e["type"] == "note"]


def test_mark_done_never_presses_esc(project):
    uid = "0f0e0d0c-1111-2222-3333-444455556666"
    pressed = []

    def terminal(command, cwd, env=None, seconds=0, enough=None, stop=None, keys=None):
        log_file = Path(next(c for c in command if c.startswith("--log-file=")).split("=", 1)[1])
        log_file.write_text(f"I1220 Created conversation {uid}\n", encoding="utf-8")
        said = "working… esc to cancel\n"
        while not enough(said):
            typed = keys(said)
            if typed:
                pressed.append(typed)
            time.sleep(0.05)
        return said

    events = Events()
    a = agent("antigravity", project, events, terminal=terminal)
    a.send("Explain it")
    while not a.task.get("id"):
        time.sleep(0.01)
    a.mark_done()
    assert events.last() == {"type": "done"}
    assert pressed == []


# ----- can it? -----


def test_why_not(project, monkeypatch, tmp_path):
    exe = tmp_path / "claude.exe"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(cloud, "new_to_terminal", lambda a: False)
    assert "OpenCode" not in cloud.why_not("opencode", exe)
    assert "installed" in cloud.why_not("codex", None)
    monkeypatch.setattr(cloud, "has_cloud", lambda a, e: False)
    assert "Update it" in cloud.why_not("claude", exe)
    monkeypatch.setattr(cloud, "has_cloud", lambda a, e: True)
    assert cloud.why_not("claude", exe) == ""
    assert "somewhere else" in cloud.why_not("claude", exe, project)
    monkeypatch.setattr(cloud, "web_url", lambda r: "https://github.com/me/app")
    assert cloud.why_not("claude", exe, project) == ""


def test_a_long_prompt_keeps_the_task():
    text = "start " + "x" * 50_000 + " the task"
    short = cloud.shortened(text)
    assert len(short) < 25_000 and short.startswith("start") and short.endswith("the task")


# ----- in a chat -----


class FakeCloud:
    place = "cloud"
    made: list = []

    def __init__(self, agent, exe, folder, on_event, **kw):
        self.agent, self.on_event, self.kw = agent, on_event, kw
        self.task = dict(kw["task"] or {})
        self.sent, self.watched, self.marked, self.closed = [], False, False, False
        self.last_used = time.monotonic()
        FakeCloud.made.append(self)

    def send(self, text, images=None):
        self.sent.append(text)
        if not cloud.going(self.task, self.agent):
            self.tell(
                new=True, agent=self.agent, id="", branch="b", root="r", base="c", state="running"
            )
        self.tell(id="session_1", url="https://claude.ai/code/session_1", state="running")

    def tell(self, **fields):
        self.task.update(fields)
        self.on_event({"type": "cloud", "task": fields})

    def finish(self, state="ready"):
        self.on_event({"type": "text", "delta": "Back from the cloud: 1 file changed."})
        self.tell(state=state, commits=[{"sha": "abc", "title": "Work"}], stat="1 file changed")
        self.on_event({"type": "done"})

    def watch(self):
        self.watched = True

    def set_effort(self, effort):
        self.kw["effort"] = effort

    def set_mode(self, mode):
        self.kw["mode"] = mode

    def set_model(self, model):
        self.kw["model"] = model

    def interrupt(self):
        self.interrupted = True

    def mark_done(self):
        self.marked = True

    def alive(self):
        return not self.closed

    def close(self):
        self.closed = True


@pytest.fixture
def cloudy(world, monkeypatch):
    """A world whose chats can run in the cloud."""
    FakeCloud.made = []
    monkeypatch.setattr(cloud, "why_not", lambda agent, exe, folder=None: "")
    world.codoh._make_cloud = FakeCloud
    return world


def items(world, cid, kind=None):
    got = world.codoh.chat(cid, since=0, look=False)["items"]
    return [i for i in got if kind is None or i["kind"] == kind]


def test_a_chat_goes_to_the_cloud_shows_its_card_and_goes_on_there(cloudy):
    cid = cloudy.new_chat()
    assert cloudy.codoh.configure(cid, {"where": "cloud"})["ok"]
    assert cloudy.codoh.send(cid, "Fix it")["ok"]
    [agent_] = FakeCloud.made
    assert agent_.sent == ["Fix it"] and cloudy.engines == []
    [card] = items(cloudy, cid, "cloud")
    assert card["state"] == "running" and card["url"].endswith("session_1") and "base" not in card
    assert not cloudy.codoh.cloud_do(cid, "bring_back")["ok"]  # still working
    cloudy.codoh.cloud_do(cid, "done")
    assert agent_.marked
    agent_.finish()
    [card] = items(cloudy, cid, "cloud")
    assert card["state"] == "ready" and not cloudy.codoh._chat(cid).running
    cloudy.codoh.send(cid, "And a test")
    assert FakeCloud.made == [agent_] and agent_.sent[-1] == "And a test"
    assert len(items(cloudy, cid, "cloud")) == 1
    # its session id is the cloud's: a local agent never gets it
    assert cloudy.codoh._chat(cid).data["sessions"].get("claude:claude", {}).get("session") is None


def test_brought_back_the_next_message_starts_a_new_task_that_knows_the_chat(cloudy, monkeypatch):
    cid = cloudy.new_chat()
    cloudy.codoh.configure(cid, {"where": "cloud"})
    cloudy.codoh.send(cid, "Fix it")
    FakeCloud.made[0].finish()
    monkeypatch.setattr(cloud, "bring_back", lambda t: {"brought": "d", "stat": "1 file changed"})
    assert cloudy.codoh.cloud_do(cid, "bring_back")["ok"]
    assert items(cloudy, cid, "cloud")[0]["state"] == "brought"
    cloudy.codoh.send(cid, "And a test")
    sent = FakeCloud.made[-1].sent[-1]
    assert "User: Fix it" in sent and sent.endswith("And a test")
    assert len(items(cloudy, cid, "cloud")) == 2


def test_from_here_to_the_cloud_and_back(cloudy):
    cid = cloudy.new_chat()
    cloudy.codoh.send(cid, "Local one")
    local = cloudy.engines[-1]
    local.on_event({"type": "session", "id": "local-1"})
    local.on_event({"type": "text", "delta": "Did it."})
    local.on_event({"type": "done"})
    cloudy.codoh.configure(cid, {"where": "cloud"})
    cloudy.codoh.send(cid, "Cloud one")
    assert local.closed and "Local one" in FakeCloud.made[0].sent[0]
    FakeCloud.made[0].finish()
    cloudy.codoh.configure(cid, {"where": "local"})
    cloudy.codoh.send(cid, "Local two")
    back = cloudy.engines[-1]
    assert back.settings["session_id"] == "local-1"  # its own session, told what happened since
    assert "Cloud one" in back.sent[0] and "Local one" not in back.sent[0]
    assert back.sent[0].endswith("Local two")


def test_what_cant_go_runs_here_and_says_why_once(world, monkeypatch):
    monkeypatch.setattr(cloud, "why_not", lambda *a: "This project isn't on GitHub yet.")
    cid = world.new_chat()
    world.codoh.configure(cid, {"where": "cloud"})
    for n in range(2):
        world.codoh.send(cid, f"Fix {n}")
        world.engines[-1].on_event({"type": "done"})
    notes = [i["text"] for i in items(world, cid, "note")]
    assert notes == ["This runs on your computer. This project isn't on GitHub yet."]
    assert world.codoh.where_info(cid)["why_not"] == "This project isn't on GitHub yet."


def test_auto_sends_the_long_job_and_keeps_the_quick_one(cloudy):
    cid = cloudy.new_chat()
    cloudy.codoh.configure(cid, {"where": "auto"})
    cloudy.codoh.send(cid, "Fix the typo")
    assert FakeCloud.made == []
    cloudy.engines[-1].on_event({"type": "done"})
    cloudy.codoh.send(cid, "Migrate every page to the new router")
    assert len(FakeCloud.made) == 1
    assert any("long job" in i["text"] for i in items(cloudy, cid, "note"))
    other = cloudy.new_chat()
    assert cloudy.codoh.where_hint(other, "Migrate every page to the new router")["reason"]
    assert cloudy.codoh.where_hint(other, "Fix the typo") == {}
    assert cloudy.codoh.where_hint(cid, "Migrate every page") == {}  # it's Auto already


def test_a_task_that_ran_while_codoh_was_closed_is_picked_up(cloudy):
    cid = cloudy.new_chat()
    cloudy.codoh.configure(cid, {"where": "cloud"})
    cloudy.codoh.send(cid, "Fix it")
    cloudy.codoh.close_all()
    cloudy.codoh = cloudy.make_manager()
    cloudy.codoh._make_cloud = FakeCloud
    cloudy.codoh.resume_cloud()
    again = FakeCloud.made[-1]
    assert again.watched and again.kw["task"]["id"] == "session_1"
    assert cloudy.codoh._chat(cid).running
    again.finish()
    assert items(cloudy, cid, "cloud")[0]["state"] == "ready"
    cloudy.codoh.resume_cloud()
    assert FakeCloud.made[-1] is again


def test_what_you_add_while_it_works_there_waits_and_goes_as_a_follow_up(cloudy):
    cid = cloudy.new_chat()
    cloudy.codoh.configure(cid, {"where": "cloud"})
    cloudy.codoh._background = lambda work: work()
    cloudy.codoh.send(cid, "Fix it")
    [agent_] = FakeCloud.made  # it has no interrupt(): steering would break here
    cloudy.codoh.send(cid, "Also the tests", route="steer")
    assert agent_.sent == ["Fix it"]
    agent_.finish()
    assert agent_.sent[-1].endswith("Also the tests")


def test_the_phone_can_choose_the_cloud_and_bring_the_work_back(cloudy):
    from codoh.phone import views

    cid = cloudy.new_chat()
    assert views.post(cloudy.codoh, "/api/codoh/configure", {"id": cid, "where": "cloud"}, False)[
        "ok"
    ]
    assert cloudy.codoh._chat(cid).data["where"] == "cloud"
    got = views.post(cloudy.codoh, "/api/codoh/cloud", {"id": cid, "action": "bring_back"}, False)
    assert not got["ok"] and "no cloud task" in got["error"]


def test_claude_that_was_never_in_a_terminal_asks_its_questions_in_a_window(
    world, monkeypatch, tmp_path
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    assert not cloud.new_to_terminal("claude", home)  # not known
    (home / ".claude.json").write_text('{"oauthAccount": {}}', encoding="utf-8")
    assert cloud.new_to_terminal("claude", home) and not cloud.new_to_terminal("codex", home)
    (home / ".claude.json").write_text('{"hasCompletedOnboarding": true}', encoding="utf-8")
    assert not cloud.new_to_terminal("claude", home)
    assert "first questions" in cloud.needs_you("Choose the text style that looks best")

    opened = []
    monkeypatch.setattr(cloud, "open_terminal", lambda exe, folder: opened.append(folder))
    monkeypatch.setattr(cloud, "has_cloud", lambda a, e: True)
    monkeypatch.setattr(cloud, "new_to_terminal", lambda a: a == "claude")
    cid = world.new_chat()
    assert "first questions" in world.codoh.where_info(cid)["why_not"]
    assert world.codoh.cloud_setup("claude", cid) == {"ok": True} and opened == [world.project]
    monkeypatch.setattr(cloud, "new_to_terminal", lambda a: False)
    assert world.codoh.cloud_setup("claude", cid)["url"] == "https://claude.ai/code"
    assert len(opened) == 1 and not world.codoh.cloud_setup("opencode")["ok"]


def test_antigravitys_first_questions_are_read_from_its_own_note(tmp_path):
    note = tmp_path / ".gemini" / "antigravity-cli" / "cache" / "onboarding.json"
    note.parent.mkdir(parents=True)
    for text, done, new in (
        (None, None, False),  # it never said: starting it will tell
        ("{broken", None, False),
        ("[]", None, False),
        ('{"onboardingComplete": false}', False, True),
        ('{"onboardingComplete": true}', True, False),
    ):
        if text is not None:
            note.write_text(text, encoding="utf-8")
        assert cloud.first_questions_done(tmp_path) is done
        assert cloud.new_to_terminal("antigravity", tmp_path) is new
    trust = "Do you trust the contents of this folder?"
    assert "Antigravity asks once" in cloud.needs_you(trust, "antigravity")
    assert "Claude Code" in cloud.needs_you(trust)


def test_the_settings_say_whose_cloud_is_ready(cloudy, monkeypatch):
    why = {"codex": "", "claude": "", "antigravity": ""}
    done = [None]
    monkeypatch.setattr(cloudy.codoh, "cloud_why_not", lambda a, account, folder=None: why[a])
    monkeypatch.setattr(cloud, "first_questions_done", lambda: done[0])

    def ready():
        return [a["agent"] for a in cloudy.codoh.cloud_agents() if a["ready"]]

    assert ready() == []  # nothing is wrong, and nothing shows that it works either
    done[0] = True
    assert ready() == ["antigravity"]

    chat = cloudy.codoh._chat(cloudy.new_chat())
    cloudy.codoh._cloud_changed(
        chat, {"new": True, "agent": "claude", "id": "", "state": "running"}
    )
    assert ready() == ["antigravity"]  # it's only being started
    cloudy.codoh._cloud_changed(chat, {"id": "session_1"})
    assert ready() == ["claude", "antigravity"]
    cloudy.codoh._cloud_changed(chat, {"state": "failed"})
    assert ready() == ["claude", "antigravity"]  # that task failed; its cloud works

    why["claude"] = "Claude Code isn't installed."
    assert ready() == ["antigravity"]


def test_claude_without_github_is_never_told_to_upload_the_repository(project):
    asked = (
        "Upload this repository to Anthropic?\nThis cloud session isn't starting from GitHub, so "
        "Claude Code would upload your local repository instead\n> No, don't start the session"
    )
    seen = []

    def terminal(command, cwd, enough=None, **kw):
        seen.append((Path(cwd).parent, enough(asked)))
        return asked

    events = Events()
    agent("claude", project, events, terminal=terminal).send("Fix it")
    assert "allow this repository" in events.last()["error"]
    # the app can be there while Claude's server doesn't know it: where to have that checked
    assert "Check repository status" in events.last()["error"]
    assert seen == [(project, True)]  # it ends at once, without an answer
    assert cloud.heads(project, "claude/*") == {}
    assert git(project, "status", "--porcelain") == ""


def test_the_chats_choices_go_to_the_cloud_and_a_running_task_keeps_its_own(cloudy):
    cid = cloudy.new_chat()
    cloudy.codoh.configure(cid, {"where": "cloud", "effort": "xhigh", "mode": "plan"})
    summary = cloudy.codoh._chat(cid).summary()
    assert summary["cloud_takes"] == ["model", "effort", "mode"]
    cloudy.codoh.send(cid, "Fix it")
    [agent_] = FakeCloud.made
    assert agent_.kw["effort"] == "xhigh" and agent_.kw["mode"] == "plan"
    cloudy.codoh.configure(cid, {"effort": "low"})
    cloudy.codoh.configure(cid, {"mode": "full"})
    notes = [i["text"] for i in items(cloudy, cid, "note") if "keeps the model" in i["text"]]
    assert len(notes) == 1  # said once


def test_stop_never_pretends_for_a_cloud_task_it_cant_stop(cloudy):
    cid = cloudy.new_chat()
    cloudy.codoh.configure(cid, {"where": "cloud"})
    cloudy.codoh.send(cid, "Fix it")
    chat = cloudy.codoh._chat(cid)
    assert chat.running
    task = chat.summary()["cloud_task"]
    assert task["stoppable"] is False and task["site"] == "claude.ai"
    said = cloudy.codoh.stop(cid)
    assert said["ok"] is False and "claude.ai" in said["error"] and said["url"]
    assert chat.running and not getattr(FakeCloud.made[0], "interrupted", False)
    from codoh.engine import voice

    assert "claude.ai" in voice.act(cloudy.codoh, "stop").said


# ----- Abdoh can do it all by voice (story 327A) -----


def test_by_voice_set_the_place_and_bring_back(cloudy, monkeypatch):
    from codoh.engine import report, voice

    cid = cloudy.new_chat()
    cloudy.codoh.viewing = cid
    assert voice.act(cloudy.codoh, "set | in the cloud").said == ""
    assert cloudy.codoh._chat(cid).data["where"] == "cloud"
    cloudy.codoh.send(cid, "Fix it")
    said = report.report(cloudy.codoh, "what is it doing")
    assert "It runs in the cloud." in said and "is working in the cloud" in said
    assert "still working" in voice.act(cloudy.codoh, "cloud | back").said.lower()
    assert voice.act(cloudy.codoh, "cloud | done").said == "" and FakeCloud.made[0].marked
    FakeCloud.made[0].finish()
    monkeypatch.setattr(cloud, "bring_back", lambda t: {"brought": "d", "stat": "1 file changed"})
    assert voice.act(cloudy.codoh, "cloud | back").said == ""
    assert "brought back into the folder" in report.report(cloudy.codoh, "and now?")
    assert voice.act(cloudy.codoh, "set | run it here").said == ""
    assert cloudy.codoh._chat(cid).data["where"] == "local"
    assert voice.act(cloudy.codoh, "cloud | sideways").said == voice.UNKNOWN


def test_by_voice_a_new_chat_in_the_cloud(cloudy):
    from codoh.engine import voice

    folder = cloudy.tmp_path / "portfolio"
    folder.mkdir(exist_ok=True)
    done = voice.act(cloudy.codoh, f"cloud | new | {folder} | Add a dark mode", roots=[])
    assert done.said == "" and done.chat
    assert cloudy.codoh._chat(done.chat).data["where"] == "cloud"
    assert FakeCloud.made[-1].sent == ["Add a dark mode"]


def test_by_voice_codoh_changes_how_it_looks(world):
    from codoh.engine import voice

    done = voice.act(world.codoh, "customize | hide the Run chip")
    assert done.said == "" and done.chat and world.codoh.viewing == done.chat
    chat = world.codoh._chat(done.chat)
    assert Path(chat.data["folder"]).name == "mods"
    assert chat.data["title"] == "Customize: hide the Run chip"
    assert world.engines[-1].sent[-1].endswith("What the user wants: hide the Run chip")
    assert voice.act(world.codoh, "customize |  ").said == "Say what you'd like to change."
