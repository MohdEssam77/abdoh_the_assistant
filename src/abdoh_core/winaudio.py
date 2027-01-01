"""Windows' own volume controls (Core Audio): the speakers' and a microphone's volume and mute,
and each app's volume in the volume mixer.

Thin wrappers over COM through comtypes; everything else uses the small `Endpoint` class and
the plain `AppSession` values, which tests replace with fakes.
"""

import logging
import os
import sys
from dataclasses import dataclass

log = logging.getLogger(__name__)

RENDER, CAPTURE = 0, 1  # EDataFlow: speakers, microphones
ACTIVE = 1  # DEVICE_STATE_ACTIVE
NAME_LIMIT = 31  # the classic audio API (what sounddevice lists) cuts device names here


class AudioError(RuntimeError):
    """The volume couldn't be read or changed."""


def _com():
    """The COM interface definitions, created on first use (comtypes is Windows-only)."""
    if hasattr(_com, "cache"):
        return _com.cache
    from ctypes import HRESULT, POINTER, Structure, c_float, c_int, c_uint, c_void_p, c_wchar_p

    from comtypes import COMMETHOD, GUID, IUnknown

    class PROPERTYKEY(Structure):
        _fields_ = [("fmtid", GUID), ("pid", c_uint)]

    class PROPVARIANT(Structure):  # only text values are read here
        _fields_ = [("vt", c_uint), ("reserved", c_uint), ("text", c_wchar_p), ("pad", c_void_p)]

    def unused(name):  # keeps the method order right for calls we never make
        return COMMETHOD([], HRESULT, name)

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = (
            unused("GetCount"),
            unused("GetAt"),
            COMMETHOD([], HRESULT, "GetValue",
                      (["in"], POINTER(PROPERTYKEY), "key"),
                      (["out"], POINTER(PROPVARIANT), "value")),
        )  # fmt: skip

    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = (
            unused("RegisterControlChangeNotify"),
            unused("UnregisterControlChangeNotify"),
            unused("GetChannelCount"),
            unused("SetMasterVolumeLevel"),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar",
                      (["in"], c_float, "level"), (["in"], c_void_p, "context")),
            unused("GetMasterVolumeLevel"),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar",
                      (["out"], POINTER(c_float), "level")),
            unused("SetChannelVolumeLevel"),
            unused("SetChannelVolumeLevelScalar"),
            unused("GetChannelVolumeLevel"),
            unused("GetChannelVolumeLevelScalar"),
            COMMETHOD([], HRESULT, "SetMute",
                      (["in"], c_int, "mute"), (["in"], c_void_p, "context")),
            COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int), "mute")),
        )  # fmt: skip

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = (
            COMMETHOD([], HRESULT, "Activate",
                      (["in"], POINTER(GUID), "iid"), (["in"], c_uint, "context"),
                      (["in"], c_void_p, "params"),
                      (["out"], POINTER(POINTER(IUnknown)), "interface")),
            COMMETHOD([], HRESULT, "OpenPropertyStore",
                      (["in"], c_uint, "access"),
                      (["out"], POINTER(POINTER(IPropertyStore)), "store")),
            COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_void_p), "id")),
            COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_uint), "state")),
        )  # fmt: skip

    class IMMDeviceCollection(IUnknown):
        _iid_ = GUID("{0BD7A1BE-7A1A-44DB-8397-CC5392387B5E}")
        _methods_ = (
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_uint), "count")),
            COMMETHOD([], HRESULT, "Item",
                      (["in"], c_uint, "index"), (["out"], POINTER(POINTER(IMMDevice)), "device")),
        )  # fmt: skip

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = (
            COMMETHOD([], HRESULT, "EnumAudioEndpoints",
                      (["in"], c_uint, "flow"), (["in"], c_uint, "states"),
                      (["out"], POINTER(POINTER(IMMDeviceCollection)), "devices")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint",
                      (["in"], c_uint, "flow"), (["in"], c_uint, "role"),
                      (["out"], POINTER(POINTER(IMMDevice)), "device")),
        )  # fmt: skip

    class ISimpleAudioVolume(IUnknown):
        _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
        _methods_ = (
            COMMETHOD([], HRESULT, "SetMasterVolume",
                      (["in"], c_float, "level"), (["in"], c_void_p, "context")),
            COMMETHOD([], HRESULT, "GetMasterVolume", (["out"], POINTER(c_float), "level")),
            COMMETHOD([], HRESULT, "SetMute",
                      (["in"], c_int, "mute"), (["in"], c_void_p, "context")),
            COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int), "mute")),
        )  # fmt: skip

    class IAudioSessionControl2(IUnknown):
        _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
        _methods_ = (
            COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int), "state")),
            COMMETHOD([], HRESULT, "GetDisplayName", (["out"], POINTER(c_void_p), "name")),
            unused("SetDisplayName"),
            unused("GetIconPath"),
            unused("SetIconPath"),
            unused("GetGroupingParam"),
            unused("SetGroupingParam"),
            unused("RegisterAudioSessionNotification"),
            unused("UnregisterAudioSessionNotification"),
            # IAudioSessionControl2's own methods
            unused("GetSessionIdentifier"),
            COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier",
                      (["out"], POINTER(c_void_p), "id")),
            COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(c_uint), "pid")),
        )  # fmt: skip

    class IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
        _methods_ = (
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int), "count")),
            COMMETHOD([], HRESULT, "GetSession",
                      (["in"], c_int, "index"),
                      (["out"], POINTER(POINTER(IUnknown)), "session")),
        )  # fmt: skip

    class IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = (
            unused("GetAudioSessionControl"),
            unused("GetSimpleAudioVolume"),
            COMMETHOD([], HRESULT, "GetSessionEnumerator",
                      (["out"], POINTER(POINTER(IAudioSessionEnumerator)), "sessions")),
        )  # fmt: skip

    class IAudioMeterInformation(IUnknown):  # how loud an app's sound is right now
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = (
            COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "peak")),
        )  # fmt: skip

    class IPolicyConfig(IUnknown):  # undocumented, but what every audio switcher uses
        _iid_ = GUID("{F8679F50-850A-41CF-9C72-430F290290C8}")
        _methods_ = (
            unused("GetMixFormat"),
            unused("GetDeviceFormat"),
            unused("ResetDeviceFormat"),
            unused("SetDeviceFormat"),
            unused("GetProcessingPeriod"),
            unused("SetProcessingPeriod"),
            unused("GetShareMode"),
            unused("SetShareMode"),
            unused("GetPropertyValue"),
            unused("SetPropertyValue"),
            COMMETHOD([], HRESULT, "SetDefaultEndpoint",
                      (["in"], c_wchar_p, "device"), (["in"], c_uint, "role")),
        )  # fmt: skip

    _com.cache = {
        "policy": IPolicyConfig,
        "policy_clsid": GUID("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}"),
        "sessions": IAudioSessionManager2,
        "session": IAudioSessionControl2,
        "app_volume": ISimpleAudioVolume,
        "meter": IAudioMeterInformation,
        "enumerator": IMMDeviceEnumerator,
        "volume": IAudioEndpointVolume,
        "clsid": GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
        "name_key": PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14),
    }
    return _com.cache


def _friendly_name(device) -> str:
    from abdoh_core.audio.devices import property_text

    return property_text(device, _com()["name_key"])


def device_id(device) -> str:
    """Windows' id for an audio device ("{0.0.0.00000000}.{...}"); "" if it can't tell."""
    import ctypes

    try:
        pointer = device.GetId()
    except Exception:
        return ""
    try:
        return ctypes.wstring_at(pointer) if pointer else ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(pointer))


def default_device(flow: int = RENDER):
    """The default speakers (or microphone) as a COM device. COM must be initialized."""
    import comtypes

    com = _com()
    devices = comtypes.CoCreateInstance(com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL)
    return devices.GetDefaultAudioEndpoint(flow, 0)


def same_device(friendly: str, wanted: str) -> bool:
    """Is this Windows device the one called `wanted` in Abdoh's microphone list (cut short)?"""
    return bool(wanted) and friendly[:NAME_LIMIT].strip() == wanted[:NAME_LIMIT].strip()


class Endpoint:
    """One speaker or microphone: its name, volume (0 to 100) and mute switch."""

    def __init__(self, flow: int, name: str = ""):
        """The default device of this kind, or the one called `name` (if it's there)."""
        if sys.platform != "win32":
            raise AudioError("The volume can only be changed on Windows for now.")
        try:
            import comtypes

            try:
                comtypes.CoInitialize()
            except OSError:
                pass  # this thread already uses COM another way
            com = _com()
            devices = comtypes.CoCreateInstance(
                com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL
            )
            device = None
            if name:
                found = devices.EnumAudioEndpoints(flow, ACTIVE)
                for i in range(found.GetCount()):
                    candidate = found.Item(i)
                    if same_device(_friendly_name(candidate), name):
                        device = candidate
                        break
            if device is None:
                device = devices.GetDefaultAudioEndpoint(flow, 0)
            self.name = _friendly_name(device)
            interface = device.Activate(com["volume"]._iid_, comtypes.CLSCTX_ALL, None)
            self._volume = interface.QueryInterface(com["volume"])
        except Exception as e:
            raise AudioError(f"Windows' volume control isn't available: {e}") from e

    def volume(self) -> int:
        return round(self._volume.GetMasterVolumeLevelScalar() * 100)

    def set_volume(self, percent: float) -> int:
        percent = max(0, min(100, round(percent)))
        self._volume.SetMasterVolumeLevelScalar(percent / 100, None)
        return percent

    def muted(self) -> bool:
        return bool(self._volume.GetMute())

    def set_muted(self, muted: bool) -> None:
        self._volume.SetMute(1 if muted else 0, None)


# ----- which speakers sound comes out of -----


@dataclass(frozen=True)
class Output:
    """A speaker, headset or monitor that can play sound."""

    id: str
    name: str  # "Speakers (Realtek(R) Audio)"
    default: bool


def _devices():
    import comtypes

    try:
        comtypes.CoInitialize()
    except OSError:
        pass  # this thread already uses COM another way
    com = _com()
    return comtypes.CoCreateInstance(com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL)


def _default_id(devices, flow: int) -> str:
    """The default device's id, or "" if there is none (nothing plugged in)."""
    try:
        return device_id(devices.GetDefaultAudioEndpoint(flow, 0))
    except Exception:
        return ""


def _endpoints(flow: int) -> list[Output]:
    """The connected devices of this kind, as Windows has them now. Raises on COM errors."""
    devices = _devices()
    current = _default_id(devices, flow)
    found = devices.EnumAudioEndpoints(flow, ACTIVE)
    listed = []
    for i in range(found.GetCount()):
        device = found.Item(i)
        ident = device_id(device)
        listed.append(Output(ident, _friendly_name(device), ident == current))
    return listed


def outputs() -> list[Output]:
    """The speakers you can switch to (Windows only; [] if they can't be read)."""
    if sys.platform != "win32":
        return []
    try:
        return _endpoints(RENDER)
    except Exception as e:
        log.warning("Couldn't list the speakers: %s", e)
        return []


def microphones() -> list[Output]:
    """The connected microphones with their full names, as Windows has them right now
    (Windows only; [] if they can't be read). sounddevice's list is the one from when Abdoh
    started."""
    if sys.platform != "win32":
        return []
    try:
        return _endpoints(CAPTURE)
    except Exception as e:
        log.warning("Couldn't list the microphones: %s", e)
        return []


def default_ids() -> tuple[str, str]:
    """The ids of Windows' default microphone and speakers right now ("" for none)."""
    if sys.platform != "win32":
        return "", ""
    devices = _devices()
    return _default_id(devices, CAPTURE), _default_id(devices, RENDER)


def set_default_output(output_id: str) -> None:
    """Send all sound to these speakers (the console and multimedia roles; calls keep theirs)."""
    if sys.platform != "win32":
        raise AudioError("Switching speakers only works on Windows for now.")
    import comtypes

    try:
        _devices()  # COM is initialized on this thread
        com = _com()
        policy = comtypes.CoCreateInstance(com["policy_clsid"], com["policy"], comtypes.CLSCTX_ALL)
        for role in (0, 1):  # eConsole, eMultimedia
            policy.SetDefaultEndpoint(output_id, role)
    except Exception as e:
        raise AudioError(f"Windows didn't switch the speakers: {e}") from e


# ----- each app's volume (the volume mixer) -----

ACTIVE_SESSION = 1  # AudioSessionStateActive: the app is playing sound right now


@dataclass(frozen=True)
class AppSession:
    """One app's sound in the volume mixer, as plain values. `volume` is 0 to 100, relative to
    the speakers' volume (what the mixer's slider shows)."""

    id: str  # the session's instance id: finds it again later
    pid: int
    program: str  # "brave", "spotify" ("" for Windows' system sounds)
    name: str  # what the mixer calls it, when the app named it
    volume: int
    muted: bool
    playing: bool


def _take_string(pointer) -> str:
    import ctypes

    if not pointer:
        return ""
    try:
        return ctypes.wstring_at(pointer)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(pointer))


def process_name(pid: int) -> str:
    """The program a process runs ("chrome"), without ".exe"; "" if Windows won't say."""
    name = os.path.basename(process_path(pid))
    return name[:-4] if name.lower().endswith(".exe") else name


def process_path(pid: int) -> str:
    """The file of that program; "" if Windows won't say."""
    if sys.platform != "win32" or not pid:
        return ""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    process = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFO
    if not process:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not k32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return ""
        return buffer.value
    finally:
        k32.CloseHandle(process)


def _sessions():
    """(AppSession, ISimpleAudioVolume) for every app on every active output."""
    import comtypes

    com_init = False
    try:
        comtypes.CoInitialize()
        com_init = True
    except OSError:
        pass  # this thread already uses COM another way
    try:
        com = _com()
        devices = comtypes.CoCreateInstance(com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL)
        outputs = devices.EnumAudioEndpoints(RENDER, ACTIVE)
        for d in range(outputs.GetCount()):
            manager = outputs.Item(d).Activate(com["sessions"]._iid_, comtypes.CLSCTX_ALL, None)
            found = manager.QueryInterface(com["sessions"]).GetSessionEnumerator()
            for i in range(found.GetCount()):
                try:
                    raw = found.GetSession(i)
                    control = raw.QueryInterface(com["session"])
                    volume = raw.QueryInterface(com["app_volume"])
                    pid = control.GetProcessId()
                    session = AppSession(
                        id=_take_string(control.GetSessionInstanceIdentifier()),
                        pid=pid,
                        program=process_name(pid),
                        name=_take_string(control.GetDisplayName()),
                        volume=round(volume.GetMasterVolume() * 100),
                        muted=bool(volume.GetMute()),
                        playing=control.GetState() == ACTIVE_SESSION,
                    )
                except Exception:
                    log.debug("Skipped an audio session", exc_info=True)
                    continue
                yield session, volume
    finally:
        if com_init:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def app_sessions() -> list[AppSession]:
    """Every app in the volume mixer (Windows only; [] elsewhere or if it can't be read)."""
    if sys.platform != "win32":
        return []
    try:
        return [session for session, _ in _sessions()]
    except Exception as e:
        log.warning("Couldn't read the volume mixer: %s", e)
        return []


def sounding_ids(seconds: float = 0.08, gap: float = 0.015) -> set[str]:
    """The mixer's sessions that really make sound now: their level isn't zero during
    `seconds`. A paused player (Brave, Spotify) stays "active" in Windows for a while, so
    that alone doesn't say it plays. Raises AudioError when it can't be read."""
    if sys.platform != "win32":
        return set()
    import time

    import comtypes

    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    try:
        com = _com()
        devices = comtypes.CoCreateInstance(com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL)
        outputs = devices.EnumAudioEndpoints(RENDER, ACTIVE)
        meters = []
        for d in range(outputs.GetCount()):
            manager = outputs.Item(d).Activate(com["sessions"]._iid_, comtypes.CLSCTX_ALL, None)
            found = manager.QueryInterface(com["sessions"]).GetSessionEnumerator()
            for i in range(found.GetCount()):
                try:
                    raw = found.GetSession(i)
                    control = raw.QueryInterface(com["session"])
                    if control.GetState() != ACTIVE_SESSION:
                        continue
                    meters.append((_take_string(control.GetSessionInstanceIdentifier()),
                                   raw.QueryInterface(com["meter"])))  # fmt: skip
                except Exception:
                    continue
        loud: set[str] = set()
        end = time.monotonic() + seconds
        while meters:
            for session_id, meter in meters:
                if meter.GetPeakValue() > 0.0001:
                    loud.add(session_id)
            meters = [(s, m) for s, m in meters if s not in loud]
            if time.monotonic() >= end:
                break
            time.sleep(gap)
        return loud
    except Exception as e:
        raise AudioError(f"Couldn't read how loud the apps are: {e}") from e


def active_capture_pids() -> set[int]:
    """PIDs of other apps currently using a microphone (live calls, voice chats). Windows only."""
    if sys.platform != "win32":
        return set()
    try:
        import comtypes

        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        com = _com()
        devices = comtypes.CoCreateInstance(com["clsid"], com["enumerator"], comtypes.CLSCTX_ALL)
        inputs = devices.EnumAudioEndpoints(CAPTURE, ACTIVE)
        pids: set[int] = set()
        for d in range(inputs.GetCount()):
            manager = inputs.Item(d).Activate(com["sessions"]._iid_, comtypes.CLSCTX_ALL, None)
            found = manager.QueryInterface(com["sessions"]).GetSessionEnumerator()
            for i in range(found.GetCount()):
                try:
                    raw = found.GetSession(i)
                    control = raw.QueryInterface(com["session"])
                    if control.GetState() == ACTIVE_SESSION:
                        pid = control.GetProcessId()
                        if pid:
                            pids.add(int(pid))
                except Exception:
                    continue
        return pids
    except Exception:
        log.debug("Couldn't inspect active microphone sessions", exc_info=True)
        return set()


# Programs that keep a microphone open to clean its sound: neither a call nor a recording.
SOUND_HELPERS = ("nvidia broadcast", "krisp", "voicemeeter", "steelseries", "sonar", "wavelink",
                 "audiodg")  # fmt: skip
OURS = frozenset({"abdoh", "codoh", "python", "pythonw"})


def others_recording(pids=None, name=None) -> list[str]:
    """Other programs that use a microphone now (a call, a meeting, a recording), by name."""
    found = {(name or process_name)(pid) for pid in (pids or active_capture_pids)()}
    return sorted(
        n for n in found
        if n and n.lower() not in OURS and not any(h in n.lower() for h in SOUND_HELPERS)
    )  # fmt: skip


def set_session_volume(session_id: str, percent: float | None = None, muted=None) -> bool:
    """Change one app's volume (0 to 100) or mute, found by its session id. False if it's gone."""
    if sys.platform != "win32":
        return False
    try:
        for session, volume in _sessions():
            if session.id != session_id:
                continue
            if percent is not None:
                volume.SetMasterVolume(max(0.0, min(1.0, percent / 100)), None)
            if muted is not None:
                volume.SetMute(1 if muted else 0, None)
            return True
    except Exception as e:
        raise AudioError(f"Windows' volume mixer isn't available: {e}") from e
    return False


def speaker() -> Endpoint:
    return Endpoint(RENDER)


def microphone(name: str = "") -> Endpoint:
    return Endpoint(CAPTURE, name)
