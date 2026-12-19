"""The things you can click on the screen, and exactly where they are (ABDOH_EPIC_20.md, story
268), from Windows UI Automation: the same tree screen readers use (Microsoft's UFO² and
Vercel's agent-desktop drive apps with it instead of guessing pixels).

With a picture of the screen, the AI gets a short numbered list of the window under the mouse:
buttons, fields, links, tabs, menu items, list items, with their place in the picture

    #12 button "Save" at 412,88

and points with `#12`: the overlay then uses the element's exact box. A point or box the AI
gives in pixels also snaps to the element it lands on ("magnetic ink"), so a guess that's a few
pixels off still circles the whole button.

UI Automation runs on a thread of its own (its objects belong to the thread that made them)
and gets DEADLINE seconds: a huge web page that would take longer just goes without a list.
"""

from __future__ import annotations

import logging
import queue
import re
import sys
import threading
from dataclasses import dataclass

log = logging.getLogger(__name__)

DEADLINE = 0.45
MOST = 100  # elements in the list (spread across vertical bands so chrome never starves content)
SMALLEST = 6  # px: smaller ones aren't clickable things
BIGGEST = 0.25  # of the screen's area: bigger ones are panes, not targets
# UI Automation control types worth pointing at, and the word the AI reads.
KINDS = {
    50000: "button", 50002: "checkbox", 50003: "combo box", 50004: "field", 50005: "link",
    50007: "list item", 50009: "menu item", 50011: "menu item", 50013: "radio button",
    50015: "slider", 50019: "tab", 50024: "tree item", 50029: "cell", 50031: "split button",
    50020: "text",
}  # fmt: skip
NAMELESS_OK = {50004}  # a field without a name is still worth listing
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")  # direction marks


@dataclass(frozen=True)
class Element:
    number: int
    kind: str
    name: str
    box: tuple[int, int, int, int]  # the screen's pixels: left, top, right, bottom

    @property
    def center(self) -> tuple[float, float]:
        return (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2


class Elements:
    """The elements that went with one picture."""

    def __init__(self, items: list[Element]):
        self.items = items
        self._by_number = {e.number: e for e in items}

    def box(self, number: int) -> tuple[int, int, int, int] | None:
        found = self._by_number.get(number)
        return found.box if found else None

    def note(self, to_picture) -> str:
        """The list for the AI, with places in the picture's pixels."""
        if not self.items:
            return ""
        lines = []
        for e in self.items:
            x, y = to_picture(*e.center)
            name = f' "{e.name}"' if e.name else ""
            lines.append(f"#{e.number} {e.kind}{name} at {x},{y}")
        return ("\n(Things on the screen you can point at with #n, from the window under the "
                "mouse: " + "; ".join(lines) + ")")  # fmt: skip

    def get(self, number: int) -> Element | None:
        return self._by_number.get(number)

    def at(self, point: tuple[float, float], reach: float = 0.0) -> Element | None:
        """The smallest element at a point (the screen's pixels), or else the nearest within
        `reach` px: what a click there lands on (ABDOH_EPIC_21.md)."""
        x, y = point
        inside = [e for e in self.items if e.box[0] <= x <= e.box[2] and e.box[1] <= y <= e.box[3]]
        if inside:
            return min(inside, key=lambda e: (e.box[2] - e.box[0]) * (e.box[3] - e.box[1]))
        if reach <= 0:
            return None

        def gap(e: Element) -> float:
            dx = max(e.box[0] - x, 0, x - e.box[2])
            dy = max(e.box[1] - y, 0, y - e.box[3])
            return (dx * dx + dy * dy) ** 0.5

        near = [e for e in self.items if gap(e) <= reach]
        return min(near, key=gap) if near else None

    def under(self, point: tuple[float, float]) -> tuple[int, int, int, int] | None:
        """The smallest element at a point (the screen's pixels), for magnetic ink."""
        x, y = point
        hits = [
            e.box for e in self.items if e.box[0] <= x <= e.box[2] and e.box[1] <= y <= e.box[3]
        ]
        if not hits:
            return None
        return min(hits, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))

    def matching(self, box: tuple[float, float, float, float]) -> tuple[int, int, int, int] | None:
        """The element a drawn box is clearly about (they overlap mostly), or None."""
        best, score = None, 0.5
        for e in self.items:
            overlap = _overlap(box, e.box)
            if overlap > score:
                best, score = e.box, overlap
        return best


def _overlap(a, b) -> float:
    """Intersection over union of two boxes."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def pick(raw: list[tuple[int, str, tuple[int, int, int, int]]],
         monitor: tuple[int, int, int, int], most: int = MOST) -> Elements:  # fmt: skip
    """The elements worth listing from UI Automation's (control type, name, box) on a monitor
    (left, top, width, height): on it, the right size, named; at most `most`, spread across
    vertical bands so top browser toolbars don't starve page buttons or bottom sheet tabs."""
    left, top, width, height = monitor
    area = width * height
    seen: set[tuple] = set()
    interactive = []
    texts = []
    for control, name, box in raw:
        kind = KINDS.get(control)
        if kind is None:
            continue
        name = " ".join(_INVISIBLE.sub("", str(name or "")).split())[:60]
        if not name and control not in NAMELESS_OK:
            continue
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        if w < SMALLEST or h < SMALLEST or w * h > area * BIGGEST:
            continue
        if x1 <= left or y1 <= top or x0 >= left + width or y0 >= top + height:
            continue
        key = (kind, name, box)
        if key in seen:
            continue
        seen.add(key)
        (texts if kind == "text" else interactive).append((kind, name, box))
    interactive.sort(key=lambda c: (c[2][1] // 12, c[2][0]))
    if len(interactive) > most:
        # Spread selection across 4 vertical screen bands (round-robin) so bottom controls
        # (e.g. Excel sheet tabs, Amazon Add-to-basket buttons) are never cut off by top chrome.
        band_h = max(1.0, height / 4.0)
        bands: list[list] = [[], [], [], []]
        for item in interactive:
            cy = (item[2][1] + item[2][3]) / 2.0
            idx = max(0, min(3, int((cy - top) / band_h)))
            bands[idx].append(item)
        chosen = []
        pos = [0, 0, 0, 0]
        while len(chosen) < most:
            progressed = False
            for idx in range(4):
                if pos[idx] < len(bands[idx]) and len(chosen) < most:
                    chosen.append(bands[idx][pos[idx]])
                    pos[idx] += 1
                    progressed = True
            if not progressed:
                break
        chosen.sort(key=lambda c: (c[2][1] // 12, c[2][0]))
    else:
        chosen = list(interactive)
        if len(chosen) < most and texts:
            texts.sort(key=lambda c: (c[2][1] // 12, c[2][0]))
            chosen.extend(texts[: most - len(chosen)])
            chosen.sort(key=lambda c: (c[2][1] // 12, c[2][0]))
    return Elements([Element(i + 1, k, n, b) for i, (k, n, b) in enumerate(chosen[:most])])


# ----- Windows -----


class Reader:
    """Reads the window under a point, on UI Automation's own thread."""

    def __init__(self):
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self, point: tuple[int, int]) -> queue.Queue:
        """Begin reading; the answer (a list of raw elements, or None) comes in the queue."""
        answer: queue.Queue = queue.Queue(maxsize=1)
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="abdoh-elements",
                                                daemon=True)  # fmt: skip
                self._thread.start()
        self._jobs.put((point, answer))
        return answer

    def _run(self) -> None:
        try:
            uia = _Uia()
        except Exception as e:
            log.info("UI Automation isn't available, so no element lists: %s", e)
            uia = None
        while True:
            point, answer = self._jobs.get()
            if self._jobs.qsize():  # a newer request is waiting: this one is stale
                answer.put(None)
                continue
            try:
                answer.put(uia.read(point) if uia else None)
            except Exception:
                log.debug("Couldn't read the screen's elements", exc_info=True)
                answer.put(None)


class _Uia:
    def __init__(self):
        if sys.platform != "win32":
            raise OSError("Windows only")
        import ctypes

        import comtypes
        import comtypes.client

        ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        comtypes.CoInitialize()
        self.ui = comtypes.client.GetModule("UIAutomationCore.dll")
        self.auto = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}",
                                                 interface=self.ui.IUIAutomation)  # fmt: skip
        ui, auto = self.ui, self.auto
        self.cache = auto.CreateCacheRequest()
        for prop in (ui.UIA_NamePropertyId, ui.UIA_ControlTypePropertyId,
                     ui.UIA_BoundingRectanglePropertyId):  # fmt: skip
            self.cache.AddProperty(prop)
        kinds = [auto.CreatePropertyCondition(ui.UIA_ControlTypePropertyId, k) for k in KINDS]
        either = auto.CreateOrConditionFromArray(kinds)
        visible = auto.CreatePropertyCondition(ui.UIA_IsOffscreenPropertyId, False)
        self.condition = auto.CreateAndCondition(either, visible)

    def read(self, point: tuple[int, int]):
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
        hwnd = user32.WindowFromPoint(wintypes.POINT(*point))
        root = user32.GetAncestor(hwnd, 2) if hwnd else None  # GA_ROOT
        if not root:
            return None
        window = self.auto.ElementFromHandle(root)
        found = window.FindAllBuildCache(self.ui.TreeScope_Descendants, self.condition, self.cache)
        out = []
        for i in range(min(found.Length, 1200)):
            element = found.GetElement(i)
            r = element.CachedBoundingRectangle
            out.append((element.CachedControlType, element.CachedName,
                        (r.left, r.top, r.right, r.bottom)))  # fmt: skip
        return out


_reader: Reader | None = None


def begin(point: tuple[int, int] | None) -> queue.Queue | None:
    """Start reading the elements under `point` (the mouse) while the picture goes on its way."""
    global _reader
    if point is None or sys.platform != "win32":
        return None
    if _reader is None:
        _reader = Reader()
    return _reader.start(point)


def collect(answer: queue.Queue | None, monitor, deadline: float = DEADLINE) -> Elements:
    """What `begin` found, waiting at most `deadline` seconds."""
    if answer is None:
        return Elements([])
    try:
        raw = answer.get(timeout=deadline)
    except queue.Empty:
        log.info("The screen's elements took too long: the picture goes without them")
        return Elements([])
    return pick(raw or [], monitor)
