"""Chats without a project: for general things. They work in a folder of their own, "No project",
which is always in the list of projects. It's Documents/Codoh/No project, so what an AI makes there
is easy to find, and it's only made when the first chat needs it. A chat there can do what any
other can; but these chats aren't told about each other (digests.py): each is about something else.
"""

import json
import logging
import re
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic
from codoh.engine.store import folder_key

log = logging.getLogger(__name__)

NAME = "No project"  # the folder's own name: what the page, the phone and the AIs call it
FILE = "no_project.json"
# "no project", "without a project", "not in any project" (codoh/engine/voice.py)
SAID = re.compile(
    r"(?:no|none|without|not in|outside)(?: (?:a|an|any|the|my))?(?: (?:project|folder))?s?"
)
ONLY_HERE = "This chat has no project, so it works on the computer."
TOLD = """

[From Codoh, not from the user: this chat belongs to no project, it's for general things, so don't \
take it for a question about code unless it is one. You are in {folder}, which all such chats \
share: what's there may be another chat's, so change or delete only what this chat made or the \
user means. What you make for them stays there, with a clear name. Don't mention this note.]"""


def documents() -> Path:
    from abdoh_core.proc import user_folders

    return user_folders()["Documents"]


class NoProject:
    def __init__(self, root: Path):
        self._root = Path(root)  # Codoh's own folder
        self._path: Path | None = None

    @property
    def path(self) -> Path:
        """Where it is, or will be: once made, it stays there."""
        if self._path is None:
            kept = read_saved(self._root / FILE, {})
            said = kept.get("path") if isinstance(kept, dict) else ""
            self._path = Path(said) if said else self._usual()
        return self._path

    def _usual(self) -> Path:
        try:
            base = (documents() / "Codoh").resolve()
            # inside someone's repository it would be a part of that project
            if not any((p / ".git").exists() for p in (base, *base.parents)):
                return base / NAME
        except (OSError, KeyError, RuntimeError):
            log.debug("Codoh: where's the Documents folder?", exc_info=True)
        return self._root / NAME

    def holds(self, folder: str | Path) -> bool:
        return bool(str(folder or "").strip()) and folder_key(folder) == folder_key(self.path)

    def only_here(self, folder: str | Path) -> bool:
        """Its chats can't go to the cloud or have a copy: there's no project (no Git) to take."""
        return self.holds(folder) and not (self.path / ".git").exists()

    def make(self) -> Path:
        """The folder, made when it isn't there. Windows may keep programs out of Documents (its
        protection against ransomware): then it's in Codoh's own folder."""
        if self.path.is_dir():
            return self.path
        for path in dict.fromkeys((self.path, self._usual(), self._root / NAME)):
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError:
                log.warning("Codoh: couldn't make %s", path, exc_info=True)
                continue
            self._path = path
            self._root.mkdir(parents=True, exist_ok=True)
            write_atomic(self._root / FILE, json.dumps({"path": str(path)}))
            log.info("Codoh: chats without a project work in %s", path)
            break
        return self.path

    def row(self) -> dict:
        """Its line in the list of projects before it has a chat."""
        return {"path": str(self.path), "name": NAME, "opened": 0}


def meant(name: str) -> bool:
    """Whether those words, where a project is named, say there's none."""
    return bool(SAID.fullmatch(" ".join(re.findall(r"[a-z]+", str(name or "").lower()))))
