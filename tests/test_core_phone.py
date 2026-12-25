"""Unit tests for abdoh_core.phone: multi-port Tailscale isolation and PhoneHTTPBase."""

from __future__ import annotations

import gzip
import http.client
import json
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request

import pytest

from abdoh_core.phone.devices import Phones
from abdoh_core.phone.http_base import (
    VERSION,
    WORKER,
    PhoneHTTPBase,
    PhoneHTTPServer,
    Response,
    answer,
    error,
    make_handler,
    qr_svg,
)
from abdoh_core.phone.push import KEYS_FILE, PushStore
from abdoh_core.phone.tailscale import Tailscale
from abdoh_core.web import SHARED_WEB_DIR

STATUS = {
    "BackendState": "Running",
    "Self": {"DNSName": "laptop.tail.ts.net.", "HostName": "laptop"},
    "CertDomains": ["laptop.tail.ts.net"],
}


class _FakeRun:
    def __init__(self, status=STATUS, serve=None):
        self.status = status
        self.serve = serve or {}
        self.calls: list[list[str]] = []

    def __call__(self, args, timeout=10):
        self.calls.append(args[1:])
        if args[1:3] == ["status", "--json"]:
            out = json.dumps(self.status)
        elif args[1:4] == ["serve", "status", "--json"]:
            out = json.dumps(self.serve)
        else:
            out = ""
        return subprocess.CompletedProcess(args, 0, out, "")


class _FakeProc:
    def __init__(self, lines, code=0):
        self.stdout = iter(lines)
        self.code = code
        self.killed = False

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.code


# ----- Multi-port Tailscale isolation -----


def test_tailscale_custom_https_port_address_and_state():
    serve_both = {
        "TCP": {"443": {"HTTPS": True}, "8443": {"HTTPS": True}},
        "Web": {
            "laptop.tail.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:47811"}}},
            "laptop.tail.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:47821"}}},
        },
    }
    abdoh_ts = Tailscale(exe="tailscale.exe", run=_FakeRun(serve=serve_both), https_port=443)
    codoh_ts = Tailscale(exe="tailscale.exe", run=_FakeRun(serve=serve_both), https_port=8443)

    a_state = abdoh_ts.state(47811)
    assert a_state["address"] == "https://laptop.tail.ts.net"
    assert a_state["https_port"] == 443
    assert a_state["shared"] is True

    c_state = codoh_ts.state(47821)
    assert c_state["address"] == "https://laptop.tail.ts.net:8443"
    assert c_state["https_port"] == 8443
    assert c_state["shared"] is True


def test_tailscale_shared_never_cross_detects_ports():
    only_443 = {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {
            "laptop.tail.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:47811"}}},
        },
    }
    codoh_ts = Tailscale(exe="tailscale.exe", run=_FakeRun(serve=only_443), https_port=8443)
    assert codoh_ts.shared(47821) is False
    assert codoh_ts.shared(47811) is False  # :443 rule must NOT satisfy :8443

    only_8443 = {
        "TCP": {"8443": {"HTTPS": True}},
        "Web": {
            "laptop.tail.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:47821"}}},
        },
    }
    abdoh_ts = Tailscale(exe="tailscale.exe", run=_FakeRun(serve=only_8443), https_port=443)
    codoh_ts2 = Tailscale(exe="tailscale.exe", run=_FakeRun(serve=only_8443), https_port=8443)
    assert abdoh_ts.shared(47811) is False
    assert abdoh_ts.shared(47821) is False  # :8443 rule must NOT satisfy :443
    assert codoh_ts2.shared(47821) is True


def test_tailscale_share_and_unshare_scope_to_https_port():
    started: list[list[str]] = []

    def fake_popen(args, **kwargs):
        started.append(args)
        return _FakeProc(["Available within your tailnet:\n"])

    run = _FakeRun()
    codoh_ts = Tailscale(exe="tailscale.exe", run=run, popen=fake_popen, https_port=8443)
    assert codoh_ts.share(47821) == {"ok": True}
    assert started[0][1:] == ["serve", "--bg", "--https=8443", "http://127.0.0.1:47821"]

    assert codoh_ts.unshare() is True
    assert run.calls == [["serve", "--https=8443", "off"]]


# ----- PhoneHTTPBase & PhoneHTTPServer -----


class _MiniCodohPhoneApp(PhoneHTTPBase):
    def dispatch_api(
        self, method: str, route: str, query: dict, body: bytes, phone: dict
    ) -> Response:
        if method == "GET" and route == "/api/ping":
            return answer({"ok": True, "app": self.app_name, "phone": phone["name"]})
        if method == "GET" and route == "/api/long":
            return answer({"text": "The tests pass again. " * 400})
        if method == "GET" and route == "/api/picture":
            return Response(200, b"\xff\xd8" + b"x" * 5000, "image/jpeg")
        return super().dispatch_api(method, route, query, body, phone)


def test_phone_http_base_auth_pairing_push_traversal_and_shared_assets(tmp_path):
    web_dir = tmp_path / "web"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<h1>Codoh Phone</h1>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret-data", encoding="utf-8")

    phones = Phones(tmp_path / "phones.json")
    push = PushStore(phones, tmp_path / KEYS_FILE, post=lambda *a: 201, run=lambda fn: fn())
    app = _MiniCodohPhoneApp(
        phones, web_dir, shared_dir=SHARED_WEB_DIR, push=push, app_name="Codoh"
    )

    # Unauthenticated API call is rejected with 401
    res = app.handle("GET", "/api/ping", {})
    assert res.status == 401
    assert "Codoh" in json.loads(res.body)["error"]

    # Wrong pairing code rejected with 403
    code = phones.new_code()
    bad_pair = app.handle("POST", "/api/pair", {}, json.dumps({"code": "XXXX-YYYY"}).encode())
    assert bad_pair.status == 403

    # Valid pairing code returns Bearer key
    good_pair = app.handle(
        "POST",
        "/api/pair",
        {"user-agent": "Mozilla/5.0 (iPhone)"},
        json.dumps({"code": code}).encode(),
    )
    assert good_pair.status == 200
    key = json.loads(good_pair.body)["key"]
    auth = {"authorization": f"Bearer {key}"}

    # Authenticated domain endpoint succeeds
    ping = app.handle("GET", "/api/ping", auth)
    assert ping.status == 200
    assert json.loads(ping.body) == {"ok": True, "app": "Codoh", "phone": "iPhone"}

    # Push key endpoint works
    push_key = app.handle("GET", "/api/push/key", auth)
    assert push_key.status == 200
    assert json.loads(push_key.body)["key"] == push.key()

    # App static file + SHARED_WEB_DIR fallback both work
    idx = app.handle("GET", "/", {})
    assert idx.status == 200 and b"Codoh Phone" in idx.body
    md = app.handle("GET", "/markdown.js", {})
    assert md.status == 200 and len(md.body) > 100
    katex = app.handle("GET", "/vendor/katex/katex.min.css", {})
    assert katex.status == 200

    # Path traversal and disallowed files are blocked cleanly
    for bad_path in (
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/vendor/../../secret.txt",
        "/..\\secret.txt",
        "/__init__.py",
    ):
        assert app.handle("GET", bad_path, {}).status == 404, bad_path

    # Forget unpairs the phone immediately
    assert app.handle("POST", "/api/forget", auth).status == 200
    assert app.handle("GET", "/api/ping", auth).status == 401

    # QR SVG helper produces valid inline SVG
    svg = qr_svg("https://laptop.tail.ts.net:8443/#pair=ABCD-EFGH")
    assert svg.startswith("<svg") and "</svg>" in svg
    # it scales to the page's box instead of being cut off by it (a long address: a bigger code)
    tag = svg[: svg.index(">")]
    assert "viewBox=" in tag and " width=" not in tag and " height=" not in tag


def test_phone_http_server_live_round_trip(tmp_path):
    web_dir = tmp_path / "web"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("ok", encoding="utf-8")
    phones = Phones(tmp_path / "phones.json")
    code = phones.new_code()
    key = phones.pair(code, "Phone")
    app = _MiniCodohPhoneApp(phones, web_dir, shared_dir=SHARED_WEB_DIR, app_name="Codoh")

    with PhoneHTTPServer(app, port=0, server_name="Codoh") as srv:
        assert srv.port > 0
        base = f"http://127.0.0.1:{srv.port}"

        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            assert resp.read() == b"ok"
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("X-Frame-Options") == "DENY"

        req = urllib.request.Request(f"{base}/api/ping", headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read())["ok"] is True

        try:
            urllib.request.urlopen(f"{base}/api/ping", timeout=5)
            raise AssertionError("Expected 401")
        except urllib.error.HTTPError as e:
            assert e.code == 401


BROWSER = {"Accept-Encoding": "gzip, deflate, br"}


def _phone_page(tmp_path):
    """A phone page's server, a function that asks it over one kept connection, and its folder."""
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<p>Codoh</p>", encoding="utf-8")
    (web / "app.js").write_text("const words = 'the page';\n" * 200, encoding="utf-8")
    (web / "icon.png").write_bytes(b"\x89PNG" + b"x" * 5000)
    phones = Phones(tmp_path / "phones.json")
    key = phones.pair(phones.new_code(), "Phone")
    server = PhoneHTTPServer(_MiniCodohPhoneApp(phones, web, app_name="Codoh"), port=0)
    server.start()
    line = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)

    def ask(path, **headers):
        sent = {"Authorization": f"Bearer {key}"}
        sent.update({name.replace("_", "-"): value for name, value in headers.items()})
        line.request("GET", path, headers=sent)
        found = line.getresponse()
        return found, found.read()

    def close():
        line.close()
        server.stop()

    return ask, web, close


def test_turning_the_phone_off_ends_a_connection_thats_open(tmp_path):
    """A phone keeps its connection between requests: it went on being answered on it."""
    phones = Phones(tmp_path / "phones.json")
    key = phones.pair(phones.new_code(), "Phone")
    server = PhoneHTTPServer(_MiniCodohPhoneApp(phones, tmp_path, app_name="Codoh"), port=0)
    server.start()
    line = http.client.HTTPConnection("127.0.0.1", server.port, timeout=30)
    line.auto_open = 0  # stay on this one connection
    line.connect()
    try:
        line.request("GET", "/api/ping", headers={"Authorization": f"Bearer {key}"})
        assert line.getresponse().read()
        server.stop()
        with pytest.raises((OSError, http.client.HTTPException)):
            line.request("GET", "/api/ping", headers={"Authorization": f"Bearer {key}"})
            line.getresponse()
    finally:
        line.close()


def test_a_phone_gets_long_answers_compressed(tmp_path):
    ask, _, close = _phone_page(tmp_path)
    try:
        plain, long = ask("/api/long")
        assert plain.getheader("Content-Encoding") is None  # it didn't say it can take it
        found, small = ask("/api/long", **BROWSER)
        assert found.getheader("Content-Encoding") == "gzip"
        assert int(found.getheader("Content-Length")) == len(small) < len(long) / 10
        assert gzip.decompress(small) == long
        assert found.getheader("Cache-Control") == "no-store"
        assert ask("/api/long", Accept_Encoding="gzip;q=0, br")[1] == long  # it said no
        # short ones and pictures wouldn't get smaller
        for path in ("/api/ping", "/api/picture"):
            found, body = ask(path, **BROWSER)
            assert found.status == 200 and found.getheader("Content-Encoding") is None, path
            assert body
    finally:
        close()


def test_a_phone_isnt_sent_the_page_files_it_still_has(tmp_path):
    ask, web, close = _phone_page(tmp_path)
    try:
        for path in ("/app.js", "/icon.png", "/"):
            found, body = ask(path, **BROWSER)
            assert found.status == 200 and body
            assert found.getheader("Cache-Control") == "no-cache"  # it asks each time...
            again, nothing = ask(path, If_None_Match=found.getheader("ETag"), **BROWSER)
            assert (again.status, nothing) == (304, b""), path  # ... and has it already
            assert again.getheader("Content-Length") is None  # not "it's empty now"
            assert again.getheader("Content-Security-Policy")
        first, packed = ask("/app.js", **BROWSER)
        assert gzip.decompress(packed) == (web / "app.js").read_bytes()
        # another version of Codoh: the changed file comes, the others are still right
        (web / "app.js").write_text("const words = 'another page';\n" * 200, encoding="utf-8")
        found, packed = ask("/app.js", If_None_Match=first.getheader("ETag"), **BROWSER)
        assert found.status == 200 and found.getheader("ETag") != first.getheader("ETag")
        assert gzip.decompress(packed) == (web / "app.js").read_bytes()
    finally:
        close()


def test_the_phone_learns_of_a_newer_page_from_its_worker(tmp_path):
    """The page opens from the phone's own copy. sw.js carries the page's version, so it's
    another file as soon as anything the page is made of is another."""
    ask, web, close = _phone_page(tmp_path)
    try:
        (web / "sw.js").write_text('const VERSION = "0";\n', encoding="utf-8")

        def version():
            found, body = ask("/sw.js", **BROWSER)
            assert found.status == 200 and found.getheader("Cache-Control") == "no-cache"
            return re.fullmatch(rb'const VERSION = "([0-9a-f]{12})";\s*', body)[1]

        first = version()
        assert version() == first  # nothing changed: the phone goes on with what it has
        (web / "app.js").write_text("const words = 'newer';\n", encoding="utf-8")
        second = version()
        assert second != first
        (web / "notes.txt").write_text("not a part of the page", encoding="utf-8")
        assert version() == second
        (web / "index.html").write_text("<p>Codoh 2</p>", encoding="utf-8")
        assert version() not in (first, second)
    finally:
        close()


@pytest.mark.parametrize("app", ["abdoh", "codoh"])
def test_both_workers_have_a_place_for_the_version(app):
    worker = SHARED_WEB_DIR.parent.parent / app / "phone" / "web" / WORKER
    assert worker.read_bytes().count(VERSION) == 1


@pytest.mark.parametrize("route, says", [("/api/up", "Not linked."), ("/api/x", "too big")])
def test_a_refused_upload_still_gets_its_answer(tmp_path, route, says):
    """Closing on what wasn't read yet makes Windows throw the answer away."""
    app = PhoneHTTPBase(Phones(tmp_path / "phones.json"), tmp_path)
    refuse = {"/api/up": lambda *_: error(401, "Not linked.")}
    handler = make_handler(app, max_body=1000, stream_routes=refuse)
    with PhoneHTTPServer(app, 0, handler_class=handler) as server:
        for _ in range(5):
            with socket.create_connection(("127.0.0.1", server.port), 5) as line:
                head = f"POST {route} HTTP/1.1\r\nHost: x\r\nContent-Length: 200000\r\n\r\n"
                line.sendall(head.encode() + b"x" * 200_000)
                time.sleep(0.05)  # it reads its answer only when all of it is sent
                got = b""
                while piece := line.recv(4096):
                    got += piece
            assert says in got.decode()
