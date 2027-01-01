"""A chat's own copy of its project (ABDOH_EPIC_27.md, stories 371 and 372): it works there, so
other chats and you don't notice, and its work is put into your folder when you say so.

git checks the same repository out into a second folder (a worktree) on a branch of its own,
`codoh/copy-<id>`: seconds, and little space, because the history is shared. It starts from your
folder as it is now, unsaved work too. The chat keeps {id, root, path, branch, base, brought}:

- `root` and `path`: the project's repository and the copy's top folder.
- `base`: the commit it started from. `brought`: up to where its work is in your folder ("" none
  yet). What's new is always from `brought` (or `base`) to the copy as it is now.

Private files (.env, keys) are never in these commits: `missing` names them, `take_along` copies
them. Nothing here knows about chats; manager.py does.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import stat
import time
import uuid
from pathlib import Path

from codoh.engine import checkpoints, git, gitops, parcel, project_config
from codoh.engine.checkpoints import WHO
from codoh.engine.gitops import GitFailed

log = logging.getLogger(__name__)

FOLDER = "copies"
BRANCH = "codoh/copy-"
SECONDS = 900  # a very big project on a slow disk
# What an agent reads first: when git ignores them they come along by themselves.
TOLD_IN = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "GEMINI.md")
# Files git ignores that a project hardly runs without, by their endings.
SETTINGS_ENDINGS = (".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".properties",
                    ".local")  # fmt: skip
SETTINGS_BYTES = 1_000_000
MOST_PRIVATE = 50
BUILT = {"dist", "build", "out", "target", "bin", "obj", "release"}  # made again, not settings
# git without the project's own hooks (they may install things, or ask), with long paths, and
# with as many at once as the computer likes.
QUIET = ("-c", "core.hooksPath=/dev/null", "-c", "core.longpaths=true",
         "-c", "checkout.workers=0")  # fmt: skip
MARKER = re.compile(rb"^<{7} ", re.M)


class CopyError(RuntimeError):
    """It didn't work, in words for people. `files`: the ones it's about."""

    def __init__(self, words: str, files: list[str] | None = None):
        super().__init__(words)
        self.files = files or []


def room(app_dir: Path) -> Path:
    """Where the copies are: outside every project, with a short path. Another profile (tests,
    CODOH_HOME) keeps them in its own folder."""
    app_dir = Path(app_dir)
    usual = (Path.home() / ".codoh", Path(os.environ.get("APPDATA") or Path.home()) / "Codoh")
    local = os.environ.get("LOCALAPPDATA")
    return (Path(local) / "Codoh" if local and app_dir in usual else app_dir) / FOLDER


def _out(folder: Path, *args: str, **how) -> str:
    try:
        return gitops._out(folder, *QUIET, *args, **{"seconds": 120, **how})
    except GitFailed as e:
        raise CopyError(str(e)) from e


def why_not(folder: str | Path) -> str:
    """Why this project can't have a copy ("": it can)."""
    folder = Path(folder)
    if not folder.is_dir():
        return "That folder doesn't exist anymore."
    if shutil.which("git") is None:
        return "Git isn't installed. The copy is made with it."
    try:
        root = parcel.top(folder)
        if root is None:
            return "This folder isn't a Git repository. The copy is made with Git."
        if not gitops._has_head(root):
            return "This repository has no commit yet. Make a first one."
        if (root / ".gitmodules").is_file() or next(git._nested(root, 4, 1), None) is not None:
            return "This folder has several repositories in it. A copy can only have one."
        busy = parcel._in_progress(root)
    except (GitFailed, parcel.ParcelError) as e:
        return str(e)
    return f"Finish {busy} in this project first, or stop it." if busy else ""


def as_it_is(folder: Path, words: str, **how) -> str:
    """The folder as it is, as a commit by Codoh. Its private files only when git has them."""
    try:
        return gitops.commit_as_is(folder, f"Codoh: {words}", env=WHO, **how)
    except GitFailed as e:
        raise CopyError(str(e)) from e


def make(
    folder: str | Path, room: Path, begun=lambda copy: None, like: dict | None = None
) -> tuple[dict, Path]:
    """A copy of the project in `folder`, and where the chat works in it (the same subfolder).
    `begun`: called with the copy before anything is on the disk. `like`: another copy of it,
    whose work the new one starts with."""
    folder = Path(folder)
    if cant := why_not(folder):
        raise CopyError(cant)
    root = parcel.top(folder)
    sub = Path(parcel._under(folder, root))
    if like:
        base, start = since(like), as_it_is(Path(like["path"]), "a chat's work", private=True)
    else:
        base, head = as_it_is(root, "the project as it was"), _out(root, "rev-parse", "HEAD")
        if _tree(root, base) == _tree(root, head.strip()):
            base = head.strip()  # nothing unsaved: it starts from your last commit itself
        start = base
    one = uuid.uuid4().hex[:6]
    path = Path(room) / one / (root.name or "project")
    copy = {"id": one, "root": str(root), "path": str(path), "branch": f"{BRANCH}{one}",
            "base": base, "brought": ""}  # fmt: skip
    begun(copy)
    path.parent.mkdir(parents=True, exist_ok=False)
    try:
        _out(root, "worktree", "add", "-q", "--no-track", "-b", copy["branch"], str(path), start,
             seconds=SECONDS)  # fmt: skip
        for name in _told_in(root, sub):
            if not (path / name).exists():
                (path / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(root / name, path / name)
        proj_cfg = project_config.load(root)
        if proj_cfg.get("ok") and proj_cfg.get("found"):
            work_dir = path if sub == Path(".") else path / sub
            if proj_cfg.get("copy_files"):
                copied = project_config.copy_declared_files(root, path, proj_cfg["copy_files"])
                if copied:
                    copy["copied_files"] = copied
            if proj_cfg.get("setup"):
                copy["setup"] = project_config.run_setup_hooks(work_dir, proj_cfg["setup"])
    except (CopyError, OSError):
        throw_away(copy)
        raise
    return copy, path if sub == Path(".") else path / sub


def _tree(root: Path, commit: str) -> str:
    return _out(root, "rev-parse", f"{commit}^{{tree}}").strip()


def _told_in(root: Path, sub: Path) -> list[Path]:
    places = [Path("."), *([sub] if sub != Path(".") else [])]
    return [place / name for place in places for name in TOLD_IN if (root / place / name).is_file()]


# ----- what git doesn't have -----


def missing(copy: dict) -> list[str]:
    """The project's private files and settings that aren't in the copy. Only their names: what's
    in them is never shown or logged."""
    root, path = Path(copy["root"]), Path(copy["path"])
    try:
        found = set(parcel.private(root, True))
        ignored = _out(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard",
                       "--directory")  # fmt: skip
    except (parcel.ParcelError, CopyError) as e:
        log.info("Codoh: couldn't look for private files: %s", e)
        return []
    for name in ignored.split("\0"):
        if name.lower().endswith(SETTINGS_ENDINGS) and not name.lower().endswith("desktop.ini"):
            try:
                if (root / name).stat().st_size <= SETTINGS_BYTES:
                    found.add(name)
            except OSError:
                continue
    own = (n for n in found if not BUILT & set(n.split("/")[:-1]) and not (path / n).exists())
    return sorted(own)[:MOST_PRIVATE]


def take_along(copy: dict, names: list[str]) -> int:
    """Copy these files of the project into the copy (only ones `missing` names); how many."""
    root, path = Path(copy["root"]), Path(copy["path"])
    wanted = set(names) & set(missing(copy))
    for name in sorted(wanted):
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / name, path / name)
    return len(wanted)


def packages(project: str | Path, folder: str | Path) -> str:
    """The command that installs the project's packages in the copy, when the project has them
    installed and the copy doesn't ("": nothing to do)."""
    project, folder = Path(project), Path(folder)
    commands = []
    if (project / "node_modules").is_dir() and not (folder / "node_modules").exists():
        for lock, command in (
            ("pnpm-lock.yaml", "pnpm install --frozen-lockfile"),
            ("yarn.lock", "yarn install"),
            ("bun.lockb", "bun install"),
            ("bun.lock", "bun install"),
            ("package-lock.json", "npm ci"),
            ("package.json", "npm install"),
        ):
            if (folder / lock).is_file():
                commands.append(command)
                break
    venv = next((v for v in (".venv", "venv") if (project / v / "pyvenv.cfg").is_file()), "")
    if venv and not (folder / venv).exists():
        pip = f"{venv}\\Scripts\\python -m pip install" if os.name == "nt" else (
            f"{venv}/bin/python -m pip install")  # fmt: skip
        for lock, command in (
            ("uv.lock", "uv sync"),
            ("poetry.lock", "poetry install"),
            ("requirements.txt", f"python -m venv {venv}; {pip} -r requirements.txt"),
            ("pyproject.toml", f"python -m venv {venv}; {pip} -e ."),
        ):
            if (folder / lock).is_file():
                commands.append(command)
                break
    return "; ".join(commands)


# ----- its work -----


def since(copy: dict) -> str:
    return copy.get("brought") or copy["base"]


def look(copy: dict) -> dict:
    """What's new in the copy: {head: it as a commit, view: only what's new as one commit, files:
    [names], added, removed}."""
    path, start = Path(copy["path"]), since(copy)
    if not path.is_dir():
        raise CopyError("The copy's folder isn't there anymore.")
    head = as_it_is(path, "a chat's work", private=True)
    files, added, removed = [], 0, 0
    for part in _out(path, "diff", "--numstat", "-z", "--no-renames", start, head).split("\0"):
        plus, _, rest = part.partition("\t")
        minus, tab, name = rest.partition("\t")
        if tab:  # a binary file says "-"
            files.append(name)
            added += int(plus) if plus.isdigit() else 0
            removed += int(minus) if minus.isdigit() else 0
    view = ""
    if files:
        view = _out(path, "commit-tree", _tree(path, head), "-p", start, "-m",
                    "Codoh: what's new in the copy", env=WHO).strip()  # fmt: skip
    return {"head": head, "view": view, "files": files, "added": added, "removed": removed}


def bring(copy: dict, head: str, ref: str = "") -> dict:
    """Put what's new, up to `head`, into the project's folder, uncommitted: all of it or none.
    What changes in the chat's `copy`. CopyError with `files` when the same places changed.
    `ref`: where the project as it is before is kept, as a checkpoint."""
    root, path, start = Path(copy["root"]), Path(copy["path"]), since(copy)
    try:
        before = checkpoints.snapshot(root, ref)
    except checkpoints.CheckpointError as e:
        raise CopyError(str(e)) from e
    try:
        gitops.put_in(root, start, head)
    except GitFailed as e:
        if e.code == "meets":
            raise CopyError(str(e), e.files) from e
        names = _out(root, "diff", "--name-only", "-z", "--no-renames", start, head).split("\0")
        try:  # a file was in use halfway: back to how it was
            checkpoints.restore_files(root, {n: before for n in names if n}, "")
        except checkpoints.CheckpointError:
            log.exception("Codoh: couldn't put the project's files back")
        raise CopyError(f"Nothing was put in. {e}") from e
    _move_on(path, head)
    return {"brought": head}


def _move_on(path: Path, commit: str) -> None:
    """The copy's branch at `commit`, which is the copy as it is: its Changes are what's new since.
    The files stay as they are."""
    try:
        _out(path, "reset", "-q", commit)
    except CopyError as e:  # its agent uses git just now: only what Changes shows
        log.info("Codoh: a copy's branch stays where it was: %s", e)


def take_back(copy: dict, before: str, head: str) -> dict:
    """The other way round: what `bring` put in goes out of the project again."""
    try:
        gitops.put_in(Path(copy["root"]), head, before or copy["base"])
    except GitFailed as e:
        raise CopyError(
            "You changed those places since, so nothing was taken out." if e.code == "meets"
            else str(e), e.files
        ) from e  # fmt: skip
    path = Path(copy["path"])
    if path.is_dir() and _out(path, "rev-parse", "HEAD").strip() == head:
        _move_on(path, _out(path, "rev-parse", f"{head}^").strip())
    return {"brought": before}


def meet(copy: dict) -> dict:
    """Merge your folder as it is now into the copy: {brought, open: [the files where both changed
    the same places]}. In those the copy has both versions between git's markers."""
    root, path = Path(copy["root"]), Path(copy["path"])
    mine = as_it_is(path, "a chat's work", private=True)
    _out(path, "reset", "-q", mine)
    yours = _out(root, "commit-tree", _tree(root, as_it_is(root, "the project as it is")), "-p",
                 since(copy), "-m", "Codoh: the project as it is", env=WHO).strip()  # fmt: skip
    try:
        done = gitops._run(path, *QUIET, "-c", "merge.conflictStyle=merge", "-c",
                           "rerere.enabled=false", "merge", "-q", "--no-commit", "--no-ff", yours,
                           check=False, seconds=SECONDS, env=WHO)  # fmt: skip
        meets = _out(path, "diff", "--name-only", "-z", "--diff-filter=U").split("\0")
    except GitFailed as e:
        raise CopyError(str(e)) from e
    found = sorted(filter(None, meets))
    if done.returncode != 0 and not found:
        raise CopyError((done.stderr or done.stdout).strip() or "git couldn't merge them.")
    _out(path, "reset", "-q", as_it_is(path, "the project's changes", private=True,
                                       parents=[yours]))  # fmt: skip
    return {"brought": yours, "open": found}


def still_open(copy: dict, names: list[str]) -> list[str]:
    """The files that still have git's markers in them."""
    found = []
    for name in names:
        try:
            if MARKER.search((Path(copy["path"]) / name).read_bytes()):
                found.append(name)
        except OSError:
            continue  # deleted: that settles it
    return found


# ----- and away with it -----


def _long(path: Path) -> str:
    """The path for Windows, however long the ones in it are."""
    return f"\\\\?\\{path}" if os.name == "nt" else str(path)


def size(copy: dict) -> int:
    """How many bytes its files take (a folder that's only linked doesn't count)."""
    total, folders = 0, [_long(Path(copy["path"]))]
    while folders:
        try:
            with os.scandir(folders.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        if not entry.is_junction():
                            folders.append(entry.path)
                    else:
                        total += entry.stat(follow_symlinks=False).st_size
        except OSError:
            continue
    return total


def is_ours(copy: dict) -> bool:
    """Whether this is a folder `make` made: nothing else is ever removed."""
    path, one = Path(copy.get("path") or ""), str(copy.get("id") or "")
    return bool(
        re.fullmatch(r"[0-9a-f]{6}", one)
        and path.is_absolute()
        and path.parent.name == one
        and path.parent.parent.name == FOLDER
        and copy.get("branch") == f"{BRANCH}{one}"
    )


def throw_away(copy: dict, tries: int = 1) -> bool:
    """The copy's folder and its branch go. False: Windows still holds something in it, so its
    folder stays for now, and this has to be tried again."""
    if not is_ours(copy):
        log.warning("Codoh: that isn't a copy, so it stays: %s", copy.get("path"))
        return True
    path, root = Path(copy["path"]), Path(copy["root"])
    home = path.parent
    gone = home.with_name(f"{home.name}.gone")  # all of it or nothing: a held one can't be moved
    for n in range(tries):
        try:
            if home.exists():
                os.replace(home, gone)
            break
        except OSError as e:
            log.info("Codoh: a copy's folder is still in use: %s", e)
            time.sleep(0.5 if n + 1 < tries else 0)
    else:
        return False
    if gone.exists():
        shutil.rmtree(_long(gone), onexc=_writable)
    if root.is_dir():
        for args in (["worktree", "remove", "--force", "--force", str(path)],
                     ["branch", "-q", "-D", copy["branch"]]):  # fmt: skip
            done = gitops._run(root, *QUIET, *args, check=False)
            if done.returncode != 0:
                log.info("Codoh: git %s: %s", args[0], done.stderr.strip())
    return not gone.exists()


def _writable(remove, path, _error) -> None:
    """A read-only file: allowed, then once more. What still stays is tried again later."""
    try:
        os.chmod(path, stat.S_IWRITE)
        remove(path)
    except OSError as e:
        log.info("Codoh: couldn't remove a file of a copy: %s", e)
