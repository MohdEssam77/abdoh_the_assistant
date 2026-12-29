"""abdoh_core/when_words.py: a day in words the date field can't read, by the quick AI."""

from datetime import datetime

from abdoh_core import when_words as W

NOW = "2026-12-29T15:10"


def test_the_ai_says_which_day_is_meant():
    asked = []

    def ai(prompt, seconds):
        asked.append(prompt)
        return "2027-01-08T14:00"

    got = W.ask("the friday after next, after lunch", NOW, False, False, ai)
    assert got == {"ok": True, "value": "2027-01-08T14:00"}
    assert "Tuesday 2026-12-29, 15:10" in asked[0] and "the friday after next" in asked[0]
    assert W.AHEAD in asked[0]
    assert W.BEHIND in W.prompt("last weekend", datetime(2026, 12, 29), True, True)


def test_only_a_real_day_is_taken():
    assert W.read("NONE", False) == ""
    assert W.read("2027-02-30T09:00", False) == ""
    assert W.read("2027-02-03", False) == ""  # a time is needed
    assert W.read("It's 2027-02-03T09:00.", True) == "2027-02-03"


def test_without_an_ai_nothing_is_guessed():
    def broken(prompt, seconds):
        raise TimeoutError

    assert W.ask("whenever", NOW, False, False, None) == {"ok": False, "value": ""}
    assert W.ask("whenever", NOW, False, False, broken) == {"ok": False, "value": ""}
