"""How each AI account did last: the AI card's status ("Limit reached until 8 PM", "Key
rejected") and, for Automatic, which accounts rest for a while (abdoh/claude/chain.py).

Kept in memory only (a restart forgets it), for the app's one process: the window and the
daemon share it. A success clears an account's problem; a changed key or a new sign-in too.
"""

import threading
import time

# The AI accounts, in the order the AI card lists them.
CODE, CHATGPT, GEMINI, API, OPENROUTER, GEMINI_KEY = (
    "code", "chatgpt", "gemini", "api", "openrouter", "gemini_key"
)  # fmt: skip
ACCOUNTS = (CODE, CHATGPT, GEMINI, API, OPENROUTER, GEMINI_KEY)
NAMES = {
    CODE: "your Claude account", CHATGPT: "your ChatGPT plan", GEMINI: "your Gemini plan",
    API: "your Claude API key", OPENROUTER: "OpenRouter", GEMINI_KEY: "your Gemini API key",
}  # fmt: skip

_lock = threading.Lock()
_problems: dict[str, dict] = {}


def failed(account: str, kind: str, message: str, until: float = 0.0, now=time.time) -> None:
    """`account` failed (`kind`: limit, credit, key, ...); `until`: when it may work again (0:
    unknown)."""
    if not account:
        return
    with _lock:
        _problems[account] = {"kind": kind or "", "message": str(message), "until": float(until),
                              "at": now()}  # fmt: skip


def worked(account: str) -> None:
    """`account` answered: whatever went wrong before is over."""
    with _lock:
        _problems.pop(account, None)


forget = worked  # a new key or sign-in: start fresh


def of(account: str, now=time.time) -> dict | None:
    """The account's latest problem, or None. One whose `until` has passed is over."""
    with _lock:
        problem = _problems.get(account)
        if problem and problem["until"] and now() >= problem["until"]:
            _problems.pop(account, None)
            return None
        return dict(problem) if problem else None


def snapshot(now=time.time) -> dict[str, dict]:
    """Every account's problem (for the AI card), without the ones that are over."""
    return {a: p for a in list(_problems) if (p := of(a, now)) is not None}


def clear_all() -> None:
    with _lock:
        _problems.clear()
