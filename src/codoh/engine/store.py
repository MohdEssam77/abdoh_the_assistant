"""Codoh's folders and chats, kept in <app_dir>/codoh/.

folders.json: the project folders opened lately, newest first. index.json: a short line for
each chat (for the chats list; made again from the chats when it's damaged or gone).
chats/<id>.json: a whole chat: what the page shows (items),
which agent, account and model, and each agent's session (Claude Code's session id, the ChatGPT
items to send again). Chats from before agents (story 169) are brought up to date on loading.
"""

import json
import logging
import threading
import time
import uuid
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic

log = logging.getLogger(__name__)

FOLDER = "codoh"
MAX_FOLDERS = 20
# What the chats list needs of each chat (the rest stays in its own file).
SUMMARY = ("id", "title", "title_by", "folder", "agent", "account", "model", "mode", "effort",
           "where", "cloud_running", "created", "updated", "theme", "goes_on_at",
           "unread", "moved")  # fmt: skip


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
    return row


def _folder_key(folder: str | Path) -> str:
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

    # ----- folders -----

    def folders(self) -> list[dict]:
        found = read_saved(self.root / "folders.json", [])
        return [f for f in found if isinstance(f, dict) and f.get("path")]

    def add_folder(self, path: Path) -> dict:
        path = Path(path)
        entry = {"path": str(path), "name": path.name or str(path), "opened": self._clock()}
        rest = [f for f in self.folders() if Path(f["path"]) != path]
        _write(self.root / "folders.json", [entry, *rest][:MAX_FOLDERS])
        return entry

    def forget_folder(self, path: str) -> None:
        rest = [f for f in self.folders() if Path(f["path"]) != Path(path)]
        _write(self.root / "folders.json", rest)

    # ----- the user's own Run buttons, per folder (story 311) -----

    def runs(self, folder: str | Path) -> list[dict]:
        found = read_saved(self.root / "runs.json", {})
        kept = found.get(_folder_key(folder)) if isinstance(found, dict) else None
        return [r for r in kept or [] if isinstance(r, dict) and r.get("name")]

    def save_runs(self, folder: str | Path, runs: list[dict]) -> None:
        with self._index_lock:
            found = read_saved(self.root / "runs.json", {})
            found = found if isinstance(found, dict) else {}
            if runs:
                found[_folder_key(folder)] = runs
            else:
                found.pop(_folder_key(folder), None)
            _write(self.root / "runs.json", found)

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

    def _chat_path(self, chat_id: str) -> Path:
        safe = "".join(c for c in str(chat_id) if c.isalnum() or c in "-_")
        return self.root / "chats" / f"{safe}.json"

    def _index(self) -> dict:
        """The chats list, by id (call it with the lock). Damaged or gone, it's made again: the
        chats' own files have everything, and saving one chat would leave out all the others."""
        index = read_saved(self.root / "index.json")
        if isinstance(index, dict):
            return index
        chats = (self.load(path.stem) for path in (self.root / "chats").glob("*.json"))
        index = {chat["id"]: _row(chat) for chat in chats if chat}
        if len(index) > 1:  # (one: the very first chat)
            log.warning("The list of chats couldn't be used: made again from %d chats", len(index))
            _write(self.root / "index.json", index)
        return index

    def chats(self) -> list[dict]:
        """Every chat's summary, the latest first."""
        from abdoh_core.ai.agents import AGENTS, agent_for

        index = read_saved(self.root / "index.json")
        if not isinstance(index, dict):
            with self._index_lock:
                index = self._index()
        found = [c for c in index.values() if isinstance(c, dict) and c.get("id")]
        for c in found:  # from before agents (or with an agent Codoh no longer has)
            if "agent" not in c:
                c["account"] = "chatgpt" if c.pop("engine", "") == "chatgpt" else "claude"
                c["agent"] = ""
            if c["agent"] not in AGENTS:
                c["agent"] = agent_for(c.get("account", ""))
        return sorted(found, key=lambda c: c.get("updated", 0), reverse=True)

    def load(self, chat_id: str) -> dict | None:
        data = read_saved(self._chat_path(chat_id), None)
        return migrate(data) if isinstance(data, dict) and data.get("id") == chat_id else None

    def save(self, chat: dict) -> None:
        chat["updated"] = chat.get("updated") or self._clock()
        _write(self._chat_path(chat["id"]), chat)
        with self._index_lock:
            index = self._index()
            index[chat["id"]] = _row(chat)
            _write(self.root / "index.json", index)

    def delete(self, chat_id: str) -> None:
        self._chat_path(chat_id).unlink(missing_ok=True)
        with self._index_lock:
            index = self._index()
            if index.pop(chat_id, None) is not None:
                _write(self.root / "index.json", index)
