"""Abdoh draws on the screen (ABDOH_EPIC_20.md, story 266): the ink and the overlay, with a
fake backend (no window, no mouse)."""

import time

import numpy as np
import pytest
from PIL import Image

from abdoh.overlay import Overlay, ink
from abdoh.overlay.ink import Mark
from abdoh.overlay.window import put

LAPTOP = (-1920, 0, 1920, 1080)
BIG = (0, 0, 3840, 2160)


class FakeWindow:
    def __init__(self, rect):
        self.rect = rect
        self.buffer = np.zeros((rect[3], rect[2], 4), np.uint8)
        self.shown = []
        self.visible = False
        self.closed = False

    def show(self, dirty):
        self.shown.append(dirty)
        self.visible = True

    def hide(self):
        self.visible = False

    def close(self):
        self.closed = True


class FakeBackend:
    def __init__(self):
        self.windows = {}
        self.mouse_at = (0, 0)
        self.down = set()

    def monitors(self):
        return [BIG, LAPTOP]

    def screen(self, rect):
        self.windows[rect] = FakeWindow(rect)
        return self.windows[rect]

    def pump(self):
        pass

    def mouse(self):
        return self.mouse_at

    def pressed(self, what):
        return what in self.down


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def screen():
    clock = Clock()
    backend = FakeBackend()
    overlay = Overlay(backend=lambda: backend, clock=clock, threaded=False, life=5.0)
    return overlay, backend, clock


def lit(window, box):
    """How much is drawn in a box of the window (sum of alpha)."""
    x0, y0, x1, y1 = box
    return int(window.buffer[y0:y1, x0:x1, 3].sum())


def test_a_mark_goes_on_the_monitor_its_point_is_on(screen):
    overlay, backend, clock = screen
    overlay.draw([Mark("circle", [(-960, 540)], "This one", size=40)])
    overlay.tick()
    assert list(backend.windows) == [LAPTOP]  # not the big screen
    window = backend.windows[LAPTOP]
    clock.now += 1.0
    overlay.tick()
    assert window.visible and lit(window, (900, 480, 1020, 600)) > 0  # around 960, 540
    assert lit(window, (0, 0, 300, 300)) == 0


def test_the_stroke_grows_like_a_pen(screen):
    overlay, backend, clock = screen
    overlay.draw([Mark("box", [(200, 200), (900, 400)])])
    overlay.tick()
    window = backend.windows[BIG]
    clock.now += 0.12
    overlay.tick()
    early = lit(window, (0, 0, 1200, 600))
    clock.now += 1.0
    overlay.tick()
    assert 0 < early < lit(window, (0, 0, 1200, 600))


def test_marks_fade_and_the_window_hides(screen):
    overlay, backend, clock = screen
    overlay.draw([Mark("point", [(500, 500)], "Here", start=(900, 900))])
    overlay.tick()
    window = backend.windows[BIG]
    clock.now += 2
    overlay.tick()
    assert window.visible
    clock.now += 10  # past its life
    overlay.tick()
    assert not window.visible and window.buffer[..., 3].sum() == 0
    assert overlay.marks() == []


def test_a_click_inside_a_mark_finishes_it_and_says_so(screen):
    overlay, backend, clock = screen
    done = []
    overlay.on_done = done.append
    (mark,) = overlay.draw([Mark("circle", [(1000, 600)], "Save", size=30)])
    overlay.tick()
    backend.mouse_at = (1500, 1500)  # somewhere else: nothing
    backend.down = {"click"}
    overlay.tick()
    backend.down = set()
    overlay.tick()
    assert done == []
    backend.mouse_at = (1010, 590)
    backend.down = {"click"}
    overlay.tick()
    assert done == [mark] and mark.done_at == clock.now
    clock.now += ink.BURST + 0.1
    overlay.tick()
    assert overlay.marks() == []  # gone after its burst


def test_escape_twice_clears_the_screen(screen):
    overlay, backend, clock = screen
    cleared = []
    overlay.on_cleared = lambda: cleared.append(True)
    overlay.draw([Mark("arrow", [(100, 100), (600, 400)], "There")])
    overlay.tick()
    for _ in range(2):
        backend.down = {"escape"}
        overlay.tick()
        backend.down = set()
        clock.now += 0.2
        overlay.tick()
    assert overlay.marks() == [] and cleared == [True]


def test_the_watched_screen_glows_at_its_edge(screen):
    overlay, backend, clock = screen
    overlay.watching(LAPTOP)
    overlay.tick()
    clock.now += 1
    overlay.tick()
    window = backend.windows[LAPTOP]
    assert lit(window, (0, 0, 1920, 10)) > 0 and lit(window, (800, 400, 1100, 600)) == 0
    overlay.watching(None)
    overlay.tick()
    clock.now += 1
    overlay.tick()
    assert not window.visible


def test_the_slow_light_round_the_edge_is_drawn_less_often(screen):
    """It can stay for hours while Abdoh watches: at 50 pictures a second it took more than
    half a processor core."""
    overlay, _, clock = screen
    overlay.watching(BIG)
    overlay.tick()
    clock.now += 1
    assert overlay.tick() and overlay._calm  # it moves, slowly
    overlay.draw([Mark("circle", [(400, 400)], "Here", size=50)])
    clock.now += 0.02
    assert overlay.tick() and not overlay._calm  # a pen drawing a circle: as smooth as ever
    clock.now += 2  # drawn: only the edge moves again
    overlay.tick()
    assert overlay.tick() and overlay._calm
    overlay.looked(BIG)
    clock.now += 0.02
    assert overlay.tick() and not overlay._calm


def test_a_look_sends_light_down_the_screen(screen):
    overlay, backend, clock = screen
    overlay.looked(BIG)
    overlay.tick()
    clock.now += ink.SWEEP / 2
    overlay.tick()
    window = backend.windows[BIG]
    assert window.visible and lit(window, (0, 0, 3840, 2160)) > 0
    clock.now += ink.SWEEP
    overlay.tick()
    assert not window.visible


def test_an_empty_window_goes_after_a_minute_and_comes_back(screen):
    overlay, backend, clock = screen
    overlay.looked(BIG)
    overlay.tick()
    clock.now += 0.2
    overlay.tick()
    first = backend.windows[BIG]
    assert first.visible
    clock.now += 1
    overlay.tick()
    clock.now += 50
    overlay.tick()
    assert not first.visible and not first.closed  # kept a while: the next look may come soon
    clock.now += 20
    overlay.tick()
    assert first.closed and not overlay._screens
    overlay.draw([Mark("box", [(100, 100), (300, 200)], "Here")])
    clock.now += 1
    overlay.tick()
    assert backend.windows[BIG] is not first and backend.windows[BIG].visible


def test_nothing_runs_while_nothing_is_drawn():
    """The overlay's thread sleeps until the next mark, and that wakes it."""
    backend, ticks = FakeBackend(), []
    overlay = Overlay(backend=lambda: backend)
    overlay.tick_ = overlay.tick
    overlay.tick = lambda: (ticks.append(1), overlay.tick_())[1]
    overlay.clear()
    until = time.monotonic() + 10
    while not ticks and time.monotonic() < until:
        time.sleep(0.01)
    time.sleep(0.8)
    assert len(ticks) <= 2
    overlay.draw([Mark("box", [(100, 100), (300, 200)], "Here")])
    while BIG not in backend.windows and time.monotonic() < until:
        time.sleep(0.01)
    assert BIG in backend.windows
    overlay.close()
    assert backend.windows[BIG].closed


def test_every_kind_of_mark_draws():
    for kind, points, extra in [
        ("point", [(500, 400)], {"start": (900, 800)}),
        ("circle", [(500, 400)], {"size": 40}),
        ("box", [(300, 300), (700, 420)], {}),
        ("arrow", [(300, 600), (700, 400)], {}),
        ("underline", [(300, 500), (700, 500)], {}),
        ("highlight", [(300, 500), (700, 530)], {}),
        ("step", [(500, 400)], {"step": "3"}),
        ("path", [(300, 300), (350, 380), (420, 330), (500, 420)], {}),
        ("text", [(300, 300)], {}),
    ]:
        mark = Mark(kind, points, "A label", **extra)
        parts = ink.tiles(mark, 2.0, (1920, 1080))
        assert parts, kind
        picture = ink.compose((1920, 1080), parts)
        assert np.asarray(picture)[..., 3].sum() > 0, kind
        assert ink.tiles(mark, mark.ends() + 0.1) == []


def test_labels_stay_on_the_screen():
    mark = Mark("circle", [(1900, 10)], "A long label near the corner", size=20)
    label = ink.tiles(mark, 2.0, (1920, 1080))[-1]
    assert 0 <= label.left and label.left + label.image.width <= 1920
    assert 0 <= label.top and label.top + label.image.height <= 1080


def test_put_lays_a_picture_over_premultiplied_pixels():
    buffer = np.zeros((10, 10, 4), np.uint8)
    half = Image.new("RGBA", (4, 4), (255, 0, 0, 128))
    assert put(buffer, 8, 8, half) == (8, 8, 10, 10)  # cut at the window's edge
    assert tuple(buffer[9, 9]) == (0, 0, 128, 128)  # BGRA, premultiplied
    assert put(buffer, 20, 20, half) is None


def test_put_mixes_with_what_is_there_and_cuts_at_the_edge():
    buffer = np.zeros((20, 20, 4), np.uint8)
    put(buffer, 0, 0, Image.new("RGBA", (20, 5), (200, 100, 50, 255)))
    # half see-through, over rows with something and rows without, hanging out at two sides
    half = Image.new("RGBA", (10, 10), (0, 0, 255, 128))
    assert put(buffer, -4, 2, half) == (0, 2, 6, 12)
    assert abs(buffer[3, 3].astype(int) - [153, 50, 100, 255]).max() <= 1  # B, G, R, alpha
    assert abs(buffer[8, 3].astype(int) - [128, 0, 0, 128]).max() <= 1
    assert buffer[3, 10].tolist() == [50, 100, 200, 255]  # beside it: as it was
    assert not buffer[13:].any()
    assert put(buffer, 30, 0, half) is None


def test_a_pointers_label_goes_above_it_near_the_bottom():
    mark = Mark("point", [(900, 1060)], "Brave", start=(500, 500))
    label = ink.tiles(mark, 2.0, (1920, 1080))[-1]
    assert label.top + label.image.height < 1060  # above the spot, not over it


def test_a_new_picture_at_an_old_ones_address_is_drawn(screen, monkeypatch):
    """Python gives a picture's id to a later one once the first is gone: the end of a stroke was
    taken for what's there already, now and then."""
    overlay, backend, clock = screen
    shown = []
    monkeypatch.setattr("abdoh.overlay.id", lambda thing: 1, raising=False)
    paint = overlay._paint
    monkeypatch.setattr(overlay, "_paint", lambda *a: (shown.append(1), paint(*a)))
    overlay.draw([Mark("box", [(200, 200), (900, 400)])])
    overlay.tick()
    clock.now += 0.12
    overlay.tick()
    clock.now += 1.0
    overlay.tick()
    assert len(shown) == 3
    overlay.tick()
    assert len(shown) == 3  # nothing changed: nothing to draw
