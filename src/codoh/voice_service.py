"""Standalone Codoh voice service: spoken notices, live dictation, and Abdoh coordination.

Codoh says its own notices with its own voice, whether Abdoh runs or not (story 301): one
notification and one voice per Codoh event. When Abdoh runs, Codoh first asks it (``GET
/ipc/ping``, ``talking``) and waits while Abdoh talks or hears the user, so the two never talk
over each other. While it says one, it asks Abdoh to pause or lower the other apps the way
Abdoh does for its own words (``POST /ipc/hold``); without Abdoh, Codoh does it itself (the
setting ``media_while_talking``). During live dictation, Codoh notifies Abdoh via
``POST /ipc/mic`` (``busy: true`` / ``busy: false``) so Abdoh pauses wake-word listening
while Codoh uses the microphone, and says so again every minute: Abdoh listens again by itself
after 3 minutes without a word from Codoh (it may have crashed).

After a notice Codoh hears what you answer for a few seconds ("Codoh wants to run a command. Allow
it?" "Yes."), as a short call about that chat (`talk`: codoh/call.py). On a call the notice is said
in the call; while you dictate it waits. While another app uses the microphone (a call, a meeting)
it's kept until that's over, if you want that (the setting ``speak_during_calls``).

What hears you is the speech model Abdoh has loaded, when it's the one Codoh would load too
(abdohs_ears.py); otherwise Codoh's own, let go of once nobody used it for an hour.
"""

from __future__ import annotations

import gc
import logging
import queue
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core import download as core_download
from abdoh_core import winaudio
from abdoh_core.audio import devices as audio_devices
from abdoh_core.audio import models as speech_models
from abdoh_core.audio.ducking import Ducker
from abdoh_core.audio.live_text import LiveText
from abdoh_core.audio.mic import BYTES_PER_SECOND, Microphone, MicrophoneError
from abdoh_core.audio.stt import (
    ENGLISH_FALLBACK,
    download_model_path,
    gpu_model_dir,
    is_complete,
    load_transcriber,
    local_config,
    make_transcriber,
    model_folder,
    model_name,
    parakeet_available,
    resolve_model_path,
)
from abdoh_core.ipc import LocalBridgeClient
from abdoh_core.paths import (
    installed_abdoh_models_dir,
    legacy_abdoh_models_dir,
    shared_models_dir,
    writable_models_dir,
)
from abdoh_core.speech import kokoro_voice as kokoro
from abdoh_core.speech.piper_voice import (
    DEFAULT_VOICES,
    ENGLISH_VOICES,
    GERMAN_VOICES,
    VOICES_DIR,
    ensure_piper_voice,
    make_voice,
)
from codoh.abdohs_ears import abdohs_ears
from codoh.config import BUNDLE_DIR

log = logging.getLogger(__name__)

HANDOFF_TIMEOUT = 1.5
ABDOH_WAIT_SECONDS = 20.0  # Codoh waits at most this long for Abdoh to stop talking
ABDOH_WAIT_STEP = 0.5
DUCK_PERCENT = 30  # other apps go down to this share of their volume, as Abdoh's default
DICTATION_TICK = 0.25
DICTATION_WAIT_SECONDS = 180.0  # a notice waits at most this long for the end of your dictation
# After a notice: how long you have to begin your answer. To a question, or to other news.
ANSWER_SECONDS, REMARK_SECONDS = 9.0, 6.0
CALL_LOOK_SECONDS = 2.0  # with a notice kept for after your call: how often it's looked up
CALL_OVER_SECONDS = 5.0  # ... and it's over once no app has recorded for this long
MIC_STARTS = 8.0  # seconds until a microphone is heard: a Bluetooth headset switches over first
MIC_GONE = 2.5  # ... and between two blocks of sound: then it was unplugged, or switched off
KEEP_MODEL_SECONDS = 3600.0  # Codoh's own speech model stays loaded this long after its last use
MIC_LEASE_RENEW = 60.0  # seconds; well within Abdoh's MIC_LEASE_TTL (abdoh/ipc_server.py)
_SENTINEL = object()
# Settings that decide which speech model listens: a change loads it again.
_STT_SETTINGS = (
    "speech_model",
    "speech_engine",
    "whisper_model",
    "languages",
    "use_gpu",
    "arabic_speech",
    "munsit_api_key",
)
MIC_SILENT = "No sound comes from the microphone. Check that it's switched on, or pick another one."
MIC_STOPPED = "The microphone stopped. What it heard until then is kept."
_NO_STT_MODEL_ERROR = (
    "No speech-to-text model is downloaded yet. Download one in Settings → Voice & Dictation."
)


class CodohVoiceService:
    """Manages Codoh's spoken notices, live dictation, and on-demand voice/STT models."""

    def __init__(
        self,
        cfg,
        *,
        ipc_client: LocalBridgeClient | None = None,
        speaker_factory: Callable | None = None,
        mic_factory: Callable | None = None,
        transcriber_factory: Callable | None = None,
        piper_downloader: Callable | None = None,
        stt_downloader: Callable | None = None,
        on_download: Callable[[dict], None] | None = None,
        reload_devices: Callable[[], bool] = audio_devices.reload_portaudio,
        others_recording: Callable[[], list[str]] = winaudio.others_recording,
    ) -> None:
        self.cfg = cfg
        self._ipc = ipc_client if ipc_client is not None else LocalBridgeClient("abdoh")
        self.abdoh_wait = ABDOH_WAIT_SECONDS  # tests make it short
        self._speaker_factory = speaker_factory
        self._mic_factory = mic_factory
        self._transcriber_factory = transcriber_factory
        self._piper_downloader = piper_downloader
        self._stt_downloader = stt_downloader
        self._on_download = on_download
        self._reload_devices = reload_devices
        self._devices_stale = False  # something was plugged in or out since they were read
        self._others_recording = others_recording
        self.tell_page: Callable[[str], None] | None = None  # a line on Codoh's page
        self._told_deaf = False
        self.talk = None  # CodohCall: says a notice on a call, or hears what you answer to it

        self._ducker: Ducker | None = None  # pauses or lowers the music when Abdoh isn't there
        self._holder = ""  # who holds it now: "abdoh", "codoh" or nobody
        self._holder_lock = threading.Lock()
        self._in_call = False  # a voice call is on: music waits until it's over

        self._speaker = None
        self._speaker_lock = threading.Lock()
        # What's to be said: (text, still true?, chat, by itself). Then what came in a call of
        # yours, for after it.
        self._queue: queue.Queue = queue.Queue()
        self._kept: list[tuple] = []
        self._call_seen = 0.0
        self._worker: threading.Thread | None = None
        self._worker_lock = threading.Lock()
        self._closed = threading.Event()

        self._made = None  # Codoh's own speech model for these settings, loaded or not
        self._transcriber = None  # ... once it's loaded
        self._transcriber_lock = threading.Lock()
        self.keep_model = KEEP_MODEL_SECONDS
        self._model_used = 0.0
        self._let_go_timer: threading.Timer | None = None
        self._stt_settings = self._stt_now()
        self._dictation: dict | None = None
        self._dictation_lock = threading.Lock()

        self._dl_lock = threading.Lock()
        self._dl_thread: threading.Thread | None = None
        self._dl_stop = threading.Event()
        self._dl_state: dict = {"state": "idle", "kind": "", "model": "", "percent": 0, "error": ""}
        self._auto_piper_tried: set[str] = set()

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

    def _abdoh_talking(self, what: str = "talking") -> bool:
        """Abdoh runs and is talking or hearing the user right now. `what`: "with_you": the user
        talks with it (Codoh's own notice doesn't count)."""
        if not getattr(self.cfg, "abdoh_bridge", True):
            return False
        try:
            resp = self._ipc.get("/ipc/ping", timeout=HANDOFF_TIMEOUT)
        except Exception:
            log.debug("Couldn't ask Abdoh whether it's talking", exc_info=True)
            return False
        return isinstance(resp, dict) and bool(resp.get(what))

    def _wait_for_abdoh(self) -> None:
        """Wait while Abdoh talks (at most `abdoh_wait` seconds), then speak anyway."""
        waited = 0.0
        while waited < self.abdoh_wait and self._abdoh_talking():
            if self._closed.wait(ABDOH_WAIT_STEP):
                return
            waited += ABDOH_WAIT_STEP

    def _hold_others(self, busy: bool) -> bool:
        """Ask Abdoh to pause or lower the music for the notice (busy) and give it back after
        it. True when Abdoh took it (an Abdoh without /ipc/hold, or none: nothing happens)."""
        if not getattr(self.cfg, "abdoh_bridge", True):
            return False
        try:
            resp = self._ipc.post(
                "/ipc/hold", {"busy": busy, "owner": "codoh"}, timeout=HANDOFF_TIMEOUT
            )
        except Exception:
            log.debug("Couldn't ask Abdoh to hold the music", exc_info=True)
            return False
        return isinstance(resp, dict) and bool(resp.get("ok"))

    def _hold_music(self) -> None:
        """The music pauses or goes quieter for a notice: Abdoh does it its own way or, when it
        isn't there, Codoh. Whoever did it gives it back (Play/Pause twice would undo it)."""
        with self._holder_lock:
            if self._holder == "codoh":
                return
            if self._hold_others(True):  # (also again for the next notice: Abdoh's hold runs out)
                self._holder = "abdoh"
                return
            self._holder = ""  # Abdoh closed meanwhile: it gave the music back as it did
            action = getattr(self.cfg, "media_while_talking", "pause")
            if action == "nothing":
                return
            if self._ducker is None:
                self._ducker = Ducker(leave=frozenset({"abdoh"}), look_first=True)
            self._holder = "codoh"
            try:
                self._ducker.duck(DUCK_PERCENT, media_action=action, call_action="duck")
            except Exception:
                log.exception("Codoh couldn't pause or lower the other apps")

    def music_for_call(self, on: bool) -> None:
        """During a voice call music and videos wait, as they do for a notice (a notice that's
        said meanwhile doesn't bring them back). Called again while it lasts: Abdoh's hold runs
        out."""
        self._in_call = on
        if on:
            self._hold_music()
        else:
            self._give_music_back()

    def _give_music_back(self) -> None:
        if self._in_call:
            return
        with self._holder_lock:
            holder, self._holder = self._holder, ""
            if holder == "abdoh":
                self._hold_others(False)
            elif holder == "codoh":
                try:
                    self._ducker.release()
                except Exception:
                    log.exception("Codoh couldn't give the other apps their sound back")

    def speak_notice(
        self,
        text: str,
        still: Callable[[], bool] | None = None,
        chat: str = "",
    ) -> bool:
        """Speak a short Codoh notification if voice alerts are enabled.

        Returns True if the notice was queued to be said (with Codoh's own voice), False if
        muted, empty, closed, or already stale according to ``still``. ``chat``: the chat it's
        about, and what you answer to it.
        """
        sentence = str(text or "").strip()
        if not sentence or self._closed.is_set():
            return False
        if self.talk is not None and self.talk.tell(sentence, still):
            return True  # you're on a call: also when the alerts are off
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

        self._ensure_worker()
        self._queue.put((sentence, still, chat, True))
        return True

    def test_voice(self, text: str = "Codoh voice is ready.") -> dict:
        """Speak a sample sentence locally (ignoring mute) so the user can test their voice."""
        sentence = str(text or "").strip() or "Codoh voice is ready."
        if getattr(self.cfg, "tts_engine", "piper") == "off":
            return {"ok": False, "error": "Spoken alerts are turned off."}
        if self._closed.is_set():
            return {"ok": False, "error": "Voice service is closed."}
        self._ensure_worker()
        self._queue.put((sentence, None, "", False))
        return {"ok": True}

    def stop_speaking(self) -> None:
        """Stop current local speech (and hearing an answer to it), drop any queued notices."""
        self._kept.clear()
        while True:
            try:
                item = self._queue.get_nowait()
                self._queue.task_done()
                if item is _SENTINEL:
                    self._queue.put(_SENTINEL)
                    break
            except queue.Empty:
                break
        if self.talk is not None:
            self.talk.hush()
        with self._speaker_lock:
            speaker = self._speaker
        if speaker is not None:
            try:
                speaker.stop()
            except Exception:
                log.debug("Couldn't stop Codoh speaker", exc_info=True)

    def _stt_now(self) -> tuple:
        return tuple(repr(getattr(self.cfg, name, None)) for name in _STT_SETTINGS)

    def reconfigure(self) -> None:
        """Apply updated voice and speech model settings from ``self.cfg`` to what's loaded."""
        now = self._stt_now()
        if now != self._stt_settings:
            self._stt_settings = now
            self._reset_transcriber()  # the next dictation loads the model chosen now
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
            try:
                item = self._queue.get(timeout=CALL_LOOK_SECONDS if self._kept else None)
            except queue.Empty:
                self._after_call()
                continue
            try:
                if item is _SENTINEL or self._closed.is_set():
                    return
                text, still, chat, by_itself = item
                if still is not None:
                    try:
                        if not still():
                            continue
                    except Exception:
                        log.debug("Notice staleness check failed in worker", exc_info=True)
                        continue
                if self._dictation is not None:
                    self._give_music_back()  # it can be minutes until this one is said
                self._wait_for_dictation()
                self._wait_for_abdoh()
                if self._closed.is_set():
                    return
                if still is not None:
                    try:
                        if not still():
                            continue
                    except Exception:
                        continue
                if by_itself and self._silent_now():
                    log.info("Kept until your call is over: %s", text)
                    self._kept.append(item)
                    continue
                try:
                    self._maybe_auto_download_piper()
                    speaker = self._get_speaker()
                    self._hold_music()
                    if not self._talked(text, still, chat):
                        speaker.say(text)
                except Exception:
                    log.exception("Codoh couldn't speak notice")
            finally:
                if self._queue.empty():  # else the next one is said first
                    self._give_music_back()
                self._queue.task_done()

    def _silent_now(self) -> bool:
        """With "speak up during calls" off, no notice is said while another app uses the
        microphone (a call, a meeting). The notification and the chats list show it."""
        if getattr(self.cfg, "speak_during_calls", True) or not self._others_recording():
            return False
        self._call_seen = time.monotonic()
        return True

    def _after_call(self) -> None:
        """Your call is over: the notice that was kept is said now, or in one sentence how many
        chats had something. Only what's still true, and of each chat the last."""
        if self._silent_now() or time.monotonic() - self._call_seen < CALL_OVER_SECONDS:
            return
        kept, self._kept = self._kept, []
        last = {}
        for item in kept:
            text, still, chat, _ = item
            try:
                if still is None or still():
                    last[chat or text] = item
            except Exception:
                log.debug("Notice staleness check failed after a call", exc_info=True)
        if len(last) == 1:
            self._queue.put(*last.values())
        elif last:
            said = f"While you were in a call, {len(last)} chats had news."
            needs = sum(still is not None for _, still, _, _ in last.values())
            if needs:
                said += f" {needs} {'needs' if needs == 1 else 'need'} you."
            self._queue.put((said, None, "", True))

    def _talked(self, text: str, still: Callable[[], bool] | None, chat: str) -> bool:
        """The notice was said where you can answer it: in a short call of its own, or in the
        one you're on. False: it's still to be said."""
        if self.talk is None:
            return False
        asks = still is not None or text.endswith("?")
        seconds = ANSWER_SECONDS if asks else REMARK_SECONDS
        if self._hears_answer(chat, asks):
            if self.talk.say_and_hear(text, chat, seconds, still):
                return True
            self._cant_hear()
        return self.talk.tell(text, still)

    def _hears_answer(self, chat: str, asks: bool) -> bool:
        """After this notice Codoh listens to what you answer: if you want that, no other notice
        waits to be said, there's a speech model, and, with "listen during calls" off, you aren't
        talking with others (a call, a meeting: another program has the microphone)."""
        wish = str(getattr(self.cfg, "listen_after_notice", "always"))
        if not chat or wish == "off" or (wish == "questions" and not asks):
            return False
        if not self._queue.empty() or not self._can_transcribe():
            return False
        if getattr(self.cfg, "listen_during_calls", True):
            return True
        others = self._others_recording()
        if others:
            log.info("No answer is awaited: %s uses the microphone", ", ".join(others))
        return not others

    def _cant_hear(self) -> None:
        """The microphone didn't open for an answer, and another program has it (Windows shares
        it, unless a program wants it alone): said on the page, once."""
        if self._told_deaf or self.tell_page is None or getattr(self.talk, "on", False):
            return
        others = self._others_recording()
        if others:
            self._told_deaf = True
            self.tell_page(f"Codoh can't hear you while {others[0]} keeps the microphone.")

    def _wait_for_dictation(self) -> None:
        """A notice said while you dictate would be written down too: it waits."""
        waited = 0.0
        while self._dictation is not None and waited < DICTATION_WAIT_SECONDS:
            if self._closed.wait(DICTATION_TICK):
                return
            waited += DICTATION_TICK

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

    def _can_transcribe(self) -> bool:
        """Is there a speech model (loaded, or on this computer to load)?"""
        ready = self._transcriber is not None or self._transcriber_factory is not None
        return ready or self._has_local_stt_model()

    def _ensure_transcriber(self, warm: bool = False):
        """What hears you now: Abdoh's speech model, else Codoh's own, loaded if it isn't yet.
        None: there is no model on this computer. `warm`: you're about to talk."""
        with self._transcriber_lock:
            shared = None
            if getattr(self.cfg, "abdoh_bridge", True):
                kind = getattr(self._own_model(), "kind", None)
                shared = abdohs_ears(self._ipc, kind and kind(), self._own_transcriber, warm)
            if shared is None:
                return self._load_own()
            if self._transcriber is not None:
                self._transcriber = self._made = None  # one copy of it is enough
                log.info("Codoh hears with Abdoh's speech model now")
            return shared

    def _own_transcriber(self):
        with self._transcriber_lock:
            return self._load_own()

    def _own_model(self):
        if self._made is None:
            self._made = (self._transcriber_factory or make_transcriber)(self.cfg)
        return self._made

    def _load_own(self):
        if self._transcriber is None:
            if self._transcriber_factory is None and not self._has_local_stt_model():
                return None
            self._transcriber = self._own_model()
            if self._transcriber_factory is None:
                try:
                    self._transcriber = load_transcriber(self.cfg, make=lambda _c: self._made)
                except Exception:
                    self._transcriber = self._made = None
                    raise
        self._model_used = time.monotonic()
        if self._let_go_timer is None:
            self._let_go_in(self.keep_model)
        return self._transcriber

    def _let_go_in(self, seconds: float) -> None:
        self._let_go_timer = threading.Timer(seconds, self._let_go)
        self._let_go_timer.name = "codoh-speech-model"
        self._let_go_timer.daemon = True
        self._let_go_timer.start()

    def _let_go(self) -> None:
        """Codoh's own speech model goes once nobody used it for a while: it takes about 2 GB of
        the graphics card. The next recording loads it again, while you talk."""
        with self._transcriber_lock:
            self._let_go_timer = None
            if self._transcriber is None or self._closed.is_set():
                return
            left = self._model_used + self.keep_model - time.monotonic()
            if left > 0 or self._dictation is not None:
                self._let_go_in(max(left, self.keep_model / 60))
                return
            self._transcriber = self._made = None
        gc.collect()  # the model's memory goes back
        log.info("Codoh's speech model wasn't used for a while, so it's no longer in memory")

    def _reset_transcriber(self) -> None:
        with self._transcriber_lock:
            self._transcriber = self._made = None

    def devices_changed(self) -> None:
        """A microphone came or went, or Windows' default changed: the devices are read again
        before the next recording (sounddevice keeps the list it read first)."""
        self._devices_stale = True

    def _read_devices_again(self) -> None:
        if not self._devices_stale:
            return
        try:
            if self._reload_devices():  # not while something plays: the next recording tries again
                self._devices_stale = False
        except Exception:
            log.exception("Couldn't read the audio devices again")

    def dictate_start(self) -> dict:
        """Start standalone live dictation, leasing the microphone cleanly from Abdoh."""
        if self._closed.is_set():
            return {"ok": False, "error": "Voice service is closed."}

        with self._dictation_lock:
            if self._dictation is not None:
                return {"ok": False, "error": "The microphone is already busy."}

        if self.talk is not None:
            self.talk.hush()  # an answer to a notice was awaited: what you say now is dictated

        # The microphone opens first, so the first words are heard: the speech model, seconds to
        # load the first time, comes while the user talks.
        if not self._can_transcribe():
            return {"ok": False, "needs_download": True, "error": _NO_STT_MODEL_ERROR}

        lease_notified = bool(getattr(self.cfg, "abdoh_bridge", True))
        if lease_notified:
            self._notify_abdoh_mic(True)

        mic = None
        try:
            self._read_devices_again()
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
            "breaks": [],  # Shift+Enter: where a new line starts, in bytes of the recording
            "text": None,
            "mic": mic,
            "error": "",
            "lease_notified": lease_notified,
            "worker": None,
            "capture": None,
            "lease": None,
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
        if lease_notified:
            lease = threading.Thread(
                target=self._lease_loop,
                args=(req,),
                name="codoh-dictate-lease",
                daemon=True,
            )
            lease.start()
            req["lease"] = lease  # once it runs: dictate_stop waits for it
        return {"ok": True}

    def _lease_loop(self, req: dict) -> None:
        """Tell Abdoh now and then that the microphone is still in use, until it isn't."""
        while not req["done"].wait(MIC_LEASE_RENEW):
            self._notify_abdoh_mic(True)

    def _capture_loop(self, req: dict) -> None:
        mic = req["mic"]
        chunks = req["chunks"]
        heard = time.monotonic()
        try:
            while not req["stop"].is_set():
                try:
                    block = mic.read(timeout=0.5)
                except (TimeoutError, MicrophoneError):  # nothing yet
                    if time.monotonic() - heard < (MIC_GONE if chunks else MIC_STARTS):
                        continue
                    log.warning("The microphone gives no sound (%d blocks before)", len(chunks))
                    req["error"] = MIC_STOPPED if chunks else MIC_SILENT
                    break
                except Exception:
                    if not req["stop"].is_set():
                        log.warning("The microphone stopped while dictating", exc_info=True)
                        req["error"] = MIC_STOPPED
                    break
                if block:
                    chunks.append(block)
                    heard = time.monotonic()
        finally:
            try:
                mic.stop()
            except Exception:
                log.debug("Couldn't stop microphone cleanly", exc_info=True)
            req["audio"] = b"".join(chunks)
            req["done"].set()

    def _dictation_text_loop(self, req: dict) -> None:
        try:
            transcriber = self._ensure_transcriber(warm=True)
        except Exception:
            log.exception("Couldn't load the speech model for dictation")
            return  # dictate_stop tries again, and says why
        partials = getattr(transcriber, "arabic", None) is None
        live = req["text"] = LiveText(transcriber.transcribe, partials, req["breaks"])
        while not req["stop"].wait(DICTATION_TICK) and not req["done"].is_set():
            try:
                req["live"] = live.update(b"".join(list(req["chunks"])))
            except Exception:
                log.exception("Couldn't show live dictation while recording")
                req["text"] = None
                return

    def dictate_text(self) -> dict:
        """What dictation has heard so far, and `error` once the microphone stopped by itself."""
        with self._dictation_lock:
            req = self._dictation
        if req is None:
            return {"ok": False, "text": ""}
        return {"ok": True, "text": str(req.get("live", "")), "error": req["error"]}

    def dictate_break(self) -> dict:
        """What's said from now on starts on a new line."""
        with self._dictation_lock:
            req = self._dictation
        if req is None:
            return {"ok": False, "error": "Not recording right now."}
        req["breaks"].append(sum(len(block) for block in list(req["chunks"])))
        return {"ok": True}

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
            if worker is not None and worker.is_alive():
                live = None
            try:  # the model may still be loading: wait for it
                transcriber = self._ensure_transcriber() if live is None else None
            except Exception as e:
                log.exception("Couldn't load the speech model for dictation")
                return {"ok": False, "error": f"Couldn't load the speech model: {e}"}
            try:
                if live is not None:
                    return {"ok": True, "text": live.finish(audio)}
                if req["breaks"]:
                    live = LiveText(transcriber.transcribe, False, req["breaks"])
                    return {"ok": True, "text": live.finish(audio)}
                text = (transcriber.transcribe(audio) or "").strip()
            except Exception:
                log.exception("Codoh dictation transcription failed")
                return {"ok": False, "error": "Couldn't transcribe that recording."}
            return {"ok": True, "text": text}
        finally:
            if req.get("lease_notified"):
                req["done"].set()  # also when the microphone didn't finish in time
                lease = req.get("lease")
                if lease is not None:
                    lease.join(timeout=2 * HANDOFF_TIMEOUT)  # a late "busy" would undo this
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

    # ----- on-demand Piper & STT model manager -----

    def _model_source(self, path: Path | None) -> str:
        """Identify where an installed model path lives: shared, abdoh, local, bundled, external."""
        if path is None or not Path(path).exists():
            return ""
        try:
            resolved = Path(path).resolve()
        except OSError:
            return ""

        candidates = [
            ("shared", shared_models_dir()),
            ("abdoh", legacy_abdoh_models_dir()),
            ("abdoh", installed_abdoh_models_dir()),
            ("local", Path(getattr(self.cfg, "app_dir", Path.home() / ".codoh"))),
            ("bundled", BUNDLE_DIR),
        ]
        for label, base in candidates:
            if base is None:
                continue
            try:
                if resolved.is_relative_to(Path(base).resolve()):
                    return label
            except OSError:
                continue
        return "external"

    def _piper_voice_entry(self, voice_name: str) -> dict:
        if kokoro.is_kokoro(voice_name):
            folder = resolve_model_path(self.cfg, kokoro.FOLDER)
            ready = kokoro.ready(folder)
            path = kokoro.voice_file(folder, voice_name) if ready else folder
        else:
            path = resolve_model_path(self.cfg, f"{VOICES_DIR}/{voice_name}.onnx")
            ready = path.is_file() and path.with_name(path.name + ".json").is_file()
        source = self._model_source(path) if ready else ""
        return {
            "id": voice_name,
            "ready": ready,
            "source": source,
            "shared": source in ("shared", "abdoh"),
            "path": str(path) if ready else "",
        }

    def _default_stt_download_id(self) -> str:
        """Parakeet v3, the one Abdoh and Codoh share, unless it can't hear your languages."""
        langs = list(getattr(local_config(self.cfg), "languages", ["en"]) or ["en"])
        v3 = speech_models.find("parakeet-v3")
        return v3.id if v3 is not None and v3.fits(langs) else "whisper-small"

    def _on_gpu(self, local) -> bool:
        """Does Parakeet v3 run on the graphics card here (the full model is there too)?"""
        try:
            return gpu_model_dir(local) is not None
        except Exception:
            log.debug("Couldn't look for a graphics card", exc_info=True)
            return False

    def _maybe_auto_download_piper(self) -> None:
        """If Codoh speaks locally with Piper and no English Piper voice exists on disk yet,
        kick off a background download into the shared models cache while Windows SAPI speaks."""
        if getattr(self.cfg, "tts_engine", "piper") != "piper":
            return
        if self._speaker_factory is not None and self._piper_downloader is None:
            return
        voice = str(getattr(self.cfg, "piper_voice_en", "") or DEFAULT_VOICES["en"]).strip()
        if not voice or voice in self._auto_piper_tried:
            return
        if self._piper_voice_entry(voice)["ready"]:
            return
        self._auto_piper_tried.add(voice)
        self.download_voice_model("piper", voice)

    def _set_download_state(self, **patch) -> dict:
        with self._dl_lock:
            self._dl_state.update(patch)
            snap = dict(self._dl_state)
        cb = self._on_download
        if cb is not None:
            try:
                cb(snap)
            except Exception:
                log.debug("on_download callback failed", exc_info=True)
        return snap

    def voice_models_status(self) -> dict:
        """Report Piper voice and STT model readiness, shared-cache origin, and download state."""
        local = local_config(self.cfg)
        en_voice = str(getattr(self.cfg, "piper_voice_en", "") or DEFAULT_VOICES["en"]).strip()
        de_voice = str(getattr(self.cfg, "piper_voice_de", "") or DEFAULT_VOICES["de"]).strip()
        ar_voice = str(getattr(self.cfg, "piper_voice_ar", "") or DEFAULT_VOICES["ar"]).strip()

        en_info = self._piper_voice_entry(en_voice)
        piper_voices = [self._piper_voice_entry(v) for v in ENGLISH_VOICES]
        german_voices = [self._piper_voice_entry(v) for v in GERMAN_VOICES]

        recommended = speech_models.recommended_id(local)
        chosen = speech_models.chosen(local)
        stt_items: list[dict] = []
        active_stt: dict | None = None

        for model in speech_models.SPEECH_MODELS:
            fits = model.fits(local.languages)
            ready = speech_models.is_ready(local, model)
            folder = speech_models.folder_of(local, model)
            source = self._model_source(folder) if ready else ""
            spec = model.download_for(local.languages)
            entry = {
                "id": model.id,
                "name": model.name,
                "line": model.line,
                "size_mb": model.size_mb,
                "fits": fits,
                "ready": ready,
                "recommended": model.id == recommended,
                "chosen": chosen is not None and model.id == chosen.id,
                "downloadable": spec is not None,
                "on_gpu": bool(model.gpu and ready and self._on_gpu(local)),
                "source": source,
                "shared": source in ("shared", "abdoh"),
                "path": str(folder) if ready and folder is not None else "",
            }
            stt_items.append(entry)

        # What listens now: your choice, else the recommended one, else whatever is there.
        for wanted in ("chosen", "recommended", "fits", "ready"):
            active_stt = next((m for m in stt_items if m["ready"] and m[wanted]), None)
            if active_stt is not None:
                break

        with self._dl_lock:
            dl_snap = dict(self._dl_state)

        target_models_dir = getattr(self.cfg, "writable_models_dir", None)
        if target_models_dir is None:
            target_models_dir = writable_models_dir(self.cfg.app_dir)

        return {
            "piper_voice": en_voice,
            "piper_ready": en_info["ready"],
            "piper_source": en_info["source"],
            "piper_shared": en_info["shared"],
            "piper_selected": {
                "en": en_info,
                "de": self._piper_voice_entry(de_voice),
                "ar": self._piper_voice_entry(ar_voice),
            },
            "piper_voices": piper_voices,
            "german_voices": german_voices,
            "stt_ready": active_stt is not None,
            "stt_source": active_stt["source"] if active_stt else "",
            "stt_shared": active_stt["shared"] if active_stt else False,
            "stt_active_id": active_stt["id"] if active_stt else "",
            "stt_chosen_id": chosen.id if chosen is not None else "",
            "stt_default_download_id": self._default_stt_download_id(),
            "stt_models": stt_items,
            "writable_models_dir": str(target_models_dir),
            "download": dl_snap,
        }

    def download_voice_model(self, kind: str, model_id: str = "") -> dict:
        """Download a Piper voice or STT model on a background thread into writable_models_dir."""
        if self._closed.is_set():
            return {"ok": False, "error": "Voice service is closed."}

        norm_kind = str(kind or "").strip().lower()
        if norm_kind not in ("piper", "stt"):
            return {"ok": False, "error": f"Unknown model kind: {kind!r}"}

        with self._dl_lock:
            if self._dl_thread is not None and self._dl_thread.is_alive():
                return {
                    "ok": True,
                    "already_running": True,
                    "download": dict(self._dl_state),
                }

        if norm_kind == "piper":
            target_id = str(
                model_id or getattr(self.cfg, "piper_voice_en", "") or DEFAULT_VOICES["en"]
            ).strip()
            if not target_id:
                return {"ok": False, "error": "No Piper voice selected."}
            if self._piper_voice_entry(target_id)["ready"]:
                snap = self._set_download_state(
                    state="ready", kind="piper", model=target_id, percent=100, error=""
                )
                return {"ok": True, "already_ready": True, "download": snap}
            job = lambda stop: self._run_piper_download(target_id, stop)  # noqa: E731
        else:
            local = local_config(self.cfg)
            requested_id = str(model_id or "").strip() or self._default_stt_download_id()
            model = speech_models.find(requested_id)
            if model is None:
                return {"ok": False, "error": f"Unknown speech model: {requested_id}"}
            if speech_models.is_ready(local, model):
                snap = self._set_download_state(
                    state="ready", kind="stt", model=model.id, percent=100, error=""
                )
                return {"ok": True, "already_ready": True, "download": snap}
            spec = model.download_for(local.languages)
            if spec is None:
                fallback_id = self._default_stt_download_id()
                model = speech_models.find(fallback_id)
                spec = model.download_for(local.languages) if model is not None else None
            if model is None or spec is None:
                return {"ok": False, "error": f"{requested_id} cannot be downloaded automatically."}
            target_id = model.id
            target_dir = download_model_path(self.cfg, spec.folder)
            job = lambda stop, s=spec, d=target_dir, m=target_id: self._run_stt_download(  # noqa: E731
                m, s, d, stop
            )

        with self._dl_lock:
            self._dl_stop = threading.Event()
            stop_ev = self._dl_stop
            self._dl_state = {
                "state": "downloading",
                "kind": norm_kind,
                "model": target_id,
                "percent": 0,
                "error": "",
            }
            snap = dict(self._dl_state)
            self._dl_thread = threading.Thread(
                target=job,
                args=(stop_ev,),
                name=f"codoh-dl-{norm_kind}",
                daemon=True,
            )
            self._dl_thread.start()

        if self._on_download is not None:
            try:
                self._on_download(snap)
            except Exception:
                log.debug("on_download callback failed", exc_info=True)
        return {"ok": True, "download": snap}

    def _run_piper_download(self, voice_name: str, stop: threading.Event) -> None:
        shown = [-1]

        def progress(done: int, total: int) -> None:
            if stop.is_set():
                raise core_download.Stopped()
            pct = min(99, int(done * 100 / total)) if total else 0
            if pct != shown[0]:
                shown[0] = pct
                self._set_download_state(percent=pct)

        try:
            if self._piper_downloader is not None:
                target_dir = download_model_path(
                    self.cfg, kokoro.FOLDER if kokoro.is_kokoro(voice_name) else VOICES_DIR
                )
                self._piper_downloader(voice_name, target_dir, progress=progress)
            else:
                ensure_piper_voice(self.cfg, voice_name, progress=progress)
            if stop.is_set():
                self._set_download_state(state="idle", percent=0, error="")
                return
            self._set_download_state(state="ready", percent=100, error="")
            log.info("Downloaded voice model %s", voice_name)
        except core_download.Stopped:
            self._set_download_state(state="idle", percent=0, error="")
        except Exception as e:
            log.warning("Couldn't download voice model %s: %s", voice_name, e)
            self._set_download_state(state="failed", error=str(e))

    def _run_stt_download(
        self,
        model_id: str,
        spec: core_download.Download,
        target_dir: Path,
        stop: threading.Event,
    ) -> None:
        shown = [-1]

        def progress(done: int, total: int) -> None:
            pct = min(99, int(done * 100 / total)) if total else 0
            if pct != shown[0] and not stop.is_set():
                shown[0] = pct
                self._set_download_state(percent=pct)

        try:
            downloader = self._stt_downloader or core_download.fetch
            downloader(spec, target_dir, on_progress=progress, stop=stop)
            if stop.is_set():
                self._set_download_state(state="idle", percent=0, error="")
                return
            self._reset_transcriber()
            self._set_download_state(state="ready", percent=100, error="")
            log.info("Downloaded speech model %s into %s", model_id, target_dir)
        except core_download.Stopped:
            self._set_download_state(state="idle", percent=0, error="")
        except Exception as e:
            log.warning("Couldn't download speech model %s: %s", model_id, e)
            self._set_download_state(state="failed", error=str(e))

    def cancel_download(self) -> None:
        """Stop an in-flight model download, if any."""
        with self._dl_lock:
            self._dl_stop.set()

    def wait_download(self, timeout: float = 5.0) -> bool:
        """Wait for any in-flight model download thread to finish (for tests)."""
        with self._dl_lock:
            thread = self._dl_thread
        if thread is None:
            return True
        thread.join(timeout=timeout)
        return not thread.is_alive()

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
        """Shut down active downloads, dictation, and the local speech worker cleanly."""
        if self._closed.is_set():
            return
        self._closed.set()
        self.cancel_download()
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
        self.music_for_call(False)  # nothing stays paused after Codoh
