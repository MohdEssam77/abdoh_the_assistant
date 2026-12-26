"""Your settings in one file, and back again (ABDOH_EPIC_27.md, story 352).

A backup is a zip: `backup.json` says which app made it and what's in it, and every part ("your
commands", "modes") is one plain JSON file. An app gives its parts (`Part`); a part names what
goes in, so a new setting or a key can't slip in by itself. No value of .env is ever in it, and
what looks like a password is shown first and left out unless you tick it.

Loading reads only the files it knows, by their names, and gives each part to the same checks as
the app's own editors. What was there is kept first (`backups/`, the last three), and Undo puts
the files back.
"""

from __future__ import annotations

import json
import logging
import os
import re
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from abdoh_core.env import ANTHROPIC_KEY, GEMINI_KEY, MUNSIT_KEY, OPENROUTER_KEY, _env_file
from abdoh_core.undo import FileBefore, Undos

log = logging.getLogger(__name__)

FORMAT = 1
ABOUT = "backup.json"
BIGGEST = 20_000_000  # bytes, of everything in it, unpacked
FOLDER = "backups"  # in the app's folder: what was there before a backup was loaded
KEEP = 3
MOST_NAMES = 40  # shown of one part

# "password: x", "api key = x", "--token x": a word for a secret, and something after it.
_NAMED = re.compile(
    r"(?:pass(?:word|wort|wd|phrase)|\bpwd|\bpin|secret|token|api[ _-]?key|kennwort"
    r"|كلمة ?(?:ال)?سر)[\"']?\s*(?:=|:|\bis\b|\bist\b)\s*\S{3,}"
    r"|--(?:password|passwd|token|secret|api-?key)[ =]\S+|\bBearer\s+\S{12,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY",
    re.I,
)
_KNOWN = re.compile(r"\b(?:sk-|ghp_|gho_|github_pat_|glpat-|xox[abprs]-|AIza|AKIA)[\w-]{12,}")
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
_IN_URL = re.compile(
    r"://[^/\s:@]+:[^/\s@]+@|[?&#](?:[\w-]*(?:token|secret|password|passwd|signature)|key|sig|api_?key)=\w",
    re.I,
)
_RANDOM = re.compile(r"(?<![\w/\\.-])(?=\S*\d)(?=\S*[a-z])(?=\S*[A-Z])[\w-]{24,}(?![\w/\\.-])")


class BackupError(ValueError):
    """Not a backup this app can load; the message is for people."""


def looks_secret(thing) -> bool:
    """Might this command, mode... hold a password or a key?"""
    text = thing if isinstance(thing, str) else json.dumps(thing, ensure_ascii=False)
    if _IN_URL.search(text):
        return True
    text = _URL.sub(" ", text)
    return any(p.search(text) for p in (_KNOWN, _NAMED, _RANDOM))


def secrets_of(app_dir: Path) -> list[str]:
    """Every value of the app's .env, and its keys in the environment: never in a backup."""
    values = [v or "" for v in _env_file(app_dir).values()]
    values += [os.environ.get(n) or "" for n in (ANTHROPIC_KEY, OPENROUTER_KEY, GEMINI_KEY,
                                                 MUNSIT_KEY)]  # fmt: skip
    return [v.strip() for v in values if len(v.strip()) >= 6]


def kept_files(*paths: Path, then: Callable[[], object] = lambda: None):
    """How a part made of small files is put back: `keep()` before the change, `done()` after
    it, `back()` for Undo."""

    def keep():
        files = [FileBefore(p) for p in paths]

        def done():
            for f in files:
                f.changed()

            def back() -> bool:
                worked = [f.put_back() for f in files]
                then()
                return all(worked)

            return back

        return done

    return keep


@dataclass(frozen=True)
class Part:
    """`read()`: what there is, as plain data: a list of things or {name: thing} (empty: nothing).
    `load(data, replace)`: into the app, through its own checks; how many it took.
    `keep()`: see `kept_files`."""

    id: str
    title: str
    read: Callable[[], Any]
    load: Callable[[Any, bool], int]
    keep: Callable[[], Callable[[], Callable[[], bool]]]
    save_ticked: bool = True
    load_ticked: bool = True
    note: str = ""  # said when saving
    warn: Callable[[Any], str] = lambda data: ""  # said before loading
    call: Callable[[Any], str] = lambda name: ""  # what a thing is called, when it's not its name


def things(data) -> list[tuple[Any, Any]]:
    """(its key, the thing)."""
    return list(data.items()) if isinstance(data, dict) else list(enumerate(data or []))


def _named(part: Part, key, thing) -> str:
    if said := part.call(key if isinstance(key, str) else thing):
        return said
    if isinstance(key, str):
        return key
    if isinstance(thing, dict):
        return str(thing.get("name") or thing.get("text") or "")[:80]
    return str(thing)[:80]


def _without(data, keys: Iterable):
    keys = set(keys)
    left = [(k, v) for k, v in things(data) if k not in keys]
    return dict(left) if isinstance(data, dict) else [v for _, v in left]


class BackupDesk:
    """Saving and loading backups of one app."""

    def __init__(self, app: str, version: str, app_dir: Path, parts: Callable[[], list[Part]],
                 undos: Undos, changed: Callable[[], object] = lambda: None,
                 now: Callable[[], datetime] = datetime.now) -> None:  # fmt: skip
        self.app = app  # "Abdoh"
        self.version = version
        self.app_dir = Path(app_dir)
        self.parts = parts
        self.undos = undos
        self.changed = changed
        self.now = now
        self._open: Path | None = None  # the backup that's being looked at

    # ----- saving -----

    def _read(self, part: Part):
        """What's there, without anything of .env. Raises what `part.read` does."""
        data = part.read()
        never = secrets_of(self.app_dir)
        bad = [k for k, v in things(data)
               if any(s in f"{k} {json.dumps(v, ensure_ascii=False)}" for s in never)]  # fmt: skip
        return _without(data, bad)

    def _read_or_none(self, part: Part):
        try:
            return self._read(part)
        except Exception as e:
            log.warning("Couldn't read %s for a backup: %s", part.id, e)
            return []

    def offer(self) -> list[dict]:
        """What there is to save, for the ticks."""
        rows = []
        for part in self.parts():
            row = {"id": part.id, "title": part.title, "count": 0, "ticked": part.save_ticked,
                   "note": part.note, "secrets": [], "broken": False}  # fmt: skip
            try:
                data = self._read(part)
            except Exception as e:  # a file with a mistake in it: say so, don't just leave it out
                log.warning("Couldn't read %s for a backup: %s", part.id, e)
                note = str(e) if isinstance(e, ValueError) else "It can't be read just now."
                rows.append({**row, "note": note[:200], "ticked": False, "broken": True})
                continue
            if data:
                secrets = [_named(part, k, v) for k, v in things(data) if looks_secret(v)]
                rows.append({**row, "count": len(things(data)), "secrets": secrets})
        return rows

    def file_name(self) -> str:
        return f"{self.app} backup {self.now():%Y-%m-%d}.zip"

    def save(self, path: Path, picked: Iterable[str], secrets: Iterable[str] = ()) -> dict:
        """The picked parts into `path`. `secrets`: "part/name" of what looks like it holds a
        password and should go in anyway."""
        picked, secrets = set(picked), set(secrets)
        found = {}
        for part in self.parts():
            if part.id not in picked:
                continue
            data = self._read_or_none(part)
            out = [k for k, v in things(data) if looks_secret(v)
                   and f"{part.id}/{_named(part, k, v)}" not in secrets]  # fmt: skip
            if data := _without(data, out):
                found[part.id] = data
        if not found:
            return {"ok": False, "error": "There's nothing in it yet: tick something."}
        try:
            self._write(Path(path), found)
        except OSError as e:
            log.warning("Couldn't save a backup: %s", e)
            return {"ok": False, "error": f"Couldn't save it: {e.strerror or e}."}
        return {"ok": True, "path": str(path)}

    def _write(self, path: Path, found: dict) -> None:
        made = self.now().isoformat(timespec="minutes")
        about = {"format": FORMAT, "app": self.app, "version": self.version, "made": made}
        path.parent.mkdir(parents=True, exist_ok=True)
        half = path.with_name(path.name + ".part")
        try:
            with zipfile.ZipFile(half, "w", zipfile.ZIP_DEFLATED) as box:
                for name, data in ((ABOUT, about), *((f"{k}.json", v) for k, v in found.items())):
                    box.writestr(name, json.dumps(data, ensure_ascii=False, indent=1, default=str))
            os.replace(half, path)
        finally:
            half.unlink(missing_ok=True)

    # ----- loading -----

    def _read_file(self, path: Path) -> tuple[dict, dict[str, Any]]:
        """(about, {part: data}), only of the names we know."""
        try:
            with zipfile.ZipFile(path) as box:
                sizes = {i.filename: i.file_size for i in box.infolist()}
                names = {p.id: f"{p.id}.json" for p in self.parts()}
                names = {k: n for k, n in names.items() if n in sizes}
                if ABOUT not in sizes:
                    raise BackupError("That's not a backup of Abdoh or Codoh.")
                left = BIGGEST

                def read(name: str):
                    nonlocal left
                    with box.open(name) as f:  # what the zip says about its size may be wrong
                        data = f.read(left + 1)
                    left -= len(data)
                    if left < 0:
                        raise BackupError("That backup is too big to be one of ours.")
                    return json.loads(data)

                about = read(ABOUT)
                if not isinstance(about, dict) or not isinstance(about.get("format"), int):
                    raise BackupError("That's not a backup of Abdoh or Codoh.")
                if about.get("app") != self.app:
                    raise BackupError(f"That's a backup of {about.get('app')}. Load it there.")
                if about["format"] > FORMAT:
                    raise BackupError(f"A newer {self.app} made that. Update this one first.")
                found = {}
                for name, file in names.items():
                    data = read(file)
                    if isinstance(data, dict | list) and data:
                        found[name] = data
                return about, found
        except BackupError:
            raise
        except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as e:
            log.info("Couldn't read a backup: %s", e)
            raise BackupError("That file can't be read as a backup.") from e

    def look(self, path: Path) -> dict:
        """What's in a backup, for the ticks. It's then the one `load` takes."""
        try:
            about, found = self._read_file(Path(path))
        except BackupError as e:
            return {"ok": False, "error": str(e)}
        if not found:
            return {"ok": False, "error": "There's nothing in that backup."}
        self._open = Path(path)
        rows = []
        for part in self.parts():
            if part.id in found:
                data = found[part.id]
                try:
                    warn = part.warn(data)
                except Exception:  # made by hand: its checks say what's wrong when it's loaded
                    log.debug("Couldn't look through %s", part.id, exc_info=True)
                    warn = ""
                names = [n for k, v in things(data) if (n := _named(part, k, v))]
                rows.append({"id": part.id, "title": part.title, "count": len(things(data)),
                             "names": names[:MOST_NAMES], "ticked": part.load_ticked,
                             "warn": warn})  # fmt: skip
        return {"ok": True, "name": Path(path).name, "made": str(about.get("made") or ""),
                "version": str(about.get("version") or ""), "parts": rows}  # fmt: skip

    def load(self, picked: Iterable[str], replace: bool = False) -> dict:
        """The picked parts of the backup that was looked at. Add: what isn't there yet, and
        yours stays; Replace: they become as in the backup."""
        if self._open is None:
            return {"ok": False, "error": "Choose the backup first."}
        try:
            _, found = self._read_file(self._open)
        except BackupError as e:
            return {"ok": False, "error": str(e)}
        picked = set(picked) & set(found)
        parts = [p for p in self.parts() if p.id in picked]
        if not parts:
            return {"ok": False, "error": "Tick what you want from it."}
        try:
            self._keep_now()
        except OSError as e:
            return {"ok": False, "error": f"Couldn't keep what's there now, so nothing was "
                                          f"changed: {e.strerror or e}."}  # fmt: skip
        done, problems, backs = [], [], []
        for part in parts:
            after = part.keep()
            try:
                count = part.load(found[part.id], replace)
                done.append({"id": part.id, "title": part.title, "count": count})
                backs.append(after())
            except Exception as e:
                known = isinstance(e, ValueError)
                (log.info if known else log.exception)("Couldn't load %s: %s", part.id, e)
                problems.append(
                    f"{part.title}: {e}" if known else f"{part.title}: it can't be read."
                )
                after()()  # as it was
        self.changed()

        def back() -> None:
            worked = [b() for b in reversed(backs)]
            self.changed()
            if not all(worked):
                raise ValueError("You changed some of it since, so that part stayed. What was "
                                 "there before is in the backups folder.")  # fmt: skip

        return {"ok": bool(done), "done": done, "problems": problems,
                **({"undo": self.undos.keep(back)} if done else {}),
                **({} if done else {"error": " ".join(problems)})}  # fmt: skip

    def _keep_now(self) -> None:
        folder = self.app_dir / FOLDER
        found = {p.id: data for p in self.parts() if (data := self._read_or_none(p))}
        if not found:
            return
        self._write(folder / f"before-{self.now():%Y%m%d-%H%M%S}.zip", found)
        for old in sorted(folder.glob("before-*.zip"))[:-KEEP]:
            old.unlink(missing_ok=True)


def merged(mine: list[dict], new: list, replace: bool, check: Callable[[dict], object],
           key: str = "name") -> tuple[list[dict], int]:  # fmt: skip
    """Your list with the backup's in it: (the list, how many came). `check(item)` raises a
    ValueError for one that isn't right; those are left out."""
    out = [] if replace else list(mine)
    there = {str(i.get(key) or "").casefold() for i in out}
    came = 0
    for item in new:
        name = str(item.get(key) or "").casefold() if isinstance(item, dict) else ""
        if not name or name in there:
            continue
        try:
            check(item)
        except ValueError as e:
            log.info("Left out of the backup: %s", e)
            continue
        out.append(item)
        there.add(name)
        came += 1
    if new and not came and replace:
        raise ValueError("Nothing in it is right, so yours stayed.")
    return out, came


# ----- the parts both apps have -----


def layout_part(layout, places: set[str]) -> Part:
    """layout.json, without the places that name folders and chats of this PC."""

    def load(data, replace: bool) -> int:
        if not isinstance(data, dict):
            raise ValueError("it can't be read.")
        there = layout.places()
        came = 0
        for place in places:
            if place in data and (replace or place not in there):
                layout.save(place, data[place])
                came += 1
            elif replace and place in there:
                layout.save(place, None)
        return came

    return Part("layout", "Layout and look",
                lambda: {k: v for k, v in layout.places().items() if k in places}, load,
                kept_files(layout.path, then=layout.tell))  # fmt: skip


def shortcuts_part(book, *files: Path) -> Part:
    """`files`: where else an app keeps keys (Abdoh's hotkey to talk)."""
    names = {s.id: s.label for s in book.table()}

    def read() -> dict:
        own = {k: v for k, v in book.store.own().items() if k in names}
        for name, (now, _) in book.kept.items():
            usual = next(s.keys for s in book.table() if s.id == name)
            if (now(),) != usual:
                own[name] = now()
        return own

    def load(data, replace: bool) -> int:
        if not isinstance(data, dict):
            raise ValueError("it can't be read.")
        mine = read()
        if replace:
            for name in mine:
                book.set(name, None, sure=True)
        came, problems = 0, []
        for name, keys in data.items():
            if name not in names or not isinstance(keys, str) or (not replace and name in mine):
                continue
            got = book.set(name, keys, sure=True)
            came += got["ok"]
            if not got["ok"]:
                problems.append(f"{names[name]}: {got.get('error')}")
        if problems and not came:
            raise ValueError(" ".join(problems))
        return came

    def back() -> None:
        book.listen({})
        book.tell()

    keep = kept_files(book.store.path, *files, then=back)
    return Part("shortcuts", "Shortcuts", read, load, keep, call=lambda name: names.get(name, ""))
