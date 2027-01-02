"""What the phone sees and asks.

The hub listens to the bus (Bus.listen) and keeps the last events with numbers. The phone page
asks for the events after the last one it has and waits up to WAIT_SECONDS for new ones (long
polling: it works through Tailscale's proxy and on a flaky mobile network, and the page never
misses an event). Today's conversation, the status, the AI's name and the mode are kept too, so
a page that opens late shows them.

Events for the page (each with its number, "seq"):
  {"type": "history", "line": "You (phone): ..." | "Abdoh: ..." | ...}  the conversation
  {"type": "clear"}                       a new day: the conversation starts empty
  {"type": "status", "text": ...}         "Thinking...", "Speaking", ...
  {"type": "activity", "text": ...}       "Searching the web"
  {"type": "ai", "name", "label", "status"}
  {"type": "mode", "name": ...}
  {"type": "say", "text", "audio", "for"} a sentence of the reply to the phone that asked
                                          ("for": its id; only that phone speaks it); "audio" is
                                          the id of its WAV (/api/audio/<id>) or None: the phone
                                          speaks it with its own voice, if it speaks replies
  {"type": "aside", "text": ...}          "One moment" while the AI works
  {"type": "question", "text": ...}       Abdoh asked a yes/no question
  {"type": "done", "for": ...}            the phone's request is answered (after its last
                                          "say"): a call listens again (story 145)
  {"type": "step", "text", "for"}         what Abdoh is doing for it: "Reading CV.pdf"
  {"type": "note", "text", "for"}         a line for it that isn't Abdoh's answer
  {"type": "image", "id", "caption", "for"} a picture of the screen: /media/<id>
  {"type": "file", "id", "name", "size", "kind", "for"} a file sent to it: /media/<id>
  {"type": "board", "card": {id, text} | None} the board grew (None: cleared)
  {"type": "board_picture", "picture"}   a picture on it was found: {what, ok, src, credit}
  {"type": "remote", "on", "text", "for"} its control of the computer ended there (Stop)
  {"type": "alarm", "text", "for", "notified"} a timer or reminder set from that phone rings
                                          there ("notified": as a notification, its app closed)

Every event goes through one worker thread, in order: the audio of a sentence is made there,
so a reply's sentences and the line with the whole reply arrive in the order they were said.

Notifications (story 158, phone/push.py): when no page of a phone is open and in front (it
says so when it goes to the background, and its long poll stops), what's for that phone also
goes to its notifications: the answer to its request, a question, a file, a timer.
"""

import concurrent.futures
import io
import logging
import queue
import re
import secrets
import threading
import time
import wave
from collections import OrderedDict, deque
from collections.abc import Callable
from pathlib import Path

from abdoh import conversations
from abdoh.day_chat import forget, texts
from abdoh.phone.media import KEEP_SECONDS, MediaStore, file_kind, file_type

log = logging.getLogger(__name__)

MAX_EVENTS = 300
WAIT_SECONDS = 25.0
HISTORY = 200
MAX_TEXT = 2000
AUDIO_SECONDS = 600.0  # a reply's audio can be fetched for this long
MAX_AUDIO = 60
MEDIA = ("play_pause", "next", "previous", "volume_up", "volume_down", "mute")
SHOWN = 30  # pictures and files kept for a page that opens later
PHONE_LINE = "You (phone): "
EARLIER_SECONDS = 30 * 60  # a file sent alone is told to Claude with a request this soon after
BOARD_CARDS = 30  # as many board cards as the window keeps
MAX_CLIPBOARD = 100_000
# What was said to the phone, for telling its own voice coming back from yours: the phone plays
# a reply's sentences one after another, well after they were sent.
SAID_SECONDS = 120.0
SAID_KEPT = 12
# What you said over a reply on a call (local_skills.interruption_kind, or "echo") -> what the
# phone does: the reply goes on, it stops, the call ends, or it stops and this is asked instead.
PAGE_KINDS = ("page_changed", "pages_changed", "page_busy", "page_open", "page_draft", "page_did")
OVER = {"stop": "stop", "stop_listening": "end", "request": "request"}
KINDS = frozenset(
    {"history", "history_replace", "not_for_me", "chat_clear", "chat_back",
     "status", "activity", "claude", "mode",
     "phone_say", "phone_aside", "phone_question", "phone_call", "phone_done", "phone_step",
     "phone_image", "phone_note", "phone_file", "board", "board_picture", "phone_live",
     "setting_changed", "phone_alarm", "phone_remote", "phone_reminder", "phone_notify",
     "phone_wake", "layout", "page_changed", "pages_changed", "page_busy", "page_open",
     "page_draft", "page_did",
     "away"}
)  # fmt: skip


class PhoneError(Exception):
    """Something the phone asked for can't be done; the message is safe to show."""


class PhoneGone(PhoneError):
    """What the phone refers to isn't there any more (a file it sent an hour ago)."""


FILE_GONE = "That file isn't on the computer any more (an hour at most): pick it again."
# No poll from a phone for this long, and none waiting: its page is closed (or asleep).
AWAY_SECONDS = 12.0
# The phone's camera (story 164): its pictures, in Abdoh's own folder, for an hour.
CAMERA_FOLDER = "phone_camera"
MAX_CAMERA = 6_000_000
CAMERA_GONE = "That camera picture is gone. Ask again."
# "Abdoh, look" (story 180): a Shortcut on Back Tap sends a screenshot and a question.
MAX_SCREENSHOT = 20_000_000
LOOK_QUESTION = "What's on my screen? Help me with it."
NO_SCREENSHOT = "No screenshot came. Check that the Shortcut sends Screenshot as the screen field."
# "Hey Siri, ask Abdoh" (story 163): the Shortcut waits this long for the whole answer.
ASK_SECONDS = 50.0
STILL_WORKING = "Still working on it. I'll send the answer to your phone."
# A Shortcut whose field has a variable's name typed in, not the variable: it sends that name.
PLACEHOLDERS = frozenset({"dictated text", "shortcut input", "provided input", "ask for input"})
TYPED_VARIABLE = (
    "Your Shortcut sent the words Dictated Text instead of what you said. In Get "
    "Contents of URL, delete them from the text field, and tap Dictated Text above "
    "the keyboard, so it shows as a coloured bubble."
)


WEB_PAGES = (".html", ".htm", ".webarchive")


def page_address(files: list[Path]) -> str:
    """The address a saved web page gives itself (og:url, or its canonical link), when every
    file shared is a web page (Safari shares a page as its HTML); "" when it doesn't say."""
    if not files or any(path.suffix.lower() not in WEB_PAGES for path in files):
        return ""
    try:
        head = files[0].read_bytes()[:300_000].decode("utf-8", "replace")
    except OSError:
        return ""
    for tag in re.findall(r"<(?:meta|link)\b[^>]*>", head, re.I):
        if re.search(r"""(?:property|name)\s*=\s*["']og:url["']|rel\s*=\s*["']canonical["']""",
                     tag, re.I):  # fmt: skip
            found = re.search(r"""(?:content|href)\s*=\s*["'](https?://[^"'\s]+)["']""", tag, re.I)
            if found:
                return found.group(1)
    return ""


def lamp_setting(data: dict) -> str:
    """What the phone asked a lamp to do, in the words lights.setting() reads: "on", "off",
    "40%", "scene ocean", "red", "warm white". Raises PhoneError."""
    from abdoh.lights import options

    if isinstance(data.get("on"), bool):
        return "on" if data["on"] else "off"
    level = data.get("brightness")
    if level is not None:
        if isinstance(level, bool) or not isinstance(level, int | float) or not 1 <= level <= 100:
            raise PhoneError("That brightness isn't one a lamp has.")
        return f"{round(level)}%"
    choices = options()
    scene = str(data.get("scene") or "").strip().lower()
    if scene:
        if scene not in {s["name"].lower() for s in choices["scenes"]}:
            raise PhoneError("The lamps don't have that scene.")
        return f"scene {scene}"
    colour = str(data.get("color") or "").strip().lower()
    if colour in {name for name, _ in choices["colours"]}:
        return colour
    if colour in {name for name, _ in choices["whites"]}:
        return f"{colour} white"
    raise PhoneError("What should the lamp do?")


class PhoneHub:
    def __init__(
        self,
        bus,
        hear: Callable[[bytes], str] | None = None,
        voice: Callable[[str], bytes | None] | None = None,
        modes: Callable[[], list[str]] | None = None,
        screen: Callable[[], bytes] | None = None,
        uploads_to: Callable[[], Path] | None = None,
        clipboard: Callable[[], str] | None = None,
        set_clipboard: Callable[[str], None] | None = None,
        live=None,
        push=None,
        starts: tuple[Callable[[], list[dict]], Callable[[str, bool], bool]] | None = None,
        alarms: Callable[[], list[dict]] | None = None,
        cancel_alarm: Callable[[str], bool] | None = None,
        more_time: Callable[[str], bool] | None = None,
        lamps: Callable[[], object] | None = None,
        commands: Callable[[], list] | None = None,
        order: Callable[[str, list[str]], list[str]] | None = None,
        camera_to: Callable[[], Path] | None = None,
        wakeups: Callable[..., dict] | None = None,
        theme: str = "system",
        look: Callable[[], dict] = dict,
        today=conversations.today,
        lines=(),
        clock=time.monotonic,
    ):
        self.bus = bus
        self._hear = hear  # 16 kHz mono 16-bit audio -> text
        self._voice = voice  # a sentence -> WAV bytes, or None (the phone's own voice speaks)
        self._modes = modes  # your modes' names, for the phone's controls
        self._screen = screen  # a picture of the screen (JPEG), for "See the screen"
        self.live = live  # the screens, live (phone/live.py)
        self.push = push  # each phone's notifications (phone/push.py), or None
        self._starts = starts  # what starts by itself: [{id, name, text, on}], and its switch
        self._alarms = alarms  # the timers and reminders: [{id, kind, text, at, phone}]
        self._more_time = more_time  # +5 minutes for a timer, +10 for a reminder, by its id
        self._cancel_alarm = cancel_alarm  # ... and cancelling one by its id
        self._lamps = lamps  # your lamps (lights.Lamps, the Lamps page's), or None
        self._wakeups = wakeups  # (what, id, fields, phone): wakeup_calls.WakeCalls.do
        self._commands = commands  # your commands (registry.Command), in the Commands page's order
        # your modes, commands and lamps in the order you gave them in the window (layout.json)
        self._order = order or (lambda place, names: names)
        self._camera_to = camera_to  # where the camera's pictures go (Abdoh's own folder)
        self._cameras: dict[str, Path] = {}  # their ids
        self._pruned = float("-inf")
        self.media = MediaStore(clock)  # pictures and files behind secret links (media.py)
        self._uploads_to = uploads_to  # where files from the phone go (files.upload_folder)
        self._uploads: dict[str, tuple[Path, float]] = {}  # saved, for the next request
        self._clipboard = clipboard  # the computer's clipboard: read...
        self._set_clipboard = set_clipboard  # ... and written
        self._look = look  # the window's look (abdoh/looks.py): the phone wears it too
        self._today = today
        self._clock = clock
        self.boot = secrets.token_hex(4)  # a new hub (Abdoh restarted): the page starts over
        self._said: deque[tuple[float, str]] = deque(maxlen=SAID_KEPT)  # said to the phone
        self._cond = threading.Condition()
        self._events: deque[tuple[int, dict]] = deque(maxlen=MAX_EVENTS)
        self._seq = 0
        # Today's conversation, also what was said before a restart (day_chat.py)
        self._history: deque[str] = deque(lines, maxlen=HISTORY)
        self._lines = len(self._history)  # so far: where a picture or file falls
        self._newest: dict[str, int] = {}  # what only the newest event counts of -> its number
        self._shown: deque[dict] = deque(maxlen=SHOWN)  # pictures and files sent today
        self._file_keys: list[str] = []  # files sent from the computer, for the day
        self._board: list[dict] = []  # the board's cards: {id, text} (story 150)
        self._board_keys: list[str] = []  # its pictures' links (kept as long as it is)
        self._pictures: dict[str, dict] = {}  # its pictures, by what they show
        self._day = today()
        self._status = ""
        self._ai: dict = {}
        self._mode = ""
        self._wake: dict | None = None  # the wake-up call that's ringing (story 344B)
        self._away: dict | None = None  # an away period (ABDOH_EPIC_25.md, story 323)
        self._theme = str(theme or "system")
        self._speak = False  # the phone whose request is being answered speaks replies
        self._asker = ""  # ... and its id: the events of that answer are for it
        # Requests waiting for their turn: (their text, phone, speak). Each one's turn starts
        # with its "You (phone): ..." line, which may come in another order than the asks.
        # (its text, phone, speak, and its waiter: a Shortcut waiting for the answer, or None)
        self._waiting: list[tuple[str, str, bool, dict | None]] = []
        self._turn_waiter: dict | None = None  # ... the one whose turn it is
        self._in_turn = False
        self._answer = ""  # the answer of the turn being answered, for its notification
        self._questioned = False  # ... a question in it was notified instead
        # Which phones have their page open: long polls waiting, when the last one ended, and
        # the pages that said they went to the background.
        self._polls: dict[str, int] = {}
        self._polled: dict[str, float] = {}
        self._hidden: set[str] = set()
        self._earlier: tuple[float, list[Path]] = (0.0, [])  # files sent alone, lately
        self.quiet = False  # the last ask was only files: nothing will be answered
        self._audio: OrderedDict[str, tuple[bytes | concurrent.futures.Future, float]] = (
            OrderedDict()
        )
        self._audio_lock = threading.Lock()
        self._audio_pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._queue: queue.Queue = queue.Queue()
        self._closed = False
        self._worker: threading.Thread | None = None

    # ----- running -----

    def start(self) -> None:
        self._audio_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="abdoh-phone-audio"
        )
        self._worker = threading.Thread(target=self._work, name="abdoh-phone-hub", daemon=True)
        self._worker.start()
        self.bus.listen(self.on_event)

    def close(self) -> None:
        self.bus.unlisten(self.on_event)
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self._queue.put(None)
        pool, self._audio_pool = self._audio_pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)

    def on_event(self, kind: str, value) -> None:
        """From the bus (the emitting thread): queued for the worker."""
        if kind in KINDS:
            self._queue.put((kind, value))

    def _work(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            try:
                self.take(*item)
            except Exception:
                log.exception("The phone couldn't take the event %r", item[0])

    def take(self, kind: str, value) -> None:
        """One event, turned into what the page gets (on the worker thread; tests call it)."""
        if kind == "history":
            line = str(value or "")
            if not line.strip():
                return
            self._new_day()
            with self._cond:
                self._history.append(line)
                self._lines += 1
                if line.startswith(PHONE_LINE):  # a phone's request: its turn starts
                    self._turn_starts(line[len(PHONE_LINE) :])
                elif line.startswith("Abdoh: ") and self._in_turn:
                    self._answer = line[7:]
            self._add({"type": "history", "line": line})
        elif kind == "history_replace":
            line = str(value or "")
            if not line.strip():
                return
            self._new_day()
            with self._cond:
                if self._history and self._history[-1].startswith("You: "):
                    self._history[-1] = line
                else:
                    self._history.append(line)
                    self._lines += 1
            self._add({"type": "history_replace", "line": line})
        elif kind == "not_for_me":  # you said it to someone else: it isn't kept
            line = f"You: {value}"
            with self._cond:
                there = forget(self._history, line)
            if there:
                self._add({"type": "not_for_me", "line": line})
        elif kind == "chat_clear":
            self._clear()
        elif kind == "chat_back":  # deleting today was undone
            with self._cond:
                lines = [*texts(value or []), *self._history]
            self._clear()
            with self._cond:
                self._history.extend(lines)
                self._lines += len(lines)
            for line in lines:
                self._add({"type": "history", "line": line})
        elif kind == "status":
            self._status = str(value or "")
            self._add({"type": "status", "text": self._status})
        elif kind == "activity":
            self._add({"type": "activity", "text": str(value or "")})
        elif kind == "claude":
            info = value if isinstance(value, dict) else {"status": str(value or "")}
            self._ai = {
                "name": str(info.get("name") or "Claude"),
                "label": str(info.get("label") or info.get("name") or "Claude"),
                "status": str(info.get("status") or ""),
            }
            self._add({"type": "ai", **self._ai})
        elif kind == "mode":
            self._mode = str(value or "")
            self._add({"type": "mode", "name": self._mode})
        elif kind == "phone_say":
            text = str(value or "")
            if text.strip():
                self._said.append((self._clock(), text))
                audio = self._render(text)
                self._add({"type": "say", "text": text, "audio": audio, "for": self._asker})
        elif kind == "away":
            self._away = dict(value) if value else None
            self._add({"type": "away", "away": self._away})
        elif kind == "phone_aside":
            self._add({"type": "aside", "text": str(value or "")})
        elif kind == "phone_question":  # the text, or {"text", "for"} (not an answer's)
            asked = value if isinstance(value, dict) else {"text": value}
            text, phone = str(asked.get("text") or ""), str(asked.get("for") or "")
            self._add({"type": "question", "text": text})
            message = {"title": "Abdoh asks", "body": text, "tag": "answer", "open": "chat"}
            if self.notify(phone or self._asker, message, "high"):
                self._questioned = not phone
        elif kind == "phone_call":  # {"id", "for", "text", "seconds"}: Abdoh calls the phone
            value = value if isinstance(value, dict) else {}
            text = str(value.get("text") or "")
            self._add({"type": "call", "id": int(value.get("id") or 0), "text": text,
                       "audio": self._render(text, always=True), "for": str(value.get("for") or ""),
                       "seconds": int(value.get("seconds") or 30)})  # fmt: skip
        elif kind == "phone_wake":  # a round of a wake-up call, or None: it's over (story 344B)
            self._wake_up(value if isinstance(value, dict) else None)
        elif kind == "phone_done":
            self._add({"type": "done", "for": self._asker})
            with self._cond:
                self._in_turn = False
                answer, self._answer = self._answer, ""
                questioned, self._questioned = self._questioned, False
                waiter, self._turn_waiter = self._turn_waiter, None
            if waiter is not None and self._answered(waiter, answer):
                return  # the Shortcut got it (and said it)
            if answer and not questioned:  # it was answered while the app was away
                from abdoh.phone.push import first_sentence

                to = (waiter or {}).get("notify") or self._asker
                self.notify(to, {"title": "Abdoh", "body": first_sentence(answer),
                                 "tag": "answer", "open": "chat"})  # fmt: skip
        elif kind == "phone_step":
            self._add({"type": "step", "text": str(value or "")[:200], "for": self._asker})
        elif kind == "phone_note":  # a line, or {"text", "for"}
            note = value if isinstance(value, dict) else {"text": value}
            phone = str(note.get("for") or "") or self._asker
            self._add({"type": "note", "text": str(note.get("text") or "")[:500], "for": phone})
        elif kind == "phone_image":  # {"data": JPEG bytes, "caption"}: a picture of the screen
            value = value if isinstance(value, dict) else {}
            try:
                data, picture_type = value.get("data") or b"", value.get("type", "image/jpeg")
                key = self.media.add_picture(data, picture_type)
            except ValueError:
                log.warning("A picture for the phone was empty or too big")
                return
            self._show({"type": "image", "id": key, "caption": str(value.get("caption") or "")})
        elif kind == "layout":  # the window was arranged, maybe its look
            self._add({"type": "look", "look": self._look()})
        elif kind in PAGE_KINDS:
            self._take_page(kind, value if isinstance(value, dict) else {})
        elif kind == "setting_changed":  # {"key", "text", ...}: the phone's Settings refresh
            value = value if isinstance(value, dict) else {}
            key = str(value.get("key") or "")
            if key == "theme" and value.get("value"):
                self._theme = str(value["value"])
            event = {"type": "setting", "key": key, "text": str(value.get("text") or "")}
            if value.get("value") is not None:
                event["value"] = value["value"]
            self._add(event)
        elif kind == "phone_alarm":  # {"text", "for"}: a timer or reminder of that phone's
            value = value if isinstance(value, dict) else {}
            text, phone = str(value.get("text") or ""), str(value.get("for") or "")
            title = "Reminder" if text.startswith("Reminder") else "Timer"
            sent = self.notify(phone, {"title": title, "body": text, "tag": "alarm",
                                       "open": "alarm"}, "high")  # fmt: skip
            # "notified": it rang as a notification, so a page that comes back later doesn't
            # ring again
            self._add({"type": "alarm", "text": text, "for": phone, "notified": sent})
        elif kind == "phone_notify":  # {"text", "title", "for"}: Abdoh tells the phone
            # something it did by itself (background work is done, story 187): that phone, or
            # every phone; a notification when its app isn't open, a note in it when it is
            value = value if isinstance(value, dict) else {}
            text = str(value.get("text") or "")[:4000]
            title = str(value.get("title") or "Abdoh")
            phone = str(value.get("for") or "")
            tag = str(value.get("tag") or "abdoh")
            show_note = value.get("note", True)
            for each in [phone] if phone else self._own_phones():
                self.notify(each, {"title": title, "body": text, "tag": tag,
                                   "open": "chat"})  # fmt: skip
                if show_note:
                    note = text if title in ("Abdoh", "") else f"{title}: {text}"
                    self._add({"type": "note", "text": note, "for": each})
        elif kind == "phone_reminder":  # {"text", "title", "tag"}: said on the computer by
            # itself (a reminder, an event soon): it rings on every phone too (story 185)
            value = value if isinstance(value, dict) else {}
            text = str(value.get("text") or "")
            title = str(value.get("title") or "Reminder")
            tag = str(value.get("tag") or "alarm")
            for phone in self._own_phones():
                sent = self.notify(phone, {"title": title, "body": text, "tag": tag,
                                           "open": "alarm"}, "high")  # fmt: skip
                self._add({"type": "alarm", "text": text, "for": phone, "notified": sent})
        elif kind == "phone_remote":  # {"on", "for", "text"}: Stop at the computer
            value = value if isinstance(value, dict) else {}
            self._add(
                {
                    "type": "remote",
                    "on": bool(value.get("on")),
                    "text": str(value.get("text") or ""),
                    "for": str(value.get("for") or ""),
                }
            )
        elif kind == "phone_live":  # {"screen"}: the phone shows that screen live
            value = value if isinstance(value, dict) else {}
            self._add({"type": "live", "screen": str(value.get("screen") or "follow"),
                       "for": str(value.get("for") or "") or self._asker})  # fmt: skip
        elif kind == "board":  # {"id", "text"}: a card grew; None: the board was cleared
            self._take_board(value)
        elif kind == "board_picture":  # {"what", "ok", "src" (a data: URL), "credit", ...}
            picture = self._board_picture(value if isinstance(value, dict) else {})
            if picture:
                self._add({"type": "board_picture", "picture": picture})
        elif kind == "phone_file":  # {"path"}: a file Claude sent (ACTION send_file), checked
            path = Path(str((value or {}).get("path") or ""))
            everyone = bool((value or {}).get("everyone"))  # asked for at the computer
            try:
                # you may open the phone hours after you asked: until the day's chat is cleared
                key = self.media.add_file(path, lasting=everyone)
            except OSError:
                log.warning("The file for the phone is gone: %s", path)
                return
            found = self.media.get(key)
            card = {"type": "file", "id": key, "name": found.name, "size": found.size,
                    "kind": file_kind(found.type)}  # fmt: skip
            told = {"title": "Abdoh sent you a file", "body": found.name, "tag": "file",
                    "open": "chat"}  # fmt: skip
            if everyone:
                self._file_keys.append(key)
                self._show(card, everyone=True)
                for phone in self._own_phones():
                    self.notify(phone, told, "high")
                return
            phone = str((value or {}).get("for") or "") or self._asker
            self._show(card, phone)
            if not (self._in_turn and phone == self._asker):  # else its answer says so
                self.notify(phone, told)

    def _new_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day = today
            self._clear()

    def _clear(self) -> None:
        with self._cond:
            self._history.clear()
            self._lines = 0
            self._shown.clear()
            self.media.forget(self._file_keys)
            self._file_keys = []
        self._add({"type": "clear"})

    def _turn_starts(self, text: str) -> None:
        """The request with this text is being answered now (under self._cond)."""
        for i, (asked, phone, speak, waiter) in enumerate(self._waiting):
            if asked == text:
                del self._waiting[i]
                self._asker, self._speak = phone, speak
                self._in_turn = True
                self._answer, self._questioned = "", False
                self._turn_waiter = waiter
                break

    def reachable(self) -> bool:
        """Does a phone hear at once that something came (its app is open, or notifications)?"""
        return bool(self._own_phones())

    def _wake_up(self, call: dict | None) -> None:
        """An open app rings like a phone call; a closed one gets a notification each round."""
        if call is None:
            if self._wake is not None:
                self._wake = None
                self._add({"type": "wake", "call": None})
            return
        text = str(call.get("text") or "")
        self._wake = {**call, "audio": self._render(text, always=True)}
        self._add({"type": "wake", "call": dict(self._wake)})
        for phone in self._own_phones():
            self.notify(phone, {"title": "Abdoh is calling", "body": text, "tag": "wake",
                                "open": "wake"}, "high")  # fmt: skip

    def reachable_phones(self) -> list[str]:
        """The phones a wake-up call reaches."""
        return self._own_phones()

    def busy(self) -> bool:
        """A request from a phone waits or is being answered."""
        with self._cond:
            return bool(self._waiting) or self._in_turn

    def wake(self, what: str, key: str, fields: dict, phone: str) -> dict:
        """The wake-up calls from a phone: the list, a new one, "I'm up", ... (WakeCalls.do)."""
        if self._wakeups is None:
            raise PhoneError("Wake-up calls aren't available right now.")
        return self._wakeups(what, key, fields, phone)

    def _own_phones(self) -> list[str]:
        """The paired phones that can receive notices: notifications on, or the app open (a
        Shortcut has neither)."""
        phones = getattr(self.push, "phones", None)
        if phones is None:
            return []
        try:
            ids = [p["id"] for p in phones.list()]
            return [i for i in ids if self.here(i) or self.push.has(i)]
        except Exception:
            log.exception("Couldn't list the phones")
            return []

    def _take_page(self, kind: str, value: dict) -> None:
        """Your pages (abdoh/pages): what changed, for everyone; one that Abdoh opens or writes,
        for the phone that asked; which one it made or changed, in the conversation."""
        if kind in ("page_open", "page_draft"):
            if value.get("where") == "phone" and self._asker:
                event = {**value, "type": kind, "for": self._asker}
                # of a page that's being written only the newest look is kept
                self._add(event, "" if kind == "page_open" or value.get("over") else kind)
            return
        if kind != "page_did":
            self._add({**value, "type": kind}, f"{kind} {value.get('id', '')}")
            return
        self._new_day()
        event = {**value, "type": "page", "for": ""}
        with self._cond:
            self._shown = deque(
                (m for m in self._shown
                 if (m["type"], m["id"], m["line"]) != ("page", value.get("id"), self._lines)),
                maxlen=self._shown.maxlen,
            )  # fmt: skip
            self._shown.append({**event, "line": self._lines})
        self._add(event)

    def _take_board(self, card) -> None:
        self._new_day()
        with self._cond:
            if not isinstance(card, dict):
                self._board, self._pictures = [], {}
                self.media.forget(self._board_keys)
                self._board_keys = []
                card = None
            else:
                card = {"id": card.get("id"), "text": str(card.get("text") or "")}
                if self._board and self._board[-1]["id"] == card["id"]:
                    self._board[-1] = card
                else:  # a new card: it has its place in the conversation, for everyone
                    self._board = [*self._board, card][-BOARD_CARDS:]
                    self._shown.append({"type": "board", "id": card["id"], "for": "",
                                        "line": self._lines})  # fmt: skip
        self._add({"type": "board", "card": card})

    def _board_picture(self, value: dict) -> dict | None:
        """A board picture, its data: URL swapped for a link (a few MB in every page's state
        and event otherwise)."""
        import base64
        import binascii

        what = str(value.get("what") or "")
        if not what:
            return None
        picture = {k: value.get(k) for k in ("what", "ok", "credit", "title", "ai", "error")}
        src = str(value.get("src") or "")
        head, _, data = src.partition(",")
        if head.startswith("data:image/") and head.endswith(";base64"):
            try:
                key = self.media.add_picture(base64.b64decode(data), head[5:-7], lasting=True)
                self._board_keys.append(key)
                src = f"/media/{key}"
            except (binascii.Error, ValueError):
                log.warning("A board picture for the phone couldn't be read")
                src = ""
        picture["src"] = src
        with self._cond:
            self._pictures[what] = picture
        return picture

    def _show(self, event: dict, phone: str = "", everyone: bool = False) -> None:
        """A picture or a file for the phone that asked (or `phone`, or `everyone`): sent now,
        and kept with where it falls in the conversation, for a page that opens later."""
        self._new_day()
        event = {**event, "for": "" if everyone else phone or self._asker}
        with self._cond:
            self._shown.append({**event, "line": self._lines})
        self._add(event)

    def _add(self, event: dict, newest: str = "") -> None:
        """`newest`: what it's about, when only the newest event about it counts: a phone that
        was away for a moment gets that one, not each step."""
        with self._cond:
            self._seq += 1
            if newest:
                was = self._newest.get(newest)
                first = self._events[0][0] if self._events else 0
                if was is not None and was >= first > 0:
                    self._events[was - first] = (was, {"type": "none"})
                self._newest[newest] = self._seq
            self._events.append((self._seq, event))
            self._cond.notify_all()

    # ----- what the page reads -----

    def set_theme(self, theme: str) -> None:
        theme = str(theme or "system")
        if theme == self._theme:
            return
        self._theme = theme
        self._add({"type": "setting", "key": "theme", "value": theme, "text": ""})

    def state(self) -> dict:
        self.prune_camera()
        with self._cond:
            return {
                "boot": self.boot,
                "seq": self._seq,
                "history": list(self._history),
                "first_line": self._lines - len(self._history),  # the first one's number
                "media": [
                    dict(m)
                    for m in self._shown
                    if m["type"] in ("board", "page") or self.media.get(m["id"]) is not None
                ],
                "board": [dict(c) for c in self._board],
                "pictures": dict(self._pictures),
                "status": self._status,
                "ai": dict(self._ai),
                "mode": self._mode,
                "theme": self._theme,
                "look": self._look(),
                "away": dict(self._away) if self._away else None,
                "wake": dict(self._wake) if self._wake else None,
            }

    def events(
        self, after: int, wait: float = WAIT_SECONDS, phone: str = "", hidden: bool = False
    ) -> dict:
        """The events after number `after`, waiting up to `wait` seconds for one. "reset":
        the page missed some (or Abdoh restarted): it reads the state again. `phone`: whose
        page asks (it's open: no notifications for it meanwhile), `hidden`: in the background."""
        deadline = self._clock() + wait
        with self._cond:
            if phone:
                self._polls[phone] = self._polls.get(phone, 0) + 1
                self._polled[phone] = self._clock()
                (self._hidden.add if hidden else self._hidden.discard)(phone)
            try:
                while True:
                    head = {"boot": self.boot, "seq": self._seq}
                    if after > self._seq or (self._events and self._events[0][0] > after + 1):
                        return {**head, "reset": True, "events": []}
                    new = [{"seq": n, **e} for n, e in self._events if n > after]
                    left = deadline - self._clock()
                    if new or self._closed or left <= 0:
                        return {**head, "events": new}
                    self._cond.wait(left)
            finally:
                if phone:
                    self._polls[phone] = max(0, self._polls.get(phone, 1) - 1)
                    self._polled[phone] = self._clock()

    # ----- notifications (story 158) -----

    def presence(self, phone: str, visible: bool) -> None:
        """The phone's page came to the front, or went to the background."""
        with self._cond:
            if visible:
                self._hidden.discard(phone)
                self._polled[phone] = self._clock()
            else:
                self._hidden.add(phone)

    def here(self, phone: str) -> bool:
        """A page of this phone is open and in front (its long poll is waiting, or was lately)."""
        with self._cond:
            if not phone or phone in self._hidden:
                return False
            if self._polls.get(phone, 0) > 0:
                return True
            return self._clock() - self._polled.get(phone, float("-inf")) < AWAY_SECONDS

    def ring(self, phone: str, seconds: float, text: str) -> str:
        """Find my phone (story 176): "ringing" (the app is open: it rings until Stop or
        `seconds`), "notified" (closed: a notification), or "" (it can't be reached)."""
        if self.here(phone):
            self._add({"type": "ring", "for": phone, "seconds": seconds, "text": text})
            return "ringing"
        if self.notify(phone, {"title": "Abdoh", "body": text, "tag": "find", "open": "find"},
                       "high"):  # fmt: skip
            return "notified"
        return ""

    def notify(self, phone: str, message: dict, urgency: str = "normal") -> bool:
        """`message` ({title, body, tag, open, ...}) to the phone's notifications, when its app
        is closed or in the background and it has them on. True when it was sent."""
        if self.push is None or not phone or self.here(phone):
            return False
        try:
            return self.push.send(phone, message, urgency)
        except Exception:
            log.exception("Couldn't send a notification to the phone")
            return False

    # ----- what the phone asks -----

    def ask(
        self,
        text: str,
        speak: bool = False,
        phone: str = "",
        spoken: bool = False,
        files: list[str] | None = None,
        rings: str = "",
        waiter: dict | None = None,
        camera: str = "",
        screen: bool = False,
        handsfree: bool = False,
    ) -> str:
        """A request from the phone (`phone`: its id; its reply is spoken there). `spoken`: it
        was said, not typed (the week's conversations keep which). `files`: the ids of files
        it sent first (save); the request names them ("[sent photo.jpg]"), and Claude gets
        where they are. `rings`: the phone a timer set now rings on (a Shortcut's: its
        phone's); `waiter`: a Shortcut waiting for the answer (ask_wait). `camera`: the id of
        the camera's picture taken with it (story 164): Claude sees it; `screen`: that picture
        is a screenshot of the phone instead (story 180)."""
        text = " ".join(str(text or "").split())[:MAX_TEXT]
        picture = self._camera_picture(camera) if camera else None
        sent = self._sent_files(files or [])
        if sent and not text:  # only a file: it's for using later, nothing to answer
            return self._keep_sent(sent, phone)
        earlier = self._earlier_files()  # sent before, alone: the next request may be about it
        if sent:
            text = f"{text} [sent {', '.join(p.name for p in sent)}]".strip()
        if not text:
            raise PhoneError("Type something to ask Abdoh.")
        sent = [*earlier, *sent]
        with self._cond:
            self._waiting = [*self._waiting, (text, phone, bool(speak), waiter)][-20:]
            if not self._in_turn:  # nothing being answered: its events are this phone's
                self._speak, self._asker = bool(speak), phone
        request = {"text": text, "phone": rings or phone}
        if spoken:
            request["spoken"] = True
        if sent:
            request["files"] = [str(p) for p in sent]
        if picture is not None:
            request["camera"] = str(picture)
            if screen:
                request["screen"] = True
        if handsfree:
            request["handsfree"] = True
        self.bus.request("phone", request)
        return text

    # ----- Siri and the share sheet (story 163) -----

    def ask_wait(
        self,
        text: str,
        phone: str,
        owner: str = "",
        files=None,
        wait: float = ASK_SECONDS,
        camera: str = "",
        screen: bool = False,
    ) -> dict:
        """ "Hey Siri, ask Abdoh": a request from a Shortcut (`phone`: its device), and the whole
        answer, waited for up to `wait` seconds; past that, it's said that it comes to the phone
        (`owner`), in the app and as a notification. A timer set by it rings on that phone."""
        if " ".join(str(text).split()).lower() in PLACEHOLDERS:  # a variable's name, typed
            return {"ok": False, "text": TYPED_VARIABLE}
        waiter = {"done": threading.Event(), "answer": "", "late": False, "notify": owner}
        self.ask(text, False, phone, files=files, rings=owner, waiter=waiter, camera=camera,
                 screen=screen)  # fmt: skip
        if not waiter["done"].wait(wait):
            with self._cond:
                waiter["late"] = not waiter["done"].is_set()
            if waiter["late"]:
                log.info("A Shortcut's answer takes long: it goes to the phone")
                return {"ok": True, "text": STILL_WORKING, "later": True}
        return {"ok": True, "text": waiter["answer"] or "Done."}

    def _answered(self, waiter: dict, answer: str) -> bool:
        """The turn a Shortcut waits for is over. True if it was still waiting (it says the
        answer); False if it gave up (the answer is notified)."""
        with self._cond:
            waiter["answer"] = answer
            waiter["done"].set()
            return not waiter["late"]

    def share(self, fields: dict, files: list[Path], phone: str, owner: str = "") -> dict:
        """Something from the share sheet ("Send to Abdoh"): files (saved already), or a link or
        some text, with what to do with it ("question"). Nothing to do: only kept, quietly, as
        with the paperclip; else asked like a Shortcut (the answer comes back)."""
        question = " ".join(str(fields.get("question") or "").split())
        link = str(fields.get("link") or fields.get("text") or "").strip()
        log.info("Shared from the phone: %d file(s) %s, link %r, a question: %s",
                 len(files), [f.suffix for f in files], link[:80], bool(question))  # fmt: skip
        web = re.fullmatch(r"https?://\S+", link) is not None
        if files and not web:  # Safari's copy of a page: the address it says it has
            found = page_address(files)
            if found:
                link, web = found, True
        if files and web:  # a web page shared from Safari: the link, not Safari's copy of it
            for path in files:
                path.unlink(missing_ok=True)
            files = []
        if files:
            ids = []
            with self._audio_lock:
                for path in files:
                    key = secrets.token_hex(8)
                    self._uploads[key] = (path, self._clock())
                    ids.append(key)
            if not question:
                self._keep_sent(files, owner or phone)
                folder = files[0].parent
                return {"ok": True, "text": f"Saved on your computer, in {folder.parent.name} › "
                        f"{folder.name}."}  # fmt: skip
            return self.ask_wait(question, phone, owner, files=ids)
        if link.startswith(("file:", "/")):  # a file's path, not a link (its bytes didn't come)
            link = ""
        if not link:
            raise PhoneError("Nothing came to share. Share a photo, a file, a link or some text.")
        shown = link if len(link) <= 300 else link[:299] + "…"
        if not question:
            self.bus.emit("history", f"{PHONE_LINE}[shared {shown}]")
            return {"ok": True, "text": "Kept in your conversation with Abdoh."}
        is_link = re.fullmatch(r"https?://\S+", link) is not None
        return self.ask_wait(f"{question} {link}" if is_link else f"{question}: “{link}”",
                             phone, owner)  # fmt: skip

    def _keep_sent(self, sent: list[Path], phone: str) -> str:
        """Files the phone sent without a word: saved, said where, nothing answered."""
        shown = f"[sent {', '.join(p.name for p in sent)}]"
        with self._cond:
            self._earlier = (self._clock(), list(sent))
        folder = sent[0].parent
        where = f"{folder.parent.name} › {folder.name}" if folder.parent.name else str(folder)
        log.info("Kept %d file(s) from the phone without a request", len(sent))
        self.bus.emit("history", f"{PHONE_LINE}{shown}")  # in the conversation, here and there
        self.bus.emit("phone_note", {"text": f"Saved on your computer, in {where}.", "for": phone})
        self.quiet = True
        return shown

    def _earlier_files(self) -> list[Path]:
        with self._cond:
            at, files = self._earlier
            self._earlier = (0.0, [])
        if not files or self._clock() - at > EARLIER_SECONDS:
            return []
        return [p for p in files if p.is_file()]

    def _sent_files(self, ids: list[str]) -> list[Path]:
        now = self._clock()
        with self._audio_lock:
            for old in [k for k, (_, at) in self._uploads.items() if now - at > KEEP_SECONDS]:
                del self._uploads[old]
            found = [self._uploads.pop(str(i), None) for i in ids[:10]]
        paths = [path for path, _ in filter(None, found) if path.is_file()]
        if len(paths) < len(ids[:10]):
            raise PhoneGone(FILE_GONE)
        return paths

    # ----- files from the phone, and the clipboard -----

    def save(self, name: str, reader, length: int) -> dict:
        """A file from the phone, saved on the computer (files.save_upload): its id for the
        request that comes with it."""
        from abdoh.phone.files import FileProblem, save_upload

        if self._uploads_to is None:
            raise PhoneError("Abdoh can't take files from the phone here.")
        try:
            path = save_upload(self._uploads_to(), name, reader, length)
        except FileProblem as e:
            raise PhoneError(str(e)) from e
        except OSError as e:
            log.exception("Couldn't save a file from the phone")
            raise PhoneError("Abdoh couldn't save that file on the computer.") from e
        key = secrets.token_hex(8)
        with self._audio_lock:
            self._uploads[key] = (path, self._clock())
        size = path.stat().st_size
        return {"id": key, "name": path.name, "size": size, "kind": file_kind(file_type(path.name))}

    def save_form(self, reader, length: int, content_type: str) -> tuple[dict, list[Path]]:
        """The share sheet's form: its fields, and its files saved where the phone's go."""
        from abdoh.phone.files import FileProblem, save_form

        if self._uploads_to is None:
            raise PhoneError("Abdoh can't take files from the phone here.")
        try:
            return save_form(self._uploads_to(), reader, length, content_type)
        except FileProblem as e:
            raise PhoneError(str(e)) from e
        except OSError as e:
            log.exception("Couldn't save what the phone shared")
            raise PhoneError("Abdoh couldn't save that on the computer.") from e

    def clipboard(self) -> str:
        if self._clipboard is None:
            raise PhoneError("Abdoh can't reach the clipboard here.")
        try:
            return str(self._clipboard() or "")[:MAX_CLIPBOARD]
        except Exception as e:
            log.exception("Couldn't read the clipboard for the phone")
            raise PhoneError("Abdoh couldn't read the computer's clipboard.") from e

    def put_clipboard(self, text: str) -> None:
        if self._set_clipboard is None:
            raise PhoneError("Abdoh can't reach the clipboard here.")
        text = str(text or "")
        if len(text) > MAX_CLIPBOARD:
            raise PhoneError("That's too much text for the clipboard.")
        try:
            self._set_clipboard(text)
        except Exception as e:
            log.exception("Couldn't set the clipboard from the phone")
            raise PhoneError("Abdoh couldn't set the computer's clipboard.") from e

    def hear(
        self,
        audio: bytes,
        speak: bool = False,
        phone: str = "",
        files: list[str] | None = None,
        camera: str = "",
        in_call: bool = False,
        handsfree: bool = False,
    ) -> str:
        """A spoken request from the phone: what was heard ("" if nothing), then asked (with
        the files it sent first, and the camera's picture, like a typed one)."""
        if in_call and handsfree and _too_quiet_for_call(audio):
            log.info("Ignored quiet background audio during hands-free phone call")
            return ""
        text = self._transcribe(audio)
        if in_call and handsfree and _call_noise_text(text):
            log.info("Ignored short filler/noise on hands-free phone call: %r", text)
            return ""
        if text:
            return self.ask(
                text,
                speak,
                phone,
                spoken=True,
                files=files,
                camera=camera,
                handsfree=handsfree,
            )
        return text

    # ----- "Abdoh, look": the phone's screen (story 180) -----

    def look(self, reader, length: int, content_type: str, phone: str, owner: str = "") -> dict:
        """The "Abdoh, look" Shortcut's form: a screenshot (`screen`) and what was asked
        (`question`). The screenshot is kept an hour, like the camera's pictures, and goes
        with the question; the whole answer comes back, like ask_wait."""
        from abdoh.phone.files import FileProblem, save_form

        if self._camera_to is None:
            raise PhoneError("Abdoh can't take the phone's screenshots here.")
        folder = self._camera_to()
        try:
            fields, files = save_form(folder, reader, length, content_type, limit=MAX_SCREENSHOT)
        except FileProblem as e:
            raise PhoneError(str(e)) from e
        except OSError as e:
            log.exception("Couldn't keep the phone's screenshot")
            raise PhoneError("Abdoh couldn't keep the screenshot.") from e
        key = ""
        for path in files:
            if not key and _picture(path):
                key = secrets.token_hex(8)
                kept = folder / f"screen-{time.strftime('%Y%m%d-%H%M%S')}-{key[:4]}.png"
                path.replace(kept)
                with self._audio_lock:
                    self._cameras[key] = kept
            else:
                path.unlink(missing_ok=True)
        if not key:
            raise PhoneError(NO_SCREENSHOT)
        self.prune_camera(force=True)
        question = " ".join(str(fields.get("question") or "").split())
        if not question or question.lower() in PLACEHOLDERS:
            question = LOOK_QUESTION
        log.info("The phone's screen, with a question (%d KB)", kept.stat().st_size // 1024)
        return self.ask_wait(question, phone, owner, camera=key, screen=True)

    # ----- the phone's camera (story 164) -----

    def save_camera(self, jpeg: bytes) -> str:
        """The camera's picture at the moment of a request: kept in Abdoh's own folder (not
        Downloads) for an hour. Its id goes with the request."""
        if self._camera_to is None:
            raise PhoneError("Abdoh can't take the camera's pictures here.")
        if not jpeg.startswith(b"\xff\xd8") or len(jpeg) > MAX_CAMERA:
            raise PhoneError("That camera picture wasn't readable.")
        folder = self._camera_to()
        self.prune_camera(force=True)
        key = secrets.token_hex(8)
        path = folder / f"camera-{time.strftime('%Y%m%d-%H%M%S')}-{key[:4]}.jpg"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(jpeg)
        except OSError as e:
            log.exception("Couldn't keep the camera's picture")
            raise PhoneError("Abdoh couldn't keep the camera's picture.") from e
        with self._audio_lock:
            self._cameras[key] = path
        log.info("The phone's camera, with a request (%d KB)", len(jpeg) // 1024)
        return key

    def _camera_picture(self, key: str) -> Path:
        with self._audio_lock:
            path = self._cameras.get(str(key))
        if path is None or not path.is_file():
            raise PhoneGone(CAMERA_GONE)
        return path

    def prune_camera(self, force: bool = False) -> None:
        """The camera's pictures older than an hour are deleted (looked at once a minute)."""
        if self._camera_to is None:
            return
        now = time.time()
        if not force and now - self._pruned < 60:
            return
        self._pruned = now
        try:
            folder = self._camera_to()
            found = [*folder.glob("camera-*.jpg"), *folder.glob("screen-*.png")]
            old = [p for p in found if now - p.stat().st_mtime > KEEP_SECONDS]
        except OSError:
            return
        for path in old:
            path.unlink(missing_ok=True)
        if old:
            log.info("Deleted %d old picture(s) of the phone's camera", len(old))
        with self._audio_lock:
            self._cameras = {k: p for k, p in self._cameras.items() if p not in old}

    def hear_over(
        self,
        audio: bytes,
        speak: bool = False,
        phone: str = "",
        camera: str = "",
        handsfree: bool = False,
    ) -> dict:
        """What you said over Abdoh's answer on a call (story 146): {"text", "kind", "heard"}.
        "kind": "go_on" (no words, "okay", a word or two, or Abdoh's own voice coming back
        through the phone's microphone: the answer goes on), "stop" ("wait": it stops),
        "end" ("stop listening": the call ends) or "request" (it stops, and this is asked
        instead). "heard": how it was taken (local_skills.interruption_kind, or "echo")."""
        from abdoh.audio.echo_text import own_words
        from abdoh.local_skills import interruption_kind

        text = self._transcribe(audio)
        heard = interruption_kind(text)
        now = self._clock()
        said = [words for at, words in list(self._said) if now - at < SAID_SECONDS]
        if heard not in ("nothing", "backchannel") and own_words(text, said):
            heard = "echo"
        kind = OVER.get(heard, "go_on")
        log.info("Heard %r over the reply on the phone (%s)", text, heard)
        if kind != "go_on":
            self.stop()
        if kind == "request":
            self.ask(text, speak, phone, spoken=True, camera=camera, handsfree=handsfree)
        return {"text": text, "kind": kind, "heard": heard}

    def _transcribe(self, audio: bytes) -> str:
        if self._hear is None:
            raise PhoneError("Speech recognition isn't working on your computer right now.")
        if not audio:
            return ""
        if len(audio) % 2:
            raise PhoneError("That recording wasn't readable.")
        try:
            return (self._hear(audio) or "").strip()
        except Exception as e:
            log.exception("Couldn't understand the phone's recording")
            raise PhoneError("Abdoh couldn't understand that recording.") from e

    def stop(self) -> None:
        """Stop the reply (the phone's Stop button)."""
        self.bus.request("stop_speaking")

    def board_pdf(self, phone: str) -> None:
        """The board's Save as PDF on the phone: the computer makes it, and it comes as a file."""
        with self._cond:
            empty = not self._board
        if empty:
            raise PhoneError("There's nothing on the board yet.")
        self.bus.request("phone_board_pdf", {"phone": phone})

    def screen_now(self, which: str = "", phone: str = "") -> str:
        """A picture of a screen right now (the live view's Picture, "See the screen"): its
        link's key. With `phone`, it goes into that phone's conversation too."""
        from abdoh.claude.screen import ScreenCaptureError

        if self.live is None and self._screen is None:
            raise PhoneError("Abdoh can't take pictures of the screen here.")
        try:
            if self.live is not None:
                data, screen = self.live.picture(which=which)
                label = screen.label
            else:
                data, label = self._screen(), ""
            key = self.media.add_picture(data)
        except ScreenCaptureError as e:
            raise PhoneError(str(e)) from e
        except ValueError as e:
            raise PhoneError("The picture of the screen didn't come out.") from e
        if phone:
            self._show({"type": "image", "id": key, "caption": label or "Your screen"}, phone)
        return key

    # ----- the phone's quick controls -----

    def controls(self) -> dict:
        """What the controls show: your modes and the one that's on, the timers and reminders
        that are running, and what starts by itself."""
        try:
            modes = self._order("list.modes", list(self._modes()) if self._modes else [])
        except Exception:
            log.exception("Couldn't list the modes for the phone")
            modes = []
        try:
            alarms = list(self._alarms()) if self._alarms else []
        except Exception:
            log.exception("Couldn't list the timers and reminders for the phone")
            alarms = []
        try:
            starts = self._starts[0]() if self._starts else []
        except Exception:
            log.exception("Couldn't list what starts by itself for the phone")
            starts = []
        return {"modes": modes, "mode": self._mode, "alarms": alarms, "starts": starts}

    def control(self, kind: str, value: str = "", speak: bool = False, phone: str = "") -> None:
        """A mode ("" = normal), a media key (MEDIA), locking the computer, cancelling a
        timer or reminder, giving it more time, or switching on or off what starts by itself
        (its id)."""
        value = str(value or "")
        if kind in ("start_on", "start_off"):
            if self._starts is None or not self._starts[1](value, kind == "start_on"):
                raise PhoneError("That one is gone. Open the controls again.")
            return
        if kind == "cancel":
            if self._cancel_alarm is None or not self._cancel_alarm(value):
                raise PhoneError("That one already rang or was cancelled.")
            return
        if kind == "more":
            if self._more_time is None or not self._more_time(value):
                raise PhoneError("That one can't get more time, or it already rang.")
            return
        if kind == "media" and value not in MEDIA:
            raise PhoneError("That button doesn't do anything.")
        if kind == "mode" and value and value not in self.controls()["modes"]:
            raise PhoneError("That mode is gone. Open the controls again.")
        if kind == "away" and value not in ("back", "contacts", "everyone"):
            raise PhoneError("That button doesn't do anything.")
        if kind not in ("mode", "media", "lock", "away"):
            raise PhoneError("That button doesn't do anything.")
        self._speak, self._asker = bool(speak), phone
        self.bus.request("phone_control", {"kind": kind, "value": value, "phone": phone})

    def call_answer(self, which: int, outcome: str) -> None:
        """The phone's answer to Abdoh's call: answered, declined or missed (story 194)."""
        if outcome not in ("answered", "declined", "missed"):
            raise PhoneError("That isn't how a call ends.")
        self.bus.request("phone_call_answer", {"id": which, "outcome": outcome})

    # ----- your commands (story 162) -----

    def commands(self) -> dict:
        """Your commands as the Commands page lists them: each one's name, icon (its first
        action's) and first phrase, with its {blanks}. The phone runs one by asking that phrase,
        as if it was said (a phone request: its steps and answer come as usual)."""
        try:
            found = list(self._commands()) if self._commands is not None else []
        except Exception:
            log.exception("Couldn't list your commands for the phone")
            found = []
        listed = []
        names = self._order("list.commands", [c.name for c in found])
        for command in sorted(found, key=lambda c: names.index(c.name)):
            phrase = command.triggers[0]
            listed.append({"name": command.name, "phrase": phrase,
                           "icon": command.actions[0][0] if command.actions else "",
                           "slots": re.findall(r"\{(\w+)\}", phrase)})  # fmt: skip
        return {"ok": True, "commands": listed}

    # ----- the lamps (story 161) -----

    def _lamp_list(self):
        try:
            return self._lamps() if self._lamps is not None else None
        except Exception:
            log.exception("Couldn't get the lamps for the phone")
            return None

    def lamps(self) -> dict:
        """Each lamp as it is now (as the window's Lamps page reads them: lights.Lamps.states),
        with what the phone's controls need: on, its brightness, and the colours, whites and
        scenes there are. A lamp that doesn't answer says so ("answers": False)."""
        from abdoh.lights import options

        lamps = self._lamp_list()
        if lamps is None:
            return {"ok": True, "lamps": [], "options": {}}
        found = []
        for lamp in lamps.states():
            how = str(lamp.get("how") or "")
            level = re.search(r"(\d+)%", how)
            found.append({"id": lamp["mac"], "name": lamp["name"], "kind": lamp.get("kind") or "",
                          "answers": bool(lamp.get("answers")), "how": how,
                          "on": bool(how) and how != "off",
                          "level": int(level.group(1)) if level else 100})  # fmt: skip
        macs = self._order("list.lamps", [lamp["id"] for lamp in found])
        found.sort(key=lambda lamp: macs.index(lamp["id"]))
        choices = options()
        scenes = [{"name": s["name"], "kinds": s["kinds"]} for s in choices["scenes"]]
        shown = {"colours": choices["colours"], "whites": choices["whites"], "scenes": scenes}
        return {"ok": True, "lamps": found, "options": shown}

    def set_lamp(self, data: dict) -> None:
        """{id (a lamp's MAC, or "all"), and one of on, brightness (1-100), scene, color}: the
        lamp changes as from the window's Lamps page (lights.Lamps.set)."""
        from abdoh.commands.actions import ActionError

        lamps = self._lamp_list()
        if lamps is None:
            raise PhoneError("Abdoh doesn't know any lamps yet. Find them on the computer: Lamps.")
        target = str(data.get("id") or "")
        if target == "all":
            which = "all"
        else:
            lamp = next((lamp for lamp in lamps.all() if lamp.mac == target), None)
            if lamp is None:
                raise PhoneError("That lamp isn't there any more. Open the controls again.")
            which = lamp.name
        how = lamp_setting(data)
        try:
            lamps.set(which, how)
        except ActionError as e:
            raise PhoneError(str(e)) from e
        log.info("The phone set %s: %s", which, how)

    # ----- the replies' audio -----

    def _synth_audio(self, text: str) -> bytes | None:
        try:
            wav = self._voice(text)
        except Exception:
            log.exception("Couldn't make the audio for the phone")
            return None
        if not wav:
            return None
        return _compress_phone_audio(wav)

    def sound(self, text: str) -> str | None:
        """The key of `text` said in Abdoh's voice (audio()); None: the phone's own voice."""
        return self._render(text, always=True)

    def _render(self, text: str, always: bool = False) -> str | None:
        if not (self._speak or always) or self._voice is None:
            return None
        key = secrets.token_hex(8)
        now = self._clock()
        pool = self._audio_pool
        if pool is not None:
            # Render off the event worker thread so text, board, and step events reach the
            # phone immediately; GET /api/audio/<key> awaits this future when fetched.
            fut = pool.submit(self._synth_audio, text)
            with self._audio_lock:
                self._audio[key] = (fut, now)
                while len(self._audio) > MAX_AUDIO:
                    self._audio.popitem(last=False)
            return key
        data = self._synth_audio(text)
        if not data:
            return None
        with self._audio_lock:
            self._audio[key] = (data, now)
            while len(self._audio) > MAX_AUDIO:
                self._audio.popitem(last=False)
        return key

    def audio(self, key: str) -> bytes | None:
        now = self._clock()
        with self._audio_lock:
            for old in [k for k, (_, at) in self._audio.items() if now - at > AUDIO_SECONDS]:
                del self._audio[old]
            found = self._audio.get(key)
        if found is None:
            return None
        payload, at = found
        if isinstance(payload, concurrent.futures.Future):
            try:
                data = payload.result(timeout=15.0)
            except Exception:
                log.debug("Phone audio rendering failed for %s", key, exc_info=True)
                data = None
            with self._audio_lock:
                if data:
                    self._audio[key] = (data, at)
                else:
                    self._audio.pop(key, None)
            return data
        return payload


def _compress_phone_audio(data: bytes) -> bytes:
    """Compress valid 16-bit mono PCM WAV to 48 kbps MP3 (~7x smaller over mobile/Tailscale).
    Non-WAV blobs (fake bytes in tests or already-compressed audio) are returned unchanged."""
    if not data.startswith(b"RIFF") or len(data) < 44:
        return data
    try:
        with wave.open(io.BytesIO(data), "rb") as wf:
            if wf.getsampwidth() != 2 or wf.getnchannels() != 1:
                return data
            rate = wf.getframerate()
            pcm = wf.readframes(wf.getnframes())
    except Exception:
        return data
    if not pcm:
        return data
    try:
        import lameenc

        enc = lameenc.Encoder()
        enc.set_bit_rate(48)
        enc.set_in_sample_rate(rate)
        enc.set_channels(1)
        enc.set_quality(7)
        mp3 = bytes(enc.encode(pcm) + enc.flush())
        return mp3 if mp3 else data
    except Exception:
        return data


def is_mp3(data: bytes) -> bool:
    """True when `data` begins with an ID3 tag or MPEG audio frame sync header."""
    return len(data) >= 3 and (data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0))


def _too_quiet_for_call(audio: bytes) -> bool:
    """True when hands-free phone call audio is too quiet to be close-mic speech (prevents
    STT hallucinations from street hiss or distant bystanders)."""
    if not audio or len(audio) < 640:
        return True
    import array
    import math

    samples = array.array("h")
    samples.frombytes(audio[: len(audio) - (len(audio) % 2)])
    if not samples:
        return True
    peak = max(abs(s) for s in samples)
    if peak < 260:
        return True
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return rms < 90.0


def _call_noise_text(text: str) -> bool:
    """True for single-word fillers or tiny scraps on a hands-free call ("um", "uh", "hmm")
    that shouldn't interrupt or force a "sorry I didn't catch that" reply."""
    from abdoh.local_skills import interruption_kind

    clean = " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower()).split())
    if not clean:
        return True
    if clean in {"um", "uh", "uhh", "umm", "hmm", "hm", "ah", "oh", "er", "erm", "the", "a"}:
        return True
    return interruption_kind(text) == "nothing"


def _picture(path: Path) -> bool:
    """A PNG, JPEG or HEIC picture (by its first bytes)."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError:
        return False
    return head.startswith((b"\x89PNG", b"\xff\xd8")) or head[4:12] in (b"ftypheic", b"ftypmif1")
