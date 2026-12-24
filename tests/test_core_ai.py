"""Unit tests for abdoh_core.ai: SessionRunner, oneshot AI fallback, and accounts helpers."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from abdoh_core.ai import accounts, chain_util, health, oneshot, openrouter_api
from abdoh_core.ai.runner import (
    CLOUD,
    LOCAL,
    ExecutionTarget,
    LocalSessionRunner,
    RunnerError,
    SessionRunner,
    UnsupportedTargetError,
)


def _fake_agent(name: str):
    calls: list[dict] = []

    def make(exe, folder, on_event, **kwargs):
        rec = {"agent": name, "exe": exe, "folder": folder, "on_event": on_event, **kwargs}
        calls.append(rec)
        return SimpleNamespace(agent=name, started=rec)

    return make, calls


# ----- ExecutionTarget & SessionRunner -----


def test_execution_target_round_trip(tmp_path):
    target = ExecutionTarget(
        kind=LOCAL,
        folder=tmp_path,
        branch="main",
        remote_repo="https://example.com/repo.git",
        worktree="wt-1",
    )
    restored = ExecutionTarget.from_dict(target.to_dict())
    assert restored == target
    assert ExecutionTarget.from_dict(None) == ExecutionTarget()


def test_local_session_runner_supports_local_and_rejects_cloud(tmp_path):
    runner = LocalSessionRunner(app_dir=tmp_path)
    assert isinstance(runner, SessionRunner)

    local = ExecutionTarget(kind=LOCAL, folder=tmp_path)
    cloud = ExecutionTarget(kind=CLOUD, remote_repo="https://github.com/org/repo")

    assert runner.supports("claude", local) is True
    assert runner.supports("codex", local) is True
    assert runner.supports("antigravity", local) is True
    assert runner.supports("opencode", local) is True
    assert runner.supports("unknown_agent", local) is False

    # Cloud targets are cleanly rejected by LocalSessionRunner
    assert runner.supports("claude", cloud) is False
    assert runner.supports("codex", cloud) is False

    with pytest.raises(UnsupportedTargetError, match="cloud"):
        runner.start("claude", "claude", "opus", cloud, "ask", "", "", None, lambda e: None)


def test_local_session_runner_starts_local_and_openrouter_agents(tmp_path):
    make_claude, claude_calls = _fake_agent("claude")
    make_codex, codex_calls = _fake_agent("codex")
    make_agy, agy_calls = _fake_agent("antigravity")
    make_oc, oc_calls = _fake_agent("opencode")

    runner = LocalSessionRunner(
        app_dir=tmp_path,
        claude_exe=lambda: tmp_path / "claude.exe",
        codex_exe=lambda: tmp_path / "codex.exe",
        agy_exe=lambda: tmp_path / "agy.cmd",
        opencode_exe=lambda: tmp_path / "opencode.exe",
        openrouter_key="sk-or-test-key",
        make_claude=make_claude,
        make_codex=make_codex,
        make_agy=make_agy,
        make_opencode=make_oc,
    )
    target = ExecutionTarget(kind=LOCAL, folder=tmp_path)

    c_agent = runner.start("claude", "claude", "sonnet", target, "auto", "high", "sess-1", None)
    assert c_agent.agent == "claude"
    assert claude_calls[-1]["model"] == "sonnet"
    assert claude_calls[-1]["mode"] == "auto"
    assert claude_calls[-1]["effort"] == "high"
    assert claude_calls[-1]["session_id"] == "sess-1"

    # OpenRouter routed to Claude injects ANTHROPIC_BASE_URL + key in extra_env
    runner.start("claude", "openrouter", "anthropic/claude-sonnet", target)
    assert claude_calls[-1]["extra_env"]["ANTHROPIC_BASE_URL"] == "https://openrouter.ai/api"
    assert claude_calls[-1]["extra_env"]["ANTHROPIC_AUTH_TOKEN"] == "sk-or-test-key"

    # Codex + Antigravity + OpenCode
    runner.start("codex", "chatgpt", "gpt-5", target)
    assert codex_calls[-1]["model"] == "gpt-5"

    runner.start("antigravity", "gemini", "gemini-pro", target)
    assert agy_calls[-1]["model"] == "gemini-pro"

    runner.start("opencode", "openrouter", "openrouter/qwen/qwen3", target)
    assert oc_calls[-1]["key"] == "sk-or-test-key"
    assert oc_calls[-1]["app_dir"] == tmp_path

    # Missing folder fails with RunnerError
    with pytest.raises(RunnerError, match="folder"):
        runner.start("claude", "claude", "", ExecutionTarget(kind=LOCAL, folder=None))


# ----- oneshot.ask_once -----


def test_oneshot_tries_preferred_orchestrator_first_and_falls_back(tmp_path):
    cfg = SimpleNamespace(
        app_dir=tmp_path,
        ai_order=["code", "openrouter", "api"],
        fallback=True,
        orchestrator_account="",
        orchestrator_model="",
    )
    tried: list[tuple[str, str]] = []

    def fake_openrouter(c, prompt, model, timeout):
        tried.append(("openrouter", model))
        return "preferred-answer"

    def fake_code(c, prompt, model, timeout):
        tried.append(("code", model))
        return "code-answer"

    providers = {
        health.OPENROUTER: fake_openrouter,
        health.CODE: fake_code,
    }
    ans = oneshot.ask_once(
        cfg,
        "Summarize this",
        seconds=5.0,
        preferred=("openrouter", "openai/gpt-5-mini"),
        providers=providers,
    )
    assert ans == "preferred-answer"
    assert tried == [("openrouter", "openai/gpt-5-mini")]


def test_oneshot_skips_resting_accounts_and_falls_back(tmp_path):
    cfg = SimpleNamespace(
        app_dir=tmp_path,
        ai_order=["code", "openrouter", "api"],
        fallback=True,
    )
    health.failed(health.CODE, "limit", "limit reached", until=9e12)
    tried: list[str] = []

    def fail_or(c, prompt, model, timeout):
        tried.append("openrouter")
        raise RuntimeError("boom")

    def ok_api(c, prompt, model, timeout):
        tried.append("api")
        return "  fallback-ok  "

    providers = {
        health.CODE: lambda *a: tried.append("code") or "should-not-run",
        health.OPENROUTER: fail_or,
        health.API: ok_api,
    }
    assert (
        oneshot.ask_once(cfg, "Name this chat", seconds=5.0, providers=providers) == "fallback-ok"
    )
    assert tried == ["openrouter", "api"]


def test_oneshot_respects_timeout_and_returns_empty_when_none_connected(tmp_path):
    cfg = SimpleNamespace(
        app_dir=tmp_path,
        ai_order=["code", "openrouter"],
        fallback=True,
        openrouter_api_key="",
        anthropic_api_key="",
        gemini_api_key="",
    )

    # Strict timeout: advancing fake clock past deadline aborts immediately
    clock_val = [100.0]

    def fake_monotonic():
        return clock_val[0]

    def slow_provider(c, prompt, model, timeout):
        clock_val[0] += 10.0  # exceeded 2.0s budget
        return "too-late"

    second_called = []
    providers = {
        health.CODE: slow_provider,
        health.OPENROUTER: lambda *a: second_called.append(True) or "late",
    }
    got = oneshot.ask_once(
        cfg, "Plan steps", seconds=2.0, providers=providers, monotonic=fake_monotonic
    )
    assert got == ""
    assert second_called == []

    # No connected accounts -> cleanly returns "" without raising
    empty_providers = {acc: (lambda *a: "") for acc in health.ACCOUNTS}
    assert oneshot.ask_once(cfg, "Hello", seconds=5.0, providers=empty_providers) == ""
    assert oneshot.ask_once(cfg, "   ", seconds=5.0, providers=empty_providers) == ""


def test_oneshot_respects_fallback_disabled(tmp_path):
    cfg = SimpleNamespace(
        app_dir=tmp_path,
        ai_order=["code", "openrouter"],
        fallback=False,
    )
    tried: list[str] = []
    providers = {
        health.CODE: lambda *a: tried.append("code") or "",
        health.OPENROUTER: lambda *a: tried.append("openrouter") or "backup",
    }
    assert oneshot.ask_once(cfg, "Hi", seconds=5.0, providers=providers) == ""
    assert tried == ["code"]


@pytest.fixture
def agy(tmp_path, monkeypatch):
    """A fake `agy acp` behind the real AcpAgent, as the Gemini plan of an app folder."""
    from abdoh_core.ai.agents import acp, agy_setup
    from tests.test_codoh_antigravity import FakeAgy

    fake = FakeAgy(lambda server, params: server.say("Fix the login"))
    real = acp.AcpAgent
    monkeypatch.setattr(
        acp, "AcpAgent", lambda *args, **kwargs: real(*args, popen=fake.popen, **kwargs)
    )
    exe = tmp_path / "agy.exe"
    exe.write_bytes(b"")
    setup = agy_setup.AgySetup(tmp_path, find=lambda: exe)
    monkeypatch.setattr(agy_setup, "shared", lambda app_dir: setup)
    return fake


def test_the_gemini_plan_answers_a_helper_prompt(tmp_path, agy):
    """It called AcpAgent in a way AcpAgent doesn't have, so it never answered: only a fake
    of the whole provider was tested."""
    cfg = SimpleNamespace(app_dir=tmp_path, gemini_model="")
    assert oneshot._ask_gemini(cfg, "Name this chat", "gemini-3.8-flash-high", 5.0) == (
        "Fix the login"
    )
    assert agy.asked("session/prompt")[0]["prompt"] == [{"type": "text", "text": "Name this chat"}]
    assert agy.asked("session/set_model")[0]["modelId"] == "gemini-3.8-flash-high"
    assert Path(agy.proc.kwargs["cwd"]).is_relative_to(tmp_path)  # an empty folder of the app's
    assert agy.proc.returncode is not None  # and it's closed again


def test_a_helper_prompt_may_not_use_tools(tmp_path, agy):
    outcomes = []

    def prompt(server, params):
        outcomes.append(server.ask(3, {"toolCallId": "t1", "kind": "execute", "title": "dir"}))
        server.say("Done")

    agy.on_prompt = prompt
    cfg = SimpleNamespace(app_dir=tmp_path)
    assert oneshot._ask_gemini(cfg, "Name this chat", "", 5.0) == "Done"
    assert outcomes == [{"outcome": "cancelled"}]


def test_a_used_up_gemini_plan_rests_and_the_next_ai_answers(tmp_path, agy):
    from tests.test_codoh_antigravity import USED_UP

    agy.on_prompt = lambda server, params: server.say(USED_UP)
    cfg = SimpleNamespace(app_dir=tmp_path, ai_order=["gemini", "api"], fallback=True)
    providers = {health.GEMINI: oneshot._ask_gemini, health.API: lambda *a: "Fix the login"}
    assert oneshot.ask_once(cfg, "Name this chat", 5.0, providers=providers) == "Fix the login"
    problem = health.resting(health.GEMINI)
    assert problem["kind"] == "limit" and problem["resets_at"] > 0
    asked = len(agy.asked("session/prompt"))
    assert oneshot.ask_once(cfg, "And this one", 5.0, providers=providers) == "Fix the login"
    assert len(agy.asked("session/prompt")) == asked  # it isn't asked again until it resets


# ----- accounts.py & openrouter_api.py & chain_util.py -----


def test_accounts_summary_and_key_helpers(tmp_path, monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    env_path = tmp_path / ".env"

    # Bad prefixes raise AccountSetupError
    with pytest.raises(accounts.AccountSetupError, match="sk-ant-"):
        accounts.save_anthropic_key(env_path, "sk-or-wrong", check=lambda k: True)
    with pytest.raises(accounts.AccountSetupError, match="sk-or-"):
        accounts.save_openrouter_key(env_path, "sk-ant-wrong", check=lambda k: True)
    with pytest.raises(accounts.AccountSetupError, match="Gemini API key"):
        accounts.save_gemini_key(env_path, "sk-ant-wrong", check=lambda k: True)

    # Rejected key raises AccountSetupError and does not write
    with pytest.raises(accounts.AccountSetupError, match="rejected"):
        accounts.save_openrouter_key(env_path, "sk-or-rejected", check=lambda k: False)
    assert not env_path.exists()

    # Valid keys save cleanly and clear health problems
    health.failed(health.OPENROUTER, "key", "bad key")
    note = accounts.save_openrouter_key(env_path, "sk-or-good-123", check=lambda k: True)
    assert note == ""
    assert health.of(health.OPENROUTER) is None

    # Offline check returns a non-empty note but still saves the key
    def offline(k):
        raise RuntimeError("no network")

    note = accounts.save_anthropic_key(env_path, "sk-ant-offline-1", check=offline)
    assert "saved" in note.lower()

    fake_codex = SimpleNamespace(status=lambda: {"state": "ready", "version": "1.0"})
    fake_agy = SimpleNamespace(status=lambda: {"state": "missing"})

    summary = accounts.accounts_summary(
        tmp_path,
        find_claude=lambda _p: tmp_path / "claude.exe",
        claude_auth=lambda _e: {
            "loggedIn": True,
            "subscriptionType": "max",
            "authMethod": "claude.ai",
        },
        codex=fake_codex,
        agy=fake_agy,
    )
    assert summary[health.CODE]["ready"] is True
    assert summary[health.CODE]["plan"] == "max"
    assert summary[health.CHATGPT]["ready"] is True
    assert summary[health.GEMINI]["ready"] is False
    assert summary[health.API]["ready"] is True
    assert summary[health.API]["source"] == "file"
    assert summary[health.OPENROUTER]["ready"] is True
    assert summary[health.GEMINI_KEY]["ready"] is False


@pytest.mark.real_key_checks
def test_openrouter_credits_and_chain_util():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/key"):
            return httpx.Response(200, json={"data": {"limit_remaining": 4.25}})
        return httpx.Response(403, json={})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    left = accounts.openrouter_credits("sk-or-credit-test", http=http, fresh=True)
    assert left == pytest.approx(4.25)
    assert openrouter_api.known_credit("sk-or-credit-test") == pytest.approx(4.25)

    assert "credit" in chain_util.why(health.OPENROUTER, chain_util.CREDIT)
    assert "limit" in chain_util.why(health.CODE, chain_util.LIMIT)


def test_abdoh_claude_has_zero_imports_from_abdoh_codoh():
    claude_root = Path(__file__).resolve().parents[1] / "src" / "abdoh" / "claude"
    offenders: list[tuple[str, str]] = []
    for py in sorted(claude_root.rglob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "abdoh.codoh" or node.module.startswith("abdoh.codoh."):
                    offenders.append((str(py), node.module))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "abdoh.codoh" or alias.name.startswith("abdoh.codoh."):
                        offenders.append((str(py), alias.name))
    assert offenders == [], f"abdoh.claude must not import abdoh.codoh: {offenders}"
