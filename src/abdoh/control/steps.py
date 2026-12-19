"""What the AI writes to use the mouse and keyboard (ABDOH_EPIC_21.md), as steps on the screen.

    ACTION do: click #12 | Save            (an element of the list that came with the picture)
    ACTION do: click 640,300 | Save        (the picture's pixels; double, right, hover too)
    ACTION do: type #7 | hello there       (click the field, then type; type | ... types where
                                            the cursor already is)
    ACTION do: key ctrl+s                  (several: key tab tab enter)
    ACTION do: scroll down 5 [at #4]       (up, down, left, right)
    ACTION do: drag #3 to 800,400          (or drag X1,Y1 X2,Y2)
    ACTION do: screen 2                    (move mouse to a monitor: 2, left, middle, right, name)
    ACTION do: focus Brave                 (bring an open window to the front and move mouse there)
    ACTION do: wait 2                      (seconds, for something to load; at most WAIT_MOST)

`parse` turns one line into a Step in the screen's pixels, or raises StepError.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from abdoh.control.hands import known_key

WAIT_MOST = 6.0
SCROLL_MOST = 30
CLICKS = {
    "click": ("left", 1), "tap": ("left", 1), "double": ("left", 2), "doubleclick": ("left", 2),
    "double-click": ("left", 2), "right": ("right", 1), "rightclick": ("right", 1),
    "right-click": ("right", 1), "middle": ("middle", 1),
}  # fmt: skip
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_POINT = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
_SCREEN_TARGET = re.compile(
    r"^(?:to\s+)?(?:the\s+)?(?:(?:screen|monitor|display)\s+(.+)|(.+?)\s+(?:screen|monitor|display))$",
    re.IGNORECASE,
)


class StepError(ValueError):
    pass


@dataclass
class Step:
    verb: str  # click, move, type, keys, scroll, drag, wait
    point: tuple[float, float] | None = None  # the screen's pixels
    to: tuple[float, float] | None = None  # drag: where it ends
    button: str = "left"
    count: int = 1
    text: str = ""  # type: what's typed
    combos: list[list[str]] = field(default_factory=list)  # keys: each pressed in turn
    notches: int = 0  # scroll: + down/right, - up/left
    horizontal: bool = False
    seconds: float = 0.0
    label: str = ""  # what the AI says it is ("Send"): shown, and checked before it's done
    element: int | None = None  # the #n it named

    def said(self) -> str:
        """In a few words, for the next picture's message ("clicked Save")."""
        what = f' "{self.label}"' if self.label else (f" #{self.element}" if self.element else "")
        if self.verb == "click":
            word = {1: "clicked", 2: "double-clicked"}.get(self.count, "clicked")
            return f"{'right-clicked' if self.button == 'right' else word}{what}"
        if self.verb == "type":
            short = self.text if len(self.text) <= 40 else self.text[:37] + "..."
            return f'typed "{short}"' + (f" into{what}" if what else "")
        if self.verb == "keys":
            return "pressed " + ", ".join("+".join(c) for c in self.combos)
        if self.verb == "scroll":
            way = ("right" if self.notches > 0 else "left") if self.horizontal else (
                "down" if self.notches > 0 else "up")  # fmt: skip
            return f"scrolled {way} {abs(self.notches)}"
        if self.verb == "drag":
            return f"dragged{what}"
        if self.verb == "move":
            return f"moved the mouse to{what}"
        if self.verb == "screen":
            target = self.label or self.text
            low = target.lower()
            if low.startswith(("screen ", "monitor ", "display ")):
                return f"moved the mouse to {target}"
            return f"moved the mouse to screen {target}"
        if self.verb == "focus":
            return f"focused {self.label or self.text}"
        return f"waited {self.seconds:g} s"


def parse(
    arg: str,
    to_screen: Callable[[float, float], tuple[float, float]] | None,
    element: Callable[[int], tuple[int, int, int, int] | None] | None = None,
) -> Step:
    """One `ACTION do:` line. `to_screen` maps the picture's pixels to the screen's (None: no
    picture, so only keys, typing where the cursor is, and waiting); `element(n)` is #n's box."""
    head, bar, tail = arg.partition("|")
    words = head.split()
    if not words:
        raise StepError("an empty step")
    verb = words[0].lower().rstrip(":")
    rest = head[len(words[0]) :].strip()
    if verb in ("double", "right") and rest.lower().startswith("click"):
        rest = rest[5:].strip()  # "double click #4", "right click 10,20"
    label = tail.strip() if bar else ""

    def place(text: str) -> tuple[tuple[float, float], int | None]:
        text = text.strip()
        found = re.fullmatch(r"#\s*(\d+)", text)
        if found:
            number = int(found.group(1))
            box = element(number) if element else None
            if box is None:
                raise StepError(f"there's no #{number} in the list")
            return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), number
        found = _POINT.fullmatch(text)
        if found:
            if to_screen is None:
                raise StepError("a place needs a picture of the screen first")
            return to_screen(float(found.group(1)), float(found.group(2))), None
        raise StepError(f"not a place: {text!r} (#n or X,Y)")

    if verb in ("screen", "monitor", "display"):
        target = re.sub(r"^(?:to\s+)?(?:the\s+)?", "", rest, flags=re.IGNORECASE).strip()
        if not target:
            raise StepError("which screen?")
        return Step("screen", text=target, label=label)
    if verb in ("focus", "switch"):
        target = re.sub(r"^(?:to\s+)?(?:the\s+)?", "", rest, flags=re.IGNORECASE).strip()
        if not target:
            raise StepError("which app or window?")
        screen_match = _SCREEN_TARGET.fullmatch(rest)
        if verb == "switch" and screen_match:
            chosen = (screen_match.group(1) or screen_match.group(2) or "").strip()
            if chosen:
                return Step("screen", text=chosen, label=label)
        return Step("focus", text=target, label=label)
    if verb in CLICKS or verb in ("hover", "move"):
        if verb in ("hover", "move"):
            screen_match = _SCREEN_TARGET.fullmatch(rest)
            if screen_match:
                chosen = (screen_match.group(1) or screen_match.group(2) or "").strip()
                if chosen:
                    return Step("screen", text=chosen, label=label)
        point, number = place(rest)
        if verb in ("hover", "move"):
            return Step("move", point, label=label, element=number)
        button, count = CLICKS[verb]
        return Step("click", point, button=button, count=count, label=label, element=number)
    if verb in ("type", "write"):
        if not bar:
            raise StepError("type needs the text after |")
        text = tail[1:] if tail.startswith(" ") else tail
        text = text.rstrip("\r\n").replace("\\n", "\n")
        if not text:
            raise StepError("nothing to type")
        if rest:
            point, number = place(rest)
            return Step("type", point, text=text, element=number)
        return Step("type", text=text)
    if verb in ("key", "keys", "press", "hotkey"):
        combos = []
        for word in rest.split():
            combo = [k for k in word.lower().split("+") if k]
            if not combo or not all(known_key(k) for k in combo):
                raise StepError(f"not a key: {word}")
            combos.append(combo)
        if not combos:
            raise StepError("which key?")
        return Step("keys", combos=combos, label=label)
    if verb == "scroll":
        at = None
        number = None
        parts = re.split(r"\s+(?:at|on|over)\s+", rest, maxsplit=1)
        before = parts[0]
        if len(parts) > 1:
            at, number = place(parts[1])
        way = (before.split() or ["down"])[0].lower()
        if way not in ("up", "down", "left", "right"):
            raise StepError(f"scroll which way? {way}")
        amounts = _NUMBER.findall(before)
        notches = max(1, min(SCROLL_MOST, round(float(amounts[0])))) if amounts else 3
        sign = 1 if way in ("down", "right") else -1
        return Step("scroll", at, notches=sign * notches, horizontal=way in ("left", "right"),
                    element=number)  # fmt: skip
    if verb == "drag":
        parts = re.split(r"\s+to\s+", rest, maxsplit=1)
        if len(parts) == 2:
            (start, number), (end, _) = place(parts[0]), place(parts[1])
        else:
            points = _POINT.findall(rest)
            if len(points) != 2:
                raise StepError("drag from where to where?")
            (start, number), (end, _) = place(",".join(points[0])), place(",".join(points[1]))
        return Step("drag", start, to=end, label=label, element=number)
    if verb in ("wait", "sleep", "pause"):
        amounts = _NUMBER.findall(rest)
        seconds = float(amounts[0]) if amounts else 1.0
        return Step("wait", seconds=max(0.0, min(WAIT_MOST, seconds)))
    raise StepError(f"unknown step: {verb}")
