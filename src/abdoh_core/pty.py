"""Run a program in a hidden terminal and read what it prints (Windows' pseudo console).

A few command-line programs refuse to work without a terminal (`claude --cloud` when it starts a
session). `run_in_terminal` gives them one without opening a window. Plain ctypes, so nothing new
has to be installed; elsewhere than on Windows the standard `pty` module does it.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from abdoh_core.screen import Screen
from abdoh_core.text import utf8

log = logging.getLogger(__name__)

COLUMNS, ROWS = 200, 50  # wide: an address isn't broken over two lines
KEPT_BYTES = 300_000  # of what it printed: a program that redraws its screen prints without end
# Colours and cursor moves, window titles, and single-letter escapes.
_ANSI = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]|\x1b[=>]|\r"
)


class TerminalError(RuntimeError):
    """The program couldn't be started in a terminal."""


def plain(text: str) -> str:
    """Terminal output without its escape codes. Words and lines placed by moving the cursor
    stay apart."""
    text = re.sub(r"\x1b\[(\d*)C", lambda m: " " * min(int(m[1] or 1), COLUMNS), str(text or ""))
    return _ANSI.sub("", re.sub(r"\x1b\[\d*(?:;\d*)?[HB]", "\n", text))


def run_in_terminal(
    command: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
    seconds: float = 120.0,
    enough: Callable[[str], bool] | None = None,
    stop: threading.Event | None = None,
    keys: Callable[[str], str | bytes | None] | None = None,
    screen: Screen | None = None,
) -> str:
    """What `command` printed (plain text), until it ended, `enough(text)` is true, `stop` is set
    or the time is up; a program still running then is ended. `keys(text)`: what to type when it
    printed something new (a key, "\x1b" for Esc), or None. `screen`: keeps up with what it shows,
    and the terminal has its size. Raises TerminalError."""
    opener = _WindowsTerminal if sys.platform == "win32" else _UnixTerminal
    size = (screen.columns, screen.rows) if screen is not None else (COLUMNS, ROWS)
    terminal = opener([str(c) for c in command], str(cwd), env, size)
    kept = bytearray()
    drawing = threading.Lock()  # what's looked at isn't half drawn
    over = threading.Event()

    def read() -> None:
        while True:
            data = terminal.read()
            if not data:
                break
            if screen is not None:
                with drawing:
                    screen.feed(data)
            kept.extend(data)
            if len(kept) > KEPT_BYTES * 2:
                del kept[:-KEPT_BYTES]
        over.set()

    reader = threading.Thread(target=read, name="terminal-read", daemon=True)
    reader.start()
    ends = time.monotonic() + seconds
    raw, text = b"", ""
    try:
        while time.monotonic() < ends and not (stop is not None and stop.is_set()):
            if not terminal.alive():
                break
            if enough is not None or keys is not None:
                now = bytes(kept)
                fresh = now != raw
                if fresh:
                    raw, text = now, _text(now)
                with drawing:
                    if enough is not None and enough(text):
                        break
                    typed = keys(text) if keys is not None else None  # also with nothing new
                if typed:
                    terminal.write(utf8(typed) if isinstance(typed, str) else typed)
            time.sleep(0.2)
    finally:
        terminal.close()  # its output ends: the reader gets the last of it, then nothing
        over.wait(2.0)
        terminal.release()
    return _text(bytes(kept))


def _text(data: bytes) -> str:
    return plain(data.decode("utf-8", "replace"))


class _WindowsTerminal:
    def __init__(
        self, command: list[str], cwd: str, env: dict[str, str] | None, size=(COLUMNS, ROWS)
    ):
        import ctypes
        from ctypes import wintypes as w

        self._c = ctypes
        k = self._k = ctypes.WinDLL("kernel32", use_last_error=True)

        class Coord(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class StartupInfo(ctypes.Structure):
            _fields_ = [
                ("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR),
                ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD), ("dwXSize", w.DWORD),
                ("dwYSize", w.DWORD), ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD),
                ("dwFillAttribute", w.DWORD), ("dwFlags", w.DWORD), ("wShowWindow", w.WORD),
                ("cbReserved2", w.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", w.HANDLE), ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE),
            ]  # fmt: skip

        class StartupInfoEx(ctypes.Structure):
            _fields_ = [("StartupInfo", StartupInfo), ("lpAttributeList", ctypes.c_void_p)]

        class ProcessInfo(ctypes.Structure):
            _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                        ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]  # fmt: skip

        k.CreatePipe.argtypes = [
            ctypes.POINTER(w.HANDLE), ctypes.POINTER(w.HANDLE), ctypes.c_void_p, w.DWORD,
        ]  # fmt: skip
        k.CreatePseudoConsole.argtypes = [
            Coord, w.HANDLE, w.HANDLE, w.DWORD, ctypes.POINTER(ctypes.c_void_p),
        ]  # fmt: skip
        k.CreatePseudoConsole.restype = ctypes.c_long
        k.ClosePseudoConsole.argtypes = [ctypes.c_void_p]
        k.ClosePseudoConsole.restype = None
        k.InitializeProcThreadAttributeList.argtypes = [
            ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_size_t),
        ]  # fmt: skip
        k.UpdateProcThreadAttribute.argtypes = [
            ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
            ctypes.c_void_p, ctypes.c_void_p,
        ]  # fmt: skip
        k.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
        k.CreateProcessW.argtypes = [
            w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD,
            ctypes.c_void_p, w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ProcessInfo),
        ]  # fmt: skip
        k.ReadFile.argtypes = [
            w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p,
        ]  # fmt: skip
        k.WriteFile.argtypes = [
            w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p,
        ]  # fmt: skip
        k.CloseHandle.argtypes = [w.HANDLE]
        k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        k.TerminateProcess.argtypes = [w.HANDLE, w.UINT]

        in_read, in_write, out_read, out_write = (w.HANDLE() for _ in range(4))
        if not k.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), None, 0):
            raise TerminalError("Windows gave no pipe for the terminal.")
        if not k.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), None, 0):
            k.CloseHandle(in_read)
            k.CloseHandle(in_write)
            raise TerminalError("Windows gave no pipe for the terminal.")
        self._in, self._out = in_write, out_read
        self._console = ctypes.c_void_p()
        failed = k.CreatePseudoConsole(
            Coord(*size), in_read, out_write, 0, ctypes.byref(self._console)
        )
        k.CloseHandle(in_read)  # the console has its own copies
        k.CloseHandle(out_write)
        if failed:
            self._console = ctypes.c_void_p()
            self.release()
            raise TerminalError("Windows couldn't open a hidden terminal.")

        size = ctypes.c_size_t()
        k.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        k.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size))
        pseudoconsole = 0x00020016
        k.UpdateProcThreadAttribute(
            attributes, 0, pseudoconsole, self._console, ctypes.sizeof(ctypes.c_void_p), None, None
        )
        info = StartupInfoEx()
        info.StartupInfo.cb = ctypes.sizeof(StartupInfoEx)
        info.StartupInfo.dwFlags = 0x100  # its output is the terminal's, never ours
        info.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
        block = None
        if env is not None:
            pairs = sorted(env.items(), key=lambda kv: kv[0].upper())
            block = ctypes.create_unicode_buffer("".join(f"{n}={v}\0" for n, v in pairs) + "\0")
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
        process = ProcessInfo()
        extended, unicode_env = 0x00080000, 0x00000400
        ok = k.CreateProcessW(
            None, line, None, None, False, extended | unicode_env, block, cwd,
            ctypes.byref(info), ctypes.byref(process),
        )  # fmt: skip
        error = ctypes.get_last_error()
        k.DeleteProcThreadAttributeList(attributes)
        self._process = process.hProcess if ok else None
        if not ok:
            self.close()
            self.release()
            raise TerminalError(f"{Path(command[0]).name} couldn't be started ({error}).")
        k.CloseHandle(process.hThread)

    def read(self) -> bytes:
        buffer = self._c.create_string_buffer(4096)
        count = self._c.c_ulong()
        ok = self._k.ReadFile(self._out, buffer, 4096, self._c.byref(count), None)
        return buffer.raw[: count.value] if ok else b""

    def write(self, data: bytes) -> None:
        """Type into the terminal (as keys pressed)."""
        if not self._in or not data:
            return
        count = self._c.c_ulong()
        self._k.WriteFile(self._in, data, len(data), self._c.byref(count), None)

    def alive(self) -> bool:
        return bool(self._process) and self._k.WaitForSingleObject(self._process, 0) == 0x102

    def close(self) -> None:
        if self._process and self.alive():
            self._k.TerminateProcess(self._process, 1)
        console, self._console = self._console, None
        if console:
            self._k.ClosePseudoConsole(console)

    def release(self) -> None:
        for name in ("_in", "_out", "_process"):
            handle = getattr(self, name, None)
            setattr(self, name, None)
            if handle:
                self._k.CloseHandle(handle)


class _UnixTerminal:
    def __init__(
        self, command: list[str], cwd: str, env: dict[str, str] | None, size=(COLUMNS, ROWS)
    ):
        import pty

        self._fd, child = pty.openpty()
        try:
            self._process = subprocess.Popen(
                command, cwd=cwd, env=env, stdin=child, stdout=child, stderr=child,
                start_new_session=True,
            )  # fmt: skip
        except OSError as e:
            os.close(self._fd)
            raise TerminalError(f"{Path(command[0]).name} couldn't be started ({e}).") from e
        finally:
            os.close(child)

    def read(self) -> bytes:
        try:
            return os.read(self._fd, 4096)
        except OSError:
            return b""

    def write(self, data: bytes) -> None:
        try:
            os.write(self._fd, data)
        except OSError:
            pass

    def alive(self) -> bool:
        return self._process.poll() is None

    def close(self) -> None:
        if self.alive():
            self._process.kill()
        self._process.wait(timeout=5)

    def release(self) -> None:
        try:
            os.close(self._fd)
        except OSError:
            pass
