"""Prompts you saved, to use again from the / menu (ABDOH_EPIC_27.md): <app_dir>/codoh/prompts.json,
a list of {id, name, text, project}; `project` is a folder, or "" for every project.
{words in braces} in a text are places to fill in (abdoh_core/web/prompts.js).
"""

import json
import threading
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic
from abdoh_core.undo import FileBefore, Undos
from codoh.engine.store import new_id

MOST = 300
NAME_CHARS = 60
TEXT_CHARS = 20_000


def checked(raw) -> dict | None:
    """One prompt with its fields as they should be (None: there's no text in it)."""
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("text") or "").replace("\r\n", "\n").strip()
    if not text:
        return None
    name = " ".join(str(raw.get("name") or "").split()) or " ".join(text.split()[:5])
    return {"id": str(raw.get("id") or "") or new_id(), "name": name.lstrip("/")[:NAME_CHARS],
            "text": text[:TEXT_CHARS], "project": str(raw.get("project") or "")}  # fmt: skip


class SavedPrompts:
    def __init__(self, path: Path, undos: Undos):
        self.path = Path(path)
        self._undos = undos
        self._lock = threading.Lock()  # the window and the phone may save at once

    def all(self) -> list[dict]:
        found = read_saved(self.path, [])
        kept = [checked(p) for p in found] if isinstance(found, list) else []
        return sorted((p for p in kept if p), key=lambda p: p["name"].casefold())

    def _write(self, prompts: list[dict]) -> None:
        write_atomic(self.path, json.dumps(prompts, ensure_ascii=False, indent=1))

    def save(self, raw: dict) -> dict:
        """A new one, or one changed (its `id`)."""
        prompt = checked(raw)
        if prompt is None:
            return {"ok": False, "error": "Write what the prompt says first."}
        with self._lock:
            rest = [p for p in self.all() if p["id"] != prompt["id"]]
            if len(rest) >= MOST:
                return {"ok": False, "error": f"That's {MOST} prompts already. Delete one first."}
            same = (prompt["name"].casefold(), prompt["project"])
            if any((p["name"].casefold(), p["project"]) == same for p in rest):
                return {"ok": False, "error": f"There's already a prompt called {prompt['name']}."}
            self._write([*rest, prompt])
        return {"ok": True, "prompt": prompt, "prompts": self.all()}

    def delete(self, prompt_id: str) -> dict:
        with self._lock:
            found = self.all()
            gone = next((p for p in found if p["id"] == prompt_id), None)
            if gone is None:
                return {"ok": False, "error": "That prompt isn't there any more."}
            before = FileBefore(self.path)
            self._write([p for p in found if p is not gone])
            before.changed()

        def restore() -> None:
            with self._lock:
                if not before.put_back():
                    self._write([*(p for p in self.all() if p["id"] != gone["id"]), gone])

        return {"ok": True, "undo": self._undos.keep(restore), "prompts": self.all()}

    # ----- backup (codoh/backup.py) -----

    def for_backup(self) -> list[dict]:
        """Without the folders, which are only on this PC."""
        return [{"name": p["name"], "text": p["text"]} for p in self.all()]

    def load(self, data, replace: bool) -> int:
        """Prompts of a backup: added, or instead of those with the same name."""
        came = [p for p in (checked(raw) for raw in (data if isinstance(data, list) else ())) if p]
        with self._lock:
            now, new = self.all(), {}
            there = {p["name"].casefold(): p["project"] for p in now}
            for prompt in came:
                name = prompt["name"].casefold()
                if replace or name not in there:
                    new[name] = {**prompt, "id": new_id(), "project": there.get(name, "")}
            kept = [p for p in now if p["name"].casefold() not in new]
            self._write([*kept, *new.values()][:MOST])
        return len(new)
