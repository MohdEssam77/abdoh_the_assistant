"""Codex in Codoh (story 170): its app-server's messages as Codoh's events, approvals and
questions answered, and getting Codex (downloaded, checked, signed in). A fake app-server
stands in for Codex: nothing here runs Codex or goes online."""

import io
import json
import queue
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

from abdoh import download
from abdoh_core.ai.agents import cards, codex_setup
from abdoh_core.ai.agents.appserver import AppServer, AppServerError
from abdoh_core.ai.agents.codex import (
    DIED,
    FRESH,
    NO_SANDBOX,
    NOT_SIGNED_IN,
    START_FAILED,
    CodexChat,
    change_diff,
    command_tool,
    shown_command,
    version_of,
)

WAIT = 5.0


def wait_for(check, seconds=WAIT):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.005)
    raise AssertionError("it didn't happen")


# ----- a fake Codex app-server -----


class _Output:
    """The server's stdout: one JSON message per line, None to end."""

    def __init__(self):
        self.queue = queue.Queue()

    def __iter__(self):
        while True:
            message = self.queue.get()
            if message is None:
                return
            yield json.dumps(message) + "\n"

    def close(self):
        self.queue.put(None)


class _Input:
    """The server's stdin: each line Codoh writes is handled at once."""

    def __init__(self, fake, proc):
        self.fake, self.proc, self.buffer = fake, proc, ""

    def write(self, text):
        if self.proc.returncode is not None:
            raise OSError("the pipe is closed")
        self.buffer += text
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self.fake.handle(json.loads(line), self.proc)
        return len(text)

    def flush(self):
        pass

    def close(self):
        pass


class _Proc:
    def __init__(self, fake):
        self.stdout = _Output()
        self.stdin = _Input(fake, self)
        self.returncode = None

    def poll(self):
        return self.returncode

    def kill(self):
        if self.returncode is None:
            self.returncode = -9
            self.stdout.close()

    def wait(self, timeout=None):
        return self.returncode


class FakeCodex:
    """Codex's app-server in the test's process: answers what Codoh asks and plays
    `on_turn(server, params)` for each turn."""

    def __init__(
        self,
        on_turn=None,
        sandbox="ready",
        sandbox_ok=True,
        resume=True,
        account=None,
        models=(),
        login=True,
    ):
        self.on_turn = on_turn or (lambda server, params: server.finish())
        self.sandbox, self.sandbox_ok, self.resume = sandbox, sandbox_ok, resume
        self.account, self.models, self.login = account, list(models), login
        self.got = []  # what Codoh sent, in order
        self.answers = {}  # our request's id -> Codoh's answer
        self._answered = threading.Condition()
        self.procs = []
        self.thread = "th-1"
        self.turn = ""
        self.turns = 0

    def popen(self, command, **kwargs):
        proc = _Proc(self)
        proc.command, proc.kwargs = command, kwargs
        self.procs.append(proc)
        return proc

    @property
    def proc(self):
        return self.procs[-1]

    def asked(self, method):
        return [m.get("params") for m in self.got if m.get("method") == method]

    def send(self, method, params=None):
        self.proc.stdout.queue.put({"method": method, "params": params or {}})

    def ask(self, number, method, params):
        """A request to Codoh: waits for its answer."""
        with self._answered:
            self.answers.pop(number, None)
        self.proc.stdout.queue.put({"id": number, "method": method, "params": params})
        with self._answered:
            self._answered.wait_for(lambda: number in self.answers, WAIT)
        return self.answers.get(number)

    def finish(self, status="completed", error=None):
        turn = {"id": self.turn, "status": status, "error": error, "items": []}
        self.send("turn/completed", {"threadId": self.thread, "turn": turn})

    def die(self):
        self.proc.returncode = 1
        self.proc.stdout.close()

    def handle(self, message, proc):
        self.got.append(message)
        method, number = message.get("method"), message.get("id")
        params = message.get("params") or {}

        def reply(result=None, error=None):
            answer = {"id": number, "error": error} if error else {"id": number, "result": result}
            proc.stdout.queue.put(answer)

        if method is None:  # Codoh answers one of our requests
            with self._answered:
                self.answers[number] = message.get("result")
                self._answered.notify_all()
        elif method == "initialize":
            reply({"userAgent": "codex_cli_rs/0.174.0"})
        elif method == "windowsSandbox/readiness":
            reply({"status": self.sandbox})
        elif method == "windowsSandbox/setupStart":
            reply({"started": True})
            error = None if self.sandbox_ok else "no rights"
            self.send(
                "windowsSandbox/setupCompleted",
                {"mode": "unelevated", "success": self.sandbox_ok, "error": error},
            )
        elif method == "thread/start":
            reply({"thread": {"id": self.thread}, "model": params.get("model") or "gpt-6.2"})
        elif method == "thread/resume":
            if not self.resume:
                reply(error={"code": -32600, "message": "no rollout found"})
            else:
                self.thread = params["threadId"]
                reply({"thread": {"id": self.thread}, "model": "gpt-6.2"})
        elif method == "turn/start":
            self.turns += 1
            self.turn = f"turn-{self.turns}"
            reply({"turn": {"id": self.turn, "status": "inProgress", "items": []}})
            threading.Thread(target=self.on_turn, args=(self, params), daemon=True).start()
        elif method == "turn/interrupt":
            reply({})
            self.finish("interrupted")
        elif method == "account/read":
            reply({"account": self.account, "requiresOpenaiAuth": True})
        elif method == "model/list":
            reply({"data": self.models, "nextCursor": None})
        elif method == "account/login/start":
            reply({"type": "chatgpt", "authUrl": "https://auth.example/login", "loginId": "l-1"})
            if self.login is not None:  # None: the user never finishes in the browser
                if self.login:
                    self.account = SIGNED_IN
                self.send(
                    "account/login/completed",
                    {
                        "loginId": "l-1",
                        "success": self.login,
                        "error": None if self.login else "The sign-in was cancelled.",
                    },
                )
        elif method == "account/logout":
            self.account = None
            reply({})
        elif number is not None:
            reply(error={"code": -32601, "message": f"unknown method {method}"})


SIGNED_IN = {"type": "chatgpt", "email": "someone@example.com", "planType": "plus"}
MODELS = [
    {
        "id": "gpt-6.2",
        "model": "gpt-6.2",
        "displayName": "GPT-6.2",
        "description": "Smart",
        "hidden": False,
        "isDefault": False,
        "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "high"}],
    },
    {
        "id": "gpt-6.2-codex",
        "model": "gpt-6.2-codex",
        "displayName": "GPT-6.2-Codex",
        "description": "For coding",
        "hidden": False,
        "isDefault": True,
        "supportedReasoningEfforts": [],
    },
    {"id": "old", "model": "old", "displayName": "Old", "hidden": True},
]


class Run:
    """A CodexChat on the fake, and the events it gave."""

    def __init__(self, folder, fake, **settings):
        self.fake = fake
        self.events = []
        self.exe = folder / "codex" / "bin" / "codex.exe"
        settings.setdefault("windows_sandbox", False)
        self.chat = CodexChat(self.exe, folder, self.events.append, popen=fake.popen, **settings)

    def of(self, kind):
        return [e for e in self.events if e["type"] == kind]

    def turn(self, text="Fix it"):
        """Send and wait for its done."""
        before = len(self.of("done"))
        self.chat.send(text)
        return wait_for(lambda: self.of("done")[before:])[0]

    def approval(self, n=0):
        return wait_for(lambda: self.of("approval")[n:])[0]


@pytest.fixture
def folder(tmp_path):
    work = tmp_path / "project"
    work.mkdir()
    return work


# ----- small helpers -----


def test_versions_commands_and_changes(folder):
    assert version_of("codex-cli 0.174.0") == (0, 174, 0)
    assert version_of("rust-v0.160.1") == (0, 160, 1) and version_of("") is None
    powershell = r'"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe" -Command "pytest -q"'
    assert shown_command(powershell) == "pytest -q"
    assert shown_command(["bash", "-lc", "ls -la"]) == "ls -la"
    assert shown_command("npm test") == "npm test"
    read = {"command": "cat a.py", "commandActions": [{"type": "read", "path": "a.py"}]}
    assert command_tool(read) == ("Read", {"file_path": "a.py"})
    search = {"commandActions": [{"type": "search", "query": "def add", "path": "src"}]}
    assert command_tool(search) == ("Grep", {"pattern": "def add", "path": "src"})
    assert command_tool({"commandActions": [{"type": "listFiles"}]}) == ("LS", {"path": "."})
    both = {"command": "cat a && ls", "commandActions": [{"type": "read"}, {"type": "listFiles"}]}
    assert command_tool(both) == ("Bash", {"command": "cat a && ls", "description": ""})
    path = str(folder / "calc.py")
    added = change_diff({"path": path, "kind": {"type": "add"}, "diff": "x = 1\n"}, folder)
    assert added[:2] == (path, "Write") and "+x = 1" in added[2] and "+++ b/calc.py" in added[2]
    gone = change_diff({"path": path, "kind": {"type": "delete"}, "diff": "x = 1\n"}, folder)
    assert gone[1] == "Edit" and "-x = 1" in gone[2]
    hunk = "@@ -1 +1 @@\n-a - b\n+a + b\n"
    changed = change_diff({"path": path, "kind": {"type": "update"}, "diff": hunk}, folder)
    assert changed[2] == f"--- a/calc.py\n+++ b/calc.py\n{hunk}"
    whole = "--- a/calc.py\n+++ b/calc.py\n" + hunk
    assert change_diff({"path": path, "kind": "update", "diff": whole}, folder)[2] == whole


def test_a_card_shows_the_diff_codex_gave(folder):
    diff = "--- a/calc.py\n+++ b/calc.py\n@@ -1 +1 @@\n-a - b\n+a + b\n"
    card = cards.card("Edit", {"file_path": str(folder / "calc.py"), "diff": diff}, folder)
    assert card["kind"] == "edit" and card["diff"] == diff and card["title"] == "calc.py"


# ----- a chat with Codex -----


def test_a_reply_becomes_codohs_events(folder, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-for-codex")
    calc, new = str(folder / "calc.py"), str(folder / "test_calc.py")
    shell = r'"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe" -Command "pytest -q"'

    def turn(server, params):
        server.send("turn/started", {"threadId": server.thread, "turn": {"id": server.turn}})
        server.send("item/started", {"item": {"type": "reasoning", "id": "r1"}})
        server.send("item/agentMessage/delta", {"itemId": "m1", "delta": "Let me "})
        server.send("item/agentMessage/delta", {"itemId": "m1", "delta": "look."})
        server.send(
            "item/completed", {"item": {"type": "agentMessage", "id": "m1", "text": "Let me look."}}
        )
        run = {
            "type": "commandExecution",
            "id": "c1",
            "command": shell,
            "status": "inProgress",
            "commandActions": [{"type": "unknown", "command": "pytest -q"}],
        }
        server.send("item/started", {"item": run})
        server.send(
            "item/completed",
            {"item": {**run, "status": "failed", "exitCode": 1, "aggregatedOutput": "1 failed"}},
        )
        read = {
            "type": "commandExecution",
            "id": "c2",
            "command": "cat calc.py",
            "status": "inProgress",
            "commandActions": [{"type": "read", "path": calc}],
        }
        server.send("item/started", {"item": read})
        server.send(
            "item/completed",
            {"item": {**read, "status": "completed", "exitCode": 0, "aggregatedOutput": "def add"}},
        )
        change = {
            "type": "fileChange",
            "id": "f1",
            "status": "inProgress",
            "changes": [
                {"path": calc, "kind": {"type": "update"}, "diff": "@@ -1 +1 @@\n-a - b\n+a + b\n"},
                {"path": new, "kind": {"type": "add"}, "diff": "def test_add():\n    pass\n"},
            ],
        }
        server.send("item/started", {"item": change})
        server.send("item/completed", {"item": {**change, "status": "completed"}})
        server.send("item/agentMessage/delta", {"itemId": "m2", "delta": "Fixed."})
        server.send("item/agentMessage/delta", {"itemId": "m3", "delta": "All green."})
        server.finish()

    fake = FakeCodex(turn)
    run = Run(folder, fake)
    (run.exe.parent.parent / "codex-path").mkdir(parents=True)
    done = run.turn("Fix the add function")
    assert done["ok"] and not done["error"] and not done["limit"] and not done["stopped"]
    proc = fake.procs[0]
    assert proc.command == [str(run.exe), "app-server"] and proc.kwargs["cwd"] == folder
    env = proc.kwargs["env"]
    assert "OPENAI_API_KEY" not in env and env["PATH"].startswith(str(run.exe.parent.parent))
    [hello] = fake.asked("initialize")
    assert hello["clientInfo"]["name"] == "abdoh_codoh" and fake.asked("initialized") == [None]
    assert fake.asked("thread/start") == [
        {
            "cwd": str(folder),
            "approvalPolicy": "untrusted",
            "sandbox": "workspace-write",
            "serviceName": "abdoh",
        }
    ]
    assert fake.asked("turn/start") == [
        {
            "threadId": "th-1",
            "input": [{"type": "text", "text": "Fix the add function"}],
            "approvalPolicy": "untrusted",
            "sandboxPolicy": {"type": "workspaceWrite"},
        }
    ]
    assert run.of("session") == [{"type": "session", "id": "th-1"}]
    assert [e["delta"] for e in run.of("text")] == ["Let me ", "look.", "Fixed.", "\n\nAll green."]
    tools = run.of("tool")
    assert [(t["id"], t["name"]) for t in tools] == [
        ("c1", "Bash"),
        ("c2", "Read"),
        ("f1#0", "Edit"),
        ("f1#1", "Write"),
    ]
    assert tools[0]["input"] == {"command": "pytest -q", "description": ""}
    assert tools[1]["input"] == {"file_path": calc}
    assert tools[2]["input"]["diff"].startswith("--- a/calc.py\n+++ b/calc.py\n@@")
    assert "+def test_add():" in tools[3]["input"]["diff"]
    results = {r["id"]: r for r in run.of("tool_result")}
    assert not results["c1"]["ok"] and results["c1"]["output"] == "1 failed\n(exit code 1)"
    assert results["c2"]["ok"] and results["c2"]["output"] == "def add"
    assert results["f1#0"]["ok"] and results["f1#0"]["result"]["diff"] == tools[2]["input"]["diff"]
    assert {"type": "status", "text": "Thinking"} in run.events
    card = cards.card(tools[2]["name"], tools[2]["input"], folder)
    assert card["diff"] == tools[2]["input"]["diff"] and card["title"] == "calc.py"
    # the next message: the same Codex, the same thread
    run.turn("and the docs")
    assert len(fake.procs) == 1 and len(fake.asked("thread/start")) == 1
    assert fake.asked("turn/start")[1]["threadId"] == "th-1"


def test_settings_reach_codex(folder):
    fake = FakeCodex()
    run = Run(folder, fake, model="gpt-6.2-codex", mode="full", effort="max")
    run.turn()
    [thread] = fake.asked("thread/start")
    assert thread["model"] == "gpt-6.2-codex" and thread["approvalPolicy"] == "never"
    assert thread["sandbox"] == "danger-full-access"
    [turn] = fake.asked("turn/start")
    assert turn["model"] == "gpt-6.2-codex" and turn["effort"] == "xhigh"
    assert turn["sandboxPolicy"] == {"type": "dangerFullAccess"} and "collaborationMode" not in turn
    run.chat.set_model("default")
    run.chat.set_effort("")
    run.chat.set_mode("auto_edit")
    run.turn()
    turn = fake.asked("turn/start")[1]
    assert "model" not in turn and "effort" not in turn
    assert (
        turn["approvalPolicy"] == "on-request" and turn["sandboxPolicy"]["type"] == "workspaceWrite"
    )


def test_plan_mode_and_codexs_plan(folder):
    def turn(server, params):
        steps = [
            {"step": "Read the code", "status": "completed"},
            {"step": "Fix it", "status": "inProgress"},
        ]
        server.send("turn/plan/updated", {"turnId": server.turn, "plan": steps})
        server.finish()

    fake = FakeCodex(turn)
    run = Run(folder, fake, mode="plan")
    run.turn()
    assert fake.asked("thread/start")[0]["sandbox"] == "read-only"
    first = fake.asked("turn/start")[0]
    assert first["sandboxPolicy"] == {"type": "readOnly"}
    assert first["collaborationMode"] == {
        "mode": "plan",
        "settings": {"model": "gpt-6.2", "reasoning_effort": None},
    }
    [todo] = run.of("tool")
    assert todo["name"] == "TodoWrite" and todo["input"]["todos"] == [
        {"content": "Read the code", "status": "completed"},
        {"content": "Fix it", "status": "in_progress"},
    ]
    run.chat.set_mode("ask")
    run.turn()
    run.turn()
    second, third = fake.asked("turn/start")[1:]
    assert second["collaborationMode"]["mode"] == "default"  # out of plan mode
    assert "collaborationMode" not in third


def test_a_command_asks_first(folder):
    decisions = []

    def turn(server, params):
        run = {
            "type": "commandExecution",
            "id": "c1",
            "command": "npm install",
            "commandActions": [],
            "status": "inProgress",
        }
        server.send("item/started", {"item": run})
        decisions.append(
            server.ask(
                7,
                "item/commandExecution/requestApproval",
                {
                    "threadId": server.thread,
                    "turnId": server.turn,
                    "itemId": "c1",
                    "command": "npm install",
                    "reason": "It needs the network.",
                    "availableDecisions": ["accept", "acceptForSession", "decline", "cancel"],
                },
            )
        )
        status = "completed" if decisions[-1]["decision"].startswith("accept") else "declined"
        server.send("item/completed", {"item": {**run, "status": status, "exitCode": None}})
        server.finish()

    fake = FakeCodex(turn)
    run = Run(folder, fake)
    run.chat.send("Install it")
    asked = run.approval()
    assert asked == {
        "type": "approval",
        "id": "7",
        "tool": "Bash",
        "input": {"command": "npm install", "description": "It needs the network."},
        "description": "It needs the network.",
        "suggestions": [{"label": "Allow this command for the rest of the chat"}],
        "tool_use_id": "c1",
    }
    run.chat.answer("7", True, rules=asked["suggestions"])
    wait_for(lambda: run.of("done"))
    assert decisions == [{"decision": "acceptForSession"}]
    run.chat.send("Again")
    run.approval(1)
    run.chat.answer("7", False)
    wait_for(lambda: len(run.of("done")) == 2)
    assert decisions[1] == {"decision": "decline"}
    last = run.of("tool_result")[-1]
    assert not last["ok"] and last["output"] == "Not run: you said no."
    run.chat.answer("7", True)  # answered already: nothing more is sent
    assert len([m for m in fake.got if "method" not in m]) == 2


def test_a_change_asks_first(folder):
    decisions = []
    path = str(folder / "calc.py")

    def turn(server, params):
        change = {
            "type": "fileChange",
            "id": "f1",
            "status": "inProgress",
            "changes": [
                {"path": path, "kind": {"type": "update"}, "diff": "@@ -1 +1 @@\n-a\n+b\n"}
            ],
        }
        server.send("item/started", {"item": change})
        decisions.append(
            server.ask(
                "r-2",
                "item/fileChange/requestApproval",
                {
                    "threadId": server.thread,
                    "turnId": server.turn,
                    "itemId": "f1",
                    "reason": None,
                    "grantRoot": None,
                },
            )
        )
        server.send("item/completed", {"item": {**change, "status": "completed"}})
        server.finish()

    run = Run(folder, FakeCodex(turn))
    run.chat.send("Change it")
    asked = run.approval()
    assert asked["tool"] == "Edit" and asked["tool_use_id"] == "f1#0"
    assert asked["input"] == {
        "file_path": path,
        "diff": "--- a/calc.py\n+++ b/calc.py\n@@ -1 +1 @@\n-a\n+b\n",
    }
    assert asked["suggestions"] == [
        {"label": "Allow changes to these files for the rest of the chat"}
    ]
    run.chat.answer("r-2", True)
    wait_for(lambda: run.of("done"))
    assert decisions == [{"decision": "accept"}]


def test_codex_asks_a_question(folder):
    answers = []

    def turn(server, params):
        answers.append(
            server.ask(
                9,
                "item/tool/requestUserInput",
                {
                    "threadId": server.thread,
                    "turnId": server.turn,
                    "itemId": "q1",
                    "questions": [
                        {
                            "id": "db",
                            "header": "Database",
                            "question": "Which database?",
                            "isOther": True,
                            "isSecret": False,
                            "options": [
                                {"label": "Postgres", "description": "The usual"},
                                {"label": "SQLite", "description": ""},
                            ],
                        }
                    ],
                },
            )
        )
        server.finish()

    run = Run(folder, FakeCodex(turn))
    run.chat.send("Set up the database")
    asked = run.approval()
    assert asked["tool"] == "AskUserQuestion" and asked["id"] == "9"
    assert asked["input"]["questions"] == [
        {
            "question": "Which database?",
            "header": "Database",
            "multiSelect": False,
            "options": [
                {"label": "Postgres", "description": "The usual"},
                {"label": "SQLite", "description": ""},
            ],
        }
    ]
    data = {**asked["input"], "answers": {"Which database?": "Postgres"}}
    run.chat.answer("9", True, data=data)
    wait_for(lambda: run.of("done"))
    assert answers == [{"answers": {"db": {"answers": ["Postgres"]}}}]
    run.chat.send("again")
    run.approval(1)
    run.chat.answer("9", False, data=asked["input"], note="The user skipped the question.")
    wait_for(lambda: len(run.of("done")) == 2)
    assert answers[1] == {"answers": {"db": {"answers": []}}}


def test_more_access_and_a_connectors_question_are_cards(folder):
    got = []
    wanted = {"network": {"enabled": True}, "fileSystem": None}
    form = {"serverName": "Cloud", "mode": "form", "message": "Which region?",
            "requestedSchema": {"properties": {"Region": {"enum": ["eu", "us"]}}}}  # fmt: skip

    def turn(server, params):
        asks = {"itemId": "x", "reason": "To install", "permissions": wanted}
        got.append(server.ask(3, "item/permissions/requestApproval", asks))
        got.append(server.ask(4, "mcpServer/elicitation/request", form))
        server.finish()

    run = Run(folder, FakeCodex(turn))
    run.chat.send("Deploy it")
    access = run.approval()
    assert access["tool"] == "more access" and access["description"] == "To install"
    run.chat.answer(access["id"], True, rules=access["suggestions"])
    asked = run.approval(1)
    assert asked["tool"] == "AskUserQuestion" and asked["description"] == "Cloud asks"
    run.chat.answer(asked["id"], True, data={"answers": {"Region": "eu"}})
    wait_for(lambda: run.of("done"))
    assert got == [{"permissions": {"network": {"enabled": True}}, "scope": "session"},
                   {"action": "accept", "content": {"Region": "eu"}}]  # fmt: skip


def test_a_question_codex_no_longer_asks_leaves_the_chat(folder):
    def turn(server, params):
        server.send("serverRequest/resolved", {"threadId": server.thread, "requestId": 3})
        server.finish()

    run = Run(folder, FakeCodex(turn))
    run.chat._requests["3"] = {"id": 3, "kind": "command"}
    run.turn()
    assert [e["id"] for e in run.of("withdrawn")] == ["3"]


def test_what_codoh_doesnt_know_is_declined_and_said(folder):
    got = []

    def turn(server, params):
        got.append(server.ask(4, "something/new", {}))
        server.finish()

    run = Run(folder, FakeCodex(turn))
    run.turn()
    assert got == [{"decision": "decline"}] and run.of("approval") == []
    assert any("something/new" in n["text"] for n in run.of("note"))


def test_a_used_up_limit(folder):
    from abdoh.claude.chain import why

    resets = time.time() + 3600
    error = {"message": "You've hit your usage limit.", "codexErrorInfo": "usageLimitExceeded"}

    def turn(server, params):
        server.send(
            "account/rateLimits/updated",
            {
                "rateLimits": {
                    "primary": {"usedPercent": 100, "resetsAt": resets, "windowDurationMins": 300},
                    "secondary": {"usedPercent": 40, "resetsAt": resets + 999},
                }
            },
        )
        server.send("error", {"error": error, "willRetry": False})
        server.finish("failed", error)

    from abdoh_core.ai import usage

    usage.clear_all()
    done = Run(folder, FakeCodex(turn)).turn()
    assert not done["ok"] and done["limit"] and done["resets_at"] == resets
    windows = usage.seen("chatgpt")["windows"]  # the Usage panel knows too (story 293)
    assert [(w["label"], w["used"], w["status"]) for w in windows] == [
        ("5-hour", 1.0, "rejected"), ("Limit", 0.4, "allowed")]  # fmt: skip
    usage.clear_all()
    text = why("chatgpt", "limit", resets, time.time())
    assert done["error"] == f"{text[:1].upper()}{text[1:]}." and "until" in done["error"]


@pytest.mark.parametrize(
    ("error", "said"),
    [
        ({"message": "401", "codexErrorInfo": "unauthorized"}, NOT_SIGNED_IN),
        (
            {"message": "The model isn't there.", "codexErrorInfo": "modelNotFound"},
            "The model isn't there.",
        ),
        (None, DIED),
    ],
)
def test_what_went_wrong(folder, error, said):
    done = Run(folder, FakeCodex(lambda server, params: server.finish("failed", error))).turn()
    assert not done["ok"] and done["error"] == said and not done["limit"]


def test_a_retry_shows_as_a_status(folder):
    def turn(server, params):
        server.send("error", {"error": {"message": "Reconnecting... 1/5"}, "willRetry": True})
        server.finish()

    run = Run(folder, FakeCodex(turn))
    assert run.turn()["ok"]
    assert {"type": "status", "text": "Reconnecting"} in run.events


def test_stop(folder):
    def turn(server, params):
        server.send(
            "item/started",
            {
                "item": {
                    "type": "commandExecution",
                    "id": "c1",
                    "command": "sleep 100",
                    "commandActions": [],
                }
            },
        )

    fake = FakeCodex(turn)
    run = Run(folder, fake)
    run.chat.send("Wait a while")
    wait_for(lambda: run.of("tool"))
    run.chat.interrupt()
    done = wait_for(lambda: run.of("done"))[0]
    assert done["stopped"] and done["ok"] and not done["error"]
    assert fake.asked("turn/interrupt") == [{"threadId": "th-1", "turnId": "turn-1"}]


def test_a_chat_goes_on_in_its_thread(folder):
    fake = FakeCodex()
    run = Run(folder, fake, session_id="th-old")
    run.turn()
    assert fake.asked("thread/resume") == [{"threadId": "th-old", "excludeTurns": True}]
    assert fake.asked("thread/start") == [] and run.of("session") == []
    assert fake.asked("turn/start")[0]["threadId"] == "th-old"


def test_a_lost_thread_starts_a_new_one(folder):
    fake = FakeCodex(resume=False)
    run = Run(folder, fake, session_id="th-old")
    run.turn()
    assert run.of("note") == [{"type": "note", "text": FRESH}]
    assert run.of("session") == [{"type": "session", "id": "th-1"}]
    assert fake.asked("turn/start")[0]["threadId"] == "th-1"


def test_the_windows_sandbox_is_set_up_once(folder):
    fake = FakeCodex(sandbox="notConfigured")
    run = Run(folder, fake, windows_sandbox=True)
    run.turn()
    assert fake.asked("windowsSandbox/setupStart") == [{"mode": "unelevated", "cwd": str(folder)}]
    assert run.of("note") == [] and fake.asked("thread/start")[0]["sandbox"] == "workspace-write"
    run.turn()
    assert len(fake.asked("windowsSandbox/readiness")) == 1


def test_without_the_sandbox_everything_asks(folder):
    fake = FakeCodex(sandbox="notConfigured", sandbox_ok=False)
    run = Run(folder, fake, mode="auto_edit", windows_sandbox=True)
    run.turn()
    assert run.of("note") == [{"type": "note", "text": NO_SANDBOX.format(error="no rights")}]
    [thread] = fake.asked("thread/start")
    assert thread["approvalPolicy"] == "untrusted" and thread["sandbox"] == "danger-full-access"
    run.chat.set_mode("plan")
    run.turn()
    assert fake.asked("turn/start")[1]["sandboxPolicy"] == {"type": "readOnly"}  # still safe


def test_codex_stops_in_the_middle(folder):
    def turn(server, params):
        server.send("item/agentMessage/delta", {"itemId": "m1", "delta": "Working on"})
        server.die()

    fake = FakeCodex(turn)
    run = Run(folder, fake)
    done = run.turn()
    assert not done["ok"] and done["error"] == DIED and not run.chat.alive()
    fake.on_turn = lambda server, params: server.finish()
    assert run.turn()["ok"] and len(fake.procs) == 2  # started again for the next message


def test_an_earlier_codex_that_ends_late_doesnt_end_the_new_reply(folder):
    """It died between two messages, and the next message was told "stopped unexpectedly"."""
    ended = threading.Event()

    def on_turn(server, params):
        if len(server.procs) == 2:  # only now the first one's end is noticed
            server.procs[0].stdout.close()
            assert ended.wait(WAIT)
        server.finish()

    fake = FakeCodex(on_turn)
    run = Run(folder, fake)
    assert run.turn()["ok"]
    first = run.chat._server
    first._on_exit = lambda detail, real=first._on_exit: (real(detail), ended.set())
    fake.proc.returncode = 1
    assert run.turn()["ok"] and len(fake.procs) == 2 and ended.is_set()


def test_codex_that_wont_start(folder):
    def broken(command, **kwargs):
        raise OSError("not a program")

    chat = CodexChat(
        folder / "codex.exe", folder, lambda event: None, popen=broken, windows_sandbox=False
    )
    with pytest.raises(RuntimeError, match=START_FAILED):
        chat.send("hi")


def test_close_ends_codex_quietly(folder):
    fake = FakeCodex(lambda server, params: None)  # never finishes
    run = Run(folder, fake)
    run.chat.send("hi")
    wait_for(lambda: fake.asked("turn/start"))
    run.chat.close()
    assert fake.proc.returncode is not None and not run.chat.alive()
    time.sleep(0.05)
    assert run.of("done") == []  # closed by Codoh: no error to show


# ----- the JSON-RPC pipe, with a real process -----

ECHO = """
import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "echo":
        print(json.dumps({"id": m["id"], "result": m["params"]}), flush=True)
    elif m.get("method") == "fail":
        print(json.dumps({"id": m["id"], "error": {"code": -7, "message": "no"}}), flush=True)
    elif m.get("method") == "tell":
        print("not json", flush=True)
        print(json.dumps({"method": "told", "params": {"x": 1}}), flush=True)
    elif m.get("method") == "quit":
        sys.stderr.write("bye now")
        sys.exit(3)
"""


def test_the_pipe_to_a_real_process(tmp_path):
    script = tmp_path / "echo_server.py"
    script.write_text(ECHO, encoding="utf-8")
    heard, ended = [], []
    python = [sys.executable, "-I", "-X", "utf8"]  # Codex writes UTF-8; so does this one
    server = AppServer(
        [*python, str(script)], tmp_path, None, heard.append, on_exit=ended.append, name="echo"
    )
    try:
        assert server.request("echo", {"text": "héllo"}, timeout=WAIT) == {"text": "héllo"}
        with pytest.raises(AppServerError) as failed:
            server.request("fail", timeout=WAIT)
        assert failed.value.code == -7 and str(failed.value) == "no"
        server.notify("tell", {})
        wait_for(lambda: heard)
        assert heard == [
            {"method": "told", "params": {"x": 1}}
        ]  # the line that isn't JSON: skipped
        server.notify("quit", {})
        wait_for(lambda: ended)
        assert ended == ["bye now"] and not server.alive()
        with pytest.raises(AppServerError):
            server.request("echo", {}, timeout=WAIT)
    finally:
        server.close()


def test_a_request_isnt_left_waiting_when_the_process_ends(tmp_path):
    script = tmp_path / "quiet.py"
    script.write_text("import sys\nsys.stdin.readline()\n", encoding="utf-8")
    server = AppServer([sys.executable, "-I", str(script)], tmp_path, None, lambda m: None)
    try:
        started = time.monotonic()
        with pytest.raises(AppServerError, match="stopped"):
            server.request("anything", {}, timeout=WAIT)
        assert time.monotonic() - started < WAIT
    finally:
        server.close()


# ----- getting Codex -----


def _package(files=None) -> bytes:
    files = files or {"bin/codex.exe": b"MZ codex", "codex-path/rg.exe": b"MZ rg"}
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return data.getvalue()


def test_the_newest_downloaded_codex(tmp_path):
    for version in ("0.160.0", "0.174.0", "0.99.0"):
        exe = tmp_path / "agents" / "codex" / version / "bin" / "codex.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"MZ")
    (tmp_path / "agents" / "codex" / "download").mkdir()
    assert codex_setup.installed(tmp_path).parent.parent.name == "0.174.0"
    assert codex_setup.installed(tmp_path / "nothing") is None


def test_a_codex_on_the_path(tmp_path):
    def run(version):
        return lambda *a, **k: subprocess.CompletedProcess(a, 0, f"codex-cli {version}\n", "")

    exe = str(tmp_path / "codex.exe")
    assert codex_setup.on_path(lambda name: exe, run("0.174.0")) == Path(exe)
    assert codex_setup.on_path(lambda name: exe, run("0.100.0")) is None  # too old
    assert codex_setup.on_path(lambda name: str(tmp_path / "codex.cmd"), run("0.174.0")) is None
    assert codex_setup.on_path(lambda name: None, run("0.174.0")) is None


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _release(digest="sha256:ab12", name=None):
    asset = {"name": name or codex_setup.package_name(), "size": 1234, "digest": digest}
    other = {"name": "codex-npm-0.174.0.tgz", "size": 9, "digest": "sha256:ff"}
    body = json.dumps({"tag_name": "rust-v0.174.0", "assets": [other, asset]}).encode()
    return lambda request, timeout: _Response(body)


def test_the_latest_release():
    version, asset = codex_setup.latest(_release())
    name = codex_setup.package_name()
    assert version == "0.174.0" and asset.files == ((name, 1234, "ab12"),)
    assert (
        asset.url(name) == f"https://github.com/openai/codex/releases/download/rust-v0.174.0/{name}"
    )
    assert asset.folder == "agents/codex/download"
    with pytest.raises(download.DownloadError, match="no checksum"):
        codex_setup.latest(_release(digest=""))
    with pytest.raises(download.DownloadError, match="Couldn't find"):
        codex_setup.latest(_release(name="something-else.zip"))

    def offline(request, timeout):
        raise OSError("no internet")

    with pytest.raises(download.DownloadError, match="Couldn't find"):
        codex_setup.latest(offline)


def test_unpacking_the_package(tmp_path):
    archive = tmp_path / "codex.tar.gz"
    archive.write_bytes(_package())
    exe = codex_setup.unpack(archive, tmp_path / "0.174.0")
    assert exe == tmp_path / "0.174.0" / "bin" / "codex.exe" and exe.read_bytes() == b"MZ codex"
    assert (tmp_path / "0.174.0" / "codex-path" / "rg.exe").is_file()
    assert not (tmp_path / "0.174.0.part").exists()


@pytest.mark.parametrize("bad", ["../evil.txt", "/abs/evil.txt", "link", "no-codex"])
def test_a_bad_package_isnt_unpacked(tmp_path, bad):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        if bad == "link":
            info = tarfile.TarInfo("bin/codex.exe")
            info.type, info.linkname = tarfile.SYMTYPE, "../../outside"
            tar.addfile(info)
        else:
            name = "bin/other.exe" if bad == "no-codex" else bad
            info = tarfile.TarInfo(name)
            info.size = 2
            tar.addfile(info, io.BytesIO(b"MZ"))
    archive = tmp_path / "codex.tar.gz"
    archive.write_bytes(data.getvalue())
    with pytest.raises(download.DownloadError, match="couldn't be unpacked"):
        codex_setup.unpack(archive, tmp_path / "out" / "0.174.0")
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path / "out" / "0.174.0").exists()


def test_asking_codex_about_the_account(tmp_path):
    fake = FakeCodex(account=SIGNED_IN, models=MODELS)
    found = codex_setup.account(tmp_path / "codex.exe", popen=fake.popen, seconds=WAIT)
    assert found["signed_in"] and found["plan"] == "plus" and not found["error"]
    assert [m["id"] for m in found["models"]] == ["gpt-6.2-codex", "gpt-6.2"]  # default first
    assert found["models"][1] == {
        "id": "gpt-6.2",
        "name": "GPT-6.2",
        "line": "Smart",
        "efforts": ["low", "high"],
        "default": False,
    }
    assert fake.proc.returncode is not None  # closed after asking
    fake = FakeCodex(account=None, models=MODELS)
    found = codex_setup.account(tmp_path / "codex.exe", popen=fake.popen, seconds=WAIT)
    assert not found["signed_in"] and found["models"] == [] and fake.asked("model/list") == []


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _setup(tmp_path, fake, **kwargs):
    package = _package()

    def latest():
        files = ((codex_setup.package_name(), len(package), ""),)
        return "0.174.0", codex_setup.Asset(
            folder="agents/codex/download",
            repo="openai/codex",
            revision="rust-v0.174.0",
            files=files,
            base="x",
        )

    def fetch(asset, where, progress):
        where.mkdir(parents=True, exist_ok=True)
        progress(len(package) // 2, len(package))
        (where / asset.files[0][0]).write_bytes(package)
        progress(len(package), len(package))

    opened = []
    kwargs.setdefault("run_later", lambda fn: fn())
    setup = codex_setup.CodexSetup(
        tmp_path,
        find_on_path=lambda: None,
        ask=lambda exe: codex_setup.account(exe, popen=fake.popen, seconds=WAIT),
        latest_release=latest,
        fetch=fetch,
        open_page=opened.append,
        popen=fake.popen,
        clock=Clock(),
        **kwargs,
    )
    return setup, opened


def test_setting_codex_up_downloads_and_signs_in(tmp_path):
    fake = FakeCodex(account=None, models=MODELS)
    setup, opened = _setup(tmp_path, fake)
    assert setup.status()["state"] == "missing" and setup.exe() is None
    status = setup.setup()
    assert status["state"] == "ready" and status["plan"] == "plus"
    assert status["version"] == "0.174.0" and not status["error"]
    assert setup.exe() == tmp_path / "agents" / "codex" / "0.174.0" / "bin" / "codex.exe"
    assert not (tmp_path / "agents" / "codex" / "download").exists()
    assert opened == ["https://auth.example/login"]
    assert [m["id"] for m in setup.models()] == ["gpt-6.2-codex", "gpt-6.2"]
    status = setup.sign_out()
    assert status["state"] == "signed_out" and fake.asked("account/logout") == [{}]
    assert setup.models() == []


def test_a_codex_signed_in_already_isnt_signed_in_again(tmp_path):
    fake = FakeCodex(account=SIGNED_IN, models=MODELS)
    setup, opened = _setup(tmp_path, fake)
    assert setup.setup()["state"] == "ready" and opened == []
    assert fake.asked("account/login/start") == []


def test_a_sign_in_that_didnt_finish(tmp_path):
    fake = FakeCodex(account=None, login=False)
    setup, _ = _setup(tmp_path, fake)
    status = setup.setup()
    assert status["state"] == "failed" and status["error"] == "The sign-in was cancelled."
    fake.login = True
    assert setup.sign_in()["state"] == "ready"


def test_cancelling_a_sign_in(tmp_path):
    fake = FakeCodex(account=None, login=None)  # the browser page is never finished
    setup, opened = _setup(
        tmp_path, fake, run_later=lambda fn: threading.Thread(target=fn, daemon=True).start()
    )
    setup.setup()
    wait_for(lambda: opened)
    assert setup.status()["state"] == "signing_in"
    setup.cancel()
    wait_for(lambda: setup.status()["state"] == "signed_out")
    assert not setup.status()["error"]


def test_a_download_that_fails(tmp_path):
    fake = FakeCodex()
    setup, _ = _setup(tmp_path, fake)

    def no_room(asset, where, progress):
        raise download.DownloadError("It needs 1.2 GB of free disk space.")

    setup._fetch = no_room
    status = setup.setup()
    assert status["state"] == "failed" and status["error"] == "It needs 1.2 GB of free disk space."
    assert setup.exe() is None


def test_the_account_is_asked_now_and_then(tmp_path):
    fake = FakeCodex(account=SIGNED_IN, models=MODELS)
    exe = tmp_path / "agents" / "codex" / "0.174.0" / "bin" / "codex.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    asked = []
    setup, _ = _setup(tmp_path, fake)
    setup._ask = lambda found: (
        asked.append(found) or {"signed_in": True, "plan": "pro", "models": []}
    )
    assert setup.status()["state"] == "ready" and asked == [exe]
    setup.status()
    assert len(asked) == 1  # not again so soon
    setup._clock.now += codex_setup.CHECK_SECONDS + 1
    setup.status()
    assert len(asked) == 2
    setup.refresh()
    assert len(asked) == 3


def test_a_check_that_gets_no_answer_doesnt_sign_you_out(tmp_path):
    """Codex busy or updating for a moment: the chat said "sign in" and lost its models for ten
    minutes."""
    exe = tmp_path / "agents" / "codex" / "0.174.0" / "bin" / "codex.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    setup, _ = _setup(tmp_path, FakeCodex())
    known = {"signed_in": True, "plan": "pro", "models": [{"id": "gpt-6.2"}], "error": ""}
    silent = {"signed_in": False, "plan": "", "models": [], "error": "it didn't answer"}
    answers = [known, silent, {**known, "plan": "plus"}, {**silent, "error": ""}]
    asked = []
    setup._ask = lambda found: asked.append(found) or answers[len(asked) - 1]
    assert setup.status()["state"] == "ready"
    setup.refresh()
    status = setup.status()
    assert status["state"] == "ready" and status["plan"] == "pro" and len(asked) == 2
    assert setup.models() == [{"id": "gpt-6.2"}]
    setup._clock.now += codex_setup.RETRY_SECONDS + 1  # asked again in a minute, not in ten
    setup.status()
    assert setup.status()["plan"] == "plus" and len(asked) == 3
    setup.refresh()  # it answered that nobody is signed in
    assert setup.status()["state"] == "signed_out" and setup.models() == []


def test_an_unexpected_error_ends_the_turn(folder, monkeypatch):
    run = Run(folder, FakeCodex())

    def broken(text, images=None):
        raise TypeError("no such setting")

    monkeypatch.setattr(run.chat, "_turn_params", broken)
    assert not run.turn()["ok"] and not run.chat.busy
