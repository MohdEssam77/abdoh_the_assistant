"""Workspaces: projects that belong together (a frontend, its backend, what they share), under one
name. You see how each stands, and can give them one task: every project gets a chat with its own
copy, told about the others (fanout.py)."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from abdoh_core.files import read_saved, write_atomic
from codoh.engine import git as codoh_git
from codoh.engine.store import folder_key, new_id

FILE = "workspaces.json"
MOST = 6  # projects in one
_lock = threading.RLock()


def _write(app_dir: str | Path, rows: list[dict]) -> None:
    write_atomic(Path(app_dir) / FILE, json.dumps(rows, indent=2, ensure_ascii=False) + "\n")


def list_workspaces(app_dir: str | Path) -> list[dict]:
    rows = read_saved(Path(app_dir) / FILE, [])
    return [r for r in rows if isinstance(r, dict) and r.get("repos")
            ] if isinstance(rows, list) else []  # fmt: skip


def find(app_dir: str | Path, ws_id: str) -> dict | None:
    return next((w for w in list_workspaces(app_dir) if w.get("id") == ws_id), None)


def save_workspace(app_dir: str | Path, name: str, repos: list[str], *, ws_id: str = "") -> dict:
    """Make one, or change it (`ws_id`)."""
    label = " ".join(str(name or "").split())[:60]
    if not label:
        return {"ok": False, "error": "Give the workspace a name."}
    picked: dict[str, dict] = {}
    for raw in repos or []:
        folder = Path(str(raw or "").strip())
        if not str(raw or "").strip() or not folder.is_dir():
            return {"ok": False, "error": f"There's no folder {raw}."}
        picked.setdefault(folder_key(folder), {"name": folder.name, "path": str(folder)})
    if not 2 <= len(picked) <= MOST:
        return {"ok": False, "error": f"Pick 2 to {MOST} projects."}
    entry = {"id": ws_id or new_id(), "name": label, "repos": list(picked.values())}
    with _lock:
        rows = [r for r in list_workspaces(app_dir) if r["id"] != entry["id"]]
        _write(app_dir, [entry, *rows])
    return {"ok": True, "workspace": entry, "workspaces": [entry, *rows]}


def delete_workspace(app_dir: str | Path, ws_id: str) -> dict:
    """Only the name for them: the projects and their chats stay."""
    with _lock:
        kept = [r for r in list_workspaces(app_dir) if r["id"] != ws_id]
        _write(app_dir, kept)
    return {"ok": True, "workspaces": kept}


def workspace_status(app_dir: str | Path, ws_id: str) -> dict:
    """Each project's branch, and how many files it has changed."""
    there = find(app_dir, ws_id)
    if there is None:
        return {"ok": False, "error": "That workspace isn't there any more."}
    rows = []
    for repo in there["repos"]:
        folder = Path(repo["path"])
        info = (codoh_git.info(folder) if folder.is_dir() else None) or {}
        rows.append({**repo, "exists": folder.is_dir(), "is_repo": bool(info),
                     "branch": str(info.get("branch") or ""),
                     "changed": int(info.get("changed") or 0)})  # fmt: skip
    return {"ok": True, "workspace": there, "repos": rows}
