"""Abdoh's hands: the mouse and keyboard, driven the way a person would (ABDOH_EPIC_21.md).

Windows' SendInput: a click goes to the exact pixel (the cursor is put there in the screens' own
pixels, per-monitor DPI-aware, so every monitor and scaling lands right), text is typed as
Unicode characters (any language, whatever the keyboard layout), and keys are pressed as the
keyboard would (ctrl+s, win+r, alt+tab).

`user_moved()` tells whether the user touched the mouse or keyboard since Abdoh's last input:
Windows keeps the time of the last input of any kind, and Abdoh knows when it sent its own, so
anything later is yours. That is how your mouse always wins (story 273), with no hook that could
slow your mouse down.

Tests use FakeHands: the same calls, kept in a list.
"""

from __future__ import annotations

import logging
import sys
import time

from abdoh_core.text import whole

log = logging.getLogger(__name__)

# Keys by name, as the AI writes them (key ctrl+s, key tab tab enter), and their virtual codes.
MODIFIERS = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
    "cmd": 0x5B, "super": 0x5B,
}  # fmt: skip
NAMED = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdn": 0x22, "up": 0x26, "down": 0x28,
    "left": 0x25, "right": 0x27, "capslock": 0x14, "printscreen": 0x2C, "menu": 0x5D,
    "apps": 0x5D, "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
}  # fmt: skip
EXTENDED = {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B, 0x5C, 0x5D, 0x2C}
WHEEL = 120  # one notch of the mouse wheel
SLACK_MS = 120  # input this soon after Abdoh's own is still Abdoh's
CURSOR_DRIFT = 22  # px: mouse moved farther than this from where Abdoh put it means you moved it
CHAR_DELAY = 0.008  # s between typed characters: keeps Win11 Notepad / WinUI 3 from dropping text
TYPE_BATCH = 8  # chars per SendInput batch for browsers, editors, and terminals
BATCH_DELAY = 0.002  # s between fast-app batches (yields to message loop & checks stop_event)
FAST_TYPE_PROGRAMS = frozenset(
    {
        "chrome",
        "msedge",
        "firefox",
        "brave",
        "opera",
        "vivaldi",
        "arc",
        "helium",
        "code",
        "cursor",
        "windsurf",
        "antigravity",
        "windowsterminal",
        "wt",
        "powershell",
        "pwsh",
        "cmd",
        "wezterm-gui",
        "alacritty",
    }
)
DRAG_STEPS = 12


class HandsError(Exception):
    pass


def known_key(name: str) -> bool:
    """A key the AI may press: a name above, or one character (a, 7, /)."""
    name = name.lower()
    return name in MODIFIERS or name in NAMED or len(name) == 1


class FakeHands:
    """For tests: what was done, in order."""

    def __init__(self):
        self.done: list[tuple] = []
        self.user = False
        self.escape = False

    def click(self, x, y, button="left", count=1):
        self.done.append(("click", round(x), round(y), button, count))

    def move(self, x, y):
        self.done.append(("move", round(x), round(y)))

    def drag(self, start, end, stop=None):
        self.done.append(("drag", tuple(map(round, start)), tuple(map(round, end))))

    def scroll(self, x, y, notches, horizontal=False):
        where = None if x is None or y is None else (round(x), round(y))
        self.done.append(("scroll", where, notches, horizontal))

    def type(self, text, stop=None, *, fast: bool = False):
        self.done.append(("type", text))

    def keys(self, combo):
        self.done.append(("keys", tuple(combo)))

    def begin(self):
        self.user = False

    def user_moved(self) -> bool:
        return self.user

    def escape_pressed(self) -> bool:
        return self.escape


class Win32Hands:
    """The real mouse and keyboard (Windows)."""

    def __init__(self):
        if sys.platform != "win32":
            raise HandsError("Abdoh can use the mouse and keyboard only on Windows.")
        self._api = _api()
        self._sent = self._api.tick()
        self._pos = self._api.cursor()

    # ----- the mouse -----

    def move(self, x: float, y: float) -> None:
        self._move(round(x), round(y))
        self._mark(moved_mouse=True)

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        down, up = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[button]
        self._move(round(x), round(y))
        time.sleep(0.012)  # the app sees the pointer arrive (hover) before the press
        self._api.send([self._api.mouse(0, 0, flags) for _ in range(count) for flags in (down, up)])
        self._mark(moved_mouse=True)

    def drag(self, start: tuple[float, float], end: tuple[float, float], stop=None) -> None:
        (x0, y0), (x1, y1) = start, end
        self._move(round(x0), round(y0))
        time.sleep(0.02)
        self._api.send([self._api.mouse(0, 0, 0x2)])
        try:
            for i in range(1, DRAG_STEPS + 1):  # a few steps: apps notice a drag, not a jump
                if stop is not None and stop.is_set():
                    break
                t = i / DRAG_STEPS
                self._move(round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t))
                time.sleep(0.012)
        finally:
            try:
                self._api.send([self._api.mouse(0, 0, 0x4)])
            except Exception:
                log.debug("Couldn't release mouse button after drag", exc_info=True)
            self._mark(moved_mouse=True)

    def scroll(self, x: float | None, y: float | None, notches: int, horizontal=False) -> None:
        moved = x is not None and y is not None
        if moved:
            self._move(round(x), round(y))
            time.sleep(0.01)
        flags = 0x1000 if horizontal else 0x800
        # Win32 MOUSEEVENTF_WHEEL: +120 scrolls up, -120 scrolls down; HWHEEL: +120 scrolls right.
        delta = notches * WHEEL if horizontal else -notches * WHEEL
        self._api.send([self._api.mouse(0, 0, flags, delta & 0xFFFFFFFF)])
        self._mark(moved_mouse=moved)

    def _move(self, x: int, y: int) -> None:
        self._api.move(x, y)

    # ----- the keyboard -----

    def type(self, text: str, stop=None, *, fast: bool = False) -> None:
        chars = [ch for ch in whole(text) if ch != "\r"]
        if fast and len(chars) > 1:
            # Browsers, terminals, and code editors handle small SendInput batches cleanly,
            # cutting long typing bursts (e.g. 240 chars) from ~2.2 s down to <0.1 s while still
            # checking stop_event every batch.
            for start in range(0, len(chars), TYPE_BATCH):
                if stop is not None and stop.is_set():
                    break
                events = []
                for ch in chars[start : start + TYPE_BATCH]:
                    if ch == "\n":
                        events.extend(self._api.press(0x0D))
                    elif ch == "\t":
                        events.extend(self._api.press(0x09))
                    else:
                        events.extend(self._api.unicode(ch))
                self._api.send(events)
                if start + TYPE_BATCH < len(chars):
                    time.sleep(BATCH_DELAY)
            self._mark(moved_mouse=False)
            return
        # Send one character at a time with a brief pause: modern Windows 11 WinUI 3 controls
        # (like Notepad with live spellcheck/autocorrect) drop or garble batched KEYEVENTF_UNICODE
        # bursts when 40+ characters arrive in a single SendInput call.
        for i, ch in enumerate(chars):
            if stop is not None and stop.is_set():
                break
            if ch == "\n":
                events = self._api.press(0x0D)
            elif ch == "\t":
                events = self._api.press(0x09)
            else:
                events = self._api.unicode(ch)
            self._api.send(events)
            if i + 1 < len(chars):
                time.sleep(CHAR_DELAY)
        self._mark(moved_mouse=False)

    def keys(self, combo: list[str]) -> None:
        """One combination: ctrl+shift+s is ["ctrl", "shift", "s"]."""
        held, last = [], combo[-1]
        for name in combo[:-1]:
            held.append(MODIFIERS.get(name.lower()) or NAMED.get(name.lower()) or 0)
        vk, shift = self._api.vk(last)
        if vk is None:
            if held:
                raise HandsError(f"Key {last!r} isn't available with modifiers on this layout")
            self.type(last)
            return
        if shift and 0x10 not in held:
            held.append(0x10)
        events = [self._api.key(v, up=False) for v in held if v]
        events += self._api.press(vk)
        events += [self._api.key(v, up=True) for v in reversed(held) if v]
        self._api.send(events)
        self._mark(moved_mouse=False)

    # ----- who's touching what -----

    def begin(self) -> None:
        """A session starts: only input after now counts as yours."""
        self._mark(moved_mouse=True)

    def user_moved(self) -> bool:
        if self._pos is not None:
            now = self._api.cursor()
            if now is not None and (
                abs(now[0] - self._pos[0]) > CURSOR_DRIFT
                or abs(now[1] - self._pos[1]) > CURSOR_DRIFT
            ):
                return True
        last = self._api.last_input()
        elapsed = (last - self._sent) & 0xFFFFFFFF
        return elapsed < 0x7FFFFFFF and elapsed > SLACK_MS

    def escape_pressed(self) -> bool:
        return self._api.escape_pressed()

    def _mark(self, moved_mouse: bool = True) -> None:
        self._sent = self._api.tick()
        if moved_mouse:
            self._pos = self._api.cursor()


def _api():
    """SendInput and friends, through ctypes (Windows)."""
    import ctypes
    from ctypes import wintypes

    from abdoh.claude.screen import per_monitor_dpi

    ulong_ptr = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ulong_ptr)]  # fmt: skip

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ulong_ptr)]  # fmt: skip

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                    ("wParamH", wintypes.WORD)]  # fmt: skip

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    user32.VkKeyScanW.restype = ctypes.c_short
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT
    kernel32.GetTickCount.restype = wintypes.DWORD

    class Api:
        def send(self, events):
            if not events:
                return
            array = (INPUT * len(events))(*events)
            sent = user32.SendInput(len(events), array, ctypes.sizeof(INPUT))
            if sent != len(events):
                if sent == 0:
                    raise HandsError(
                        "Windows blocked input here (the window may be running as administrator)"
                    )
                raise HandsError(f"Windows took {sent} of {len(events)} inputs")

        def mouse(self, dx, dy, flags, data=0):
            event = INPUT(type=0)
            event.mi = MOUSEINPUT(dx, dy, data, flags, 0, 0)
            return event

        def key(self, vk, up=False):
            flags = (0x2 if up else 0) | (0x1 if vk in EXTENDED else 0)
            event = INPUT(type=1)
            event.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0)
            return event

        def press(self, vk):
            return [self.key(vk), self.key(vk, up=True)]

        def unicode(self, ch):
            out = []
            data = ch.encode("utf-16-le")
            for at in range(0, len(data), 2):  # a surrogate pair is two units
                unit = int.from_bytes(data[at : at + 2], "little")
                for up in (0, 0x2):
                    event = INPUT(type=1)
                    event.ki = KEYBDINPUT(0, unit, 0x4 | up, 0, 0)
                    out.append(event)
            return out

        def vk(self, name):
            """(virtual key, needs shift) for a key's name or one character."""
            lower = name.lower()
            if lower in NAMED:
                return NAMED[lower], False
            if lower in MODIFIERS:
                return MODIFIERS[lower], False
            if len(name) == 1:
                found = user32.VkKeyScanW(lower if name.isalpha() else name)
                if found != -1 and not found & 0x600:  # with AltGr (@ on a German keyboard):
                    return found & 0xFF, bool(found & 0x100)
                # ... typed as a character. A layout without Latin letters (Arabic): ASCII
                # letters and digits still have fixed VKs.
                if name.isascii() and name.isalnum():
                    return ord(name.upper()), False
                return None, False
            raise HandsError(f"Unknown key: {name}")

        def move(self, x, y):
            with per_monitor_dpi():  # the screens' own pixels, whatever their scaling
                left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
                width = max(2, user32.GetSystemMetrics(78))
                height = max(2, user32.GetSystemMetrics(79))
                nx = round((x - left) * 65535 / (width - 1))
                ny = round((y - top) * 65535 / (height - 1))
                self.send([self.mouse(nx, ny, 0x1 | 0x8000 | 0x4000)])  # move, absolute, desk
                user32.SetCursorPos(int(x), int(y))  # to the exact pixel
                # Cross-DPI monitor jumps on Windows can clamp on the first SetCursorPos; retry.
                pos = self.cursor()
                if pos is not None and (abs(pos[0] - int(x)) > 2 or abs(pos[1] - int(y)) > 2):
                    user32.SetCursorPos(int(x), int(y))

        def cursor(self):
            point = wintypes.POINT()
            with per_monitor_dpi():
                if not user32.GetCursorPos(ctypes.byref(point)):
                    return None
            return point.x, point.y

        def escape_pressed(self):
            return bool(user32.GetAsyncKeyState(0x1B) & 0x8000)

        def tick(self):
            return kernel32.GetTickCount()

        def last_input(self):
            info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
            if not user32.GetLastInputInfo(ctypes.byref(info)):
                return self.tick() - 10_000
            return info.dwTime

    return Api()
