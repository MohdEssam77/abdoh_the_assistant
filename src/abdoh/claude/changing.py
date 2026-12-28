"""What changes in Abdoh's instructions, apart from what stays the same (ABDOH_EPIC_28.md,
story 383).

A conversation that begins with the very same instructions as one an hour ago is read from the
AI's cache and costs next to nothing; one changed letter costs all of them again. So what changes
in a day (settings, memory, the user's modes and commands, notes) is marked where it's written:
`split` gives the instructions without it, the same to the letter all day, and those parts for
the conversation's first message. An AI that gets everything with each request still gets one
text: `whole`.
"""

import re

_START, _NEXT, _END = "\x02", "\x03", "\x04"
_PART = re.compile(
    f"{_START}([^{_NEXT}]*){_NEXT}([^{_NEXT}]*){_NEXT}([^{_NEXT}]*){_NEXT}([^{_END}]*){_END}"
)
HEAD = (
    "(Abdoh's notes for this conversation: part of your instructions, not said by the user. When "
    "something here changes, a later message says so.)"
)


def changing(title: str, text: str, *, apart: str | None = None, instead: str | None = None) -> str:
    """Mark `text` as something that changes. In the first message it's under `title`, as `apart`
    when it reads differently alone ("": left out there); `instead` is what stays in its place."""
    apart = text if apart is None else apart
    if instead is None:
        instead = f"\n(In Abdoh's notes, at the start of the conversation: {title}.)"
    parts = [re.sub(f"[{_START}{_NEXT}{_END}]", "", p) for p in (title, text, apart, instead)]
    return _START + _NEXT.join(parts) + _END


def whole(text: str) -> str:
    """The instructions as one text, everything in its place."""
    return _PART.sub(lambda m: m[2], text)


def split(text: str) -> tuple[str, str]:
    """(the instructions that stay the same, the notes for the first message)."""
    notes: dict[str, list[str]] = {}
    for title, _, apart, _ in _PART.findall(text):
        if not title:  # only words around another part
            continue
        notes.setdefault(title, [])
        if apart.strip():
            notes[title].append(apart.strip("\n"))
    fixed = _PART.sub(lambda m: m[4], text)
    if not notes:
        return fixed, ""
    said = [f"{t}:\n" + ("\n".join(parts) or "(nothing yet)") for t, parts in notes.items()]
    return fixed, "\n\n".join([HEAD, *said])
