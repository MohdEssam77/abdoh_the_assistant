"""Pictures of the screen leave nothing behind, and always know the screens that are there now."""

import sys
import threading
import types

import pytest

from abdoh.claude import screen
from abdoh.phone.live import Grabber

ONE = {"left": 0, "top": 0, "width": 40, "height": 20}
TWO = {"left": 40, "top": 0, "width": 60, "height": 30}


@pytest.fixture
def screens(monkeypatch):
    """A stand-in for mss, as the real one is: it keeps the list of monitors it first saw, and
    its memory until it's closed."""
    plugged = [ONE]
    open_now = []

    class MSS:
        def __init__(self):
            self._monitors = None
            open_now.append(self)

        @property
        def monitors(self):
            if self._monitors is None:
                everything = {"left": 0, "top": 0, "width": 100, "height": 30}
                self._monitors = [everything, *plugged]
            return self._monitors

        def grab(self, monitor):
            size = (monitor["width"], monitor["height"])
            return types.SimpleNamespace(size=size, bgra=bytes(size[0] * size[1] * 4))

        def close(self):
            open_now.remove(self)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    monkeypatch.setitem(sys.modules, "mss", types.SimpleNamespace(MSS=MSS))
    monkeypatch.setattr(screen, "mouse_point", lambda: None)
    return plugged, open_now


def test_pictures_from_many_threads_leave_nothing_open(screens):
    """Each question that looks at the screen has its own thread: before, 20 MB stayed for
    every one of them until Abdoh was closed."""
    _, open_now = screens
    grabber, seen = Grabber(), []

    def look():
        seen.append(screen.grab("active", point=(5, 5)).size)
        seen.append(grabber.grab(grabber.monitors()[0]).size)

    for _ in range(3):
        thread = threading.Thread(target=look)
        thread.start()
        thread.join(30)
    assert seen == [(40, 20)] * 6
    assert open_now == []


def test_a_screen_plugged_in_later_is_seen(screens):
    plugged, _ = screens
    grabber = Grabber()
    assert screen.grab("active", point=(50, 5)).size == (40, 20)  # the only one there is
    assert len(grabber.monitors()) == 1
    plugged.append(TWO)
    image = screen.grab("active", point=(50, 5))
    assert image.size == (60, 30) and image.info["monitor"] == (40, 0, 60, 30)
    assert len(grabber.monitors()) == 2
