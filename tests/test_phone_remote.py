"""The phone as the computer's remote control (ABDOH_EPIC_12.md story 160): where a tap lands
on each screen, what each gesture does, what's refused, and the computer's banner. The mouse
and keyboard are fakes: nothing moves here."""

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_phone import Clock, Recorder, call, make_app, paired
from test_phone_live import LAPTOP, MID, RIGHT, FakeGrabber, make_live

from abdoh.events import Bus
from abdoh.phone.hub import PhoneError
from abdoh.phone.remote import (
    BUSY,
    IDLE_SECONDS,
    KEYS,
    MAX_TEXT,
    NOT_WATCHING,
    OFF,
    STOPPED,
    PhoneRefused,
    Remote,
    to_pixels,
)

PHONE = {"id": "p1", "name": "iPhone"}
SRC = Path(__file__).resolve().parents[1] / "src" / "abdoh"


class FakeMouse:
    def __init__(self):
        self.did = []

    def move(self, x, y):
        self.did.append(("move", x, y))

    def press(self, button="left"):
        self.did.append(("press", button))

    def release(self, button="left"):
        self.did.append(("release", button))

    def click(self, button="left", times=1):
        self.did.append(("click", button, times))

    def scroll(self, down=0.0, right=0.0):
        self.did.append(("scroll", down, right))


class Timer:
    """threading.Timer, held back: a test runs it."""

    made = []

    def __init__(self, seconds, function):
        self.seconds, self.function, self.cancelled, self.daemon = seconds, function, False, False
        Timer.made.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True


def make_remote(allowed=True, watching=("2",)):
    grabber, live = make_live()
    for which in watching:  # the phone watches these live
        live.shoot(which)
        live._wanted[which] = live._clock()
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    mouse = FakeMouse()
    typed, keys = [], []
    clock = Clock()
    permission = {"on": allowed}
    Timer.made = []
    remote = Remote(live, bus, lambda: permission["on"], mouse=mouse, type_text=typed.append,
                    press_keys=keys.append, clock=clock, start_timer=Timer)  # fmt: skip
    remote.test = {"mouse": mouse, "typed": typed, "keys": keys, "seen": seen, "clock": clock,
                   "permission": permission, "live": live, "grabber": grabber}  # fmt: skip
    return remote


# ----- where a tap lands -----


def test_fractions_become_the_monitors_own_pixels():
    assert to_pixels(LAPTOP, 0, 0) == (-3840, 0)  # left of the main screen: negative
    assert to_pixels(LAPTOP, 1, 1) == (-1921, 1079)  # the last pixel, never the next screen's
    assert to_pixels(LAPTOP, 0.5, 0.5) == (-2880, 540)
    assert to_pixels(MID, 0.25, 0.1) == (-1440, 108)
    assert to_pixels(RIGHT, 0.5, 0.5) == (1720, 720)  # a bigger, wider screen
    assert to_pixels({"left": 0, "top": -1440, "width": 2560, "height": 1440}, 0, 0) == (0, -1440)


def test_a_tap_lands_on_the_screen_being_watched():
    remote = make_remote(watching=("2", "3"))
    remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    remote.handle(PHONE, {"kind": "tap", "screen": "3", "x": 0.5, "y": 0.5})
    did = remote.test["mouse"].did
    assert did == [("move", -960, 540), ("click", "left", 1), ("move", 1720, 720),
                   ("click", "left", 1)]  # fmt: skip


def test_following_the_window_taps_on_the_screen_it_followed():
    remote = make_remote(watching=("follow",))  # the front window is on the right screen
    remote.handle(PHONE, {"kind": "tap", "screen": "3", "x": 0, "y": 0})
    assert remote.test["mouse"].did[0] == ("move", 0, 0)
    with pytest.raises(PhoneError, match="isn't open live"):  # not the one it follows
        remote.handle(PHONE, {"kind": "tap", "screen": "1", "x": 0, "y": 0})


# ----- each gesture -----


@pytest.mark.parametrize(
    "data, did",
    [
        ({"kind": "tap"}, [("click", "left", 1)]),
        ({"kind": "double"}, [("click", "left", 2)]),
        ({"kind": "right"}, [("click", "right", 1)]),
        ({"kind": "down"}, [("press", "left")]),
        ({"kind": "move"}, []),
        ({"kind": "up"}, [("release", "left")]),
        ({"kind": "scroll", "down": 2.5}, [("scroll", 2.5, 0.0)]),
        ({"kind": "scroll", "down": -999, "right": 1}, [("scroll", -30.0, 1.0)]),  # at most 30
    ],
)
def test_each_gesture(data, did):
    remote = make_remote()
    remote.handle(PHONE, {"screen": "2", "x": 0.1, "y": 0.2, **data})
    assert remote.test["mouse"].did == [("move", -1728, 216), *did]


def test_a_drag_is_let_go_when_control_ends():
    remote = make_remote()
    for kind, x in (("down", 0.1), ("move", 0.3), ("move", 0.5)):
        remote.handle(PHONE, {"kind": kind, "screen": "2", "x": x, "y": 0.5})
    remote.handle(PHONE, {"kind": "end"})  # the phone lost its network mid-drag, then ended
    assert remote.test["mouse"].did[-1] == ("release", "left")


def test_typing_and_keys():
    remote = make_remote()
    remote.handle(PHONE, {"kind": "text", "text": "Hello, Welt! 👋"})
    for key in KEYS:
        remote.handle(PHONE, {"kind": "key", "key": key})
    assert remote.test["typed"] == ["Hello, Welt! 👋"]
    assert remote.test["keys"] == list(KEYS)
    assert {"enter", "backspace", "esc", "tab", "up", "win", "ctrl+c", "ctrl+v", "ctrl+z",
            "alt+tab"} <= set(KEYS)  # fmt: skip


def test_the_keys_are_ones_windows_knows():
    from abdoh.system import parse_keys

    for key in KEYS:
        assert parse_keys(key)


def test_after_an_input_the_next_frame_comes_at_once():
    remote = make_remote()
    live = remote.test["live"]
    assert live.shoot("2") is False  # nothing changed: no frame
    remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    assert live._wake.is_set()  # the live thread looks now
    assert live.shoot("2") is True  # ... and sends it, changed or not


# ----- what's refused -----


def test_refused_without_the_permission():
    remote = make_remote(allowed=False)
    for data in ({"kind": "start"}, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5},
                 {"kind": "text", "text": "hi"}):  # fmt: skip
        with pytest.raises(PhoneRefused, match="Permissions"):
            remote.handle(PHONE, data)
    assert remote.test["mouse"].did == [] and remote.test["typed"] == []
    assert remote.handle(PHONE, {"kind": "end"}) == {"ok": True}  # ending always works


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "click"},
        {"kind": "tap", "screen": "2", "x": 1.5, "y": 0.5},
        {"kind": "tap", "screen": "2", "x": -0.1, "y": 0.5},
        {"kind": "tap", "screen": "2", "x": math.nan, "y": 0.5},
        {"kind": "tap", "screen": "2", "x": "0.5", "y": 0.5},
        {"kind": "tap", "screen": "2", "x": True, "y": 0.5},
        {"kind": "tap", "screen": "2", "y": 0.5},
        {"kind": "scroll", "screen": "2", "x": 0.5, "y": 0.5, "down": math.inf},
        {"kind": "text", "text": ""},
        {"kind": "text", "text": 42},
        {"kind": "text", "text": "x" * (MAX_TEXT + 1)},
        {"kind": "key", "key": "alt+f4"},
        {"kind": "key", "key": "ctrl+alt+delete"},
    ],
)
def test_bad_inputs_are_refused(data):
    remote = make_remote()
    with pytest.raises(PhoneError):
        remote.handle(PHONE, data)
    assert remote.test["mouse"].did == []  # checked before anything moves
    assert remote.test["typed"] == [] and remote.test["keys"] == []


def test_only_a_screen_open_live():
    remote = make_remote(watching=("2",))
    for screen in ("1", "3", "", "m9"):
        with pytest.raises(PhoneError, match="isn't open live"):
            remote.handle(PHONE, {"kind": "tap", "screen": screen, "x": 0.5, "y": 0.5})
    remote.test["live"]._wanted["2"] -= 60  # the live view closed a while ago
    with pytest.raises(PhoneError) as e:
        remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    assert str(e.value) == NOT_WATCHING


def test_a_screen_that_disappeared():
    remote = make_remote(watching=("1",))
    remote.test["grabber"].monitors = lambda: [dict(MID), dict(RIGHT)]  # the laptop's lid shut
    remote.test["live"]._known = None
    with pytest.raises(PhoneError, match="isn't open live"):
        remote.handle(PHONE, {"kind": "tap", "screen": "1", "x": 0.5, "y": 0.5})


def test_one_phone_at_a_time():
    remote = make_remote()
    remote.handle(PHONE, {"kind": "start"})
    other = {"id": "p2", "name": "iPad"}
    with pytest.raises(PhoneRefused, match=BUSY):
        remote.handle(other, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    remote.handle(other, {"kind": "end"})  # can't end another phone's control
    assert remote.phone["id"] == "p1"
    remote.test["clock"].now += IDLE_SECONDS + 1  # the first went quiet: the other may
    remote.handle(other, {"kind": "start"})
    assert remote.phone["id"] == "p2"


# ----- the computer's banner -----


def test_the_banner_shows_while_the_phone_has_control():
    remote = make_remote()
    seen = remote.test["seen"]
    remote.handle(PHONE, {"kind": "start"})
    remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    assert seen.of("remote_control") == [{"on": True, "phone": "iPhone"}]  # once
    remote.handle(PHONE, {"kind": "end"})
    assert seen.of("remote_control")[-1] == {"on": False, "phone": "iPhone"}
    assert Timer.made[0].cancelled


def test_a_minute_without_input_ends_it():
    remote = make_remote()
    remote.handle(PHONE, {"kind": "start"})
    remote.test["clock"].now += IDLE_SECONDS / 2
    Timer.made[-1].function()  # not yet: it checks again later
    assert remote.phone is not None and len(Timer.made) == 2
    remote.test["clock"].now += IDLE_SECONDS
    Timer.made[-1].function()
    assert remote.phone is None
    assert remote.test["seen"].of("remote_control")[-1]["on"] is False


def test_stop_at_the_computer():
    remote = make_remote()
    remote.handle(PHONE, {"kind": "start"})
    remote.stop()
    seen = remote.test["seen"]
    assert seen.of("remote_control")[-1]["on"] is False
    assert seen.of("phone_remote") == [{"on": False, "for": "p1", "text": STOPPED}]
    with pytest.raises(PhoneRefused, match="stopped it"):
        remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    remote.handle(PHONE, {"kind": "start"})  # the phone turns Control on again
    remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    assert remote.test["mouse"].did[-1] == ("click", "left", 1)
    remote.stop()
    remote.stop()  # nothing to stop: nothing happens
    assert len(seen.of("phone_remote")) == 2


def test_turning_the_permission_off_ends_it():
    remote = make_remote()
    remote.handle(PHONE, {"kind": "start"})
    remote.test["permission"]["on"] = False
    with pytest.raises(PhoneRefused, match="Permissions"):
        remote.handle(PHONE, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    assert remote.phone is None


def test_the_daemon_stops_it_when_the_permission_goes_off(tmp_path):
    from test_daemon import StubRouter, make_daemon

    from abdoh.config import Config

    daemon = make_daemon(StubRouter([]), cfg=Config(app_dir=tmp_path, phone_control=True))
    stopped = []

    class Service:
        port = daemon.cfg.phone_port

        class remote:  # noqa: N801
            stop = staticmethod(stopped.append)

    daemon.phone = Service()
    daemon._phone_switch = lambda: None
    daemon.apply_settings(Config(app_dir=tmp_path, phone_control=True))
    assert stopped == []
    daemon.apply_settings(Config(app_dir=tmp_path, phone_control=False))
    assert stopped == [OFF]


# ----- through the page, and the window -----


def page(tmp_path, allowed=True):
    grabber = FakeGrabber()
    from test_phone_live import NAMES

    from abdoh.phone.live import LiveScreen

    live = LiveScreen(grabber, names=lambda: NAMES)
    bus, hub, phones, app = make_app(tmp_path, live=live)
    mouse = FakeMouse()
    app.remote = Remote(live, bus, lambda: allowed, mouse=mouse, type_text=lambda t: None,
                        press_keys=lambda k: None, start_timer=Timer)  # fmt: skip
    return live, app, phones, mouse


def test_tapping_through_the_page(tmp_path):
    live, app, phones, mouse = page(tmp_path)
    key = paired(app, phones)
    data = call(app, "GET", "/api/live/screens", key)[1]
    assert data["control"] is True
    live.shoot("2")
    response = app.handle("GET", "/api/live?screen=2&after=0", {"authorization": f"Bearer {key}"})
    assert response.headers["X-Screen-Id"] == "2"  # where the phone's taps go
    tap = {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5}
    response, data = call(app, "POST", "/api/input", key, tap)
    assert response.status == 200 and mouse.did[-1] == ("click", "left", 1)
    assert call(app, "POST", "/api/input", None, tap)[0].status == 401
    response, data = call(app, "POST", "/api/input", key, {**tap, "x": 7})
    assert response.status == 400


def test_through_the_page_without_the_permission(tmp_path):
    live, app, phones, mouse = page(tmp_path, allowed=False)
    key = paired(app, phones)
    assert call(app, "GET", "/api/live/screens", key)[1]["control"] is False
    live.shoot("2")
    live._wanted["2"] = live._clock()
    response, data = call(app, "POST", "/api/input", key,
                          {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})  # fmt: skip
    assert response.status == 403 and "Permissions" in data["error"] and mouse.did == []


def test_stop_reaches_the_phone():
    from test_phone import make_hub

    bus, hub = make_hub()
    hub.take("phone_remote", {"on": False, "for": "p1", "text": STOPPED})
    event = hub.events(0, wait=0)["events"][-1]
    assert event == {"seq": event["seq"], "type": "remote", "on": False, "text": STOPPED,
                     "for": "p1"}  # fmt: skip


def test_the_window_shows_the_banner_and_the_tray_tells():
    from abdoh.ui.api import UiState

    state = UiState()
    state.feed("remote_control", {"on": True, "phone": "iPhone"})
    assert state.snapshot()["remote"] == {"on": True, "phone": "iPhone"}  # a window opened later
    state.feed("remote_control", {"on": False, "phone": "iPhone"})
    assert state.snapshot()["remote"] is None


def test_the_window_can_stop_it():
    from abdoh.ui.api import AppApi

    bus = Bus(ui_attached=False)
    AppApi.stop_phone_remote(type("Fake", (), {"_bus": bus})())
    assert bus.next_request(0) == ("stop_phone_remote", None)


def test_the_service_has_a_remote(tmp_path):
    from abdoh.config import Config
    from abdoh.phone.server import PhoneService

    allowed = {"on": False}
    service = PhoneService(Config(app_dir=tmp_path), Bus(ui_attached=False), live=make_live()[1],
                           remote_allowed=lambda: allowed["on"],
                           server_class=lambda app, port: None)  # fmt: skip
    assert service.app.remote is service.remote and not service.remote.allowed()
    allowed["on"] = True  # the settings changed: it's read each time
    assert service.remote.allowed()


# ----- the page's own part (phone.js) -----


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_the_page_turns_fingers_into_points_and_double_clicks():
    """phone.js's framePoint and tapAt: a finger on the letterboxed picture -> fractions of the
    screen; outside it, nothing; two taps close together -> one double click."""
    source = (SRC / "phone" / "web" / "phone.js").read_text(encoding="utf-8")
    parts = [
        re.search(r"const TAP = \{.*?\};\n", source).group(0),
        re.search(r"function framePoint\(.*?\n}\n", source, re.S).group(0),
        re.search(r"function tapAt\(.*?\n}\n", source, re.S).group(0),
    ]
    script = (
        """
// a 1920 x 1080 screen in a 390 x 600 stage, 100 px from the top: letterboxed
const img = { naturalWidth: 1920, naturalHeight: 1080,
  getBoundingClientRect: () => ({ left: 0, top: 100, width: 390, height: 600 }) };
const $ = () => img;
const gesture = { tap: null };
let sent = [];
const sendInput = (data) => sent.push(data);
let timers = [];
const setTimeout = (fn) => { timers.push(fn); return fn; };
const clearTimeout = (fn) => { timers = timers.filter((t) => t !== fn); };
const run = () => { const now = timers; timers = []; now.forEach((fn) => fn()); };
"""
        + "\n".join(parts)
        + """
const top = 100 + (600 - 1080 * 390 / 1920) / 2;
const out = {};
out.middle = framePoint(195, top + 1080 * 390 / 1920 / 2);
out.corner = framePoint(0, top);
out.above = framePoint(195, top - 5);
out.clamped = framePoint(500, 0, true);
tapAt({ x: 195, y: 400 }); run(); out.single = sent; sent = [];
tapAt({ x: 195, y: 400 }); tapAt({ x: 200, y: 404 }); run(); out.double = sent; sent = [];
tapAt({ x: 50, y: 300 }); tapAt({ x: 300, y: 450 }); run(); out.apart = sent; sent = [];
tapAt({ x: 195, y: 120 }); run(); out.outside = sent;
console.log(JSON.stringify(out));
"""
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert got["middle"] == {"x": 0.5, "y": 0.5}
    assert got["corner"] == {"x": 0, "y": 0}
    assert got["above"] is None  # on the black bar above the picture
    assert got["clamped"] == {"x": 1, "y": 0}  # a drag that left the picture: its edge
    assert [s["kind"] for s in got["single"]] == ["tap"]
    assert [s["kind"] for s in got["double"]] == ["double"]  # one double click, not three
    assert [s["kind"] for s in got["apart"]] == ["tap", "tap"]  # far apart: two clicks
    assert got["outside"] == []


# ----- found in the review (story 165) -----


def test_a_phone_taking_over_lets_go_of_a_drag_the_other_left():
    remote = make_remote()
    remote.handle(PHONE, {"kind": "down", "screen": "2", "x": 0.1, "y": 0.1})
    remote.test["clock"].now += IDLE_SECONDS + 1  # its network dropped mid-drag
    other = {"id": "p2", "name": "iPad"}
    remote.handle(other, {"kind": "tap", "screen": "2", "x": 0.5, "y": 0.5})
    did = remote.test["mouse"].did
    assert ("release", "left") in did and did.index(("release", "left")) < len(did) - 1
    assert sum(not t.cancelled for t in Timer.made) == 1  # one idle watch, not two


def test_unpairing_ends_control_at_once(tmp_path):
    live, app, phones, mouse = page(tmp_path)
    key = paired(app, phones)
    live.shoot("2")
    live._wanted["2"] = live._clock()
    call(app, "POST", "/api/input", key, {"kind": "down", "screen": "2", "x": 0.5, "y": 0.5})
    assert app.remote.phone is not None
    call(app, "POST", "/api/forget", key)
    assert app.remote.phone is None and mouse.did[-1] == ("release", "left")


def test_a_button_on_the_live_view_is_never_a_tap_on_the_screen():
    """After the owner's tries: Fit sat inside the screen's area, so tapping it clicked the
    computer too. Fit and the hint are outside it now, and the page ignores buttons anyway."""
    web = SRC / "phone" / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    stage = re.search(r'<div class="live-stage" id="live-stage">(.*?)</div>', html, re.S).group(1)
    assert "<button" not in stage and "live-hint" not in stage
    source = (web / "phone.js").read_text(encoding="utf-8")
    down = re.search(r"function onPointerDown\(.*?\n}\n", source, re.S).group(0)
    assert 'e.target.closest("button, .live-hint")' in down
