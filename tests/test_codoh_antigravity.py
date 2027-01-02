"""Gemini through Antigravity (story 171): ACP's messages as Codoh's events, approvals
answered, sessions loaded again, Antigravity installed and signed in, and Abdoh's two Gemini
brains (the plan through `agy acp`, a key through Google's API). A fake `agy acp` stands in for
Antigravity and a fake connection for Google: nothing here runs agy or goes online."""

import json
import queue
import threading
import time
from pathlib import Path

import pytest

from abdoh_core.ai.agents import acp, agy_setup
from abdoh_core.ai.agents.antigravity import (
    DIED,
    FRESH,
    NO_MODEL,
    NOT_SIGNED_IN,
    REFUSED,
    AntigravityChat,
    effort_value,
)
from abdoh_core.ai.agents.appserver import AppServerError

WAIT = 5.0


def wait_for(check, seconds=WAIT):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = check()
        if found:
            return found
        time.sleep(0.005)
    raise AssertionError("it didn't happen")


# ----- a fake `agy acp` -----


class _Output:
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

    terminate = kill

    def wait(self, timeout=None):
        return self.returncode


SESSION = {
    "modes": {
        "currentModeId": "default",
        "availableModes": [{"id": "default", "name": "Default"},
                           {"id": "accept-edits", "name": "Accept edits"},
                           {"id": "plan", "name": "Plan"}, {"id": "auto", "name": "Auto"}],
    },
    "models": {
        "currentModelId": "gemini-4-neon-high",
        "availableModels": [
            {"modelId": "gemini-4-neon-high", "name": "Gemini 4 Neon (high)",
             "description": "The smartest"},
            {"modelId": "gemini-3.8-flash-high", "name": "Gemini 3.8 Flash (high)"},
        ],
    },
    "configOptions": [
        {"id": "thought_level", "category": "thought_level", "type": "select",
         "currentValue": "medium",
         "options": [{"value": "low", "name": "Low"}, {"value": "medium", "name": "Medium"},
                     {"value": "high", "name": "High"}]},
    ],
}  # fmt: skip
ALLOW_OR_NOT = [
    {"optionId": "yes", "name": "Allow", "kind": "allow_once"},
    {"optionId": "always", "name": "Always allow", "kind": "allow_always"},
    {"optionId": "no", "name": "Reject", "kind": "reject_once"},
]


class FakeAgy:
    """`agy acp` in the test's process: answers what Abdoh asks and plays
    `on_prompt(server, params)` for each prompt; the prompt ends with `server.stop`."""

    def __init__(self, on_prompt=None, signed_in=True, load=True, images=True, auth=True):
        self.on_prompt = on_prompt or (lambda server, params: None)
        self.signed_in, self.load, self.images, self.auth = signed_in, load, images, auth
        self.got = []
        self.answers = {}
        self._answered = threading.Condition()
        self.procs = []
        self.sessions = 0
        self.usage = None  # a reply's tokens, for those that say them
        self.session = ""
        self.stop = "end_turn"
        self.error = None  # the prompt fails with this error ({code, message})
        self.cancelled = threading.Event()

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

    def update(self, update, session=None):
        params = {"sessionId": session or self.session, "update": update}
        self.proc.stdout.queue.put({"jsonrpc": "2.0", "method": "session/update",
                                    "params": params})  # fmt: skip

    def say(self, text):
        self.update({"sessionUpdate": "agent_message_chunk",
                     "content": {"type": "text", "text": text}})  # fmt: skip

    def ask(self, number, call, options=ALLOW_OR_NOT):
        """session/request_permission: waits for Abdoh's answer (its outcome)."""
        params = {"sessionId": self.session, "toolCall": call, "options": options}
        with self._answered:
            self.answers.pop(number, None)
        self.proc.stdout.queue.put(
            {
                "jsonrpc": "2.0",
                "id": number,
                "method": "session/request_permission",
                "params": params,
            }
        )
        with self._answered:
            self._answered.wait_for(lambda: number in self.answers, WAIT)
        return (self.answers.get(number) or {}).get("outcome")

    def die(self):
        self.proc.returncode = 1
        self.proc.stdout.close()

    def handle(self, message, proc):
        assert message.get("jsonrpc") == "2.0"
        self.got.append(message)
        method, number = message.get("method"), message.get("id")
        params = message.get("params") or {}

        def reply(result=None, error=None):
            answer = {"jsonrpc": "2.0", "id": number}
            answer.update({"error": error} if error else {"result": result})
            proc.stdout.queue.put(answer)

        if method is None:
            with self._answered:
                self.answers[number] = message.get("result")
                self._answered.notify_all()
        elif method == "initialize":
            methods = [{"id": "oauth-personal", "name": "Log in with Google"}] if self.auth else []
            reply({"protocolVersion": 1, "authMethods": methods,
                   "agentCapabilities": {"loadSession": self.load,
                                         "promptCapabilities": {"image": self.images}},
                   "agentInfo": {"name": "Antigravity ACP Server"}})  # fmt: skip
        elif method == "authenticate":
            self.signed_in = True
            reply({})
        elif method in ("session/new", "session/load"):
            if not self.signed_in:
                reply(error={"code": -32000, "message": "Authentication required"})
            elif method == "session/load" and params["sessionId"] != "s-old":
                reply(error={"code": -32602, "message": "Session not found"})
            else:
                if method == "session/new":
                    self.sessions += 1
                    self.session = f"s-{self.sessions}"
                else:
                    self.session = params["sessionId"]
                    self.say("(an old message, not shown again)")
                reply({"sessionId": self.session, **SESSION})
        elif method == "session/prompt":
            self.cancelled.clear()

            def run():
                self.on_prompt(self, params)
                if self.error:
                    reply(error=self.error)
                else:
                    stop = "cancelled" if self.cancelled.is_set() else self.stop
                    reply({"stopReason": stop, **({"usage": self.usage} if self.usage else {})})

            threading.Thread(target=run, daemon=True).start()
        elif method == "session/cancel":
            self.cancelled.set()
        elif method == "session/set_model":
            if params["modelId"] == "nope":
                reply(error={"code": -32602, "message": "Unknown model"})
            else:
                reply({})
        elif method in ("session/set_mode", "session/set_config_option"):
            reply({})
        elif number is not None:
            reply(error={"code": -32601, "message": f"Method not found: {method}"})


class Run:
    """An AntigravityChat on the fake, and the events it gave."""

    def __init__(self, folder, fake, **settings):
        self.fake = fake
        self.events = []
        self.exe = folder / "agy.exe"
        self.chat = AntigravityChat(self.exe, folder, self.events.append, popen=fake.popen,
                                    **settings)  # fmt: skip

    def of(self, kind):
        return [e for e in self.events if e["type"] == kind]

    def turn(self, text="Fix it"):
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


def test_acp_helpers(folder):
    call = {"kind": "execute", "title": "Run tests", "rawInput": {"command": "pytest -q"}}
    assert acp.tool_of(call, folder) == ("Bash", {"command": "pytest -q", "description": ""})
    read = {"kind": "read", "locations": [{"path": str(folder / "a.py")}]}
    assert acp.tool_of(read, folder) == ("Read", {"file_path": str(folder / "a.py")})
    search = {"kind": "search", "title": "def add", "rawInput": {}}
    assert acp.tool_of(search, folder) == ("Grep", {"pattern": "def add", "path": None})
    # Gemini's search_web comes as a "search" too: only a file search says where (2026-12-28)
    web = {"kind": "search", "title": "x", "rawInput": {"query": "US Cuba news today"}}
    assert acp.tool_of(web, folder) == ("WebSearch", {"query": "US Cuba news today"})
    for where in ({"SearchPath": "C:/x"}, {"path": "C:/x"}, {"Includes": ["*.py"]}):
        files = {"kind": "search", "rawInput": {"query": "def add", **where}}
        assert acp.tool_of(files, folder)[0] == "Grep"
    assert acp.tool_of({"kind": "search", "rawInput": {"Query": "a", "SearchPath": "C:/x"}},
                       folder) == ("Grep", {"pattern": "a", "path": "C:/x"})  # fmt: skip
    assert acp.tool_of({"kind": "fetch", "rawInput": {"url": "https://x.dev"}}, folder) == (
        "WebFetch", {"url": "https://x.dev"})  # fmt: skip
    assert acp.tool_of({"kind": "fetch", "title": "gemini news"}, folder)[0] == "WebSearch"
    path = str(folder / "calc.py")
    edit = {"kind": "edit", "content": [{"type": "diff", "path": path, "oldText": "a - b\n",
                                         "newText": "a + b\n"}]}  # fmt: skip
    name, data = acp.tool_of(edit, folder)
    assert name == "Edit" and data["file_path"] == path and "+a + b" in data["diff"]
    new = {"kind": "edit", "content": [{"type": "diff", "path": path, "newText": "x = 1\n"}]}
    assert acp.tool_of(new, folder)[0] == "Write"
    done = {"content": [{"type": "content", "content": {"type": "text", "text": "2 passed"}}]}
    assert acp.output_of(done) == "2 passed"
    assert acp.output_of({"rawOutput": {"stdout": "ok"}}) == "ok"
    assert acp.pick_option(ALLOW_OR_NOT, True) == "yes"
    assert acp.pick_option(ALLOW_OR_NOT, True, always=True) == "always"
    assert acp.pick_option(ALLOW_OR_NOT, False) == "no"
    assert acp.pick_option([{"optionId": "x", "kind": "allow_always"}], True) is None
    assert acp.models_of(SESSION)[0] == {
        "id": "gemini-4-neon-high",
        "name": "Gemini 4 Neon (high)",
        "line": "The smartest",
    }
    assert acp.current_model(SESSION) == "gemini-4-neon-high"
    assert acp.modes_of(SESSION) == ["default", "accept-edits", "plan", "auto"]
    option = acp.config_option(SESSION, "thought_level")
    assert effort_value(option, "high") == "high" and effort_value(option, "max") == "high"
    assert effort_value(option, "xhigh") == "" and effort_value(None, "low") == ""
    assert acp.needs_sign_in(AppServerError("x", code=-32000))
    assert acp.used_up("RESOURCE_EXHAUSTED: quota") and not acp.used_up("file not found")


# What Antigravity 1.6.2 really sent when the plan was used up (2026-12-22): no error, a
# message like any other, and "end_turn".
USED_UP = (
    "\n⚠ Individual quota reached. Please upgrade your subscription to increase your limits. "
    "Resets in 2h11m57s.\n"
)


def test_a_used_up_plan_is_told_from_an_answer():
    now = lambda: 1000.0  # noqa: E731
    assert acp.said_used_up(USED_UP, now) == 1000 + 2 * 3600 + 11 * 60 + 57
    assert acp.said_used_up("⚠ Model quota reached.", now) == 0.0
    assert acp.said_used_up("⚠️ 5-hour usage limit reached. Resets in 45m.", now) == 1000 + 45 * 60
    for answer in (
        "Your code shows «⚠ Individual quota reached» when the plan is used up.",
        "⚠ This deletes the folder. Go on?",
        "The rate limit was reached, so I added a retry.",
        USED_UP + "x" * 500,
        "",
    ):
        assert acp.said_used_up(answer, now) is None
    assert acp.resets_at("Resets in 1d 3h", now) == 1000 + 27 * 3600
    assert acp.resets_at("no time in it", now) == 0.0


# ----- a chat with Antigravity -----


def test_a_used_up_plan_ends_the_turn_as_a_limit(folder):
    fake = FakeAgy(lambda server, params: server.say(USED_UP))
    run = Run(folder, fake)
    done = run.turn()
    assert done["limit"] and not done["ok"] and not done["stopped"]
    assert done["error"].startswith("Gemini's limit is used up until")
    assert 2 * 3600 < done["resets_at"] - time.time() < 2 * 3600 + 12 * 60
    assert run.of("text") == []  # it isn't shown as the reply


def test_a_notice_in_the_middle_of_a_reply_is_its_text(folder):
    def prompt(server, params):
        server.say(USED_UP)
        server.say("That's what it says when the plan is used up.")

    run = Run(folder, FakeAgy(prompt))
    done = run.turn()
    assert done["ok"] and not done["limit"]
    assert [e["delta"] for e in run.of("text")] == [
        USED_UP, "That's what it says when the plan is used up."]  # fmt: skip


def test_a_reply_becomes_codohs_events(folder, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-for-the-plan")
    path = str(folder / "calc.py")

    def prompt(server, params):
        assert params["prompt"] == [{"type": "text", "text": "Fix it"}]
        server.update({"sessionUpdate": "agent_thought_chunk",
                       "content": {"type": "text", "text": "hmm"}})  # fmt: skip
        server.say("Let me ")
        server.say("look.")
        server.update({"sessionUpdate": "plan", "entries": [
            {"content": "Read calc.py", "status": "completed", "priority": "high"},
            {"content": "Fix add", "status": "in_progress", "priority": "high"}]})  # fmt: skip
        server.update({"sessionUpdate": "tool_call", "toolCallId": "t1", "kind": "read",
                       "title": "Read calc.py", "status": "pending",
                       "locations": [{"path": path}]})  # fmt: skip
        server.update(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "t1",
                "status": "completed",
                "content": [{"type": "content", "content": {"type": "text", "text": "a - b"}}],
            }
        )
        server.update({"sessionUpdate": "tool_call", "toolCallId": "t2", "kind": "edit",
                       "title": "Edit calc.py", "status": "in_progress"})  # fmt: skip
        server.update({"sessionUpdate": "tool_call_update", "toolCallId": "t2",
                       "status": "completed", "content": [{"type": "diff", "path": path,
                       "oldText": "a - b\n", "newText": "a + b\n"}]})  # fmt: skip
        server.say("Fixed.")

    fake = FakeAgy(prompt)
    run = Run(folder, fake)
    done = run.turn()
    assert done["ok"] and not done["stopped"] and done["error"] is None
    assert fake.proc.command == [str(run.exe), "acp"]
    assert "GEMINI_API_KEY" not in fake.proc.kwargs["env"]  # the plan pays, not a key
    assert fake.proc.kwargs["cwd"] == folder
    assert run.of("session") == [{"type": "session", "id": "s-1"}]
    assert "".join(e["delta"] for e in run.of("text")) == "Let me look.Fixed."
    assert {"type": "status", "text": "Thinking"} in run.events
    tools = run.of("tool")
    assert [t["name"] for t in tools] == ["TodoWrite", "Read", "Edit"]
    assert tools[0]["input"]["todos"][1] == {"content": "Fix add", "status": "in_progress"}
    assert tools[1]["input"] == {"file_path": path}
    results = {r["id"]: r for r in run.of("tool_result")}
    assert results["t1"]["ok"] and results["t1"]["output"] == "a - b"
    assert "+a + b" in results["t2"]["result"]["diff"]
    hello = fake.asked("initialize")[0]
    assert hello["protocolVersion"] == 1 and hello["clientCapabilities"]["terminal"] is False


def test_the_chats_model_mode_and_effort(folder):
    fake = FakeAgy()
    run = Run(folder, fake, model="gemini-3.8-flash-high", mode="auto_edit", effort="high")
    assert run.turn()["ok"]
    assert fake.asked("session/set_model") == [
        {"sessionId": "s-1", "modelId": "gemini-3.8-flash-high"}]  # fmt: skip
    assert fake.asked("session/set_mode") == [{"sessionId": "s-1", "modeId": "accept-edits"}]
    assert fake.asked("session/set_config_option") == [
        {"sessionId": "s-1", "configId": "thought_level", "value": "high"}]  # fmt: skip
    run.chat.set_mode("full")
    run.chat.set_model("nope")
    assert run.turn()["ok"]
    assert fake.asked("session/set_mode")[-1]["modeId"] == "auto"
    assert {"type": "note", "text": NO_MODEL.format(model="nope")} in run.events
    assert len(fake.asked("session/new")) == 1  # the same session all along


def test_the_current_model_isnt_set_again(folder):
    fake = FakeAgy()
    assert Run(folder, fake, model="gemini-4-neon-high").turn()["ok"]
    assert fake.asked("session/set_model") == []


def test_an_approval_and_its_answers(folder):
    outcomes = []
    path = str(folder / "calc.py")

    def prompt(server, params):
        call = {"toolCallId": "t1", "kind": "execute", "title": "Run the tests",
                "rawInput": {"command": "pytest -q"}}  # fmt: skip
        server.update({"sessionUpdate": "tool_call", **call, "status": "pending"})
        outcomes.append(server.ask(7, call))
        edit = {
            "toolCallId": "t2",
            "kind": "edit",
            "title": "Edit calc.py",
            "content": [{"type": "diff", "path": path, "oldText": "a", "newText": "b"}],
        }
        outcomes.append(server.ask(8, edit))

    fake = FakeAgy(prompt)
    run = Run(folder, fake)
    run.chat.send("Fix it")
    first = run.approval()
    assert first["tool"] == "Bash" and first["input"]["command"] == "pytest -q"
    assert first["input"]["description"] == "Run the tests" and first["tool_use_id"] == "t1"
    assert first["suggestions"] == [{"label": "Allow this for the rest of the chat"}]
    run.chat.answer(first["id"], True, rules=[{"label": "x"}])
    second = run.approval(1)
    assert second["tool"] == "Edit" and "+b" in second["input"]["diff"]
    run.chat.answer(second["id"], False)
    wait_for(lambda: run.of("done"))
    assert outcomes == [{"outcome": "selected", "optionId": "always"},
                        {"outcome": "selected", "optionId": "no"}]  # fmt: skip
    run.chat.answer("gone", True)  # an old card: nothing happens


def test_stopping_cancels_what_it_waits_for(folder):
    outcomes = []

    def prompt(server, params):
        outcomes.append(server.ask(3, {"toolCallId": "t1", "kind": "execute", "title": "rm"}))
        server.cancelled.wait(WAIT)

    fake = FakeAgy(prompt)
    run = Run(folder, fake)
    run.chat.send("Clean up")
    run.approval()
    run.chat.interrupt()
    done = wait_for(lambda: run.of("done"))[0]
    assert done["stopped"] and done["ok"]
    assert outcomes == [{"outcome": "cancelled"}]
    assert fake.asked("session/cancel") == [{"sessionId": "s-1"}]


def test_an_old_session_is_loaded_and_its_history_isnt_shown_again(folder):
    fake = FakeAgy(lambda server, params: server.say("Back."))
    run = Run(folder, fake, session_id="s-old")
    assert run.turn()["ok"]
    assert fake.asked("session/load")[0]["sessionId"] == "s-old"
    assert [e["delta"] for e in run.of("text")] == ["Back."]
    assert run.of("session") == [] and not run.of("note")


def test_a_lost_session_starts_a_new_one(folder):
    fake = FakeAgy()
    run = Run(folder, fake, session_id="s-gone")
    assert run.turn()["ok"]
    assert {"type": "note", "text": FRESH} in run.events
    assert run.of("session") == [{"type": "session", "id": "s-1"}]
    fake = FakeAgy(load=False)
    run = Run(folder, fake, session_id="s-old")
    assert run.turn()["ok"] and {"type": "note", "text": FRESH} in run.events


def test_signed_out_a_used_up_plan_a_refusal_and_a_crash(folder):
    run = Run(folder, FakeAgy(signed_in=False))
    done = run.turn()
    assert not done["ok"] and done["error"] == NOT_SIGNED_IN

    fake = FakeAgy()
    fake.error = {"code": -32603, "message": "RESOURCE_EXHAUSTED: quota exceeded"}
    done = Run(folder, fake).turn()
    assert not done["ok"] and done["limit"] and "limit is used up" in done["error"]

    fake = FakeAgy()
    fake.stop = "refusal"
    done = Run(folder, fake).turn()
    assert not done["ok"] and done["error"] == REFUSED

    fake = FakeAgy(lambda server, params: server.die())
    done = Run(folder, fake).turn()
    assert not done["ok"] and done["error"] == DIED and not done["stopped"]


def test_it_starts_again_after_it_stopped(folder):
    fake = FakeAgy()
    run = Run(folder, fake)
    assert run.turn()["ok"]
    fake.die()
    wait_for(lambda: not run.chat.alive())
    assert run.turn()["ok"] and len(fake.procs) == 2


def test_an_earlier_process_that_ends_late_doesnt_end_the_new_reply(folder):
    """It died between two messages, and the next message was told "stopped unexpectedly"."""
    ended = threading.Event()

    def on_prompt(server, params):
        if len(server.procs) == 2:  # only now the first one's end is noticed
            server.procs[0].stdout.close()
            assert ended.wait(WAIT)

    fake = FakeAgy(on_prompt)
    run = Run(folder, fake)
    assert run.turn()["ok"]
    first = run.chat._agent.server
    first._on_exit = lambda detail, real=first._on_exit: (real(detail), ended.set())
    fake.proc.returncode = 1
    assert run.turn()["ok"] and len(fake.procs) == 2 and ended.is_set()


def test_it_cant_start(folder):
    def broken(command, **kwargs):
        raise OSError("not there")

    chat = AntigravityChat(folder / "agy.exe", folder, lambda e: None, popen=broken)
    with pytest.raises(RuntimeError):
        chat.send("hi")


# ----- getting Antigravity: found, checked, installed, signed in -----


def now(fn):
    fn()


class Setup:
    """An AgySetup on the fake, with an agy.exe that's there or not."""

    def __init__(self, tmp_path, fake, there=True, install_ok=True):
        self.exe = tmp_path / "agy" / "bin" / "agy.exe"
        if there:
            self.make()
        self.fake = fake
        self.installs = 0
        self.install_ok = install_ok
        self.setup = agy_setup.AgySetup(
            tmp_path / "app", find=lambda: self.exe if self.exe.is_file() else None,
            ask=lambda exe, folder: agy_setup.account(exe, folder, popen=fake.popen, seconds=5),
            install=self.install, popen=fake.popen, run_later=now, get_version=lambda e: "1.5.2",
        )  # fmt: skip

    def make(self):
        self.exe.parent.mkdir(parents=True, exist_ok=True)
        self.exe.write_text("agy")

    def install(self):
        self.installs += 1
        if self.install_ok:
            self.make()


def test_the_account_and_its_models(tmp_path):
    fake = FakeAgy()
    found = agy_setup.account(tmp_path / "agy.exe", tmp_path / "check", popen=fake.popen)
    assert found["signed_in"] and found["model"] == "gemini-4-neon-high"
    assert [m["id"] for m in found["models"]] == ["gemini-4-neon-high", "gemini-3.8-flash-high"]
    assert fake.proc.kwargs["cwd"] == tmp_path / "check" and fake.proc.returncode == -9
    found = agy_setup.account(tmp_path / "agy.exe", tmp_path / "check",
                              popen=FakeAgy(signed_in=False).popen)  # fmt: skip
    assert found == {"signed_in": False, "models": [], "model": "", "error": ""}


def test_ready_when_installed_and_signed_in(tmp_path):
    setup = Setup(tmp_path, FakeAgy()).setup
    status = setup.status()
    assert status["state"] == "ready" and status["version"] == "1.5.2"
    assert setup.ready() and setup.models()[0]["id"] == "gemini-4-neon-high"


def test_a_check_that_gets_no_answer_doesnt_sign_you_out(tmp_path):
    clock = [1000.0]
    exe = tmp_path / "agy.exe"
    exe.write_text("agy")
    known = {"signed_in": True, "models": [{"id": "neon"}], "plan": "Google AI Pro", "error": ""}
    silent = {"signed_in": False, "models": [], "model": "", "error": "it didn't answer"}
    answers = [known, silent, {**known, "plan": "Ultra"}, {**silent, "error": ""}]
    asked = []
    setup = agy_setup.AgySetup(tmp_path / "app", find=lambda: exe, run_later=now,
                               ask=lambda e, folder: asked.append(e) or answers[len(asked) - 1],
                               clock=lambda: clock[0], get_version=lambda e: "1.5.2")  # fmt: skip
    assert setup.status()["state"] == "ready"
    setup.refresh()
    assert setup.status()["state"] == "ready" and setup.plan() == "Google AI Pro"
    assert setup.models() == [{"id": "neon"}] and len(asked) == 2
    clock[0] += agy_setup.RETRY_SECONDS + 1  # asked again in a minute, not in ten
    setup.status()
    assert setup.plan() == "Ultra" and len(asked) == 3
    setup.refresh()  # it answered that nobody is signed in
    assert setup.status()["state"] == "signed_out" and setup.models() == []


def test_missing_then_installed_then_signed_in(tmp_path):
    fake = FakeAgy(signed_in=False)
    world = Setup(tmp_path, fake, there=False)
    assert world.setup.status()["state"] == "missing"
    status = world.setup.setup()
    assert world.installs == 1 and status["state"] == "ready"
    assert fake.asked("authenticate") == [{"methodId": "oauth-personal"}]


def test_an_install_that_fails(tmp_path):
    world = Setup(tmp_path, FakeAgy(), there=False, install_ok=False)
    status = world.setup.setup()
    assert status["state"] == "failed" and status["error"] == agy_setup.INSTALL_FAILED


def test_signing_in_in_a_window_when_acp_cant(tmp_path, monkeypatch):
    monkeypatch.setattr(agy_setup, "POLL_SECONDS", 0.01)
    fake = FakeAgy(signed_in=False, auth=False)
    world = Setup(tmp_path, fake)
    assert world.setup.status()["state"] == "signed_out"
    consoles = []
    popen = fake.popen

    def window(command, **kwargs):
        if command == [str(world.exe)]:  # agy's own first run: the user signs in there
            consoles.append(kwargs["creationflags"])
            fake.signed_in = True
            return _Proc(fake)
        return popen(command, **kwargs)

    world.setup._popen = window
    assert world.setup.sign_in()["state"] == "ready"
    assert consoles == [agy_setup.CREATE_NEW_CONSOLE]


def test_a_sign_in_that_doesnt_finish(tmp_path):
    fake = FakeAgy(signed_in=False)
    fake.auth = True
    world = Setup(tmp_path, fake)

    def authenticate_but_dont(*args, **kwargs):
        raise AppServerError("The sign-in was cancelled in the browser", code=-32603)

    world.setup._sign_in_by_acp = authenticate_but_dont
    status = world.setup.sign_in()
    assert status["state"] == "failed" and status["error"] == agy_setup.NO_SIGN_IN


def test_signing_out_opens_antigravity(tmp_path):
    fake = FakeAgy()
    world = Setup(tmp_path, fake)
    opened = []
    world.setup._popen = lambda command, **kwargs: opened.append(command) or _Proc(fake)
    assert world.setup.sign_out()["note"] == agy_setup.SIGN_OUT
    assert opened == [[str(world.exe)]]


def test_the_environment_has_no_gemini_keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("GOOGLE_API_KEY", "y")
    env = agy_setup.plan_env()
    assert "GEMINI_API_KEY" not in env and "GOOGLE_API_KEY" not in env


def test_where_agy_is(tmp_path):
    exe = tmp_path / "agy.exe"
    assert agy_setup.find_agy(lambda name: None, exe) is None
    assert agy_setup.find_agy(lambda name: "C:/tools/agy.exe", exe) == Path("C:/tools/agy.exe")
    exe.write_text("agy")
    assert agy_setup.find_agy(lambda name: None, exe) == exe


def test_an_effort_that_is_its_own_model_switches_the_model(folder, monkeypatch):
    """Antigravity lists "Gemini Neon (Low)" and "(High)" as models: the chat's effort picks
    the one to run (story 292)."""
    variants = {"currentModelId": "neon-high", "availableModels": [
        {"modelId": "neon-low", "name": "Gemini Neon (Low)"},
        {"modelId": "neon-high", "name": "Gemini Neon (High)"},
        {"modelId": "neon-xhigh", "name": "Gemini Neon (XHigh)"},
    ]}  # fmt: skip
    monkeypatch.setitem(SESSION, "models", variants)
    fake = FakeAgy()
    run = Run(folder, fake, model="neon-high", effort="low")
    assert run.turn()["ok"]
    assert fake.asked("session/set_model") == [{"sessionId": "s-1", "modelId": "neon-low"}]
    run.chat.set_effort("max")  # Neon has no Max: the nearest, Extra high
    assert run.turn()["ok"]
    assert fake.asked("session/set_model")[-1]["modelId"] == "neon-xhigh"
    run.chat.set_effort("")  # Auto: the chat's own model
    assert run.turn()["ok"]
    assert fake.asked("session/set_model")[-1]["modelId"] == "neon-high"


def test_each_reply_says_its_tokens_and_what_it_cost(folder):
    """For Codoh's Spending page. The cost an agent sends is the session's so far (OpenCode)."""
    spent = iter((0.25, 0.75))

    def costs(fake, params):
        fake.update({"sessionUpdate": "usage_update", "used": 5, "size": 10,
                     "cost": {"amount": next(spent), "currency": "USD"}})  # fmt: skip
        fake.say("Done.")

    fake = FakeAgy(on_prompt=costs)
    fake.usage = {"inputTokens": 10, "outputTokens": 2, "totalTokens": 12}
    run = Run(folder, fake)
    run.turn()
    run.turn()
    said = run.of("tokens")
    assert [e["usd"] for e in said] == [0.25, 0.5]
    assert said[0]["usage"]["inputTokens"] == 10 and said[0]["model"] == "gemini-4-neon-high"
    kinds = [e["type"] for e in run.events]
    assert kinds.index("tokens") < kinds.index("done")
    run.chat.close()


def test_an_unexpected_error_ends_the_turn(folder, monkeypatch):
    """Before: the chat worked on for ever, and only closing Codoh helped."""
    run = Run(folder, FakeAgy())

    def broken(agent):
        raise KeyError("modelId")

    monkeypatch.setattr(run.chat, "_apply", broken)
    done = run.turn()
    assert not done["ok"] and not run.chat.busy
    monkeypatch.undo()
    assert run.turn("again")["ok"]


def test_a_used_up_plan_isnt_a_sign_in():
    limit = AppServerError("Quota exceeded for this authenticated account")
    assert acp.used_up(limit) and not acp.needs_sign_in(limit)
