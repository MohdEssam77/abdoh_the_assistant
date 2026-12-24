"""Saving files so they're never half-written, shared by Abdoh and Codoh."""

from __future__ import annotations

import codecs
import itertools
import json
import locale
import logging
import os
import shutil
import tempfile
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from abdoh_core.text import utf8

log = logging.getLogger(__name__)

# Windows won't swap a file another program has open: an antivirus, a backup or the search index
# looking at it right after it was written lets go within a moment. Nor read one it has locked.
SWAP_WAITS = (0.01, 0.03, 0.06, 0.1, 0.2, 0.4)
READ_WAITS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8)

_unread: set[str] = set()  # files nobody could read: kept aside before they're written over


def read_bytes(path: Path) -> bytes:
    """What's in a file; one another program holds just now is waited for."""
    for wait in READ_WAITS:
        try:
            return Path(path).read_bytes()
        except FileNotFoundError:
            raise
        except OSError:
            time.sleep(wait)
    return Path(path).read_bytes()


def read_text(path: Path) -> str:
    """The text of a saved file, or one people and agents write too (see decode)."""
    return decode(read_bytes(path)).replace("\r\n", "\n")


def decode(data: bytes) -> str:
    """The text of a file, whatever wrote it: UTF-8 (nearly everything), UTF-16 (PowerShell's
    Out-File and `>`), or Windows' own letters (its Set-Content, an old Notepad)."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        loose = data.decode("utf-8-sig", "replace")
        if loose.replace("\ufffd", "").isascii():  # none of its letters is UTF-8
            return data.decode(locale.getencoding(), "replace")
        return loose  # UTF-8, with a letter cut in half


def read_saved(path: Path, default: Any = None, parse: Callable[[str], Any] = json.loads) -> Any:
    """What's saved in `path` (`parse`: json.loads, yaml.safe_load, ...), or `default` when
    there's nothing yet. A file that's damaged or can't be read gives the default too, but what's
    in it isn't lost: the next save would write over it, so it's kept beside it (keep_aside)."""
    path = Path(path)
    try:
        return parse(read_text(path))
    except FileNotFoundError:
        return default
    except OSError as e:
        log.warning("Couldn't read %s: %s", path, e)
        _unread.add(str(path))
    except Exception as e:  # damaged: whatever the parser says to it
        kept = keep_aside(path)
        log.warning("%s is damaged (%s): starting without it%s", path, _short(e),
                    f"; it's kept as {kept.name}" if kept else "")  # fmt: skip
    return default


def keep_aside(path: Path) -> Path | None:
    """A copy of a file that couldn't be used, beside it: "<name>.damaged-<date>" (with a number
    when that day's is another). None when there's nothing in it, or no copy could be made."""
    path = Path(path)
    name = f"{path.name}.damaged-{date.today():%Y-%m-%d}"
    try:
        data = path.read_bytes()
        if not data:
            return None
        for n in itertools.count(1):
            kept = path.with_name(name if n == 1 else f"{name}-{n}")
            if not kept.exists():
                shutil.copy2(path, kept)
                return kept
            if kept.read_bytes() == data:
                return kept
    except OSError:
        log.warning("Couldn't keep a copy of %s", path, exc_info=True)
        return None


def read_settings(path: Path, broken: list | None = None) -> dict:
    """What's in config.yaml. Damaged, it's an error (someone may just be editing it); but as an
    app starts, that goes into `broken`, and the app starts with the standard settings."""
    import yaml

    try:
        found = yaml.safe_load(read_text(path)) if Path(path).exists() else None
        if not isinstance(found, dict | None):
            raise ValueError(f"{Path(path).name} has no settings in it")
        return found or {}
    except Exception as e:
        if broken is None:
            raise
        broken.append(e)
        return {}


def renew_settings(path: Path, broken: list) -> bool:
    """The app started without its damaged settings file: that's kept beside it, to make room
    for a new one. False when there was nothing wrong with it."""
    if not broken:
        return False
    kept = keep_aside(path)
    if kept is not None:
        Path(path).unlink(missing_ok=True)
        log.warning("Started with the standard settings; the old file is kept as %s", kept)
    return True


def _short(e: Exception) -> str:
    return (" ".join(str(e).split()) or type(e).__name__)[:120]


def write_atomic(path: Path, text: str) -> None:
    """Write a text file so it's never left half-written: see write_bytes."""
    write_bytes(path, utf8(text))


def write_bytes(path: Path, data: bytes) -> None:
    """Write a file so it's never left half-written: into a temp file (only the user may read it),
    which then takes its place. It's really on the disk before that: when the power goes right
    after, Windows can leave a swapped file empty (1-2 ms on an SSD)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if str(path) in _unread:
        _unread.discard(str(path))
        keep_aside(path)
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
