"""Shared fixtures and fake coding agents for standalone ``codoh.engine`` unit tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from abdoh_core.ai import health, usage
from codoh.config import CodohConfig
from codoh.engine import git
from codoh.engine.manager import CodohManager


class FakeEngine:
    def __init__(self, kind, folder, on_event, **settings):
        self.agent = kind
        self.folder = folder
        self.on_event = on_event
        self.settings = settings
        self.sent: list = []
        self.answers: list = []
        self.changes: list = []
        self.interrupted = False
        self.closed = False
        self.last_used = 0.0
        self.fork = False  # Fork (story 310): the manager sets it on a fork's first send
        self.aside = False  # a copy that only talks, on a voice call

    def send(self, text, images=None):
        if images:
            self.sent.append((text, images))
        else:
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


class Clock:
    def __init__(self, start: float = 1_000_000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


class FakeCodex:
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
    def __init__(self, world):
        self.world = world
        self.setups = 0

    def exe(self):
        return self.world.tmp_path / "opencode.exe" if self.world.opencode else None

    def status(self):
        return {
            "state": "ready" if self.world.opencode else "missing",
            "progress": 0.0,
            "error": "",
            "version": "",
        }

    def setup(self):
        self.setups += 1
        return {"state": "downloading", "progress": 0.25, "error": "", "version": ""}


OPENROUTER_MODELS = [
    {"id": "anthropic/claude-sonnet-5.5", "name": "Anthropic: Claude Sonnet 5.5", "tools": True},
    {"id": "openai/gpt-6.2-codex", "name": "OpenAI: GPT-6.2 Codex", "tools": True},
    {"id": "qwen/qwen3-coder", "name": "Qwen: Qwen3 Coder", "tools": True},
]

OPUS = {"id": "opus", "name": "Opus 5.5"}
SONNET = {"id": "sonnet", "name": "Sonnet 5.5"}


class World:
    def __init__(self, tmp_path: Path):
        self.tmp_path = tmp_path
        self.project = tmp_path / "project"
        self.project.mkdir()
        self.clock = Clock()
        self.claude_ok = True
        self.chatgpt = False
        self.gemini = False
        self.opencode = True
        self.codex_models = [
            {"id": "gpt-6.2-codex", "name": "GPT-6.2 Codex", "line": ""},
            {"id": "gpt-6.2-mini", "name": "GPT-6.2 Mini", "line": ""},
        ]
        self.engines: list[FakeEngine] = []
        # reactions put a note behind a session's first message: test_reactions.py has them on
        self.cfg = CodohConfig(app_dir=tmp_path / "codoh_app", agent_reactions=False)
        self.codoh = self.make_manager()

    def make_manager(self) -> CodohManager:
        def make(kind):
            def factory(exe, folder, on_event, **settings):
                eng = FakeEngine(kind, folder, on_event, **settings)
                self.engines.append(eng)
                return eng

            return factory

        mgr = CodohManager(
            self.cfg,
            find_code=lambda p="": (self.tmp_path / "claude.exe") if self.claude_ok else None,
            make_claude=make("claude"),
            make_codex=make("codex"),
            codex=FakeCodex(self),
            make_agy=make("antigravity"),
            agy=FakeAgy(self),
            make_opencode=make("opencode"),
            opencode=FakeOpenCode(self),
            openrouter_models=lambda: list(OPENROUTER_MODELS),
            probe=lambda exe, folder: {"models": [OPUS, SONNET], "plan": "Pro"},
            git_module=git,
            clock_fn=self.clock,
        )
        # Keep unit tests deterministic and offline unless a test wires a fake AI callback.
        mgr.ask_ai = None
        mgr.plan_with_ai = None
        mgr.claude_models = [OPUS, SONNET]
        return mgr

    def new_chat(self, **kwargs) -> str:
        res = self.codoh.new_chat(str(self.project), **kwargs)
        assert res["ok"], res
        return res["chat"]["id"]


def items_of(codoh: CodohManager, chat_id: str, kind: str | None = None) -> list[dict]:
    got = codoh.chat(chat_id, since=0, look=False)["items"]
    return [i for i in got if kind is None or i.get("kind") == kind]


@pytest.fixture(name="world")
def codoh_world(tmp_path: Path):
    health.clear_all()
    usage.clear_all()
    w = World(tmp_path)
    yield w
    w.codoh.close_all()
    health.clear_all()
    usage.clear_all()
