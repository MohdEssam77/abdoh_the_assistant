"""The quick box (abdoh/ui/quick.py, ABDOH_EPIC_27.md story 354), without a real window."""

from types import SimpleNamespace

import pytest

from abdoh.events import Bus
from abdoh.shortcuts import SHORTCUTS
from abdoh.ui import quick
from abdoh.ui.quick import QuickApi, QuickBox

APP, BOX = 100, 7


class FakeScreen:
    def __init__(self):
        self.now, self.idle, self.placed, self.esc = APP, 99.0, [], None

    def front(self):
        return self.now

    def to_front(self, handle):
        self.now = handle
        return True

    def dress(self, handle):
        assert handle == BOX

    def place(self, handle, height, scale, move):
        self.placed.append((height, scale, move))

    def scale(self):
        return 1.5

    def idle_seconds(self):
        return self.idle

    def on_esc(self, pressed):
        self.esc = pressed


class FakeEvent(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


class FakeWindow:
    def __init__(self, screen):
        self.screen, self.open, self.scripts, self.gone = screen, False, [], False
        self.events = SimpleNamespace(closing=FakeEvent())
        self.native = SimpleNamespace(Handle=SimpleNamespace(ToInt64=lambda: BOX))

    def show(self):
        self.open = True

    def hide(self):
        self.open = False
        if self.screen.now == BOX:
            self.screen.now = 0  # Windows picks one

    def run_js(self, script):
        self.scripts.append(script)

    def destroy(self):
        self.gone = all(handler() for handler in self.events.closing)


class FakeTimer:
    def __init__(self, seconds, run):
        self.seconds, self.run, self.on = seconds, run, False

    def start(self):
        self.on = True

    def cancel(self):
        self.on = False


@pytest.fixture
def room():
    screen, made, timers = FakeScreen(), [], []

    def make(api):
        assert isinstance(api, QuickApi)
        made.append(FakeWindow(screen))
        return made[-1]

    def timer(seconds, run):
        timers.append(FakeTimer(seconds, run))
        return timers[-1]

    bus = Bus()
    box = QuickBox(bus, make, screen, timer)
    return SimpleNamespace(box=box, api=QuickApi(box), bus=bus, screen=screen, made=made,
                           running=lambda: [t for t in timers if t.on])  # fmt: skip


def test_nothing_is_made_until_its_asked_for(room):
    room.box.feed("history", "Abdoh: hello")
    room.box.hide()
    assert not room.made and not room.running()


def test_the_key_shows_it_and_hides_it_again(room):
    room.box.toggle()
    assert room.made[0].open and room.screen.now == BOX
    assert room.screen.placed == [(quick.HEIGHT, 1.5, True)]
    room.box.toggle()
    assert not room.made[0].open and room.screen.now == APP  # you're back in your app
    room.box.toggle()
    assert len(room.made) == 1 and room.made[0].scripts == ["opened()"]
    room.screen.now = APP  # it's there, but the keyboard isn't: the key brings it back
    room.box.toggle()
    assert room.made[0].open and room.screen.now == BOX


def test_unused_for_ten_minutes_it_closes(room):
    room.box.show()
    room.box.hide()
    (timer,) = room.running()
    assert timer.seconds == quick.UNUSED_SECONDS
    timer.run()
    assert room.made[0].gone and not room.running()
    with pytest.raises(SystemExit):  # its page asks no more
        room.api.events(0)
    room.box.show()
    assert len(room.made) == 2 and room.made[1].open


def test_your_app_has_the_keyboard_while_abdoh_works_on_it(room):
    room.box.show()
    assert not room.api.send("  ")
    assert room.api.send(" close this window ")
    assert room.screen.now == APP and room.made[0].open and room.screen.esc
    assert room.bus.next_request(0) == ("text", "close this window")
    room.api.left()  # its page lost the keyboard: that's not you clicking elsewhere
    assert room.made[0].open
    for event in (("status", "Listening"), ("status", "Thinking..."),
                  ("history", "You: close this window"), ("answer_part", "It's"),
                  ("history", "Abdoh: It's closed."), ("status", "Listening")):  # fmt: skip
        room.box.feed(*event)
    assert room.api.events(0) == [
        ["status", "Listening"], ["status", "Thinking..."], ["answer_part", "It's"],
        ["history", "It's closed."], ["status", "Listening"],
    ]  # fmt: skip
    assert room.screen.now == BOX and room.screen.esc is None  # you waited: Esc and typing work
    room.api.left()  # late: it has the keyboard
    assert room.made[0].open
    room.screen.now = 300
    room.api.left()
    assert not room.made[0].open and room.screen.now == 300  # you clicked elsewhere


def test_it_never_takes_the_keyboard_from_your_work(room):
    room.box.show()
    room.api.send("how old is the moon")
    room.box.feed("status", "Thinking...")
    room.box.feed("history", "Abdoh: " + "x" * 150)
    room.screen.idle = -5.0  # you typed on in your app
    room.box.feed("status", "Listening")
    assert room.screen.now == APP and room.made[0].open
    (timer,) = room.running()
    assert timer.seconds == 16  # time to read it
    room.api.left()
    assert room.made[0].open
    timer.run()
    assert not room.made[0].open and room.screen.now == APP


def test_the_mouse_on_it_keeps_it_and_esc_closes_it_from_anywhere(room):
    room.box.show()
    room.api.send("hi")
    room.box.feed("status", "Thinking...")
    room.screen.now = 300  # Abdoh opened an app
    room.box.feed("status", "Listening")
    assert room.running()
    room.api.stay()
    assert not room.running() and room.made[0].open
    room.screen.esc()
    assert not room.made[0].open and room.screen.now == 300 and room.screen.esc is None


def test_open_in_abdoh_and_what_only_the_window_can_show(room):
    room.box.show()
    room.box.feed("mail_view", {"key": "m1"})
    room.box.feed("board", None)
    room.box.feed("timers", [])
    assert room.api.events(0) == [["more", None]]
    room.api.open_abdoh()
    assert not room.made[0].open
    assert room.bus.pending_events() == [("show", None), ("page", "home")]


def test_its_as_high_as_whats_in_it(room):
    room.box.show()
    room.api.size(154.4, 1.25)
    room.api.size(154.4, 1.25)
    room.api.size(5000, 1.25)
    assert room.screen.placed[1:] == [(154, 1.25, False), (quick.MOST_HEIGHT, 1.25, False)]


def test_alt_f4_only_hides_it(room):
    room.box.show()
    assert room.made[0].events.closing[0]() is False
    assert not room.made[0].gone


def test_its_keys_are_yours_to_choose():
    one = next(s for s in SHORTCUTS if s.id == "quick")
    assert one.everywhere and one.keys == () and one.suggest == "ctrl+shift+space"
