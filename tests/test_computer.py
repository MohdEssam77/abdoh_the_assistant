import pytest

from abdoh.commands.actions import ActionError
from abdoh.computer import (
    App,
    AppIndex,
    Computer,
    Timers,
    parse_duration,
    press_media_key,
    spoken_length,
)


@pytest.mark.parametrize(
    "text, seconds, label",
    [
        ("5 minutes", 300, "5 minute"),
        ("set a timer for five minutes", 300, "5 minute"),
        ("twenty five minutes", 1500, "25 minute"),
        ("a minute", 60, "1 minute"),
        ("1 hour 30 minutes", 5400, "1 hour 30 minute"),
        ("an hour and a half", 5400, "1 and a half hour"),
        ("half an hour", 1800, "30 minute"),
        ("90 seconds", 90, "90 second"),
        ("2.5 minutes", 150, "2.5 minute"),
        ("10 secs", 10, "10 second"),
        ("Set a timer for 3 minutes.", 180, "3 minute"),
        ("a quarter of an hour", 900, "15 minute"),
        ("three quarters of an hour", 2700, "45 minute"),
        ("half a minute", 30, "30 second"),
        ("one and a half hours", 5400, "1 and a half hour"),
        ("two and a half minutes", 150, "2 and a half minute"),
        ("an hour and a quarter", 4500, "1 hour 15 minute"),
        ("one hundred and twenty minutes", 7200, "120 minute"),
        ("a couple of minutes", 120, "2 minute"),
        ("5min", 300, "5 minute"),
        ("1h30m", 5400, "1 hour 30 minute"),
        ("an hour thirty", 5400, "1 hour 30 minute"),
        ("1½ hours", 5400, "1.5 hour"),
        ("set a second timer for 10 minutes", 600, "10 minute"),
    ],
)
def test_parse_duration(text, seconds, label):
    assert parse_duration(text) == (seconds, label)


@pytest.mark.parametrize(
    "text",
    [
        "banana",
        "set a timer",
        "a few minutes",
        # more than one timer, or not clear which: the AI's work
        "set a timer for 5 minutes and another for 10 minutes",
        "set two 5 minute timers",
        "five ten minutes",
    ],
)
def test_parse_duration_without_a_clear_duration(text):
    assert parse_duration(text) is None


def test_only_a_length_and_how_it_is_said():
    assert parse_duration("in about 20 minutes", only=True) == (1200, "20 minute")
    assert parse_duration("in 20 minutes at the gym", only=True) is None
    assert spoken_length("1 minute") == "1 minute"
    assert spoken_length("1 hour 15 minute") == "1 hour 15 minutes"
    assert spoken_length("1 and a half hour") == "1 and a half hours"


class FakeTimer:
    started: list = []

    def __init__(self, seconds, function, args=()):
        self.seconds, self.function, self.args = seconds, function, args
        self.daemon = False
        self.cancelled = False

    def start(self):
        FakeTimer.started.append(self)

    def cancel(self):
        self.cancelled = True

    def is_alive(self):
        return not self.cancelled

    def fire(self):
        self.function(*self.args)


def test_the_ai_makes_a_timer_longer():
    timers = Timers(print, FakeTimer, clock=lambda: 1000.0)
    computer = Computer(timers=timers)
    computer.timer("10 minutes")
    computer.timer("1 hour")
    assert computer.timer("add 5 minutes") == "Okay, your 10 minute timer has 15 minutes left."
    said = computer.timer("add half an hour to 1 hour")
    assert said == "Okay, your 1 hour timer has 1 hour 30 minutes left."
    assert [t["at"] for t in timers.items()] == [1900.0, 6400.0]
    with pytest.raises(ActionError, match="no 2 hour timer"):
        computer.timer("add 5 minutes to 2 hours")


def test_a_timer_gets_more_time_by_its_id():
    said, now = [], [1000.0]
    FakeTimer.started = []
    timers = Timers(said.append, FakeTimer, clock=lambda: now[0])
    timers.start("5 minutes")
    (first,) = timers.items()
    assert timers.more(first["id"], 300) and not timers.more("gone", 300)
    assert timers.items()[0] == {**first, "at": 1600.0}
    assert FakeTimer.started[0].cancelled and FakeTimer.started[-1].seconds == 600
    assert not timers.more(first["id"], 31 * 24 * 3600) and len(timers.items()) == 1  # too long
    FakeTimer.started[-1].fire()
    assert said == ["Your 5 minute timer is done."]
    assert not timers.more(first["id"], 300)


def test_timer_starts_and_announces_when_done():
    said = []
    FakeTimer.started = []
    timers = Timers(announce=said.append, start_timer=FakeTimer)
    assert timers.start("5 minutes") == "Okay, 5 minute timer starting now."
    (timer,) = FakeTimer.started
    assert timer.seconds == 300 and timer.daemon
    timer.fire()
    assert said == ["Your 5 minute timer is done."]


def test_a_timer_that_ended_while_the_computer_slept_rings_once():
    said, now = [], [1000.0]
    FakeTimer.started = []
    timers = Timers(announce=said.append, start_timer=FakeTimer, clock=lambda: now[0])
    timers.start("5 minutes")
    timers.start("2 hours")
    assert timers.ring_overdue() == 0
    now[0] += 3600  # it slept for an hour: the countdowns stood still
    assert timers.ring_overdue() == 1
    assert said == ["Your 5 minute timer is done."] and FakeTimer.started[0].cancelled
    FakeTimer.started[0].fire()  # its own countdown comes too late
    assert len(said) == 1 and [t["text"] for t in timers.items()] == ["2 hour timer"]


def test_a_timer_of_months_says_what_to_do_instead():
    with pytest.raises(ActionError, match="remind you on that day"):
        Timers(announce=print, start_timer=FakeTimer).start("2000 hours")


def test_cancel_timers():
    FakeTimer.started = []
    timers = Timers(announce=lambda t: None, start_timer=FakeTimer)
    assert timers.cancel_all() == "There's no timer running."
    timers.start("1 minute")
    assert timers.cancel_all() == "Timer cancelled."
    assert FakeTimer.started[0].cancelled


def test_timer_needs_a_duration():
    with pytest.raises(ActionError, match="how long"):
        Timers(announce=lambda t: None, start_timer=FakeTimer).start("soon")


def test_unknown_media_key():
    with pytest.raises(ActionError, match="don't know"):
        press_media_key("louder")


APPS = [
    App("Calculator", "Microsoft.WindowsCalculator!App"),
    App("Google Chrome", "Chrome"),
    App("Visual Studio Code", "Microsoft.VisualStudioCode"),
    App("Developer Command Prompt for VS 2022", "x"),
    App("Photos", "Microsoft.Windows.Photos!App"),
    App("Uninstall Zoom Workplace", "zoom-uninstall"),
    App("Zoom Workplace", "zoom"),
    App("Mail", "microsoft.windowscommunicationsapps!mail"),
    App("Notepad", "notepad"),
]


def index(apps=APPS):
    launched = []
    loads = []

    def loader():
        loads.append(1)
        return apps

    idx = AppIndex(loader=loader, launch=launched.append)
    idx.load()
    return idx, launched, loads


@pytest.mark.parametrize(
    "spoken, name",
    [
        ("calculator", "Calculator"),
        ("the calculator app", "Calculator"),
        ("chrome", "Google Chrome"),
        ("vs code", "Visual Studio Code"),
        ("zoom", "Zoom Workplace"),  # never the uninstaller
        ("my email", "Mail"),
        ("note pad", "Notepad"),
    ],
)
def test_find_apps_by_spoken_name(spoken, name):
    idx, _, _ = index()
    assert idx.find(spoken).name == name


@pytest.mark.parametrize("spoken", ["photoshop", "spotify", r"C:\Windows\System32\cmd.exe", ""])
def test_unknown_or_unsafe_names_find_nothing(spoken):
    idx, _, _ = index()
    assert idx.find(spoken) is None


def test_open_launches_the_matching_app():
    idx, launched, _ = index()
    assert idx.open("chrome") == "Google Chrome"
    assert launched == [App("Google Chrome", "Chrome")]
    with pytest.raises(ActionError, match="couldn't find an app called spotify"):
        idx.open("spotify")


def test_missing_app_reloads_the_list_only_when_stale(monkeypatch):
    idx, _, loads = index()
    assert idx.find("spotify") is None and len(loads) == 1  # fresh list: no reload
    monkeypatch.setattr(AppIndex, "REFRESH_SECONDS", -1)
    idx.find("spotify")
    assert len(loads) == 2


def test_find_cached_never_blocks_on_stale_refresh(monkeypatch):
    import threading
    import time

    started = threading.Event()
    release = threading.Event()
    calls = []

    def slow_loader():
        calls.append(1)
        if len(calls) > 1:
            started.set()
            release.wait(2.0)
        return [App("Calculator", "Calc")]

    idx = AppIndex(loader=slow_loader, launch=lambda a: None)
    idx.load()
    monkeypatch.setattr(AppIndex, "REFRESH_SECONDS", -1)

    t0 = time.perf_counter()
    assert idx.find_cached("controlling my screen again") is None
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.2  # returns immediately without waiting for slow_loader
    assert started.wait(1.0)
    # Concurrent call while refreshing does not spawn a second load.
    assert idx.find_cached("still unknown") is None
    release.set()
    time.sleep(0.05)
    assert len(calls) == 2


def test_loader_failure_means_no_apps():
    def broken():
        raise OSError("powershell missing")

    idx = AppIndex(loader=broken, launch=lambda a: None)
    idx.load()
    assert idx.find("calculator") is None


def test_computer_delegates():
    pressed, locked, urls = [], [], []
    idx, _, _ = index()
    timers = Timers(announce=lambda t: None, start_timer=FakeTimer)
    computer = Computer(
        timers=timers,
        apps=idx,
        press_key=pressed.append,
        lock=lambda: locked.append(1),
        open_url=lambda u: urls.append(u) or True,
    )
    computer.media(" Volume_Up ")
    computer.lock()
    computer.open_url("https://a.b")
    assert computer.open_app("notepad") == "Notepad"
    assert pressed == ["volume_up"] and locked == [1] and urls == ["https://a.b"]
    with pytest.raises(ActionError):
        Computer(apps=idx, open_url=lambda u: False).open_url("https://a.b")


def test_play_youtube_starts_the_top_video():
    urls = []
    computer = Computer(
        open_url=lambda u: urls.append(u) or True, find_video=lambda q: "abcdefghijk"
    )
    assert computer.play_youtube("bohemian rhapsody") == ""  # the video speaks for itself
    assert urls == ["https://www.youtube.com/watch?v=abcdefghijk"]


def test_play_youtube_falls_back_to_the_results_page():
    urls, searched = [], []
    computer = Computer(
        open_url=lambda u: urls.append(u) or True,
        find_video=lambda q: searched.append(q),  # finds nothing
    )
    assert computer.play_youtube(" lo-fi beats ") == "Here are the YouTube results."
    assert searched == ["lo-fi beats"]
    assert urls == ["https://www.youtube.com/results?search_query=lo-fi+beats"]
    with pytest.raises(ActionError):
        computer.play_youtube("  ")


def test_launch_for_your_own_commands(tmp_path):
    started = []
    idx, launched, _ = index()
    computer = Computer(apps=idx, start_app=started.append)
    computer.launch("calculator")  # an installed app (Store apps too)
    assert launched == [App("Calculator", "Microsoft.WindowsCalculator!App")]
    exe = tmp_path / "tool.exe"
    exe.write_text("")
    computer.launch(str(exe))  # a path is started as-is
    computer.launch("some-unknown-thing")  # left to Windows, like v1
    assert started == [str(exe), "some-unknown-thing"]
