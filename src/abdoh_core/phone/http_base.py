"""Reusable localhost HTTP base for Abdoh and Codoh phone PWAs.

Provides security headers (CSP, nosniff, Referrer-Policy, X-Frame-Options), safe static file
resolution across app web files + `SHARED_WEB_DIR`, JSON helpers, Bearer token authentication
against `Phones`, built-in pairing/forget/push routes, QR code SVG generation, and a
localhost-only `PhoneHTTPServer` (`ThreadingHTTPServer`).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import re
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from abdoh_core.phone.devices import Phones, phone_name
from abdoh_core.phone.push import PushProblem
from abdoh_core.ranges import asked
from abdoh_core.text import utf8
from abdoh_core.web import SHARED_SCRIPTS, SHARED_WEB_DIR

log = logging.getLogger(__name__)

HOST = "127.0.0.1"
MAX_JSON = 64 * 1024
MAX_VOICE = 60 * 16000 * 2  # a minute of 16 kHz 16-bit audio
CHUNK = 256 * 1024
LINGER = 2.0  # seconds a refused upload still comes in, so that its answer arrives
PACK_FROM = 1024  # bytes: a smaller answer is one packet anyway
PACK_LEVEL = 4  # nearly as small as the slowest level, in a third of its time
PACKS = ("text/", "application/json", "application/manifest+json", "image/svg+xml")

WORKER = "sw.js"
VERSION = b'const VERSION = "0"'  # in it: the page's own version goes here

_GZIP = re.compile(r"\bgzip\b(?!\s*;\s*q=0(\.0*)?\s*(,|$))", re.IGNORECASE)
_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")

TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".json": "application/json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
}

SECURITY = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self' 'wasm-unsafe-eval'; "
        "connect-src 'self'; "
        "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}

MEDIA_SECURITY = {
    "Content-Security-Policy": (
        "sandbox; default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'"
    ),
    "Cache-Control": "private, max-age=3600",
}

NOT_PAIRED = "This phone isn't paired with Abdoh. Scan the code in Settings → Phone again."
OLD_CODE = "That code doesn't work any more. Make a new one in Settings → Phone."


class BadRequestError(ValueError):
    """Raised when a client sends unreadable or invalid JSON."""


@dataclass
class Response:
    status: int
    body: bytes = b""
    type: str = "application/json"
    headers: dict = field(default_factory=dict)
    path: Path | None = None  # file streamed from disk: from `start`, `size` bytes
    start: int = 0
    size: int = 0
    packed: bytes = b""  # `body` already compressed (a page's file: once, not each time)


def answer(data, status: int = 200) -> Response:
    body = utf8(json.dumps(data, ensure_ascii=False))
    return Response(status, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"})


def file_answer(path: Path, kind: str, extra: dict, headers: dict) -> Response:
    """A file, or the piece of it that was asked for (a video, a PDF)."""
    size, start, status = path.stat().st_size, 0, 200
    length, extra = size, {**extra, "Accept-Ranges": "bytes"}
    try:
        piece = asked(headers.get("range"), size)
    except ValueError:
        return Response(416, b"", kind, {"Content-Range": f"bytes */{size}"})
    if piece is not None:
        start, length, status = piece[0], piece[1] - piece[0] + 1, 206
        extra["Content-Range"] = f"bytes {piece[0]}-{piece[1]}/{size}"
    return Response(status, b"", kind, extra, path=path, start=start, size=length)


def error(status: int, message: str) -> Response:
    return answer({"error": message}, status)


def pack(body: bytes, kind: str) -> bytes:
    """`body` compressed, or b"" when that's no use (it's short, or a picture)."""
    if len(body) < PACK_FROM or not kind.startswith(PACKS):
        return b""
    small = gzip.compress(body, PACK_LEVEL, mtime=0)
    return small if len(small) < len(body) else b""


def light(response: Response, headers: dict) -> Response:
    """The same answer as small as this phone takes it: nothing at all when it still has that
    file, compressed when that makes it smaller. Away from home, sending it is most of the wait."""
    if response.status != 200 or response.path is not None:
        return response
    tag = response.headers.get("ETag")
    if tag and tag.removeprefix("W/") in (headers.get("if-none-match") or ""):
        return Response(304, b"", "", response.headers)
    if not _GZIP.search(headers.get("accept-encoding") or ""):
        return response
    small = response.packed or pack(response.body, response.type)
    if not small:
        return response
    return replace(response, body=small, headers={**response.headers, "Content-Encoding": "gzip"})


def bearer_token(headers: dict) -> str | None:
    value = headers.get("authorization") or ""
    return value[7:].strip() if value[:7].lower() == "bearer " else None


def parse_json(body: bytes, max_bytes: int = MAX_JSON) -> dict:
    raw = body[:max_bytes] if max_bytes else body
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, ValueError):
        raise BadRequestError("That request wasn't readable.") from None
    if not isinstance(data, dict):
        raise BadRequestError("That request wasn't readable.")
    return data


def qr_svg(url: str, *, border: int = 4) -> str:
    """Inline SVG QR code for a phone pairing URL. It has a viewBox and no size of its own, so a
    page can show it at any size without cutting it off (a long address makes a bigger code).
    The border is the 4 modules of white that scanners need around a code."""
    import segno

    return segno.make(url, error="m").svg_inline(
        border=border, dark="#111", light="#fff", omitsize=True
    )


def _safe_under(root: Path, parts: list[str]) -> Path | None:
    base = root.resolve()
    candidate = base.joinpath(*parts).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


class PhoneHTTPBase:
    """Base HTTP application for a paired-phone PWA.

    Handles static assets (app web dir + `SHARED_WEB_DIR`), Bearer auth against `Phones`,
    `POST /api/pair`, `POST /api/forget`, `GET|POST /api/push`, and `GET /api/push/key`.
    Subclasses override `dispatch_api(...)` to implement app-specific endpoints.
    """

    def __init__(
        self,
        phones: Phones,
        web_dir: Path,
        *,
        shared_dir: Path = SHARED_WEB_DIR,
        extra_web_dirs: tuple[Path, ...] = (),
        shared_names: tuple[str, ...] = SHARED_SCRIPTS,
        push=None,
        app_name: str = "Abdoh",
        not_paired_message: str = "",
        old_code_message: str = "",
    ):
        self.phones = phones
        self.web = Path(web_dir)
        self.shared = Path(shared_dir)
        self.extra_web_dirs = tuple(Path(p) for p in extra_web_dirs)
        self.shared_names = tuple(shared_names)
        self.push = push
        self.app_name = app_name
        self.not_paired_message = (
            not_paired_message
            or f"This phone isn't paired with {app_name}. Scan the code in Settings → Phone again."
        )
        self.old_code_message = old_code_message or OLD_CODE
        self._tags: dict[Path, tuple] = {}  # a page's file -> (when changed and how big, its tag)
        self._packed: dict[str, bytes] = {}  # a file's tag -> the file compressed

    def authenticate(self, headers: dict) -> dict | None:
        return self.phones.check(bearer_token(headers))

    def pair_request(self, headers: dict, body: bytes) -> Response:
        data = parse_json(body, MAX_JSON)
        name = data.get("name") or phone_name(headers.get("user-agent", ""))
        key = self.phones.pair(str(data.get("code") or ""), str(name))
        if key is None:
            return error(403, self.old_code_message)
        return answer({"key": key})

    def forget_request(self, phone: dict) -> Response:
        self.phones.remove(phone["id"])
        return answer({"ok": True})

    def push_key_request(self, phone: dict) -> Response:
        push = self._push_store()
        if push is None:
            return error(400, f"{self.app_name} can't send notifications from here.")
        return answer({"ok": True, "key": push.key(), "on": push.has(phone["id"])})

    def push_request(self, method: str, body: bytes, phone: dict) -> Response:
        push = self._push_store()
        if push is None:
            return error(400, f"{self.app_name} can't send notifications from here.")
        if method == "GET":
            return answer({"ok": True, "key": push.key(), "on": push.has(phone["id"])})
        if method != "POST":
            return error(405, "Not allowed.")
        data = parse_json(body, MAX_JSON)
        if data.get("off"):
            push.unsubscribe(phone["id"])
            return answer({"ok": True, "on": False})
        try:
            push.subscribe(phone["id"], data.get("subscription"))
        except PushProblem as e:
            return error(400, str(e))
        return answer({"ok": True, "on": True})

    def _push_store(self):
        return self.push

    def serve_static(self, method: str, route: str) -> Response:
        """Resolve and return a static file from `web_dir` or `shared_dir` safely."""
        if method not in ("GET", "HEAD"):
            return error(405, "Not allowed.")
        decoded = unquote(route)
        if "\\" in decoded or "\x00" in decoded:
            return Response(404, b"Not found.", "text/plain; charset=utf-8")
        name = "index.html" if decoded in ("", "/") else decoded.lstrip("/")
        if name.startswith("shared/"):
            name = name[len("shared/") :]
        parts = name.split("/")
        if not parts or not all(_PART.fullmatch(p) for p in parts):
            return Response(404, b"Not found.", "text/plain; charset=utf-8")

        path: Path | None = None
        is_shared_asset = name in self.shared_names or name.startswith("vendor/")
        if is_shared_asset:
            path = _safe_under(self.shared, parts)
            if path is None:
                for extra in self.extra_web_dirs:
                    path = _safe_under(extra, parts)
                    if path is not None:
                        break
        else:
            if len(parts) == 1 and _NAME.fullmatch(name):
                path = _safe_under(self.web, parts)
            if path is None and len(parts) == 1 and name in self.shared_names:
                path = _safe_under(self.shared, parts)

        if path is None:
            return Response(404, b"Not found.", "text/plain; charset=utf-8")
        kind = TYPES.get(path.suffix)
        if kind is None:
            return Response(404, b"Not found.", "text/plain; charset=utf-8")
        return self._page_file(path, kind)

    def _page_file(self, path: Path, kind: str) -> Response:
        """A page's file with a tag made of what's in it: the phone asks each time ("no-cache"),
        and gets it again only when it changed."""
        body = path.read_bytes()
        if path.name == WORKER:
            body = body.replace(VERSION, b'const VERSION = "%s"' % self.version().encode())
            return Response(200, body, kind, {"Cache-Control": "no-cache"})
        tag = self._tag(path)
        packed = self._packed.get(tag)
        if packed is None:
            packed = self._packed[tag] = pack(body, kind)
        headers = {"Cache-Control": "no-cache", "ETag": f'W/"{tag}"', "Vary": "Accept-Encoding"}
        return Response(200, body, kind, headers, packed=packed)

    def _tag(self, path: Path) -> str:
        """What's in a page's file, as a few letters: read once, and again when it changed."""
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        kept = self._tags.get(path)
        if kept is None or kept[0] != stamp:
            tag = hashlib.sha256(path.read_bytes()).hexdigest()[:20]
            kept = self._tags[path] = (stamp, tag)
        return kept[1]

    def version(self) -> str:
        """The page's version: another one as soon as any file it's made of is another. The
        phone opens the page from its own copy, and this in sw.js tells it there's a newer one."""
        files = list(self.web.iterdir())
        for folder in (self.shared, *self.extra_web_dirs):
            files += [folder / name for name in self.shared_names]
            files += (folder / "vendor").rglob("*")
        found = hashlib.sha256()
        for path in sorted(files):
            if path.suffix in TYPES and path.is_file():
                found.update(f"{path.name} {self._tag(path)}\n".encode())
        return found.hexdigest()[:12]

    def handle_non_api(
        self, method: str, route: str, query: dict, headers: dict
    ) -> Response | None:
        """Hook for subclasses to intercept non-/api/* routes (e.g. /media/*, /share)."""
        return None

    def dispatch_api(
        self, method: str, route: str, query: dict, body: bytes, phone: dict
    ) -> Response:
        """Subclasses override to serve app-specific authenticated /api/* endpoints."""
        return error(404, "Not found.")

    def handle(self, method: str, path: str, headers: dict, body: bytes = b"") -> Response:
        """Handle one HTTP request (`headers` with lowercase keys)."""
        url = urlsplit(path)
        route = url.path
        query = {k: v[-1] for k, v in parse_qs(url.query).items()}
        if not route.startswith("/api/"):
            custom = self.handle_non_api(method, route, query, headers)
            if custom is not None:
                return custom
            return self.serve_static(method, route)
        try:
            if route == "/api/pair":
                if method != "POST":
                    return error(405, "Not allowed.")
                return self.pair_request(headers, body)
            phone = self.authenticate(headers)
            if phone is None:
                return error(401, self.not_paired_message)
            if route == "/api/forget":
                if method != "POST":
                    return error(405, "Not allowed.")
                return self.forget_request(phone)
            if route == "/api/push/key":
                if method != "GET":
                    return error(405, "Not allowed.")
                return self.push_key_request(phone)
            if route == "/api/push":
                return self.push_request(method, body, phone)
            return self.dispatch_api(method, route, query, body, phone)
        except BadRequestError as e:
            return error(400, str(e))


class CountedReader:
    """A reader wrapper that counts bytes consumed (for streaming uploads)."""

    def __init__(self, raw):
        self.raw = raw
        self.count = 0

    def read(self, size: int = -1) -> bytes:
        piece = self.raw.read(size)
        self.count += len(piece)
        return piece


def make_handler(
    app,
    *,
    server_name: str = "Abdoh",
    max_body: int = MAX_VOICE + MAX_JSON,
    security_headers: dict[str, str] | None = None,
    stream_routes: dict[str, Callable[[dict, str, CountedReader, int], Response]] | None = None,
    max_drain: int = 0,
):
    """Build a `BaseHTTPRequestHandler` class wired to `app.handle(...)`."""
    base_security = dict(SECURITY if security_headers is None else security_headers)
    streams = dict(stream_routes or {})

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = server_name
        sys_version = ""
        timeout = 60

        def log_message(self, fmt, *args) -> None:
            log.debug("%s phone: " + fmt, server_name, *args)

        def _serve(self, method: str) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            route = urlsplit(self.path).path
            if method == "POST" and route in streams and length >= 0:
                self._stream(streams[route], length)
                return
            if length < 0 or length > max_body:
                self._send(error(413, "That's too big."), method)
                self._let_go(length)
                return
            body = self.rfile.read(length) if length else b""
            headers = {k.lower(): v for k, v in self.headers.items()}
            try:
                response = app.handle(method, self.path, headers, body)
            except Exception:
                log.exception("The phone page's request failed: %s %s", method, self.path)
                response = error(500, "Something went wrong on your computer.")
            self._send(light(response, headers), method)

        def _stream(self, fn: Callable, length: int) -> None:
            headers = {k.lower(): v for k, v in self.headers.items()}
            reader = CountedReader(self.rfile)
            try:
                response = fn(headers, self.path, reader, length)
            except Exception:
                log.exception("A streamed request from the phone failed")
                response = error(500, "Something went wrong on your computer.")
            left = length - reader.count
            if response.status != 200:
                if response.status != 401 and 0 < left <= max_drain:
                    while left > 0 and (piece := self.rfile.read(min(CHUNK, left))):
                        left -= len(piece)
                self.close_connection = True
            self._send(response, "POST")
            if response.status != 200:
                self._let_go(left)

        def _let_go(self, left: int) -> None:
            """It's answered, but `left` bytes of the request weren't read (below 0: nobody knows
            how many). Closing on them would throw the answer away before it's read, so they come
            in first, looked at by nobody and only for a moment."""
            self.close_connection = True
            end = time.monotonic() + LINGER
            try:
                while left and (wait := end - time.monotonic()) > 0:
                    self.connection.settimeout(wait)
                    piece = self.rfile.read1(min(CHUNK, left) if left > 0 else CHUNK)
                    if not piece:
                        return
                    left -= len(piece) if left > 0 else 0
            except OSError:
                pass  # it hung up, or the moment is over

        def _send(self, response: Response, method: str) -> None:
            self.send_response(response.status)
            for name, value in {**base_security, **response.headers}.items():
                self.send_header(name, value)
            if response.status == 304:  # what it has is still right: no type, no size, no body
                self.end_headers()
                return
            self.send_header("Content-Type", response.type)
            size = response.size if response.path is not None else len(response.body)
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if method == "HEAD":
                return
            if response.path is None:
                self.wfile.write(response.body)
                return
            with open(response.path, "rb") as file:
                file.seek(response.start)
                left = response.size
                while left > 0:
                    piece = file.read(min(CHUNK, left))
                    if not piece:
                        break
                    self.wfile.write(piece)
                    left -= len(piece)

        def do_GET(self) -> None:  # noqa: N802
            self._serve("GET")

        def do_HEAD(self) -> None:  # noqa: N802
            self._serve("HEAD")

        def do_POST(self) -> None:  # noqa: N802
            self._serve("POST")

    return Handler


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"  # Windows would share a port someone listens on
    request_queue_size = 128  # connections that may wait while the computer is busy (not 5)
    daemon_threads = True
    logger = log

    def __init__(self, *args, **kwargs):
        self._lines: set[socket.socket] = set()  # the connections that are open now
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address) -> None:
        self._lines.add(request)
        super().process_request(request, client_address)

    def shutdown_request(self, request) -> None:
        self._lines.discard(request)
        super().shutdown_request(request)

    def hang_up(self) -> None:
        """End the connections that are still open: a phone keeps one between its requests."""
        for line in list(self._lines):
            try:
                line.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # it ended by itself

    def handle_error(self, request, client_address) -> None:
        err = sys.exc_info()[1]
        if isinstance(err, ConnectionError | TimeoutError):
            self.logger.debug("The phone hung up: %s", err)
        else:
            self.logger.exception("The phone page's connection failed")


class PhoneHTTPServer:
    """Localhost-only `ThreadingHTTPServer` wrapper with clean start/stop lifecycle."""

    def __init__(
        self,
        app,
        port: int,
        host: str = HOST,
        *,
        server_name: str = "Abdoh",
        thread_name: str = "abdoh-phone",
        handler_class=None,
        server_class=_QuietThreadingHTTPServer,
    ):
        self.app = app
        self.port = int(port)
        self.host = host
        self.server_name = server_name
        self.thread_name = thread_name
        self._handler_class = handler_class
        self._server_class = server_class
        self._server: ThreadingHTTPServer | None = None

    def start(self) -> None:
        """Bind `self.host:self.port` and start serving in a daemon thread. Raises OSError."""
        handler = self._handler_class or make_handler(self.app, server_name=self.server_name)
        server = self._server_class((self.host, self.port), handler)
        self.port = int(server.server_address[1])
        self._server = server
        thread = threading.Thread(target=server.serve_forever, name=self.thread_name, daemon=True)
        thread.start()
        log.info("The phone page is on http://%s:%d", self.host, self.port)

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()
            server.hang_up()
            log.info("The phone page stopped")

    def __enter__(self) -> PhoneHTTPServer:
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()
