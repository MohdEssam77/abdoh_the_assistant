"""How much of each plan is used, as the AIs themselves say it (story 293).

Claude Code sends a `rate_limit_event` with every reply: how much of its 5-hour and weekly
windows is used and when each resets. Codex sends `account/rateLimits/updated` (and answers
`account/rateLimits/read`). Antigravity answers `agy usage --json` (story 305): a weekly and
a 5-hour limit for each group of models, at no cost. All are kept here, in memory, for the
app's one process, so Codoh's Usage panel shows the latest without asking anyone. Nothing here
reads a sign-in's files.

A window: {"key": "five_hour", "label": "5-hour", "used": 0.42 (or None: not said),
"resets_at": <epoch seconds, or 0>, "status": "allowed" | "warning" | "rejected"}.
"""

from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

_lock = threading.Lock()
_seen: dict[str, dict] = {}  # account -> {"windows": [...], "at": epoch seconds}

# Claude's windows, as its rate_limit_event names them
CLAUDE_WINDOWS = {
    "five_hour": "5-hour", "seven_day": "Weekly", "seven_day_opus": "Weekly (Opus)",
    "seven_day_sonnet": "Weekly (Sonnet)", "overage": "Extra usage",
}  # fmt: skip
_STATUS = {"allowed": "allowed", "allowed_warning": "warning", "rejected": "rejected"}


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _label(minutes: float | None) -> str:
    if not minutes:
        return "Limit"
    if round(minutes) == 300:
        return "5-hour"
    if round(minutes) == 10080:
        return "Weekly"
    if minutes % 1440 == 0:
        return f"{int(minutes // 1440)}-day"
    if minutes % 60 == 0:
        return f"{int(minutes // 60)}-hour"
    return f"{int(minutes)}-minute"


def claude_windows(info: dict) -> list[dict]:
    """The windows in Claude Code's rate_limit_info: each of `unifiedWindows` (used and reset),
    else the one it's about (`rateLimitType`), with its status only."""
    if not isinstance(info, dict):
        return []
    out = []
    for key, window in (info.get("unifiedWindows") or {}).items():
        if not isinstance(window, dict):
            continue
        used = _number(window.get("utilization"))
        out.append({
            "key": str(key), "label": CLAUDE_WINDOWS.get(key, str(key).replace("_", " ")),
            "used": None if used is None else max(0.0, min(1.0, used)),
            "resets_at": _number(window.get("resetsAt")) or 0.0,
            "status": _STATUS.get(str(window.get("status") or ""), "allowed"),
        })  # fmt: skip
    if not out and info.get("rateLimitType"):
        key = str(info["rateLimitType"])
        used = _number(info.get("utilization"))
        out.append({
            "key": key, "label": CLAUDE_WINDOWS.get(key, key.replace("_", " ")),
            "used": None if used is None else max(0.0, min(1.0, used)),
            "resets_at": _number(info.get("resetsAt")) or 0.0,
            "status": _STATUS.get(str(info.get("status") or ""), "allowed"),
        })  # fmt: skip
    order = list(CLAUDE_WINDOWS)
    out.sort(key=lambda w: order.index(w["key"]) if w["key"] in order else 99)
    return out


def codex_windows(limits: dict) -> list[dict]:
    """Codex's rate limits ({"primary": {usedPercent, windowDurationMins, resetsAt}, ...})."""
    if not isinstance(limits, dict):
        return []
    out = []
    for key in ("primary", "secondary"):
        window = limits.get(key)
        if not isinstance(window, dict):
            continue
        used = _number(window.get("usedPercent"))
        used = None if used is None else max(0.0, min(1.0, used / 100))
        out.append({
            "key": key, "label": _label(_number(window.get("windowDurationMins"))), "used": used,
            "resets_at": _number(window.get("resetsAt")) or 0.0,
            "status": "rejected" if used is not None and used >= 1 else "allowed",
        })  # fmt: skip
    return out


def note(account: str, windows: list[dict], now=time.time) -> None:
    """What `account` said about its usage just now (windows it left out are kept)."""
    if not account or not windows:
        return
    with _lock:
        known = {w["key"]: w for w in (_seen.get(account) or {}).get("windows", [])}
        for w in windows:
            known[w["key"]] = dict(w)
        _seen[account] = {"windows": list(known.values()), "at": now()}


def note_claude(info: dict, now=time.time) -> None:
    note("claude", claude_windows(info), now)


def note_codex(limits: dict, now=time.time) -> None:
    note("chatgpt", codex_windows(limits), now)


def seen(account: str) -> dict | None:
    """The latest `account` said: {"windows": [...], "at": ...}, or None."""
    with _lock:
        found = _seen.get(account)
        return (
            {"windows": [dict(w) for w in found["windows"]], "at": found["at"]} if found else None
        )


def clear_all() -> None:
    with _lock:
        _seen.clear()


def top(cards: list[dict]) -> dict | None:
    """The window closest to its limit across the plans: {"account", "name", "label", "used"}."""
    best = None
    for card in cards:
        for w in card.get("windows") or []:
            if w.get("used") is None:
                continue
            if best is None or w["used"] > best["used"]:
                best = {"account": card["account"], "name": card["name"], "label": w["label"],
                        "used": w["used"]}  # fmt: skip
    return best


# ----- Antigravity: `agy usage --json` (story 305) -----

AGY_SECONDS = 60  # its first run starts Antigravity's server: well over 15 s at times
AGY_WINDOWS = {"weekly": "Weekly", "5h": "5-hour", "five_hour": "5-hour", "daily": "Daily"}


def _when(text) -> float:
    """An ISO time ("2026-12-22T23:41:45Z") as epoch seconds, 0 when there's none."""
    from datetime import datetime

    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def antigravity_windows(answer: dict) -> list[dict]:
    """The windows in `agy usage --json`'s answer: one per bucket of each model group, labelled
    "Gemini models · Weekly". A bucket Antigravity says doesn't apply now (`disabled`) is kept,
    marked so, with its reason."""
    data = ((answer or {}).get("command") or {}).get("data") or {}
    windows = []
    for group in data.get("groups") or []:
        name = str(group.get("name") or "Models").strip()
        short = f"{name[:-7]} models" if name.endswith(" Models") else name  # "Gemini models"
        for bucket in group.get("buckets") or []:
            left = _number(bucket.get("remaining_fraction"))
            kind = str(bucket.get("window") or "")
            label = AGY_WINDOWS.get(kind) or str(bucket.get("name") or kind or "Limit")
            off = bool(bucket.get("disabled"))
            used = None if left is None else min(1.0, max(0.0, 1.0 - left))
            full = used is not None and used >= 1
            windows.append({
                "key": str(bucket.get("id") or f"{name}-{kind}"), "label": f"{short} · {label}",
                "used": None if off else used, "resets_at": _when(bucket.get("reset_time")),
                "status": "off" if off else "rejected" if full else "allowed",
                "note": str(bucket.get("description") or "") if off else "",
            })  # fmt: skip
    return windows


def ask_antigravity(exe: Path, run=subprocess.run) -> bool:
    """Ask Antigravity's CLI how much of each limit is left (`agy usage --json`: instant, no
    quota used; not `agy -p "/usage"`, which goes to the model). True when it said."""
    from abdoh_core.ai.agents.agy_setup import plan_env

    try:
        done = run([str(exe), "usage", "--json"], capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=AGY_SECONDS, env=plan_env(),
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("Usage: couldn't ask Antigravity: %s", e)
        return False
    answer = None
    for line in reversed((done.stdout or "").strip().splitlines()):
        if line.lstrip().startswith("{"):
            try:
                answer = json.loads(line)
                break
            except ValueError:
                continue
    windows = antigravity_windows(answer or {})
    if not windows:
        log.info("Usage: Antigravity said nothing usable (%s)", (done.stdout or "")[:200])
        return False
    note("gemini", windows)
    return True


# ----- asking Claude Code (when nothing came lately) -----

CLAUDE_PING = "Reply with: ok"


def ping_claude(exe: Path, run=subprocess.run, folder: Path | None = None) -> bool:
    """One tiny Haiku reply, only to read the rate_limit_event that comes with it (Claude Code
    has no headless way to ask for usage alone). True when it said."""
    import tempfile

    from abdoh_core.proc import child_env

    args = [str(exe), "-p", CLAUDE_PING, "--model", "haiku", "--output-format", "stream-json",
            "--verbose", "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
            "--no-session-persistence"]  # fmt: skip
    try:
        done = run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=60, cwd=str(folder or tempfile.gettempdir()), env=child_env(),
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("Usage: couldn't ask Claude Code: %s", e)
        return False
    found = False
    for line in (done.stdout or "").splitlines():
        if '"rate_limit_event"' not in line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "rate_limit_event":
            note_claude(event.get("rate_limit_info") or {})
            found = True
    return found
