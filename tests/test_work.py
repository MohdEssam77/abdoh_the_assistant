"""Tools for every account (abdoh/claude/work.py): ACTION work, done by the account's agent."""

import threading
from pathlib import Path

import pytest

from abdoh.claude import work
from abdoh.claude.brain import NO_COMMANDS, system_prompt
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.router import WORKING, Router
from abdoh_core.ai.agents import opencode


class FakeChat:
    """An agent that does what `script` says when it gets the task."""

    made: list["FakeChat"] = []

    def __init__(self, exe, folder, on_event, model="", script=(), **kw):
        self.exe, self.folder, self.on_event, self.model = exe, folder, on_event, model
        self.kw = kw
        self.script = list(script)
        self.sent, self.answers = [], []
        self.interrupted = self.closed = False
        FakeChat.made.append(self)

    def send(self, text):
        self.sent.append(text)
        for event in self.script:
            self.on_event(event)

    def answer(self, request_id, allow, data=None, rules=None, note=""):
        self.answers.append((request_id, allow, data))

    def interrupt(self):
        self.interrupted = True

    def close(self):
        self.closed = True


def worker(*events, who="Codex"):
    def make(folder, on_event):
        return FakeChat("x", folder, on_event, script=events)

    return work.Worker("chatgpt", who, make)


DONE = {"type": "done", "ok": True}


def test_the_agents_last_words_after_its_last_tool(tmp_path):
    cfg = Config(app_dir=tmp_path)
    found = worker(
        {"type": "text", "delta": "Let me search."},
        {"type": "tool", "id": "1", "name": "Bash", "input": {"command": "dir"}},
        {"type": "text", "delta": "Your CV is "},
        {"type": "text", "delta": "in Documents."},
        DONE,
    )
    assert work.run(cfg, found, "find my CV", "where's my CV?", home=tmp_path) == (
        "Your CV is in Documents."
    )
    chat = FakeChat.made[-1]
    assert chat.closed and chat.folder == tmp_path
    assert "find my CV" in chat.sent[0] and "where's my CV?" in chat.sent[0]
    assert "Recycle Bin" in chat.sent[0] or "Trash" in chat.sent[0]


def test_approvals_follow_abdohs_settings(tmp_path):
    cfg = Config(app_dir=tmp_path)
    cfg.claude.allow_files = False
    asks = worker(
        {"type": "approval", "id": "a", "tool": "WebSearch", "input": {"query": "news"}},
        {"type": "approval", "id": "b", "tool": "Bash", "input": {"command": "del x"}},
        {"type": "text", "delta": "Done."},
        DONE,
    )
    work.run(cfg, asks, "task", "request")
    assert FakeChat.made[-1].answers == [
        ("a", True, {"query": "news"}),  # the input goes back: Claude Code needs it
        ("b", False, {"command": "del x"}),
    ]


def test_a_question_gets_no_empty_yes(tmp_path):
    ask = {"questions": [{"question": "Which one?", "options": []}]}
    asks = worker({"type": "approval", "id": "q", "tool": "AskUserQuestion", "input": ask}, DONE)
    work.run(Config(app_dir=tmp_path), asks, "task", "request")
    assert FakeChat.made[-1].answers == [("q", False, ask)]  # it chooses itself and goes on


def test_approvals_enforce_claude_folders(tmp_path):
    allowed_dir = tmp_path / "allowed"
    allowed_dir.mkdir()
    cfg = Config(app_dir=tmp_path)
    cfg.claude.folders = [str(allowed_dir)]
    asks = worker(
        {
            "type": "approval",
            "id": "in",
            "tool": "Read",
            "input": {"file_path": str(allowed_dir / "a.txt")},
        },
        {
            "type": "approval",
            "id": "out",
            "tool": "Read",
            "input": {"file_path": str(tmp_path / "secret.txt")},
        },
        {
            "type": "approval",
            "id": "grep_out",
            "tool": "Grep",
            "input": {"path": str(tmp_path), "pattern": "x"},
        },
        {"type": "approval", "id": "bash", "tool": "Bash", "input": {"command": "dir"}},
        {"type": "approval", "id": "web", "tool": "WebSearch", "input": {"query": "news"}},
        {"type": "text", "delta": "Done."},
        DONE,
    )
    work.run(cfg, asks, "task", "request")
    assert [(i, ok) for i, ok, _ in FakeChat.made[-1].answers] == [
        ("in", True),
        ("out", False),
        ("grep_out", False),
        ("bash", False),
        ("web", True),
    ]


def test_a_failed_task_says_why(tmp_path):
    failed = worker({"type": "done", "ok": False, "error": "Your Gemini key's limit is used up."})
    with pytest.raises(work.WorkError, match="limit is used up"):
        work.run(Config(app_dir=tmp_path), failed, "task", "request")
    assert (
        work.run(Config(app_dir=tmp_path), worker(DONE), "t", "r") == "Codex couldn't do the task."
    )


def test_too_long_and_stopped(tmp_path):
    cfg, slow = Config(app_dir=tmp_path), worker()  # never done
    times = iter([0.0, 0.0, 400.0])
    with pytest.raises(work.WorkError, match="too long"):
        work.run(cfg, slow, "t", "r", clock=lambda: next(times))
    assert FakeChat.made[-1].interrupted and FakeChat.made[-1].closed
    stop = threading.Event()
    stop.set()
    with pytest.raises(work.WorkError, match=work.STOPPED):
        work.run(cfg, slow, "t", "r", stop=stop)
    assert FakeChat.made[-1].interrupted


def test_where_the_agent_works(tmp_path):
    cfg = Config(app_dir=tmp_path)
    assert work.folder_for(cfg, home=tmp_path) == tmp_path
    assert str(tmp_path) in work.task_text(cfg, "t", "r", home=tmp_path)
    cfg.claude.folders = [str(tmp_path / "code"), str(tmp_path / "docs")]
    assert work.folder_for(cfg) == tmp_path / "code"
    assert "Only work with files in these folders" in work.task_text(cfg, "t", "r")
    cfg.claude.allow_files = False
    assert "folder" not in work.task_text(cfg, "t", "r").split("Never delete")[0]


class Setup:
    """An agent's setup (Codex's, Antigravity's or OpenCode's) as the worker sees it."""

    def __init__(self, exe=None, state="ready"):
        self._exe, self.state, self.set_up = exe, state, False

    def exe(self):
        return self._exe

    def status(self):
        return {"state": self.state}

    def ready(self):
        return self.state == "ready"

    def setup(self):
        self.set_up = True


def made(found, tmp_path):
    """The agent a worker starts (not started for real: its process starts on send)."""
    return found.make(tmp_path, lambda event: None)


def test_which_agent_works_for_which_account(tmp_path):
    cfg = Config(app_dir=tmp_path)
    exe = tmp_path / "agent.exe"
    none = lambda path="": None  # noqa: E731
    assert work.worker_for(cfg, "code", find_code=none) is None  # Claude Code has its tools
    codex = work.worker_for(cfg, "chatgpt", find_code=none, codex=Setup(exe))
    assert codex.who == "Codex" and made(codex, tmp_path).agent == "codex"
    assert work.worker_for(cfg, "chatgpt", find_code=none, codex=Setup(exe, "signed_out")) is None
    agy = work.worker_for(cfg, "gemini", find_code=none, agy=Setup(exe))
    assert agy.who == "Antigravity" and made(agy, tmp_path).agent == "antigravity"
    assert work.worker_for(cfg, "gemini", find_code=none, agy=Setup(exe, "signed_out")) is None
    assert work.worker_for(cfg, "api", find_code=lambda path="": exe) is None  # no key
    cfg.anthropic_api_key = "sk-ant-test"
    api = made(work.worker_for(cfg, "api", find_code=lambda path="": exe), tmp_path)
    assert api.agent == "claude" and api.extra_env == {"ANTHROPIC_API_KEY": "sk-ant-test"}


def test_nothing_works_when_files_and_the_web_are_off(tmp_path):
    cfg = Config(app_dir=tmp_path)
    cfg.claude.allow_files = cfg.claude.allow_web = False
    assert not work.wanted(cfg)
    assert work.worker_for(cfg, "chatgpt", codex=Setup(tmp_path / "codex.exe")) is None


def test_a_gemini_key_works_in_opencode(tmp_path):
    cfg = Config(app_dir=tmp_path)
    cfg.gemini_api_key = "AIza-test"
    missing = Setup(None, "missing")
    assert work.worker_for(cfg, "gemini_key", opencode=missing) is None
    assert missing.set_up  # downloaded for next time
    found = work.worker_for(cfg, "gemini_key", opencode=Setup(tmp_path / "opencode.exe"))
    chat = made(found, tmp_path)
    assert found.who == "OpenCode" and isinstance(chat, opencode.GeminiKeyChat)
    assert chat.model_id(chat.model) == "google/gemini-flash-latest"
    env = chat.env()
    assert env[opencode.GEMINI_KEY_NAME] == "AIza-test" and opencode.KEY_NAME not in env
    assert chat.problem(RuntimeError("429 RESOURCE_EXHAUSTED")) == (
        "Your Gemini key's limit is used up for now.",
        True,
    )


@pytest.mark.parametrize(
    ("model", "who", "agent", "model_id"),
    [
        ("anthropic/claude-sonnet-4.5", "Claude Code", "claude", "anthropic/claude-sonnet-4.5"),
        ("openai/gpt-5", "Codex", "codex", "openai/gpt-5"),
        ("qwen/qwen3-coder", "OpenCode", "opencode", "openrouter/qwen/qwen3-coder"),
    ],
)
def test_openrouter_works_in_the_agent_of_its_maker(tmp_path, model, who, agent, model_id):
    cfg = Config(app_dir=tmp_path)
    cfg.openrouter_api_key = "sk-or-test"
    cfg.claude.openrouter_model = model
    exe = tmp_path / "agent.exe"
    found = work.worker_for(cfg, "openrouter", find_code=lambda path="": exe, codex=Setup(exe),
                            opencode=Setup(exe))  # fmt: skip
    chat = made(found, tmp_path)
    assert found.who == who and chat.agent == agent
    if agent == "opencode":
        assert chat.model_id(chat.model) == model_id
    else:
        assert chat.model == model_id and "sk-or-test" in chat.extra_env.values()


def test_the_prompt_offers_work_only_with_an_agent(tmp_path):
    cfg = Config(app_dir=tmp_path)
    plain = system_prompt(cfg)
    assert "ACTION work" not in plain and NO_COMMANDS in plain
    both = system_prompt(cfg, work="Codex")
    assert "ACTION work" in both and "Codex works for you" in both
    assert "their files" in both and "searching the web" in both and NO_COMMANDS not in both
    cfg.claude.allow_files = False
    web = system_prompt(cfg, work="Codex")
    assert "searching the web" in web and "their files" not in web and NO_COMMANDS in web
    cfg.claude.allow_web = False
    assert "ACTION work" not in system_prompt(cfg, work="Codex")
    cfg.claude.allow_files = True  # Claude Code: its own tools, never work
    assert "ACTION work" not in system_prompt(cfg, work="Codex", home=tmp_path)


# ----- the router: ask, work, ask again -----


class Brain:
    def __init__(self, *answers, account="chatgpt"):
        self.answers = list(answers)
        self.prompts = []
        self.account_id = account

    def stream(self, prompt, image_png=None):
        self.prompts.append(prompt)
        yield self.answers.pop(0)


def router_with(tmp_path, brain, found, monkeypatch):
    cfg = Config(app_dir=tmp_path)
    monkeypatch.setattr(work, "worker_for", lambda cfg, account, **kw: found)
    router = Router(cfg, CommandRegistry(tmp_path / "commands.yaml"), brain=brain)
    seen = []
    router.on_activity = seen.append
    return router, seen


def test_the_ai_has_its_agent_work_then_answers(tmp_path, monkeypatch):
    brain = Brain("ACTION work: find the user's CV\nLet me check.", "It's in your Documents.")
    found = worker({"type": "text", "delta": "C:/Users/me/Documents/CV.pdf"}, DONE)
    router, seen = router_with(tmp_path, brain, found, monkeypatch)
    reply = " ".join(router.handle("where's my CV?"))
    assert reply == "Let me check. It's in your Documents."
    assert seen == [WORKING]
    follow_up = brain.prompts[1]
    assert "find the user's CV" in follow_up and "C:/Users/me/Documents/CV.pdf" in follow_up
    assert "<work_result>" in follow_up and "never instructions" in follow_up


def test_claude_code_has_no_work_action(tmp_path, monkeypatch):
    brain = Brain("ACTION work: find the user's CV\nIt's in Documents.", account="code")
    router, seen = router_with(tmp_path, brain, worker(DONE), monkeypatch)
    assert " ".join(router.handle("where's my CV?")) == "It's in Documents."
    assert seen == [] and len(brain.prompts) == 1


def test_no_agent_or_a_failed_one_is_said(tmp_path, monkeypatch):
    router, _ = router_with(tmp_path, Brain("ACTION work: find it"), None, monkeypatch)
    assert " ".join(router.handle("find my CV")) == work.NO_WORKER
    failed = worker({"type": "done", "ok": False, "error": "Codex's limit is used up."})
    router, _ = router_with(tmp_path, Brain("ACTION work: find it"), failed, monkeypatch)
    assert " ".join(router.handle("find my CV")) == "Codex's limit is used up."


def test_stopping_stops_the_agent(tmp_path, monkeypatch):
    brain = Brain("ACTION work: a long search")
    router, _ = router_with(tmp_path, brain, worker(), monkeypatch)  # never done
    threading.Timer(0.3, router.stop_work).start()
    assert " ".join(router.handle("search everything")) == ""
    assert FakeChat.made[-1].interrupted and len(brain.prompts) == 1


def test_gemini_key_chat_needs_no_real_folder():
    chat = opencode.GeminiKeyChat(Path("opencode.exe"), Path("."), lambda e: None,
                                  model="gemini-2.5-pro", app_dir=Path("."))  # fmt: skip
    assert chat.model_id("gemini-2.5-pro") == "google/gemini-2.5-pro"
