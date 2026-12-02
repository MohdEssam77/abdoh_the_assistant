"""Being told to stop, in any words: Abdoh goes quiet at once and says nothing. "Stop
listening" also pauses it: then only "Abdoh, start listening" counts, and a wake word set off
by talk in the room makes no sound (story 107, from a friend's test with people in the room)."""

from types import SimpleNamespace

import pytest
from fakes import FakeMic, FakeTranscriber, FakeWakeWord, silent_block, tone_block
from test_daemon import RecordingEarcons, StubRouter, real_router, run_until
from test_interrupt import FakeWatch, Router, long_reply, make_daemon, said_at_least

from abdoh.config import Config
from abdoh.daemon import STOPPED_LISTENING, Daemon
from abdoh.events import Bus
from abdoh.local_skills import interruption_kind, start_request, stop_request
from abdoh.speech.tts import FakeSpeaker

# ----- what counts (said over a reply: mostly the friend's own words, from the log) -----


@pytest.mark.parametrize(
    "said",
    [
        "Um you can stop listening.",
        "Hey Abdoh, you can stop listening now",
        "please stop listening",
        "Okay, stop listening for now.",
        "I'll call you when I need you",
        "Yeah, it should stop listening then.",  # anywhere in what was said over a reply
    ],
)
def test_stop_listening_in_any_words(said):
    assert interruption_kind(said) == "stop_listening"


@pytest.mark.parametrize(
    "said",
    [
        "Uh okay you can stop now.",
        "Yeah, just shut up, shut up, I told you to shut up.",
        "Shut up.",
        "Shut up bitch.",
        "Okay. Thank you. Stop.",
        "stop stop",
        "just stop please",
    ],
)
def test_shut_up_in_any_words(said):
    assert interruption_kind(said) == "stop"


@pytest.mark.parametrize("said", ["Well.", "pain", "Sorry.", "LinkedIn.", "Do you", "See it."])
def test_a_stray_word_or_two_is_a_fragment(said):
    assert interruption_kind(said) == "fragment"  # Abdoh goes on


@pytest.mark.parametrize(
    "said",
    [
        "Stop, what about tomorrow?",  # asks something: that's what to do
        "stop the music",
        "open notepad",
        "what time",
        "Okay, just make a fifty word essay about India.",
    ],
)
def test_requests_stay_requests(said):
    assert interruption_kind(said) == "request"


def test_laughing_is_nothing():
    assert interruption_kind("Heh heh heh.") == "nothing"


def test_after_the_wake_word_all_of_it_must_be_a_stop():
    assert stop_request("you can stop listening now") == "stop_listening"
    assert stop_request("how do I make my laptop stop listening to the mic") == ""
    assert stop_request("Yeah, it should stop listening then.") == ""  # only when loose
    assert stop_request("why did you tell me to shut up") == ""
    assert stop_request("okay you can stop now") == "stop"


@pytest.mark.parametrize(
    "said, kind",
    [
        ("Oh, okay, uh it's good, stop listening.", "stop_listening"),  # from the log
        ("Okay that is all, stop listening.", "stop_listening"),
        ("Great, thanks, you can stop listening now", "stop_listening"),
        ("Open notepad, then stop listening.", ""),  # a request first: Claude does both
        ("Okay, why did it stop listening?", ""),
        ("I was thinking about what you said earlier today, stop listening.", ""),
    ],
)
def test_after_the_wake_word_a_last_sentence_can_be_the_stop(said, kind):
    assert stop_request(said) == kind


@pytest.mark.parametrize(
    "said", ["start listening", "you can listen again", "wake up", "Abdoh, I need you", "im back"]
)
def test_start_listening_in_any_words(said):
    assert start_request(said)


# ----- over a reply -----


def test_stop_listening_over_a_reply_ends_the_conversation_without_a_pause():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["Um, you can stop listening."], watch)
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert daemon.speaker.stops >= 1 and not daemon.paused  # the wake word works as usual
    assert router.requests == ["Tell me a story"]  # nothing went to Claude
    assert not any("listening" in s for s in daemon.speaker.said)  # not a word about it
    assert daemon._awaiting_answer is False  # no listening for more
    assert ("history", "Abdoh: " + STOPPED_LISTENING) not in daemon.bus.pending_events()


@pytest.mark.parametrize(
    "said",
    ["pause listening", "Okay, pause listening for now.", "turn off your mic", "mute yourself"],
)
def test_pause_listening_in_any_words(said):
    assert stop_request(said) == "pause_listening"
    assert interruption_kind(said) == "request"  # over a reply: it stops and asks


@pytest.mark.parametrize("said", ["stop listening", "I'll call you when I need you"])
def test_stop_listening_is_not_a_pause(said):
    assert stop_request(said) == "stop_listening"


def test_pause_listening_is_asked_first(tmp_path):
    from abdoh.router import KEEP_LISTENING, PAUSE_QUESTION

    cfg, router = real_router(tmp_path)
    daemon = Daemon(cfg, router, FakeSpeaker(), None, None, None, Bus())
    assert daemon.handle_text("Abdoh, pause listening") == PAUSE_QUESTION
    assert not daemon.paused and "start listening" in PAUSE_QUESTION  # how to get it back
    assert daemon.handle_text("no") == KEEP_LISTENING and not daemon.paused
    daemon.handle_text("pause listening")
    assert daemon.handle_text("yes") == "" and daemon.paused  # not a word: the window says
    assert ("history", "Abdoh: " + STOPPED_LISTENING) in daemon.bus.pending_events()
    assert daemon.handle_text("Abdoh, start listening") == "I'm listening again."
    assert not daemon.paused


def test_yes_later_is_not_a_pause(tmp_path):
    cfg, router = real_router(tmp_path)
    daemon = Daemon(cfg, router, FakeSpeaker(), None, None, None, Bus())
    daemon.handle_text("pause listening")
    daemon.handle_text("good morning")  # something else: the question is forgotten
    daemon.handle_text("yes")
    assert not daemon.paused


def test_shut_up_in_many_words_over_a_reply_ends_it():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["Yeah, just shut up, shut up, I told you to shut up."], watch)
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert router.requests == ["Tell me a story"] and not daemon.paused
    assert daemon._awaiting_answer is False


def test_a_stray_word_over_a_reply_lets_abdoh_go_on():
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, ["Well."], watch)
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert daemon.speaker.resumes == 1 and router.requests == ["Tell me a story"]


class StoppingTranscriber(FakeTranscriber):
    """Hears someone in the room over the reply; meanwhile you stop Abdoh (or pause it)."""

    def __init__(self, texts, meanwhile):
        super().__init__(texts)
        self.meanwhile = meanwhile

    def transcribe(self, audio):
        self.meanwhile()
        return super().transcribe(audio)


@pytest.mark.parametrize("how", ["stop_speaking", "pause"])
def test_what_was_heard_when_you_stopped_abdoh_is_dropped(how):
    router = Router()
    watch = FakeWatch()
    daemon = make_daemon(router, [], watch)
    heard = "That's why the laptop is working now."
    daemon.transcriber = StoppingTranscriber([heard], lambda: daemon.handle_request(how))
    router.replies = [long_reply(daemon)]
    watch.fire = said_at_least(daemon, 3)
    daemon._handle_spoken("Tell me a story")
    assert router.requests == ["Tell me a story"]  # not answered


def test_nothing_queued_is_answered_once_paused():
    router = Router()
    daemon = make_daemon(router, [])

    def pause_and_queue():
        daemon.set_paused(True)
        daemon._next_request = "Uh policy lesson."
        return iter(["Okay."])

    router.replies = [pause_and_queue]
    daemon._handle_spoken("first")
    assert router.requests == ["first"]


# ----- no "go on" listening after Claude couldn't answer -----


class FailingRouter(StubRouter):
    def __init__(self, failed):
        super().__init__([iter(["You've reached your Claude usage limit for now."])])
        self.last_turn = SimpleNamespace(actions=[], ignored=False, failed=failed)


@pytest.mark.parametrize("failed", [True, False])
def test_no_listening_for_more_after_claude_failed(failed):
    daemon = Daemon(Config(), FailingRouter(failed), FakeSpeaker(), None, None, None)
    daemon.handle_text("how much is left", voice=True)
    assert daemon._awaiting_answer is (not failed)


# ----- paused: the wake word makes no sound -----


def paused_daemon(heard, tmp_path):
    cfg, router = real_router(tmp_path)
    earcons = RecordingEarcons()
    daemon = Daemon(
        cfg,
        router,
        FakeSpeaker(),
        lambda: FakeMic([tone_block()] * 5 + [silent_block()] * 12),
        FakeWakeWord(fire_on=2),
        FakeTranscriber(heard),
        Bus(),
        earcons=earcons,
        mic_retry_seconds=0.01,
    )
    daemon.set_paused(True)
    return daemon, earcons


def test_a_wake_word_while_paused_makes_no_sound(tmp_path):
    daemon, earcons = paused_daemon(["And then you will have to get it."], tmp_path)
    run_until(daemon, lambda: len(daemon.transcriber.calls) >= 1)
    assert daemon.paused and daemon.speaker.said == []
    assert not [e for e in earcons.events if e[0] == "play"]  # no chime, no "unclear"


def test_start_listening_in_other_words_while_paused(tmp_path):
    daemon, _ = paused_daemon(["Abdoh, you can listen again"], tmp_path)
    run_until(daemon, lambda: not daemon.paused)
    assert not daemon.paused and daemon.speaker.said == ["I'm listening again."]


def test_im_back_resumes_only_while_paused(tmp_path):
    # From the log: not paused, "I'm back." said "I'm listening again." instead of running
    # the user's own "I'm back" command.
    daemon, _ = paused_daemon(["Abdoh, I'm back."], tmp_path)
    run_until(daemon, lambda: not daemon.paused)
    assert daemon.speaker.said == ["I'm listening again."]

    (tmp_path / "commands.yaml").write_text(
        '- name: back home\n  triggers: ["I\'m back."]\n  actions:\n    - say: "welcome back"\n'
    )
    daemon.router.registry.refresh(force=True)
    daemon.speaker.said.clear()
    daemon.handle_request("text", "I'm back.")
    assert not daemon.paused and daemon.speaker.said == ["welcome back"]


def test_the_wake_word_chimes_again_once_listening(tmp_path):
    daemon, earcons = paused_daemon(["What time is it"], tmp_path)
    daemon.set_paused(False)
    run_until(daemon, lambda: len(daemon.transcriber.calls) >= 1)
    assert ("play", "listening") in earcons.events
