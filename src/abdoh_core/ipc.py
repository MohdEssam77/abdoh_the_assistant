"""Authenticated localhost JSON-over-HTTP IPC bridge between Abdoh and Codoh.

Each running app binds an ephemeral `127.0.0.1:0` server with a fresh 256-bit Bearer token and
publishes `<app>.json` atomically into `abdoh_core.paths.ipc_dir()`. Sibling apps discover it
automatically, validate that the PID is alive (cleaning up stale files if dead), and degrade
cleanly when the sibling app is not running.
"""

from __future__ import annotations

import hmac
import inspect
import json
import logging
import os
import re
import secrets
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from abdoh_core.files import write_atomic
from abdoh_core.paths import ipc_dir
from abdoh_core.text import utf8

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
MAX_BODY = 256 * 1024  # 256 KB, unless a route takes more (`limits`)
DEFAULT_GET_TIMEOUT = 2.0
DEFAULT_POST_TIMEOUT = 5.0
# Bypass system/WinINET proxies for localhost IPC so Bearer tokens/audio stay on loopback.
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

_APP_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


class BridgeError(RuntimeError):
    """Typed error raised when an IPC bridge call fails."""

    def __init__(self, message: str, *, status: int = 0):
        super().__init__(message)
        self.status = int(status)


@dataclass(frozen=True)
class DiscoveryRecord:
    """Metadata published in `<ipc_dir>/<app>.json` by a running bridge server."""

    app: str
    pid: int
    port: int
    token: str
    version: str = ""
    exe: str = ""

    def to_dict(self) -> dict:
        return {
            "app": self.app,
            "pid": int(self.pid),
            "port": int(self.port),
            "token": self.token,
            "version": self.version,
            "exe": self.exe,
        }

    @classmethod
    def from_dict(cls, data: object) -> DiscoveryRecord | None:
        if not isinstance(data, dict):
            return None
        try:
            app = str(data["app"]).strip().lower()
            pid = int(data["pid"])
            port = int(data["port"])
            token = str(data["token"]).strip()
        except (KeyError, TypeError, ValueError):
            return None
        if not app or pid <= 0 or not (1 <= port <= 65535) or not token:
            return None
        return cls(
            app=app,
            pid=pid,
            port=port,
            token=token,
            version=str(data.get("version") or ""),
            exe=str(data.get("exe") or ""),
        )


def _clean_app_name(app: str) -> str:
    cleaned = str(app or "").strip().lower()
    if not _APP_NAME.fullmatch(cleaned):
        raise ValueError(f"Invalid IPC app name: {app!r}")
    return cleaned


def discovery_path(app: str, directory: Path | None = None) -> Path:
    """Path to `<app>.json` in `directory` (defaults to `abdoh_core.paths.ipc_dir()`)."""
    base = Path(directory) if directory is not None else ipc_dir()
    return base / f"{_clean_app_name(app)}.json"


def write_discovery(record: DiscoveryRecord, directory: Path | None = None) -> Path:
    """Write `record` atomically and restrict file permissions where supported."""
    path = discovery_path(record.app, directory)
    write_atomic(path, json.dumps(record.to_dict(), indent=2) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def is_pid_alive(pid: int) -> bool:
    """Return True if a process with `pid` is currently running (Windows Win32 + POSIX)."""
    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False

    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid_int)
        if not handle:
            err = ctypes.get_last_error()
            return err == _ERROR_ACCESS_DENIED
        try:
            code = wintypes.DWORD(0)
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok and code.value == _STILL_ACTIVE)
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid_int, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def discover(
    app: str,
    directory: Path | None = None,
    *,
    pid_alive: Callable[[int], bool] | None = None,
) -> DiscoveryRecord | None:
    """Read `<app>.json` and verify its PID is alive; unlink stale/corrupt files cleanly."""
    path = discovery_path(app, directory)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        return None

    try:
        data = json.loads(raw)
    except ValueError:
        path.unlink(missing_ok=True)
        return None

    record = DiscoveryRecord.from_dict(data)
    if record is None:
        path.unlink(missing_ok=True)
        return None

    check = is_pid_alive if pid_alive is None else pid_alive
    if not check(record.pid):
        log.info("Removing stale IPC discovery file for %s (dead PID %d)", record.app, record.pid)
        path.unlink(missing_ok=True)
        return None
    return record


def _takes_argument(fn: Callable) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return True
    for param in sig.parameters.values():
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.VAR_POSITIONAL,
        ):
            return True
    return False


class _QuietIPCServer(ThreadingHTTPServer):
    request_queue_size = 128  # connections that may wait while the app is busy (not 5)
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        err = sys.exc_info()[1]
        if isinstance(err, ConnectionError | TimeoutError):
            log.debug("IPC client disconnected: %s", err)
        else:
            log.exception("IPC server connection error")


class LocalBridgeServer:
    """Authenticated localhost-only (`127.0.0.1:0`) JSON HTTP bridge server.

    `routes` maps either `"/ipc/path"` (matches GET or POST) or `("GET"|"POST", "/ipc/path")`
    to a callable accepting a dict (query params for GET, parsed JSON body for POST) or zero
    arguments, returning either a JSON-serializable `dict` or `(status_code, dict)`.
    """

    def __init__(
        self,
        app: str,
        version: str,
        routes: Mapping[str | tuple[str, str], Callable],
        directory: Path | None = None,
        *,
        exe: str | None = None,
        token: str | None = None,
        limits: Mapping[str, int] | None = None,
    ):
        self.limits = dict(limits or {})  # path: the longest body it takes, in bytes
        self.app = _clean_app_name(app)
        self.version = str(version or "")
        self.directory = Path(directory) if directory is not None else None
        self.exe = sys.executable if exe is None else str(exe)
        self.token = token or secrets.token_urlsafe(32)
        self.port: int = 0
        self.record: DiscoveryRecord | None = None
        self._routes: dict[str | tuple[str, str], tuple[Callable, bool]] = {}
        for key, fn in routes.items():
            if isinstance(key, tuple):
                norm_key: str | tuple[str, str] = (str(key[0]).upper(), str(key[1]))
            else:
                norm_key = str(key)
            self._routes[norm_key] = (fn, _takes_argument(fn))
        self._server: ThreadingHTTPServer | None = None
        self._lock = threading.Lock()

    def _lookup(self, method: str, path: str) -> tuple[Callable, bool] | None:
        hit = self._routes.get((method, path))
        if hit is not None:
            return hit
        return self._routes.get(path)

    def _authorized(self, header: str) -> bool:
        if not header or header[:7].lower() != "bearer ":
            return False
        supplied = header[7:].strip()
        return bool(supplied) and hmac.compare_digest(supplied, self.token)

    def _make_handler(self):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = f"AbdohIPC/{bridge.app}"
            sys_version = ""
            timeout = 30

            def log_message(self, fmt, *args) -> None:
                log.debug("IPC(%s): " + fmt, bridge.app, *args)

            def _send_json(self, status: int, data: dict) -> None:
                raw = utf8(json.dumps(data, ensure_ascii=False))
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                if self.close_connection:
                    self.send_header("Connection", "close")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                self.wfile.flush()

            def _handle(self, method: str) -> None:
                if not bridge._authorized(self.headers.get("Authorization") or ""):
                    self.close_connection = True
                    self._send_json(401, {"ok": False, "error": "Unauthorized."})
                    return

                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1

                url = urlsplit(self.path)
                limit = bridge.limits.get(url.path, MAX_BODY)
                if length < 0 or length > limit:
                    # Drain bounded overages so Windows TCP doesn't RST before the client reads 413.
                    if 0 < length <= limit * 2:
                        left = length
                        while left > 0:
                            chunk = self.rfile.read(min(65536, left))
                            if not chunk:
                                break
                            left -= len(chunk)
                    self.close_connection = True
                    self._send_json(413, {"ok": False, "error": "Payload too large."})
                    return

                found = bridge._lookup(method, url.path)
                if found is None:
                    if length > 0:
                        self.close_connection = True
                    self._send_json(404, {"ok": False, "error": "Not found."})
                    return

                if method == "POST":
                    raw_body = self.rfile.read(length) if length else b""
                    if raw_body:
                        try:
                            payload = json.loads(raw_body.decode("utf-8"))
                        except (UnicodeDecodeError, ValueError):
                            self._send_json(400, {"ok": False, "error": "Invalid JSON payload."})
                            return
                        if not isinstance(payload, dict):
                            self._send_json(400, {"ok": False, "error": "JSON object required."})
                            return
                    else:
                        payload = {}
                else:
                    payload = {k: v[-1] for k, v in parse_qs(url.query).items()}

                fn, takes_arg = found
                try:
                    result = fn(payload) if takes_arg else fn()
                except ValueError as e:
                    self._send_json(400, {"ok": False, "error": str(e)})
                    return
                except Exception:
                    log.exception("IPC(%s) handler failed: %s %s", bridge.app, method, url.path)
                    self._send_json(500, {"ok": False, "error": "Internal IPC error."})
                    return

                if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], int):
                    status, body = result
                    self._send_json(status, body if isinstance(body, dict) else {"result": body})
                elif isinstance(result, dict):
                    self._send_json(200, result)
                else:
                    self._send_json(200, {"ok": True, "result": result})

            def do_GET(self) -> None:  # noqa: N802
                self._handle("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._handle("POST")

        return Handler

    def start(self) -> DiscoveryRecord:
        """Bind `127.0.0.1:0`, publish `<app>.json`, and start serving in a daemon thread."""
        with self._lock:
            if self._server is not None and self.record is not None:
                return self.record
            server = _QuietIPCServer((HOST, 0), self._make_handler())
            self.port = int(server.server_address[1])
            record = DiscoveryRecord(
                app=self.app,
                pid=os.getpid(),
                port=self.port,
                token=self.token,
                version=self.version,
                exe=self.exe,
            )
            write_discovery(record, self.directory)
            self._server = server
            self.record = record
            thread = threading.Thread(
                target=server.serve_forever,
                name=f"abdoh-ipc-{self.app}",
                daemon=True,
            )
            thread.start()
            log.info("IPC bridge for %s listening on http://%s:%d", self.app, HOST, self.port)
            return record

    def stop(self) -> None:
        """Shut down the server and remove `<app>.json` cleanly."""
        with self._lock:
            server, self._server = self._server, None
            record, self.record = self.record, None
        if server is not None:
            server.shutdown()
            server.server_close()
        if record is not None:
            path = discovery_path(record.app, self.directory)
            try:
                existing = DiscoveryRecord.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                existing = None
            if existing is None or (existing.pid == record.pid and existing.token == record.token):
                path.unlink(missing_ok=True)
            log.info("IPC bridge for %s stopped", record.app)

    def __enter__(self) -> LocalBridgeServer:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


class LocalBridgeClient:
    """Client for talking to a sibling app's `LocalBridgeServer` over localhost HTTP."""

    def __init__(
        self,
        target_app: str,
        directory: Path | None = None,
        *,
        pid_alive: Callable[[int], bool] | None = None,
    ):
        self.target_app = _clean_app_name(target_app)
        self.directory = Path(directory) if directory is not None else None
        self._pid_alive = pid_alive

    def info(self) -> DiscoveryRecord | None:
        """Return the sibling app's live `DiscoveryRecord`, or `None` if offline."""
        return discover(self.target_app, self.directory, pid_alive=self._pid_alive)

    def available(self) -> bool:
        """Return True if a live discovery record exists for `target_app`."""
        return self.info() is not None

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        payload: dict | None = None,
        timeout: float = DEFAULT_GET_TIMEOUT,
        limit: int = MAX_BODY,
    ) -> dict:
        """Send an authenticated GET/POST request; raises `BridgeError` on any failure."""
        record = self.info()
        if record is None:
            raise BridgeError(f"{self.target_app} is not running.")
        route = path if path.startswith("/") else f"/{path}"
        url = f"http://{HOST}:{record.port}{route}"
        if params:
            url = f"{url}?{urlencode(params)}"
        headers = {
            "Authorization": f"Bearer {record.token}",
            "Accept": "application/json",
        }
        body: bytes | None = None
        if method.upper() == "POST":
            body = utf8(json.dumps({} if payload is None else payload, ensure_ascii=False))
            if len(body) > limit:
                raise BridgeError(f"Payload exceeds {limit // 1024} KB IPC limit.", status=413)
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with _LOCAL_OPENER.open(req, timeout=float(timeout)) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                err_data = json.loads(e.read().decode("utf-8"))
                if isinstance(err_data, dict):
                    detail = str(err_data.get("error") or "")
            except (OSError, UnicodeDecodeError, ValueError):
                pass
            raise BridgeError(detail or f"IPC HTTP {e.code}", status=e.code) from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise BridgeError(f"Couldn't reach {self.target_app}: {e}") from e
        try:
            parsed = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError) as e:
            raise BridgeError(f"Invalid JSON response from {self.target_app}") from e
        if not isinstance(parsed, dict):
            raise BridgeError(f"Unexpected response shape from {self.target_app}")
        return parsed

    def get(
        self,
        path: str,
        params: dict | None = None,
        timeout: float = DEFAULT_GET_TIMEOUT,
        *,
        raise_on_error: bool = False,
    ) -> dict | None:
        """Send an authenticated GET; returns `None` if offline/failed unless `raise_on_error`."""
        try:
            return self.request("GET", path, params=params, timeout=timeout)
        except BridgeError:
            if raise_on_error:
                raise
            return None

    def post(
        self,
        path: str,
        payload: dict | None = None,
        timeout: float = DEFAULT_POST_TIMEOUT,
        *,
        raise_on_error: bool = False,
        limit: int = MAX_BODY,
    ) -> dict | None:
        """Send an authenticated POST; returns `None` if offline/failed unless `raise_on_error`."""
        try:
            return self.request("POST", path, payload=payload, timeout=timeout, limit=limit)
        except BridgeError:
            if raise_on_error:
                raise
            return None
