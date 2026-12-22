"""While Codoh dictates, Abdoh's own microphone keeps hearing: none of it is kept for later.

A dictation to Codoh was once heard by Abdoh afterwards, all of it at once, and sent to Codoh
as a request: the audio had piled up in Abdoh's unread microphone queue during the lease.
"""

import threading

from abdoh.daemon import Daemon
from abdoh_core.audio.mic import Microphone


class FakeEngine:
    def __init__(self):
        self.resets = 0

    def reset(self):
        self.resets += 1


def _daemon():
    daemon = Daemon.__new__(Daemon)
    daemon.stop_event = threading.Event()
    daemon._reopen_mic = threading.Event()
    daemon._mic_leased = True
    daemon.engine = FakeEngine()
    return daemon


def _hear(mic: Microphone, blocks: int) -> None:
    for _ in range(blocks):
        mic._queue.put((b"\x01\x00" * 1600, 0.0))  # what the stream's callback does


def test_audio_heard_during_the_lease_is_dropped_when_it_ends():
    daemon, mic = _daemon(), Microphone()
    _hear(mic, 50)  # five seconds of dictation, already queued
    talking = threading.Event()

    def codoh_dictates():
        _hear(mic, 30)
        talking.set()
        daemon._mic_leased = False  # Codoh gives the microphone back

    threading.Timer(0.25, codoh_dictates).start()
    daemon._wait_out_lease(mic)

    assert talking.is_set()
    assert mic._queue.empty()  # nothing left to be heard as a request
    assert mic.recent() == b""
    assert daemon.engine.resets == 1


def test_waiting_stops_when_abdoh_stops():
    daemon, mic = _daemon(), Microphone()
    _hear(mic, 10)
    daemon.stop_event.set()
    daemon._wait_out_lease(mic)
    assert mic._queue.empty()
