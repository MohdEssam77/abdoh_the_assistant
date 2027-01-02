"""A yes that comes late, or that may be Abdoh's own voice (the review of 2027-01-02): what waits
in Abdoh's browser can buy or delete, so it's asked once more, never just done."""

from __future__ import annotations

import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from abdoh.commands.matcher import normalize
from abdoh.commands.registry import CommandRegistry
from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.router import Router
from abdoh.speech.tts import FakeSpeaker
from abdoh.system_skills import CONFIRM_SECONDS, answer_to

QUESTION = "Before I click “Buy”, I need your OK."


class Asks:
    """A router with one question that waits, and what the answers to it did."""

    def __init__(self, tmp_path):
        cfg = Config(app_dir=tmp_path)
        cfg.claude.backend = "off"
        self.router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
        self.did: list[str] = []
        self.waits = True
        self.router.ask_first(
            lambda: self.did.append("yes") or "Approved.",
            QUESTION,
            on_no=lambda: self.did.append("no") or "Cancelled.",
            waits=lambda: self.waits,
        )

    def later(self):
        """More than a minute goes by."""
        asked = self.router._yes_asked
        old = replace(asked, at=asked.at - CONFIRM_SECONDS - 1)
        self.router._yes_asked = self.router._still_asked = old

    def says(self, words):
        return self.router._answer_to_asked(normalize(words))


@pytest.fixture
def asks(tmp_path):
    return Asks(tmp_path)


def test_within_the_minute_a_yes_does_it_at_once(asks):
    assert asks.says("Yes, please") == "Approved." and asks.did == ["yes"]


@pytest.mark.parametrize(("words", "did"), [("yes", "yes"), ("okay", "yes"), ("no", "no")])
def test_a_late_answer_is_asked_for_once_more(asks, words, did):
    asks.later()
    assert asks.says(words) == QUESTION and asks.did == []  # it may be about something else
    asks.says(words)
    assert asks.did == [did]


@pytest.mark.parametrize("words", ["great", "cancel my meeting", "stop the music", "what's new"])
def test_late_other_words_are_no_answer(asks, words):
    asks.later()
    assert asks.says(words) is None and asks.did == [] and asks.router._unanswered is None


def test_after_talking_about_something_else_the_ai_has_it_asked_again(asks):
    assert asks.says("what time is it") is None
    asks.router._unanswered = None  # that was answered
    assert asks.says("yes") is None and asks.did == []
    late = asks.router._unanswered
    assert late.late and late.question == QUESTION
    assert asks.router._ask_again(late) == QUESTION
    assert asks.says("yes") == "Approved." and asks.did == ["yes"]


def test_the_ai_hears_that_it_may_be_about_something_else(asks):
    heard = []

    class Brain:
        def stream(self, prompt, *_, **__):
            heard.append(prompt)
            yield "ACTION ask_again: now\n"

    asks.router.brain = Brain()
    asks.says("what time is it")
    asks.router._unanswered = None
    said = asks.router.handle("yes")
    said = said if isinstance(said, str) else " ".join(said)
    assert "still waits" in heard[0] and QUESTION in heard[0]
    assert QUESTION in said and asks.did == []


def test_a_newer_question_gets_the_yes(asks):
    asks.router.ask_first(lambda: "Restarting.", "Should I restart?")
    assert asks.says("yes") == "Restarting." and asks.did == []
    assert asks.says("yes") is None and asks.router._unanswered.question == QUESTION


def test_once_it_was_answered_on_the_page_nothing_is_asked(asks):
    asks.later()
    asks.waits = False
    assert asks.says("yes") is None and asks.router._unanswered is None and asks.did == []


def test_the_minute_begins_when_abdoh_says_it(asks):
    """It waits until Abdoh is free: your yes right after hearing it counts."""
    asks.later()
    asks.router.asks_now("Something else.")
    assert asks.router._yes_asked.at < time.monotonic() - CONFIRM_SECONDS
    asks.router.asks_now(QUESTION)
    assert asks.says("yes") == "Approved."


def test_the_daemons_question_waits_as_long_as_the_browser_does(tmp_path):
    cfg = Config(app_dir=tmp_path)
    cfg.claude.backend = "off"
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    wake = SimpleNamespace(detect=lambda b: False, reset=lambda: None)
    hears = SimpleNamespace(transcribe=lambda audio: "")
    daemon = Daemon(cfg, router, FakeSpeaker(), None, wake, hears, bus=Bus())
    paused = SimpleNamespace(
        summary="click Buy", view=lambda: {"summary": "click"}, cancel=lambda: None
    )
    question = daemon._browser_asks(daemon.jobs.add("buy it"), paused)
    assert router._still_waiting().question == question
    daemon._browser_paused = None
    assert router._still_waiting() is None


@pytest.mark.parametrize("words", ["do", "go", "please"])
def test_half_a_sentence_isnt_a_yes(words):
    """ "Do" may be all that was heard of "do not", "please" of "please don't"."""
    assert answer_to("Delete it?", words) == "other"


@pytest.mark.parametrize("words", ["do it", "do that", "go ahead", "go on", "please do"])
def test_the_whole_one_still_is(words):
    assert answer_to("Delete it?", words) == "yes"


def test_loose_words_over_a_reply_may_be_abdohs_own(tmp_path, monkeypatch):
    cfg = Config(app_dir=tmp_path)
    cfg.claude.backend = "off"
    router = Router(cfg, CommandRegistry(tmp_path / "none.yaml"))
    wake = SimpleNamespace(detect=lambda b: False, reset=lambda: None)
    hears = SimpleNamespace(transcribe=lambda audio: "Delete it")
    daemon = Daemon(cfg, router, FakeSpeaker(), None, wake, hears, bus=Bus())
    daemon.voice_watch = SimpleNamespace(
        pre_roll=lambda: b"", clean=lambda b, t: b, rearm=lambda: None, false_alarm=lambda: None
    )
    daemon._answered = True
    monkeypatch.setattr("abdoh.daemon.record_until_silence", lambda *a, **kw: b"\x00\x01")
    daemon._browser_paused = SimpleNamespace(summary="delete it")
    daemon._you_stopped = False
    monkeypatch.setattr(daemon, "_own_words", lambda text: True)
    assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == ""  # its own question
    hears.transcribe = lambda audio: "Yes"
    daemon._you_stopped = False
    assert daemon._heard_voice(SimpleNamespace(read=lambda: b"")) == "Yes"
