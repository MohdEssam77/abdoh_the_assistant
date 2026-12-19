"""Standalone Codoh voice service: spoken notices with Abdoh speaker handoff.

When Abdoh is running and the localhost bridge is enabled, Codoh hands spoken notices to
Abdoh's speaker queue via ``POST /ipc/speak`` so Piper is never loaded twice in RAM and the
two apps never talk over each other. When Codoh runs alone (or Abdoh is offline/refuses),
Codoh speaks locally on a single background speech worker using lazy Piper initialization.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable

from abdoh_core.ipc import LocalBridgeClient
from abdoh_core.speech.piper_voice import make_voice

log = logging.getLogger(__name__)

HANDOFF_TIMEOUT = 1.5
_SENTINEL = object()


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
        """Shut down the local speech worker cleanly."""
        if self._closed.is_set():
            return
        self._closed.set()
        self.stop_speaking()
        self._queue.put(_SENTINEL)
        with self._worker_lock:
            worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=2.0)
