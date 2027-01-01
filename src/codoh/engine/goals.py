"""/goal: the agent goes on by itself until the goal is reached, a few replies at most.

"/goal make the tests pass --verify "pytest -q" --max-turns 8". After each reply Codoh runs the
check (when there is one) and looks whether the agent says it's done; if not, it sends the next
message itself, with what the check said. It's over when the goal is reached, the replies are
used up, you press Stop, or a reply fails. The goal is kept with its chat.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from abdoh_core.proc import NO_WINDOW
from codoh.engine.project_config import _run_whole, _shell_args

USUAL_TURNS, MOST_TURNS = 5, 20
CHECK_SECONDS = 600
DONE = "[[goal:done]]"
_GOAL_RE = re.compile(r"^/goal(?:\s+(?P<body>.+))?$", re.I | re.S)
_TURNS_RE = re.compile(r"(?:^|\s)--(?:max-)?turns[ =](\d+)(?=\s|$)")
_VERIFY_RE = re.compile(r"(?:^|\s)--verify[ =](?:\"([^\"]+)\"|'([^']+)'|(\S+))(?=\s|$)")
_DONE_RE = re.compile(r"\s*\[\[goal:\s*done\]\]\s*", re.I)
TEACH = (
    "\n\n(This is a goal: work on it until it's fully reached, checking your own work. You get up "
    "to {most} replies for it; Codoh sends the next message itself.{check} When it's reached, "
    f"and only then, end your answer with {DONE})"
)
CHECKED = " After each reply Codoh runs `{verify}`; it has to succeed."


def parse(text: str) -> dict | None:
    """{objective, verify, max_turns} of a /goal message (objective "": only "/goal"), or None."""
    found = _GOAL_RE.match(str(text or "").strip())
    if not found:
        return None
    body = found.group("body") or ""
    turns, check = _TURNS_RE.search(body), _VERIFY_RE.search(body)
    for part in sorted(filter(None, (turns, check)), key=lambda m: -m.start()):
        body = body[: part.start()] + " " + body[part.end() :]
    return {
        "objective": " ".join(body.split()) if turns or check else body.strip(),
        "verify": next((g for g in check.groups() if g), "") if check else "",
        "max_turns": int(turns.group(1)) if turns else USUAL_TURNS,
    }


def new(objective: str, verify: str = "", max_turns: int = USUAL_TURNS) -> dict:
    most = max(1, min(MOST_TURNS, int(max_turns or USUAL_TURNS)))
    return {"objective": objective, "verify": verify.strip(), "max_turns": most, "turn": 1,
            "state": "active", "check": ""}  # fmt: skip


def going(goal: dict | None) -> bool:
    return bool(goal) and goal.get("state") in ("active", "checking")


def teach(goal: dict) -> str:
    check = CHECKED.format(verify=goal["verify"]) if goal["verify"] else ""
    return TEACH.format(most=goal["max_turns"], check=check)


def said_done(text: str) -> tuple[bool, str]:
    """Whether the answer says the goal is reached, and the answer without that mark."""
    left = _DONE_RE.sub(" ", text or "")
    return left != (text or ""), left.strip()


def check(goal: dict, folder: str | Path, runner=_run_whole) -> tuple[bool, str]:
    """Run the goal's check: whether it worked, and the end of what it said."""
    try:
        done = runner(_shell_args(goal["verify"]), cwd=str(folder), encoding="utf-8",
                      errors="replace", timeout=CHECK_SECONDS, env=dict(os.environ),
                      creationflags=NO_WINDOW)  # fmt: skip
    except subprocess.TimeoutExpired:
        return False, f"It took longer than {CHECK_SECONDS // 60} minutes, so Codoh stopped it."
    except OSError as e:
        return False, str(e)
    return done.returncode == 0, f"{done.stdout or ''}\n{done.stderr or ''}".strip()[-3000:]


def next_message(goal: dict, worked: bool | None, output: str) -> str:
    """What the agent hears after a reply that didn't reach the goal (`worked`: its check)."""
    top = f"Go on with the goal (reply {goal['turn']} of {goal['max_turns']}): {goal['objective']}"
    if worked is False:
        fence = "```" if "```" not in output else "~~~~"
        said = f"`{goal['verify']}` failed:\n{fence}\n{output or '(no output)'}\n{fence}"
        return f"{top}\n\n{said}"
    passed = f"`{goal['verify']}` succeeds now. " if worked else ""
    return f"{top}\n\n{passed}If it's fully reached, say so and end with {DONE}"
