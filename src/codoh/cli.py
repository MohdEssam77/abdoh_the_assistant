"""Command-line entry point: `codoh <command>` or `python -m codoh <command>`."""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from abdoh_core import proc
from abdoh_core.audio.devices import DeviceWatch
from abdoh_core.away import Presence
from abdoh_core.events import Bus
from abdoh_core.files import renew_settings
from abdoh_core.instance import InstanceLock, ask_running_instance_to_show
from codoh import __version__
from codoh.config import CodohConfig, load_config, setup_logging
from codoh.engine.manager import CodohManager
from codoh.migrate import migrate_from_abdoh
from codoh.ui import autostart_config
from codoh.voice_service import CodohVoiceService

log = logging.getLogger(__name__)

LOCK_DIR = Path.home() / ".codoh"
SETTINGS_RENEWED = (
    "Codoh's settings file was damaged, so it started with the standard settings. "
    "The old one is still in its folder."
)


def _default_phone_server(cfg: CodohConfig, manager: CodohManager, voice: CodohVoiceService):
    """Discover Story 285's CodohPhoneServer when present, else return None cleanly."""
    try:
        from codoh.phone.server import CodohPhoneServer
    except ImportError:
        return None
    return CodohPhoneServer(cfg, manager, voice=voice)


def _default_ipc_server(cfg: CodohConfig, manager: CodohManager, bus: Bus):
    """Discover Story 286's CodohIpcServer when present, else return None cleanly."""
    try:
        from codoh.ipc_server import CodohIpcServer
    except ImportError:
        return None
    return CodohIpcServer(cfg, manager, bus=bus)


def _relaunch_self() -> None:
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "run", "--show"]
    else:
        cmd = [sys.executable, "-m", "codoh", "run", "--show"]
    subprocess.Popen(cmd)


def cmd_say(cfg: CodohConfig, args: argparse.Namespace) -> int:
    from abdoh_core.speech.piper_voice import make_voice

    make_voice(cfg).say(args.text)
    return 0


def run_codoh(
    cfg: CodohConfig,
    *,
    show: bool = False,
    minimized: bool = False,
    headless: bool = False,
    app_dir_arg: Path | None = None,
    state_dir: Path | None = None,
    phone_factory: Callable | None = None,
    ipc_factory: Callable | None = None,
    keep_agents_new: bool = True,
    broken: list | None = None,
    folder: str = "",
    started: Callable | None = None,
) -> int:
    """Start standalone Codoh: single-instance lock, first-run migration, manager, voice,
    optional phone/IPC servers, tray, and desktop window. `folder`: a project to open.
    `started(phone server)`: without a window, called once it all runs."""
    del show  # default UI mode is visible unless minimized or headless
    lock_dir = Path(state_dir) if state_dir is not None else LOCK_DIR
    lock = InstanceLock(lock_dir, name="codoh")
    if not lock.acquire():
        if not minimized and not headless:
            ask_running_instance_to_show(lock_dir, name="codoh", folder=folder)
        log.info("Codoh is already running.")
        return 0

    try:
        renewed = renew_settings(cfg.config_path, broken or [])
        migrated = migrate_from_abdoh(cfg.app_dir)
        if migrated.get("migrated"):
            log.info(
                "Migrated legacy Abdoh Codoh data (%d chats, config=%s)",
                migrated.get("chats", 0),
                migrated.get("config", False),
            )
            cfg = load_config(app_dir_arg)

        bus = Bus()
        voice = CodohVoiceService(cfg)

        window_ref: list = []

        def is_window_open() -> bool:
            return bool(window_ref and window_ref[0].is_open())

        def is_window_focused() -> bool:
            return bool(window_ref and window_ref[0].is_focused())

        def on_notice(text: str, still=None, chat: str = "") -> None:
            voice.speak_notice(text, still=still, chat=chat)
            bus.emit("codoh_notice", text)

        manager = CodohManager(cfg)
        manager.on_notice = on_notice
        manager.window_open = is_window_open
        manager.window_focused = is_window_focused
        manager.away = Presence().away
        manager.page_open = not headless
        # cloud tasks that went on while Codoh was closed
        threading.Thread(target=manager.resume_cloud, name="codoh-cloud", daemon=True).start()
        updates_stop = threading.Event()
        manager.keep_models_new(updates_stop)  # the model lists are asked again each hour
        manager.keep_tidy(updates_stop)  # agents nobody uses are closed, usage kept fresh
        if keep_agents_new:
            manager.keep_agents_new(updates_stop)  # new models show without you updating

        make_phone = phone_factory if phone_factory is not None else _default_phone_server
        phone_server = make_phone(cfg, manager, voice)
        if phone_server is not None:
            if hasattr(phone_server, "hub") and hasattr(phone_server.hub, "notify"):
                manager.on_phone_notice = phone_server.hub.notify
            elif hasattr(phone_server, "notify"):
                manager.on_phone_notice = phone_server.notify
            if cfg.phone and hasattr(phone_server, "start"):
                try:
                    phone_server.start()
                except Exception:
                    log.exception("Couldn't start Codoh phone server")

            if hasattr(phone_server, "machines"):  # the other computers' news
                phone_server.machines.start()

        make_ipc = ipc_factory if ipc_factory is not None else _default_ipc_server
        ipc_server = make_ipc(cfg, manager, bus)
        if ipc_server is not None and cfg.abdoh_bridge and hasattr(ipc_server, "start"):
            try:
                ipc_server.start()
            except Exception:
                log.exception("Couldn't start Codoh IPC server")

        def on_phone_toggle(enabled: bool) -> None:
            if phone_server is None:
                return
            if enabled and hasattr(phone_server, "start"):
                phone_server.start()
            elif not enabled and hasattr(phone_server, "stop"):
                phone_server.stop()

        def on_bridge_toggle(enabled: bool) -> None:
            if ipc_server is None:
                return
            if enabled and hasattr(ipc_server, "start"):
                ipc_server.start()
            elif not enabled and hasattr(ipc_server, "stop"):
                ipc_server.stop()

        if renewed:
            on_notice(SETTINGS_RENEWED)

        tray = None
        window = None
        restart = False
        watch_stop = threading.Event()
        try:
            if headless:
                lock.serve(lambda: bus.emit("show"))
                log.info("Codoh %s running in headless mode (app_dir=%s)", __version__, cfg.app_dir)
                if started is not None:
                    started(phone_server)
                try:
                    while True:
                        req = bus.next_request(timeout=0.1)
                        if req is not None and req[0] == "quit":
                            return 0
                        for kind, _val in bus.pending_events():
                            if kind == "quit":
                                return 0
                except KeyboardInterrupt:
                    return 0
            else:
                from codoh.ui.app import CodohWindow
                from codoh.ui.tray import CodohTray

                tray = CodohTray(
                    bus,
                    autostart_cfg=autostart_config(cfg.app_dir),
                    voice_on=cfg.voice_notify,
                )
                window = CodohWindow(
                    bus,
                    cfg,
                    manager,
                    voice,
                    start_hidden=minimized,
                    tray=tray,
                    phone_server=phone_server,
                    on_bridge_toggle=on_bridge_toggle,
                    on_phone_toggle=on_phone_toggle,
                )
                window_ref.append(window)

                def on_devices(_old, _new) -> None:
                    voice.devices_changed()
                    bus.emit("devices")

                DeviceWatch(on_devices).start(watch_stop)
                lock.serve(lambda: bus.emit("show"), lambda path: bus.emit("open_folder", path))
                if folder:
                    bus.emit("open_folder", folder)
                tray.start()
                window.mainloop()
                restart = bool(window.restart_requested)
        finally:
            watch_stop.set()
            updates_stop.set()
            if ipc_server is not None and hasattr(ipc_server, "stop"):
                try:
                    ipc_server.stop()
                except Exception:
                    log.debug("Couldn't stop Codoh IPC server", exc_info=True)
            if phone_server is not None and hasattr(phone_server, "stop"):
                try:
                    if hasattr(phone_server, "machines"):
                        phone_server.machines.stop()
                    phone_server.stop()
                except Exception:
                    log.debug("Couldn't stop Codoh phone server", exc_info=True)
            if tray is not None:
                tray.stop()
            voice.close()
            manager.close_all()

        if restart:
            _relaunch_self()
        return 0
    finally:
        lock.release()


def cmd_run(cfg: CodohConfig, args: argparse.Namespace) -> int:
    return run_codoh(
        cfg,
        show=bool(args.show),
        minimized=bool(args.minimized),
        headless=bool(args.headless),
        app_dir_arg=args.app_dir,
        broken=args.broken,
    )


def folder_said(words: str) -> str:
    """The folder of `codoh open "<folder>"`, "" when there's none there. Explorer's "C:\\" ends
    with \\", which Windows reads as a quote: C:" comes in."""
    path = str(words or "").strip().strip('"')
    if len(path) == 2 and path[1] == ":":
        path += "\\"  # the drive itself, not the folder it was in last
    return str(Path(path).resolve()) if path and Path(path).is_dir() else ""


def cmd_open(cfg: CodohConfig, args: argparse.Namespace) -> int:
    folder = folder_said(args.folder)
    if not folder:
        print(f"There's no folder {args.folder}")
        return 1
    return run_codoh(cfg, app_dir_arg=args.app_dir, broken=args.broken, folder=folder)


def cmd_phone_check(cfg: CodohConfig, args: argparse.Namespace) -> int:
    from abdoh_core.phone.devices import FILE, Phones
    from abdoh_core.phone.tailscale import Tailscale

    ts = Tailscale(https_port=cfg.phone_https_port)
    state = ts.state(cfg.phone_port)
    paired = len(Phones(cfg.app_dir / FILE).own())
    print(f"Phone app enabled: {cfg.phone} (paired phones: {paired})")
    print(f"Phone port: 127.0.0.1:{cfg.phone_port} (HTTPS :{cfg.phone_https_port})")
    print(f"Tailscale installed: {state.get('installed')}, signed_in: {state.get('signed_in')}")
    if state.get("address"):
        print(f"Address: {state['address']} (shared={state.get('shared')})")
    return 0


def cmd_mcp_stdio(_cfg: CodohConfig, _args: argparse.Namespace) -> int:
    """Serve Codoh's JSON-RPC 2.0 MCP tools over stdin/stdout (one JSON message per line). The
    open Codoh does the work: a second one on the same chats would get in its way."""
    from abdoh_core.ipc import LocalBridgeClient
    from codoh.engine.mcp import relay

    # Codoh.exe has no console, so Python gives it no stdin and stdout: the pipes are there
    with (
        open(0, encoding="utf-8", errors="replace", closefd=False) as asked,
        open(1, "w", encoding="utf-8", newline="\n", closefd=False) as answers,
    ):
        relay(asked, answers, LocalBridgeClient("codoh"))
    return 0


def cmd_serve(cfg: CodohConfig, args: argparse.Namespace) -> int:
    """Codoh without a window, used from its phone page (in any browser), and by other programs
    over MCP. It's the same Codoh, so the window and this can't be open at the same time."""
    ran: list[bool] = []

    def make_phone(cfg: CodohConfig, manager: CodohManager, voice: CodohVoiceService):
        from codoh.phone.server import CodohPhoneServer

        cfg.phone = True
        cfg.phone_port = args.port or cfg.phone_port
        return CodohPhoneServer(cfg, manager, voice=voice, host=args.host)

    def started(phone) -> None:
        ran.append(bool(phone.running))
        if not phone.running:
            print(phone.error or "The page couldn't start.")
            return
        pair = phone.pair_code()
        print(f"Codoh runs at http://{args.host}:{phone.port}")
        print(f"Pair a browser (this link works once, for 30 minutes): {pair['url']}")
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print("Anyone in this network can reach that page, and it isn't encrypted: Tailscale "
                  "(Settings, Phone App) or an SSH tunnel is safer.")  # fmt: skip
        print("Ctrl+C ends it.", flush=True)

    code = run_codoh(cfg, headless=True, app_dir_arg=args.app_dir, broken=args.broken,
                     phone_factory=make_phone, started=started)  # fmt: skip
    if not ran:
        print("Codoh is open already: close it first, or use its phone page.")
        return 1
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codoh",
        description="Codoh — standalone multi-agent coding workbench.",
    )
    parser.add_argument("--version", action="version", version=f"codoh {__version__}")
    parser.add_argument(
        "--app-dir",
        type=Path,
        default=None,
        help="Override Codoh's data directory (defaults to CODOH_HOME or ~/.codoh).",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="Launch Codoh.")
    p_run.add_argument("--show", action="store_true", help="Show the window immediately.")
    p_run.add_argument("--minimized", action="store_true", help="Start minimized to the tray.")
    p_run.add_argument("--headless", action="store_true", help="Run without opening a window.")
    p_run.set_defaults(func=cmd_run)

    p_open = sub.add_parser("open", help="Open a folder in Codoh, with its latest chat.")
    p_open.add_argument("folder", help="The project's folder.")
    p_open.set_defaults(func=cmd_open)

    p_say = sub.add_parser("say", help="Speak text through Codoh's configured voice.")
    p_say.add_argument("text", help="Sentence to speak.")
    p_say.set_defaults(func=cmd_say)

    p_phone = sub.add_parser("phone-check", help="Check Codoh's Tailscale phone share status.")
    p_phone.set_defaults(func=cmd_phone_check)

    p_mcp = sub.add_parser("mcp-stdio", help="Run Codoh as a stdio JSON-RPC 2.0 MCP server.")
    p_mcp.set_defaults(func=cmd_mcp_stdio)

    p_serve = sub.add_parser("serve", help="Run Codoh without a window: use it in a browser.")
    p_serve.add_argument(
        "--host", default="127.0.0.1", help="Where it listens (this computer only)."
    )
    p_serve.add_argument("--port", type=int, default=0, help="Its port (47821).")
    p_serve.set_defaults(func=cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    proc.keep_libraries_private()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    args.broken = []
    cfg = load_config(args.app_dir, broken=args.broken)
    setup_logging(cfg, console=True, level=logging.DEBUG if args.verbose else logging.INFO)
    for error in args.broken:
        log.warning("%s can't be used: %s", cfg.config_path, error)
    return int(args.func(cfg, args))


if __name__ == "__main__":
    sys.exit(main())
