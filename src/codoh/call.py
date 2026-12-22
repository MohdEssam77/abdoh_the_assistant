"""A hands-free voice call with Codoh: the microphone, the voice and the engine that joins them.

The turn-taking is `abdoh_core.audio.call.CallEngine`; what Codoh answers is
`codoh.engine.calls.CallBrain`. This glue opens the microphone (telling Abdoh, if it is running,
that it's in use), speaks sentence by sentence and passes the engine's events to the page.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from abdoh_core.audio.call import CallEngine
from abdoh_core.audio.mic import Microphone
from abdoh_core.audio.vad import load_vad
from codoh.engine.calls import CallBrain
from codoh.voice_service import MIC_LEASE_RENEW

log = logging.getLogger(__name__)


class CodohCall:
    def __init__(self, voice, manager, ask: Callable[..., str], cfg, emit: Callable[[dict], None]):
        self.voice = voice  # CodohVoiceService
        self.manager = manager
        self.ask = ask
        self.cfg = cfg
        self.emit = emit
        self._lock = threading.Lock()
        self._engine: CallEngine | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._vad = None
        self._vad_tried = False
        self.on = False
        self._chat = ""  # the chat the call was started from

    def _about(self) -> str:
        """The chat the call is about now: the one the page shows, else the one it began on."""
        return str(getattr(self.manager, "viewing", "") or "") or self._chat

    # ----- the page's controls -----

    def start(self, chat_id: str = "") -> dict:
        """`chat_id`: the chat the call is about (the page's open one); it follows the page
        to another chat during the call (story 318B)."""
        with self._lock:
            if self.on:
                return {"ok": True, "already": True}
            self._chat = str(chat_id or "")
            try:
                transcriber = self.voice._ensure_transcriber()
            except Exception as e:
                log.exception("Couldn't load the speech model for a call")
                return {"ok": False, "error": f"Couldn't load the speech model: {e}"}
            if transcriber is None:
                return {"ok": False, "needs_download": True, "error": _NEEDS_MODEL}
            leased = bool(getattr(self.cfg, "abdoh_bridge", True))
            if leased:
                self.voice._notify_abdoh_mic(True)
            try:
                self.voice._read_devices_again()
                factory = getattr(self.voice, "_mic_factory", None)
                mic = factory(self.cfg) if factory else self._open_mic()
                mic.start()
            except Exception as e:
                if leased:
                    self.voice._notify_abdoh_mic(False)
                log.warning("Couldn't open the microphone for a call: %s", e)
                return {"ok": False, "error": f"Couldn't open the microphone: {e}"}
            speaker = self.voice._get_speaker()
            brain = CallBrain(self.manager, self.ask, chat=self._about)
            self._stop = threading.Event()
            self._engine = CallEngine(
                mic,
                lambda audio: transcriber.transcribe(audio) or "",
                brain.respond,
                speaker.say,
                speaker.stop,
                self._event,
                vad=self._load_vad(),
                barge_in=bool(getattr(self.cfg, "call_barge_in", True)),
            )
            self.on = True
            self._thread = threading.Thread(
                target=self._run, args=(mic, leased), name="codoh-call", daemon=True
            )
            self._thread.start()
        return {"ok": True}

    def stop(self) -> dict:
        self._stop.set()
        with self._lock:  # still starting: wait for it, then end that one
            self._stop.set()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(5)
        return {"ok": True}

    def mute(self, muted: bool) -> dict:
        engine = self._engine
        if engine is None:
            return {"ok": False, "error": "There is no call."}
        engine.mute(bool(muted))
        return {"ok": True, "muted": bool(muted)}

    def state(self) -> dict:
        engine = self._engine
        return {
            "on": self.on,
            "state": engine.state if engine and self.on else "off",
            "muted": bool(engine and self.on and engine.muted),
        }

    # ----- the call itself -----

    def _open_mic(self):
        return Microphone(device=str(getattr(self.cfg, "mic_device", "") or ""))

    def _load_vad(self):
        if not self._vad_tried:
            self._vad_tried = True
            self._vad = load_vad()
        return self._vad

    def _event(self, event: dict) -> None:
        try:
            self.emit({"kind": "call", **event})
        except Exception:
            log.debug("A call event couldn't be passed on", exc_info=True)

    def _run(self, mic, leased: bool) -> None:
        done = threading.Event()
        if leased:  # Abdoh takes the microphone back if nobody says it is still in use
            threading.Thread(
                target=self._renew, args=(done,), name="codoh-call-lease", daemon=True
            ).start()
        try:
            self._engine.run(self._stop)
        except Exception:
            log.exception("The call stopped unexpectedly")
            self._event({"error": "The call stopped unexpectedly.", "ended": True})
        finally:
            self.on = False
            done.set()
            try:
                mic.stop()
            except Exception:
                log.debug("Couldn't close the call's microphone", exc_info=True)
            try:
                self.voice._get_speaker().stop()
            except Exception:
                log.debug("Couldn't stop the call's voice", exc_info=True)
            if leased:
                self.voice._notify_abdoh_mic(False)

    def _renew(self, done: threading.Event) -> None:
        while not done.wait(MIC_LEASE_RENEW):
            self.voice._notify_abdoh_mic(True)


_NEEDS_MODEL = "Calls need a speech model. Download one in Settings, then try again."
