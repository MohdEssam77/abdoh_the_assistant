"""Shareable project config and worktree bootstrap hooks (``codoh.json``, ``.codoh/project.json``,
or ``t3.json`` for drop-in compatibility).

Allows teams to commit repository-level defaults:
- ``setup``: shell commands for a new worktree copy (e.g. ``["pnpm install --frozen-lockfile"]``).
  Anybody can write this file, so they're offered with a button, and run by themselves only once
  you allowed these very commands for this project (``Trusted``).
- ``runs``: shared Run menu buttons (``[{"name", "command", "url", "about"}]``).
- ``copy_files``: extra gitignored relative paths to copy into worktrees (e.g. ``[".env.local"]``).
- ``conventions``: commit/PR defaults (``commit_style``, ``pr_template``, ``strip_co_author``,
  ``default_base``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from abdoh_core.files import read_saved, read_text, write_atomic
from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

CANDIDATES = ("codoh.json", ".codoh/project.json", "t3.json")
MAX_BYTES = 128_000
MAX_HOOKS = 10
MAX_RUNS = 30
HOOK_TIMEOUT = 180


def find_file(folder: str | Path) -> Path | None:
    """Return the first existing project config file inside ``folder``."""
    root = Path(str(folder or ""))
    if not root.is_dir():
        return None
    for rel in CANDIDATES:
        path = root / rel
        if path.is_file():
            return path
    return None


def _normalize_runs(raw) -> list[dict]:
    out: list[dict] = []
    if isinstance(raw, dict):
        items = [{"name": k, **(v if isinstance(v, dict) else {"command": v})}
                 for k, v in raw.items()]  # fmt: skip
    elif isinstance(raw, list):
        items = [x for x in raw if isinstance(x, dict)]
    else:
        return out
    for item in items[:MAX_RUNS]:
        name = str(item.get("name") or "").strip()[:40]
        cmd = str(item.get("command") or item.get("cmd") or "").strip()[:400]
        if not name or not cmd:
            continue
        out.append(
            {
                "name": name,
                "command": cmd,
                "url": str(item.get("url") or "").strip()[:200],
                "about": str(item.get("about") or item.get("description") or "").strip()[:120],
            }
        )
    return out


def _normalize_list(raw, limit: int = MAX_HOOKS) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for entry in raw:
        text = str(entry or "").strip()
        if text and len(out) < limit:
            out.append(text[:400])
    return out


def load(folder: str | Path) -> dict:
    """Load and normalize the repo's shareable config (empty defaults when absent)."""
    path = find_file(folder)
    empty = {
        "ok": True,
        "found": False,
        "path": "",
        "source": "",
        "setup": [],
        "runs": [],
        "copy_files": [],
        "conventions": {
            "commit_style": "",
            "pr_template": "",
            "strip_co_author": False,
            "default_base": "",
        },
    }
    if path is None:
        return empty
    try:
        if path.stat().st_size > MAX_BYTES:
            return {**empty, "ok": False, "error": f"{path.name} is too large."}
        raw = json.loads(read_text(path))
    except (OSError, ValueError) as exc:
        return {**empty, "ok": False, "error": f"Couldn't read {path.name}: {exc}"}
    if not isinstance(raw, dict):
        return {**empty, "ok": False, "error": f"{path.name} must be a JSON object."}

    hooks = raw.get("hooks") if isinstance(raw.get("hooks"), dict) else {}
    setup_raw = raw.get("setup") or raw.get("worktreeSetup") or hooks.get("setup")
    runs_raw = raw.get("runs") or raw.get("scripts") or raw.get("tasks")
    copy_raw = raw.get("copy_files") or raw.get("copyFiles") or []
    conv_raw = raw.get("conventions") if isinstance(raw.get("conventions"), dict) else {}

    rel = path.relative_to(Path(str(folder))).as_posix()
    return {
        "ok": True,
        "found": True,
        "path": str(path),
        "source": rel,
        "setup": _normalize_list(setup_raw, MAX_HOOKS),
        "runs": _normalize_runs(runs_raw),
        "copy_files": _normalize_list(copy_raw, 30),
        "conventions": {
            "commit_style": str(conv_raw.get("commit_style") or "").strip()[:40],
            "pr_template": str(conv_raw.get("pr_template") or "").strip()[:200],
            "strip_co_author": bool(
                conv_raw.get("strip_co_author") or raw.get("strip_co_author") or False
            ),
            "default_base": str(conv_raw.get("default_base") or "").strip()[:80],
        },
    }


def init_template(folder: str | Path) -> dict:
    """Create a starter ``codoh.json`` if none exists yet."""
    root = Path(str(folder or ""))
    if not root.is_dir():
        return {"ok": False, "error": "Folder doesn't exist."}
    existing = find_file(root)
    if existing is not None:
        return {"ok": True, "created": False, "config": load(root)}
    setup: list[str] = []
    if (root / "pnpm-lock.yaml").is_file():
        setup.append("pnpm install --frozen-lockfile")
    elif (root / "package-lock.json").is_file():
        setup.append("npm ci")
    elif (root / "yarn.lock").is_file():
        setup.append("yarn install --frozen-lockfile")
    elif (root / "pyproject.toml").is_file():
        setup.append("pip install -e .")
    starter = {
        "setup": setup,
        "copy_files": [".env.local"],
        "runs": [],
        "conventions": {
            "commit_style": "conventional",
            "strip_co_author": False,
            "default_base": "",
        },
    }
    target = root / "codoh.json"
    write_atomic(target, json.dumps(starter, indent=2) + "\n")
    return {"ok": True, "created": True, "path": str(target), "config": load(root)}


def copy_declared_files(root: Path, worktree: Path, rel_paths: list[str]) -> list[str]:
    """Copy declared extra files (such as ``.env.local``) safely from ``root`` to ``worktree``."""
    copied: list[str] = []
    root_resolved = root.resolve()
    wt_resolved = worktree.resolve()
    for rel in rel_paths:
        clean = str(rel or "").replace("\\", "/").lstrip("/")
        if not clean or ".." in Path(clean).parts:
            continue
        src = (root_resolved / clean).resolve()
        dst = (wt_resolved / clean).resolve()
        try:
            src.relative_to(root_resolved)
            dst.relative_to(wt_resolved)
        except ValueError:
            continue
        if not src.is_file() or dst.exists():
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(clean)
        except OSError:
            log.debug("Couldn't copy declared file %s into worktree", clean, exc_info=True)
    return copied


class Trusted:
    """Which setup commands you allowed to run by themselves, per project: a change to them asks
    again."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @staticmethod
    def _mark(commands: list[str]) -> str:
        return hashlib.sha256(json.dumps(commands).encode("utf-8")).hexdigest()

    @staticmethod
    def _key(folder: str | Path) -> str:
        return os.path.normcase(str(Path(str(folder)).resolve()))

    def _all(self) -> dict:
        found = read_saved(self.path, {})
        return found if isinstance(found, dict) else {}

    def allows(self, folder: str | Path, commands: list[str]) -> bool:
        return bool(commands) and self._all().get(self._key(folder)) == self._mark(commands)

    def set(self, folder: str | Path, commands: list[str], on: bool) -> None:
        found = self._all()
        found.pop(self._key(folder), None)
        if on and commands:
            found[self._key(folder)] = self._mark(commands)
        write_atomic(self.path, json.dumps(found, indent=1) + "\n")


def as_one(commands: list[str]) -> str:
    """The setup commands as one line for a terminal: each only when the one before worked."""
    if sys.platform != "win32":
        return " && ".join(commands)
    steps = [f"{c}; if (-not $?) {{ throw 'The setup stopped here.' }}" for c in commands[:-1]]
    return "; ".join([*steps, *commands[-1:]])


def _run_whole(args: list[str], *, timeout: float, **how) -> subprocess.CompletedProcess:
    """Like subprocess.run, but what the command started ends with it when it takes too long."""
    from abdoh_core.proc_tree import kill_tree

    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, **how) as proc:  # fmt: skip
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc.pid)
            proc.kill()
            raise
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def _shell_args(command: str) -> list[str]:
    if sys.platform == "win32":
        return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
    return ["/bin/sh", "-c", command]


def run_setup_hooks(
    worktree: str | Path,
    commands: list[str],
    *,
    timeout: int = HOOK_TIMEOUT,
    runner=_run_whole,
) -> list[dict]:
    """Run worktree bootstrap commands sequentially inside ``worktree``.

    Never raises: returns per-command ``{command, ok, exit_code, output}`` dicts so copy creation
    can report partial failures cleanly.
    """
    cwd = Path(str(worktree))
    results: list[dict] = []
    env = dict(os.environ)
    env["CODOH_WORKTREE"] = str(cwd)
    for cmd in commands[:MAX_HOOKS]:
        try:
            done = runner(
                _shell_args(cmd),
                cwd=str(cwd),
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
                creationflags=NO_WINDOW,
            )
            combined = ((done.stdout or "") + "\n" + (done.stderr or "")).strip()
            results.append(
                {
                    "command": cmd,
                    "ok": done.returncode == 0,
                    "exit_code": int(done.returncode),
                    "output": combined[-1200:],
                }
            )
            if done.returncode != 0:
                break
        except subprocess.TimeoutExpired:
            results.append(
                {
                    "command": cmd,
                    "ok": False,
                    "exit_code": -1,
                    "output": f"Timed out after {timeout}s.",
                }
            )
            break
        except OSError as exc:
            results.append({"command": cmd, "ok": False, "exit_code": -1, "output": str(exc)})
            break
    return results
