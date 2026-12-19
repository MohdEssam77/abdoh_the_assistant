"""Command-line entry point: `codoh <command>` or `python -m codoh <command>`."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from codoh import __version__
from codoh.config import CodohConfig, load_config, setup_logging


def cmd_say(cfg: CodohConfig, args: argparse.Namespace) -> int:
    from abdoh_core.speech.piper_voice import make_voice

    make_voice(cfg).say(args.text)
    return 0


def cmd_run(cfg: CodohConfig, args: argparse.Namespace) -> int:
    # Full desktop window, tray, voice service, phone server, and IPC lifecycle are wired in
    # Stories 283-286. Keep a clear message until the desktop shell lands.
    print(f"Codoh {__version__} (app_dir={cfg.app_dir})")
    if args.headless:
        print("Headless mode is not yet wired.")
    else:
        print("Desktop window is not yet wired.")
    return 0


def cmd_phone_check(cfg: CodohConfig, args: argparse.Namespace) -> int:
    from abdoh_core.phone.tailscale import Tailscale

    ts = Tailscale(https_port=cfg.phone_https_port)
    state = ts.state(cfg.phone_port)
    print(f"Phone port: 127.0.0.1:{cfg.phone_port} (HTTPS :{cfg.phone_https_port})")
    print(f"Tailscale installed: {state.get('installed')}, signed_in: {state.get('signed_in')}")
    if state.get("address"):
        print(f"Address: {state['address']} (shared={state.get('shared')})")
    return 0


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

    p_say = sub.add_parser("say", help="Speak text through Codoh's configured voice.")
    p_say.add_argument("text", help="Sentence to speak.")
    p_say.set_defaults(func=cmd_say)

    p_phone = sub.add_parser("phone-check", help="Check Codoh's Tailscale phone share status.")
    p_phone.set_defaults(func=cmd_phone_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    cfg = load_config(args.app_dir)
    setup_logging(cfg, console=True, level=logging.DEBUG if args.verbose else logging.INFO)
    return int(args.func(cfg, args))


if __name__ == "__main__":
    sys.exit(main())
