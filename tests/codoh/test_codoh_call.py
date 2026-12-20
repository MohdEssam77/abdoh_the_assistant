"""CodohCall opens and returns the microphone (and Abdoh's lease) around a call."""

import time
from types import SimpleNamespace

from abdoh_core.audio.call import BLOCK
from codoh.call import CodohCall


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

    def _ensure_transcriber(self):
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
