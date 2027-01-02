"""Codoh's Claude chats: a fake Claude Code process (codoh/agents/claude.py, codoh/cards.py)."""

import json
import queue
import time

from abdoh_core.ai.agents import cards
from abdoh_core.ai.agents.claude import MODELS, ClaudeChat, models_from


class FakeProcess:
    """Claude Code: what Codoh writes to it, and lines the test makes it print."""

    def __init__(self, args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.written = []
        self.lines = queue.Queue()
        self.code = None
        self.stdin = self
        self.stdout = self

    # stdin
    def write(self, text):
        self.written.append(json.loads(text))

    def flush(self):
        pass

    def close(self):
        pass

    # stdout
    def __iter__(self):
        while True:
            line = self.lines.get()
            if line is None:
                self.code = 1
                return
            yield line

    def say(self, event):
        self.lines.put(json.dumps(event) + "\n")

    def poll(self):
        return self.code

    def kill(self):
        self.lines.put(None)

    def wait(self, timeout=None):
        return self.code


class Started:
    def __init__(self):
        self.procs = []

    def __call__(self, args, **kwargs):
        proc = FakeProcess(args, **kwargs)
        self.procs.append(proc)
        return proc


def make(tmp_path, **kwargs):
    events = []
    popen = Started()
    chat = ClaudeChat(tmp_path / "claude.exe", tmp_path, events.append, popen=popen, **kwargs)
    return chat, events, popen


def wait_for(events, kind, count=1):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        found = [e for e in events if e["type"] == kind]
        if len(found) >= count:
            return found[count - 1]
        time.sleep(0.01)
    raise AssertionError(f"no {kind} event: {events}")


def test_it_starts_in_the_folder_as_plain_claude_code(tmp_path):
    chat, _, popen = make(tmp_path, model="sonnet", mode="auto_edit", effort="high")
    chat.send("explain this project")
    proc = popen.procs[0]
    assert proc.kwargs["cwd"] == tmp_path
    args = proc.args
    assert args[args.index("--permission-mode") + 1] == "acceptEdits"
    # Full access can be picked mid-chat (Claude Code refused it without this, 2026-11-26)
    assert "--allow-dangerously-skip-permissions" in args
    assert "--dangerously-skip-permissions" not in args
    assert args[args.index("--model") + 1] == "sonnet"
    assert args[args.index("--effort") + 1] == "high"
    assert "--permission-prompt-tool" in args and "--resume" not in args
    assert "--system-prompt-file" not in args and "--safe-mode" not in args  # Claude Code's own
    assert "ANTHROPIC_API_KEY" not in proc.kwargs["env"]
    first, second = proc.written
    assert first["request"]["subtype"] == "initialize"
    assert second == {
        "type": "user",
        "message": {"role": "user", "content": "explain this project"},
    }
    chat.close()


def test_a_closed_claude_code_doesnt_end_the_next_reply(tmp_path):
    """Another effort closes Claude Code, and a message right after starts a new one: the old
    one's reader, a moment late, ended the new reply with "stopped unexpectedly"."""
    chat, events, popen = make(tmp_path)
    chat.send("hi")
    old = popen.procs[0]
    old.kill = lambda: None  # its reader hears late that it's gone
    old.say({"type": "result", "subtype": "success", "session_id": "s-1"})
    wait_for(events, "done")
    chat.set_effort("high")
    chat.send("and now?")
    old.lines.put(None)
    time.sleep(0.1)
    assert len(popen.procs) == 2 and chat.busy
    assert len([e for e in events if e["type"] == "done"]) == 1
    popen.procs[1].say({"type": "result", "subtype": "success", "session_id": "s-1"})
    assert wait_for(events, "done", 2)["ok"]
    chat.close()


def test_a_saved_chat_comes_back(tmp_path):
    chat, _, popen = make(tmp_path, session_id="abc-123")
    chat.send("go on")
    args = popen.procs[0].args
    assert args[args.index("--resume") + 1] == "abc-123"
    chat.close()


def test_a_reply_as_events(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("fix the bug")
    proc = popen.procs[0]
    proc.say(
        {
            "type": "control_response",
            "response": {
                "subtype": "success",
                "request_id": "codoh-1",
                "response": {
                    "models": [
                        {"value": "opus", "displayName": "Opus 5.5", "description": "Complex"}
                    ],
                    "account": {"subscriptionType": "Claude Pro"},
                },
            },
        }
    )
    proc.say({"type": "system", "subtype": "init", "session_id": "s-1"})
    proc.say({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "m1"}}})
    for word in ("Let me ", "look."):
        delta = {"type": "text_delta", "text": word}
        proc.say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": delta}})
    proc.say(
        {
            "type": "assistant",
            "message": {
                "id": "m1",
                "content": [
                    {"type": "text", "text": "Let me look."},  # already streamed: not again
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Read",
                        "input": {"file_path": str(tmp_path / "app.py")},
                    },
                ],
            },
        }
    )
    proc.say(
        {
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "print(1)"}]
            },
            "tool_use_result": {"type": "text"},
        }
    )
    proc.say({"type": "result", "subtype": "success", "total_cost_usd": 0.01})
    done = wait_for(events, "done")
    assert done["ok"] and not done["error"] and not done["stopped"]
    kinds = [e["type"] for e in events]
    assert kinds == ["ready", "session", "text", "text", "tool", "tool_result", "done"]
    assert events[0]["models"][0] == {
        "id": "opus",
        "name": "Opus 5.5",
        "line": "Complex",
        "efforts": [],
    }
    assert events[0]["plan"] == "Claude Pro" and chat.session_id == "s-1"
    assert events[5] == {
        "type": "tool_result",
        "id": "t1",
        "ok": True,
        "output": "print(1)",
        "result": {"type": "text"},
    }
    assert not chat.busy
    chat.close()


def test_approvals_ask_codoh_and_wait(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("delete the build folder")
    proc = popen.procs[0]
    suggestion = {"type": "setMode", "mode": "acceptEdits", "destination": "session"}
    proc.say(
        {
            "type": "control_request",
            "request_id": "r-9",
            "request": {
                "subtype": "can_use_tool",
                "tool_name": "Bash",
                "input": {"command": "rm -rf build"},
                "description": "Remove the build folder",
                "permission_suggestions": [suggestion],
                "tool_use_id": "t2",
            },
        }
    )
    ask = wait_for(events, "approval")
    assert ask["id"] == "r-9" and ask["tool"] == "Bash" and ask["suggestions"] == [suggestion]
    chat.answer("r-9", True, data={"command": "rm -rf build"}, rules=ask["suggestions"])
    allowed = proc.written[-1]["response"]
    assert allowed["request_id"] == "r-9"
    assert allowed["response"]["behavior"] == "allow"
    assert allowed["response"]["updatedPermissions"] == [suggestion]
    chat.answer("r-10", False)
    denied = proc.written[-1]["response"]["response"]
    assert denied == {"behavior": "deny", "message": "The user said no."}
    chat.close()


def test_whatever_claude_code_asks_gets_an_answer(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("deploy it")
    proc = popen.procs[0]
    form = {"subtype": "elicitation", "mcp_server_name": "Cloud", "message": "Which region?",
            "requested_schema": {"properties": {"Region": {"enum": ["eu", "us"]}}}}  # fmt: skip
    proc.say({"type": "control_request", "request_id": "r-1", "request": form})
    ask = wait_for(events, "approval")
    assert ask["tool"] == "AskUserQuestion" and ask["description"] == "Cloud asks"
    chat.answer("r-1", True, data={**ask["input"], "answers": {"Region": "eu"}})
    assert proc.written[-1]["response"]["response"] == {
        "action": "accept", "content": {"Region": "eu"}}  # fmt: skip
    # one that's not needed any more
    proc.say({"type": "control_cancel_request", "request_id": "r-2"})
    assert wait_for(events, "withdrawn")["id"] == "r-2"
    # something new: refused at once, so that it doesn't wait forever
    proc.say({"type": "control_request", "request_id": "r-3", "request": {"subtype": "new_thing"}})
    assert "new_thing" in wait_for(events, "note")["text"]
    refused = proc.written[-1]["response"]
    assert refused["subtype"] == "error" and refused["request_id"] == "r-3"
    chat.close()


def test_stop_interrupts_and_the_chat_goes_on(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("refactor everything")
    proc = popen.procs[0]
    chat.interrupt()
    assert proc.written[-1]["request"] == {"subtype": "interrupt"}
    proc.say({"type": "result", "subtype": "error_during_execution", "is_error": True})
    done = wait_for(events, "done")
    assert done["stopped"] and done["ok"] and done["error"] is None
    chat.send("now just the tests")
    assert len(popen.procs) == 1  # the same process
    chat.close()


def test_model_and_mode_change_mid_chat(tmp_path):
    chat, _, popen = make(tmp_path)
    chat.send("hi")
    proc = popen.procs[0]
    chat.set_model("haiku")
    chat.set_mode("plan")
    assert proc.written[-2]["request"] == {"subtype": "set_model", "model": "haiku"}
    assert proc.written[-1]["request"] == {"subtype": "set_permission_mode", "mode": "plan"}
    proc.say({"type": "result", "subtype": "success"})
    time.sleep(0.05)
    chat.set_effort("max")  # taken at start: the next message starts it again
    chat.send("again")
    assert len(popen.procs) == 2 and "--effort" in popen.procs[1].args
    chat.close()


def test_the_limit(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("hi")
    proc = popen.procs[0]
    info = {"status": "rejected", "resetsAt": 1795665000}
    proc.say({"type": "rate_limit_event", "rate_limit_info": info})
    proc.say({"type": "result", "subtype": "error", "is_error": True, "result": "limit reached"})
    done = wait_for(events, "done")
    assert done["limit"] and done["resets_at"] == 1795665000
    assert done["error"].startswith("You've reached your Claude usage limit")
    chat.close()


def test_every_reply_tells_the_usage_panel(tmp_path):
    from abdoh_core.ai import usage

    usage.clear_all()
    chat, events, popen = make(tmp_path)
    chat.send("hi")
    windows = {
        "five_hour": {"utilization": 0.34, "resetsAt": 1797863400, "status": "allowed"},
        "seven_day": {"utilization": 0.5, "resetsAt": 1798369200, "status": "allowed"},
    }
    info = {"status": "allowed", "rateLimitType": "five_hour", "unifiedWindows": windows}
    popen.procs[0].say({"type": "rate_limit_event", "rate_limit_info": info})
    popen.procs[0].say({"type": "result", "subtype": "success", "result": "ok"})
    wait_for(events, "done")
    windows = usage.seen("claude")["windows"]
    assert [(w["label"], w["used"]) for w in windows] == [("5-hour", 0.34), ("Weekly", 0.5)]
    chat.close()
    usage.clear_all()


def test_claude_code_dying_mid_reply(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("hi")
    popen.procs[0].kill()
    done = wait_for(events, "done")
    assert not done["ok"] and done["error"] == "Claude Code stopped unexpectedly."


def test_models_from_initialize():
    init = {
        "models": [
            {"value": "fable", "displayName": "Fable 5.2", "supportedEffortLevels": ["low", "max"]},
            {},
        ]
    }
    assert models_from(init) == [
        {"id": "fable", "name": "Fable 5.2", "line": "", "efforts": ["low", "max"]}
    ]
    assert MODELS[0]["id"] == "default"


# ----- cards -----


def test_cards_for_claude_code_tools(tmp_path):
    read = cards.card("Read", {"file_path": str(tmp_path / "src" / "app.py")}, tmp_path)
    assert read["kind"] == "read" and read["title"] == "src/app.py" and read["status"] == "running"
    edit = cards.card(
        "Edit",
        {"file_path": str(tmp_path / "a.py"), "old_string": "x = 1", "new_string": "x = 2"},
        tmp_path,
    )
    assert "-x = 1" in edit["diff"] and "+x = 2" in edit["diff"]
    assert "@@ … @@" in edit["diff"]  # where in the file isn't known before it runs
    command = cards.card("PowerShell", {"command": "npm test", "description": "Run the tests"})
    assert (command["kind"], command["title"], command["detail"]) == (
        "command",
        "npm test",
        "Run the tests",
    )
    todo = cards.card("TodoWrite", {"todos": [{"content": "Write tests", "status": "pending"}]})
    assert todo["kind"] == "todo" and json.loads(todo["detail"])[0]["text"] == "Write tests"
    assert cards.card("Mystery", {"a": 1})["kind"] == "other"


def test_finished_cards_take_claude_codes_patch():
    edit = cards.card("Edit", {"file_path": "a.py", "old_string": "a", "new_string": "b"})
    patch = [{"oldStart": 3, "oldLines": 1, "newStart": 3, "newLines": 1, "lines": ["-a", "+b"]}]
    cards.finish(edit, True, "ok", {"structuredPatch": patch})
    assert "@@ -3,1 +3,1 @@" in edit["diff"] and edit["status"] == "done"
    run = cards.card("Bash", {"command": "ls"})
    cards.finish(run, False, "", {"stdout": "a\nb", "stderr": "oops"})
    assert run["status"] == "failed" and run["output"] == "a\nb\noops"
    long = cards.card("Bash", {"command": "x"})
    cards.finish(long, True, "y" * (cards.OUTPUT_CHARS + 50))
    assert long["output"].startswith("…") and len(long["output"]) < cards.OUTPUT_CHARS + 10


def test_a_subagents_steps_say_whose_they_are_and_its_words_stay_its_own(tmp_path):
    """The Agent map: what a subagent (Task) does is marked with its Task's id; what it says
    goes back to the main agent, so it isn't part of the reply."""
    chat, events, popen = make(tmp_path)
    chat.send("find the bug")
    proc = popen.procs[0]
    asked = {"description": "Find the bug", "prompt": "Look", "subagent_type": "Explore"}
    task = {"type": "tool_use", "id": "task-1", "name": "Agent", "input": asked}
    proc.say({"type": "assistant", "message": {"id": "m1", "content": [task]}})
    inner = {"parent_tool_use_id": "task-1"}
    delta = {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Looking"}}
    proc.say({"type": "stream_event", **inner, "event": delta})
    read = {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "app.py"}}
    said = [{"type": "text", "text": "Let me read it."}, read]
    proc.say(
        {"type": "assistant", **inner, "uuid": "sub-1", "message": {"id": "m2", "content": said}}
    )
    result = {"type": "tool_result", "tool_use_id": "t1", "content": "print(1)"}
    proc.say({"type": "user", **inner, "message": {"content": [result]}})
    found = {"type": "tool_result", "tool_use_id": "task-1", "content": "It's in app.py."}
    proc.say({"type": "user", "message": {"content": [found]}})
    proc.say({"type": "result", "subtype": "success"})
    wait_for(events, "done")
    tools = [e for e in events if e["type"] == "tool"]
    assert [(t["id"], t["parent"]) for t in tools] == [("task-1", ""), ("t1", "task-1")]
    assert not [e for e in events if e["type"] == "text"]  # nothing of the subagent's words
    assert [e["id"] for e in events if e["type"] == "tool_result"] == ["t1", "task-1"]
    done = wait_for(events, "done")
    assert done["uuid"] != "sub-1"  # Edit from here: the main agent's messages only
    chat.close()


# ----- turns nobody asked for: Claude Code's own notices (checked with 2.1.358) -----

NOTICE = {"kind": "task-notification"}
SAYS = {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "Hm"}]}}


def interrupts(proc):
    return [w for w in proc.written if (w.get("request") or {}).get("subtype") == "interrupt"]


def test_a_leftover_notice_isnt_the_end_of_your_message(tmp_path):
    """After a restart, "that command didn't finish" ends a turn of its own first. It counted as
    the reply's end: the chat looked done, and was closed 15 minutes later while it worked."""
    chat, events, popen = make(tmp_path, session_id="s1")
    chat.send("go on")
    proc = popen.procs[0]
    chat.last_used = 0.0
    proc.say({"type": "system", "subtype": "init", "session_id": "s1"})
    proc.say({"type": "result", "subtype": "success", "num_turns": 0, "origin": NOTICE})
    proc.say({"type": "system", "subtype": "status", "status": "compacting"})
    wait_for(events, "status")
    assert chat.busy and chat.in_use() and chat.last_used > 0
    assert not [e for e in events if e["type"] in ("done", "working")]
    proc.say({"type": "result", "subtype": "success", "result": "Done"})
    assert wait_for(events, "done")["ok"] and not chat.busy
    chat.close()


def test_stop_during_a_notice_stops_your_message_too(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("go on")
    proc = popen.procs[0]
    chat.interrupt()
    assert len(interrupts(proc)) == 1
    proc.say({"type": "result", "subtype": "error_during_execution", "is_error": True,
              "origin": NOTICE})  # fmt: skip
    proc.say({"type": "system", "subtype": "init", "session_id": "s1"})  # now yours begins
    wait_for(events, "session")
    deadline = time.monotonic() + 3
    while len(interrupts(proc)) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(interrupts(proc)) == 2 and chat.busy
    proc.say({"type": "result", "subtype": "error_during_execution", "is_error": True})
    done = wait_for(events, "done")
    assert done["stopped"] and done["error"] is None and not chat.busy
    chat.close()


def test_what_it_left_in_the_background_keeps_it_and_it_works_on_by_itself(tmp_path):
    chat, events, popen = make(tmp_path)
    chat.send("start the build")
    proc = popen.procs[0]
    tasks = {"type": "system", "subtype": "background_tasks_changed"}
    proc.say({**tasks, "tasks": [{"task_id": "b1"}]})
    proc.say({"type": "result", "subtype": "success", "result": "Started"})
    wait_for(events, "done")
    assert not chat.busy and chat.in_use()
    proc.say({**tasks, "tasks": []})
    proc.say(SAYS)  # the build ended: it goes on
    wait_for(events, "working")
    assert chat.busy and chat.in_use()
    chat.interrupt()
    assert interrupts(proc)
    proc.say({"type": "result", "subtype": "success", "result": "Built", "origin": NOTICE})
    wait_for(events, "done", 2)
    assert not chat.in_use()
    chat.close()


def test_another_effort_waits_for_what_runs_in_the_background(tmp_path):
    """Before: the process was closed, and the tests it was running ended with it."""
    chat, events, popen = make(tmp_path)
    chat.send("run the tests in the background")
    proc = popen.procs[0]
    tasks = {"type": "system", "subtype": "background_tasks_changed"}
    proc.say({**tasks, "tasks": [{"id": "1"}]})
    proc.say({"type": "result", "subtype": "success"})
    wait_for(events, "done")
    chat.set_effort("max")
    assert chat.alive()
    chat.send("how is it going?")
    assert len(popen.procs) == 1  # still the same one
    proc.say({**tasks, "tasks": []})
    proc.say({"type": "result", "subtype": "success"})
    wait_for(events, "done", 2)
    chat.send("and now?")
    assert len(popen.procs) == 2 and "max" in popen.procs[1].args
    chat.close()
