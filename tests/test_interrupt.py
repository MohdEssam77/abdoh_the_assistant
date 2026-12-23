"""Talking over Abdoh: it goes quiet, listens, and then goes on, stops, or does what you said.

The voice watch is faked: it "hears you" when the test says so.
"""

import threading
import time

from fakes import FakeMic, FakeTranscriber, FakeWakeWord

from abdoh.config import Config
from abdoh.daemon import Daemon
from abdoh.events import Bus
from abdoh.speech.tts import FakeSpeaker

SENTENCES = 60


class PacedMic(FakeMic):
    """Silence, a block every few milliseconds (an instant one would hog the CPU)."""

    def read(self):
        time.sleep(0.002)
        return super().read()


class Router:
    """Answers each request with the next reply: a string, or a function making sentences."""

    brain = None
    registry = None

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.closed = []

    def add_builtin(self, name, triggers, handler):
        pass

    def builtin_name(self, text):
        return None

    def handle(self, text, aside=False, woken=False):
        self.requests.append(text)
        reply = self.replies.pop(0) if self.replies else "Okay."
        return reply() if callable(reply) else reply


class FakeWatch:
    """Hears you once, when `fire()` turns true."""

    available = True
    canceller = object()
    sensitivity = "medium"

    class tap:  # noqa: N801 - stands in for an object
        available = True

        @staticmethod
        def stop():
            pass

    def __init__(self, fire=lambda: False):
        self.fire = fire
        self.fired = False
        self.shots = 1
        self.fed = self.idles = self.rearms = 0

    def feed(self, block, arrival):
        self.fed += 1
        if not self.fired and self.shots and self.fire():
            self.fired = True
            self.shots -= 1
            return True
        return False

    def clean(self, block, arrival):
        return block

    def pre_roll(self):
        return b""

    def rearm(self):
        self.rearms += 1
        self.fired = False

    def idle(self):
        self.idles += 1
        self.fired = False  # like the real watch: idle() rearms it


def make_daemon(router, heard, watch=None, cfg=None, engine=None):
    """`heard`: what the transcriber hears you say over the reply."""
    daemon = Daemon(
        cfg or Config(),
        router,
        FakeSpeaker(),
        lambda: PacedMic([]),
        engine or FakeWakeWord(fire_on=10**9),
        FakeTranscriber(heard),
        bus=Bus(),
        voice_watch=watch or FakeWatch(),
    )
    daemon.mic = PacedMic([])
    return daemon


def long_reply(daemon, closed=None):
    """Many short sentences, like a long explanation from Claude."""

    def sentences():
        try:
            for i in range(SENTENCES):
                if daemon._interrupted.is_set():
                    return
                time.sleep(0.003)
                yield f"Sentence {i}."
        finally:
            if closed is not None:
                closed.set()  # the reply stopped being read: Claude is interrupted

    return sentences


def talked_over(daemon, watch) -> bool:
    """The pretend AI thinks until you talk over it, however busy the computer is. True: that
    stopped it. False: everything you were going to say was heard, and it goes on."""
    until = time.monotonic() + 5
    while time.monotonic() < until and not daemon._interrupted.wait(0.005):
        if not watch.shots and not watch.fired:
            return daemon._interrupted.wait(0.05)
    return daemon._interrupted.is_set()


def said_at_least(daemon, n):
    return lambda: len(daemon.speaker.said) >= n


# ----- a spoken request's reply -----


def test_saying_something_new_stops_the_reply_and_it_is_next():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["What about Paris?"], watch)
    closed = threading.Event()
    router.replies = [long_reply(daemon, closed), "Paris is lovely."]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me about London")
    assert daemon.speaker.pauses == 1  # quiet as soon as you were heard
    assert closed.is_set()  # Claude was told to stop
    assert router.requests == ["Tell me about London", "What about Paris?"]
    assert daemon.speaker.said[-1] == "Paris is lovely."
    assert sum(s.startswith("Sentence") for s in daemon.speaker.said) < SENTENCES / 2


def test_the_reply_to_an_interruption_can_be_interrupted_too():
    router = Router()
    watch = FakeWatch()
    watch.shots = 2
    daemon = make_daemon(router, ["Explain it within software engineering", "Wait."], watch)
    router.replies = [long_reply(daemon), long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("What is OOP")
    assert router.requests == ["What is OOP", "Explain it within software engineering"]
    assert daemon.speaker.pauses == 2  # you were heard over the second reply as well
    assert len(daemon.speaker.said) < SENTENCES


def test_okay_lets_abdoh_go_on():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["Okay."], watch)
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert (daemon.speaker.pauses, daemon.speaker.resumes, daemon.speaker.stops) == (1, 1, 0)
    assert len(daemon.speaker.said) == SENTENCES  # the whole reply
    assert router.requests == ["Tell me a story"]
    assert watch.rearms == 1  # and you can still interrupt later


def test_a_cough_lets_abdoh_go_on():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, [""], watch)  # nothing that was words
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert len(daemon.speaker.said) == SENTENCES and daemon.speaker.resumes == 1


def test_wait_stops_the_reply_and_nothing_else_happens():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["Wait."], watch)
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert daemon.speaker.stops >= 1
    assert router.requests == ["Tell me a story"]
    assert len(daemon.speaker.said) < SENTENCES / 2
    assert daemon._awaiting_answer is False  # no "go on" listening after a stop


def test_talking_while_abdoh_still_thinks_is_the_same_request():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["in Paris"], watch)
    thinking = threading.Event()

    def slow():
        thinking.set()
        if talked_over(daemon, watch):
            return
        yield "It's sunny."

    router.replies = [slow, "Sunny in Paris."]
    watch.fire = thinking.is_set
    daemon._handle_spoken("What's the weather")
    assert router.requests == ["What's the weather", "What's the weather in Paris"]
    assert daemon.speaker.said == ["Sunny in Paris."]


def test_nothing_is_said_while_you_talk():
    """A sentence that arrives while you're being listened to waits; it's dropped if you then
    ask something else."""
    daemon = make_daemon(Router(), [])
    daemon._floor.clear()  # you have the floor
    done = threading.Event()
    threading.Thread(target=lambda: (daemon._speak("Hello."), done.set()), daemon=True).start()
    time.sleep(0.1)
    assert daemon.speaker.said == [] and not done.is_set()
    daemon.stop_speaking()
    assert done.wait(1)
    assert daemon.speaker.said == []


# ----- a typed request's reply (the main loop is listening meanwhile) -----


def test_a_typed_requests_reply_can_be_talked_over():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["Never mind, open notepad."], watch)
    router.replies = [long_reply(daemon), "Opening Notepad."]
    watch.fire = said_at_least(daemon, 3)
    typed = threading.Thread(target=daemon.handle_text, args=("Tell me a story",), daemon=True)
    typed.start()
    while not daemon._handle_lock.locked():
        time.sleep(0.001)
    daemon._listen_once(daemon.mic)  # hears you over the reply, then answers you
    typed.join(2)
    assert router.requests == ["Tell me a story", "Never mind, open notepad."]
    assert daemon.speaker.said[-1] == "Opening Notepad."


def test_the_watch_only_listens_while_a_reply_runs():
    watch = FakeWatch()
    daemon = make_daemon(Router(), [], watch)
    assert daemon._observe(b"\0" * 3200, daemon.mic) is False
    assert watch.fed == 0
    with daemon._handle_lock:
        daemon._observe(b"\0" * 3200, daemon.mic)
        daemon._observe(b"\0" * 3200, daemon.mic)
    daemon._observe(b"\0" * 3200, daemon.mic)
    assert watch.fed == 2
    assert watch.idles == 2  # fresh at the start of the reply, and forgotten after it


# ----- when it's off -----


def test_turned_off_or_missing_nothing_is_watched():
    router = Router()
    watch = FakeWatch(fire=lambda: True)
    off = make_daemon(router, ["What about Paris?"], watch, Config(voice_interrupts=False))
    router.replies = [long_reply(off)]
    off._handle_spoken("Tell me a story")
    assert watch.fed == 0 and len(off.speaker.said) == SENTENCES

    class Missing(FakeWatch):
        available = False

    missing = Missing(fire=lambda: True)
    daemon = make_daemon(Router(), ["What about Paris?"], missing)
    daemon.router.replies = [long_reply(daemon)]
    daemon._handle_spoken("Tell me a story")
    assert missing.fed == 0 and len(daemon.speaker.said) == SENTENCES


def test_not_while_paused():
    watch = FakeWatch(fire=lambda: True)
    daemon = make_daemon(Router(), [], watch)
    daemon.paused = True
    with daemon._handle_lock:
        assert daemon._observe(b"\0" * 3200, daemon.mic) is False
    assert watch.fed == 0


def test_the_sensitivity_follows_the_settings(tmp_path):
    watch = FakeWatch()
    daemon = make_daemon(Router(), [], watch)
    daemon.cfg.app_dir = tmp_path
    daemon.apply_settings(Config(app_dir=tmp_path, voice_interrupt_sensitivity="high"))
    assert watch.sensitivity == "high"


def test_the_page_is_told_whether_abdoh_can_hear_you_over_itself():
    from abdoh.daemon import NO_ECHO_CANCELLER, NO_SPEAKER_TAP

    daemon = make_daemon(Router(), [])
    assert daemon._hearing_problem() == ""
    daemon.voice_watch = None
    assert daemon._hearing_problem() == NO_ECHO_CANCELLER

    class NoTap(FakeWatch):
        class tap:  # noqa: N801
            available = False

    daemon.voice_watch = NoTap()
    assert daemon._hearing_problem() == NO_SPEAKER_TAP


# ----- slow or new speakers, a new microphone (GitHub issue #1) -----


class LearningWatch(FakeWatch):
    def __init__(self):
        super().__init__()
        self.forgotten = 0
        self.playing = []

    def forget_room(self):
        self.forgotten += 1

    def speaking(self, on, at):
        self.playing.append(on)


def test_the_watch_knows_when_abdohs_voice_plays():
    watch = LearningWatch()
    daemon = make_daemon(Router(), [], watch)
    daemon._voice_playing(True)
    daemon._voice_playing(False)
    assert watch.playing == [True, False]


def test_a_new_microphone_means_learning_the_room_again():
    from types import SimpleNamespace

    watch = LearningWatch()
    daemon = make_daemon(Router(), [], watch)
    daemon._new_mic(SimpleNamespace(name="Microphone Array"))
    daemon._new_mic(SimpleNamespace(name="Microphone Array"))  # opened again: the same one
    assert watch.forgotten == 0
    daemon._new_mic(SimpleNamespace(name="Headset"))
    assert watch.forgotten == 1


# ----- Story 215: never snowball into endless growing bubbles -----


def test_repeated_video_pauses_while_thinking_never_snowball():
    """Simulates a video playing with ~1s pauses while Claude thinks: at most one short
    continuation merges (replacing the bubble in place), then Claude finishes cleanly."""
    router = Router()
    watch = FakeWatch()
    watch.shots = 4
    daemon = make_daemon(
        router,
        ["part two of the video", "part three keeps talking", "part four forever"],
        watch,
    )
    thinking = threading.Event()

    def slow():
        thinking.set()
        if talked_over(daemon, watch):
            return
        yield "Done thinking."

    router.replies = [slow, slow, "Should not run"]
    watch.fire = thinking.is_set
    daemon._handle_spoken("part one")
    # At most 1 continuation merge — never 3 or 4 growing bubbles
    assert len(router.requests) == 2
    assert router.requests[0] == "part one"
    assert router.requests[1] == "part one part two of the video"
    events = daemon.bus.pending_events()
    history_lines = [(k, v) for k, v in events if k in ("history", "history_replace")]
    assert ("history", "You: part one") in history_lines
    assert ("history_replace", "You: part one part two of the video") in history_lines
    assert sum(1 for k, v in history_lines if k == "history" and v.startswith("You:")) == 1


def test_uncertain_wake_does_not_accumulate_while_thinking():
    """A faint/accidental wake from ambient video lets Claude finish/ignore without
    snowballing additional spoken sentences onto it."""
    router = Router()
    watch = FakeWatch()
    watch.shots = 3
    daemon = make_daemon(router, ["more video chatter here", "even more chatter"], watch)
    thinking = threading.Event()

    def slow():
        thinking.set()
        if talked_over(daemon, watch):
            return
        return
        yield  # pragma: no cover

    router.replies = [slow]
    watch.fire = thinking.is_set
    daemon._handle_spoken("random video sentence", woken=(0.45, None))
    assert router.requests == ["random video sentence"]


def test_long_unanswered_transcript_does_not_accumulate(monkeypatch):
    """Talk that starts well after a long request (a video, the room) never joins it."""
    monkeypatch.setattr("abdoh.daemon.CONTINUE_SECONDS", -1.0)  # it began "late"
    router = Router()
    watch = FakeWatch()
    watch.shots = 2
    long_text = " ".join(["talking"] * 30)  # > MAX_CONTINUE_CHARS
    daemon = make_daemon(router, ["even more talking here"], watch)
    thinking = threading.Event()

    def slow():
        thinking.set()
        if talked_over(daemon, watch):
            return
        yield "Okay."

    router.replies = [slow]
    watch.fire = thinking.is_set
    daemon._handle_spoken(long_text)
    assert router.requests == [long_text]


def test_the_rest_of_a_long_request_is_not_lost():
    """The log of 2026-12-17: a long request ended on "So", the rest ("So basically add it as
    a lesson.") came straight after and was dropped. It now joins the request, once."""
    router = Router()
    watch = FakeWatch()
    watch.shots = 2
    first = "Then now just read it from the downloads. " * 8 + "So"
    daemon = make_daemon(router, ["So basically add it as a lesson.", "more"], watch)
    thinking = threading.Event()

    def slow():
        thinking.set()
        if talked_over(daemon, watch):
            return
        yield "Okay."

    router.replies = [slow, slow]
    watch.fire = thinking.is_set
    daemon._handle_spoken(first)
    assert router.requests[0] == first
    assert router.requests[1] == f"{first} So basically add it as a lesson."
    assert len(router.requests) == 2


def test_ui_state_replaces_last_you_bubble_on_history_replace():
    from abdoh.ui.api import UiState

    state = UiState()
    state.feed("history", "You: What's the weather")
    state.feed("history_replace", "You: What's the weather in Paris")
    assert state.snapshot()["history"] == ["You: What's the weather in Paris"]
