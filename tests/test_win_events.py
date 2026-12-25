"""One hidden window for everything Windows tells an app (abdoh_core/win_events.py)."""

import sys
import threading
import time

import pytest

from abdoh_core.win_events import (
    MODIFIERS,
    TAKEN,
    WM_HOTKEY,
    EventWindow,
    Hotkeys,
    parse_hotkey,
)


def test_default_hotkey():
    flags, key = parse_hotkey("ctrl+alt+space")
    assert flags == MODIFIERS["ctrl"] | MODIFIERS["alt"]
    assert key == 0x20


@pytest.mark.parametrize(
    "text, key",
    [("Ctrl + Shift + A", ord("A")), ("win+1", ord("1")), ("alt+f9", 0x78), ("ctrl+f12", 0x7B)],
)
def test_other_hotkeys(text, key):
    assert parse_hotkey(text)[1] == key


@pytest.mark.parametrize("text", ["", "space", "a", "ctrl+", "hyper+a", "ctrl+banana", "ctrl+f25"])
def test_bad_hotkeys(text):
    with pytest.raises(ValueError):
        parse_hotkey(text)


class FakeWindow:
    """What Windows would do: a combination belongs to one, other apps have some already."""

    def __init__(self, others=()):
        self.there: dict[int, tuple[int, int]] = {}
        self.others = {parse_hotkey(k) for k in others}
        self.handlers = []

    def on(self, message, handler):
        assert message == WM_HOTKEY
        self.handlers.append(handler)

    def register(self, number, flags, key):
        assert number not in self.there
        if (flags, key) in self.others or (flags, key) in self.there.values():
            return TAKEN
        self.there[number] = (flags, key)
        return 0

    def unregister(self, number):
        del self.there[number]

    def press(self, keys):
        for number, combo in list(self.there.items()):
            if combo == parse_hotkey(keys):
                for handler in self.handlers:
                    handler(number, 0)


def test_they_change_while_running_without_a_leftover():
    window, pressed = FakeWindow(), []
    hotkeys = Hotkeys(pressed.append, window)
    for n in range(50):
        assert hotkeys.set({"talk": f"ctrl+alt+{'abcdefghij'[n % 10]}", "box": "alt+f9"}) == {}
        assert len(window.there) == 2
    window.press("ctrl+alt+j")
    window.press("ctrl+alt+a")  # an old one
    window.press("alt+f9")
    assert pressed == ["talk", "box"] and len(window.handlers) == 1
    hotkeys.stop()
    assert not window.there


def test_two_can_swap_their_keys():
    window, pressed = FakeWindow(), []
    hotkeys = Hotkeys(pressed.append, window)
    hotkeys.set({"a": "ctrl+1", "b": "ctrl+2"})
    assert hotkeys.set({"a": "ctrl+2", "b": "ctrl+1"}) == {}
    window.press("ctrl+1")
    assert pressed == ["b"]


def test_it_says_why_one_didnt_work_and_the_others_do():
    window = FakeWindow(others=["ctrl+alt+t"])
    hotkeys = Hotkeys(lambda name: None, window)
    errors = hotkeys.set({"a": "ctrl+alt+t", "b": "nonsense", "c": "ctrl+1", "d": "ctrl+1"})
    assert errors["a"] == "Another app already uses Ctrl+Alt+T."
    assert "needs ctrl" in errors["b"] and "twice" in errors["d"]
    assert len(window.there) == 1


def test_they_rest_while_new_keys_are_pressed_and_come_back_by_themselves():
    window = FakeWindow()
    hotkeys = Hotkeys(lambda name: None, window)
    hotkeys.set({"talk": "ctrl+1"})
    hotkeys.rest(60)
    assert not window.there
    hotkeys.back()
    assert len(window.there) == 1
    hotkeys.rest(0.05)
    until = time.monotonic() + 5
    while not window.there and time.monotonic() < until:
        time.sleep(0.01)
    assert len(window.there) == 1
    hotkeys.rest(60)
    hotkeys.set({"talk": "ctrl+2"})  # the new ones work at once
    assert list(window.there.values()) == [parse_hotkey("ctrl+2")]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own window")
def test_the_real_window_has_one_thread_and_ends():
    window, heard = EventWindow(), threading.Event()
    window.on(0x8000 + 99, lambda wparam, lparam: heard.set())
    try:
        assert window.run(lambda: threading.current_thread().name) == "windows-events"
        with pytest.raises(ZeroDivisionError):
            window.run(lambda: 1 / 0)
        from abdoh_core.win_events import _user32

        _user32().PostMessageW(window._hwnd, 0x8000 + 99, 0, 0)
        assert heard.wait(5)
        named = [t for t in threading.enumerate() if t.name == "windows-events"]
        assert len(named) == 1
    finally:
        window.stop()
    assert not window._thread.is_alive()
    assert window.run(lambda: 5) == 5  # it can start again
    window.stop()
