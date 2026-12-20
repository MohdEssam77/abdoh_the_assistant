"""Questions answered on the side while Codoh works (ABDOH_EPIC_17.md, story 240).

First tier: one AI call with the chat so far, what the agent does now, and its recent tool
cards and diffs. When that's not enough (the answer needs the code), it says NEED_CODE and
the manager starts a read-only helper (Plan only) that reads the project and answers.
"""

from __future__ import annotations

import re

NEED_CODE = "NEED_CODE"
AI_SECONDS = 25.0
HELPER_SECONDS = 150.0
RECENT_TOOLS = 8
DIFF_CHARS = 1500
NEXT_TURN_CHARS = 220
LINE_CHARS = 700
FAILED = "I couldn't answer that on the side. Ask the agent instead?"
READ_ONLY = "You're a read-only helper: don't change anything. Read and answer only."

HELPER_PROMPT = """(You are a read-only helper. Another agent is working on this project right \
now; don't change any file, and don't run anything that changes things. Read what you need, \
then answer the user's question briefly and plainly.)

The question: {question}"""


def lines(items: list[dict], chars: int = 6000) -> str:
    """The chat so far, as short lines (the newest kept)."""
    out: list[str] = []
    for item in items:
        kind = item.get("kind")
        text = " ".join(str(item.get("text") or "").split())[:LINE_CHARS]
        if kind == "user" and text:
            out.append(f"User: {text}")
        elif kind == "assistant" and text:
            out.append(f"Agent: {text}")
        elif kind == "side" and text:
            out.append(f"(Side answer: {text})")
        elif kind == "tool":
            out.append(f"[{item.get('kind_of', 'tool')}: {item.get('title', '')}]")
    kept, total = [], 0
    for line in reversed(out):
        total += len(line) + 1
        if total > chars:
            break
        kept.append(line)
    return "\n".join(reversed(kept))


def recent(items: list[dict]) -> str:
    """The latest tool cards, with the newest diff, as lines."""
    found: list[str] = []
    diff = ""
    for item in reversed(items):
        if item.get("kind") != "tool":
            continue
        if len(found) >= RECENT_TOOLS:
            break
        found.append(f"- {item.get('kind_of', 'tool')}: {item.get('title', '')}".rstrip())
        if not diff and item.get("diff"):
            diff = str(item["diff"])[:DIFF_CHARS]
    text = "\n".join(reversed(found))
    if diff:
        text += f"\n\nThe latest change:\n{diff}"
    return text


def prompt(chat_lines: str, status: str, tools: str, question: str) -> str:
    return (
        "You answer a question on the side while a coding agent works. Don't disturb it; "
        "answer from what you see here. Be brief (a few sentences, Markdown is fine).\n"
        f"If you can't answer without reading the project's code, answer exactly {NEED_CODE}.\n\n"
        f"The chat so far:\n{chat_lines[-6000:] or '(empty)'}\n\n"
        f"What the agent is doing now: {status or '(unknown)'}\n\n"
        f"Its recent steps:\n{tools or '(none)'}\n\n"
        f"The question: {question}"
    )


def needs_code(answer: str) -> bool:
    text = str(answer or "").strip()
    return not text or text.strip("`*. ").upper() == NEED_CODE


def first_tier(ask_ai, chat_lines: str, status: str, tools: str, question: str) -> str:
    """The quick answer, or NEED_CODE when the code is needed (or the AI isn't there)."""
    if ask_ai is None:
        return NEED_CODE
    try:
        answer = str(ask_ai(prompt(chat_lines, status, tools, question), AI_SECONDS) or "")
    except Exception:
        return NEED_CODE
    return NEED_CODE if needs_code(answer) else answer.strip()


def next_turn_line(question: str, answer: str) -> str:
    """One line for the agent's next normal turn, so a side question doesn't surprise it."""
    a = " ".join(str(answer or "").split())
    if len(a) > NEXT_TURN_CHARS:
        a = a[: NEXT_TURN_CHARS - 1] + "…"
    q = " ".join(str(question or "").split())[:200]
    return f"- The user asked «{q}» and was told: «{a}»"


def next_turn_note(lines: list[str]) -> str:
    if not lines:
        return ""
    return (
        "\n\n(While you worked, these questions were answered on the side; just so you know:\n"
        + "\n".join(lines)
        + ")"
    )


# What the read-only helper may do when its agent asks (Antigravity asks even to list files,
# story 240): read and search, and shell commands that only look. Anything else is refused.
CHANGES = re.compile(r"edit|write|delete|remove|move|rename|create|replace|patch|notebook", re.I)
SHELLS = ("bash", "shell", "command", "terminal", "powershell", "run")
LOOKERS = {
    "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type", "select-string",
    "sls", "rg", "grep", "findstr", "head", "tail", "wc", "pwd", "get-location", "tree",
    "echo", "write-output", "select-object", "sort-object", "measure-object", "where-object",
    "format-table", "format-list", "out-string", "test-path", "resolve-path", "get-item", "gi",
}  # fmt: skip
GIT_LOOKS = {"status", "log", "show", "diff", "ls-files", "rev-parse", "blame", "grep"}
UNSAFE = re.compile(r">|`|\$\(|::|\.\w+\(|\binvoke-|\biex\b|-delete\b|-exec\b", re.I)


def looks_only(command: str) -> bool:
    """A shell command that only reads: every piece is a known looker, nothing is written."""
    text = str(command or "").strip()
    if not text or UNSAFE.search(text):
        return False
    for piece in re.split(r"[;|&\n{}]+", text):
        words = piece.split()
        if not words or words[0].startswith("$"):
            continue  # a filter's "$_.Name -like ..." inside { }
        first = words[0].lower().strip("'\"")
        if first == "git":
            if len(words) < 2 or words[1].lower() not in GIT_LOOKS:
                return False
        elif first not in LOOKERS:
            return False
    return True


def may_do(tool: str, data: dict | None) -> bool:
    """Whether the read-only helper says yes to what its agent asks."""
    name = str(tool or "").lower()
    data = data if isinstance(data, dict) else {}
    if any(s in name for s in SHELLS):
        return looks_only(data.get("command") or data.get("cmd") or "")
    return not CHANGES.search(name)
