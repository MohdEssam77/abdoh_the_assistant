"""Talking JSON-RPC to an agent's server over its stdin and stdout (Codex's `app-server`).

One JSON object per line, as JSON-RPC 2.0 without the "jsonrpc" field: requests ({id, method,
params}) and their answers ({id, result} or {id, error}), notifications ({method, params}), and
requests from the server ({id, method, params}: an approval, a question) that the client
answers with `respond`. Requests wait for their answer; everything else goes to `on_message`
in the order it came, on the reader's thread.
"""

import json
import logging
import subprocess
import tempfile
import threading
from collections.abc import Callable

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)


class AppServerError(Exception):
    """The server said no, didn't answer, or isn't running. `code`: JSON-RPC's error code;
    `gone`: the server isn't running (any more)."""

    def __init__(self, message: str, code: int | None = None, data=None, gone: bool = False):
        super().__init__(message)
        self.code = code
        self.data = data
        self.gone = gone


class AppServer:
    def __init__(
        self,
        command: list[str],
        cwd,
        env: dict | None,
        on_message: Callable[[dict], None],
        on_exit: Callable[[str], None] = lambda detail: None,
        popen=subprocess.Popen,
        name: str = "agent",
        jsonrpc: bool = False,
    ):
        self.name = name
        self._jsonrpc = jsonrpc  # every message says "jsonrpc": "2.0" (ACP); Codex's leave it out
        self._on_message = on_message
        self._on_exit = on_exit
        self._lock = threading.Lock()
        self._dead = False
        self._numbers = 0
        self._waiting: dict[int, list] = {}  # id -> [event, answer]
        self._stderr = tempfile.TemporaryFile()
        try:
            self._proc = popen(
                command,
                cwd=cwd,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._stderr,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW,
            )  # OSError when it can't start
        except Exception:
            self._stderr.close()
            self._stderr = None
            raise
        threading.Thread(target=self._read, name=f"abdoh-{name}-rpc", daemon=True).start()

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _write(self, message: dict) -> None:
        if self._jsonrpc:
            message = {"jsonrpc": "2.0", **message}
        line = json.dumps(message, ensure_ascii=False) + "\n"
        with self._lock:
            proc = self._proc
            if proc is None or proc.stdin is None:
                raise AppServerError(f"{self.name} isn't running", gone=True)
            try:
                proc.stdin.write(line)
                proc.stdin.flush()
            except (OSError, ValueError) as e:
                raise AppServerError(f"{self.name} isn't running", gone=True) from e

    def request(self, method: str, params: dict | None = None, timeout: float = 30.0):
        """Ask and wait for the answer's `result`. Raises AppServerError."""
        with self._lock:
            if self._dead or self._proc is None:
                raise AppServerError(f"{self.name} isn't running", gone=True)
            self._numbers += 1
            number = self._numbers
            waiting = self._waiting[number] = [threading.Event(), None]
        try:
            self._write({"id": number, "method": method, "params": params or {}})
            if not waiting[0].wait(timeout):
                raise AppServerError(f"{self.name} didn't answer {method}")
        finally:
            with self._lock:
                self._waiting.pop(number, None)
        answer = waiting[1] or {}
        if "error" in answer:
            error = answer.get("error") or {}
            raise AppServerError(
                str(error.get("message") or f"{method} failed"),
                error.get("code"),
                error.get("data"),
            )
        if answer.get("gone"):
            raise AppServerError(f"{self.name} stopped", gone=True)
        return answer.get("result")

    def notify(self, method: str, params: dict | None = None) -> None:
        message = {"method": method}
        if params is not None:
            message["params"] = params
        self._write(message)

    def respond(self, request_id, result: dict) -> None:
        """The answer to one of the server's requests."""
        self._write({"id": request_id, "result": result})

    def respond_error(self, request_id, code: int, message: str) -> None:
        """No to one of the server's requests."""
        self._write({"id": request_id, "error": {"code": code, "message": message}})

    def _read(self) -> None:
        proc = self._proc
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "method" not in message and "id" in message:  # an answer to us
                    with self._lock:  # taken out: an answer that came stays the answer
                        waiting = self._waiting.pop(message["id"], None)
                    if waiting is not None:
                        waiting[1] = message
                        waiting[0].set()
                    continue
                try:
                    self._on_message(message)
                except Exception:
                    log.exception("Couldn't handle %s from %s", message.get("method"), self.name)
        except (OSError, ValueError):
            pass
        finally:
            self._wake_dead()
        self._on_exit(self.error_text())

    def _wake_dead(self) -> None:
        with self._lock:
            self._dead = True
            waiting = list(self._waiting.values())
            self._waiting.clear()
        for event_answer in waiting:  # nobody waits forever for a server that's gone
            event_answer[1] = {"gone": True}
            event_answer[0].set()

    def error_text(self) -> str:
        """The end of what the server wrote to stderr (once it's gone)."""
        try:
            proc = self._proc
            stderr = self._stderr
            if proc is not None:
                proc.wait(timeout=5)
            if stderr is None:
                return ""
            stderr.seek(0)
            return stderr.read().decode("utf-8", "replace").strip()[-800:]
        except Exception:
            return ""

    def close(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
            stderr, self._stderr = self._stderr, None
            self._dead = True
            waiting = list(self._waiting.values())
            self._waiting.clear()
        for event_answer in waiting:
            event_answer[1] = {"gone": True}
            event_answer[0].set()
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)
            except Exception:
                log.debug("Couldn't stop %s cleanly", self.name, exc_info=True)
            for stream in (proc.stdin, proc.stdout):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:  # noqa: S110 - already gone
                    pass
        if stderr is not None:
            try:
                stderr.close()
            except Exception:  # noqa: S110 - already gone
                pass
