"""The parts of an answer a message replies to, or of a file it's about (Reply and "Add to message"
on the page, abdoh_core/web/replies.js).

In the message they are lines that start with "> ", each part with what the user says about it
below. They aren't the user's words: a model's name, "then", "the whole project" or "commit" in
them isn't the user asking for that. So what Codoh reads a message for (the model it's for, steps,
where it runs, where it goes while Codoh works, @ files, a chat's name) it reads in the user's own
words only. The agent gets the whole message.
"""

from __future__ import annotations


def _parts(text: str) -> list[tuple[int, int]]:
    """Where the quoted parts are: (start, end) of their lines. A part starts the message or
    comes after an empty line, as Reply writes it."""
    found: list[tuple[int, int]] = []
    start, at, fresh = -1, 0, True
    for line in text.split("\n"):
        quoted = line.startswith(">")
        if start < 0 and quoted and fresh:
            start = at
        elif start >= 0 and not quoted:
            found.append((start, at))
            start = -1
        fresh = not line.strip()
        at += len(line) + 1
    if start >= 0:
        found.append((start, len(text)))
    return found


def own_words(text: str) -> str:
    """What the user wrote themselves; the whole message when it's nothing but quoted parts."""
    text = str(text or "")
    parts = _parts(text)
    if not parts:
        return text
    said, last = [], 0
    for start, end in parts:
        said.append(text[last:start])
        last = end
    said.append(text[last:])
    return "\n".join(words.strip() for words in said if words.strip()) or text


def blanked(text: str) -> str:
    """The message with its quoted parts blank, so every place in it stays the same."""
    text = str(text or "")
    for start, end in _parts(text):
        text = text[:start] + " " * (end - start) + text[end:]
    return text


def lead(text: str) -> tuple[str, str]:
    """(the quoted parts the message begins with, the rest): ("", text) without any."""
    text = str(text or "")
    cut = 0
    for start, end in _parts(text):
        if text[cut:start].strip():
            break
        cut = end
    return text[:cut], text[cut:]


def short(text: str, chars: int = 160) -> str:
    """The message with long quoted parts cut, so there's room for what the user said."""
    text = str(text or "")
    out, last = [], 0
    for start, end in _parts(text):
        part = text[start:end].rstrip("\n")
        out += [text[last:start], part if len(part) <= chars else part[:chars].rstrip() + "…", "\n"]
        last = end
    return "".join([*out, text[last:]])
