"""Remembering earlier conversations: reading <when>, finding the exchanges, asking again."""

from datetime import date, datetime, timedelta

import pytest
from test_router import FakeAct, LookingBrain

from abdoh.claude.brain import system_prompt
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.conversations import DIARY, FOLDER, Conversations, Exchange, Summary
from abdoh.recall import (
    MAX_CHARS,
    MAX_SUMMARIES,
    describe,
    find,
    follow_up,
    line,
    notes,
    parse_when,
    split,
)
from abdoh.router import Router

TODAY = date(2026, 11, 25)  # a Wednesday
NOW = datetime(2026, 11, 25, 18, 0)


def kept(folder, at=NOW):
    return Conversations(folder, now=lambda: at)


@pytest.mark.parametrize(
    "when, first, last",
    [
        ("2026-11-23", date(2026, 11, 23), date(2026, 11, 23)),
        ("2026-11-20 to 2026-11-23", date(2026, 11, 20), date(2026, 11, 23)),
        ("", date(2026, 11, 18), TODAY),
        ("today", TODAY, TODAY),
        ("yesterday", date(2026, 11, 24), date(2026, 11, 24)),
        ("gestern", date(2026, 11, 24), date(2026, 11, 24)),
        ("the day before yesterday", date(2026, 11, 23), date(2026, 11, 23)),
        ("monday", date(2026, 11, 23), date(2026, 11, 23)),
        ("on Wednesday", date(2026, 11, 18), date(2026, 11, 18)),  # last week's: today is one
        ("Thursday", date(2026, 11, 19), date(2026, 11, 19)),
        ("am Montag", date(2026, 11, 23), date(2026, 11, 23)),
        ("last night", date(2026, 11, 24), date(2026, 11, 24)),
        ("3 days ago", date(2026, 11, 22), date(2026, 11, 22)),
        ("vor 2 Tagen", date(2026, 11, 23), date(2026, 11, 23)),
        ("this week", date(2026, 11, 18), TODAY),
        ("last week", date(2026, 11, 18), date(2026, 11, 24)),
        ("2026-10-01", date(2026, 10, 1), date(2026, 10, 1)),  # older than kept: none found
        ("2026-13-45", date(2026, 11, 18), TODAY),  # not a date: the whole week
    ],
)
def test_when(when, first, last):
    assert parse_when(when, TODAY) == (first, last)


def test_saying_which_days():
    assert describe(date(2026, 11, 24), date(2026, 11, 24), TODAY) == "yesterday"
    assert describe(date(2026, 11, 21), date(2026, 11, 21), TODAY) == "Saturday 21 November"
    assert describe(date(2026, 11, 21), TODAY, TODAY) == "from Saturday 21 November to today"


def test_split():
    assert split("carbonara | 2026-11-24") == ("carbonara", "2026-11-24")
    assert split("the DFA") == ("the DFA", "")


def exchange(you, abdoh, minute=0, board=""):
    return Exchange(NOW.replace(minute=minute), you, abdoh, board=board)


DAY = [
    exchange("what's the weather", "Sunny, 12 degrees.", 1),
    exchange("show me a DFA for numbers divisible by 3", "Here's the automaton.", 2, "```dot```"),
    exchange("why three states?", "One per remainder: 0, 1 and 2.", 3),
    exchange("play some jazz", "Done.", 4),
    exchange("set a timer for pasta", "Ten minutes, starting now.", 5),
]


def test_the_best_matches_come_with_the_one_before_and_after():
    night = Exchange(datetime(2026, 11, 25, 1, 30), "and the stars?", "Bright.")
    assert line(night, TODAY).startswith("[Yesterday, 01:30 at night] ")
    found = find(DAY, "the automata we did", TODAY)  # automaton ~ automata
    assert [e.you for e in found] == [
        "what's the weather",
        "show me a DFA for numbers divisible by 3",
        "why three states?",
    ]


def test_nothing_matches():
    assert find(DAY, "carbonara", TODAY) == []


def test_claude_is_asked_again_with_the_latest_when_no_words_match(tmp_path):
    talks = kept(tmp_path, NOW - timedelta(days=1))
    talks.add("show me a DFA for numbers divisible by 3", "The state is the remainder.")
    message = follow_up(kept(tmp_path), "automaton explanation", "yesterday", "how many states?")
    assert "User: show me a DFA" in message and "other words" in message


def test_everything_means_the_latest():
    assert [e.you for e in find(DAY, "everything", TODAY)] == [e.you for e in DAY]


def test_at_most_about_4000_characters():
    many = [exchange(f"question {i} about lamps", "word " * 200, i % 60) for i in range(60)]
    found = find(many, "lamps", TODAY)
    sent = "\n".join(line(e, TODAY) for e in found)  # what Claude gets
    assert 0 < len(found) < 60 and len(sent) <= MAX_CHARS
    assert found[-1].you == "question 59 about lamps"  # the latest of equal matches first


def test_the_message_for_claude(tmp_path):
    talks = kept(tmp_path, NOW - timedelta(days=1))
    talks.add("show me a DFA for numbers divisible by 3", "Here's the automaton.", role="Professor")
    message = follow_up(kept(tmp_path), "DFA", "2026-11-24", "what was yesterday's automaton?")
    assert "(yesterday)" in message and '"DFA"' in message
    assert "[Yesterday, 18:00, acting as Professor] User: show me a DFA" in message
    assert '"what was yesterday\'s automaton?"' in message and "recall again" in message


def test_the_message_when_nothing_is_found(tmp_path):
    kept(tmp_path).add("what's the weather", "Sunny.")
    nothing = follow_up(kept(tmp_path), "carbonara", "", "the recipe from last week?")
    # none in those words: the latest ones, and Claude judges (it said automaton, it was a DFA)
    assert 'none uses the words "carbonara"' in nothing and "User: what's the weather" in nothing
    assert "kept for 7 days" in nothing
    none_kept = follow_up(kept(tmp_path), "", "2026-11-22", "what did we talk about on Sunday?")
    assert none_kept.startswith("No conversations are kept from Sunday 22 November")
    too_old = follow_up(kept(tmp_path), "lamps", "2026-10-01", "what did I say on 1 October?")
    assert "from Thursday 1 October" in too_old and "kept for 7 days" in too_old


# ----- the router: Claude asks, Abdoh finds, Claude answers -----


def recall_router(tmp_path, brain, **cfg):
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path, **cfg), CommandRegistry(path), brain=brain,
                    act=FakeAct())  # fmt: skip
    seen = []
    router.on_activity = seen.append
    return router, seen


def test_claude_recalls_and_then_answers(tmp_path):
    talks = Conversations(tmp_path / FOLDER)
    talks.add("how do I make carbonara", "Eggs, pecorino, guanciale, no cream.")
    brain = LookingBrain(
        first=("ACTION recall: carbonara | \n",), second=("You said eggs ", "and pecorino.")
    )
    router, seen = recall_router(tmp_path, brain)
    said = list(router.handle("what was in the carbonara you told me about"))
    assert said == ["You said eggs and pecorino."] and seen == ["Remembering"]
    (_, _), (message, image) = brain.asked
    assert image is None and "Eggs, pecorino, guanciale" in message
    assert '"what was in the carbonara you told me about"' in message


def summed(folder, *days):
    """These days were summed up long ago: (day, headline, text, topics)."""
    folder.mkdir(parents=True, exist_ok=True)
    diary = [Summary(date.fromisoformat(day), *rest).as_text() for day, *rest in days]
    (folder / DIARY).write_text("".join(diary), encoding="utf-8")


LISBON = ("2026-10-14", "Planned the Lisbon trip", "- TAP on 3 May, 89 euros.", "Lissabon, flight")
LAMPS = ("2026-11-20", "New lamps for the desk", "- WiZ, the warm ones.\n- Still open: a third.",
         "bulb, light")  # fmt: skip
PASTA = ("2026-11-23", "Carbonara and a joke", "- Eggs, pecorino, no cream.", "recipe, dinner")


def test_a_day_of_last_month_is_remembered_from_its_summary(tmp_path):
    """After a week everything about a day was gone."""
    summed(tmp_path, LISBON, LAMPS, PASTA)
    kept(tmp_path).add("hello", "Hi.")
    message = follow_up(kept(tmp_path), "the flight to Lisbon", "last month", "what was the price?")
    assert "from Wednesday 14 October to Saturday 31 October" in message  # the 14th: the oldest
    assert "Wednesday 14 October: Planned the Lisbon trip\n- TAP on 3 May, 89 euros." in message
    assert "Carbonara" not in message and "Hi." not in message
    # Without a time: the day it's about, and the others in a few words, to open one of them
    message = follow_up(kept(tmp_path), "the flight", "", "what was the price?", again=True)
    assert "89 euros" in message and "none uses the words" not in message
    assert "- Friday 20 November (2026-11-20): New lamps for the desk" in message
    assert "warm ones" not in message and "recall: <what> | <its date>" in message
    again = follow_up(kept(tmp_path), "the flight", "", "what was the price?")
    assert "recall: <what>" not in again and "Don't ask to recall again" in again
    # Nothing in those words: the latest days, and the AI judges
    message = follow_up(kept(tmp_path), "submarine", "", "the thing we said?")
    assert "User: hello" in message and "no cream" in message


def test_a_year_of_days_is_searched_in_a_moment(tmp_path):
    import time

    days = [(str(TODAY - timedelta(days=n + 1)), f"Day {n}", "x") for n in range(365)]
    text = [f"- something about topic {{}} and word{i}" for i in range(40)]
    summed(tmp_path, *((d, h, "\n".join(text).format(*[n] * 40), t)
                       for n, (d, h, t) in enumerate(days)))  # fmt: skip
    began = time.perf_counter()
    message = follow_up(kept(tmp_path), "topic 200 lamps submarine", "", "what was it?", True)
    took = time.perf_counter() - began
    assert "Day 200\n" in message and len(message) < 2 * MAX_SUMMARIES
    assert took < 2.0  # 0.1 s on the owner's computer


def test_the_ai_opens_one_of_the_other_days(tmp_path):
    summed(tmp_path / FOLDER, LISBON, LAMPS, PASTA)
    brain = LookingBrain(
        first=("ACTION recall: the warm light | \n",),
        second=("ACTION recall: warm light | 2026-11-20\n",),
    )
    brain.replies.append(("ACTION recall: again | \n", "The warm WiZ ones."))
    router, seen = recall_router(tmp_path, brain)
    router.cfg.summary_days = 3650
    assert list(router.handle("which lamps did we pick")) == ["The warm WiZ ones."]
    assert len(brain.asked) == 3 and "warm ones" in brain.asked[2][0]


def test_the_last_days_are_in_the_instructions(tmp_path, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr("abdoh.conversations.datetime", Frozen)
    cfg = Config(app_dir=tmp_path)
    assert "Your notes of the last days" not in system_prompt(cfg)
    summed(tmp_path / FOLDER, LISBON, LAMPS, PASTA)
    prompt = system_prompt(cfg)  # at once: nothing was restarted
    assert "Monday 23 November 2026: Carbonara and a joke\n- Eggs, pecorino, no cream." in prompt
    assert "Friday 20 November 2026: New lamps for the desk\n" in prompt
    assert "WiZ, the warm ones" not in prompt and "Lisbon" not in prompt  # the last day, two weeks
    assert "when your notes below don't answer it" in prompt
    cfg.keep_conversations = False
    assert "Carbonara" not in system_prompt(cfg)
    assert notes(kept(tmp_path / "nothing")) == ""


@pytest.mark.parametrize(
    "when, first, last",
    [
        ("two weeks ago", date(2026, 11, 8), date(2026, 11, 14)),
        ("a week ago", date(2026, 11, 15), date(2026, 11, 21)),
        ("10 days ago", date(2026, 11, 14), date(2026, 11, 16)),
        ("3 months ago", date(2026, 8, 12), date(2026, 9, 11)),
        ("the last two weeks", date(2026, 11, 11), TODAY),
        ("last week", date(2026, 11, 16), date(2026, 11, 24)),
        ("last month", date(2026, 10, 1), date(2026, 10, 31)),
        ("this month", date(2026, 11, 1), TODAY),
        ("in October", date(2026, 10, 1), date(2026, 10, 31)),
        ("in December", date(2025, 12, 1), date(2025, 12, 31)),
        ("in October 2025", date(2025, 11, 25), date(2025, 10, 31)),  # before what's kept
        ("on October 23rd", date(2026, 10, 23), date(2026, 10, 23)),
        ("on the 23rd of October", date(2026, 10, 23), date(2026, 10, 23)),
        ("Friday, 23 October 2026", date(2026, 10, 23), date(2026, 10, 23)),
        ("from September to October", date(2026, 9, 1), date(2026, 10, 31)),
        ("last weekend", date(2026, 11, 21), date(2026, 11, 22)),
        ("last year", date(2025, 11, 25), date(2025, 12, 31)),
        ("this year", date(2026, 1, 1), TODAY),
        ("recently", date(2026, 11, 11), TODAY),
        ("vor zwei Wochen", date(2026, 11, 8), date(2026, 11, 14)),
        ("vor einem Monat", date(2026, 10, 11), date(2026, 11, 10)),
        ("letzten Monat", date(2026, 10, 1), date(2026, 10, 31)),
        ("am 23. Oktober", date(2026, 10, 23), date(2026, 10, 23)),
        ("im März", date(2026, 3, 1), date(2026, 3, 31)),
        ("a long time ago", date(2025, 11, 25), TODAY),
        ("February 30", date(2026, 2, 1), date(2026, 2, 28)),
    ],
)
def test_when_with_a_year_of_days(when, first, last):
    found = parse_when(when, TODAY, 365)
    assert found == (first, last) or found[1] == last < TODAY - timedelta(days=365)


def test_only_one_recall_per_request(tmp_path):
    brain = LookingBrain(
        first=("ACTION recall: lamps | \n",),
        second=("ACTION recall: again |\n", "I don't remember."),
    )
    router, seen = recall_router(tmp_path, brain)
    assert list(router.handle("what did I say about the lamps")) == ["I don't remember."]
    assert len(brain.asked) == 2


@pytest.mark.parametrize("cfg", [{"memory": False}, {"keep_conversations": False}])
def test_no_recall_when_conversations_are_not_kept(tmp_path, cfg):
    brain = LookingBrain(first=("ACTION recall: lamps | \n", "I can't remember that."))
    router, seen = recall_router(tmp_path, brain, **cfg)
    assert list(router.handle("what did I say about the lamps")) == ["I can't remember that."]
    assert len(brain.asked) == 1 and seen == []


def test_claude_is_told_only_while_they_are_kept(tmp_path):
    def prompt(**cfg):
        return system_prompt(Config(app_dir=tmp_path, **cfg))

    assert "ACTION recall:" in prompt() and "last 7 days" in prompt()
    assert "ACTION recall:" not in prompt(keep_conversations=False)
    assert "ACTION recall:" not in prompt(memory=False)
    assert "last 14 days" in prompt(conversation_days=14)


def test_a_day_later_this_month_is_last_years():
    """Before: on December 5, "December 20" meant from December 20 to December 5."""
    for when in ("December 20", "on the 20th of December"):
        first, last = parse_when(when, date(2026, 12, 5), 400)
        assert first == last == date(2025, 12, 20)
    first, last = parse_when("2026-12-20", date(2026, 12, 5), 400)  # to come: nothing is there
    assert first <= last
