"""In a call (another app records): the wake word, the AI knowing, and speaking up by itself."""

import threading
import time
from types import SimpleNamespace

import pytest
from test_daemon import StubRouter, make_daemon

from abdoh.config import Config


def daemon_on_a_call(**cfg):
    daemon = make_daemon(StubRouter({}), cfg=Config(**cfg))
    daemon._others_recording = lambda: ["discord"]
    return daemon


def test_by_default_it_wakes_during_a_call():
    assert Config().wake_during_calls
    assert daemon_on_a_call()._may_wake()


def test_off_it_stays_asleep_during_a_call_only():
    daemon = daemon_on_a_call(wake_during_calls=False)
    assert not daemon._may_wake()
    daemon._others_recording = lambda: []
    assert daemon._may_wake()


def test_the_listener_drops_a_wake_word_it_may_not_take():
    from fakes import FakeMic, FakeTranscriber, FakeWakeWord
    from test_daemon import FakeSpeaker

    from abdoh.audio.listener import listen_for_request

    woke = []
    heard = listen_for_request(
        FakeMic([bytes(2560)] * 3),
        FakeWakeWord(fire_on=1),
        FakeTranscriber([]),
        FakeSpeaker(),
        Config(),
        on_wake=lambda: woke.append(True),
        may_wake=lambda: False,
    )
    assert heard is None and woke == []


def test_the_ai_is_told_about_the_call(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    class Brain:
        def stream(self, prompt, image=None):
            prompts.append(prompt)
            yield "ACTION ignore: not for me\n"

    prompts: list[str] = []
    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.brain = Brain()
    router.on_call = lambda: True
    assert " ".join(router.handle("we could do it on friday", woken=True)) == ""
    assert "in a call or meeting" in prompts[-1]
    " ".join(router.handle("tell me about friday"))  # typed: surely meant for Abdoh
    assert "in a call or meeting" not in prompts[-1]


def test_a_wake_word_while_watching_may_be_a_mistake_too(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.watch = SimpleNamespace(active=True, suggest=False, goal="the form")
    router.brain = object()
    asked = []
    router._ask = lambda prompt, *a, **k: asked.append(prompt) or ""
    router._ask_claude("we go on friday", "we go on friday", woken=True)
    assert "Said right after your wake word" in asked[0]


def test_watching_in_a_call_listens_as_ever_unless_set_to_stop():
    for setting, listens in (("listen", True), ("warn", True), ("stop", False)):
        daemon = daemon_on_a_call(watching_in_calls=setting)
        daemon._watch_on = lambda: True
        assert daemon._talks_freely() is listens, setting
    daemon._others_recording = lambda: []  # the call is over
    daemon._call_seen = (float("-inf"), True)
    assert daemon._talks_freely()


def test_the_ai_is_told_about_a_call_while_watching_when_set(tmp_path):
    from abdoh.commands.registry import CommandRegistry
    from abdoh.router import Router

    path = tmp_path / "commands.yaml"
    path.write_text("[]", encoding="utf-8")
    router = Router(Config(app_dir=tmp_path), CommandRegistry(path))
    router.watch = SimpleNamespace(active=True, suggest=False, goal="the form")
    router.brain = object()
    asked = []
    router._ask = lambda prompt, *a, **k: asked.append(prompt) or ""
    router._ask_claude("next page", "next page", aside=True)  # as it is by default
    router.warn_watching = lambda: True
    router._ask_claude("next page", "next page", aside=True)
    assert [("in a call or meeting" in p) for p in asked] == [False, True]


# ----- speaking up by itself in a call (speak_during_calls) -----


@pytest.fixture
def silent(monkeypatch):
    """Abdoh with "speak up during calls" off, on a call; `silent.over()` ends the call."""
    monkeypatch.setattr("abdoh.daemon.CALL_CHECK_SECONDS", 0.0)
    monkeypatch.setattr("abdoh.daemon.CALL_OVER_SECONDS", 0.05)
    monkeypatch.setattr("abdoh.daemon.LATER_GAP_SECONDS", 0.0)
    daemon = daemon_on_a_call(speak_during_calls=False)
    daemon.NOTICE_SECONDS = daemon.ALARM_SECONDS = 0.0
    daemon.shown = []
    emit = daemon.bus.emit

    def watch(kind, value=None):
        if kind == "history":
            daemon.shown.append(value)
        emit(kind, value)

    daemon.bus.emit = watch
    daemon.over = lambda: setattr(daemon, "_others_recording", lambda: [])
    yield daemon
    daemon.stop_event.set()


def wait_for(condition):
    for _ in range(400):
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_by_default_it_speaks_up_during_a_call(silent):
    assert Config().speak_during_calls
    silent.cfg.speak_during_calls = True
    silent.say_later("New in tech news.", sound="notice")
    assert wait_for(lambda: silent.speaker.said == ["New in tech news."])


def test_news_in_a_call_is_shown_at_once_and_said_after_it(silent):
    silent.say_later("New in tech news.", sound="notice")
    assert wait_for(lambda: silent.shown == ["Abdoh: New in tech news."])
    time.sleep(0.2)
    assert silent.speaker.said == []
    silent.over()
    assert wait_for(lambda: silent.speaker.said == ["New in tech news."])
    assert silent.shown == ["Abdoh: New in tech news."]  # not a second time


def test_after_a_call_several_things_are_one_sentence_without_what_is_past(silent):
    event = {"ahead": True}
    silent.say_later("Swimming starts soon.", lambda: event["ahead"], sound="notice")
    silent.say_later("New in tech news.", sound="notice")
    silent.say_later("Done with the analysis.", sound="notice")
    assert wait_for(lambda: len(silent.shown) == 3)
    event["ahead"] = False
    silent.over()
    said = "While you were in a call, 2 things came up. They're in the chat."
    assert wait_for(lambda: silent.speaker.said == [said])


def test_what_you_asked_for_is_said_in_a_call(silent):
    silent.say_later("The PDF is in your Downloads.")
    assert wait_for(lambda: silent.speaker.said == ["The PDF is in your Downloads."])


def test_a_timer_in_a_call_rings_and_is_shown(silent):
    rung = []
    silent.earcons.play = rung.append
    silent.announce("The pasta is ready.")
    assert rung == ["alarm"] and silent.shown == ["Abdoh: The pasta is ready."]
    assert silent.speaker.said == []
    silent.over()
    silent.announce("The pasta is ready.")
    assert silent.speaker.said == ["The pasta is ready."]


def test_in_a_call_no_remarks_about_the_screen(silent):
    looks = []
    silent.cfg.watch_live = False
    silent.WATCH_MIN_SECONDS = silent.cfg.watch_seconds = 0.01
    silent.router.watch = SimpleNamespace(
        generation=1, active=True, quiet_for=lambda: 0.0, look=lambda settle: looks.append(1)
    )
    threading.Thread(target=silent._watch_loop, args=(1,), daemon=True).start()
    time.sleep(0.2)
    assert looks == []
    silent.over()
    assert wait_for(lambda: looks)


def test_the_spoken_morning_brief_waits_for_the_end_of_the_call(silent, monkeypatch):
    asked = []
    monkeypatch.setattr(silent, "handle_text", asked.append)
    monkeypatch.setattr(silent._brief, "due", lambda now: True)
    silent.cfg.morning_brief_spoken = True
    silent._brief_by_itself()
    time.sleep(0.05)
    assert asked == []
    silent.over()
    silent._brief_by_itself()
    assert wait_for(lambda: len(asked) == 1)
