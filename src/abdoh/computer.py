"""Everything Abdoh does to the computer itself: media keys, lock screen, timers, opening apps
and YouTube videos.

Kept in one place so tests can replace it with a fake. Windows-first: media keys, lock screen and
the installed-app list are Windows features; elsewhere they say so politely.
"""

import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from rapidfuzz import fuzz

from abdoh import youtube
from abdoh.commands.actions import ActionError, open_app
from abdoh.commands.matcher import normalize
from abdoh_core import media_keys

log = logging.getLogger(__name__)

# Abdoh's own window, by name (story 194)
OWN_NAMES = {
    "abdoh", "yourself", "you", "your window", "your app", "abdoh window", "abdohs window",
    "abdoh app", "abdohs app", "the assistant", "assistant",
}  # fmt: skip
SIZE_ACTIONS = ("minimize", "maximize", "restore", "hide")
WINDOW_WAIT_SECONDS = 10.0  # an app just opened: how long its window may take to show up
SETTLE_SECONDS = 2.5  # ...and to start (the Camera's picture is black at first)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ----- media keys -----

# Windows virtual-key codes, and how many presses (volume moves 2% per press).
MEDIA_KEYS: dict[str, tuple[int, int]] = {
    "play_pause": (media_keys.PLAY_PAUSE, 1),
    "next": (0xB0, 1),
    "previous": (0xB1, 1),
    "volume_up": (0xAF, 5),
    "volume_down": (0xAE, 5),
    "mute": (0xAD, 1),
}


def press_media_key(name: str) -> None:
    if name not in MEDIA_KEYS:
        raise ActionError(f"I don't know the media key {name}.")
    if sys.platform != "win32":
        raise ActionError("Media keys only work on Windows for now.")
    media_keys.press(*MEDIA_KEYS[name])


def lock_screen() -> None:
    if sys.platform != "win32":
        raise ActionError("Locking the screen only works on Windows for now.")
    import ctypes

    if not ctypes.windll.user32.LockWorkStation():
        raise ActionError("I couldn't lock the computer.")


# ----- timers -----

_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90, "hundred": 100,
}  # fmt: skip
_UNITS = {"second": 1, "sec": 1, "s": 1, "minute": 60, "min": 60, "m": 60, "hour": 3600,
          "hr": 3600, "h": 3600}  # fmt: skip
_UNIT_NAMES = {1: "second", 60: "minute", 3600: "hour"}
_ONES = "one|two|three|four|five|six|seven|eight|nine"
_TEENS = "ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_SMALL = rf"(?:(?:{_TENS})(?: (?:{_ONES}))?|{_TEENS}|{_ONES})"
_COUNT = rf"(?:\d+(?:\.\d+)?|(?:(?:an?|{_ONES}) )?hundred(?:(?: and)? {_SMALL})?|{_SMALL})"
_SHARE = r"(?:(?:an? |one )?(?:half|quarter)|(?:three|3) quarters)"
_SHARES = {"half": 0.5, "quarter": 0.25, "quarters": 0.75}
_UNIT = r"(?:hour|hr|h|minute|min|m|second|sec|s)s?"
_PART = re.compile(  # "5 minutes", "half an hour", "one and a half hours", "an hour and a quarter"
    rf"(?<!\S)(?:(?P<share>{_SHARE})(?: of)?(?: an?)?"
    rf"|(?P<count>{_COUNT})(?: and (?P<plus>{_SHARE}))?"
    rf"|(?P<pair>(?:a )?couple(?: of)?)|an?) (?P<unit>{_UNIT})"
    rf"(?: and (?P<more>{_SHARE})(?! (?:of|an?|{_UNIT})\b))?(?!\S)"
)
_REST = re.compile(rf"(?: and)? (?P<count>{_COUNT})(?= timer\b| please\b|$)")  # "an hour thirty"
_ONLY = re.compile(r"(?:in |after )?(?:about|around|exactly|the next)?(?:in|after)?\|(?:from now)?")
_FRACTIONS = {"½": " 1/2", "¼": " 1/4", "¾": " 3/4"}


def _number(text: str) -> float:
    """'25', 'twenty five', 'one hundred and twenty' -> the number (the text matches _COUNT)."""
    if text[0].isdigit():
        return float(text)
    total = 0
    for word in text.split():
        if word == "hundred":
            total = (total or 1) * 100
        elif word != "and":
            total += _NUMBERS[word]
    return float(total)


def _duration_words(text: str) -> str:
    """The text as single words: "1h30m" -> "1 h 30 m", "1½ hours" -> "1.5 hours"."""
    text = text.lower()
    for sign, words in _FRACTIONS.items():
        text = text.replace(sign, words)
    text = re.sub(
        r"(?:(\d+)\s+)?\b([1-9])/([2-9])(?![\d/])",
        lambda m: f"{int(m[1] or 0) + int(m[2]) / int(m[3]):g}",
        text,
    )
    text = re.sub(r"'s\b|(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", text)
    return " ".join(re.sub(r"[^\w\s.]|(?<!\d)\.|\.(?!\d)", " ", text).split())


def _length_words(number: float, unit: int) -> str:
    """How a length is said: '5 minute', '1 and a half hour', '45 minute' for 0.75 hours."""
    if number < 1 and unit > 1:
        number, unit = number * 60, unit // 60
    whole, part = divmod(number, 1)
    if whole and part in (0.25, 0.75) and unit > 1:
        return f"{whole:g} {_UNIT_NAMES[unit]} {part * 60:g} {_UNIT_NAMES[unit // 60]}"
    return f"{number:g} {_UNIT_NAMES[unit]}"


def parse_duration(text: str, only: bool = False) -> tuple[float, str] | None:
    """'5 minutes' -> (300, '5 minute'); 'an hour and a half' -> (5400, '1 and a half hour').
    None: there's no length in it, or it isn't clear which ("5 minutes and another of 10").
    `only`: the text must be a length and nothing else ("in about 5 minutes")."""
    text = _duration_words(text)
    seconds, labels, start, end, last = 0.0, [], 0, None, 0
    for found in _PART.finditer(text):
        name = found["unit"]
        name = name if name in _UNITS else name[:-1]
        if name in ("h", "m", "s") and not (found["count"] or "")[:1].isdigit():
            continue
        if found[0] == "a second" and re.match(r" (?:timer|one)\b", text[found.end() :]):
            continue  # "a second timer for 10 minutes": one more
        between = text[end or 0 : found.start()].split()
        unit = _UNITS[name]
        if end is None:
            if between and (between[-1].isdigit() or _NUMBERS.get(between[-1], 1) > 1):
                return None  # "two 5 minute timers"
            start = found.start()
        elif between not in ([], ["and"]) or unit >= last:
            return None
        share = sum(_SHARES[s.split()[-1]] for s in (found["plus"], found["more"]) if s)
        if found["share"]:
            number = _SHARES[found["share"].split()[-1]]
        elif found["count"]:
            number = _number(found["count"])
        else:
            number = 2.0 if found["pair"] else 1.0
        said = _length_words(number + share, unit)
        if share == 0.5 and number >= 1:
            said = f"{number:g} and a half {_UNIT_NAMES[unit]}"
        seconds += (number + share) * unit
        labels.append(said)
        end, last = found.end(), unit
    rest = _REST.match(text, end) if end is not None and last > 1 else None
    if rest and (number := _number(rest["count"])) < 60:  # "1 hour 30"
        seconds += number * last / 60
        labels.append(f"{number:g} {_UNIT_NAMES[last // 60]}")
        end = rest.end()
    elif end is not None and re.match(rf"(?: and)? {_COUNT}(?!\S)", text[end:]):
        return None
    if only and seconds and not _ONLY.fullmatch(f"{text[:start].strip()}|{text[end:].strip()}"):
        return None
    return (seconds, " ".join(labels)) if seconds > 0 else None


def spoken_length(label: str) -> str:
    """'1 hour 15 minute' (parse_duration's words) -> '1 hour 15 minutes'."""
    return re.sub(
        r"([\d.]+)( and a half)? (?:hour|minute|second)\b",
        lambda m: m[0] if m[1] == "1" and not m[2] else f"{m[0]}s",
        label,
    )


def length_left(seconds: float) -> str:
    """How long something still takes, as Abdoh says it: '40 seconds', '3 minutes 20 seconds',
    '12 minutes', '1 hour 5 minutes'."""
    seconds = max(1, round(seconds))
    if seconds >= 600:
        seconds = round(seconds / 60) * 60
    parts = ((seconds // 3600, "hour"), (seconds // 60 % 60, "minute"), (seconds % 60, "second"))
    return " ".join(f"{count} {name}{'s' * (count != 1)}" for count, name in parts if count)


NO_TIMER = "There's no timer running."
LONGEST_TIMER = 30 * 24 * 60 * 60  # a wait of more than 49 days is an error in Python


class Timers:
    """Countdown timers; when one finishes, announce() is called with what to say (and the
    phone it was set from, which it rings on: ABDOH_EPIC_12.md story 159)."""

    def __init__(
        self,
        announce: Callable[..., None],
        start_timer=threading.Timer,
        phone_now: Callable[[], str] = lambda: "",
        clock: Callable[[], float] = time.time,
    ):
        self._announce = announce
        self._start_timer = start_timer
        self._phone_now = phone_now  # the phone whose request is being handled ("" for none)
        self._clock = clock
        self._running: list[dict] = []  # {id, label, at (time.time), phone, timer}
        self.last: dict | None = None  # the one that rang last: {kind, text, at}, for "snooze"
        self._lock = threading.Lock()

    def start(self, duration_text: str, phone: str | None = None) -> str:
        """`phone`: the phone it rings on (None: the one asking now, if any)."""
        parsed = parse_duration(duration_text)
        if parsed is None:
            raise ActionError("I didn't catch how long the timer should be.")
        seconds, label = parsed
        if seconds > LONGEST_TIMER:
            raise ActionError("That's too long for a timer. Ask me to remind you on that day.")
        phone = self._phone_now() if phone is None else phone
        with self._lock:
            self._run(seconds, label, phone or "")
        log.info("Timer set: %s (%.0f s)%s", label, seconds, " from the phone" * bool(phone))
        return f"Okay, {label} timer starting now."

    def _run(self, seconds: float, label: str, phone: str, key: str = "") -> None:
        """Start the countdown (holding the lock)."""
        key = key or secrets.token_hex(4)
        timer = self._start_timer(seconds, self._finished, args=(key, label, phone))
        timer.daemon = True
        self._running.append({"id": key, "label": label, "at": self._clock() + seconds,
                              "phone": phone, "timer": timer})  # fmt: skip
        timer.start()

    def longer(self, more_text: str, label: str = "") -> str:
        """Let a running timer go on for longer ("5 minutes"): the one of this length ("10
        minute"), else the one that ends first."""
        more = parse_duration(more_text)
        if more is None:
            raise ActionError("I didn't catch how much longer.")
        with self._lock:
            found = [t for t in self._running if not label or t["label"] == label]
            if not found:
                raise ActionError(f"There's no {label} timer running." if label else NO_TIMER)
            item = min(found, key=lambda t: t["at"])
            left = max(0.0, item["at"] - self._clock()) + more[0]
            if left > LONGEST_TIMER:
                raise ActionError("That's too long for a timer.")
            item["timer"].cancel()
            self._running.remove(item)
            self._run(left, item["label"], item["phone"])
        log.info("Timer %s: %.0f s more", item["label"], more[0])
        return f"Okay, your {item['label']} timer has {length_left(left)} left."

    def more(self, key: str, seconds: float) -> bool:
        """The timer with this id goes on for `seconds` longer, and keeps its id. False: it's
        gone, or that would be too long."""
        with self._lock:
            item = next((t for t in self._running if t["id"] == key), None)
            if item is None:
                return False
            left = max(0.0, item["at"] - self._clock()) + seconds
            if left > LONGEST_TIMER:
                return False
            item["timer"].cancel()
            self._running.remove(item)
            self._run(left, item["label"], item["phone"], key)
        log.info("Timer %s: %.0f s more", item["label"], seconds)
        return True

    def _finished(self, key: str, label: str, phone: str = "") -> None:
        with self._lock:
            left = [t for t in self._running if t["id"] != key]
            if len(left) == len(self._running):
                return  # cancelled, or ring_overdue was first
            self._running = left
            self.last = {"kind": "timer", "text": f"{label} timer", "at": self._clock()}
        text = f"Your {label} timer is done."
        if phone:
            self._announce(text, phone)
        else:
            self._announce(text)

    def ring_overdue(self, late_seconds: float = 5.0) -> int:
        """Ring the timers that should have ended more than `late_seconds` ago: their countdown
        stands still while the computer sleeps. Called every half a minute."""
        now = self._clock()
        with self._lock:
            late = [t for t in self._running if now - t["at"] > late_seconds]
        for item in late:
            item["timer"].cancel()
            log.info("A timer ended while the computer slept: %s", item["label"])
            self._finished(item["id"], item["label"], item["phone"])
        return len(late)

    def items(self) -> list[dict]:
        """The running timers: {id, kind, text, at (epoch seconds), phone}, soonest first."""
        with self._lock:
            running = sorted(self._running, key=lambda t: t["at"])
        return [{"id": t["id"], "kind": "timer", "text": f"{t['label']} timer", "at": t["at"],
                 "phone": t["phone"]} for t in running]  # fmt: skip

    def left(self, label: str = "") -> str:
        """How long the timers still have, to say; `label` ("10 minute"): only of this length."""
        found = [t for t in self.items() if not label or t["text"] == f"{label} timer"]
        if not found:
            return f"There's no {label} timer running." if label else NO_TIMER
        now = self._clock()
        said = [f"{t['text']} has {length_left(t['at'] - now)}" for t in found]
        if len(said) == 1:
            return f"Your {said[0]} left."
        more = f", and {len(said) - 5} more" if len(said) > 5 else ""
        return f"{len(said)} timers are running: the {', the '.join(said[:5])} left{more}."

    def cancel(self, key: str) -> bool:
        with self._lock:
            found = [t for t in self._running if t["id"] == key]
            self._running = [t for t in self._running if t["id"] != key]
        for item in found:
            item["timer"].cancel()
        return bool(found)

    def cancel_one(self, label: str) -> str:
        """Cancel the timer of this length ("10 minute"); of several, the one that ends first."""
        found = [t for t in self.items() if t["text"] == f"{label} timer"]
        if not found or not self.cancel(found[0]["id"]):
            raise ActionError(f"There's no {label} timer running.")
        return f"The {label} timer is cancelled."

    def cancel_all(self) -> str:
        with self._lock:
            running, self._running = self._running, []
        for item in running:
            item["timer"].cancel()
        if len(running) > 1:
            return f"{len(running)} timers cancelled."
        return "Timer cancelled." if running else NO_TIMER


# ----- installed apps -----


@dataclass(frozen=True)
class App:
    name: str
    app_id: str

    @property
    def key(self) -> str:
        return normalize(self.name)


_FILLER = {"the", "app", "application", "program", "my", "a", "please"}
_JUNK = ("uninstall", "readme", "release notes", "documentation", "help", "website", "license")
_ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code"}


def load_start_apps() -> list[App]:
    """Every app in the Windows Start menu, including Store apps (Get-StartApps)."""
    if sys.platform != "win32":
        return []
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=NO_WINDOW,
    ).stdout.strip()
    data = json.loads(out) if out else []
    if isinstance(data, dict):
        data = [data]
    return [App(d["Name"], d["AppID"]) for d in data if d.get("Name") and d.get("AppID")]


def _launch(app: App) -> None:
    # The Start menu's own way to start an app, for desktop and Store apps alike.
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app.app_id}"], creationflags=NO_WINDOW)


class AppIndex:
    """Finds an installed app by spoken name. Loaded once, refreshed when a name isn't found."""

    REFRESH_SECONDS = 1800

    def __init__(self, loader: Callable[[], list[App]] = load_start_apps, launch=_launch):
        self._loader = loader
        self._launch = launch
        self._apps: list[App] | None = None
        self._loaded_at = 0.0
        self._lock = threading.Lock()
        self._refreshing = False

    def load(self) -> None:
        try:
            apps = [a for a in self._loader() if not any(j in a.key for j in _JUNK)]
        except Exception:
            log.warning("Couldn't list installed apps", exc_info=True)
            apps = []
        with self._lock:
            self._apps, self._loaded_at, self._refreshing = apps, time.monotonic(), False
        log.info("Found %d installed apps", len(apps))

    def names(self) -> list[str]:
        """The installed apps' names, as far as they're loaded (this waits for nothing)."""
        return [app.name for app in self._apps or []]

    def load_in_background(self) -> None:
        with self._lock:
            if self._refreshing:
                return
            self._refreshing = True
        threading.Thread(target=self.load, name="abdoh-apps", daemon=True).start()

    def find(self, spoken: str) -> App | None:
        found = self._find(spoken)
        stale = time.monotonic() - self._loaded_at > self.REFRESH_SECONDS
        if found is None and (self._apps is None or stale):
            self.load()  # maybe it was installed since
            found = self._find(spoken)
        return found

    def find_cached(self, spoken: str) -> App | None:
        """Non-blocking lookup for speculative local-skill matching: never stalls the hot voice
        path on a 2s PowerShell Start-Apps scan when an already-loaded index is stale."""
        found = self._find(spoken)
        if found is not None:
            return found
        if self._apps is None:
            self.load()
            return self._find(spoken)
        if time.monotonic() - self._loaded_at > self.REFRESH_SECONDS:
            self.load_in_background()
        return None

    def _find(self, spoken: str) -> App | None:
        apps = self._apps or []
        query = " ".join(w for w in normalize(spoken).split() if w not in _FILLER)
        query = _ALIASES.get(query, query)
        if not query or not apps:
            return None
        for app in apps:
            if app.key == query:
                return app
        words = set(query.split())
        containing = [a for a in apps if words <= set(a.key.split())]
        if containing:
            return min(containing, key=lambda a: len(a.name))  # "chrome" -> "Google Chrome"
        best = max(apps, key=lambda a: fuzz.ratio(query, a.key))
        return best if fuzz.ratio(query, best.key) >= 85 else None

    def open(self, spoken: str) -> str:
        """Open the app that best matches the spoken name; returns its real name."""
        app = self.find(spoken)
        if app is None:
            raise ActionError(f"I couldn't find an app called {spoken}.")
        log.info("Opening %s (%s)", app.name, app.app_id)
        try:
            self._launch(app)
        except OSError as e:
            raise ActionError(f"I couldn't open {app.name}.") from e
        return app.name


# ----- all together -----


class Computer:
    def __init__(
        self,
        timers: Timers | None = None,
        apps: AppIndex | None = None,
        press_key: Callable[[str], None] = press_media_key,
        lock: Callable[[], None] = lock_screen,
        open_url: Callable[[str], object] = webbrowser.open,
        start_app: Callable[[str], None] = open_app,
        find_video: Callable[[str], str | None] = youtube.find_video,
        audio=None,
        desk=None,
        notes=None,
        reminders=None,
        pictures: Path | None = None,
        now: Callable[[], datetime] = datetime.now,
        system=None,
        displays=None,
    ):
        self.timers = timers or Timers(announce=lambda text: log.info(text))
        self.apps = apps or AppIndex()
        self._audio = audio  # abdoh.winaudio, or a fake: speaker() gives the volume control
        self._desk = desk  # abdoh.desk, or a fake: brightness, battery, typing, windows
        self._notes = notes
        self._reminders = reminders
        self._pictures = pictures  # where screenshots go
        self._system = system  # abdoh.system, or a fake: theme, power, keys, windows, folders
        self.displays = displays  # abdoh.displays.Displays, or None (no monitor control)
        self.open_check: list[dict] | None = None  # see _already_open (story 193)
        # Abdoh's own window, by name ("hide yourself", "minimize Abdoh"): the daemon sets it, to
        # tell the window (show, hide, minimize, maximize, restore). None: no window.
        self.own_window: Callable[[str], None] | None = None
        self.now = now
        self._press_key = press_key
        self._lock = lock
        self._open_url = open_url
        self._start_app = start_app
        self._find_video = find_video
        self._opened: dict[str, float] = {}  # an app's name -> when Abdoh opened it
        # True (once) when Abdoh paused the music itself to hear you: it then stays paused
        self.paused_for_talk = lambda: False
        self.sleep = time.sleep

    def open_url(self, url: str) -> None:
        if not self._open_url(url):
            raise ActionError("I couldn't open that link.")

    def play_youtube(self, query: str) -> str:
        """Start the top YouTube video for a search. If none is found (or YouTube can't be
        reached), open the results page instead and say so. Returns what to say ("" = nothing)."""
        query = query.strip()
        if not query:
            raise ActionError("What should I play?")
        video = self._find_video(query)
        if video:
            log.info("Playing YouTube video %s for %r", video, query)
            self.open_url(youtube.watch_url(video))
            return ""
        self.open_url(youtube.search_url(query))
        return "Here are the YouTube results."

    def open_app(self, name: str, force: bool = False) -> str:
        """For Claude: only apps from the installed-app list."""
        if self._own(name, "show"):
            return ""
        if not force and self._already_open(name):
            return ""
        said = self.apps.open(name)
        self._opened[name.strip().lower()] = time.monotonic()
        return said

    def launch(self, target: str, force: bool = False) -> None:
        """For your own commands: an installed app by name (Store apps too), or a path or
        anything else Windows can start."""
        if self._own(target, "show"):
            return
        if not force and self._already_open(target):
            return
        if not Path(target).expanduser().exists() and self.apps.find(target):
            self.apps.open(target)
        else:
            self._start_app(target)

    def media(self, key: str) -> None:
        key = key.strip().lower()
        if key == "play_pause" and self.paused_for_talk():
            # The wake word paused it: "stop the music" would start it again. Kept paused.
            log.info("The music is already paused for the conversation: it stays paused")
            return
        self._press_key(key)

    def lock(self) -> None:
        self._lock()

    def timer(self, duration_text: str) -> str:
        """Start a timer; "add 5 minutes" (or "add 5 minutes to 1 hour") makes the running one
        longer, "cancel 10 minutes" cancels that one, "cancel all" every one."""
        longer = re.match(r"\s*add\b(.*?)(?:\bto\b(.*))?$", duration_text, re.I | re.S)
        if longer:
            which = parse_duration(longer[2] or "")
            return self.timers.longer(longer[1], which[1] if which else "")
        cancel = re.match(r"\s*(?:cancel|stop)\b(.*)", duration_text, re.I | re.S)
        if cancel is None:
            return self.timers.start(duration_text)
        length = parse_duration(cancel[1])
        return self.timers.cancel_one(length[1]) if length else self.timers.cancel_all()

    # ----- volume -----

    def _speaker(self):
        if self._audio is None:
            from abdoh import winaudio

            self._audio = winaudio
        try:
            return self._audio.speaker()
        except Exception as e:
            log.warning("Volume control isn't available: %s", e)
            raise ActionError("I can't reach the volume control here.") from e

    def volume(self) -> int:
        return self._speaker().volume()

    def set_volume(self, percent: float) -> int:
        """Set the speakers to exactly this volume (unmuting them if it's above zero)."""
        speaker = self._speaker()
        level = speaker.set_volume(percent)
        if level > 0 and speaker.muted():
            speaker.set_muted(False)
        return level

    def muted(self) -> bool:
        return self._speaker().muted()

    def set_muted(self, muted: bool) -> None:
        try:
            self._speaker().set_muted(muted)
        except ActionError:
            self._press_key("mute")  # the mute key at least toggles it

    # ----- each app's volume (the volume mixer) -----

    def _mixer(self):
        if self._audio is None:
            from abdoh import winaudio

            self._audio = winaudio
        return self._audio

    def find_app_audio(self, name: str) -> list:
        """The mixer's sessions for an app you named ("the browser", "Spotify"); [] if none.
        Abdoh's own sound only when you name Abdoh itself ("your volume")."""
        return find_sessions(name, self._mixer().app_sessions())

    def _app_sessions(self, name: str) -> list:
        found = self.find_app_audio(name)
        if not found:
            if means_abdoh(name):  # Windows lists it once Abdoh has said something
                raise ActionError(OWN_NOT_LISTED)
            raise ActionError(f"I can't find {name.strip()} in the volume mixer.")
        return found

    def app_volume(self, name: str) -> tuple[str, int]:
        """(the app's name, its volume 0 to 100)."""
        found = self._app_sessions(name)
        return app_label(found[0]), max(s.volume for s in found)

    def set_app_volume(self, name: str, percent: float) -> str:
        """Set an app's volume (0 to 100, unmuting it). Returns the app's name."""
        found = self._app_sessions(name)
        level = max(0, min(100, round(percent)))
        for session in found:
            self._mixer().set_session_volume(session.id, level, muted=False if level else None)
        return app_label(found[0])

    def change_app_volume(self, name: str, step: int) -> tuple[str, int]:
        """Turn an app up (step > 0) or down. Returns (its name, the new volume)."""
        label, now = self.app_volume(name)
        level = max(0, min(100, now + step))
        self.set_app_volume(name, level)
        return label, level

    def mute_app(self, name: str, muted: bool) -> str:
        found = self._app_sessions(name)
        if muted and all(s.pid == os.getpid() for s in found):
            raise ActionError(OWN_NO_MUTE)  # muted, Abdoh couldn't say anything anymore
        for session in found:
            self._mixer().set_session_volume(session.id, muted=muted)
        return app_label(found[0])

    def playing_apps(self) -> list[str]:
        """The apps making sound right now (not Abdoh itself, not Windows' system sounds)."""
        own = os.getpid()
        names = []
        for session in self._mixer().app_sessions():
            if session.playing and session.pid not in (0, own):
                label = app_label(session)
                if label not in names:
                    names.append(label)
        return names

    def others_sound(self) -> bool:
        """Something other than Abdoh is really heard right now."""
        mixer = self._mixer()
        own = {s.id for s in mixer.app_sessions() if s.pid in (0, os.getpid())}
        return bool(set(mixer.sounding_ids()) - own)

    # ----- screen, battery, keyboard, windows -----

    def _on_desk(self):
        if self._desk is None:
            from abdoh import desk

            self._desk = desk
        return self._desk

    def brightness(self) -> int:
        """The laptop screen's brightness, or the first monitor that can tell."""
        try:
            return self._on_desk().get_brightness()
        except ActionError:
            for display in self._external_screens():
                level = self.displays.brightness(display)
                if level is not None:
                    return level
            raise

    def set_brightness(self, percent: float, screen: str | None = None) -> int:
        """Every screen that's on and can change it (the laptop's own, and monitors that
        support DDC/CI), or just the one you named."""
        level = max(0, min(100, round(percent)))
        targets = self._screens_named(screen) if screen else None
        done = False
        problem = None
        if targets is None or any(d.internal for d in targets):
            try:
                level = self._on_desk().set_brightness(level)
                done = True
            except ActionError as e:
                problem = e
        for display in self._external_screens(targets):
            done = self.displays.set_brightness(display, level) or done
        if not done:
            raise problem or ActionError("That screen's brightness can't be changed from here.")
        return level

    def screen_brightness(self) -> dict:
        """Each screen's brightness that can be read: {"laptop" or monitor id: percent}."""
        levels = {}
        try:
            levels["laptop"] = self._on_desk().get_brightness()
        except ActionError:
            pass
        for display in self._external_screens():
            level = self.displays.brightness(display)
            if level is not None:
                levels[display.id] = level
        return levels

    def restore_brightness(self, levels: dict) -> None:
        """Put each screen back to the brightness `screen_brightness()` read."""
        if "laptop" in levels:
            try:
                self._on_desk().set_brightness(levels["laptop"])
            except ActionError:
                pass
        for display in self._external_screens():
            if display.id in levels:
                self.displays.set_brightness(display, levels[display.id])

    def restore_audio_output(self, output_id: str) -> None:
        if any(o.id == output_id for o in self.audio_outputs()):
            self._mixer().set_default_output(output_id)

    def _external_screens(self, among=None) -> list:
        if self.displays is None:
            return []
        displays = among if among is not None else self.displays.all()
        return [d for d in displays if d.active and not d.internal]

    def _screens_named(self, spoken: str) -> list:
        if self.displays is None:
            raise ActionError("I can't control the screens here.")
        found = self.displays.find(spoken)
        if not found:
            raise ActionError(f"I don't know which screen '{spoken.strip()}' is.")
        return found

    # ----- monitors on and off -----

    def screens(self, layout: str) -> str:
        """'all', 'only 2', '1 off', '3 on'. Returns which screens are on, to say."""
        if self.displays is None:
            raise ActionError("I can't control the screens here.")
        return self.displays.apply(layout)

    def screens_status(self) -> str:
        if self.displays is None:
            raise ActionError("I can't control the screens here.")
        return self.displays.describe()

    # ----- Windows settings, keys, windows, folders, clipboard -----

    def _on_system(self):
        if self._system is None:
            from abdoh import system

            self._system = system
        return self._system

    def audio_outputs(self) -> list:
        return self._mixer().outputs()

    def set_audio_output(self, spoken: str) -> str:
        """Send the sound to the speakers you named. Returns their name."""
        outputs = self.audio_outputs()
        chosen = find_output(spoken, outputs)
        if chosen is None:
            names = ", ".join(short_output_name(o.name) for o in outputs) or "none"
            raise ActionError(f"I can't tell which speakers you mean. You have: {names}.")
        if not chosen.default:
            self._mixer().set_default_output(chosen.id)
        return short_output_name(chosen.name)

    def dark_mode(self) -> bool:
        return self._on_system().dark_mode()

    def set_dark_mode(self, on: bool) -> None:
        self._on_system().set_dark_mode(on)

    def night_light(self) -> bool:
        return self._on_system().night_light()

    def set_night_light(self, on: bool) -> None:
        self._on_system().set_night_light(on)

    def power_mode(self) -> str:
        return self._on_system().power_mode()

    def set_power_mode(self, name: str) -> None:
        self._on_system().set_power_mode(name)

    def power(self, what: str) -> None:
        """'sleep', 'lock' or 'screens_off'."""
        what = what.strip().lower().replace(" ", "_")
        if what == "sleep":
            self._on_system().sleep()
        elif what == "lock":
            self.lock()
        elif what in ("screens_off", "screen_off", "monitors_off"):
            self._on_system().screens_off()
        else:
            raise ActionError("Power is one of sleep, lock or screens_off.")

    def shutdown(self, seconds: int, restart: bool = False) -> None:
        self._on_system().shutdown(seconds, restart)

    def cancel_shutdown(self) -> bool:
        return self._on_system().cancel_shutdown()

    def press_keys(self, keys: str) -> None:
        self._on_system().press_keys(keys)

    def close_app(self, name: str) -> int:
        if self._own(name, "hide"):  # closing Abdoh's window hides it in the tray
            return 1
        count = self._on_system().close_app(name)
        if not count:
            raise ActionError(f"{name.strip().capitalize()} isn't open.")
        return count

    def focus_app(self, name: str) -> str:
        if self._own(name, "show"):
            return "Abdoh"
        return self._on_system().focus_app(name)

    def size_app(self, name: str, action: str) -> None:
        """Minimize, maximize or restore a program's window by name; hide is Abdoh's own (to
        the tray), and minimizes the others."""
        if action not in SIZE_ACTIONS:
            raise ActionError(f"I don't know the window action {action}.")
        if self._own(name, action):
            return
        system = self._on_system()
        windows = system.app_windows(name)
        if not windows:
            raise ActionError(f"{name.strip().capitalize()} isn't open.")
        system.size_window(windows[0][0], "minimize" if action == "hide" else action)

    # ----- Abdoh's own window -----

    def is_abdoh(self, name: str | None) -> bool:
        words = " ".join(str(name or "").lower().replace("'", "").split())
        words = re.sub(r"^(?:the|my) ", "", words)
        return words in OWN_NAMES

    def _own(self, name: str | None, action: str) -> bool:
        """Abdoh's own window, when that's the one named: tell it. False for any other app."""
        if self.own_window is None or not self.is_abdoh(name):
            return False
        log.info("Abdoh's own window: %s", action)
        self.own_window(action)
        return True

    # ----- an app that's already open (story 193) -----
    # While the router answers a request, `open_check` is a list: an app asked to open that
    # already has a window isn't opened again; it goes in the list, and Abdoh asks what to do.

    def _already_open(self, target: str) -> bool:
        if self.open_check is None:
            return False
        name = Path(target).stem if ("\\" in target or "/" in target) else target
        try:
            where = self.where_open(name)
        except Exception:  # can't tell: open it as asked
            log.debug("Couldn't tell if %s is open", name, exc_info=True)
            return False
        if not where:
            return False
        log.info("%s is already open (%s): asking first", name, where)
        self.open_check.append({"name": name.strip(), "where": where})
        return True

    def where_open(self, name: str) -> str:
        """Where a program's windows are ("on screen 2, maximized", "minimized", "on screens
        1 and 2, 2 windows"), or "" when it has none. Its program, not window titles: a tab
        called Notion isn't Notion."""
        system = self._on_system()
        windows = system.app_windows(name, titles=False)
        if not windows:
            return ""
        states = [system.window_state(h) for h, _, _ in windows]
        shown = [
            h for (h, _, _), state in zip(windows, states, strict=True) if state != "minimized"
        ]
        parts = []
        on = [d for d in self.displays.all() if d.active and d.rect] if self.displays else []
        if shown and on:
            screens = {}
            for h in shown:
                display = display_at(system.window_rect(h), on)
                screens[display.number] = display
            parts.append("on " + self.displays.numbers(list(screens.values())))
        if len(windows) > 1:
            parts.append(f"{len(windows)} windows")
        elif states[0]:
            parts.append(states[0])
        if not shown and len(windows) > 1:
            parts.append("all minimized")
        return ", ".join(parts) or "open"

    def _window_soon(self, system, app: str) -> list:
        """An app that isn't open yet: it was just opened (open_app comes a moment before), or
        it's opened now. Its window, once it shows (and has started: the Camera's picture is
        black at first); [] if it never does."""
        key = app.strip().lower()
        opened = self._opened.get(key)
        if opened is None or time.monotonic() - opened > WINDOW_WAIT_SECONDS * 2:
            if not self.apps.find(app):
                return []
            log.info("%s isn't open: opening it first", app.strip())
            self.apps.open(app)
            opened = self._opened[key] = time.monotonic()
        windows = []
        for _ in range(int(WINDOW_WAIT_SECONDS / 0.25)):
            if windows or time.monotonic() - opened >= WINDOW_WAIT_SECONDS:
                break
            self.sleep(0.25)
            windows = system.app_windows(app, own=True)
        settle = SETTLE_SECONDS - (time.monotonic() - opened)
        if windows and settle > 0:
            self.sleep(settle)
        return windows

    def is_open(self, name: str) -> bool:
        if self.own_window is not None and self.is_abdoh(name):
            return True  # in the tray too
        return bool(self._on_system().app_windows(name))

    def move_window(self, app: str | None, screen: str, how: str = "maximized") -> str:
        """Put a program's window (Abdoh's too), or the one in front, on a screen. Returns the
        screen."""
        system = self._on_system()
        if app:
            windows = system.app_windows("Abdoh" if self.is_abdoh(app) else app, own=True)
            if not windows and self._own(app, "show"):  # in the tray: up first
                for _ in range(20):
                    time.sleep(0.1)
                    windows = system.app_windows("Abdoh", own=True)
                    if windows:
                        break
            if not windows and not self.is_abdoh(app):
                windows = self._window_soon(system, app)
            if not windows:
                raise ActionError(f"{app.strip().capitalize()} isn't open.")
            handle = windows[0][0]
        else:
            handle = system.front_window_handle()
            if handle is None:
                raise ActionError("There's no window in front.")
        if self.displays is None:
            raise ActionError("I can't control the screens here.")
        on = [d for d in self.displays.all() if d.active and d.rect]
        current = display_at(system.window_rect(handle), on)
        spoken = screen.lower().strip()
        if spoken in ("current", "this", "this screen", "same screen"):
            target = current
        elif spoken in ("other", "next", "other screen", "next screen", "another screen"):
            if len(on) < 2:
                raise ActionError("Only one screen is on.")
            target = on[(on.index(current) + 1) % len(on)] if current in on else on[0]
        else:
            named = [d for d in self._screens_named(screen) if d.active]
            if not named:
                raise ActionError("That screen is off.")
            target = named[0]
        system.move_window(handle, target.rect, how)
        return self.displays.numbers([target])

    def screen_in_front(self):
        """The screen with the window you're working in (the primary one if none)."""
        if self.displays is None:
            raise ActionError("I can't control the screens here.")
        from abdoh.claude.screen import front_window

        on = [d for d in self.displays.all() if d.active and d.rect]
        if not on:
            raise ActionError("I can't see any screens.")
        window = front_window()
        if window.rect is None:
            return next((d for d in on if d.primary), on[0])
        left, top, right, bottom = window.rect
        return display_at((left, top, right - left, bottom - top), on)

    def open_folder(self, name: str) -> None:
        system = self._on_system()
        system.open_path(system.folder(name))

    def open_newest(self, name: str) -> str:
        """Open the newest file in a folder ("downloads"). Returns its name."""
        system = self._on_system()
        newest = system.newest_file(system.folder(name))
        if newest is None:
            raise ActionError(f"Your {name} folder is empty.")
        system.open_path(newest)
        return newest.name

    def clipboard(self) -> str:
        return self._on_system().get_clipboard()

    def set_clipboard(self, text: str) -> None:
        self._on_system().set_clipboard(text)

    def battery(self) -> tuple[int, bool] | None:
        return self._on_desk().battery()

    def type_text(self, text: str) -> None:
        """Type into whatever app is in front."""
        self._on_desk().type_text(text)

    def window(self, action: str) -> None:
        self._on_desk().window(action)

    def screenshot(self) -> Path:
        folder = self._pictures or Path.home() / "Pictures" / "Screenshots"
        return self._on_desk().save_screenshot(folder)

    # ----- notes and reminders -----

    @property
    def notes(self):
        if self._notes is None:
            raise ActionError("Notes aren't available here.")
        return self._notes

    @property
    def reminders(self):
        if self._reminders is None:
            raise ActionError("Reminders aren't available here.")
        return self._reminders

    def open_notes(self) -> None:
        from abdoh.commands.actions import open_in_editor

        path = self.notes.path
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        open_in_editor(path)

    def remind(self, when_and_what: str) -> str:
        """For Claude: "20 minutes | call mom" or "17:30 | leave". Returns how to say when.
        "cancel | call mom" cancels that reminder, "cancel | all" every one."""
        from abdoh.local_skills import REPEATED, parse_reminder

        when_text, _, what = when_and_what.partition("|")
        when_text, what = when_text.strip(" .,").lower(), what.strip(" .,")
        if not what:
            raise ActionError("What should I remind you of?")
        if when_text in ("cancel", "delete", "stop"):
            return self._cancel_reminder(what)
        if REPEATED.search(when_text):
            raise ActionError("A reminder rings once. Ask me for a routine if it should repeat.")
        if not re.match(r"(?:in|at|on|after|today|tomorrow|tonight|this|next)\b", when_text):
            when_text = ("in " if parse_duration(when_text, only=True) else "at ") + when_text
        parsed = parse_reminder(f"{when_text}, to ring", self.now())  # only the time is read
        if parsed is None:
            raise ActionError("I didn't catch when to remind you.")
        when, _, said = parsed
        self.reminders.add(when, what)
        return said

    def rang(self, within: float) -> dict | None:
        """What rang last, if that was less than `within` seconds ago: {kind, text, at}."""
        both = [getattr(source, "last", None) for source in (self.timers, self._reminders)]
        last = max((r for r in both if r), key=lambda r: r["at"], default=None)
        return last if last and self.now().timestamp() - last["at"] < within else None

    def _cancel_reminder(self, what: str) -> str:
        if what.lower() in ("all", "all of them", "every one"):
            return f"{self.reminders.cancel_all()} reminders cancelled"
        found = self.reminders.matching(set(normalize(what).split()))
        if not found:
            raise ActionError(f"There's no reminder about {what}.")
        texts = sorted({item["text"] for item in found})
        if len(texts) > 1:
            raise ActionError(f"More than one reminder fits: {'; '.join(texts)}.")
        self.reminders.cancel(found[0]["id"])
        return f"{texts[0]}: cancelled"


# ----- naming the apps in the volume mixer -----

BROWSERS = ("chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "arc", "browser")
# What you might call an app -> the programs it means.
APP_ALIASES = {
    "browser": BROWSERS,
    "web browser": BROWSERS,
    "internet": BROWSERS,
    "youtube": BROWSERS,
    "netflix": (*BROWSERS, "netflix"),
    "video": BROWSERS,
    "edge": ("msedge",),
    "microsoft edge": ("msedge",),
    "google chrome": ("chrome",),
    "teams": ("ms-teams", "teams"),
    "music": ("spotify", "music.ui", "applemusic", "itunes"),
}
NICE_NAMES = {"msedge": "Edge", "ms-teams": "Teams", "music.ui": "Media Player"}
_FILLER_WORDS = re.compile(r"^(?:the|my) |(?: app| application| volume| sound| audio| tab)+$")
# Abdoh itself (what's left of "your volume", "Abdoh's sound", "yourself" ...): its own slider,
# which no other name ever reaches ("turn the browser down" never turns Abdoh down).
ABDOH_NAMES = frozenset(
    {
        "abdoh", "abdo", "abdou", "abdu", "krekos", "xanthos",  # its names, as heard
        "you", "your", "yourself", "your own", "your voice", "your own voice", "voice",
        "assistant", "the assistant",
    }
)  # fmt: skip
OWN_NOT_LISTED = (
    "My own sound isn't in the volume mixer yet: Windows lists it once I've said something."
)
OWN_NO_MUTE = "If I mute myself I can't talk at all: turn voice replies off instead."


def means_abdoh(name: str) -> bool:
    """The name you gave is Abdoh itself ("your volume", "Abdoh's sound", "yourself")."""
    wanted = re.sub(r"'s\b", "", " ".join(str(name).lower().split()))
    wanted = _FILLER_WORDS.sub("", _FILLER_WORDS.sub("", wanted)).strip()
    return wanted in ABDOH_NAMES


def app_label(session) -> str:
    """A name to say for a mixer session: "Brave", "Spotify", "WhatsApp"."""
    if session.pid == os.getpid():
        return "Abdoh"  # (run from source, its program is Python)
    program = session.program or ""
    if program.lower() in NICE_NAMES:
        return NICE_NAMES[program.lower()]
    name = session.name if session.name and not session.name.startswith("@") else program
    name = name.split(".")[0] or "Windows sounds"
    return name[:1].upper() + name[1:]


def find_sessions(name: str, sessions) -> list:
    """The sessions an app's spoken name means: by alias ("browser"), program or mixer name;
    a close spelling if nothing matches exactly. Abdoh's own only when you name Abdoh itself."""
    wanted = _FILLER_WORDS.sub("", " ".join(name.lower().split()))
    wanted = _FILLER_WORDS.sub("", wanted).strip()
    if not wanted:
        return []
    own = os.getpid()
    if means_abdoh(name):
        return [s for s in sessions if s.pid == own]
    candidates = [s for s in sessions if s.pid not in (0, own)]
    programs = APP_ALIASES.get(wanted, ())
    squeezed = wanted.replace(" ", "")

    def exact(s) -> bool:
        program = (s.program or "").lower()
        label = app_label(s).lower()
        return (
            program in programs
            or squeezed in (program, label.replace(" ", ""))
            or (len(squeezed) >= 4 and (squeezed in program or squeezed in label.replace(" ", "")))
        )

    found = [s for s in candidates if exact(s)]
    if found or len(squeezed) < 4:
        return found
    return [s for s in candidates if fuzz.ratio(squeezed, (s.program or "").lower()) >= 80]


# ----- naming speakers -----

_HEADPHONE_WORDS = ("headphone", "headset", "earphone", "airpods", "buds", "earbuds")


def short_output_name(name: str) -> str:
    """'Speakers (Realtek(R) Audio)' -> 'Speakers'; 'C34H89x (NVIDIA ...)' -> 'C34H89x'."""
    return name.split(" (")[0].strip() or name


def find_output(spoken: str, outputs) -> object | None:
    """The speakers you named: "headphones", "the speakers", "the monitor", a name."""
    wanted = re.sub(r"^(?:the|my) |(?: speakers?| output| audio)$", "", spoken.lower().strip())
    if not outputs or not wanted:
        return None
    names = [(o, o.name.lower()) for o in outputs]
    if any(w in wanted for w in ("headphone", "headset", "earphone", "airpod", "bud")):
        hits = [o for o, n in names if any(w in n for w in _HEADPHONE_WORDS)]
        return hits[0] if len(hits) == 1 else None
    if wanted in ("speaker", "speakers", "laptop", "computer", "pc", "built in"):
        hits = [o for o, n in names if n.startswith("speakers")]
        return hits[0] if len(hits) == 1 else None
    if wanted in ("monitor", "screen", "display", "tv", "hdmi", "big screen"):
        hits = [
            o for o, n in names
            if not n.startswith("speakers") and not any(w in n for w in _HEADPHONE_WORDS)
        ]  # fmt: skip
        return hits[0] if len(hits) == 1 else None
    hits = [o for o, n in names if wanted.replace(" ", "") in n.replace(" ", "")]
    if len(hits) == 1:
        return hits[0]
    scored = sorted(((fuzz.partial_ratio(wanted, n), o) for o, n in names), key=lambda s: -s[0])
    if scored and scored[0][0] >= 80 and (len(scored) == 1 or scored[1][0] < scored[0][0]):
        return scored[0][1]
    return None


def display_at(rect: tuple[int, int, int, int], displays: list):
    """The display holding the middle of a window (left, top, width, height); the nearest one
    if none does."""
    left, top, width, height = rect
    x, y = left + width // 2, top + height // 2

    def distance(d) -> int:
        dl, dt, dw, dh = d.rect
        dx = max(dl - x, 0, x - (dl + dw - 1))
        dy = max(dt - y, 0, y - (dt + dh - 1))
        return dx * dx + dy * dy

    return min(displays, key=distance)
