"""What Antigravity's terminal says while its cloud agent works (codoh/engine/cloud.py).

It tells terminals its state in a code of its own (OSC 7501: working, blocked, done, ...), when
`REPORTS` is set. What it asks, its last words and what went wrong are read from the screen, which
also gives the state for a version that doesn't report it. Checked with Antigravity CLI 1.6.4.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field

from abdoh_core.screen import Screen

REPORTS = {"AGY_CLI_OSC7501": "on"}  # its environment, so that it reports its state
REPORT = "7501"
ROWS = 160  # a long answer fits on its screen
WORKING, ASKS, IDLE, DONE = "working", "asks", "idle", "done"

_OPTION = re.compile(r"^\s*(?P<here>[>›❯])?\s*(?P<n>\d{1,2})\.\s+(?:\[(?P<box>[ xX✓])\]\s+|✓\s+)?"
                     r"(?P<label>\S.*)$")  # fmt: skip
_HINT = re.compile(r".*↑/↓ Navigate|\s*enter Submit")
_RULE = re.compile(r"^\s*─{20,}")
_PART = re.compile(r"^Question (\d+)/(\d+):\s*(.*)$")
_WRITE = re.compile(r"^write-in", re.I)
_ERROR = re.compile(r"^\s*⚠\s+(.+)$")
# What isn't its answer: its banner, tools, thoughts, tips, spinner, what was asked.
_NOT_SAID = re.compile(r"^\s*(?:[●○▸▾⎿└┃⚠?>›▀▄█]|[\u2800-\u28ff])")


@dataclass
class Question:
    """What it waits for. `kind`: permission (allow or not) or question (choices)."""

    kind: str
    title: str
    text: str
    detail: str = ""
    options: list[str] = field(default_factory=list)
    many: bool = False
    ticked: list[int] = field(default_factory=list)  # the numbers, for several choices
    at: int = 0  # the number the cursor is on
    typing: str | None = None  # what's in its text field (None: none is open)

    @property
    def key(self) -> tuple:
        """The same question again, or another one?"""
        # (without the last choice: what you write there takes its place)
        return (self.kind, self.title, self.text, self.detail, tuple(self.options[:-1]))

    def yes(self) -> int:
        return next((n for n, o in enumerate(self.options, 1) if re.match(r"yes\b", o, re.I)), 0)

    def no(self) -> int:
        return next((n for n, o in enumerate(self.options, 1) if re.match(r"no\b", o, re.I)), 0)

    def write_in(self) -> int:
        return next((n for n, o in enumerate(self.options, 1) if _WRITE.match(o)), 0)


def report(screen: Screen) -> dict:
    """Its own last word about its state: {state, kind, title, msg}, or {}."""
    found = {}
    for part in screen.told.get(REPORT, "").split(":"):
        name, _, value = part.partition("=")
        if name in ("title", "msg"):
            try:
                value = base64.b64decode(value + "=" * (-len(value) % 4)).decode("utf-8", "replace")
            except ValueError:
                value = ""
        if name:
            found[name] = value
    return found


def _blocks(lines: list[str]) -> list[int]:
    return [n for n, line in enumerate(lines) if _RULE.match(line)]


def _foot(lines: list[str]) -> str:
    return next((line for line in reversed(lines) if line.strip()), "")


def question(screen: Screen) -> Question | None:
    """The question on its screen: numbered options over a line that says how to pick one."""
    lines = screen.lines()
    hints = [n for n, line in enumerate(lines) if _HINT.match(line)]
    hint = hints[-1] if hints else -1
    if hint < 0:
        return None
    options: dict[int, tuple[str, str | None]] = {}
    first, at, typing = 0, 0, None
    for n in range(hint - 1, -1, -1):
        found = _OPTION.match(lines[n])
        if found:
            number = int(found["n"])
            options[number] = (found["label"].strip(), found["box"])
            first = n
            at = number if found["here"] else at
            if number == 1:
                break
        elif _RULE.match(lines[n]):
            return None  # the box you type in: these are no options
        elif not options and re.match(r"\s*Your answer:", lines[n]):
            typing = " ".join(line.strip() for line in lines[n + 1 : hint] if line.strip())
    if sorted(options) != list(range(1, len(options) + 1)) or not options:
        return None
    above = [n for n in _blocks(lines) if n < first]
    start = above[-1] + 1 if above else max(0, first - 12)
    body = [line.strip() for line in lines[start:first] if line.strip()]
    title = ""
    if above:  # its heading stands on the rule
        title = next((lines[n].strip() for n in range(above[-1] - 1, -1, -1) if lines[n].strip()),
                     "")  # fmt: skip
    text = body[-1] if body else ""
    part = next((n for n, line in enumerate(body) if _PART.match(line)), None)
    if part is not None:  # a question of its own may be longer than a line
        text = " ".join([_PART.match(body[part])[3], *body[part + 1 :]]).strip()
        body = body[:part] + [text]
    kind = report(screen).get("kind") or ("question" if part is not None else "permission")
    labels = [options[n][0] for n in sorted(options)]
    return Question(
        kind=kind,
        title=title,
        text=text,
        detail="\n".join(body[:-1]),
        options=labels,
        many=any(box is not None for _, box in options.values()),
        ticked=[n for n, (_, box) in options.items() if box and box.strip()],
        at=at,
        typing=typing,
    )


def state(screen: Screen) -> str:
    """working, asks, idle (nothing goes on now), done (its turn is over), or "" (not known)."""
    lines = screen.lines()
    foot = _foot(lines)
    told = report(screen).get("state", "")
    if told == "blocked" or "needs you" in screen.title or "needs you" in foot:
        return ASKS
    if told in (WORKING, IDLE, DONE):
        return told
    if told == "error":
        return DONE  # `problem` says what it was
    if question(screen) is not None:
        return ASKS
    if foot.lstrip().startswith("esc to cancel"):
        return WORKING
    return IDLE if foot.lstrip().startswith("? for shortcuts") else ""


def _talk(lines: list[str]) -> list[str]:
    """The conversation's lines: what's above the box you type in."""
    rules = _blocks(lines)
    return lines[: rules[-2]] if len(rules) >= 2 else lines


def problem(screen: Screen) -> str:
    """The error that ended its turn, in its own words ("" when there's none)."""
    lines = [line for line in _talk(screen.lines()) if not re.match(r"^\s*┃", line)]
    lines = [line for line in lines if line.strip()]
    for n in range(len(lines) - 1, max(-1, len(lines) - 8), -1):
        found = _ERROR.match(lines[n])
        if found:
            rest = " ".join(re.sub(r"^\s*⎿\s*", "", line).strip() for line in lines[n + 1 :])
            return f"{found[1].strip()}: {rest}" if rest else found[1].strip()
    return ""


def said(screen: Screen) -> str:
    """Its last answer, as far as it's on the screen: what it wrote after your message and after
    its last tool."""
    lines = _talk(screen.lines())
    out: list[str] = []
    for line in reversed(lines):
        if _RULE.match(line):
            break
        if _NOT_SAID.match(line):
            if "".join(out).strip():
                break
            out = []
            continue
        out.append(line)
    out.reverse()
    while out and not out[0].strip():
        out.pop(0)
    # what stands after a tool's line is indented by two, its details by more
    text = "\n".join(line[2:] if line.startswith("  ") else line for line in out).strip()
    return re.sub(r"\n{3,}", "\n\n", text.replace("• ", "- "))


# ----- its overview (agentview): finding a conversation again -----

_ROW = re.compile(r"^(?P<here>[ ›])\s+(?:[●○◆✓✗!⚑]\s+)?(?P<name>\S.*?)\s+(?:now|\d+\w{1,2})$")


def _list(screen: Screen) -> list[str]:
    return [line.split("│")[0].rstrip() for line in screen.lines()]


def folded(screen: Screen) -> bool:
    """The list's section under the cursor is closed."""
    return any(line.lstrip().startswith("› ▸") for line in _list(screen))


def rows(screen: Screen) -> list[tuple[str, bool]]:
    """The conversations in the list: (name, the cursor is on it)."""
    found = (_ROW.match(line) for line in _list(screen))
    return [(m["name"].strip(), m["here"] == "›") for m in found if m]


def same_title(shown: str, title: str) -> bool:
    """A name in the list, which may be cut short, and the whole title."""
    cut = re.sub(r"(?:…|\.\.\.)$", "", shown).strip()
    return shown == title or (cut != shown and len(cut) > 12 and title.startswith(cut))


# ----- answering -----


def next_key(now: Question, wanted: dict, pressed: list[str]) -> str:
    """The next key for this answer, from what the screen shows now ("" when there's nothing to
    press). `wanted`: {pick: number}, {ticks: [numbers], write: words} or {skip: True}.
    `pressed`: the keys so far for this question."""
    if wanted.get("skip"):
        return "\x1b"
    words = " ".join(str(wanted.get("write") or "").split())
    if now.typing is not None:  # its text field is open
        return "\r" if words in now.typing else words
    if now.many:
        ticks = set(wanted.get("ticks") or [])
        wrong = sorted(ticks.symmetric_difference(now.ticked) - {now.write_in()})
        if wrong:
            return _digit(now, wrong[0], pressed)
        if words and now.write_in() and words not in " ".join(now.options):
            return _digit(now, now.write_in(), pressed)
        return "\r"
    number = now.write_in() if words else int(wanted.get("pick") or 0)
    if not number:
        return ""
    if now.at == number and str(number) in pressed:
        return "\r"  # the number only moved the cursor there
    return _digit(now, number, pressed)


def _digit(now: Question, number: int, pressed: list[str]) -> str:
    if number <= 9 and pressed.count(str(number)) < 2:
        return str(number)
    if now.at == number:
        return " " if now.many else "\r"
    return "\x1b[B" if now.at < number else "\x1b[A"
