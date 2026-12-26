"""Story 194: Abdoh's own window by name ("close yourself" hides it in the tray), and a mode's
button that finds apps already open: asked at the computer, a call or a message on the phone,
and opened as usual when nobody answers."""

from types import SimpleNamespace

import pytest
from test_already_open import ON_WIDE, Windows, router
from test_daemon import make_daemon
from test_phone import Recorder, make_hub

from abdoh.commands.actions import ActionError, claude_action, parse_window, system_action
from abdoh.daemon import CALL_WAIT_SECONDS, OPEN_WAIT_SECONDS
from abdoh.events import Bus
from abdoh.local_skills import LocalSkills
from abdoh.phone.hub import PhoneError
from abdoh.ui.quick import QuickBox


class SizedWindows(Windows):
    def __init__(self, **apps):
        super().__init__(**apps)
        self.sized = []

    def size_window(self, hwnd, action):
        self.sized.append((hwnd, action))

    def close_app(self, name):
        return len(self.app_windows(name))


def own(tmp_path, **apps):
    windows = SizedWindows(**apps)
    r, computer, started = router(tmp_path, windows)
    told = []
    computer.own_window = told.append
    return computer, windows, told, started


# ----- Abdoh's own window, by name -----


def test_abdoh_by_its_names(tmp_path):
    computer, _, told, started = own(tmp_path)
    for name in ("Abdoh", "yourself", "your window", "Abdoh's window", "the assistant"):
        assert computer.is_abdoh(name), name
    assert not computer.is_abdoh("Chrome") and not computer.is_abdoh("")
    assert computer.is_open("Abdoh")  # in the tray too
    assert computer.close_app("Abdoh") == 1
    computer.focus_app("yourself")
    computer.size_app("Abdoh", "maximize")
    computer.size_app("abdoh", "minimize")
    computer.open_app("Abdoh")
    computer.launch("Abdoh")
    assert told == ["hide", "show", "maximize", "minimize", "show", "show"]
    assert started == []  # never a second Abdoh


def test_other_apps_by_name(tmp_path):
    computer, windows, told, _ = own(tmp_path, chrome=[(7, ON_WIDE, "")])
    computer.size_app("Chrome", "minimize")
    computer.size_app("Chrome", "hide")  # only Abdoh hides in the tray: Chrome minimizes
    computer.size_app("Chrome", "maximize")
    assert windows.sized == [(7, "minimize"), (7, "minimize"), (7, "maximize")]
    with pytest.raises(ActionError, match="isn't open"):
        computer.size_app("Notion", "minimize")
    assert told == []


def test_said_to_abdoh(tmp_path):
    computer, windows, told, _ = own(tmp_path, chrome=[(7, ON_WIDE, "")])
    skills = LocalSkills(computer, last_reply=lambda: "", allow_power=lambda: True)
    for said in (
        "close yourself", "hide yourself", "hide abdoh to the tray", "close abdoh",
        "minimize abdoh", "maximize yourself", "show yourself", "bring up abdoh",
    ):  # fmt: skip
        skills.handle(said, said)
    assert told == ["hide", "hide", "hide", "hide", "minimize", "maximize", "show", "show"]
    skills.handle("minimise chrome", "minimise chrome")
    assert windows.sized == [(7, "minimize")]


def test_claude_and_your_commands(tmp_path):
    computer, windows, told, _ = own(tmp_path, chrome=[(7, ON_WIDE, "")])
    assert parse_window("minimize Chrome") == ("minimize", "chrome")
    assert parse_window("minimize") == "minimize"
    assert parse_window("Chrome to 2 left") == ("chrome", "2", "left")
    claude_action("window", "close Abdoh", computer)
    claude_action("window", "hide yourself", computer)
    claude_action("window", "maximize Chrome", computer)
    assert told == ["hide", "hide"] and windows.sized == [(7, "maximize")]
    with pytest.raises(ActionError, match="Say which app"):
        claude_action("window", "close", computer)
    claude_action("window", "close Chrome", computer)  # asked politely: the app offers to save
    system_action("window", "close Chrome", computer)


def test_the_window_does_it():
    from abdoh.ui.app import WebWindow

    class Page:
        def __init__(self):
            self.did = []

        def __getattr__(self, name):
            return lambda: self.did.append(name)

    window = WebWindow.__new__(WebWindow)
    window.window, window.bus = Page(), Bus(ui_attached=False)
    window.quick = QuickBox(window.bus, None)
    for action in ("hide", "minimize", "maximize", "restore", "show"):
        window.route("own_window", action)
    assert window.window.did == ["hide", "minimize", "show", "maximize", "show", "restore",
                                 "show"]  # fmt: skip


# ----- a mode's button, with apps already open -----


class Modes:
    def __init__(self, computer):
        self.computer = computer

    def activate(self, name):
        self.computer.launch("Chrome")
        self.computer.launch("Notion")
        return f"{name} mode is on."

    def deactivate(self):
        return "Back to normal."

    def names(self):
        return ["Work"]


class Hub:
    def __init__(self, here):
        self._here = here

    def here(self, phone):
        return self._here


def mode_daemon(tmp_path, here=None):
    windows = Windows(chrome=[(1, ON_WIDE, "maximized")])
    r, computer, started = router(tmp_path, windows)
    bus = Bus(ui_attached=False)
    seen = Recorder(bus)
    daemon = make_daemon(r, bus=bus)
    daemon.modes = Modes(computer)
    timers = []
    daemon.start_timer = lambda seconds, what: timers.append((seconds, what))
    if here is not None:
        daemon.phone = SimpleNamespace(hub=Hub(here))
    return daemon, seen, started, timers


def phone_button(daemon):
    daemon.handle_request("phone_control", {"kind": "mode", "value": "Work", "phone": "p1"})


def test_the_windows_button_asks_as_if_it_was_said(tmp_path):
    daemon, _, started, timers = mode_daemon(tmp_path)
    daemon.handle_request("mode", "Work")
    assert started == ["Notion"]
    assert daemon.speaker.said[0].startswith("Work mode is on. Chrome is already open")
    assert daemon._take_listen_now() is True and timers == []
    daemon.router.handle("open a new one")
    assert started == ["Notion", "Chrome"]


def test_the_phones_button_away_a_message_then_it_opens(tmp_path):
    daemon, seen, started, timers = mode_daemon(tmp_path, here=False)
    phone_button(daemon)
    assert started == ["Notion"]
    question = seen.of("phone_question")[0]
    assert question["for"] == "p1" and "Chrome is already open" in question["text"]
    assert seen.of("phone_call") == [] and [t[0] for t in timers] == [OPEN_WAIT_SECONDS]
    timers[0][1]()  # two minutes, no answer
    assert started == ["Notion", "Chrome"]
    assert "Abdoh: No answer, so I opened Chrome as usual." in seen.of("history")
    assert seen.of("phone_note")[-1]["for"] == "p1"


def test_an_answer_in_time_wins(tmp_path):
    daemon, _, started, timers = mode_daemon(tmp_path, here=False)
    phone_button(daemon)
    daemon.router.handle("no it's fine")
    timers[0][1]()
    assert started == ["Notion"]


def test_in_the_app_it_calls(tmp_path):
    daemon, seen, started, timers = mode_daemon(tmp_path, here=True)
    phone_button(daemon)
    rang = seen.of("phone_call")[0]
    assert rang["for"] == "p1" and "Chrome is already open" in rang["text"]
    assert seen.of("phone_question") == [] and [t[0] for t in timers] == [CALL_WAIT_SECONDS]
    daemon.handle_request("phone_call_answer", {"id": rang["id"], "outcome": "answered"})
    assert seen.of("phone_question") == [] and timers[-1][0] == OPEN_WAIT_SECONDS
    timers[0][1]()  # the watchdog: it was answered, nothing more
    assert seen.of("phone_question") == []
    timers[-1][1]()  # answered, but said nothing about it
    assert started == ["Notion", "Chrome"]


@pytest.mark.parametrize("outcome", ["declined", "missed"])
def test_a_declined_or_missed_call_asks_in_a_message(tmp_path, outcome):
    daemon, seen, started, timers = mode_daemon(tmp_path, here=True)
    phone_button(daemon)
    which = seen.of("phone_call")[0]["id"]
    daemon.call_answered(which + 1, outcome)  # another call: not this one
    assert seen.of("phone_question") == []
    daemon.call_answered(which, outcome)
    assert "Chrome is already open" in seen.of("phone_question")[0]["text"]
    assert timers[-1][0] == OPEN_WAIT_SECONDS
    timers[-1][1]()
    assert started == ["Notion", "Chrome"]


def test_no_word_from_the_phone_is_a_missed_call(tmp_path):
    daemon, seen, _, timers = mode_daemon(tmp_path, here=True)
    phone_button(daemon)
    timers[0][1]()  # the phone never said what happened to the call
    assert seen.of("phone_question") and timers[-1][0] == OPEN_WAIT_SECONDS


def test_nothing_open_nothing_asked(tmp_path):
    daemon, seen, started, timers = mode_daemon(tmp_path, here=True)
    daemon.router.computer._system = Windows()
    phone_button(daemon)
    assert started == ["Chrome", "Notion"] and timers == []
    assert seen.of("phone_call") == [] and "Abdoh: Work mode is on." in seen.of("history")


# ----- the phone's side -----


def test_the_hub_rings_and_hears_back():
    bus, hub = make_hub(modes=lambda: ["Work"])
    hub.take("phone_call", {"id": 3, "for": "p1", "text": "Chrome is open.", "seconds": 30})
    event = hub.events(0, wait=0)["events"][-1]
    assert event["type"] == "call" and event["for"] == "p1" and event["id"] == 3
    hub.call_answer(3, "declined")
    assert bus.next_request(0) == ("phone_call_answer", {"id": 3, "outcome": "declined"})
    with pytest.raises(PhoneError):
        hub.call_answer(3, "exploded")
    hub.control("mode", "Work", phone="p1")
    assert bus.next_request(0)[1]["phone"] == "p1"


def test_the_page_says_how_the_call_went(tmp_path):
    from test_phone import call, make_app, paired

    bus, _, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    _, data = call(app, "POST", "/api/call", key=key, body={"id": 4, "outcome": "missed"})
    assert data == {"ok": True}
    assert bus.next_request(0) == ("phone_call_answer", {"id": 4, "outcome": "missed"})
    response, _ = call(app, "POST", "/api/call", key=key, body={"id": "x", "outcome": "missed"})
    assert response.status >= 400


def test_close_camera_means_the_camera_app_not_a_tab_that_mentions_it():
    from abdoh.system import closest_windows

    windows = [
        (1, "Camera", "applicationframehost"),
        (2, "Camera setup guide - Chrome", "chrome"),
        (3, "Camera", "windowscamera"),
    ]
    assert [w[0] for w in closest_windows(windows, "the camera app")] == [1, 3]
    only_tabs = [(2, "Camera setup guide - Chrome", "chrome")]
    assert closest_windows(only_tabs, "camera") == []  # a tab: the browser stays open
    assert closest_windows(only_tabs, "chrome") == only_tabs
    notes = [(6, "camera list - Notepad", "notepad"), (7, "old camera list - Word", "winword")]
    assert [w[0] for w in closest_windows(notes, "camera")] == [6]
    assert [w[0] for w in closest_windows([(5, "Notes", "notepad")], "notepad")] == [5]
