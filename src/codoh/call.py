"""A hands-free voice call with Codoh: the microphone, the voice and the engine that joins them.

The turn-taking is `abdoh_core.audio.call.CallEngine`; what Codoh answers is
`codoh.engine.calls.CallBrain`. This glue opens the microphone (telling Abdoh, if it is running,
that it's in use), speaks sentence by sentence and passes the engine's events to the page.

Talking over Codoh works as it does with Abdoh (abdoh_core/audio/bargein.py): what the speakers
play is captured during the call and taken back out of the microphone, so an ordinary "okay, got
it" over its voice stops it, even on a laptop's own speakers.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from abdoh_core.audio.call import CallEngine
from abdoh_core.audio.mic import Microphone
from abdoh_core.audio.vad import load_vad
from codoh.engine.calls import CallBrain
from codoh.voice_service import MIC_LEASE_RENEW

log = logging.getLogger(__name__)


class CodohCall:
    def __init__(
        self,
        voice,
        manager,
        ask: Callable[..., str],
        cfg,
        emit: Callable[[dict], None],
        show: Callable[[str], None] = lambda chat: None,
    ):
        self.voice = voice  # CodohVoiceService
        self.show = show  # another chat was opened on the call: the page shows it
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
        self._watch = None  # hears you over Codoh's voice; kept between calls (it learns the room)
        self._watch_tried = False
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
                transcriber = self.voice._ensure_transcriber(warm=True)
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
            brain = CallBrain(self.manager, self.ask, chat=self._about, show=self.show)
            barge_in = bool(getattr(self.cfg, "call_barge_in", True))
            watch = self._hear_over(speaker) if barge_in else None
            self._stop = threading.Event()
            self._engine = CallEngine(
                mic,
                lambda audio: transcriber.transcribe(audio) or "",
                brain.respond,
                speaker.say,
                speaker.stop,
                self._event,
                vad=self._load_vad(),
                barge_in=barge_in,
                watch=watch,
            )
            self.on = True
            brain.begin()
            self._thread = threading.Thread(
                target=self._run, args=(mic, leased, brain), name="codoh-call", daemon=True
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

    def _make_watch(self):
        from abdoh_core.audio.bargein import make_watch

        return make_watch()

    def _hear_over(self, speaker):
        """The watch for this call, its speakers' tap started, and told when Codoh's voice
        plays; None when it can't work (then loudness alone tells you from Codoh)."""
        if not self._watch_tried:
            self._watch_tried = True
            try:
                self._watch = self._make_watch()
            except Exception:
                log.exception("Couldn't set up hearing you over Codoh's voice")
        watch = self._watch
        if watch is None or watch.canceller is None or watch.vad is None:
            return None
        try:
            watch.tap.start()
        except Exception:
            log.exception("Couldn't hear what the speakers play")
            return None
        if hasattr(speaker, "on_playing"):
            speaker.on_playing = lambda on: watch.speaking(on, time.perf_counter())
        return watch

    def _quiet_watch(self) -> None:
        """The call ended: stop capturing the speakers, and forget the voice hook."""
        watch = self._watch
        if watch is None:
            return
        try:
            watch.tap.stop()
            watch.speaking(False, time.perf_counter())
            watch.idle()
        except Exception:
            log.debug("Couldn't stop the speakers' tap", exc_info=True)
        try:
            speaker = self.voice._get_speaker()
            if getattr(speaker, "on_playing", None) is not None:
                speaker.on_playing = None
        except Exception:
            log.debug("Couldn't unhook the voice", exc_info=True)

    def _event(self, event: dict) -> None:
        try:
            self.emit({"kind": "call", **event})
        except Exception:
            log.debug("A call event couldn't be passed on", exc_info=True)

    def _run(self, mic, leased: bool, brain: CallBrain) -> None:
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
            brain.close()
            self._engine.transcribe = None  # the speech model may go from memory later
            done.set()
            try:
                mic.stop()
            except Exception:
                log.debug("Couldn't close the call's microphone", exc_info=True)
            try:
                self.voice._get_speaker().stop()
            except Exception:
                log.debug("Couldn't stop the call's voice", exc_info=True)
            self._quiet_watch()
            if leased:
                self.voice._notify_abdoh_mic(False)

    def _renew(self, done: threading.Event) -> None:
        while not done.wait(MIC_LEASE_RENEW):
            self.voice._notify_abdoh_mic(True)


_NEEDS_MODEL = "Calls need a speech model. Download one in Settings, then try again."
