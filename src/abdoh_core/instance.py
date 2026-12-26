"""Single-instance lock and localhost signal socket so a second launch can show the window."""

from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)


LONGEST = 32 * 1024 * 3  # bytes of a folder's path, at most


def _is_folder(path: str) -> bool:
    return Path(path).is_absolute() and Path(path).is_dir()


def _let_it_come_to_the_front() -> None:
    """Windows only lets an app come up over the others when the one in front says so: this
    start may (you just clicked it), so it passes that on."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)


class InstanceLock:
    """Holds an OS file lock on ``<state_dir>/<name>.lock`` while the app runs."""

    def __init__(self, state_dir: Path, name: str = "abdoh"):
        self.state_dir = Path(state_dir)
        self.name = name
        self.lock_path = self.state_dir / f"{name}.lock"
        self.port_path = self.state_dir / f"{name}.port"
        self._file = None
        self._server: socket.socket | None = None

    def acquire(self) -> bool:
        """True if this is the only running instance for ``self.name``."""
        self.state_dir.mkdir(parents=True, exist_ok=True)
        f = open(self.lock_path, "a+")  # noqa: SIM115 - kept open while running
        try:
            if sys.platform == "win32":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self._file = f
        return True

    def serve(
        self, on_show: Callable[[], None], on_open: Callable[[str], None] | None = None
    ) -> None:
        """Listen on localhost; a "show" message from a second launch calls ``on_show``, and
        "open <folder>" ``on_open`` with a folder that exists (anything else is dropped)."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen()
        self._server = server
        self.port_path.write_text(str(server.getsockname()[1]), encoding="utf-8")

        def loop():
            while True:
                try:
                    conn, _ = server.accept()
                except OSError:
                    if self._server is not server:
                        return  # closed
                    time.sleep(0.2)  # a connection that broke off: go on listening
                    continue
                with conn:
                    conn.settimeout(2)
                    try:
                        said = b""
                        while len(said) < LONGEST and (piece := conn.recv(LONGEST)):
                            said += piece
                            if said.strip() == b"show":
                                break
                        what, _, folder = said.decode("utf-8", "replace").partition(" ")
                        if what.strip() == "show":
                            on_show()
                        elif what == "open" and on_open is not None and _is_folder(folder):
                            on_open(folder)
                    except OSError:
                        pass
                    except Exception:
                        log.exception("Couldn't show the window for a second start")

        threading.Thread(target=loop, name=f"{self.name}-instance", daemon=True).start()

    def release(self) -> None:
        server, self._server = self._server, None
        if server:
            server.close()
        if self._file:
            self._file.close()
            self._file = None
            try:
                os.remove(self.port_path)
            except OSError:
                pass


def ask_running_instance_to_show(state_dir: Path, name: str = "abdoh", folder: str = "") -> bool:
    """Tell the running app instance to show its window, with this folder. True if it answered."""
    try:
        port = int((Path(state_dir) / f"{name}.port").read_text(encoding="utf-8").strip())
        with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
            _let_it_come_to_the_front()
            s.sendall(f"open {folder}".encode() if folder else b"show")
        return True
    except (OSError, ValueError):
        return False
