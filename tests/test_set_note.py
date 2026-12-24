"""The AI is told which timers and reminders are set when you talk about them."""

from datetime import timedelta

import pytest
from test_computer import FakeTimer
from test_local_skills import NOW

from abdoh.commands.registry import CommandRegistry
from abdoh.computer import Computer, Timers, length_left
from abdoh.config import Config
from abdoh.desk import Reminders
from abdoh.router import Router


@pytest.mark.parametrize(
    ("seconds", "said"),
    [(0, "1 second"), (40.4, "40 seconds"), (60, "1 minute"), (200, "3 minutes 20 seconds"),
     (599, "9 minutes 59 seconds"), (745, "12 minutes"), (3590, "1 hour"),
     (3900, "1 hour 5 minutes"), (7200, "2 hours")],
)  # fmt: skip
def test_the_time_left_as_it_is_said(seconds, said):
    assert length_left(seconds) == said


@pytest.fixture
def router(tmp_path):
    timers = Timers(print, FakeTimer, clock=NOW.timestamp)
    reminders = Reminders(tmp_path / "r.json", print, FakeTimer, now=lambda: NOW)
    computer = Computer(timers=timers, reminders=reminders, now=lambda: NOW)
    commands = CommandRegistry(tmp_path / "none.yaml")
    return Router(Config(app_dir=tmp_path), commands, computer=computer)


def test_the_ai_knows_what_is_set(router):
    router.computer.timers.start("10 minutes")
    router.computer.reminders.add(NOW + timedelta(days=1, hours=-5), "call your mother")
    note = router._set_note("is the pasta timer nearly done")
    assert "(it's 2 PM): 10 minute timer (10 minutes left); " in note
    assert 'reminder "call your mother" (tomorrow at 9 AM).' in note
    assert note == router._set_note("whats on my schedule tomorrow")
    assert router._set_note("tell me a joke") == ""


def test_the_ai_knows_what_just_rang(router):
    router.computer.reminders.add(NOW, "call your mother")
    FakeTimer.started[-1].fire()
    note = router._set_note("remind me again when the meeting is over")
    assert note.endswith(': the reminder "call your mother" already rang at 2 PM.')


def test_the_ai_knows_that_nothing_is_set(router):
    assert router._set_note("did you set the reminder").endswith("(it's 2 PM): none.")
