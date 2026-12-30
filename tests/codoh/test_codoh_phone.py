"""Offline unit tests for standalone Codoh Phone PWA (auth, chats, voice, push, server, JS)."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import urllib.request
from pathlib import Path

import pytest

from abdoh_core.phone.http_base import MAX_VOICE
from abdoh_core.phone.push import b64
from abdoh_core.phone.tailscale import Tailscale
from codoh.config import CodohConfig
from codoh.phone import views
from codoh.phone.hub import CodohPhoneHub
from codoh.phone.server import WEB_DIR, CodohPhoneServer
from codoh.ui.api import CodohApi
from codoh.voice_service import CodohVoiceService


class FakeManager:
    """In-memory CodohManager double for offline phone tests."""

    def __init__(self, folder: Path) -> None:
        self.folder = str(folder)
        self.rev = 1
        self.chats_meta = {
            "c1": {
                "id": "c1",
                "title": "Add dark mode",
                "folder": self.folder,
                "agent": "claude",
                "account": "code",
                "model": "opus",
                "mode": "ask",
                "updated": 1000.0,
                "running": True,
                "waiting": True,
                "title_by": "",
            }
        }
        self.chat_items: dict[str, list[dict]] = {
            "c1": [
                {"id": "u1", "kind": "user", "rev": 1, "text": "Add dark mode"},
                {
                    "id": "a1",
                    "kind": "approval",
                    "rev": 1,
                    "tool": "Bash",
                    "kind_of": "command",
                    "title": "pytest -q",
                    "description": "Run tests",
                    "state": "waiting",
                    "suggestions": ["allow_bash"],
                },
            ]
        }
        self.calls: list[tuple] = []

    def state(self) -> dict:
        return {
            "chats": list(self.chats_meta.values()),
            "folders": [{"path": self.folder, "exists": True}],
            "accounts": {"code": {"ready": True, "name": "Claude Code"}},
            "default_account": "code",
            "limited_text": "",
        }

    def models(self) -> dict:
        return {
            "accounts": [
                {
                    "account": "code",
                    "agent": "claude",
                    "name": "Claude Code",
                    "ready": True,
                    "models": [{"id": "opus", "name": "Opus"}],
                }
            ]
        }

    def news(self, known: int = -1, seconds: float = 0.0) -> int:
        return self.rev

    def glance(self, chat_id: str) -> dict:
        found = self.chat(chat_id)
        needs = [i for i in found["items"] if i["kind"] == "approval" and i["state"] == "waiting"]
        return {"status": found["status"], "seconds": 12.0, "needs": needs}

    def chat(self, chat_id: str, since: int = 0, look: bool = True, wait=0.0, seen="") -> dict:
        meta = self.chats_meta.get(chat_id)
        if not meta:
            return {"ok": False, "error": "Chat not found."}
        items = [i for i in self.chat_items.get(chat_id, []) if i.get("rev", 0) > since]
        return {
            "ok": True,
            "chat": meta,
            "rev": self.rev,
            "running": meta["running"],
            "status": "Waiting for you" if meta["waiting"] else "Working",
            "seconds": 12.0,
            "items": items,
            "queue_items": [],
            "paused": False,
        }

    def new_chat(self, folder: str, account: str = "", model: str = "", mode: str = "") -> dict:
        cid = f"c{len(self.chats_meta) + 1}"
        meta = {
            "id": cid,
            "title": "New chat",
            "folder": folder,
            "agent": "claude",
            "account": account or "code",
            "model": model or "opus",
            "mode": mode or "ask",
            "updated": 2000.0,
            "running": False,
            "waiting": False,
        }
        self.chats_meta[cid] = meta
        self.chat_items[cid] = []
        self.calls.append(("new_chat", folder, account, model, mode))
        return {"ok": True, "chat": meta}

    def send(
        self,
        chat_id: str,
        text: str,
        by_phone: bool = False,
        attachments=None,
        route: str = "",
    ) -> dict:
        self.rev += 1
        self.chat_items.setdefault(chat_id, []).append(
            {"id": f"u{self.rev}", "kind": "user", "rev": self.rev, "text": text, "route": route}
        )
        self.calls.append(("send", chat_id, text, by_phone, route, attachments or []))
        return {"ok": True, "rev": self.rev, "route": route or "steer"}

    def answer(self, chat_id: str, item_id: str, decision: str, answers=None) -> dict:
        self.rev += 1
        for item in self.chat_items.get(chat_id, []):
            if item["id"] == item_id:
                item["state"] = "denied" if decision == "deny" else "allowed"
                item["rev"] = self.rev
        if chat_id in self.chats_meta:
            self.chats_meta[chat_id]["waiting"] = False
        self.calls.append(("answer", chat_id, item_id, decision, answers))
        return {"ok": True}

    def stop(self, chat_id: str) -> dict:
        if chat_id in self.chats_meta:
            self.chats_meta[chat_id]["running"] = False
        self.calls.append(("stop", chat_id))
        return {"ok": True}

    def rename(self, chat_id: str, title: str) -> dict:
        if chat_id in self.chats_meta:
            self.chats_meta[chat_id]["title"] = title
        self.calls.append(("rename", chat_id, title))
        return {"ok": True}

    def configure(self, chat_id: str, changes: dict) -> dict:
        if chat_id in self.chats_meta:
            self.chats_meta[chat_id].update(changes)
        self.calls.append(("configure", chat_id, changes))
        return {"ok": True}

    def delete(self, chat_id: str) -> dict:
        self.chats_meta.pop(chat_id, None)
        self.calls.append(("delete", chat_id))
        return {"ok": True}

    def queue_clear(self, chat_id: str) -> dict:
        self.calls.append(("queue_clear", chat_id))
        return {"ok": True}

    def reroute(self, chat_id: str, item_id: str, route: str) -> dict:
        self.calls.append(("reroute", chat_id, item_id, route))
        return {"ok": True}

    def side_to_agent(self, chat_id: str, card_id: str, how: str) -> dict:
        self.calls.append(("side_to_agent", chat_id, card_id, how))
        return {"ok": True}


class FakeTranscriber:
    def __init__(self, text: str = "run pytest on the bridge") -> None:
        self.text = text
        self.calls: list[bytes] = []

    def transcribe(self, audio: bytes) -> str:
        self.calls.append(audio)
        return self.text


def _fake_tailscale(shared: bool = False, port: int = 47821) -> Tailscale:
    state_box = {"shared": shared}

    def run(args, timeout=10.0):
        if args[1] == "status":
            out = json.dumps(
                {
                    "BackendState": "Running",
                    "Self": {"DNSName": "devbox.tail123.ts.net."},
                    "CertDomains": ["devbox.tail123.ts.net"],
                }
            )
            return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")
        if args[1] == "serve" and args[2] == "status":
            if state_box["shared"]:
                out = json.dumps(
                    {
                        "Web": {
                            "devbox.tail123.ts.net:8443": {
                                "Handlers": {"/": {"Proxy": f"http://127.0.0.1:{port}"}}
                            }
                        }
                    }
                )
            else:
                out = json.dumps({"Web": {}})
            return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")
        if args[1] == "serve" and args[-1] == "off":
            state_box["shared"] = False
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    class FakeProc:
        stdout = iter(["Available within your tailnet\n"])

        def wait(self, timeout=5):
            state_box["shared"] = True
            return 0

        def kill(self):
            pass

    return Tailscale(
        exe="tailscale",
        run=run,
        popen=lambda *a, **kw: FakeProc(),
        https_port=8443,
    )


def _make_subscription() -> dict:
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return {
        "endpoint": "https://fcm.googleapis.com/fcm/send/demo-token-123",
        "keys": {"p256dh": b64(pub), "auth": b64(os.urandom(16))},
    }


def _pair(app, server: CodohPhoneServer, name: str = "iPhone") -> dict[str, str]:
    info = server.pair_code()
    assert info["ok"] is True
    assert info["code"]
    assert "#pair=" in info["url"]
    assert "<svg" in info["qr_svg"]
    resp = app.handle(
        "POST",
        "/api/pair",
        {},
        json.dumps({"code": info["code"], "name": name}).encode("utf-8"),
    )
    assert resp.status == 200
    token = json.loads(resp.body)["key"]
    return {"authorization": f"Bearer {token}"}


def test_pairing_auth_state_presence_and_forget(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True)
    mgr = FakeManager(project)
    srv = CodohPhoneServer(cfg, mgr, tailscale=_fake_tailscale())

    # Unauthenticated request rejected with Codoh message
    denied = srv.app.handle("GET", "/api/state", {})
    assert denied.status == 401
    assert "Codoh" in json.loads(denied.body)["error"]

    # Wrong pairing code rejected
    srv.pair_code()
    bad = srv.app.handle("POST", "/api/pair", {}, b'{"code":"ZZZZ-ZZZZ"}')
    assert bad.status == 403

    # Valid pairing succeeds
    auth = _pair(srv.app, srv, "Pixel 9")
    st = srv.app.handle("GET", "/api/state", auth)
    assert st.status == 200
    data = json.loads(st.body)
    assert data["app"] == "Codoh"
    assert data["phone"] == "Pixel 9"
    phone_id = data["phone_id"]

    # Presence marks foreground vs background
    p1 = srv.app.handle("POST", "/api/presence", auth, b'{"visible": true}')
    assert p1.status == 200
    assert srv.hub.here(phone_id) is True
    p2 = srv.app.handle("POST", "/api/presence", auth, b'{"visible": false}')
    assert p2.status == 200
    assert srv.hub.here(phone_id) is False

    # Forget unpairs phone
    fg = srv.app.handle("POST", "/api/forget", auth, b"{}")
    assert fg.status == 200
    assert srv.app.handle("GET", "/api/state", auth).status == 401


def test_chats_long_poll_send_routes_and_approvals(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True)
    mgr = FakeManager(project)
    srv = CodohPhoneServer(cfg, mgr, tailscale=_fake_tailscale())
    auth = _pair(srv.app, srv)

    # Home returns chats, folders, live waiting approval
    home = json.loads(srv.app.handle("GET", "/api/codoh", auth).body)
    assert home["ok"] is True
    assert home["chats"][0]["id"] == "c1"
    assert home["folders"][0]["name"] == "repo"
    assert len(home["live"][0]["needs"]) == 1
    assert home["live"][0]["needs"][0]["suggestions"] is True

    # Send with triage route
    sent = srv.app.handle(
        "POST",
        "/api/codoh/send",
        auth,
        json.dumps({"id": "c1", "text": "check lint too", "route": "steer"}).encode("utf-8"),
    )
    assert sent.status == 200
    assert ("send", "c1", "check lint too", True, "steer", []) in mgr.calls

    # Long-poll chat returns immediately once rev > since
    res = srv.app.handle("GET", "/api/codoh/chat?id=c1&since=1&wait=1", auth)
    assert res.status == 200
    chat_data = json.loads(res.body)
    assert chat_data["rev"] == 2
    assert any(i["text"] == "check lint too" for i in chat_data["items"])

    # Approve waiting card
    ans = srv.app.handle(
        "POST",
        "/api/codoh/answer",
        auth,
        json.dumps({"id": "c1", "item": "a1", "decision": "allow"}).encode("utf-8"),
    )
    assert ans.status == 200
    assert ("answer", "c1", "a1", "allow", None) in mgr.calls

    # Invalid decision rejected
    bad_ans = srv.app.handle(
        "POST",
        "/api/codoh/answer",
        auth,
        json.dumps({"id": "c1", "item": "a1", "decision": "maybe"}).encode("utf-8"),
    )
    assert bad_ans.status == 400

    # New chat in known folder
    made = json.loads(
        srv.app.handle(
            "POST",
            "/api/codoh/new",
            auth,
            json.dumps({"folder": str(project), "text": "hello", "mode": "plan"}).encode("utf-8"),
        ).body
    )
    assert made["ok"] is True and made["chat"] == "c2"
    assert not [c for c in mgr.calls if c[0] == "configure"]  # no effort picked: its own

    # An effort picked on the phone is set before the first message runs
    mgr.calls.clear()
    pick = {"folder": str(project), "text": "hello", "effort": "high"}
    srv.app.handle("POST", "/api/codoh/new", auth, json.dumps(pick).encode("utf-8"))
    done = [c[0] for c in mgr.calls if c[0] in ("configure", "send")]
    assert done == ["configure", "send"]
    assert {"effort": "high"} in [c[2] for c in mgr.calls if c[0] == "configure"]

    # Long-poll home_wait wakes when pulse changes
    current_pulse = views.home(mgr)["pulse"]
    ticks = [0.0]

    def fake_sleep(dt):
        ticks[0] += dt
        mgr.chats_meta["c1"]["title"] = "Updated title"

    polled = views.home_wait(mgr, current_pulse, 2.0, sleep=fake_sleep, clock=lambda: ticks[0])
    assert polled["ok"] is True
    assert polled["chats"][0]["title"] == "Updated title"


def test_mobile_voice_transcription_via_codoh_voice_service(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True)
    mgr = FakeManager(project)
    transcriber = FakeTranscriber("fix the dark mode button")
    voice = CodohVoiceService(cfg, transcriber_factory=lambda _c: transcriber)
    srv = CodohPhoneServer(cfg, mgr, voice=voice, tailscale=_fake_tailscale())
    auth = _pair(srv.app, srv)

    pcm = b"\x01\x02" * 8000  # 0.5s of 16 kHz mono int16 PCM
    resp = srv.app.handle("POST", "/api/voice", auth, pcm)
    assert resp.status == 200
    assert json.loads(resp.body) == {"ok": True, "text": "fix the dark mode button"}
    assert len(transcriber.calls) == 1

    # Alias /api/codoh/dictate also works
    resp2 = srv.app.handle("POST", "/api/codoh/dictate", auth, pcm)
    assert resp2.status == 200
    assert json.loads(resp2.body)["text"] == "fix the dark mode button"

    # Oversized recording rejected
    too_big = srv.app.handle("POST", "/api/voice", auth, b"\x00" * (MAX_VOICE + 2))
    assert too_big.status == 400
    voice.close()


def test_web_push_subscription_and_delivery(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True)
    mgr = FakeManager(project)
    delivered: list[tuple[str, bytes, dict]] = []

    def fake_post(url: str, body: bytes, headers: dict, timeout: float = 15.0) -> int:
        delivered.append((url, body, headers))
        return 201

    srv = CodohPhoneServer(
        cfg,
        mgr,
        tailscale=_fake_tailscale(),
        push_post=fake_post,
        push_run=lambda fn: fn(),  # synchronous for deterministic tests
    )
    auth = _pair(srv.app, srv)
    phone_id = json.loads(srv.app.handle("GET", "/api/state", auth).body)["phone_id"]

    # Subscribe phone for Web Push
    key_resp = json.loads(srv.app.handle("GET", "/api/push/key", auth).body)
    assert key_resp["ok"] is True and key_resp["key"]
    sub = _make_subscription()
    sub_resp = srv.app.handle(
        "POST", "/api/push", auth, json.dumps({"subscription": sub}).encode("utf-8")
    )
    assert sub_resp.status == 200
    assert json.loads(sub_resp.body)["on"] is True

    # Phone foregrounded -> event emitted, push suppressed
    srv.hub.presence(phone_id, True)
    srv.hub.codoh_sent("c1", phone_id)
    assert srv.notify("c1", "Codoh wants to run pytest", away=False) is True
    assert delivered == []

    # Phone backgrounded -> encrypted Web Push delivered
    srv.hub.presence(phone_id, False)
    assert srv.notify("c1", "Codoh is done: all tests pass.", away=True) is True
    assert len(delivered) == 1
    endpoint, payload, headers = delivered[0]
    assert endpoint == sub["endpoint"]
    assert headers["Content-Encoding"] == "aes128gcm"
    assert headers["Authorization"].startswith("vapid t=")
    assert len(payload) > 64

    # Events stream captured both notices
    evs = json.loads(srv.app.handle("GET", "/api/events?after=0&wait=0", auth).body)["events"]
    assert len(evs) == 2
    assert evs[-1]["type"] == "codoh"
    assert evs[-1]["chat"] == "c1"


def test_http_server_tailscale_and_api_wiring(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    # a port of its own: 0 becomes the usual one, where a Codoh that's open here would answer
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    cfg = CodohConfig(
        app_dir=tmp_path / "codoh", phone=False, phone_port=port, phone_https_port=8443
    )
    mgr = FakeManager(project)
    voice = CodohVoiceService(cfg)
    srv = CodohPhoneServer(cfg, mgr, voice=voice, tailscale=_fake_tailscale(port=port))
    api = CodohApi(cfg, mgr, voice, phone_server=srv)

    # Toggle on starts real localhost HTTP server
    res = api.phone_toggle(True)
    try:
        assert res["ok"] is True
        assert srv.running is True
        assert srv.port == port

        # Real HTTP GET for manifest & index over 127.0.0.1
        with urllib.request.urlopen(
            f"http://127.0.0.1:{srv.port}/manifest.webmanifest", timeout=5
        ) as r:
            manifest = json.loads(r.read().decode("utf-8"))
        assert manifest["name"] == "Codoh"
        assert manifest["theme_color"] == "#231f3e"

        # Tailscale share & unshare on :8443
        shared = api.phone_tailscale_share()
        assert shared["ok"] is True
        assert ":8443" in shared["address"]
        assert shared["phone"]["tailscale"]["shared"] is True

        unshared = api.phone_tailscale_unshare()
        assert unshared["ok"] is True
        assert unshared["phone"]["tailscale"]["shared"] is False

        # Theme update propagates to CodohPhoneHub
        api.save_settings({"theme": "dark"})
        assert srv.hub.state()["theme"] == "dark"
    finally:
        api.phone_toggle(False)
        assert srv.running is False
        voice.close()


def test_a_taken_port_is_never_shared_and_says_so(tmp_path):
    """Windows would let two copies of Codoh share it, and a phone could reach the wrong one."""

    def codoh(name, port):
        cfg = CodohConfig(app_dir=tmp_path / name)
        cfg.phone_port = port
        return CodohPhoneServer(cfg, FakeManager(tmp_path), tailscale=_fake_tailscale())

    first = codoh("one", 0)
    first.start()
    second = codoh("two", first.port)
    try:
        with pytest.raises(OSError):
            second.start()
        assert not second.running
        assert f"port {first.port} is taken" in second.state()["error"]
        first.stop()
        for _ in range(3):  # free again at once, also when it's turned off and on
            second.start()
            assert second.running and second.state()["error"] == ""
            url = f"http://127.0.0.1:{second.port}/manifest.webmanifest"
            with urllib.request.urlopen(url, timeout=5) as got:
                assert got.status == 200
            second.stop()
    finally:
        first.stop()
        second.stop()


def test_static_assets_and_icons_served(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh")
    srv = CodohPhoneServer(cfg, FakeManager(project), tailscale=_fake_tailscale())

    for asset in (
        "/",
        "/index.html",
        "/app.css",
        "/codoh.css",
        "/app.js",
        "/codoh.js",
        "/demo.js",
        "/manifest.webmanifest",
        "/sw.js",
        "/icon-180.png",
        "/icon-192.png",
        "/icon-512.png",
        "/markdown.js",
        "/mentions.js",
        "/replies.js",
        "/boxes.js",
        "/graph.js",
        "/logos.js",
        "/themes.js",
        "/spending.js",
        "/kept_page.js",
        "/back.js",
        "/later.js",
        "/owncopy.js",
    ):
        resp = srv.app.handle("GET", asset, {})
        assert resp.status == 200, f"Expected 200 for {asset}, got {resp.status}"
        assert len(resp.body) > 0

    # Every local src/href in index.html resolves
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="([^"]+)"', html)
    for ref in refs:
        assert srv.app.handle("GET", f"/{ref.lstrip('/')}", {}).status == 200

    # the phone keeps every script and style of the page, or none: one that's missing would
    # leave it on an old page for good
    worker = (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    kept = json.loads(re.sub(r",\s*\]", "]", re.search(r"PAGE = (\[.*?\]);", worker, re.S)[1]))
    assert set(refs) <= set(kept)
    for name in kept:
        assert srv.app.handle("GET", f"/{name.removeprefix('./')}", {}).status == 200, name


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
@pytest.mark.parametrize("script", sorted(WEB_DIR.glob("*.js")), ids=lambda p: p.name)
def test_codoh_phone_web_scripts_parse(script: Path):
    done = subprocess.run(
        ["node", "--check", str(script)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_codoh_phone_demo_smoke():
    demo_path = str(WEB_DIR / "demo.js").replace("\\", "\\\\")
    script = f"""
const fs = require("fs");
global.location = {{ search: "?demo", href: "http://demo/" }};
global.window = {{}};
eval(fs.readFileSync("{demo_path}", "utf8"));
(async () => {{
  const api = window.CodohDemo.api;
  const st = await api("GET", "/api/state");
  const home = await api("GET", "/api/codoh");
  const voice = await api("POST", "/api/voice", new ArrayBuffer(16));
  const term = await api("GET", "/api/codoh/term/list?id=c1");
  console.log(JSON.stringify({{
    app: st.app,
    chats: home.chats.length,
    voice_ok: voice.ok && Boolean(voice.text),
    terminals: term.terminals.length,
  }}));
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out == {"app": "Codoh", "chats": 4, "voice_ok": True, "terminals": 1}


def test_hub_long_poll_wakes_on_notify():
    hub = CodohPhoneHub()
    hub.start()
    hub.presence("p1", True)
    hub.codoh_sent("c1", "p1")
    result: dict = {}

    def waiter():
        result.update(hub.events(0, wait=5.0, phone="p1"))

    t = threading.Thread(target=waiter)
    t.start()
    while not hub.here("p1"):
        pass
    hub.notify("c1", "Needs approval")
    t.join(timeout=3.0)
    assert not t.is_alive()
    assert result["events"][0]["text"] == "Needs approval"
    hub.close()


def test_a_phone_call_gets_the_agent_ready_and_closes_it(tmp_path, monkeypatch):
    log = []

    class Brain:
        def __init__(self, *args, **kwargs):
            log.append("made")

        def begin(self):
            log.append("begin")

        def close(self):
            log.append("close")

        def told(self, text):
            log.append(text)

    monkeypatch.setattr("codoh.phone.server.CallBrain", Brain)
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True)
    mgr = FakeManager(tmp_path)
    mgr.ask_ai = None
    srv = CodohPhoneServer(cfg, mgr, tailscale=_fake_tailscale())
    auth = _pair(srv.app, srv)
    for how in ("new=1&chat=c1", "end=1", "new=1&chat=c1"):
        assert srv.app.handle("POST", f"/api/call/turn?{how}", auth, b"").status == 200
    assert log == ["made", "begin", "close", "made", "begin"]
    # what the phone says out loud during the call is part of it
    assert srv.hub.notify("c1", "Codoh is done: The login works.")
    assert log[-1] == "Codoh is done: The login works."
    srv.app.handle("POST", "/api/call/turn?end=1", auth, b"")
    srv.hub.notify("c1", "Codoh asks: Push it?")
    assert log[-1] == "close"  # no call: the phone just shows it


def test_a_phone_call_turn_hears_and_answers(tmp_path):
    project = tmp_path / "repo"
    project.mkdir()
    cfg = CodohConfig(app_dir=tmp_path / "codoh", phone=True)
    mgr = FakeManager(project)
    mgr.state = lambda: {"chats": []}
    mgr.brief_for_abdoh = lambda: ""
    mgr.ask_ai = lambda prompt, seconds=0: "It is idle."
    texts = iter(["what's it doing", "bye"])

    class Says:
        def transcribe(self, audio):
            return next(texts)

    voice = CodohVoiceService(cfg, transcriber_factory=lambda _c: Says())
    srv = CodohPhoneServer(cfg, mgr, voice=voice, tailscale=_fake_tailscale())
    auth = _pair(srv.app, srv)
    pcm = b"\x01\x02" * 8000

    first = json.loads(srv.app.handle("POST", "/api/call/turn?new=1", auth, pcm).body)
    assert first["ok"] and first["text"] == "what's it doing"
    assert "Nothing is running" in first["reply"] and first["hang_up"] is False
    again = json.loads(srv.app.handle("POST", "/api/call/turn", auth, pcm).body)
    assert again["hang_up"] is True
    voice.close()
