"""Abdoh uses the mouse and keyboard (ABDOH_EPIC_21.md): the steps the AI writes, asking first
before anything that sends or deletes, the rounds of pictures and steps, and your mouse winning.
No real mouse or keyboard: FakeHands keeps what was done."""

import time

import pytest
from test_watch import make_daemon, make_router

from abdoh.claude import screen
from abdoh.claude.brain import system_prompt
from abdoh.claude.screen import Seen
from abdoh.config import Config
from abdoh.control import Controller, Outcome, risky
from abdoh.control.hands import FakeHands, known_key
from abdoh.control.steps import StepError, parse
from abdoh.overlay.elements import Element, Elements
from abdoh.router import CONTROL_YOURS

SEEN = Seen((-1920, 0, 1920, 1080), (1568, 882))  # the left screen, at the AI's size
BOXES = {12: (100, 200, 180, 230), 7: (300, 400, 700, 430)}


def step(line):
    return parse(line, SEEN.to_screen, BOXES.get)


# ----- the steps -----


def test_a_click_lands_on_the_screen_where_it_was_in_the_picture():
    s = step("click 784,441 | Save")
    assert s.verb == "click" and s.label == "Save" and s.count == 1
    assert s.point == (-960, 540)  # the middle of the left screen


def test_elements_are_exact():
    s = step("click #12")
    assert s.point == (140, 215) and s.element == 12
    assert step("double click #12").count == 2
    assert step("right #12").button == "right"
    assert step("hover #12").verb == "move"


def test_typing_into_a_field_or_where_the_cursor_is():
    s = step("type #7 | Hello | world")
    assert s.verb == "type" and s.point == (500, 415) and s.text == "Hello | world"
    s = step("type | first line\\nsecond line")
    assert s.point is None and s.text == "first line\nsecond line"


def test_keys_scroll_drag_wait():
    assert step("key ctrl+s").combos == [["ctrl", "s"]]
    assert step("key tab tab enter").combos == [["tab"], ["tab"], ["enter"]]
    s = step("scroll up 4 at #7")
    assert s.notches == -4 and s.point == (500, 415)
    assert step("scroll down").notches == 3
    assert step("scroll right 2").horizontal
    s = step("drag #12 to 784,441")
    assert s.point == (140, 215) and s.to == (-960, 540)
    assert step("drag 0,0 1568,882").to == (0, 1080)
    assert step("wait 2").seconds == 2 and step("wait 99").seconds == 6


@pytest.mark.parametrize(
    "line",
    ["", "click", "click #99", "type #7", "key hyperdrive", "scroll sideways", "fly 1,2",
     "drag 1,2"],
)  # fmt: skip
def test_nonsense_is_refused(line):
    with pytest.raises(StepError):
        step(line)


def test_without_a_picture_only_keys_and_typing():
    assert parse("key enter", None).verb == "keys"
    assert parse("type | hi", None).text == "hi"
    with pytest.raises(StepError):
        parse("click 1,2", None)


def test_known_keys():
    assert known_key("ctrl") and known_key("F5") and known_key("a") and known_key("/")
    assert not known_key("hyperdrive")


def test_what_was_done_in_words():
    assert step("click #12 | Save").said() == 'clicked "Save"'
    assert step("type #7 | hi").said() == 'typed "hi" into #7'
    assert step("key ctrl+s").said() == "pressed ctrl+s"
    assert step("scroll up 2").said() == "scrolled up 2"


# ----- asking first -----


def test_sending_deleting_paying_installing_is_asked_first():
    assert risky(step("click #12 | Send")) == 'click "Send"'
    assert risky(step("click #12"), name="Delete") == 'click "Delete"'
    assert risky(step("click #12 | Buy now"))
    assert risky(step("click #12 | Install"))
    assert risky(step("click #12 | Senden"))
    assert risky(step("click #12"), name="Löschen")
    assert risky(step("click #12 | Kostenpflichtig bestellen"))
    assert risky(step("click #12 | إرسال"))
    assert risky(step("click #12"), name="حذف")
    assert risky(step("click #12 | شراء"))
    assert risky(step("key ctrl+enter")) == "press ctrl+enter"
    assert risky(step("key enter"), program="WhatsApp") == "press enter to send it"
    assert risky(step("type | hello\\n"), program="WhatsApp") == "press enter to send it"
    assert not risky(step("type | hello\\n"), program="notepad")
    assert risky(step("key delete"), program="explorer")
    assert not risky(step("click #12 | Save"))
    assert not risky(step("key enter"), program="notepad")
    assert not risky(step("type #7 | send me the file"))  # typing the word isn't sending


# ----- doing them -----


def test_the_controller_does_each_step():
    hands = FakeHands()
    ctl = Controller(hands, sleep=lambda s: None)
    ctl.start()
    assert ctl.run(step("click #12 | Save")) == Outcome("done", 'clicked "Save"')
    ctl.run(step("type #7 | hi"))
    ctl.run(step("key ctrl+a backspace"))
    ctl.run(step("scroll down 2"))
    ctl.run(step("drag #12 to #7"))
    assert hands.done == [
        ("click", 140, 215, "left", 1), ("click", 500, 415, "left", 1), ("type", "hi"),
        ("keys", ("ctrl", "a")), ("keys", ("backspace",)), ("scroll", None, 2, False),
        ("drag", (140, 215), (500, 415)),
    ]  # fmt: skip


def test_once_stopped_nothing_more_is_done():
    hands = FakeHands()
    ctl = Controller(hands)
    ctl.start()
    hands.user = True
    assert ctl.user_moved()
    ctl.stop("you")
    assert ctl.run(step("click #12")) == Outcome("stopped", "you")
    assert hands.done == []
    ctl.start()  # a new session: it may again
    assert not ctl.stopped


def test_its_own_escape_is_known():
    ctl = Controller(FakeHands(), sleep=lambda s: None)
    ctl.start()
    ctl.run(step("key esc"))
    assert time.monotonic() - ctl.escape_sent_at < 1


# ----- the router: rounds of a picture and steps -----


class Hooks:
    """What the daemon does for the router, kept."""

    def __init__(self, router, ask=()):
        self.steps, self.sessions, self.settled = [], [], 0
        self.ask, self.why = set(ask), ""
        router.on_control = self.control
        router.on_control_session = self.sessions.append
        router.on_control_settle = self.settle
        router.control_stopped = lambda: self.why

    def control(self, line, confirmed):
        self.steps.append((line, confirmed))
        if line in self.ask and not confirmed:
            return Outcome("ask", "click Send")
        return Outcome("done", f"did {line}")

    def settle(self):
        self.settled += 1


def test_the_ai_works_in_rounds_until_its_done(tmp_path):
    router, brain, shots, _ = make_router(
        tmp_path,
        "ACTION look: notepad",
        "ACTION do: click 100,100 | Text\nACTION do: type | Hello",
        "ACTION do: key ctrl+s",
        "Done, it's saved.",
    )
    hooks = Hooks(router)
    said = " ".join(router.handle("write hello in notepad and save it"))
    assert said == "Done, it's saved."
    assert [s for s, _ in hooks.steps] == ["click 100,100 | Text", "type | Hello", "key ctrl+s"]
    assert hooks.settled == 2 and len(shots) == 3  # a still screen, then a picture, each round
    assert "Done so far: did click 100,100 | Text; did type | Hello" in brain.asked[2][0]
    assert brain.asked[2][1] == b"PNG"
    assert hooks.sessions == [True, False]


def test_a_risky_step_waits_for_your_yes(tmp_path):
    router, brain, _, _ = make_router(
        tmp_path,
        "ACTION look: mail",
        "ACTION do: type #4 | See you at 5\nACTION do: click #9 | Send\nSent!",
        "It's sent.",
    )
    hooks = Hooks(router, ask={"click #9 | Send"})
    said = " ".join(router.handle("reply see you at 5"))
    assert said.endswith("Should I click Send?") and "Sent!" not in said
    assert hooks.sessions == [True, False]  # your mouse is yours while you answer
    said = " ".join(router.handle("yes"))
    assert said == "It's sent."
    assert hooks.steps[-1] == ("click #9 | Send", True)


def test_your_mouse_wins(tmp_path):
    router, brain, _, _ = make_router(
        tmp_path, "ACTION look: it", "ACTION do: click 1,1", "ACTION do: click 2,2"
    )
    hooks = Hooks(router)
    hooks.settle = lambda: setattr(hooks, "why", "you")  # you moved while it waited
    router.on_control_settle = hooks.settle
    said = " ".join(router.handle("click it"))
    assert said == CONTROL_YOURS
    assert [s for s, _ in hooks.steps] == ["click 1,1"]


def test_only_when_allowed():
    cfg = Config()
    assert "ACTION do: click #12" in system_prompt(cfg)
    cfg.claude.allow_control = False
    assert "ACTION do:" not in system_prompt(cfg)


def test_no_steps_without_the_permission(tmp_path):
    router, _, _, _ = make_router(tmp_path, "ACTION look: x", "ACTION do: click 1,1\nOkay.")
    hooks = Hooks(router)
    router.cfg.claude.allow_control = False
    assert " ".join(router.handle("click it")) == "Okay."
    assert hooks.steps == []


# ----- the daemon -----


def test_the_daemon_clicks_where_the_ai_said(tmp_path, monkeypatch):
    daemon, _, _, _ = make_daemon(tmp_path)
    monkeypatch.setattr(screen, "_seen", SEEN)
    hands = FakeHands()
    daemon._hands = Controller(hands, sleep=lambda s: None)
    daemon._elements = Elements([Element(3, "button", "Save", (-1000, 500, -920, 550))])
    daemon._control_session(True)
    try:
        assert daemon._control_step("click 784,441", False).kind == "done"  # inside Save
        assert daemon._control_step("click 784,460", False).kind == "done"  # 13 px below it
        assert hands.done[0][1:3] == (-960, 540) and hands.done[1][1:3] == (-960, 525)
    finally:
        daemon._control_session(False)


def test_the_daemon_asks_before_clicking_send(tmp_path, monkeypatch):
    daemon, _, _, _ = make_daemon(tmp_path)
    monkeypatch.setattr(screen, "_seen", SEEN)
    hands = FakeHands()
    daemon._hands = Controller(hands, sleep=lambda s: None)
    daemon._elements = Elements([Element(9, "button", "Send", (-1000, 500, -920, 530))])
    assert daemon._control_step("click #9", False) == Outcome("ask", 'click "Send"')
    assert hands.done == []
    assert daemon._control_step("click #9", True).kind == "done"


def test_touching_the_mouse_stops_it(tmp_path):
    daemon, _, _, _ = make_daemon(tmp_path)
    hands = FakeHands()
    daemon._hands = Controller(hands)
    daemon._control_session(True)
    hands.user = True
    deadline = time.monotonic() + 2
    while not daemon._hands.stopped and time.monotonic() < deadline:
        time.sleep(0.02)
    assert daemon._hands.why == "you"
    daemon._control_session(False)


def test_esc_twice_stops_control_even_without_overlay(tmp_path):
    daemon, _, _, _ = make_daemon(tmp_path)
    daemon.cfg.draw_on_screen = False
    hands = FakeHands()
    daemon._hands = Controller(hands)
    daemon._control_session(True)
    try:
        hands.escape = True
        time.sleep(0.07)
        hands.escape = False
        time.sleep(0.07)
        hands.escape = True
        deadline = time.monotonic() + 2
        while not daemon._hands.stopped and time.monotonic() < deadline:
            time.sleep(0.02)
        assert daemon._hands.why == "esc"
    finally:
        daemon._control_session(False)


def test_ai_control_banner_state_and_apply_settings_stop(tmp_path):
    from abdoh.ui.api import UiState

    daemon, _, _, bus = make_daemon(tmp_path)
    daemon.cfg.draw_on_screen = False
    state = UiState()
    hands = FakeHands()
    daemon._hands = Controller(hands)
    daemon._control_session(True)
    for k, v in bus.pending_events():
        state.feed(k, v)
    assert state.snapshot()["ai_control"] is True
    # Turning allow_control off mid-session stops it immediately.
    daemon.router.brain = None
    off = Config(app_dir=tmp_path)
    off.claude.backend = "off"
    off.claude.allow_control = False
    daemon.apply_settings(off)
    assert daemon._hands.stopped
    daemon._control_session(False)
    for k, v in bus.pending_events():
        state.feed(k, v)
    assert state.snapshot()["ai_control"] is False


def test_control_never_detaches_to_background_or_plays_filler(tmp_path):
    daemon, _, speaker, _ = make_daemon(tmp_path)
    daemon.cfg.draw_on_screen = False
    daemon._hands = Controller(FakeHands())
    daemon._control_session(True)
    try:
        assert daemon._detach(None, []) is False
        with daemon._handle_lock:
            daemon._still_working()
        assert speaker.said == []
    finally:
        daemon._control_session(False)


def test_second_risky_step_after_resume_stops_ai_speech(tmp_path):
    router, _, _, _ = make_router(
        tmp_path,
        "ACTION look: shop",
        "ACTION do: click #1 | Checkout\nChecked out!",
        "ACTION do: click #2 | Place order\nOrder placed!",
        "All done.",
    )
    Hooks(router, ask={"click #1 | Checkout", "click #2 | Place order"})
    said = " ".join(router.handle("buy it"))
    assert "Should I click Send?" in said and "Checked out!" not in said
    said2 = " ".join(router.handle("yes"))
    assert "Should I click Send?" in said2 and "Order placed!" not in said2
    said3 = " ".join(router.handle("yes"))
    assert said3 == "All done."


def test_resume_handles_brain_error_cleanly(tmp_path):
    from abdoh.claude.brain import BrainError

    router, brain, _, _ = make_router(
        tmp_path,
        "ACTION look: mail",
        "ACTION do: click #9 | Send",
    )
    Hooks(router, ask={"click #9 | Send"})
    assert "Should I" in " ".join(router.handle("send it"))

    def fail(prompt, image=None):
        raise BrainError("usage limit reached")

    brain.stream = fail
    said = " ".join(router.handle("yes"))
    assert "usage limit reached" in said


def test_open_app_and_look_settles_before_capturing(tmp_path):
    router, _, shots, _ = make_router(
        tmp_path,
        "ACTION open_app: Notepad\nACTION look: notepad",
        "I see Notepad.",
    )
    router._act = lambda kind, arg, computer: None
    hooks = Hooks(router)
    said = " ".join(router.handle("show me notepad"))
    assert said == "I see Notepad."
    assert hooks.settled == 1 and len(shots) == 1


def test_win32_hands_scroll_direction_cursor_drift_and_drag_release(monkeypatch):
    import threading

    from abdoh.control import hands as hands_mod

    sent = []

    class StubApi:
        def __init__(self):
            self.now = 1000
            self.last = 1000
            self.pos = (100, 100)

        def send(self, events):
            sent.extend(events)

        def mouse(self, dx, dy, flags, data=0):
            return ("mouse", dx, dy, flags, data)

        def key(self, vk, up=False):
            return ("key", vk, up)

        def press(self, vk):
            return [("key", vk, False), ("key", vk, True)]

        def unicode(self, ch):
            return [("unicode", ch)]

        def vk(self, name):
            if name == "s":
                return ord("S"), False
            return None, False

        def move(self, x, y):
            self.pos = (x, y)

        def cursor(self):
            return self.pos

        def escape_pressed(self):
            return False

        def tick(self):
            return self.now

        def last_input(self):
            return self.last

    api = StubApi()
    monkeypatch.setattr(hands_mod, "_api", lambda: api)
    monkeypatch.setattr(hands_mod.sys, "platform", "win32")
    monkeypatch.setattr(hands_mod.time, "sleep", lambda _: None)
    wh = hands_mod.Win32Hands()

    # Vertical scroll down (+3) must send negative WHEEL delta (-360); up (-2) sends +240.
    wh.scroll(None, None, 3, horizontal=False)
    wh.scroll(None, None, -2, horizontal=False)
    wh.scroll(None, None, 2, horizontal=True)
    assert sent[0] == ("mouse", 0, 0, 0x800, (-360) & 0xFFFFFFFF)
    assert sent[1] == ("mouse", 0, 0, 0x800, 240)
    assert sent[2] == ("mouse", 0, 0, 0x1000, 240)

    # Cursor drift during/right after typing triggers user_moved() immediately.
    wh.begin()
    assert not wh.user_moved()
    wh.type("hello")
    api.pos = (200, 100)  # user grabbed the mouse while Abdoh typed
    assert wh.user_moved()

    # Drag always releases the mouse button even if stop_event is set mid-drag.
    sent.clear()
    stop = threading.Event()
    stop.set()
    wh.drag((10, 10), (90, 90), stop=stop)
    assert sent[0][3] == 0x2 and sent[-1][3] == 0x4

    # Modifier shortcut with an unmapped non-Latin key raises instead of dropping modifiers.
    with pytest.raises(hands_mod.HandsError):
        wh.keys(["ctrl", "ض"])


def test_overlay_esc_twice_works_while_watching_with_no_marks():
    from test_overlay import FakeBackend

    from abdoh.overlay import Overlay

    now = [10.0]
    backend = FakeBackend()
    cleared = []
    ov = Overlay(backend=lambda: backend, clock=lambda: now[0], threaded=False)
    ov.on_cleared = lambda: cleared.append(True)
    ov.watching((0, 0, 1920, 1080))
    ov.tick()
    backend.down.add("escape")
    ov.tick()
    backend.down.discard("escape")
    now[0] += 0.1
    ov.tick()
    backend.down.add("escape")
    now[0] += 0.1
    ov.tick()
    assert cleared == [True]
