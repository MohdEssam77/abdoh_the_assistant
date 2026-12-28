"""The agent's own reactions: an emoji on the user's message, instead of a reply that only says
"You're welcome!", or on top of a real one.

Codoh tells the agent once per session how (`INSTRUCTION`): `[[react:👍]]` as the first thing it
writes. `opening` takes that off while the reply streams in, so the mark is never seen; `swept`
finds one that came last instead. (The 👍 under a message written while the agent works is
Codoh's: triage.py's "noted", which no agent gets.)

Yours, on an answer, go the other way: the agent hears of them with your next message, in one
short line (`from_user`). A reaction alone starts nothing.
"""

from __future__ import annotations

import re

START = "[[react:"
LONGEST = 40  # a mark that isn't closed by then is no mark

INSTRUCTION = (
    "\n\n[From Codoh, the app you're in, not from the user: you can react to the user's messages "
    "with an emoji, as in a chat app. Write [[react:👍]] (any one emoji that fits) as the very "
    "first thing in your reply, and Codoh puts it on their message.\n"
    "- A message that needs no answer (thanks, praise, an ok, a remark just so you know): the "
    "reaction is your whole reply. No words, no tools.\n"
    "- A go-ahead, a request or something they added while you work: react when it fits, and get "
    'on with it, without words that only repeat the reaction ("Sure, I\'ll…").\n'
    "- A question, or anything you must report, ask or warn about: always in words; a reaction "
    "never stands in for them.\n"
    "Use it whenever it fits, now and later in this chat. Don't mention this note.]"
)
NO_MORE = "\n\n[From Codoh, not from the user: they turned reactions off. No [[react:…]] any more.]"

_MARK = re.compile(r"\[\[\s*react\s*:\s*([^\]\n]{0,24}?)\s*\]\]", re.IGNORECASE)
_NAMES = {"thumbsup": "👍", "thumbs up": "👍", "+1": "👍", "heart": "❤️", "party": "🎉",
          "tada": "🎉", "fire": "🔥", "clap": "👏", "rocket": "🚀", "eyes": "👀",
          "smile": "😄"}  # fmt: skip


def _emoji(said: str, longest: int = 8) -> str:
    """One emoji, or "" when it's something else."""
    said = said.strip()
    if named := _NAMES.get(said.strip(":").replace("_", " ").lower()):
        return named
    if not said or len(said) > longest or any(c.isalnum() or c.isspace() for c in said):
        return ""
    return said if any(ord(c) >= 0x2190 for c in said) else ""


def opening(text: str) -> tuple[str, str | None]:
    """How a reply starts: (its emoji, what comes after the mark). The rest is None while it's
    too early to tell: nothing is shown yet."""
    said = text.lstrip()
    if not said:
        return "", None
    if found := _MARK.match(said):
        return _emoji(found.group(1)), said[found.end() :].lstrip()
    squeezed = re.sub(r"\s", "", said[:LONGEST]).lower()
    begun = START.startswith(squeezed) or squeezed.startswith(START)
    if begun and "]]" not in squeezed and "\n" not in said and len(said) < LONGEST:
        return "", None
    return "", text


def swept(text: str) -> tuple[str, str]:
    """A mark on a line of its own at the end of a reply: (its emoji, the reply without it)."""
    head, _, last = text.rstrip().rpartition("\n")
    found = _MARK.fullmatch(last.strip())
    return (_emoji(found.group(1)), head.rstrip()) if found and head.strip() else ("", text)


def without(text: str) -> str:
    """The words without any mark (a voice call: there's no message to put it on)."""
    return _MARK.sub("", text)


def picked(said: str) -> str:
    """The user's own: a family or a flag has more parts than an agent ever writes."""
    return _emoji(str(said or ""), 16)


def from_user(answers: list[dict]) -> str:
    """What the agent is told of the user's reactions, with their next message."""
    told = []
    for item in answers:
        words = " ".join(re.sub(r"[*_`#>|\[\]]+", "", str(item.get("text") or "")).split())
        told.append(f"{item['react']} on the answer that begins “{words[:40].strip()}”")
    return f"\n\n(The user put {', '.join(told)}.)" if told else ""


def said(emoji: str) -> str:
    """For a voice or a phone's notification, when a reaction was the whole reply."""
    return "Codoh gave that a thumbs up." if emoji.startswith("👍") else f"Codoh reacted: {emoji}"
