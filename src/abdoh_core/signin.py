"""The page a browser comes back to after a sign-in (ChatGPT, Google, a connector): served on
127.0.0.1 only while the sign-in waits."""

from __future__ import annotations

import html
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class _Server(ThreadingHTTPServer):
    """A thread for each connection: browsers also open some they say nothing on, and one of
    those would keep everything else waiting."""

    allow_reuse_address = False  # with it, Windows shares a port another program listens on


def callback_server(callback: Callable[[str], tuple[int, str]], port: int = 0) -> _Server:
    """`callback(path)` gives the HTTP status and the words for the page. A `port` that's taken:
    any free one."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the standard library's name
            status, words = callback(self.path)
            page = (
                "<!doctype html><meta charset='utf-8'><title>Abdoh</title>"
                "<body style='font-family:system-ui;margin:3em'>"
                f"<h2>Abdoh</h2><p>{html.escape(words)}</p></body>"
            ).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, format, *args) -> None:  # noqa: A002
            pass  # the request line has the sign-in code in it: never logged

    try:
        return _Server(("127.0.0.1", port), Handler)
    except OSError:
        if not port:
            raise
        return _Server(("127.0.0.1", 0), Handler)
