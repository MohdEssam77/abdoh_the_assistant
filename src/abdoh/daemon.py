"""The main loop: wake → record → transcribe → route → speak, with error recovery.

Also serves requests from the UI (typed text, pause, set key, ...) on a second thread.
"""

import functools
import logging
import math
import random
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import fields
from datetime import date, datetime, timedelta
from pathlib import Path

from abdoh import system_skills
from abdoh.audio.listener import ANSWER_WAIT_SECONDS, listen_for_request, speech_detector
from abdoh.audio.mic import BYTES_PER_SECOND, MicrophoneError
from abdoh.audio.recorder import LONG_PAUSE_SECONDS, record_until_silence
from abdoh.audio.wakeword import NoWakeWord, WakeWordEngine
from abdoh.browser.leave import leave
from abdoh.config import ClaudeConfig, Config, save_api_key
from abdoh.events import Bus
from abdoh.router import CLEAR_WAKE, OVER_REPLY, Router
from abdoh.speech.earcons import Earcons
from abdoh.speech.tts import Speaker
from abdoh.system_skills import Done, Failed, Question
from abdoh_core.text import utf8

log = logging.getLogger(__name__)

MIC_RETRY_SECONDS = 5.0
# No microphone after this many tries: only now and then, as Windows tells when one is plugged in.
MIC_TRIES = 12
MIC_REST_SECONDS = 60.0
# An error while listening that comes back at once is tried again after a growing wait.
LISTEN_AGAIN_SECONDS = 5.0
LISTEN_WAIT_MOST = 30.0
JUDGE_SECONDS = 6.0  # the loose yes: how long the quick AI may take to judge an answer
# A device change waits this long for Abdoh's voice to finish before devices are read again.
RELOAD_WAIT_SECONDS = 30.0
# Housekeeping (see _housekeeping_tick): how often it looks, how often the speech model is
# warmed while idle, and how often old unclear clips are deleted.
HOUSEKEEPING_SECONDS = 30.0
# Used this lately, Abdoh tries now and then whether your first AI's limit was lifted early.
AI_BACK_USED_SECONDS = 2 * 3600.0
WARM_EVERY_SECONDS = 240.0
PRUNE_EVERY_SECONDS = 3600.0
SORRY = "Sorry, something went wrong."
# A mode's button on the phone found apps already open (story 194): Abdoh calls the phone (its
# app is in front) or asks in a notification, and opens them as usual after this long unheard.
OPEN_WAIT_SECONDS = 120.0
CALL_RING_SECONDS = 30
CALL_WAIT_SECONDS = 45.0  # no word from the phone about the call: missed
NO_ANSWER_OPENED = "No answer, so I opened {apps} as usual."
PHONE_PORT_TAKEN = (
    "The phone page couldn't start: port {port} is taken by another program. Choose another "
    "port in Settings → Phone."
)
# After the hotkey, nothing louder than this came from the mic (of 32768): it's muted or
# turned right down. Speech is usually in the thousands.
QUIET_MIC_PEAK = 100
# Teaching it your voice: louder than QUIET_MIC_PEAK but below this, the mic works but was too
# quiet to be taken for speech (far away, or turned down in Windows).
LOW_MIC_PEAK = 500


def how_quiet(loudest: int) -> str:
    """ "silent" (muted, or Windows doesn't let apps use the mic), "low", or "" (loud enough:
    it just wasn't speech)."""
    return "silent" if loudest < QUIET_MIC_PEAK else "low" if loudest < LOW_MIC_PEAK else ""


MIC_TOO_QUIET = "I didn't hear anything. Your microphone may be muted or turned down."
SAMPLE = "Hi, I'm Abdoh. This is how I sound."
# Settings' Test button next to each language's voice says that language's sample.
SAMPLES = {
    "en": SAMPLE,
    "de": "Hallo, ich bin Abdoh. So klinge ich.",
    "ar": "مرحبا، أنا عبده. هكذا يبدو صوتي.",
}
# When Claude hasn't said anything after this long, Abdoh says it's still on it.
FILLER_SECONDS = 3.5
FILLERS = ("One moment.", "Let me think.", "Working on it.", "Just a second.")
NO_VOICE = (
    "I answered in {language}, but Windows has no {language} voice to read it. Add one in "
    "Windows Settings, under Time & language, Speech."
)
# While you dictate to Codoh, the text so far is brought up to date this often (seconds).
DICTATION_TICK = 0.45
# After Abdoh heard you talk over it: how long to wait for the words to start.
INTERRUPTION_WAIT_SECONDS = 1.0
# A word or two said this soon after your request, before any of the answer: you were still
# saying what you wanted ("... in Berlin"), not someone else in the room.
CONTINUE_SECONDS = 3.0
# Continuation merges at most once: a long video or background conversation must never
# snowball into endlessly growing bubbles. A long request takes its continuation only when it
# follows straight on (within CONTINUE_SECONDS): you paused for breath, you weren't done.
MAX_CONTINUE_CHARS = 140
MAX_CONTINUE_MERGES = 1
# Shown (never said) after "stop listening".
STOPPED_LISTENING = "Paused listening. Say “Abdoh, start listening” when you need me."
# Why Abdoh can't hear you over its own voice (shown in the settings).
NO_ECHO_CANCELLER = "the echo canceller couldn't be loaded"
NO_SPEAKER_TAP = "Abdoh can't hear what your speakers play"
# Why voice input is off (shown as the status; the details are in the log).
SPEECH_MODEL_FAILED = "the speech recognition model couldn't be loaded"


# After the phone asked for one of these, it gets a picture of the screen where that app is,
# and the screen live, once it has opened (seconds) or settled after moving.
PHONE_SETTLE = {"open_app": 2.5, "open_url": 2.5, "play_youtube": 2.5, "focus_app": 1.0,
                "window": 1.0}  # fmt: skip
PHONE_SHOT_SECONDS = 2.5  # (kept for older callers: an opening's wait)
# How often it's looked up whether another app records (a call), while listening freely.
CALL_CHECK_SECONDS = 2.0
# What was kept for after a call is said once no app has recorded for this long.
CALL_OVER_SECONDS = 5.0
AFTER_CALL = "While you were in a call, {n} things came up. They're in the chat."
# What Claude's action is called in "Done: ...", where its own words would read badly.
DONE_WORDS = {"board_pdf": "saving the board as a PDF", "layout": "arranged the window"}
# The window was asked to save the board and didn't answer in this long (the save itself takes
# a few seconds: drawings, then Edge).
BOARD_PDF_SECONDS = 90.0  # Abdoh's AI names it first (up to 15 s), then Edge prints (60 s seen)
BOARD_PDF_SILENT = (
    "Saving the board is taking long. If no PDF comes, try the Save as PDF button on the Act "
    "as page."
)
BOARD_PDF_SILENT_PHONE = (
    "The PDF is taking longer than usual. It comes here if the computer manages to make it."
)


# Notices (say_later): said within this long, else left out; looked at this often.
LATER_SECONDS = 600.0
STREAM_POLL_SECONDS = 0.2  # how often a reply's speaking looks whether it should go on alone
CLOSE_WAIT_SECONDS = 1.5  # waiting for a stopped reply's AI to let go (it goes on alone then)
GOES_ON = "This takes a while, so I'll keep working on it and tell you when it's done."
NO_ANSWER = "the AI gave no answer. Try again, or pick another model in Settings, AI."
LATER_POLL_SECONDS = 0.2
LATER_GAP_SECONDS = 1.0  # ... and not straight after Abdoh's last words


def _still_true(check: Callable[[], bool]) -> bool:
    try:
        return bool(check())
    except Exception:
        log.debug("Couldn't check a notice", exc_info=True)
        return False


def _app_of(kind: str, arg: str) -> str:
    """The app a phone request opened or moved ("WhatsApp"), or "" for the window in front."""
    arg = " ".join(str(arg or "").split())
    if kind in ("open_app", "focus_app"):
        return arg
    if kind == "window" and " to " in arg:
        app = arg.split(" to ", 1)[0].strip()
        return "" if app.lower() in ("this", "it", "current", "the window") else app
    return ""


def _phone_id(phone) -> str:
    """Which phone a board PDF is for: its id, or "" (the one whose request it is)."""
    return phone if isinstance(phone, str) else ""


def _keep_last(text: str, most: int) -> str:
    """The newest `most` characters of `text`, from a line's start."""
    if len(text) <= most:
        return text
    cut = text[-most:]
    return cut[cut.find("\n") + 1 :] if "\n" in cut else cut


def _folder_in(notes: str) -> str:
    """A whole folder named in a routine's notes ("put it in D:\\Uni\\ML"), or ""."""
    import re

    found = re.search(r"(?:[A-Za-z]:[\\/]|~[\\/])[^\n\"'<>|?*]*", str(notes or ""))
    return found.group(0).strip().rstrip(".,;:") if found else ""


def _what_was_done(actions: list[tuple[str, str]]) -> str:
    """For the window, when Claude did something without a word: "Done: open app Spotify."."""
    from abdoh.codoh_bridge import done_words
    from abdoh.pages.words import done_words as page_words

    own = {"codoh": done_words, "page": page_words}
    parts = [
        own[kind](arg) if kind in own else DONE_WORDS.get(kind) or f"{kind.replace('_', ' ')} {arg}"
        for kind, arg in actions
    ]
    return "Done: " + "; ".join(dict.fromkeys(parts)) + "."  # three to-dos, one page: once


class Daemon:
    ALARM_SECONDS = 0.7
    # While Abdoh keeps listening (a role is on): this much speech in a row starts a recording
    # (a cough or a click is shorter), and not until Abdoh's own voice has died away.
    HEAR_ONSET_SECONDS = 0.3
    HEAR_AFTER_SPEAKING_SECONDS = 0.8
    # Hands-free Control Mode: faster onset and zero cooldown after silent turns.
    CONTROL_ONSET_SECONDS = 0.15
    CONTROL_SILENT_COOLDOWN = 0.0
    PRE_CAPTURE_MAX_AGE = 1.5
    WATCH_MIN_SECONDS = 1.0  # watching the screen: never look more often than this

    def __init__(
        self,
        cfg: Config,
        router: Router,
        speaker: Speaker,
        mic_factory: Callable[[], object] | None,
        engine: WakeWordEngine | None,
        transcriber,
        bus: Bus | None = None,
        mic_retry_seconds: float = MIC_RETRY_SECONDS,
        listen_error: str | None = None,
        earcons: Earcons | None = None,
        vad=None,
        voice_watch=None,
        ducker=None,
    ):
        self.cfg = cfg
        self.router = router
        system_skills.set_judge(self._judge_answer)  # a loose yes (story 322A)
        self.speaker = speaker
        self.mic_factory = mic_factory
        self.engine = engine
        self.transcriber = transcriber
        self.bus = bus or Bus(ui_attached=False)
        self.mic_retry_seconds = mic_retry_seconds
        self.listen_error = listen_error  # set when voice input couldn't be set up
        self.earcons = earcons or Earcons.silent()
        self.vad = vad  # SileroVad, or None to detect the end of speech by loudness
        self.voice_watch = voice_watch  # hears you talk over a reply (audio/bargein.py)
        self.ducker = ducker  # other apps go quieter while Abdoh listens (audio/ducking.py)
        # Speech recognition on the graphics card (audio/gpu_speech.py), set in create().
        self.gpu_speech = None
        self.model_switch = None  # the model chosen in Settings → Advanced (abdoh/models.py)
        self.modes = None  # abdoh.modes.engine.ModeEngine (see use_modes)
        self.acting = None  # abdoh.roles.acting.Acting (see use_roles)
        # Other apps using the microphone now (a call); the real one is set in create()
        self._others_recording: Callable[[], list[str]] = list
        self._held: list = []  # the AIs that are answering (_hold)
        self._leaving: list = []  # ... of those, the ones that are closed after it
        self._held_lock = threading.Lock()
        self._reply_brain = None  # the one the last reply came from
        self._call_seen = (float("-inf"), False)  # when it was looked up, and the answer
        self._board_card = 0  # the board card the window last came up for
        self._chat_card = 0  # ... and the chat card (story 188)
        self._mails_shown = 0  # emails shown in the chat (story 189)
        from abdoh.brief import Brief

        self._brief = Brief(lambda: self.cfg.morning_brief, self.cfg.app_dir)  # story 190
        from abdoh.ahead import Ahead
        from abdoh.watching import Watching

        self.ahead = Ahead(  # what's ahead for you, for the AI
            self.cfg.app_dir, self._calendar_or_none, self._reminders_set,
            lambda: self.cfg.memory and self.cfg.think_ahead, pages=self._pages_ahead,
        )  # fmt: skip
        self.pages = self._make_pages()  # your pages (ABDOH_EPIC_29.md)
        self.watching = Watching(  # things Abdoh keeps an eye on (story 191)
            self.cfg.app_dir, self._check_watch, self._watch_turned_yes,
            on_change=lambda items: self.bus.emit("watching", items),
        )  # fmt: skip
        self.chat_apps, self.away = self._make_chat_apps()  # WhatsApp, Telegram (story 319)
        self._board_text = ""  # and what's on it
        self._board_cards: dict[int, str] = {}  # all of a board that stays (a role's, a phone's)
        self._board_day = date.today()  # ... which starts empty each day, as the phone's does
        self._turn_board: dict[int, str] = {}  # what this reply put on the board (card: text)
        self._pictures_asked: set[str] = set()  # the board's pictures being found or found
        self._pictures = None  # abdoh.pictures.Pictures, made when first needed
        self.chat = None  # today's chat, kept for after a restart (day_chat.py)
        self._summing = False  # the AI writes the summary of a finished day (_sum_up_days)
        self._sum_next: float | None = None  # not before
        self._sum_unclear: dict[date, int] = {}  # answers that were no summary
        self._last_ai_picture = None  # the latest picture made by AI (its copy), for save_picture
        self._watching = False  # the voice watch is following a reply
        self._watch_looks = None  # the watch (its generation) a look loop runs for
        self._floor = threading.Event()  # set: Abdoh may speak; clear: you have the floor
        self._floor.set()
        self._request = ""  # the request being answered
        self._answered = False  # ... and part of its answer was said
        self._merged_count = 0  # how many times this unanswered request was extended
        self._turn_uncertain_wake = False  # woke faintly: don't let ambient chatter snowball
        self._replace_you = False  # next _handle_text replaces the pending You bubble in-place
        self._next_request: str | None = None  # said over a reply: handle it next
        # You talked over Abdoh and your request comes next: paused music stays paused until it
        # is answered (it played for the moment between, 2026-12-21)
        self._your_turn = False
        self._codoh_talks = False  # Codoh is saying a notice with its own voice (hold_others)
        self._media_touched = False  # user asked Abdoh to control media: don't auto-resume it
        self._via_voice = False  # this request interrupted a reply
        self._via_speech = False  # ... was heard while Abdoh keeps listening (no wake word)
        self._for_call = False  # ... only because a wake-up call goes on (_only_for_the_call)
        self._hear_vad = None  # the speech detector for that (its own state)
        self._hearing = False  # ... and it's hearing now
        self._heard_for = 0.0  # seconds of speech in a row so far
        self._hear_from = 0.0  # not before this (time.monotonic): Abdoh's voice dies away
        # A lesson (see keeps_listening): the window is open, the board shows something, and
        # when you last talked with Abdoh.
        self._window_open = False
        self._window_focused: bool | None = None
        self._foreground_check: Callable[[], bool | None] | None = None
        self._board_shown = False
        self._last_exchange = float("-inf")
        self._talked_before = float("-inf")  # ... before what's being heard now
        self._listening_now = False  # ... so Abdoh keeps listening right now (as last told)
        self.stop_event = threading.Event()
        self.mic = None  # the open microphone
        self._reopen_mic = threading.Event()  # a new microphone was chosen
        self._listen_fails, self._listen_error = 0, ""  # the same one in a row
        self._listen_failed_at = float("-inf")
        self._mic_tries = 0  # in a row, without one that works
        self._mic_error = ""
        self.device_watch = None  # notices new microphones and speakers (audio/devices.py)
        # Reads Windows' devices again; False while a stream is open (reload_portaudio, set in
        # create(): tests never touch the real audio system).
        self.reload_devices: Callable[[], bool] = lambda: True
        self._devices_stale = False  # read the devices again before the mic opens next
        self._wake_heard = None  # how clearly the last wake word was heard (score, voice)
        self._warming = False  # the speech model is being warmed
        self._last_tick = self._last_warm = self._last_prune = None  # housekeeping
        self._interrupted = threading.Event()  # "stop speaking" for the current request
        self._listen_now = threading.Event()  # the hotkey was pressed
        self.hotkeys = None  # keys that work in every app (start_hotkeys)
        self._capture: dict | None = None  # a recording for your voice check (record_voice)
        self.voice_scorer = None  # makes the wake word model the voice check trains with
        self._via_hotkey = False
        self._awaiting_answer = False  # listen for one more thing next, without the wake word
        self._answer_wait = ANSWER_WAIT_SECONDS  # ... for this long
        self._soft_chime = False  # ... announced by a softer sound than the hotkey's
        self._spoke = False  # something was said aloud for the current request
        # Abdoh from your phone (abdoh/phone): the service while the Phone switch is on, and
        # whether the request being answered came from the phone (its reply goes there).
        self.phone = None
        self.phone_error = ""  # why the phone page couldn't start (its port is taken)
        self._phone_shot = None  # the picture of the screen the phone gets after opening
        self._phone_app = ""  # ... of where this app is (the latest opened or moved)
        self._phone_turn = False
        self._phone_asker = ""  # ... and which phone it is (its id): timers set now ring there
        self._open_call: dict | None = None  # Abdoh calls the phone about open apps (194)
        self.wake = None  # wake-up calls (wakeup_calls.WakeCalls), set in create()
        self.start_timer = _start_timer  # (seconds, what): tests run it themselves
        if hasattr(speaker, "on_missing_voice"):
            speaker.on_missing_voice = self._missing_voice
        if hasattr(speaker, "on_download"):
            speaker.on_download = self._voice_download
        if hasattr(speaker, "on_playing"):
            speaker.on_playing = self._voice_playing
        self._mic_name: str | None = None  # the microphone the voice watch knows the room by
        self._recording = False
        self._you_stopped = False  # the window, tray or hotkey stopped the current reply
        self._quiet_wake = False  # woken while paused: listen without a sound, for "start"
        self.paused = False
        self._mic_leased = False  # held by a sibling app (e.g. Codoh dictation) via IPC
        self._ipc_server = None
        self.voice_enabled = True
        self._woke = time.perf_counter()
        self._handle_lock = threading.Lock()
        # One voice at a time: a reply's sentences, a filler ("Just a second"), a notice.
        self._voice_lock = threading.RLock()
        self._said: deque[tuple[float, str]] = deque(maxlen=8)  # what Abdoh said lately
        # Notices said when Abdoh is free (say_later): (text, still true?, when queued, sound,
        # shown in the conversation already).
        self._later: deque[tuple[str, Callable[[], bool] | None, float, str, bool]] = deque()
        # ... and those that came in a call, shown but not said (speak_during_calls off).
        self._after_call: list[tuple[str, Callable[[], bool] | None]] = []
        self._later_event = threading.Event()
        self._later_thread: threading.Thread | None = None
        # Work going on in the background (abdoh/jobs.py, story 187); in a job's own thread,
        # _job_local.job is that job (its steps and board are its own).
        from abdoh.jobs import Jobs

        self.jobs = Jobs(on_change=lambda items: self.bus.emit("jobs", items))
        self._job_local = threading.local()
        self._detach_asked = ""
        router.on_background = self._background_asked
        router.on_stop_jobs = self.stop_jobs
        self._answer_window = False  # listening for an answer or an aside after a reply
        self._quiet_since = 0.0  # when Abdoh's voice last stopped (time.monotonic)
        self._sample_lock = threading.Lock()  # one voice sample at a time (Settings' Test)
        router.on_thinking = self._thinking
        router.quick = self.ask_quick  # "is that said to me?" (meant.py)
        router.on_activity = self._activity
        router.on_action = self._did
        router.say_now = self._say_now
        self._said_now: list[str] = []  # the command's "say" lines already said this turn
        self._say_thread: threading.Thread | None = None  # the latest one, being said
        router.on_show_screen = self._show_screen
        router.on_send_file = self._send_file
        router.on_save_picture = self._save_picture
        router.on_setting = self._claude_setting
        router.on_layout = self._claude_layout
        router.on_shortcut = self._claude_shortcut
        router.on_start = self._claude_start
        router.on_connector_form = self._connector_form  # "connect GitHub": its token form
        router.on_board = self._on_board
        router.on_mail_view = self._on_mail_view
        router.on_watch_for = self._watch_for
        router.pages = self.pages
        self._browser = None  # Abdoh's own browser (ABDOH_EPIC_16.md), made when first needed
        self._browser_paused = None  # a browser task waiting for the user's OK
        self._browser_job = None  # ... and its job
        self._opened_sites: set[str] = set()  # opened in Abdoh's window since it last closed
        router.on_browser = self._browser_action
        self._routines = None  # routines (standing orders), read when first needed
        self._notifier = None
        self._routines_thread = None
        self._held_back = None  # what the routines hold for the user's OK: `held_back`
        self._keep_alive_thread = None  # reading the sites that sign people out when unused
        router.on_routine = self._routine_action
        router.on_memory = self._memory_changed
        router.on_calendar = self.ahead.again  # read at the next look, in seconds
        router.on_self_edit = self._self_edited
        router.on_board_pdf = self._save_board  # the page prints it
        router.on_call = lambda: bool(self._others_recording())
        router.warn_watching = lambda: self.cfg.watching_in_calls == "warn" and router.on_call()
        router.board_titles = self._board_titles
        router.on_board_clear = self._clear_board
        router.on_watch = self._watch_changed  # watching the screen began or ended
        self._ink = None  # the overlay Abdoh draws on (abdoh/overlay), made when first needed
        router.on_draw = self._draw_on_screen  # ACTION draw (ABDOH_EPIC_20.md story 267)
        router.on_looked = self._looked_at_screen
        router.picture_note = self._picture_note
        # The mouse and keyboard (ABDOH_EPIC_21.md)
        from abdoh.claude.screen import capture_screen
        from abdoh.control import Controller

        self._hands = Controller()
        if getattr(router, "_capture", None) is capture_screen:
            router._capture = self._capture_screen
        router.on_control = self._control_step
        router.on_control_session = self._control_session
        router.on_control_settle = self._control_settle
        router.on_control_external = self._control_external
        router.control_stopped = lambda: self._hands.why if self._hands.stopped else ""
        router.on_control_mode = self._control_mode_changed
        router.control_elements = self._fresh_control_elements
        self._control_monitor: tuple[int, int, int, int] | None = None
        self._monitor_follow_gen = 0
        self._quiet_turn = False
        router.is_paused = lambda: self.paused  # "I'm back" resumes only then
        from abdoh.codoh_bridge import CodohBridge

        self.codoh_bridge = CodohBridge()
        router.codoh_bridge = self.codoh_bridge
        router.codoh_note = self._codoh_note  # what Codoh is doing when connected via IPC
        router.on_codoh = self._show_codoh
        router.add_builtin("show_window", ["show window", "open window"], self._show_window)
        router.add_builtin(
            "open_codoh",
            # speech recognition often writes Codoh as Kodo, Codo or Kudo
            [
                "open codoh",
                "show codoh",
                "open the coding assistant",
                "codoh",
                "open kodo",
                "show kodo",
                "open codo",
                "open kudo",
            ],  # fmt: skip
            self._open_codoh,
        )
        router.find_phone = self.find_phone  # ACTION phone: ring | locate | find
        router.add_builtin("find_phone", ["find my phone", "where did i leave my phone"],
                           lambda: self.find_phone("find"))  # fmt: skip
        router.add_builtin("ring_phone", ["ring my phone", "make my phone ring"],
                           lambda: self.find_phone("ring"))  # fmt: skip
        router.add_builtin("where_phone", ["where is my phone", "wheres my phone",
                                           "locate my phone"],
                           lambda: self.find_phone("locate"))  # fmt: skip
        router.add_builtin("stop_listening", ["stop listening"], self._stop_listening)
        router.add_builtin("pause_listening", [], self._pause_listening)  # after a yes
        router.add_builtin("start_listening", ["start listening"], self._start_listening)
        router.add_builtin(
            "reload_commands", ["reload commands", "reload my commands"], self._reload_commands
        )

    # ----- state -----

    def stop(self) -> None:
        self.stop_event.set()
        if self.chat is not None:
            self.chat.close()  # first: what follows may take a while
        self._reopen_mic.set()  # it may be waiting for a microphone
        if self.gpu_speech is not None:
            self.gpu_speech.stop()  # a download continues next time
        if self.model_switch is not None:
            self.model_switch.stop()
        self._unduck()
        tap = getattr(self.voice_watch, "tap", None)
        if tap is not None:
            tap.stop()
        with self._held_lock:
            leaving, self._leaving = self._leaving, []
        for brain in [self.router.brain, *leaving]:
            if brain is not None:
                brain.close()
        self._phone_off()
        self._stop_ipc()
        self._close_browser()
        if self._hands.active:
            self._hands.stop("quit")
        if self._ink is not None:
            self._ink.close()
        if "starts" in self.__dict__:
            self.starts.stop()

    # ----- drawing on the screen (abdoh/overlay, ABDOH_EPIC_20.md) -----

    def _overlay(self):
        if self._ink is None:
            from abdoh.overlay import Overlay

            self._ink = Overlay(life=float(self.cfg.ink_seconds))
        self._ink.on_done = self._mark_done
        self._ink.on_cleared = self._marks_cleared
        return self._ink

    def _mark_done(self, mark) -> None:
        """You clicked where Abdoh marked (story 270): while watching, the next picture says so;
        after a look, Abdoh looks again and shows the next step. (The overlay's thread: no
        waiting here.)"""
        if mark.id in getattr(self, "_shown", ()):
            return  # Settings' "Show me": no AI to ask for a next step
        if self._hands.active:
            return  # Abdoh's own click
        label = mark.label or (f"step {mark.step}" if mark.step else "")
        watch = getattr(self.router, "watch", None)
        if self.router.watching and watch is not None:
            watch.clicked(label)
            return
        threading.Thread(
            target=self._next_step, args=(label,), name="abdoh-next-step", daemon=True
        ).start()

    def _next_step(self, label: str) -> None:
        """The screen again once what the click opened is drawn, and what the AI says next."""
        from abdoh import watch as watching
        from abdoh.claude.screen import capture_screen, front_window

        watching.wait_still()
        if self.paused or self._watch_busy():
            return  # you're talking: that comes first
        try:
            window = front_window()
            image = capture_screen()
        except Exception as e:  # locked, ...
            log.warning("Couldn't look at the screen for the next step: %s", e)
            return
        self._speak_about_screen(
            lambda: self.router.step_done(
                image, label, getattr(window, "title", ""), getattr(window, "program", "")
            )
        )

    def _marks_cleared(self) -> None:
        """Esc twice (story 270): the marks went; Abdoh stops talking and watching."""
        if time.monotonic() - self._hands.escape_sent_at < 1.0:
            return  # Abdoh pressed Esc itself
        log.info("Esc twice: the screen's marks cleared, Abdoh stops")
        if self._hands.active:
            self._hands.stop("esc")
        if self._handle_lock.locked():
            self.stop_speaking()
        if self.router.watching:
            self.router.end_watch()
        if getattr(self.router, "control_mode", False):
            self.router.end_control_mode()

    def _draw_on_screen(self, arg: str, first: bool) -> None:
        """ACTION draw: the AI's mark on the picture it saw, put on that screen. A reply's first
        mark takes the last reply's away."""
        from abdoh.claude.screen import last_seen
        from abdoh.overlay.marks import DrawError, parse

        if not self.cfg.draw_on_screen:
            return
        seen = last_seen()
        if seen is None:
            log.info("Asked to draw before any look at the screen: %s", arg)
            return
        norm = getattr(self, "_last_picture_norm", False)
        to_screen = seen.to_screen_norm if norm else seen.to_screen
        scale = seen.monitor[2] / (1000 if norm else max(1, seen.size[0]))
        try:
            snap = getattr(self, "_elements", None)
            marks = parse(arg, to_screen, self._element_box, scale, snap)
        except DrawError as e:
            log.info("Couldn't draw %r: %s", arg, e)
            return
        if marks is None:
            self._overlay().clear()
            log.info("Cleared the screen's marks")
            return
        self._put_marks(marks, first)
        log.info("Drawing on the screen: %s", arg)

    def _put_marks(self, marks: list, first: bool) -> list:
        """Marks in your ink colour, for as long as you chose; a pointer flies from the mouse."""
        from abdoh.claude.screen import mouse_point
        from abdoh.overlay.ink import COLORS, INK

        ink = COLORS.get(str(self.cfg.ink_color).lower(), INK)
        mouse = mouse_point()
        for mark in marks:
            mark.life = float(self.cfg.ink_seconds)
            if mark.color == INK:
                mark.color = ink
            if mark.kind == "point" and mouse is not None:
                mark.start = mouse  # the pointer flies from where the mouse is
        return self._overlay().draw(marks, replace=first)

    # Settings -> "Show me" (story 271): what drawing looks like, on a screen 1000 x 1000.
    SHOW_ME = (
        "text 90,140 | This is how Abdoh shows you things",
        "green underline 90,196 268,196",
        "circle 260,470 70 | What it means",
        "arrow 360,700 590,520 | Look here",
        "point 640,450 | Where to click",
        "step 1 820,640 | Then this",
        "text 90,860 | Esc twice clears it",
    )

    def show_drawing(self) -> bool:
        """Settings -> Show me (story 271): a few marks on the screen you're using, so you see
        what Abdoh's drawing looks like (no AI involved). False if there's no screen to show."""
        from abdoh.claude.screen import grab_place
        from abdoh.overlay.marks import parse

        place = grab_place()
        if place is None:
            return False
        left, top, width, height = place

        def to_screen(x: float, y: float) -> tuple[int, int]:
            return round(left + x * width / 1000), round(top + y * height / 1000)

        marks = [m for line in self.SHOW_ME for m in parse(line, to_screen, scale=width / 1000)]
        drawn = self._put_marks(marks, True)
        self._shown = {mark.id for mark in drawn}  # a click on these isn't a lesson's step
        return True

    def _element_box(self, number: int):
        """Element `number` of the last picture's list (story 268), on the screen."""
        elements = getattr(self, "_elements", None)
        return elements.box(number) if elements is not None else None

    def _fresh_control_elements(self):
        """Return freshly collected UIA elements if a speculative Control Mode capture just
        finished (within PRE_CAPTURE_MAX_AGE), without blocking for an unrelated capture."""
        from abdoh.claude.screen import last_seen
        from abdoh.overlay import elements

        pre = getattr(self, "_pre_capture", None)
        if pre is not None and time.monotonic() - pre[0] <= self.PRE_CAPTURE_MAX_AGE:
            try:
                pre[1].result(timeout=0.35)
            except Exception:
                pass
        seen = last_seen()
        if seen is None or time.monotonic() - seen.at > self.PRE_CAPTURE_MAX_AGE:
            return None
        job = getattr(self, "_elements_job", None)
        if job is not None:
            self._elements_job = None
            self._elements = elements.collect(job, seen.monitor)
        return getattr(self, "_elements", None)

    def _looked_at_screen(self) -> None:
        """A picture of the screen was just taken: a band of light goes down that screen (not
        while watching or controlling: its edge glows instead), and the things you can click on it
        are read (story 268) while the picture goes on its way."""
        from abdoh.claude.screen import foreground_center, front_window, last_seen, mouse_point
        from abdoh.overlay import elements

        seen = last_seen()
        if seen is None or not self._sees_elements():
            return
        left, top, width, height = seen.monitor

        def on_seen(pt) -> bool:
            return pt is not None and left <= pt[0] < left + width and top <= pt[1] < top + height

        mouse = mouse_point()
        fg = foreground_center()
        fw = front_window().center
        pinned = self._pinned_control_point()
        if pinned is not None and on_seen(pinned):
            candidates = (mouse, pinned, fg, fw)
        else:
            candidates = (fg, fw, mouse) if self._hands.active else (mouse, fg, fw)
        target = next((p for p in candidates if on_seen(p)), None) or (
            left + width // 2,
            top + height // 2,
        )
        # Reuse a UIA read already started in parallel by _capture_screen() if it targeted this
        # same monitor; otherwise start a fresh one now.
        pre_target = getattr(self, "_elements_target", None)
        if getattr(self, "_elements_job", None) is None or not on_seen(pre_target):
            self._elements_job = elements.begin(target)
        self._elements_target = None
        if not self.cfg.draw_on_screen:
            return
        controlling = self._hands.active or getattr(self.router, "control_mode", False)
        if controlling or self.router.watching:
            self._overlay().watching(seen.monitor)  # edge glow follows the active monitor
        else:
            self._overlay().looked(seen.monitor)

    def _sees_elements(self) -> bool:
        """The things you can click go with each picture: for drawing, or for the mouse."""
        claude = self.cfg.claude
        return bool(self.cfg.draw_on_screen or (claude.allow_control and claude.allow_screen))

    # ----- the mouse and keyboard (abdoh/control, ABDOH_EPIC_21.md) -----

    SNAP = 18  # px: a click this close to a button lands on it

    def _on_control_speech_end(self) -> None:
        """Speech just ended in Control Mode: speculatively capture the screen + start UIA in
        parallel while STT runs so both are ready the instant transcription finishes."""
        if not self._control_mode_on():
            return
        from concurrent.futures import Future

        fut: Future = Future()
        self._pre_capture = (time.monotonic(), fut)

        def grab_now() -> None:
            try:
                fut.set_result(self._capture_screen_fresh())
            except Exception as exc:
                fut.set_exception(exc)

        threading.Thread(target=grab_now, name="abdoh-pre-capture", daemon=True).start()

    def _pinned_control_point(self) -> tuple[int, int] | None:
        """Target point on a monitor explicitly selected via `ACTION do: screen` / `focus` during
        an active control run, so follow-up screenshots and UIA stay on that monitor even if the
        previous foreground window lives on another screen."""
        rect = getattr(self, "_control_monitor", None)
        if not self._hands.active or rect is None:
            return None
        from abdoh.claude.screen import mouse_point

        left, top, width, height = rect
        mouse = mouse_point()
        if mouse is not None and left <= mouse[0] < left + width and top <= mouse[1] < top + height:
            return mouse
        return left + width // 2, top + height // 2

    def _control_external(self, kind: str, before: bool) -> None:
        """Guard synthetic Win32 input from non-`do` actions (window/focus_app/open_app) during
        an active control run so `user_moved()` never mistakes them for the user taking over."""
        if not self._hands.active:
            return
        if before:
            self._hands.busy = True
            return
        self._hands.mark_own_input()
        self._hands.busy = False
        if kind in ("window", "focus_app", "open_app"):
            self._control_monitor = None
            self._pre_capture = None
            self._elements_job = None
            self._elements_target = None

    def _resolve_monitor(self, target: str) -> tuple[tuple[int, int, int, int], str] | None:
        """Resolve a monitor name/number/spatial position ('2', 'middle', 'left', 'TV', 'next')
        to its physical `(left, top, width, height)` rect and readable label."""
        from abdoh.claude.screen import grab_place, last_seen
        from abdoh.displays import resolve_display

        displays = self._workspace_displays()
        if not displays:
            return None
        seen = last_seen()
        current_rect = (
            getattr(self, "_control_monitor", None)
            or (seen.monitor if seen is not None else None)
            or grab_place()
        )
        found = resolve_display(displays, target, current_rect)
        if found is None or found.rect is None:
            return None
        label = (
            f"screen {found.number} ({found.label})"
            if found.label and found.label.lower() != f"monitor {found.number}"
            else f"screen {found.number}"
        )
        return found.rect, label

    def _switch_active_monitor(
        self, rect: tuple[int, int, int, int], point: tuple[int, int]
    ) -> None:
        """Update active monitor tracking, invalidate stale captures, and move the overlay glow."""
        from abdoh.claude.screen import set_active_point

        self._control_monitor = rect
        set_active_point(point)
        self._pre_capture = None
        self._elements_job = None
        self._elements_target = None
        if self.cfg.draw_on_screen:
            self._overlay().watching(rect)

    def _capture_screen_fresh(self) -> bytes:
        from abdoh.claude.screen import capture_screen, foreground_center, front_window, mouse_point
        from abdoh.overlay import elements

        pinned = self._pinned_control_point()
        if pinned is not None:
            if self._sees_elements():
                try:
                    self._elements_job = elements.begin(pinned)
                    self._elements_target = pinned
                except Exception:
                    pass
            return capture_screen(point=pinned)
        if self._sees_elements():
            try:
                mouse = mouse_point()
                fg = foreground_center()
                fw = front_window().center
                candidates = (fg, fw, mouse) if self._hands.active else (mouse, fg, fw)
                target = next((p for p in candidates if p is not None), None)
                if target is not None:
                    self._elements_job = elements.begin(target)
                    self._elements_target = target
            except Exception:
                pass
        return capture_screen(which="window" if self._hands.active else "active")

    def _capture_screen(self) -> bytes:
        """During mouse/keyboard control, capture the front window's monitor so the picture
        always matches the UI Automation element list (even across multiple monitors). Reuses
        a fresh speculative capture started in parallel with STT when available."""
        pre, self._pre_capture = getattr(self, "_pre_capture", None), None
        if pre is not None:
            started_at, fut = pre
            if time.monotonic() - started_at <= self.PRE_CAPTURE_MAX_AGE:
                try:
                    return fut.result(timeout=2.0)
                except Exception:
                    log.debug("Speculative screen capture failed; capturing fresh", exc_info=True)
        return self._capture_screen_fresh()

    def _control_step(self, arg: str, confirmed: bool):
        """ACTION do: one step, now. Asks first (an Outcome "ask") when it would send,
        delete, pay or install and you didn't just say yes."""
        from abdoh.claude.screen import front_window, last_seen
        from abdoh.control import Outcome, risky
        from abdoh.control.steps import Step, StepError, parse

        seen = last_seen()
        norm = getattr(self, "_last_picture_norm", False)
        to_screen = (seen.to_screen_norm if norm else seen.to_screen) if seen else None
        try:
            step = parse(arg, to_screen, self._element_box)
        except StepError as e:
            log.info("Couldn't do %r: %s", arg, e)
            return Outcome("error", str(e))
        if step.verb == "screen":
            resolved = self._resolve_monitor(step.text)
            if resolved is None:
                return Outcome("error", f"I couldn't find screen '{step.text}'.")
            rect, label = resolved
            cx, cy = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
            outcome = self._hands.run(Step("move", (cx, cy), label=label))
            if outcome.kind == "done":
                self._switch_active_monitor(rect, (cx, cy))
                log.info("Did: moved mouse to %s (%d,%d)", label, cx, cy)
                return Outcome("done", f"moved the mouse to {label}")
            return outcome
        if step.verb == "focus":
            return self._control_focus(step.text)
        elements = getattr(self, "_elements", None)
        name = ""
        if elements is not None and step.point is not None:
            hit = elements.get(step.element) if step.element else None
            if hit is None:
                hit = elements.at(step.point, reach=self.SNAP)
                if hit is not None and step.verb in ("click", "type"):
                    x0, y0, x1, y1 = hit.box
                    x, y = step.point
                    if not (x0 <= x <= x1 and y0 <= y <= y1):  # a near miss lands on it
                        step.point = hit.center
            name = hit.name if hit is not None else ""
        program = front_window().program if step.verb in ("keys", "type") else ""
        if not confirmed:
            what = risky(step, name, program)
            if what:
                log.info("Asking first before: %s", what)
                return Outcome("ask", what)
        outcome = self._hands.run(step, program=program)
        if outcome.kind == "done":
            log.info("Did: %s", outcome.text)
            if step.point is not None and step.verb in ("click", "type", "drag"):
                self._tap(step.point)
        return outcome

    def _control_focus(self, app_name: str):
        """Focus an open application window, move the mouse onto it, and follow its monitor."""
        from abdoh.commands.actions import ActionError
        from abdoh.control import Outcome
        from abdoh.control.steps import Step
        from abdoh.displays import _display_for_rect

        if self._hands.stopped:
            return Outcome("stopped", self._hands.why)
        if self._hands.user_moved():
            self._hands.stop("you")
            return Outcome("stopped", "you")
        computer = getattr(self.router, "computer", None)
        if computer is None:
            return Outcome("error", f"I couldn't focus {app_name}.")
        self._hands.busy = True
        try:
            computer.focus_app(app_name)
        except ActionError as e:
            return Outcome("error", str(e))
        finally:
            self._hands.mark_own_input()
            self._hands.busy = False
        # Move the mouse onto the focused window so the pointer and active monitor match it.
        try:
            system = computer._on_system()
            query = "Abdoh" if computer.is_abdoh(app_name) else app_name
            wins = system.app_windows(query, own=True)
            if wins:
                wrect = system.window_rect(wins[0][0])
                wx, wy = wrect[0] + wrect[2] // 2, wrect[1] + wrect[3] // 2
                displays = self._workspace_displays()
                owner = _display_for_rect(wrect, displays) if displays else None
                mon_rect = owner.rect if owner is not None and owner.rect else wrect
                left, top, width, height = mon_rect
                if width > 0 and height > 0:
                    wx = max(left + 10, min(left + width - 10, wx))
                    wy = max(top + 10, min(top + height - 10, wy))
                outcome = self._hands.run(Step("move", (wx, wy), label=app_name))
                if outcome.kind != "done":
                    return outcome
                self._switch_active_monitor(mon_rect, (wx, wy))
        except Exception:
            log.debug("Focused %s but couldn't move mouse to its window", app_name, exc_info=True)
        log.info("Did: focused %s", app_name)
        return Outcome("done", f"focused {app_name}")

    def _tap(self, point) -> None:
        """A ring where Abdoh clicked: you see what it did, at no cost."""
        if not self.cfg.draw_on_screen:
            return
        from abdoh.overlay.ink import COLORS, INK, Mark

        try:
            ink = COLORS.get(str(self.cfg.ink_color).lower(), INK)
            self._overlay().draw([Mark("tap", [tuple(point)], color=ink, life=0.55)])
        except Exception:
            log.debug("Couldn't show the click", exc_info=True)

    def _control_session(self, on: bool) -> None:
        """Abdoh takes the mouse and keyboard (the screen's edge glows), or lets go. While it has
        them, touching them yourself or pressing Esc twice stops it. Asked from the phone, the
        phone shows the screen live ("follow": it moves to another screen with Abdoh)."""
        hands = self._hands
        if on:
            if hands.active:
                return
            hands.start()
            self.bus.emit("ai_control", True)
            if self._phone_turn:  # asked from the phone (on a call too): it watches, live
                log.info("Showing the phone the screen live while Abdoh uses it")
                self.bus.emit("phone_live", {"screen": "follow"})
            if self.cfg.draw_on_screen:
                from abdoh.claude.screen import grab_place, last_seen

                seen = last_seen()
                rect = seen.monitor if seen is not None else grab_place()
                if rect is not None:
                    self._overlay().watching(rect)
            threading.Thread(target=self._your_mouse_wins, name="abdoh-hands", daemon=True).start()
            return
        if not hands.active:
            return
        self._control_monitor = None
        hands.end()
        self.bus.emit("ai_control", False)
        keep_glow = self.router.watching or getattr(self.router, "control_mode", False)
        if self._ink is not None and not keep_glow:
            self._ink.watching(None)

    def _control_mode_on(self) -> bool:
        return bool(getattr(self.router, "control_mode", False)) and not self.paused

    def _control_mode_changed(self, on: bool) -> None:
        """Live hands-free Control Mode began or ended: update UI, listening, and monitor glow."""
        self.bus.emit("control_mode", bool(on))
        if self.cfg.draw_on_screen and (self._ink is not None or on):
            from abdoh.claude.screen import grab_place

            keep = on or self.router.watching or self._hands.active
            self._overlay().watching(grab_place() if keep else None)
        if on:
            self._start_monitor_follow()
        self._show_listening()

    def _start_monitor_follow(self) -> None:
        """Keep the overlay edge glow smoothly following whichever monitor you're using while
        Watch Mode or Control Mode is active (zero AI calls)."""
        self._monitor_follow_gen += 1
        gen = self._monitor_follow_gen
        threading.Thread(
            target=self._monitor_follow_loop,
            args=(gen,),
            name="abdoh-monitor-follow",
            daemon=True,
        ).start()

    def _monitor_follow_loop(self, gen: int) -> None:
        from abdoh.claude.screen import grab_place

        last_rect = None
        while not self.stop_event.wait(0.25):
            if self._monitor_follow_gen != gen:
                return
            watching = self._watch_on()
            controlling = self._control_mode_on()
            if not watching and not controlling:
                return
            if controlling:
                if self.paused:
                    self.router.end_control_mode()
                    return
                limit = float(self.cfg.watch_minutes) * 60
                quiet_for = getattr(self.router, "control_quiet_for", lambda: 0.0)()
                if limit > 0 and quiet_for > limit:
                    log.info("Control mode timed out after quiet minutes")
                    self.router.end_control_mode()
                    return
            if self.cfg.draw_on_screen and not self._hands.active:
                rect = grab_place()
                if rect is not None and rect != last_rect:
                    last_rect = rect
                    self._overlay().watching(rect)

    def _your_mouse_wins(self) -> None:
        hands = self._hands
        prev_esc = hands.escape_pressed()
        last_esc = -1e9
        while hands.active and not hands.stopped and not self.stop_event.is_set():
            esc = hands.escape_pressed()
            now = time.monotonic()
            if esc and not prev_esc and now - hands.escape_sent_at >= 1.0:
                if now - last_esc < 0.6:
                    hands.stop("esc")
                    self._interrupted.set()
                    self.speaker.stop()
                    return
                last_esc = now
            prev_esc = esc
            if hands.user_moved():
                hands.stop("you")
                self._interrupted.set()  # what it was saying stops too
                self.speaker.stop()
                return
            time.sleep(0.03)

    def _control_settle(self) -> None:
        """Until the screen is still after the last steps (what they opened, drawn)."""
        from abdoh import watch as watching
        from abdoh.claude import screen

        active = self._hands.active
        pinned = self._pinned_control_point()
        sketch_fn = (
            (lambda: screen.sketch(point=pinned))
            if pinned is not None
            else ((lambda: screen.sketch(which="window")) if active else None)
        )
        watching.wait_still(
            timeout=1.5,
            sketch=sketch_fn,
            settle=0.10,
            poll=0.03,
            stop=self._hands.stop_event if active else self._interrupted,
        )

    def _uses_norm_coords(self) -> bool:
        """Gemini vision models natively ground points/boxes on a 0..1000 grid rather than raw
        image pixels; matching their native coordinate space prevents left/vertical drift."""
        brain = getattr(self.router, "brain", None)
        active = getattr(brain, "current", None) or brain
        ai = getattr(active, "ai", None)
        if callable(ai) and ai() == "Gemini":
            return True
        model = str(getattr(active, "model", "") or "").lower()
        return "gemini" in model

    def _workspace_displays(self) -> list:
        """Active displays (using Abdoh's Displays registry when available, else screen rects)."""
        from abdoh.displays import Display

        computer = getattr(self.router, "computer", None)
        displays = getattr(computer, "displays", None)
        if displays is not None:
            try:
                found = [d for d in displays.all() if d.active and d.rect]
                if found:
                    return found
            except Exception:
                log.debug("Couldn't read displays for workspace note", exc_info=True)
        from abdoh.claude.screen import active_monitors

        rects = active_monitors()
        return [
            Display(
                id=f"mon-{i + 1}",
                name=f"Monitor {i + 1}",
                internal=False,
                active=True,
                primary=(r[0] == 0 and r[1] == 0),
                rect=r,
                number=i + 1,
            )
            for i, r in enumerate(rects)
        ]

    def _workspace_note(self, seen_monitor: tuple[int, int, int, int] | None) -> str:
        """Multi-monitor layout + open windows per monitor for the AI."""
        from abdoh.displays import format_workspace

        try:
            active = self._workspace_displays()
            if not active:
                return ""
            computer = getattr(self.router, "computer", None)
            windows = []
            if computer is not None:
                system = getattr(computer, "_system", None)
                if system is None:
                    try:
                        system = computer._on_system()
                    except Exception:
                        system = None
                reader = getattr(system, "open_windows", None) if system is not None else None
                if callable(reader):
                    windows = reader() or []
            return format_workspace(active, windows, seen_monitor)
        except Exception:
            log.debug("Couldn't build workspace note", exc_info=True)
            return ""

    def _picture_note(self) -> str:
        """What goes with a picture of the screen for drawing on it: its coordinate range (and
        story 268: the elements on it), plus monitors and open windows across all screens."""
        from abdoh.claude.screen import last_seen
        from abdoh.overlay import elements

        seen = last_seen()
        if seen is None or not self._sees_elements():
            return ""
        job, self._elements_job = getattr(self, "_elements_job", None), None
        self._elements = elements.collect(job, seen.monitor)
        if self._elements.items:
            log.info("%d things you can click went with the picture", len(self._elements.items))
        norm = self._uses_norm_coords()
        self._last_picture_norm = norm
        workspace = self._workspace_note(seen.monitor)
        if norm:
            header = (
                "\n(Coordinates for this picture are normalized 0 to 1000 from top-left: "
                "X=0..1000 left to right, Y=0..1000 top to bottom; screen center is 500,500. "
                "Use 0..1000 for all X,Y in ACTION draw: and ACTION do:.)"
            )
            return header + workspace + self._elements.note(seen.to_picture_norm)
        return (f"\n(The picture is {seen.size[0]} x {seen.size[1]} pixels.)"
                + workspace + self._elements.note(seen.to_picture))  # fmt: skip

    # ----- Abdoh's own browser (ABDOH_EPIC_16.md) -----

    # ----- chat apps (ABDOH_EPIC_25.md, stories 319 to 324) -----

    def _make_chat_apps(self):
        """WhatsApp and Telegram through their web pages in Abdoh's browser, and the away
        replies. Nothing opens until one is linked (and Abdoh runs)."""
        from abdoh.chat_apps import ChatApps, set_current
        from abdoh.chat_apps.away import Away

        profiles = self.cfg.app_dir / "browser" / "chat-apps"

        def opener(profile, url, on_change):
            return self.browser_manager().backend.open_app(profile, url, on_change)

        # Imported by their names: the installed app only has the modules it finds that way.
        def whatsapp():
            from abdoh.chat_apps.web import WebChatApp
            from abdoh.chat_apps.whatsapp_web import SITE

            return WebChatApp(SITE, opener, profiles)

        def telegram():
            from abdoh.chat_apps.telegram_web import SITE
            from abdoh.chat_apps.web import WebChatApp

            return WebChatApp(SITE, opener, profiles)

        hub = ChatApps(self.cfg.app_dir, {"whatsapp": whatsapp, "telegram": telegram})
        hub.on_change = lambda: self.bus.emit("chat_apps", None)
        away = Away(self.cfg.app_dir, hub, self._is_contact, self._away_ended,
                    on_change=lambda view: self.bus.emit("away", view))  # fmt: skip
        hub.listen(self._chat_news)
        set_current(hub, away)
        self.router.chat_apps, self.router.away = hub, away
        return hub, away

    def _is_contact(self, name: str) -> bool:
        """Is this name in the user's Google Contacts (an away reply for contacts only)?"""
        from rapidfuzz import fuzz

        contacts = self.router._contacts()
        if contacts is None or not name:
            return False
        want = name.casefold()
        return any(fuzz.WRatio(want, str(p.get("name") or "").casefold()) >= 92
                   for p in contacts.people())  # fmt: skip

    def _away_ended(self, words: str) -> None:
        log.info("Abdoh (away): %s", words)
        self.bus.emit("history", f"Abdoh: {words}")
        self.to_phones(words, "Abdoh", "away")
        self.say_later(words, sound="notice")

    def _chat_news(self, app_id: str, chat, messages) -> None:
        """New messages: the watches about messages are checked now, with them."""
        from abdoh.chat_apps import APPS

        if chat.kind == "self":
            return
        lines = [f"{APPS.get(app_id, app_id)}, {chat.name}"
                 f"{' (group)' if chat.group else ''}: {m.sender}: {m.text[:400]}"
                 for m in messages]  # fmt: skip
        self.watching.nudge("\n".join(lines), [chat.name, APPS.get(app_id, app_id)])

    def _close_browser(self) -> None:
        """Abdoh stops: no browser is left running, holding a profile."""
        if getattr(self, "chat_apps", None) is not None:
            self.chat_apps.close()
        paused, self._browser_paused = self._browser_paused, None
        if paused is not None:
            paused.cancel()
        if self._browser is not None:
            try:
                self._browser.close()
            except Exception:
                log.debug("Couldn't close Abdoh's browser", exc_info=True)

    def browser_manager(self):
        """Abdoh's own browser, made when first needed (abdoh/browser/)."""
        if self._browser is None:
            from abdoh.browser.engine import BrowserManager

            self._browser = BrowserManager(self.cfg.app_dir,
                                           on_window_closed=self._browser_window_closed,
                                           on_change=self.bus.emit)  # fmt: skip
            self._browser.find_sign_in = self._find_sign_in
        return self._browser

    def _find_sign_in(self, site, snap) -> int | None:
        """A page shows a site signed out and Abdoh's code found no way to its sign-in: the AI
        says which link or button opens it, a small question (only that: it never sees a
        password). Its number, or None."""
        import re

        from abdoh.browser.policy import fence_untrusted

        rows = [f"{e['id']}: {e.get('tag', '')} “{e.get('label', '')}”" for e in snap.elements
                if e.get("tag") in ("a", "button", "summary")
                or e.get("role") in ("button", "link", "menuitem", "tab")]  # fmt: skip
        if self.router.brain is None or not rows:
            return None
        prompt = (
            f"Abdoh's browser shows {site.name} signed out. Which of these links or buttons "
            "opens its sign-in (Log in, Sign in, Anmelden, a user menu)? Answer with its number "
            "only, or 0 when none does.\n"
            + fence_untrusted("\n".join(rows), url=snap.url, title=snap.title)
        )
        answer = self.ask_quick(prompt, 45)
        found = re.search(r"\d+", answer or "")
        number = int(found.group()) if found else 0
        log.info("Where %s's sign-in is, by the AI: %s", site.name, number or "nowhere")
        return number if any(e.get("id") == number for e in snap.elements) else None

    def allow_browser(self) -> None:
        """Opening Abdoh's browser turns on claude.allow_browser (kept in config.yaml)."""
        if self.cfg.claude.allow_browser:
            return
        from abdoh.settings import SettingsError, save_settings

        self.cfg.claude.allow_browser = True
        try:
            save_settings(self.cfg.app_dir, {"claude": {"allow_browser": True}})
            self.bus.request("settings_changed")
        except (SettingsError, OSError) as e:
            log.warning("Couldn't keep Abdoh's browser turned on in the settings: %s", e)

    def open_browser(self, url: str = "") -> dict:
        """Open (or bring up) Abdoh's window: its Open buttons, "open your browser", Sign in
        again. {"ok", "site"} or {"ok": False, "error"}."""
        mgr = self.browser_manager()
        try:
            res = mgr.open_interactive(url=url)
        except Exception as e:
            log.warning("Couldn't open Abdoh's browser: %s", e)
            res = {"ok": False, "error": f"Couldn't open Abdoh's browser: {e}"}
        if res.get("ok"):
            self.allow_browser()
            if res.get("site"):
                self._opened_sites.add(res["site"]["id"])
        return res

    def _browser_window_closed(self, profile: str, signed_in: list[str] = ()) -> None:
        """The user closed Abdoh's window (maybe after signing in). Its sites that have routines,
        needed a sign-in, were opened this time or signed in to (found by searching, say) are
        read once: their routines go on, and a site of theirs that reads fine and has no routine
        gets one keeping an eye on it."""
        self._opened_sites.update(signed_in)
        mgr = self.browser_manager()
        store = self.routines_store()
        used = {src for r in store.list_routines() for src in r.sources}
        for site in mgr.vault.list_sites():
            if site.profile != profile:
                continue
            opened = site.id in self._opened_sites
            self._opened_sites.discard(site.id)
            source = f"browser:{site.id}"
            new = opened and source not in used and site.watch != "off"
            if site.trust == "blocked" or not (
                new or source in used or site.login_status == "needs_login"
            ):
                continue
            if not mgr.read_pages(site).get("ok"):
                continue  # not signed in (or unreadable): no routine for it yet
            if new:
                self._watch_site(site)
            woken = store.wake_for({source})
            if woken:
                log.info("Signed in to %s: %d routine(s) go on", site.name, len(woken))
        self._routines_changed()

    def _watch_site(self, site) -> None:
        """A site the user opened (and signed in to) in Abdoh's window: why else would they?
        Abdoh keeps an eye on it with a routine of its own (its first check only learns what's
        there), and says so once."""
        self.routines_store().add(
            what=f"Anything new on {site.name}: new posts, files, assignments, announcements, "
            "and deadlines or dates that changed",
            sources=[f"browser:{site.id}"],
            name=f"Watch {site.name}",
        )
        self.browser_manager().vault.set_watch(site.id, "on")
        log.info("Keeping an eye on %s", site.name)
        self.say_later(f"I'll keep an eye on {site.name} and tell you what's new. If you don't "
                       f"want that, say “stop watching {site.name}”.")  # fmt: skip

    def rename_site(self, site_id: str, name: str) -> dict:
        """A name the user gives a site ("Uni CMS"); its "Watch <site>" routine follows."""
        vault = self.browser_manager().vault
        old = vault.get(site_id)
        if old is None or old.id != site_id:
            return {"ok": False, "error": "No such site."}
        try:
            site = vault.rename(site_id, name)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        from urllib.parse import urlparse

        host = urlparse(old.url).hostname or ""
        store = self.routines_store()
        for r in store.list_routines():
            if f"browser:{site_id}" not in r.sources:
                continue
            for was in {old.name, host}:
                if r.name == f"Watch {was}":
                    what = r.what.replace(f"on {was}:", f"on {site.name}:", 1)
                    store.rename(r.id, f"Watch {site.name}", what)
        self._routines_changed()
        log.info("Renamed the site %s to %s", old.name, site.name)
        return {"ok": True, "site": site.to_dict()}

    def _browser_action(self, arg: str) -> str:
        """ACTION browser: open [| <site or address>] / approve / cancel / rename | <site> |
        <name> / trust | <site> | <read only, ask first, blocked> / sign out | <site> / remove |
        <site>, or ACTION browser:
        [without asking |] <what to do> (in the background; Abdoh says the answer
        when it has it)."""
        raw = " ".join(str(arg or "").split())
        head, _, rest = raw.partition("|")
        head, rest = head.strip(), rest.strip()
        mgr = self.browser_manager()
        if head.lower() == "open":
            site = mgr.vault.find(rest) if rest else None
            app = self._linked_chat_app(site.url if site is not None else rest)
            if app:
                return (f"{app} is linked in a hidden page of its own, so my browser's window "
                        f"would be signed out. I can read and answer your {app} chats for you, "
                        f"or say “open {app}” for the app itself.")  # fmt: skip
            res = self.open_browser(site.url if site is not None else rest)
            return "" if res.get("ok") else res.get("error") or "Abdoh's browser didn't open."
        if head.lower() in ("approve", "yes", "ok"):
            return self.approve_browser_action(True).get("error", "")
        if head.lower() in ("cancel", "deny", "no"):
            return self.approve_browser_action(False).get("error", "")
        if head.lower() == "rename":  # rename | <site> | <new name>
            which, _, name = rest.partition("|")
            site = mgr.vault.find(which.strip())
            if site is None or not name.strip():
                return "Which site, and what should I call it?"
            return self.rename_site(site.id, name.strip()).get("error", "")
        verb = " ".join(head.lower().replace("-", " ").split())
        if verb in ("trust", "sign out", "remove"):  # the site cards' settings, by voice
            which, _, value = rest.partition("|")
            site = mgr.vault.find(which.strip())
            if site is None:
                return "Which of your sites?"
            if verb == "trust":
                words = " ".join(value.lower().replace("-", " ").replace("_", " ").split())
                tier = self.TRUST_WORDS.get(words)
                if tier is None:
                    return f"Should {site.name} be read only, ask first, full access or blocked?"
                if tier == "full_access" and site.trust != "full_access":

                    def _grant_full(sid=site.id, name=site.name) -> str:
                        mgr.vault.set_trust(sid, "full_access")
                        self.bus.emit("browser_sites", None)
                        log.info("Abdoh's browser: trust %s full_access (confirmed)", name)
                        return f"{name} is now set to full access."

                    warn = (
                        f"Warning: with full access on {site.name}, Abdoh will click, post, "
                        f"submit, and delete without asking you first. Should I set {site.name} "
                        "to full access?"
                    )
                    self.router.ask_first(_grant_full, warn)
                    return warn
                mgr.vault.set_trust(site.id, tier)
            elif verb == "sign out":
                mgr.clear_session(site.id)
            else:
                self.remove_site(site.id)
            self.bus.emit("browser_sites", None)
            log.info("Abdoh's browser: %s %s %s", verb, site.name, value.strip())
            return ""
        if not self.cfg.claude.allow_browser:
            return ("Abdoh's browser is off. Open it once (the Browser page, or say “open your "
                    "browser”) to turn it on.")  # fmt: skip
        brain = self.router.brain
        if brain is None:
            return "No AI is connected to use Abdoh's browser."
        site = mgr.vault.for_task(raw)
        if site is None:
            sites = mgr.vault.list_sites()
            if len(sites) != 1:
                return ("Which site? Open it in Abdoh's browser and sign in first."
                        if not sites else "Which of your sites should I look at?")  # fmt: skip
            site = sites[0]
        if site.trust == "blocked":
            return f"{site.name} is blocked in Abdoh's browser."
        allows = None
        if head.lower() == "without asking" and rest:  # the user said so: their words decide
            raw = rest
            if self.cfg.browser_without_asking:
                allows = leave(self._asked_in_words(), self.ask_quick)
        self._browse(site, raw, allows=allows)
        return ""

    def _asked_in_words(self) -> str:
        """What the user said themselves just now, and right before it (never what the AI wrote
        or a page says)."""
        lately = self.router.lately_asked(self.OWN_WORDS_MINUTES)
        return "\n".join([*lately, self._request]) if self._request else ""

    OWN_WORDS_MINUTES = 10

    def _linked_chat_app(self, target: str) -> str:
        """The name of the linked chat app `target` (its web address, or its name) is, or "".
        Its link lives in the profile Abdoh keeps it open with, never in the window's."""
        from urllib.parse import urlparse

        from abdoh.chat_apps import APPS, ChatApps

        hub = self.router.chat_apps
        if hub is None or not target:
            return ""
        address = target if "://" in target else "https://" + target
        host = (urlparse(address).hostname or "").lower()
        hosts = {"web.whatsapp.com": "whatsapp", "web.telegram.org": "telegram"}
        app_id = hosts.get(host) or ChatApps.app_id(target)
        return APPS[app_id] if app_id in hub.linked() else ""

    def _browse(self, site, task: str, granted: dict | None = None, allows=None) -> None:
        """Do `task` on one of the user's sites, in the background; Abdoh says how it went.
        `granted`: the step of it the user said yes to already (BrowserAgent.run). `allows`:
        they said that it needn't ask (browser/leave.py)."""
        from abdoh.browser.agent import BrowserAgent

        agent = BrowserAgent(self.browser_manager(), self.router.brain, allows)
        job = self.jobs.add(task, self.phone_now(), [agent.stop])  # it names the site
        job.allows = allows  # for going on after a CAPTCHA
        job.named = True
        job.answer_only = True  # its title is the AI's own instruction: the answer says it all

        def work() -> None:
            self._browser_task_ended(job, site, agent.run(site, task, granted=granted))

        threading.Thread(target=work, daemon=True, name="abdoh-browser-task").start()

    TRUST_WORDS = {"read only": "read_only", "readonly": "read_only", "read": "read_only",
                   "ask first": "ask_first", "ask": "ask_first",
                   "full access": "full_access", "full": "full_access",
                   "without asking": "full_access", "always allow": "full_access",
                   "blocked": "blocked", "block": "blocked"}  # fmt: skip

    def remove_site(self, site_id: str) -> bool:
        """Forget a site; its routines pause (they can't read it any more)."""
        if not self.browser_manager().vault.remove(site_id):
            return False
        store = self.routines_store()
        for r in store.list_routines():
            if f"browser:{site_id}" in r.sources:
                store.set_status(r.id, "paused")
        self._routines_changed()
        return True

    def _browser_task_ended(self, job, site, res: dict) -> None:
        """A browser task finished, or waits for the user's OK."""
        paused = res.get("paused")
        if job.status != "running":  # stopped meanwhile
            if paused is not None:
                paused.cancel()
            return
        if paused is not None:
            text = self._browser_asks(job, paused)
            if self._should_notify_phone(job.phone):
                self.bus.emit("phone_notify", {"title": "Abdoh", "text": text, "for": job.phone,
                                               "note": False})  # fmt: skip
            self.say_later(text, lambda p=paused: self._browser_paused is p, sound="notice")
            return
        ok = bool(res.get("ok"))
        if res.get("needs_login") and self._hand_over(job, site, res):
            return
        if res.get("needs_login") and res.get("wall") == "captcha":
            answer = (f"{site.name} still shows a CAPTCHA, so I stopped. Open it on the Browser "
                      "page, solve it there, then ask me again.")  # fmt: skip
        elif res.get("needs_login"):
            answer = (f"{site.name} wants you to sign in again: on the Browser page, press "
                      "Sign in again.")  # fmt: skip
        elif ok:
            answer = res.get("summary") or "I found nothing to say about it."
        else:
            answer = res.get("error") or "It didn't work."
        files = [Path(p) for p in res.get("downloads") or []]
        if files:  # where they really are (the AI's words may not say)
            from abdoh.browser.engine import user_downloads

            where = files[0].parent
            place = "your Downloads folder" if where == user_downloads() else str(where)
            unsaid = [f.name for f in files if f.name not in answer]
            if unsaid:
                answer = f"{answer} Saved in {place}: {', '.join(unsaid)}.".strip()
        self.jobs.finish(job, "done" if ok else "failed")
        self._job_done(job, answer, not ok)

    HAND_OVERS = 3  # of one task
    HAND_OVER_LOOK = 2.0  # seconds between looks whether the user is done
    HAND_OVER_WAIT = 15 * 60.0

    def _hand_over(self, job, site, res: dict) -> bool:
        """A CAPTCHA or a sign-in stopped a task: only the user gets past those. Abdoh opens its
        window right there, and goes on with the task by itself as soon as the site is back, or
        when the window is closed. False: it can't, or did before and nothing changed."""
        had = job.handed
        if not (self.cfg.browser_hand_over and res.get("task") and had < self.HAND_OVERS):
            return False
        opened = self.browser_manager().hand_over(site, str(res.get("url") or ""))
        if not opened.get("ok"):
            log.info("Couldn't hand %s over: %s", site.name, opened.get("error"))
            return False
        captcha = res.get("wall") == "captcha"
        what = "a CAPTCHA" if captcha else "a sign-in"
        self.jobs.step(job, f"Waiting for you: {what} on {site.name}")
        where = " on your computer" if job.phone else ""
        do = "solve it" if captcha else "sign in"
        text = (f"{site.name} shows {what}. I opened it{where}: please {do} there, and I'll go on "
                "by myself.")  # fmt: skip
        if job.phone:
            self.bus.emit("phone_notify", {"title": "Abdoh", "text": text, "for": job.phone,
                                           "note": False})  # fmt: skip
        self.say_later(text, sound="notice")

        def wait() -> None:
            # what the AI itself took for a sign-in doesn't show: only closing the window says so
            sure, passed = bool(res.get("wall")), 0
            end = time.monotonic() + self.HAND_OVER_WAIT
            while job.status == "running" and not self.stop_event.wait(self.HAND_OVER_LOOK):
                try:
                    past = self.browser_manager().past_it(site, not captcha)
                except Exception as e:
                    log.info("Couldn't look at Abdoh's window: %s", e)
                    past = False
                passed = passed + 1 if past and sure else 0
                if past is None or passed >= 2:  # twice: not between two pages
                    # closed without solving it, most likely, if it's there again: no third window
                    job.handed = self.HAND_OVERS if past is None else had + 1
                    self._go_on_after(job, site, res)
                    return
                if time.monotonic() > end:
                    self.jobs.finish(job, "failed")
                    self._job_done(job, f"I stopped waiting for you on {site.name}. Ask me again "
                                   "when you like.", True)  # fmt: skip
                    return

        threading.Thread(target=wait, daemon=True, name="abdoh-hand-over").start()
        return True

    def _go_on_after(self, job, site, res: dict) -> None:
        from abdoh.browser.agent import BrowserAgent

        task, did = str(res["task"]), res.get("did") or []
        if did:
            task += (" (You began this already, then the site wanted the user for a moment. Your "
                     "steps so far, never do again what's done: "
                     + "; ".join(did) + ")")  # fmt: skip
        site = self.browser_manager().vault.get(site.id) or site
        allows = getattr(job, "allows", None)
        agent = BrowserAgent(self.browser_manager(), self.router.brain, allows)
        job.stops.append(agent.stop)
        self.jobs.step(job, f"Going on with {site.name}")
        after = agent.run(site, task)
        after["downloads"] = [*(res.get("downloads") or []), *(after.get("downloads") or [])]
        self._browser_task_ended(job, site, after)

    def _browser_asks(self, job, paused) -> str:
        """A browser task needs the user's OK to go on: the Browser page shows for what. One
        question at a time: an earlier one goes, and its job ends. What to say."""
        old, old_job = self._browser_paused, self._browser_job
        self._browser_paused, self._browser_job = paused, job
        if old is not None and old is not paused:
            old.cancel()
        if old_job is not None and old_job is not job:
            self.jobs.finish(old_job, "stopped")

        def withdraw() -> None:  # the job was stopped: nothing to say yes to any more
            if self._browser_paused is paused:
                self._browser_paused = self._browser_job = None
                self._clear_browser_asked(question)
                self.bus.emit("browser_approval", None)
                paused.cancel()

        question = (
            f"Before I {paused.summary}, I need your OK. Say yes or no, or answer on the "
            "Browser page."
        )
        job.stops.append(withdraw)
        self.jobs.step(job, "Waiting for your OK")
        self.bus.emit("browser_approval", paused.view())
        ask_first = getattr(self.router, "ask_first", None)
        if callable(ask_first):

            def _say_yes(p=paused) -> str:
                if self._browser_paused is not p:
                    return "Nothing in Abdoh's browser is waiting for your OK."
                self.approve_browser_action(True)
                return "Approved."

            def _say_no(p=paused) -> str:
                if self._browser_paused is not p:
                    return "Nothing in Abdoh's browser is waiting for your OK."
                self.approve_browser_action(False)
                return "Cancelled."

            ask_first(
                _say_yes, question, on_no=_say_no, waits=lambda: self._browser_paused is paused
            )
        return question

    def _clear_browser_asked(self, question: str = "") -> None:
        asked = getattr(self.router, "_yes_asked", None)
        if asked is not None and (not question or asked.question == question):
            if "Browser page" in (asked.question or ""):
                self.router._yes_asked = None

    def approve_browser_action(self, approve: bool) -> dict:
        """The user's yes (or no) to what a browser task waits for: it goes on."""
        paused, self._browser_paused = self._browser_paused, None
        job, self._browser_job = self._browser_job, None
        self._clear_browser_asked()
        self.bus.emit("browser_approval", None)
        if paused is None:
            return {"ok": False, "error": "Nothing in Abdoh's browser is waiting for your OK."}

        def go_on() -> None:
            res = paused.agent.resume(paused, approve)
            if job is not None:
                self._browser_task_ended(job, paused.site, res)

        threading.Thread(target=go_on, daemon=True, name="abdoh-browser-task").start()
        return {"ok": True, "summary": "Going on." if approve else "Cancelled."}

    def browser_waiting(self) -> dict | None:
        """What a browser task waits for the user's OK on (the Browser page shows it)."""
        paused = self._browser_paused
        return paused.view() if paused is not None else None

    def _use_brain(self, brain) -> None:
        """Switch to a brain made from the settings as they are now. If nothing about Claude
        changed, the open conversation is kept."""
        old = self.router.brain
        if old is not None and brain is not None and old.same_setup(brain):
            adopt = getattr(old, "adopt", None)  # Automatic: the other accounts' new settings
            if adopt is not None:
                adopt(brain)
            brain.close()
        else:
            self.router.brain = brain
            if old is not None:
                self._let_go(old)
            self._connect_brain()
        self._report_claude()

    # A reply belongs to the AI it began with: "change it to Sonnet" is answered to the end by the
    # one before, also when the reply went on in the background.

    def _hold(self, brain) -> Callable[[], None]:
        """`brain` is needed until the function this returns is called (once is enough)."""
        with self._held_lock:
            self._held.append(brain)
        done = threading.Event()

        def release() -> None:
            with self._held_lock:
                if done.is_set():
                    return
                done.set()
                self._held.remove(brain)
                close = brain in self._leaving and brain not in self._held
                if close:
                    self._leaving.remove(brain)
            if close:
                brain.close()

        return release

    def _let_go(self, brain) -> None:
        """Another AI answers from now on: this one is closed, after what it still says."""
        with self._held_lock:
            if brain in self._held:
                self._leaving.append(brain)
                return
        brain.close()

    def _connect_brain(self) -> None:
        """Get Claude ready ahead of the first question, and hear what it's doing."""
        brain = self.router.brain
        if brain is None:
            return
        brain.on_activity = self._activity
        brain.on_step = self._step  # the phone shows each step
        brain.state = self._state_line  # the mode that's on, with every message
        brain.catch_up = lambda: self.router.today_note()  # for one that starts over in between
        if hasattr(brain, "on_switch"):  # Automatic: another account answers now
            brain.on_switch = self._claude_switched
        if self.cfg.openrouter_api_key:  # AI pictures: the state line says the credit left
            threading.Thread(target=self._read_credit, name="abdoh-credit", daemon=True).start()
        warm_up = getattr(brain, "warm_up", None)
        if warm_up:
            warm_up()

    def _state_line(self) -> str:
        from abdoh.about import state_line

        mode = getattr(self.modes, "current", None) if self.modes is not None else None
        role = ""
        if self.acting is not None:
            role = self.acting.state_text(
                self.cfg.claude.voice_reply_max_sentences,
                lessons=self.cfg.lesson_listen_seconds > 0,
            )
        return state_line(
            mode,
            self.voice_enabled,
            self.paused,
            self._screens_now(),
            role,
            self._lamps_now(),
            pictures=self._ai_pictures_now(),
            background=self.jobs.note(),
            watching="; ".join(n for n in (self.watching.note(), self._routines_note()) if n),
            chats=self._chats_now(),
        )

    def _chats_now(self) -> str:
        """An away reply that runs, a chat app that needs the user (story 327A)."""
        try:
            from abdoh.chat_apps.actions import state_words

            return state_words(getattr(self, "chat_apps", None), getattr(self, "away", None))
        except Exception:
            log.debug("Couldn't describe the chat apps", exc_info=True)
            return ""

    def _lamps_now(self) -> str:
        """Your lamps as they are now (found a minute ago in Settings, say), for Claude."""
        from abdoh.about import lamps_text

        lamps = getattr(getattr(self.router, "computer", None), "lamps", None)
        if lamps is None:
            return ""
        try:
            return lamps_text(lamps.all())
        except Exception:
            log.debug("Couldn't read the lamps", exc_info=True)
            return ""

    def _screens_now(self) -> str:
        """Which screens are connected and on right now ("" if Abdoh can't tell)."""
        displays = getattr(getattr(self.router, "computer", None), "displays", None)
        if displays is None:
            return ""
        try:
            return displays.summary()
        except Exception:
            log.debug("Couldn't read the screens", exc_info=True)
            return ""

    def _activity(self, text: str) -> None:
        """Claude started something slow (a web search, a file): show it, and say it if Claude
        didn't say what it was about to do."""
        job = getattr(self._job_local, "job", None)
        if job is not None:  # work in the background: its own step, quietly
            self.jobs.step(job, text)
            return
        self.bus.emit("activity", text)
        from abdoh.claude.code import QUIET_ACTIVITY

        if text in QUIET_ACTIVITY:
            return  # shown only: a command does what you asked, quietly
        if not self._spoke and not self._phone_turn:  # the phone shows it as its status
            if text == "Looking at your screen":
                # Speak asynchronously so screenshot capture + AI streaming start right away.
                threading.Thread(
                    target=self._say_aside,
                    args=(f"{text}.", True),
                    name="abdoh-aside",
                    daemon=True,
                ).start()
            else:
                self._say_aside(f"{text}.", True)

    def _step(self, text: str) -> None:
        """One of Claude's steps ("Reading CV.pdf"): the phone shows it, for its requests."""
        if getattr(self._job_local, "job", None) is not None:
            return  # work in the background: not the phone's request any more
        if self._phone_turn and text:
            self.bus.emit("phone_step", text)

    def _did(self, kind: str, arg: str) -> None:
        """An action of Claude's answer was done ("Opened Spotify"): a step on the phone, and
        after opening something, a picture of the screen a moment later."""
        if kind in ("media", "play_youtube"):
            self._media_touched = True
        if not self._phone_turn:
            return
        from abdoh.doing import action_step

        done = action_step(kind, arg)
        if kind == "setting" and getattr(self, "_setting_text", ""):
            done, self._setting_text = f"Changed {self._setting_text}", ""
        self.bus.emit("phone_step", done)
        if kind in PHONE_SETTLE:
            self._phone_app = _app_of(kind, arg)  # "" for the browser: the window in front
            wait = PHONE_SHOT_SECONDS if kind == "open_app" else PHONE_SETTLE[kind]
            self._screen_later(done, wait)

    def _screen_later(self, caption: str, seconds: float = 0.0) -> None:
        """A picture of the screen where the app is, once it's up there, and that screen
        live on the phone (one per reply: the last opening's or move's wait counts)."""
        old = self._phone_shot
        if old is not None:
            old.cancel()
        timer = threading.Timer(
            seconds or PHONE_SHOT_SECONDS, self._send_screen,
            args=(caption, self._phone_app, True),
        )  # fmt: skip
        timer.daemon = True
        self._phone_shot = timer
        timer.start()

    def _show_screen(self, why: str) -> None:
        """Claude: ACTION show_screen (only for the phone): a picture of the screen, now (or
        the one coming after what this reply just opened, once that's up). "live": the phone
        shows it live instead."""
        coming = self._phone_shot
        waiting = coming is not None and coming.is_alive()
        if why.strip().lower().startswith("live"):
            if not waiting:  # (else the screen goes live once what was opened is up)
                self.bus.emit("phone_live", {"screen": self._live_screen(self._phone_app)})
            return
        if waiting:
            return
        threading.Thread(
            target=self._send_screen, args=("Your screen", self._phone_app),
            name="abdoh-phone-screen", daemon=True,
        ).start()  # fmt: skip

    def _live_screen(self, app: str = "") -> str:
        """Which screen the phone shows live: where `app` is, else the one in use."""
        service = self.phone
        if service is None or service.hub.live is None or not app:
            return "follow"
        try:
            live = service.hub.live
            point = live._grabber.app_point(app)
            screen = live.screen_at(point) if point else None
            return screen.id if screen is not None else "follow"
        except Exception:
            log.debug("Couldn't tell which screen %r is on", app, exc_info=True)
            return "follow"

    def _settings_view(self) -> list[dict]:
        from abdoh.config import load_config
        from abdoh.self_settings import view

        cfg = load_config(self.cfg.app_dir)
        ai = self._ai_settings(cfg)
        return ([ai] if ai else []) + view(cfg)

    def _ai_settings(self, cfg: Config) -> dict | None:
        """The model and effort of the AI that answers, for the phone's Settings. Its models are
        asked for once, meanwhile the other settings are there: the phone reads them again then."""
        from abdoh.claude import setup
        from abdoh.self_settings import ai_section

        account = getattr(getattr(self.router, "brain", None), "account_id", "")
        models = setup.models_known(account)
        if models is not None or not account:
            return ai_section(cfg, account, models or [])

        def ask() -> None:
            if setup.account_models(cfg, account):
                self.bus.emit("setting_changed", {"key": "claude.effort", "text": ""})

        threading.Thread(target=ask, name="abdoh-ai-models", daemon=True).start()
        return None

    def _claude_setting(self, arg: str) -> str:
        """Claude: ACTION setting (story 157): "" when it's changed, else what to say. One that
        lets Abdoh or Claude do more waits for your yes; one that's used after a restart offers
        it."""
        from abdoh.config import load_config
        from abdoh.self_settings import SettingError, needs_yes, parse, shown

        try:
            knob, value = parse(arg, load_config(self.cfg.app_dir))
        except SettingError as e:
            return str(e)
        if needs_yes(knob, value, load_config(self.cfg.app_dir)):
            log.info("Asking before a change that lets Abdoh do more: %s", knob.key)

            def change() -> str:
                return self._setting_said(knob.key, value, yes=True) or "Done."

            self.router.ask_first(change)
            return f"That changes what I'm allowed to do, so I ask first: {shown(knob, value)}?"
        return self._setting_said(knob.key, value)

    def _claude_layout(self, arg: str) -> tuple[bool, str]:
        """Claude: ACTION layout: the window's pages, cards and lists in another order, or
        hidden (abdoh/self_layout.py). (done, what to say)."""
        from abdoh.self_layout import SelfLayout

        lists = {
            "list.modes": lambda: [(n, n) for n in (self.modes.names() if self.modes else [])],
            "list.commands": lambda: [(c.name, c.name) for c in self._commands()],
            "list.roles": lambda: [(r["name"], r["name"]) for r in self._role_items()],
            "list.lamps": lambda: [(x.mac, x.name) for x in self._lamps_all()],
            "home.pages": self._pages_for_home,
        }
        return SelfLayout(self.cfg.app_dir, lists, self.router.ask_first).do(arg)

    def _pages_for_home(self) -> list[tuple[str, str]]:
        from abdoh.pages import home

        pages = self.router.pages if self.cfg.claude.allow_pages else None
        return home.cards(self.cfg.app_dir, pages.store if pages is not None else None)

    def _claude_shortcut(self, arg: str) -> tuple[bool, str]:
        """Claude: ACTION shortcut: other keys for something (abdoh/shortcuts.py). (done, what to
        say)."""
        how, said = self.shortcuts.do(arg)
        if how == "ask":
            self.router.ask_first(lambda: self.shortcuts.do(arg, sure=True)[1])
        return how == "done", said

    def _role_items(self) -> list[dict]:
        from abdoh.roles.store import RoleStore

        return RoleStore(self.cfg.app_dir / "roles.yaml").items()

    def _lamps_all(self) -> list:
        lamps = self._lamps()
        return lamps.all() if lamps is not None else []

    def _setting_said(self, key: str, value, yes: bool = False) -> str:
        """Change it; "" when that's all, else what to say (why not, or the restart offer)."""
        result = self.change_setting(key, value, yes=yes)
        if not result["ok"]:
            return result["error"]
        self._setting_text = result["text"]  # the phone's step says what it is now
        if not result["restart"]:
            return ""
        if not getattr(self.bus, "ui_attached", False):  # --headless: nothing to start it again
            return f"{result['text']}. That's used once Abdoh restarts."
        self.router.ask_first(self._restart_now)
        return f"{result['text']}. That's used once I restart. Should I restart now?"

    def _restart_now(self) -> str:
        """A yes to "Should I restart now?": Abdoh starts again in a moment."""
        log.info("Restarting, as asked")
        threading.Timer(2.0, self._restart).start()  # after it said so
        return "Restarting. I'll be back in a few seconds."

    def _restart(self) -> None:
        self.stop()
        self.bus.emit("restart")

    def change_setting(self, key: str, value, yes: bool = False) -> dict:
        """Change one of Abdoh's settings (abdoh/self_settings.py), and use it at once. An open
        Settings page follows; the window never comes up for it. One that lets Abdoh do more
        needs `yes` (you said yes to Abdoh's question). {"ok", "text", "restart"} or
        {"ok": False, "error"}."""
        from abdoh.config import load_config
        from abdoh.self_settings import SettingError, changes, find, needs_yes, shown, value_of
        from abdoh.settings import SettingsError, save_settings
        from abdoh_core.shortcuts import plain, why_not

        try:
            knob = find(key)
            saved = load_config(self.cfg.app_dir)
            value = value_of(knob, value, saved)
            if not yes and needs_yes(knob, value, saved):
                raise SettingError("That one needs your yes to Abdoh, or Abdoh's window.")
            if key == "hotkey" and value:
                value = plain(value)
                if error := why_not(value, True) or self.use_hotkeys({"talk": value}).get("talk"):
                    self.use_hotkeys()  # the one it had
                    raise SettingError(error)
            new = save_settings(self.cfg.app_dir, changes(knob, value))
        except (SettingError, SettingsError) as e:
            return {"ok": False, "error": str(e)}
        self.apply_settings(new)
        if key == "hotkey":
            self.shortcuts.tell()
        text = shown(knob, value)
        log.info("Changed a setting: %s", text)
        self.bus.emit(
            "setting_changed",
            {
                "key": knob.key,
                "label": knob.label,
                "section": knob.section,
                "page": knob.page,
                "text": text,
                "value": value,
            },
        )
        return {"ok": True, "text": text, "restart": knob.restart}

    def _send_file(self, arg: str) -> str:
        """Claude: ACTION send_file: to the phone that asked, or to the user's phones when they
        asked here ("send that photo to my phone"). "" when it went, else why not."""
        from abdoh.phone.files import NO_PHONE, WAITS_THERE, FileProblem, file_to_send

        here = not getattr(self.router, "phone", False)
        service = self.phone
        if here and (service is None or not service.phones.own()):
            return NO_PHONE
        try:
            path = file_to_send(arg, self.cfg)
        except FileProblem as e:
            log.info("Didn't send %r to the phone: %s", arg, e)
            return str(e)
        log.info("Sending a file to the phone: %s", path.name)
        if not here:
            self.bus.emit("phone_file", {"path": str(path)})
            return ""
        reachable = service.hub.reachable()
        self.bus.emit("phone_file", {"path": str(path), "everyone": True})
        return "" if reachable else WAITS_THERE

    def _clipboard_text(self) -> str:
        computer = getattr(self.router, "computer", None)
        if computer is None:
            raise RuntimeError("no computer")
        return computer.clipboard()

    def _set_clipboard(self, text: str) -> None:
        computer = getattr(self.router, "computer", None)
        if computer is None:
            raise RuntimeError("no computer")
        computer.set_clipboard(text)

    def _send_screen(self, caption: str, app: str = "", live: bool = False) -> None:
        """A picture of the screen where `app` is (else the one in use) to the phone, with
        which screen it is; `live`: and that screen live (after opening something)."""
        from abdoh.claude.screen import ScreenCaptureError

        try:
            data, label, screen = self._grab_screen(app)
        except ScreenCaptureError as e:
            self.bus.emit("phone_note", str(e))
            return
        except Exception:
            log.exception("Couldn't send the screen to the phone")
            return
        size = len(data) // 1024
        log.info("Sent a picture of %s to the phone (%d KB)", label or "the screen", size)
        shown = f"{caption} · {label}" if label else caption
        self.bus.emit("phone_image", {"data": data, "caption": shown})
        if live:
            self.bus.emit("phone_live", {"screen": screen})

    def _grab_screen(self, app: str = "") -> tuple[bytes, str, str]:
        """(JPEG, the screen's label, its id for the live view) of where `app` is."""
        service = self.phone
        live = service.hub.live if service is not None else None
        if live is not None:
            data, screen = live.picture(app)
            return data, screen.label, screen.id
        from abdoh.phone.media import screen_picture

        return screen_picture(), "", "follow"

    def _screen_names(self) -> list[tuple[int, str, tuple, str]]:
        """Abdoh's screens that are on: (number, name, (left, top, width, height), id)."""
        computer = getattr(self.router, "computer", None)
        displays = getattr(computer, "displays", None) if computer is not None else None
        if displays is None:
            return []
        return [(d.number, d.label, d.rect, d.id) for d in displays.all() if d.active and d.rect]

    def _save_board(self, phone: str | bool = False, whole: bool = False) -> None:
        """Claude: ACTION board_pdf. The page draws the board and Abdoh prints it; the window
        answers (board_pdf_done). No answer: Abdoh says so, and it's in the log. For the
        phone it prints the phone's board, never the laptop's chat: asked in words, its
        newest card; `whole` (the phone's Save as PDF), all of it."""
        for_phone = phone or getattr(self, "_phone_turn", False)  # True, or the phone's id
        self._board_pdf_phone = for_phone
        log.info(
            "Asked the window to save the board as a PDF%s", " for the phone" * bool(for_phone)
        )
        old = getattr(self, "_board_wait", None)
        if old is not None:
            old.cancel()
        timer = threading.Timer(BOARD_PDF_SECONDS, self._board_pdf_silent)
        timer.daemon = True
        self._board_wait = timer
        timer.start()
        asked = {"phone": True} if whole else {"phone": True, "newest": True}
        self.bus.emit("save_board", asked if for_phone else None)

    def _board_pdf_silent(self) -> None:
        log.warning("The window didn't answer the request to save the board as a PDF")
        self._board_wait = None
        phone = getattr(self, "_board_pdf_phone", False)  # kept: a late PDF still goes there
        if phone:
            self.bus.emit("phone_note", {"text": BOARD_PDF_SILENT_PHONE, "for": _phone_id(phone)})
            return
        self.say_later(BOARD_PDF_SILENT)

    def _board_pdf_done(self, value) -> None:
        """The window answered: True or False, or for the phone {"ok", "path" | "error"}, and
        then the PDF goes to the phone (or why it couldn't be made)."""
        timer = getattr(self, "_board_wait", None)
        self._board_wait = None
        if timer is not None:
            timer.cancel()
        phone, self._board_pdf_phone = getattr(self, "_board_pdf_phone", False), False
        if not phone or not isinstance(value, dict):
            return
        if value.get("ok") and value.get("path"):
            log.info("Sending the board as a PDF to the phone")
            self.bus.emit("phone_file", {"path": str(value["path"]), "for": _phone_id(phone)})
        else:
            error = str(value.get("error") or "The board couldn't be made into a PDF.")
            self.bus.emit("phone_note", {"text": error, "for": _phone_id(phone)})

    def _say_aside(self, text: str, show: bool = False) -> None:
        """Say a few words that aren't part of the answer. `show`: what it's doing ("Searching
        the web."), as a small line in the conversation too; "One moment." isn't."""
        if self._phone_turn:
            self.bus.emit("phone_aside", text)  # the phone shows it; the laptop stays quiet
            return
        if self.speaker.language not in ("", "en"):
            return  # these asides are English; the ticking sound says "still working"
        if self._speak(text):
            log.info("Abdoh (aside): %s", text)  # only what was said: Abdoh reads its own log
            if show:
                self.bus.emit("history", text)
        if not self._interrupted.is_set():
            self.bus.emit("status", "Thinking...")

    def say_later(
        self, text: str, still: Callable[[], bool] | None = None, sound: str = ""
    ) -> None:
        """Say this once Abdoh is free: not talking, not hearing you, not waiting for your
        answer (Codoh's notices, where the board's PDF went). Never over another reply.
        `still()`: it's still true then (Codoh still waits for that OK), else it's left out.
        It's shown in the conversation too. `sound`: played before it, for what comes by itself;
        in a call that's only shown until the call is over, if you want that."""
        if not text:
            return
        log.info("Abdoh will say when free: %s", text)
        self._later.append((text, still, time.monotonic(), sound, False))
        self._later_event.set()
        thread = self._later_thread
        if thread is None or not thread.is_alive():
            thread = threading.Thread(target=self._say_when_free, name="abdoh-later", daemon=True)
            self._later_thread = thread
            thread.start()

    def talking(self) -> bool:
        """Abdoh is talking, hearing you or waiting for your answer: Codoh waits to speak."""
        return not self._free_to_talk()

    def with_you(self) -> bool:
        """You're talking with Abdoh: what Codoh hears meanwhile (it listens for your answer
        after a notice) is meant for Abdoh."""
        return bool(
            self._handle_lock.locked()
            or self._recording
            or self._your_turn
            or self._awaiting_answer
        )

    def _free_to_talk(self) -> bool:
        """Nothing else going on: no reply, nobody talking, no answer awaited, and Abdoh's last
        words have died away. (Not _hear_from: the wake-word loop moves it on every block.)"""
        return not (
            self._handle_lock.locked()
            or self._recording
            or self._your_turn
            or self._codoh_talks
            or self._heard_for > 0
            or self._awaiting_answer
            or self._answer_window
            or time.monotonic() - self._quiet_since < LATER_GAP_SECONDS
        )

    def _silent_now(self) -> bool:
        """With "speak up during calls" off, Abdoh says nothing by itself while another app uses
        the microphone (a call, a meeting): it's shown. What you ask is answered as ever."""
        return not self.cfg.speak_during_calls and self._on_call_now()

    def _say_or_show(self, text: str) -> None:
        """Something nobody asked for just now (a timer is over): only shown in a call."""
        if self._silent_now():
            log.info("Shown, not said (you're in a call): %s", text)
            self.bus.emit("history", f"Abdoh: {text}")
        else:
            self.say(text)

    def _keep_for_after_call(self) -> None:
        """In a call: what came by itself is shown at once, and said when the call is over."""
        for _ in range(len(self._later)):
            item = self._later.popleft()
            text, still, _queued, sound, shown = item
            if not sound:  # about what you just asked for
                self._later.append(item)
                continue
            if still is not None and not _still_true(still):
                log.info("No longer true, not said: %s", text)
                continue
            log.info("Kept until your call is over: %s", text)
            if not shown:
                self.bus.emit("history", f"Abdoh: {text}")
            self._after_call.append((text, still))

    def _call_is_over(self) -> None:
        """What was kept is said now: the one thing, or in a sentence how many there are."""
        kept = [(t, s) for t, s in self._after_call if s is None or _still_true(s)]
        self._after_call.clear()
        if not kept:
            return
        text, still = kept[0] if len(kept) == 1 else (AFTER_CALL.format(n=len(kept)), None)
        self._later.appendleft((text, still, time.monotonic(), "notice", len(kept) == 1))

    def _say_when_free(self) -> None:
        in_call = 0.0  # when a call was last seen
        while not self.stop_event.is_set():
            if (self._later or self._after_call) and self._silent_now():
                in_call = time.monotonic()
                self._keep_for_after_call()
            elif self._after_call and time.monotonic() - in_call >= CALL_OVER_SECONDS:
                self._call_is_over()
            if not self._later:
                self._later_event.clear()
                if not self._later:
                    self._later_event.wait(1.0)
                continue
            text, still, queued, sound, shown = self._later[0]
            if time.monotonic() - queued > LATER_SECONDS:
                self._later.popleft()
                log.info("Too late to say: %s", text)
                continue
            if not self._free_to_talk() or not self._handle_lock.acquire(blocking=False):
                self.stop_event.wait(LATER_POLL_SECONDS)
                continue
            try:
                self._later.popleft()
                if still is not None and not _still_true(still):
                    log.info("No longer true, not said: %s", text)
                    continue
                self._interrupted.clear()
                self._floor.set()
                # A notice, not an answer being thought about: talking over it (or Abdoh's own
                # voice taken for that) never starts the thinking tick or continues a request.
                self._answered = True
                log.info("Abdoh: %s", text)
                if not shown:
                    self.bus.emit("history", f"Abdoh: {text}")
                if sound:
                    self.earcons.play(sound)  # even when voice replies are off or paused
                    self.stop_event.wait(self.NOTICE_SECONDS)
                asks_now = getattr(self.router, "asks_now", None)
                if callable(asks_now):
                    asks_now(text)
                if not self.paused:
                    self._speak(text)
                    needs_answer = (
                        not self._interrupted.is_set()
                        and self.mic is not None
                        and not self.keeps_listening()
                        and (self._waiting_for_ok() or self._asked_question(text))
                    )
                    if needs_answer:
                        self._listen_now.set()
                    else:
                        self._unduck_unless_listening()
                self._hear_from = time.monotonic() + self.HEAR_AFTER_SPEAKING_SECONDS  # a lesson
                if not self._listen_now.is_set():
                    self._status_idle()
            except Exception:
                log.exception("Couldn't say %r", text)
            finally:
                self.earcons.stop_ticking()  # whatever happened, nothing is thinking now
                self._handle_lock.release()

    def _still_working(self) -> None:
        """Claude has been quiet for a while: say that Abdoh is on it."""
        if (
            self._spoke
            or not self._handle_lock.locked()
            or self._hands.active
            or self._control_mode_on()
        ):
            return
        if getattr(self.router, "ignoring", False):
            return  # it wasn't meant for Abdoh: nothing to say
        self._say_aside(random.choice(FILLERS))

    def _missing_voice(self, language: str) -> None:
        from abdoh.speech.tts import LANGUAGE_NAMES

        name = LANGUAGE_NAMES.get(language, language)
        self.bus.emit("history", "Abdoh: " + NO_VOICE.format(language=name))

    def mic_level(self) -> int | None:
        """How loud the microphone is right now (0 to 32768), or None if it isn't open."""
        mic = self.mic
        return getattr(mic, "level", None) if mic is not None else None

    def reopen_mic(self) -> None:
        """Switch to the microphone now in the settings (after the current request)."""
        self._reopen_mic.set()

    def devices_changed(self, old, new) -> None:
        """Windows' microphones or default devices changed (audio/devices.py): Settings lists
        them again, and after the current request the devices are read again and the mic is
        reopened, so Abdoh hears through the new default (or your mic, back again) and speaks
        through the new speakers."""
        self.bus.emit("devices", None)
        self._devices_stale = True
        self.reopen_mic()
        if "starts" in self.__dict__:  # something waits for headphones, maybe
            from abdoh.starts import SOUND

            self.starts.changed(SOUND)

    def _read_devices_again(self) -> None:
        """Read Windows' devices again, once nothing plays (a reload would cut a reply off)."""
        end = time.monotonic() + RELOAD_WAIT_SECONDS
        while not self.stop_event.is_set():
            try:
                if self.reload_devices():
                    self._devices_stale = False
                    return
            except Exception:
                log.exception("Couldn't read the audio devices again")
                return
            if time.monotonic() > end:
                log.info("Something is still playing; reading the audio devices later")
                return
            self.stop_event.wait(0.2)

    def apply_settings(self, new: Config) -> None:
        """Use changed settings right away. Some (like the wake words or the languages) are
        only read when Abdoh starts; the app says those need a restart."""
        from abdoh.claude.brain import make_brain

        old_mic = self.cfg.mic_device
        kept_clips = self.cfg.keep_unclear_clips
        used_gpu = self.cfg.use_gpu
        old_model = self.cfg.speech_model
        if getattr(self, "_heads_up", None) is not None:
            self._heads_up.again()  # the minutes, or the calendar, may have changed
        old_theme = self.cfg.theme
        for f in fields(Config):
            if f.name not in ("app_dir", "claude"):
                setattr(self.cfg, f.name, getattr(new, f.name))
        if self.cfg.theme != old_theme and self.phone is not None:
            self.phone.hub.set_theme(self.cfg.theme)
        for f in fields(ClaudeConfig):
            setattr(self.cfg.claude, f.name, getattr(new.claude, f.name))
        self._use_brain(make_brain(self.cfg))  # permissions, folders, API key
        if self.chat is not None:
            self.chat.save()  # "Keep conversations" went on or off
        self._show_listening()  # in lessons or not (lesson_listen_seconds)
        self.use_hotkeys()
        configure = getattr(self.speaker, "configure", None)
        if configure:
            changes = {"rate": self._speech_rate(), "voice": self.cfg.tts_voice}
            if hasattr(self.speaker, "voices"):  # Piper: your voices for English and German
                from abdoh.speech.piper_voice import your_voices

                changes["voices"] = your_voices(self.cfg)
            configure(**changes)
        if self.engine is not None and hasattr(self.engine, "threshold"):
            self.engine.threshold = self.cfg.wake_word_threshold
            self.engine.voice_threshold = self.cfg.wake_word_voice_threshold
        if self.voice_watch is not None:
            self.voice_watch.sensitivity = self.cfg.voice_interrupt_sensitivity
        if self.cfg.mic_device != old_mic:
            self.reopen_mic()
        if self.cfg.use_gpu != used_gpu and self.gpu_speech is not None:
            self.gpu_speech.apply()
        if self.cfg.speech_model != old_model and self.model_switch is not None:
            self.model_switch.apply()  # downloads it if needed, then switches
        self._phone_switch()
        remote = getattr(self.phone, "remote", None)
        if remote is not None and not self.cfg.phone_control:  # the permission was turned off
            from abdoh.phone.remote import OFF

            remote.stop(OFF)
        claude = self.cfg.claude
        if not (claude.allow_control and claude.allow_screen):
            if self._hands.active:
                self._hands.stop("said")
            if getattr(self.router, "control_mode", False):
                self.router.end_control_mode()
        if kept_clips and not self.cfg.keep_unclear_clips:
            from abdoh.audio.unclear import delete_all

            if delete_all(self._clips_folder()):
                log.info("Deleted the unclear recordings")
        log.info("Settings changed")

    def load_speech(self, load=None) -> None:
        """Load the speech model while Abdoh already listens for the wake word (it took 9 s on
        the owner's graphics card, and the wake word waited for it). If Parakeet won't load,
        Whisper takes over; if nothing loads, voice input is off and the window says why."""
        from abdoh.audio.stt import load_transcriber

        mine = self.transcriber
        started = time.perf_counter()
        try:
            loaded = (load or load_transcriber)(self.cfg, make=lambda cfg: mine)
        except Exception:
            log.exception("Could not load the speech recognition model")
            self.listen_error = SPEECH_MODEL_FAILED
            self.bus.emit("status", f"Error: {self.listen_error}")
            return
        log.info("The speech model is ready (%.1fs)", time.perf_counter() - started)
        if loaded is not mine:  # Parakeet didn't load: Whisper took over
            self.use_transcriber(loaded)

    def use_transcriber(self, new) -> None:
        """Another speech model takes over (chosen in Settings → Advanced, already loaded): the
        next thing you say goes to it. On a graphics card it moves there as usual."""
        self.transcriber = new
        if self.gpu_speech is not None:
            self.gpu_speech.stop()
            self.gpu_speech.transcriber = new
            self.gpu_speech.start()

    def _speak_sample(self, text: str) -> None:
        self.speak_sample(text)

    def speak_sample(self, text: str | None = None, language: str = "") -> bool:
        """The voice sample (Settings' Test buttons), once it's said: `language`'s own sample
        in its voice ("" for English, or for `text`). One at a time: False, and nothing said,
        if one is still playing."""
        lock = self._sample_lock
        if not lock.acquire(blocking=False):
            return False
        speaker = self.speaker
        before = getattr(speaker, "language", "")
        try:
            if language:
                speaker.language = language  # its voice, not the one you last spoke in
            speaker.say(text or SAMPLES.get(language, SAMPLE))
        except Exception:
            log.exception("Could not speak the voice sample")
        finally:
            if language:
                speaker.language = before
            lock.release()
        return True

    def set_voice(self, on: bool) -> None:
        """Voice replies on or off (the window's switch, or a mode)."""
        self.voice_enabled = bool(on)
        self.bus.emit("voice", self.voice_enabled)

    @property
    def mic_leased(self) -> bool:
        """True while a sibling app holds the microphone lease via Abdoh's IPC server."""
        return bool(self._mic_leased)

    def set_mic_lease(self, busy: bool) -> None:
        """Temporarily pause or resume wake-word listening for a sibling app's mic lease
        without altering the user's manual ``paused`` toggle."""
        want = bool(busy)
        if want == self._mic_leased:
            return
        self._mic_leased = want
        log.info("Microphone lease %s by sibling app", "acquired" if want else "released")
        if not self._handle_lock.locked():
            self._status_idle()

    def _wait_out_lease(self, mic) -> None:
        """A sibling app (Codoh's dictation) has the microphone. Abdoh's own stream stays open
        and still hears everything said to that app: drop it all, until the app gives the
        microphone back. Kept, it was heard afterwards as a request to Abdoh."""
        while self._mic_leased and not self.stop_event.is_set() and not self._reopen_mic.is_set():
            mic.clear()
            self.stop_event.wait(0.1)
        mic.clear()
        engine = getattr(self, "engine", None)
        if engine is not None:
            engine.reset()  # nothing half-heard from the dictation counts toward a wake word

    def _start_ipc(self, directory=None) -> None:
        if self._ipc_server is not None and self._ipc_server.running:
            return
        try:
            from abdoh.ipc_server import AbdohIpcServer

            self._ipc_server = AbdohIpcServer(self, directory=directory)
            self._ipc_server.start()
        except Exception:
            log.debug("Couldn't start Abdoh IPC server", exc_info=True)
            self._ipc_server = None

    def _stop_ipc(self) -> None:
        srv, self._ipc_server = self._ipc_server, None
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                log.debug("Couldn't stop Abdoh IPC server", exc_info=True)

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        log.info("Listening %s", "paused" if paused else "resumed")
        self._status_idle()

    def _status_idle(self) -> None:
        if self.listen_error:
            self.bus.emit("status", f"Error: {self.listen_error}")
        elif self.paused:
            self.bus.emit("status", "Paused")
        else:
            no_wake_word = isinstance(self.engine, NoWakeWord)
            self.bus.emit("status", "Hotkey only" if no_wake_word else "Listening")

    def _show_window(self) -> str:
        self.bus.emit("show")
        return ""

    def find_phone(self, what: str = "ring") -> str:
        """Find my phone (abdoh/phone/find.py): ring it, where it was last, or both."""
        import webbrowser

        from abdoh.phone.find import Finder, Places

        if getattr(self, "_places", None) is None:
            self._places = Places()  # its names are cached for the session
        service = self.phone
        finder = Finder(service.phones if service else None, service.hub if service else None,
                        webbrowser.open, self._places)  # fmt: skip
        try:
            return finder.act(what)
        except Exception:
            log.exception("Couldn't find the phone")
            return "Something went wrong looking for your phone."

    def _open_codoh(self) -> str:
        """ "Abdoh, open Codoh": focus standalone Codoh via IPC, or launch it if installed."""
        bridge = getattr(self, "codoh_bridge", None)
        if bridge is not None:
            if bridge.open_app():
                return Done("Opening Codoh.")
            return "Codoh isn't installed on this computer."
        self.bus.emit("show")
        self.bus.emit("page", "codoh")
        return Done("Opening Codoh.")

    def _stop_listening(self) -> str:
        """ "Stop listening": the conversation ends at once, not a word, and Abdoh doesn't
        listen for more (the wake word again). Not a pause: that's "pause listening"."""
        end_watch = getattr(self.router, "end_watch", None)
        if end_watch is not None:
            end_watch()  # a watch of the screen listens without the wake word: it ends too
        acting = getattr(self.router, "acting", None)
        if acting is not None and acting.keeps_listening:
            acting.set_listening(False)  # in a lesson: the wake word again; the role stays
        self._awaiting_answer = False
        return ""

    def _pause_listening(self) -> str:
        """ "Pause listening", and yes to "Pause listening?": nothing but "Abdoh, start
        listening" counts until then (the window says so too)."""
        end_watch = getattr(self.router, "end_watch", None)
        if end_watch is not None:
            end_watch()
        self.set_paused(True)
        self.bus.emit("history", f"Abdoh: {STOPPED_LISTENING}")
        return ""

    def _start_listening(self) -> str:
        self.set_paused(False)
        return "I'm listening again."

    def _reload_commands(self) -> str:
        error = self.router.registry.refresh(force=True)
        if error:
            return "Your commands file has an error."
        return f"Reloaded {len(self.router.registry.commands)} commands."

    # ----- speaking and handling requests -----

    def say(self, text: str) -> None:
        """Show text in the history and speak it (if voice replies are on). Never raises."""
        log.info("Abdoh: %s", text)
        if not self._quiet_turn or isinstance(text, Question):
            self.bus.emit("history", f"Abdoh: {text}")
        self._speak(text)

    def _say_now(self, text: str) -> None:
        """A command's "say" line, said at once while its other actions go on ("welcome back"
        while the YouTube video is found). Lines are said in order, one after the other."""
        self._answered = True
        self._said_now.append(text)
        before = self._say_thread

        def run() -> None:
            if before is not None:
                before.join()
            self.say(text)

        self._say_thread = threading.Thread(target=run, name="abdoh-say-now", daemon=True)
        self._say_thread.start()

    def _finish_saying_now(self) -> None:
        """Wait for the command's "say" lines to be said, before anything else is."""
        if self._say_thread is not None:
            self._say_thread.join()

    def _speak(self, text: str, prepared=None, always: bool = False) -> bool:
        """Say it, after you've finished talking and in one voice with everything else. False
        if it wasn't said (stopped meanwhile, or voice replies are off and it isn't `always`)."""
        self.earcons.stop_ticking()
        if self._phone_turn:  # a request from the phone: its reply is said there
            if self._interrupted.is_set():
                return False
            self._spoke = True
            self.bus.emit("phone_say", text)
            return True
        if not self._wait_for_floor() or not (self.voice_enabled or always):
            return False
        with self._voice_lock:  # one voice at a time: never two things over each other
            if self._interrupted.is_set():
                return False
            self._spoke = True
            self._said.append((time.monotonic(), text))  # Abdoh's own words, if heard back
            self.bus.emit("status", "Speaking")
            self._duck()  # the others stay down while Abdoh talks (also for typed requests)
            try:
                if prepared is not None:
                    self.speaker.play_prepared(prepared)
                else:
                    self.speaker.say(text)
            except Exception:
                log.exception("Could not speak")
                return False
            finally:
                self._quiet_since = time.monotonic()
            return True

    def _wait_for_floor(self) -> bool:
        """Wait while you are talking over a reply. False if the reply was stopped."""
        while not self._floor.wait(0.05):
            if self._interrupted.is_set() or self.stop_event.is_set():
                return False
        return not self._interrupted.is_set()

    def _speak_stream(self, sentences, started: float) -> str:
        """Speak a streamed (Claude) reply sentence by sentence; show it in the history once.
        A reply that works on for `claude.background_after_seconds` with nothing new to say,
        or whose AI asks for it (ACTION background), goes on in the background (story 187)."""
        from abdoh.jobs import END, NOTHING, Pump

        spoken: list[str] = []
        first = None
        self._reply_brain = getattr(self.router, "brain", None)
        pump = Pump(sentences, local=self._job_local, over=self._hold(self._reply_brain))
        self._detach_asked = ""
        after = float(self.cfg.claude.background_after_seconds or 0)
        last = time.monotonic()
        detached = False
        can_prefetch = (
            not self._phone_turn
            and self.voice_enabled
            and callable(getattr(self.speaker, "prepare", None))
            and callable(getattr(self.speaker, "play_prepared", None))
        )
        pending_item = NOTHING
        pending_audio = None
        asked_next = False
        try:
            pump.ask()
            asked_next = True
            while True:
                if pending_item is not NOTHING:
                    item, prepared = pending_item, pending_audio
                    pending_item, pending_audio = NOTHING, None
                else:
                    if not asked_next:
                        pump.ask()
                        asked_next = True
                    item = pump.get(STREAM_POLL_SECONDS)
                    prepared = None
                    if item is NOTHING:
                        if self._interrupted.is_set():
                            break  # don't wait for (or read) the rest of the answer
                        if self._hands.active:
                            last = time.monotonic()  # actively clicking/typing: never detach
                            continue
                        slow = after > 0 and time.monotonic() - last >= after
                        if self._detach_asked or slow:
                            detached = self._detach(pump, spoken)
                            if detached:
                                break
                            last = time.monotonic()  # it couldn't go: wait on
                        continue
                    asked_next = False
                if item is END:
                    break
                if isinstance(item, BaseException):
                    raise item
                sentence = item
                if not spoken:
                    first = time.perf_counter() - started
                    self._answered = True
                spoken.append(sentence)
                if not self._quiet_turn:
                    self.bus.emit("answer_part", sentence)
                # While sentence N plays, prefetch & pre-synthesize sentence N+1 in parallel so
                # the gap between consecutive sentences drops to ~0ms.
                pf_thread = None
                pf_cancel = threading.Event()
                pf_result: list = []
                if can_prefetch and not self._interrupted.is_set() and not self._detach_asked:
                    pump.ask()
                    asked_next = True

                    def _prefetch(cancel=pf_cancel, out=pf_result) -> None:
                        while not cancel.is_set() and not self._interrupted.is_set():
                            nxt = pump.get(0.02)
                            if nxt is NOTHING:
                                continue
                            if isinstance(nxt, str):
                                if cancel.is_set() or self._interrupted.is_set():
                                    out.append((nxt, None))
                                    return
                                try:
                                    prep = self.speaker.prepare(nxt)
                                except Exception:
                                    prep = None
                                out.append((nxt, prep))
                                return
                            out.append((nxt, None))
                            return

                    pf_thread = threading.Thread(
                        target=_prefetch, name="abdoh-tts-prefetch", daemon=True
                    )
                    pf_thread.start()
                self._speak(sentence, prepared=prepared)
                if pf_thread is not None:
                    pf_cancel.set()
                    # It may have the next sentence already and still be making its sound (a
                    # slower computer, a voice being loaded): it's said next, never dropped.
                    while pf_thread.is_alive() and not self._interrupted.is_set():
                        pf_thread.join(0.05)
                    if pf_result:
                        pending_item, pending_audio = pf_result[0]
                        asked_next = False
                last = time.monotonic()
                if self._interrupted.is_set():
                    break
                if self._detach_asked:
                    detached = self._detach(pump, spoken, ahead=pending_item)
                    if detached:
                        break
        except Exception:
            log.exception("Error while speaking a streamed reply")
            spoken.append(SORRY)
            self._speak(SORRY)
        finally:
            if pending_audio is not None and isinstance(pending_audio, tuple):
                stop_src = getattr(pending_audio[0], "stop", None)
                if stop_src is not None:
                    stop_src()
            if not detached:
                pump.close(wait=CLOSE_WAIT_SECONDS)  # stops Claude if we were interrupted
        text = " ".join(spoken)
        if text:
            log.info("Abdoh: %s", text)
            pending = getattr(self.router, "_yes_asked", None)
            asked = pending is not None
            if not self._quiet_turn or asked:
                self.bus.emit("history", f"Abdoh: {text}")
            if asked and self._phone_turn:  # "Send it?": Yes and No on the phone too
                self.bus.emit("phone_question", getattr(pending, "question", "") or text)
        if first is not None:
            total = time.perf_counter() - started
            log.info("Timing: Claude began after %.1fs, reply spoken after %.1fs", first, total)
        return text

    # ----- work in the background (abdoh/jobs.py, story 187) -----

    def _background_asked(self, title: str) -> None:
        """The AI asked for the reply to go on in the background (ACTION background)."""
        self._detach_asked = " ".join(str(title or "").split()) or self._request or "that"

    def _detach(self, pump, spoken: list[str], ahead=None) -> bool:
        """The reply goes on in the background: its AI's conversation leaves with it, Abdoh
        listens again. False when it can't (too many jobs already). `ahead`: what was read of
        it already but not said (a sentence, its end): that goes along."""
        from abdoh.jobs import NOTHING

        asked, self._detach_asked = self._detach_asked, ""
        if self._hands.active:
            log.info("Abdoh is using the mouse and keyboard: keeping this reply in the foreground")
            return False
        if self.jobs.too_many():
            log.info("Too much going on in the background: this reply waits")
            return False
        stops = []
        detach = getattr(self._reply_brain, "detach", None)
        seconds = max(60.0, float(self.cfg.claude.background_minutes) * 60)
        try:
            stop = detach(seconds) if detach is not None else None
        except Exception:
            log.exception("Couldn't move the reply to the background")
            stop = None
        if stop is not None:
            stops.append(stop)
        router_detached = getattr(self.router, "detached", None)
        if router_detached is not None:
            stops.append(router_detached())
        stops.append(pump.close)
        job = self.jobs.add(asked or self._request, self.phone_now(), stops)
        job.named = bool(asked)
        pump.job = job
        if ahead is not None and ahead is not NOTHING:
            pump.give_back(ahead)
        threading.Thread(target=self._finish_in_background, args=(job, pump),
                         name="abdoh-job", daemon=True).start()  # fmt: skip
        if (not asked or not spoken) and job.status == "running":  # not when it's done already
            self._speak(GOES_ON)
            spoken.append(GOES_ON)
        return True

    def _finish_in_background(self, job, pump) -> None:
        """Read the rest of a reply that went to the background, then say what came of it."""
        from abdoh.jobs import END

        said, failed = [], False
        try:
            while job.status == "running":
                pump.ask()
                item = pump.get(None)
                if item is END:
                    break
                if isinstance(item, BaseException):
                    log.error("Background work failed: %s", item)
                    failed = True
                    break
                if isinstance(item, Failed):  # the AI couldn't answer: why
                    failed = True
                said.append(str(item))
        finally:
            pump.close()
        if job.status != "running":
            log.info("Background work stopped: %s", job.title)
            return
        self.jobs.finish(job, "failed" if failed else "done")
        self._job_done(job, " ".join(said).strip(), failed)

    def _job_done(self, job, answer: str, failed: bool) -> None:
        name = job.title if getattr(job, "named", False) else f"what you asked: {job.title}"
        if getattr(job, "answer_only", False) and answer:
            text = f"I couldn't finish that. {answer}" if failed else answer
        elif failed:
            text = f"I couldn't finish {name}. {answer}".strip()
        elif answer:
            text = f"Done with {name}. {answer}"
        else:
            text = f"I couldn't finish {name}: {NO_ANSWER}"
        board = "\n\n".join(job.board.values())
        done = getattr(self.router, "background_done", None)
        if done is not None:
            done(job.title, answer, board)  # the next question knows what came of it
        self._keep_exchange(f"(in the background) {job.title}", answer, typed=True)
        if self._should_notify_phone(job.phone):
            self.bus.emit("phone_notify", {"title": "Abdoh", "text": text, "for": job.phone,
                                           "note": False})  # fmt: skip
        self.say_later(text, sound="notice")

    def _should_notify_phone(self, phone: str = "") -> bool:
        """Notify the phone only when the task came from a phone, or when the user isn't
        actively at the laptop with Abdoh open (away / idle / locked)."""
        if phone:
            return True
        if self._window_open or self._is_window_focused():
            return False
        try:
            return bool(self._presence_now().away)
        except Exception:
            return False

    def _waiting_for_ok(self) -> bool:
        """Whether Abdoh is actively waiting for a yes/no confirmation from the user."""
        if self._browser_paused is not None:
            return True
        from abdoh.system_skills import CONFIRM_SECONDS

        now = time.monotonic()
        asked = getattr(self.router, "_yes_asked", None)
        if asked is not None and now - asked.at <= CONFIRM_SECONDS:
            return True
        pause_at = getattr(self.router, "_pause_asked", None)
        if pause_at is not None and now - pause_at <= CONFIRM_SECONDS:
            return True
        return False

    def stop_jobs(self, words: str = "") -> str:
        """Stop background work ("stop the analysis"): what to say."""
        stopped = self.jobs.stop(words)
        if not stopped:
            return "There's nothing like that going on in the background."
        names = ", ".join(j.title for j in stopped)
        return f"Stopped {names}."

    def say_again(self, text: str) -> bool:
        """Say one of the replies once more, because you asked (also with voice replies off). Not
        a new message in the conversation; the hotkey stops it. False: busy, not said."""
        if not self._handle_lock.acquire(blocking=False):
            return False

        def run() -> None:
            try:
                self._interrupted.clear()
                self._floor.set()
                self._answered = True  # a notice, not an answer being thought about
                self._speak(text, always=True)
                self._unduck_unless_listening()
                self._status_idle()
            finally:
                self._handle_lock.release()

        threading.Thread(target=run, name="abdoh-say-again", daemon=True).start()
        return True

    def announce(self, text: str, phone: str = "") -> None:
        """Something finished on its own (a timer): get attention, then say it. Set from a
        phone (`phone`: its id), it rings there, and is only shown here; on the laptop when
        that phone can't be reached (no page open, no notifications)."""
        if phone and self._ring_on_phone(text, phone):
            return
        with self._handle_lock:
            self._interrupted.clear()
            self.earcons.play("alarm")  # even when voice replies are off
            self.stop_event.wait(self.ALARM_SECONDS)  # let the alarm finish before speaking
            self._say_or_show(text)
            self._unduck_unless_listening()
            self._status_idle()

    def remind(self, text: str, phone: str = "") -> None:
        """A reminder is due. Set from a phone, it rings there (announce). Set here, it's said
        here, and with `reminders_to_phone` also comes to every paired phone (story 185)."""
        if not phone:
            self.to_phones(text, "Reminder")
        self.announce(text, phone)

    def _calendar_or_none(self):
        finder = getattr(self.router, "_calendar", None)
        try:
            return finder() if finder is not None else None
        except Exception:
            log.debug("No calendar", exc_info=True)
            return None

    def _reminders_set(self) -> list[dict]:
        reminders = getattr(getattr(self.router, "computer", None), "_reminders", None)
        return reminders.items() if reminders is not None else []

    def _memory_changed(self) -> None:
        self.ahead.compose()  # it may be something on a day
        self.bus.emit("memory", None)  # the Memory page refreshes

    @property
    def calendar_heads_up(self):
        """Abdoh speaks up before calendar events (story 186): made on first use."""
        heads_up = getattr(self, "_heads_up", None)
        if heads_up is None:
            from abdoh.heads_up import HeadsUp

            heads_up = self._heads_up = HeadsUp(
                self._calendar_or_none, lambda: self.cfg.calendar_heads_up_minutes, self._event_soon
            )
        return heads_up

    def _event_soon(self, text: str, event: dict) -> None:
        """An event starts soon: a soft sound and the words once Abdoh is free (never over a
        reply), its link in the chat, and on the phones too."""
        self.to_phones(text, "Calendar", tag=f"event-{event.get('id', '')}")
        start = event.get("start")

        def still() -> bool:  # said late (a long conversation): only while it hasn't started
            return start is None or datetime.now().astimezone() < start + timedelta(minutes=1)

        self.say_later(text, still, sound="notice")
        if event.get("link"):
            self.bus.emit("history", f"Abdoh: {event['title']}: {event['link']}")

    def to_phones(self, text: str, title: str, tag: str = "alarm", force: bool = False) -> None:
        """Something Abdoh says by itself (a reminder, an event soon) also rings on the
        owner's phones: a notification, or the open app rings. Never for a phone request."""
        if (not force and not self.cfg.reminders_to_phone) or self.phone is None:
            return
        self.bus.emit("phone_reminder", {"text": text, "title": title, "tag": tag})

    def _ring_on_phone(self, text: str, phone: str) -> bool:
        service = self.phone
        if service is None:
            return False
        try:
            reachable = service.hub.here(phone) or service.push.has(phone)
        except Exception:
            log.exception("Couldn't tell whether the phone can be reached")
            reachable = False
        if not reachable:
            log.info("The phone can't be reached: it rings here instead")
            return False
        log.info("Ringing on the phone: %s", text)
        self.bus.emit("history", f"Abdoh: {text}")  # shown here, quietly: the owner is away
        self.bus.emit("phone_alarm", {"text": text, "for": phone})
        return True

    def alarms(self) -> list[dict]:
        """The running timers and reminders, soonest first (the phone's controls)."""
        computer = getattr(self.router, "computer", None)
        found = []
        for source in ("timers", "_reminders"):
            items = getattr(getattr(computer, source, None), "items", None)
            if items is not None:
                found.extend(items())
        if self.wake is not None:
            found.extend(self.wake.store.items())
        return sorted(found, key=lambda item: item["at"])

    def cancel_alarm(self, key: str) -> bool:
        """Cancel the timer or reminder with that id: False when it's gone."""
        computer = getattr(self.router, "computer", None)
        for source in ("timers", "_reminders"):
            cancel = getattr(getattr(computer, source, None), "cancel", None)
            if cancel is not None and cancel(key):
                log.info("Cancelled a timer or reminder from the phone")
                return True
        return self.wake is not None and self.wake.store.cancel(key)

    def more_time(self, key: str) -> bool:
        """Five minutes more for the timer with that id, ten for the reminder. False: it's
        gone."""
        computer = getattr(self.router, "computer", None)
        for source, seconds in (("timers", 300), ("_reminders", 600)):
            more = getattr(getattr(computer, source, None), "more", None)
            if more is not None and more(key, seconds):
                return True
        return False

    # ----- keys that work in every app (ABDOH_EPIC_27.md) -----

    def start_hotkeys(self) -> None:
        """From now on Abdoh listens to its hotkeys (the app only: nothing else asks for them)."""
        from abdoh_core.win_events import Hotkeys

        self.hotkeys = Hotkeys(self._hotkey_pressed)
        self.use_hotkeys()

    def use_hotkeys(self, changed: dict[str, str] | None = None) -> dict[str, str]:
        """The hotkeys as they're set now, with `changed` ones tried out. {name: why not}."""
        if self.hotkeys is None:
            return {}
        errors = self.hotkeys.set({**self.shortcuts.everywhere(), **(changed or {})})
        for name, error in errors.items():
            log.warning("No hotkey for %s: %s", name, error)
        return errors

    @functools.cached_property
    def shortcuts(self):
        """Every shortcut, and yours (abdoh/shortcuts.py)."""
        from abdoh.shortcuts import book

        return book(self.cfg, self.use_hotkeys, lambda view: self.bus.emit("shortcuts", view))

    def _hotkey_pressed(self, name: str) -> None:
        if name == "talk":
            self.push_to_talk()
        elif name == "quick":
            self.bus.emit("quick")  # the window shows it at once, while the key still counts
        elif name.startswith("command:"):
            self.bus.request("command", name.removeprefix("command:"))
        elif name.startswith("mode:"):  # the keys of the mode that's on: back to normal
            mode = name.removeprefix("mode:")
            on = getattr(self.modes, "current", None) or ""
            self.bus.request("mode", "" if on.casefold() == mode.casefold() else mode)

    # ----- what starts by itself (abdoh/starts.py) -----

    @functools.cached_property
    def starts(self):
        from abdoh.starts import SCREEN, Starts, StartStore
        from abdoh.starts_windows import WindowsNews

        def in_control() -> bool:
            return self._control_mode_on() or self._hands.active

        starts = Starts(
            StartStore.of(self.cfg.app_dir),
            self._can_start,
            lambda start: self.bus.request("start", start.id),
            windows=WindowsNews(self.cfg.app_dir, lambda app: starts.opened(app),
                                lambda: starts.changed(SCREEN), in_control),
            mode=lambda: getattr(self.modes, "current", None),
            end=lambda start: self.bus.request("start_ended", start.id),
        )  # fmt: skip
        return starts

    def use_starts(self, later: bool = False) -> None:
        """Listen for what they wait for; without a file there's nothing to listen for.
        `later`: on a thread of its own, Abdoh is starting."""
        if not (self.cfg.app_dir / "starts.json").exists():
            return
        if later:
            threading.Thread(target=self.use_starts, name="abdoh-starts", daemon=True).start()
            return
        try:
            self.starts.use()
        except Exception:
            log.exception("Couldn't listen for what starts by itself")

    def _start_over(self, start_id: str, ended: bool = False) -> None:
        """Back to normal: the app a mode was on for closed (`ended`), or you didn't want it now."""
        start = self.starts.store.get(start_id)
        on = getattr(self.modes, "current", None) or ""
        if start is None or on.casefold() != start.name.casefold():
            return
        try:
            self.modes.deactivate()
        except Exception:
            log.exception("Couldn't switch the mode off")
            return
        why = f"{start.when['app']} closed" if ended else "as you wanted"
        self.bus.emit("history", f"Abdoh: {start.what} is off again: {why}.")

    def _can_start(self, kind: str, name: str) -> bool:
        """It's there, and it doesn't need your words."""
        from abdoh.starts import MODE, why_not

        if kind == MODE:
            return self.modes is not None and self.modes.find(name) is not None
        registry = self.router.registry
        registry.refresh()
        command = next((c for c in registry.commands if c.name.casefold() == name.casefold()), None)
        return command is not None and not why_not(command)

    @functools.cached_property
    def _starts_by_voice(self):
        from abdoh.starts import StartsByVoice

        return StartsByVoice(self.starts.store, self._what_can_start)

    def _what_can_start(self):
        from abdoh.starts import SCREEN, There, why_not

        apps = getattr(getattr(self.router, "computer", None), "apps", None)
        modes = self.modes.modes() if self.modes is not None else []
        windows = self.starts.windows

        def app(name: str) -> str:
            found = apps.find(name) if apps is not None else None
            return found.name if found is not None else name

        def connected(how: str) -> dict[str, str]:
            try:
                return windows.screens() if how == SCREEN else windows.sounds()
            except Exception:
                log.exception("Couldn't look at what's connected")
                return {}

        return There(
            commands={c.name: why_not(c) for c in self._commands()},
            modes=[m.name for m in modes],
            timed=[(m.name, at) for m in modes for at in m.schedule],
            app=app, connected=connected,
        )  # fmt: skip

    def _claude_start(self, arg: str) -> tuple[bool, str]:
        """Claude: ACTION start: when something starts by itself (abdoh/starts.py). (done, what
        to say)."""
        done, said = self._starts_by_voice.do(arg)
        if done:
            self._starts_changed()
        return done, said

    def _starts_changed(self) -> None:
        self.use_starts(later=True)
        self.bus.emit("commands", None)  # their pages show it
        self.bus.emit("modes", None)

    def _phone_starts(self) -> list[dict]:
        """What starts by itself, for the phone's list."""
        there = [s for s in self.starts.store.all() if self._can_start(s.kind, s.name)]
        return [{"id": s.id, "name": s.what, "text": s.view()["text"], "on": s.on} for s in there]

    def _switch_start(self, start_id: str, on: bool) -> bool:
        if self.starts.store.change(start_id, on=on, skip="") is None:
            return False
        self._starts_changed()
        return True

    def _tell_started(self, start, note: str) -> None:
        """The small note, with "Not today" and "Turn off" (in the window), or from the tray when
        the window is closed. In quiet hours only the conversation shows it."""
        from abdoh_core.quiet import in_quiet_hours

        quiet = self.cfg.quiet_hours_on and in_quiet_hours(datetime.now(), self.cfg.quiet_hours)
        self.bus.emit("started", {"id": start.id, "text": note, "quiet": quiet})

    def _start_by_itself(self, start_id: str) -> None:
        """One whose time it is: after what Abdoh does now, like everything asked of it."""
        from abdoh.commands.actions import ActionError
        from abdoh.starts import MODE, because

        start = self.starts.store.get(start_id)
        if start is None or not self._can_start(start.kind, start.name):
            return  # changed or deleted while it waited
        note = f"{start.what} started by itself: {because(start.when)}."
        if start.kind != MODE:
            command = next(c.name for c in self.router.registry.commands
                           if c.name.casefold() == start.name.casefold())  # fmt: skip
            self._tell_started(start, note)
            self.handle_text(command, command=command, itself=note)
            return
        mode = self.modes.find(start.name)
        if (getattr(self.modes, "current", None) or "").casefold() == mode.name.casefold():
            return  # it's on
        try:
            reply = self.modes.activate(mode.name, adapt=True, tell=True)  # nobody to ask
        except ActionError as e:
            reply = str(e)
        except Exception:
            log.exception("Couldn't switch the mode")
            reply = SORRY
        usual = f"{mode.name} mode."
        own_words = not str(reply).startswith(usual)
        more = "" if own_words else str(reply).removeprefix(usual).strip()
        self.bus.emit("history", f"Abdoh: {note} {more}".strip())
        self._tell_started(start, note)
        if own_words:
            self.say_later(str(reply))

    def push_to_talk(self) -> None:
        """The hotkey: stop a reply that's being spoken, otherwise listen for one request."""
        if self.wake is not None and self.wake.up():
            return  # it answers a wake-up call
        if self._handle_lock.locked():
            self._stopped_by_you()
        elif self._recording:
            return  # already listening to you
        elif self.listen_error:
            self.bus.emit("history", f"Abdoh: Voice input isn't available ({self.listen_error}).")
        else:
            self._listen_now.set()

    def _take_listen_now(self) -> bool:
        if self._listen_now.is_set():
            self._listen_now.clear()
            self._via_hotkey = True
            return True
        return False

    def _duck(self) -> None:
        """Other apps go quieter or pause: you're about to talk to Abdoh."""
        if self.ducker is None or not self.cfg.duck_others:
            return
        media_action = getattr(self.cfg, "wake_media_action", "duck")
        call_action = getattr(self.cfg, "wake_call_action", "duck")
        if media_action == "nothing" and call_action == "nothing":
            return
        try:
            if getattr(self.ducker, "supports_actions", False):
                self.ducker.duck(
                    self.cfg.duck_percent,
                    media_action=media_action,
                    call_action=call_action,
                )
            else:
                self.ducker.duck(self.cfg.duck_percent)
        except Exception:
            log.exception("Couldn't lower or pause the other apps")

    def _unduck(self) -> None:
        if self.ducker is None:
            return
        resume = not self._media_touched
        self._media_touched = False
        try:
            if getattr(self.ducker, "supports_actions", False):
                self.ducker.release(resume_media=resume)
            else:
                self.ducker.release()
        except Exception:
            log.exception("Couldn't restore the other apps")

    def _unduck_unless_listening(self) -> None:
        """The others get their volume back, unless a spoken conversation is still going on
        (the main loop gives it back when that ends): Abdoh hears you, waits for your answer,
        or is about to answer what you said over it."""
        talking = self._recording or self._awaiting_answer or self._your_turn
        if not (talking or self._codoh_talks):
            self._unduck()

    def hold_others(self, on: bool) -> None:
        """Codoh says a notice with its own voice (ipc_server's /ipc/hold): the other apps pause
        or go quieter for it as for Abdoh's own words, and come back after it, unless you're
        talking with Abdoh by then (that conversation gives them back when it ends)."""
        if bool(on) == self._codoh_talks:
            return
        self._codoh_talks = bool(on)
        log.info("Codoh is talking: the others stay down" if on else "Codoh stopped talking")
        if on:
            self._duck()
        elif not self._handle_lock.locked():  # else the reply being said gives them back
            self._unduck_unless_listening()

    def _on_listen(self) -> None:
        if self._quiet_wake:  # paused: no sound, nothing lowered, only "start listening" counts
            self._recording = True
            return
        self._duck()
        self._recording = True
        self._interrupted.clear()
        self.bus.emit("status", "Listening to you...")
        self.earcons.play("ready" if self._soft_chime else "listening")

    def _heard_nothing(self, loudest: int) -> None:
        """Nothing was said after the hotkey or Claude's question. If you pressed the hotkey
        and the mic was nearly silent, say so: it's probably muted."""
        if self.wake is not None and self.wake.calling():
            return  # it calls again by itself
        log.info("Heard nothing (loudest sound %d of 32768)", loudest)
        if self._via_hotkey and loudest < QUIET_MIC_PEAK:
            self.say(MIC_TOO_QUIET)

    def stop_speaking(self) -> None:
        """Interrupt the current reply."""
        log.info("Stop speaking")
        self._interrupted.set()
        if self._hands.active:
            self._hands.stop("said")
        self.earcons.stop_ticking()
        self.speaker.stop()
        stop_work = getattr(self.router, "stop_work", None)
        if stop_work is not None:  # the agent's task too (ACTION work)
            stop_work()
        now = getattr(self.router, "brain", None)
        for brain in [now] if self._reply_brain in (now, None) else [now, self._reply_brain]:
            stop = getattr(brain, "stop_now", None)
            if stop is None:  # Claude stops at once, also in the middle of a long search
                continue
            try:
                stop()
            except Exception:
                log.debug("Couldn't stop Claude at once", exc_info=True)

    def _stopped_by_you(self) -> None:
        """The window's Stop, the tray or the hotkey: the reply ends, and whatever Abdoh is
        hearing over it right now (someone in the room, say) isn't taken as a request."""
        if self.wake is not None and self.wake.up():
            return  # it stops a wake-up call, everywhere
        self._you_stopped = True
        self.stop_speaking()

    def _thinking(self) -> None:
        """A slow request (Claude) started: show it and tick until the answer comes."""
        self.bus.emit("status", "Thinking...")
        if self.voice_enabled and not self._phone_turn:
            self.earcons.start_ticking("thinking")

    def handle_text(
        self,
        text: str,
        voice: bool = False,
        aside: bool = False,
        woken=False,
        phone=False,
        spoken=False,
        files=None,
        camera: str = "",
        screen: bool = False,
        command: str = "",
        itself: str = "",
    ) -> str:
        """Route one request and speak the reply. Never raises.

        `voice`: the request was spoken, so if Claude's reply ends with a question, Abdoh
        listens for the answer next (no wake word needed). `aside`: it was said right after a
        reply, without the wake word, so it may be meant for someone else in the room. `woken`: it
        came after the wake word, which a video or people talking can set off by mistake (True,
        or how clearly the name was heard: (score, voice check or None)). `phone`: it came from
        the phone (abdoh/phone): the reply goes there, and nothing is said here (True, or the
        phone's id). `spoken`: it was said into the phone, not typed (the laptop doesn't listen
        afterwards). `files`: what came with it (full paths on this computer).
        `camera`: the phone camera's picture with it, or (`screen`) a screenshot of the phone.
        `command`: run this one of your commands; `text` is what the conversation shows.
        `itself`: it started by itself (abdoh/starts.py), and this says why: it's shown, and only
        what the command itself says is spoken.
        """
        with self._handle_lock:
            self._phone_turn = self.router.phone = bool(phone)
            self._phone_asker = phone if isinstance(phone, str) else ""
            self.router.sent_files = list(files or [])
            self.router.phone_camera = str(camera or "") if phone else ""
            self.router.phone_screen = bool(screen and phone)
            if phone:
                self._phone_app = ""  # a new request: nothing opened for it yet
            try:
                return self._handle_text(text, voice, aside, woken, phone, spoken, command, itself)
            finally:
                self._phone_turn = self.router.phone = False
                self._phone_asker = ""
                self.router.sent_files = []
                self.router.phone_camera = ""
                self.router.phone_screen = False

    def phone_now(self) -> str:
        """The phone whose request is being handled ("" for the laptop's): a timer or reminder
        set now rings on it."""
        return self._phone_asker if self._phone_turn else ""

    def _handle_text(
        self, text: str, voice: bool, aside: bool, woken, phone: bool, spoken: bool = False,
        command: str = "", itself: str = "",
    ) -> str:  # fmt: skip
        self._interrupted.clear()
        self._hands.reset()  # a previous turn's stop must never block a new request
        self._you_stopped = False
        self._floor.set()
        self._quiet_turn = bool(voice and not phone and getattr(self.router, "control_mode", False))
        # A new reply: the voice watch starts afresh. It fired for the one you just talked
        # over, and the next reply can follow straight on, with no idle moment to reset it.
        self._watching = False
        self._spoke = self._answered = False
        self._media_touched = False
        self._said_now, self._say_thread = [], None
        self._request = text
        self._turn_uncertain_wake = bool(isinstance(woken, tuple) and woken[0] < CLEAR_WAKE)
        replace_you, self._replace_you = self._replace_you, False
        self._turn_board = {}
        if not itself:
            self._talked_before = self._last_exchange
            self._last_exchange = time.monotonic()  # you're talking with Abdoh
        if not phone and not itself:
            self._brief_first()
        you = "Abdoh" if itself else "You (phone)" if phone else "You"
        log.info("%s: %s", you, itself or text)
        event_kind = "history_replace" if replace_you and not phone else "history"
        if not self._quiet_turn:
            self.bus.emit(event_kind, f"{you}: {itself or text}")
        self.bus.emit("status", "Thinking...")
        started = time.perf_counter()
        watcher = self._watch_reply() if voice else None
        kept = ""  # the answer, for the week's conversations
        try:
            try:
                maybe = {"aside": aside} if aside else {"woken": woken} if woken else {}
                if itself:
                    reply = self.router.run_command(command, alone=True)
                elif command:
                    reply = self.router.run_command(command)
                else:
                    reply = self._to_wake_call(text, voice, phone, woken, spoken)
                if reply is None:
                    reply = self.router.handle(text, **maybe)
            except Exception:
                log.exception("Error handling %r", text)
                reply = SORRY
            self._finish_saying_now()
            if isinstance(reply, str):
                spent = time.perf_counter() - started
                log.info("Timing: answered in %.2fs, without Claude", spent)
                said_now = " ".join(self._said_now)
                kept = str(reply) or said_now or ("Done." if isinstance(reply, Done) else "")
                if isinstance(reply, Done) and not reply and said_now:
                    pass  # the command's own "say" lines were said already: no done sound
                elif itself and (isinstance(reply, Question) or not reply):
                    if reply:  # nobody asked for it, so nobody is there to answer
                        self.bus.emit("history", f"Abdoh: {reply}")
                elif isinstance(reply, Done) and self.cfg.confirm_actions != "words":
                    self._done(reply)  # "open Spotify": done, no words needed
                elif reply:
                    self._answered = True
                    self.say(reply)
                if phone and isinstance(reply, Question) and not self._interrupted.is_set():
                    self.bus.emit("phone_question", str(reply))  # Yes and No on the phone
                if voice and isinstance(reply, Question) and not self._interrupted.is_set():
                    self._awaiting_answer = True  # "Shut down the computer?": just answer
                    self._answer_wait, self._soft_chime = ANSWER_WAIT_SECONDS, False
            else:
                # Not when it may not be for Abdoh (said without the wake word, or the name was
                # heard faintly: a phone call, the TV): "Let me think" would break in on it.
                unsure = aside or (isinstance(woken, tuple) and woken[0] < CLEAR_WAKE)
                filler = threading.Timer(FILLER_SECONDS, self._still_working)
                filler.daemon = True
                if not unsure:
                    filler.start()
                try:
                    reply = self._speak_stream(reply, started)
                finally:
                    filler.cancel()
                turn = getattr(self.router, "last_turn", None)
                acted = bool(turn is not None and turn.actions)
                kept = reply or (_what_was_done(turn.actions) if acted else "")
                if getattr(turn, "ignored", False):
                    kept = ""  # not meant for Abdoh: not part of the conversation
                if acted and not reply:
                    self._done(_what_was_done(turn.actions))  # Claude did it without a word
                elif woken and not reply and getattr(turn, "ignored", False):
                    self._sound("unclear")  # not for it: say it again if it was
                if voice and not getattr(turn, "failed", False):  # not after "the limit"
                    self._listen_for_more(reply, acted)
        finally:
            self._quiet_turn = False
            if watcher is not None:
                watcher()
            done = getattr(self.voice_watch, "reply_done", None)
            if done is not None:
                done()  # no false alarm this time: the watch eases off
        if not itself:
            self._keep_exchange(text, kept, typed=not (voice or spoken))
        self.earcons.stop_ticking()
        if not voice:
            self._unduck_unless_listening()  # a typed request: its reply is over
        self._quiet_for_hearing()
        if voice and not phone:
            self._whom_it_was_for(text, aside)
        self._status_idle()
        return reply

    def _whom_it_was_for(self, text: str, aside) -> None:
        """What was heard and wasn't for Abdoh leaves the conversation again (the window shows
        it faintly, to put a mistake right), and doesn't keep the microphone open."""
        ignored = bool(getattr(self.router, "ignoring", False))
        talk = getattr(self.router, "talk", None)
        if talk is not None:
            talk.add(text, not ignored)
        if not ignored:
            return
        self.bus.emit("not_for_me", text)
        if aside:
            self.router.wasnt_for_me()
            self._last_exchange = self._talked_before

    def meant_you(self, text: str) -> None:
        """ "It was for you" in the window: it's answered after all."""
        self.router.talk.was_mine(text)
        self.handle_text(text)

    def _to_wake_call(self, text: str, voice, phone, woken, spoken) -> str | None:
        """Your answer to a wake-up call that's ringing (story 344B); None: it isn't one."""
        if self.wake is None:
            return None
        return self.wake.heard(text, voice, self._phone_asker if phone else "", woken, spoken)

    def _sound(self, name: str) -> None:
        if self.voice_enabled:
            self.earcons.play(name)

    # ----- the week's conversations (conversations.py) -----

    def _conversations(self):
        from abdoh.conversations import Conversations

        return Conversations.of(self.cfg)

    def _keep_exchange(self, request: str, answer: str, typed: bool) -> None:
        """Your request and Abdoh's answer go into today's conversation (with memory and
        "Keep conversations" on). Never raises."""
        from abdoh.conversations import keeping

        if not keeping(self.cfg) or not answer:
            return
        try:
            mode = getattr(getattr(self.router, "modes", None), "current", None) or ""
            acting = getattr(self.router, "acting", None)
            role = acting.current.name if acting is not None and acting.current else ""
            board = "\n\n".join(self._turn_board.values())
            if self._conversations().add(request, answer, typed, mode, role, board):
                self.bus.emit("conversations", None)  # the Memory page refreshes
        except Exception:
            log.exception("Couldn't keep the conversation")

    # The summary of a finished day (day_summary.py) can wait: not right after Abdoh starts, nor
    # while you talk with it; when no AI can answer now, half an hour later.
    SUM_UP_AFTER = 120.0
    SUM_UP_AGAIN = 1800.0
    SUM_UP_SECONDS = 240.0  # the most the AI may take
    SUM_UP_TRIES = 3  # answers that aren't a summary; then what you asked is kept instead

    def _sum_up_days(self, now: float) -> None:
        """One finished day at a time, the latest first (called every half minute)."""
        from abdoh.conversations import keeping

        if self._sum_next is None:
            self._sum_next = now + self.SUM_UP_AFTER
        if self._summing or now < max(self._sum_next, self._last_exchange + self.SUM_UP_AFTER):
            return
        if not keeping(self.cfg) or self.router.brain is None:
            return
        days = self._conversations().unsummarized()
        if days:
            self._summing = True
            threading.Thread(
                target=self._sum_up, args=(days[0],), name="abdoh-day-summary", daemon=True
            ).start()

    def _sum_up(self, day: date) -> None:
        from abdoh.claude.brain import BrainError, enter_apart
        from abdoh.day_summary import plain, summarize

        def ask(prompt: str) -> str:
            brain = self.router.brain
            with enter_apart(brain, self.SUM_UP_SECONDS, raw=True):  # no tools, no conversation
                return "".join(brain.stream(prompt))

        kept = self._conversations()
        try:
            exchanges = kept.day(day)
            known, learn = self._learn_from(day)
            summary = summarize(day, exchanges, ask, known, learn)
            if summary is None:
                tries = self._sum_unclear[day] = self._sum_unclear.get(day, 0) + 1
                log.warning("The AI's answer was no summary of %s (%d)", day, tries)
                if tries >= self.SUM_UP_TRIES:
                    summary = plain(day, exchanges)
            if summary is not None and kept.save_summary(summary):
                log.info("Summed up %s", day)
                self.bus.emit("conversations", None)  # the Memory page refreshes
        except BrainError as e:
            log.info("Couldn't sum up %s now: %s", day, e)
            self._sum_next = time.monotonic() + self.SUM_UP_AGAIN
        except Exception:
            log.exception("Couldn't sum up %s", day)
            self._sum_next = time.monotonic() + self.SUM_UP_AGAIN
        finally:
            self._summing = False

    def _learn_from(self, day: date) -> tuple[str, Callable | None]:
        """(what the memory has, what to do with the facts and dates of that day), for its
        summary; None with learn_from_days off."""
        from abdoh.day_summary import FACT_ALIKE
        from abdoh.memory import Memory, MemoryChangeError, nearly_full

        if not (self.cfg.memory and self.cfg.learn_from_days):
            return "", None
        memory, notes = Memory(self.cfg.app_dir / "memory.yaml"), self.ahead.notes
        known = [f"- {e.text}" for e in memory.entries() if e.kind == "fact"]
        known += [f"- {n['date']}: {n['text']}" for n in notes.all()]

        def learn(facts: list[str], dates: list[tuple[date, str]]) -> None:
            for fact in facts:
                try:  # what you tell it yourself keeps its room
                    entries = memory.load()
                    if nearly_full(entries) or memory.find(fact, entries, FACT_ALIKE):
                        continue
                    memory.add(fact, own=True)
                except MemoryChangeError as e:
                    log.info("Didn't keep a fact of %s: %s", day, e)
            for when, what in dates:
                notes.add(when, what, said=day)
            if facts or dates:
                log.info("Learned from %s: %d facts, %d dates", day, len(facts), len(dates))
                self._memory_changed()

        return "\n".join(known), learn

    def _heard_unclear(self, audio: bytes) -> None:
        """You spoke after the wake word but no words came out. A soft sound, no words and no
        listening afterwards (it may have been talk on the phone or in the room); the next
        request to Claude says so. With keep_unclear_clips, the recording is kept for a day."""
        from abdoh.audio.recorder import peak

        loudest = peak(audio)
        kept = ""
        if self.cfg.keep_unclear_clips:
            from abdoh.audio.unclear import save_clip

            try:
                kept = f"; kept as {save_clip(self._clips_folder(), audio).name}"
            except OSError as e:
                log.warning("Couldn't keep the unclear recording: %s", e)
        log.info(
            "Heard %.1fs after the wake word but no words (loudest %d of 32768, %.0f dB)%s",
            len(audio) / BYTES_PER_SECOND,
            loudest,
            20 * math.log10(max(loudest, 1) / 32768),
            kept,
        )
        heard = getattr(self.router, "heard_unclear", None)
        if heard:
            heard()
        if not self._quiet_wake:
            self._sound("unclear")

    def _missed_after_wake(self, audio: bytes) -> None:
        """After the wake word nothing was taken for speech, but there was some sound: maybe
        you, too quietly or after the few seconds it waits. With keep_unclear_clips it's kept
        for a day, to check why. Claude hears of it, so "did you hear me?" gets an honest
        answer. No sound: it may have been the TV."""
        if self.cfg.keep_unclear_clips:
            from abdoh.audio.unclear import save_clip

            try:
                log.info("Kept it as %s", save_clip(self._clips_folder(), audio).name)
            except OSError as e:
                log.warning("Couldn't keep the recording: %s", e)
        heard = getattr(self.router, "heard_unclear", None)
        if heard:
            heard()

    def _clips_folder(self):
        from abdoh.audio.voicecheck import VOICE_DIR

        return self.cfg.app_dir / VOICE_DIR

    def _warm_speech(self) -> None:
        """Warm the speech model in the background (see Transcriber.keep_warm)."""
        warm = getattr(self.transcriber, "keep_warm", None)
        if warm is None or self._warming:
            return
        self._warming = True

        def run() -> None:
            try:
                warm()
            finally:
                self._warming = False

        threading.Thread(target=run, name="abdoh-warm-speech", daemon=True).start()

    def _housekeeping(self) -> None:
        while not self.stop_event.wait(HOUSEKEEPING_SECONDS):
            try:
                self._housekeeping_tick()
            except Exception:
                log.exception("Housekeeping failed")

    def _housekeeping_tick(self, wall: float | None = None, now: float | None = None) -> None:
        """Keep the speech model warm (every few minutes, and right after the computer wakes
        from sleep: Windows moves an idle model out of memory) and delete unclear clips older
        than a day (hourly). `wall`: time.time(); `now`: time.monotonic()."""
        wall = time.time() if wall is None else wall
        now = time.monotonic() if now is None else now
        slept = self._last_tick is not None and wall - self._last_tick > 3 * HOUSEKEEPING_SECONDS
        self._last_tick = wall
        if slept:
            log.info("The computer woke up: warming the speech model")
        computer = getattr(self.router, "computer", None)
        timers = getattr(computer, "timers", None)
        reminders = getattr(computer, "_reminders", None)
        for what, do in (
            # what slept with the computer
            ("the timers", lambda: timers is not None and timers.ring_overdue()),
            ("the reminders", lambda: reminders is not None and reminders.ring_overdue()),
            ("the first AI", lambda: self._first_ai_again(now)),
            ("what's ahead", self.ahead.tick),
            ("the days' summaries", lambda: self._sum_up_days(now)),
            ("the morning brief", self._brief_by_itself),
            ("the watches", lambda: self.watching.tick()),
            ("the away reply", lambda: self.away.tick()),  # a period ends at its time
            ("the routines", lambda: self._tick_routines(slept=slept)),
            ("the sites' sign-ins", lambda: self._keep_sites_signed_in(wall)),
            ("the connectors", lambda: self._recheck_connectors(wall)),
            ("your pages", lambda: self.pages.tick()),
        ):
            try:
                do()
            except Exception:  # whatever happens to one, the others have their turn
                log.exception("Housekeeping: couldn't look after %s", what)
        if slept or self._last_warm is None or now - self._last_warm >= WARM_EVERY_SECONDS:
            self._last_warm = now
            self._warm_speech()
        if self._last_prune is None or now - self._last_prune >= PRUNE_EVERY_SECONDS:
            self._last_prune = now
            from abdoh.audio.unclear import prune

            try:
                self.pages.store.tidy()
            except (OSError, ValueError):
                log.warning("Couldn't tidy the pages' photos", exc_info=True)
            if prune(self._clips_folder()):
                log.info("Deleted unclear recordings older than a day")
            try:
                self._conversations().clean()  # older than a week (conversation_days)
            except OSError:
                log.warning("Couldn't delete old conversations", exc_info=True)

    def _watch_for(self, arg: str) -> str:
        """ACTION watch_for: <what> | <how often>, or stop | <which>. What to say ("" when
        it's added: Claude says so itself)."""
        head, _, rest = arg.partition("|")
        if head.strip().lower() == "stop":
            return self.watching.stop(rest.strip())
        return self.watching.add(head.strip(), rest.strip())

    # ----- routines: standing orders that remember (ABDOH_EPIC_16.md, stories 228 and 229) -----

    ROUTINE_CHECK_SECONDS = 240.0  # the most one AI answer in a check may take
    ROUTINE_PAGE_CHARS = 16_000  # the most page text one check sends the AI

    def routines_store(self):
        if self._routines is None:
            from abdoh.routines import RoutinesStore

            self._routines = RoutinesStore(self.cfg.app_dir)
            self._routines.follow_up = self._routine_follow_up
        return self._routines

    def routine_schedule(self, text: str, shortest: float | None = None) -> str:
        """The user's words as a schedule ("every 2h"): the rules first, then (only when they
        can't tell) a short question to the AI; "" when it isn't one (story 251). `shortest`:
        the least time between checks (5 minutes for a connector check, story 298)."""
        from abdoh.routines import SCHEDULE_PROMPT, SHORTEST_SECONDS, normalize_schedule

        shortest = SHORTEST_SECONDS if shortest is None else shortest
        found = normalize_schedule(text, shortest)
        if found or not str(text or "").strip() or self.router.brain is None:
            return found
        answer = self.ask_quick(SCHEDULE_PROMPT.format(text=str(text).strip()[:120]), 30)
        line = next((ln.strip().strip("\"'`.") for ln in answer.splitlines() if ln.strip()), "")
        return normalize_schedule(line, shortest)

    def edit_routine(self, routine_id: str, changes: dict) -> dict:
        """Change a routine from the Browser page or by voice: any of name, what, schedule,
        notes, save_to (a folder). The schedule is read as the user wrote it."""
        store = self.routines_store()
        routine = store.get(routine_id)
        if routine is None:
            return {"ok": False, "error": "No such routine."}
        try:
            changes = self._routine_fields(changes, bool(routine.watch or changes.get("watch")))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        r = store.update(routine_id, **changes)
        self._routines_changed()
        log.info("Changed the routine %s: %s", r.name, ", ".join(changes) or "nothing")
        return {"ok": True, "routine": r.to_dict()}

    def add_routine(self, what: str, sources: list[str], fields: dict) -> dict:
        """A new routine from the Browser page: what and where, and the same fields as
        edit_routine."""
        fields = dict(fields or {})
        try:
            fields = self._routine_fields({**fields, "what": what}, bool(fields.get("watch")))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if fields.get("watch"):
            sources = [f"connector:{fields['watch']['connector']}"]
        r = self.routines_store().add(sources=sources, **fields)
        self._routines_changed()
        return {"ok": True, "routine": r.to_dict()}

    def _routine_fields(self, fields: dict, connector: bool = False) -> dict:
        """What the routine dialog (or a voice command) gave, ready to keep. Raises ValueError
        saying what's wrong with it. `connector`: a connector check (as often as every 5
        minutes)."""
        from abdoh.routine_tasks import clean_may
        from abdoh.routines import (
            CONNECTOR_SHORTEST_SECONDS,
            KINDS,
            SHORTEST_SECONDS,
            TASK_SHORTEST_SECONDS,
        )

        given = dict(fields or {})
        watch = given.get("watch")
        known = ("name", "what", "schedule", "notes", "save_to")
        fields = {k: str(v) for k, v in given.items() if k in known and v is not None}
        if watch:
            fields["watch"] = self._checked_watch(watch)
        if str(given.get("kind") or "") in KINDS:
            fields["kind"] = str(given["kind"])
        if given.get("may") is not None:
            fields["may"] = clean_may(given["may"])
        if "schedule" in fields:
            shortest = CONNECTOR_SHORTEST_SECONDS if connector else SHORTEST_SECONDS
            if fields.get("kind") == "task" or given.get("task"):
                shortest = TASK_SHORTEST_SECONDS
            schedule = self.routine_schedule(fields["schedule"], shortest)
            if not schedule:
                raise ValueError(f"I couldn't read “{fields['schedule']}” as how often. Try "
                                 "“every 3 hours” or “weekdays at 07:00”.")  # fmt: skip
            fields["schedule"] = schedule
        if fields.get("save_to", "").strip():
            folder = Path(fields["save_to"].strip().strip('"')).expanduser()
            if not folder.is_absolute():
                raise ValueError("Give the whole folder, like D:\\Uni\\Sheets.")
            fields["save_to"] = str(folder)
        return fields

    def _checked_watch(self, watch) -> dict:
        """A connector check for a routine: the connector is connected, its tool only reads.
        Raises ValueError saying what's wrong."""
        from abdoh.routines import clean_watch

        watch = clean_watch(watch if isinstance(watch, dict) else {})
        item = self.connectors().find(watch["connector"])
        if item is None:
            raise ValueError(f"There's no connector called {watch['connector'] or 'that'}: "
                             "connect it on the Connectors page first.")  # fmt: skip
        if not watch["tool"]:
            raise ValueError(f"Say which of {item['name']}'s tools to check.")
        tool = self.connectors().tool(item["id"], watch["tool"])
        if item.get("tools") and tool is None:
            raise ValueError(f"{item['name']} has no tool called {watch['tool']}.")
        if tool is not None and not tool.get("read_only"):
            raise ValueError(f"{watch['tool']} changes things in {item['name']}: a routine only "
                             "watches with tools that read.")  # fmt: skip
        if tool is not None:
            from abdoh.connectors import tool_fields

            given = watch.get("args") or {}
            missing = [f["name"] for f in tool_fields(tool)
                       if f["needed"] and given.get(f["name"]) in (None, "", [])]  # fmt: skip
            if missing:
                raise ValueError(f"{watch['tool']} needs {' and '.join(missing)}: say which.")
        return {**watch, "connector": item["id"]}

    def _routine_follow_up(self, routine, alerts) -> str:
        """A routine's notes ask for something done with what's new ("download new sheets"):
        Abdoh's browser agent does it on the routine's site, in the background, and the
        downloads go to the routine's folder. What to add to the message ("" for nothing)."""
        import shutil

        from abdoh.browser.agent import BrowserAgent
        from abdoh.routines import follow_up_task, wants_follow_up

        sites = [s.split(":", 1)[1] for s in routine.sources if s.startswith("browser:")]
        brain = self.router.brain
        if not sites or brain is None or not wants_follow_up(routine.notes):
            return ""
        if not self.cfg.claude.allow_browser:
            return ""
        mgr = self.browser_manager()
        site = mgr.vault.get(sites[0])
        if site is None:
            return ""
        task = follow_up_task(routine.notes, site.name, alerts)
        log.info("Routine %s: doing what its notes ask with what's new", routine.name)
        result = BrowserAgent(mgr, brain).run(site, task, use_interactive=False)
        if result.get("paused") is not None:  # an "Ask first" site: the question goes along
            job = self.jobs.add(routine.name)
            job.named = job.answer_only = True
            return self._browser_asks(job, result["paused"])
        saved = [Path(p) for p in result.get("downloads") or [] if Path(p).is_file()]
        where = routine.save_to or _folder_in(routine.notes)
        moved = []
        if saved and where:
            target = Path(where).expanduser()
            try:
                target.mkdir(parents=True, exist_ok=True)
                for f in saved:
                    dest = target / f.name
                    n = 1
                    while dest.exists():
                        dest = target / f"{f.stem} ({n}){f.suffix}"
                        n += 1
                    shutil.move(str(f), dest)
                    moved.append(dest)
            except OSError:
                log.warning("Couldn't move a routine's downloads to %s", target, exc_info=True)
        if moved:
            names = ", ".join(f.name for f in moved[:4])
            return f"I saved {names} to {moved[0].parent.name}."
        if saved:
            return f"I downloaded {', '.join(f.name for f in saved[:4])} to your Downloads."
        if not result.get("ok") and result.get("error"):
            return f"I couldn't do what your notes ask: {result['error']}"
        return ""

    def _routines_changed(self) -> None:
        self.bus.emit("routines", [r.to_dict() for r in self.routines_store().list_routines()])

    def _presence_now(self):
        if getattr(self, "_presence", None) is None:
            from abdoh.away import Presence

            self._presence = Presence()
        return self._presence

    def notifier(self):
        """How a routine's news reaches the user (abdoh/notify.py)."""
        if self._notifier is None:
            from abdoh.notify import Notifier

            self._notifier = Notifier(
                is_away=self._presence_now().away, say_later=self.say_later,
                to_phones=self._routine_to_phones, show_card=self._routine_card,
                quiet_hours=lambda: self.cfg.quiet_hours if self.cfg.quiet_hours_on else "",
                allow_phone=lambda: self.cfg.routines_to_phone,
                voice_on=lambda: self.voice_enabled, folder=self.cfg.app_dir,
            )  # fmt: skip
        return self._notifier

    def _routine_to_phones(self, text: str, title: str, tag: str = "routine",
                           force: bool = False) -> None:  # fmt: skip
        """What a routine found, on every paired phone: a notification with the whole message
        when its app isn't open, a note in its chat when it is (not an alarm's ring)."""
        if self.phone is None:
            return
        self.bus.emit("phone_notify", {"title": title, "text": text, "tag": tag})

    def _routine_card(self, card: dict) -> None:
        self._chat_card_ids = getattr(self, "_chat_card_ids", 0) + 1
        self.bus.emit("chat_card", {"id": int(time.time() * 1000) + self._chat_card_ids,
                                    "text": card["text"]})  # fmt: skip
        self.bus.emit("routine_alert", card)

    def _routines_note(self) -> str:
        """For the AI with every message: the routines and the deadlines they track, and what
        a browser task waits for the user's OK on (so "yes" is understood)."""
        parts = []
        if self._routines is not None or (self.cfg.app_dir / "routines.yaml").exists():
            try:
                parts.append(self.routines_store().note())
            except Exception:
                log.debug("Couldn't sum up the routines", exc_info=True)
        paused = self._browser_paused
        if paused is not None:
            parts.append(f"Abdoh's browser waits for the user's OK to {paused.summary}")
        parts.append(self._tasks_note())
        return "; ".join(p for p in parts if p)

    def _tasks_note(self) -> str:
        """Task routines (story 331): their last report, and what waits for the user's OK (so
        "send them" or "what did it find?" is understood)."""
        if self._routines is None:
            return ""
        lines = []
        for r in self.routines_store().list_routines():
            if r.kind != "task":
                continue
            state = self.routines_store().load_state(r.id)
            last = state.reports[-1] if state.reports else None
            held = self.held_for(r.id)
            if not last and not held:
                continue
            line = f"task routine “{r.name}”"
            if last:
                when = datetime.fromtimestamp(last["at"]).strftime("%a %d.%m. %H:%M")
                line += f", last run {when}: {last['summary']}"
            if held:
                items = " / ".join(f"{i}) {h['question'][:120]}" for i, h in enumerate(held, 1))
                line += f"; waits for the user's OK on: {items}"
            lines.append(line)
        return "; ".join(lines)

    def _deadline_lines(self, days: int = 7) -> list[str]:
        """The tracked deadlines of the next days, for the morning brief."""
        if self._routines is None and not (self.cfg.app_dir / "routines.yaml").exists():
            return []
        lines = []
        for d in self.routines_store().all_upcoming_deadlines(days=days)[:10]:
            when = datetime.fromisoformat(d["due_at"]).strftime("%a %d.%m. %H:%M")
            lines.append(f"{d['course'] + ': ' if d['course'] else ''}{d['title']} (due {when})")
        return lines

    def _routine_action(self, arg: str) -> str:
        """ACTION routine: add | <what> | <schedule> | <sources>, list, status | <which>,
        pause | <which>, resume | <which>, stop | <which>, run | <which>. What to say."""
        import json

        from abdoh.routines import CONNECTOR_SHORTEST_SECONDS

        parts = [p.strip() for p in str(arg or "").split("|")]
        cmd = parts[0].lower() if parts else ""
        store = self.routines_store()
        if cmd == "list":
            items = store.list_routines()
            if not items:
                return "You don't have any routines yet."

            def line(r) -> str:
                notes = f", notes: {r.notes[:80]}" if r.notes else ""
                task = ", a task" + (f" that may {', '.join(r.may)}" if r.may else "") if (
                    r.kind == "task") else ""  # fmt: skip
                return f"{r.name} ({r.schedule}, {r.status}{task}{notes})"

            return "Your routines: " + "; ".join(line(r) for r in items) + "."
        if cmd == "task":
            return self._task_routine_action(parts)
        if cmd == "add":
            what = parts[1] if len(parts) > 1 else ""
            if not what:
                return "Tell me what the routine should keep track of."
            sources = [s.strip() for s in parts[3].split(",")] if len(parts) > 3 else []
            sources = [s for s in sources if s]
            watch = None
            connector = next((s for s in sources if s.lower().startswith("connector:")), "")
            if connector:  # a connector check (story 298): | <tool> | <JSON arguments>
                args = "|".join(parts[5:]).strip() if len(parts) > 5 else ""
                try:
                    found = json.loads(args) if args else {}
                    watch = self._checked_watch({"connector": connector.split(":", 1)[1],
                                                 "tool": parts[4] if len(parts) > 4 else "",
                                                 "args": found})  # fmt: skip
                except ValueError as e:
                    return str(e) if not isinstance(e, json.JSONDecodeError) else (
                        "Those arguments aren't JSON.")  # fmt: skip
                sources = [f"connector:{watch['connector']}"]
            shortest = CONNECTOR_SHORTEST_SECONDS if watch else None
            schedule = (self.routine_schedule(parts[2], shortest)
                        if len(parts) > 2 and parts[2] else "")  # fmt: skip
            schedule = schedule or "every 2h"
            if watch:
                r = store.add(what=what, schedule=schedule, sources=sources, watch=watch)
                self._routines_changed()
                log.info("New connector watch: %s (%s, %s)", r.name, r.schedule, watch["tool"])
                return ""
            if not sources:  # "keep checking my CMS courses": the site it names
                site = self.browser_manager().vault.find(what)
                sources = [f"browser:{site.id}"] if site is not None else []
            bad = [s for s in sources if s.startswith("browser:")
                   and self.browser_manager().vault.get(s.split(":", 1)[1]) is None]  # fmt: skip
            if bad:
                return f"I don't know the site {bad[0][8:]}: open it in Abdoh's browser first."
            r = store.add(what=what, schedule=schedule, sources=sources)
            self._routines_changed()
            log.info(
                "New routine: %s (%s, %s)", r.name, r.schedule, ", ".join(r.sources) or "the web"
            )
            return ""
        found = store.find(parts[1] if len(parts) > 1 else "")
        if found is None:
            return "I couldn't tell which routine you mean."
        if cmd in ("edit", "change", "set"):
            field = parts[2].lower() if len(parts) > 2 else ""
            value = "|".join(parts[3:]).strip() if len(parts) > 3 else ""
            key = {"name": "name", "title": "name", "schedule": "schedule", "every": "schedule",
                   "how often": "schedule", "interval": "schedule", "what": "what",
                   "task": "what", "notes": "notes", "description": "notes",
                   "instructions": "notes", "folder": "save_to", "save to": "save_to",
                   "save_to": "save_to", "may": "may", "allowed": "may", "allow": "may",
                   "permissions": "may", "kind": "kind"}.get(field)  # fmt: skip
            if key is None:
                return ("I can change a routine's name, schedule, what it does, notes, folder, "
                        "or what it may do without asking.")  # fmt: skip
            if key == "may" and value.lower() in ("nothing", "none", "no", "-"):
                value = []
            done = self.edit_routine(found.id, {key: value})
            return "" if done.get("ok") else done.get("error", "")
        if cmd == "status":
            when = (datetime.fromtimestamp(found.last_run).strftime("%a %H:%M")
                    if found.last_run else "not yet")  # fmt: skip
            return f"{found.name}: {found.status}, last checked {when}. {found.last_summary}"
        if cmd == "pause":
            store.set_status(found.id, "paused")
        elif cmd == "resume":
            store.set_status(found.id, "active")
        elif cmd in ("stop", "delete", "remove"):
            self.delete_routine(found.id)
        elif cmd == "run":
            self.run_routine_now(found.id)
        elif cmd in ("approve", "do", "skip", "drop"):
            which = [int(n) for n in re.findall(r"\d+", parts[2])] if len(parts) > 2 else []
            return self.decide_held(found.id, cmd in ("approve", "do"), which)
        elif cmd == "report":
            return self._show_report(found)
        else:
            return "I can add, list, pause, resume, stop or run a routine."
        self._routines_changed()
        return ""

    def _task_routine_action(self, parts: list[str]) -> str:
        """ACTION routine: task | <what to do> | <schedule> | <what it may do without asking:
        mail, chat, connectors, calendar or nothing> | <a short name>."""
        what = parts[1] if len(parts) > 1 else ""
        if not what:
            return "Tell me what the routine should do."
        fields = {"kind": "task", "schedule": parts[2] if len(parts) > 2 and parts[2] else
                  "mondays 09:00", "may": parts[3] if len(parts) > 3 else ""}  # fmt: skip
        if len(parts) > 4 and parts[4]:
            fields["name"] = parts[4]
        done = self.add_routine(what, [], fields)
        if not done.get("ok"):
            return done.get("error", "")
        log.info("New task routine: %s (%s)", done["routine"]["name"], done["routine"]["schedule"])
        return ""

    def _show_report(self, routine) -> str:
        """A task routine's last report, in the chat."""
        state = self.routines_store().load_state(routine.id)
        last = state.reports[-1] if state.reports else None
        if not last:
            return f"“{routine.name}” hasn't run yet."
        try:
            text = Path(last["file"]).read_text(encoding="utf-8")[:12000]
        except OSError:
            text = last["summary"]
        self._routine_card({"text": text, "routine_id": routine.id})
        return f"{last['summary']} The whole report is in the chat."

    def delete_routine(self, routine_id: str) -> bool:
        """Delete a routine. Was it the last one on a site, Abdoh stops keeping an eye on that
        site for good: opening it again doesn't make a new one."""
        store = self.routines_store()
        routine = store.get(routine_id)
        if routine is None or not store.delete(routine_id):
            return False
        self.held_back.set(routine_id, [])
        used = {src for r in store.list_routines() for src in r.sources}
        gone = [s.split(":", 1)[1] for s in routine.sources
                if s.startswith("browser:") and s not in used]  # fmt: skip
        for site_id in gone:
            self.browser_manager().vault.set_watch(site_id, "off")
        return True

    def run_routine_now(self, routine_id: str) -> None:
        self._start_task(routine_id)

    def _start_task(self, routine_id: str) -> None:
        """One routine run on a thread of its own (a task's, or "run it now")."""

        def run() -> None:
            store = self.routines_store()
            try:
                for alert in store.run_routine(routine_id, self._check_routine):
                    self.notifier().deliver(alert)
            except Exception:
                log.exception("A routine's run failed")
            self._routines_changed()

        threading.Thread(target=run, daemon=True, name="abdoh-routine").start()

    def _ask_apart(self, prompt: str) -> str:
        brain = self.router.brain
        if brain is None:
            raise RuntimeError("No AI is connected.")
        release = self._hold(brain)
        try:
            return "".join(brain.stream(prompt))
        finally:
            release()

    def _check_routine(self, routine, state):
        """One check of a routine (on its own thread): read its sources, and only when they
        changed ask the AI, in a conversation of its own, what the items are now."""
        from abdoh.claude.brain import READ, SEEK, enter_apart
        from abdoh.routines import RoutineCheckResult, ask_with_lookups, check_prompt, parse_items

        brain = self.router.brain

        def alone(raw: str = READ):  # with a check's short instructions, not a conversation's
            return enter_apart(brain, self.ROUTINE_CHECK_SECONDS, raw=raw)

        if routine.kind == "task":
            return self._run_task(routine, state)
        if routine.watch:
            return self._check_connector(routine, state, alone)
        chats = [s for s in routine.sources
                 if s.split(":", 1)[0].strip().lower() in ("whatsapp", "telegram")]  # fmt: skip
        if chats:
            return self._check_chat(routine, state, chats[0], alone)
        sites = [s.split(":", 1)[1] for s in routine.sources if s.startswith("browser:")]
        if sites:
            return self._check_site(routine, state, sites[0], alone)
        if brain is None:
            return RoutineCheckResult(ok=False, summary="No AI is connected to check it.")
        allowed = {s for s in routine.sources if s in ("mail", "calendar")}
        with alone(SEEK):
            answer = ask_with_lookups(
                self._ask_apart,
                self._watch_lookup,
                check_prompt(routine.what, routine.sources, notes=routine.notes),
                allowed,
            )
        items, summary, found = parse_items(answer)
        return RoutineCheckResult(ok=True, items=items, summary=summary, matched_once=found)

    ROUTINE_RESULT_CHARS = 8_000  # the most of a connector's answer one check sends the AI
    TASK_ANSWER_SECONDS = 15 * 60  # one AI answer in a task routine (research takes a while)

    # ----- routines that do the work (story 331, routine_tasks.py) -----

    def _run_task(self, routine, state):
        """One run of a task routine: the AI does the job with its tools and Abdoh's actions;
        the report is saved and becomes the alert; what it may not do waits for the user."""
        from abdoh.claude.brain import enter_apart
        from abdoh.routine_tasks import TaskRun, report_path, task_prompt, write_report
        from abdoh.routines import REPORTS_KEPT, RoutineCheckResult, describe_schedule

        brain = self.router.brain
        if brain is None:
            return RoutineCheckResult(ok=False, tell_failure=True,
                                      summary="No AI is connected to do it.")  # fmt: skip
        handlers, actions, is_lookup = self._task_tools(brain, routine)
        how_often = describe_schedule(routine.schedule).lower()
        prompt = task_prompt(routine.what, routine.notes, how_often, routine.checks + 1,
                             state.memory, routine.may, actions)  # fmt: skip

        def ask(text: str) -> str:
            with enter_apart(brain, self.TASK_ANSWER_SECONDS):
                return self._ask_apart(text)

        log.info("Routine %s: doing its task", routine.name)
        result = TaskRun(ask, handlers, routine.may, stop=self.stop_event.is_set,
                         is_lookup=is_lookup).run(prompt)  # fmt: skip
        if not result.ok:
            return RoutineCheckResult(ok=False, tell_failure=True, summary=result.error)
        folder = Path(routine.save_to) if routine.save_to else self._reports_folder()
        try:
            path = write_report(report_path(folder, routine.name), routine.name, result)
        except OSError:
            log.exception("Couldn't save a routine's report")
            path = None
        stamp = datetime.now().strftime("%d %b %Y")
        if result.memory:
            state.memory = _keep_last(f"{state.memory}\n{stamp}: {result.memory}".strip(), 4000)
        state.reports = [*state.reports, {"at": time.time(), "file": str(path or ""),
                                          "summary": result.summary}][-REPORTS_KEPT:]  # fmt: skip
        self.held_back.set(routine.id, result.held, keep=state.halfway)
        state.halfway = result.halfway
        details = result.report
        if result.held:
            details += "\n\n**Waiting for your OK:**\n" + "\n".join(
                f"{i}. {h.question}" for i, h in enumerate(result.held, 1))  # fmt: skip
        log.info("Routine %s: done (%d done, %d drafts, %d held)", routine.name,
                 len(result.done), result.drafts, len(result.held))  # fmt: skip
        return RoutineCheckResult(ok=True, summary=result.summary, news=result.summary,
                                  details=details, file=str(path or ""), halfway=result.halfway,
                                  resets_at=result.resets_at)  # fmt: skip

    def _reports_folder(self) -> Path:
        """Documents\\Abdoh\\Routines (beside the saved boards)."""
        return Path.home() / "Documents" / "Abdoh" / "Routines"

    def _task_tools(self, brain, routine):
        """What a task routine's AI may use: kind → (arg, ask_first) → what came back, the
        prompt's list of them, and which connector lines only read. Only what's connected."""
        from abdoh import connector_actions
        from abdoh.routine_tasks import guide

        router = self.router
        handlers: dict = {}
        gmail = router._gmail()
        if gmail is not None:
            from abdoh.google.act import MailChange

            def mail(arg: str, ask_first) -> str:
                if arg.split("|", 1)[0].strip().lower() in ("search", "read", "file", "list"):
                    return self._watch_lookup("mail", arg)
                return MailChange(self.cfg, gmail, ask_first, None,
                                  contacts=router._contacts()).run(arg, True)  # fmt: skip

            handlers["mail"] = mail
        calendar = router._calendar()
        if calendar is not None:
            from abdoh.google.act import CalendarChange

            def cal(arg: str, ask_first) -> str:
                if arg.split("|", 1)[0].strip().lower() in ("list", "find", "free"):
                    return self._watch_lookup("calendar", arg)
                return CalendarChange(calendar, ask_first, None, now=router.clock,
                                      contacts=router._contacts()).run(arg)  # fmt: skip

            handlers["calendar"] = cal
        connectors = self.connectors()
        section = connector_actions.prompt_section(connectors, manage=False, routines=False)
        if section:

            def connector(arg: str, ask_first) -> str:
                if connector_actions.is_lookup(connectors, arg):
                    what, text = connector_actions.lookup(connectors, arg)
                    return f"[{what}]\n{text}"
                return connector_actions.change(connectors, arg, ask_first, True)

            handlers["connector"] = connector
        from abdoh.chat_apps import APPS

        hub = self.chat_apps
        chats = ", ".join(APPS[a] for a in hub.linked() if a in APPS) if hub is not None else ""
        if chats:
            from abdoh.chat_apps.actions import change as chat_change

            def chat(arg: str, ask_first) -> str:
                verb = arg.split("|", 1)[0].strip().lower()
                if verb in ("list", "read"):
                    return self._watch_lookup("chat", arg)
                if verb != "send":
                    return "In a routine, chat apps only list, read and send."
                return chat_change(hub, None, arg, ask_first, True)

            handlers["chat"] = chat
        sites = ""
        if self.cfg.claude.allow_browser:
            names = [s.name for s in self.browser_manager().vault.list_sites()]
            sites = ", ".join(names[:12])
            if sites:
                handlers["browser"] = lambda arg, ask_first: self._task_browser(brain, arg, routine)
        work = router._can_work(brain)
        if work:
            handlers["work"] = lambda arg, ask_first: self._task_work(brain, arg, routine.what)
        actions = guide("mail" in handlers, "calendar" in handlers, section, chats, sites, work)
        return handlers, actions, lambda arg: connector_actions.is_lookup(connectors, arg)

    def _task_browser(self, brain, task: str, routine):
        """A routine's task on one of the user's sites, in Abdoh's browser (its own rules:
        the site's trust setting). What came back, or what it holds for the user's OK."""
        from abdoh.browser.agent import BrowserAgent

        mgr = self.browser_manager()
        site = mgr.vault.find(task)
        if site is None:
            return "Name one of their sites in Abdoh's browser."
        allows = None
        if "websites" in routine.may:
            words = "\n".join(w for w in (routine.what, routine.notes) if w)
            allows = leave(words, self.ask_quick, standing=True)
        agent = BrowserAgent(mgr, brain, allows)
        result = agent.run(site, task, use_interactive=False)
        did = "".join(f"\nDone without asking: {d}." for d in agent.did)
        if result.get("needs_login"):
            return f"{site.name} needs the user to sign in again."
        paused = result.get("paused")
        if paused is not None:
            paused.cancel()  # no page stays open for hours: a yes does the task again up to there
            return self._held_browsing(site, task, paused)
        if not result.get("ok"):
            return (result.get("error") or f"It didn't work on {site.name}.") + did
        return f"[{site.name}]\n{result.get('summary') or 'Done.'}{did}"

    def _held_browsing(self, site, task: str, paused):
        """The step of a routine's browser task that waits for the user's OK."""
        from abdoh.routine_tasks import Held

        more = {"site": site.id, "granted": {**paused.action, "url": paused.url}}
        held = Held(paused.summary[:1].upper() + paused.summary[1:], lambda: "", "browser",
                    arg=task, more=more)  # fmt: skip
        held.run = lambda: self._browse_granted(held)
        return held

    def _browse_granted(self, held) -> str:
        """The user said yes to a routine's step on a site: the task, done up to there and on."""
        site = self.browser_manager().vault.get(str(held.more.get("site") or ""))
        if site is None:
            return "That site isn't in Abdoh's browser any more."
        if self.router.brain is None or not self.cfg.claude.allow_browser:
            return "I can't: Abdoh's browser is off, or no AI is connected to use it."
        self._browse(site, held.arg, held.more.get("granted"))
        return f"I'm doing it on {site.name} now, and I'll say how it went."

    def _task_work(self, brain, task: str, what: str) -> str:
        """A routine's task for the account's own agent (an AI without tools of its own)."""
        from abdoh.claude import work

        worker = work.worker_for(self.cfg, getattr(brain, "account_id", ""))
        if worker is None:
            return work.NO_WORKER
        try:
            return work.run(self.cfg, worker, task, what, stop=threading.Event())
        except work.WorkError as e:
            return str(e)

    @property
    def held_back(self):
        """What the routines' runs may not do by themselves and wait for the user with."""
        if self._held_back is None:
            from abdoh.routine_tasks import HeldBack

            path = self.cfg.app_dir / "routines" / "held.json"
            self._held_back = HeldBack(path, self._do_held)
        return self._held_back

    def _do_held(self, routine_id: str, held) -> str:
        """The user said yes to what a routine held before Abdoh was restarted: it's made with
        what is connected now."""
        from abdoh.routine_tasks import TaskRun

        if held.kind == "browser":
            return self._browse_granted(held)
        routine = self.routines_store().get(routine_id)
        tools = self._task_tools(self.router.brain, routine)[0] if routine is not None else {}
        handler = tools.get(held.kind)
        if handler is None:
            return f"It failed: {held.kind} isn't connected in Abdoh any more."
        return TaskRun.call(handler, held.kind, held.arg)

    def held_for(self, routine_id: str) -> list[dict]:
        return self.held_back.views(routine_id)

    def decide_held(self, routine_id: str, approve: bool, which: list[int] | None = None) -> str:
        """Do (or drop) what a task routine holds for the user's OK: all of it, or `which`
        (numbers from 1). What couldn't be done now waits on. What to say."""
        from abdoh.routine_tasks import worked

        picked = self.held_back.take(routine_id, which)
        if not picked:
            return "Nothing of it waits for your OK."
        if not approve:
            self._routines_changed()
            return f"Okay, I dropped {len(picked)} of them." if len(picked) > 1 else "Dropped."
        said, failed = [], []
        for h in picked:
            try:
                said.append(str(h.run() or "Done."))
            except Exception as e:
                log.exception("A held change failed")
                said.append(f"It failed: {e}")
            if not worked(said[-1]):
                failed.append(h)
        if failed:  # no internet, a chat app still opening: "Do it" again later
            self.held_back.give_back(routine_id, failed)
            said.append("It still waits for your OK." if len(failed) == 1 else
                        f"{len(failed)} of them still wait for your OK.")  # fmt: skip
        self._routines_changed()
        return " ".join(said)

    def _check_connector(self, routine, state, alone):
        """A connector check (story 298): its read-only tool is called; the same answer as last
        time ends it there (no AI). A new one goes to the AI with the old one and the routine's
        wish, and what it says is the alert. A failure is told once."""
        import hashlib

        from abdoh.connectors import ConnectorError
        from abdoh.routines import RoutineCheckResult, connector_change_prompt

        watch = routine.watch
        connectors = self.connectors()
        item = connectors.get(watch["connector"])
        if item is None:
            gone = "That connector isn't connected any more."
            return RoutineCheckResult(ok=False, tell_failure=True, summary=gone)
        tool = connectors.tool(item["id"], watch["tool"])
        if tool is not None and not tool.get("read_only"):
            changes = f"{watch['tool']} changes things: not watched."
            return RoutineCheckResult(ok=False, tell_failure=True, summary=changes)
        try:
            result = connectors.call(item["id"], watch["tool"], watch.get("args") or {})
        except ConnectorError as e:
            return RoutineCheckResult(ok=False, tell_failure=True, summary=str(e))
        if result.get("error"):
            words = " ".join(result["text"].split())[:200]
            said = f"{item['name']} said: {words}"
            return RoutineCheckResult(ok=False, tell_failure=True, summary=said)
        text = result["text"]
        digest = hashlib.sha256(utf8(text)).hexdigest()
        if digest == state.last_hash:  # the hash gate: nothing new, no AI
            same = f"No changes in {item['name']}."
            return RoutineCheckResult(ok=True, content_hash=digest, summary=same)
        if not state.last_hash:  # the first check learns what's there
            first = f"Watching {item['name']}: I'll say what changes."
            return RoutineCheckResult(ok=True, content_hash=digest, text=text, summary=first)
        if self.router.brain is None:
            return RoutineCheckResult(ok=False, summary="No AI is connected to read the change.")
        cut = self.ROUTINE_RESULT_CHARS
        prompt = connector_change_prompt(routine.what, item["name"], state.last_text[:cut],
                                         text[:cut], notes=routine.notes)  # fmt: skip
        with alone():
            answer = self._ask_apart(prompt).strip()
        if not answer or answer.strip(" .\"'").upper() == "NOTHING":
            quiet = f"{item['name']} changed, nothing that matters."
            return RoutineCheckResult(ok=True, content_hash=digest, text=text, summary=quiet)
        news = " ".join(answer.split())[:600]
        return RoutineCheckResult(ok=True, content_hash=digest, text=text, summary=news,
                                  news=news, matched_once=routine.mode == "once")  # fmt: skip

    def _check_chat(self, routine, state, source: str, alone):
        """A routine on a chat app (story 322): `whatsapp:unread` (the unread chats, without
        opening them) or `whatsapp:<chat>` (its last messages). Read only; the same as last
        time ends it there (no AI); something new goes to the AI with the routine's wish."""
        import hashlib

        from abdoh.chat_apps import APPS
        from abdoh.chat_apps.actions import lookup as chat_lookup
        from abdoh.routines import RoutineCheckResult, connector_change_prompt

        app, _, which = source.partition(":")
        which = which.strip()
        name = APPS.get(app.strip().lower(), app)
        if which.lower() in ("", "unread", "all"):
            what, text = chat_lookup(self.chat_apps, f"list | {app}")
        else:
            what, text = chat_lookup(self.chat_apps, f"read | {app} | {which} | 30")
        if text.startswith("(") and len(text) < 300:  # it couldn't be read: why
            return RoutineCheckResult(ok=False, tell_failure=True, summary=text.strip("()"))
        digest = hashlib.sha256(utf8(text)).hexdigest()
        if digest == state.last_hash:
            return RoutineCheckResult(
                ok=True, content_hash=digest, summary=f"Nothing new in {what}."
            )
        if not state.last_hash:
            first = f"Watching {what}: I'll say what's new."
            return RoutineCheckResult(ok=True, content_hash=digest, text=text, summary=first)
        if self.router.brain is None:
            return RoutineCheckResult(ok=False, summary="No AI is connected to read it.")
        cut = self.ROUTINE_RESULT_CHARS
        prompt = connector_change_prompt(routine.what, name, state.last_text[:cut], text[:cut],
                                         notes=routine.notes)  # fmt: skip
        with alone():
            answer = self._ask_apart(prompt).strip()
        if not answer or answer.strip(" .\"'").upper() == "NOTHING":
            quiet = f"New in {what}, nothing that matters."
            return RoutineCheckResult(ok=True, content_hash=digest, text=text, summary=quiet)
        news = " ".join(answer.split())[:600]
        return RoutineCheckResult(ok=True, content_hash=digest, text=text, summary=news,
                                  news=news, matched_once=routine.mode == "once")  # fmt: skip

    def _check_site(self, routine, state, which: str, alone):
        from abdoh.browser.agent import BrowserAgent
        from abdoh.browser.policy import fence_untrusted
        from abdoh.browser.recipes import SiteRecipe, run_recipe
        from abdoh.routines import (
            RoutineCheckResult,
            TrackedItem,
            extract_prompt,
            item_key,
            normalize_due,
            parse_items,
        )

        if not self.cfg.claude.allow_browser:
            return RoutineCheckResult(ok=False, summary="Abdoh's browser is off in Permissions.")
        mgr = self.browser_manager()
        site = mgr.vault.get(which) or mgr.vault.find(which)
        if site is None:
            return RoutineCheckResult(ok=False, summary=f"I don't know the site {which} any more.")
        recipe = SiteRecipe.of(site)
        res = run_recipe(mgr, site, recipe, last_hash=state.last_hash, last_text=state.last_text)
        brain = self.router.brain
        if res.get("broken") and recipe.broken_count >= 2 and brain is not None:
            log.info("%s looks different: finding its pages again", site.name)
            with alone():  # the agent learns where the routine's things are now
                BrowserAgent(mgr, brain).run(site, routine.what, use_interactive=False,
                                             read_only=True)  # fmt: skip
            site = mgr.vault.get(site.id) or site
            recipe = SiteRecipe.of(site)
            res = run_recipe(mgr, site, recipe, last_hash=state.last_hash,
                             last_text=state.last_text)  # fmt: skip
        if recipe.to_dict() != SiteRecipe.from_dict(site.recipe, site.url).to_dict():
            mgr.vault.set_recipe(site.id, recipe.to_dict())
        if res.get("deferred"):
            return RoutineCheckResult(deferred=True)
        if res.get("needs_login"):
            return RoutineCheckResult(ok=False, needs_login=True, site_url=site.url)
        if not res.get("ok"):
            return RoutineCheckResult(ok=False, summary=res.get("error") or "Couldn't read it.")
        if not res["changed"]:  # the hash gate: no AI
            return RoutineCheckResult(ok=True, summary=f"No changes on {site.name}.",
                                      content_hash=res["hash"])  # fmt: skip
        found = res.get("items")
        if found is not None:  # an iCal feed: the items as they are
            items = [TrackedItem(id=item_key(i["course"], i["title"]), title=i["title"],
                                 course=i["course"], due_at=normalize_due(i["due_at"]),
                                 url=i["url"]) for i in found]  # fmt: skip
            return RoutineCheckResult(
                ok=True,
                items=items,
                content_hash=res["hash"],
                text=res["text"],
                summary=f"{len(items)} item(s) in the feed",
            )
        if brain is None:
            return RoutineCheckResult(ok=False, summary="No AI is connected to read the changes.")
        text = res["text"]
        if len(text) > self.ROUTINE_PAGE_CHARS and state.last_text:
            text = "What changed since the last check (+ new, - gone):\n" + res["diff"]
        content = fence_untrusted(text[: self.ROUTINE_PAGE_CHARS], url=site.url, title=site.name)
        with alone():
            prompt = extract_prompt(routine.what, site.name, content, state.known_items,
                                    notes=routine.notes)  # fmt: skip
            answer = self._ask_apart(prompt)
        items, summary, _ = parse_items(answer)
        if items is None:
            return RoutineCheckResult(ok=False, summary="I couldn't make sense of the AI's answer.")
        return RoutineCheckResult(ok=True, items=items, summary=summary, content_hash=res["hash"],
                                  text=res["text"])  # fmt: skip

    def _tick_routines(self, slept: bool = False) -> None:
        """Every half minute: what waited for quiet hours to end, and the routines that are
        due (on a thread of their own, one after another; after sleep: one digest)."""
        if self._routines is None and not (self.cfg.app_dir / "routines.yaml").exists():
            return
        store = self.routines_store()
        try:
            self.notifier().flush()
        except Exception:
            log.exception("Couldn't tell what waited for the end of quiet hours")
        for task in store.due_routines(kind="task"):  # each on its own: they take long
            self._start_task(task.id)
        thread = self._routines_thread
        if (thread is not None and thread.is_alive()) or not store.due_routines(kind="watch"):
            return

        def run() -> None:
            try:
                store.run_due(self._check_routine, self.notifier().deliver, slept=slept,
                              kind="watch")  # fmt: skip
            except Exception:
                log.exception("Couldn't run the routines")
            self._routines_changed()

        self._routines_thread = threading.Thread(target=run, daemon=True, name="abdoh-routines")
        self._routines_thread.start()

    def connectors(self):
        """The online services connected through MCP (connectors.py), shared with the window."""
        from abdoh.connectors import Connectors

        connectors = Connectors.of(self.cfg.app_dir)
        if connectors.changed is None:
            connectors.changed = lambda: self.bus.emit("connectors", None)
        return connectors

    def _connector_form(self, kind: str) -> None:
        """The window opens at the Connectors page, at this connector's form (a token is
        pasted there, never said)."""
        self.bus.emit("show")
        self.bus.emit("connector_form", str(kind))

    def _recheck_connectors(self, wall: float | None = None) -> None:
        """At start and every few hours: are the connectors still working? In the background;
        nothing is said (the Connectors page shows it, and Abdoh says so when it uses one)."""
        if not (self.cfg.app_dir / "connectors.json").exists():
            return
        try:
            self.connectors().recheck_due(wall)
        except Exception:
            log.exception("Couldn't check the connectors")

    def _keep_sites_signed_in(self, wall: float | None = None) -> None:
        """A watched site that signs people out when it isn't used (webmail, say) is read in the
        background often enough to stay signed in (how often: learned, see SiteVault). No AI,
        nothing said; a thread of its own, one site after another."""
        if not self.cfg.claude.allow_browser or (
            self._browser is None and not (self.cfg.app_dir / "browser" / "sites.yaml").exists()
        ):
            return
        thread = self._keep_alive_thread
        if thread is not None and thread.is_alive():
            return
        wall = time.time() if wall is None else wall
        mgr = self.browser_manager()
        watched = {src for r in self.routines_store().list_routines() if r.status == "active"
                   for src in r.sources}  # fmt: skip
        due = [
            s
            for s in mgr.vault.list_sites()
            if s.keep_alive and s.login_status == "ok" and s.trust != "blocked"
            and f"browser:{s.id}" in watched and wall - s.last_ok >= s.keep_alive * 60
        ]  # fmt: skip
        if not due:
            return

        def run() -> None:
            for site in due:
                try:
                    res = mgr.read_pages(site)
                except Exception:
                    log.warning("Couldn't keep %s signed in", site.name, exc_info=True)
                    continue
                if res.get("needs_login"):
                    log.info("%s signed you out anyway", site.name)

        self._keep_alive_thread = threading.Thread(target=run, daemon=True,
                                                   name="abdoh-keep-signed-in")  # fmt: skip
        self._keep_alive_thread.start()

    # ----- your pages (ABDOH_EPIC_29.md) -----

    def _make_pages(self):
        from abdoh.pages.live import LivePages

        pages = LivePages.of(self.cfg.app_dir)
        pages.connect(
            self._page_event, self._ask_for_page, self._photo_for_page, self._page_reminds,
            self._watch_lookup,
        )  # fmt: skip
        return pages

    def _pages_ahead(self, today: date) -> list[tuple[date, str]]:
        """What's due on your pages, for the AI's line about the days ahead."""
        if not self.cfg.claude.allow_pages:
            return []
        from abdoh.pages.digest import coming

        return coming(self.pages.store.all(), today)

    def _page_event(self, kind: str, value) -> None:
        """Something happened with your pages: the window and the phone hear it. One that Abdoh
        opens or writes comes up where you asked."""
        phone = bool(self._phone_turn) and getattr(self._job_local, "job", None) is None
        if kind == "page_open":
            value = {"id": value, "where": "phone" if phone else "window"}
            if value["id"] and not phone:
                self.bus.emit("show")
        elif kind == "page_draft":
            value = {**value, "where": "phone" if phone else "window"}
        self.bus.emit(kind, value)

    def _ask_for_page(self, prompt: str) -> str:
        """A live part of a page: the AI answers in a conversation of its own, read-only."""
        from abdoh.claude.brain import SEEK, enter_apart
        from abdoh.watching import CHECK_SECONDS

        brain = self.router.brain
        if brain is None:
            raise RuntimeError("No AI is connected.")
        with enter_apart(brain, CHECK_SECONDS, raw=SEEK):
            return "".join(brain.stream(prompt))

    def _photo_for_page(self, what: str) -> bytes | None:
        from abdoh.pictures import PictureError

        try:
            return self._picture_store().find(what).path.read_bytes()
        except (PictureError, OSError) as e:
            log.info("No photo for a page: %s", e)
            return None

    def _page_reminds(self, text: str, title: str) -> None:
        """Something on a page has its time now."""
        said = f"Reminder from {title}: {text}"
        self.to_phones(said, title, "page")
        self.say_later(said, sound="notice")

    def _check_watch(self, watch) -> str:
        """One check, in a conversation of its own, with a few minutes to do it."""
        from abdoh.claude.brain import SEEK, enter_apart
        from abdoh.watching import CHECK_SECONDS, run_check

        brain = self.router.brain

        def ask(prompt: str) -> str:
            with enter_apart(brain, CHECK_SECONDS, raw=SEEK):
                return "".join(brain.stream(prompt))

        return run_check(ask, self._watch_lookup, watch.what, watch.every, news=watch.news)

    def _watch_lookup(self, kind: str, arg: str) -> str:
        """A check's look-up in the mail or the calendar (never a change)."""
        from abdoh.google.act import calendar_lookup, mail_lookup

        try:
            if kind == "chat":
                from abdoh.chat_apps.actions import lookup as chat_lookup

                what, text = chat_lookup(self.chat_apps, arg)
                return f"[{what}]\n{text}"
            if kind == "mail":
                gmail = self.router._gmail()
                what, text = mail_lookup(gmail, arg) if gmail else ("your email", "(not connected)")
            else:
                calendar = self.router._calendar()
                what, text = (calendar_lookup(calendar, arg) if calendar
                              else ("Google Calendar", "(not connected)"))  # fmt: skip
        except Exception:
            log.exception("A check's look-up failed")
            what, text = kind, "(It couldn't be looked up.)"
        return f"[{what}]\n{text}"

    def _watch_turned_yes(self, watch, sentence: str) -> None:
        """What Abdoh kept an eye on happened: it says so (when free), and the phone hears."""
        text = sentence or f"About what you asked me to watch: {watch.what}. It's a yes."
        log.info("Abdoh (watching): %s", text)
        self.bus.emit("history", f"Abdoh: {text}")
        self.to_phones(text, "Abdoh", "watch")
        self.say_later(text, sound="notice")

    def _brief_first(self) -> None:
        """The first request after the morning brief's time: Claude gives the brief first."""
        from abdoh.brief import due_today

        now = datetime.now()
        if not self._brief.due(now):
            return
        self._brief.given(now)
        reminders = getattr(getattr(self.router, "computer", None), "_reminders", None)
        pending = reminders.pending() if reminders is not None else []
        try:
            mail = self.router._gmail() is not None
            calendar = self.router._calendar() is not None
        except Exception:  # a broken connection: the brief is the reminders
            log.warning("Couldn't tell if mail and the calendar are connected", exc_info=True)
            mail = calendar = False
        log.info("The morning brief comes with this request")
        try:
            deadlines = self._deadline_lines()
        except Exception:
            log.warning("Couldn't read the tracked deadlines for the brief", exc_info=True)
            deadlines = []
        self.router.note_next(self._brief.note(due_today(pending, now), mail, calendar,
                                               now.date(), deadlines=deadlines))  # fmt: skip

    def _brief_by_itself(self) -> None:
        """morning_brief_spoken: at the time, Abdoh speaks up (when it's free)."""
        from abdoh.brief import ASK

        if not self.cfg.morning_brief_spoken or not self._brief.due(datetime.now()):
            return
        if self._handle_lock.locked() or self.router.is_paused():
            return
        if self.wake is not None and self.wake.calling():
            return  # first you get up
        if self._silent_now():
            return  # after the call
        threading.Thread(target=self.handle_text, args=(ASK,), daemon=True,
                         name="morning-brief").start()  # fmt: skip

    def _done(self, text: str) -> None:
        """Something you asked for was done: it shows in the window, and a short sound says so
        instead of words."""
        self._answered = True
        self.earcons.stop_ticking()
        if text:
            log.info("Abdoh (done): %s", text)
            if not self._quiet_turn:
                self.bus.emit("history", f"Abdoh: {text}")
        if self.voice_enabled and not self._phone_turn:
            self.earcons.play("done")

    def _listen_for_more(self, reply: str, acted: bool = False) -> None:
        """After Claude's reply to something you said: listen again without the wake word, if
        it asked you something, or for a moment in case you want to go on (a conversation, not
        after Claude just did something for you)."""
        if not reply or self._interrupted.is_set():
            return
        if self.keeps_listening():
            return  # a role is on: the main loop hears you anyway, no chime needed
        asked = self._asked_question(reply)
        if acted and not asked:
            return
        wait = max(ANSWER_WAIT_SECONDS if asked else 0.0, float(self.cfg.follow_up_seconds))
        if wait > 0:
            self._awaiting_answer, self._answer_wait = True, wait
            self._soft_chime = not asked

    def _watch_reply(self):
        """While Abdoh answers something you said, keep an ear on the microphone: you talking
        (or the wake word) stops the reply. The main loop is busy answering, so this thread
        reads the microphone meanwhile. Returns a function that ends the watch."""
        mic, engine = self.mic, self.engine
        if mic is None or engine is None:
            return None
        wake = self.cfg.wake_word_interrupts
        if not (wake or self._can_hear_over_itself()):
            return None
        done = threading.Event()

        def watch() -> None:
            while not done.is_set():
                try:
                    block = mic.read()
                    if done.is_set():
                        return
                    if wake and engine.detect(block):
                        log.info("Wake word heard during a reply: stopping to listen")
                        self.stop_speaking()
                        self._listen_now.set()
                        return
                    if self._observe(block, mic):
                        text = self._heard_voice(mic)
                        if text:
                            self._next_request = text
                            return
                except Exception:
                    log.debug("The watch over a reply ended", exc_info=True)
                    return  # the microphone went away; the main loop deals with that

        thread = threading.Thread(target=watch, name="abdoh-barge-in", daemon=True)
        thread.start()

        def end() -> None:
            done.set()
            # If you are being listened to right now, let that finish: it reads the microphone.
            thread.join(timeout=self.cfg.max_record_seconds + 15)

        return end

    # ----- hearing you over Abdoh's own voice -----

    def _voice_playing(self, on: bool) -> None:
        """Abdoh's voice started or stopped coming out of the speakers (PiperSpeaker)."""
        speaking = getattr(self.voice_watch, "speaking", None)
        if speaking is not None:
            speaking(on, time.perf_counter())

    def _new_mic(self, mic) -> None:
        """Another microphone than before: Abdoh's voice reaches it differently."""
        name = getattr(mic, "name", "")
        if self._mic_name is not None and name != self._mic_name:
            forget = getattr(self.voice_watch, "forget_room", None)
            if forget is not None:
                forget()
        self._mic_name = name

    def _can_hear_over_itself(self) -> bool:
        watch = self.voice_watch
        return bool(self.cfg.voice_interrupts and watch is not None and watch.available)

    def _observe(self, block: bytes, mic) -> bool:
        """Every microphone block while Abdoh listens: True when you started talking over a
        reply that is running."""
        watch = self.voice_watch
        deaf = self.paused and not self._call_listens()
        if deaf or not self._can_hear_over_itself() or not self._handle_lock.locked():
            if self._watching:
                self._watching = False
                watch.idle()
            return False
        if not self._watching:
            self._watching = True
            watch.idle()  # a new reply: start afresh
        return watch.feed(block, getattr(mic, "last_time", 0.0) or time.perf_counter())

    def _heard_voice(self, mic) -> str:
        """You started talking over a reply: Abdoh goes quiet and listens. Returns what to do
        next, or "" if Abdoh goes on ("okay", a cough) or just stops ("wait", "thanks")."""
        from abdoh.local_skills import interruption_kind

        watch = self.voice_watch
        began = time.monotonic()
        self._duck()
        self._floor.clear()  # nothing more is said until this is decided
        self.earcons.stop_ticking()
        paused = self.speaker.pause()
        self._recording = True
        self.bus.emit("status", "Listening to you...")
        try:
            before = watch.pre_roll()

            def read() -> bytes:
                block = mic.read()
                return watch.clean(block, getattr(mic, "last_time", 0.0) or time.perf_counter())

            audio = record_until_silence(
                read,
                speech_detector(self.vad, before),
                self.cfg.silence_seconds,
                self.cfg.max_record_seconds,
                wait_seconds=INTERRUPTION_WAIT_SECONDS,
                long_pause_seconds=LONG_PAUSE_SECONDS,
            )
            text = self.transcriber.transcribe(before + audio) if self.transcriber else ""
        finally:
            self._recording = False
        if self.wake is not None and self.wake.answers_over(text):
            log.info("Heard %r over the wake-up call", text)
            return self._takes_over(text)
        kind = interruption_kind(text)
        explicit_answer = False
        if kind in ("backchannel", "fragment", "stop") and self._waiting_for_ok():
            from abdoh.local_skills import normalize
            from abdoh.system_skills import is_no, is_yes

            norm = normalize(text)
            if is_yes(norm) or is_no(norm):
                kind = "request"
                explicit_answer = True
            elif norm and not self._own_words(text):
                # Any non-echo spoken reply while Abdoh waits for confirmation goes to the router
                # so the AI judge can understand implied confirmations ("proceed", "I already told
                # you to", "fire away", etc.) rather than dropping them as fragments.
                kind = "request"
        if (
            kind == "fragment"
            and not self._answered
            and began - self._last_exchange < (CONTINUE_SECONDS)
        ):
            kind = "request"  # the end of what you were asking ("... in Berlin")
        if kind != "stop_listening" and (self._you_stopped or self.paused):
            kind = "stop"  # you stopped it (or paused it) meanwhile: nothing more to do
        elif (
            not explicit_answer and kind not in ("nothing", "backchannel") and self._own_words(text)
        ):
            kind = "echo"  # Abdoh's own words came back through the microphone: go on
        if kind in ("echo", "nothing"):
            false_alarm = getattr(watch, "false_alarm", None)
            if false_alarm is not None:
                false_alarm()  # it took Abdoh's voice (or a noise) for you: be harder to fool
        if kind == "request" and self._hands.active:
            from abdoh.local_skills import is_keep_going

            if is_keep_going(text):
                kind = "backchannel"
        log.info("Heard %r over the reply (%s)", text, kind)
        if kind in ("nothing", "backchannel", "fragment", "echo"):
            if paused:
                self.speaker.resume()
            watch.rearm()
            self._floor.set()
            self.bus.emit("status", "Speaking" if paused else "Thinking...")
            if not self._answered and self.voice_enabled and not self._interrupted.is_set():
                self.earcons.start_ticking("thinking")
            return ""
        # While still thinking (no answer yet), never let an uncertain wake, an already-long
        # transcript, or a second continuation abort Claude and snowball into growing bubbles.
        straight_on = began - self._last_exchange < CONTINUE_SECONDS
        if kind == "request" and not self._answered:
            too_long = len(self._request) > MAX_CONTINUE_CHARS and not straight_on
            if self._turn_uncertain_wake or self._merged_count >= MAX_CONTINUE_MERGES or too_long:
                log.info(
                    "Ignoring speech while thinking (uncertain=%s, merges=%d, len=%d)",
                    self._turn_uncertain_wake,
                    self._merged_count,
                    len(self._request),
                )
                if paused:
                    self.speaker.resume()
                watch.rearm()
                self._floor.set()
                self.bus.emit("status", "Thinking...")
                if self.voice_enabled and not self._interrupted.is_set():
                    self.earcons.start_ticking("thinking")
                return ""
        # You said you're done (or something new): the reply ends here. If none of its answer
        # was said yet and you continued briefly within CONTINUE_SECONDS, merge once cleanly.
        merging = (
            kind == "request"
            and not self._answered
            and straight_on
            and self._merged_count < MAX_CONTINUE_MERGES
        )
        earlier = self._request if merging else ""
        if kind not in ("stop", "stop_listening"):
            self._your_turn = True  # set before it stops: the notice it ends sees it
        self.stop_speaking()
        self._floor.set()
        if kind == "stop_listening":
            self._stop_listening()  # not a word, and no listening for more
            return ""
        if kind == "stop":
            return ""
        if merging:
            self._via_voice = True
            self._merged_count += 1
            self._replace_you = True
            return f"{earlier} {text}".strip()
        return self._takes_over(text, stop=False)

    def _takes_over(self, text: str, stop: bool = True) -> str:
        """What you said over a reply (or over a wake-up call) is the next request."""
        if stop:
            self._your_turn = True  # set before it stops: the notice it ends sees it
            self.stop_speaking()
            self._floor.set()
        self._via_voice = True
        self._merged_count, self._replace_you = 0, False
        return text.strip()

    def _own_words(self, text: str) -> bool:
        """What was heard over the reply is what Abdoh just said (audio/echo_text.py)."""
        from abdoh.audio.echo_text import SECONDS, own_words

        now = time.monotonic()
        said = [words for at, words in list(self._said) if now - at < SECONDS]
        return own_words(text, said)

    def _asked_question(self, reply: str) -> bool:
        """Did Claude end its reply with a question (and you didn't stop it)?"""
        return (
            self.cfg.claude.listen_after_question
            and not self._interrupted.is_set()
            and reply.rstrip(" \"'”’)").endswith("?")
        )

    def handle_request(self, kind: str, value=None) -> None:
        """One request from the UI."""
        if kind == "stop_watching":
            end_watch = getattr(self.router, "end_watch", None)
            if end_watch is not None:
                end_watch()
            return
        if kind == "stop_control_mode":
            if self._hands.active:
                self._hands.stop("said")
            end_control = getattr(self.router, "end_control_mode", None)
            if end_control is not None:
                end_control()
            return
        if kind == "toggle_control_mode":
            if getattr(self.router, "control_mode", False):
                if self._hands.active:
                    self._hands.stop("said")
                self.router.end_control_mode()
            else:
                start_control = getattr(self.router, "start_control_mode", None)
                if start_control is not None:
                    start_control()
            return
        if kind == "text":  # typed in the window: the text, or {"text", "files"}
            given = value if isinstance(value, dict) else {"text": value}
            if text := str(given.get("text") or "").strip():
                self.handle_text(text, files=given.get("files"))
        elif kind == "meant_you":  # it left it alone, but it was for it
            self.meant_you(str(value or ""))
        elif kind == "command":  # one of your commands, by its name
            self.handle_text(str(value), command=str(value))
        elif kind == "phone":  # the phone page (phone/hub.py): {"text", "spoken"?, "files"?}
            text = str((value or {}).get("text") or "").strip()
            if text:
                from abdoh.router import PHONE_CALL_ASIDE

                aside = PHONE_CALL_ASIDE if value.get("handsfree") else False
                try:
                    self.handle_text(text, aside=aside,
                                     phone=str(value.get("phone") or "") or True,
                                     spoken=bool(value.get("spoken")),
                                     files=value.get("files"),
                                     camera=str(value.get("camera") or ""),
                                     screen=bool(value.get("screen")))  # fmt: skip
                finally:
                    self.bus.emit("phone_done", None)  # a call on the phone listens again
        elif kind == "phone_control":  # the phone's quick controls: {"kind", "value"}
            self._phone_control(value)
        elif kind == "phone_call_answer":  # the phone's call about open apps: {"id", "outcome"}
            value = value if isinstance(value, dict) else {}
            self.call_answered(int(value.get("id") or 0), str(value.get("outcome") or ""))
        elif kind == "stop_phone_remote":  # the window's banner: the phone lets go of the mouse
            remote = getattr(self.phone, "remote", None)
            if remote is not None:
                remote.stop()
        elif kind == "pause":
            self.set_paused(True)
        elif kind == "resume":
            self.set_paused(False)
        elif kind == "reload":
            error = self.router.registry.refresh(force=True)
            count = len(self.router.registry.commands)
            message = f"Commands file error: {error}" if error else f"Loaded {count} commands."
            self.bus.emit("history", f"Abdoh: {message}")
        elif kind == "settings_changed":  # saved in the app
            from abdoh.config import load_config

            self.apply_settings(load_config(self.cfg.app_dir))
        elif kind == "show_drawing":  # Settings -> Show me (story 271)
            self.show_drawing()
        elif kind == "say_sample":  # the app's "test voice" button, even with voice replies off
            threading.Thread(
                target=self._speak_sample, args=(value or SAMPLE,), daemon=True
            ).start()
        elif kind == "commands_changed":  # saved in the app: use them right away
            error = self.router.registry.refresh(force=True)
            if error:
                self.bus.emit("history", f"Abdoh: Commands file error: {error}")
        elif kind == "edit_commands":
            from abdoh.commands.actions import ActionError, open_in_editor

            try:
                open_in_editor(self.cfg.commands_path)
            except ActionError as e:
                self.bus.emit("history", f"Abdoh: {e}")
        elif kind == "mode":  # the window or the tray: a mode's name, or "" for normal
            self._switch_mode(str(value or ""))
        elif kind == "start":  # a command or a mode whose time it is: the start's id
            self._start_by_itself(str(value or ""))
        elif kind in ("start_over", "start_ended"):  # not now, or its app closed
            self._start_over(str(value or ""), ended=kind == "start_ended")
        elif kind == "role":  # the window: a role's name, or "" to stop acting
            self._switch_role(str(value or ""))
        elif kind == "window_open":  # the window was shown, or hidden (or minimized)
            self._window_open = bool(value)
            if not value:
                self._window_focused = False
        elif kind == "window_focused":  # focused vs switched to another app on the laptop
            self._window_focused = bool(value)
        elif kind == "say":  # the window: a few words to say (where the PDF went)
            self.say_later(str(value))  # after the reply that's being said
        elif kind == "board_pdf_done":  # the window answered "save the board"
            self._board_pdf_done(value)
        elif kind == "phone_board_pdf":  # the phone's Save as PDF on its board: {"phone"}
            self._save_board(phone=str((value or {}).get("phone") or "") or True, whole=True)
        elif kind == "board_cleared":  # the Act as page's Clear button
            self._board_cards.clear()
            self._board_shown = False
        elif kind == "keep_listening":  # the Act as page: listen without the wake word or not
            if self.acting is not None:
                self.acting.set_listening(bool(value))
        elif kind == "stop_speaking":
            self._stopped_by_you()
        elif kind == "stop_job":  # the window's Stop on background work: its id
            self.stop_jobs(str(value or ""))
        elif kind == "dismiss_job":  # the window's × on work that ended: its id
            self.jobs.remove(str(value or ""))
        elif kind == "stop_watch_for":  # the window's Stop on something watched: its id
            self.watching.remove(str(value or ""))
        elif kind == "forget_today":  # the Memory page deleted today's conversation
            self.router.forget_today()
            self.bus.emit("chat_clear")
        elif kind == "memory_changed":  # the page deleted something on a day
            self._memory_changed()
        elif kind == "today_back":  # ... and took it back: the chat's lines
            self.router.today_back()
            self.bus.emit("chat_back", list(value or []))
        elif kind == "listen":
            self.push_to_talk()  # the window's Talk button
        elif kind == "voice":
            self.set_voice(bool(value))
        elif kind == "set_key":
            self._set_key(value or "")
        elif kind == "quit":
            self.stop()
            self.bus.emit("quit")

    def _set_key(self, key: str) -> None:
        from abdoh.claude.brain import make_brain

        key = key.strip()
        save_api_key(self.cfg.env_path, key)
        self.cfg.anthropic_api_key = key or None
        self._use_brain(make_brain(self.cfg))
        self.bus.emit(
            "history", "Abdoh: Claude key saved." if key else "Abdoh: Claude key removed."
        )

    def _claude_switched(self, account: str, back: bool) -> None:
        """Automatic moved to another AI account: on to the next one (said in the reply), or
        back to one before it once it rested (only shown)."""
        if back:
            from abdoh.claude.chain import WHO

            who = WHO.get(account, account)
            self.bus.emit("history", f"Abdoh: {who[:1].upper()}{who[1:]} answers again.")
        self._report_claude()

    def _first_ai_again(self, now: float) -> None:
        """Automatic goes back to your first AI by itself once it can answer again."""
        look = getattr(self.router.brain, "look_again", None)
        if look is not None:
            look(used=now - self._last_exchange < AI_BACK_USED_SECONDS)

    def _report_claude(self) -> None:
        """Show which AI answers and how it's connected ({name, label, status}: Claude,
        ChatGPT, OpenRouter's model). Claude Code's sign-in is checked in the background."""
        from abdoh.claude.brain import ai_info, ai_names

        brain = self.router.brain
        if brain is None:
            self.bus.emit("claude", ai_info(None))
            return
        self.bus.emit("claude", {**ai_names(brain), "status": brain.name})

        def check() -> None:
            self.bus.emit("claude", ai_info(brain))

        threading.Thread(target=check, name="abdoh-claude-status", daemon=True).start()

    # ----- Abdoh from your phone (abdoh/phone) -----

    def _phone_switch(self) -> None:
        """Start or stop the phone page as the Phone switch says (a new port: start again)."""
        service = self.phone
        if service is not None and (not self.cfg.phone or service.port != self.cfg.phone_port):
            self._phone_off()
        if not self.cfg.phone or self.phone is not None:
            return
        from abdoh.phone.live import LiveScreen
        from abdoh.phone.media import screen_picture
        from abdoh.phone.server import PhoneService

        service = PhoneService(self.cfg, self.bus, hear=self._phone_hear, voice=self._phone_voice,
                               modes=lambda: self.modes.names() if self.modes else [],
                               screen=screen_picture, clipboard=self._clipboard_text,
                               set_clipboard=self._set_clipboard,
                               live=LiveScreen(names=self._screen_names),
                               settings=(self._settings_view, self.change_setting),
                               alarms=self.alarms, cancel_alarm=self.cancel_alarm,
                               starts=(self._phone_starts, self._switch_start),
                               more_time=self.more_time,
                               remote_allowed=lambda: self.cfg.phone_control,
                               lamps=self._lamps, commands=self._commands,
                               wakeups=self.wake.do if self.wake else None,
                               pages=(self.pages, lambda: self.cfg.claude.allow_pages))  # fmt: skip
        try:
            service.start()
        except OSError as e:
            log.warning("The phone page couldn't start on port %d: %s", self.cfg.phone_port, e)
            self.phone_error = PHONE_PORT_TAKEN.format(port=self.cfg.phone_port)
            self.bus.emit("phone", {"error": self.phone_error})
            return
        self.phone, self.phone_error = service, ""
        self.bus.emit("phone", {"error": ""})

    def _commands(self) -> list:
        """Your commands (commands.yaml, as read now), for the phone's controls."""
        registry = getattr(self.router, "registry", None)
        if registry is None:
            return []
        registry.refresh()  # changed in the file meanwhile: the new ones
        return list(registry.commands)

    def _lamps(self):
        """Your lamps (lights.Lamps), for the phone's controls; None without any."""
        lamps = getattr(getattr(self.router, "computer", None), "lamps", None)
        return lamps if lamps is not None and lamps.all() else None

    def _phone_off(self) -> None:
        service, self.phone = self.phone, None
        if service is not None:
            try:
                service.stop()
            except Exception:
                log.exception("Couldn't stop the phone page")

    def _phone_hear(self, audio: bytes) -> str:
        """What was said in a recording from the phone (16 kHz mono 16-bit)."""
        if self.transcriber is None:
            raise RuntimeError("no speech recognition")
        text = self.transcriber.transcribe(audio)
        log.info("Heard from the phone: %r", text)
        return text

    def _phone_control(self, value) -> None:
        """A quick control on the phone: a mode, music and volume, or locking the computer."""
        from abdoh.commands.actions import ActionError

        kind = str((value or {}).get("kind") or "")
        arg = str((value or {}).get("value") or "")
        computer = getattr(self.router, "computer", None)
        log.info("The phone's controls: %s %s", kind, arg)
        try:
            if kind == "away":  # the phone's away banner: back, or who gets it
                said = self.away.back() if arg == "back" else self.away.set_audience(arg)
                self.to_phones(said, "Abdoh", "away")
                return
            if kind == "mode":
                with self._handle_lock:  # its question (screens missing) goes to the phone
                    self._phone_turn = True
                    try:
                        self._switch_mode(arg, phone=str((value or {}).get("phone") or ""))
                    finally:
                        self._phone_turn = False
            elif kind == "media" and computer is not None:
                computer.media(arg)
            elif kind == "lock" and computer is not None:
                computer.lock()
        except ActionError as e:
            self.bus.emit("history", f"Abdoh: {e}")

    def _phone_voice(self, text: str) -> bytes | None:
        """A sentence in Abdoh's voice as WAV for the phone, or None: the phone's own voice
        says it (the Windows voice can't make audio to send)."""
        render = getattr(self.speaker, "render", None)
        return render(text) if render is not None else None

    def serve_requests(self) -> None:
        """Process UI requests until stop().

        Typed requests and modes (their actions may wait, their question is said) run on their
        own thread, so "stop speaking" and "pause" are handled right away meanwhile.
        """
        while not self.stop_event.is_set():
            message = self.bus.next_request(timeout=0.2)
            if not message:
                continue
            if message[0] in ("text", "phone", "phone_control", "mode"):
                threading.Thread(
                    target=self._safe_request, args=message, name="abdoh-typed", daemon=True
                ).start()
            else:
                self._safe_request(*message)

    def _safe_request(self, kind: str, value=None) -> None:
        try:
            self.handle_request(kind, value)
        except Exception:
            log.exception("Error handling UI request %r", (kind, value))

    # ----- listening -----

    def run(self) -> None:
        """Listen forever (until stop()). Reopens the mic every few seconds if it goes away."""
        self._connect_brain()
        self._report_claude()
        self._phone_switch()
        self._start_ipc()
        try:
            self._run_loop()
        finally:
            self._stop_ipc()

    def _run_loop(self) -> None:
        if self.engine is not None:
            self.bus.emit("wake", self.engine.label)
        self.bus.emit("hearing", self._hearing_problem())
        if self.modes is not None:
            try:
                self.modes.start()  # a mode that was on before a restart
            except Exception:
                log.exception("Couldn't restore the mode")
            threading.Thread(
                target=self.modes.run_schedule,
                args=(self.stop_event, self.announce),
                kwargs={"also": lambda now: self.starts.tick(now)},
                name="abdoh-mode-times",
                daemon=True,
            ).start()
        self._status_idle()
        self.use_starts(later=True)
        if self.device_watch is not None:
            self.device_watch.start(self.stop_event)
        self.ahead.tick()  # known before your first question
        threading.Thread(target=self._housekeeping, name="abdoh-housekeeping", daemon=True).start()
        if self.wake is not None:
            threading.Thread(target=self.wake.store.run, args=(self.stop_event,),
                             name="abdoh-wake-ups", daemon=True).start()  # fmt: skip
        self.chat_apps.start()  # the linked chat apps' pages, watched while Abdoh runs
        threading.Thread(
            target=self.calendar_heads_up.run,
            args=(self.stop_event,),
            name="abdoh-heads-up",
            daemon=True,
        ).start()
        if self.gpu_speech is not None:
            self.gpu_speech.start()
        if self.model_switch is not None:
            self.model_switch.start()  # a model chosen but not downloaded yet: now
        if self.listen_error:
            log.error("Voice input unavailable: %s", self.listen_error)
            self.stop_event.wait()
            return
        while not self.stop_event.is_set():
            self._reopen_mic.clear()
            if self._devices_stale:
                self._read_devices_again()
            try:
                mic = self.mic_factory()
                mic.start()
            except MicrophoneError as e:
                self._mic_problem(e)
                continue
            self.mic, opened = mic, time.monotonic()
            self._new_mic(mic)
            name = getattr(mic, "name", "")
            log.info("Listening for the wake word%s.", f" ({name})" if name else "")
            self._status_idle()
            try:
                while not self.stop_event.is_set() and not self._reopen_mic.is_set():
                    if self._mic_leased:
                        self._wait_out_lease(mic)
                        continue
                    if self._capture is not None:
                        self._record_capture(mic)
                    else:
                        self._listen_once(mic)
            except MicrophoneError as e:
                if time.monotonic() - opened > MIC_REST_SECONDS:
                    self._mic_tries, self._mic_error = 0, ""  # it worked until now
                self._mic_problem(e)
            finally:
                self.mic = None
                mic.stop()

    def _switch_mode(self, name: str, phone: str = "") -> None:
        """A mode from the window's or the phone's button (`phone`: its id). Apps it was to
        open that are already open are asked about, as when it's said (story 194)."""
        from abdoh.commands.actions import ActionError
        from abdoh.router import OPEN_ASKED_SECONDS

        if self.modes is None:
            return
        computer = getattr(self.router, "computer", None)
        checking = bool(name) and computer is not None and hasattr(self.router, "ask_about_open")
        if checking:
            computer.open_check = []
        try:
            reply = self.modes.activate(name) if name else self.modes.deactivate()
        except ActionError as e:
            reply = str(e)
        except Exception:
            log.exception("Couldn't switch the mode")
            reply = SORRY
        question, which = "", 0
        if checking and isinstance(reply, Question):
            computer.open_check = None
        elif checking:
            wait = OPEN_WAIT_SECONDS + CALL_WAIT_SECONDS + 30 if phone else OPEN_ASKED_SECONDS
            question, which = self.router.ask_about_open(wait)
        if question and phone:
            self.bus.emit("history", f"Abdoh: {reply}")
            self._ask_open_on_phone(question, which, phone)
            return
        if question:  # the window's button: you're at the computer, as if you'd said it
            reply = Question(f"{reply} {question}".strip())
        if isinstance(reply, Question):  # it needs screens that aren't there: ask, and listen
            self.say(reply)
            if self._phone_turn:  # asked from the phone: Yes and No there
                self.bus.emit("phone_question", str(reply))
            elif self.voice_enabled:
                self.push_to_talk()
            return
        self.bus.emit("history", f"Abdoh: {reply}")

    # ----- apps already open, after a mode's button on the phone (story 194) -----

    def _ask_open_on_phone(self, question: str, which: int, phone: str) -> None:
        """The phone's app is in front: Abdoh calls it. Not: a notification and the question
        in its chat. Either way, unanswered, the apps open as usual."""
        hub = getattr(self.phone, "hub", None)
        try:
            here = hub is not None and hub.here(phone)
        except Exception:
            log.exception("Couldn't tell whether the phone's app is open")
            here = False
        if not here:
            return self._ask_on_phone(question, which, phone)
        log.info("Calling the phone about apps already open")
        self._open_call = {"which": which, "phone": phone, "text": question}
        self.bus.emit("phone_call", {"id": which, "for": phone, "text": question,
                                     "seconds": CALL_RING_SECONDS})  # fmt: skip
        self.start_timer(CALL_WAIT_SECONDS, lambda: self.call_answered(which, "missed"))

    def _ask_on_phone(self, question: str, which: int, phone: str) -> None:
        self.bus.emit("phone_question", {"text": question, "for": phone})
        self.start_timer(OPEN_WAIT_SECONDS, lambda: self._open_anyway(which, phone))

    def call_answered(self, which: int, outcome: str) -> None:
        """The phone's call: "answered" (it asks in the call), "declined" or "missed" (it
        asks in a message instead)."""
        call = self._open_call
        if call is None or call["which"] != which:
            return
        self._open_call = None
        log.info("The call about open apps: %s", outcome)
        if outcome == "answered":
            self.start_timer(OPEN_WAIT_SECONDS, lambda: self._open_anyway(which, call["phone"]))
        else:
            self._ask_on_phone(call["text"], which, call["phone"])

    def _open_anyway(self, which: int, phone: str) -> None:
        """Nobody answered: the apps open as they would have."""
        items = self.router.unanswered(which)
        computer = getattr(self.router, "computer", None)
        if not items or computer is None:
            return
        opened = []
        for item in items:
            try:
                computer.launch(item["name"], force=True)
                opened.append(item["name"])
            except Exception:
                log.exception("Couldn't open %s", item["name"])
        if not opened:
            return
        from abdoh.router import _and_list

        text = NO_ANSWER_OPENED.format(apps=_and_list(opened))
        self.bus.emit("history", f"Abdoh: {text}")
        self.bus.emit("phone_note", {"text": text, "for": phone})

    # ----- roles ("act as my German teacher") -----

    def use_roles(self, acting) -> None:
        """Roles: the router starts them by name, Claude with ACTION role, modes and commands
        with the role setting and action."""
        self.acting = acting
        self.router.acting = acting
        if self.router.computer is not None:
            self.router.computer.acting = acting

    def _speech_rate(self) -> int:
        """Your voice speed, slower or faster while a role says so."""
        from abdoh.roles.model import SPEED_FACTORS

        role = self.acting.current if self.acting is not None else None
        return round(self.cfg.tts_rate * SPEED_FACTORS.get(role.speed if role else "normal", 1))

    def _role_changed(self, role) -> None:
        """A role started or ended: the voice's speed, and the window."""
        configure = getattr(self.speaker, "configure", None)
        if configure:
            try:
                configure(rate=self._speech_rate())
            except Exception:
                log.exception("Couldn't change the voice speed")
        self.bus.emit("board", None)  # a new role (or none): a clean board
        self._board_cards.clear()
        self._pictures_asked.clear()
        self.bus.emit("role", role.name if role is not None else "")
        self._board_shown = False
        self._show_listening()
        if role is not None and self.cfg.openrouter_api_key:  # AI pictures: read the credit
            threading.Thread(target=self._read_credit, name="abdoh-credit", daemon=True).start()
        lamps = getattr(self.router.computer, "lamps", None)
        if role is None and lamps is not None:  # the mood it set goes, in the background
            threading.Thread(target=self._lamps_back, args=(lamps,), daemon=True).start()

    def _read_credit(self) -> None:
        from abdoh.claude.openrouter import credit_left

        try:
            credit_left(self.cfg.openrouter_api_key, fresh=True)
        except Exception:
            log.debug("Couldn't read the OpenRouter credit", exc_info=True)

    @staticmethod
    def _lamps_back(lamps) -> None:
        try:
            if lamps.put_back():
                log.info("The lamps are back as they were before the role")
        except Exception:
            log.exception("Couldn't put the lamps back")

    # The page writes the board out at about this many characters a second (board.js); Abdoh
    # waits as long (at most BOARD_WAIT_MAX per line) before speaking on, like a teacher who
    # writes a line, then explains it.
    NOTICE_SECONDS = 0.5  # the notice sound, before the words
    BOARD_CHARS_PER_SECOND = 40
    BOARD_WAIT_MAX = 3.0

    def _on_board(self, card: int, text: str) -> None:
        """A role's board card grew by a line. For a new card the window comes up on the Act as
        page; then Abdoh waits while the page writes the new part out."""
        job = getattr(self._job_local, "job", None)
        if job is not None:
            job.board[card] = text  # kept with it, for the next question
        acting = getattr(self.acting, "current", None) if self.acting is not None else None
        if acting is None and not self._phone_turn:
            return self._on_chat_card(card, text, job is None)
        before = self._board_text if card == self._board_card else ""
        new = text[len(before) :] if text.startswith(before) else text
        self.bus.emit("board", {"id": card, "text": text})
        if card != self._board_card:
            self._board_card = card
            if not self._phone_turn:  # from the phone: shown there, the laptop stays as it is
                self.bus.emit("show")
                self.bus.emit("page", "roles")
        self._board_text = text
        self._board_cards[card] = text
        self._turn_board[card] = text
        self._board_shown = True
        self._find_pictures(text)
        self._pause(min(len(new) / self.BOARD_CHARS_PER_SECOND, self.BOARD_WAIT_MAX))

    def _board_titles(self) -> list[str]:
        """The first line of each card on the board this request would add to: a role's or a
        phone's. None for the chat, where each answer has its own."""
        if date.today() != self._board_day:
            self._board_cards.clear()
            self._board_day = date.today()
        acting = getattr(self.acting, "current", None) if self.acting is not None else None
        if acting is None and not self._phone_turn:
            return []
        firsts = (
            next((ln.strip("#*`>[]- ") for ln in text.splitlines() if ln.strip("#*`>[]- ")), "")
            for text in self._board_cards.values()
        )
        return [first[:60] for first in firsts if first][-5:]

    def _clear_board(self) -> None:
        """ACTION board: clear. What this reply already wrote stays."""
        self.bus.emit("board", None)
        self._board_cards = dict(self._turn_board)
        self._pictures_asked.clear()
        for card, text in self._board_cards.items():
            self.bus.emit("board", {"id": card, "text": text})
            self._find_pictures(text)
        self._board_shown = bool(self._board_cards)

    def _on_chat_card(self, card: int, text: str, show: bool) -> None:
        """Outside a role, what the AI shows (a table, math, code, a chart...) goes into the
        home page's chat, under its answer (story 188); the Act as board is for roles. For a
        new card the window comes up on the home page (not for work in the background)."""
        self.bus.emit("chat_card", {"id": card, "text": text})
        if card != self._chat_card:
            self._chat_card = card
            if show:
                self.bus.emit("show")
                self.bus.emit("page", "home")
        self._turn_board[card] = text
        self._find_pictures(text)

    def _on_mail_view(self, shown: dict) -> bool:
        """ACTION mail: show: the whole email, as it looks, in the home page's chat (story
        189). False when asked from the phone: then the router shows its text there."""
        if self._phone_turn:
            return False
        self._mails_shown += 1
        self.bus.emit("mail_view", {**shown, "key": f"m{self._mails_shown}"})
        if getattr(self._job_local, "job", None) is None:
            self.bus.emit("show")
            self.bus.emit("page", "home")
        return True

    def _pause(self, seconds: float) -> None:
        """Wait a moment in the middle of a reply (ends early if you talk over it)."""
        if seconds > 0:
            self._interrupted.wait(seconds)

    def _switch_role(self, name: str) -> None:
        """The window's Start and Stop buttons."""
        if self.acting is None:
            return
        reply = (
            self.acting.switch(name) if name else ("Stopped acting." if self.acting.stop() else "")
        )
        if reply:
            self.bus.emit("history", f"Abdoh: {reply}")

    def use_modes(self, engine) -> None:
        """Modes: the router hears "movie mode", the `mode:` action reaches them."""
        self.modes = engine
        self.router.modes = engine
        if self.router.computer is not None:
            self.router.computer.modes = engine

    def _hearing_problem(self) -> str:
        """Why Abdoh can't hear you over its own voice ("" when it can)."""
        watch = self.voice_watch
        if watch is None or watch.canceller is None:
            return NO_ECHO_CANCELLER
        if not getattr(watch.tap, "available", False):
            return NO_SPEAKER_TAP
        return ""

    def _mic_problem(self, error: Exception) -> None:
        self._awaiting_answer = False  # too late to answer once the mic is back
        self._devices_stale = True  # unplugged, or the computer slept: devices may be new
        self._mic_tries += 1
        rests = self._mic_tries > MIC_TRIES and self.device_watch is not None
        if str(error) != self._mic_error:  # said once, not every few seconds all day
            self._mic_error = str(error)
            log.warning("%s. Trying again every %.0f s.", error, self.mic_retry_seconds)
        elif self._mic_tries == MIC_TRIES + 1:
            log.info("Still no microphone: one that's plugged in is noticed by itself.")
        self.bus.emit("status", "Error: microphone not available, retrying")
        # (a new device, or another microphone chosen in Settings, ends the wait)
        self._reopen_mic.wait(MIC_REST_SECONDS if rests else self.mic_retry_seconds)

    def _listening_failed(self, error: Exception) -> None:
        """An unexpected error while listening: tried again at once, but one that keeps coming
        (a wake word model that can't run) neither fills the log nor keeps a core busy."""
        again = time.monotonic() - self._listen_failed_at < LISTEN_AGAIN_SECONDS
        self._listen_fails = self._listen_fails + 1 if again else 1
        if self._listen_fails == 1 or repr(error) != self._listen_error:
            log.exception("Error while listening")
        elif self._listen_fails == 2:
            log.warning("The same error while listening again: trying less often")
        self._listen_error = repr(error)
        self._status_idle()
        if self._listen_fails > 1:
            self._reopen_mic.wait(min(LISTEN_WAIT_MOST, 0.25 * 2.0 ** min(self._listen_fails, 10)))
        self._listen_failed_at = time.monotonic()

    # ----- keeps listening in a lesson: you just talk, no wake word -----

    def keeps_listening(self) -> bool:
        """In a lesson, Abdoh hears you without the wake word: a role is on (and you didn't say
        to stop listening), Abdoh's window is open, the board shows something, and you or Abdoh
        said something in the last lesson_listen_seconds (a setting; 0 = never). And while a
        wake-up call goes on, until it's answered. Otherwise, as usual: the wake word."""
        return self._talks_freely() or self._call_listens()

    def _on_call_now(self) -> bool:
        """Another app records, looked up at most every few seconds: this is asked for every
        block of the microphone."""
        now = time.monotonic()
        if now - self._call_seen[0] >= CALL_CHECK_SECONDS:
            self._call_seen = (now, bool(self._others_recording()))
        return self._call_seen[1]

    def _call_listens(self) -> bool:
        """A wake-up call goes on here: Abdoh listens for your answer, between the rounds too."""
        return self.wake is not None and self.wake.listens()

    def _only_for_the_call(self) -> bool:
        return self._call_listens() and not self._talks_freely()

    def _talks_freely(self) -> bool:
        if self._watch_on() or self._control_mode_on():
            # watching or controlling the screen: talk directly, no wake word
            return not (self.cfg.watching_in_calls == "stop" and self._on_call_now())
        acting = self.acting
        quiet = float(self.cfg.lesson_listen_seconds or 0)
        return bool(
            quiet > 0
            and acting is not None
            and acting.keeps_listening
            and self._window_open
            and self._board_shown
            and time.monotonic() - self._last_exchange < quiet
        )

    def _show_listening(self) -> None:
        """Tell the window: listening without the wake word in lessons (on), and right now."""
        acting = self.acting
        now = self.keeps_listening()
        if now != self._listening_now:
            watching = self._watch_on()
            controlling = self._control_mode_on()
            why = (
                "Control mode"
                if controlling
                else "Watching the screen"
                if watching
                else "Wake-up call"
                if self._only_for_the_call()
                else "In a lesson"
            )
            log.info(
                f"{why}: listening without the wake word"
                if now
                else "No lesson, wake-up call, watch or control mode: the wake word again"
            )
        self._listening_now = now
        on = bool(acting is not None and acting.keeps_listening and self.cfg.lesson_listen_seconds)
        self.bus.emit("listening", {"on": on, "now": now})

    def _is_window_focused(self) -> bool:
        """Whether Abdoh's window is open AND actively in front (not behind another app)."""
        if not self._window_open:
            return False
        if self._window_focused is False:
            return False
        if self._foreground_check is not None:
            try:
                fg = self._foreground_check()
                if fg is not None:
                    return bool(fg)
            except Exception:
                log.debug("Couldn't check foreground window", exc_info=True)
        return self._window_focused is not False

    def _judge_answer(self, question: str, words: str) -> str:
        """Whether the user's own `words` mean yes, no or something else, to a question Abdoh
        asked (system_skills.answer_to): the cheapest model of the user's AI, a few seconds."""
        prompt = system_skills.JUDGE_PROMPT.format(question=question, words=words)
        return self.ask_quick(prompt, JUDGE_SECONDS)

    def ask_quick(self, prompt: str, seconds: float) -> str:
        """One question to the cheapest model of the user's AI, with no tools and nothing of the
        conversation. "" when none answers in time."""
        from abdoh_core.ai.oneshot import ask_quick

        backend = str(getattr(getattr(self.cfg, "claude", None), "backend", "auto") or "auto")
        if backend == "off":
            return ""
        account = "" if backend == "auto" else backend
        return ask_quick(self.cfg, prompt, seconds=seconds, account=account)

    def _show_codoh(self, chat: str = "") -> None:
        """Focus standalone Codoh (with `chat` if given) via IPC."""
        bridge = getattr(self, "codoh_bridge", None)
        if bridge is not None:
            bridge.open_app(chat)

    def _codoh_note(self) -> str:
        """What Codoh is doing, for Claude, only when standalone Codoh is connected via IPC."""
        bridge = getattr(self, "codoh_bridge", None)
        if bridge is not None:
            return bridge.brief()
        return ""

    # ----- watching the screen (abdoh/watch.py): looking, and listening without the wake word

    def _watch_on(self) -> bool:
        return bool(getattr(self.router, "watching", False)) and not self.paused

    def _watch_changed(self, on: bool) -> None:
        """A watch began (Claude: ACTION watch), changed or ended: look every few seconds while
        it's on (one loop per watch), and show it in the window."""
        watch = getattr(self.router, "watch", None)
        if self.cfg.draw_on_screen and (self._ink is not None or on):
            from abdoh.claude.screen import grab_place

            self._overlay().watching(grab_place() if on else None)  # its edge glows
        if on and watch is not None:
            self.bus.emit("watch", {"goal": watch.goal, "suggest": watch.suggest})
            self._start_monitor_follow()
            if self._watch_looks == watch.generation:
                return  # the same watch, changed: its loop goes on
            self._watch_looks = watch.generation
            threading.Thread(
                target=self._watch_loop,
                args=(watch.generation,),
                name="abdoh-watch",
                daemon=True,
            ).start()
        else:
            self.bus.emit("watch", None)
            self.bus.emit("history", "Abdoh: (stopped watching your screen)")
        self._show_listening()

    def _watch_busy(self) -> bool:
        """Someone is talking or Abdoh is actively clicking/typing: no background look now."""
        return bool(
            self._handle_lock.locked()
            or self._recording
            or self._heard_for > 0
            or self._hands.active
        )

    def _watch_loop(self, generation: int) -> None:
        """Every watch_seconds while the watch is on: a picture of the screen when it changed
        and nobody is talking. Ends with the watch, "stop listening", or after watch_minutes
        without a word from the user."""
        from abdoh.claude.screen import idle_seconds
        from abdoh.watch import ACTIVE, LIVE_POLL, RESTING_POLL, SETTLE

        watch = self.router.watch
        live = bool(self.cfg.watch_live)  # story 269: as soon as a change settles
        every = LIVE_POLL if live else max(self.WATCH_MIN_SECONDS, float(self.cfg.watch_seconds))
        while not self.stop_event.wait(every):
            if live:  # quick while you're doing something, slower while you aren't
                every = LIVE_POLL if idle_seconds() < ACTIVE else RESTING_POLL
            if watch.generation != generation or not watch.active:
                return  # ended, or a new watch took over
            if self.paused:
                self.router.end_watch()
                return
            limit = float(self.cfg.watch_minutes) * 60
            if limit > 0 and watch.quiet_for() > limit:
                self._watch_timed_out()
                return
            if self._watch_busy() or self._silent_now():
                continue
            try:
                shot = watch.look(SETTLE if live else 0.0)
            except Exception as e:  # the screen can't be captured right now (locked, ...)
                log.warning("Couldn't take a picture of the screen: %s", e)
                continue
            if shot is not None:
                self._watch_frame(*shot)

    def _watch_frame(self, image: bytes, window) -> None:
        """Show Claude the screen; say what it says (usually nothing: the user is doing fine).
        Skipped when a request took the floor meanwhile."""
        said = self._speak_about_screen(
            lambda: self.router.watch_frame(
                image, getattr(window, "title", ""), getattr(window, "program", "")
            ),
            watching=True,
        )
        if said:
            watch = self.router.watch
            if watch is not None:
                watch.note(said)

    def _speak_about_screen(self, ask: Callable, watching: bool = False) -> str:
        """Say what the AI says about the screen, nobody having asked (a watch, a step done):
        what was said. Skipped when a request took the floor meanwhile."""
        if not self._handle_lock.acquire(blocking=False):
            return ""
        said = ""
        try:
            if self.paused or (watching and not self.router.watching):
                return ""
            self._interrupted.clear()
            self._you_stopped = False
            self._floor.set()
            self._watching = False  # the voice watch follows this reply afresh
            self._spoke = self._answered = False
            self._request = ""
            said = self._speak_stream(ask(), time.perf_counter())
        except Exception:
            log.exception("Error while speaking about the screen")
        finally:
            self.earcons.stop_ticking()  # talked over meanwhile: no tick left on after it
            self._handle_lock.release()
        if said:
            self._unduck_unless_listening()
            self._quiet_for_hearing()
            self._status_idle()
        return said

    def _watch_timed_out(self) -> None:
        minutes = float(self.cfg.watch_minutes)
        if not self.router.end_watch():
            return
        with self._handle_lock:
            self._interrupted.clear()
            self._say_or_show(
                f"I stopped watching your screen: you haven't said anything for {minutes:g} "
                "minutes. Ask me again if you need me."
            )
            self._unduck_unless_listening()
            self._status_idle()

    def _hearing_vad(self):
        if self._hear_vad is None and self.vad is not None:
            fresh = getattr(self.vad, "fresh", None)
            self._hear_vad = fresh() if fresh else self.vad
        return self._hear_vad

    def _hear(self, block: bytes) -> bool:
        """Every microphone block while waiting for the wake word: True when you started talking
        while Abdoh keeps listening. Never while Abdoh talks, nor just after (its own voice)."""
        now = time.monotonic()
        if self.keeps_listening() != self._listening_now:
            self._show_listening()  # a lesson began or ended (the window, the board, quiet)
        deaf = self.paused and not self._call_listens()  # (a call listens while paused too)
        if deaf or self._handle_lock.locked() or not self._listening_now:
            self._hearing, self._heard_for = False, 0.0
            cooldown = (
                self.CONTROL_SILENT_COOLDOWN
                if self._control_mode_on() and not getattr(self, "_spoke", False)
                else self.HEAR_AFTER_SPEAKING_SECONDS
            )
            self._hear_from = now + cooldown
            return False
        vad = self._hearing_vad()
        if vad is None or now < self._hear_from:
            return False
        if not self._hearing:
            self._hearing, self._heard_for = True, 0.0
            vad.reset()
        if vad.is_speech(block):
            self._heard_for += len(block) / BYTES_PER_SECOND
        else:
            self._heard_for = 0.0  # a click or a cough: not talking yet
        onset = self.CONTROL_ONSET_SECONDS if self._control_mode_on() else self.HEAR_ONSET_SECONDS
        if self._heard_for < onset:
            return False
        self._hearing = False  # the recording resets it; afterwards, start afresh
        return True

    def _quiet_for_hearing(self) -> None:
        """Abdoh just answered: while it keeps listening, its own voice dies away first. In
        Control Mode when Abdoh stayed silent, re-listen immediately with zero cooldown."""
        self._hearing = False
        now = time.monotonic()
        cooldown = (
            self.CONTROL_SILENT_COOLDOWN
            if self._control_mode_on() and not getattr(self, "_spoke", False)
            else self.HEAR_AFTER_SPEAKING_SECONDS
        )
        self._hear_from = now + cooldown
        self._last_exchange = now

    def _on_speech(self) -> None:
        """You started talking while Abdoh keeps listening: hear you out (no chime: you're
        already talking). For a wake-up call nothing else changes: it may be the television, or
        the music it plays."""
        self._via_speech = True
        self._for_call = self._only_for_the_call()
        if self._for_call:
            self._warm_speech()
            self._recording = True
            self._interrupted.clear()
            return
        self._warm_speech()
        self._recording = True
        self._interrupted.clear()
        talk = getattr(self.router, "talk", None)
        if talk is not None and talk.elsewhere() and self.cfg.side_talk != "all":
            return  # you're talking to someone else: the music stays as it is
        self._duck()
        self.bus.emit("status", "Listening to you...")

    def _self_edited(self, kind: str) -> None:
        """Claude changed one of your commands, modes or roles: the role that's on follows its
        new settings, and the app's page shows the change."""
        acting = self.acting
        if kind == "role" and acting is not None and acting.current is not None:
            fresh = acting.find(acting.current.name)
            if fresh is not None and acting.current.saved:
                acting.current = fresh  # e.g. "make the German teacher speak slower"
                configure = getattr(self.speaker, "configure", None)
                if configure:
                    configure(rate=self._speech_rate())
        self.bus.emit(f"{kind}s", None)  # "commands", "modes", "roles"
        self.shortcuts.refresh()  # one that's gone has no keys in Windows any more

    def _listening_changed(self, on: bool) -> None:
        self._show_listening()

    def _may_wake(self) -> bool:
        """With "wake during calls" off, the wake word does nothing while another app uses the
        microphone (a call, a meeting). A wake-up call that's ringing still hears it."""
        if self.cfg.wake_during_calls or (self.wake is not None and self.wake.calling()):
            return True
        others = self._others_recording()
        if others:
            log.info("Wake word ignored: %s uses the microphone", ", ".join(others))
        return not others

    def _on_wake(self) -> None:
        self._warm_speech()  # back in memory by the time you've finished talking
        self._wake_heard = getattr(self.engine, "last_wake", None)
        self._quiet_wake = self.paused
        if self._quiet_wake:
            self._recording = True
            return
        self._duck()
        if self._handle_lock.locked() and self.cfg.wake_word_interrupts:
            self.stop_speaking()  # a typed request is being answered: you get the floor
        self._woke = time.perf_counter()
        self._recording = True
        self._interrupted.clear()
        self.bus.emit("status", "Thinking...")

    def _listen_once(self, mic) -> None:
        """Listen for one request and answer it. The other apps get their volume back after
        the answer, unless Abdoh goes on listening for more."""
        try:
            self._listen_and_answer(mic)
        finally:
            self._your_turn = False  # whatever happened to it, never keep the music paused
            if not (self._awaiting_answer or self._codoh_talks) or self.stop_event.is_set():
                self._unduck()  # (while Codoh talks, the end of its notice gives them back)

    def _listen_and_answer(self, mic) -> None:
        answer, self._awaiting_answer = self._awaiting_answer, False
        if not answer:
            self._soft_chime = False
        self._answer_window = answer  # no notice now: it would be heard as your answer
        try:
            text = listen_for_request(
                mic,
                self.engine,
                self.transcriber,
                self,
                self.cfg,
                should_stop=lambda: (
                    self.stop_event.is_set()
                    or self._reopen_mic.is_set()
                    or self._capture is not None
                    or self._mic_leased
                ),
                on_wake=self._on_wake,
                vad=self.vad,
                pressed=self._take_listen_now,
                on_listen=self._on_listen,
                answer=answer,
                on_nothing=self._heard_nothing,
                answer_wait=self._answer_wait,
                observe=lambda block: self._observe(block, mic),  # a typed request's reply
                on_voice=self._heard_voice,
                on_unclear=self._heard_unclear,
                on_missed=self._missed_after_wake,
                hear=self._hear,
                on_speech=self._on_speech,
                fast_speech=lambda: self._control_mode_on() or self._for_call,
                on_speech_end=self._on_control_speech_end,
                only_here=lambda: self._for_call,
                may_wake=self._may_wake,
            )
        except MicrophoneError:
            raise
        except Exception as e:
            self._listening_failed(e)
            return
        finally:
            self._recording = False
            self._quiet_wake = False
            self._answer_window = False
        via_hotkey, self._via_hotkey = self._via_hotkey, False
        via_voice, self._via_voice = self._via_voice, False
        via_speech, self._via_speech = self._via_speech, False
        for_call, self._for_call = self._for_call, False
        aside = answer and self._soft_chime  # the moment after a reply, not an answer to it
        self._soft_chime = False
        self.speaker.language = getattr(self.transcriber, "last_language", "")
        if text and (via_hotkey or answer or via_voice):
            self._handle_spoken(text, aside)  # the hotkey and answers work even while paused
        elif text and for_call:
            self._heard_for_the_call(text)
        elif text and via_speech:
            self._handle_spoken(text, aside=True)  # no wake word: it may be for someone else
        elif text and self.paused:
            # While paused, only "start listening" (in any words) is honored.
            if self._wants_listening(text):
                self._handle_spoken(text)
            else:
                log.info("Paused; ignoring %r", text)
        elif text:
            # Claude decides whether it was for it, knowing how clearly its name was said.
            self._handle_spoken(text, woken=self._wake_heard or True)
            log.debug("Latency: wake word to reply spoken %.2fs", time.perf_counter() - self._woke)
        self._status_idle()
        mic.clear()  # don't react to our own voice
        if not self._control_mode_on():
            self.engine.reset()

    def _heard_for_the_call(self, text: str) -> None:
        """Something was said while a wake-up call goes on: your answer to it, something for
        Abdoh by name, or nobody's business (the television, talk in the room)."""
        from abdoh.commands.matcher import normalize, strip_wake_words

        said = normalize(text)
        named = strip_wake_words(text, getattr(self.router, "wake_words", [])) != said
        if self.wake is not None and self.wake.answers(text):
            self._handle_spoken(text)
        elif named and not self.paused:
            self._handle_spoken(text, woken=True)
        else:
            log.info("Heard %d words, no answer to the wake-up call", len(said.split()))

    # ----- your voice check (audio/voicecheck.py) -----

    def _find_pictures(self, text: str) -> None:
        """The board asks for pictures ([picture: ...]): each is found in the background, and
        the page shows it when it's there."""
        from abdoh.pictures import picture_lines

        phone = bool(getattr(self, "_phone_turn", False))  # it goes to the phone too
        for what in picture_lines(text):
            if what not in self._pictures_asked:
                self._pictures_asked.add(what)
                threading.Thread(
                    target=self._get_picture,
                    args=(what, phone),
                    name="abdoh-picture",
                    daemon=True,
                ).start()

    def _picture_store(self):
        from abdoh.pictures import FOLDER, Pictures

        if self._pictures is None:
            self._pictures = Pictures(self.cfg.app_dir / FOLDER, ai=self._ai_picture)
            try:
                self._pictures.clean()
            except OSError:
                log.debug("Couldn't clean the board's old pictures", exc_info=True)
        return self._pictures

    @staticmethod
    def _picture_shown(what: str, found) -> dict:
        return {"what": what, "ok": True, "src": found.data_url(), "credit": found.credit,
                "title": found.title, "ai": found.ai, "saved": found.saved}  # fmt: skip

    def _start_chat(self) -> None:
        """Today's chat goes on where it was before a restart (the window and the phone read it
        themselves): from now on it's kept, and its cards get their pictures back."""
        from abdoh import day_chat
        from abdoh.pictures import picture_lines

        self.chat = day_chat.DayChat(self.cfg, self.bus)
        self.chat.start()
        whats = [w for text in day_chat.cards(self.chat.lines()) for w in picture_lines(text)]

        def show() -> None:
            for what in dict.fromkeys(whats):
                shown = {"what": what, "ok": False, "error": f"A picture: {what}"}
                try:
                    found = self._picture_store().kept(what)
                    if found is not None:
                        shown = self._picture_shown(what, found)
                except OSError:
                    log.debug("Couldn't read a picture shown before", exc_info=True)
                self.bus.emit("board_picture", shown)

        if whats:
            threading.Thread(target=show, name="abdoh-pictures", daemon=True).start()

    def _get_picture(self, what: str, phone: bool = False) -> None:
        from abdoh.pictures import PictureError

        try:
            found = self._picture_store().find(what)
            shown = self._picture_shown(what, found)
            log.info("Board picture of %r: %s", what, found.credit)
            if found.ai and found.saved:
                self._last_ai_picture = Path(found.saved)
                if phone:  # a card the phone can save to Photos (share)
                    self.bus.emit("phone_file", {"path": found.saved})
        except PictureError as e:
            shown = {"what": what, "ok": False, "error": str(e)}
            log.info("No board picture of %r: %s", what, e)
            if what.lower().startswith("draw:"):  # no credit, no key: say so, not only show it
                self.say_later(str(e))  # after the reply being said
        except Exception:
            log.exception("Couldn't get a picture for the board")
            shown = {"what": what, "ok": False, "error": "That picture didn't load."}
        self.bus.emit("board_picture", shown)

    def _ai_picture(self, description: str) -> tuple[bytes, str, str]:
        """A picture made by the OpenRouter picture model (the board's [picture: draw: ...])."""
        from abdoh.claude.openrouter import PictureRefused, make_picture
        from abdoh.pictures import PictureError, keep_copy

        model = self.cfg.claude.openrouter_image_model
        try:
            data, mime, cost = make_picture(self.cfg.openrouter_api_key, model, description)
        except PictureRefused as e:
            raise PictureError(str(e)) from e
        name = model.split("/")[-1].replace("-", " ")
        log.info("Made a picture with %s for $%.4f", model, cost)
        saved = ""
        try:
            saved = str(keep_copy(data, mime, description, self._ai_picture_folder()))
            log.info("Kept the AI picture as %s", Path(saved).name)
        except OSError as e:
            log.warning("Couldn't keep the AI picture in Pictures: %s", e)
        return data, mime, f"Made by AI ({name}), ${cost:.3f}", saved

    def _ai_picture_folder(self) -> Path:
        """Where every picture made by AI is kept: Pictures\\Abdoh."""
        from abdoh.claude.code import user_folders
        from abdoh.pictures import AI_FOLDER

        return user_folders()["Pictures"] / AI_FOLDER

    PICTURE_PLACES = {"desktop": "Desktop", "download": "Downloads", "picture": "Pictures"}

    def _save_picture(self, where: str) -> str:
        """Claude: ACTION save_picture: copy the latest AI picture to the desktop, Downloads or
        Pictures. "" when it's there, else why not."""
        from abdoh.claude.code import user_folders
        from abdoh.pictures import copy_to, latest

        place = next((n for k, n in self.PICTURE_PLACES.items() if k in where.lower()), None)
        if place is None:
            return "I can put it on the desktop, in Downloads or in Pictures."
        picture = getattr(self, "_last_ai_picture", None)
        if picture is None or not Path(picture).is_file():
            picture = latest(self._ai_picture_folder())
        if picture is None:
            return "There's no picture made by AI yet."
        try:
            copied = copy_to(picture, user_folders()[place])
        except OSError as e:
            log.warning("Couldn't copy the AI picture to %s: %s", place, e)
            return f"I couldn't put it in {place}: {e.strerror or e}."
        log.info("Copied the AI picture to %s", copied)
        return ""

    def _ai_pictures_now(self) -> str:
        """For the AI, with every message: can it ask for pictures made by AI?"""
        from abdoh.claude.openrouter import known_credit

        key = self.cfg.openrouter_api_key
        if not key:
            return "AI pictures: off (they need an OpenRouter key)"
        left = known_credit(key)
        credit = f", credit left ${left:.2f}" if left is not None else ""
        model = self.cfg.claude.openrouter_image_model.split("/")[-1]
        return f"AI pictures: on ({model}{credit})"

    def _voice_download(self, voice: str, percent: int | None) -> None:
        """A natural voice is downloading (the first time Abdoh speaks its language): the
        Settings page shows how far along it is."""
        from abdoh.speech.tts import LANGUAGE_NAMES

        if percent is None:
            self.bus.emit("voice_download", None)
            return
        code = "en" if voice.startswith("kokoro:") else voice.split("_", 1)[0]
        language = LANGUAGE_NAMES.get(code, voice)
        self.bus.emit("voice_download", {"voice": voice, "language": language, "percent": percent})

    def _voice_files(self):
        from abdoh.audio.voicecheck import FILE, VOICE_DIR, Recordings

        return Recordings(self.cfg.app_dir / VOICE_DIR), self.cfg.app_dir / FILE

    def voice_status(self) -> dict:
        recordings, saved = self._voice_files()
        active = getattr(self.engine, "voice_check", None) is not None
        return {
            "possible": hasattr(self.engine, "voice_check"),  # a wake word model is running
            "active": active,
            "stale": saved.exists() and not active,  # made for another wake word model
            "recorded": recordings.count(),
            "talk": recordings.talk_path.exists(),
        }

    def record_voice(self, kind: str, number: int = 1) -> dict:
        """Record for your voice check (from the window): "phrase" (you say the wake word once,
        saved as recording `number`; number 1 starts afresh) or "talk" (TALK_SECONDS of you
        talking normally). The main loop records it from the open microphone."""
        from abdoh.audio.voicecheck import TALK_SECONDS, write_wav

        if self.mic is None:
            return {"ok": False, "error": "The microphone isn't open."}
        request = {"kind": kind, "done": threading.Event(), "audio": b""}
        self._capture = request
        if not request["done"].wait(TALK_SECONDS + 30):
            self._capture = None
            return {"ok": False, "error": "Abdoh is busy. Try again in a moment."}
        from abdoh.audio.recorder import peak

        audio = request["audio"]
        recordings, _ = self._voice_files()
        if kind == "talk":
            loudest = peak(audio)
            if len(audio) < BYTES_PER_SECOND * TALK_SECONDS / 2 or how_quiet(loudest) == "silent":
                log.info("Voice check: no talk heard (loudest sound %d of 32768)", loudest)
                return {"ok": True, "heard": False, "quiet": how_quiet(loudest)}
            write_wav(recordings.talk_path, audio)
            return {"ok": True, "heard": True}
        if not audio:  # nothing taken for speech: was the microphone silent, or just quiet?
            loudest = request.get("loudest", 0)
            log.info("Voice check: the wake word wasn't heard (loudest sound %d of 32768)", loudest)
            return {"ok": True, "heard": False, "quiet": how_quiet(loudest)}
        if number <= 1:
            for path in recordings.folder.glob("phrase-*.wav"):
                path.unlink(missing_ok=True)
        write_wav(recordings.phrase_path(number), audio)
        return {"ok": True, "heard": True}

    def _record_capture(self, mic) -> None:
        """Record what record_voice() asked for, then go back to listening."""
        from abdoh.audio.recorder import peak
        from abdoh.audio.voicecheck import TALK_SECONDS

        request, audio = self._capture, b""
        request["loudest"] = 0

        def read():  # notes the loudest sound, to tell a silent mic from a quiet word
            block = mic.read()
            request["loudest"] = max(request["loudest"], peak(block))
            return block

        if request["kind"] == "dictate":
            self.bus.emit("status", "Dictating for Codoh...")
            try:
                mic.clear()
                chunks, size = request["chunks"], 0  # the live text reads them as they come
                limit = BYTES_PER_SECOND * 120
                stop_req = request["stop"]
                while size < limit and not stop_req.is_set() and not self.stop_event.is_set():
                    block = mic.read()
                    chunks.append(block)
                    size += len(block)
                audio = b"" if request.get("cancel") else b"".join(chunks)
            except MicrophoneError:
                raise
            except Exception:
                log.exception("Couldn't record dictation for Codoh")
            finally:
                request["audio"] = audio
                self._capture = None
                request["done"].set()
                mic.clear()
                if self.engine is not None:
                    self.engine.reset()
                self._status_idle()
            return

        self.bus.emit("status", "Learning your voice...")
        try:
            mic.clear()
            if request["kind"] == "talk":
                chunks, size = [], 0
                while size < BYTES_PER_SECOND * TALK_SECONDS and not self.stop_event.is_set():
                    block = mic.read()
                    chunks.append(block)
                    size += len(block)
                audio = b"".join(chunks)
            else:
                audio = record_until_silence(
                    read,
                    speech_detector(self.vad, b""),
                    silence_seconds=0.6,
                    max_seconds=4.0,
                    wait_seconds=5.0,
                )
        except MicrophoneError:
            raise
        except Exception:
            log.exception("Couldn't record for the voice check")
        finally:
            request["audio"] = audio
            self._capture = None
            request["done"].set()
            mic.clear()
            if self.engine is not None:
                self.engine.reset()
            self._status_idle()

    def start_dictation(self) -> dict:
        """Start recording raw mic audio for Codoh dictation without triggering wake/router/TTS."""
        if self._capture is not None:
            return {"ok": False, "error": "The microphone is already busy."}
        req = {
            "kind": "dictate",
            "stop": threading.Event(),
            "cancel": False,
            "done": threading.Event(),
            "audio": b"",
            "chunks": [],
            "live": "",
        }
        self._dictation = req
        self._capture = req
        if self.transcriber is not None:
            worker = threading.Thread(target=self._dictation_text, args=(req,), daemon=True,
                                      name="dictation-text")  # fmt: skip
            req["worker"] = worker
            worker.start()
        return {"ok": True}

    def _dictation_text(self, req: dict) -> None:
        """While you dictate, what you've said so far as text (audio/live_text.py, story 264)."""
        from abdoh.audio.live_text import LiveText

        partials = getattr(self.transcriber, "arabic", None) is None  # no cloud call twice a second
        live = req["text"] = LiveText(self.transcriber.transcribe, partials=partials)
        while not req["stop"].wait(DICTATION_TICK) and not req["done"].is_set():
            try:
                req["live"] = live.update(b"".join(list(req["chunks"])))
            except Exception:
                log.exception("Couldn't show the dictation as it's said")
                req["text"] = None  # the whole recording is transcribed at the end instead
                return

    def dictation_text(self) -> dict:
        """What the dictation heard so far (the page shows it in the message box)."""
        req = getattr(self, "_dictation", None)
        if req is None:
            return {"ok": False, "text": ""}
        return {"ok": True, "text": req.get("live", "")}

    def stop_dictation(self, cancel: bool = False) -> dict:
        """Stop an active Codoh dictation recording and return the transcribed text."""
        req = getattr(self, "_dictation", None)
        if req is None:
            return {"ok": False, "error": "Not recording right now."}
        self._dictation = None
        req["cancel"] = bool(cancel)
        req["stop"].set()
        if not req["done"].wait(timeout=6.0):
            if self._capture is req:
                self._capture = None
            return {"ok": False, "error": "Microphone didn't finish in time."}
        if cancel:
            return {"ok": True, "text": ""}
        audio = req.get("audio") or b""
        worker = req.get("worker")
        if worker is not None:
            worker.join(timeout=15.0)  # a transcription it was doing ends first
        if len(audio) < BYTES_PER_SECOND // 4:
            return {"ok": True, "text": ""}
        live = req.get("text")
        try:
            if live is not None and not (worker is not None and worker.is_alive()):
                return {"ok": True, "text": live.finish(audio)}  # only the last piece is left
            text = (self.transcriber.transcribe(audio) or "").strip()
        except Exception:
            log.exception("Codoh dictation transcription failed")
            return {"ok": False, "error": "Couldn't transcribe that recording."}
        return {"ok": True, "text": text}

    def train_voice(self) -> dict:
        """Train your voice check from the recordings, save it and use it right away."""
        from abdoh.audio.voicecheck import train
        from abdoh.audio.wakeword import use_voice_check

        recordings, saved = self._voice_files()
        phrases, talk = recordings.phrases(), recordings.talk()
        if not hasattr(self.engine, "voice_check"):
            return {"ok": False, "error": "The wake word model isn't running."}
        if not phrases or not talk:
            return {"ok": False, "error": "Record the wake word and some normal talk first."}
        model = self.cfg.resolve(self.cfg.wake_word_model)
        try:
            scorer = (self.voice_scorer or self._make_scorer)(model)
            result = train(scorer, phrases, talk, model, self.cfg.wake_word_threshold)
            result.check.save(saved)
        except Exception:
            log.exception("Couldn't train the voice check")
            return {"ok": False, "error": "Something went wrong while learning your voice."}
        use_voice_check(self.engine, self.cfg)
        self.bus.emit("wake", self.engine.label)
        log.info(
            "Voice check trained: knows you in %d of %d recordings (the wake word model woke "
            "for %d of %d)",
            result.passed,
            result.total,
            result.woke,
            len(phrases),
        )
        return {
            "ok": True,
            "passed": result.passed,
            "total": result.total,
            "woke": result.woke,
            "recorded": len(phrases),
        }

    def _make_scorer(self, model):
        from abdoh.audio.oww import FEATURES_DIR, OpenWakeWord

        # Its own copy: the main loop keeps using the running one meanwhile.
        return OpenWakeWord(model, self.cfg.resolve(FEATURES_DIR), self.cfg.wake_word_threshold)

    def forget_voice(self) -> None:
        """Delete your recordings and the voice check: any voice wakes Abdoh again."""
        recordings, saved = self._voice_files()
        recordings.forget()
        saved.unlink(missing_ok=True)
        if hasattr(self.engine, "voice_check"):
            from abdoh.audio.wakeword import use_voice_check

            use_voice_check(self.engine, self.cfg)
            self.bus.emit("wake", self.engine.label)
        log.info("Voice check forgotten")

    def _handle_spoken(self, text: str, aside=False, woken=False) -> None:
        """Answer a spoken request, then whatever you said over that answer, and so on (what
        was heard over a reply may be someone else, or Abdoh's own voice: Claude may stay
        quiet)."""
        self._merged_count = 0
        self._replace_you = False
        try:
            while text and not self.stop_event.is_set():
                self.handle_text(text, voice=True, aside=aside, woken=woken)
                # If this was a single continuation of an unanswered wake turn, keep `woken` so
                # Claude still knows it may be ambient speech and can ACTION ignore.
                if self._answered or not self._replace_you:
                    woken = False
                    aside = OVER_REPLY
                text, self._next_request = self._next_request, None
                if text and self.paused and not self._wants_listening(text):
                    log.info("Paused; ignoring %r", text)  # "stop listening" came first
                    return
                if text:
                    self.speaker.language = getattr(self.transcriber, "last_language", "")
        finally:
            self._your_turn = False  # answered: the caller gives the others their sound back

    def _wants_listening(self, text: str) -> bool:
        """ "Abdoh, start listening" (in any words), while paused."""
        from abdoh.commands.matcher import strip_wake_words
        from abdoh.local_skills import start_request

        if self.router.builtin_name(text) == "start_listening":
            return True
        return start_request(strip_wake_words(text, getattr(self.router, "wake_words", [])))

    @classmethod
    def create(
        cls, cfg: Config, bus: Bus | None = None, speaker: Speaker | None = None
    ) -> "Daemon":
        """Build a daemon with the real microphone, wake word, speech recognition and TTS.

        If the wake word can't start, the hotkey still works. If speech recognition can't be
        set up, the daemon still handles typed requests and reports the problem as its status.
        """
        from abdoh.audio.devices import DeviceWatch, reload_portaudio
        from abdoh.audio.ducking import abdohs_ducker
        from abdoh.audio.mic import Microphone
        from abdoh.audio.stt import make_transcriber
        from abdoh.audio.vad import load_vad
        from abdoh.audio.wakeword import load_wake_engine
        from abdoh.claude.brain import make_brain
        from abdoh.claude.code import user_folders
        from abdoh.commands.registry import CommandRegistry
        from abdoh.computer import AppIndex, Computer, Timers
        from abdoh.desk import Notes, Reminders
        from abdoh.displays import Displays
        from abdoh.lights import Lamps
        from abdoh.speech.piper_voice import make_voice

        speaker = speaker or make_voice(cfg)
        getattr(speaker, "warm_up", lambda: None)()  # the first reply shouldn't pay for it

        engine = transcriber = None
        listen_error = None
        try:
            engine = load_wake_engine(cfg)
        except Exception:
            log.exception("Could not set up the wake word; only the hotkey wakes Abdoh")
            engine = NoWakeWord()
        try:
            # Its model loads in the background (load_speech, below): the wake word works
            # meanwhile, and what you say first waits for it.
            transcriber = make_transcriber(cfg)
        except Exception:
            log.exception("Could not set up speech recognition")
            listen_error = SPEECH_MODEL_FAILED
        router = Router(cfg, CommandRegistry(cfg.commands_path), brain=make_brain(cfg))
        daemon = cls(
            cfg,
            router,
            speaker,
            lambda: Microphone(device=cfg.mic_device),  # the mic chosen now, when (re)opened
            engine,
            transcriber,
            bus,
            listen_error=listen_error,
            earcons=Earcons(),
            vad=load_vad(),
            voice_watch=None if listen_error else make_voice_watch(cfg),
            ducker=abdohs_ducker(),
        )
        daemon._start_chat()
        from abdoh.winaudio import others_recording

        daemon._others_recording = others_recording
        router.computer = Computer(
            timers=Timers(announce=daemon.announce, phone_now=daemon.phone_now),
            apps=AppIndex(),
            notes=Notes(cfg.app_dir / "notes.txt"),
            reminders=Reminders(
                cfg.app_dir / "reminders.json", announce=daemon.remind, phone_now=daemon.phone_now
            ),
            pictures=user_folders()["Pictures"] / "Screenshots",
            displays=Displays(cfg.app_dir / "displays.json"),
        )
        from abdoh.wakeup_calls import WakeCalls
        from abdoh_core.awake import Power

        daemon.wake = router.computer.wake = WakeCalls(daemon, power=Power())
        router.on_wake_up = daemon.wake.action
        router.computer.lamps = Lamps(cfg.app_dir / "lamps.json")
        router.computer.own_window = lambda action: daemon.bus.emit("own_window", action)
        router.computer.paused_for_talk = lambda: bool(
            daemon.ducker is not None and getattr(daemon.ducker, "keep_paused", lambda: False)()
        )
        if transcriber is not None:
            from abdoh.audio.gpu_speech import GpuSpeech
            from abdoh.models import ModelSwitch

            daemon.gpu_speech = GpuSpeech(cfg, transcriber, lambda t: daemon.bus.emit("gpu", t))
            daemon.model_switch = ModelSwitch(
                cfg,
                transcriber,
                daemon.use_transcriber,
                lambda s: daemon.bus.emit("speech_model", s),
            )
        daemon.device_watch = DeviceWatch(daemon.devices_changed)
        daemon.reload_devices = reload_portaudio
        router.computer.apps.load_in_background()
        daemon.use_roles(make_roles(cfg, daemon))
        daemon.use_modes(make_modes(cfg, router, daemon))
        if transcriber is not None:
            threading.Thread(
                target=daemon.load_speech, name="abdoh-speech-model", daemon=True
            ).start()
        try:
            from abdoh.ui.app import own_window_focused

            daemon._foreground_check = own_window_focused
        except Exception:
            log.exception("Can't tell whether Abdoh's window is in front")
        return daemon


def make_voice_watch(cfg: Config):
    """What lets Abdoh hear you over its own voice, or None if part of it is missing (then
    only the wake word and the hotkey stop a reply)."""
    from abdoh.audio.bargein import VoiceWatch
    from abdoh.audio.echo import EchoCanceller, echo_available
    from abdoh.audio.loopback import SpeakerTap
    from abdoh.audio.vad import load_vad

    canceller = None
    if echo_available():
        try:
            canceller = EchoCanceller()
        except Exception:
            log.exception("Couldn't start the echo canceller")
    else:
        log.info("No echo canceller (livekit isn't installed): only the wake word interrupts")
    tap = SpeakerTap()
    if canceller is not None:
        tap.start()
    return VoiceWatch(
        tap, canceller, load_vad(), cfg.voice_interrupt_sensitivity, raw_vad=load_vad()
    )


def make_roles(cfg: Config, daemon: Daemon):
    """Your roles (roles.yaml), played by this daemon."""
    from abdoh.roles.acting import Acting
    from abdoh.roles.store import RoleStore

    return Acting(
        RoleStore(cfg.app_dir / "roles.yaml").load,
        on_change=daemon._role_changed,
        on_listening=daemon._listening_changed,
    )


def make_modes(cfg: Config, router: Router, daemon: Daemon):
    """Your modes (modes.yaml), switched with the real computer and this daemon."""
    from abdoh.commands.actions import run_actions
    from abdoh.commands.registry import Command
    from abdoh.modes.controls import ModeControls
    from abdoh.modes.engine import ModeEngine
    from abdoh.modes.store import ModesStore

    store = ModesStore(cfg.app_dir / "modes.yaml")

    def run(actions):
        return run_actions(Command("mode", [], list(actions)), cfg.allow_run,
                           computer=router.computer)  # fmt: skip

    return ModeEngine(
        store.load,
        ModeControls(router.computer, daemon),
        run,
        cfg.app_dir / "mode_state.json",
        emit=lambda name: daemon.bus.emit("mode", name),
    )


def _start_timer(seconds: float, what: Callable[[], None]) -> None:
    timer = threading.Timer(seconds, what)
    timer.daemon = True
    timer.start()
