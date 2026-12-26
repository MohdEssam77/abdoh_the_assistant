"""Commands and modes that start by themselves (ABDOH_EPIC_27.md, story 373)."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from test_daemon import StubRouter, make_daemon

from abdoh.commands.registry import CommandRegistry
from abdoh.events import Bus
from abdoh.starts import (
    COMMAND,
    MODE,
    Nothing,
    StartError,
    Starts,
    StartsByVoice,
    StartStore,
    There,
    because,
    checked,
    in_words,
    why_not,
)
from abdoh.starts_windows import App, OpenApps, fits

MONDAY = datetime(2026, 12, 21, 7, 30)
MORNING = {"kind": "time", "at": "weekdays 07:30"}
CODE = {"kind": "app", "app": "Visual Studio Code"}


class Clock:
    def __init__(self):
        self.now, self.day = 1000.0, MONDAY

    def __call__(self):
        return self.now


def starts(tmp_path, there=lambda kind, name: True):
    clock, ran = Clock(), []
    store = StartStore(tmp_path)
    return Starts(store, there, lambda s: ran.append(s.what), clock, lambda: clock.day), ran, clock


# ----- the file -----


def test_what_can_be_a_start():
    assert checked(COMMAND, {"kind": "time", "at": " Weekdays  7:30 "})["at"] == "weekdays 7:30"
    assert checked(MODE, {"kind": "app", "app": " VS  Code ", "until_closed": True}) == {
        "kind": "app", "app": "VS Code", "until_closed": True}  # fmt: skip
    assert checked(COMMAND, {"kind": "app", "app": "Slack", "until_closed": True}) == {
        "kind": "app", "app": "Slack"}  # fmt: skip
    assert checked(MODE, {"kind": "screen", "name": "TV", "gone": True})["gone"] is True
    for kind, when in [(MODE, MORNING), (COMMAND, {"kind": "time", "at": "sometimes"}),
                       (COMMAND, {"kind": "app", "app": " "}), (COMMAND, {"kind": "sound"}),
                       (COMMAND, {"kind": "moon"}), (COMMAND, None)]:  # fmt: skip
        with pytest.raises(StartError):
            checked(kind, when)


def test_in_words():
    said = [
        in_words(checked(COMMAND, w))
        for w in (
            MORNING,
            {"kind": "time", "at": "mon,fri 09:00"},
            CODE,
            {"kind": "screen"},
            {"kind": "screen", "name": "TV", "gone": True},
            {"kind": "sound", "name": "WH-1000XM4"},
        )
    ]
    assert said == [
        "on weekdays at 07:30",
        "on mon,fri at 09:00",
        "when Visual Studio Code opens",
        "when another screen is connected",
        "when TV is disconnected",
        "when WH-1000XM4 is connected",
    ]
    assert because(CODE) == "Visual Studio Code opened" and because(MORNING) == "it's 07:30"


def test_saved_renamed_and_kept_when_its_command_is_gone(tmp_path):
    store = StartStore(tmp_path)
    assert store.all() == [] and not store.path.exists()  # nothing set up: no file
    [one] = store.set(COMMAND, "Good morning", [{"when": MORNING}])
    store.set(MODE, "Good morning", [{"when": CODE}])  # a mode can have the same name
    store.rename(COMMAND, "good morning", "Wake up")
    assert [(s.kind, s.name) for s in StartStore(tmp_path).all()] == [
        (COMMAND, "Wake up"),
        (MODE, "Good morning"),
    ]
    # changed in the editor: the same one keeps its id, "Not today" goes when it's another time
    store.change(one.id, skip="2026-12-21")
    [same] = store.set(COMMAND, "Wake up", [{"id": one.id, "when": MORNING}])
    assert (same.id, same.skip) == (one.id, "2026-12-21")
    [same] = store.set(
        COMMAND,
        "Wake up",
        [
            {"id": one.id, "when": {**MORNING, "at": "daily 08:00"}},
            {"when": {"kind": "time", "at": "daily 08:00"}},
        ],
    )
    assert (same.id, same.skip) == (one.id, "")  # and the same time only once
    store.set(COMMAND, "Wake up", [])
    assert [s.kind for s in StartStore(tmp_path).all()] == [MODE]


def test_a_start_it_does_not_know_is_left_out(tmp_path):
    good = {"id": "a", "do": {"kind": "command", "name": "Hi"}, "when": MORNING, "on": False}
    (tmp_path / "starts.json").write_text(
        json.dumps(
            {
                "version": 1,
                "starts": [
                    good,
                    {"do": {"kind": "command", "name": "Hi"}, "when": {"kind": "moon"}},
                    7,
                ],
            }
        )
    )
    [one] = StartStore(tmp_path).all()
    assert one.as_item() == good


# ----- when -----


def test_a_command_starts_at_its_time_once(tmp_path):
    what, ran, clock = starts(tmp_path)
    [one] = what.store.set(COMMAND, "Good morning", [{"when": MORNING}])
    what.tick(datetime(2026, 12, 21, 7, 29, 50))
    assert ran == []
    for second in (10, 30, 50):
        what.tick(datetime(2026, 12, 21, 7, 30, second))
        clock.now += 20
    assert ran == ["Good morning"]
    what.tick(datetime(2026, 12, 26, 7, 30))  # a Saturday
    assert ran == ["Good morning"]
    what.store.change(one.id, on=False)
    what.tick(datetime(2026, 12, 22, 7, 30))
    assert ran == ["Good morning"]


def test_at_most_once_a_minute_and_not_today(tmp_path):
    what, ran, clock = starts(tmp_path)
    [one] = what.store.set(MODE, "Work", [{"when": CODE}])
    assert what.start(one) and not what.start(one)
    clock.now += 61
    assert what.start(one) and ran == ["Work mode", "Work mode"]
    clock.now += 61
    skipped = what.store.change(one.id, skip="2026-12-21")
    assert not what.start(skipped)
    clock.day = datetime(2026, 12, 22, 9, 0)
    assert what.start(skipped)


def test_what_is_gone_or_needs_your_words_does_not_start(tmp_path):
    what, ran, _ = starts(tmp_path, there=lambda kind, name: False)
    [one] = what.store.set(COMMAND, "Gone", [{"when": MORNING}])
    assert not what.start(one) and ran == []
    needs = SimpleNamespace(actions=[("open_url", "https://x.com/?q={query}"), ("say", "{time}")])
    assert "{query}" in why_not(needs)
    assert why_not(SimpleNamespace(actions=[("say", "It's {time}")])) == ""


# ----- in the daemon -----


class Router(StubRouter):
    def __init__(self, path):
        super().__init__([])
        self.registry = CommandRegistry(path)
        self.ran, self.reply = [], "Good morning to you."

    def run_command(self, name, alone=False):
        self.ran.append((name, alone))
        return self.reply


class Modes:
    current = None

    def __init__(self):
        self.on = []

    def find(self, name):
        return SimpleNamespace(name="Work") if name.casefold() == "work" else None

    def activate(self, name, adapt=False, tell=False):
        self.on.append((name, adapt, tell))
        self.current = name
        return f"{name} mode. But the TV isn't connected."


@pytest.fixture
def daemon(tmp_path):
    path = tmp_path / "commands.yaml"
    path.write_text(
        "- name: Good morning\n  triggers: [good morning]\n  actions: [{say: Hi}]\n"
        "- name: Search\n  triggers: ['find {q}']\n\n"
        "  actions: [{open_url: 'x.com/{q}'}]\n"
    )
    made = make_daemon(Router(path), bus=Bus())
    made.cfg.app_dir = tmp_path
    made.modes = Modes()
    return made


def shown(daemon):
    return [v for k, v in daemon.bus.pending_events() if k == "history"]


def test_a_command_that_starts_itself_says_why_and_only_its_own_words(daemon):
    [one] = daemon.starts.store.set(COMMAND, "Good morning", [{"when": MORNING}])
    daemon.starts.start(one)
    assert tuple(daemon.bus.next_request(0)) == ("start", one.id)
    daemon.handle_request("start", one.id)
    assert daemon.router.ran == [("Good morning", True)]
    lines = shown(daemon)
    assert lines[0] == "Abdoh: Good morning started by itself: it's 07:30."
    assert not any(line.startswith("You") for line in lines)
    assert daemon.speaker.said == ["Good morning to you."]


def test_a_mode_that_starts_itself_is_not_spoken(daemon):
    [one] = daemon.starts.store.set(MODE, "Work", [{"when": CODE}])
    daemon.handle_request("start", one.id)
    assert daemon.modes.on == [("Work", True, True)] and daemon.speaker.said == []
    assert shown(daemon) == ["Abdoh: Work mode started by itself: Visual Studio Code opened. "
                             "But the TV isn't connected."]  # fmt: skip
    daemon.handle_request("start", one.id)  # it's on already
    assert len(daemon.modes.on) == 1 and shown(daemon) == []


def test_one_with_your_words_in_it_or_deleted_meanwhile_is_left_alone(daemon):
    [one] = daemon.starts.store.set(COMMAND, "Search", [{"when": MORNING}])
    assert not daemon.starts.start(one)
    daemon.handle_request("start", one.id)
    daemon.handle_request("start", "gone")
    assert daemon.router.ran == [] and shown(daemon) == []


def test_a_mode_in_a_command_that_starts_itself_does_not_ask(tmp_path):
    from abdoh.config import Config
    from abdoh.router import Router as RealRouter

    path = tmp_path / "commands.yaml"
    path.write_text("- name: Desk\n  triggers: [desk]\n  actions: [{mode: Work}]\n")
    seen = []
    modes = SimpleNamespace(alone=False, switch=lambda name: seen.append(modes.alone) or "Work.")
    router = RealRouter(Config(), CommandRegistry(path))
    router.computer = SimpleNamespace(modes=modes, open_check=[])
    assert router.run_command("Desk", alone=True) == "Work."
    assert seen == [True] and modes.alone is False and router.computer.open_check is None


def test_what_a_mode_asks_is_left_out_when_nobody_is_there():
    from abdoh.modes.engine import ModeEngine

    asked = []
    engine = SimpleNamespace(alone=True, activate=lambda *a, **k: asked.append((a, k)))
    ModeEngine.switch(engine, "Movie")
    assert asked == [(("Movie",), {"adapt": True, "tell": True})]


# ----- with the rest of what you made -----


def test_a_new_name_takes_it_along_and_undo_brings_it_back(tmp_path):
    from abdoh.config import Config
    from abdoh.ui.api import AppApi, UiState

    api = AppApi(Bus(), UiState(), Config(app_dir=tmp_path))
    form = {"name": "Work", "triggers": ["work"], "actions": [{"type": "say", "value": "x"}]}
    assert api.save_command(form)["ok"]
    store = StartStore.of(tmp_path)
    store.set(COMMAND, "Work", [{"when": MORNING}])
    api.save_command({**form, "name": "Office"}, "Work")
    assert [s.name for s in store.all()] == ["Office"]
    api.undelete(api.delete_command("Office")["undo"])
    assert [s.name for s in store.all()] == ["Office"]


def test_backup_brings_times_on_and_the_rest_off(tmp_path):
    from abdoh.backup import _starts_part

    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    mine, other = _starts_part(tmp_path / "a"), _starts_part(tmp_path / "b")
    StartStore.of(tmp_path / "a").set(COMMAND, "Good morning", [{"when": MORNING}])
    StartStore.of(tmp_path / "a").set(MODE, "Work", [{"when": CODE}])
    data = json.loads(json.dumps(mine.read()))
    assert mine.warn(data) == "These start by themselves at their time: Good morning."
    assert mine.call(data[1]) == "Work mode, when Visual Studio Code opens"
    assert other.load(data, False) == 2 and other.load(data, False) == 0
    assert [(s.name, s.on) for s in StartStore.of(tmp_path / "b").all()] == [
        ("Good morning", True), ("Work", False)]  # fmt: skip


# ----- apps, screens and headphones -----


class Windows(Nothing):
    """What Windows would say."""

    def __init__(self):
        self.asked, self.there, self.speakers = [], {}, {"s": "Speakers (Realtek)"}
        self.in_call, self.gone = False, set()

    def listen(self, apps, screens):
        self.asked.append((apps, screens))

    def screens(self):
        self.asked.append("screens")
        return dict(self.there)

    def sounds(self):
        self.asked.append("sounds")
        return dict(self.speakers)

    def busy(self):
        return self.in_call

    def closed(self, app):
        return app in self.gone

    def fits(self, wanted, app):
        return wanted == app


@pytest.fixture
def world(tmp_path):
    windows, ran, ended = Windows(), [], []
    now = SimpleNamespace(clock=1000.0, mode=None)

    def run(start):
        ran.append(start.what)
        if start.kind == MODE:
            now.mode = start.name

    what = Starts(StartStore(tmp_path), lambda *a: True, run, lambda: now.clock, lambda: MONDAY,
                  windows, lambda: now.mode, lambda s: ended.append(s.what))  # fmt: skip
    return SimpleNamespace(starts=what, windows=windows, ran=ran, ended=ended, now=now,
                           tick=lambda: what.tick(MONDAY))  # fmt: skip


TV = {"kind": "screen", "name": "TV"}


def test_nothing_is_asked_of_windows_that_no_start_needs(world):
    world.starts.use()
    world.starts.changed("screen")
    world.starts.changed("sound")
    world.tick()
    assert world.windows.asked == [(False, False)]
    [one] = world.starts.store.set(MODE, "Movie", [{"when": TV}])
    world.starts.use()
    assert world.windows.asked[1:] == ["screens", (False, True)]
    world.starts.store.change(one.id, on=False)
    world.starts.use()
    assert world.windows.asked[-1] == (False, False)


def test_a_screen_that_comes_and_one_that_goes(world):
    world.starts.store.set(MODE, "Movie", [{"when": TV}])
    world.starts.store.set(COMMAND, "Desk away", [{"when": {"kind": "screen", "gone": True}}])
    world.windows.there = {"hp": "HP 32f"}
    world.starts.use()
    world.starts.changed("screen")  # only the picture's size
    assert world.ran == []
    world.windows.there["lg"] = "LG TV"
    world.starts.changed("screen")
    assert world.ran == ["Movie mode"]
    del world.windows.there["hp"]
    world.starts.changed("screen")
    assert world.ran == ["Movie mode", "Desk away"]


def test_headphones_by_their_id_or_their_name(world):
    when = {"kind": "sound", "id": "old", "name": "Headphones (WH-1000XM4)"}
    world.starts.store.set(COMMAND, "Focus", [{"when": when}])
    world.starts.use()
    world.windows.speakers["x"] = "Headphones (Other)"
    world.starts.changed("sound")
    assert world.ran == []
    world.windows.speakers["new"] = "Headphones (WH-1000XM4)"  # paired again
    world.starts.changed("sound")
    assert world.ran == ["Focus"]
    world.windows.speakers = {}  # Windows couldn't say: nothing is gone
    world.starts.changed("sound")
    world.windows.speakers = {"new": "Headphones (WH-1000XM4)"}
    world.now.clock += 100
    world.starts.changed("sound")
    assert world.ran == ["Focus"]


def test_in_a_call_it_waits_and_what_is_true_afterwards_counts(world):
    world.starts.store.set(MODE, "Movie", [{"when": TV}])
    world.starts.store.set(COMMAND, "Slack", [{"when": {"kind": "app", "app": "Slack"}}])
    world.starts.store.set(COMMAND, "Mail", [{"when": {"kind": "app", "app": "Mail"}}])
    world.starts.use()
    world.windows.in_call = True
    world.windows.there = {"tv": "TV"}
    world.starts.changed("screen")
    world.windows.there = {}  # a flicker
    world.starts.changed("screen")
    world.starts.opened("Slack")
    world.starts.opened("Mail")
    world.tick()
    assert world.ran == []
    world.windows.in_call, world.windows.gone = False, {"Mail"}  # Mail was closed again
    world.tick()
    assert world.ran == ["Slack"]
    world.tick()
    assert world.ran == ["Slack"]


def test_a_mode_until_its_app_closes(world):
    world.starts.store.set(MODE, "Work", [{"when": {**CODE, "until_closed": True}}])
    app = CODE["app"]
    world.starts.opened(app)
    assert world.ran == ["Work mode"]
    world.tick()
    world.windows.gone = {app}
    world.tick()
    world.windows.gone = set()  # it only started again
    world.tick()
    world.windows.gone = {app}
    world.tick()
    assert world.ended == []
    world.tick()
    assert world.ended == ["Work mode"]


def test_a_mode_you_switched_yourself_stays(world):
    world.starts.store.set(MODE, "Work", [{"when": {**CODE, "until_closed": True}}])
    world.starts.opened(CODE["app"])
    world.tick()
    world.now.mode = "Movie"
    world.tick()
    world.now.mode = "Work"  # you again
    world.windows.gone = {CODE["app"]}
    world.tick()
    world.tick()
    assert world.ended == []
    world.now.clock += 100
    world.starts.opened(CODE["app"])  # it's on already: opening the app changes nothing
    assert world.ran == ["Work mode"] and world.starts._until is None


def test_which_app_it_is():
    code = App("Code", 7, 1, "Visual Studio Code", "main.py - Visual Studio Code")
    for name in ("Visual Studio Code", "VS Code", "vscode"):
        assert fits(name, code), name
    assert not fits("Visual Studio 2022", code) and not fits("", code)
    assert fits("Visual Studio 2022", App("devenv", 7, 1, "Microsoft Visual Studio 2022"))
    assert fits("Word", App("WINWORD", 7, 1, "Microsoft Word"))
    assert fits("Microsoft Edge", App("msedge", 7, 1, "Microsoft Edge"))
    assert not fits("Notepad", App("notepad++", 7, 1, "Notepad++"))
    assert not fits("Code", App("CodeCompare", 7, 1, "Code Compare"))
    # a page about it in the browser isn't the app
    assert not fits("Spotify", App("chrome", 7, 1, "Google Chrome", "Spotify - Google Chrome"))
    store = App("ApplicationFrameHost", 9, 5, "", "holiday.jpg - Photos")
    assert fits("Photos", store) and not fits("holiday", store)


def test_opened_means_it_had_no_window_before():
    running = {1, 2, 3}
    apps = OpenApps(lambda a: (a.hwnd if a.hosted else a.pid) in running)
    apps.are([App("Code", 1, 11)])
    assert not apps.front(App("Code", 1, 12))  # another window of it
    assert not apps.front(App("Code", 2, 13))  # another process of it
    assert apps.front(App("Spotify", 3, 14)) and not apps.front(App("Spotify", 3, 14))
    running.difference_update({1, 2})
    running.add(4)
    assert apps.front(App("Code", 4, 15))  # it was closed, and opened again
    running.update({21, 22})
    assert apps.front(App("ApplicationFrameHost", 9, 21, "", "Calculator"))
    assert apps.front(App("ApplicationFrameHost", 9, 22, "", "Photos"))  # not the same app


def test_the_daemon_ends_it_and_hears_new_headphones(daemon):
    [one] = daemon.starts.store.set(MODE, "Work", [{"when": {**CODE, "until_closed": True}}])
    daemon.modes.deactivate = lambda: setattr(daemon.modes, "current", None)
    daemon.handle_request("start_over", one.id)
    assert shown(daemon) == []  # it wasn't on
    daemon.modes.current = "Work"
    daemon.handle_request("start_ended", one.id)
    assert daemon.modes.current is None
    assert shown(daemon) == ["Abdoh: Work mode is off again: Visual Studio Code closed."]
    heard = []
    daemon.starts.changed = heard.append
    daemon.devices_changed(None, None)
    assert heard == ["sound"]


# ----- from the window -----


def test_the_editors_and_the_notes_buttons(daemon):
    from abdoh.config import Config
    from abdoh.ui.api import AppApi, UiState

    bus = daemon.bus
    api = AppApi(bus, UiState(), Config(app_dir=daemon.cfg.app_dir))
    used = []
    api._attach(SimpleNamespace(use_starts=lambda later: used.append(later)))
    assert api.start_check("command", {"kind": "app", "app": "Slack"})["start"]["text"] == (
        "when Slack opens")  # fmt: skip
    assert "isn't like" in api.start_check("command", {"kind": "time", "at": "soon"})["error"]
    assert api.save_starts("command", "Good morning", [{"when": MORNING}])["ok"] and used == [True]
    assert not api.save_starts("command", "Good morning", [{"when": {"kind": "app"}}])["ok"]
    [one] = api.commands()["starts"]
    assert (one["name"], one["text"], one["on"]) == ("Good morning", "on weekdays at 07:30", True)
    assert api.start_try(one["id"])["ok"] and tuple(bus.next_request(0)) == ("start", one["id"])
    assert api.start_stop(one["id"])["ok"]
    assert daemon.starts.store.get(one["id"]).skip == datetime.now().strftime("%Y-%m-%d")
    assert tuple(bus.next_request(0)) == ("start_over", one["id"])
    api.start_stop(one["id"], True)
    assert daemon.starts.store.get(one["id"]).on is False
    assert not api.start_stop("gone")["ok"] and not api.start_try("gone")["ok"]


def test_a_note_says_it_and_the_tray_when_the_window_is_closed(daemon):
    from abdoh.ui.app import WebWindow

    daemon.cfg.quiet_hours_on = False  # also when the tests run at night
    [one] = daemon.starts.store.set(MODE, "Work", [{"when": CODE}])
    daemon.handle_request("start", one.id)
    [told] = [v for k, v in daemon.bus.pending_events() if k == "started"]
    assert told == {"id": one.id, "quiet": False,
                    "text": "Work mode started by itself: Visual Studio Code opened."}  # fmt: skip
    said, fed = [], []
    window = SimpleNamespace(
        tray=SimpleNamespace(notify=said.append), _open=False,
        quick=SimpleNamespace(feed=lambda *a: None),
        state=SimpleNamespace(feed=lambda *a: fed.append(a)),
    )  # fmt: skip
    WebWindow.route(window, "started", told)
    window._open = True
    WebWindow.route(window, "started", told)
    assert said == [told["text"]] and len(fed) == 2


# ----- by voice, and from the phone -----


@pytest.fixture
def said(tmp_path):
    store = StartStore(tmp_path)
    there = There(
        commands={"Focus": "", "Search": "It needs your words ({q}), so it can't start by itself."},
        modes=["Work", "Movie"],
        timed=[("Movie", "daily 21:00")],
        app=lambda name: {"vs code": "Visual Studio Code"}.get(name.casefold(), name),
        connected=lambda how: {"tv": "LG TV"} if how == "screen" else {},
    )
    voice = StartsByVoice(store, lambda: there)
    return SimpleNamespace(store=store, do=voice.do)


def test_set_up_by_asking(said):
    assert said.do("work mode | app | vs code | until closed") == (
        True, "Work mode starts when Visual Studio Code opens, until it closes.")  # fmt: skip
    assert said.do("Movie mode | screen | tv")[0]
    assert said.do("focus | time | weekdays 07:30") == (True, "Focus starts on weekdays at 07:30.")
    assert said.do("Focus | sound | WH-1000XM4 | gone")[1].endswith("is disconnected.")
    whens = [s.when for s in said.store.all()]
    assert whens[1] == {"kind": "screen", "id": "tv", "name": "LG TV"}
    assert whens[3] == {"kind": "sound", "id": "", "name": "WH-1000XM4", "gone": True}
    assert said.do("list")[1].startswith("Movie mode starts every day at 21:00. Work mode starts")
    assert said.do("focus")[1].count("Focus starts") == 2
    assert said.do("focus | off") == (True, "Focus no longer starts by itself.")
    assert "(switched off)" in said.do("focus")[1]
    assert said.do("focus | remove")[0] and said.do("focus")[1] == "Focus doesn't start by itself."
    assert said.do("undo")[0] and said.do("focus")[1].count("Focus starts") == 2


def test_what_cannot_be_is_said(said):
    for line, why in [("Gym | app | Slack", "no command or mode called Gym"),
                      ("Search | time | daily 09:00", "needs your words"),
                      ("Work mode | time | daily 09:00", "in the mode itself"),
                      ("Work mode | app", "Which app?"), ("Work mode | off", "doesn't start"),
                      ("Focus | full moon", "It can start at a time"),
                      ("undo", "no start")]:  # fmt: skip
        done, text = said.do(line)
        assert not done and why in text, line
    assert said.do("list")[1] == "Movie mode starts every day at 21:00."
    assert said.store.all() == []


def test_undo_leaves_what_you_changed_in_the_window_since(said):
    said.do("focus | time | daily 09:00")
    said.store.set(COMMAND, "Focus", [])
    said.store.set(MODE, "Work", [{"when": CODE}])
    assert not said.do("undo")[0] and len(said.store.all()) == 1


def test_claude_sets_it_up_and_undoes_it(tmp_path):
    from test_own_settings import FakeAct, FakeBrain, text_of

    from abdoh.config import Config
    from abdoh.router import Router as RealRouter

    path = tmp_path / "commands.yaml"
    path.write_text("- name: Focus\n  triggers: [focus]\n  actions: [{say: Hi}]\n")
    cfg = Config(app_dir=tmp_path)
    router = RealRouter(cfg, CommandRegistry(path), act=FakeAct())
    made = make_daemon(router, cfg=cfg, bus=Bus())
    made.starts.windows = Nothing()
    router.brain = FakeBrain(["ACTION start: focus | app | Slack\n"])
    assert "Focus starts when Slack opens." in text_of(router.handle("focus when I open slack"))
    [one] = made.starts.store.all()
    assert (one.name, one.when) == ("Focus", {"kind": "app", "app": "Slack"})
    router.brain = FakeBrain(["ACTION undo_change: last\n"])
    text_of(router.handle("undo that please"))
    assert made.starts.store.all() == []


def test_the_phones_list_and_its_switches(daemon):
    from test_phone import make_hub

    from abdoh.phone.hub import PhoneError

    daemon.starts.windows = Nothing()
    [one] = daemon.starts.store.set(COMMAND, "Good morning", [{"when": MORNING}])
    daemon.starts.store.set(COMMAND, "Deleted", [{"when": MORNING}])
    _, hub = make_hub(starts=(daemon._phone_starts, daemon._switch_start))
    row = {"id": one.id, "name": "Good morning", "text": "on weekdays at 07:30", "on": True}
    assert hub.controls()["starts"] == [row]
    hub.control("start_off", one.id)
    assert hub.controls()["starts"] == [{**row, "on": False}]
    with pytest.raises(PhoneError):
        hub.control("start_on", "gone")
