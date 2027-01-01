"""Multi-repo workspace manager for Codoh.

Groups 2+ independent Git repositories (e.g. ``frontend``, ``backend``, ``shared``) under a single
named workspace with unified git status rollups and coordinated multi-repo worktree creation.
"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

from abdoh_core.files import read_text, write_atomic
from codoh.engine import copies
from codoh.engine import git as codoh_git

log = logging.getLogger(__name__)


def _path(app_dir: str | Path) -> Path:
    return Path(app_dir) / "workspaces.json"


def _load(app_dir: str | Path) -> list[dict]:
    file = _path(app_dir)
    if not file.is_file():
        return []
    try:
        rows = json.loads(read_text(file))
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def _save(app_dir: str | Path, rows: list[dict]) -> None:
    file = _path(app_dir)
    file.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(file, json.dumps(rows, indent=2) + "\n")


def list_workspaces(app_dir: str | Path) -> list[dict]:
    return _load(app_dir)


def save_workspace(app_dir: str | Path, name: str, repos: list[str], *, ws_id: str = "") -> dict:
    """Create or update a named multi-repo workspace."""
    label = str(name or "").strip()[:60]
    if not label:
        return {"ok": False, "error": "Workspace name is required."}
    cleaned: list[dict] = []
    seen: set[str] = set()
    for raw in repos or []:
        p = Path(str(raw or "").strip())
        if not p.is_dir():
            continue
        norm = str(p.resolve())
        if norm.lower() in seen:
            continue
        seen.add(norm.lower())
        cleaned.append({"name": p.name or norm, "path": norm})
    if len(cleaned) < 2:
        return {
            "ok": False,
            "error": "Pick at least 2 existing folders for a multi-repo workspace.",
        }

    rows = _load(app_dir)
    wid = str(ws_id or "").strip() or f"ws-{uuid.uuid4().hex[:6]}"
    entry = {"id": wid, "name": label, "repos": cleaned}
    rows = [r for r in rows if r.get("id") != wid]
    rows.insert(0, entry)
    _save(app_dir, rows)
    return {"ok": True, "workspace": entry, "workspaces": rows}


def delete_workspace(app_dir: str | Path, ws_id: str) -> dict:
    rows = _load(app_dir)
    kept = [r for r in rows if r.get("id") != ws_id]
    _save(app_dir, kept)
    return {"ok": True, "removed": len(kept) != len(rows), "workspaces": kept}


def workspace_status(app_dir: str | Path, ws_id: str) -> dict:
    """Return aggregated branch and uncommitted-change counts across every repo in a workspace."""
    ws = next((w for w in _load(app_dir) if w.get("id") == ws_id), None)
    if ws is None:
        return {"ok": False, "error": "Workspace not found."}
    details = []
    total_changed = 0
    for repo in ws.get("repos") or []:
        folder = Path(repo["path"])
        info = (codoh_git.info(folder) if folder.is_dir() else None) or {}
        changed = int(info.get("changed") or 0)
        total_changed += changed
        details.append(
            {
                "name": repo["name"],
                "path": repo["path"],
                "exists": folder.is_dir(),
                "is_repo": bool(info),
                "branch": str(info.get("branch") or ""),
                "changed": changed,
            }
        )
    return {
        "ok": True,
        "workspace": ws,
        "repos": details,
        "total_changed": total_changed,
    }


def create_worktree_set(
    app_dir: str | Path,
    ws_id: str,
    room: Path,
    *,
    make_copy=copies.make,
    throw_away=copies.throw_away,
) -> dict:
    """Create coordinated isolated worktrees across every repo in ``ws_id``."""
    ws = next((w for w in _load(app_dir) if w.get("id") == ws_id), None)
    if ws is None:
        return {"ok": False, "error": "Workspace not found."}
    created: list[dict] = []
    try:
        for repo in ws.get("repos") or []:
            copy, work_dir = make_copy(repo["path"], room)
            created.append({"name": repo["name"], "copy": copy, "work_dir": str(work_dir)})
    except Exception as exc:
        for item in created:
            try:
                throw_away(item["copy"])
            except Exception:
                pass
        return {"ok": False, "error": f"Coordinated worktree failed: {exc}"}
    return {"ok": True, "workspace_id": ws_id, "worktrees": created}
