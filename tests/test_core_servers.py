"""The small web servers of both apps: the windows' page, the phone's and the link between them."""

import socket
from http.server import BaseHTTPRequestHandler

import pytest

from abdoh_core import ipc, webview_util
from abdoh_core.phone import http_base


@pytest.mark.parametrize(
    "server_class",
    [
        webview_util._QuietThreadingHTTPServer,
        http_base._QuietThreadingHTTPServer,
        ipc._QuietIPCServer,
    ],
)
def test_while_the_app_is_busy_connections_wait_instead_of_being_refused(server_class):
    """A page opens six at once. One refused was a script missing: a window that stayed empty."""
    server = server_class(("127.0.0.1", 0), BaseHTTPRequestHandler)  # nobody answers yet
    lines = []
    try:
        for _ in range(30):
            lines.append(socket.create_connection(server.server_address, timeout=2))
    except OSError as e:
        pytest.fail(f"Connection {len(lines) + 1} was turned away: {e!r}")
    finally:
        for line in lines:
            line.close()
        server.server_close()
