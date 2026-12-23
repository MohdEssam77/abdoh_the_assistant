"""A voice call: you talk, it listens, thinks and answers out loud, and you can talk over it.

`CallEngine` is the turn-taking. It reads the microphone in 0.1 s blocks and:

- hears you start (voice activity detection, or loudness without it) and keeps a little audio from
  just before, so the first word isn't cut;
- decides you're done after a short pause (`pause_seconds`), the biggest part of how fast a call
  feels, and hands the recording to `transcribe`;
- gives the words to `respond`, which returns what to say as sentences, and speaks the first one
  while the rest are still being made;
- keeps listening while it speaks. If you talk over it, it stops at once and your words are the
  next turn (`barge_in`).

It can also say something by itself (`tell`): when nobody is talking, and you can talk over that
too. With `idle_seconds` it's over once nobody said a word for so long: the few seconds in which
you can just answer something it said (codoh/call.py).

Barge-in has to tell you from its own voice coming back into the microphone. With a `watch`
(audio/bargein.py's VoiceWatch: what the speakers play, taken back out of the microphone by
WebRTC's echo canceller, then Silero VAD) it works as Abdoh's does: you can talk over it at an
ordinary voice, even on a laptop's own speakers. Where that isn't available it learns how loud its
own voice is at the microphone (a quiet microphone, or headphones, learn nearly nothing) and only
counts speech clearly louder than that.
Hardware, models and the AI are handed in, so the whole thing is tested without any of them.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from abdoh_core.audio.mic import BYTES_PER_SECOND, MicrophoneError
from abdoh_core.audio.recorder import rms

log = logging.getLogger(__name__)

BLOCK = BYTES_PER_SECOND // 10  # 0.1 s
PRE_ROLL_BLOCKS = 5  # audio kept from before speech was noticed (with the blocks that showed it)
BARGE_PRE_BLOCKS = 2  # the same when you talk over it: more would be its own voice
TAIL_BLOCKS = 2  # quiet kept after your last word, so its end isn't cut
MIC_SECONDS = 2.0  # no audio for this long: the microphone is gone
START_BLOCKS = 2  # this many speech blocks in a row start an utterance
PAUSE_SECONDS = 0.55  # quiet after speech that ends the turn
MIN_SPEECH_SECONDS = 0.3  # less than this is a cough, not a turn
LONGEST_SECONDS = 40.0  # a turn is cut here anyway
QUIETEST = 60.0  # the lowest loudness taken for talk
# Barge-in: speech must be this many times louder than the echo learned so far, in this many of
# the last blocks.
ECHO_MARGIN = 2.2
BARGE_BLOCKS = (3, 4)  # 3 of the last 4 blocks
LEARN_BLOCKS = 8  # the first 0.8 s of its first reply can't be cut in on
LATE_BLOCKS = 15  # quiet before its voice is heard (the voice is still being made): not learned
ECHO_KEEP = 40  # blocks of its own voice the echo level is learned from (4 s)

LISTENING, THINKING, SPEAKING, MUTED = "listening", "thinking", "speaking", "muted"


@dataclass
class Reply:
    """What to say, as sentences (any iterable: the next one may still be coming), and whether
    the call is over afterwards."""

    sentences: Iterable[str] = ()
    hang_up: bool = False
    text: str = ""  # all of it, for the transcript (filled in as it's spoken when empty)


@dataclass
class Timing:
    """How long each part of a turn took, in seconds, for the window to show."""

    heard: float = 0.0  # your speech
    transcribe: float = 0.0
    reply: float = 0.0  # until the first sentence was ready
    to_voice: float = 0.0  # from the end of your speech to the first sound

    def ms(self) -> dict:
        return {k: round(v * 1000) for k, v in vars(self).items()}


class Turn:
    """One answer on its way. Cancelled when you talk over it or the call ends."""

    def __init__(
        self, audio: bytes = b"", ended: float = 0.0, barged: bool = False, tells: str = ""
    ):
        self.audio = audio
        self.ended = ended
        self.barged = barged  # you started it by talking over its voice
        self.tells = tells  # no answer: something it says by itself
        self.spoke = False
        self.cancelled = threading.Event()
        self.thread: threading.Thread | None = None


class EchoLevel:
    """How loud its own voice is at the microphone, learned while it speaks."""

    def __init__(self) -> None:
        self.recent: deque[float] = deque(maxlen=ECHO_KEEP)
        self.level = 0.0

    def hear(self, loudness: float) -> None:
        self.recent.append(loudness)
        if len(self.recent) >= LEARN_BLOCKS:
            ordered = sorted(self.recent)
            high = ordered[int(len(ordered) * 0.85) - 1]
            # up quickly, down slowly: a quiet moment of its own voice mustn't make it deaf to
            # the louder ones
            self.level = max(high, self.level * 0.99, 1.0)

    def forget_recent(self) -> None:
        """You talked (it's not echo): drop what was just learned."""
        self.recent.clear()


class CallEngine:
    def __init__(
        self,
        mic,
        transcribe: Callable[[bytes], str],
        respond: Callable[[str], Reply],
        speak: Callable[[str], None],
        stop_speaking: Callable[[], None],
        on_event: Callable[[dict], None] = lambda event: None,
        *,
        vad=None,
        barge_in: bool = True,
        pause_seconds: float = PAUSE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        watch=None,
        idle_seconds: float = 0.0,
    ):
        self.mic = mic
        self.transcribe = transcribe
        self.respond = respond
        self.speak = speak
        self.stop_speaking = stop_speaking
        self.on_event = on_event
        self.vad = vad
        self.barge_in = barge_in
        self.pause_seconds = pause_seconds
        self.clock = clock
        self.idle_seconds = idle_seconds  # nobody said a word for so long: it's over (0: never)
        self._quiet_since = 0.0
        self._news: deque[tuple[str, Callable[[], bool] | None]] = deque()
        self.muted = False
        self.state = LISTENING
        self.echo = EchoLevel()
        self.timing = Timing()
        self._noise = 0.0  # the room's own noise level
        self._pre: deque[bytes] = deque(maxlen=PRE_ROLL_BLOCKS)
        self._now: Turn | None = None  # the turn it is thinking about or speaking
        self._speaking = threading.Event()
        self._late = 0  # quiet blocks since it started to speak, until its voice is heard
        self._hang_up = threading.Event()
        self._heard: list[bytes] = []  # while it speaks: the blocks that may be you
        self._recent_hot: deque[bool] = deque(maxlen=BARGE_BLOCKS[1])
        self.watch = watch  # VoiceWatch-like: feed(), clean(), pre_roll(), idle() ...
        self._watching = False  # the watch is following one reply
        self._said: deque[str] = deque(maxlen=6)  # its latest sentences (its own words come back)

    # ----- events -----

    def _say(self, state: str | None = None, **more) -> None:
        if state == LISTENING and self.muted:
            state = MUTED
        if state is not None:
            self.state = state
        self.on_event({"state": self.state, "muted": self.muted, **more})

    def mute(self, on: bool) -> None:
        """Your microphone off or on. What it is saying goes on."""
        self.muted = bool(on)
        self._say(LISTENING if self.state in (LISTENING, MUTED) else None)

    def tell(self, text: str, still: Callable[[], bool] | None = None) -> None:
        """Say this once nobody is talking. `still()`: it's still true then, else it's left out."""
        self._news.append((text, still))

    def left(self) -> list[tuple[str, Callable[[], bool] | None]]:
        """What there was no time to say before it was over."""
        left = list(self._news)
        self._news.clear()
        return left

    def _tell_news(self) -> None:
        text, still = self._news.popleft()
        try:
            true = still is None or bool(still())
        except Exception:
            log.debug("Couldn't tell whether news is still true", exc_info=True)
            true = False
        if true:
            self._begin(Turn(ended=self.clock(), tells=text), 0.0)

    # ----- hearing -----

    def _is_speech(self, block: bytes) -> bool:
        loud = rms(block)
        if loud < max(QUIETEST, self._noise * 2.0):
            self._noise = loud if self._noise == 0 else self._noise * 0.95 + loud * 0.05
            return False
        if self.vad is not None:
            try:
                return bool(self.vad.is_speech(block))
            except Exception:
                log.debug("VAD failed; judging by loudness", exc_info=True)
        return True

    def _watch(self):
        """The echo-cancelling watch, when it can work here (else: loudness alone)."""
        watch = self.watch
        return watch if watch is not None and getattr(watch, "available", False) else None

    def _arrival(self) -> float:
        """When the latest block left the microphone, on the clock the speakers' tap uses."""
        return float(getattr(self.mic, "last_time", 0.0) or 0.0) or time.perf_counter()

    def _follow(self, speaking: bool) -> None:
        """The watch starts afresh for each reply, and learns when one ended without a false
        alarm (the microphone's thread only: the watch isn't shared between threads)."""
        watch = self._watch()
        if watch is None or speaking == self._watching:
            return
        self._watching = speaking
        try:
            watch.idle() if speaking else watch.reply_done()
        except Exception:
            log.debug("The echo watch failed", exc_info=True)

    def _hot(self, block: bytes) -> bool:
        """While it speaks: is this you, over its voice?"""
        loud = rms(block)
        if self.echo.level == 0.0 and len(self.echo.recent) < LEARN_BLOCKS:
            if loud < max(QUIETEST, self._noise * 2.0) and self._late < LATE_BLOCKS:
                self._late += 1  # nothing is heard of it yet
            else:
                self.echo.hear(loud)  # its first words: learning how loud they are here
            return False
        if loud < max(QUIETEST, self.echo.level * ECHO_MARGIN, self._noise * 3.0):
            self.echo.hear(loud)
            return False
        return self._is_speech(block)

    def run(self, stop: threading.Event) -> None:
        """The call, until `stop` is set, the microphone fails, or the reply hangs up."""
        self._quiet_since = self.clock()
        self._say(LISTENING)
        heard: list[bytes] = []
        spoke = quiet = run_blocks = 0
        started = 0.0
        barged = False
        try:
            while not stop.is_set() and not self._hang_up.is_set():
                if self._now is None and not heard:
                    if self._news:
                        self._tell_news()
                    elif 0 < self.idle_seconds < self.clock() - self._quiet_since:
                        break
                try:
                    block = self.mic.read(timeout=MIC_SECONDS)
                except TimeoutError:
                    continue
                if not block:
                    continue
                if self.muted:
                    heard, spoke, quiet, run_blocks, barged = [], 0, 0, 0, False
                    self._pre.clear()
                    self._heard.clear()
                    self._recent_hot.clear()
                    continue
                speaking = self._speaking.is_set()
                self._follow(speaking)
                if speaking:
                    if self._barge(block, heard):
                        quiet, started, run_blocks, spoke = 0, self.clock(), 0, BARGE_BLOCKS[0]
                        barged = True
                    continue
                block = self._cleaned(block)
                if self._now is not None:
                    continue  # thinking: read on, so old audio isn't taken for new afterwards
                speech = self._is_speech(block)
                if not heard:
                    self._pre.append(block)
                    run_blocks = run_blocks + 1 if speech else 0
                    if run_blocks >= START_BLOCKS:
                        heard = list(self._pre)
                        started = self.clock()
                        quiet, spoke = 0, run_blocks
                        self._say(LISTENING, hearing=True)
                    continue
                heard.append(block)
                spoke += speech
                quiet = 0 if speech else quiet + 1
                long = len(heard) * BLOCK >= LONGEST_SECONDS * BYTES_PER_SECOND
                if quiet * BLOCK / BYTES_PER_SECOND >= self.pause_seconds or long:
                    audio = b"".join(heard[: len(heard) - max(0, quiet - TAIL_BLOCKS)])
                    ended = self.clock() - quiet * 0.1
                    enough = spoke * BLOCK >= MIN_SPEECH_SECONDS * BYTES_PER_SECOND
                    heard, spoke, quiet, run_blocks = [], 0, 0, 0
                    self._pre.clear()
                    if self.vad is not None:
                        self.vad.reset()
                    if enough:
                        self._begin(Turn(audio, ended, barged), max(0.0, ended - started))
                    else:
                        if barged:
                            self._false_alarm()
                        self._say(LISTENING)
                    barged = False
        except MicrophoneError as e:
            log.warning("The microphone stopped during the call: %s", e)
            self._say(error="The microphone stopped.")
        finally:
            self._cancel()
            self._say(ended=True)

    # ----- one turn -----

    def _begin(self, turn: Turn, seconds: float) -> None:
        """Think and speak beside the microphone's loop, so ending the call or muting it never
        waits for the AI."""
        self._now = turn
        self.timing = Timing(heard=seconds)
        if not turn.tells:
            self._say(THINKING)
        turn.thread = threading.Thread(
            target=self._turn, args=(turn,), name="call-turn", daemon=True
        )
        turn.thread.start()

    def _turn(self, turn: Turn) -> None:
        over: dict = {}
        try:
            over = self._answer(turn) or {}
        except Exception:
            log.exception("The call couldn't answer")
        finally:
            if self._now is turn and not turn.cancelled.is_set():
                self._speaking.clear()
                if turn.spoke:
                    self._quiet_since = self.clock()
                try:
                    if over.pop("hang_up", False):
                        self._hang_up.set()
                    else:
                        self._say(LISTENING, **over)
                finally:
                    self._now = None  # last: the next turn may begin now

    def _answer(self, turn: Turn) -> dict | None:
        t = self.clock()
        if turn.tells:
            return self._speak_reply(turn, Reply([turn.tells]), t)
        try:
            text = (self.transcribe(turn.audio) or "").strip()
        except Exception:
            log.exception("The call couldn't transcribe")
            return {"error": "I couldn't make that out."}
        if turn.barged and (not text or self._own_words(text)):
            self._false_alarm()  # its own voice, or nothing: harder to fool from now on
            return None
        if not text or turn.cancelled.is_set():
            return None
        self.timing.transcribe = self.clock() - t
        self._say(THINKING, you=text)
        t = self.clock()
        try:
            reply = self.respond(text)
        except Exception:
            log.exception("The call couldn't answer")
            reply = Reply(["Sorry, something went wrong."])
        return self._speak_reply(turn, reply, t)

    def _speak_reply(self, turn: Turn, reply: Reply, began: float) -> dict | None:
        for sentence in reply.sentences:
            if turn.cancelled.is_set():
                return None
            sentence = str(sentence or "").strip()
            if not sentence:
                continue
            if not turn.spoke:
                turn.spoke = True
                self.timing.reply = self.clock() - began
                self.timing.to_voice = self.clock() - turn.ended
                self.echo.forget_recent()
                self._recent_hot.clear()
                self._heard.clear()
                self._late = 0
                self._speaking.set()
                self._say(SPEAKING, codoh=sentence, timing=self.timing.ms())
            else:
                self._say(SPEAKING, codoh_more=sentence)
            self._said.append(sentence)
            self.speak(sentence)
        return {"hang_up": reply.hang_up}

    # ----- talking over it -----

    def _cleaned(self, block: bytes) -> bytes:
        """The block without what the speakers played (its voice may still be in the room
        after it stopped: slow speakers, the room's echo)."""
        watch = self._watch()
        if watch is None:
            return block
        try:
            return watch.clean(block, self._arrival())
        except Exception:
            log.debug("The echo canceller failed", exc_info=True)
            return block

    def _own_words(self, text: str) -> bool:
        from abdoh_core.audio.echo_text import own_words

        return own_words(text, list(self._said))

    def _false_alarm(self) -> None:
        watch = self._watch()
        if watch is not None:
            log.info("Call: what cut in was its own voice, or nothing")
            try:
                watch.false_alarm()
            except Exception:
                log.debug("The echo watch failed", exc_info=True)

    def _barge(self, block: bytes, heard: list[bytes]) -> bool:
        """It's speaking. True when you cut in: it stops, and `heard` holds what you've said."""
        if not self.barge_in:
            return False
        watch = self._watch()
        if watch is not None:
            return self._barge_watched(watch, block, heard)
        hot = self._hot(block)
        self._recent_hot.append(hot)
        self._heard.append(block)
        del self._heard[: -(BARGE_PRE_BLOCKS + BARGE_BLOCKS[1])]
        if sum(self._recent_hot) < BARGE_BLOCKS[0]:
            return False
        log.info("Call: you talked over it, so it stopped (its echo here: %.0f)", self.echo.level)
        self._cancel()
        self.echo.forget_recent()
        heard.clear()
        heard.extend(self._heard)
        self._heard = []
        self._recent_hot.clear()
        if self.vad is not None:
            self.vad.reset()
        self._say(LISTENING, hearing=True, interrupted=True)
        return True

    def _barge_watched(self, watch, block: bytes, heard: list[bytes]) -> bool:
        """Talking over it, heard as Abdoh hears it: the microphone without its voice."""
        try:
            fired = watch.feed(block, self._arrival())
        except Exception:
            log.debug("The echo watch failed", exc_info=True)
            return False
        if not fired:
            return False
        log.info("Call: you talked over it, so it stopped (heard on the %s mic)", watch.heard_on)
        before = watch.pre_roll()  # your first words, from a little before you were heard
        self._cancel()
        heard.clear()
        if before:
            heard.append(before)
        self._heard = []
        self._recent_hot.clear()
        if self.vad is not None:
            self.vad.reset()
        self._say(LISTENING, hearing=True, interrupted=True)
        return True

    def _cancel(self) -> None:
        """Stop the answer on its way. One still thinking says nothing when it's done."""
        turn, self._now = self._now, None
        if turn is not None:
            turn.cancelled.set()
            self._quiet_since = self.clock()
        speaking = self._speaking.is_set()
        self._speaking.clear()
        try:
            self.stop_speaking()
        except Exception:
            log.debug("Couldn't stop the voice", exc_info=True)
        if speaking and turn is not None and turn.thread is not None:
            turn.thread.join(timeout=1.5)
