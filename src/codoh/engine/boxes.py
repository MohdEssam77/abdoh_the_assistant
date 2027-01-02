"""Reply here: talking about one part of an answer in a small box right below it
(ABDOH_EPIC_28.md, story 390). The chat itself doesn't get longer and the work goes on.

A box is an item of the chat, kept in its file: {"kind": "thread", "parent": the answer, "quote":
the part ("": the whole answer), "spot": which paragraph, "talk": [{"who": "user" or "agent",
"text", "at", "state"}], "told": how much of the talk the agent at work knows, "gone": deleted}.

The chat's own agent answers, as on a call: a copy of its session (box_agent.py), one for all boxes
of a chat, started when something is sent and closed after three quiet minutes. It reads but
changes nothing. Where there's nothing to copy, the quick side answer does it (side.py). The agent
at work hears of a box in one line with the next message (`note`).
"""

from __future__ import annotations

import re

from codoh.engine import side

OPS = ("do", "moved", "delete", "undelete")
ID = re.compile(r"[0-9a-f-]{8,40}")  # the page makes it: its box is there before the first answer
QUOTE_CHARS = 1500
FAILED = "I couldn't answer that here. Ask the agent in the chat instead?"


def clip(text: str, chars: int) -> str:
    text = " ".join(str(text or "").split())
    return f"{text[: chars - 1].rstrip()}…" if len(text) > chars else text


def names_of(entry: dict) -> str:
    """(attached: a.png, b.txt), or "" """
    names = ", ".join(str(a.get("name") or "a file") for a in entry.get("attachments") or [])
    return f" (attached: {names})" if names else ""


def said_in(talk: list[dict], chars: int = 1500) -> list[tuple[str, str]]:
    """(who, words) of what was asked and answered; one still being written isn't there."""
    return [(t["who"], str(t.get("text")).strip()[:chars] + names_of(t)) for t in talk
            if t.get("text") and t.get("state", "done") == "done"]  # fmt: skip


def about(box: dict, chars: int = QUOTE_CHARS) -> str:
    quote = clip(box.get("quote"), chars)
    if quote:
        return f"this part of your answer: «{quote}»"
    return (
        "this chat as a whole (in the Side panel)"
        if not box.get("parent")
        else ("one of your answers as a whole")
    )


def quick(box: dict, at: int) -> str:
    """The question for the quick side answer (side.py): it hasn't the copy's memory."""
    lines = [f"It's about this part of the agent's answer: «{clip(box.get('quote'), QUOTE_CHARS)}»"
             ] if box.get("quote") else []  # fmt: skip
    if before := said_in(box["talk"][:at]):
        lines.append("Said about it before: " + " ".join(
            f"{'The user' if w == 'user' else 'You'}: «{t}»" for w, t in before))  # fmt: skip
    entry = box["talk"][at]
    question = entry.get("text", "")
    if names := names_of(entry):  # this AI has no tools to look at them
        question += f"{names}. You can't see what's attached: say so if it matters."
    return "\n".join([*lines, question])


# ----- what the agent at work gets to know -----


def answered(box: dict) -> int:
    """How much of its talk is over: up to its last answer."""
    done = [n for n, t in enumerate(box["talk"]) if t["who"] == "agent" and t["state"] == "done"]
    return done[-1] + 1 if done else 0


def news(items: list[dict]) -> list[dict]:
    """The boxes with an answer since the agent last heard of them."""
    return [i for i in items if i.get("kind") == "thread" and not i.get("gone")
            and answered(i) > int(i.get("told") or 0)]  # fmt: skip


def line(box: dict) -> str:
    """One box in one line: the last thing asked there, and its answer."""
    said = said_in(box["talk"])
    asked = next((t for w, t in reversed(said) if w == "user"), "")
    told = next((t for w, t in reversed(said) if w == "agent"), "")
    if box.get("quote"):
        where = f"About «{clip(box.get('quote'), 80)}»"
    elif not box.get("parent"):
        where = "On the side"
    else:
        where = "About an answer"
    more = sum(1 for w, _ in said if w == "user") - 1
    return (f"- {where} they asked «{clip(asked, 200)}» and were told: "
            f"«{clip(told, side.NEXT_TURN_CHARS)}»{f' ({more} more before it)' if more > 0 else ''}"
            )  # fmt: skip


def note(found: list[dict]) -> str:
    if not found:
        return ""
    lines = "\n".join(line(box) for box in found)
    return (
        "\n\n(Meanwhile the user talked with a copy of you in boxes below your answers; just so "
        f"you know:\n{lines})"
    )


def attachments_of(box: dict) -> list[dict]:
    """All unique attachments from the user's turns in `box`, in order (for 'Do this')."""
    seen: set[str] = set()
    found: list[dict] = []
    for entry in box.get("talk") or []:
        if entry.get("who") != "user":
            continue
        for att in entry.get("attachments") or []:
            if not isinstance(att, dict):
                continue
            key = str(att.get("id") or att.get("path") or att.get("name") or "")
            if key and key not in seen:
                seen.add(key)
                found.append(dict(att))
    return found


def task(box: dict) -> str:
    """Do this: the box as a message to the agent at work, with the part it's about."""
    quoted = "\n".join(f"> {row}" for row in str(box.get("quote") or "")[:QUOTE_CHARS].splitlines())
    talk = "\n".join(f"{'Me' if w == 'user' else 'You'}: {t}" for w, t in said_in(box["talk"]))
    return f"{quoted}\n\nDo this, as we said on the side:\n{talk}".strip()


def restarted(box: dict) -> None:
    """After a restart: what was still being written wasn't finished; a deleted one is emptied."""
    if box.get("gone"):
        box["talk"] = []
    for entry in box["talk"]:
        if entry.get("state") == "thinking":
            entry["state"] = "failed"
            entry["text"] = entry.get("text") or "That answer was cut short."


def of(items: list[dict], kept: list[dict]) -> list[dict]:
    """The boxes in `items` that belong to answers in `kept`."""
    ids = {i["id"] for i in kept}
    return [i for i in items if i.get("kind") == "thread" and i.get("parent") in ids
            and i["id"] not in ids]  # fmt: skip
