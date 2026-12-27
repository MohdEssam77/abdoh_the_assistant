"""Wake word → record → transcribe: turns microphone audio into one request's text."""

import logging
import math
import time
from collections.abc import Callable

from abdoh.audio.mic import BYTES_PER_SECOND
from abdoh.audio.recorder import (
    LONG_PAUSE_SECONDS,
    energy_detector,
    estimate_threshold,
    peak,
    record_until_silence,
)
from abdoh.audio.wakeword import WakeWordEngine, wait_for_trigger
from abdoh.config import Config
from abdoh.speech.tts import Speaker

log = logging.getLogger(__name__)

# How long to wait for speech right after the wake word ("Hey Abdoh … what time is it").
START_WAIT_SECONDS = 0.8
# Audio from before the wake word fed to the VAD, so it knows if you were mid-sentence.
VAD_WARMUP_SECONDS = 0.5
# After the hotkey: how long to wait for you to start talking, and for the chime to finish.
PUSH_TO_TALK_WAIT_SECONDS = 4.0
CHIME_SECONDS = 0.15
# After Claude asks you something: how long to wait for you to start answering.
ANSWER_WAIT_SECONDS = 5.0
# After the wake word ("Hey Abdoh ... what time is it"): how long to wait for the request. If
# nothing comes, Abdoh goes back to waiting without a word: it may have woken by mistake.
WAKE_WAIT_SECONDS = 5.0
# At least this much speech after the wake word (by the speech detector, not counting the quiet
# around it) with no words in it: "I heard you, but didn't catch it" (on_unclear). Less is a
# cough or a click.
UNCLEAR_MIN_SECONDS = 0.5
# Nothing taken for speech after the wake word, but this loud (of 32768): something was there
# (you, quietly or late, or the TV). Rooms in the logs stay under 200; speech goes far above.
SOUND_AFTER_WAKE = 500
# A transcription slower than this is logged: the speech model was probably out of memory.
# Understanding what was said took longer than this, plus a little for each second of speech:
# the speech model was probably paged out (0.7 s for 15 s of speech is normal, and was warned
# about).
SLOW_TRANSCRIPTION_SECONDS = 0.8
SLOW_PER_SECOND = 0.1
# An answer that came out as no words (an "um", a breath, a click, Abdoh's own echo): listen
# again, up to this many more times, instead of giving up on the answer.
NO_WORDS_RETRIES = 2
# While Abdoh keeps listening (a role is on, no wake word needed): audio from just before your
# speech was noticed (so your first word is kept), a longer pause to think before what you said
# counts as finished, and room for a longer answer.
SPEECH_PRE_ROLL_SECONDS = 1.0
THINKING_PAUSE_SECONDS = 1.2
LONG_ANSWER_SECONDS = 30.0
# Hands-free Control Mode: dispatch each spoken word/sentence as soon as it finishes without
# waiting for a 1.2 s lesson thinking pause.
CONTROL_PRE_ROLL_SECONDS = 0.45
CONTROL_SILENCE_SECONDS = 0.40


def listen_for_request(
    mic,
    engine: WakeWordEngine,
    transcriber,
    speaker: Speaker,
    cfg: Config,
    should_stop: Callable[[], bool] = lambda: False,
    on_wake: Callable[[], None] = lambda: None,
    vad=None,
    pressed: Callable[[], bool] = lambda: False,
    on_listen: Callable[[], None] = lambda: None,
    answer: bool = False,
    on_nothing: Callable[[int], None] = lambda loudest: None,
    answer_wait: float = ANSWER_WAIT_SECONDS,
    observe: Callable[[bytes], bool] | None = None,
    on_voice: Callable[[object], str] = lambda mic: "",
    on_unclear: Callable[[bytes], None] = lambda audio: None,
    hear: Callable[[bytes], bool] | None = None,
    on_speech: Callable[[], None] = lambda: None,
    on_missed: Callable[[bytes], None] = lambda audio: None,
    fast_speech: Callable[[], bool] = lambda: False,
    on_speech_end: Callable[[], None] = lambda: None,
    only_here: Callable[[], bool] = lambda: False,
    may_wake: Callable[[], bool] = lambda: True,
) -> str | None:
    """Wait for the wake word and return the request that was said, or None if stopped.

    The request is what you say after the wake word; `on_listen` (a chime) confirms the
    wake-up. If you say nothing, it goes back to waiting, silently (the wake-up may have been a
    mistake: a video, people talking).
    With a `vad` (SileroVad), the end of speech is found by voice activity, else by loudness.
    If `pressed()` turns true (the hotkey), one request is recorded with no wake word needed.
    With `answer` (Claude just asked you something), one reply is recorded right away, the same
    way; "" if you don't start talking within `answer_wait` seconds.
    When nothing is said after the hotkey or a question, `on_nothing(loudest)` gets the loudest
    sample level heard meanwhile (close to 0 means the microphone is muted).
    While waiting, every block also goes to `observe`; when it returns True (you talked over a
    reply), what `on_voice(mic)` returns is the request.
    When you talked after the wake word but no words came out, `on_unclear(audio)` gets the
    recording (and "" is returned). When nothing was taken for speech but there was some
    sound (you, too quietly or too late?), `on_missed(audio)` gets those seconds.
    While Abdoh keeps listening, every block goes to `hear`; when it returns True (you started
    talking), `on_speech()` is called and what you say is the request, no wake word needed.
    With `only_here()` true then, what was said never leaves this computer (Munsit).
    """
    if answer:
        return _push_to_talk(mic, engine, transcriber, cfg, vad, on_listen, answer_wait, on_nothing)
    trigger = wait_for_trigger(mic.read, engine, should_stop, pressed, observe, hear)
    if trigger is None:
        return None
    if trigger == "speech":
        on_speech()
        return _after_speech(
            mic,
            engine,
            transcriber,
            cfg,
            vad,
            fast=bool(fast_speech()),
            on_speech_end=on_speech_end,
            here=bool(only_here()),
        )
    if trigger == "voice":
        text = on_voice(mic)
        mic.clear()
        engine.reset()
        return text
    if trigger == "hotkey":
        return _push_to_talk(
            mic, engine, transcriber, cfg, vad, on_listen, PUSH_TO_TALK_WAIT_SECONDS, on_nothing
        )
    if not may_wake():
        engine.reset()
        return None
    on_wake()
    return _after_wake_word(
        mic, engine, transcriber, speaker, cfg, vad, on_listen, on_unclear, on_missed
    )


def _after_wake_word(
    mic,
    engine,
    transcriber,
    speaker,
    cfg: Config,
    vad,
    on_listen,
    on_unclear=lambda audio: None,
    on_missed=lambda audio: None,
) -> str:
    """The request said right after the wake word (the wake word itself is left out)."""
    detect = speech_detector(vad, mic.recent())
    spoken = 0  # bytes the detector took for speech
    waited: list[bytes] = []  # what came in before any speech

    def is_speech(block: bytes) -> bool:
        nonlocal spoken
        speech = detect(block)
        spoken += len(block) if speech else 0
        return speech

    def read() -> bytes:
        block = mic.read()
        if not spoken:
            waited.append(block)
        return block

    on_listen()  # heard you; keep talking
    audio = record_until_silence(
        read,
        is_speech,
        cfg.silence_seconds,
        cfg.max_record_seconds,
        wait_seconds=WAKE_WAIT_SECONDS,
        long_pause_seconds=LONG_PAUSE_SECONDS,
    )
    if not audio:  # only the wake word, or a wake-up by mistake: nothing to say
        sound = b"".join(waited)
        loudest = peak(sound)
        log.info(
            "Nothing said after the wake word (loudest sound %d of 32768, %.0f dB)",
            loudest,
            20 * math.log10(max(loudest, 1) / 32768),
        )
        if loudest >= SOUND_AFTER_WAKE:
            on_missed(sound)  # something was there: kept to check why (keep_unclear_clips)
    text = _transcribe(transcriber, audio)
    mic.clear()
    engine.reset()
    if audio and not text and spoken >= UNCLEAR_MIN_SECONDS * BYTES_PER_SECOND:
        on_unclear(audio)
    return text


def _after_speech(
    mic,
    engine,
    transcriber,
    cfg: Config,
    vad,
    *,
    fast: bool = False,
    on_speech_end: Callable[[], None] = lambda: None,
    here: bool = False,
) -> str:
    """You started talking while Abdoh keeps listening: what you said, from a moment before it
    was noticed. Lessons allow a longer pause to think; Control Mode (`fast=True`) dispatches
    each phrase as soon as it finishes (~0.40 s pause) and triggers `on_speech_end` so capture
    and UIA run in parallel with STT."""
    pre_roll = CONTROL_PRE_ROLL_SECONDS if fast else SPEECH_PRE_ROLL_SECONDS
    silence = (
        min(cfg.silence_seconds, CONTROL_SILENCE_SECONDS)
        if fast
        else max(cfg.silence_seconds, THINKING_PAUSE_SECONDS)
    )
    wait = CONTROL_SILENCE_SECONDS if fast else THINKING_PAUSE_SECONDS
    max_len = cfg.max_record_seconds if fast else max(cfg.max_record_seconds, LONG_ANSWER_SECONDS)
    keep = round(pre_roll * BYTES_PER_SECOND) // 2 * 2
    before = mic.recent()[-keep:]
    # The VAD warms up on what you've said so far; the loudness fallback would take your speech
    # for the room's noise, so it starts from its usual level instead.
    audio = before + record_until_silence(
        mic.read,
        speech_detector(vad, before if vad is not None else b""),
        silence,
        max_len,
        wait_seconds=wait,
    )
    if fast and audio:
        try:
            on_speech_end()
        except Exception:
            log.debug("on_speech_end hook failed", exc_info=True)
    text = _transcribe(transcriber, audio, here)
    mic.clear()
    if not fast:
        engine.reset()
    if not text:
        log.info("Heard a sound but no words; still listening")
    return text


def _transcribe(transcriber, audio: bytes, here: bool = False) -> str:
    """Transcribe a recording (if there is one), logging how long each part took."""
    if not audio:
        return ""
    started = time.perf_counter()
    cloud = getattr(transcriber, "arabic", None) is not None  # Munsit: the network takes time
    text = (
        transcriber.transcribe(audio, here=True)
        if cloud and here
        else transcriber.transcribe(audio)
    )
    spent = time.perf_counter() - started
    log.info(
        "Timing: you spoke for %.1fs, understood in %.2fs", len(audio) / BYTES_PER_SECOND, spent
    )
    seconds = len(audio) / BYTES_PER_SECOND
    if spent > SLOW_TRANSCRIPTION_SECONDS + SLOW_PER_SECOND * seconds and not cloud:
        log.warning(
            "Slow transcription (%.2fs for %.1fs of speech): the speech model may have been "
            "out of memory",
            spent,
            seconds,
        )
    return text


def _push_to_talk(
    mic, engine, transcriber, cfg: Config, vad, on_listen, wait_seconds: float, on_nothing
) -> str:
    on_listen()  # the "listening" chime
    time.sleep(CHIME_SECONDS)
    mic.clear()  # start fresh, without the chime (or the end of Abdoh's own reply)
    is_speech = speech_detector(vad, b"")
    loudest = 0

    def read() -> bytes:
        nonlocal loudest
        block = mic.read()
        loudest = max(loudest, peak(block))
        return block

    text = ""
    for attempt in range(NO_WORDS_RETRIES + 1):
        audio = record_until_silence(
            read,
            is_speech,
            cfg.silence_seconds,
            cfg.max_record_seconds,
            wait_seconds=wait_seconds,
            long_pause_seconds=LONG_PAUSE_SECONDS,
        )
        if not audio:
            on_nothing(loudest)
            break
        text = _transcribe(transcriber, audio)
        if text or attempt == NO_WORDS_RETRIES:
            break
        log.info("Heard a sound but no words; listening again")
        is_speech = speech_detector(vad, b"")
    mic.clear()
    engine.reset()
    return text


def speech_detector(vad, before: bytes) -> Callable[[bytes], bool]:
    if vad is None:
        return energy_detector(estimate_threshold(before))
    vad.reset()
    vad.speech_prob(before[-int(VAD_WARMUP_SECONDS * BYTES_PER_SECOND) :])
    return vad.is_speech
