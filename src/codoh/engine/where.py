"""Where a chat's agent runs: on this computer, in the cloud, or wherever Codoh judges best.

`local` and `cloud` are the user's own choice. `auto` is judged for each request: a quick rule,
then, for a longer one the rule doesn't know, the orchestrator AI when it's on. What can't run in
the cloud runs here, with a sentence saying why (codoh/engine/cloud.py does the running).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable

from abdoh_core.ai.runner import CLOUD, LOCAL
from codoh.engine import replies

log = logging.getLogger(__name__)

CHOICES = ("local", "cloud", "auto")
DEFAULT = "local"
ASK_SECONDS = 6.0
ASK_CHARS = 80  # a shorter request is a quick one

# Work that can go on without you: a long job, many files, or "leave it running".
LONG_JOB = re.compile(
    r"\b(migrate|migration|rewrite (the|all|every|this)|port (it|this|the \w+) to|"
    r"refactor (the|all|every|this) (whole|entire|app|project|codebase|repo\w*|files|pages)|"
    r"(every|all) (of )?(the )?(files?|tests?|pages?|modules?|components?|screens?)|"
    r"(whole|entire) (repo\w*|project|codebase|app)|overnight|in the background|"
    r"while i'?m (away|out|asleep))\b",
    re.I,
)
# Work that needs this computer.
NEEDS_HERE = re.compile(
    r"\b(my (screen|computer|laptop|phone|desktop)|on this computer|localhost|screenshot|"
    r"(run|start|open) (it|the app|the server|the browser)|commit|push|merge)\b",
    re.I,
)
REASON = "This looks like a long job: in the cloud it goes on without your computer."


def choice(value, default: str = DEFAULT) -> str:
    value = str(value or "").strip().lower()
    return value if value in CHOICES else (default if default in CHOICES else DEFAULT)


def judge(text: str, ask: Callable[[str, float], str] | None = None) -> tuple[str, str]:
    """(local or cloud, why) for a request."""
    text = str(text or "").replace("’", "'")
    own = replies.own_words(text)
    if NEEDS_HERE.search(own):
        return LOCAL, ""
    if LONG_JOB.search(own):
        return CLOUD, REASON
    if ask is None or len(own) < ASK_CHARS:
        return LOCAL, ""
    try:
        said = str(ask(_prompt(replies.short(text)), ASK_SECONDS) or "").strip().upper()
    except Exception:
        log.debug("Codoh: the orchestrator didn't judge where to run", exc_info=True)
        return LOCAL, ""
    return (CLOUD, REASON) if said.startswith("CLOUD") else (LOCAL, "")


def _prompt(text: str) -> str:
    return (
        "A coding agent gets the request below. Should it work on the user's computer, or in the "
        "cloud on a copy of the project? CLOUD: a long job over many files that needs nothing "
        "from the user meanwhile. LOCAL: a quick change, a question, anything that needs the "
        "user's computer, running app or answers. Say one word, CLOUD or LOCAL.\n\n"
        f"Request: {text[:3000]}"
    )
