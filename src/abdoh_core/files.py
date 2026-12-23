"""Saving files so they're never half-written, shared by Abdoh and Codoh."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from abdoh_core.text import utf8

# Windows won't swap a file another program has open: an antivirus, a backup or the search index
# looking at it right after it was written lets go within a moment.
SWAP_WAITS = (0.01, 0.03, 0.06, 0.1, 0.2, 0.4)


def write_atomic(path: Path, text: str) -> None:
    """Write a text file so it's never left half-written: see write_bytes."""
    write_bytes(path, utf8(text))


def write_bytes(path: Path, data: bytes) -> None:
    """Write a file so it's never left half-written: into a temp file (only the user may read it),
    which then takes its place. It's really on the disk before that: when the power goes right
    after, Windows can leave a swapped file empty (1-2 ms on an SSD)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _swap(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _swap(tmp: str, path: Path) -> None:
    for wait in SWAP_WAITS:
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, path)
