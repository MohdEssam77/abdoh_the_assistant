import pytest

from abdoh.jobs import minutes_text


@pytest.mark.parametrize("seconds", [0, 20])
def test_under_a_minute(seconds):
    assert minutes_text(seconds) == "less than a minute"


def test_one_minute():
    assert minutes_text(60) == "1 minute"


@pytest.mark.parametrize(("seconds", "text"), [(120, "2 minutes"), (600, "10 minutes")])
def test_several_minutes(seconds, text):
    assert minutes_text(seconds) == text
