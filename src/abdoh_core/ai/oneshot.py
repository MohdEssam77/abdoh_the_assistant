"""App-independent stateless one-shot AI prompt runner.

Used by Codoh's orchestrator and helper tasks (chat naming, commit messages, message triage,
side answers, spoken summaries, and multi-agent step planning) without depending on Abdoh's
daemon brain.
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from abdoh_core.ai import health, openrouter_api
from abdoh_core.proc import NO_WINDOW, child_env, find_claude_code

log = logging.getLogger(__name__)

DEFAULT_ANTHROPIC_MODEL = "claude-haiku-4-5-20251001"
DEFAULT_GEMINI_KEY_MODEL = "gemini-flash-latest"
GEMINI_OPENAI_API = "https://generativelanguage.googleapis.com/v1beta/openai"
MAX_TOKENS = 1024

_ACCOUNT_ALIASES = {
    "claude": health.CODE,
    "code": health.CODE,
    "chatgpt": health.CHATGPT,
    "codex": health.CHATGPT,
    "gemini": health.GEMINI,
    "antigravity": health.GEMINI,
    "api": health.API,
    "anthropic": health.API,
    "openrouter": health.OPENROUTER,
    "gemini_key": health.GEMINI_KEY,
}


def normalize_account(account: str | None) -> str:
    """Map agent/display account aliases (e.g. 'claude', 'codex') to health account IDs."""
    return _ACCOUNT_ALIASES.get(str(account or "").strip().lower(), "")


def _cfg_order(cfg: Any) -> list[str]:
    claude = getattr(cfg, "claude", None)
    raw = getattr(cfg, "ai_order", None)
    if raw is None and claude is not None:
        raw = getattr(claude, "order", None)
    if not raw:
        return list(health.ACCOUNTS)
    seen: list[str] = []
    for item in raw:
        norm = normalize_account(item)
        if norm and norm not in seen:
            seen.append(norm)
    for acc in health.ACCOUNTS:
        if acc not in seen:
            seen.append(acc)
    return seen


def _cfg_fallback(cfg: Any) -> bool:
    if hasattr(cfg, "fallback"):
        return bool(cfg.fallback)
    claude = getattr(cfg, "claude", None)
    if claude is not None and hasattr(claude, "fallback"):
        return bool(claude.fallback)
    return True


def _cfg_code_path(cfg: Any) -> str:
    if hasattr(cfg, "code_path"):
        return str(cfg.code_path or "")
    claude = getattr(cfg, "claude", None)
    if claude is not None and hasattr(claude, "code_path"):
        return str(claude.code_path or "")
    return ""


def _cfg_model(cfg: Any, account: str) -> str:
    claude = getattr(cfg, "claude", None)
    if account == health.OPENROUTER:
        val = getattr(cfg, "openrouter_model", "") or (
            getattr(claude, "openrouter_model", "") if claude is not None else ""
        )
        return str(val or openrouter_api.DEFAULT_MODEL).strip()
    if account == health.API:
        val = getattr(cfg, "anthropic_model", "") or (
            getattr(claude, "model", "") if claude is not None else ""
        )
        return str(val or DEFAULT_ANTHROPIC_MODEL).strip()
    if account == health.GEMINI_KEY:
        val = getattr(cfg, "gemini_key_model", "") or (
            getattr(claude, "gemini_key_model", "") if claude is not None else ""
        )
        return str(val or DEFAULT_GEMINI_KEY_MODEL).strip()
    if account == health.CHATGPT:
        val = getattr(cfg, "chatgpt_model", "") or (
            getattr(claude, "chatgpt_model", "") if claude is not None else ""
        )
        return str(val or "").strip()
    if account == health.GEMINI:
        val = getattr(cfg, "gemini_model", "") or (
            getattr(claude, "gemini_model", "") if claude is not None else ""
        )
        return str(val or "").strip()
    return ""


def _cfg_preferred(cfg: Any) -> tuple[str, str] | None:
    acc = normalize_account(getattr(cfg, "orchestrator_account", ""))
    model = str(getattr(cfg, "orchestrator_model", "") or "").strip()
    if acc:
        return (acc, model)
    return None


LEAN = ("--tools", "", "--strict-mcp-config", "--disable-slash-commands")


def _ask_code(cfg: Any, prompt: str, model: str, timeout: float) -> str:
    exe = find_claude_code(_cfg_code_path(cfg))
    if not exe:
        return ""
    # A one-shot answer needs no tools, MCP servers (the claude.ai connectors), skills or the
    # project's CLAUDE.md and hooks: skipping them starts it about a second sooner (2.7 s -> 1.7 s).
    args = [str(exe), "-p", "--no-session-persistence", "--output-format", "text", *LEAN]
    if model:
        args.extend(["--model", model])
    proc = subprocess.run(
        args,
        input=prompt,
        cwd=tempfile.gettempdir(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=child_env(),
        creationflags=NO_WINDOW,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _ask_openrouter(cfg: Any, prompt: str, model: str, timeout: float) -> str:
    key = str(getattr(cfg, "openrouter_api_key", "") or "").strip()
    if not key:
        return ""
    import httpx

    chosen = model or _cfg_model(cfg, health.OPENROUTER)
    headers = {"Authorization": f"Bearer {key}", **openrouter_api.APP_HEADERS}
    body = {
        "model": chosen,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.post(f"{openrouter_api.API}/chat/completions", json=body, headers=headers)
    if r.status_code != 200:
        return ""
    data = r.json()
    choices = data.get("choices") or []
    if not choices:
        return ""
    content = (choices[0].get("message") or {}).get("content") or ""
    return str(content).strip()


def _ask_api(cfg: Any, prompt: str, model: str, timeout: float) -> str:
    key = str(getattr(cfg, "anthropic_api_key", "") or "").strip()
    if not key:
        return ""
    import anthropic

    chosen = model or _cfg_model(cfg, health.API)
    client = anthropic.Anthropic(api_key=key, timeout=timeout)
    resp = client.messages.create(
        model=chosen,
        max_tokens=MAX_TOKENS,
        messages=[{"role": "user", "content": prompt}],
    )
    parts = [
        getattr(b, "text", "") for b in (resp.content or []) if getattr(b, "type", "") == "text"
    ]
    return "".join(parts).strip()


def _ask_gemini_key(cfg: Any, prompt: str, model: str, timeout: float) -> str:
    key = str(getattr(cfg, "gemini_api_key", "") or "").strip()
    if not key:
        return ""
    import httpx

    chosen = model or _cfg_model(cfg, health.GEMINI_KEY)
    headers = {"Authorization": f"Bearer {key}"}
    body = {
        "model": chosen,
        "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": prompt}],
    }
    with httpx.Client(timeout=timeout) as client:
        r = client.post(f"{GEMINI_OPENAI_API}/chat/completions", json=body, headers=headers)
    if r.status_code != 200:
        return ""
    data = r.json()
    choices = data.get("choices") or []
    if not choices:
        return ""
    content = (choices[0].get("message") or {}).get("content") or ""
    return str(content).strip()


def _ask_chatgpt(cfg: Any, prompt: str, model: str, timeout: float) -> str:
    app_dir = getattr(cfg, "app_dir", None)
    if app_dir is None:
        return ""
    from abdoh_core.ai.agents import codex_setup

    exe = codex_setup.shared(Path(app_dir)).exe()
    if exe is None:
        return ""
    args = [str(exe), "exec", "--skip-git-repo-check"]
    chosen = model or _cfg_model(cfg, health.CHATGPT)
    if chosen:
        args.extend(["-m", chosen])
    args.append("-")
    proc = subprocess.run(
        args,
        input=prompt,
        cwd=tempfile.gettempdir(),  # not the app's own folder: Codex reads its AGENTS.md
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=child_env(),
        creationflags=NO_WINDOW,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _ask_gemini(cfg: Any, prompt: str, model: str, timeout: float) -> str:
    """The Gemini plan, through Antigravity (ACP): a session of its own in an empty folder,
    where nothing it asks to use is allowed."""
    app_dir = getattr(cfg, "app_dir", None)
    if app_dir is None:
        return ""
    from abdoh_core.ai.agents import agy_setup
    from abdoh_core.ai.agents.acp import (
        AcpAgent,
        config_option,
        current_model,
        said_used_up,
        text_of,
    )

    setup = agy_setup.shared(Path(app_dir))
    exe = setup.exe()
    if exe is None:
        return ""
    deadline = time.monotonic() + timeout
    left = lambda: max(0.1, deadline - time.monotonic())  # noqa: E731
    folder = setup.folder / "chat"
    folder.mkdir(parents=True, exist_ok=True)
    chunks: list[str] = []
    holder: list[AcpAgent] = []

    def on_update(session_id: str, update: dict) -> None:
        if update.get("sessionUpdate") == "agent_message_chunk":
            chunks.append(text_of(update.get("content")))

    def refuse(request_id, params) -> None:  # a one-shot answer needs no tools
        if holder:
            holder[0].choose(request_id, None)

    agent = AcpAgent(
        [str(exe), "acp"], folder, agy_setup.plan_env(), on_update, refuse, name="agy-oneshot"
    )
    holder.append(agent)
    try:
        agent.hello(left())
        session = agent.new_session(folder, left())
        session_id = str(session.get("sessionId") or "")
        chosen = model or _cfg_model(cfg, health.GEMINI)
        if chosen and chosen != current_model(session):
            option = config_option(session, "model")
            if session.get("models") or option is None:
                agent.set_model(session_id, chosen)
            else:
                agent.set_option(session_id, option["id"], chosen)
        agent.prompt(session_id, [{"type": "text", "text": prompt}], left())
    finally:
        agent.close()
    text = "".join(chunks).strip()
    resets = said_used_up(text)
    if resets is not None:  # not an answer: the plan rests, and the next AI is asked
        until = health.rest_until("limit", resets)
        health.failed(health.GEMINI, "limit", text, until, resets_at=resets)
        return ""
    return text


_PROVIDERS: dict[str, Callable[[Any, str, str, float], str]] = {
    health.CODE: _ask_code,
    health.OPENROUTER: _ask_openrouter,
    health.API: _ask_api,
    health.GEMINI_KEY: _ask_gemini_key,
    health.CHATGPT: _ask_chatgpt,
    health.GEMINI: _ask_gemini,
}


def _candidates(
    cfg: Any,
    preferred: tuple[str, str] | None,
    *,
    now: Callable[[], float] = time.time,
) -> list[tuple[str, str]]:
    """Ordered list of (account, model) candidates, respecting preferred, fallback, and health."""
    pref = preferred if preferred is not None else _cfg_preferred(cfg)
    fallback = _cfg_fallback(cfg)
    raw: list[tuple[str, str]] = []
    if pref and pref[0]:
        acc = normalize_account(pref[0])
        if acc:
            raw.append((acc, str(pref[1] or "").strip()))
    if fallback or not raw:
        for acc in _cfg_order(cfg):
            if not any(a == acc for a, _ in raw):
                raw.append((acc, _cfg_model(cfg, acc)))
    if not fallback:
        raw = raw[:1]
    return [(acc, model) for acc, model in raw if not health.resting(acc, now=now)]


# The cheapest model of each account, for a quick judgment (ask_quick).
QUICK_MODELS = {
    health.CODE: "haiku",
    health.API: DEFAULT_ANTHROPIC_MODEL,
    health.GEMINI_KEY: DEFAULT_GEMINI_KEY_MODEL,
}


def ask_quick(cfg: Any, prompt: str, seconds: float = 8.0, account: str = "") -> str:
    """One short answer from the cheapest model of the user's first AI that can answer (or of
    `account`), e.g. whether "send it bro" means yes; '' when none can."""
    first = normalize_account(account)
    if not first:
        order = _candidates(cfg, None)
        if not order:
            return ""
        first = order[0][0]
    model = QUICK_MODELS.get(first) or _cfg_model(cfg, first)
    return ask_once(cfg, prompt, seconds, (first, model))


def ask_once(
    cfg: Any,
    prompt: str,
    seconds: float = 18.0,
    preferred: tuple[str, str] | None = None,
    *,
    providers: dict[str, Callable[[Any, str, str, float], str]] | None = None,
    now: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
) -> str:
    """Run a single stateless AI turn and return the stripped text answer, or '' on failure.

    Tries `preferred=(account, model)` first (or `cfg.orchestrator_account`/`orchestrator_model`
    if present), then falls back along the configured account order skipping accounts currently
    resting in `abdoh_core.ai.health` when fallback is enabled. Enforces `seconds` as a hard
    overall timeout budget and never raises.
    """
    text = str(prompt or "").strip()
    if not text or seconds <= 0:
        return ""
    table = _PROVIDERS if providers is None else providers
    deadline = monotonic() + float(seconds)
    for account, model in _candidates(cfg, preferred, now=now):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        runner = table.get(account)
        if runner is None:
            continue
        try:
            answer = runner(cfg, text, model, remaining)
        except Exception:
            log.debug("oneshot(%s) failed", account, exc_info=True)
            continue
        if monotonic() > deadline:
            # Guard against a slow fake/provider that ignored timeout and exceeded budget.
            return ""
        cleaned = str(answer or "").strip()
        if cleaned:
            return cleaned
    return ""
