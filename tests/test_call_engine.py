"""The call's turn-taking, with a scripted microphone and a fake voice: no hardware, no models."""

import threading
import time

import numpy as np
import pytest

from abdoh_core.audio.call import BLOCK, CallEngine, Reply


def block(amplitude: float) -> bytes:
    t = np.arange(BLOCK // 2)
    return (amplitude * np.sin(t * 0.3)).astype(np.int16).tobytes()


SPEECH, ECHO, QUIET = block(6000), block(1500), block(4)


class Script:
    """A microphone that plays a list of blocks. ("wait",) holds back until the voice speaks."""

    def __init__(self, items, engine=None):
        self.items = list(items)
        self.engine = engine

    def read(self, timeout=0.5):
        while self.items and self.items[0] == "wait":
            if self.engine is None or self.engine._speaking.wait(0.01):
                self.items.pop(0)
        if not self.items:
            time.sleep(0.01)
            raise TimeoutError
        time.sleep(0.001)
        return self.items.pop(0)


class Voice:
    def __init__(self, seconds=3.0):
        self.said, self.stopped = [], threading.Event()
        self.seconds = seconds

    def speak(self, text):
        self.said.append(text)
        self.stopped.wait(self.seconds)

    def stop(self):
        self.stopped.set()
        self.stopped = threading.Event()  # the next sentence is a new one


def call(items, respond, voice=None, **kw):
    voice = voice or Voice(0.2)
    events = []
    heard = []
    engine = CallEngine(
        None,
        lambda audio: heard.append(audio) or f"words{len(heard)}",
        respond,
        voice.speak,
        voice.stop,
        events.append,
        pause_seconds=0.3,
        **kw,
    )
    engine.mic = Script(items, engine)
    stop = threading.Event()
    thread = threading.Thread(target=engine.run, args=(stop,), daemon=True)
    thread.start()
    return engine, stop, thread, events, heard, voice


def finish(stop, thread):
    stop.set()
    thread.join(5)
    assert not thread.is_alive()


def test_a_turn_is_heard_answered_and_spoken():
    asked = []

    def respond(text):
        asked.append(text)
        return Reply(["First.", "Second."])

    items = [QUIET] * 3 + [SPEECH] * 10 + [QUIET] * 6 + ["wait"] + [QUIET] * 30
    engine, stop, thread, events, heard, voice = call(items, respond)
    deadline = time.time() + 5
    while time.time() < deadline and voice.said != ["First.", "Second."]:
        time.sleep(0.02)
    finish(stop, thread)
    assert asked == ["words1"] and voice.said == ["First.", "Second."]
    states = [e["state"] for e in events]
    assert states.index("thinking") < states.index("speaking")
    assert any(e.get("you") == "words1" for e in events)
    first = next(e for e in events if e.get("codoh") == "First.")
    assert set(first["timing"]) == {"heard", "transcribe", "reply", "to_voice"}
    # the recording has the speech and the little before it, not the pause after
    assert 10 * BLOCK <= len(heard[0]) <= 16 * BLOCK


def test_a_cough_is_not_a_turn():
    items = [QUIET] * 3 + [SPEECH] * 2 + [QUIET] * 10
    engine, stop, thread, events, heard, voice = call(items, lambda t: Reply(["x"]))
    time.sleep(0.5)
    finish(stop, thread)
    assert heard == [] and voice.said == []


def test_talking_over_it_stops_it_and_starts_your_next_turn():
    asked = []

    def respond(text):
        asked.append(text)
        return Reply(["A long answer."] if len(asked) == 1 else ["Okay."])

    first = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6
    # its own voice in the microphone (learned), then you, louder, then you finish
    over = ["wait"] + [ECHO] * 14 + [SPEECH] * 8 + [QUIET] * 6 + ["wait"] + [QUIET] * 20
    voice = Voice(seconds=10)
    engine, stop, thread, events, heard, voice = call(first + over, respond, voice)
    deadline = time.time() + 8
    while time.time() < deadline and "Okay." not in voice.said:
        time.sleep(0.02)
    finish(stop, thread)
    assert voice.said[0] == "A long answer." and "Okay." in voice.said
    assert asked == ["words1", "words2"]
    assert any(e.get("interrupted") for e in events)


def test_its_own_voice_does_not_cut_it_off():
    voice = Voice(seconds=0.6)
    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6 + ["wait"] + [ECHO] * 40 + [QUIET] * 5
    engine, stop, thread, events, heard, voice = call(items, lambda t: Reply(["Hello."]), voice)
    time.sleep(1.5)
    finish(stop, thread)
    assert voice.said == ["Hello."]
    assert not any(e.get("interrupted") for e in events) and len(heard) == 1


def test_without_barge_in_it_finishes_what_it_says():
    voice = Voice(seconds=0.4)
    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6 + ["wait"] + [SPEECH] * 12 + [QUIET] * 20
    engine, stop, thread, events, heard, voice = call(
        items, lambda t: Reply(["One.", "Two."]), voice, barge_in=False
    )
    time.sleep(1.5)
    finish(stop, thread)
    assert voice.said == ["One.", "Two."]
    assert not any(e.get("interrupted") for e in events)


def test_muted_it_hears_nothing_and_hanging_up_ends_the_call():
    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6
    engine, stop, thread, events, heard, voice = call(
        items, lambda t: Reply(["Bye."], hang_up=True)
    )
    thread.join(5)  # the reply hung up: the call ended by itself
    assert not thread.is_alive() and voice.said == ["Bye."]
    assert events[-1].get("ended") is True

    engine = CallEngine(None, lambda a: "x", lambda t: Reply(), lambda s: None, lambda: None)
    engine.mic = Script([SPEECH] * 20 + [QUIET] * 10)
    engine.mute(True)
    stop = threading.Event()
    thread = threading.Thread(target=engine.run, args=(stop,), daemon=True)
    thread.start()
    time.sleep(0.4)
    finish(stop, thread)
    assert engine.state == "muted"


def test_a_slow_answer_is_spoken_sentence_by_sentence():
    gate = threading.Event()

    def sentences():
        yield "Quick start."
        gate.wait(3)  # the rest isn't ready yet
        yield "Then the rest."

    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6 + ["wait"] + [QUIET] * 40
    engine, stop, thread, events, heard, voice = call(items, lambda t: Reply(sentences()))
    deadline = time.time() + 4
    while time.time() < deadline and not voice.said:
        time.sleep(0.01)
    assert voice.said == ["Quick start."]  # spoken before the rest exists
    gate.set()
    while time.time() < deadline and len(voice.said) < 2:
        time.sleep(0.01)
    finish(stop, thread)
    assert voice.said == ["Quick start.", "Then the rest."]


def until(check, seconds=4):
    deadline = time.time() + seconds
    while time.time() < deadline and not check():
        time.sleep(0.01)
    return check()


SAID = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6


def test_ending_the_call_drops_the_rest_of_the_answer():
    voice = Voice(seconds=10)
    engine, stop, thread, events, heard, voice = call(
        SAID, lambda t: Reply(["One.", "Two.", "Three."]), voice
    )
    assert until(lambda: voice.said)
    finish(stop, thread)
    time.sleep(0.1)
    assert voice.said == ["One."]


def test_ending_the_call_never_waits_for_the_ai_and_its_late_answer_stays_silent():
    gate = threading.Event()

    def slow(text):
        gate.wait(5)
        return Reply(["Too late."])

    engine, stop, thread, events, heard, voice = call(SAID, slow)
    assert until(lambda: any(e.get("you") for e in events))
    before = time.time()
    finish(stop, thread)
    assert time.time() - before < 1 and events[-1].get("ended")
    gate.set()
    time.sleep(0.1)
    assert voice.said == [] and events[-1].get("ended")


def test_the_wait_for_its_voice_is_not_learned_as_its_voice():
    """A voice that takes 1.2 s to make, then comes out of loudspeakers: it isn't cut off."""
    voice = Voice(seconds=0.6)
    items = SAID + ["wait"] + [QUIET] * 12 + [ECHO] * 40
    engine, stop, thread, events, heard, voice = call(items, lambda t: Reply(["Hello."]), voice)
    time.sleep(1.2)
    finish(stop, thread)
    assert not any(e.get("interrupted") for e in events) and len(heard) == 1


def test_muting_shows_in_every_event_and_drops_what_was_half_said():
    items = [QUIET] * 2 + [SPEECH] * 6
    engine, stop, thread, events, heard, voice = call(items, lambda t: Reply(["x"]))
    assert until(lambda: any(e.get("hearing") for e in events))
    engine.mute(True)
    assert events[-1]["muted"] is True and engine.state == "muted"
    engine.mic.items += [QUIET] * 10
    assert until(lambda: not engine.mic.items)
    engine.mute(False)
    engine.mic.items += [QUIET] * 10
    assert until(lambda: not engine.mic.items)
    finish(stop, thread)
    assert heard == [] and events[-1]["muted"] is False


class Watch:
    """Stands in for audio/bargein.py's VoiceWatch: says you talked once it was fed `fire_at`
    blocks of YOU while the voice spoke."""

    available = True
    heard_on = "cleaned"

    def __init__(self, fire_at=3):
        self.fire_at, self.fed, self.cleaned = fire_at, 0, 0
        self.idles = self.dones = self.alarms = 0

    def feed(self, block, arrival):
        assert arrival > 0
        self.fed += block == YOU
        return block == YOU and self.fed == self.fire_at

    def clean(self, block, arrival):
        self.cleaned += 1
        return block

    def pre_roll(self):
        return PRE

    def idle(self):
        self.idles += 1

    def reply_done(self):
        self.dones += 1

    def false_alarm(self):
        self.alarms += 1


YOU = block(900)  # an ordinary voice, quieter at the mic than its own: loudness can't tell
PRE = b"\x07\x00" * 4000  # the watch's audio from just before you were heard


def test_with_the_echo_watch_an_ordinary_voice_stops_it():
    asked = []

    def respond(text):
        asked.append(text)
        return Reply(["A long answer."] if len(asked) == 1 else ["Okay."])

    first = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6
    over = ["wait"] + [ECHO] * 14 + [YOU] * 8 + [QUIET] * 6 + ["wait"] + [QUIET] * 20
    watch = Watch()
    engine, stop, thread, events, heard, voice = call(
        first + over, respond, Voice(seconds=10), watch=watch
    )
    deadline = time.time() + 8
    while time.time() < deadline and "Okay." not in voice.said:
        time.sleep(0.02)
    finish(stop, thread)
    assert voice.said[0] == "A long answer." and "Okay." in voice.said
    assert asked == ["words1", "words2"]
    assert any(e.get("interrupted") for e in events)
    assert heard[1].startswith(PRE)  # your first words, from before it noticed you
    assert watch.cleaned > 0 and watch.idles >= 1 and watch.dones >= 1 and not watch.alarms


def test_with_the_echo_watch_its_own_words_coming_back_are_a_false_alarm():
    asked, heard = [], []

    def respond(text):
        asked.append(text)
        return Reply(["Each one flips the state of the switch."])

    def transcribe(audio):
        heard.append(audio)
        return "please" if len(heard) == 1 else "flips the state of the"

    voice = Voice(seconds=10)
    watch = Watch()
    engine = CallEngine(
        None,
        transcribe,
        respond,
        voice.speak,
        voice.stop,
        lambda e: None,
        pause_seconds=0.3,
        watch=watch,
    )
    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6
    items += ["wait"] + [ECHO] * 4 + [YOU] * 4 + [QUIET] * 30
    engine.mic = Script(items, engine)
    stop = threading.Event()
    thread = threading.Thread(target=engine.run, args=(stop,), daemon=True)
    thread.start()
    deadline = time.time() + 5
    while time.time() < deadline and not watch.alarms:
        time.sleep(0.02)
    finish(stop, thread)
    assert watch.alarms == 1 and asked == ["please"]  # its own words aren't a turn


def test_an_unavailable_watch_falls_back_to_loudness():
    watch = Watch()
    watch.available = False
    voice = Voice(seconds=0.6)
    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6 + ["wait"] + [ECHO] * 40 + [QUIET] * 5
    engine, stop, thread, events, heard, voice = call(
        items, lambda t: Reply(["Hello."]), voice, watch=watch
    )
    time.sleep(1.5)
    finish(stop, thread)
    assert voice.said == ["Hello."] and watch.fed == 0 and watch.cleaned == 0


# ----- what it says by itself, and a call that's over when nobody talks -----


def test_news_waits_until_nobody_is_talking():
    items = [QUIET] * 2 + [SPEECH] * 10 + [QUIET] * 6 + ["wait"] + [QUIET] * 30
    voice = Voice(0.05)
    engine = CallEngine(
        None, lambda audio: "words", lambda t: Reply(["The answer."]), voice.speak, voice.stop,
        pause_seconds=0.3,
    )  # fmt: skip
    events = []
    engine.on_event = lambda e: (
        events.append(e), e.get("hearing") and engine.tell("Codoh is done.")
    )  # fmt: skip
    engine.mic = Script(items, engine)
    stop = threading.Event()
    thread = threading.Thread(target=engine.run, args=(stop,), daemon=True)
    thread.start()
    assert until(lambda: len(voice.said) == 2 and engine.state == "listening")
    finish(stop, thread)
    assert voice.said == ["The answer.", "Codoh is done."]  # you were heard and answered first
    states = [e["state"] for e in events]
    assert "thinking" not in states[states.index("speaking") :]  # news isn't thought about


def test_news_that_is_no_longer_true_is_left_out():
    engine, stop, thread, events, heard, voice = call([], lambda t: Reply([]))
    engine.tell("Allow it?", still=lambda: False)
    engine.tell("Codoh is done.", still=lambda: True)
    assert until(lambda: voice.said)
    finish(stop, thread)
    assert voice.said == ["Codoh is done."] and engine.left() == []


def test_it_is_over_by_itself_when_nobody_answers():
    engine = CallEngine(
        None, lambda audio: "words", lambda t: Reply([]), lambda t: None, lambda: None,
        idle_seconds=0.3,
    )  # fmt: skip
    engine.mic = Script([QUIET] * 10_000, engine)
    engine.tell("Codoh wants to run a command. Allow it?")
    began = time.monotonic()
    engine.run(threading.Event())
    assert 0.3 <= time.monotonic() - began < 2.0


@pytest.mark.parametrize("says, lasts", [(["Allowed."], True), ([], False)])
def test_an_answer_gives_you_more_time_and_talk_it_ignores_does_not(says, lasts):
    now = [0.0]

    def later(event):  # it's four seconds later when what you said was dealt with
        if event.get("you"):
            now[0] = 4.0

    engine = CallEngine(
        None, lambda audio: "words", lambda t: Reply(says), lambda t: None, lambda: None, later,
        pause_seconds=0.3, idle_seconds=5.0, clock=lambda: now[0],
    )  # fmt: skip
    engine.mic = Script([SPEECH] * 10 + [QUIET] * 6, engine)
    stop = threading.Event()
    thread = threading.Thread(target=engine.run, args=(stop,), daemon=True)
    thread.start()
    assert until(lambda: now[0] == 4.0 and engine._now is None)
    now[0] = 6.0
    thread.join(0.4)
    assert thread.is_alive() is lasts
    finish(stop, thread)
