"""Where your pages are kept: pages/<id>.json in Abdoh's folder, one file each, on this computer.

All of them are in memory once the first is asked for, so opening one costs nothing; a change is
written to its own file only. Every change goes through `change` (model.apply), one at a time,
whoever makes it. What a page looked like before is kept twice: the last steps for Undo, and a
version now and then (and always before Abdoh changes one) in pages/earlier/<id>.json. A deleted
page waits in pages/deleted for 30 days."""

from __future__ import annotations

import copy
import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from abdoh.pages import model
from abdoh.pages.model import PageError
from abdoh_core.files import keep_aside, read_bytes, read_text, write_atomic, write_bytes

log = logging.getLogger(__name__)

MAX_PAGES = 300
# What comes to a part by itself, without being a step of yours: Undo leaves it alone.
BY_ITSELF = {"app": ("state",), "live": ("text", "at", "error"), "picture": ("file",)}
UNDO = 60  # steps of a page that can be taken back while Abdoh runs
TOGETHER = 1.2  # seconds: a word typed letter by letter is one step
VERSIONS = 25  # kept for each page
MAX_VERSIONS = 6_000_000  # characters of them all: the oldest go first
VERSION_EVERY = 15 * 60  # seconds between two, when it's you who changes it
DELETED_DAYS = 30
MAX_PICTURE = 15 * 1024 * 1024
PICTURES = {b"\x89PNG": "png", b"\xff\xd8\xff": "jpg", b"GIF8": "gif", b"RIFF": "webp"}
YOU, ABDOH, PHONE = "you", "abdoh", "phone"


class Pages:
    """Your pages. `changed(id)` is called after every change ("" when the list itself changed:
    a page more or less, or another order)."""

    _all: dict[Path, Pages] = {}
    _all_lock = threading.Lock()

    def __init__(
        self,
        folder: Path,
        today: Callable[[], date] = date.today,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.folder = Path(folder)
        self._today, self._now = today, now
        self._lock = threading.RLock()
        self._pages: dict[str, dict] | None = None
        self._order: list[str] = []
        self._undo: dict[str, deque] = {}
        self._redo: dict[str, list] = {}
        self._day: date | None = None
        self._kept: dict[str, tuple] = {}  # each page's newest version: (when, rev)
        self.changed: Callable[[str], None] = lambda page_id: None

    @classmethod
    def of(cls, app_dir: Path) -> Pages:
        """The ones of this app folder: the same for the window, the phone and the AI."""
        folder = Path(app_dir) / "pages"
        with cls._all_lock:
            if folder not in cls._all:
                cls._all[folder] = cls(folder)
            return cls._all[folder]

    # ----- files -----

    def _path(self, page_id: str) -> Path:
        return self.folder / f"{page_id}.json"

    def _read(self) -> dict[str, dict]:
        """Called with the lock held: every page, read from its file the first time."""
        if self._pages is None:
            self._pages = {}
            for path in sorted(self.folder.glob("p*.json")):
                try:
                    raw = json.loads(read_text(path))
                    page = self._whole(raw, path.stem)
                except OSError as e:  # held by another program just now: it stays where it is
                    log.warning("A page couldn't be read: %s (%s)", path.name, e)
                    continue
                except (ValueError, TypeError, AttributeError, KeyError) as e:
                    log.warning("A page couldn't be read, put aside: %s (%s)", path.name, e)
                    keep_aside(path)
                    continue
                self._pages[page["id"]] = page
            try:
                order = json.loads(read_text(self.folder / "order.json"))
            except (OSError, ValueError):
                order = []
            known = [str(i) for i in order if i in self._pages] if isinstance(order, list) else []
            rest = [i for i in self._pages if i not in known]
            self._order = list(dict.fromkeys(rest[::-1] + known))
        today = self._today()
        if today != self._day:  # a new day: what repeats comes back
            self._day = today
            for page in self._pages.values():
                if model.fresh(page, today):
                    page["rev"] += 1
                    try:
                        self._write(page)
                    except (OSError, PageError):  # written with its next change
                        log.warning("A page couldn't be saved for the new day", exc_info=True)
        return self._pages

    def _whole(self, raw: dict, page_id: str) -> dict:
        page = model.clean_page(raw, keep_ids=True, lenient=True)
        now = self._now().isoformat(timespec="seconds")
        return {
            "id": page_id,
            "rev": int(raw.get("rev") or 1),
            "made": str(raw.get("made") or now)[:19],
            "updated": str(raw.get("updated") or now)[:19],
            "by": raw.get("by") if raw.get("by") in (YOU, ABDOH, PHONE) else YOU,
            **page,
        }

    def _write(self, page: dict) -> None:
        text = json.dumps(page, ensure_ascii=False, separators=(",", ":"))
        if len(text) > model.MAX_PAGE:
            raise PageError("This page is full. Make another one for the rest.")
        write_atomic(self._path(page["id"]), text)

    def _write_order(self) -> None:
        """What was changed is saved already: without this only its place is lost."""
        try:
            write_atomic(self.folder / "order.json", json.dumps(self._order))
        except OSError:
            log.warning("The order of the pages couldn't be saved", exc_info=True)

    # ----- reading -----

    def all(self) -> list[dict]:
        """Every page, in your order (copies aren't made: don't change them)."""
        with self._lock:
            pages = self._read()
            return [pages[i] for i in self._order]

    def get(self, page_id) -> dict:
        """A page as it is now, a copy. Raises PageError when it isn't there."""
        with self._lock:
            return copy.deepcopy(self._get(page_id))

    def _get(self, page_id) -> dict:
        page = self._read().get(str(page_id))
        if page is None:
            raise PageError("That page isn't there any more.")
        return page

    def has(self, page_id) -> bool:
        with self._lock:
            return str(page_id) in self._read()

    # ----- changing -----

    def make(self, content: dict, by: str = YOU) -> dict:
        """A new page, first in the list."""
        with self._lock:
            if len(self._read()) >= MAX_PAGES:
                raise PageError(f"{MAX_PAGES} pages is the most. Delete one you don't need.")
            page = self._born(content, by, model.new_id("p"))
            self._write(page)
            self._pages[page["id"]] = page
            self._order.insert(0, page["id"])
            self._write_order()
            made = copy.deepcopy(page)
        self.changed("")
        return made

    def sample(self, content: dict) -> dict:
        """What `make` would make of it, without making it."""
        return self._born(content, YOU, "")

    def _born(self, content: dict, by: str, page_id: str) -> dict:
        page = self._whole({**content, "by": by, "rev": 1, "made": "", "updated": ""}, page_id)
        model.born(page, self._today())
        return page

    def change(self, page_id, ops: list, by: str = YOU, quiet: bool = False) -> dict:
        """These steps, all or none. {"rev", "made": what each made (ids), "step": its name for
        an Undo of it}. `quiet`: what came by itself (a live part's answer) is no step."""
        with self._lock:
            old = self._get(page_id)
            page = copy.deepcopy(old)
            now = self._now()
            made = [model.apply(page, op, now) for op in list(ops or [])[:500]]
            if not made:
                return {"rev": old["rev"], "made": [], "step": self._step(old["id"])}
            self._put(old, page, by)
            if not quiet:
                self._keep_step(old, page, ops, by)
            ids = [{k: v["id"] for k, v in m.items()} for m in made]
            rev, step = page["rev"], self._step(page["id"])
        self.changed(page["id"])
        return {"rev": rev, "made": ids, "step": step}

    def _step(self, page_id: str) -> str:
        steps = self._undo.get(page_id)
        return steps[-1]["n"] if steps else ""

    def step(self, page_id) -> str:
        """The name of its last step, for an Undo of that one only."""
        with self._lock:
            return self._step(str(page_id))

    def put(self, page_id, content: dict, by: str = YOU) -> dict:
        """The whole page again (Abdoh wrote it anew, or an earlier version)."""
        with self._lock:
            old = self._get(page_id)
            page = self._whole({**content, "rev": old["rev"], "made": old["made"]}, old["id"])
            model.born(page, self._today())
            self._put(old, page, by)
            self._keep_step(old, page, None, by)
            page = copy.deepcopy(page)
        self.changed(page["id"])
        return page

    def _put(self, old: dict, page: dict, by: str) -> None:
        page["rev"] = old["rev"] + 1
        page["updated"] = self._now().isoformat(timespec="seconds")
        page["by"] = by
        self._write(page)
        self._pages[page["id"]] = page

    def _keep_step(self, old: dict, page: dict, ops, by: str) -> None:
        """For Undo, and now and then as a version of its own. What an app of yours keeps while
        you use it is no step: Undo leaves it alone."""
        if ops and all(self._only_state(op) for op in ops):
            return
        steps = self._undo.setdefault(page["id"], deque(maxlen=UNDO))
        at = time.monotonic()
        what = json.dumps([self._what(op) for op in ops]) if ops else ""
        last = steps[-1] if steps else None
        typing = last and what and last["what"] == what and at - last["at"] < TOGETHER
        if typing and last["by"] == by:
            last["at"] = at
        else:
            steps.append({"page": old, "at": at, "by": by, "what": what, "n": model.new_id()})
        self._redo.pop(page["id"], None)
        self._keep_version(old, by)

    @staticmethod
    def _only_state(op) -> bool:
        changes = op.get("set") if isinstance(op, dict) and op.get("op") == "set" else None
        return isinstance(changes, dict) and set(changes) == {"state"}

    @staticmethod
    def _as_before(page: dict, before: dict) -> dict:
        """`before` again, but what came by itself since stays: what an app keeps, the answer
        of a live part, the photo that was found."""
        before = copy.deepcopy(before)
        now = {b["id"]: b for b in page["blocks"]}
        for block in before["blocks"]:
            there = now.get(block["id"], {})
            if there.get("type") != block["type"] or there.get("what") != block.get("what"):
                continue
            for name in BY_ITSELF.get(block["type"], ()):
                if there.get(name) is not None:
                    block[name] = there[name]
        return before

    @staticmethod
    def _what(op) -> list:
        """The same field of the same thing: typing it goes on."""
        changes = op.get("set") if isinstance(op, dict) else None
        if not isinstance(changes, dict) or op.get("op") not in ("set", "item.set", "page"):
            return [model.new_id()]  # never the same as another
        cells = changes.get("cells")
        return [op["op"], op.get("block"), op.get("item"), sorted(changes),
                sorted(cells) if isinstance(cells, dict) else None]  # fmt: skip

    def undo(self, page_id, by: str = YOU, only: str = "", step: str = "") -> dict:
        """Take the last step back. `only`: one that `only` made (Abdoh's own); `step`: that one
        and no newer one (the Undo of a note that's still there)."""
        with self._lock:
            page = self._get(page_id)
            steps = self._undo.get(page["id"])
            if not steps or (only and steps[-1]["by"] != only):
                raise PageError("There's nothing to take back on this page.")
            if step and steps[-1]["n"] != step:
                raise PageError("The page changed since then. Open it, and take it back with Undo.")
            last = steps[-1]
            self._put(page, self._as_before(page, last["page"]), by)
            steps.pop()  # only now: when it can't be saved, it can still be taken back
            self._redo.setdefault(page["id"], []).append({**last, "page": page})
            rev = self._pages[page["id"]]["rev"]
        self.changed(page["id"])
        return {"rev": rev}

    def redo(self, page_id, by: str = YOU) -> dict:
        with self._lock:
            page = self._get(page_id)
            steps = self._redo.get(page["id"])
            if not steps:
                raise PageError("There's nothing to bring back.")
            step = steps[-1]
            self._put(page, self._as_before(page, step["page"]), by)
            steps.pop()
            self._undo.setdefault(page["id"], deque(maxlen=UNDO)).append({**step, "page": page})
            rev = self._pages[page["id"]]["rev"]
        self.changed(page["id"])
        return {"rev": rev}

    def can(self, page_id) -> dict:
        with self._lock:
            return {"undo": bool(self._undo.get(page_id)), "redo": bool(self._redo.get(page_id))}

    def copy(self, page_id, title: str = "") -> dict:
        page = self.get(page_id)
        page["blocks"] = [model._again(b) for b in page["blocks"]]
        return self.make({**page, "title": title or f"{page['title']} (copy)", "pinned": False})

    def arrange(self, order: list) -> None:
        """Your own order of the cards."""
        with self._lock:
            pages = self._read()
            asked = [str(i) for i in order or [] if str(i) in pages]
            self._order = list(dict.fromkeys(asked + self._order))
            self._write_order()
        self.changed("")

    # ----- deleting -----

    def delete(self, page_id) -> dict:
        """Put it with the deleted ones: for 30 days `restore` brings it back."""
        with self._lock:
            page = self._get(page_id)
            gone = {**page, "deleted": self._now().isoformat(timespec="seconds"),
                    "place": self._order.index(page["id"])}  # fmt: skip
            write_atomic(self.folder / "deleted" / f"{page['id']}.json",
                         json.dumps(gone, ensure_ascii=False))  # fmt: skip
            self._path(page["id"]).unlink(missing_ok=True)
            del self._pages[page["id"]]
            self._order.remove(page["id"])
            self._write_order()
        self.changed("")
        return gone

    def deleted(self) -> list[dict]:
        """The deleted ones, the newest first; older than 30 days they go for good."""
        found = []
        with self._lock:
            for path in (self.folder / "deleted").glob("p*.json"):
                try:
                    raw = json.loads(read_text(path))
                    days = (self._now() - datetime.fromisoformat(raw["deleted"])).days
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if days >= DELETED_DAYS:
                    self._for_good(path.stem)
                    continue
                title, icon = str(raw.get("title") or "New page"), str(raw.get("icon") or "")
                found.append(
                    {"id": path.stem, "title": title, "icon": icon, "deleted": raw["deleted"]}
                )
        return sorted(found, key=lambda p: p["deleted"], reverse=True)

    def restore(self, page_id) -> dict:
        page_id = str(page_id)
        with self._lock:
            path = self.folder / "deleted" / f"{page_id}.json"
            try:
                if not page_id.isalnum():
                    raise OSError("not a page")
                raw = json.loads(read_text(path))
                page = self._whole(raw, page_id)
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
                raise PageError("That page can't be brought back any more.") from e
            self._read()
            page["rev"] += 1
            self._write(page)
            self._pages[page_id] = page
            if page_id not in self._order:
                place = raw.get("place")
                at = place if isinstance(place, int) else 0
                self._order.insert(max(0, min(len(self._order), at)), page_id)
            self._write_order()
            path.unlink(missing_ok=True)
            page = copy.deepcopy(page)
        self.changed("")
        return page

    def _for_good(self, page_id: str) -> None:
        """Its files go; a picture another page uses too stays."""
        for path in (self.folder / "deleted" / f"{page_id}.json",
                     self.folder / "earlier" / f"{page_id}.json"):  # fmt: skip
            path.unlink(missing_ok=True)

    def forget(self, page_id) -> None:
        """A deleted page goes for good now."""
        if not str(page_id).isalnum():
            raise PageError("That page isn't there any more.")
        with self._lock:
            self._for_good(str(page_id))

    # ----- earlier versions -----

    def _versions_path(self, page_id: str) -> Path:
        return self.folder / "earlier" / f"{page_id}.json"

    def _versions(self, page_id: str) -> list[dict]:
        try:
            found = json.loads(read_text(self._versions_path(page_id)))
        except (OSError, ValueError):
            return []
        return [v for v in found if isinstance(v, dict)] if isinstance(found, list) else []

    def _keep_version(self, old: dict, by: str) -> None:
        """What it was before this change, when the last one is a while ago or Abdoh changes it
        after you did."""
        if not old["blocks"]:
            return
        try:
            if old["id"] not in self._kept:
                last = (self._versions(old["id"]) or [{}])[-1]
                self._kept[old["id"]] = (last.get("updated"), last.get("rev"))
            at, rev = self._kept[old["id"]]
            long_ago = (
                not at
                or (self._now() - datetime.fromisoformat(at)).total_seconds() >= VERSION_EVERY
            )
            if rev == old["rev"] or not (long_ago or (by == ABDOH and old["by"] != ABDOH)):
                return
            kept = [*self._versions(old["id"]), old][-VERSIONS:]
            while len(text := json.dumps(kept, ensure_ascii=False)) > MAX_VERSIONS:
                if len(kept) == 1:
                    return
                kept = kept[len(kept) // 3 + 1 :]
            write_atomic(self._versions_path(old["id"]), text)
            self._kept[old["id"]] = (self._now().isoformat(timespec="seconds"), old["rev"])
        except (OSError, ValueError, KeyError) as e:  # never in the way of the change itself
            log.warning("An earlier version of a page couldn't be kept: %s", e)

    def versions(self, page_id) -> list[dict]:
        """The earlier versions, the newest first: {rev, at, by, title, parts}."""
        with self._lock:
            page = self._get(page_id)
            return [{"rev": v.get("rev"), "at": v.get("updated"), "by": v.get("by"),
                     "title": v.get("title"), "parts": len(v.get("blocks") or [])}
                    for v in reversed(self._versions(page["id"]))]  # fmt: skip

    def version(self, page_id, rev) -> dict:
        with self._lock:
            page = self._get(page_id)
            found = next((v for v in self._versions(page["id"]) if v.get("rev") == rev), None)
        if found is None:
            raise PageError("That version isn't kept any more.")
        return self._whole(found, page["id"])

    def back_to(self, page_id, rev) -> dict:
        return self.put(page_id, self.version(page_id, rev))

    # ----- pictures -----

    def add_picture(self, data: bytes) -> str:
        """Keep a picture for a page; its file's name."""
        kind = next((k for head, k in PICTURES.items() if data.startswith(head)), "")
        if not kind or (kind == "webp" and data[8:12] != b"WEBP"):
            raise PageError("That isn't a picture a page can show (PNG, JPG, GIF or WebP).")
        if len(data) > MAX_PICTURE:
            raise PageError("That picture is too big (15 MB at most).")
        name = f"{model.new_id('f')}{model.new_id('a')}.{kind}"
        write_bytes(self.folder / "pictures" / name, data)
        return name

    def picture(self, name) -> tuple[bytes, str]:
        clean = model._file(name)
        try:
            if clean is None:
                raise OSError("not a picture's name")
            data = read_bytes(self.folder / "pictures" / clean)
        except OSError as e:
            raise PageError("That picture isn't there any more.") from e
        kind = clean.rsplit(".", 1)[1]
        return data, {"jpg": "image/jpeg"}.get(kind, f"image/{kind}")

    def tidy(self) -> int:
        """Delete the photos no page has any more: not a deleted one, an earlier version or a
        step of Undo either. How many went."""
        folder = self.folder / "pictures"
        with self._lock:
            there = [p for p in folder.glob("f*.*") if p.is_file()]
            if not there:
                return 0
            said = [json.dumps(list(self._read().values()))]
            for steps in (*self._undo.values(), *self._redo.values()):
                said += [json.dumps(step["page"]) for step in steps]
            for path in (*self.folder.glob("*/p*.json"), *self.folder.glob("p*.json")):
                said.append(read_text(path))  # one that can't be read: nothing is deleted
            words, gone = "\n".join(said), 0
            for path in there:
                fresh = time.time() - path.stat().st_mtime < 86_400  # it may be going onto a page
                if path.name not in words and not fresh:
                    path.unlink(missing_ok=True)
                    gone += 1
        return gone

    # ----- a backup -----

    def backup(self) -> list[dict]:
        return [copy.deepcopy(p) for p in self.all()]

    def put_back(self, pages: list, replace: bool = False) -> int:
        """Pages of a backup: one that's here already is left as it is, unless `replace`."""
        count = 0
        for raw in reversed([p for p in pages or [] if isinstance(p, dict)]):
            page_id = str(raw.get("id") or "")
            with self._lock:
                here = page_id in self._read()
            if here and replace:
                self.put(page_id, raw)
            elif here:
                continue
            elif page_id.isalnum() and page_id.startswith("p") and len(page_id) < 20:
                with self._lock:
                    page = self._whole(raw, page_id)
                    self._write(page)
                    self._pages[page_id] = page
                    self._order.insert(0, page_id)
                    self._write_order()
            else:
                self.make(raw)
            count += 1
        if count:
            self.changed("")
        return count
