"""Codoh's folders and chats, kept in <app_dir>/codoh/.

folders.json: the project folders opened lately, newest first. index.json: a short line for
each chat (for the chats list; made again from the chats when it's damaged or gone).
chats/<id>.json: a whole chat: what the page shows (items),
which agent, account and model, and each agent's session (Claude Code's session id, the ChatGPT
items to send again). Chats from before agents (story 169) are brought up to date on loading.
trash/<id>/: a deleted chat with its attachments, for TRASH_DAYS (ABDOH_EPIC_27.md).
"""

import json
import logging
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

from abdoh_core.files import SWAP_WAITS, read_saved, write_atomic

log = logging.getLogger(__name__)

FOLDER = "codoh"
MAX_FOLDERS = 20
TRASH_DAYS = 14
# What the chats list needs of each chat (the rest stays in its own file).
SUMMARY = ("id", "title", "title_by", "folder", "agent", "account", "model", "mode", "effort",
           "where", "cloud_running", "created", "updated", "theme", "goes_on_at",
           "unread", "moved", "archived", "later_at", "muted", "project")  # fmt: skip


def migrate(chat: dict) -> dict:
    """A chat from before agents ({"engine": "claude" or "chatgpt", "claude_session",
    "openai_items"}) as one now: agent, account, a session per agent, and who made each
    answer. A chat whose agent Codoh no longer has (Codoh's own ChatGPT agent, story 170) goes
    on with its account's agent, which gets a summary of it. Up to date: as it is."""
    from abdoh_core.ai.agents import AGENTS, agent_for

    if "agent" not in chat:
        engine = chat.pop("engine", "") or "claude"
        chat["agent"], chat["account"] = engine, "chatgpt" if engine == "chatgpt" else "claude"
        sessions = {}
        if chat.get("claude_session"):
            sessions["claude:claude"] = {"session": chat["claude_session"]}
        chat.pop("claude_session", None)
        chat.pop("openai_items", None)  # Codoh's own agent's: no other agent can use them
        chat["sessions"] = sessions
        for item in chat.get("items") or []:
            if item.get("kind") == "assistant" and "engine" in item:
                made = item.pop("engine") or chat["agent"]
                account = "chatgpt" if made == "chatgpt" else "claude"
                item["by"] = {"agent": made, "account": account, "model": item.pop("model", "")}
    if chat.get("agent") not in AGENTS:
        chat["agent"] = agent_for(chat.get("account", ""))
    sessions = chat.setdefault("sessions", {})
    for key in [k for k in sessions if k.split(":")[0] not in AGENTS]:
        del sessions[key]
    return chat


def _write(path: Path, data) -> None:
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=1))


def last_reply(items: list[dict], chars: int = 160) -> str:
    """The start of a chat's last reply, on one line (Ctrl+K searches and shows it)."""
    last = next((i.get("text") for i in reversed(items)
                 if i.get("kind") == "assistant" and i.get("text")), "")  # fmt: skip
    return " ".join(str(last).split())[:chars]


def _row(chat: dict) -> dict:
    """A chat's line in the chats list."""
    items = chat.get("items") or []
    row = {**{key: chat.get(key) for key in SUMMARY}, "last": last_reply(items)}
    if any(i.get("by_text") and i.get("state") == "waiting" for i in items[-30:]):
        row["waiting"] = True  # its last answer ended with a question: it needs you
    if any(x.get("missed") for x in chat.get("later") or []):
        row["waiting"] = True  # a message's time went by: send it now?
    return row


def project_of(chat: dict) -> str:
    """The folder of the project a chat belongs to. `folder` is where it works: the same one, or
    its own copy of the project (see copies.py)."""
    return str(chat.get("project") or chat.get("folder") or "")


def folder_key(folder: str | Path) -> str:
    """One key for a folder however it's written (case and slashes on Windows)."""
    return str(Path(str(folder or ""))).replace("\\", "/").rstrip("/").lower()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class CodohStore:
    def __init__(self, root: Path, clock=time.time):
        self.root = Path(root)
        self._clock = clock
        # chats are saved from several threads (agents, naming): index.json is read, changed
        # and written by one at a time
        self._index_lock = threading.Lock()
        self._gone: set[str] = set()  # deleted while Codoh runs: a late save leaves them alone
        self._folders_cache: tuple[tuple[int, int] | None, list[dict]] | None = None
        self._index_cache: tuple[tuple[int, int] | None, dict] | None = None

    @staticmethod
    def _file_sig(path: Path) -> tuple[int, int] | None:
        try:
            st = path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    # ----- folders -----

    def folders(self) -> list[dict]:
        path = self.root / "folders.json"
        sig = self._file_sig(path)
        with self._index_lock:
            if self._folders_cache is not None and self._folders_cache[0] == sig:
                return [dict(f) for f in self._folders_cache[1]]
            found = read_saved(path, [])
            clean = [f for f in found if isinstance(f, dict) and f.get("path")]
            self._folders_cache = (self._file_sig(path), clean)
            return [dict(f) for f in clean]

    def add_folder(self, path: Path) -> dict:
        path = Path(path)
        entry = {"path": str(path), "name": path.name or str(path), "opened": self._clock()}
        with self._index_lock:
            f_path = self.root / "folders.json"
            found = read_saved(f_path, [])
            current = [f for f in found if isinstance(f, dict) and f.get("path")]
            rest = [f for f in current if Path(f["path"]) != path]
            updated = [entry, *rest][:MAX_FOLDERS]
            _write(f_path, updated)
            self._folders_cache = (self._file_sig(f_path), updated)
        return entry

    def forget_folder(self, path: str) -> None:
        with self._index_lock:
            f_path = self.root / "folders.json"
            found = read_saved(f_path, [])
            current = [f for f in found if isinstance(f, dict) and f.get("path")]
            rest = [f for f in current if Path(f["path"]) != Path(path)]
            _write(f_path, rest)
            self._folders_cache = (self._file_sig(f_path), rest)

    # ----- the user's own Run buttons, per folder (story 311) -----

    def runs(self, folder: str | Path) -> list[dict]:
        found = read_saved(self.root / "runs.json", {})
        kept = found.get(folder_key(folder)) if isinstance(found, dict) else None
        return [r for r in kept or [] if isinstance(r, dict) and r.get("name")]

    def save_runs(self, folder: str | Path, runs: list[dict]) -> None:
        with self._index_lock:
            found = read_saved(self.root / "runs.json", {})
            found = found if isinstance(found, dict) else {}
            if runs:
                found[folder_key(folder)] = runs
            else:
                found.pop(folder_key(folder), None)
            _write(self.root / "runs.json", found)

    # ----- what a project's new chats start with (ABDOH_EPIC_27.md) -----

    def defaults(self) -> dict[str, dict]:
        """{folder's key: {account, model, name, mode, effort, where}}, only what was chosen."""
        found = read_saved(self.root / "defaults.json", {})
        found = found if isinstance(found, dict) else {}
        return {k: v for k, v in found.items() if isinstance(v, dict) and v}

    def save_defaults(self, folder: str | Path, chosen: dict) -> None:
        with self._index_lock:
            found = self.defaults()
            found.pop(folder_key(folder), None)
            if chosen:
                found[folder_key(folder)] = chosen
            _write(self.root / "defaults.json", found)

    # ----- the cloud -----

    def cloud_worked(self) -> dict:
        """The agents a cloud task has started for: {agent: when}."""
        found = read_saved(self.root / "cloud.json", {})
        return found if isinstance(found, dict) else {}

    def note_cloud_worked(self, agent: str) -> None:
        with self._index_lock:
            found = self.cloud_worked()
            if agent not in found:
                _write(self.root / "cloud.json", {**found, agent: self._clock()})

    # ----- chats -----

    def chat_path(self, chat_id: str) -> Path:
        safe = "".join(c for c in str(chat_id) if c.isalnum() or c in "-_")
        return self.root / "chats" / f"{safe}.json"

    def _index(self) -> dict:
        """The chats list, by id (call it with the lock). Damaged or gone, it's made again: the
        chats' own files have everything, and saving one chat would leave out all the others."""
        idx_path = self.root / "index.json"
        sig = self._file_sig(idx_path)
        if self._index_cache is not None and self._index_cache[0] == sig:
            return {k: dict(v) for k, v in self._index_cache[1].items() if isinstance(v, dict)}
        index = read_saved(idx_path)
        if isinstance(index, dict):
            self._index_cache = (sig, {k: dict(v) for k, v in index.items() if isinstance(v, dict)})
            return index
        chats = (self.load(path.stem) for path in (self.root / "chats").glob("*.json"))
        index = {chat["id"]: _row(chat) for chat in chats if chat}
        if len(index) > 1:  # (one: the very first chat)
            log.warning("The list of chats couldn't be used: made again from %d chats", len(index))
            _write(idx_path, index)
        self._index_cache = (self._file_sig(idx_path), {k: dict(v) for k, v in index.items()})
        return index

    def _write_index(self, index: dict) -> None:
        idx_path = self.root / "index.json"
        _write(idx_path, index)
        self._index_cache = (
            self._file_sig(idx_path),
            {k: dict(v) for k, v in index.items() if isinstance(v, dict)},
        )

    def chats(self) -> list[dict]:
        """Every chat's summary, the latest first."""
        from abdoh_core.ai.agents import AGENTS, agent_for

        with self._index_lock:
            index = self._index()
        found = [dict(c) for c in index.values() if isinstance(c, dict) and c.get("id")]
        for c in found:  # from before agents (or with an agent Codoh no longer has)
            if "agent" not in c:
                c["account"] = "chatgpt" if c.pop("engine", "") == "chatgpt" else "claude"
                c["agent"] = ""
            if c["agent"] not in AGENTS:
                c["agent"] = agent_for(c.get("account", ""))
        return sorted(found, key=lambda c: c.get("updated", 0), reverse=True)

    def load(self, chat_id: str) -> dict | None:
        data = read_saved(self.chat_path(chat_id), None)
        return migrate(data) if isinstance(data, dict) and data.get("id") == chat_id else None

    def save(self, chat: dict) -> None:
        if chat["id"] in self._gone:
            return
        chat["updated"] = chat.get("updated") or self._clock()
        _write(self.chat_path(chat["id"]), chat)
        with self._index_lock:
            if chat["id"] in self._gone:  # deleted while this was written
                self.chat_path(chat["id"]).unlink(missing_ok=True)
                return
            index = self._index()
            index[chat["id"]] = _row(chat)
            self._write_index(index)

    def mark_read(self, chat_id: str) -> None:
        """The chat's line in the list isn't unread (its own file is saved by the caller)."""
        with self._index_lock:
            index = self._index()
            if (index.get(chat_id) or {}).pop("unread", None):
                self._write_index(index)

    @property
    def handoff_dir(self) -> Path:
        return self.root / "handoffs"

    def handoff_path(self, chat_id: str) -> Path:
        safe = "".join(c for c in str(chat_id) if c.isalnum() or c in "-_") or "chat"
        return self.handoff_dir / f"{safe}.md"

    def write_handoff(self, chat_id: str, text: str) -> Path:
        path = self.handoff_path(chat_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text)
        return path

    def delete_handoff(self, chat_id: str) -> None:
        try:
            self.handoff_path(chat_id).unlink(missing_ok=True)
        except OSError:
            pass

    def delete(self, chat_id: str) -> None:
        self.delete_handoff(chat_id)
        self.chat_path(chat_id).unlink(missing_ok=True)
        with self._index_lock:
            index = self._index()
            if index.pop(chat_id, None) is not None:
                self._write_index(index)

    # ----- deleted chats: kept a while (ABDOH_EPIC_27.md) -----

    def _trash_dir(self, chat_id: str) -> Path:
        return self.root / "trash" / self.chat_path(chat_id).stem

    def trash(self, chat_id: str) -> bool:
        """Take a chat out of the list; its file and attachments only move, so it's as quick
        for a big one. False: there was no such chat."""
        path, kept = self.chat_path(chat_id), self._trash_dir(chat_id)
        with self._index_lock:
            index = self._index()
            row = index.pop(chat_id, None)
            if not path.exists():
                if row is not None:
                    self._write_index(index)
                return False
            self._gone.add(chat_id)
            shutil.rmtree(kept, ignore_errors=True)
            kept.mkdir(parents=True)
            _write(kept / "gone.json", {"id": chat_id, "at": self._clock(), "row": row})
            _move(path, kept / "chat.json")
            self._write_index(index)
        self.delete_handoff(chat_id)
        files = self.root / "attachments" / path.stem
        if files.is_dir():
            try:
                _move(files, kept / "attachments")
            except OSError:  # one is open in another program: they stay where they are
                log.warning("Couldn't move the attachments of %s", chat_id, exc_info=True)
        return True

    def restore(self, chat_id: str) -> bool:
        """A deleted chat is back as it was. False: it isn't there any more."""
        path, kept = self.chat_path(chat_id), self._trash_dir(chat_id)
        with self._index_lock:
            if not (kept / "chat.json").exists() or path.exists():
                return False
            row = (read_saved(kept / "gone.json", {}) or {}).get("row")
            path.parent.mkdir(parents=True, exist_ok=True)
            _move(kept / "chat.json", path)
            self._gone.discard(chat_id)
            index = self._index()
            index[chat_id] = row or _row(self.load(chat_id) or {"id": chat_id})
            self._write_index(index)
        if (kept / "attachments").is_dir():
            (self.root / "attachments").mkdir(exist_ok=True)
            _move(kept / "attachments", self.root / "attachments" / path.stem)
        shutil.rmtree(kept, ignore_errors=True)
        return True

    def trashed(self) -> list[dict]:
        """The deleted chats that are still kept, the latest first: {id, at, title, folder}."""
        found = []
        for path in (self.root / "trash").glob("*/gone.json"):
            gone = read_saved(path, {})
            if isinstance(gone, dict) and gone.get("id"):
                row = gone.get("row") or {}
                about = {"title": row.get("title") or "", "folder": project_of(row)}
                found.append({"id": gone["id"], "at": gone.get("at") or 0, **about})
        return sorted(found, key=lambda one: one["at"], reverse=True)

    def trashed_chat(self, chat_id: str) -> dict | None:
        data = read_saved(self._trash_dir(chat_id) / "chat.json", None)
        return data if isinstance(data, dict) else None

    def forget(self, chat_id: str) -> None:
        """A deleted chat goes for good."""
        self.delete_handoff(chat_id)
        shutil.rmtree(self._trash_dir(chat_id), ignore_errors=True)
        files = self.root / "attachments" / self.chat_path(chat_id).stem
        if files.is_dir() and not self.chat_path(chat_id).exists():
            shutil.rmtree(files, ignore_errors=True)


def _move(source: Path, target: Path) -> None:
    """Rename a file or folder; one another program looks at just now is waited for."""
    for wait in SWAP_WAITS:
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(source, target)
