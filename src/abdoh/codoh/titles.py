"""Names for Codoh's chats (ABDOH_EPIC_17.md, story 235): an instant one from the first message
(`quick`), then a short, specific one from Abdoh's AI (`prompt` asks, `clean` keeps it tidy)."""

from __future__ import annotations

import re

MAX_CHARS = 48
MAX_WORDS = 6

_GREETING = re.compile(
    r"^(?:hi|hey|hello|yo|hiya|ok(?:ay)?|so|well|alright|"
    r"good (?:morning|evening|afternoon))\b[\s,!.:-]*",
    re.I,
)
_POLITE = re.compile(
    r"^(?:(?:can|could|would|will) you(?: please)?|please|pls|i want you to|i need you to|"
    r"i'?d like you to|help me(?: to)?|let'?s)\b[\s,]*",
    re.I,
)
_MENTION = re.compile(r"(?<!\S)@\S+")
_PATH = re.compile(r"(?<!\S)(?:[A-Za-z]:)?[\w.~-]*[\\/][\w.\\/~-]+")
_VAGUE = {
    "hi", "hey", "hello", "continue", "go", "go on", "go ahead", "next", "yes", "ok", "okay",
    "do it", "look at this", "check this", "fix it", "help", "again", "try again", "same",
    "thanks", "what's this", "what is this",
}  # fmt: skip


def quick(text: str) -> str:
    """The name shown at once: the first message without greetings, "please / can you", @
    tokens or whole paths (a path becomes its file name), cut at a word."""
    line = " ".join(str(text or "").split())
    line = _MENTION.sub("", line)
    line = _PATH.sub(lambda m: re.split(r"[\\/]", m.group(0).rstrip("\\/"))[-1], line)
    for _ in range(3):  # "Hi, can you please ..." loses each in turn
        line = _POLITE.sub("", _GREETING.sub("", line.strip()))
    line = " ".join(line.split()).strip(" ,.;:!?-")
    if not line:
        return " ".join(str(text or "").split())[:MAX_CHARS] or "New chat"
    if len(line) > MAX_CHARS:
        cut = line[:MAX_CHARS]
        line = cut.rsplit(" ", 1)[0] if " " in cut[MAX_CHARS // 2 :] else cut
        line = line.rstrip(" ,.;:-") + "…"
    return line[0].upper() + line[1:]


def vague(text: str) -> bool:
    """A first message that says too little to name the chat ("hi", "continue", "look at
    this", a few words): the name waits for the start of the answer."""
    words = re.findall(r"[\w']+", _MENTION.sub("", str(text or "")).lower())
    return len(words) < 4 or " ".join(words) in _VAGUE


def prompt(first: str, folder: str = "", answer: str = "") -> str:
    """What Abdoh's AI is asked: a name of a few words for a coding chat."""
    parts = [
        "Name this coding chat for a list of chats. Reply with the name only: 2 to 6 words, at "
        f"most {MAX_CHARS} characters, sentence case, in the language the user wrote in. Be "
        "specific about the task (for example: Fix numbered sub-lists in Codoh, Add dark mode "
        "to settings). No quotes, no emoji, no final period.",
    ]
    if folder:
        parts.append(f"Project folder: {folder}")
    parts.append(f"The user's first message:\n{str(first or '').strip()[:1500]}")
    if answer.strip():
        parts.append(f"The start of the agent's answer:\n{answer.strip()[:1200]}")
    return "\n\n".join(parts)


def clean(raw: str) -> str:
    """The AI's reply as a name, or "" when it isn't one: the first line, without labels,
    quotes, emoji, Markdown or a final period, at most 6 words and 48 characters."""
    lines = [ln.strip() for ln in str(raw or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    line = re.sub(r"^(?:title|name|chat name)\s*[:\-]\s*", "", lines[0], flags=re.I)
    line = re.sub(r"[*_`#>]+", "", line)
    line = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", line)
    line = line.strip().strip("\"'“”‘’«»").strip()
    line = line.rstrip(".!。").strip()
    words = line.split()
    if not words or not any(ch.isalnum() for ch in line):
        return ""
    line = " ".join(words[:MAX_WORDS])
    if len(line) > MAX_CHARS:
        line = line[:MAX_CHARS].rsplit(" ", 1)[0] or line[:MAX_CHARS]
    line = line.strip(" ,;:-")
    return line[0].upper() + line[1:] if line else ""
