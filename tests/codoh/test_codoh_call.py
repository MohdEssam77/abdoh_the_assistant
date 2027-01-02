"""CodohCall opens and returns the microphone (and Abdoh's lease) around a call."""

import threading
import time
from types import SimpleNamespace

import numpy as np

from abdoh_core.audio.call import BLOCK
from codoh.call import CodohCall
from tests.codoh._helpers import codoh_world  # noqa: F401  (the "world" fixture)


class Mic:
    def __init__(self):
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def read(self, timeout=0.5):
        time.sleep(0.01)
        return bytes(BLOCK)


class Voice:
    def __init__(self, transcriber="model"):
        self.leases, self.mic, self.transcriber = [], Mic(), transcriber
        self._mic_factory = lambda cfg: self.mic
        self.speaker = SimpleNamespace(say=lambda t: None, stop=lambda: None)
        self.music = []

    def music_for_call(self, on):
        self.music.append(on)

    def _ensure_transcriber(self, warm=False):
        return self.transcriber

    def _notify_abdoh_mic(self, busy):
        self.leases.append(busy)
        return True

    def _read_devices_again(self):
        pass

    def _get_speaker(self):
        return self.speaker


def make(voice):
    events = []
    cfg = SimpleNamespace(abdoh_bridge=True, call_barge_in=True, mic_device="")
    call = CodohCall(
        voice, SimpleNamespace(state=lambda: {}), lambda p, seconds=0: "", cfg, events.append
    )
    call._vad_tried = True  # no model needed
    call._watch_tried = True  # nor the speakers' tap
    return call, events


def test_a_call_borrows_the_microphone_and_gives_it_back():
    voice = Voice()
    call, events = make(voice)
    assert call.start() == {"ok": True}
    assert call.start().get("already") and voice.mic.started and voice.leases == [True]
    assert call.mute(True)["ok"]
    call.stop()
    assert voice.mic.stopped and voice.leases == [True, False] and not call.on
    assert events[-1]["kind"] == "call" and events[-1]["ended"] is True


def test_music_waits_during_the_call():
    voice = Voice()
    call, _ = make(voice)
    call.start()
    call.stop()
    for _ in range(200):
        if voice.music[-1:] == [False]:
            break
        time.sleep(0.01)
    assert voice.music == [True, False]


def test_without_a_speech_model_it_says_so_and_takes_nothing():
    voice = Voice(transcriber=None)
    call, _ = make(voice)
    res = call.start()
    assert res["ok"] is False and res["needs_download"] and voice.leases == []


def test_a_broken_microphone_gives_the_lease_back():
    voice = Voice()

    def broken(cfg):
        raise OSError("no device")

    voice._mic_factory = broken
    call, _ = make(voice)
    res = call.start()
    assert res["ok"] is False and "microphone" in res["error"] and voice.leases == [True, False]
    assert call.mute(True)["ok"] is False


class Tap:
    available = True

    def __init__(self):
        self.runs = []

    def start(self):
        self.runs.append("start")

    def stop(self):
        self.runs.append("stop")


class Watch:
    def __init__(self):
        self.tap, self.canceller, self.vad = Tap(), object(), object()
        self.playing, self.idled = [], 0
        self.available = True

    def speaking(self, on, at):
        self.playing.append(on)

    def idle(self):
        self.idled += 1


def test_talking_over_a_call_hears_you_as_abdoh_does():
    voice = Voice()
    voice.speaker = SimpleNamespace(say=lambda t: None, stop=lambda: None, on_playing=None)
    call, events = make(voice)
    watch = Watch()
    call._watch = watch
    assert call.start() == {"ok": True}
    assert call._engine.watch is watch and watch.tap.runs == ["start"]
    voice.speaker.on_playing(True)  # Codoh's voice started: the watch is told
    assert watch.playing == [True]
    call.stop()
    assert watch.tap.runs == ["start", "stop"] and voice.speaker.on_playing is None


def test_without_barge_in_the_speakers_are_not_captured():
    voice = Voice()
    call, events = make(voice)
    call.cfg.call_barge_in = False
    watch = Watch()
    call._watch = watch
    call.start()
    assert call._engine.watch is None and watch.tap.runs == []
    call.stop()


# ----- Codoh says something, and hears what you answer -----


class Answering(Voice):
    """You say `words` once after the notice. `with_abdoh`: to Abdoh."""

    def __init__(self, words="yes", with_abdoh=False):
        super().__init__()
        self.words, self.with_abdoh = words, with_abdoh
        self.said, self.warmed = [], 0
        talk = np.arange(BLOCK // 2)
        loud = (6000 * np.sin(talk * 0.3)).astype(np.int16).tobytes()
        blocks = [loud] * 8 if words else []

        def read(timeout=0.5):
            time.sleep(0.004)
            return blocks.pop() if blocks and self.said else bytes(BLOCK)

        self.mic.read = read
        self.speaker = SimpleNamespace(say=self.said.append, stop=lambda: None)

    def _ensure_transcriber(self, warm=False):
        self.warmed += 1
        return SimpleNamespace(transcribe=lambda audio: self.words)

    def _abdoh_talking(self, what="talking"):
        return self.with_abdoh and what == "with_you"

    def speak_notice(self, text, still=None, chat=""):
        self.said.append(f"later: {text}")


NOTICE = "Codoh wants to run a command: Run the tests. Allow it?"


def hears(world, voice, seconds=0.5, still=None, ai=""):
    """The notice about a chat that waits for an OK, said and answered."""
    cid = world.new_chat()
    world.codoh.send(cid, "go")
    world.agent = world.engines[-1]
    world.agent.on_event(
        {"type": "approval", "id": "a", "tool": "Bash", "input": {"command": "pytest"}}
    )
    world.codoh.viewing = world.new_chat()  # the page shows another one
    call, events = make(voice)
    call.manager, call.ask, call.chimes = world.codoh, lambda p, seconds=0: ai, []
    call.chime = call.chimes.append
    assert call.say_and_hear(NOTICE, cid, seconds, still) is True
    assert not call.on and voice.mic.stopped
    return call, events


def test_your_yes_after_a_notice_allows_it(world):
    voice = Answering("Yes.")
    call, events = hears(world, voice)
    assert voice.said == [NOTICE, "Allowed."]
    assert world.agent.answers == [("a", True, {"command": "pytest"}, None)]
    assert voice.leases == []  # Abdoh still hears its own name
    assert call.chimes == ["ready", "ready"]  # your turn: after the notice, and after the answer
    assert all(e["short"] for e in events) and events[-1]["ended"]


def test_nobody_answers_and_nothing_was_loaded_for_it(world):
    voice = Answering("")
    call, events = hears(world, voice, seconds=0.3)
    assert voice.said == [NOTICE] and voice.warmed == 0 and call.chimes == ["ready"]
    assert len(world.engines) == 1  # no copy of the agent either


def test_it_stops_listening_once_the_notice_was_answered_elsewhere(world):
    voice = Answering("")
    began = time.monotonic()
    hears(world, voice, seconds=30, still=lambda: not voice.said)
    assert time.monotonic() - began < 5


def test_what_you_say_to_abdoh_meanwhile_is_not_for_codoh(world):
    voice = Answering("Yes.", with_abdoh=True)
    hears(world, voice)
    assert voice.said == [NOTICE] and world.agent.answers == []


def test_talk_in_the_room_is_left_alone(world):
    voice = Answering("Did you see the match last night?")
    hears(world, voice, ai="IGNORE")
    assert voice.said == [NOTICE] and world.agent.answers == []


def test_news_is_told_on_the_call_you_are_on():
    voice = Answering("")
    call, _ = make(voice)
    assert call.tell("Codoh is done.") is False  # no call
    call.start()
    assert call.tell("Codoh is done.") is True
    assert call.say_and_hear("Codoh is done.", "c", 1) is False
    deadline = time.monotonic() + 5
    while not voice.said and time.monotonic() < deadline:
        time.sleep(0.01)
    call.mute(True)
    call.stop()
    assert voice.said == ["Codoh is done."] and call._brain.turns[-1] == ("Codoh", "Codoh is done.")


def test_a_call_or_dictation_takes_over_from_a_notice(world):
    voice = Answering("")
    call, events = make(voice)
    call.chime = lambda name: None
    done = []
    thread = threading.Thread(
        target=lambda: done.append(call.say_and_hear("Codoh is done.", "c", 30)), daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 5
    while not voice.said and time.monotonic() < deadline:
        time.sleep(0.01)
    assert call.state()["short"] and call.start() == {"ok": True}
    thread.join(5)
    assert done == [True] and call.on and call.state()["short"] is False
    call.hush()  # only ends the waiting for an answer
    assert call.on
    call.stop()


def test_a_late_still_busy_never_comes_after_the_call_gave_it_back(monkeypatch):
    """Before: it could, and Abdoh didn't hear its name for three minutes."""
    monkeypatch.setattr("codoh.call.MIC_LEASE_RENEW", 0.01)
    voice = Voice()
    sending, tell = threading.Event(), voice._notify_abdoh_mic

    def slow(busy):
        if busy and voice.leases:  # a renewal
            sending.set()
            time.sleep(0.2)
        return tell(busy)

    voice._notify_abdoh_mic = slow
    call, _ = make(voice)
    call.start()
    assert sending.wait(5)
    call.stop()
    time.sleep(0.3)
    assert voice.leases[-1] is False and voice.leases.count(False) == 1
