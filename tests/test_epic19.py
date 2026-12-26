"""Epic 19 (ABDOH_EPIC_19.md): live dictation text (story 264)."""

import threading
import time
from types import SimpleNamespace

import numpy as np

from abdoh.audio.live_text import LiveText
from abdoh.audio.mic import BYTES_PER_SECOND

BLOCK = BYTES_PER_SECOND // 10


def talk(seconds: float, level: int = 2000) -> bytes:
    n = round(seconds * 10) * BLOCK // 2
    return (np.full(n, level, dtype=np.int16)).tobytes()


def quiet(seconds: float) -> bytes:
    return talk(seconds, 5)


class Heard:
    """A transcriber that says how long each piece was, and counts its calls."""

    def __init__(self):
        self.calls = []

    def __call__(self, audio):
        self.calls.append(len(audio))
        return f"<{round(len(audio) / BYTES_PER_SECOND, 1)}s>"


def test_pieces_end_at_pauses_and_the_piece_being_said_shows_as_it_grows():
    heard = Heard()
    live = LiveText(heard)
    audio = quiet(0.5) + talk(1.5)
    assert live.update(audio) == "<2.0s>"  # still talking: the piece so far
    audio += quiet(1.0) + talk(1.0)
    text = live.update(audio)
    assert text.startswith("<2.") and len(live.pieces) == 1  # the pause ended the first piece
    before = len(heard.calls)
    assert live.update(audio) == text and len(heard.calls) == before  # nothing new: no call
    final = live.finish(audio + quiet(0.3))
    assert len(live.pieces) == 2 and final.count("<") == 2


def test_a_long_piece_without_a_pause_is_cut_anyway():
    live = LiveText(Heard())
    live.update(talk(20))
    assert len(live.pieces) == 1 and live.partial  # cut at 15 s at most, the rest goes on


def test_a_long_dictation_is_measured_once_not_again_at_every_look(monkeypatch):
    from abdoh_core.audio import live_text

    measured = []
    monkeypatch.setattr(live_text, "rms", lambda b, rms=live_text.rms: measured.append(1) or rms(b))
    live = LiveText(Heard())
    audio = (quiet(1.0) + talk(3.0)) * 6  # 24 s, looked at four times a second
    for end in range(BYTES_PER_SECOND // 4, len(audio) + 1, BYTES_PER_SECOND // 4):
        live.update(audio[:end])
    final = live.finish(audio)
    assert len(live.pieces) == 6 and final.count("<") == 6
    assert len(measured) == len(audio) // BLOCK  # each tenth of a second once


def test_with_the_cloud_recognizer_only_finished_pieces_are_transcribed():
    heard = Heard()
    live = LiveText(heard, partials=False)
    assert live.update(talk(2)) == "" and heard.calls == []
    assert live.finish(talk(2)) == "<2.0s>"


def test_a_line_break_ends_a_piece_without_a_pause():
    breaks = []
    live = LiveText(Heard(), breaks=breaks)
    audio = talk(2)
    assert live.update(audio) == "<2.0s>"
    breaks.append(len(audio))  # Shift+Enter
    assert live.update(audio) == "<2.0s>\n"  # the new line shows at once
    audio += talk(1)
    assert live.update(audio) == "<2.0s>\n<1.0s>"
    breaks += [len(audio), len(audio)]  # twice: an empty line
    audio += talk(1.5)
    assert live.finish(audio) == "<2.0s>\n<1.0s>\n\n<1.5s>"
    late = LiveText(Heard(), False, [len(talk(2))])  # all of it at the end
    assert late.finish(talk(3)) == "<2.0s>\n<1.0s>"
    assert LiveText(Heard(), breaks=[0]).finish(talk(1)) == "\n<1.0s>"  # before the first word


def test_a_quiet_microphone_still_gets_its_words():
    live = LiveText(Heard())
    assert live.finish(talk(2, level=40)) == "<2.0s>"


def test_the_daemon_shows_the_dictation_while_you_talk(tmp_path, monkeypatch):
    from abdoh.config import Config
    from abdoh.daemon import Daemon

    monkeypatch.setattr("abdoh.daemon.DICTATION_TICK", 0.02)

    class Mic:
        def clear(self):
            pass

        def read(self):
            time.sleep(0.005)
            return talk(0.1)

    heard = Heard()
    d = Daemon(Config(app_dir=tmp_path), router=SimpleNamespace(add_builtin=lambda *a, **k: None),
               speaker=SimpleNamespace(), mic_factory=Mic, engine=None,
               transcriber=SimpleNamespace(transcribe=heard))  # fmt: skip
    assert d.start_dictation()["ok"]
    recorder = threading.Thread(target=d._record_capture, args=(Mic(),), daemon=True)
    recorder.start()
    for _ in range(200):
        if d.dictation_text()["text"]:
            break
        time.sleep(0.01)
    assert d.dictation_text()["text"].startswith("<")  # shown before you stop
    done = d.stop_dictation()
    recorder.join(timeout=2)
    assert done["ok"] and done["text"].startswith("<")
    assert d.dictation_text() == {"ok": False, "text": ""}
