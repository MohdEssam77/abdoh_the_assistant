"""Codoh's chats (codoh/manager.py, codoh/store.py, codoh/git.py) with fake engines."""

import subprocess

import pytest

from abdoh.config import Config
from codoh.engine import git
from codoh.engine.manager import CODEX_WHY, GEMINI_WHY, NEW_CHAT, Codoh, summary


class FakeEngine:
    def __init__(self, kind, folder, on_event, **settings):
        self.agent = kind
        self.folder = folder
        self.on_event = on_event
        self.settings = settings
        self.sent = []
        self.answers = []
        self.changes = []
        self.interrupted = self.closed = False
        self.last_used = 0.0

    def send(self, text):
        self.sent.append(text)

    def interrupt(self):
        self.interrupted = True

    def answer(self, request_id, allow, data=None, rules=None, note=""):
        self.answers.append((request_id, allow, data, rules))

    def set_model(self, model):
        self.changes.append(("model", model))

    def set_mode(self, mode):
        self.changes.append(("mode", mode))

    def set_effort(self, effort):
        self.changes.append(("effort", effort))

    def alive(self):
        return not self.closed

    def close(self):
        self.closed = True


OPUS = {"id": "opus", "name": "Opus 5.5"}


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


class FakeCodex:
    """Codex for the ChatGPT plan (agents/codex_setup.py): set up and signed in, or not."""

    def __init__(self, world):
        self.world = world

    def exe(self):
        return self.world.tmp_path / "codex.exe" if self.world.chatgpt else None

    def status(self):
        state = "ready" if self.world.chatgpt else "signed_out"
        return {"state": state, "plan": "plus", "progress": 0.0, "error": ""}

    def models(self):
        return self.world.codex_models

    def refresh(self):
        pass


class FakeAgy:
    """Antigravity for the Gemini plan (agents/agy_setup.py): set up and signed in, or not."""

    def __init__(self, world):
        self.world = world

    def exe(self):
        return self.world.tmp_path / "agy.exe" if self.world.gemini else None

    def status(self):
        state = "ready" if self.world.gemini else "missing"
        return {"state": state, "error": "", "version": "", "note": ""}

    def models(self):
        return [{"id": "gemini-4-neon-high", "name": "Gemini 4 Neon (high)", "line": ""}]

    def refresh(self):
        pass


class FakeOpenCode:
    """OpenCode (agents/opencode.py): downloaded or not."""

    def __init__(self, world):
        self.world = world
        self.setups = 0

    def exe(self):
        return self.world.tmp_path / "opencode.exe" if self.world.opencode else None

    def status(self):
        return {"state": "ready" if self.world.opencode else "missing", "progress": 0.0,
                "error": "", "version": ""}  # fmt: skip

    def setup(self):
        self.setups += 1
        return {"state": "downloading", "progress": 0.25, "error": "", "version": ""}


OPENROUTER = [
    {"id": "anthropic/claude-sonnet-5.5", "name": "Anthropic: Claude Sonnet 5.5", "tools": True},
    {"id": "openai/gpt-6.2", "name": "OpenAI: GPT-6.2", "tools": True},
    {"id": "qwen/qwen4-coder", "name": "Qwen: Qwen4 Coder", "tools": True, "price": "$1 / $2"},
    {"id": "some/chat-only", "name": "Chat only", "tools": False},
]


class World:
    """Codoh with fake engines, a fake Claude Code, and ChatGPT and Gemini plans that may be
    there."""

    def __init__(self, tmp_path, chatgpt=True, claude=True, gemini=False, opencode=True):
        self.tmp_path = tmp_path
        self.cfg = Config(app_dir=tmp_path / "app")
        self.folder = tmp_path / "project"
        self.folder.mkdir(exist_ok=True)
        self.engines = []
        self.chatgpt = chatgpt
        self.codex_models = [{"id": "gpt-6.2", "name": "GPT-6.2", "line": ""}]
        self.claude = claude
        self.gemini = gemini
        self.opencode = opencode
        self.clock = Clock()
        self.codoh = self.make()

    def make(self):
        def claude(exe, folder, on_event, **settings):
            engine = FakeEngine("claude", folder, on_event, exe=exe, **settings)
            self.engines.append(engine)
            return engine

        def codex(exe, folder, on_event, **settings):
            engine = FakeEngine("codex", folder, on_event, exe=exe, **settings)
            self.engines.append(engine)
            return engine

        def agy(exe, folder, on_event, **settings):
            engine = FakeEngine("antigravity", folder, on_event, exe=exe, **settings)
            self.engines.append(engine)
            return engine

        def opencode(exe, folder, on_event, **settings):
            engine = FakeEngine("opencode", folder, on_event, exe=exe, **settings)
            self.engines.append(engine)
            return engine

        self.fake_opencode = FakeOpenCode(self)

        codoh = Codoh(
            self.cfg,
            find_code=lambda _: self.tmp_path / "claude.exe" if self.claude else None,
            make_claude=claude,
            make_codex=codex,
            codex=FakeCodex(self),
            make_agy=agy,
            agy=FakeAgy(self),
            make_opencode=opencode,
            opencode=self.fake_opencode,
            openrouter_models=lambda: OPENROUTER,
            probe=lambda exe, folder: {
                "models": [{"id": "opus", "name": "Opus 5.5"}],
                "plan": "Pro",
            },
            clock_fn=self.clock,
        )
        codoh.ask_ai = None
        codoh.plan_with_ai = None
        return codoh

    def chat(self, **kwargs):
        return self.codoh.new_chat(str(self.folder), **kwargs)["chat"]["id"]


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def items(codoh, chat_id, kind=None):
    found = codoh.chat(chat_id)["items"]
    return [i for i in found if kind is None or i["kind"] == kind]


def test_a_new_chat_in_a_folder(world):
    chat_id = world.chat()
    state = world.codoh.state()
    assert state["folders"][0]["path"] == str(world.folder) and state["folders"][0]["exists"]
    assert state["chats"][0]["id"] == chat_id and state["chats"][0]["title"] == NEW_CHAT
    assert state["default_account"] == "claude" and state["accounts"]["chatgpt"]["ready"]


def test_a_reply_becomes_items(world):
    codoh = world.codoh
    chat_id = world.chat()
    assert codoh.send(chat_id, "Fix the add function please")["ok"]
    engine = world.engines[0]
    assert engine.sent == ["Fix the add function please"] and engine.agent == "claude"
    rev = codoh.chat(chat_id)["rev"]
    emit = engine.on_event
    emit({"type": "session", "id": "s-1"})
    emit({"type": "text", "delta": "Let me "})
    emit({"type": "text", "delta": "look."})
    emit(
        {
            "type": "tool",
            "id": "t1",
            "name": "Edit",
            "input": {
                "file_path": str(world.folder / "calc.py"),
                "old_string": "a - b",
                "new_string": "a + b",
            },
        }
    )
    assert codoh.chat(chat_id)["status"] == "Editing calc.py"
    emit({"type": "tool_result", "id": "t1", "ok": True, "output": "ok", "result": None})
    emit({"type": "text", "delta": "Fixed."})
    emit({"type": "done", "ok": True, "error": None, "seconds": 4.2})
    found = items(codoh, chat_id)
    assert [i["kind"] for i in found] == ["user", "assistant", "tool", "assistant", "done"]
    assert found[1]["text"] == "Let me look." and found[3]["text"] == "Fixed."
    tool = found[2]
    assert tool["kind_of"] == "edit" and tool["title"] == "calc.py" and tool["status"] == "done"
    assert "+a + b" in tool["diff"]
    state = codoh.chat(chat_id)
    assert not state["running"] and state["chat"]["title"] == "Fix the add function please"
    changed = codoh.chat(chat_id, since=rev)["items"]
    assert "user" not in [i["kind"] for i in changed]  # only what changed since
    saved = world.codoh.store.load(chat_id)
    assert saved["sessions"]["claude:claude"]["session"] == "s-1"
    by = {"agent": "claude", "account": "claude", "model": ""}
    assert found[1]["by"] == by and found[2]["by"] == by  # every answer and card says who


def test_approvals(world):
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "clean up")
    engine = world.engines[0]
    rule = {"type": "addRules", "rules": [{"toolName": "Bash", "ruleContent": "rm:*"}]}
    engine.on_event(
        {"type": "tool", "id": "t1", "name": "Bash", "input": {"command": "rm -r build"}}
    )
    engine.on_event(
        {
            "type": "approval",
            "id": "r1",
            "tool": "Bash",
            "input": {"command": "rm -r build"},
            "description": "Remove build",
            "suggestions": [rule],
            "tool_use_id": "t1",
        }
    )
    ask = items(codoh, chat_id, "approval")[0]
    assert ask["state"] == "waiting" and ask["title"] == "rm -r build"
    assert codoh.chat(chat_id)["status"] == "Waiting for you"
    assert items(codoh, chat_id, "tool")[0]["status"] == "waiting"
    assert codoh.answer(chat_id, ask["id"], "always")["ok"]
    assert engine.answers == [("r1", True, {"command": "rm -r build"}, [rule])]
    assert not codoh.answer(chat_id, ask["id"], "deny")["ok"]  # already answered
    assert items(codoh, chat_id, "approval")[0]["state"] == "always"


def test_stop(world):
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "go")
    engine = world.engines[0]
    engine.on_event({"type": "approval", "id": "r1", "tool": "Write", "input": {"file_path": "x"}})
    codoh.stop(chat_id)
    assert engine.interrupted
    engine.on_event({"type": "done", "ok": True, "stopped": True})
    assert items(codoh, chat_id, "approval")[0]["state"] == "expired"
    assert items(codoh, chat_id)[-1] == {
        **items(codoh, chat_id)[-1],
        "kind": "note",
        "text": "Stopped.",
    }
    assert not codoh.send(chat_id, "")["ok"]


def test_a_busy_chat_queues_the_next_message(world):
    chat_id = world.chat()
    world.codoh.send(chat_id, "one")
    assert world.codoh.send(chat_id, "two") == {"ok": True, "queued": True}  # was refused


def test_model_mode_and_effort(world):
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "hi")
    engine = world.engines[0]
    engine.on_event({"type": "done", "ok": True})
    codoh.configure(chat_id, {"model": "claude:sonnet", "mode": "plan", "effort": "high"})
    assert engine.changes == [("model", "sonnet"), ("mode", "plan"), ("effort", "high")]
    saved = world.codoh.store.load(chat_id)
    assert (saved["model"], saved["mode"], saved["effort"]) == ("sonnet", "plan", "high")
    assert not codoh.configure(chat_id, {"mode": "anything"})["chat"]["mode"] == "anything"


def test_moving_a_chat_to_the_other_plan(world):
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "What does calc.py do?")
    claude = world.engines[0]
    claude.on_event({"type": "session", "id": "s-1"})
    claude.on_event({"type": "text", "delta": "It adds numbers."})
    claude.on_event({"type": "done", "ok": True})
    assert codoh.configure(chat_id, {"model": "chatgpt:gpt-6.2"})["ok"]
    assert claude.closed
    note = items(codoh, chat_id, "note")[-1]
    assert "ChatGPT" in note["text"]
    codoh.send(chat_id, "Now add tests")
    chatgpt = world.engines[1]
    assert chatgpt.agent == "codex" and chatgpt.settings["model"] == "gpt-6.2"
    assert chatgpt.settings["session_id"] == ""
    sent = chatgpt.sent[0]
    assert "User: What does calc.py do?" in sent and "Claude Code: It adds numbers." in sent
    assert sent.endswith("Now add tests")
    chatgpt.on_event({"type": "session", "id": "thread-1"})
    chatgpt.on_event({"type": "text", "delta": "Tests added."})
    chatgpt.on_event({"type": "done", "ok": True})
    # and back: Claude Code goes on in its own session, told only what happened since
    assert codoh.configure(chat_id, {"model": "claude:opus"})["ok"]
    codoh.send(chat_id, "and the docs")
    back = world.engines[2]
    assert back.agent == "claude" and back.settings["session_id"] == "s-1"
    told = back.sent[0]
    assert told.startswith("(You worked on this chat before; meanwhile Codex (gpt-6.2")
    assert "User: Now add tests" in told and "Codex (gpt-6.2): Tests added." in told
    assert "What does calc.py do?" not in told and told.endswith("and the docs")
    saved = world.codoh.store.load(chat_id)["sessions"]
    assert saved["codex:chatgpt"]["session"] == "thread-1"
    # and to Codex again: its own thread, and only what came since
    back.on_event({"type": "done", "ok": True})
    codoh.configure(chat_id, {"model": "chatgpt:gpt-6.2"})
    codoh.send(chat_id, "one more")
    again = world.engines[3]
    assert again.agent == "codex" and again.settings["session_id"] == "thread-1"
    assert "Now add tests" not in again.sent[0] and "User: and the docs" in again.sent[0]


def test_moving_needs_the_other_plan(tmp_path):
    world = World(tmp_path, chatgpt=False)
    chat_id = world.chat()
    error = world.codoh.configure(chat_id, {"model": "chatgpt:gpt-6.2"})["error"]
    assert error == CODEX_WHY["signed_out"]


def test_chatgpt_takes_over_when_claudes_limit_runs_out(world):
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "Refactor the parser")
    claude = world.engines[0]
    resets = world.clock.now + 3600
    claude.on_event(
        {"type": "done", "ok": False, "error": "limit", "limit": True, "resets_at": resets}
    )
    chatgpt = world.engines[1]
    assert chatgpt.agent == "codex"
    assert chatgpt.sent[0].endswith("Refactor the parser")  # the same request, sent again
    note = items(codoh, chat_id, "note")[-1]["text"]
    assert note.startswith("Claude's limit is used up until") and "ChatGPT plan" in note
    assert not items(codoh, chat_id, "error")
    state = codoh.state()
    assert state["default_account"] == "chatgpt" and state["limited_until"] == resets
    other = world.chat()  # a new chat starts on ChatGPT meanwhile
    assert codoh.chat(other)["chat"]["agent"] == "codex"
    world.clock.now = resets + 1
    assert codoh.state()["default_account"] == "claude"


def test_a_claude_chat_moves_when_sent_during_the_limit(world):
    codoh = world.codoh
    first = world.chat()
    second = world.chat()
    codoh.send(first, "a")
    world.engines[0].on_event({"type": "done", "limit": True, "resets_at": world.clock.now + 60})
    codoh.send(second, "b")
    assert world.engines[-1].agent == "codex" and world.engines[-1].sent == ["b"]


def test_a_chatgpt_chat_moves_to_claude_when_its_limit_runs_out(world):
    from abdoh.claude import health

    world.cfg.claude.order = ["chatgpt", "code"]  # the user's order: ChatGPT first
    codoh = world.codoh
    chat_id = world.chat()
    assert codoh.chat(chat_id)["chat"]["agent"] == "codex"
    codoh.send(chat_id, "Fix the tests")
    world.engines[0].on_event({"type": "done", "ok": False, "error": "x", "limit": True})
    claude = world.engines[1]
    assert claude.agent == "claude" and claude.sent[0].endswith("Fix the tests")
    note = items(codoh, chat_id, "note")[-1]["text"]
    assert note == "Your ChatGPT plan's limit is used up for now, so Claude continues this chat."
    assert health.resting("chatgpt", world.clock)  # Abdoh's Automatic skips it too


def test_claudes_limit_in_codoh_rests_it_for_abdoh_and_a_success_clears_it(world):
    from abdoh.claude import health

    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "a")
    world.engines[0].on_event({"type": "done", "limit": True, "resets_at": world.clock.now + 60})
    assert health.resting("code", world.clock)["until"] == world.clock.now + 60
    world.engines[-1].on_event({"type": "done", "ok": True})
    assert not health.resting("chatgpt", world.clock)


def test_no_takeover_when_switched_off(world):
    world.cfg.claude.fallback = False
    chat_id = world.chat()
    world.codoh.send(chat_id, "hi")
    limit = "You've reached your Claude usage limit for now."
    world.engines[0].on_event({"type": "done", "ok": False, "error": limit, "limit": True})
    assert items(world.codoh, chat_id, "error")[0]["text"].startswith("You've reached")
    assert len(world.engines) == 1


def test_chats_come_back_after_a_restart(world):
    chat_id = world.chat()
    world.codoh.send(chat_id, "hi")
    world.engines[0].on_event({"type": "session", "id": "s-9"})
    world.engines[0].on_event({"type": "text", "delta": "Hello!"})
    world.engines[0].on_event({"type": "done", "ok": True})
    again = world.make()
    assert [i["kind"] for i in items(again, chat_id)] == ["user", "assistant", "done"]
    again.send(chat_id, "go on")
    assert world.engines[-1].settings["session_id"] == "s-9"


def test_rename_and_delete(world):
    chat_id = world.chat()
    assert world.codoh.rename(chat_id, "  Parser   work ")["ok"]
    assert world.codoh.state()["chats"][0]["title"] == "Parser work"
    world.codoh.delete(chat_id)
    assert world.codoh.state()["chats"] == []
    assert not world.codoh.chat(chat_id)["ok"]


def test_no_claude_code(tmp_path):
    world = World(tmp_path, claude=False)
    assert world.codoh.state()["default_account"] == "chatgpt"
    world.chatgpt = False
    chat_id = world.chat(account="claude")
    result = world.codoh.send(chat_id, "hi")
    assert not result["ok"] and "isn't installed" in result["error"]
    assert items(world.codoh, chat_id, "error")


def test_models_of_both_plans(world):
    import time

    world.codoh.models()
    deadline = time.monotonic() + 3
    while not world.codoh.claude_models and time.monotonic() < deadline:
        time.sleep(0.01)
    claude, chatgpt, gemini, openrouter = world.codoh.models()["accounts"]  # the user's order
    assert claude["models"] == [{"id": "opus", "name": "Opus 5.5"}] and claude["plan"] == "Pro"
    assert claude["agent"] == "claude" and claude["ready"]
    assert chatgpt["models"] == [{"id": "gpt-6.2", "name": "GPT-6.2", "line": ""}]
    assert chatgpt["agent"] == "codex" and chatgpt["plan"] == "Plus"
    assert chatgpt["setup"] == "ready"
    assert gemini["agent"] == "antigravity" and not gemini["ready"] and not gemini["models"]
    assert gemini["setup"] == "missing" and "Settings → AI → Gemini plan" in gemini["why"]
    world.cfg.claude.order = ["gemini", "chatgpt", "code"]
    accounts = [g["account"] for g in world.codoh.models()["accounts"]]
    assert accounts == ["gemini", "chatgpt", "claude", "openrouter"]
    assert not openrouter["ready"] and "OpenRouter key" in openrouter["why"]


def test_a_gemini_chat_runs_antigravity(tmp_path):
    world = World(tmp_path, gemini=True)
    groups = {g["account"]: g for g in world.codoh.models()["accounts"]}
    assert groups["gemini"]["ready"] and groups["gemini"]["models"][0]["id"] == "gemini-4-neon-high"
    chat = world.codoh.new_chat(str(world.folder), account="gemini")["chat"]
    assert chat["agent"] == "antigravity" and chat["account"] == "gemini"
    assert world.codoh.send(chat["id"], "fix the bug")["ok"]
    assert (
        world.engines[-1].agent == "antigravity"
        and world.engines[-1].settings["exe"].name == "agy.exe"
    )


def test_a_gemini_chat_without_antigravity_says_how_to_set_it_up(tmp_path):
    world = World(tmp_path, gemini=False)
    assert world.codoh.default_account() == "claude"
    world.gemini = True
    chat = world.codoh.new_chat(str(world.folder), account="gemini")["chat"]
    world.gemini = False
    answer = world.codoh.send(chat["id"], "hello")
    assert not answer["ok"] and answer["error"] == GEMINI_WHY["missing"]
    error = world.codoh.configure(world.chat(), {"model": "gemini:gemini-4-neon-high"})["error"]
    assert error == GEMINI_WHY["missing"]


def test_summary_for_the_other_plan():
    found = [
        {"kind": "user", "text": "fix it"},
        {"kind": "tool", "kind_of": "command", "title": "npm test", "ok": False},
        {"kind": "assistant", "text": "Done.",
         "by": {"agent": "claude", "account": "claude", "model": "opus"}},
    ]  # fmt: skip
    text = summary(found, "Claude Code (opus, your Claude plan)")
    assert "another coding assistant, Claude Code (opus, your Claude plan)" in text
    assert "User: fix it\n[ran npm test (it failed)]\nClaude Code (opus): Done." in text


def test_folders(world, tmp_path):
    assert not world.codoh.open_folder(str(tmp_path / "missing"))["ok"]
    other = tmp_path / "other"
    other.mkdir()
    opened = world.codoh.open_folder(str(other))
    assert opened["ok"] and opened["folder"]["name"] == "other"
    assert world.codoh.state()["folders"][0]["name"] == "other"
    world.codoh.forget_folder(str(other.resolve()))
    assert all(f["name"] != "other" for f in world.codoh.state()["folders"])


# ----- git -----


def fake_git(outputs):
    def run(folder, *args):
        return outputs.get(args)

    return run


def test_git_info_and_changes(tmp_path):
    (tmp_path / "new.py").write_text("a\nb\n", "utf-8")
    outputs = {
        ("status", "--porcelain=v2", "--branch", "-uall"): (
            "# branch.oid 1a2b3c\n# branch.head main\n"
            "1 .M N... 100644 100644 100644 1a2b3c 1a2b3c app.py\n? new.py\n"
        ),
        ("status", "--porcelain=v1", "-uall"): " M app.py\n?? new.py\n",
        ("diff", "--numstat"): "3\t1\tapp.py\n",
        ("diff", "--numstat", "--cached"): "",
    }
    run = fake_git(outputs)
    assert git.info(tmp_path, git=run) == {"branch": "main", "changed": 2}
    assert git.changes(tmp_path, git=run) == [
        {"path": "app.py", "state": "changed", "added": 3, "removed": 1},
        {"path": "new.py", "state": "new", "added": 2, "removed": 0},
    ]
    assert git.info(tmp_path, git=lambda *a: None) is None
    assert "+a" in git.diff(tmp_path, "new.py", git=lambda *a: "")
    assert git.diff(tmp_path, "../outside.py", git=run) == ""


def test_git_for_real_in_a_temporary_repository(tmp_path):
    if subprocess.run(["git", "--version"], capture_output=True).returncode != 0:
        pytest.skip("no git here")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "a.txt").write_text("one\n", "utf-8")
    assert git.changes(tmp_path) == [{"path": "a.txt", "state": "new", "added": 1, "removed": 0}]
    assert git.info(tmp_path)["changed"] == 1


# ----- the window -----


def test_the_window_api(tmp_path):
    from abdoh.events import Bus
    from abdoh.ui.api import AppApi, UiState

    class FakeBridge:
        def __init__(self):
            self.opened = []

        def status(self):
            return {
                "installed": True,
                "running": True,
                "connected": True,
                "version": "0.22.0",
                "running_chats": 1,
                "waiting_chats": 0,
            }

        def open_app(self, chat=""):
            self.opened.append(chat)
            return True

    bridge = FakeBridge()
    api = AppApi(Bus(), UiState(), Config(app_dir=tmp_path), codoh_bridge=bridge)
    state = api.codoh_link_state()
    assert state["connected"] is True and state["version"] == "0.22.0"
    assert api.open_codoh("chat-1") == {"ok": True}
    assert bridge.opened == ["chat-1"]


def test_abdoh_open_codoh(tmp_path):
    """ "Abdoh, open Codoh": opens standalone Codoh via CodohBridge."""
    from fakes import FakeTranscriber, FakeWakeWord

    from abdoh.commands.registry import CommandRegistry
    from abdoh.daemon import Daemon
    from abdoh.events import Bus
    from abdoh.router import Router
    from abdoh.speech.tts import FakeSpeaker

    cfg = Config(app_dir=tmp_path)
    bus = Bus()
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    daemon = Daemon(
        cfg, router, FakeSpeaker(), None, FakeWakeWord(10_000), FakeTranscriber([]), bus=bus
    )
    opened: list[str] = []
    daemon.codoh_bridge.open_app = lambda chat="": opened.append(chat) or True
    assert router.handle("open codoh") == "Opening Codoh."
    assert router.handle("open kodo") == "Opening Codoh."  # as speech recognition writes it
    assert opened == ["", ""]


# ----- the chat's mode answers what Claude Code asks anyway; Claude's questions -----


def ask(engine, tool="Bash", data=None, request="r1"):
    data = data if data is not None else {"command": "pnpm build"}
    engine.on_event({"type": "tool", "id": "t-" + request, "name": tool, "input": data})
    engine.on_event(
        {
            "type": "approval",
            "id": request,
            "tool": tool,
            "input": data,
            "tool_use_id": "t-" + request,
        }
    )


def test_full_access_answers_approvals_by_itself(world):
    """The owner picked Full access mid-chat; Claude Code couldn't switch and asked about every
    command (2026-11-26). The mode answers them now."""
    chat_id = world.chat(mode="full")
    world.codoh.send(chat_id, "build it")
    engine = world.engines[0]
    ask(engine)
    assert items(world.codoh, chat_id, "approval") == []
    assert engine.answers == [("r1", True, {"command": "pnpm build"}, None)]


def test_auto_edit_answers_edits_but_asks_for_commands(world):
    chat_id = world.chat(mode="auto_edit")
    world.codoh.send(chat_id, "fix it")
    engine = world.engines[0]
    ask(engine, "Edit", {"file_path": "a.py", "old_string": "a", "new_string": "b"}, "r1")
    assert engine.answers and engine.answers[0][:2] == ("r1", True)
    ask(engine, "Bash", {"command": "rm -r build"}, "r2")
    assert [i["request_id"] for i in items(world.codoh, chat_id, "approval")] == ["r2"]


def test_a_question_from_claude(world):
    chat_id = world.chat(mode="full")  # even in Full access: a question is for the user
    world.codoh.send(chat_id, "add the project to the portfolio")
    engine = world.engines[0]
    question = {"question": "Which project?", "header": "Project", "multiSelect": False,
                "options": [{"label": "Abdoh"}, {"label": "Q-Wordle"}]}  # fmt: skip
    ask(engine, "AskUserQuestion", {"questions": [question]})
    card = items(world.codoh, chat_id, "approval")[0]
    assert card["kind_of"] == "question" and card["state"] == "waiting"
    assert not world.codoh.answer(chat_id, card["id"], "allow", {})["ok"]  # nothing picked
    assert world.codoh.answer(chat_id, card["id"], "allow", {"Which project?": "Abdoh"})["ok"]
    request, allow, data, _ = engine.answers[-1]
    assert (request, allow) == ("r1", True)
    assert data == {"questions": [question], "answers": {"Which project?": "Abdoh"}}
    assert items(world.codoh, chat_id, "approval")[0]["answers"] == {"Which project?": "Abdoh"}


def test_a_question_can_be_skipped(world):
    chat_id = world.chat()
    world.codoh.send(chat_id, "go")
    engine = world.engines[0]
    ask(engine, "AskUserQuestion", {"questions": [{"question": "Which?", "options": []}]})
    card = items(world.codoh, chat_id, "approval")[0]
    assert world.codoh.answer(chat_id, card["id"], "deny")["ok"]
    assert engine.answers[-1][1] is False


# ----- what Abdoh knows about Codoh -----


def test_the_brief_says_what_codoh_is_doing(world):
    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "add Abdoh to the portfolio")
    engine = world.engines[0]
    engine.on_event({"type": "text", "delta": "I'll look at how projects are set up."})
    ask(engine)
    brief = codoh.brief(chat_id)
    assert "add Abdoh to the portfolio" in brief and "how projects are set up" in brief
    assert "waiting for the user to allow or deny this in Codoh: pnpm build" in brief
    assert "answer questions about Codoh from this" in brief
    assert "ran pnpm build (not done yet: waiting for the user's OK)" in brief


def test_abdoh_knows_codoh_only_while_its_page_shows(world):
    from codoh.engine import manager

    codoh = world.codoh
    chat_id = world.chat()
    codoh.send(chat_id, "fix the tests")
    assert manager.brief_for_abdoh() == ""  # the page never showed it
    codoh.chat(chat_id)  # the page polls the chat it shows
    codoh.page_open = True
    assert "fix the tests" in manager.brief_for_abdoh()
    codoh.page_open = False  # another page
    assert manager.brief_for_abdoh() == ""


def test_abdohs_claude_gets_the_brief(tmp_path):
    from test_router import FakeBrain

    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    brain = FakeBrain(["It's waiting for you to allow pnpm build."])
    router = Router(Config(app_dir=tmp_path), CommandRegistry(tmp_path / "none.yaml"), brain=brain)
    router.codoh_note = lambda: "(Codoh is open: waiting for the user to allow pnpm build.)\n"
    reply = " ".join(router.handle("what is codoh doing right now?"))
    assert reply == "It's waiting for you to allow pnpm build."
    assert brain.asked[-1][0].startswith("(Codoh is open")
    router.codoh_note = lambda: ""
    " ".join(router.handle("what time is it in Tokyo?"))
    assert "Codoh" not in brain.asked[-1][0]


def test_the_daemon_tells_only_while_the_window_is_open(tmp_path, monkeypatch):
    from abdoh.daemon import Daemon

    daemon = Daemon.__new__(Daemon)
    daemon.codoh_bridge = None
    assert daemon._codoh_note() == ""
    daemon.codoh_bridge = type("FakeBridge", (), {"brief": lambda self: "(Codoh: busy)\n"})()
    assert daemon._codoh_note() == "(Codoh: busy)\n"


# ----- a message sent while Codoh works goes next -----


def test_a_message_sent_while_it_works_goes_when_the_reply_ends(world):
    codoh = world.codoh
    chat = world.chat()
    codoh.send(chat, "fix the tests")
    engine = world.engines[0]
    engine.on_event({"type": "tool", "id": "t1", "name": "Bash", "input": {"command": "pytest"}})
    queued = codoh.send(chat, "then run them all")
    assert queued == {"ok": True, "queued": True}
    assert engine.sent == ["fix the tests"]  # not yet
    state = codoh.chat(chat)
    assert state["queued"] == ["then run them all"]
    assert [i["text"] for i in items(codoh, chat, "user")] == ["fix the tests"]  # beside it
    engine.on_event({"type": "done", "ok": True, "seconds": 1})
    assert engine.sent == ["fix the tests", "then run them all"]
    kinds = [i["kind"] for i in codoh.chat(chat)["items"]]
    assert kinds[-2:] == ["done", "user"]  # in the conversation, after the reply it waited for
    assert codoh.chat(chat)["queued"] == [] and codoh.chat(chat)["running"]


def test_stop_pauses_what_was_queued(world):
    codoh = world.codoh
    chat = world.chat()
    codoh.send(chat, "fix the tests")
    engine = world.engines[0]
    codoh.send(chat, "then run them all")
    engine.on_event({"type": "done", "ok": False, "stopped": True})
    assert engine.sent == ["fix the tests"]
    notes = [i["text"] for i in items(codoh, chat, "note")]
    assert notes[-1] == "Stopped. 1 waiting."  # story 240: paused, not dropped
    got = codoh.chat(chat)
    assert got["queued"] == ["then run them all"] and got["paused"] and not got["running"]
    codoh.queue_resume(chat)
    assert engine.sent[-1] == "then run them all"


# ----- OpenRouter's models (story 172) -----


def openrouter_world(tmp_path, **kwargs):
    import time

    world = World(tmp_path, **kwargs)
    world.cfg.openrouter_api_key = "sk-or-test"
    world.codoh.models()
    deadline = time.monotonic() + 3
    while not world.codoh.openrouter_models and time.monotonic() < deadline:
        time.sleep(0.01)
    return world


def test_openrouters_models_each_run_in_their_makers_agent(tmp_path):
    world = openrouter_world(tmp_path)
    group = next(g for g in world.codoh.models()["accounts"] if g["account"] == "openrouter")
    assert group["ready"] and group["search"]
    assert [(m["id"], m["agent"]) for m in group["models"]] == [
        ("anthropic/claude-sonnet-5.5", "claude"), ("openai/gpt-6.2", "codex"),
        ("qwen/qwen4-coder", "opencode")]  # fmt: skip
    assert group["models"][2]["line"] == "$1 / $2"  # only the ones that use tools
    codoh = world.codoh
    for model, kind in (("anthropic/claude-sonnet-5.5", "claude"), ("openai/gpt-6.2", "codex"),
                        ("qwen/qwen4-coder", "opencode")):  # fmt: skip
        chat = codoh.new_chat(str(world.folder), account="openrouter", model=model)["chat"]
        assert chat["agent"] == kind
        assert codoh.send(chat["id"], "add a test")["ok"]
        engine = world.engines[-1]
        assert engine.agent == kind and engine.settings["model"] == model
    claude, codex, opencode = world.engines
    env = claude.settings["extra_env"]
    assert env["ANTHROPIC_BASE_URL"] == "https://openrouter.ai/api"
    assert env["ANTHROPIC_AUTH_TOKEN"] == "sk-or-test" and env["ANTHROPIC_API_KEY"] == ""
    home = tmp_path / "app" / "agents" / "codex-openrouter"
    assert codex.settings["extra_env"] == {
        "CODEX_HOME": str(home),
        "OPENROUTER_API_KEY": "sk-or-test",
    }
    config = (home / "config.toml").read_text(encoding="utf-8")
    assert 'env_key = "OPENROUTER_API_KEY"' in config and "sk-or-test" not in config
    assert opencode.settings["key"] == "sk-or-test"


def test_a_model_whose_agent_isnt_there_runs_in_opencode(tmp_path):
    world = openrouter_world(tmp_path, chatgpt=False)
    chat = world.codoh.new_chat(str(world.folder), account="openrouter",
                                model="openai/gpt-6.2")["chat"]  # fmt: skip
    assert world.codoh.send(chat["id"], "hi")["ok"]
    assert world.engines[-1].agent == "opencode"


def test_opencode_is_downloaded_the_first_time(tmp_path):
    world = openrouter_world(tmp_path, opencode=False)
    chat = world.codoh.new_chat(str(world.folder), account="openrouter",
                                model="qwen/qwen4-coder")["chat"]  # fmt: skip
    answer = world.codoh.send(chat["id"], "hi")
    assert not answer["ok"] and answer["error"] == "Downloading OpenCode… 25%"
    assert world.fake_opencode.setups == 1


def test_running_a_model_in_another_agent(tmp_path):
    world = openrouter_world(tmp_path)
    codoh = world.codoh
    chat = codoh.new_chat(str(world.folder), account="openrouter",
                          model="qwen/qwen4-coder")["chat"]  # fmt: skip
    changed = codoh.configure(chat["id"], {"agent": "codex"})
    assert changed["ok"] and changed["chat"]["agent"] == "codex"
    assert codoh.configure(chat["id"], {"agent": "claude"})["error"].startswith("Claude Code runs")
    plain = world.chat()
    assert not codoh.configure(plain, {"agent": "codex"})["ok"]
    moved = codoh.configure(chat["id"], {"model": "openrouter:anthropic/claude-sonnet-5.5"})
    assert moved["ok"] and moved["chat"]["agent"] == "claude"


def test_the_credit_is_checked_first_and_the_cost_said_after(tmp_path, monkeypatch):
    import time

    from abdoh_core.ai import openrouter_api as openrouter

    credit = {"left": 0.0}
    monkeypatch.setattr(openrouter, "known_credit", lambda key: credit["left"])
    monkeypatch.setattr(openrouter, "credit_left", lambda key, http=None, fresh=False: 0.2)
    world = openrouter_world(tmp_path)
    codoh = world.codoh
    chat_id = codoh.new_chat(str(world.folder), account="openrouter",
                             model="qwen/qwen4-coder")["chat"]["id"]  # fmt: skip
    answer = codoh.send(chat_id, "hi")
    assert not answer["ok"] and "credit has run out" in answer["error"]
    credit["left"] = 0.3
    assert codoh.send(chat_id, "hi")["ok"]
    texts = lambda: [i.get("text") for i in codoh.chat(chat_id)["items"]]  # noqa: E731
    assert "Your OpenRouter credit is low: $0.30 left." in texts()
    world.engines[-1].on_event({"type": "done", "ok": True})
    deadline = time.monotonic() + 3
    while "That cost about $0.10 of your OpenRouter credit ($0.20 left)." not in texts():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_claude_code_kept_new_lists_its_new_models(world, monkeypatch):
    """The owner, 2026-12-21: a new Opus was out, and Codoh listed the old models."""
    import time as clock

    codoh = world.codoh
    codoh.claude_models = [{"id": "opus", "name": "Opus 5.5"}]
    codoh._probe = lambda exe, folder: {"models": [{"id": "opus", "name": "Opus 5.6"}]}
    updated = []
    assert codoh.update_claude(lambda exe, name: updated.append(exe) or True)
    for _ in range(100):
        if codoh.claude_models and codoh.claude_models[0]["name"] == "Opus 5.6":
            break
        clock.sleep(0.01)
    assert codoh.claude_models == [{"id": "opus", "name": "Opus 5.6"}]
    assert updated == [world.tmp_path / "claude.exe"]
    # Not newer: nothing asked again; an editor's copy is the editor's to update
    assert not codoh.update_claude(lambda exe, name: False)
    editor = (
        world.tmp_path / ".vscode/extensions/anthropic.claude-code-2.1.353-win32-x64/claude.exe"
    )
    codoh._find_code = lambda _: editor
    assert not codoh.update_claude(lambda exe, name: updated.append(exe) or True)
    assert len(updated) == 1


def wait_for(check, seconds=3.0):
    import time

    deadline = time.monotonic() + seconds
    while not check() and time.monotonic() < deadline:
        time.sleep(0.01)
    return check()


def test_claudes_models_are_asked_again_each_hour(world):
    """The owner, 2026-12-22: Opus 5.6 was out and the menu kept the list from when Codoh
    started. Claude Code is asked again after an hour, its old list kept until then."""
    import threading
    import time

    from codoh.engine.manager import MODELS_SECONDS

    codoh = world.codoh
    asked = []
    names = iter(["Opus 5.5", "Opus 5.6"])
    go = threading.Event()

    def probe(exe, folder):
        asked.append(exe)
        if len(asked) > 1:
            go.wait(3)
        return {"models": [{"id": "opus", "name": next(names)}], "plan": "Pro"}

    codoh._probe = probe
    codoh.models()
    assert wait_for(lambda: codoh.claude_models and not codoh._probing)
    codoh.models()  # just asked: not again
    assert len(asked) == 1 and codoh.claude_models[0]["name"] == "Opus 5.5"
    codoh._claude_asked = time.monotonic() - MODELS_SECONDS - 1
    claude = next(g for g in codoh.models()["accounts"] if g["account"] == "claude")
    assert claude["models"][0]["name"] == "Opus 5.5"  # the old list until the new is in
    go.set()
    assert wait_for(lambda: codoh.claude_models[0]["name"] == "Opus 5.6")
    assert len(asked) == 2


def test_the_page_sees_a_model_list_change(world):
    codoh = world.codoh
    cid = world.chat()
    codoh.claude_models = [{"id": "opus", "name": "Opus 5.5"}]
    key = codoh.models_key()
    assert codoh.chat(cid)["models_key"] == key == codoh.state()["models_key"]
    codoh.claude_models = [{"id": "opus", "name": "Opus 5.6"}]  # same id, a new model
    assert codoh.models_key() != key
    assert codoh.chat(cid)["models_key"] == codoh.models_key() == codoh.state()["models_key"]


def test_the_model_lists_are_kept_new_with_the_window_closed(tmp_path):
    import threading
    import time

    from codoh.engine.manager import MODELS_SECONDS

    world = openrouter_world(tmp_path)
    codoh = world.codoh
    assert wait_for(lambda: codoh.claude_models and not codoh._probing)
    listed = []
    codoh._list_openrouter = lambda: listed.append(1) or OPENROUTER
    codoh._probe = lambda exe, folder: {"models": [{"id": "opus", "name": "Opus 5.6"}]}
    stop = threading.Event()
    codoh.keep_models_new(stop, every=0.01)
    time.sleep(0.1)
    assert not listed and codoh.claude_models[0]["name"] == "Opus 5.5"  # not due yet
    codoh._claude_asked = codoh._openrouter_asked = time.monotonic() - MODELS_SECONDS - 1
    assert wait_for(lambda: listed and codoh.claude_models[0]["name"] == "Opus 5.6")
    stop.set()


def test_an_agent_at_work_waits_for_its_update(world):
    codoh = world.codoh
    cid = world.chat()
    assert not codoh.working("claude")
    codoh._chats[cid].running = True
    assert codoh.working("claude") and not codoh.working("codex")


def test_a_subagents_steps_count_on_its_card(world):
    """The Agent map: each subagent's card says how many steps it took, what it does now, and
    when it ended; its steps say whose they are."""
    codoh = world.codoh
    cid = world.chat()
    codoh.send(cid, "Find the bug")
    emit = world.engines[0].on_event
    emit(
        {"type": "tool", "id": "task-1", "name": "Agent", "input": {"description": "Find the bug"}}
    )
    read = {"file_path": str(world.folder / "calc.py")}
    emit({"type": "tool", "id": "t1", "name": "Read", "input": read, "parent": "task-1"})
    emit({"type": "tool_result", "id": "t1", "ok": True, "output": "x", "result": None})
    emit(
        {
            "type": "tool",
            "id": "t2",
            "name": "Grep",
            "input": {"pattern": "add"},
            "parent": "task-1",
        }
    )
    task = next(i for i in items(codoh, cid, "tool") if i["kind_of"] == "task")
    assert task["steps"] == 2 and task["doing"].startswith("Searching")
    assert task["status"] == "running" and "ended" not in task
    steps = [i for i in items(codoh, cid, "tool") if i["kind_of"] != "task"]
    assert [s.get("under") for s in steps] == [task["id"], task["id"]]
    emit(
        {"type": "tool_result", "id": "task-1", "ok": True, "output": "In calc.py", "result": None}
    )
    task = next(i for i in items(codoh, cid, "tool") if i["kind_of"] == "task")
    assert task["status"] == "done" and task["ended"] >= task["at"]
    emit({"type": "done", "ok": True, "error": None, "seconds": 3})
