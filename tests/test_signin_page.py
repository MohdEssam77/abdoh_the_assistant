"""The page a sign-in comes back to (abdoh_core.signin)."""

import contextlib
import socket
import threading

import httpx

from abdoh_core.signin import callback_server


@contextlib.contextmanager
def serving(callback, port=0):
    server = callback_server(callback, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def test_a_silent_connection_doesnt_keep_the_sign_in_waiting():
    """Chrome opens one or two before it asks for the page. Before: they came first, and the
    page after "Allow" never loaded."""
    with serving(lambda path: (200, f"Signed in <{path}>")) as port:
        with socket.create_connection(("127.0.0.1", port)):
            r = httpx.get(f"http://127.0.0.1:{port}/callback?code=1", timeout=3)
    assert r.status_code == 200 and "Signed in &lt;/callback?code=1&gt;" in r.text


def test_a_port_another_program_has_isnt_shared_with_it():
    with socket.create_server(("127.0.0.1", 0)) as other:
        taken = other.getsockname()[1]
        with serving(lambda path: (200, "Abdoh"), taken) as port:
            assert port != taken
            assert "Abdoh" in httpx.get(f"http://127.0.0.1:{port}/", timeout=3).text
