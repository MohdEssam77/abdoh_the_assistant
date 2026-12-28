"""Offline unit tests for CodohVoiceService (own-voice notices, mic lease, downloads)."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import numpy as np
import pytest

from abdoh_core.audio.mic import BYTES_PER_SECOND, MicrophoneError
from abdoh_core.audio.stt import PARAKEET_FILES
from codoh.config import CodohConfig
from codoh.voice_service import CodohVoiceService


class FakeIpcClient:
    """In-memory LocalBridgeClient stand-in recording POST calls."""

    def __init__(self, responses: dict[str, dict | None] | None = None) -> None:
        self.responses = dict(responses or {})
        self.calls: list[tuple[str, dict]] = []

    def post(self, path: str, payload: dict | None = None, timeout: float = 5.0):
        self.calls.append((path, dict(payload or {})))
        val = self.responses.get(path)
        if callable(val):
            return val(payload)
        return val

    def get(self, path: str, params: dict | None = None, timeout: float = 5.0, **_kw):
        return self.post(path, params, timeout)


class FakeSpeaker:
    def __init__(self, delay: float = 0.0) -> None:
        self.spoken: list[str] = []
        self.stopped = 0
        self.delay = delay
        self.configured: list[dict] = []

    def say(self, text: str) -> None:
        if self.delay:
            time.sleep(self.delay)
        self.spoken.append(text)

    def stop(self) -> None:
        self.stopped += 1

    def configure(self, **kwargs) -> None:
        self.configured.append(kwargs)


class FakeMic:
    def __init__(self, blocks: list[bytes] | None = None, fail_start: bool = False) -> None:
        self._blocks = list(blocks or [])
        self._fail_start = fail_start
        self.started = False
        self.stopped = False

    def start(self) -> None:
        if self._fail_start:
            raise RuntimeError("No microphone found")
        self.started = True

    def read(self, timeout: float = 0.5) -> bytes:
        block = self._blocks.pop(0) if self._blocks else b""
        if block:
            return block
        time.sleep(0.02)
        raise MicrophoneError("Microphone stopped delivering audio")  # as the real one says it

    def stop(self) -> None:
        self.stopped = True


class FakeTranscriber:
    def __init__(self, text: str = "hello codoh", fail: bool = False) -> None:
        self.text = text
        self.fail = fail
        self.calls: list[bytes] = []

    def transcribe(self, audio: bytes) -> str:
        self.calls.append(audio)
        if self.fail:
            raise RuntimeError("decode failed")
        return self.text


def _speech_block(seconds: float = 0.25, amplitude: int = 4000) -> bytes:
    n = int(16000 * seconds)
    t = np.arange(n, dtype=np.float32)
    wave = (amplitude * np.sin(2 * np.pi * 440 * t / 16000)).astype(np.int16)
    return wave.tobytes()


def _isolate_models(tmp_path: Path, monkeypatch, models_dir: Path | None = None) -> Path:
    """Isolate model lookup from the repo's real models/ and host AppData directories."""
    import codoh.config as codoh_cfg
    import codoh.voice_service as vs

    target = models_dir if models_dir is not None else (tmp_path / "models_cache")
    empty_bundle = tmp_path / "empty_bundle"
    empty_bundle.mkdir(exist_ok=True)
    monkeypatch.setenv("ABDOH_MODELS_DIR", str(target))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(codoh_cfg, "BUNDLE_DIR", empty_bundle)
    monkeypatch.setattr(vs, "BUNDLE_DIR", empty_bundle)
    return target


# ----- Spoken notices: Codoh's own voice, waiting while Abdoh talks (story 301) -----


def test_speak_notice_uses_codohs_own_voice_and_never_hands_off(tmp_path: Path):
    """Codoh says its own notices, even when Abdoh runs: one voice per event (story 301)."""
    cfg = CodohConfig(app_dir=tmp_path, voice_notify=True, abdoh_bridge=True)
    ipc = FakeIpcClient({"/ipc/ping": {"ok": True, "talking": False}})
    speaker = FakeSpeaker()

    svc = CodohVoiceService(cfg, ipc_client=ipc, speaker_factory=lambda _c: speaker)
    try:
        assert svc.speak_notice("Codoh finished the tests.") is True
        assert svc.wait_idle(2.0)
        assert speaker.spoken == ["Codoh finished the tests."]
        assert all(path != "/ipc/speak" for path, _ in ipc.calls)
    finally:
        svc.close()


def test_speak_notice_waits_while_abdoh_talks(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, voice_notify=True, abdoh_bridge=True)
    answers = iter([True, True, False])
    ipc = FakeIpcClient({"/ipc/ping": lambda _p: {"ok": True, "talking": next(answers, False)}})
    speaker = FakeSpeaker()

    svc = CodohVoiceService(cfg, ipc_client=ipc, speaker_factory=lambda _c: speaker)
    try:
        assert svc.speak_notice("Codoh needs you.") is True
        assert svc.wait_idle(5.0)
        assert speaker.spoken == ["Codoh needs you."]
        assert [path for path, _ in ipc.calls].count("/ipc/ping") == 3  # asked until quiet
    finally:
        svc.close()


def test_speak_notice_speaks_anyway_when_abdoh_never_stops(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, voice_notify=True, abdoh_bridge=True)
    ipc = FakeIpcClient({"/ipc/ping": {"ok": True, "talking": True}})
    speaker = FakeSpeaker()

    svc = CodohVoiceService(cfg, ipc_client=ipc, speaker_factory=lambda _c: speaker)
    svc.abdoh_wait = 1.0
    try:
        assert svc.speak_notice("Codoh is done.") is True
        assert svc.wait_idle(5.0)
        assert speaker.spoken == ["Codoh is done."]
    finally:
        svc.close()


def test_speak_notice_speaks_at_once_without_abdoh(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, voice_notify=True, abdoh_bridge=True)
    ipc = FakeIpcClient({"/ipc/ping": None})  # Abdoh isn't running
    speaker = FakeSpeaker()

    svc = CodohVoiceService(cfg, ipc_client=ipc, speaker_factory=lambda _c: speaker)
    try:
        assert svc.speak_notice("Build succeeded.") is True
        assert svc.wait_idle(2.0)
        assert speaker.spoken == ["Build succeeded."]
    finally:
        svc.close()


def test_speak_notice_respects_mute_tts_off_and_still_predicate(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, voice_notify=False, abdoh_bridge=False)
    speaker = FakeSpeaker()
    svc = CodohVoiceService(cfg, ipc_client=FakeIpcClient(), speaker_factory=lambda _c: speaker)
    try:
        assert svc.speak_notice("Muted notice.") is False
        cfg.voice_notify = True
        cfg.tts_engine = "off"
        assert svc.speak_notice("TTS off.") is False

        cfg.tts_engine = "piper"
        assert svc.speak_notice("Already stale.", still=lambda: False) is False

        # Test worker-time staleness: first item blocks the worker while second becomes stale.
        gate = threading.Event()
        alive = [True]

        class BlockingSpeaker(FakeSpeaker):
            def say(self, text: str) -> None:
                if text == "first":
                    gate.wait(2.0)
                super().say(text)

        blk = BlockingSpeaker()
        svc._speaker = blk
        assert svc.speak_notice("first") is True
        assert svc.speak_notice("second", still=lambda: alive[0]) is True
        alive[0] = False
        gate.set()
        assert svc.wait_idle(2.0)
        assert blk.spoken == ["first"]
    finally:
        svc.close()


# ----- Live dictation & Abdoh mic lease -----


def test_dictate_returns_needs_download_when_no_stt_model_on_disk(tmp_path: Path, monkeypatch):
    _isolate_models(tmp_path, monkeypatch, tmp_path / "empty_models")
    cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=True)
    ipc = FakeIpcClient({"/ipc/mic": {"ok": True}})
    svc = CodohVoiceService(cfg, ipc_client=ipc)
    try:
        res = svc.dictate_start()
        assert res["ok"] is False
        assert res["needs_download"] is True
        assert "download" in res["error"].lower()
        # Never even leased the mic since no model was present
        assert ipc.calls == []
    finally:
        svc.close()


def test_dictate_acquires_and_releases_abdoh_mic_lease_on_stop_and_cancel(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, abdoh_bridge=True)
    ipc = FakeIpcClient({"/ipc/mic": {"ok": True}})
    transcriber = FakeTranscriber("run pytest now")

    def make_mic(_cfg):
        return FakeMic([_speech_block(0.4), _speech_block(0.4)])

    svc = CodohVoiceService(
        cfg,
        ipc_client=ipc,
        mic_factory=make_mic,
        transcriber_factory=lambda _c: transcriber,
    )
    try:
        started = svc.dictate_start()
        assert started == {"ok": True}
        assert ipc.calls == [("/ipc/mic", {"busy": True, "owner": "codoh"})]

        # Wait briefly so fake blocks are captured
        time.sleep(0.08)
        live = svc.dictate_text()
        assert live["ok"] is True

        stopped = svc.dictate_stop(cancel=False)
        assert stopped == {"ok": True, "text": "run pytest now"}
        assert ipc.calls[-1] == ("/ipc/mic", {"busy": False, "owner": "codoh"})

        # Shift+Enter: a new line where it was pressed
        assert svc.dictate_break()["ok"] is False  # nothing records
        assert svc.dictate_start() == {"ok": True}
        time.sleep(0.08)
        assert svc.dictate_break() == {"ok": True}
        assert svc._dictation["breaks"] == [len(b"".join(svc._dictation["chunks"]))]
        assert svc.dictate_stop()["text"].startswith("run pytest now")

        # Now test cancel path
        ipc.calls.clear()
        assert svc.dictate_start() == {"ok": True}
        cancelled = svc.dictate_stop(cancel=True)
        assert cancelled == {"ok": True, "text": ""}
        assert ipc.calls == [
            ("/ipc/mic", {"busy": True, "owner": "codoh"}),
            ("/ipc/mic", {"busy": False, "owner": "codoh"}),
        ]
    finally:
        svc.close()


def _dictation(tmp_path, mic, **parts):
    parts.setdefault("transcriber_factory", lambda _c: FakeTranscriber("fix the login page"))
    cfg = CodohConfig(app_dir=tmp_path)
    return CodohVoiceService(cfg, ipc_client=FakeIpcClient({}), mic_factory=lambda _c: mic, **parts)


def _wait_for(what, seconds=5.0):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.01)
    return what()


def test_the_first_words_are_heard_while_the_speech_model_loads(tmp_path: Path):
    loaded = threading.Event()

    def slow_model(_cfg):
        assert loaded.wait(10)
        return FakeTranscriber("fix the login page")

    mic = FakeMic([_speech_block() for _ in range(6)])
    svc = _dictation(tmp_path, mic, transcriber_factory=slow_model)
    try:
        assert svc.dictate_start() == {"ok": True}  # it doesn't wait for the model
        assert mic.started and _wait_for(lambda: not mic._blocks)  # what's said is recorded
        assert svc.dictate_text() == {"ok": True, "text": "", "error": ""}
        threading.Timer(0.1, loaded.set).start()
        assert svc.dictate_stop() == {"ok": True, "text": "fix the login page"}
    finally:
        loaded.set()
        svc.close()


def test_a_model_that_doesnt_load_says_so_at_the_end(tmp_path: Path):
    def broken(_cfg):
        raise RuntimeError("the file is damaged")

    svc = _dictation(tmp_path, FakeMic([_speech_block()] * 4), transcriber_factory=broken)
    try:
        assert svc.dictate_start()["ok"]
        time.sleep(0.05)
        found = svc.dictate_stop()
        assert not found["ok"] and "the file is damaged" in found["error"]
    finally:
        svc.close()


def test_a_microphone_that_needs_a_moment_is_waited_for(tmp_path: Path):
    """A Bluetooth headset gives nothing for a second or two: that isn't the end."""
    mic = FakeMic([b"", b"", b"", *[_speech_block() for _ in range(6)]])
    svc = _dictation(tmp_path, mic)
    try:
        assert svc.dictate_start()["ok"]
        assert _wait_for(lambda: not mic._blocks)
        assert svc.dictate_stop() == {"ok": True, "text": "fix the login page"}
    finally:
        svc.close()


@pytest.mark.parametrize("heard", [6, 0])
def test_a_microphone_that_stops_says_so_and_keeps_what_it_heard(tmp_path, monkeypatch, heard):
    import codoh.voice_service as vs

    monkeypatch.setattr(vs, "MIC_GONE", 0.05)
    monkeypatch.setattr(vs, "MIC_STARTS", 0.05)
    mic = FakeMic([_speech_block() for _ in range(heard)])
    svc = _dictation(tmp_path, mic)
    try:
        assert svc.dictate_start()["ok"]
        said = vs.MIC_STOPPED if heard else vs.MIC_SILENT
        assert _wait_for(lambda: svc.dictate_text()["error"] == said)
        assert mic.stopped
        words = "fix the login page" if heard else ""
        assert svc.dictate_stop() == {"ok": True, "text": words}
    finally:
        svc.close()


def test_dictate_releases_mic_lease_on_mic_open_error_and_transcribe_error(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path, abdoh_bridge=True)
    ipc = FakeIpcClient({"/ipc/mic": {"ok": True}})

    # Case 1: microphone fails to open
    svc_fail_mic = CodohVoiceService(
        cfg,
        ipc_client=ipc,
        mic_factory=lambda _c: FakeMic(fail_start=True),
        transcriber_factory=lambda _c: FakeTranscriber(),
    )
    try:
        res = svc_fail_mic.dictate_start()
        assert res["ok"] is False
        assert ipc.calls == [
            ("/ipc/mic", {"busy": True, "owner": "codoh"}),
            ("/ipc/mic", {"busy": False, "owner": "codoh"}),
        ]
    finally:
        svc_fail_mic.close()

    # Case 2: transcription throws an error on stop
    ipc.calls.clear()
    svc_fail_stt = CodohVoiceService(
        cfg,
        ipc_client=ipc,
        mic_factory=lambda _c: FakeMic([_speech_block(0.5)]),
        transcriber_factory=lambda _c: FakeTranscriber(fail=True),
    )
    try:
        assert svc_fail_stt.dictate_start() == {"ok": True}
        time.sleep(0.08)
        res = svc_fail_stt.dictate_stop(cancel=False)
        assert res["ok"] is False
        assert ipc.calls == [
            ("/ipc/mic", {"busy": True, "owner": "codoh"}),
            ("/ipc/mic", {"busy": False, "owner": "codoh"}),
        ]
    finally:
        svc_fail_stt.close()


def test_transcribe_audio_uses_loaded_transcriber(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path)
    svc = CodohVoiceService(
        cfg,
        ipc_client=FakeIpcClient(),
        transcriber_factory=lambda _c: FakeTranscriber("fix the failing test"),
    )
    try:
        short = svc.transcribe_audio(b"\x00" * (BYTES_PER_SECOND // 8))
        assert short == {"ok": True, "text": ""}
        res = svc.transcribe_audio(_speech_block(0.5))
        assert res == {"ok": True, "text": "fix the failing test"}
    finally:
        svc.close()


# ----- On-demand Piper & STT model manager -----


def test_voice_models_status_detects_shared_cache_models(tmp_path: Path, monkeypatch):
    shared_dir = _isolate_models(tmp_path, monkeypatch, tmp_path / "shared_models")

    # Populate a fake Piper English voice and a fake Parakeet v3 model in the shared cache
    piper_dir = shared_dir / "piper"
    piper_dir.mkdir(parents=True)
    (piper_dir / "en_US-lessac-medium.onnx").write_bytes(b"onnx")
    (piper_dir / "en_US-lessac-medium.onnx.json").write_text("{}", encoding="utf-8")

    pk_dir = shared_dir / "parakeet-tdt-0.6b-v3"
    pk_dir.mkdir(parents=True)
    for fname in PARAKEET_FILES:
        (pk_dir / fname).write_bytes(b"data")

    cfg = CodohConfig(app_dir=tmp_path / "codoh")
    svc = CodohVoiceService(cfg, ipc_client=FakeIpcClient())
    try:
        status = svc.voice_models_status()
        assert status["piper_ready"] is True
        assert status["piper_source"] == "shared"
        assert status["piper_shared"] is True
        assert status["stt_ready"] is True
        assert status["stt_source"] == "shared"
        assert status["stt_shared"] is True
        assert status["stt_active_id"] == "parakeet-v3"
        assert status["download"]["state"] == "idle"
    finally:
        svc.close()


def test_download_voice_models_tracks_progress_and_writes_to_writable_dir(
    tmp_path: Path, monkeypatch
):
    shared_dir = _isolate_models(tmp_path, monkeypatch, tmp_path / "writable_models")

    cfg = CodohConfig(app_dir=tmp_path / "codoh")
    events: list[dict] = []
    piper_targets: list[tuple[str, Path]] = []
    stt_targets: list[tuple[str, Path]] = []

    def fake_piper_dl(voice_name: str, target_dir: Path, progress=None):
        piper_targets.append((voice_name, target_dir))
        if progress:
            progress(50, 100)
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / f"{voice_name}.onnx").write_bytes(b"onnx")
        (target_dir / f"{voice_name}.onnx.json").write_text("{}", encoding="utf-8")
        if progress:
            progress(100, 100)
        return target_dir / f"{voice_name}.onnx"

    def fake_stt_dl(spec, target_dir: Path, on_progress=None, stop=None):
        stt_targets.append((spec.folder, target_dir))
        if on_progress:
            on_progress(40, 100)
        target_dir.mkdir(parents=True, exist_ok=True)
        for fname, _, _ in spec.files:
            (target_dir / fname).write_bytes(b"model")
        if on_progress:
            on_progress(100, 100)

    svc = CodohVoiceService(
        cfg,
        ipc_client=FakeIpcClient(),
        piper_downloader=fake_piper_dl,
        stt_downloader=fake_stt_dl,
        on_download=events.append,
    )
    try:
        # 1. Download Piper English voice
        r1 = svc.download_voice_model("piper", "en_US-lessac-medium")
        assert r1["ok"] is True
        assert svc.wait_download(3.0)
        assert piper_targets == [("en_US-lessac-medium", shared_dir / "piper")]
        assert svc.voice_models_status()["piper_ready"] is True
        assert svc.voice_models_status()["download"]["state"] == "ready"
        assert any(e.get("percent") == 50 for e in events)

        # 2. Download STT model (whisper-base)
        events.clear()
        r2 = svc.download_voice_model("stt", "whisper-base")
        assert r2["ok"] is True
        assert svc.wait_download(3.0)
        assert len(stt_targets) == 1
        assert stt_targets[0][1] == shared_dir / "faster-whisper-base.en"
        assert svc.voice_models_status()["download"]["state"] == "ready"
        assert any(e.get("percent") == 40 for e in events)
    finally:
        svc.close()


def test_auto_downloads_piper_when_speaking_locally_and_voice_missing(tmp_path: Path, monkeypatch):
    _isolate_models(tmp_path, monkeypatch, tmp_path / "models_cache")

    cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=False, tts_engine="piper")
    speaker = FakeSpeaker()
    downloaded: list[str] = []

    def fake_piper_dl(voice_name: str, target_dir: Path, progress=None):
        downloaded.append(voice_name)
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / f"{voice_name}.onnx").write_bytes(b"onnx")
        (target_dir / f"{voice_name}.onnx.json").write_text("{}", encoding="utf-8")
        return target_dir / f"{voice_name}.onnx"

    svc = CodohVoiceService(
        cfg,
        ipc_client=FakeIpcClient(),
        speaker_factory=lambda _c: speaker,
        piper_downloader=fake_piper_dl,
    )
    try:
        assert svc.speak_notice("Codoh needs your approval.") is True
        assert svc.wait_idle(2.0)
        assert svc.wait_download(3.0)
        assert speaker.spoken == ["Codoh needs your approval."]
        assert downloaded == ["en_US-lessac-medium"]
    finally:
        svc.close()


def test_parakeet_v3_is_the_download_and_goes_into_the_shared_folder(tmp_path: Path, monkeypatch):
    shared_dir = _isolate_models(tmp_path, monkeypatch, tmp_path / "shared_models")
    got: list[tuple[str, Path]] = []

    def fetch(spec, folder, on_progress=None, stop=None):
        got.append((spec.folder, Path(folder)))
        Path(folder).mkdir(parents=True)
        for name in PARAKEET_FILES:
            (Path(folder) / name).write_bytes(b"data")

    svc = CodohVoiceService(
        CodohConfig(app_dir=tmp_path / "codoh"), ipc_client=FakeIpcClient(), stt_downloader=fetch
    )
    try:
        status = svc.voice_models_status()
        v3 = next(m for m in status["stt_models"] if m["id"] == "parakeet-v3")
        assert v3["downloadable"] is True and v3["ready"] is False
        assert status["stt_default_download_id"] == "parakeet-v3"
        assert svc.download_voice_model("stt")["ok"] is True
        svc._dl_thread.join(5)
        assert got == [("models/parakeet-tdt-0.6b-v3", shared_dir / "parakeet-tdt-0.6b-v3")]
        assert svc.voice_models_status()["stt_active_id"] == "parakeet-v3"
    finally:
        svc.close()


def test_codoh_finds_the_models_inside_an_installed_abdoh(tmp_path: Path, monkeypatch):
    _isolate_models(tmp_path, monkeypatch, tmp_path / "shared_models")
    inside = tmp_path / "Programs" / "Abdoh" / "_internal" / "models"
    folder = inside / "parakeet-tdt-0.6b-v3"
    folder.mkdir(parents=True)
    for name in PARAKEET_FILES:
        (folder / name).write_bytes(b"data")
    monkeypatch.setattr("codoh.config.installed_abdoh_models_dir", lambda: inside)
    monkeypatch.setattr("codoh.voice_service.installed_abdoh_models_dir", lambda: inside)
    svc = CodohVoiceService(CodohConfig(app_dir=tmp_path / "codoh"), ipc_client=FakeIpcClient())
    try:
        status = svc.voice_models_status()
        assert (status["stt_active_id"], status["stt_source"]) == ("parakeet-v3", "abdoh")
    finally:
        svc.close()


def test_another_speech_model_is_loaded_for_the_next_dictation(tmp_path: Path):
    made: list[str] = []

    def factory(cfg):
        made.append(cfg.speech_model)
        return FakeTranscriber()

    cfg = CodohConfig(app_dir=tmp_path)
    svc = CodohVoiceService(cfg, ipc_client=FakeIpcClient(), transcriber_factory=factory)
    try:
        svc.transcribe_audio(_speech_block())
        svc.reconfigure()  # something else was saved: the model stays loaded
        svc.transcribe_audio(_speech_block())
        cfg.speech_model = "whisper-small"
        svc.reconfigure()
        svc.transcribe_audio(_speech_block())
        assert made == ["", "whisper-small"]
    finally:
        svc.close()


def test_plugged_in_devices_are_read_again_before_the_next_recording(tmp_path: Path):
    reloads: list[str] = []
    svc = CodohVoiceService(
        CodohConfig(app_dir=tmp_path),
        ipc_client=FakeIpcClient(),
        mic_factory=lambda cfg: FakeMic(),
        transcriber_factory=lambda cfg: FakeTranscriber(),
        reload_devices=lambda: reloads.append("read") or True,
    )
    try:
        svc.dictate_start()
        svc.dictate_stop(cancel=True)
        assert reloads == []
        svc.devices_changed()
        for _ in range(2):
            svc.dictate_start()
            svc.dictate_stop(cancel=True)
        assert reloads == ["read"]  # once: nothing changed after that
    finally:
        svc.close()


# ----- a notice said where you can answer it -----


class Talk:
    """CodohCall's part: what it was given to say."""

    def __init__(self, on_a_call=False, works=True):
        self.on_a_call, self.works = on_a_call, works
        self.told, self.asked, self.hushed = [], [], 0

    def tell(self, text, still=None):
        if self.on_a_call:
            self.told.append(text)
        return self.on_a_call

    def say_and_hear(self, text, chat, seconds, still=None):
        self.asked.append((text, chat, seconds))
        return self.works

    def hush(self):
        self.hushed += 1


@pytest.fixture
def said(tmp_path):
    """`said(...)`: a notice is said; the call's part and Codoh's voice."""
    services = []

    def say(text="Codoh is done.", still=None, chat="c1", talk=None, others=(), **settings):
        cfg = CodohConfig(app_dir=tmp_path, abdoh_bridge=False, **settings)
        speaker = FakeSpeaker()
        svc = CodohVoiceService(
            cfg,
            ipc_client=FakeIpcClient(),
            speaker_factory=lambda _c: speaker,
            transcriber_factory=lambda _c: FakeTranscriber(),
            others_recording=lambda: list(others),
        )
        services.append(svc)
        svc.talk = talk or Talk()
        svc.speak_notice(text, still, chat)
        assert svc.wait_idle(3.0)
        return svc.talk, speaker.spoken

    yield say
    for svc in services:
        svc.close()


def test_a_notice_is_said_where_you_can_answer_it(said):
    from codoh.voice_service import ANSWER_SECONDS, REMARK_SECONDS

    talk, spoken = said("Codoh wants to run a command. Allow it?", still=lambda: True)
    assert spoken == []  # the call's part said it
    assert talk.asked == [("Codoh wants to run a command. Allow it?", "c1", ANSWER_SECONDS)]
    assert said("Codoh is done.")[0].asked == [("Codoh is done.", "c1", REMARK_SECONDS)]
    # it couldn't (no microphone): it's just said
    assert said(talk=Talk(works=False))[1] == ["Codoh is done."]


def test_no_answer_is_awaited_when_you_do_not_want_that_or_talk_with_others(said):
    for over in (
        {"listen_after_notice": "off"},
        {"listen_after_notice": "questions"},  # "Codoh is done." asks nothing
        {"chat": ""},  # about no chat ("your settings are new again")
        {"others": ["Teams"], "listen_during_calls": False},
    ):
        talk, spoken = said(**over)
        assert talk.asked == [] and spoken == ["Codoh is done."], over
    talk, spoken = said("Codoh is done: Should I push it?", listen_after_notice="questions")
    assert len(talk.asked) == 1 and spoken == []


def test_on_a_call_the_notice_is_said_in_it_also_with_the_alerts_off(said):
    talk, spoken = said(talk=Talk(on_a_call=True), voice_notify=False)
    assert talk.told == ["Codoh is done."] and spoken == [] and talk.asked == []


def test_an_answer_is_heard_while_you_talk_with_others(said):
    """In a Discord call too (story 385), unless that's off; and a program that keeps the
    microphone to itself is told once."""
    assert CodohConfig().listen_during_calls
    talk, spoken = said(others=["Discord"])
    assert [a[0] for a in talk.asked] == ["Codoh is done."] and spoken == []
    talk, spoken = said(others=["Discord"], listen_during_calls=False)
    assert talk.asked == [] and spoken == ["Codoh is done."]


def test_a_microphone_another_program_keeps_is_told_once(tmp_path):
    speaker, lines = FakeSpeaker(), []
    svc = CodohVoiceService(
        CodohConfig(app_dir=tmp_path, abdoh_bridge=False),
        ipc_client=FakeIpcClient(),
        speaker_factory=lambda _c: speaker,
        transcriber_factory=lambda _c: FakeTranscriber(),
        others_recording=lambda: ["Discord"],
    )
    svc.talk, svc.tell_page = Talk(works=False), lines.append
    try:
        for n in (1, 2):
            svc.speak_notice(f"Codoh is done: {n}.", chat="c1")
            assert svc.wait_idle(3.0)
        assert len(speaker.spoken) == 2  # it's said all the same
        assert lines == ["Codoh can't hear you while Discord keeps the microphone."]
    finally:
        svc.close()


def test_a_notice_waits_while_you_dictate(tmp_path):
    speaker = FakeSpeaker()
    svc = CodohVoiceService(
        CodohConfig(app_dir=tmp_path, abdoh_bridge=False),
        ipc_client=FakeIpcClient(),
        speaker_factory=lambda _c: speaker,
        mic_factory=lambda _c: FakeMic([_speech_block()] * 4),
        transcriber_factory=lambda _c: FakeTranscriber(),
    )
    svc.talk = Talk()
    try:
        assert svc.dictate_start()["ok"] and svc.talk.hushed == 1
        svc.speak_notice("Codoh is done.")
        assert not svc.wait_idle(0.6) and speaker.spoken == []
        svc.dictate_stop()
        assert svc.wait_idle(3.0) and speaker.spoken == ["Codoh is done."]
    finally:
        svc.close()


# ----- a call with others (speak_during_calls) -----


@pytest.fixture
def in_call(tmp_path, monkeypatch):
    """Codoh with "speak up during calls" off while Discord records; `others.clear()`: over."""
    monkeypatch.setattr("codoh.voice_service.CALL_LOOK_SECONDS", 0.02)
    monkeypatch.setattr("codoh.voice_service.CALL_OVER_SECONDS", 0.05)
    speaker, others = FakeSpeaker(), ["Discord"]
    svc = CodohVoiceService(
        CodohConfig(app_dir=tmp_path, abdoh_bridge=False, speak_during_calls=False),
        ipc_client=FakeIpcClient(),
        speaker_factory=lambda _c: speaker,
        others_recording=lambda: list(others),
    )
    yield svc, speaker, others
    svc.close()


def _spoken(speaker, wait=3.0):
    end = time.monotonic() + wait
    while not speaker.spoken and time.monotonic() < end:
        time.sleep(0.01)
    return speaker.spoken


def test_by_default_a_notice_is_said_during_a_call(said):
    assert CodohConfig().speak_during_calls
    assert said(others=["Discord"], talk=Talk(works=False))[1] == ["Codoh is done."]


def test_a_notice_in_a_call_is_said_after_it(in_call):
    svc, speaker, others = in_call
    svc.speak_notice("Codoh is done.", chat="c1")
    assert _spoken(speaker, 0.3) == []
    svc.test_voice("Hello.")  # you pressed the button
    assert _spoken(speaker) == ["Hello."]
    others.clear()
    speaker.spoken.clear()
    assert _spoken(speaker) == ["Codoh is done."]


def test_after_a_call_several_chats_are_one_sentence(in_call):
    svc, speaker, others = in_call
    waiting = {"b": True, "c": True}
    svc.speak_notice("Codoh is done: one.", chat="a")
    svc.speak_notice("Codoh is done: two.", chat="a")
    svc.speak_notice("Allow it?", lambda: waiting["b"], "b")
    svc.speak_notice("Allow that?", lambda: waiting["c"], "c")
    assert _spoken(speaker, 0.2) == []
    waiting["c"] = False  # you answered on the page meanwhile
    others.clear()
    assert _spoken(speaker) == ["While you were in a call, 2 chats had news. 1 needs you."]


def test_stopping_the_voice_drops_what_was_kept_for_after_the_call(in_call):
    svc, speaker, others = in_call
    svc.speak_notice("Codoh is done.", chat="a")
    assert svc.wait_idle(2.0)
    svc.stop_speaking()
    others.clear()
    assert _spoken(speaker, 0.3) == []


def test_a_call_a_meeting_or_a_recording_of_another_program():
    from abdoh_core import winaudio

    names = {1: "Discord", 2: "Abdoh", 3: "Codoh", 4: "NVIDIA Broadcast", 5: "", 6: "chrome"}
    assert winaudio.others_recording(lambda: {1, 2, 3, 4, 5, 6}, names.get) == ["Discord", "chrome"]
    assert winaudio.others_recording(lambda: {2, 3}, names.get) == []


# ----- the music during a notice -----


class Music:
    """A stand-in for the Ducker: what it was asked, in order with what was said."""

    def __init__(self, happened):
        self.happened = happened

    def __call__(self, **options):
        assert options["leave"] == {"abdoh"} and options["look_first"]
        return self

    def duck(self, percent, *, media_action, call_action):
        self.happened.append(f"{media_action} music")

    def release(self):
        self.happened.append("music back")


def _with_music(tmp_path, monkeypatch, ipc=None, **settings):
    happened = []
    monkeypatch.setattr("codoh.voice_service.Ducker", Music(happened))
    speaker = FakeSpeaker()
    speaker.say = happened.append
    svc = CodohVoiceService(CodohConfig(app_dir=tmp_path, **settings),
                            ipc_client=ipc or FakeIpcClient(),
                            speaker_factory=lambda _c: speaker)  # fmt: skip
    return svc, happened, speaker


def test_without_abdoh_codoh_pauses_the_music_itself(tmp_path, monkeypatch):
    for settings in ({}, {"abdoh_bridge": False}):  # closed, or not linked
        svc, happened, _ = _with_music(tmp_path, monkeypatch, **settings)
        assert svc.speak_notice("Codoh is done.")
        assert svc.wait_idle(5.0)
        assert happened == ["pause music", "Codoh is done.", "music back"]
        svc.close()
        assert happened.count("music back") == 1


@pytest.mark.parametrize(
    ("action", "wanted"),
    [("duck", ["duck music", "Hi.", "music back"]), ("nothing", ["Hi."])],
)
def test_the_music_goes_by_your_setting(tmp_path, monkeypatch, action, wanted):
    svc, happened, _ = _with_music(tmp_path, monkeypatch, media_while_talking=action)
    svc.speak_notice("Hi.")
    assert svc.wait_idle(5.0)
    svc.close()
    assert happened == wanted


def test_with_abdoh_only_abdoh_touches_the_music(tmp_path, monkeypatch):
    ipc = FakeIpcClient({"/ipc/hold": {"ok": True}})
    svc, happened, _ = _with_music(tmp_path, monkeypatch, ipc)
    svc.speak_notice("Hi.")
    assert svc.wait_idle(5.0)
    svc.close()
    assert happened == ["Hi."]
    assert [p["busy"] for path, p in ipc.calls if path == "/ipc/hold"] == [True, False]


def test_abdoh_starting_during_a_notice_doesnt_get_the_music_twice(tmp_path, monkeypatch):
    ipc = FakeIpcClient()
    svc, happened, speaker = _with_music(tmp_path, monkeypatch, ipc)

    def say(text):
        happened.append(text)
        ipc.responses["/ipc/hold"] = {"ok": True}  # Abdoh is there from now on

    speaker.say = say
    svc.speak_notice("Hi.")
    assert svc.wait_idle(5.0)
    svc.close()
    assert happened == ["pause music", "Hi.", "music back"]
    assert not any(path == "/ipc/hold" and not p["busy"] for path, p in ipc.calls)


def test_several_notices_pause_the_music_once(tmp_path, monkeypatch):
    svc, happened, speaker = _with_music(tmp_path, monkeypatch)
    first = threading.Event()

    def say(text):
        first.wait(5.0)
        happened.append(text)

    speaker.say = say
    svc.speak_notice("One.")
    svc.speak_notice("Two.", still=lambda: True)
    svc.speak_notice("Old news.", still=iter([True, False]).__next__)
    first.set()
    assert svc.wait_idle(5.0)
    svc.close()
    assert happened == ["pause music", "One.", "Two.", "music back"]


def test_a_voice_that_fails_gives_the_music_back(tmp_path, monkeypatch):
    svc, happened, speaker = _with_music(tmp_path, monkeypatch)
    speaker.say = lambda text: 1 / 0
    svc.speak_notice("Hi.")
    assert svc.wait_idle(5.0)
    svc.close()
    assert happened == ["pause music", "music back"]
