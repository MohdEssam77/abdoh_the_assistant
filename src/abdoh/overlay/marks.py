"""What the AI writes to draw on the screen (ABDOH_EPIC_20.md, story 267), and the marks it
becomes.

    ACTION draw: point 812,440 | Click Save
    ACTION draw: circle 812,440 40 | This one
    ACTION draw: box 120,300,560,420 | Your results
    ACTION draw: arrow 300,700 812,440 | Drag it here
    ACTION draw: underline 200,510 640,510
    ACTION draw: highlight 200,490,640,520 | Read this
    ACTION draw: step 2 812,440 | Then this
    ACTION draw: text 900,120 | A short note
    ACTION draw: path 10,10 40,30 80,20 ...
    ACTION draw: amber circle #12 | Careful
    ACTION draw: clear

Points are the pixels of the last picture the AI got (abdoh.claude.screen.last_seen), turned
into the screen's own pixels here. `#12` is the element numbered 12 in the list that went with
that picture (story 268: its exact box). A colour word may come first.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from abdoh.overlay.ink import COLORS, Mark

KINDS = ("point", "circle", "box", "arrow", "underline", "highlight", "step", "text", "path")
ALIASES = {"rect": "box", "rectangle": "box", "square": "box", "ring": "circle", "pointer":
           "point", "click": "point", "here": "point", "mark": "highlight", "note": "text",
           "label": "text", "line": "path", "draw": "path", "number": "step"}  # fmt: skip
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_ELEMENT = re.compile(r"#(\d+)")
_TOKEN = re.compile(r"#\d+|-?\d+(?:\.\d+)?")


class DrawError(ValueError):
    """The line can't be drawn (for the log: the AI isn't told)."""


def parse(arg: str, to_screen: Callable[[float, float], tuple[int, int]],
          element: Callable[[int], tuple[int, int, int, int] | None] | None = None,
          scale: float = 1.0) -> list[Mark] | None:  # fmt: skip
    """The marks of one `ACTION draw:` line, in the screens' pixels; None for `clear`.
    `to_screen` turns the picture's pixels into the screen's; `element(n)` is element n's box
    on the screen (left, top, right, bottom); `scale` is the screen's pixels per picture
    pixel (for a circle's radius)."""
    shape, _, label = str(arg or "").partition("|")
    label = " ".join(label.split())[:90]
    words = shape.strip().lower().replace("(", " ").replace(")", " ").split()
    if not words:
        raise DrawError("nothing to draw")
    color = COLORS["ink"]
    if words[0] in COLORS:
        color = COLORS[words.pop(0)]
    if not words:
        raise DrawError("only a colour")
    kind = ALIASES.get(words[0], words[0])
    if kind in ("clear", "off", "nothing", "erase"):
        return None
    if kind not in KINDS:
        raise DrawError(f"unknown shape {words[0]!r}")
    rest = " ".join(words[1:])
    step = ""
    if kind == "step":
        numbers = _TOKEN.findall(rest)
        first_is_number = bool(numbers) and not numbers[0].startswith("#")
        if first_is_number and (len(numbers) == 3 or (len(numbers) == 2 and numbers[1][0] == "#")):
            step = numbers[0]  # "step 2 812,440" or "step 2 #12"
            rest = rest.replace(numbers[0], "", 1)

    points: list[tuple[float, float]] = []
    boxes: list[tuple[int, int, int, int]] = []
    tokens = _TOKEN.findall(rest)
    i = 0
    pending: list[float] = []
    while i < len(tokens):
        token = tokens[i]
        if token.startswith("#"):
            box = element(int(token[1:])) if element else None
            if box is None:
                raise DrawError(f"no element {token}")
            boxes.append(box)
            points.append(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
        else:
            pending.append(float(token))
            if len(pending) == 2:
                points.append(to_screen(*pending))
                pending = []
        i += 1
    radius = pending[0] * scale if pending and kind == "circle" else 0.0
    mark = _mark(kind, points, boxes, label, color, radius)
    mark.step = step or ("1" if kind == "step" else "")
    return [mark]


def _mark(kind, points, boxes, label, color, radius) -> Mark:
    need = {"point": 1, "circle": 1, "step": 1, "text": 1, "box": 2, "highlight": 2,
            "arrow": 2, "underline": 2, "path": 2}[kind]  # fmt: skip
    if kind in ("box", "highlight", "underline") and boxes and len(points) == 1:
        left, top, right, bottom = boxes[0]  # an element: its own box
        if kind == "underline":
            return Mark(kind, [(left, bottom), (right, bottom)], label, color)
        return Mark(kind, [(left, top), (right, bottom)], label, color)
    if kind == "circle" and boxes and not radius:
        left, top, right, bottom = boxes[0]
        radius = max(right - left, bottom - top) / 2 + 6
    if len(points) < need:
        raise DrawError(f"{kind} needs {need} point(s)")
    if kind in ("box", "highlight"):
        (x0, y0), (x1, y1) = points[0], points[1]
        points = [(min(x0, x1), min(y0, y1)), (max(x0, x1), max(y0, y1))]
    elif kind in ("point", "circle", "step", "text"):
        points = points[:1]
    elif kind in ("arrow", "underline"):
        points = points[:2]
    return Mark(kind, points, label, color, size=radius)
