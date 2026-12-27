"""Abdoh uses the mouse and keyboard (ABDOH_EPIC_21.md): the steps the AI writes, asking first
before anything that sends or deletes, the rounds of pictures and steps, and your mouse winning.
No real mouse or keyboard: FakeHands keeps what was done."""

import sys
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


@pytest.mark.parametrize("command", ["rm -rf build", "cd app && del /s *.log", "git push -f",
                                     "Remove-Item C:/old -Recurse", "npm install left-pad",
                                     "sudo shutdown now", "pip uninstall x",
                                     "winget install y"])  # fmt: skip
def test_a_command_that_deletes_or_installs_is_asked_first(command):
    asked = risky(step(f"type | {command}\\n"), program="WindowsTerminal")
    assert asked == f'run "{command}" in the terminal'
    assert risky(step(f"type | {command}"), program="cmd")  # enter may come in the next step
    assert not risky(step(f"type | {command}"), program="notepad")


@pytest.mark.parametrize("command", ["git status", "dir", "cd documents", "python app.py --rm",
                                     "echo format", "npm run build", "ls -la",
                                     "git log"])  # fmt: skip
def test_an_ordinary_command_is_just_typed(command):
    assert not risky(step(f"type | {command}\\n"), program="WindowsTerminal")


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
    assert " ".join(router.handle("click it")) == "Okay. Sorry, I couldn't do that."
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
    assert said3 == ""  # silent completion: no annoying "All done." after control steps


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

    # Cursor drift during/right after typing triggers user_moved() immediately;
    # each character is sent in its own SendInput call so Win11 Notepad doesn't drop bursts.
    sent_calls = []
    orig_send = api.send

    def track_send(events):
        sent_calls.append(list(events))
        orig_send(events)

    api.send = track_send
    wh.begin()
    assert not wh.user_moved()
    wh.type("hello")
    assert len(sent_calls) == 5
    api.send = orig_send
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


def test_control_works_again_after_previous_turn_was_interrupted(tmp_path):
    """Regression: stopping a turn with 'said'/'you' must never permanently kill future
    ACTION do steps."""
    daemon, router, _, _ = make_daemon(
        tmp_path,
        "ACTION look: notepad",
        "ACTION do: click 100,100 | Notepad\nACTION do: type | Hello\nDone.",
    )
    daemon.cfg.draw_on_screen = False
    hands = FakeHands()
    daemon._hands = Controller(hands, sleep=lambda s: None)
    # Simulate an earlier turn that was interrupted while active.
    daemon._hands.start()
    daemon._hands.stop("said")
    daemon._hands.end()
    assert daemon._hands.stopped
    # A brand new request must reset the stale stop state and run cleanly (silently on "Done.").
    screen._seen = SEEN
    said = daemon.handle_text("write hello in notepad")
    assert said == ""
    assert any(item[0] == "type" and item[1] == "Hello" for item in hands.done)


def test_single_shot_steps_with_done_marker_or_reply_skip_extra_round(tmp_path):
    """Fast path: `ACTION do: done` finishes silently in 1 round with zero extra screenshots."""
    router, brain, shots, _ = make_router(
        tmp_path,
        "ACTION look: notepad",
        "ACTION do: click 100,100 | Text\nACTION do: type | Hello\nACTION do: done",
    )
    hooks = Hooks(router)
    said = " ".join(router.handle("write hello in notepad"))
    assert said == ""
    assert [s for s, _ in hooks.steps] == ["click 100,100 | Text", "type | Hello"]
    assert hooks.settled == 0 and len(shots) == 1  # zero extra verification round!
    assert len(brain.asked) == 2


def test_control_mode_stays_silent_on_done_but_speaks_questions_and_errors(tmp_path):
    daemon, router, speaker, _ = make_daemon(
        tmp_path,
        "ACTION do: click 100,100 | Box\nDone, I wrote that in Notepad.",
        "ACTION do: click 100,100 | Button\nWhich account should I pick?",
        "ACTION do: click 100,100 | Field\nSorry, I couldn't find the Save button.",
    )
    daemon.cfg.draw_on_screen = False
    hands = FakeHands()
    daemon._hands = Controller(hands, sleep=lambda s: None)
    screen._seen = SEEN
    daemon.handle_text("control my laptop", voice=True)
    speaker.said.clear()

    # Filler speech ("Just a second.") is suppressed in Control Mode too.
    with daemon._handle_lock:
        daemon._still_working()
    assert speaker.said == []

    # Routine completion chatter is swallowed silently.
    assert daemon.handle_text("write it", voice=True) == ""
    # Real questions and errors are still spoken out loud.
    assert daemon.handle_text("log in", voice=True) == "Which account should I pick?"
    assert "couldn't find" in daemon.handle_text("save it", voice=True)
    router.end_control_mode()


def test_control_mode_voice_toggle_fast_screen_and_quiet_chat(tmp_path):
    from abdoh.local_skills import start_control, stop_control

    assert start_control("control my laptop")
    assert start_control("turn on control mode")
    assert start_control("take control of my screen")
    assert not start_control("how do I control my laptop?")
    assert stop_control("stop controlling")
    assert stop_control("turn off control mode")
    assert not stop_control("how do I stop controlling the volume?")
    for said in ("don't stop controlling", "close the Control Panel", "cancel my remote control"):
        assert not stop_control(said), said

    daemon, router, _, bus = make_daemon(
        tmp_path,
        "ACTION do: click 100,100 | Save\nSaved.",
    )
    daemon.cfg.draw_on_screen = False
    hands = FakeHands()
    daemon._hands = Controller(hands, sleep=lambda s: None)
    screen._seen = SEEN

    # Turn Control Mode on locally (instant, no AI call).
    reply = daemon.handle_text("control my laptop", voice=True)
    assert "Control mode is on" in reply
    assert router.control_mode is True
    assert daemon.keeps_listening() is True
    bus.pending_events()  # drain startup events

    # Voice command during Control Mode: Turn 1 gets the screenshot immediately, runs in 1 AI
    # call, stays silent on routine completion, and does not spam Abdoh's Home chat history.
    reply2 = daemon.handle_text("click save", voice=True)
    assert reply2 == ""
    assert hands.done == [("click", -1798, 122, "left", 1)]
    history = [v for k, v in bus.pending_events() if k == "history"]
    assert history == []  # no chat spam during hands-free voice control

    # Stop Control Mode locally.
    reply3 = daemon.handle_text("stop controlling", voice=True)
    assert "control mode is off" in reply3.lower()
    assert router.control_mode is False
    assert daemon.keeps_listening() is False


def test_watch_mode_allows_control_and_pauses_background_watch(tmp_path):
    daemon, router, _, _ = make_daemon(tmp_path, "ACTION watch: shopping | suggestions\nWatching.")
    daemon.cfg.draw_on_screen = False
    daemon.handle_text("watch me shop")
    assert "ACTION do:" in router._watching_note()
    hands = FakeHands()
    daemon._hands = Controller(hands)
    daemon._hands.start()
    assert daemon._watch_busy() is True
    daemon._hands.end()
    router.end_watch()


def test_phone_notify_note_false_sends_push_without_duplicate_note():
    from test_phone_push import away_hub

    bus, hub, push, _ = away_hub()
    text = "I checked CMS and found your points."
    hub.take("phone_notify", {"title": "Abdoh", "text": text, "for": "p1", "note": False})
    assert push.sent == [("p1", {"title": "Abdoh", "body": text, "tag": "abdoh", "open": "chat"},
                          "normal")]  # fmt: skip
    notes = [e for e in hub.events(0, wait=0)["events"] if e["type"] == "note"]
    assert notes == []


def test_active_point_follows_both_mouse_and_window_switches(monkeypatch):
    state = {"mouse": (100, 100), "fg": (2500, 400), "hwnd": 111}
    monkeypatch.setattr(screen, "mouse_point", lambda: state["mouse"])
    monkeypatch.setattr(screen, "foreground_center", lambda: state["fg"])
    monkeypatch.setattr(screen, "_track_mouse", None)
    monkeypatch.setattr(screen, "_track_hwnd", 0)
    monkeypatch.setattr(screen, "_track_source", "mouse")

    class _FakeUser32:
        def GetForegroundWindow(self):
            return state["hwnd"]

    class _FakeWindll:
        user32 = _FakeUser32()

    import ctypes

    monkeypatch.setattr(ctypes, "windll", _FakeWindll(), raising=False)

    # First call anchors mouse and hwnd; mouse wins initially.
    assert screen._active_point() == (100, 100)
    # Alt+Tab to a window on Monitor 2 without moving the mouse -> switches to foreground window.
    state["hwnd"] = 222
    assert screen._active_point() == (2500, 400)
    # Next poll with neither moving keeps Monitor 2.
    assert screen._active_point() == (2500, 400)
    # Moving the mouse on Monitor 1 switches right back to Monitor 1.
    state["mouse"] = (150, 120)
    assert screen._active_point() == (150, 120)


def test_control_mode_fast_endpointing_and_speculative_capture(tmp_path):
    from fakes import FakeMic, FakeTranscriber, FakeWakeWord, silent_block, tone_block

    from abdoh.audio.listener import CONTROL_SILENCE_SECONDS, listen_for_request
    from abdoh.speech.tts import FakeSpeaker

    # 3 blocks of speech (0.3s) + 5 blocks of silence (0.5s > 0.40s control silence, < 1.2s lesson)
    blocks = [tone_block()] * 3 + [silent_block()] * 5 + [tone_block()] * 20
    mic = FakeMic(blocks)
    events = []

    class TrackingTranscriber(FakeTranscriber):
        def transcribe(self, audio):
            events.append("transcribe")
            return super().transcribe(audio)

    class TrackingWake(FakeWakeWord):
        def __init__(self):
            super().__init__(fire_on=None)
            self.resets = 0

        def reset(self):
            self.resets += 1

    wake = TrackingWake()
    stt = TrackingTranscriber(["scroll down"])
    cfg = Config(app_dir=tmp_path, silence_seconds=0.8)
    heard_once = [False]

    def hear(block):
        if not heard_once[0]:
            heard_once[0] = True
            return True
        return False

    text = listen_for_request(
        mic,
        wake,
        stt,
        FakeSpeaker(),
        cfg,
        hear=hear,
        fast_speech=lambda: True,
        on_speech_end=lambda: events.append("speech_end"),
    )
    assert text == "scroll down"
    assert events == ["speech_end", "transcribe"]  # speculative capture starts before STT!
    assert wake.resets == 0  # skipped wake-word reset while in Control Mode
    # Stopped right after ~0.4s silence instead of consuming the trailing 20 blocks.
    assert len(mic.blocks) >= 15
    assert CONTROL_SILENCE_SECONDS == 0.40

    # Silent Control Mode turns clear the 0.8s post-speech cooldown immediately, and speculative
    # captures are reused by _capture_screen().
    daemon, router, _, _ = make_daemon(tmp_path)
    daemon.cfg.draw_on_screen = False
    router.start_control_mode()
    daemon._spoke = False
    before = time.monotonic()
    daemon._quiet_for_hearing()
    assert daemon._hear_from <= before + 0.05

    fresh_calls = []
    daemon._capture_screen_fresh = lambda: (fresh_calls.append(1), b"PRE_JPG")[1]
    daemon._on_control_speech_end()
    assert daemon._capture_screen() == b"PRE_JPG"
    assert len(fresh_calls) == 1  # reused the speculative capture without capturing twice!
    router.end_control_mode()


def test_control_mode_direct_fast_path_skips_llm_and_keeps_risky_guard(tmp_path):
    from abdoh.control.fast import direct_step

    # Direct step parser handles unambiguous scroll, keys, shortcuts, and direct typing.
    assert direct_step("scroll down") == "scroll down 3"
    assert direct_step("scroll up a lot") == "scroll up 8"
    assert direct_step("scroll down 6") == "scroll down 6"
    assert direct_step("press enter") == "key enter"
    assert direct_step("copy") == "key ctrl+c"
    assert direct_step("undo") == "key ctrl+z"
    assert direct_step("new tab") == "key ctrl+t"
    assert direct_step("open a new tab") == "key ctrl+t"
    assert direct_step("Uh open a new tab.") == "key ctrl+t"
    assert direct_step("Ah okay got it. Okay now close that tab.") == "key ctrl+w"
    assert direct_step("press ctrl s") == "key ctrl+s"
    assert direct_step("type hello world", "type Hello World") == "type | Hello World"
    # Targeted or ambiguous requests MUST fall through to the vision LLM.
    assert direct_step("write hello in notepad", "write hello in notepad") is None
    assert direct_step("write it") is None
    assert direct_step("save it") is None
    assert direct_step("click save") is None

    # End-to-end in Control Mode: zero LLM calls and zero screenshots for direct commands!
    router, brain, shots, _ = make_router(tmp_path, "SHOULD NOT BE CALLED")
    hooks = Hooks(router, ask={"key delete"})
    router.start_control_mode()
    assert router.handle("scroll down") == ""
    assert router.handle("press enter") == ""
    assert router.handle("type Hello there") == ""
    assert [s for s, _ in hooks.steps] == ["scroll down 3", "key enter", "type | Hello there"]
    assert brain.asked == [] and shots == []

    # Risky direct commands (like Delete in Explorer / Enter in chat) still ask first!
    assert router.handle("press delete") == "Should I click Send?"
    assert router.handle("yes") == ""
    assert hooks.steps[-1] == ("key delete", True)
    router.end_control_mode()


def test_control_mode_compound_fast_path_and_exact_uia_click(tmp_path):
    from abdoh.control.fast import direct_element_step, direct_steps

    els = Elements(
        [
            Element(1, "button", "Settings", (10, 10, 90, 40)),
            Element(2, "button", "Edit", (100, 10, 150, 40)),
            Element(3, "button", "Edit", (200, 10, 250, 40)),  # ambiguous duplicate
            Element(4, "button", "Send", (300, 10, 360, 40)),
            Element(5, "text", "Status", (10, 50, 90, 70)),  # non-clickable plain text
        ]
    )
    assert direct_element_step("click Settings", els) == "click #1 | Settings"
    assert direct_element_step("double click the settings button", els) == "double #1 | Settings"
    assert direct_element_step("click Edit", els) is None  # ambiguous -> LLM
    assert direct_element_step("click Status", els) is None  # plain text -> LLM
    assert direct_steps("select all and copy") == ["key ctrl+a", "key ctrl+c"]
    assert direct_steps("type hello and press enter", "type Hello and press enter") == [
        "type | Hello",
        "key enter",
    ]
    # Natural English with "and" inside typed text stays a single type step!
    assert direct_steps("type cats and dogs", "type cats and dogs") == ["type | cats and dogs"]

    router, brain, shots, _ = make_router(tmp_path, "SHOULD NOT BE CALLED")
    hooks = Hooks(router, ask={"click #4 | Send"})
    router.control_elements = lambda: els
    router.start_control_mode()
    assert router.handle("click Settings") == ""
    assert router.handle("select all and copy") == ""
    assert [s for s, _ in hooks.steps] == ["click #1 | Settings", "key ctrl+a", "key ctrl+c"]
    assert brain.asked == [] and shots == []
    # Risky UIA fast-click ("Send") still asks first!
    assert router.handle("click Send") == "Should I click Send?"
    assert router.handle("yes") == ""
    assert hooks.steps[-1] == ("click #4 | Send", True)
    router.end_control_mode()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own keyboard")
def test_a_character_that_needs_altgr_is_typed_as_it_is(monkeypatch):
    import ctypes

    from abdoh.control import hands

    german = {"@": 0x0651, "s": 0x53, "?": 0x01DB}  # what Windows says for a German keyboard
    monkeypatch.setattr(ctypes.windll.user32, "VkKeyScanW", lambda ch: german[ch])
    vk = hands._api().vk
    assert vk("@") == (None, False)  # not the Q its key would write without AltGr
    assert vk("s") == (0x53, False) and vk("?") == (0xDB, True)


def test_fast_batched_typing_for_browsers_and_safe_per_char_for_notepad(monkeypatch):
    import threading

    from abdoh.control import Controller
    from abdoh.control import hands as hands_mod
    from abdoh.control.steps import Step

    calls = []

    class StubApi:
        def send(self, events):
            calls.append(len(events))

        def press(self, vk):
            return [("key", vk, False), ("key", vk, True)]

        def unicode(self, ch):
            return [("unicode", ch)]

        def cursor(self):
            return (0, 0)

        def tick(self):
            return 1000

        def last_input(self):
            return 1000

    monkeypatch.setattr(hands_mod, "_api", lambda: StubApi())
    monkeypatch.setattr(hands_mod.sys, "platform", "win32")
    monkeypatch.setattr(hands_mod.time, "sleep", lambda _: None)

    wh = hands_mod.Win32Hands()
    ctrl = Controller(hands=wh, sleep=lambda _: None)
    ctrl.start()

    # Browser ("msedge"): 24 chars sent in 3 batches of 8 (15-30x faster in real time).
    calls.clear()
    assert ctrl.run(Step("type", text="a" * 24), program="msedge").kind == "done"
    assert calls == [8, 8, 8]

    # Win11 Notepad ("notepad"): stays 1 char per SendInput call to avoid WinUI 3 drops.
    calls.clear()
    assert ctrl.run(Step("type", text="hello"), program="notepad").kind == "done"
    assert calls == [1, 1, 1, 1, 1]

    # Fast mode still honors stop_event cleanly between batches.
    calls.clear()
    stop = threading.Event()
    stop.set()
    wh.type("a" * 24, stop=stop, fast=True)
    assert calls == []


def test_control_mode_does_not_split_compound_instructions_into_two_turns(tmp_path):
    router, brain, shots, _ = make_router(
        tmp_path,
        "ACTION do: key tab enter\nACTION do: done\n",
        "SHOULD NOT BE CALLED",
    )
    hooks = Hooks(router)
    router.start_control_mode()
    list(router.handle("Start a new test and do it again, don't stop."))
    # Handled in ONE Turn-1 screen call instead of splitting on " and " into 2 turns.
    assert len(brain.asked) == 1
    assert brain.asked[0][1] == b"PNG"
    assert "Start a new test and do it again" in brain.asked[0][0]
    assert hooks.steps == [("key tab enter", False)]
    router.end_control_mode()


def test_keep_going_encouragement_does_not_abort_active_control():
    from abdoh.local_skills import is_keep_going

    assert is_keep_going("Continue.")
    assert is_keep_going("Keep continuing!")
    assert is_keep_going("No, continue.")
    assert is_keep_going("Why are you stopping? Continue!")
    assert is_keep_going("Don't stop, keep going.")
    assert not is_keep_going("Stop")
    assert not is_keep_going("Stop controlling")
    assert not is_keep_going("Click the submit button")
    assert not is_keep_going("Type hello")


def test_parse_screen_and_focus_steps():
    s = parse("screen 2", None)
    assert s.verb == "screen" and s.text == "2" and s.said() == "moved the mouse to screen 2"
    assert parse("monitor middle", None).verb == "screen"
    assert parse("display left", None).text == "left"
    assert parse("move to the middle monitor", None) == parse("screen middle", None)
    assert parse("move to screen 3", None).text == "3"
    assert parse("switch to the left screen", None).verb == "screen"
    f = parse("focus Brave", None)
    assert f.verb == "focus" and f.text == "Brave" and f.said() == "focused Brave"
    assert parse("switch to Notepad", None).verb == "focus"
    with pytest.raises(StepError):
        parse("screen", None)
    with pytest.raises(StepError):
        parse("focus", None)


def test_direct_control_fast_path_for_screen_switching(tmp_path):
    from abdoh.control.fast import direct_steps

    assert direct_steps("go to screen 2") == ["screen 2"]
    assert direct_steps("go with the mouse to the middle monitor") == ["screen middle"]
    assert direct_steps("move the mouse to the left screen") == ["screen left"]
    assert direct_steps("switch to the laptop monitor") == ["screen laptop"]
    assert direct_steps("next monitor") == ["screen next"]
    assert direct_steps("previous screen") == ["screen previous"]
    assert direct_steps("screen 3") == ["screen 3"]

    # UI screens, window moves, display power, and compound tasks stay on the AI / system skills.
    assert direct_steps("go to the login screen") is None
    assert direct_steps("go to the settings screen") is None
    assert direct_steps("go to the middle monitor and open a new tab") is None
    assert direct_steps("turn off screen 2") is None
    assert direct_steps("move chrome to screen 2") is None

    # Unknown monitor nickname falls back to the LLM cleanly instead of failing.
    router, brain, _, _ = make_router(tmp_path, "ACTION do: click 500,500\nACTION do: done\n")
    hooks = Hooks(router)
    orig_control = hooks.control

    def control_with_unknown_screen(line, confirmed):
        if line == "screen unknownbox":
            return Outcome("error", "I couldn't find screen 'unknownbox'.")
        return orig_control(line, confirmed)

    router.on_control = control_with_unknown_screen
    router.start_control_mode()
    list(router.handle("go to the unknownbox screen"))
    assert len(brain.asked) == 1
    router.end_control_mode()


def test_daemon_moves_mouse_across_monitors_and_reports_open_windows(tmp_path, monkeypatch):
    from abdoh.displays import Displays, Monitor
    from abdoh.system import OpenWindow

    m1 = Monitor("m1", "", True, True, False, (-3840, 0, 1920, 1080), r"\\.\DISPLAY1")
    m2 = Monitor("m2", "HP 32f", False, True, False, (-1920, 0, 1920, 1080), r"\\.\DISPLAY5")
    m3 = Monitor("m3", "C34H89x", False, True, True, (0, 0, 3440, 1440), r"\\.\DISPLAY6")

    class FakeDisplayBackend:
        def monitors(self):
            return [m1, m2, m3]

    class FakeSystem:
        def __init__(self):
            self.focused = []

        def open_windows(self):
            return [
                OpenWindow(
                    10, "Editor - VS Code", "code", (-3800, 10, 1800, 1000), foreground=True
                ),
                OpenWindow(20, "Amazon.de - Brave", "brave", (-1920, 0, 1920, 1040)),
            ]

        def app_windows(self, name, own=False, titles=True):
            if "brave" in name.lower():
                return [(20, "Amazon.de - Brave", "brave")]
            return []

        def focus_app(self, name):
            self.focused.append(name)
            return "Amazon.de - Brave"

        def window_rect(self, hwnd):
            return (-1920, 0, 1920, 1040)

    from abdoh.computer import Computer

    daemon, _, _, _ = make_daemon(tmp_path)
    fake_sys = FakeSystem()
    daemon.router.computer = Computer(
        displays=Displays(tmp_path / "displays.json", FakeDisplayBackend()),
        system=fake_sys,
    )
    watched = []

    class FakeOverlay:
        def watching(self, rect):
            watched.append(rect)

        def draw(self, marks):
            pass

    daemon._ink = FakeOverlay()
    monkeypatch.setattr(screen, "_seen", Seen(m1.rect, (1568, 882)))
    monkeypatch.setattr(screen, "mouse_point", lambda: (-3000, 500))
    hands = FakeHands()
    daemon._hands = Controller(hands, sleep=lambda s: None)
    daemon._hands.start()

    # 1. Picture note includes all 3 monitors, spatial roles, which one is shown, and open apps.
    note = daemon._picture_note()
    assert "Screen 1 (left, Laptop screen) [SHOWING THIS SCREEN]:" in note
    assert 'VS Code "Editor" [active]' in note
    assert 'Screen 2 (middle, HP 32f): Brave "Amazon.de"' in note
    assert "Screen 3 (right, C34H89x): desktop" in note

    # 2. `ACTION do: screen middle` moves mouse to middle monitor center and pins active capture.
    outcome = daemon._control_step("screen middle", False)
    assert outcome.kind == "done" and "screen 2" in outcome.text.lower()
    assert hands.done[-1] == ("move", -960, 540)
    assert daemon._control_monitor == m2.rect
    assert daemon._pinned_control_point() == (-960, 540)
    assert watched[-1] == m2.rect

    # 3. `ACTION do: focus Brave` focuses Brave, moves mouse onto it, and keeps glow on Screen 2.
    outcome = daemon._control_step("focus Brave", False)
    assert outcome.kind == "done" and "Brave" in outcome.text
    assert fake_sys.focused == ["Brave"]
    assert hands.done[-1] == ("move", -960, 520)
    assert not daemon._hands.user_moved()

    # 4. External window action guards synthetic input and clears pinned monitor for next capture.
    daemon._control_external("window", True)
    assert daemon._hands.busy is True
    daemon._control_external("window", False)
    assert daemon._hands.busy is False
    assert daemon._control_monitor is None

    # 5. Ending control session cleans up pinned monitor state.
    daemon._control_monitor = m3.rect
    daemon._control_session(False)
    assert daemon._control_monitor is None


def test_a_step_before_any_look_takes_the_look_first(tmp_path, monkeypatch):
    """Sonnet pressed "0" without looking and the step was dropped in silence (2026-12-20)."""
    monkeypatch.setattr(screen, "last_seen", lambda: None)
    router, brain, shots, _ = make_router(
        tmp_path,
        "ACTION do: key 0\nACTION do: done",
        "ACTION do: key 0",
        "It's back at the start.",
    )
    hooks = Hooks(router)
    said = " ".join(router.handle("play the song from the beginning"))
    assert [s for s, _ in hooks.steps] == ["key 0"]
    assert said == "It's back at the start."
    assert brain.asked[0][1] is None and brain.asked[1][1] == b"PNG"


def test_a_dropped_action_is_never_silence(tmp_path):
    from abdoh.router import REFUSED_SAID

    router, _, _, _ = make_router(tmp_path, "ACTION hyperdrive: now")
    assert " ".join(router.handle("go")) == REFUSED_SAID


def test_asked_from_the_phone_the_phone_watches_it_live(tmp_path):
    """On a phone call, "control my laptop and open my notes": the phone shows the screen live
    by itself while Abdoh's hands work ("follow": it moves to another screen with them)."""
    from test_phone import Recorder

    daemon, _, _, _ = make_daemon(tmp_path)
    seen = Recorder(daemon.bus)
    daemon._hands = Controller(FakeHands(), sleep=lambda s: None)
    daemon._phone_turn = True
    daemon._control_session(True)
    daemon._control_session(True)  # already on: once
    daemon._control_session(False)
    assert seen.of("phone_live") == [{"screen": "follow"}]
    daemon._phone_turn = False  # asked on the laptop: nothing for the phone
    daemon._control_session(True)
    daemon._control_session(False)
    assert seen.of("phone_live") == [{"screen": "follow"}]


def test_the_phones_follow_goes_with_abdohs_hands(monkeypatch):
    """Abdoh moved the mouse to the middle screen ("go to the mid monitor"): the screen in use
    is there now, for the phone's Follow as for Abdoh's own look, though the window in front
    stays on the laptop's screen."""
    from abdoh.phone.live import Grabber

    middle, laptop = (2400, 500), (300, 400)
    monkeypatch.setattr(screen, "mouse_point", lambda: middle)
    monkeypatch.setattr(screen, "foreground_center", lambda: laptop)
    monkeypatch.setattr(screen, "front_window", lambda: screen.FrontWindow())
    screen.set_active_point(middle)
    assert Grabber().front_point() == middle
