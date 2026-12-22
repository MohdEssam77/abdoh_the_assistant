"""Checkpoints: the project's files before and after each reply (ABDOH_EPIC_24.md, story 309).

A checkpoint is a commit of the whole working tree (tracked and untracked, not ignored), made
with a temporary index, and kept under refs/codoh/checkpoints/<chat>/<n>: the user's branch,
index and stash are never touched, and it's never pushed (git pushes branches and tags only).
The temporary index begins as a copy of the user's: git knows then which files didn't change
since, and reads only the others (in a big project: 0.2 s instead of 1.5 s, twice a reply).
A reply's "after" checkpoint has its "before" one as parent, so `git show <after>` is exactly
what the reply changed. Putting files back changes the working tree only.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

PREFIX = "refs/codoh/checkpoints"
KEEP_DAYS = 30
SECONDS = 60  # the most one git command may take
WHO = {"GIT_AUTHOR_NAME": "Codoh", "GIT_AUTHOR_EMAIL": "codoh@localhost",
       "GIT_COMMITTER_NAME": "Codoh", "GIT_COMMITTER_EMAIL": "codoh@localhost"}  # fmt: skip


class CheckpointError(Exception):
    """git said no; the message is for people."""


class NotGit(CheckpointError):
    """The folder isn't in a git project: it has no checkpoints."""


def _git(folder: Path, *args: str, env: dict | None = None, ok=(0,)) -> str:
    try:
        done = subprocess.run(
            ["git", "-c", "core.quotepath=off", *args], cwd=folder, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=SECONDS,
            env={**os.environ, **(env or {})}, creationflags=NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CheckpointError(f"git didn't answer: {e}") from e
    if done.returncode not in ok:
        raise CheckpointError((done.stderr or done.stdout).strip()[:300] or "git failed")
    return done.stdout


def root(folder: str | Path) -> Path | None:
    """The git project's top folder, or None (no checkpoints outside git)."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    try:
        top = _git(folder, "rev-parse", "--show-toplevel").strip()
    except CheckpointError:
        return None
    return Path(top) if top else None


def snapshot(folder: str | Path, ref: str, parent: str = "") -> str:
    """Record the working tree as a commit kept at `ref`; its hash. `parent`: the checkpoint
    before (else the branch's latest commit, if any). No `ref`: only a look (nothing kept)."""
    return take(folder, ref, parent)[0]


def take(
    folder: str | Path, ref: str, parent: str = "", last: tuple[str, str] | None = None
) -> tuple[str, str]:
    """The same, as (its commit, its tree). `last`: the latest checkpoint; when the files are
    still as they were then, that one is the answer and nothing new is kept."""
    folder = Path(folder)
    if not folder.is_dir():
        raise NotGit("Not a git project.")
    try:
        said = _git(folder, "rev-parse", "--show-toplevel", "--git-path", "index",
                    "--revs-only", "HEAD").splitlines()  # fmt: skip
        top, kept, head = Path(said[0]), folder / said[1], said[2] if len(said) > 2 else ""
    except (CheckpointError, IndexError) as e:
        raise NotGit("Not a git project.") from e
    handle, index = tempfile.mkstemp(prefix="codoh-index-")
    os.close(handle)
    env = {"GIT_INDEX_FILE": index, **WHO}
    try:
        try:
            shutil.copy2(kept, index)  # its time too: git compares the files' times with it
        except OSError:  # none yet (nothing was ever added): git makes it
            os.unlink(index)
            if head:
                _git(top, "read-tree", head, env=env)
        _git(top, "add", "-A", "--", ".", env=env)
        tree = _git(top, "write-tree", env=env).strip()
        if last is not None and last[0] and tree == last[1]:
            return last
        base = parent or head
        args = ["commit-tree", tree, "-m", f"Codoh checkpoint {ref.rsplit('/', 1)[-1] or 'look'}"]
        if base:
            args[2:2] = ["-p", base]
        commit = _git(top, *args, env=env).strip()
        if ref:
            _git(top, "update-ref", ref, commit)
        return commit, tree
    finally:
        try:
            os.unlink(index)
        except OSError:
            pass


def changed(folder: str | Path, before: str, after: str) -> list[dict]:
    """The files that differ between two checkpoints: [{"path", "state", "added", "removed"}]."""
    if not before or not after or before == after:
        return []
    top = root(folder)
    if top is None:
        return []
    states = {"A": "added", "D": "deleted", "M": "changed", "R": "renamed"}
    names = {}
    for line in _git(top, "diff", "--name-status", "--no-renames", before, after).splitlines():
        state, _, path = line.partition("\t")
        if path:
            names[path] = states.get(state[:1], "changed")
    found = []
    for line in _git(top, "diff", "--numstat", "--no-renames", before, after).splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3 and parts[2] in names:
            num = lambda s: int(s) if s.isdigit() else 0  # noqa: E731 - binary files say "-"
            found.append({"path": parts[2], "state": names[parts[2]], "added": num(parts[0]),
                          "removed": num(parts[1])})  # fmt: skip
    return found


def restore(folder: str | Path, target: str, ref: str) -> tuple[str, list[dict]]:
    """Put the working tree back as it was at `target` (the index and branch stay): what
    changed since is undone, a file made since is removed, a deleted one comes back. The state
    before is kept at `ref` first (for Undo). (that state's commit, the files put back)."""
    top = root(folder)
    if top is None:
        raise CheckpointError("Not a git project.")
    now = snapshot(top, ref)
    files = changed(top, target, now)
    back = [f["path"] for f in files if f["state"] != "added"]  # in the checkpoint
    for chunk in range(0, len(back), 100):
        _git(top, "restore", f"--source={target}", "--worktree", "--", *back[chunk : chunk + 100])
    for f in files:
        if f["state"] == "added":  # made after the checkpoint
            try:
                (top / f["path"]).unlink()
            except OSError:
                log.info("Codoh couldn't remove %s", f["path"])
    return now, files


def drop(folder: str | Path, chat_id: str, older_than_days: float | None = None) -> int:
    """Forget a chat's checkpoints (all, or those older than so many days). How many."""
    top = root(folder)
    if top is None:
        return 0
    prefix = f"{PREFIX}/{chat_id}" if chat_id else PREFIX
    out = _git(top, "for-each-ref", "--format=%(refname)%00%(committerdate:unix)", prefix)
    gone = 0
    for line in out.splitlines():
        name, _, when = line.partition("\0")
        if older_than_days is not None:
            try:
                if time.time() - int(when) < older_than_days * 86400:
                    continue
            except ValueError:
                continue
        _git(top, "update-ref", "-d", name)
        gone += 1
    return gone
