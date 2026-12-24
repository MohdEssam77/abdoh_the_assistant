"""What a terminal program shows right now: its output drawn on a grid of characters.

A program that redraws its screen (Antigravity's) prints the same line many times and moves the
cursor around, so its raw output doesn't say what is on the screen. `Screen` keeps up with it:
the text on each line, the window's title and what else it tells the terminal. No colours: only
what can be read.
"""

from __future__ import annotations

import codecs
import re
import unicodedata

# A control sequence, a title (or another system command), a one-letter escape.
_CODE = re.compile(
    r"\x1b(?:\[(?P<args>[0-9;:?<>=]*)[ -/]*(?P<end>[@-~])"
    r"|\](?P<osc>[^\x07\x1b]*)(?:\x07|\x1b\\)"
    r"|(?P<one>[^\[\]]))"
)
_LONGEST = 4096  # an escape that never ends isn't one


class Screen:
    def __init__(self, columns: int, rows: int):
        self.columns, self.rows = columns, rows
        self.title = ""
        self.told: dict[str, str] = {}  # the last of each other system command (its number)
        self._cells = [[" "] * columns for _ in range(rows)]
        self._x = self._y = 0
        self._saved = (0, 0)
        self._rest = ""  # the start of an escape whose end hasn't come yet
        self._decode = codecs.getincrementaldecoder("utf-8")("replace")

    def lines(self) -> list[str]:
        return ["".join(row).rstrip() for row in self._cells]

    def text(self) -> str:
        return "\n".join(self.lines())

    def feed(self, data: bytes) -> None:
        text = self._rest + self._decode.decode(data)
        self._rest, at = "", 0
        while at < len(text):
            if text[at] != "\x1b":
                self._put(text[at])
                at += 1
                continue
            found = _CODE.match(text, at)
            if found is None:
                if len(text) - at < _LONGEST:
                    self._rest = text[at:]
                    return
                at += 1
                continue
            at = found.end()
            if found["end"]:
                self._control(found["args"], found["end"])
            elif found["osc"] is not None:
                kind, _, words = found["osc"].partition(";")
                if kind in ("0", "2"):
                    self.title = words
                elif len(self.told) < 50 or kind in self.told:
                    self.told[kind] = words
            elif found["one"] == "7":
                self._saved = (self._x, self._y)
            elif found["one"] == "8":
                self._x, self._y = self._saved
            elif found["one"] == "M":
                self._y = max(0, self._y - 1)

    def _put(self, char: str) -> None:
        if char == "\n":
            self._down()
        elif char == "\r":
            self._x = 0
        elif char == "\b":
            self._x = max(0, self._x - 1)
        elif char == "\t":
            self._x = min(self.columns - 1, (self._x // 8 + 1) * 8)
        elif char >= " " and not unicodedata.combining(char):
            wide = 2 if unicodedata.east_asian_width(char) in "WF" else 1
            if self._x + wide > self.columns:
                self._x = 0
                self._down()
            row = self._cells[self._y]
            row[self._x] = char
            if wide == 2:
                row[self._x + 1] = ""
            self._x += wide

    def _down(self) -> None:
        if self._y < self.rows - 1:
            self._y += 1
        else:
            self._scroll(0, 1)

    def _scroll(self, top: int, count: int) -> None:
        """`count` lines leave at `top`; as many empty ones come in at the bottom."""
        count = min(count, self.rows - top)
        del self._cells[top : top + count]
        self._cells += [[" "] * self.columns for _ in range(count)]

    def _control(self, args: str, end: str) -> None:
        if args[:1] in ("?", ">", "<", "="):
            if args in ("?1049", "?47", "?1047"):  # another screen, or back: it's drawn anew
                self._cells = [[" "] * self.columns for _ in range(self.rows)]
            return
        numbers = [int(n) if n.isdecimal() else 0 for n in args.split(";")]
        first = numbers[0]
        count = max(1, first)
        if end in "Hf":
            self._y = min(max(1, first), self.rows) - 1
            self._x = min(max(1, numbers[1] if len(numbers) > 1 else 1), self.columns) - 1
        elif end == "A":
            self._y = max(0, self._y - count)
        elif end == "B":
            self._y = min(self.rows - 1, self._y + count)
        elif end == "C":
            self._x = min(self.columns - 1, self._x + count)
        elif end == "D":
            self._x = max(0, self._x - count)
        elif end == "G":
            self._x = min(count, self.columns) - 1
        elif end == "d":
            self._y = min(count, self.rows) - 1
        elif end == "K":
            row = self._cells[self._y]
            start, stop = ((self._x, self.columns), (0, self._x + 1), (0, self.columns))[first % 3]
            row[start:stop] = [" "] * len(row[start:stop])
        elif end == "J":
            here = [(0, self._y), (self._y + 1, self.rows)][first == 0]
            for y in range(*((0, self.rows) if first >= 2 else here)):
                self._cells[y] = [" "] * self.columns
            if first < 2:
                self._control(str(first), "K")
        elif end == "X":
            row = self._cells[self._y]
            row[self._x : self._x + count] = [" "] * len(row[self._x : self._x + count])
        elif end == "P":
            row = self._cells[self._y]
            del row[self._x : self._x + count]
            row += [" "] * (self.columns - len(row))
        elif end == "@":
            row = self._cells[self._y]
            row[self._x : self._x] = [" "] * count
            del row[self.columns :]
        elif end == "M":
            self._scroll(self._y, count)
        elif end == "L":
            for _ in range(min(count, self.rows - self._y)):
                self._cells.insert(self._y, [" "] * self.columns)
                self._cells.pop()
        elif end == "S":
            self._scroll(0, count)
