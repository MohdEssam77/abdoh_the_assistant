"""Boundary, OrchestratorBrain, and ExecutionTarget/SessionRunner tests for codoh.engine."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from abdoh_core.ai import health, oneshot
from abdoh_core.ai.runner import CLOUD, LOCAL, ExecutionTarget, LocalSessionRunner
from codoh.config import CodohConfig
from codoh.engine.manager import CodohManager
from codoh.engine.orchestrator import OrchestratorBrain
from tests.codoh._helpers import codoh_world  # noqa: F401

SRC_CODOH = Path(__file__).resolve().parents[2] / "src" / "codoh"


def test_src_codoh_has_zero_abdoh_imports():
    """Strict Epic 22 package boundary: src/codoh/ may import abdoh_core, NEVER abdoh."""
    offenders: list[tuple[str, str]] = []
    for py_file in sorted(SRC_CODOH.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "abdoh" or alias.name.startswith("abdoh."):
                        offenders.append((str(py_file.relative_to(SRC_CODOH)), alias.name))
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "abdoh" or node.module.startswith("abdoh."):
                    offenders.append((str(py_file.relative_to(SRC_CODOH)), node.module))
    assert offenders == [], f"Forbidden abdoh imports inside src/codoh/: {offenders}"


def test_orchestrator_prefers_configured_account_and_model(tmp_path: Path):
    cfg = CodohConfig(
        app_dir=tmp_path,
        orchestrator_account="openrouter",
        orchestrator_model="openai/gpt-5-mini",
        ai_order=["code", "openrouter"],
    )
    seen: list[tuple[str, str]] = []

    def fake_ask(c, prompt, seconds=18.0, preferred=None):
        seen.append(preferred)
        return "Short chat title"

    brain = OrchestratorBrain(
        cfg,
        active_model=lambda: ("claude", "opus"),
        ask_fn=fake_ask,
    )
    assert brain.preferred() == ("openrouter", "openai/gpt-5-mini")
    assert brain.ask_ai("Name this chat") == "Short chat title"
    assert brain.plan_with_ai("Plan these steps") == "Short chat title"
    assert seen == [("openrouter", "openai/gpt-5-mini"), ("openrouter", "openai/gpt-5-mini")]


def test_orchestrator_uses_active_chat_model_when_unset(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, orchestrator_account="", orchestrator_model="")
    brain = OrchestratorBrain(cfg, active_model=lambda: ("claude", "opus"))
    # "claude" normalizes to health account ID "code"
    assert brain.preferred() == (health.CODE, "opus")

    brain_none = OrchestratorBrain(cfg, active_model=lambda: None)
    assert brain_none.preferred() is None


def test_short_helper_prompts_use_claudes_fast_model_unless_one_was_picked(tmp_path: Path):
    seen = []

    def fake_ask(c, prompt, seconds=18.0, preferred=None):
        seen.append(preferred)
        return "ok"

    cfg = CodohConfig(app_dir=tmp_path, orchestrator_account="", orchestrator_model="")
    brain = OrchestratorBrain(cfg, active_model=lambda: ("claude", "opus"), ask_fn=fake_ask)
    brain.ask_ai("Which route?")
    brain.plan_with_ai("Plan it")  # planning keeps the chat's model
    assert seen == [(health.CODE, "haiku"), (health.CODE, "opus")]

    picked = CodohConfig(app_dir=tmp_path, orchestrator_account="code", orchestrator_model="opus")
    OrchestratorBrain(picked, ask_fn=fake_ask).ask_ai("Which route?")
    assert seen[-1] == (health.CODE, "opus")


def test_orchestrator_falls_back_when_preferred_account_is_resting(tmp_path: Path):
    now = 1_000_000.0
    cfg = CodohConfig(
        app_dir=tmp_path,
        orchestrator_account="openrouter",
        orchestrator_model="openai/gpt-5",
        ai_order=["openrouter", "code", "api"],
        fallback=True,
    )
    health.failed(health.OPENROUTER, "limit", "Limit reached", until=now + 600, now=lambda: now)

    tried: list[tuple[str, str]] = []
    providers = {
        health.OPENROUTER: lambda c, p, m, t: (tried.append(("openrouter", m)), "should-skip")[1],
        health.CODE: lambda c, p, m, t: (tried.append(("code", m)), "fallback-answer")[1],
        health.API: lambda c, p, m, t: (tried.append(("api", m)), "api-answer")[1],
    }

    brain = OrchestratorBrain(
        cfg,
        ask_fn=lambda c, p, seconds=18.0, preferred=None: oneshot.ask_once(
            c,
            p,
            seconds=seconds,
            preferred=preferred,
            providers=providers,
            now=lambda: now,
        ),
    )
    assert brain.ask_ai("Write a commit message") == "fallback-answer"
    assert tried == [("code", "")]


def test_orchestrator_respects_fallback_disabled(tmp_path: Path):
    now = 1_000_000.0
    cfg = CodohConfig(
        app_dir=tmp_path,
        orchestrator_account="openrouter",
        orchestrator_model="openai/gpt-5",
        ai_order=["openrouter", "code"],
        fallback=False,
    )
    health.failed(health.OPENROUTER, "limit", "Limit reached", until=now + 600, now=lambda: now)

    tried: list[str] = []
    providers = {
        health.OPENROUTER: lambda c, p, m, t: (tried.append("openrouter"), "nope")[1],
        health.CODE: lambda c, p, m, t: (tried.append("code"), "should-not-run")[1],
    }
    brain = OrchestratorBrain(
        cfg,
        ask_fn=lambda c, p, seconds=18.0, preferred=None: oneshot.ask_once(
            c,
            p,
            seconds=seconds,
            preferred=preferred,
            providers=providers,
            now=lambda: now,
        ),
    )
    assert brain.ask_ai("Hello") == ""
    assert tried == []


def test_codoh_manager_wires_orchestrator_by_default(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path)
    mgr = CodohManager(cfg)
    assert isinstance(mgr.orchestrator, OrchestratorBrain)
    assert mgr.ask_ai == mgr.orchestrator.ask_ai
    assert mgr.plan_with_ai == mgr.orchestrator.plan_with_ai
    assert isinstance(mgr.runner, LocalSessionRunner)
    mgr.close_all()


def test_execution_target_stored_on_chat_and_cloud_target_rejected_by_local_runner(world):
    chat_id = world.new_chat()
    chat = world.codoh._chat(chat_id)
    assert chat is not None
    assert chat.target.kind == LOCAL
    assert chat.target.folder == world.project
    assert chat.data["target"]["kind"] == LOCAL

    # Cloud target is cleanly rejected by LocalSessionRunner without crashing.
    cloud_target = ExecutionTarget(kind=CLOUD, remote_repo="org/repo", branch="main")
    cloud_res = world.codoh.new_chat(str(world.project), target=cloud_target)
    assert cloud_res["ok"]
    cloud_chat = world.codoh._chat(cloud_res["chat"]["id"])
    assert cloud_chat.target.kind == CLOUD
    with pytest.raises(RuntimeError, match="does not support"):
        world.codoh._agent(cloud_chat)


def test_custom_session_runner_pluggable_into_codoh_manager(tmp_path: Path):
    project = tmp_path / "repo"
    project.mkdir()
    started: list[tuple[str, str, ExecutionTarget]] = []

    class FakeCloudRunner:
        kind = CLOUD

        def supports(self, agent: str, target: ExecutionTarget) -> bool:
            return target.kind == CLOUD

        def start(
            self,
            agent,
            account,
            model,
            target,
            mode,
            effort,
            session_id,
            extra_env,
            on_event,
        ):
            started.append((agent, account, target))

            class _Proc:
                def __init__(self):
                    self.agent = agent
                    self.sent = []
                    self.last_used = 0.0

                def send(self, text):
                    self.sent.append(text)
                    on_event({"type": "text", "delta": "Cloud reply!"})
                    on_event({"type": "done"})

                def alive(self):
                    return True

                def close(self):
                    pass

            return _Proc()

    cfg = CodohConfig(app_dir=tmp_path / "app")
    mgr = CodohManager(cfg, runner=FakeCloudRunner())
    mgr.ask_ai = None
    mgr.plan_with_ai = None
    cloud_target = ExecutionTarget(kind=CLOUD, remote_repo="owner/demo", branch="feat/x")
    res = mgr.new_chat(str(project), account="claude", target=cloud_target)
    assert res["ok"]
    cid = res["chat"]["id"]
    sent = mgr.send(cid, "check build")
    assert sent["ok"]
    assert len(started) == 1
    assert started[0][2].remote_repo == "owner/demo"
    snap = mgr.chat(cid, since=0, look=False)
    assert any(i.get("text") == "Cloud reply!" for i in snap["items"])
    mgr.close_all()


def test_geminis_models_are_listed_once_with_their_efforts(world):
    """Antigravity's "(Low)"/"(High)" models show as one model with an effort to pick."""
    world.gemini = True
    world.codoh.agy.models = lambda: [
        {"id": "neon-low", "name": "Gemini Neon (Low)", "line": ""},
        {"id": "neon-high", "name": "Gemini Neon (High)", "line": ""},
    ]
    gemini = next(g for g in world.codoh.models()["accounts"] if g["account"] == "gemini")
    assert [m["name"] for m in gemini["models"]] == ["Gemini Neon"]
    assert gemini["models"][0]["efforts"] == ["low", "high"]
    chat = world.new_chat()
    assert world.codoh.configure(chat, {"effort": "minimal"})["ok"]  # a Codex effort too
