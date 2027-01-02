"""Interactive PTY terminal sessions and Chat ↔ Raw Agent CLI toggle for Codoh.

Uses zero external packages:
- On Windows 10 1809+ / 11: pure-``ctypes`` Win32 ConPTY (``CreatePseudoConsole``), falling back
  gracefully to an interactive piped shell when ConPTY is unavailable (e.g. restricted sandbox).
- On POSIX (Linux/macOS): stdlib ``pty.openpty()`` + ``termios``/``fcntl`` resize.

What comes out is handed on as it is, and xterm.js draws it: the agents' own programs paint whole
screens. Its plain text is only looked through for a dev server's address.
"""

from __future__ import annotations

import codecs
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from abdoh_core.proc import NO_WINDOW, child_env
from codoh.engine.project_runs import address_in

log = logging.getLogger(__name__)

MAX_CHUNKS = 1500
_ANSI_STRIP = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)")


def _default_shell() -> list[str]:
    if sys.platform == "win32":
        pwsh = shutil.which("pwsh") or shutil.which("powershell.exe") or "powershell.exe"
        return [pwsh, "-NoLogo"]
    return [os.environ.get("SHELL") or "/bin/sh", "-i"]


def agent_cli_command(
    agent: str, session_id: str = "", folder: str | Path = "", exe: str | Path | None = None
) -> dict:
    """Return the raw interactive CLI command to resume or open a chat's agent in a PTY. `exe`:
    the one Codoh itself runs."""
    given = str(exe or "")
    kind = str(agent or "claude").strip().lower()
    sid = str(session_id or "").strip()
    if kind in ("claude", "code", "api"):
        exe = given or shutil.which("claude") or "claude"
        args = [exe, "--resume", sid] if sid else [exe]
        label = "Claude Code CLI"
    elif kind in ("codex", "chatgpt"):
        exe = given or shutil.which("codex") or "codex"
        args = [exe, "resume", sid] if sid else [exe]
        label = "Codex CLI"
    elif kind in ("antigravity", "gemini", "agy"):
        exe = given or shutil.which("agy") or "agy"
        args = [exe, "--resume", sid] if sid else [exe]
        label = "Antigravity CLI"
    elif kind in ("opencode", "openrouter"):
        exe = given or shutil.which("opencode") or "opencode"
        args = [exe, "-s", sid] if sid else [exe]
        label = "OpenCode CLI"
    else:
        exe = given or shutil.which(kind) or kind
        args = [exe]
        label = f"{kind} CLI"
    return {
        "ok": True,
        "agent": kind,
        "label": label,
        "argv": args,
        "command": subprocess.list2cmdline([Path(args[0]).stem, *args[1:]]),
        "resumed": bool(sid),
        "cwd": str(folder or ""),
    }


def _env_block(env: dict[str, str]) -> str:
    """An environment as Windows wants it: NAME=value, each ended by a zero, sorted."""
    return "".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0"


def _try_start_win_conpty(argv: list[str], cwd: Path, cols: int, rows: int, env: dict):
    """Best-effort Win32 ConPTY via ctypes; returns backend dict or None on fallback."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if not hasattr(k32, "CreatePseudoConsole"):
            return None

        class COORD(ctypes.Structure):
            _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

        class SECURITY_ATTRIBUTES(ctypes.Structure):
            _fields_ = [
                ("nLength", wintypes.DWORD),
                ("lpSecurityDescriptor", wintypes.LPVOID),
                ("bInheritHandle", wintypes.BOOL),
            ]

        class STARTUPINFO(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD),
                ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD),
                ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD),
                ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD),
                ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
                ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE),
                ("hStdError", wintypes.HANDLE),
            ]

        class STARTUPINFOEX(ctypes.Structure):
            _fields_ = [("StartupInfo", STARTUPINFO), ("lpAttributeList", wintypes.LPVOID)]

        class PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("hProcess", wintypes.HANDLE),
                ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD),
            ]

        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        # only the console gets its ends of the pipes, no program started meanwhile
        sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, False)
        in_read, in_write = wintypes.HANDLE(), wintypes.HANDLE()
        out_read, out_write = wintypes.HANDLE(), wintypes.HANDLE()
        if not k32.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), ctypes.byref(sa), 0):
            return None
        if not k32.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), ctypes.byref(sa), 0):
            k32.CloseHandle(in_read)
            k32.CloseHandle(in_write)
            return None

        hpc = wintypes.HANDLE()
        size = COORD(max(20, int(cols)), max(6, int(rows)))
        hr = k32.CreatePseudoConsole(size, in_read, out_write, 0, ctypes.byref(hpc))
        if hr != 0:
            for h in (in_read, in_write, out_read, out_write):
                k32.CloseHandle(h)
            return None

        attr_size = ctypes.c_size_t(0)
        k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(attr_size))
        attr_buf = ctypes.create_string_buffer(attr_size.value)
        if not k32.InitializeProcThreadAttributeList(attr_buf, 1, 0, ctypes.byref(attr_size)):
            k32.ClosePseudoConsole(hpc)
            for h in (in_read, in_write, out_read, out_write):
                k32.CloseHandle(h)
            return None

        PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
        if not k32.UpdateProcThreadAttribute(
            attr_buf,
            0,
            PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
            hpc,
            ctypes.sizeof(hpc),
            None,
            None,
        ):
            k32.DeleteProcThreadAttributeList(attr_buf)
            k32.ClosePseudoConsole(hpc)
            for h in (in_read, in_write, out_read, out_write):
                k32.CloseHandle(h)
            return None

        si = STARTUPINFOEX()
        si.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEX)
        si.StartupInfo.dwFlags = 0x100  # STARTF_USESTDHANDLES, with none: the console's own
        si.lpAttributeList = ctypes.cast(attr_buf, wintypes.LPVOID)
        pi = PROCESS_INFORMATION()
        cmdline = subprocess.list2cmdline(argv)
        EXTENDED_STARTUPINFO_PRESENT = 0x00080000
        ok = k32.CreateProcessW(
            None,
            ctypes.create_unicode_buffer(cmdline),
            None,
            None,
            False,
            EXTENDED_STARTUPINFO_PRESENT | 0x400,  # CREATE_UNICODE_ENVIRONMENT
            ctypes.create_unicode_buffer(_env_block(env)),
            str(cwd),
            ctypes.byref(si.StartupInfo),
            ctypes.byref(pi),
        )
        k32.DeleteProcThreadAttributeList(attr_buf)
        k32.CloseHandle(in_read)
        k32.CloseHandle(out_write)
        if not ok:
            k32.ClosePseudoConsole(hpc)
            k32.CloseHandle(in_write)
            k32.CloseHandle(out_read)
            return None

        def _read_chunk() -> bytes:
            buf = ctypes.create_string_buffer(4096)
            read_n = wintypes.DWORD(0)
            if not k32.ReadFile(out_read, buf, 4096, ctypes.byref(read_n), None):
                return b""
            return buf.raw[: read_n.value]

        # The console stays when its program ends, and then reading would wait forever: whoever
        # is first, the program's end or Close, closes it, and the reader lets go of the rest.
        lock = threading.Lock()
        open_ = {"console": True}

        def _hang_up() -> None:
            with lock:
                if not open_["console"]:
                    return
                open_["console"] = False
            k32.ClosePseudoConsole(hpc)
            k32.CloseHandle(in_write)

        def _wait() -> None:
            k32.WaitForSingleObject(pi.hProcess, 0xFFFFFFFF)
            _hang_up()

        threading.Thread(target=_wait, name="codoh-pty-end", daemon=True).start()

        def _write(data: bytes) -> None:
            written = wintypes.DWORD(0)
            with lock:
                if open_["console"]:
                    k32.WriteFile(in_write, data, len(data), ctypes.byref(written), None)

        def _resize(c: int, r: int) -> None:
            with lock:
                if open_["console"]:
                    k32.ResizePseudoConsole(hpc, COORD(max(20, int(c)), max(6, int(r))))

        def _close() -> None:
            from abdoh_core.proc_tree import kill_tree

            if open_["console"]:
                kill_tree(int(pi.dwProcessId))
            _hang_up()

        def _ended() -> None:  # read to the end: nobody uses these any more
            k32.WaitForSingleObject(pi.hProcess, 5000)
            for handle in (out_read, pi.hThread, pi.hProcess):
                k32.CloseHandle(handle)

        return {
            "kind": "conpty",
            "read": _read_chunk,
            "write": _write,
            "resize": _resize,
            "close": _close,
            "ended": _ended,
        }
    except Exception:
        log.debug("Win32 ConPTY unavailable; falling back to piped shell", exc_info=True)
        return None


def _try_start_posix_pty(argv: list[str], cwd: Path, cols: int, rows: int, env: dict):
    if sys.platform == "win32":
        return None
    try:
        import fcntl
        import pty
        import struct
        import termios

        master_fd, slave_fd = pty.openpty()
        winsize = struct.pack("HHHH", max(6, int(rows)), max(20, int(cols)), 0, 0)
        fcntl.ioctl(slave_fd, termios.TIOCSWINSZ, winsize)
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            close_fds=True,
            start_new_session=True,  # Ctrl+C goes to it
            env=env,
        )
        os.close(slave_fd)

        def _read_chunk() -> bytes:
            try:
                return os.read(master_fd, 4096)
            except OSError:
                return b""

        def _write(data: bytes) -> None:
            os.write(master_fd, data)

        def _resize(c: int, r: int) -> None:
            try:
                ws = struct.pack("HHHH", max(6, int(r)), max(20, int(c)), 0, 0)
                fcntl.ioctl(master_fd, termios.TIOCSWINSZ, ws)
            except OSError:
                pass

        def _close() -> None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                os.close(master_fd)
            except OSError:
                pass

        return {
            "kind": "pty",
            "read": _read_chunk,
            "write": _write,
            "resize": _resize,
            "close": _close,
        }
    except Exception:
        log.debug("POSIX PTY unavailable; falling back to piped shell", exc_info=True)
        return None


def _start_piped_fallback(argv: list[str], cwd: Path, env: dict):
    proc = subprocess.Popen(
        argv,
        cwd=str(cwd),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=NO_WINDOW,
        env=env,
    )

    def _read_chunk() -> bytes:
        if proc.stdout is None:
            return b""
        return proc.stdout.read1(4096)  # what's there, not only when there's enough

    def _write(data: bytes) -> None:
        if proc.stdin is not None:
            proc.stdin.write(data.replace(b"\r", b"\r\n"))
            proc.stdin.flush()

    def _close() -> None:
        try:
            proc.terminate()
        except OSError:
            pass

    return {
        "kind": "pipe",
        "read": _read_chunk,
        "write": _write,
        "resize": lambda c, r: None,
        "close": _close,
    }


class PtyTerminalSession:
    """Persistent interactive PTY terminal session bound to a project folder."""

    def __init__(
        self,
        folder: str | Path,
        term_id: str = "pty1",
        name: str = "Interactive",
        *,
        argv: list[str] | None = None,
        cols: int = 100,
        rows: int = 28,
        backend_factory=None,
        extra_env: dict[str, str] | None = None,
    ) -> None:
        self.id = str(term_id or "pty1")
        self.name = str(name or "Interactive")
        self.root = Path(folder).resolve()
        self.argv = list(argv) if argv else _default_shell()
        self.cols = max(20, int(cols))
        self.rows = max(6, int(rows))
        self._lock = threading.RLock()
        self._chunks: list[dict] = []
        self._seq = 0
        self.rev = 0
        self.running = False
        self.backend_kind = "pending"
        self.address = ""
        self._backend = None
        self._closed = False
        self._factory = backend_factory
        self._env = {**child_env(), "TERM": "xterm-256color", **(extra_env or {})}

    def start(self) -> dict:
        with self._lock:
            if self.running:
                return self.snapshot()
            if self._factory is not None:
                backend = self._factory(self.argv, self.root, self.cols, self.rows)
            else:
                backend = (
                    _try_start_win_conpty(self.argv, self.root, self.cols, self.rows, self._env)
                    or _try_start_posix_pty(self.argv, self.root, self.cols, self.rows, self._env)
                    or _start_piped_fallback(self.argv, self.root, self._env)
                )
            self._backend = backend
            self.backend_kind = str(backend.get("kind") or "pty")
            self.running = True
            self.rev += 1
        threading.Thread(target=self._reader_loop, name=f"codoh-pty-{self.id}", daemon=True).start()
        return self.snapshot()

    def _reader_loop(self) -> None:
        backend = self._backend
        read_fn = backend["read"]
        decoder = codecs.getincrementaldecoder("utf-8")("replace")  # a letter cut in two is whole
        try:
            while True:  # to the end, also after Close: then Windows lets go of the console
                raw = read_fn()
                if not raw:
                    break
                text = decoder.decode(raw)
                if not text or self._closed:
                    continue
                plain = _ANSI_STRIP.sub("", text)
                with self._lock:
                    self._seq += 1
                    self.rev += 1
                    self._chunks.append({"n": self._seq, "ansi": text, "text": plain})
                    if not self.address:
                        self.address = address_in(plain)
                    if len(self._chunks) > MAX_CHUNKS:
                        self._chunks = self._chunks[-MAX_CHUNKS:]
        except Exception:
            log.debug("PTY reader ended for %s", self.id, exc_info=True)
        finally:
            if "ended" in backend:
                backend["ended"]()
            with self._lock:
                self.running = False
                self.rev += 1

    def write(self, data: str) -> dict:
        with self._lock:
            if not self.running or self._backend is None:
                return {"ok": False, "error": "Terminal session is not running."}
            writer = self._backend["write"]
        try:
            writer(str(data).encode("utf-8", errors="replace"))
            return {"ok": True}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def resize(self, cols: int, rows: int) -> dict:
        c, r = max(20, int(cols)), max(6, int(rows))
        with self._lock:
            self.cols, self.rows = c, r
            resizer = self._backend["resize"] if self._backend else None
        if resizer:
            try:
                resizer(c, r)
            except Exception:
                pass
        return {"ok": True, "cols": c, "rows": r}

    def poll(self, since: int = 0) -> dict:
        with self._lock:
            chunks = [dict(c) for c in self._chunks if c["n"] > int(since or 0)]
            return {
                "ok": True,
                "id": self.id,
                "name": self.name,
                "pty": True,
                "backend": self.backend_kind,
                "running": self.running,
                "address": self.address,
                "last": self._seq,
                "rev": self.rev,
                "chunks": chunks,
            }

    def snapshot(self) -> dict:
        return self.poll(0)

    def clear(self) -> dict:
        with self._lock:
            self._chunks.clear()
            self.rev += 1
        return {"ok": True}

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self.running = False
            backend = self._backend
            self._backend = None
            self.rev += 1
        if backend is not None:
            try:
                backend["close"]()
            except Exception:
                pass
