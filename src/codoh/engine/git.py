"""The project folder's git state for Codoh's header and Changes panel: the branch, what
changed, and each file's diff. Nothing is changed in the repository."""

import hashlib
import logging
import os
import shutil
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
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


def start(folder: Path, *args: str) -> subprocess.Popen | None:
    """A look at a repository whose output is read as it comes. None: git isn't there."""
    exe = shutil.which("git")
    if exe is None:
        return None
    try:
        return subprocess.Popen(
            [exe, *SETTINGS, "-C", str(folder), *args], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=quiet_env(),
            creationflags=NO_WINDOW,
        )  # fmt: skip
    except OSError:
        return None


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


def together(*asks) -> list:
    """What each of these gives, asked at the same time: a git that starts takes longer than its
    answer. All of them only read."""
    with ThreadPoolExecutor(len(asks)) as pool:
        running = [pool.submit(ask, *args) for ask, *args in asks]
        return [r.result() for r in running]


def info(folder: Path, git=_git) -> dict | None:
    """{branch, changed} for a repository, or None: how many files Changes lists."""
    said = git(folder, "status", "--porcelain=v2", "--branch", "-uall")
    if said is None:
        return None
    lines = [line for line in said.splitlines() if line.strip()]
    about = dict(line[2:].split(" ", 1) for line in lines if line.startswith("# branch."))
    branch = about.get("branch.head", "")
    if branch == "(detached)":  # its commit
        branch = git(folder, "rev-parse", "--short", "HEAD") or "detached"
    changed = sum(not line.startswith("#") for line in lines)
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


def files_stamp(folder: Path, names) -> str:
    """The same for these files, named from the repository's top: an edit changes it."""
    parts = []
    for name in names:
        try:
            st = os.stat(Path(folder) / name) if not Path(name).drive else None
        except OSError:
            st = None
        parts.append(f"{st.st_mtime_ns}:{st.st_size}" if st else "-")
    return hashlib.blake2b("|".join(parts).encode(), digest_size=8).hexdigest() if parts else ""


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


def states(folder: Path, git=_git) -> dict[str, str] | None:
    """{path: what happened to it} for each changed file, or None outside a repository. The
    paths begin at the repository's top, wherever in it `folder` is."""
    status = git(top(folder), "status", "--porcelain=v1", "-uall")
    if status is None:
        return None
    return {
        named(line[3:]): _STATUS.get((line[:2].strip() or "M")[0], "changed")
        for line in status.splitlines()
        if len(line) > 3
    }


def changes(folder: Path, git=_git) -> list[dict] | None:
    """Each changed file: {path, state, added, removed} (paths as `states` says), or None."""
    folder = top(folder)
    found, *counts = together(
        (states, folder, git),
        (git, folder, "diff", "--numstat"),
        (git, folder, "diff", "--numstat", "--cached"),
    )
    if found is None:
        return None
    numbers: dict[str, tuple[int, int]] = {}
    for line in "\n".join(c or "" for c in counts).splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            a, r = (int(x) if x.isdigit() else 0 for x in parts[:2])
            old = numbers.get(parts[2], (0, 0))
            numbers[parts[2]] = (old[0] + a, old[1] + r)
    listed = []
    for path, state in list(found.items())[:MAX_FILES]:
        added, removed = numbers.get(path, (0, 0))
        if state == "new":
            added = lines_in(folder / path)
        listed.append({"path": path, "state": state, "added": added, "removed": removed})
    return listed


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
    with ``rel == ""`` when `folder` itself is inside a repository. git is asked about all of
    them at the same time, while the folders are still being looked through.
    """
    root = Path(folder)
    if not root.is_dir():
        return []
    root = root.resolve()
    with ThreadPoolExecutor(8) as pool:
        own = pool.submit(info, root, git)
        nested = [(sub, pool.submit(info, sub, git)) for sub in _nested(root, max_depth, limit)]
        asked = [("", top(root).name or str(root), own.result())] + sorted(
            ((sub.relative_to(root).as_posix(), sub.name, said.result()) for sub, said in nested),
            key=lambda r: r[0].lower(),
        )
    return [{"rel": rel, "name": name, **said} for rel, name, said in asked if said][:limit]


def _nested(root: Path, max_depth: int, limit: int):
    """The repositories in `root`'s subfolders (not the ones inside those)."""
    queue: deque[tuple[Path, int]] = deque([(root, 0)])
    found = scanned = 0
    while queue:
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
            if found >= limit or scanned >= MAX_SCAN_DIRS:
                return
            if entry.name in _SKIP_DIRS or entry.name.startswith("."):
                continue
            scanned += 1
            sub = Path(entry.path)
            if (sub / ".git").exists():
                found += 1
                yield sub
            else:
                queue.append((sub, depth + 1))


__all__ = [
    "changes",
    "diff",
    "files_stamp",
    "find_repos",
    "git_dir",
    "info",
    "inside",
    "stamp",
    "states",
    "together",
    "top",
]
