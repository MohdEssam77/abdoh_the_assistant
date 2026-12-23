"""The project folder's git state for Codoh's header and Changes panel: the branch, what
changed, and each file's diff. Nothing is changed in the repository."""

import logging
import os
import shutil
import subprocess
from collections import deque
from pathlib import Path

from abdoh_core.ai.agents.cards import DIFF_LINES, unified
from abdoh_core.proc import NO_WINDOW

log = logging.getLogger(__name__)

SECONDS = 8
SETTINGS = (  # for every git command of ours
    "-c", "core.quotePath=off",  # names as they are: "übung.py", not "\303\274bung.py"
    "-c", "diff.autoRefreshIndex=off",  # a diff saves nothing either (see quiet_env)
)  # fmt: skip
NAMES = "--literal-pathspecs"  # "app/[id]/page.tsx" is that file, not app/i/page.tsx as well
MAX_FILES = 300
MAX_REPOS = 30
MAX_SCAN_DIRS = 400
_SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
        ".nuxt",
        ".dart_tool",
        ".gradle",
        "target",
        ".tox",
        ".eggs",
    }
)


def quiet_env() -> dict:
    """For a look at a repository: git doesn't take its lock to save what it noticed on the way.
    An agent's own `git commit` at that moment would fail ("index.lock: File exists")."""
    return {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}


def _git(folder: Path, *args: str, run=subprocess.run) -> str | None:
    """git's output, or None when git isn't there, the folder isn't a repository, or it
    failed."""
    exe = shutil.which("git")
    if exe is None:
        return None
    try:
        done = run(
            [exe, *SETTINGS, *([NAMES] if "--" in args else []), "-C", str(folder), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=SECONDS,
            env=quiet_env(),
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def info(folder: Path, git=_git) -> dict | None:
    """{branch, changed} for a repository, or None: how many files Changes lists."""
    branch = git(folder, "branch", "--show-current")  # works before the first commit too
    if branch is None:
        return None
    if not branch.strip():  # a detached HEAD: its commit
        branch = git(folder, "rev-parse", "--short", "HEAD") or "detached"
    status = git(folder, "status", "--porcelain=v1", "-uall") or ""
    changed = len([line for line in status.splitlines() if line.strip()])
    return {"branch": branch.strip() or "HEAD", "changed": changed}


def top(folder: Path) -> Path:
    """The repository's top folder when `folder` is somewhere inside one (git names the files
    from there), else `folder` itself."""
    folder = Path(folder)
    return next((p for p in (folder, *folder.parents) if (p / ".git").exists()), folder)


def git_dir(folder: Path) -> Path | None:
    """The repository's own folder: `.git`, or where a worktree's `.git` file points."""
    dot = Path(folder) / ".git"
    if dot.is_dir():
        return dot
    if dot.is_file():
        try:
            text = dot.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return None
        if text.startswith("gitdir:"):
            found = Path(text[7:].strip())
            return found if found.is_absolute() else (Path(folder) / found).resolve()
    return None


def stamp(folder: Path, repos=()) -> str:
    """A cheap fingerprint of a repository's state, read without running git (story 318A): its
    index, HEAD, the current branch and the packed refs. A commit, checkout, stash, staging or
    pull made anywhere (a terminal, an editor) changes it. `repos`: the folder's nested
    repositories, for a folder that holds several. "" when none is a repository."""
    parts = []
    for root in [Path(folder), *[Path(r) for r in repos]]:
        found = git_dir(top(root))
        if found is None:
            continue
        common = found
        try:  # a worktree keeps its refs in the main repository
            shared = (found / "commondir").read_text(encoding="utf-8").strip()
            common = (found / shared).resolve()
        except OSError:
            pass
        names = [found / "index", found / "HEAD", found / "MERGE_HEAD", common / "packed-refs",
                 common / "refs" / "stash"]  # fmt: skip
        try:
            head = (found / "HEAD").read_text(encoding="utf-8", errors="replace").strip()
            if head.startswith("ref:"):
                names.append(common / head[4:].strip())
        except OSError:
            pass
        for name in names:
            try:
                st = os.stat(name)
                parts.append(f"{st.st_mtime_ns}:{st.st_size}")
            except OSError:
                parts.append("-")
    return "|".join(parts)


_STATUS = {
    "M": "changed",
    "A": "added",
    "D": "deleted",
    "R": "renamed",
    "?": "new",
    "U": "conflict",
}


def named(text: str) -> str:
    """The file a `git status --porcelain=v1` line is about (a rename: its new name), without
    the quotes git puts around a name with spaces."""
    return text.split(" -> ", 1)[-1].strip().strip('"')


def changes(folder: Path, git=_git) -> list[dict] | None:
    """Each changed file: {path, state, added, removed}, or None outside a repository. The
    paths begin at the repository's top, wherever in it `folder` is."""
    folder = top(folder)
    status = git(folder, "status", "--porcelain=v1", "-uall")
    if status is None:
        return None
    numbers: dict[str, tuple[int, int]] = {}
    for staged in (False, True):
        args = ["diff", "--numstat", *(["--cached"] if staged else [])]
        for line in (git(folder, *args) or "").splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                a, r = (int(x) if x.isdigit() else 0 for x in parts[:2])
                old = numbers.get(parts[2], (0, 0))
                numbers[parts[2]] = (old[0] + a, old[1] + r)
    found = []
    for line in status.splitlines()[:MAX_FILES]:
        if len(line) < 4:
            continue
        code, path = line[:2], named(line[3:])
        mark = (code.strip() or "M")[0]
        added, removed = numbers.get(path, (0, 0))
        if mark == "?":
            added = lines_in(Path(folder) / path)
        found.append(
            {
                "path": path,
                "state": _STATUS.get(mark, "changed"),
                "added": added,
                "removed": removed,
            }
        )
    return found


def beginning(path: Path) -> bytes:
    """A new file's first 2 MB (nobody reads on from there), or nothing when it isn't text."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(2_000_000)
    except OSError:
        return b""
    return b"" if b"\0" in data[:4096] else data


def lines_in(path: Path) -> int:
    data = beginning(path)
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def far(path: Path, root: Path) -> bool:
    """Whether it's on another computer's share (\\\\pc\\share\\…) and not the project's own one.
    Only looking there makes Windows sign in to that computer, and a text can name any."""
    return path.drive.startswith("\\\\") and path.drive.lower() != root.drive.lower()


def inside(folder: Path, path: str) -> Path | None:
    """`path` (relative to the folder, or absolute) when it's inside the folder, else None."""
    root = Path(folder).resolve()
    raw = Path(str(path or ".").strip() or ".")
    if far(raw, root):
        return None
    try:
        target = (raw if raw.is_absolute() else root / raw).resolve()
    except OSError:
        return None
    return target if target == root or target.is_relative_to(root) else None


def diff(folder: Path, path: str, git=_git) -> str:
    """One file's changes as a unified diff (a new file: all of it); `path` as `changes` says."""
    folder = top(folder)
    target = inside(folder, path)
    if target is None:
        return ""
    name = target.relative_to(Path(folder).resolve()).as_posix()
    text = (git(folder, "diff", "HEAD", "--", name) or "").strip()
    if not text:
        text = (git(folder, "diff", "--", name) or "").strip()
    lines = (text or new_file(folder, name, git)).splitlines()
    return "\n".join(lines[:DIFF_LINES]) + ("\n…" if len(lines) > DIFF_LINES else "")


def new_file(folder: Path, name: str, git=_git) -> str:
    """A file git doesn't have yet, as a diff (all of it is new); "" for one it has."""
    path = Path(folder) / name
    if not path.is_file() or (git(folder, "ls-files", "--", name) or "").strip():
        return ""
    text = unified("", beginning(path).decode("utf-8", errors="replace"), name)
    if not text and path.stat().st_size:  # not text: as git says it
        return f"Binary files /dev/null and b/{name} differ"
    return text


def find_repos(
    folder: Path,
    max_depth: int = 4,
    limit: int = MAX_REPOS,
    git=_git,
) -> list[dict]:
    """Find git repositories at `folder` and inside its subfolders up to `max_depth`.

    Each entry is ``{"rel": posix_rel, "name": dir_name, "branch": str, "changed": int}``,
    with ``rel == ""`` when `folder` itself is inside a repository.
    """
    root = Path(folder)
    if not root.is_dir():
        return []
    root = root.resolve()
    found: list[dict] = []
    root_info = info(root, git=git)
    if root_info is not None:
        found.append(
            {
                "rel": "",
                "name": top(root).name or str(root),
                "branch": root_info["branch"],
                "changed": root_info["changed"],
            }
        )
    sub_found: list[dict] = []
    queue: deque[tuple[Path, int]] = deque([(root, 0)])
    scanned = 0
    while queue and len(found) + len(sub_found) < limit and scanned < MAX_SCAN_DIRS:
        current, depth = queue.popleft()
        if depth >= max_depth:
            continue
        try:
            with os.scandir(current) as it:
                entries = sorted(
                    (e for e in it if e.is_dir(follow_symlinks=False)),
                    key=lambda e: e.name.lower(),
                )
        except OSError:
            continue
        for entry in entries:
            if len(found) + len(sub_found) >= limit or scanned >= MAX_SCAN_DIRS:
                break
            name = entry.name
            if name in _SKIP_DIRS or name.startswith("."):
                continue
            scanned += 1
            sub = Path(entry.path)
            if (sub / ".git").exists():
                sub_info = info(sub, git=git)
                if sub_info is not None:
                    sub_found.append(
                        {
                            "rel": sub.relative_to(root).as_posix(),
                            "name": name,
                            "branch": sub_info["branch"],
                            "changed": sub_info["changed"],
                        }
                    )
                continue
            queue.append((sub, depth + 1))
    sub_found.sort(key=lambda r: r["rel"].lower())
    return found + sub_found


__all__ = ["changes", "diff", "find_repos", "git_dir", "info", "inside", "stamp", "top"]
