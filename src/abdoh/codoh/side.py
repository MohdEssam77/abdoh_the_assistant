"""Questions answered on the side while Codoh works (ABDOH_EPIC_17.md, story 240).

First tier: one AI call with the chat so far, what the agent does now, and its recent tool
cards and diffs. When that's not enough (the answer needs the code), it says NEED_CODE and
the manager starts a read-only helper (Plan only) that reads the project and answers.
"""

from __future__ import annotations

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
