"""Where a chat's agent runs: on this computer, in the cloud, or wherever Codoh judges best.

`local` and `cloud` are the user's own choice; `auto` lets Codoh decide for each chat. Cloud runs
only when a cloud runner is connected, so everything falls back to this computer with a plain
sentence saying so, never to a silent failure. The decision is a quick rule (no AI call), so
it costs no time.
"""

from __future__ import annotations

import re

from abdoh_core.ai.runner import CLOUD, LOCAL, ExecutionTarget

CHOICES = ("local", "cloud", "auto")
DEFAULT = "local"

# Work that can go on without you: a long job, many files, or "leave it running".
LONG_JOB = re.compile(
    r"\b(refactor|migrate|migration|rewrite|upgrade|port (it|this)|every|all (the )?(files|tests|"
    r"pages)|whole (repo|project|codebase)|overnight|in the background|"
    r"while i'?m (away|out|asleep))\b",
    re.I,
)
NOT_CONNECTED = "Cloud isn't connected yet, so this ran on your computer."


def choice(value, default: str = DEFAULT) -> str:
    value = str(value or "").strip().lower()
    return value if value in CHOICES else (default if default in CHOICES else DEFAULT)


def cloud_ready(runner, agent: str = "claude") -> bool:
    """Is a cloud runner connected that can run `agent`?"""
    try:
        return bool(runner.supports(agent, ExecutionTarget(kind=CLOUD)))
    except Exception:
        return False


def suggest(text: str, chat: dict, ready: bool) -> dict | None:
    """A hint for a prompt that would suit the cloud: {"where": "cloud", "reason": ...}."""
    if not ready or choice(chat.get("where")) == "cloud":
        return None
    if LONG_JOB.search(str(text or "")) and chat.get("folder"):
        return {
            "where": CLOUD,
            "reason": "A long job like this can run in the cloud while you work.",
        }
    return None


def decide(where: str, text: str, chat: dict, ready: bool) -> tuple[str, str]:
    """(local or cloud, why). Cloud is only chosen when it is connected."""
    where = choice(where)
    if where == LOCAL:
        return LOCAL, ""
    if not ready:
        return LOCAL, NOT_CONNECTED if where == CLOUD else ""
    if where == CLOUD:
        return CLOUD, ""
    hint = suggest(text, {**chat, "where": "auto"}, ready)
    return (CLOUD, hint["reason"]) if hint else (LOCAL, "")
