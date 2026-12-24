"""When a day is over, the AI sums it up; the summary stays long after the words are gone."""

import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import pytest
from test_daemon import StubRouter, make_daemon

from abdoh.claude.brain import BrainError
from abdoh.config import Config
from abdoh.conversations import DIARY, FOLDER, Conversations, Exchange, Summary, read_diary
from abdoh.day_summary import MAX_CHARS, parse, plain, rows, summarize
from abdoh.events import Bus

NOW = datetime(2026, 12, 23, 10, 0)
TODAY, YESTERDAY = date(2026, 12, 23), date(2026, 12, 22)
NOTES = """HEADLINE: Planned the Lisbon trip, fixed the lamps
- The user flies to Lisbon on 3 May (TAP, 7:40, 89 euros).
- Still open: a hotel near Alfama.
TOPICS: Lisbon, Lissabon, trip, TAP, lamps"""


def kept(folder, now=NOW, **kw):
    return Conversations(folder, now=lambda: now, **{"summarize": True, **kw})


def talked(folder, days_ago, *exchanges):
    talks = kept(folder, NOW - timedelta(days=days_ago))
    for you, abdoh in exchanges or [("when do I fly to Lisbon?", "On 3 May at 7:40. " * 20)]:
        talks.add(you, abdoh)


class Notes:
    """An AI whose answers are these (a BrainError is raised)."""

    name = "Claude"

    def __init__(self, *answers):
        self.answers, self.asked, self.raw = list(answers), [], []
        self.go = threading.Event()
        self.go.set()

    @contextmanager
    def apart(self, seconds, *, raw=False):
        self.raw.append(raw)
        yield

    def stream(self, prompt, image_png=None):
        self.asked.append(prompt)
        self.go.wait(5)
        answer = self.answers.pop(0) if self.answers else NOTES
        if isinstance(answer, BrainError):
            raise answer
        yield answer

    def close(self):
        pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr("abdoh.conversations.datetime", Frozen)

    def start(*answers, **cfg):
        router = StubRouter([])
        router.brain = Notes(*answers)
        bus = Bus()
        daemon = make_daemon(router, bus=bus, cfg=Config(app_dir=tmp_path, **cfg))
        daemon.clock = time.monotonic()

        def tick(seconds):
            daemon.clock += seconds
            daemon._sum_up_days(daemon.clock)
            for _ in range(500):
                if not daemon._summing:
                    return
                time.sleep(0.01)
            raise AssertionError("still summing up")

        daemon.tick = tick
        return daemon, router.brain

    return start, tmp_path / FOLDER


def test_a_finished_day_is_summed_up(world):
    start, folder = world
    talked(folder, 0, ("what's the time", "Ten. " * 100))
    talked(folder, 1)
    talked(folder, 3)
    daemon, brain = start()
    daemon.tick(0)
    assert brain.asked == []  # Abdoh just started: it can wait
    daemon.tick(121)
    (prompt,) = brain.asked
    assert "Tuesday 22 December 2026" in prompt and "when do I fly to Lisbon?" in prompt
    assert brain.raw == [True]  # no tools, and not in your conversation
    summary = kept(folder).summary(YESTERDAY)
    assert summary.headline == "Planned the Lisbon trip, fixed the lamps"
    assert summary.text.startswith("- The user flies") and "Lissabon" in summary.topics
    assert ("conversations", None) in daemon.bus.pending_events()
    daemon.tick(30)  # then the day before, one at a time; never today's
    daemon.tick(30)
    assert len(brain.asked) == 2
    assert [s.day for s in kept(folder).summaries()] == [date(2026, 12, 20), YESTERDAY]


def test_not_while_you_talk_nor_when_it_is_off(world):
    start, folder = world
    talked(folder, 1)
    daemon, brain = start()
    daemon.tick(0)
    daemon._last_exchange = daemon.clock + 100
    daemon.tick(121)
    assert brain.asked == []
    daemon.cfg.day_summaries = False
    daemon.tick(600)
    daemon.cfg.day_summaries, daemon.cfg.keep_conversations = True, False
    daemon.tick(600)
    assert brain.asked == []
    daemon.cfg.keep_conversations = True
    daemon.tick(30)
    assert len(brain.asked) == 1


def test_when_no_ai_can_answer_it_waits(world):
    start, folder = world
    talked(folder, 1)
    daemon, brain = start(BrainError("Used up", kind="limit"), RuntimeError)
    daemon.tick(0)
    daemon.tick(121)
    daemon.tick(600)
    assert len(brain.asked) == 1 and kept(folder).summary(YESTERDAY) is None
    daemon.clock = time.monotonic()
    daemon.tick(daemon.SUM_UP_AGAIN + 5)  # (an error it didn't expect: again later, too)
    assert len(brain.asked) == 2 and not daemon._summing
    daemon.clock = time.monotonic()
    daemon.tick(daemon.SUM_UP_AGAIN + 5)
    assert kept(folder).summary(YESTERDAY).topics.startswith("Lisbon")


def test_an_ai_that_writes_something_else(world):
    start, folder = world
    talked(folder, 1)
    daemon, brain = start("I can't help with that.", "", "Sure! Here it is.")
    daemon.tick(0)
    for _ in range(4):
        daemon.tick(121)
    assert len(brain.asked) == 3  # then what you asked is kept instead
    summary = kept(folder).summary(YESTERDAY)
    assert summary.headline == "when do I fly to Lisbon?" and "On 3 May" in summary.text


def test_a_day_deleted_meanwhile_stays_deleted(world):
    start, folder = world
    talked(folder, 1)
    daemon, brain = start()
    brain.go.clear()
    daemon._sum_up_days(0)
    daemon._sum_up_days(500)
    for _ in range(500):
        if brain.asked:
            break
        time.sleep(0.01)
    assert kept(folder).delete_day(YESTERDAY)
    brain.go.set()
    daemon.tick(0)
    assert list(folder.iterdir()) == []


def test_a_quiet_day_needs_no_ai(tmp_path):
    day = [Exchange(NOW, "what's the time", "Ten."), Exchange(NOW, "lights off", "Done.")]
    summary = summarize(YESTERDAY, day, lambda prompt: pytest.fail("no AI for this"))
    assert summary.headline == "what's the time; lights off"
    assert summary.text == "- what's the time: Ten.\n- lights off: Done."


def test_the_words_go_and_the_summary_stays(tmp_path):
    for days in (1, 8, 9, 30, 40):
        talked(tmp_path, days)
    talks = kept(tmp_path)
    talks.save_summary(Summary(TODAY - timedelta(days=9), "Lamps", "- on"))
    assert talks.clean() == 2  # 9 days ago (summed up), and 40 (it waited long enough)
    assert talks.day(TODAY - timedelta(days=8)) and talks.day(TODAY - timedelta(days=30))
    assert talks.summary(TODAY - timedelta(days=9)).headline == "Lamps"
    assert kept(tmp_path, summarize=False).clean() == 2  # without summaries: a week, as always
    later = kept(tmp_path, NOW + timedelta(days=355))
    assert later.summaries()
    kept(tmp_path, NOW + timedelta(days=357)).clean()
    assert not later.summaries()


def test_deleting_a_day_deletes_its_summary(tmp_path):
    for days in (1, 2):
        talked(tmp_path, days)
        kept(tmp_path).save_summary(Summary(TODAY - timedelta(days=days), "x", "- y"))
    talks = kept(tmp_path)
    assert talks.unsummarized() == [] and talks.delete_day(YESTERDAY)
    assert talks.summary(YESTERDAY) is None and not talks.delete_day(YESTERDAY)
    assert talks.forget_all() == 1 and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "answer",
    [NOTES, NOTES.replace("HEADLINE:", "**HEADLINE:**").replace("TOPICS:", "**Topics:**"),
     f"\n# {NOTES}\n"],
)  # fmt: skip
def test_the_notes_are_read_however_they_are_marked(answer):
    found = parse(YESTERDAY, answer)
    assert found.headline == "Planned the Lisbon trip, fixed the lamps"
    assert found.text.count("\n") == 1 and found.topics == "Lisbon, Lissabon, trip, TAP, lamps"
    assert read_diary(found.as_text()) == {YESTERDAY: found}


def test_the_diary_is_one_readable_file_you_may_change(tmp_path):
    for days, headline in ((2, "Lamps"), (1, "Lisbon")):
        talked(tmp_path, days)
        day = TODAY - timedelta(days=days)
        # (a heading in the text doesn't start another day)
        kept(tmp_path).save_summary(Summary(day, headline, "- one\n## 2026-01-01 no\n- two", "a"))
    text = (tmp_path / DIARY).read_text(encoding="utf-8")
    assert text.index("## 2026-12-22 Lisbon") < text.index("## 2026-12-21 Lamps")
    assert [s.headline for s in kept(tmp_path).summaries()] == ["Lamps", "Lisbon"]
    changed = text.replace("Lisbon\n", "The trip to Lisbon\n").replace("Topics: a", "", 1)
    (tmp_path / DIARY).write_text(changed + "## 2026-99-99 no day\n\nx\n", encoding="utf-8")
    lamps, trip = kept(tmp_path).summaries()
    assert (trip.headline, trip.topics, lamps.topics) == ("The trip to Lisbon", "", "a")
    assert trip.text == "- one\n**2026-01-01 no**\n- two"
    assert read_diary("") == read_diary("just a line") == {}
    assert read_diary("## 2026-12-22") == {YESTERDAY: Summary(YESTERDAY, "", "")}


def test_a_long_day_fits():
    def day(count):
        return [Exchange(NOW, f"question {i}", "word " * 400, role="Chef", board="## Card " * 200)
                for i in range(count)]  # fmt: skip

    assert "acting as Chef] User: question 0" in rows(day(3)) and "(shown: ## Card" in rows(day(3))
    many = rows(day(100))
    assert len(many) <= MAX_CHARS and "question 0\n" in many and "question 99" in many
    most = rows(day(900))
    assert len(most) <= MAX_CHARS + 100 and most.startswith("(The first ")
    assert "question 899" in most and "question 1\n" not in most
    assert len(plain(TODAY, day(900)).text.splitlines()) == 20


def test_the_settings(app_dir):
    from abdoh.self_settings import KNOBS
    from abdoh.settings import SettingsError, save_settings

    saved = save_settings(app_dir, {"summary_days": 730, "day_summaries": False})
    assert (saved.summary_days, saved.day_summaries) == (730, False)
    with pytest.raises(SettingsError):
        save_settings(app_dir, {"summary_days": 5})
    assert {"day_summaries", "summary_days"} <= {k.key for k in KNOBS}
