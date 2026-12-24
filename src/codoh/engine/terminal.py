"""Integrated per-chat terminal sessions for Codoh (Story 221).

Runs commands asynchronously inside the chat's project folder (maintaining a working
directory across ``cd`` commands), streams output lines into a bounded buffer, and
supports cooperative stop/clear/close without spawning a console window. ``exit`` closes the
terminal it's typed in, like in any other.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
import sys
import threading
from pathlib import Path

from abdoh_core.proc import NO_WINDOW
from codoh.engine.project_runs import address_in

log = logging.getLogger(__name__)

MAX_LINES = 2000
MAX_LINE_CHARS = 4000
MAX_TABS = 8
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
_CD_ONLY = re.compile(r"^(?:cd|chdir|set-location|sl)(?:\s+(.*))?$", re.I)
_EXIT = re.compile(r"\s*exit(?:\s+-?\d+)?\s*;?\s*", re.I)


def _strip_ansi(text: str) -> str:
    return _ANSI.sub("", text)


def _shell_command(command: str) -> list[str]:
    if sys.platform == "win32":
        return [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            command,
        ]
    return ["/bin/sh", "-c", command]


class TerminalSession:
    """One interactive command runner scoped to a Codoh chat's project folder."""

    def __init__(self, folder: Path, term_id: str = "t1", name: str = "Terminal 1"):
        self.id = str(term_id or "t1")
        self.name = str(name or "Terminal 1")
        self.root = Path(folder).resolve()
        self.cwd = self.root
        self._lock = threading.RLock()
        self._lines: list[dict] = []
        self._seq = 0
        self.rev = 0
        self.running = False
        self.command = ""
        self.address = ""  # a dev server's local address in the output (story 311)
        self.exit_code: int | None = None
        self._proc: subprocess.Popen | None = None
        self._stopped = False

    def _append(self, kind: str, text: str) -> None:
        clean = _strip_ansi(str(text)).rstrip("\r\n")
        if len(clean) > MAX_LINE_CHARS:
            clean = clean[:MAX_LINE_CHARS] + "…"
        with self._lock:
            self._seq += 1
            self.rev += 1
            self._lines.append({"n": self._seq, "kind": kind, "text": clean})
            if not self.address and kind in ("out", "err"):
                self.address = address_in(clean)
            if len(self._lines) > MAX_LINES:
                self._lines = self._lines[-MAX_LINES:]

    def _cwd_label(self) -> str:
        try:
            rel = self.cwd.relative_to(self.root).as_posix()
            return self.root.name if rel == "." else f"{self.root.name}/{rel}"
        except ValueError:
            return str(self.cwd)

    def _handle_cd(self, arg: str) -> dict:
        raw = str(arg or "").strip()
        if not raw:
            target = self.root
        else:
            if raw.startswith(("/d ", "/D ")):
                raw = raw[3:].strip()
            try:
                parts = shlex.split(raw, posix=False)
                raw = parts[0] if parts else raw
            except ValueError:
                pass
            raw = raw.strip('"').strip("'")
            if raw == "~":
                target = Path.home()
            else:
                candidate = Path(raw).expanduser()
                target = (candidate if candidate.is_absolute() else self.cwd / candidate).resolve()
        if not target.is_dir():
            self._append("err", f"Directory not found: {raw}")
            with self._lock:
                self.exit_code = 1
            return {"ok": True, **self.poll(self._seq - 2)}
        with self._lock:
            self.cwd = target
            self.exit_code = 0
            self.rev += 1
        self._append("meta", f"cwd: {self.cwd}")
        return {"ok": True, "cwd": self._cwd_label(), "cwd_full": str(self.cwd)}

    def run(self, command: str) -> dict:
        cmd = str(command or "").strip()
        if not cmd:
            return {"ok": False, "error": "Enter a command to run."}
        with self._lock:
            if self.running:
                return {"ok": False, "error": "A command is already running. Stop it first."}
            if cmd.lower() in ("clear", "cls"):
                self._lines.clear()
                self.rev += 1
                self.exit_code = 0
                return {"ok": True, "cleared": True}
            self.command = cmd
            self.address = ""
            self.exit_code = None
            self._stopped = False

        self._append("cmd", f"$ {cmd}")
        cd_match = _CD_ONLY.match(cmd)
        if cd_match and not any(sep in cmd for sep in (";", "&&", "||", "|", "\n")):
            return self._handle_cd(cd_match.group(1) or "")

        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("TERM", "dumb")
        try:
            proc = subprocess.Popen(  # noqa: S603 - explicit user terminal command
                _shell_command(cmd),
                cwd=str(self.cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=NO_WINDOW,
            )
        except OSError as e:
            self._append("err", f"Couldn't start command: {e.strerror or e}")
            with self._lock:
                self.exit_code = 1
            return {"ok": False, "error": f"Couldn't start command: {e.strerror or e}"}

        with self._lock:
            self._proc = proc
            self.running = True
            self.rev += 1

        threading.Thread(
            target=self._pump,
            args=(proc,),
            name="codoh-term",
            daemon=True,
        ).start()
        return {"ok": True, "running": True}

    def _pump(self, proc: subprocess.Popen) -> None:
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                self._append("out", line)
        except Exception:
            log.debug("Codoh terminal stream closed", exc_info=True)
        finally:
            try:
                code = proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                code = proc.wait()
            with self._lock:
                stopped = self._stopped
                if stopped:
                    self._append("meta", "[Stopped]")
                elif code != 0:
                    self._append("err", f"[Exited with code {code}]")
                if self._proc is proc:
                    self._proc = None
                self.running = False
                self.exit_code = code
                self.rev += 1

    def stop(self) -> dict:
        with self._lock:
            proc = self._proc
            if proc is None or not self.running:
                return {"ok": True, "stopped": False}
            self._stopped = True
        try:
            if sys.platform == "win32":
                done = subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=5,
                    creationflags=NO_WINDOW,
                )
                if done.returncode != 0:
                    proc.kill()
            else:
                proc.terminate()
        except Exception:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.kill()
        except OSError:
            pass
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
        return {"ok": True, "stopped": True}

    def clear(self) -> dict:
        with self._lock:
            self._lines.clear()
            self.rev += 1
        return {"ok": True}

    def summary(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "name": self.name,
                "cwd": self._cwd_label(),
                "cwd_full": str(self.cwd),
                "running": self.running,
                "exit_code": self.exit_code,
                "address": self.address,
            }

    def poll(self, since: int = 0) -> dict:
        with self._lock:
            since = int(since or 0)
            lines = [item for item in self._lines if item["n"] > since]
            return {
                "ok": True,
                "id": self.id,
                "name": self.name,
                "rev": self.rev,
                "seq": self._seq,
                "cwd": self._cwd_label(),
                "cwd_full": str(self.cwd),
                "running": self.running,
                "command": self.command,
                "exit_code": self.exit_code,
                "address": self.address,
                "lines": lines,
                "reset": since > self._seq,
            }

    def close(self) -> None:
        self.stop()


class TerminalManager:
    """Owns one or more concurrent TerminalSessions per Codoh chat id."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, dict[str, TerminalSession]] = {}
        self._counters: dict[str, int] = {}

    def _ensure_chat(self, chat_id: str, folder: Path) -> dict[str, TerminalSession]:
        resolved = Path(folder).resolve()
        tabs = self._sessions.get(chat_id)
        if tabs:
            first = next(iter(tabs.values()))
            if first.root != resolved:
                stale = list(tabs.values())
                self._sessions.pop(chat_id, None)
                self._counters.pop(chat_id, None)
                for s in stale:
                    s.close()
                tabs = None
        if not tabs:
            self._counters[chat_id] = 1
            created = TerminalSession(resolved, term_id="t1", name="Terminal 1")
            tabs = {"t1": created}
            self._sessions[chat_id] = tabs
        return tabs

    def session(self, chat_id: str, folder: Path, term_id: str = "") -> TerminalSession:
        with self._lock:
            tabs = self._ensure_chat(chat_id, folder)
            if term_id and term_id in tabs:
                return tabs[term_id]
            return next(iter(tabs.values()))

    def list_sessions(self, chat_id: str, folder: Path) -> list[dict]:
        with self._lock:
            tabs = self._ensure_chat(chat_id, folder)
            return [s.summary() for s in tabs.values()]

    def new_session(self, chat_id: str, folder: Path, name: str = "") -> dict:
        with self._lock:
            tabs = self._ensure_chat(chat_id, folder)
            if len(tabs) >= MAX_TABS:
                return {
                    "ok": False,
                    "error": f"You can open up to {MAX_TABS} terminals per chat.",
                }
            num = self._counters.get(chat_id, len(tabs)) + 1
            self._counters[chat_id] = num
            term_id = f"t{num}"
            label = str(name or "").strip()[:30] or f"Terminal {num}"
            created = TerminalSession(Path(folder).resolve(), term_id=term_id, name=label)
            tabs[term_id] = created
            return {
                "ok": True,
                "terminal": created.summary(),
                "terminals": [s.summary() for s in tabs.values()],
            }

    def run(self, chat_id: str, folder: Path, command: str, term_id: str = "") -> dict:
        """A command in one of the chat's terminals. `exit` closes it (and stops what runs
        there): {"closed": True, "terminals": those left}."""
        session = self.session(chat_id, folder, term_id=term_id)
        if _EXIT.fullmatch(str(command or "")):
            return {**self.close_session(chat_id, session.id), "term_id": session.id}
        return {**session.run(command), "term_id": session.id}

    def close_session(self, chat_id: str, term_id: str) -> dict:
        removed: TerminalSession | None = None
        with self._lock:
            tabs = self._sessions.get(chat_id)
            if tabs and term_id in tabs:
                removed = tabs.pop(term_id)
                if not tabs:
                    self._sessions.pop(chat_id, None)
                    self._counters.pop(chat_id, None)
            remaining = [s.summary() for s in (self._sessions.get(chat_id) or {}).values()]
        if removed is not None:
            removed.close()
        return {
            "ok": True,
            "closed": removed is not None,
            "terminals": remaining,
            "active_id": remaining[0]["id"] if remaining else "",
        }

    def close(self, chat_id: str) -> None:
        with self._lock:
            tabs = self._sessions.pop(chat_id, None)
            self._counters.pop(chat_id, None)
        if tabs:
            for s in tabs.values():
                s.close()

    def close_all(self) -> None:
        with self._lock:
            all_sessions = [s for tabs in self._sessions.values() for s in tabs.values()]
            self._sessions.clear()
            self._counters.clear()
        for session in all_sessions:
            session.close()
