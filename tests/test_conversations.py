"""A week of conversations: what's kept, what isn't, and when it goes."""

from datetime import date, datetime, timedelta

import pytest
from test_daemon import StubRouter, make_daemon

from abdoh.config import Config
from abdoh.conversations import FOLDER, MAX_ABDOH, Conversations, Exchange, day_label, day_of
from abdoh.events import Bus
from abdoh.system_skills import Done

NOW = datetime(2026, 11, 25, 14, 3, 7)


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


def kept(folder, now=NOW, days=7):
    return Conversations(folder, days, now=Clock(now))


def test_an_exchange_is_kept_with_its_time_mode_role_and_board(tmp_path):
    talks = kept(tmp_path)
    talks.add("what does carbonara look like?", "Here it is.", role="Chef", board="## Carbonara")
    talks.add("movie mode", "Done.", typed=True, mode="Movie")
    first, second = talks.day(NOW.date())
    assert first.as_item() == {
        "at": "14:03", "you": "what does carbonara look like?", "abdoh": "Here it is.",
        "typed": False, "mode": "", "role": "Chef", "board": "## Carbonara",
    }  # fmt: skip
    assert second.typed and second.mode == "Movie"
    assert (tmp_path / "2026-11-25.jsonl").read_text(encoding="utf-8").count("\n") == 2


@pytest.mark.parametrize("you, abdoh", [("", "Hi."), ("hello", ""), ("  ", "  ")])
def test_nothing_is_kept_without_both_sides(tmp_path, you, abdoh):
    assert kept(tmp_path).add(you, abdoh) is None
    assert not list(tmp_path.iterdir())


def test_a_talk_past_midnight_stays_one_conversation(tmp_path):
    """At midnight the chat emptied itself in the middle of a late talk, and "yesterday" was
    the half of it."""
    evening, night = datetime(2026, 11, 24, 23, 50), datetime(2026, 11, 25, 1, 30)
    assert day_of(evening) == day_of(night) == date(2026, 11, 24)
    assert day_of(datetime(2026, 11, 25, 4, 0)) == date(2026, 11, 25)
    kept(tmp_path, evening).add("let's plan the trip", "Where to?")
    talks = kept(tmp_path, night)
    talks.add("to Lisbon", "In May?")
    assert talks.today() == date(2026, 11, 24)
    assert [e.you for e in talks.day(date(2026, 11, 24))] == ["let's plan the trip", "to Lisbon"]
    later = kept(tmp_path)  # on the 25th: "yesterday" is all of it, "the 25th" its last part
    assert len(later.exchanges(date(2026, 11, 24), date(2026, 11, 24))) == 2
    assert [e.you for e in later.exchanges(date(2026, 11, 25), date(2026, 11, 25))] == ["to Lisbon"]


def test_a_very_long_answer_is_cut(tmp_path):
    talks = kept(tmp_path)
    talks.add("tell me everything", "word " * 5000)
    (exchange,) = talks.day(NOW.date())
    assert len(exchange.abdoh) == MAX_ABDOH and exchange.abdoh.endswith("…")


def test_a_week_is_kept_and_older_days_are_deleted(tmp_path):
    for back in range(10):
        kept(tmp_path, NOW - timedelta(days=back)).add(f"day {back}", "ok")
    talks = kept(tmp_path)
    assert talks.clean() == 2  # 8 and 9 days ago
    assert [d for d, _ in talks.days_kept()] == [NOW.date() - timedelta(days=b) for b in range(8)]
    assert talks.oldest_kept() == date(2026, 11, 18)


def test_the_first_exchange_of_a_day_cleans_up(tmp_path):
    kept(tmp_path, NOW - timedelta(days=9)).add("old", "ok")
    kept(tmp_path).add("new", "ok")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2026-11-25.jsonl"]


def test_days_newest_first_with_how_many(tmp_path):
    kept(tmp_path, NOW - timedelta(days=1)).add("a", "b")
    for _ in range(3):
        kept(tmp_path).add("c", "d")
    assert kept(tmp_path).days_kept() == [(date(2026, 11, 25), 3), (date(2026, 11, 24), 1)]


def test_exchanges_between_two_days(tmp_path):
    for back in range(4):
        kept(tmp_path, NOW - timedelta(days=back)).add(f"day {back}", "ok")
    talks = kept(tmp_path)
    found = talks.exchanges(date(2026, 11, 23), date(2026, 11, 24))
    assert [e.you for e in found] == ["day 2", "day 1"]
    assert [e.you for e in talks.exchanges()] == ["day 3", "day 2", "day 1", "day 0"]


def test_delete_a_day_and_forget_all(tmp_path):
    kept(tmp_path, NOW - timedelta(days=1)).add("a", "b")
    talks = kept(tmp_path)
    talks.add("c", "d")
    assert talks.delete_day(date(2026, 11, 24)) and not talks.delete_day(date(2026, 11, 24))
    assert talks.forget_all() == 1 and talks.days_kept() == []


def test_a_broken_line_is_skipped(tmp_path):
    talks = kept(tmp_path)
    talks.add("first", "one")
    with (tmp_path / "2026-11-25.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"at": "2026-11-25T14:04:00", "you": "cut of\n')  # the computer went off
    talks.add("second", "two")
    assert [e.you for e in talks.day(NOW.date())] == ["first", "second"]
    assert Exchange.read("not json") is None


def test_odd_letters_cost_no_exchange(tmp_path):
    """Half an emoji (an AI's page cut its text there), a line separator from a web page, and a
    line that ended in the middle of a letter when the power went."""
    kept = Conversations(tmp_path)
    kept.add("how did it go?", "Great \ud83d!")
    kept.add("سؤال", "one\u2028two\x85three")
    (path,) = tmp_path.iterdir()
    path.write_bytes(path.read_bytes() + '{"at": "2026-12-23T09:00:00", "you": "نعم'.encode()[:-1])
    assert [(e.you, e.abdoh) for e in kept.day(kept.today())] == [
        ("how did it go?", "Great \ufffd!"), ("سؤال", "one\u2028two\x85three")]  # fmt: skip
    assert kept.days_kept() == [(kept.today(), 2)]


def test_other_files_in_the_folder_are_left_alone(tmp_path):
    (tmp_path / "notes.txt").write_text("mine")
    (tmp_path / "2020-01-01.jsonl.bak").write_text("mine")
    kept(tmp_path).clean()
    kept(tmp_path).forget_all()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2020-01-01.jsonl.bak", "notes.txt"]


@pytest.mark.parametrize(
    "day, label",
    [
        (date(2026, 11, 25), "Today"),
        (date(2026, 11, 24), "Yesterday"),
        (date(2026, 11, 21), "Saturday 21 November"),
        (date(2025, 12, 31), "Wednesday 31 December 2025"),
    ],
)
def test_day_labels(day, label):
    assert day_label(day, date(2026, 11, 25)) == label


def test_a_week_of_a_busy_owner_is_small(tmp_path):
    """The owner's heaviest day so far was about 52 KB of log: a week stays well under 1 MB."""
    talks = kept(tmp_path)
    for _ in range(150):
        talks.add("explain the pumping lemma once more " * 3, "Sure. " * 60, role="Professor")
    assert (tmp_path / "2026-11-25.jsonl").stat().st_size < 100_000


# ----- the daemon keeps what you said and what it answered -----


def daemon_with(tmp_path, replies, **cfg):
    bus = Bus()
    daemon = make_daemon(StubRouter(replies), cfg=Config(app_dir=tmp_path, **cfg), bus=bus)
    return daemon, Conversations(tmp_path / FOLDER)


def test_spoken_and_typed_requests_are_kept(tmp_path):
    daemon, talks = daemon_with(tmp_path, ["It's sunny.", Done(""), iter(["Sure.", "Here."])])
    daemon.handle_text("what's the weather", voice=True)
    daemon.handle_text("open spotify")
    daemon.handle_text("tell me more")
    found = talks.exchanges()
    assert [(e.you, e.abdoh, e.typed) for e in found] == [
        ("what's the weather", "It's sunny.", False),
        ("open spotify", "Done.", True),
        ("tell me more", "Sure. Here.", True),
    ]
    assert ("conversations", None) in daemon.bus.pending_events()


@pytest.mark.parametrize("cfg", [{"memory": False}, {"keep_conversations": False}])
def test_nothing_is_kept_with_memory_or_the_switch_off(tmp_path, cfg):
    daemon, talks = daemon_with(tmp_path, ["It's sunny."], **cfg)
    daemon.handle_text("what's the weather")
    assert talks.exchanges() == [] and not (tmp_path / FOLDER).exists()


def test_what_abdoh_says_by_itself_is_not_kept(tmp_path):
    daemon, talks = daemon_with(tmp_path, [])
    daemon.announce("Your 10 minute timer is done.")
    assert talks.exchanges() == []


def test_what_was_not_meant_for_abdoh_is_not_kept(tmp_path):
    class Turn:
        ignored, actions = True, []

    daemon, talks = daemon_with(tmp_path, [iter([])])
    daemon.router.last_turn = Turn()
    daemon.handle_text("no, I was talking to my sister", voice=True, woken=True)
    assert talks.exchanges() == []


def test_the_board_and_the_role_are_kept_with_the_answer(tmp_path):
    class Role:
        name = "Chef"

    class Acting:
        current = Role()

    daemon, talks = daemon_with(tmp_path, [])

    def answer():
        daemon._on_board(7, "## Carbonara")
        yield "Here it is."

    daemon.router.replies = [answer()]
    daemon.router.acting = Acting()
    daemon.handle_text("show me carbonara")
    (exchange,) = talks.exchanges()
    assert (exchange.role, exchange.board, exchange.abdoh) == (
        "Chef",
        "## Carbonara",
        "Here it is.",
    )


def test_housekeeping_deletes_old_conversations(tmp_path):
    old = datetime.now() - timedelta(days=9)
    kept(tmp_path / FOLDER, now=old).add("old", "ok")  # 9 days ago
    daemon, talks = daemon_with(tmp_path, [], day_summaries=False)
    daemon._housekeeping_tick()
    assert not list((tmp_path / FOLDER).iterdir())


# ----- the Memory page -----


def test_the_memory_page_lists_opens_and_deletes_days(tmp_path, monkeypatch):
    from abdoh.ui.api import AppApi, UiState

    monkeypatch.setattr("abdoh.conversations.datetime", FrozenDatetime)
    api = AppApi(Bus(), UiState(), Config(app_dir=tmp_path))
    kept(tmp_path / FOLDER, NOW - timedelta(days=4)).add("a", "b")
    kept(tmp_path / FOLDER).add("what's the weather", "It's sunny.")
    listed = api.conversations()
    assert listed["since"] == "Saturday 21 November" and listed["keep_days"] == 7
    assert [(d["label"], d["count"]) for d in listed["days"]] == [
        ("Today", 1),
        ("Saturday 21 November", 1),
    ]
    day = api.conversation_day("2026-11-25")
    assert (
        day["ok"] and day["label"] == "Today" and day["exchanges"][0]["you"] == "what's the weather"
    )
    assert api.conversation_day("2026-11-20")["ok"] is False
    assert api.conversation_day("../../etc")["ok"] is False
    assert api.delete_conversation_day("2026-11-21")["ok"]
    assert api.forget_conversations() == {"ok": True, "days": 1}
    assert api.conversations()["days"] == []


def test_the_memory_page_shows_days_that_only_have_their_summary(tmp_path, monkeypatch):
    from abdoh.conversations import DIARY, Summary
    from abdoh.ui.api import AppApi, UiState

    monkeypatch.setattr("abdoh.conversations.datetime", FrozenDatetime)
    api = AppApi(Bus(), UiState(), Config(app_dir=tmp_path))
    kept(tmp_path / FOLDER).add("a pasta recipe please", "Carbonara: eggs and pecorino.")
    kept(tmp_path / FOLDER, NOW - timedelta(days=1)).add("which lamps", "Two WiZ.")
    days = (
        Summary(date(2026, 11, 24), "New lamps", "- Two WiZ E27, warm white."),
        Summary(date(2026, 10, 14), "Planned the trip", "- TAP on 3 May, 89 euros.", "Lisbon"),
    )
    (tmp_path / FOLDER / DIARY).write_text("".join(s.as_text() for s in days), encoding="utf-8")
    listed = api.conversations()
    assert listed["since"] == "Wednesday 14 October"
    assert [(d["label"], d["count"], d["summary"], d["headline"]) for d in listed["days"]] == [
        ("Today", 1, False, ""),
        ("Yesterday", 1, True, "New lamps"),
        ("Wednesday 14 October", 0, True, "Planned the trip"),
    ]
    assert [d["month"] for d in listed["days"]][1:] == ["November 2026", "October 2026"]
    long_ago = api.conversation_day("2026-10-14")
    assert long_ago["ok"] and long_ago["exchanges"] == []
    assert long_ago["summary"] == {
        "headline": "Planned the trip",
        "text": "- TAP on 3 May, 89 euros.",
    }
    assert api.conversation_day("2026-11-25")["summary"] is None

    def search(text):
        return api.search_conversations(text)["dates"]

    assert search("lisbon tap") == ["2026-10-14"] == search("october")
    assert search("wiz") == ["2026-11-24"] and search("PECORINO") == ["2026-11-25"]
    assert search("e") == ["2026-11-25", "2026-11-24", "2026-10-14"]
    assert search("submarine") == search("  ") == search(None) == []
    lines = api.search_conversations("pecorino")["lines"]["2026-11-25"]
    assert lines and "pecorino" in lines[0]["text"].lower()
    assert lines[0]["who"] in ("You", "Abdoh") and lines[0]["at"] == 0
    assert api.search_conversations("lisbon")["lines"] == {"2026-10-14": []}  # only its summary
    assert api.delete_conversation_day("2026-10-14")["ok"]
    assert search("lisbon") == [] and api.conversation_day("2026-10-14")["ok"] is False


def test_deleting_today_empties_the_chat_and_the_ai_forgets_it(tmp_path, monkeypatch):
    """The Memory page deleted today's conversation, but the AI still knew it and it stayed in
    the chat."""
    from abdoh.phone.hub import PhoneHub
    from abdoh.ui.api import AppApi, UiState

    monkeypatch.setattr("abdoh.conversations.datetime", FrozenDatetime)
    bus, state = Bus(), UiState()
    api = AppApi(bus, state, Config(app_dir=tmp_path))
    kept(tmp_path / FOLDER, NOW - timedelta(days=4)).add("a", "b")
    kept(tmp_path / FOLDER).add("my secret", "Okay.")
    assert api.delete_conversation_day("2026-11-21")["ok"]
    assert bus.next_request(0) is None  # an earlier day: the chat stays
    assert api.delete_conversation_day("2026-11-25")["ok"]
    assert bus.next_request(0) == ("forget_today", None)
    api.forget_conversations()
    assert bus.next_request(0) == ("forget_today", None)

    daemon, _ = daemon_with(tmp_path, [])
    forgot, seen = [], []
    daemon.router.forget_today = lambda: forgot.append(True)
    daemon.bus.listen(lambda kind, value: seen.append(kind))
    daemon.handle_request("forget_today", None)
    assert forgot == [True] and seen == ["chat_clear"]
    hub = PhoneHub(bus)
    for shown in (state.feed, hub.take):
        shown("history", "You: my secret")
        shown("chat_clear", None)
    assert state.snapshot()["history"] == [] == hub.state()["history"]
    assert [e["type"] for e in hub.events(0, wait=0)["events"]] == ["history", "clear"]
    state.feed("chat_clear", None)
    assert state.drain() == [("clear", None)]  # as at the start of a new day


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def test_how_long_they_are_kept_is_a_setting(app_dir):
    from abdoh.settings import SettingsError, save_settings

    assert save_settings(app_dir, {"conversation_days": 14}).conversation_days == 14
    with pytest.raises(SettingsError):
        save_settings(app_dir, {"conversation_days": 0})
    assert save_settings(app_dir, {"keep_conversations": False}).keep_conversations is False


def test_a_found_line_shows_the_part_with_the_words(tmp_path):
    from abdoh.conversations import _around

    long = "one two three " * 40 + "the needle is here " + "four five " * 40
    part = _around(long, ["needle"])
    assert part.startswith("…") and part.endswith("…") and "the needle is here" in part
    assert len(part) <= 162
    assert _around("A short\nline.", ["line"]) == "A short line."
    days = kept(tmp_path)
    days.add("open the garage", "Done.")
    days.add("and the lights", "The garage lights are on.")
    today = days.today()
    assert [x["at"] for x in days.lines("garage lights", today)] == [1]  # both words
    assert [(x["at"], x["who"]) for x in days.lines("open lights", today)] == [
        (0, "You"), (1, "You"), (1, "Abdoh")]  # fmt: skip
