"""The processes under a process (an agent's), and stopping a command that never ends.

An agent (Claude Code, Codex, ...) runs each command in a shell of its own. A command that waits
forever (a prompt nobody sees, a quote never closed) keeps its tool call open, and the agent with
it. `stuck_shells` finds that shell, so it alone is stopped: the agent hears the command failed
and goes on. Windows only (Toolhelp snapshots); elsewhere nothing is found.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from dataclasses import dataclass

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

SHELLS = frozenset({"powershell.exe", "pwsh.exe", "cmd.exe", "bash.exe", "sh.exe", "zsh.exe"})
_EPOCH_DIFF = 11644473600  # seconds from 1601 (Windows FILETIME) to 1970


@dataclass(frozen=True)
class Proc:
    pid: int
    parent: int
    name: str
    started: float  # time.time() seconds; 0.0 when it couldn't be read


def _snapshot():
    """(every process, a function giving a pid's start time), or None off Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class ENTRY(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260),
        ]  # fmt: skip

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ENTRY)]
    k32.Process32FirstW.restype = wintypes.BOOL
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ENTRY)]
    k32.Process32NextW.restype = wintypes.BOOL
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    k32.GetProcessTimes.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return None
    found = []
    try:
        entry = ENTRY()
        entry.dwSize = ctypes.sizeof(ENTRY)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            found.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)

    def started(pid: int) -> float:
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return 0.0
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return 0.0
            ft = times[0]
            return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7 - _EPOCH_DIFF
        finally:
            k32.CloseHandle(handle)

    return [Proc(pid, parent, name, 0.0) for pid, parent, name in found], started


def descendants(root: int, snapshot=None) -> list[Proc]:
    """Every process under `root` (not root itself), with its start time."""
    got = snapshot() if snapshot is not None else _snapshot()
    if not got:
        return []
    procs, started = got
    children: dict[int, list[Proc]] = {}
    for p in procs:
        if p.pid != p.parent:
            children.setdefault(p.parent, []).append(p)
    out, todo, seen = [], [root], {root}
    while todo:
        for child in children.get(todo.pop(), []):
            if child.pid in seen:
                continue
            seen.add(child.pid)
            out.append(Proc(child.pid, child.parent, child.name, started(child.pid)))
            todo.append(child.pid)
    return out


def stuck_shells(root: int, since: float, *, window: float = 15.0, snapshot=None) -> list[Proc]:
    """The shells under `root` that a command started at `since` runs in: the outermost ones
    started within `window` seconds after it (a shell started before it belongs to something
    else, a dev server say, and is left alone)."""
    procs = descendants(root, snapshot)
    shells = {
        p.pid: p
        for p in procs
        if p.name.lower() in SHELLS and p.started and since - 2.0 <= p.started <= since + window
    }
    return [p for p in shells.values() if p.parent not in shells]


def kill_tree(pid: int) -> bool:
    """Stop a process and everything under it."""
    if sys.platform != "win32":
        return False
    try:
        done = subprocess.run(
            ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
            capture_output=True, timeout=15, creationflags=NO_WINDOW,
        )  # fmt: skip
        return done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        log.debug("Couldn't stop process %s", pid, exc_info=True)
        return False


def agent_pid(agent) -> int | None:
    """The process id of an agent session (claude.py's _proc, codex/acp's server's _proc)."""
    for path in (
        ("_proc",),
        ("_server", "_proc"),
        ("server", "_proc"),
        ("_agent", "server", "_proc"),
        ("proc",),
    ):
        obj = agent
        for name in path:
            obj = getattr(obj, name, None)
            if obj is None:
                break
        pid = getattr(obj, "pid", None) if obj is not None else None
        if isinstance(pid, int) and pid > 0:
            return pid
    inner = getattr(agent, "agent", None) or getattr(agent, "session", None)
    if inner is not None and inner is not agent and not isinstance(inner, str):
        return agent_pid(inner)
    return None
