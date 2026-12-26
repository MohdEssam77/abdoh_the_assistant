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
    StartError,
    Starts,
    StartStore,
    because,
    checked,
    in_words,
    why_not,
)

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
