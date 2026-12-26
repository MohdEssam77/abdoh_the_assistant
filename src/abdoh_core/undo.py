"""Deleted things can be put back for as long as the app runs (ABDOH_EPIC_27.md).

Deleting keeps how to put it back (`Undos.keep`) and gives the page an id; its Undo button sends
that back (`Undos.undo`). Nothing is written for it: the last few are kept in memory, each once.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

from abdoh_core.files import read_bytes, write_bytes

log = logging.getLogger(__name__)

MOST = 20
GONE = "That can't be taken back any more."


class Undos:
    def __init__(self, most: int = MOST) -> None:
        self._most = most
        self._kept: OrderedDict[str, Callable[[], object]] = OrderedDict()
        self._lock = threading.Lock()

    def keep(self, restore: Callable[[], object]) -> str:
        """`restore` puts it back; a ValueError from it is a sentence for the user. The id."""
        undo_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._kept[undo_id] = restore
            while len(self._kept) > self._most:
                self._kept.popitem(last=False)
        return undo_id

    def undo(self, undo_id: str) -> dict:
        """Put it back: {"ok": True, ...what `restore` gave}, or why not."""
        with self._lock:
            restore = self._kept.pop(str(undo_id or ""), None)
        if restore is None:
            return {"ok": False, "error": GONE}
        try:
            given = restore()
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        except Exception:
            log.exception("Couldn't put something back")
            return {"ok": False, "error": "Couldn't put it back. The log has the details."}
        return {"ok": True, **(given if isinstance(given, dict) else {})}


class FileBefore:
    """A small file as it was before a change: put back letter for letter, as long as nothing
    else changed in it since."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._before = self._read()
        self._after: bytes | None = None

    def _read(self) -> bytes | None:
        try:
            return read_bytes(self.path)
        except FileNotFoundError:
            return None

    def changed(self) -> None:
        """The change is made: this is how the file has to look for `put_back`."""
        self._after = self._read()

    def put_back(self) -> bool:
        """False: something else changed the file meanwhile, and nothing was done."""
        if self._read() != self._after:
            return False
        if self._before is None:
            self.path.unlink(missing_ok=True)
        else:
            write_bytes(self.path, self._before)
        return True
