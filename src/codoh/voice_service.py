"""Standalone Codoh voice service: spoken notices, live dictation, and Abdoh coordination.

When Abdoh is running and the localhost bridge is enabled, Codoh hands spoken notices to
Abdoh's speaker queue via ``POST /ipc/speak`` so Piper is never loaded twice in RAM and the
two apps never talk over each other. During live dictation, Codoh notifies Abdoh via
``POST /ipc/mic`` (``busy: true`` / ``busy: false``) so Abdoh pauses wake-word listening
while Codoh uses the microphone.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

from abdoh_core.audio import models as speech_models
from abdoh_core.audio.live_text import LiveText
from abdoh_core.audio.mic import BYTES_PER_SECOND, Microphone
from abdoh_core.audio.stt import (
    ENGLISH_FALLBACK,
    is_complete,
    load_transcriber,
    local_config,
    model_folder,
    model_name,
    parakeet_available,
    resolve_model_path,
)
from abdoh_core.ipc import LocalBridgeClient
from abdoh_core.speech.piper_voice import make_voice

log = logging.getLogger(__name__)

HANDOFF_TIMEOUT = 1.5
DICTATION_TICK = 0.25
_SENTINEL = object()
_NO_STT_MODEL_ERROR = (
    "No speech-to-text model is downloaded yet. Download one in Settings → Voice & Dictation."
)


class CodohVoiceService:
    """Manages Codoh's spoken notices (and, in subsequent steps, dictation and voice models)."""

    def __init__(
        self,
        cfg,
        *,
        ipc_client: LocalBridgeClient | None = None,
        speaker_factory: Callable | None = None,
        mic_factory: Callable | None = None,
        transcriber_factory: Callable | None = None,
    ) -> None:
        self.cfg = cfg
        self._ipc = ipc_client if ipc_client is not None else LocalBridgeClient("abdoh")
        self._speaker_factory = speaker_factory
        self._mic_factory = mic_factory
        self._transcriber_factory = transcriber_factory

        self._speaker = None
        self._speaker_lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None
        self._worker_lock = threading.Lock()
        self._closed = threading.Event()

        self._transcriber = None
        self._transcriber_lock = threading.Lock()
        self._dictation: dict | None = None
        self._dictation_lock = threading.Lock()

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._closed.is_set():
                return
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._speech_loop,
                    name="codoh-voice",
                    daemon=True,
                )
                self._worker.start()

    def _get_speaker(self):
        with self._speaker_lock:
            if self._speaker is None:
                factory = self._speaker_factory or make_voice
                self._speaker = factory(self.cfg)
            return self._speaker

    def _try_abdoh_handoff(self, text: str) -> bool:
        if not getattr(self.cfg, "abdoh_bridge", True):
            return False
        try:
            resp = self._ipc.post(
                "/ipc/speak",
                {"text": text, "source": "codoh"},
                timeout=HANDOFF_TIMEOUT,
            )
        except Exception:
            log.debug("Abdoh speaker handoff failed", exc_info=True)
            return False
        return isinstance(resp, dict) and bool(resp.get("ok"))

    def speak_notice(
        self,
        text: str,
        still: Callable[[], bool] | None = None,
    ) -> bool:
        """Speak a short Codoh notification if voice alerts are enabled.

        Returns True if the notice was handed off to Abdoh or queued for local speech,
        False if muted, empty, closed, or already stale according to ``still``.
        """
        sentence = str(text or "").strip()
        if not sentence or self._closed.is_set():
            return False
        if not getattr(self.cfg, "voice_notify", True):
            return False
        if getattr(self.cfg, "tts_engine", "piper") == "off":
            return False
        if still is not None:
            try:
                if not still():
                    return False
            except Exception:
                log.debug("Notice staleness check failed", exc_info=True)
                return False

        if self._try_abdoh_handoff(sentence):
            return True

        self._ensure_worker()
        self._queue.put((sentence, still))
        return True

    def test_voice(self, text: str = "Codoh voice is ready.") -> dict:
        """Speak a sample sentence locally (ignoring mute) so the user can test their voice."""
        sentence = str(text or "").strip() or "Codoh voice is ready."
        if getattr(self.cfg, "tts_engine", "piper") == "off":
            return {"ok": False, "error": "Spoken alerts are turned off."}
        if self._closed.is_set():
            return {"ok": False, "error": "Voice service is closed."}
        self._ensure_worker()
        self._queue.put((sentence, None))
        return {"ok": True}

    def stop_speaking(self) -> None:
        """Stop current local speech and drain any queued notices."""
        while True:
            try:
                item = self._queue.get_nowait()
                self._queue.task_done()
                if item is _SENTINEL:
                    self._queue.put(_SENTINEL)
                    break
            except queue.Empty:
                break
        with self._speaker_lock:
            speaker = self._speaker
        if speaker is not None:
            try:
                speaker.stop()
            except Exception:
                log.debug("Couldn't stop Codoh speaker", exc_info=True)

    def reconfigure(self) -> None:
        """Apply updated voice/TTS settings from ``self.cfg`` to any loaded local speaker."""
        with self._speaker_lock:
            speaker = self._speaker
            if speaker is None:
                return
            engine = getattr(self.cfg, "tts_engine", "piper")
            if engine == "off":
                self._speaker = None
                try:
                    speaker.stop()
                except Exception:
                    pass
                return
            configure = getattr(speaker, "configure", None)
            if callable(configure):
                try:
                    from abdoh_core.speech.piper_voice import your_voices

                    configure(
                        rate=getattr(self.cfg, "tts_rate", 175),
                        voice=getattr(self.cfg, "tts_voice", ""),
                        voices=your_voices(self.cfg),
                    )
                    return
                except TypeError:
                    try:
                        configure(
                            rate=getattr(self.cfg, "tts_rate", 175),
                            voice=getattr(self.cfg, "tts_voice", ""),
                        )
                        return
                    except Exception:
                        pass
                except Exception:
                    log.debug("Couldn't reconfigure Codoh speaker", exc_info=True)
            # Fall back to recreating lazily on the next spoken notice.
            self._speaker = None

    def _speech_loop(self) -> None:
        while True:
            item = self._queue.get()
            try:
                if item is _SENTINEL or self._closed.is_set():
                    return
                text, still = item
                if still is not None:
                    try:
                        if not still():
                            continue
                    except Exception:
                        log.debug("Notice staleness check failed in worker", exc_info=True)
                        continue
                try:
                    speaker = self._get_speaker()
                    speaker.say(text)
                except Exception:
                    log.exception("Codoh couldn't speak notice")
            finally:
                self._queue.task_done()

    def _notify_abdoh_mic(self, busy: bool) -> bool:
        if not getattr(self.cfg, "abdoh_bridge", True):
            return False
        try:
            resp = self._ipc.post(
                "/ipc/mic",
                {"busy": bool(busy), "owner": "codoh"},
                timeout=HANDOFF_TIMEOUT,
            )
        except Exception:
            log.debug("Abdoh mic coordination failed (busy=%s)", busy, exc_info=True)
            return False
        return isinstance(resp, dict) and bool(resp.get("ok"))

    def _has_local_stt_model(self) -> bool:
        """Return True if a configured or fallback STT model is already complete on disk."""
        local = local_config(self.cfg)
        chosen = speech_models.chosen(local)
        if chosen is not None and speech_models.is_ready(local, chosen):
            return True
        if parakeet_available(local) is not None:
            return True
        fallback = getattr(local, "speech_engine", "auto") != "whisper" and list(
            getattr(local, "languages", ["en"])
        ) == ["en"]
        size = ENGLISH_FALLBACK if fallback else getattr(local, "whisper_model", "small")
        candidates = {
            model_name(size, list(getattr(local, "languages", ["en"]))),
            model_name(
                getattr(local, "whisper_model", "small"),
                list(getattr(local, "languages", ["en"])),
            ),
        }
        for name in candidates:
            folder = resolve_model_path(local, model_folder(name))
            if is_complete(folder):
                return True
        return False

    def _ensure_transcriber(self):
        """Return the loaded transcriber, or None if no local STT model exists yet."""
        with self._transcriber_lock:
            if self._transcriber is not None:
                return self._transcriber
            if self._transcriber_factory is not None:
                self._transcriber = self._transcriber_factory(self.cfg)
                return self._transcriber
            if not self._has_local_stt_model():
                return None
            self._transcriber = load_transcriber(self.cfg)
            return self._transcriber

    def _reset_transcriber(self) -> None:
        with self._transcriber_lock:
            self._transcriber = None

    def dictate_start(self) -> dict:
        """Start standalone live dictation, leasing the microphone cleanly from Abdoh."""
        if self._closed.is_set():
            return {"ok": False, "error": "Voice service is closed."}

        with self._dictation_lock:
            if self._dictation is not None:
                return {"ok": False, "error": "The microphone is already busy."}

        try:
            transcriber = self._ensure_transcriber()
        except Exception as e:
            log.exception("Couldn't load speech-to-text model for dictation")
            return {"ok": False, "error": f"Couldn't load the speech model: {e}"}

        if transcriber is None:
            return {"ok": False, "needs_download": True, "error": _NO_STT_MODEL_ERROR}

        lease_notified = bool(getattr(self.cfg, "abdoh_bridge", True))
        if lease_notified:
            self._notify_abdoh_mic(True)

        mic = None
        try:
            mic_factory = self._mic_factory
            if mic_factory is not None:
                mic = mic_factory(self.cfg)
            else:
                mic = Microphone(device=str(getattr(self.cfg, "mic_device", "") or ""))
            mic.start()
        except Exception as e:
            if mic is not None:
                try:
                    mic.stop()
                except Exception:
                    pass
            if lease_notified:
                self._notify_abdoh_mic(False)
            log.warning("Couldn't open microphone for Codoh dictation: %s", e)
            return {"ok": False, "error": f"Couldn't open the microphone: {e}"}

        req: dict = {
            "stop": threading.Event(),
            "done": threading.Event(),
            "cancel": False,
            "chunks": [],
            "audio": b"",
            "live": "",
            "text": None,
            "mic": mic,
            "transcriber": transcriber,
            "lease_notified": lease_notified,
            "worker": None,
            "capture": None,
        }

        with self._dictation_lock:
            if self._dictation is not None or self._closed.is_set():
                try:
                    mic.stop()
                except Exception:
                    pass
                if lease_notified:
                    self._notify_abdoh_mic(False)
                return {"ok": False, "error": "The microphone is already busy."}
            self._dictation = req

        capture = threading.Thread(
            target=self._capture_loop,
            args=(req,),
            name="codoh-dictate-mic",
            daemon=True,
        )
        worker = threading.Thread(
            target=self._dictation_text_loop,
            args=(req,),
            name="codoh-dictate-text",
            daemon=True,
        )
        req["capture"] = capture
        req["worker"] = worker
        capture.start()
        worker.start()
        return {"ok": True}

    def _capture_loop(self, req: dict) -> None:
        mic = req["mic"]
        chunks = req["chunks"]
        try:
            while not req["stop"].is_set():
                try:
                    block = mic.read(timeout=0.5)
                except TimeoutError:
                    continue
                except Exception:
                    if not req["stop"].is_set():
                        log.warning("Microphone stopped delivering audio during dictation")
                    break
                if block:
                    chunks.append(block)
        finally:
            try:
                mic.stop()
            except Exception:
                log.debug("Couldn't stop microphone cleanly", exc_info=True)
            req["audio"] = b"".join(chunks)
            req["done"].set()

    def _dictation_text_loop(self, req: dict) -> None:
        transcriber = req["transcriber"]
        partials = getattr(transcriber, "arabic", None) is None
        live = req["text"] = LiveText(transcriber.transcribe, partials=partials)
        while not req["stop"].wait(DICTATION_TICK) and not req["done"].is_set():
            try:
                req["live"] = live.update(b"".join(list(req["chunks"])))
            except Exception:
                log.exception("Couldn't show live dictation while recording")
                req["text"] = None
                return

    def dictate_text(self) -> dict:
        """Return what live dictation has heard so far."""
        with self._dictation_lock:
            req = self._dictation
        if req is None:
            return {"ok": False, "text": ""}
        return {"ok": True, "text": str(req.get("live", ""))}

    def dictate_stop(self, cancel: bool = False) -> dict:
        """Stop an active dictation recording, release Abdoh's mic lease, and return final text."""
        with self._dictation_lock:
            req = self._dictation
            self._dictation = None
        if req is None:
            return {"ok": False, "error": "Not recording right now."}

        try:
            req["cancel"] = bool(cancel)
            req["stop"].set()
            finished = req["done"].wait(timeout=6.0)
            if not finished:
                try:
                    req["mic"].stop()
                except Exception:
                    pass
                return {"ok": False, "error": "Microphone didn't finish in time."}

            worker = req.get("worker")
            if cancel:
                if worker is not None:
                    worker.join(timeout=2.0)
                return {"ok": True, "text": ""}

            if worker is not None:
                worker.join(timeout=15.0)

            audio = req.get("audio") or b""
            if len(audio) < BYTES_PER_SECOND // 4:
                return {"ok": True, "text": ""}

            live = req.get("text")
            transcriber = req["transcriber"]
            try:
                if live is not None and not (worker is not None and worker.is_alive()):
                    return {"ok": True, "text": live.finish(audio)}
                text = (transcriber.transcribe(audio) or "").strip()
            except Exception:
                log.exception("Codoh dictation transcription failed")
                return {"ok": False, "error": "Couldn't transcribe that recording."}
            return {"ok": True, "text": text}
        finally:
            if req.get("lease_notified"):
                self._notify_abdoh_mic(False)

    def transcribe_audio(self, audio: bytes) -> dict:
        """Transcribe a complete 16 kHz mono int16 PCM buffer (used by mobile /api/voice)."""
        if not audio or len(audio) < BYTES_PER_SECOND // 4:
            return {"ok": True, "text": ""}
        try:
            transcriber = self._ensure_transcriber()
        except Exception as e:
            log.exception("Couldn't load speech-to-text model")
            return {"ok": False, "error": f"Couldn't load the speech model: {e}"}
        if transcriber is None:
            return {"ok": False, "needs_download": True, "error": _NO_STT_MODEL_ERROR}
        try:
            text = (transcriber.transcribe(audio) or "").strip()
        except Exception:
            log.exception("Audio transcription failed")
            return {"ok": False, "error": "Couldn't transcribe that recording."}
        return {"ok": True, "text": text}

    def wait_idle(self, timeout: float = 5.0) -> bool:
        """Wait until all queued local speech items have finished (for tests/shutdown)."""
        done = threading.Event()

        def _join() -> None:
            self._queue.join()
            done.set()

        t = threading.Thread(target=_join, daemon=True)
        t.start()
        return done.wait(timeout)

    def close(self) -> None:
        """Shut down active dictation and the local speech worker cleanly."""
        if self._closed.is_set():
            return
        self._closed.set()
        with self._dictation_lock:
            active = self._dictation is not None
        if active:
            try:
                self.dictate_stop(cancel=True)
            except Exception:
                log.debug("Couldn't cancel active dictation during close", exc_info=True)
        self.stop_speaking()
        self._queue.put(_SENTINEL)
        with self._worker_lock:
            worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=2.0)
