"""Offline unit tests for standalone Codoh desktop API, Tray, Window, and import boundary."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from abdoh_core.audio.devices import Snapshot
from abdoh_core.events import Bus
from abdoh_core.ipc import LocalBridgeClient, LocalBridgeServer
from abdoh_core.web import SHARED_WEB_DIR
from abdoh_core.webview_util import LocalAssetServer
from codoh import logo
from codoh.config import CodohConfig, load_config
from codoh.engine.manager import CodohManager
from codoh.engine.voice import act as by_voice
from codoh.ui.api import CodohApi, CodohUiState
from codoh.ui.app import WEB_DIR, CodohWindow
from codoh.ui.tray import CodohTray, icon_image, status_color, status_key
from codoh.voice_service import CodohVoiceService

SRC_CODOH = Path(__file__).resolve().parents[2] / "src" / "codoh"


class FakeAutostart:
    def __init__(self) -> None:
        self.installed = False
        self.calls: list[tuple[str, str]] = []

    def is_installed(self, cfg) -> bool:
        return self.installed

    def install(self, cfg) -> str:
        self.installed = True
        self.calls.append(("install", cfg.task_name))
        return f"Installed {cfg.task_name}"

    def uninstall(self, cfg) -> str:
        self.installed = False
        self.calls.append(("uninstall", cfg.task_name))
        return f"Removed {cfg.task_name}"


class FakePhoneServer:
    def __init__(self) -> None:
        self.running = False
        self.shared = False
        self.phones = [{"id": "p1", "name": "My Phone"}]

    def state(self) -> dict:
        return {
            "available": True,
            "enabled": self.running,
            "running": self.running,
            "port": 47821,
            "https_port": 8443,
            "phone_terminal": False,
            "phones": list(self.phones),
            "tailscale": {
                "installed": True,
                "signed_in": True,
                "shared": self.shared,
                "address": "",
            },
        }

    def pair_code(self) -> dict:
        return {
            "ok": True,
            "code": "123-456",
            "url": "https://test.ts.net:8443",
            "qr_svg": "<svg/>",
        }

    def unpair(self, phone_id: str) -> dict:
        self.phones = [p for p in self.phones if p["id"] != phone_id]
        return {"ok": True}

    def tailscale_share(self) -> dict:
        self.shared = True
        return {"ok": True, "address": "https://test.ts.net:8443"}

    def tailscale_unshare(self) -> dict:
        self.shared = False
        return {"ok": True}


class FakeEventSlot:
    def __init__(self) -> None:
        self.handlers: list = []

    def __iadd__(self, fn):
        self.handlers.append(fn)
        return self

    def fire(self):
        return [fn() for fn in self.handlers]


class FakeNativeEvents:
    def __init__(self) -> None:
        self.closing = FakeEventSlot()
        self.shown = FakeEventSlot()
        self.minimized = FakeEventSlot()
        self.restored = FakeEventSlot()
        self.maximized = FakeEventSlot()


class FakeNativeWindow:
    def __init__(self, title, **kwargs) -> None:
        self.title = title
        self.kwargs = kwargs
        self.events = FakeNativeEvents()
        self.shown = not kwargs.get("hidden", False)
        self.destroyed = False
        self.restored = 0
        self.maximized = 0
        self.dialog_result = None

    def show(self) -> None:
        self.shown = True

    def hide(self) -> None:
        self.shown = False

    def restore(self) -> None:
        self.restored += 1

    def maximize(self) -> None:
        self.maximized += 1

    def destroy(self) -> None:
        self.destroyed = True

    def create_file_dialog(self, kind, **kwargs):
        return self.dialog_result


class FakeWebview:
    FOLDER_DIALOG = 1
    OPEN_DIALOG = 2

    def __init__(self) -> None:
        self.created: list[FakeNativeWindow] = []

    def create_window(self, title, **kwargs):
        win = FakeNativeWindow(title, **kwargs)
        self.created.append(win)
        return win


class FakePystray:
    class Menu:
        SEPARATOR = object()

        def __init__(self, *items) -> None:
            self.items = items

    class MenuItem:
        def __init__(self, text, action, **kwargs) -> None:
            self.text = text
            self.action = action
            self.kwargs = kwargs

    class Icon:
        def __init__(self, name, icon, title, menu) -> None:
            self.name = name
            self.icon = icon
            self.title = title
            self.menu = menu
            self.notifications: list[tuple[str, str]] = []
            self.updated = 0
            self.stopped = False

        def run(self) -> None:
            pass

        def stop(self) -> None:
            self.stopped = True

        def update_menu(self) -> None:
            self.updated += 1

        def notify(self, text: str, title: str = "") -> None:
            self.notifications.append((text, title))


def _make_api(tmp_path: Path, **extra):
    cfg = CodohConfig(app_dir=tmp_path / "codoh", abdoh_bridge=True)
    mgr = CodohManager(cfg)
    voice = CodohVoiceService(
        cfg,
        ipc_client=LocalBridgeClient("abdoh", directory=tmp_path / "ipc"),
        speaker_factory=lambda _c: type(
            "S", (), {"say": lambda self, t: None, "stop": lambda self: None}
        )(),
    )
    bus = Bus()
    state = CodohUiState(voice_notify=cfg.voice_notify, theme=cfg.theme)
    api = CodohApi(
        cfg,
        mgr,
        voice,
        bus=bus,
        state=state,
        abdoh_client=LocalBridgeClient("abdoh", directory=tmp_path / "ipc"),
        autostart_mod=FakeAutostart(),
        **extra,
    )
    return cfg, mgr, voice, bus, api


def test_a_setting_changed_by_voice_is_done_and_shown_as_on_the_page(tmp_path):
    cfg, mgr, _voice, _bus, api = _make_api(tmp_path)
    assert by_voice(mgr, "setting | theme | neon").said == ""
    assert by_voice(mgr, "setting | start with windows | on").said == ""
    assert cfg.theme == "neon" and api._autostart.installed
    kinds = [kind for kind, _ in api.poll()]
    assert "setting_changed" in kinds  # the page wears it now
    assert kinds.count("settings") == 2  # and an open Settings page shows both


# ----- Parity & boundary tests -----


def test_codoh_api_exposes_every_method_called_by_frontend_scripts():
    """Every call("<name>", ...) in codoh.js, shell.js, and settings.js exists on CodohApi."""
    pattern = re.compile(r'call\(\s*["\']([a-zA-Z0-9_]+)["\']')
    needed: set[str] = set()
    for name in (
        "codoh.js",
        "shell.js",
        "settings.js",
        "call.js",
        "machines.js",
        "customize.js",
        "save.js",
    ):
        src = (WEB_DIR / name).read_text(encoding="utf-8")
        needed.update(pattern.findall(src))
    # Plus dynamic SETUPS calls from codoh.js
    needed.update({"codex_setup", "gemini_setup"})

    missing = sorted(m for m in needed if not callable(getattr(CodohApi, m, None)))
    assert missing == [], f"CodohApi is missing frontend methods: {missing}"


def test_codoh_new_modules_have_zero_abdoh_imports():
    """Strict package boundary: zero imports from `abdoh` anywhere in src/codoh/."""
    offenders: list[str] = []
    for py_file in sorted(SRC_CODOH.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "abdoh" or alias.name.startswith("abdoh."):
                        offenders.append(f"{py_file}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod == "abdoh" or mod.startswith("abdoh."):
                    offenders.append(f"{py_file}: from {mod}")
    assert offenders == [], f"Forbidden abdoh imports found: {offenders}"


# ----- CodohApi behavioral tests -----


def test_codoh_api_workspace_chat_settings_and_links(tmp_path: Path):
    opened_urls: list[str] = []
    toggled_bridge: list[bool] = []
    toggled_phone: list[bool] = []
    cfg, mgr, voice, bus, api = _make_api(
        tmp_path,
        open_url=opened_urls.append,
        on_bridge_toggle=toggled_bridge.append,
        on_phone_toggle=toggled_phone.append,
    )
    try:
        proj = tmp_path / "repo"
        proj.mkdir()

        opened = api.codoh_open_folder(str(proj))
        assert opened["ok"] is True

        created = api.codoh_new_chat(str(proj), mode="ask")
        assert created["ok"] is True
        chat_id = created["chat"]["id"]

        assert api.codoh_rename(chat_id, "Refactored Auth")["ok"] is True
        assert api.codoh_set_mode(chat_id, "auto_edit")["ok"] is True
        assert api.codoh_set_effort(chat_id, "high")["ok"] is True

        chat = api.codoh_chat(chat_id)
        assert chat["ok"] is True
        assert chat["chat"]["title"] == "Refactored Auth"
        assert chat["chat"]["mode"] == "auto_edit"
        assert chat["chat"]["effort"] == "high"

        # Settings persistence + live toggle hooks
        saved = api.save_settings(
            {
                "theme": "dark",
                "voice_notify": False,
                "abdoh_bridge": False,
                "phone": True,
                "steps_at_once": True,
            }
        )
        assert saved["ok"] is True
        reloaded = load_config(cfg.app_dir)
        assert reloaded.theme == "dark"
        assert reloaded.voice_notify is False
        assert reloaded.steps_at_once is True
        assert toggled_bridge == [False]
        assert toggled_phone == [True]

        # Orchestrator setter
        orch = api.set_orchestrator("code", "claude-opus-4-6")
        assert orch["ok"] is True
        assert cfg.orchestrator_account == "code"
        assert cfg.orchestrator_model == "claude-opus-4-6"

        # Safe link opening
        assert api.open_link("https://example.com") is True
        assert api.open_link("file:///C:/Windows/win.ini") is False
        assert api.open_link("javascript:alert(1)") is False
        assert opened_urls == ["https://example.com"]

        # Delete chat cleanly
        assert api.codoh_delete(chat_id)["ok"] is True
    finally:
        voice.close()
        mgr.close_all()


def test_codoh_api_phone_hooks_and_abdoh_link_live_ipc(tmp_path: Path):
    fake_phone = FakePhoneServer()
    ipc_dir = tmp_path / "ipc"
    cfg, mgr, voice, bus, api = _make_api(tmp_path, phone_server=fake_phone)
    try:
        # Phone hooks delegate cleanly to Story 285's future CodohPhoneServer
        assert api.phone_state()["available"] is True
        assert api.phone_pair_code()["code"] == "123-456"
        assert api.phone_tailscale_share()["ok"] is True
        assert api.phone_state()["tailscale"]["shared"] is True
        assert api.phone_unpair("p1")["ok"] is True
        assert api.phone_state()["phones"] == []
        assert api.phone_tailscale_unshare()["ok"] is True

        # Abdoh Link offline
        offline = api.abdoh_link_state()
        assert offline["enabled"] is True
        assert offline["connected"] is False

        # Spin up a real fake Abdoh LocalBridgeServer in tmp ipc_dir
        with LocalBridgeServer(
            "abdoh",
            "0.22.1",
            {
                "/ipc/ping": lambda: {
                    "ok": True,
                    "app": "abdoh",
                    "version": "0.22.1",
                    "listening": True,
                }
            },
            directory=ipc_dir,
        ):
            online = api.abdoh_link_state()
            assert online["connected"] is True
            assert online["version"] == "0.22.1"
            assert online["listening"] is True

        # Autostart & update check
        assert api.autostart_set(True)["ok"] is True
        assert api.app_info()["autostart"] is True
        assert api.autostart_set(False)["ok"] is True
        assert api.app_info()["autostart"] is False
    finally:
        voice.close()
        mgr.close_all()


# ----- CodohTray & CodohWindow tests -----


def test_codoh_tray_status_colors_icons_and_menu_actions():
    assert status_key("idle") == "idle"
    assert status_key("working") == "working"
    assert status_key("waiting for approval") == "waiting"
    assert status_key("Error: failed") == "error"

    assert status_color("idle") == logo.STATUS_COLORS["idle"]
    assert status_color("working") == logo.STATUS_COLORS["working"]
    assert status_color("waiting") == logo.STATUS_COLORS["waiting"]
    assert status_color("error") == logo.STATUS_COLORS["error"]

    img = icon_image("waiting", size=32)
    assert img.size == (32, 32)
    assert img.mode == "RGBA"

    bus = Bus()
    auto = FakeAutostart()
    tray = CodohTray(bus, autostart_mod=auto, voice_on=True, pystray_mod=FakePystray)
    tray.show_status("working", "2 chats working…")
    assert tray.status == "working"
    assert "2 chats working" in tray.icon.title

    tray.toggle_voice()
    assert bus.next_request(timeout=0) == ("voice", False)

    tray.notify("Needs your approval")
    assert tray.icon.notifications == [("Needs your approval", "Codoh")]


def test_codoh_window_closes_to_tray_and_serves_shared_assets(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path / "codoh")
    mgr = CodohManager(cfg)
    voice = CodohVoiceService(
        cfg, ipc_client=LocalBridgeClient("abdoh", directory=tmp_path / "ipc")
    )
    bus = Bus()
    fake_wv = FakeWebview()
    tray = CodohTray(bus, autostart_mod=FakeAutostart(), pystray_mod=FakePystray)
    assets = LocalAssetServer(WEB_DIR, SHARED_WEB_DIR)
    try:
        win = CodohWindow(
            bus,
            cfg,
            mgr,
            voice,
            tray=tray,
            webview_mod=fake_wv,
            asset_server=assets,
        )
        assert win.window.title == "Codoh"
        assert win.window.kwargs["width"] == 1280
        assert win.window.kwargs["height"] == 820
        assert win.is_open() is True

        # Verify LocalAssetServer resolves both Codoh's own web assets and abdoh_core/web
        assert assets.resolve_asset("/index.html") == WEB_DIR / "index.html"
        assert assets.resolve_asset("/shell.js") == WEB_DIR / "shell.js"
        assert assets.resolve_asset("/markdown.js") == SHARED_WEB_DIR / "markdown.js"
        assert assets.resolve_asset("/vendor/katex/katex.min.css") is not None

        # Closing hides to tray instead of destroying
        assert win._on_closing() is False
        assert win.is_open() is False
        assert win.window.destroyed is False

        # codoh_open event brings window back and feeds state
        win.route("codoh_open", "chat-42")
        assert win.is_open() is True
        events = win.api.poll()
        assert ["codoh_open", "chat-42"] in events

        # "open the login chat beside this one": the same
        win._on_closing()
        mgr.on_beside("chat-43")
        win.route("codoh_beside", "chat-43")
        assert win.is_open() is True
        assert ["codoh_beside", "chat-43"] in win.api.poll()

        # pywebview's entry for each answer is let go of (it was 30 to 60 MB a day)
        win.window._callbacks = {"waits": print, **{f"answered{n}": None for n in range(500)}}

        # restart sets restart_requested and destroys window
        bus.emit("restart")
        win._pump()
        assert win.window._callbacks == {"waits": print}
        assert win.restart_requested is True
        assert win.window.destroyed is True
    finally:
        assets.stop()
        voice.close()
        mgr.close_all()


# ----- microphones -----


def test_microphones_are_what_is_plugged_in_now(tmp_path: Path):
    webcam = "Microphone (Lenovo Performance FHD Webcam)"
    laptop = "Microphone Array (Realtek(R) Audio)"
    now = [Snapshot("a", "s", (("a", laptop), ("b", webcam)))]
    # saved when Codoh still listed them cut to 31 characters
    cfg = CodohConfig(app_dir=tmp_path, mic_device=webcam[:31])
    api = CodohApi(cfg, CodohManager(cfg), CodohVoiceService(cfg), devices=lambda: now[0])

    mics = api.microphones()
    assert [(d["name"], d["default"], d["chosen"]) for d in mics["devices"]] == [
        (laptop, True, False),
        (webcam, False, True),
    ]
    assert mics["connected"] is True

    now[0] = Snapshot("a", "s", (("a", laptop),))  # the webcam is unplugged
    mics = api.microphones()
    assert [d["name"] for d in mics["devices"]] == [laptop]
    assert mics["connected"] is False and mics["current"] == webcam[:31]


def test_codoh_only_looks_for_updates_by_itself_while_thats_on(tmp_path):
    asked = []

    def newer(force=False):
        asked.append(force)
        return {"version": "99.0.0", "url": "https://github.com/x"}

    _, _, voice, _, api = _make_api(tmp_path, check_for_update=newer)
    try:
        assert api.get_settings()["check_updates"] is True
        assert api.check_update(False)["version"] == "99.0.0"
        assert api.save_settings({"check_updates": False})["ok"]
        assert api.get_settings()["check_updates"] is False
        assert not api.check_update(False)["available"]  # it doesn't even ask
        assert api.check_update(True)["available"]  # Check updates, pressed
        assert asked == [False, True]
    finally:
        voice.close()


def test_an_e_mail_address_in_a_document_opens_your_mail():
    opened = []
    api = CodohApi.__new__(CodohApi)
    api._open_url = opened.append
    good = ["mailto:sam@example.com", "MAILTO:a.b+c@mail.example.org?subject=Hi%20there"]
    bad = ["mailto:", "mailto:sam", "mailto:sam@example.com?attach=C:/secret.txt",
           "mailto:sam@example.com?subject=a&attachment=x", 'mailto:sam@example.com" /x',
           "ms-settings:", "file:///C:/Windows"]  # fmt: skip
    assert [api.open_link(x) for x in good] == [True, True] and opened == good
    assert not any(api.open_link(x) for x in bad) and opened == good
