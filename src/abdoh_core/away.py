"""Is the owner at the computer?

Away: no keyboard or mouse for five minutes, or the computer locked.
Windows only: GetLastInputInfo for the last input, and the input desktop for the lock (it
can't be switched to while the lock screen shows). Elsewhere the owner is always there.
"""

import ctypes
import logging
import sys
from collections.abc import Callable

log = logging.getLogger(__name__)

SECONDS = 300.0  # five minutes without input
TICKS = 2**32  # GetTickCount and the last input's time wrap after 49.7 days


def idle_from(last_input: int, now: int) -> float:
    """Seconds since the last input, from Windows' millisecond ticks (they wrap)."""
    return ((now - last_input) % TICKS) / 1000.0


class Presence:
    """`idle()`: seconds since the last keyboard or mouse input; `locked()`: the lock screen
    shows. Both are faked in tests."""

    def __init__(
        self,
        idle: Callable[[], float] | None = None,
        locked: Callable[[], bool] | None = None,
        seconds: float = SECONDS,
    ):
        windows = sys.platform == "win32"
        self._idle = idle or (_windows_idle if windows else lambda: 0.0)
        self._locked = locked or (_windows_locked if windows else lambda: False)
        self.seconds = seconds

    def away(self) -> bool:
        """The owner isn't at the computer (False when it can't tell)."""
        try:
            if self._locked():
                return True
            return self._idle() >= self.seconds
        except Exception:
            log.debug("Couldn't tell if the owner is at the computer", exc_info=True)
            return False


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def _windows_idle() -> float:
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    info = _LastInput()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    kernel32.GetTickCount.restype = ctypes.c_uint
    return idle_from(info.dwTime, kernel32.GetTickCount())


DESKTOP_SWITCHDESKTOP = 0x0100


def computer_locked() -> bool:
    """False too when it can't tell."""
    try:
        return sys.platform == "win32" and _windows_locked()
    except Exception:
        log.debug("Couldn't tell if the computer is locked", exc_info=True)
        return False


def _windows_locked() -> bool:
    """The lock screen (or the sign-in screen) shows: the input desktop can't be switched to."""
    user32 = ctypes.windll.user32
    user32.OpenInputDesktop.restype = ctypes.c_void_p
    desktop = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not desktop:
        return True
    try:
        return not user32.SwitchDesktop(ctypes.c_void_p(desktop))
    finally:
        user32.CloseDesktop(ctypes.c_void_p(desktop))
