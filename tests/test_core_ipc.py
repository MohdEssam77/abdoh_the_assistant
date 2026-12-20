"""Unit tests for abdoh_core.ipc: localhost auth, discovery, stale cleanup, and timeouts."""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from abdoh_core.ipc import (
    MAX_BODY,
    BridgeError,
    DiscoveryRecord,
    LocalBridgeClient,
    LocalBridgeServer,
    discover,
    discovery_path,
    is_pid_alive,
    write_discovery,
)


def _raw_http(
    port: int,
    path: str,
    *,
    method: str = "GET",
    token: str | None = None,
    body: bytes | None = None,
    content_type: str = "application/json",
) -> tuple[int, dict]:
    headers: dict[str, str] = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=body, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_ipc_authenticated_get_post_and_stop_cleanup(tmp_path):
    spoken: list[str] = []

    def ping():
        return {"ok": True, "app": "abdoh"}

    def echo(query: dict):
        return {"ok": True, "who": query.get("who", "")}

    def speak(payload: dict):
        spoken.append(str(payload.get("text") or ""))
        return {"ok": True, "queued": len(spoken)}

    routes = {
        ("GET", "/ipc/ping"): ping,
        ("GET", "/ipc/echo"): echo,
        ("POST", "/ipc/speak"): speak,
    }
    server = LocalBridgeServer("abdoh", "0.22.0", routes, directory=tmp_path)
    record = server.start()
    disc_file = discovery_path("abdoh", tmp_path)
    try:
        assert disc_file.is_file()
        assert record.app == "abdoh"
        assert record.pid == os.getpid()
        assert record.port > 0
        assert len(record.token) >= 32
        assert record.version == "0.22.0"

        client = LocalBridgeClient("abdoh", directory=tmp_path)
        assert client.available() is True
        assert client.info() == record

        assert client.get("/ipc/ping") == {"ok": True, "app": "abdoh"}
        assert client.get("/ipc/echo", params={"who": "codoh"}) == {"ok": True, "who": "codoh"}
        assert client.post("/ipc/speak", {"text": "Tests passed."}) == {"ok": True, "queued": 1}
        assert spoken == ["Tests passed."]

        # Unknown route returns 404
        status, err_body = _raw_http(record.port, "/ipc/nope", token=record.token)
        assert status == 404 and err_body["ok"] is False

        # Non-JSON POST returns 400
        status, err_body = _raw_http(
            record.port, "/ipc/speak", method="POST", token=record.token, body=b"{not-json"
        )
        assert status == 400 and err_body["ok"] is False
    finally:
        server.stop()

    # Stop removes discovery file cleanly and client reports unavailable
    assert not disc_file.exists()
    client = LocalBridgeClient("abdoh", directory=tmp_path)
    assert client.available() is False
    assert client.get("/ipc/ping") is None
    assert client.post("/ipc/speak", {"text": "late"}) is None
    with pytest.raises(BridgeError, match="not running"):
        client.request("GET", "/ipc/ping")


def test_ipc_rejects_missing_or_wrong_bearer_token_and_oversized_body(tmp_path):
    with LocalBridgeServer(
        "codoh",
        "0.22.0",
        {"/ipc/ping": lambda: {"ok": True}, ("POST", "/ipc/act"): lambda p: {"ok": True}},
        directory=tmp_path,
    ) as server:
        assert server.record is not None
        port = server.record.port
        token = server.record.token

        # Missing Bearer token -> 401
        status, body = _raw_http(port, "/ipc/ping", token=None)
        assert status == 401 and body["ok"] is False

        # Wrong Bearer token -> 401
        status, body = _raw_http(port, "/ipc/ping", token="wrong-token-value")
        assert status == 401 and body["ok"] is False

        # Oversized body (> 256 KB) -> 413
        too_big = b"{" + b"x" * (MAX_BODY + 1024) + b"}"
        status, body = _raw_http(port, "/ipc/act", method="POST", token=token, body=too_big)
        assert status == 413 and body["ok"] is False

        # Client-side guard also rejects > 256 KB payloads
        client = LocalBridgeClient("codoh", directory=tmp_path)
        with pytest.raises(BridgeError) as exc_info:
            client.post("/ipc/act", {"blob": "a" * (MAX_BODY + 1024)}, raise_on_error=True)
        assert exc_info.value.status == 413


def test_ipc_stale_pid_and_corrupt_discovery_cleanup(tmp_path):
    assert is_pid_alive(os.getpid()) is True
    assert is_pid_alive(0) is False
    assert is_pid_alive(-5) is False

    # Stale discovery record with a dead PID is detected and unlinked
    stale = DiscoveryRecord(
        app="codoh", pid=999_999, port=54321, token="stale-token", version="0.22.0", exe=""
    )
    stale_path = write_discovery(stale, directory=tmp_path)
    assert stale_path.is_file()

    assert discover("codoh", directory=tmp_path, pid_alive=lambda _pid: False) is None
    assert not stale_path.exists()

    # Corrupt JSON discovery file is also cleaned up safely
    stale_path.write_text("{broken json", encoding="utf-8")
    assert discover("codoh", directory=tmp_path) is None
    assert not stale_path.exists()


def test_ipc_client_respects_timeout_and_env_dir_override(tmp_path, monkeypatch):
    monkeypatch.setenv("ABDOH_IPC_DIR", str(tmp_path))
    release = threading.Event()

    def slow_handler(_params: dict):
        release.wait(timeout=2.0)
        return {"ok": True}

    with LocalBridgeServer("abdoh", "0.22.0", {"/ipc/slow": slow_handler}) as server:
        assert server.record is not None
        assert (tmp_path / "abdoh.json").is_file()

        client = LocalBridgeClient("abdoh")
        assert client.available() is True

        try:
            # Non-raising get() returns None cleanly on timeout
            assert client.get("/ipc/slow", timeout=0.15) is None
            # raise_on_error=True raises BridgeError on timeout
            with pytest.raises(BridgeError):
                client.get("/ipc/slow", timeout=0.15, raise_on_error=True)
        finally:
            release.set()
