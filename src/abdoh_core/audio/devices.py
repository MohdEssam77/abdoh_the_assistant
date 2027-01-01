"""Audio devices that follow Windows while the app runs.

PortAudio (what sounddevice uses) reads the list of microphones and speakers once, when it
starts: a headset plugged in later, or a new default microphone, stays unknown to it, and "the
default" stays the device that was the default back then. `DeviceWatch` asks Windows every few
seconds which microphones are there and which devices are the defaults, and says when that
changes; `reload_portaudio()` then makes sounddevice read the list again.

A reload breaks every stream that is open, so it only happens while none is: the microphone and
Piper's voice count theirs with `stream_opened()` / `stream_closed()`.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

CHECK_SECONDS = 2.0  # how often Windows is asked
NAME_SECONDS = 60.0  # how long a microphone's name is kept before it's read again

_open_streams = 0
_lock = threading.Lock()


def stream_opened() -> None:
    """A sounddevice stream is about to open: no reload until it is closed."""
    global _open_streams
    with _lock:
        _open_streams += 1


def stream_closed() -> None:
    global _open_streams
    with _lock:
        _open_streams = max(0, _open_streams - 1)


def reload_portaudio(sd=None) -> bool:
    """Make sounddevice read Windows' devices again. False (and nothing done) while a stream is
    open, since a reload would break it."""
    with _lock:
        if _open_streams:
            return False
        if sd is None:
            import sounddevice as sd
        sd._terminate()
        sd._initialize()
    log.debug("Read the audio devices again")
    return True


@dataclass(frozen=True)
class Snapshot:
    """What Windows has right now."""

    microphone: str  # the default microphone's id ("" = none)
    speakers: str  # the default speakers' id ("" = none)
    microphones: tuple[tuple[str, str], ...] = ()  # (id, name) of every connected microphone

    def name(self, device_id: str) -> str:
        return next((name for ident, name in self.microphones if ident == device_id), "")


def _coreaudio_com():
    """Minimal Windows Core Audio COM definitions for enumerating microphones & defaults."""
    if hasattr(_coreaudio_com, "cache"):
        return _coreaudio_com.cache
    from ctypes import HRESULT, POINTER, Structure, c_uint, c_void_p, c_wchar_p

    from comtypes import COMMETHOD, GUID, IUnknown

    class PROPERTYKEY(Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_uint)]

    class PROPVARIANT(Structure):
        _fields_ = [("vt", c_uint), ("reserved", c_uint), ("text", c_wchar_p), ("pad", c_void_p)]

    def unused(name):
        return COMMETHOD([], HRESULT, name)

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = (
            unused("GetCount"),
            unused("GetAt"),
            COMMETHOD(
                [],
                HRESULT,
                "GetValue",
                (["in"], POINTER(PROPERTYKEY), "key"),
                (["out"], POINTER(PROPVARIANT), "value"),
            ),
        )

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = (
            unused("Activate"),
            COMMETHOD(
                [],
                HRESULT,
                "OpenPropertyStore",
                (["in"], c_uint, "access"),
                (["out"], POINTER(POINTER(IPropertyStore)), "store"),
            ),
            COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_void_p), "id")),
            COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_uint), "state")),
        )

    class IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = (
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint), "count")),
            COMMETHOD(
                [],
                HRESULT,
                "Item",
                (["in"], c_uint, "index"),
                (["out"], POINTER(POINTER(IMMDevice)), "device"),
            ),
        )

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = (
            COMMETHOD(
                [],
                HRESULT,
                "EnumAudioEndpoints",
                (["in"], c_uint, "flow"),
                (["in"], c_uint, "states"),
                (["out"], POINTER(POINTER(IMMDeviceCollection)), "devices"),
            ),
            COMMETHOD(
                [],
                HRESULT,
                "GetDefaultAudioEndpoint",
                (["in"], c_uint, "flow"),
                (["in"], c_uint, "role"),
                (["out"], POINTER(POINTER(IMMDevice)), "device"),
            ),
        )

    _coreaudio_com.cache = {
        "enumerator": IMMDeviceEnumerator,
        "clsid": GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
        "name_key": PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14),
    }
    return _coreaudio_com.cache


def _device_id(device) -> str:
    import ctypes

    try:
        pointer = device.GetId()
    except Exception:
        return ""
    try:
        return ctypes.wstring_at(pointer) if pointer else ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(pointer))


def property_text(device, key) -> str:
    """A device's text property (its name). Windows gives a copy of the text that is the
    caller's to free: Abdoh looks every two seconds, day and night, so it has to."""
    try:
        value = device.OpenPropertyStore(0).GetValue(key)
    except Exception:
        return ""
    try:
        # VT_LPWSTR == 31: never dereference value.text on non-string PROPVARIANT variants.
        vt = getattr(value, "vt", None)
        if (vt is not None and (vt & 0xFFFF) != 31) or not value.text:
            return ""
        return str(value.text)
    finally:
        _free(value)


def _free(value) -> None:
    import ctypes

    ctypes.windll.ole32.PropVariantClear(ctypes.byref(value))


class Names:
    """The microphones' names, read once each and again every NAME_SECONDS (a device renamed in
    Windows): opening each device for its name is most of the work of a look."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._kept: dict[str, tuple[str, float]] = {}

    def of(self, ident: str, read: Callable[[], str]) -> str:
        now = self._clock()
        kept = self._kept.get(ident)
        if ident and kept is not None and now - kept[1] < NAME_SECONDS:
            return kept[0]
        name = read()
        if ident and name:
            self._kept[ident] = (name, now)
        return name


_names = Names()


def _default_id(devices, flow: int) -> str:
    try:
        return _device_id(devices.GetDefaultAudioEndpoint(flow, 0))
    except Exception:
        return ""


def windows_snapshot() -> Snapshot | None:
    """Windows' devices now, or None if they can't be read (not Windows, COM trouble)."""
    if sys.platform != "win32":
        return None
    import comtypes

    com_init = False
    try:
        comtypes.CoInitialize()
        com_init = True
    except OSError:
        pass
    try:
        com = _coreaudio_com()
        devices = comtypes.CoCreateInstance(com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL)
        render, capture, active = 0, 1, 1
        microphone = _default_id(devices, capture)
        speakers = _default_id(devices, render)
        mics_list: list[tuple[str, str]] = []
        try:
            found = devices.EnumAudioEndpoints(capture, active)
            for i in range(found.GetCount()):
                dev = found.Item(i)
                ident = _device_id(dev)
                read = lambda dev=dev: property_text(dev, com["name_key"])  # noqa: E731
                mics_list.append((ident, _names.of(ident, read)))
        except Exception:
            log.debug("Couldn't list connected microphones", exc_info=True)
        return Snapshot(microphone, speakers, tuple(sorted(mics_list)))
    finally:
        if com_init:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


class DeviceWatch:
    """Calls `on_change(old, new)` when the default microphone or speakers change, or a
    microphone comes or goes. `snapshot()` reads Windows (a fake in tests)."""

    def __init__(
        self,
        on_change: Callable[[Snapshot, Snapshot], None],
        snapshot: Callable[[], Snapshot | None] = windows_snapshot,
        every: float = CHECK_SECONDS,
    ):
        self._on_change = on_change
        self._snapshot = snapshot
        self.every = every
        self.last: Snapshot | None = None

    def check(self) -> None:
        """Look once (the thread does this every few seconds). The first look only remembers."""
        try:
            new = self._snapshot()
        except Exception:
            log.debug("Couldn't read the audio devices", exc_info=True)
            return
        if new is None:
            return
        old, self.last = self.last, new
        if old is None or new == old:
            return
        log.info("Audio devices changed: %s", describe(old, new))
        try:
            self._on_change(old, new)
        except Exception:
            log.exception("Couldn't follow the new audio devices")

    def start(self, stop: threading.Event) -> threading.Thread:
        def run() -> None:
            while not stop.is_set():
                self.check()
                stop.wait(self.every)

        thread = threading.Thread(target=run, name="abdoh-devices", daemon=True)
        thread.start()
        return thread


def describe(old: Snapshot, new: Snapshot) -> str:
    """What changed, for the log: "default microphone: Headset (WH-1000XM4); unplugged: ..."."""
    parts = []
    if new.microphone != old.microphone:
        parts.append(f"default microphone: {new.name(new.microphone) or 'none'}")
    if new.speakers != old.speakers:
        parts.append("default speakers changed")
    gone = [name for ident, name in old.microphones if ident not in dict(new.microphones)]
    came = [name for ident, name in new.microphones if ident not in dict(old.microphones)]
    if came:
        parts.append(f"plugged in: {', '.join(came)}")
    if gone:
        parts.append(f"unplugged: {', '.join(gone)}")
    return "; ".join(parts) or "something changed"
