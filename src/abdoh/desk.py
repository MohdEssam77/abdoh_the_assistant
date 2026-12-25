"""More things Abdoh does by itself, without Claude: screen brightness, the battery, typing what
you dictate, the window in front, screenshots, notes, reminders and quick maths.

The Windows calls are small functions that `Computer` reaches through this module, so tests
replace the module with a fake. Notes, reminders and the parsers are plain Python.
"""

import ast
import json
import logging
import operator
import re
import secrets
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from abdoh.commands.actions import ActionError
from abdoh.commands.matcher import normalize
from abdoh_core.files import read_saved, read_text, write_atomic
from abdoh_core.text import whole

log = logging.getLogger(__name__)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ----- screen brightness (the laptop's own screen) -----

_BRIGHTNESS = "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness)"
_SET_BRIGHTNESS = (
    "$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods; "
    "Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
    "-Arguments @{{Timeout = 1; Brightness = {percent}}} | Out-Null"
)
NO_BRIGHTNESS = "I can't change this screen's brightness."


def _powershell(script: str, run=subprocess.run) -> str:
    if sys.platform != "win32":
        raise ActionError("That only works on Windows for now.")
    result = run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=NO_WINDOW,
    )
    if result.returncode != 0:
        raise OSError(result.stderr.strip() or "PowerShell failed")
    return result.stdout.strip()


def get_brightness(run=subprocess.run) -> int:
    try:
        return int(_powershell(f"{_BRIGHTNESS}.CurrentBrightness", run).split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
        raise ActionError(NO_BRIGHTNESS) from e  # e.g. an external monitor


def set_brightness(percent: float, run=subprocess.run) -> int:
    percent = max(0, min(100, round(percent)))
    try:
        _powershell(_SET_BRIGHTNESS.format(percent=percent), run)
    except (OSError, subprocess.SubprocessError) as e:
        raise ActionError(NO_BRIGHTNESS) from e
    return percent


# ----- battery -----


def battery() -> tuple[int, bool] | None:
    """(percent, plugged in), or None if this computer has no battery."""
    if sys.platform != "win32":
        return None
    import ctypes

    class Status(ctypes.Structure):  # SYSTEM_POWER_STATUS
        _fields_ = [
            ("ac", ctypes.c_ubyte),
            ("flag", ctypes.c_ubyte),
            ("percent", ctypes.c_ubyte),
            ("saver", ctypes.c_ubyte),
            ("seconds", ctypes.c_ulong),
            ("full_seconds", ctypes.c_ulong),
        ]

    status = Status()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    if status.flag & 128 or status.percent > 100:  # no battery / unknown
        return None
    return int(status.percent), status.ac == 1


# ----- typing into the app in front -----

KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4
VK_RETURN, VK_TAB, VK_MENU, VK_LWIN = 0x0D, 0x09, 0x12, 0x5B


def _send_keys(keys: list[tuple[int, int, int]]) -> None:
    """Send keyboard events: (virtual key, unicode character, flags) each."""
    import ctypes
    from ctypes import wintypes

    extra = ctypes.c_size_t

    class KeyboardInput(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", extra),
        ]

    class MouseInput(ctypes.Structure):  # only here so the union has Windows' size
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", extra),
        ]

    class Union(ctypes.Union):
        _fields_ = [("ki", KeyboardInput), ("mi", MouseInput)]

    class Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", Union)]

    events = (Input * len(keys))()
    for event, (key, char, flags) in zip(events, keys, strict=True):
        event.type = 1  # INPUT_KEYBOARD
        event.u.ki = KeyboardInput(key, char, flags, 0, 0)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    if user32.SendInput(len(keys), events, ctypes.sizeof(Input)) != len(keys):
        raise ActionError("I couldn't type that here.")


def key_events(text: str) -> list[tuple[int, int, int]]:
    """The key presses that type `text`: letters as Unicode, new lines as Enter."""
    keys = []
    for char in whole(text):
        if char == "\n":
            keys += [(VK_RETURN, 0, 0), (VK_RETURN, 0, KEYEVENTF_KEYUP)]
            continue
        units = char.encode("utf-16-le")
        for i in range(0, len(units), 2):
            unit = int.from_bytes(units[i : i + 2], "little")
            keys += [(0, unit, KEYEVENTF_UNICODE), (0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    return keys


def type_text(text: str) -> None:
    if sys.platform != "win32":
        raise ActionError("Typing for you only works on Windows for now.")
    if text:
        _send_keys(key_events(text))


# ----- the window in front -----

WINDOW_ACTIONS = ("minimize", "maximize", "restore", "close", "desktop", "switch")
_SHOW = {"minimize": 6, "maximize": 3, "restore": 9}  # ShowWindow commands
WM_CLOSE = 0x10


def window(action: str) -> None:
    if action not in WINDOW_ACTIONS:
        raise ActionError(f"I don't know the window action {action}.")
    if sys.platform != "win32":
        raise ActionError("Window controls only work on Windows for now.")
    import ctypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    if action == "desktop":  # Win+D
        down_up = [(VK_LWIN, 0, 0), (ord("D"), 0, 0), (ord("D"), 0, 2), (VK_LWIN, 0, 2)]
        return _send_keys(down_up)
    if action == "switch":  # Alt+Tab
        return _send_keys([(VK_MENU, 0, 0), (VK_TAB, 0, 0), (VK_TAB, 0, 2), (VK_MENU, 0, 2)])
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    handle = user32.GetForegroundWindow()
    if not handle:
        raise ActionError("There's no window in front.")
    if action == "close":
        user32.PostMessageW(ctypes.c_void_p(handle), WM_CLOSE, 0, 0)
    else:
        user32.ShowWindow(ctypes.c_void_p(handle), _SHOW[action])


# ----- screenshots -----


def save_screenshot(folder: Path, capture: Callable[[], bytes] | None = None, now=None) -> Path:
    """Save a picture of the screen in `folder` and return its path."""
    if capture is None:
        from abdoh.claude.screen import capture_screen as capture
    now = now or datetime.now()
    folder = Path(folder)
    try:
        png = capture()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"Abdoh {now:%Y-%m-%d %H.%M.%S}.png"
        path.write_bytes(png)
    except ActionError:
        raise
    except Exception as e:
        log.error("Couldn't save a screenshot: %s", e)
        raise ActionError("I couldn't take a screenshot.") from e
    return path


# ----- notes -----


class Notes:
    """Your notes: one line each in a text file you can also open and edit."""

    def __init__(self, path: Path, now: Callable[[], datetime] = datetime.now):
        self.path = Path(path)
        self._now = now

    def add(self, text: str) -> None:
        text = whole(" ".join(text.split()))
        if not text:
            raise ActionError("What should I note?")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(f"- [{self._now():%Y-%m-%d %H:%M}] {text}\n")
        except OSError as e:
            raise ActionError("I couldn't save that note.") from e

    def recent(self, count: int = 5) -> list[str]:
        """The latest notes, oldest first, without their dates."""
        try:
            lines = read_text(self.path).splitlines()
        except OSError:
            return []
        notes = [re.sub(r"^- (?:\[[^\]]*\] )?", "", ln).strip() for ln in lines if ln.strip()]
        return [n for n in notes if n][-count:]


# ----- reminders -----

LONGEST_WAIT = 30 * 24 * 60 * 60  # a wait of more than 49 days is an error in Python


class Reminders:
    """Reminders that are said aloud at their time, and survive a restart. One set from the
    phone rings on that phone (its id is kept as "for": ABDOH_EPIC_12.md story 159)."""

    def __init__(
        self,
        path: Path,
        announce: Callable[..., None],
        start_timer=threading.Timer,
        now: Callable[[], datetime] = datetime.now,
        phone_now: Callable[[], str] = lambda: "",
    ):
        self.path = Path(path)
        self._announce = announce
        self._start_timer = start_timer
        self._now = now
        self._phone_now = phone_now  # the phone whose request is being handled ("" for none)
        self._lock = threading.Lock()
        self._items: list[dict] = []  # {id, at, text, phone, timer}
        self.last: dict | None = None  # the one that rang last: {kind, text, at}, for "snooze"
        for when, text, phone in self._read():
            self._schedule(when, text, phone)

    def _read(self) -> list[tuple[datetime, str, str]]:
        def parse(text: str) -> list[tuple[datetime, str, str]]:
            return [(datetime.fromisoformat(d["at"]), str(d["text"]), str(d.get("for") or ""))
                    for d in json.loads(text)]  # fmt: skip

        return read_saved(self.path, [], parse)

    def _write(self) -> None:
        data = [{"at": i["at"].isoformat(), "text": i["text"], **({"for": i["phone"]} if i["phone"]
                 else {})} for i in self._items]  # fmt: skip
        try:
            write_atomic(self.path, json.dumps(data, ensure_ascii=False, indent=1))
        except OSError:
            log.warning("Couldn't save the reminders", exc_info=True)

    def _schedule(self, when: datetime, text: str, phone: str = "") -> None:
        key = secrets.token_hex(4)
        timer = self._waiting(when, key)
        with self._lock:
            self._items.append({"id": key, "at": when, "text": text, "phone": phone,
                                "timer": timer})  # fmt: skip
            self._items.sort(key=lambda item: item["at"])
        timer.start()

    def _waiting(self, when: datetime, key: str):
        """The timer for a reminder (not started yet). One that is months away waits in steps."""
        seconds = max(1.0, (when - self._now()).total_seconds())  # one you missed: right away
        far = seconds > LONGEST_WAIT
        wait, then = (LONGEST_WAIT, self._wait_on) if far else (seconds, self._due)
        timer = self._start_timer(wait, then, args=(key,))
        timer.daemon = True
        return timer

    def _wait_on(self, key: str) -> None:
        with self._lock:
            item = next((i for i in self._items if i["id"] == key), None)
            if item is not None:
                item["timer"] = self._waiting(item["at"], key)
                item["timer"].start()

    def add(self, when: datetime, text: str, phone: str | None = None) -> None:
        """`phone`: the phone it rings on (None: the one asking now, if any)."""
        text = " ".join(text.split())
        if not text:
            raise ActionError("What should I remind you of?")
        phone = self._phone_now() if phone is None else phone
        self._schedule(when, text, phone or "")
        with self._lock:
            self._write()
        log.info("Reminder set for %s: %s%s", when, text, " (from the phone)" * bool(phone))

    def _due(self, key: str) -> None:
        with self._lock:
            found = [i for i in self._items if i["id"] == key]
            self._items = [i for i in self._items if i["id"] != key]
            self._write()
        for item in found:
            self.last = {"kind": "reminder", "text": item["text"], "at": self._now().timestamp()}
            text = f"Reminder: {item['text']}" + "." * (item["text"][-1:] not in ".!?…")
            if item["phone"]:
                self._announce(text, item["phone"])
            else:
                self._announce(text)

    def ring_overdue(self, late_seconds: float = 60.0) -> int:
        """Ring the reminders whose time passed more than `late_seconds` ago and whose timer
        hasn't fired (the computer slept through it): called every minute or so."""
        now = self._now()
        with self._lock:
            late = [i for i in self._items if (now - i["at"]).total_seconds() > late_seconds]
        for item in late:
            item["timer"].cancel()
            log.info("A reminder's time passed while its timer slept: %s", item["text"])
            self._due(item["id"])
        return len(late)

    def pending(self) -> list[tuple[datetime, str]]:
        with self._lock:
            return [(i["at"], i["text"]) for i in self._items]

    def items(self) -> list[dict]:
        """{id, kind, text, at (epoch seconds), phone}, soonest first."""
        with self._lock:
            items = list(self._items)
        return [{"id": i["id"], "kind": "reminder", "text": i["text"], "at": i["at"].timestamp(),
                 "phone": i["phone"]} for i in items]  # fmt: skip

    def cancel(self, key: str) -> bool:
        with self._lock:
            found = [i for i in self._items if i["id"] == key]
            if not found:
                return False
            self._items = [i for i in self._items if i["id"] != key]
            self._write()
        found[0]["timer"].cancel()
        return True

    def more(self, key: str, seconds: float) -> bool:
        """The reminder with this id comes `seconds` later. False: it's gone."""
        with self._lock:
            item = next((i for i in self._items if i["id"] == key), None)
            if item is None:
                return False
            item["timer"].cancel()
            item["at"] += timedelta(seconds=seconds)
            item["timer"] = self._waiting(item["at"], key)
            item["timer"].start()
            self._items.sort(key=lambda i: i["at"])
            self._write()
        log.info("Reminder %.0f s later: %s", seconds, item["text"])
        return True

    def matching(self, words: set[str], at: datetime | None = None) -> list[dict]:
        """The reminders (items()) with all these words in them, and at this time if given."""
        return [
            item
            for item in self.items()
            if words <= set(normalize(item["text"]).split())
            and at in (None, datetime.fromtimestamp(item["at"]))
        ]

    def cancel_all(self) -> int:
        with self._lock:
            items, self._items = self._items, []
            self._write()
        for item in items:
            item["timer"].cancel()
        return len(items)


# ----- clock times: "at 5", "5:30 pm", "half past five", "tomorrow at 8 in the evening" -----

_HOUR_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
               "eleven", "twelve")  # fmt: skip
_MINUTE_WORDS = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25,
                 "thirty": 30, "thirty five": 35, "forty": 40, "forty five": 45, "fifty": 50,
                 "fifty five": 55}  # fmt: skip
_H = rf"(?:\d{{1,2}}|{'|'.join(_HOUR_WORDS)})"
_M = rf"(?:{'|'.join(sorted(_MINUTE_WORDS, key=len, reverse=True)).replace(' ', '[ -]')})"
_HALF = r"[ap]\.?\s?m\b\.?"
_CLOCKS = [
    re.compile(pattern)
    for pattern in (
        rf"(?:at )?(?P<share>half|(?:a )?quarter|(?:\d{{1,2}}|{_M})(?: minutes)?) (?P<way>past|to)"
        rf" (?P<h>{_H})(?: ?(?P<half>{_HALF}))?(?: o'?clock)?",
        rf"(?:at )?(?P<h>\d{{1,2}}) ?: ?(?P<m>[0-5]\d)(?: ?(?P<half>{_HALF}))?(?: o'?clock)?",
        rf"at (?P<h>\d{{1,2}})\. ?(?P<m>[0-5]\d)(?: ?(?P<half>{_HALF}))?(?: o'?clock)?",
        rf"(?P<h>\d{{1,2}})\.(?P<m>[0-5]\d) ?(?P<half>{_HALF})",
        rf"(?:at )?(?P<h>{_H})(?: (?P<m>[0-5]\d|{_M}))? ?(?P<half>{_HALF})(?: o'?clock)?",
        rf"(?:at )?(?P<h>{_H}) o'?clock(?: ?(?P<half>{_HALF}))?",
        rf"at (?P<h>{_H})(?: (?P<m>[0-5]\d|{_M}))?",
        r"(?:at )?(?P<word>noon|midday|midnight)",
    )
]


def _unnamed(pattern: re.Pattern) -> str:
    return re.sub(r"\(\?P<\w+>", "(?:", pattern.pattern)


CLOCK = rf"(?<![\w:.])(?:{'|'.join(_unnamed(p) for p in _CLOCKS)})(?![\w:]|\.\d)"
_CLOCK = re.compile(CLOCK)
_DAY_PART = re.compile(
    r"\b(?:(?P<day>today|tomorrow)(?: (?P<part>morning|afternoon|evening|night))?"
    r"|(?P<tonight>tonight)|(?:in the|(?P<this>this)) (?P<part2>morning|afternoon|evening)"
    r"|at (?P<part3>night))\b(?!['’])"
)
_TIMES = rf"(?:{CLOCK}|{_unnamed(_DAY_PART)})"
TIMES = rf"{_TIMES}(?:,? (?:at )?{_TIMES})*"  # "tomorrow at 8 in the evening", without groups
_PART_HOURS = {"morning": 9, "afternoon": 15, "evening": 18, "night": 20}


@dataclass(frozen=True)
class _Clock:
    hour: int
    minute: int = 0
    half: str = ""  # "am", "pm"
    sure: bool = False  # as written: "17:30", "05:00", "noon"

    def on(self, part: str) -> int | None:
        """The hour of the day (24 and more: in the night after it) for a part of the day;
        None: it could be the morning or the evening."""
        hour = self.hour
        if self.half:
            late = part == "night" and self.half == "am"
            return hour % 12 + (12 if self.half == "pm" else 24 if late else 0)
        if self.sure:
            return hour
        if part == "morning":
            return hour % 12
        if part == "afternoon":
            return hour % 12 + 12
        if part in ("evening", "night"):
            early = 1 <= hour <= 4 and part == "night"
            return hour + (24 if early else 12)
        return None


def read_clock(text: str) -> _Clock | None:
    """'at 5', '5:30 pm', 'half past five', 'ten to 6', "7 o'clock", 'noon', and nothing else."""
    for pattern in _CLOCKS:
        found = pattern.fullmatch(text)
        if found:
            break
    else:
        return None
    got = found.groupdict()
    if got.get("word"):
        return _Clock(0 if got["word"] == "midnight" else 12, sure=True)
    raw = got["h"]
    hour = int(raw) if raw.isdigit() else _HOUR_WORDS.index(raw) + 1
    half = re.sub(r"[.\s]", "", got.get("half") or "")
    if hour > 23 or (half and not 1 <= hour <= 12 and (hour, half) != (0, "am")):
        return None
    said = (got.get("m") or got.get("share") or "0").replace("-", " ")
    said = said.removesuffix(" minutes").split("a ")[-1]
    minute = {"half": 30, "quarter": 15, **_MINUTE_WORDS}.get(said)
    minute = int(said) if minute is None else minute
    if minute > 59:
        return None
    if got.get("way") == "to":  # "ten to six" is 5:50
        if half and hour == 12:
            half = "am" if half == "pm" else "pm"
        hour, minute = (hour - 1) % 24 or (12 if raw != "0" else 0), 60 - minute
    return _Clock(hour, minute, half, sure=not half and (hour > 12 or raw.startswith("0")))


def parse_clock(text: str, now: datetime | None = None) -> datetime | None:
    """'at 5:30 pm', '17:30', 'tomorrow at 9', 'at 8 in the morning', 'tonight', 'noon' -> when
    that is next. None: it isn't a time, or one of today that has passed."""
    now = now or datetime.now()
    text = " ".join(text.lower().replace(",", " ").split())
    day = part = ""
    for found in _DAY_PART.finditer(text):
        today = found["tonight"] or found["this"]
        day = found["day"] or ("today" if today else day)
        part = found["part"] or found["part2"] or found["part3"] or part
        part = "night" if found["tonight"] else part
    left = " ".join(_DAY_PART.sub(" ", text).split())
    if left not in ("", "at"):
        clock = read_clock(left) or read_clock(f"at {left}")
        if clock is None:
            return None
    elif part or day == "tomorrow":
        clock = _Clock(_PART_HOURS[part or "morning"], sure=True)
    else:
        return None
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    hour = clock.on(part)
    if day == "tomorrow":
        if hour is None:  # "tomorrow at 5" is 5 PM, "tomorrow at 8" 8 AM
            hour = clock.hour + 12 * (clock.hour <= 6)
        return midnight + timedelta(days=1, hours=hour, minutes=clock.minute)
    hours = [hour] if hour is not None else [clock.hour, clock.hour % 12 + 12]
    hours += [h - 24 for h in hours if h >= 24]  # "tonight at 1", asked after midnight
    ahead = [t for h in hours if (t := midnight + timedelta(hours=h, minutes=clock.minute)) > now]
    if ahead:
        return min(ahead)
    if day and hours[0]:  # over for today (midnight is the next one)
        return None
    return midnight + timedelta(days=1, hours=hours[0], minutes=clock.minute)


NIGHT_ENDS = 5  # o'clock: until then you may still be up from the day before


def clock_text(when: datetime, now: datetime | None = None) -> str:
    """'5:30 PM' (or 'tomorrow at 9 AM', 'Thursday at 9 AM', 'on Thursday, December 17 at 9
    AM') for saying a time."""
    now = now or datetime.now()
    minutes = f":{when.minute:02d}" if when.minute else ""
    text = f"{when.hour % 12 or 12}{minutes} {'AM' if when.hour < 12 else 'PM'}"
    days = (when.date() - now.date()).days
    if days == 0:
        return text
    if days == 1:  # at 2 in the night, "tomorrow" could be either day: the day's name says which
        return f"tomorrow, {when:%A}, at {text}" if now.hour < NIGHT_ENDS else f"tomorrow at {text}"
    if 1 < days < 7:
        return f"{when:%A} at {text}"
    year = f", {when.year}" if when.year != now.year else ""
    return f"on {when:%A}, {when:%B} {when.day}{year} at {text}"


# ----- days: "December 17", "the seventeenth of December", "on Friday", "2026-12-17" -----

_MONTHS = {
    name: number
    for number, names in enumerate(
        [
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sept", "sep"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ],  # fmt: skip
        start=1,
    )
    for name in names
}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_ORDINAL_UNITS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth",
                  "ninth"]  # fmt: skip
_ORDINALS = {word: n for n, word in enumerate(_ORDINAL_UNITS, start=1)}
_ORDINALS.update({w: n for n, w in enumerate(
    ["tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth",
     "seventeenth", "eighteenth", "nineteenth"], start=10)})  # fmt: skip
_ORDINALS.update({"twentieth": 20, "thirtieth": 30})
for _tens, _base in (("twenty", 20), ("thirty", 30)):
    for _n, _unit in enumerate(_ORDINAL_UNITS, start=1):
        if _base + _n <= 31:
            for _gap in (" ", "-", ""):
                _ORDINALS[f"{_tens}{_gap}{_unit}"] = _base + _n
_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}  # fmt: skip

_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DAYNUM = (
    r"(?:(?P<d>\d{1,2})(?:st|nd|rd|th)?|(?P<dw>"
    + "|".join(re.escape(w) for w in sorted(_ORDINALS, key=len, reverse=True))
    + r"))"
)
_YEAR = r"(?:,?\s+(?P<y>\d{4}))?"
_ON = r"(?:(?:on|at|for)\s+)?"
_WEEKDAY = "|".join(WEEKDAYS)
_COUNT = r"\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten"
_DAY_PATTERNS = [
    ("iso", re.compile(rf"\b{_ON}(?P<y>\d{{4}})-(?P<m>\d{{1,2}})-(?P<d>\d{{1,2}})\b")),
    (
        "day_month",
        re.compile(rf"\b{_ON}(?:the\s+)?{_DAYNUM}\s+(?:of\s+)?(?P<mon>{_MONTH})\.?\b{_YEAR}"),
    ),
    ("month_day", re.compile(rf"\b{_ON}(?P<mon>{_MONTH})\.?\s+(?:the\s+)?{_DAYNUM}\b{_YEAR}")),
    ("slash", re.compile(rf"\b{_ON}(?P<d>\d{{1,2}})/(?P<m>\d{{1,2}})(?:/(?P<y>\d{{2,4}}))?\b")),
    ("after_tomorrow", re.compile(rf"\b{_ON}(?:the\s+)?day after tomorrow\b")),
    (
        "weekday",  # not "Friday's"
        re.compile(rf"\b{_ON}(?:(?P<next>next|this|coming)\s+)?(?P<wd>{_WEEKDAY})\b(?!['’])"),
    ),
    ("in_days", re.compile(rf"\bin\s+(?P<n>{_COUNT})\s+(?P<unit>days?|weeks?)\b")),
    ("next_week", re.compile(r"\bnext week\b")),
    ("the_day", re.compile(rf"\bon\s+the\s+{_DAYNUM}\b")),
]


def _day_number(found: re.Match) -> int:
    return int(found["d"]) if found["d"] else _ORDINALS[found["dw"]]


def find_day(text: str, now: datetime | None = None) -> tuple[date, int, int] | None:
    """The day named in `text` (lower case) and where it is: (day, start, end), or None.
    A day without a year that has passed this year is next year's."""
    now = now or datetime.now()
    today = now.date()
    for kind, pattern in _DAY_PATTERNS:
        found = pattern.search(text)
        if not found:
            continue
        day = _day_from(kind, found, today)
        if day is not None:
            return day, found.start(), found.end()
    return None


def _day_from(kind: str, found: re.Match, today: date) -> date | None:
    try:
        if kind == "after_tomorrow":
            return today + timedelta(days=2)
        if kind == "next_week":
            return today + timedelta(days=7)
        if kind == "in_days":
            count = found["n"]
            count = int(count) if count.isdigit() else _NUMBER_WORDS[count]
            return today + timedelta(days=count * (7 if found["unit"].startswith("week") else 1))
        if kind == "weekday":
            ahead = (WEEKDAYS.index(found["wd"]) - today.weekday()) % 7 or 7
            return today + timedelta(days=ahead)
        if kind == "the_day":  # "on the 17th": this month, or next month's if it's past
            number = _day_number(found)
            month, year = today.month, today.year
            for _ in range(3):
                try:
                    day = date(year, month, number)
                except ValueError:
                    day = None
                if day is not None and day >= today:
                    return day
                month, year = (1, year + 1) if month == 12 else (month + 1, year)
            return None
        number = _day_number(found) if kind in ("day_month", "month_day") else int(found["d"])
        month = _MONTHS[found["mon"]] if kind in ("day_month", "month_day") else int(found["m"])
        year = found["y"]
        if year:
            year = int(year) + (2000 if len(year) == 2 else 0)
            return date(year, month, number)
        day = date(today.year, month, number)
        return day if day >= today else date(today.year + 1, month, number)
    except (ValueError, KeyError):
        return None


def time_on(day: date, text: str, part: str = "") -> tuple[datetime, list[tuple[int, int]]]:
    """The time on `day` that `text` names ("at 10", "5:30 pm", "in the evening"; none: 9 AM)
    and where those words are. "at 5" on a day is 5 PM, "at 10" 10 AM; "17:30" and "05:00"
    are as written. `part`: the part of the day named with it ("Friday morning")."""
    spans = []
    for found in _DAY_PART.finditer(text):
        named = found["part"] or found["part2"] or found["part3"]
        if named or found["tonight"]:
            part = named or "night"
            spans.append(found.span())
            break
    found = _CLOCK.search(text)
    clock = read_clock(" ".join(found[0].split())) if found else None
    if found:
        spans.append(found.span())
    if clock is None:
        clock = _Clock(_PART_HOURS.get(part, 9), sure=True)
    hour = clock.on(part)
    if hour is None:
        hour = clock.hour + 12 * (clock.hour <= 6)
    start = datetime(day.year, day.month, day.day)
    return start + timedelta(hours=hour, minutes=clock.minute), spans


# ----- quick maths -----

_WORDS = [
    (r"\bto the power of\b", "**"),
    (r"\bsquared\b", "**2"),
    (r"\bcubed\b", "**3"),
    (r"\b(?:multiplied by|times)\b", "*"),
    (r"(?<=\d)\s*x\s*(?=\d)", "*"),
    (r"\b(?:divided by|over)\b", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b", "-"),
    (r"(?:%|\bpercent)\s*of\b", "/100*"),
    (r"×", "*"),
    (r"÷", "/"),
    (r"\^", "**"),
]
_ASK = re.compile(
    r"^(?:what(?:'s| is)|whats|calculate|compute|how much is|tell me)\s+|\s*(?:equals?|is)?\s*\??$"
)
_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _evaluate(node) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_evaluate(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
            raise ValueError("too big")
        return _OPS[type(node.op)](left, right)
    raise ValueError("not arithmetic")


def calculate(text: str) -> str | None:
    """The answer to a spoken sum ("what's 15% of 80", "12 times 12"), or None if it isn't one."""
    expr = _ASK.sub("", text.lower().strip())
    expr = _ASK.sub("", expr)
    for pattern, symbol in _WORDS:
        expr = re.sub(pattern, f" {symbol} ", expr)
    expr = re.sub(r"(?<=\d),(?=\d{3}\b)", "", expr)  # 1,000 -> 1000
    if not re.fullmatch(r"[\d\s.+\-*/()]+", expr) or not re.search(
        r"\d\s*[-+*/]+\s*\(?\s*\d", expr
    ):
        return None
    try:
        value = _evaluate(ast.parse(expr.strip(), mode="eval"))
    except ZeroDivisionError:
        return "You can't divide by zero."
    except (SyntaxError, ValueError, OverflowError, TypeError):
        return None
    if isinstance(value, complex) or abs(value) > 1e15:
        return None
    rounded = round(value, 4)
    number = (
        f"{rounded:,.4f}".rstrip("0").rstrip(".")
        if rounded != int(rounded)
        else f"{int(rounded):,}"
    )
    return f"That's {'about ' if rounded != value else ''}{number}."
