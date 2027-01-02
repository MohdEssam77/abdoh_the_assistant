"""Moving a chat to another computer (codoh/machines.py asks both computers for these steps).

There: `known` says which commits it has. Here: `hold` waits for the reply to end (or stops it) and
keeps the chat still, `pack` puts it in one file: the conversation, its attachments, Claude Code's
own memory of it, and the project as it is now (codoh/engine/parcel.py). There: `unpack` makes the
chat and its own copy of the project. Here: `finish` marks the chat as moved, only now that the
other computer said it has everything. Anything that fails before that is a `release`: the chat
goes on here as if nothing happened.

A chat that comes back takes its old place, and its old folder too when nothing changed there.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

from codoh.engine import attachments, parcel
from codoh.engine.own_copy import NOT_AWAY
from codoh.engine.parcel import ParcelError
from codoh.engine.store import new_id

log = logging.getLogger(__name__)

VERSION = 1
HOLD_SECONDS = 1800.0  # nobody finished or released it: the chat is free again
OLD_SECONDS = 24 * 3600.0  # what a cut move left behind
NEW_FOLDERS = "Codoh"  # in the user's own folder: where projects from other computers go
GONE = "That chat is gone."
IN_CLOUD = "It's working in the cloud. Bring its work back first, then move it."
# The rest of a chat belongs to the computer it ran on (checkpoints are refs in that repository).
KEEP = ("title", "title_by", "agent", "account", "model", "mode", "effort", "where", "created",
        "items", "run", "queue", "fresh_at", "asks_taught", "goes_on", "goes_on_at", "context",
        "handoff", "later", "later_at", "mode_back", "muted")  # fmt: skip
STEPS = ("look", "hold", "known", "pack", "job", "unpack", "finish", "release")
_SESSION = re.compile(r"[0-9a-fA-F-]{8,64}")
MOVED_NOTE = (
    "(This chat moved to another computer, called {here}. The project is now in {now}; before it "
    "was in {before}. Files that git ignores, like installed packages, didn't come along.)\n\n"
)


def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def claude_folder(folder: str | Path) -> str:
    """How Claude Code names a project's folder of sessions ("" for a path so long that it adds
    letters of its own)."""
    name = re.sub(r"[^A-Za-z0-9]", "-", str(folder))
    return name if len(name) <= 200 else ""


def elsewhere(value, old: str, new: str):
    """The same items with the project's old place replaced by its new one, so their file links
    open here."""
    if isinstance(value, str):
        for a, b in ((old, new), (old.replace("\\", "/"), new.replace("\\", "/"))):
            value = value.replace(a, b)
        return value
    if isinstance(value, list):
        return [elsewhere(v, old, new) for v in value]
    if isinstance(value, dict):
        return {k: elsewhere(v, old, new) for k, v in value.items()}
    return value


def _needs(box: zipfile.ZipFile) -> list[str]:
    """The commits a bundle builds on, from its first lines."""
    with box.open("code.bundle") as file:
        lines = file.read(64 * 1024).split(b"\n\n")[0].splitlines()
    found = (re.match(rb"-([0-9a-f]{40,64})\b", line) for line in lines)
    return list(dict.fromkeys(m[1].decode() for m in found if m))


class Moves:
    """This computer's part of a move. `name`: what this computer is called."""

    def __init__(self, manager, room: Path, name=lambda: "", parent: Path | None = None):
        self.m = manager
        self.name = name
        self.parent = parent or Path.home() / NEW_FOLDERS
        self.room = Path(room)  # the parcels, while they're on their way
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def tidy(self) -> None:
        """What a move left that was cut (Codoh closed): the files are only copies."""
        for path in self.room.glob("*") if self.room.is_dir() else ():
            try:
                if time.time() - path.stat().st_mtime > OLD_SECONDS:
                    path.unlink()
            except OSError:
                log.debug("Codoh: couldn't remove an old move", exc_info=True)

    def path(self, move: str) -> Path:
        """The parcel's file. A move's id comes from the other computer: letters and digits."""
        if not re.fullmatch(r"[0-9a-f]{12,32}", str(move or "")):
            raise ValueError("That isn't a move.")
        self.room.mkdir(parents=True, exist_ok=True)
        return self.room / f"{move}.zip"

    # ----- a step that takes a while -----

    def _begin(self, move: str, work) -> dict:
        self.path(move)
        with self._lock:
            self._jobs[move] = {"state": "working"}
            for old in list(self._jobs)[:-20]:
                del self._jobs[old]

        def run() -> None:
            try:
                found = {"state": "done", **work()}
            except (ParcelError, OSError, zipfile.BadZipFile, KeyError, ValueError) as e:
                log.warning("Codoh: moving a chat didn't work: %s", e, exc_info=True)
                known = isinstance(e, ParcelError)
                words = str(e) if known else "Its files couldn't be read or written."
                found = {"state": "failed", "error": words}
            except Exception:
                log.exception("Codoh: moving a chat didn't work")
                found = {"state": "failed", "error": "Something went wrong. The log says what."}
            with self._lock:
                self._jobs[move] = found

        threading.Thread(target=run, name="codoh-move", daemon=True).start()
        return {"ok": True}

    def job(self, move: str) -> dict:
        with self._lock:
            found = self._jobs.get(str(move))
        return {"ok": True, **(found or {"state": "unknown"})}

    # ----- the computer it leaves -----

    def look(self, chat_id: str) -> dict:
        """For the question before a move: {running, private, why_not}."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        task = chat.data.get("cloud") or {}
        busy = getattr(chat.proc, "place", "") == "cloud" and chat.running
        if busy or task.get("state") in ("running", "ready"):
            return {"ok": True, "running": True, "private": [], "why_not": IN_CLOUD}
        if chat.data.get("copy"):
            return {"ok": True, "running": chat.running, "private": [], "why_not": NOT_AWAY}
        found = parcel.look(Path(chat.data["folder"]))
        return {"ok": True, "running": chat.running, "title": chat.data.get("title") or "",
                **found}  # fmt: skip

    def hold(self, chat_id: str, move: str, how: str = "wait") -> dict:
        """Keep the chat still for this move. {idle}: asked again until its reply ended ("stop":
        it's stopped). What waits in its queue goes along, and is sent there."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        self.path(move)
        stop = False
        with chat.lock:
            held = chat.moving
            if chat.data.get("moved"):
                return {"ok": False, "error": "This chat moved already."}
            if held and held["move"] != move and held["until"] > time.monotonic():
                return {"ok": False, "error": "This chat is moving already."}
            if not held or held["move"] != move:
                paused = held["paused"] if held else chat.paused
                held = chat.moving = {"move": move, "paused": paused, "still": False, "until": 0}
                stop = how == "stop" and chat.running
            held["until"] = time.monotonic() + HOLD_SECONDS
            chat.paused = True  # nothing goes by itself when the reply ends
            if not chat.running:
                held["still"] = True  # from now on nothing is sent here
        if stop:
            stopped = self.m.stop(chat_id)
            if not stopped.get("ok"):
                self.release(chat_id, move)
                return stopped
        idle = held["still"]
        return {"ok": True, "idle": idle,
                "commits": parcel.commits(Path(chat.data["folder"])) if idle else []}  # fmt: skip

    def pack(self, chat_id: str, move: str, have: list, private: list) -> dict:
        chat = self.m._chat(chat_id)
        if chat is None or not chat.moving or chat.moving["move"] != move:
            return {"ok": False, "error": "This chat isn't being moved any more."}

        def work() -> dict:
            return self._pack(chat, move, [str(s) for s in have or []],
                              [str(p) for p in private or []])  # fmt: skip

        return self._begin(move, work)

    def _pack(self, chat, move: str, have: list[str], private: list[str]) -> dict:
        from codoh.engine.manager import summary, who, without_transcript

        path = self.path(move)
        making = path.with_suffix(".part")
        with chat.lock:
            data = {key: copy.deepcopy(chat.data[key]) for key in KEEP if key in chat.data}
            if data.get("handoff"):
                data["handoff"] = without_transcript(data["handoff"])
            data["queue"] = copy.deepcopy(chat.queue)
            folder = str(chat.data["folder"])
            sessions = copy.deepcopy(chat.data.get("sessions") or {})
            fresh = int(chat.data.get("fresh_at", 0) or 0)
            answered = any(i.get("kind") == "assistant" for i in chat.items[fresh:])
            told = summary(chat.items[fresh:], who(chat.by), again=True) if answered else ""
            if not answered and not data.get("handoff"):  # it begins there: these stay here
                others = self.m.digests.about(chat)[0].strip()
                data.update({"handoff": f"{others}\n\n"} if others else {})
            key = chat.key
            paused = bool(chat.moving and chat.moving["paused"])
        for item in data.get("items") or []:
            item.pop("checkpoint", None)  # a commit only this repository has
        try:
            with zipfile.ZipFile(making, "w", strict_timestamps=False) as out:
                code = parcel.pack(Path(folder), out, self.room, have, private)
                files = attachments.attachments_dir(self.m.store.root, chat.data["id"])
                for file in files.glob("*") if files.is_dir() else ():
                    if file.is_file():
                        out.write(file, f"attached/{file.name}", zipfile.ZIP_STORED)
                memories = {}
                for name, session in sessions.items():
                    sid = str(session.get("session") or "")
                    found = self._memory(sid) if name.startswith("claude:") else None
                    if found is not None:
                        out.write(found, f"memory/{sid}.jsonl", zipfile.ZIP_DEFLATED, 1)
                        memories[name] = session
                info = {"v": VERSION, "id": chat.data["id"], "from": self.name(), "code": code,
                        "folder": folder, "key": key, "sessions": memories, "summary": told,
                        "paused": paused, "chat": data}  # fmt: skip
                out.writestr("move.json", json.dumps(info, ensure_ascii=False))
            os.replace(making, path)
        finally:
            making.unlink(missing_ok=True)
        with chat.lock:
            if chat.moving and chat.moving["move"] == move:
                left = ("head", "branch", "sub", "tree", "staged_tree")
                chat.moving["left"] = {k: code[k] for k in left if k in code}
        return {"size": path.stat().st_size}

    @staticmethod
    def _memory(sid: str) -> Path | None:
        """Claude Code's own record of a session."""
        if not _SESSION.fullmatch(sid):
            return None
        found = (claude_home() / "projects").glob(f"*/{sid}.jsonl")
        return max(found, key=lambda p: p.stat().st_mtime, default=None)

    def finish(self, chat_id: str, move: str, to: str, name: str, new_id: str) -> dict:
        """The other computer has everything: the chat here is only a mark of where it went."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        with chat.lock:
            held = chat.moving
            if not held or held["move"] != move or not held["still"]:
                return {"ok": False, "error": "This chat went on meanwhile, so it's on both "
                                              "computers now."}  # fmt: skip
            chat.data["moved"] = {"to": str(to), "name": str(name)[:60], "chat": str(new_id),
                                  "at": time.time(), **held.get("left", {})}  # fmt: skip
            chat.data["goes_on_at"] = 0.0  # it goes on by itself there
            chat.data.pop("goes_on", None)
            chat.data.update(later=[], later_at=0.0)
            chat.queue = []
            chat.moving = None
            proc, chat.proc = chat.proc, None
            chat.bump()
            self.m._save(chat, touch=False)
        if proc is not None:
            proc.close()
        self.path(move).unlink(missing_ok=True)
        self.m._chat_changed()
        return {"ok": True}

    def release(self, chat_id: str, move: str) -> dict:
        """It didn't work: the chat goes on here, and its queue as it was."""
        chat = self.m._chat(chat_id)
        self.path(move).unlink(missing_ok=True)
        if chat is None or not chat.moving or chat.moving["move"] != move:
            return {"ok": True}
        with chat.lock:
            held, chat.moving = chat.moving, None
            chat.paused = held["paused"]
            chat.bump()
        if not held["paused"]:
            self.m._drain_if_idle(chat_id)
        return {"ok": True}

    def stay(self, chat_id: str) -> dict:
        """A moved chat used here again, from where it was when it left."""
        chat = self.m._chat(chat_id)
        if chat is None:
            return {"ok": False, "error": GONE}
        with chat.lock:
            chat.data.pop("moved", None)
            chat.bump()
            self.m._save(chat, touch=False)
        self.m._chat_changed()
        return {"ok": True}

    # ----- the computer it goes to -----

    def _folders(self) -> list[Path]:
        return [Path(f["path"]) for f in self.m.store.folders()]

    def known(self, commits: list) -> dict:
        """Which of these commits are here already: they needn't be sent."""
        return {"ok": True, "have": parcel.having(self._folders(), list(commits or []))[1]}

    def unpack(self, move: str) -> dict:
        return self._begin(move, lambda: self._unpack(move))

    def _unpack(self, move: str) -> dict:
        path = self.path(move)
        try:
            with zipfile.ZipFile(path) as box:
                info = json.loads(box.read("move.json"))
                if info.get("v") != VERSION:
                    raise ParcelError("The two computers have different versions of Codoh. "
                                      "Update both.")  # fmt: skip
                return self._place(box, info)
        finally:
            path.unlink(missing_ok=True)

    def _place(self, box: zipfile.ZipFile, info: dict) -> dict:
        code = info["code"]
        before = self.m.store.load(str(info["id"]))
        left = (before or {}).get("moved")
        notes = list(code.get("notes") or [])
        root = self._home_again(box, code, before, left, notes) if left else None
        home = root is not None
        if root is None:
            needs = _needs(box) if code.get("git") else []
            base, has = parcel.having(self._folders(), needs)
            if len(has) < len(needs):
                raise ParcelError("The project here changed meanwhile. Try again.")
            root = parcel.unpack(box, code, self.parent, self.room, base if needs else None)
        sub = str(code.get("sub") or "").strip()
        if sub:
            folder = parcel._inside(root, sub)
            if folder is None:
                raise ParcelError("That parcel's subfolder isn't valid.")
        else:
            folder = root
        chat_id = str(info["id"]) if left or before is None else new_id()
        if not re.fullmatch(r"[0-9a-f]{12}", chat_id):
            chat_id = new_id()
        try:
            self._save_chat(box, info, chat_id, folder, notes)
        except Exception:
            if not home:  # nobody knows of this copy: it goes again
                parcel.remove(root)
            raise
        goes_on = bool(info["chat"].get("queue")) and not info.get("paused")
        return {"chat": chat_id, "folder": str(folder), "notes": notes, "home": home,
                "goes_on": goes_on}  # fmt: skip

    def _home_again(self, box, code: dict, before: dict, left: dict, notes: list) -> Path | None:
        """The folder the chat left, when it can go on there."""
        old = Path(str(before.get("folder") or ""))
        busy = [c for c in self.m.state()["chats"]
                if c.get("running") and self.m._same_folder(c.get("folder"), str(old))]  # fmt: skip
        if busy or not parcel.bring_home(box, code, old, left, self.room):
            return None
        root = parcel.top(old)
        stayed = parcel.put_private(box, root)
        if stayed:
            notes.append(f"This computer's own {', '.join(stayed)} stayed as it was.")
        return root

    def _save_chat(self, box, info: dict, chat_id: str, folder: Path, notes: list) -> None:
        from codoh.engine.manager import Chat

        store = self.m.store
        data = dict(info["chat"])
        data["items"] = elsewhere(data.get("items") or [], str(info["folder"]), str(folder))
        files = attachments.attachments_dir(store.root, chat_id)
        parcel._take_out(box, "attached/", files, True)
        for entry in data.get("queue") or []:
            entry["attachments"] = self._found_again(chat_id, folder, entry.get("attachments"))
        for entry in data.get("later") or []:
            entry["attachments"] = self._found_again(chat_id, folder, entry.get("attachments"))
        if isinstance(data.get("goes_on"), dict):
            plan = data["goes_on"] = dict(data["goes_on"])
            plan["files"] = self._found_again(chat_id, folder, plan.get("files"))
        kept = self._remember(box, info, folder)
        moved = MOVED_NOTE.format(here=self.name(), now=folder, before=info["folder"])
        asked = str(data.pop("handoff", "") or "")  # said before the next message anyway
        told = asked or ("" if info["key"] in kept else str(info.get("summary") or ""))
        data.update({"id": chat_id, "folder": str(folder), "sessions": kept,
                     "updated": time.time(), "handoff": told + moved})  # fmt: skip
        data.pop("target", None)
        with self.m._lock:
            old = self.m._chats.pop(chat_id, None)
        if old is not None and old.proc is not None:
            old.proc.close()
        chat = Chat(data, self.m._chat_changed)
        source = info.get("from") or "your other computer"
        words = [f"Moved here from {source}. The project is in {folder}.", *notes]
        chat.add("note", text=" ".join(words))
        with self.m._lock:
            self.m._chats[chat_id] = chat
        self.m._save(chat)
        store.add_folder(folder)
        self.m._chat_changed()

    def _found_again(self, chat_id: str, folder: Path, files) -> list[dict]:
        """A waiting message's files, where they are on this computer."""
        plain = [{k: v for k, v in f.items() if k != "path"} for f in files or []]
        return attachments.located(self.m.store.root, chat_id, folder, plain)

    def _remember(self, box: zipfile.ZipFile, info: dict, folder: Path) -> dict:
        """Claude Code's memory of the chat, where it looks for it here. Its next message goes on
        in a copy (fork), so the record there and here never mix."""
        kept, place = {}, claude_folder(folder)
        names = set(box.namelist())
        for key, session in (info.get("sessions") or {}).items():
            sid = str((session or {}).get("session") or "")
            name = f"memory/{sid}.jsonl"
            if not place or not _SESSION.fullmatch(sid) or name not in names:
                continue
            target = claude_home() / "projects" / place / f"{sid}.jsonl"
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with box.open(name) as source, open(target, "wb") as file:
                    shutil.copyfileobj(source, file, 1024 * 1024)
            except OSError:  # (a path too long for Windows) it reads the conversation instead
                log.warning("Codoh: Claude's memory of a chat didn't come along", exc_info=True)
                continue
            kept[key] = {**session, "cut": {**(session.get("cut") or {}), "fork": True}}
        return kept
