"""Abdoh draws on your screen (ABDOH_EPIC_20.md, stories 266-270).

A transparent layer over the screen you're using, where the AI points, circles, boxes, draws
arrows and writes short labels, to show you where to click and to teach you something. The
layer never takes a click (they go to the app under it) and isn't in screen captures. While
Abdoh watches, a soft light runs round the edge of the watched screen; a single look sends a
band of light down it.

`Overlay` is called from any thread; everything Windows does happens on its own thread, which
draws about 50 times a second while something moves (25 for the slow light round the edge, which
can stay for hours) and sleeps when nothing does. It also
notices clicks: a click inside a mark finishes it (a green burst, `on_done`), which is how a
lesson moves on to its next step; Esc pressed twice quickly clears the screen (`on_cleared`).

Tests give it a fake backend (`backend`): no window, no mouse, frames kept as pictures.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from abdoh.overlay import ink

log = logging.getLogger(__name__)

FPS = 50
POLL = 0.04  # with marks up and nothing moving: clicks and keys are checked this often;
# the light round the edge moves so slowly that this is enough for it too
EDGE_FADE = 0.4
ESC_TWICE = 0.6  # Esc, Esc within this long clears the screen
HIT = 14  # a click this close to a mark (at scale 1) counts as inside it
MONITORS_SECONDS = 5.0
KEEP_WINDOW = 60.0  # s an empty window stays for the next mark; then it goes, with its memory
DONE_KINDS = ("point", "circle", "box", "step", "highlight")


@dataclass
class _Placed:
    mark: ink.Mark
    rect: tuple[int, int, int, int]  # its monitor: left, top, width, height
    cache: list = field(default_factory=list)  # its tiles once it stopped moving

    def settled(self, now: float) -> bool:
        m = self.mark
        if m.kind in ("point", "tap") or m.done_at is not None:
            return False
        return now >= m.born + ink.DRAW.get(m.kind, 0.4) + ink.LABEL_IN + 0.05


@dataclass
class _Screen:
    window: object
    boxes: list = field(default_factory=list)  # what was drawn last frame
    used: float = 0.0  # when something was last on it
    drawn: list | None = None  # the pictures of the last frame (kept: an id comes back)


def _inside(rect, point) -> bool:
    left, top, width, height = rect
    return left <= point[0] < left + width and top <= point[1] < top + height


class Overlay:
    def __init__(self, backend: Callable[[], object] | None = None, clock=time.monotonic,
                 hidden_from_capture: bool = True, life: float = 12.0,
                 threaded: bool = True):  # fmt: skip
        self._make_backend = backend or (lambda: _windows(hidden_from_capture))
        self._threaded = threaded  # tests: no thread, they call tick() themselves
        self.backend = None
        self._clock = clock
        self.life = life
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._todo: list[Callable] = []
        self._thread: threading.Thread | None = None
        self._stop = False
        self._ids = itertools.count(1)
        # what the thread owns
        self._placed: list[_Placed] = []
        self._screens: dict[tuple, _Screen] = {}
        self._watch: tuple | None = None
        self._edge_on = self._edge_off = 0.0
        self._edge_rect: tuple | None = None
        self._sweeps: list[tuple[tuple, float]] = []
        self._monitors: list[tuple] = []
        self._monitors_at = -1e9
        self._button = self._escape = False
        self._last_escape = -1e9
        self._calm = False  # only the light round the edge moves
        self.on_done: Callable[[ink.Mark], None] | None = None
        self.on_cleared: Callable[[], None] | None = None
        self.failed = ""  # why the overlay can't be shown, once it couldn't

    # ----- from any thread -----

    def draw(self, marks: list[ink.Mark], replace: bool = False) -> list[ink.Mark]:
        """Put marks on the screen. Their points are the screens' pixels (any monitor); each
        goes on the monitor its first point is on. `replace`: the old marks go first."""
        now = self._clock()
        for mark in marks:
            mark.id = mark.id or next(self._ids)
            mark.born = mark.born or now
            if not mark.life or mark.life == ink.Mark.life:
                mark.life = self.life
        self._do(lambda: self._add(marks, replace))
        return marks

    def clear(self) -> None:
        self._do(self._clear)

    def watching(self, rect: tuple[int, int, int, int] | None) -> None:
        """The light round a screen's edge while Abdoh watches it (None: off)."""
        self._do(lambda: self._set_watch(rect))

    def looked(self, rect: tuple[int, int, int, int]) -> None:
        """A band of light down the screen: Abdoh just took a picture of it."""
        self._do(lambda: self._sweeps.append((tuple(rect), self._clock())))

    def marks(self) -> list[ink.Mark]:
        with self._lock:
            return [p.mark for p in self._placed]

    def close(self) -> None:
        self._stop = True
        self._wake.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)

    def _do(self, job: Callable) -> None:
        with self._lock:
            self._todo.append(job)
            if not self._threaded:
                return
            if self._thread is None or not self._thread.is_alive():
                self._stop = False
                self._thread = threading.Thread(target=self._run, name="abdoh-overlay",
                                                daemon=True)  # fmt: skip
                self._thread.start()
        self._wake.set()

    # ----- the overlay's thread -----

    def _run(self) -> None:
        try:
            backend = self._make_backend()
        except Exception as e:
            self.failed = str(e) or "The overlay couldn't start."
            log.warning("The overlay couldn't start: %s", e)
            with self._lock:
                self._todo.clear()
            return
        self.backend = backend
        try:
            while not self._stop:
                self._wake.clear()
                moving = self.tick()
                if self._stop:
                    break
                if moving and not self._calm:
                    time.sleep(1 / FPS)
                elif moving or self._placed or self._watch is not None:
                    self._wake.wait(POLL)
                else:  # with no window left there's nothing to look after until the next mark
                    self._wake.wait(0.5 if self._screens else None)
        except Exception:
            log.exception("The overlay stopped")
        finally:
            for screen in self._screens.values():
                screen.window.close()
            self._screens.clear()

    def tick(self) -> bool:
        """One frame: what was asked, the mouse and keys, the drawing. True while something
        moves (the next frame comes soon)."""
        backend = self.backend
        if backend is None:
            backend = self.backend = self._make_backend()
        backend.pump()
        with self._lock:
            todo, self._todo = self._todo, []
        for job in todo:
            job()
        now = self._clock()
        self._input(backend, now)
        moving = self._frame(backend, now)
        self._tidy(now)
        return moving

    def _tidy(self, now: float) -> None:
        """A window that's been empty for a minute goes: it holds a picture as big as its
        screen (33 MB for a 4K one), and a look at the screen makes one on every monitor."""
        for rect, screen in list(self._screens.items()):
            if screen.boxes:
                screen.used = now
            elif now - screen.used > KEEP_WINDOW:
                del self._screens[rect]
                screen.window.close()

    def _monitor_list(self, backend) -> list[tuple]:
        now = self._clock()
        if now - self._monitors_at > MONITORS_SECONDS or not self._monitors:
            try:
                self._monitors = [tuple(m) for m in backend.monitors()]
            except Exception:
                log.debug("Couldn't list the monitors", exc_info=True)
            self._monitors_at = now
        return self._monitors

    def _monitor_of(self, point) -> tuple | None:
        monitors = self._monitor_list(self.backend)
        for rect in monitors:
            if _inside(rect, point):
                return rect
        if not monitors:
            return None

        def distance(r):
            dx = max(r[0] - point[0], 0, point[0] - (r[0] + r[2] - 1))
            dy = max(r[1] - point[1], 0, point[1] - (r[1] + r[3] - 1))
            return dx * dx + dy * dy

        return min(monitors, key=distance)

    def _add(self, marks, replace: bool) -> None:
        added = []
        for mark in marks:
            if not mark.points:
                continue
            rect = self._monitor_of(mark.points[0])
            if rect is None:
                continue
            left, top, width, height = rect
            mark.points = [(x - left, y - top) for x, y in mark.points]
            if mark.start is not None:
                mark.start = (mark.start[0] - left, mark.start[1] - top)
            mark.scale = ink.scale_for(width, height)
            if mark.size:
                mark.size = float(mark.size)
            added.append(_Placed(mark, rect))
        with self._lock:
            if replace:
                self._placed = []
            self._placed.extend(added)

    def _clear(self) -> None:
        with self._lock:
            self._placed = []

    def _set_watch(self, rect) -> None:
        now = self._clock()
        if rect is not None:
            if self._watch is None:
                self._edge_on = now
            self._watch = self._edge_rect = tuple(rect)
            self._edge_off = 0.0
        elif self._watch is not None:
            self._watch = None
            self._edge_off = now

    def _input(self, backend, now: float) -> None:
        """A click inside a mark finishes it; Esc twice clears marks and stops watching/control."""
        active = bool(self._placed) or self._watch is not None
        if not active:
            self._button = self._escape = False
            return
        try:
            button = backend.pressed("click") if self._placed else False
            escape = backend.pressed("escape")
        except Exception:
            return
        if button and not self._button and self._placed:
            where = backend.mouse()
            if where is not None:
                self._clicked(where, now)
        if escape and not self._escape:
            if now - self._last_escape < ESC_TWICE:
                log.info("Esc twice: the screen's marks are cleared")
                self._clear()
                if self.on_cleared:
                    self.on_cleared()
                self._last_escape = -1e9
            else:
                self._last_escape = now
        self._button, self._escape = button, escape

    def _clicked(self, where, now: float) -> None:
        for placed in list(self._placed):
            mark = placed.mark
            if mark.done_at is not None or mark.kind not in DONE_KINDS:
                continue
            if not _inside(placed.rect, where):
                continue
            x, y = where[0] - placed.rect[0], where[1] - placed.rect[1]
            x0, y0, x1, y1 = mark.target()
            near = HIT * mark.scale
            if x0 - near <= x <= x1 + near and y0 - near <= y <= y1 + near:
                mark.done_at = now
                log.info("You clicked where Abdoh pointed (%s)", mark.label or mark.kind)
                if self.on_done:
                    try:
                        self.on_done(mark)
                    except Exception:
                        log.exception("The overlay's on_done failed")

    def _parts(self, rect, now: float) -> tuple[list[ink.Tile], bool, bool]:
        """What's on one monitor now, whether it's moving, and whether that's only the slow
        light round its edge."""
        width, height = rect[2], rect[3]
        parts: list[ink.Tile] = []
        moving = False
        for placed in self._placed:
            if placed.rect != rect:
                continue
            mark = placed.mark
            fading = ink.life_alpha(mark, now) < 1
            if placed.settled(now) and placed.cache and not fading:
                parts.extend(placed.cache)
                continue
            if placed.settled(now) and placed.cache and fading:
                parts.extend(_faded(placed.cache, ink.life_alpha(mark, now)))
                moving = True
                continue
            drawn = ink.tiles(mark, now, (width, height))
            if placed.settled(now):
                placed.cache = drawn
            else:
                moving = True
            parts.extend(drawn)
        for sweep_rect, born in self._sweeps:
            if sweep_rect == rect:
                parts.extend(ink.sweep(width, height, now - born, ink.scale_for(width, height)))
                moving = True
        edge = self._edge_alpha(rect, now)
        if edge > 0:
            parts.extend(ink.edge_strips(width, height, now, edge, ink.scale_for(width, height)))
        return parts, moving or edge > 0, not moving

    def _edge_alpha(self, rect, now: float) -> float:
        if self._edge_rect != rect:
            return 0.0
        if self._watch is not None:
            return min(1.0, (now - self._edge_on) / EDGE_FADE)
        if self._edge_off:
            return max(0.0, 1 - (now - self._edge_off) / EDGE_FADE)
        return 0.0

    def _frame(self, backend, now: float) -> bool:
        with self._lock:
            before = len(self._placed)
            self._placed = [p for p in self._placed if now < p.mark.ends()]
            gone = len(self._placed) != before
        self._sweeps = [(r, b) for r, b in self._sweeps if now - b < ink.SWEEP]
        rects = {p.rect for p in self._placed}
        rects |= {r for r, _ in self._sweeps}
        if self._edge_rect is not None and self._edge_alpha(self._edge_rect, now) > 0:
            rects.add(self._edge_rect)
        rects |= {r for r, s in self._screens.items() if s.boxes}
        moving, self._calm = False, True
        for rect in rects:
            parts, busy, calm = self._parts(rect, now)
            self._calm &= calm
            screen = self._screens.get(rect)
            if not parts and (screen is None or not screen.boxes):
                continue
            if (
                screen is not None
                and not busy
                and not gone
                and screen.boxes
                and parts
                and _same(screen.drawn, parts)
            ):
                continue  # nothing changed since the last frame
            if screen is None:
                try:
                    screen = _Screen(backend.screen(rect), used=now)
                except Exception as e:
                    self.failed = str(e)
                    log.warning("Couldn't make the overlay's window: %s", e)
                    continue
                self._screens[rect] = screen
            self._paint(screen, parts)
            moving |= busy
        return moving

    def _paint(self, screen: _Screen, parts: list[ink.Tile]) -> None:
        from abdoh.overlay.window import put

        window = screen.window
        buffer = window.buffer
        for x0, y0, x1, y1 in screen.boxes:
            buffer[y0:y1, x0:x1] = 0
        boxes = []
        for part in parts:
            box = put(buffer, part.left, part.top, part.image)
            if box is not None:
                boxes.append(box)
        dirty = _union(screen.boxes + boxes)
        screen.boxes = boxes
        screen.drawn = [p.image for p in parts]
        if not boxes:
            window.hide()
        elif dirty is not None:
            window.show(dirty)


def _same(drawn: list | None, parts: list[ink.Tile]) -> bool:
    """Are these the very pictures drawn last?"""
    return (
        drawn is not None
        and len(drawn) == len(parts)
        and all(old is part.image for old, part in zip(drawn, parts, strict=True))
    )


def _union(boxes):
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def _faded(parts: list[ink.Tile], alpha: float) -> list[ink.Tile]:
    from PIL import Image

    out = []
    for part in parts:
        px = np.asarray(part.image).copy()
        px[..., 3] = (px[..., 3].astype(np.float32) * alpha).astype(np.uint8)
        out.append(ink.Tile(part.left, part.top, Image.fromarray(px, "RGBA")))
    return out


def _windows(hidden: bool):
    from abdoh.overlay.window import Win32Backend

    return Win32Backend(hidden)


_shared: Overlay | None = None
_shared_lock = threading.Lock()


def shared(**options) -> Overlay:
    """The one overlay Abdoh uses."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = Overlay(**options)
        return _shared
