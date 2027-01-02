"""What's ahead for you is known to the AI from the start, and finished days teach it (ahead.py)."""

import time
from datetime import date, datetime, timedelta

import pytest
from test_day_summary import NOTES, YESTERDAY, kept, talked, world  # noqa: F401

from abdoh import ahead
from abdoh.ahead import Ahead, Notes, compose
from abdoh.claude.brain import marked_prompt, system_prompt
from abdoh.config import Config
from abdoh.day_summary import learned, summarize
from abdoh.memory import Memory

DAY = date(2027, 1, 4)  # a Monday


def event(title, day, hour=10, *, length=1, timed=True, **more):
    start = datetime(day.year, day.month, day.day, hour).astimezone() if timed else day
    end = start + (timedelta(hours=length) if timed else timedelta(days=length))
    return {"id": f"{title}{day}", "title": title, "series": "", "start": start, "end": end,
            "timed": timed, "place": "", "declined": False, **more}  # fmt: skip


class Calendar:
    def __init__(self, *events):
        self.found, self.asked = list(events), 0

    def events(self, start, end):
        self.asked += 1
        if isinstance(self.found, Exception):
            raise self.found
        return [e for e in self.found if ahead._last_day(e) >= start.date()]


@pytest.fixture
def make(tmp_path):
    def build(*events, reminders=(), on=lambda: True, today=lambda: DAY):
        calendar = Calendar(*events)
        return Ahead(tmp_path, lambda: calendar, lambda: list(reminders), on, today), calendar

    yield build
    ahead._lines.pop(tmp_path, None)


def test_the_line_has_full_dates_reminders_and_what_you_told():
    at = datetime(2027, 1, 5, 18, 30).timestamp()
    said = compose(
        [event("Dentist", date(2027, 1, 13), place="Main St 4"),
         event("Trip", date(2027, 1, 8), timed=False, length=3),
         event("Party", date(2027, 1, 9), declined=True)],
        [{"at": at, "text": "call Sam"}],
        [{"date": "2027-01-20", "text": "Maths exam", "from": ""}],
        DAY,
    )  # fmt: skip
    assert said == (
        "Tue 5 Jan 2027: 18:30 reminder: call Sam"
        " | Fri 8 Jan 2027: (until Sun 10 Jan 2027) Trip"
        " | Wed 13 Jan 2027: 10:00-11:00 Dentist (at Main St 4)"
        " | Wed 20 Jan 2027: Maths exam (they told you)"
    )
    assert "\n" not in said and compose([], [], [], DAY) == ""


def test_what_repeats_is_said_once_and_a_full_calendar_stays_short():
    weekly = [event("Algebra", DAY + timedelta(days=7 * n), series="s") for n in range(4)]
    said = compose(weekly, [], [], DAY)
    assert said.count("Algebra") == 1 and "Mon 25 Jan 2027" in said
    many = [event(f"Meeting number {n} about it", DAY + timedelta(days=n % 40), id=str(n))
            for n in range(300)]  # fmt: skip
    many.sort(key=lambda e: e["start"])
    said = compose(many, [], [], DAY)
    assert len(said) < ahead.MAX_CHARS + 50 and said.endswith("(more after that)")


def test_the_ai_knows_it_and_an_open_conversation_hears_of_a_change(make, tmp_path):
    from abdoh.claude.brain import added_since
    from abdoh.claude.changing import split

    coming, calendar = make(event("Dentist", date(2027, 1, 13)))
    cfg = Config(app_dir=tmp_path)
    before = marked_prompt(cfg, stamped=True)
    assert "(nothing is known to be ahead)" in system_prompt(cfg)
    coming.read()
    now = marked_prompt(cfg, stamped=True)
    assert "10:00-11:00 Dentist" in system_prompt(cfg)
    fixed, notes = split(now)
    assert "Dentist" not in fixed and "Dentist" in notes  # the fixed part stays cached
    assert fixed == split(before)[0]
    assert "Dentist" in added_since(split(before)[1], notes)
    for off in ({"think_ahead": False}, {"memory": False}):
        assert "What's ahead for the user" not in system_prompt(Config(app_dir=tmp_path, **off))


def test_offline_keeps_the_last_reading_and_off_forgets_it(make, tmp_path):
    wanted = [True]
    coming, calendar = make(event("Dentist", date(2027, 1, 13)), on=lambda: wanted[0])
    coming.read()
    calendar.found = OSError("offline")
    coming.read()
    assert "Dentist" in ahead.line(tmp_path)
    wanted[0] = False
    coming.tick(0)
    assert ahead.line(tmp_path) == ""


def test_the_calendar_is_read_now_and_then_in_the_background(make):
    coming, calendar = make()

    def tick(now):
        coming.tick(now)
        time.sleep(0.1)
        return calendar.asked

    assert [tick(0), tick(30), tick(901)] == [1, 1, 2]
    coming.again()  # Abdoh added an event
    assert tick(931) == 3


def test_notes_are_kept_until_they_are_past(tmp_path):
    today = [DAY]
    notes = Notes(tmp_path, lambda: today[0])
    assert notes.add(date(2027, 1, 13), "Their maths exam.")
    assert notes.add(date(2027, 1, 13), "their maths exam")  # there already
    assert not notes.add(date(2027, 1, 3), "Past.")
    assert [n["text"] for n in notes.all()] == ["Their maths exam."]
    assert notes.forget("something else") is None
    today[0] = date(2027, 1, 14)
    assert notes.all() == []


def test_the_ai_remembers_a_date_and_forgets_it(tmp_path):
    from abdoh.router import Router

    router = Router.__new__(Router)
    router.cfg, router.clock = Config(app_dir=tmp_path), lambda: datetime(2027, 1, 4, 9)
    told = []
    router.on_memory = lambda: told.append(1)
    assert router._memory_action("remember", "Their maths exam. | 2027-01-13") == ""
    (note,) = Notes(tmp_path, lambda: DAY).all()
    assert (note["date"], note["text"]) == ("2027-01-13", "Their maths exam.")
    assert Memory(tmp_path / "memory.yaml").load() == []
    assert router._memory_action("forget", "Their maths exam.") == "" and len(told) == 2
    assert Notes(tmp_path, lambda: DAY).all() == []
    assert router._memory_action("remember", "Their sister is called Lina.") == ""
    assert [e.text for e in Memory(tmp_path / "memory.yaml").load()] == [
        "Their sister is called Lina."
    ]


ANSWER = (
    NOTES
    + """
FACT: They study maths in Vienna.
- FACT: none
DATE: 2099-05-03 | They fly to Lisbon.
DATE: soon | nothing"""
)


def test_the_facts_and_dates_are_taken_out_of_the_summary():
    text, facts, dates = learned(ANSWER)
    assert text == NOTES
    assert facts == ["They study maths in Vienna."]
    assert dates == [(date(2099, 5, 3), "They fly to Lisbon.")]
    asked = []
    summarize(YESTERDAY, [kept_exchange()], lambda p: asked.append(p) or NOTES)
    assert "FACT:" not in asked[0]  # not asked for when it's off


def kept_exchange():
    from abdoh.conversations import Exchange

    return Exchange(datetime(2026, 12, 22, 10), "when do I fly?", "On 3 May. " * 50)


def test_a_finished_day_teaches_it(world, tmp_path):  # noqa: F811
    start, folder = world
    talked(folder, 1)
    memory = Memory(tmp_path / "memory.yaml")
    memory.add("Their sister is called Lina.")
    daemon, brain = start(ANSWER)
    daemon.tick(0)
    daemon.tick(121)
    assert len(brain.asked) == 1 and "- Their sister is called Lina." in brain.asked[0]
    assert kept(folder).summary(YESTERDAY).topics.startswith("Lisbon")
    assert "FACT" not in kept(folder).summary(YESTERDAY).text
    learnt = memory.load()[-1]
    assert learnt.text == "They study maths in Vienna." and learnt.own
    assert [n["text"] for n in daemon.ahead.notes.all()] == ["They fly to Lisbon."]
    talked(folder, 2)  # nearly the same again: once is enough
    brain.answers = [NOTES + "\nFACT: They study maths in Vienna, Austria."]
    daemon.tick(300)
    assert len(memory.load()) == 2


def test_learning_can_be_off(world, tmp_path):  # noqa: F811
    start, folder = world
    talked(folder, 1)
    daemon, brain = start(ANSWER, learn_from_days=False)
    daemon.tick(0)
    daemon.tick(121)
    assert "FACT:" not in brain.asked[0]
    assert Memory(tmp_path / "memory.yaml").load() == []


def test_a_full_timetable_doesnt_push_the_next_days_out():
    """Before: everything that repeats came first, and today's own things were cut off."""
    weekly = [event(f"Lecture {n} in a room far away", DAY + timedelta(days=7 * w), series=f"s{n}")
              for n in range(60) for w in range(5)]  # fmt: skip
    weekly.sort(key=lambda e: e["start"])
    said = compose([event("Dentist", DAY + timedelta(days=1)), *weekly,
                    event("Flight", DAY + timedelta(days=30))], [], [], DAY)  # fmt: skip
    assert said.startswith("Tue 5 Jan 2027: 10:00-11:00 Dentist | Again and again: ")
    assert "Lecture 0 in" in said and len(said) < ahead.MAX_CHARS + 50
    assert "Flight" in said
