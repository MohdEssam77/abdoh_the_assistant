"""Start the real Abdoh or Codoh in a profile of its own, silent, next to running ones.

Everything it keeps goes into the profile's folder. Abdoh gets no microphone and no speech model,
so it can't hear or answer you; nothing is spoken and the phone's page is off. The window can be
driven over the debugging port (Playwright's connect_over_cdp).
Usage: python scripts/real_app.py abdoh|codoh <profile folder> [debugging port] [--hidden]
"""

import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = {
    "abdoh": "setup_done: true\ntts_engine: 'off'\nhotkey: ''\nphone: false\n",
    "codoh": "setup_done: true\ntts_engine: 'off'\nphone: false\nvoice_notify: false\n"
    "update_agents: false\nabdoh_bridge: false\n",
}


def use_profile(room: Path, app: str) -> Path:
    """Everything a home folder has, in `room`. The app's own folder."""
    home = room / app
    for name in ("APPDATA", "LOCALAPPDATA"):
        os.environ[name] = str(home / name.lower())
    # "~" only for Python: with USERPROFILE changed, the web view doesn't open its port
    usual = os.path.expanduser
    os.path.expanduser = lambda path: (
        str(home) + os.fspath(path)[1:] if os.fspath(path)[:1] == "~" else usual(path)
    )
    own = home / "settings"
    os.environ["ABDOH_HOME"] = str(own if app == "abdoh" else home / "no-abdoh")
    os.environ["CODOH_HOME"] = str(own if app == "codoh" else home / "no-codoh")
    os.environ["ABDOH_IPC_DIR"] = str(home / "ipc")
    os.environ["ABDOH_MODELS_DIR"] = str(home / "models")
    for folder in (own, home / "appdata", home / "localappdata", home / "ipc", home / "models"):
        folder.mkdir(parents=True, exist_ok=True)
    if not (own / "config.yaml").exists():
        (own / "config.yaml").write_text(SETTINGS[app], encoding="utf-8")
    return own


class NoMicrophone:
    def __init__(self, *_, **__):
        self._never = threading.Event()

    def start(self):
        pass

    stop = close = start

    def read(self) -> bytes:
        self._never.wait(0.1)
        return bytes(3200)

    def recent(self) -> bytes:
        return b""


def start_abdoh(hidden: bool) -> int:
    import abdoh.audio.mic
    import abdoh.audio.stt
    import abdoh.audio.wakeword
    import abdoh.gpu
    from abdoh import cli

    def none(*_, **__):
        raise RuntimeError("not in a test profile")

    abdoh.audio.mic.Microphone = NoMicrophone
    abdoh.audio.stt.make_transcriber = none
    abdoh.audio.wakeword.load_wake_engine = none
    return cli.main(["run"] if hidden else ["run", "--show"])


def start_codoh(own: Path, hidden: bool) -> int:
    from codoh import cli
    from codoh.config import load_config, setup_logging

    cfg = load_config(own)
    setup_logging(cfg)
    return cli.run_codoh(cfg, minimized=hidden, app_dir_arg=own, state_dir=own / "state",
                         keep_agents_new=False)  # fmt: skip


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    app, room = args[0], Path(args[1]).resolve()
    own = use_profile(room, app)
    sys.path.insert(0, str(ROOT / "src"))
    import webview

    if len(args) > 2:
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(args[2])
    hidden = "--hidden" in sys.argv
    return start_abdoh(hidden) if app == "abdoh" else start_codoh(own, hidden)


if __name__ == "__main__":
    sys.exit(main())
