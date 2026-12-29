"""Finding earlier talk (abdoh/wordsearch.py), and Abdoh being reminded of it by itself."""

import time
from datetime import date, timedelta

from test_meant import FakeBrain
from test_recall import NOW, TODAY, exchange, kept, recall_router

from abdoh.conversations import FOLDER, Summary
from abdoh.recall import find, pick_days, reminded
from abdoh.wordsearch import MISHEARD, Search, forms


def test_other_forms_inside_a_word_and_misheard():
    there = {"lamps", "schreibtischlampe", "krekos", "2026", "lisbon", "listen"}
    assert set(forms("lamp", there)) == {"lamps"}
    assert set(forms("lampe", there)) == {"lamps", "schreibtischlampe"}
    assert forms("crekos", there) == {"krekos": MISHEARD}
    assert set(forms("lisbon", there)) == {"lisbon"}  # there as it is: nothing is guessed
    assert forms("2025", there) == {} and forms("dfa", there) == {}


def test_a_rare_word_says_more_than_common_ones():
    texts = [[(1, f"the trip and the hotel, day {n}")] for n in range(20)]
    texts.append([(1, "tickets for lisbon")])
    scores = [score for score, *_ in Search(texts).look({"trip", "lisbon"})]
    assert max(range(21), key=scores.__getitem__) == 20


def test_the_exchange_about_it_wins_over_later_ones_with_a_common_word():
    talks = [exchange("which lamp for the bedroom", "The warm Krekos one.", 1)]
    talks += [exchange(f"turn the lamp off {n}", "Done.", n) for n in range(2, 40)]
    found = find(talks, "crekos lamp, bedroom light", TODAY, limit=300)
    assert talks[0] in found


def test_a_days_headline_counts_more_than_its_text():
    a = Summary(date(2026, 11, 1), "Planned the Lisbon trip", "- Hotel booked.")
    b = Summary(date(2026, 11, 2), "Fixed the login", "- Lisbon was mentioned.")
    whole, _, about = pick_days([a, b], "lisbon", TODAY)
    assert about and whole[0] == a


# ----- reminded by itself -----


def talked(folder):
    talks = kept(folder, NOW - timedelta(days=2))
    talks.add("which lamp for the bedroom", "The warm Wiz one, 2700 kelvin.")
    for n in range(12):
        talks.add(f"what's the weather {n}", "Sunny.")
    return kept(folder)


def test_what_you_say_reminds_of_it_once(tmp_path):
    talks, given = talked(tmp_path), set()
    note = reminded(talks, "order that warm lamp for the bedroom", given)
    assert "2700 kelvin" in note and "Monday 23 November" in note and len(note) < 600
    assert reminded(talks, "order that warm lamp for the bedroom", given) == ""


def test_nearly_everything_reminds_of_nothing(tmp_path):
    talks = talked(tmp_path)
    for said in ("what's the weather", "play some music", "bedroom", "how warm is it in rome",
                 "write an email to sara about the project and the lamp"):  # fmt: skip
        assert reminded(talks, said, set()) == "", said


def test_today_isnt_told_again(tmp_path):
    talks = kept(tmp_path)
    talks.add("which lamp for the bedroom", "The warm Wiz one.")
    assert reminded(talks, "the warm lamp in the bedroom", set()) == ""


def test_a_day_long_ago_with_the_line_about_it(tmp_path):
    talks = kept(tmp_path)
    days = {}
    for n in range(20, 60):
        day = TODAY - timedelta(days=n)
        days[day] = Summary(day, f"Day {n}", f"- Something {n}.\n- More of it.")
    day = date(2026, 10, 20)
    days[day] = Summary(day, "Planned Lisbon", "- Fixed a test.\n- Hotel Aurora for 90 euros.")
    tmp_path.mkdir(exist_ok=True)
    talks._write_diary(days)
    note = reminded(talks, "book the hotel in lisbon", set())
    assert "Tuesday 20 October: Planned Lisbon. Hotel Aurora for 90 euros." in note


def test_it_goes_along_with_the_request_and_can_be_off(tmp_path):
    talked(tmp_path / FOLDER)
    brain = FakeBrain(("Ordered.",), ("Ordered.",))
    router, _ = recall_router(tmp_path, brain)
    router.cfg.conversation_days = 3650
    list(router.handle("order that warm lamp for the bedroom"))
    assert "2700 kelvin" in brain.asked[0][0]
    router._reminded.clear()
    router.cfg.reminded_by_itself = False
    list(router.handle("order that warm lamp for the bedroom"))
    assert "This reminds you" not in brain.asked[1][0]


def test_a_changed_day_is_read_again(tmp_path):
    talks = kept(tmp_path)
    talks.add("one", "First.")
    assert len(talks.day(TODAY)) == 1
    talks.day(TODAY).clear()  # what's given out isn't what's remembered
    talks.add("two", "Second.")
    assert [e.you for e in talks.day(TODAY)] == ["one", "two"]


def test_a_full_year_takes_a_moment(tmp_path):
    talks = kept(tmp_path)
    days = {}
    for n in range(1, 365):
        day = TODAY - timedelta(days=n)
        text = "\n".join(
            f"- something{n * i % 4000} about thing{n + i} and more" for i in range(30)
        )
        days[day] = Summary(day, f"Headline{n} of it", text, f"topic{n}")
    talks._write_diary(days)
    for n in range(7):
        older = kept(tmp_path, NOW - timedelta(days=n + 1))
        for i in range(60):
            older.add(f"question{i} about lamps", "word " * 150)
    reminded(talks, "warm it up", set())
    began = time.perf_counter()
    reminded(talks, "order that warm lamp for the bedroom in lisbon", set())
    took = time.perf_counter() - began
    print(f"{took * 1000:.0f} ms")
    assert took < 1.0
