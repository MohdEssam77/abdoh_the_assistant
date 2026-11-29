"""The phone as the computer's remote control (ABDOH_EPIC_12.md story 160).

In the live view (live.py), with **Control** on, the phone's taps, drags and scrolls land on
that screen, and what's typed on its keyboard is typed on the computer. The phone sends where,
as fractions of the screen's frame (0 to 1); they become that monitor's real pixels.

Safety: only a paired phone, only with Permissions → "The phone may use the mouse and keyboard"
(`phone_control`, off by default), only on a screen the phone is watching live, and only known
inputs with checked values. While a phone has control, the computer shows a banner ("Your phone
is using this computer", with Stop); Stop there ends it until the phone turns Control on again.
"""

import logging
import math
import threading
import time
from collections.abc import Callable

from abdoh.commands.actions import ActionError
from abdoh.phone.hub import PhoneError

log = logging.getLogger(__name__)

KINDS = ("start", "end", "tap", "double", "right", "down", "move", "up", "scroll", "text", "key")
POINTED = ("tap", "double", "right", "down", "move", "up", "scroll")
# The keys the phone's keyboard lacks (system.press_keys names them so).
KEYS = ("enter", "backspace", "delete", "esc", "tab", "up", "down", "left", "right", "win",
        "ctrl+c", "ctrl+v", "ctrl+z", "ctrl+a", "alt+tab")  # fmt: skip
MAX_TEXT = 4000
MAX_SCROLL = 30.0  # notches at once
IDLE_SECONDS = 60.0  # no input this long: control ends (the banner goes)
OFF = ("The phone may not use the mouse and keyboard. To allow it, on the computer: Settings → "
       "Permissions → The phone may use the mouse and keyboard.")  # fmt: skip
NOT_WATCHING = "That screen isn't open live on this phone any more. Open it again."
STOPPED = "Someone at the computer stopped it. Turn Control on again to go on."
BUSY = "Another phone is using the computer right now."


class PhoneRefused(PhoneError):
    """Not allowed (the permission, or Stop on the computer): 403."""


def _fraction(value) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PhoneError("That point isn't on the screen.")
    value = float(value)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise PhoneError("That point isn't on the screen.")
    return value


def _notches(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise PhoneError("That scroll isn't readable.")
    return max(-MAX_SCROLL, min(MAX_SCROLL, float(value)))


def to_pixels(monitor: dict, x: float, y: float) -> tuple[int, int]:
    """A point given as fractions of a monitor's picture -> that point on the desktop (mss's
    monitor: left, top, width, height; left and top can be negative)."""
    px = monitor["left"] + min(monitor["width"] - 1, max(0, math.floor(x * monitor["width"])))
    py = monitor["top"] + min(monitor["height"] - 1, max(0, math.floor(y * monitor["height"])))
    return px, py


class Remote:
    def __init__(
        self,
        live,
        bus,
        allowed: Callable[[], bool],
        mouse=None,
        type_text: Callable[[str], None] | None = None,
        press_keys: Callable[[str], None] | None = None,
        clock=time.monotonic,
        start_timer=threading.Timer,
    ):
        self.live = live  # live.LiveScreen: which screens the phone watches, and the next frame
        self.bus = bus
        self._allowed = allowed  # the permission, as the settings say now
        self._mouse = mouse
        self._type = type_text
        self._press = press_keys
        self._clock = clock
        self._start_timer = start_timer
        self._lock = threading.Lock()
        self._phone: dict | None = None  # the phone in control: {id, name}
        self._last = 0.0  # its last input (clock)
        self._held = False  # the left button is down (a drag)
        self._stopped: set[str] = set()  # phones stopped at the computer
        self._watch = None  # the timer that ends control after IDLE_SECONDS

    @property
    def phone(self) -> dict | None:
        return self._phone

    def allowed(self) -> bool:
        return bool(self._allowed())

    # ----- from the phone -----

    def handle(self, phone: dict, data: dict) -> dict:
        """One input from the phone ({kind, screen, x, y, down, right, text, key}). Raises
        PhoneError (PhoneRefused: not allowed)."""
        kind = str(data.get("kind") or "")
        if kind not in KINDS:
            raise PhoneError("The computer doesn't know that input.")
        if kind == "end":
            self._end(phone["id"])
            return {"ok": True}
        if not self._allowed():
            self._end()
            raise PhoneRefused(OFF)
        with self._lock:
            other = self._phone
        if other is not None and other["id"] != phone["id"]:
            if not self._idle():
                raise PhoneRefused(BUSY)
            self._end()  # the other went quiet (mid-drag, maybe): its control ends first
        if kind == "start":
            with self._lock:
                self._stopped.discard(phone["id"])
            self._begin(phone)
            return {"ok": True}
        if phone["id"] in self._stopped:
            raise PhoneRefused(STOPPED)
        try:
            if kind in POINTED:
                self._point(kind, data)
            elif kind == "text":
                text = data.get("text")
                if not isinstance(text, str) or not text:
                    raise PhoneError("There's nothing to type.")
                if len(text) > MAX_TEXT:
                    raise PhoneError(f"That's too much to type at once ({MAX_TEXT} at most).")
                self._typer()(text)
            else:  # a key
                key = str(data.get("key") or "")
                if key not in KEYS:
                    raise PhoneError("The computer doesn't know that key.")
                self._keys()(key)
        except ActionError as e:
            raise PhoneError(str(e)) from e
        self._begin(phone)
        self._fresh_frame()
        return {"ok": True}

    def _point(self, kind: str, data: dict) -> None:
        screen = self._watched(str(data.get("screen") or ""))
        x, y = to_pixels(screen.monitor, _fraction(data.get("x")), _fraction(data.get("y")))
        down, right = _notches(data.get("down")), _notches(data.get("right"))  # checked first
        mouse = self._pointer()
        mouse.move(x, y)
        if kind == "tap":
            mouse.click("left")
        elif kind == "double":
            mouse.click("left", 2)
        elif kind == "right":
            mouse.click("right")
        elif kind == "down":
            mouse.press("left")
            self._held = True
        elif kind == "up":
            mouse.release("left")
            self._held = False
        elif kind == "scroll":
            mouse.scroll(down, right)

    def _watched(self, screen_id: str):
        """The screen with this id, if the phone watches it live right now."""
        found = self.live.watched(screen_id) if self.live is not None else None
        if found is None:
            raise PhoneError(NOT_WATCHING)
        return found

    def _fresh_frame(self) -> None:
        if self.live is not None:
            self.live.nudge()  # what the input did shows at once

    # ----- in control, or not -----

    def _begin(self, phone: dict) -> None:
        with self._lock:
            self._last = self._clock()
            new = self._phone is None or self._phone["id"] != phone["id"]
            self._phone = {"id": phone["id"], "name": str(phone.get("name") or "Your phone")}
            name = self._phone["name"]
        if new:
            log.info("A phone is using the mouse and keyboard (%s)", name)
            self.bus.emit("remote_control", {"on": True, "phone": name})
            self._arm()

    def _idle(self) -> bool:
        return self._clock() - self._last >= IDLE_SECONDS

    def _arm(self) -> None:
        if self._watch is not None:
            self._watch.cancel()  # one watch at a time
        timer = self._start_timer(IDLE_SECONDS / 4, self.check_idle)
        timer.daemon = True
        self._watch = timer
        timer.start()

    def check_idle(self) -> None:
        """Every so often while a phone has control: no input for IDLE_SECONDS ends it."""
        with self._lock:
            if self._phone is None:
                return
        if self._idle():
            log.info("The phone stopped using the mouse and keyboard (nothing for a minute)")
            self._end()
        else:
            self._arm()

    def _end(self, phone_id: str = "") -> None:
        with self._lock:
            current = self._phone
            if current is None or (phone_id and current["id"] != phone_id):
                return
            self._phone = None
            held, self._held = self._held, False
            watch, self._watch = self._watch, None
        if watch is not None:
            watch.cancel()
        if held:  # a drag that never ended (the phone lost its network): let go
            try:
                self._pointer().release("left")
            except Exception:
                log.debug("Couldn't let go of the mouse button", exc_info=True)
        self.bus.emit("remote_control", {"on": False, "phone": current["name"]})
        log.info("The phone no longer uses the mouse and keyboard")

    def forget(self, phone_id: str) -> None:
        """That phone was unpaired: its control ends now."""
        self._end(phone_id)

    def stop(self, why: str = STOPPED) -> None:
        """Stop at the computer: control ends, and the phone must turn it on again (`why`:
        what the phone says)."""
        with self._lock:
            current = self._phone
            if current is not None:
                self._stopped.add(current["id"])
        if current is None:
            return
        self._end()
        self.bus.emit("phone_remote", {"on": False, "for": current["id"], "text": why})

    # ----- the real mouse and keyboard, made when first needed -----

    def _pointer(self):
        if self._mouse is None:
            from abdoh.mouse import Mouse

            self._mouse = Mouse()
        return self._mouse

    def _typer(self) -> Callable[[str], None]:
        if self._type is None:
            from abdoh.desk import type_text

            self._type = type_text
        return self._type

    def _keys(self) -> Callable[[str], None]:
        if self._press is None:
            from abdoh.system import press_keys

            self._press = press_keys
        return self._press
