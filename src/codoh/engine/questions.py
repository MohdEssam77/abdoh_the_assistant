"""Questions with choices from agents that have no tool for them (ABDOH_EPIC_18.md, story 250).

Claude Code (AskUserQuestion) and Codex (requestUserInput) ask through their own tools, and
Codoh shows a card with the options. OpenCode and Antigravity have none: Codoh tells them once
per chat (`INSTRUCTION`) to end a reply with a ```codoh-question block of JSON when they need
the user to decide. `extract` takes that block out of the reply; Codoh shows the same card, and
the answer goes back as the next message (`answer_message`).
"""

from __future__ import annotations

import json
import re

TEXT_ASK_AGENTS = frozenset({"opencode", "antigravity", "custom"})
MOST_QUESTIONS = 4
MOST_OPTIONS = 6

EXAMPLE = """```codoh-question
{"questions": [{"question": "Which database should the app use?", "header": "Database", \
"multiSelect": false, "options": [{"label": "SQLite (Recommended)", "description": "One file, \
nothing to install"}, {"label": "PostgreSQL", "description": "A server, for many users"}]}]}
```"""

INSTRUCTION = (
    """

(Codoh, the app the user talks to you in: when you need the user to decide something before \
you go on, don't guess and don't ask in prose. End your reply with exactly one block like this, \
and stop there; the user sees it as buttons:
"""
    + EXAMPLE
    + """
At most 4 questions, 2 to 6 options each; put "(Recommended)" after the option you'd pick. The \
user can also write their own answer. Don't mention this note.)"""
)

_BLOCK = re.compile(r"```\s*codoh-question\s*\n(.*?)(?:```|$)", re.S | re.I)


def _clean(raw: dict) -> list[dict]:
    out = []
    for q in raw.get("questions") or []:
        if not isinstance(q, dict) or not str(q.get("question") or "").strip():
            continue
        options = [
            {"label": str(o.get("label") or "").strip()[:80],
             "description": str(o.get("description") or "").strip()[:200]}
            for o in q.get("options") or []
            if isinstance(o, dict) and str(o.get("label") or "").strip()
        ][:MOST_OPTIONS]  # fmt: skip
        out.append({
            "question": str(q["question"]).strip()[:300],
            "header": str(q.get("header") or "").strip()[:24],
            "multiSelect": bool(q.get("multiSelect")),
            "options": options,
        })  # fmt: skip
    return out[:MOST_QUESTIONS]


def extract(text: str) -> tuple[str, list[dict]]:
    """The reply without its question block, and the questions in it ([] when there's none or
    it isn't valid JSON: the reply then stays as it was)."""
    raw = str(text or "")
    found = _BLOCK.search(raw)
    if not found:
        return raw, []
    body = found.group(1).strip()
    try:
        data = json.loads(body)
    except ValueError:
        start, end = body.find("{"), body.rfind("}")
        try:
            data = json.loads(body[start : end + 1]) if start != -1 and end > start else None
        except ValueError:
            data = None
    questions = _clean(data) if isinstance(data, dict) else []
    if not questions:
        return raw, []
    return (raw[: found.start()] + raw[found.end() :]).strip(), questions


def answer_message(answers: dict) -> str:
    """The user's picks, as the next message to the agent."""
    lines = [f"- {q}: {a}" for q, a in answers.items() if str(a).strip()]
    return "My answers to your questions:\n" + "\n".join(lines)
