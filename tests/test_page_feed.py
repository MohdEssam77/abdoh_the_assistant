"""The page's calls wait until something happens (abdoh_core/page_feed.py, events.Bus.wait)."""

import threading
import time

import pytest

from abdoh.config import load_config
from abdoh.ui.api import AppApi, UiState
from abdoh_core.events import Bus
from abdoh_core.page_feed import PageFeed


class Feed(PageFeed):
    def feed(self, kind, value=None):
        with self._lock:
            self._push(kind, value)


def asking(ask):
    """`ask` on a thread of its own, as each call of the page: (its answer, the thread)."""
    got = []
    thread = threading.Thread(target=lambda: got.append(ask()), daemon=True)
    thread.start()
    time.sleep(0.05)  # it waits now
    return got, thread


def test_a_call_waits_and_an_event_ends_it_at_once():
    feed = Feed()
    got, thread = asking(lambda: feed.wait(20))
    assert not got
    began = time.monotonic()
    feed.feed("status", "Listening")
    thread.join(5)
    assert got == [[("status", "Listening")]] and time.monotonic() - began < 1


def test_what_came_before_is_there_without_waiting():
    feed = Feed()
    feed.feed("a", 1)
    feed.feed("b", 2)
    assert feed.wait(20) == [("a", 1), ("b", 2)]
    assert feed.wait(0) == []  # nothing new, and nothing to wait for


def test_a_page_loaded_again_gets_what_comes():
    """The page from before still waits: it must not take the new page's events."""
    feed = Feed()
    old, before = asking(lambda: feed.wait(20))
    new, now = asking(lambda: feed.wait(20))
    before.join(5)
    assert old == [None] and not new
    feed.feed("status", "Listening")
    now.join(5)
    assert new == [[("status", "Listening")]]


def test_calls_that_wait_end_when_the_window_closes(app_dir):
    state = UiState()
    api = AppApi(Bus(), state, load_config(app_dir))
    ended = []

    def ask():
        try:
            api.events(20)
        except SystemExit:  # ends the thread: there's no page to answer anymore
            ended.append(True)

    _, thread = asking(ask)
    state.close()
    thread.join(5)
    assert ended == [True]


def test_a_chat_left_open_still_clears_at_midnight(app_dir):
    from datetime import date

    today = [date(2026, 12, 22)]
    state = UiState(today=lambda: today[0])
    api = AppApi(Bus(), state, load_config(app_dir))
    state.feed("history", "You: hi")
    assert api.events(0) == [["history", "You: hi"]]
    today[0] = date(2026, 12, 23)
    assert api.events(20) == [["clear", None]]


@pytest.mark.parametrize("tell", ["emit", "request", "wake"])
def test_the_windows_pump_waits_for_the_bus(tell):
    bus = Bus()
    done, thread = asking(lambda: bus.wait(20) or True)
    assert not done
    getattr(bus, tell)(*([] if tell == "wake" else ["status", 1]))
    thread.join(5)
    assert done == [True]
    began = time.monotonic()
    bus.wait(0.05)  # nothing new: the whole time
    assert time.monotonic() - began >= 0.04


def test_nothing_is_missed_between_two_waits():
    bus = Bus()
    bus.emit("a")
    bus.wait(20)  # there already: at once
    bus.emit("b")
    assert [kind for kind, _ in bus.pending_events()] == ["a", "b"]
    bus.wait(20)  # "b" said so too: at once, with nothing left to do
    assert bus.pending_events() == []
