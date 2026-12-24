"""The window's page keeps its address from one start to the next: Local Storage belongs to it, so
with a new port each time, everything the page remembered was gone after a restart."""

from __future__ import annotations

import socket

from abdoh_core.webview_util import PAGE_PORTS, LocalAssetServer


def _started(tmp_path):
    return LocalAssetServer(tmp_path, tmp_path, port_file=tmp_path / "app" / "page_port.txt")


def test_the_page_has_the_same_address_after_a_restart(tmp_path):
    with _started(tmp_path) as server:
        first = server.url("index.html")
        assert server.port in PAGE_PORTS
    with _started(tmp_path) as server:
        assert server.url("index.html") == first


def test_a_port_another_program_has_is_never_shared(tmp_path):
    with _started(tmp_path) as server:
        taken = server.port
    with socket.socket() as other:
        other.bind(("127.0.0.1", taken))
        other.listen()
        with _started(tmp_path) as server:
            now = server.port
            assert now != taken
    with _started(tmp_path) as server:  # and stays at the new one
        assert server.port == now


def test_two_at_once_get_two_ports(tmp_path):
    with _started(tmp_path) as one, _started(tmp_path) as two:
        assert one.port != two.port


def test_a_broken_port_file_is_no_problem(tmp_path):
    (tmp_path / "app").mkdir()
    for words in ("", "no", "80", "99999"):
        (tmp_path / "app" / "page_port.txt").write_text(words, encoding="utf-8")
        with _started(tmp_path) as server:
            assert server.port in PAGE_PORTS
