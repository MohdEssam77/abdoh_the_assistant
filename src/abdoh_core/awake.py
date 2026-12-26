"""The computer's sleep, for wake-up calls (ABDOH_EPIC_26.md, story 344B) and messages for
later (ABDOH_EPIC_27.md): whether it would sleep
before a call, keeping it awake until then, and a Windows wake timer in case it sleeps anyway."""

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
# Windows' power settings, by their fixed ids (powercfg's words differ in every language).
SUB_SLEEP = "238c9fa8-0aad-41ed-83f4-97be242c8f20"
SLEEP_AFTER = "29f6c1db-86da-48c5-9fdb-f2b67b1f44da"
WAKE_TIMERS = "bd3b718a-0680-4d9d-8ab2-e1d2b4ac806d"


class _Guid(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                ("d", ctypes.c_ubyte * 8)]  # fmt: skip

    @classmethod
    def of(cls, text: str) -> "_Guid":
        import uuid

        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


def _setting(which: str, plugged: bool) -> int | None:
    """One of the power plan's sleep settings, plugged in or on battery."""
    power = ctypes.WinDLL("powrprof")
    scheme = ctypes.POINTER(_Guid)()
    if power.PowerGetActiveScheme(None, ctypes.byref(scheme)):
        return None
    try:
        read = power.PowerReadACValueIndex if plugged else power.PowerReadDCValueIndex
        value = wintypes.DWORD()
        group, setting = _Guid.of(SUB_SLEEP), _Guid.of(which)
        if read(None, scheme, ctypes.byref(group), ctypes.byref(setting), ctypes.byref(value)):
            return None
        return value.value
    finally:
        free = ctypes.WinDLL("kernel32").LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(ctypes.cast(scheme, ctypes.c_void_p))


class _Power(ctypes.Structure):
    _fields_ = [("plugged", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("left", wintypes.DWORD),
                ("full", wintypes.DWORD)]  # fmt: skip


def on_battery() -> bool:
    """Whether this computer runs on its battery now (False: plugged in, or unknown)."""
    if sys.platform != "win32":
        return False
    found = _Power()
    known = ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(found))
    return bool(known) and found.plugged == 0


def sleep_after(plugged: bool = True) -> int | None:
    """Seconds without use until this computer goes to sleep (0 = never), None if unknown."""
    if sys.platform != "win32":
        return None
    try:
        return _setting(SLEEP_AFTER, plugged)
    except Exception:
        log.debug("Couldn't read when the computer sleeps", exc_info=True)
        return None


def wake_timers(plugged: bool = True) -> bool | None:
    """Whether Windows lets an app wake this computer (None if unknown)."""
    if sys.platform != "win32":
        return None
    try:
        value = _setting(WAKE_TIMERS, plugged)
        return None if value is None else value == 1  # 2: only Windows' own important ones
    except Exception:
        log.debug("Couldn't read whether wake timers are allowed", exc_info=True)
        return None


class Power:
    """`plan(hold, seconds)`: stay awake or not, and wake the computer in that many seconds.
    Always from the same thread."""

    def __init__(self, why: str = "for a wake-up call") -> None:
        self._why = why
        self._held: bool | None = None
        self._timer = None
        self._wakes_at: float | None = None

    def plan(self, hold: bool, seconds: float | None) -> None:
        if sys.platform != "win32":
            return
        if hold != bool(self._held):
            state = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if hold else 0)
            ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(state))
            self._held = hold
            log.info("The computer %s", f"stays awake {self._why}" if hold else "may sleep")
        self._wake_in(seconds)

    def _wake_in(self, seconds: float | None) -> None:
        import time

        at = None if seconds is None else time.time() + max(1.0, seconds)
        if at == self._wakes_at or (
            at is not None and self._wakes_at is not None and abs(at - self._wakes_at) < 2
        ):
            return
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateWaitableTimerW.restype = wintypes.HANDLE
        kernel.SetWaitableTimer.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong), wintypes.LONG, ctypes.c_void_p,
            ctypes.c_void_p, wintypes.BOOL]  # fmt: skip
        kernel.CancelWaitableTimer.argtypes = [wintypes.HANDLE]
        if self._timer is None:
            self._timer = kernel.CreateWaitableTimerW(None, True, None)
        if not self._timer:
            return
        if at is None:
            kernel.CancelWaitableTimer(self._timer)
        else:  # an absolute time (UTC, 100 ns since 1601): it also counts while asleep
            due = ctypes.c_longlong(int((at + 11644473600) * 10_000_000))
            kernel.SetWaitableTimer(self._timer, ctypes.byref(due), 0, None, None, True)
        self._wakes_at = at

    def close(self) -> None:
        if sys.platform != "win32":
            return
        if self._held:
            ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(ES_CONTINUOUS))
            self._held = False
        if self._timer:
            close = ctypes.WinDLL("kernel32").CloseHandle
            close.argtypes = [wintypes.HANDLE]
            close(self._timer)
            self._timer = self._wakes_at = None
