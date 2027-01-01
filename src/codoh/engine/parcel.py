"""A project packed for another computer, as it is now, and unpacked there (codoh/engine/moving.py
moves the chat with it).

With git: one bundle with the commits the other computer doesn't have, and your unsaved work as a
commit on top (new and changed files, not what .gitignore names). Your branch, your index and your
files stay as they are: the commit is made with an index of its own, under refs that go again. There
it becomes a repository of its own, on the same branch, with the same changes still uncommitted and
the same ones staged. Without git: the files themselves.

Private files (cloud.SECRETS: .env, keys) never go along by themselves: `private` lists them, and
only the ones you said yes to are packed.
"""

from __future__ import annotations

import fnmatch
import logging
import os
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from codoh.engine import gitops
from codoh.engine.gitops import LAUNCH_FOLDER, SECRETS, GitFailed

log = logging.getLogger(__name__)

# Made again from the project's own files, and only right for the computer they were made on.
HEAVY = frozenset({"node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache",
                   ".ruff_cache", ".tox", ".gradle"})  # fmt: skip
MAX_FILES = 200_000  # looked at, at most
MAX_BYTES = 4 * 1024**3  # a project without git, at most
MAX_PRIVATE = 50
PRIVATE_BYTES = 5 * 1024 * 1024
KNOWN = 400  # the latest commits the other computer is asked about
BASES = 20  # ... and how many of the ones it has are named to git
LONG = 1800.0
REFS = "refs/codoh/move"
BUSY = {
    "MERGE_HEAD": "a merge",
    "rebase-merge": "a rebase",
    "rebase-apply": "a rebase",
    "CHERRY_PICK_HEAD": "a cherry-pick",
    "REVERT_HEAD": "a revert",
}
# Big files kept by Git LFS stay there as their short stand-ins: `git lfs pull` gets them.
NO_LFS = {"GIT_LFS_SKIP_SMUDGE": "1"}


class ParcelError(RuntimeError):
    """It didn't work, in words for the user."""


def _git(root: Path, *args: str, **kw) -> str:
    kw.setdefault("seconds", 300.0)
    try:
        return gitops._out(root, *args, **kw)
    except GitFailed as e:
        raise ParcelError(e.error) from e


def _ask(root: Path, *args: str) -> str:
    """git's answer on one line, or "" when it has none."""
    try:
        done = gitops._run(root, *args, check=False, seconds=60)
    except GitFailed as e:
        raise ParcelError(e.error) from e
    return done.stdout.strip() if done.returncode == 0 else ""


def top(folder: Path) -> Path | None:
    """The repository this folder is in (None: it isn't in one)."""
    if shutil.which("git") is None:
        return None
    found = _ask(folder, "rev-parse", "--show-toplevel")
    return Path(found) if found else None


def _under(folder: Path, root: Path) -> str:
    """The folder in its repository, with / ("" for the repository itself)."""
    try:
        rel = Path(folder).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return ""
    return "" if rel == "." else rel


def _files(folder: Path):
    """(path with /, DirEntry) of each file, without HEAVY folders, git's own and links."""
    folders, seen = [(str(folder), "")], 0
    while folders:
        path, rel = folders.pop()
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    name = f"{rel}{entry.name}"
                    if entry.is_symlink() or entry.is_junction():
                        continue
                    if entry.is_dir():
                        if entry.name not in HEAVY and entry.name != ".git":
                            folders.append((entry.path, f"{name}/"))
                        continue
                    seen += 1
                    if seen > MAX_FILES:
                        raise ParcelError("This folder has too many files to move.")
                    yield name, entry
        except OSError:
            log.debug("Codoh: couldn't look in a folder", exc_info=True)


def is_private(name: str) -> bool:
    last = name.rsplit("/", 1)[-1].lower()
    return any(fnmatch.fnmatchcase(last, pattern.lower()) for pattern in SECRETS)


def private(root: Path, git: bool) -> list[str]:
    """The private files that wouldn't go along by themselves: not in git, or changed since."""
    found = []
    for name, entry in _files(root):
        if is_private(name) and entry.stat().st_size <= PRIVATE_BYTES:
            found.append(name)
    if git and found:
        kept = set(filter(None, _git(root, "ls-files", "-z").split("\0")))
        head = _ask(root, "rev-parse", "--verify", "-q", "HEAD")
        now = _git(root, "diff", "--name-only", "-z", "HEAD").split("\0") if head else []
        found = [name for name in found if name not in kept or name in now]
    return sorted(found)[:MAX_PRIVATE]


def look(folder: Path) -> dict:
    """What moving this folder takes: {git, root, private, why_not}."""
    folder = Path(folder)
    if not folder.is_dir():
        return {"why_not": "That folder doesn't exist anymore.", "private": []}
    root = top(folder)
    try:
        if root is None:
            size = sum(entry.stat().st_size for _, entry in _files(folder))
            why = "This folder is too big to move (over 4 GB)." if size > MAX_BYTES else ""
            return {"git": False, "private": private(folder, False), "why_not": why}
        busy = _in_progress(root)
        why = (
            f"Finish {busy} in this project first, or stop it. Then move the chat." if busy else ""
        )
        return {"git": True, "private": private(root, True), "why_not": why}
    except ParcelError as e:
        return {"why_not": str(e), "private": []}


def weight(folder: Path) -> int:
    """About how much there is to send when the other computer has nothing of it, in bytes."""
    root = top(folder)
    if root is None:
        return sum(entry.stat().st_size for _, entry in _files(folder))
    said = dict(line.split(": ") for line in _git(root, "count-objects", "-v").splitlines()
                if ": " in line)  # fmt: skip
    return 1024 * sum(int(said.get(key, 0)) for key in ("size", "size-pack"))


def _in_progress(root: Path) -> str:
    for name, words in BUSY.items():
        path = _ask(root, "rev-parse", "--git-path", name)
        if path and (root / path).exists():
            return words
    return ""


def commits(folder: Path) -> list[str]:
    """The latest commits here, newest first: the other computer says which ones it has."""
    root = top(folder)
    if root is None or not _ask(root, "rev-parse", "--verify", "-q", "HEAD"):
        return []
    if _ask(root, "rev-parse", "--is-shallow-repository") == "true":
        return []  # what came before isn't here: it's sent as it is
    tips = [
        "HEAD",
        *(["@{upstream}"] if _ask(root, "rev-parse", "-q", "--verify", "@{upstream}") else []),
    ]
    return _git(root, "rev-list", f"--max-count={KNOWN}", *tips).split()


def having(folders: list[Path], shas: list[str]) -> tuple[Path | None, list[str]]:
    """The repository among these folders that has most of these commits, and the ones it has."""
    shas = [s for s in shas if re.fullmatch(r"[0-9a-f]{40,64}", str(s))][: KNOWN * 2]
    best: tuple[Path | None, list[str]] = (None, [])
    if not shas:
        return best
    looked = set()
    for folder in folders:
        try:
            root = top(folder) if folder.is_dir() else None
            if root is None or root in looked:
                continue
            looked.add(root)
            if _ask(root, "rev-parse", "--is-shallow-repository") == "true":
                continue
            said = _git(root, "cat-file", "--batch-check", stdin="\n".join(shas) + "\n")
        except ParcelError:
            continue
        has = [line.split()[0] for line in said.splitlines() if " commit " in line]
        if len(has) > len(best[1]):
            best = (root, has)
    return best[0], best[1][:BASES]


def trees(root: Path, head: str) -> tuple[str, str]:
    """(the files as they are now, what's staged), as git trees, without private files. Made in a
    copy of the index: it knows which files didn't change, so even a big project is quick."""
    index = root / _git(root, "rev-parse", "--git-path", "index").strip()
    mine = index.with_name(f"codoh-{uuid.uuid4().hex[:8]}.index")
    env = {"GIT_INDEX_FILE": str(mine)}
    secret = [f":(top,glob,icase)**/{name}" for name in SECRETS]

    def leave_out_secrets() -> None:
        if head:
            _git(root, "reset", "-q", "HEAD", "--", *secret, env=env, names=False)
        else:
            _git(
                root,
                "rm",
                "-r",
                "-q",
                "--cached",
                "--ignore-unmatch",
                "--",
                *secret,
                env=env,
                names=False,
            )

    try:
        if index.is_file():
            shutil.copy2(index, mine)
        leave_out_secrets()
        staged = _git(root, "write-tree", env=env).strip()
        others = f":(top,exclude,glob){LAUNCH_FOLDER}*"
        _git(root, "add", "--all", "--", ":/", others, env=env, names=False, seconds=LONG)
        leave_out_secrets()
        return _git(root, "write-tree", env=env).strip(), staged
    finally:
        mine.unlink(missing_ok=True)
        Path(f"{mine}.lock").unlink(missing_ok=True)


def _plain_url(url: str) -> str:
    """A remote without the name and password some have in them."""
    return re.sub(r"^(https?://)[^@/]+@", r"\1", str(url or "").strip())


def pack(
    folder: Path, out: zipfile.ZipFile, room: Path, have: list[str], said_yes: list[str]
) -> dict:
    """The project into the parcel; what the other computer needs to know of it. `room`: a folder
    for the bundle while it's made."""
    folder = Path(folder)
    root = top(folder)
    base = root or folder
    wanted = set(said_yes) & set(private(base, root is not None))
    info = _pack_git(root, folder, out, room, have) if root else _pack_files(folder, out)
    for name in sorted(wanted):
        out.write(base / name, f"private/{name}", zipfile.ZIP_DEFLATED)
    return {**info, "name": base.name or "project", "private": sorted(wanted)}


def _pack_files(folder: Path, out: zipfile.ZipFile) -> dict:
    size = count = 0
    for name, entry in _files(folder):
        if is_private(name):
            continue
        size += entry.stat().st_size
        if size > MAX_BYTES:
            raise ParcelError("This folder is too big to move (over 4 GB).")
        out.write(entry.path, f"files/{name}", zipfile.ZIP_DEFLATED, compresslevel=1)
        count += 1
    return {"git": False, "sub": "", "files": count}


def _pack_git(root: Path, folder: Path, out: zipfile.ZipFile, room: Path, have: list[str]) -> dict:
    busy = _in_progress(root)
    if busy:
        raise ParcelError(f"Finish {busy} in this project first, or stop it.")
    head = _ask(root, "rev-parse", "--verify", "-q", "HEAD")
    branch = _ask(root, "symbolic-ref", "--short", "-q", "HEAD")
    tree, staged = trees(root, head)
    parents = ["-p", head] if head else []
    refs = {"work": _commit(root, tree, parents), "staged": _commit(root, staged, parents)}
    if head:
        refs["head"] = head
    follows = {}
    up = _ask(root, "rev-parse", "-q", "--verify", "@{upstream}") if branch else ""
    if up and _ask(root, "config", f"branch.{branch}.remote") == "origin":
        name = _ask(root, "config", f"branch.{branch}.merge").removeprefix("refs/heads/")
        if name:
            refs["up"] = up
            follows = {"branch": name, "commit": up}
    here = f"{REFS}/{uuid.uuid4().hex[:8]}"
    bundle = Path(room) / "code.bundle"
    try:
        for name, sha in refs.items():
            _git(root, "update-ref", f"{here}/{name}", sha)
        known = [f"^{sha}" for sha in have if _ask(root, "cat-file", "-t", sha) == "commit"]
        _git(root, "bundle", "create", "-q", str(bundle), *(f"{here}/{n}" for n in refs), *known,
             seconds=LONG)  # fmt: skip
        out.write(bundle, "code.bundle", zipfile.ZIP_STORED)
    finally:
        for name in refs:
            _ask(root, "update-ref", "-d", f"{here}/{name}")
        bundle.unlink(missing_ok=True)
    notes = []
    if (root / ".gitmodules").is_file():
        notes.append("Its submodules are empty there until you run: git submodule update --init")
    attributes = root / ".gitattributes"
    if attributes.is_file() and "filter=lfs" in attributes.read_text("utf-8", "replace"):
        notes.append("Its big files (Git LFS) come when you run: git lfs pull")
    shallow = root / (_ask(root, "rev-parse", "--git-path", "shallow") or "shallow")
    return {
        "git": True,
        "sub": _under(folder, root),
        "refs": here,
        "head": head,
        "branch": branch,
        "work": refs["work"],
        "staged": refs["staged"],
        "tree": tree,
        "staged_tree": staged,
        "follows": follows,
        "origin": _plain_url(_ask(root, "remote", "get-url", "origin")),
        "user": {k: _ask(root, "config", "--local", f"user.{k}") for k in ("name", "email")},
        "shallow": shallow.read_text("ascii") if shallow.is_file() else "",
        "notes": notes,
    }


def _commit(root: Path, tree: str, parents: list[str]) -> str:
    me = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
          for what, value in (("NAME", "Codoh"), ("EMAIL", "codoh@localhost"))}  # fmt: skip
    return _git(root, "commit-tree", tree, *parents, "-m", "Codoh: moving", env=me).strip()


# ----- there -----


def _inside(root: Path, name: str) -> Path:
    """Where a packed file goes: always in the project, whatever its name says."""
    parts = PurePosixPath(name).parts
    if not parts or any(p in ("..", "/", "") or ":" in p or "\\" in p for p in parts):
        raise ParcelError("That parcel has a file with a name Codoh doesn't take.")
    target = root.joinpath(*parts)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ParcelError("That parcel has a file with a name Codoh doesn't take.")
    return target


def _take_out(parcel: zipfile.ZipFile, prefix: str, root: Path, over: bool) -> list[str]:
    """The files under `prefix` into `root`. `over` False: one that's there already stays."""
    stayed = []
    for item in parcel.infolist():
        if not item.filename.startswith(prefix) or item.is_dir():
            continue
        name = item.filename[len(prefix) :]
        target = _inside(root, name)
        if not over and target.exists():
            stayed.append(name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with parcel.open(item) as source, open(target, "wb") as file:
            shutil.copyfileobj(source, file, 1024 * 1024)
        try:
            when = time.mktime((*item.date_time, 0, 0, -1))
            os.utime(target, (when, when))
        except (OSError, OverflowError, ValueError):
            pass
    return stayed


def _free(parent: Path, name: str) -> Path:
    """A folder nobody has yet: project, project-2, ..."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", str(name)).strip(". ")[:60] or "project"
    for n in range(1, 1000):
        path = parent / (clean if n == 1 else f"{clean}-{n}")
        if not path.exists():
            return path
    raise ParcelError(f"There are too many copies of {clean} in {parent}.")


def remove(folder: Path) -> None:
    def writable(function, path, _error) -> None:  # git's own files are read-only on Windows
        try:
            os.chmod(path, 0o700)
            function(path)
        except OSError:
            pass

    shutil.rmtree(folder, onexc=writable)


def unpack(
    parcel: zipfile.ZipFile, info: dict, parent: Path, room: Path, base: Path | None
) -> Path:
    """The project as a copy of its own in `parent`; its folder. All of it, or nothing: it's made
    next to where it goes, and gets its name when it's whole. `base`: a repository here with the
    commits that weren't sent (it's only read)."""
    parent.mkdir(parents=True, exist_ok=True)
    making = parent / f".codoh-moving-{uuid.uuid4().hex[:8]}"
    try:
        if info.get("git"):
            _unpack_git(parcel, info, making, room, base)
        else:
            making.mkdir()
            _take_out(parcel, "files/", making, True)
        _take_out(parcel, "private/", making, True)
        for wait in (0.05, 0.2, 0.5, 1.0, 2.0, 0):
            target = _free(parent, info.get("name") or "project")
            try:
                making.rename(target)
                return target
            except OSError:  # an antivirus still looks at it
                if not wait:
                    raise
                time.sleep(wait)
        raise ParcelError("The project couldn't get its name.")
    finally:
        if making.exists():
            remove(making)


def _bundle(parcel: zipfile.ZipFile, room: Path) -> Path:
    path = Path(room) / f"{uuid.uuid4().hex[:8]}.bundle"
    with parcel.open("code.bundle") as source, open(path, "wb") as file:
        shutil.copyfileobj(source, file, 1024 * 1024)
    return path


_SAFE_ORIGIN_RE = re.compile(r"^(?:https?|ssh)://[^-\s]\S*$", re.I)
# git's short form, "me@host:path" or an alias of ~/.ssh/config ("work:team/app"). Two letters or
# more before the ":", as one is a Windows drive, and no "::" (ext:: runs a command).
_SHORT_ORIGIN_RE = re.compile(r"^(?:[\w.+-]+@)?\w[\w.-]+:(?!:|//)[^-\s]\S*$")


def _safe_origin(url: str) -> str:
    raw = str(url or "").strip()
    if not raw or raw.startswith("-") or any(ord(c) < 32 for c in raw):
        return ""
    if _SAFE_ORIGIN_RE.fullmatch(raw):
        return raw
    # Allow an existing local bare/git repository path (never file://, ext::, a flag, or a folder
    # on another computer: only looking at that one would sign in there).
    if "://" in raw or "::" in raw or raw.lower().startswith("file:"):
        return ""
    if raw.startswith(("\\\\", "//")):
        return ""
    if _SHORT_ORIGIN_RE.fullmatch(raw):
        return raw
    p = Path(raw)
    if p.is_dir() and ((p / "HEAD").is_file() or (p / ".git").exists()):
        return raw
    return ""


def _fetch(root: Path, parcel: zipfile.ZipFile, info: dict, room: Path) -> None:
    for name in ("work", "staged", "head", "tree", "staged_tree"):
        if info.get(name) and not re.fullmatch(r"[0-9a-f]{40,64}", str(info[name])):
            raise ParcelError("That parcel isn't one Codoh made.")
    if not re.fullmatch(re.escape(REFS) + r"/[0-9a-f]{8}", str(info.get("refs"))):
        raise ParcelError("That parcel isn't one Codoh made.")
    bundle = _bundle(parcel, room)
    try:
        _git(root, "-c", "gc.auto=0", "fetch", "-q", "--no-tags", "--no-write-fetch-head",
             str(bundle), f"{info['refs']}/*:{info['refs']}/*", seconds=LONG)  # fmt: skip
    finally:
        bundle.unlink(missing_ok=True)


def _drop_refs(root: Path, info: dict) -> None:
    for name in ("work", "staged", "head", "up"):
        _ask(root, "update-ref", "-d", f"{info['refs']}/{name}")


def _branch(root: Path, info: dict) -> str:
    """The branch's name, when git takes it as one ("" otherwise: on no branch)."""
    name = str(info.get("branch") or "")
    return name if name and _ask(root, "check-ref-format", "--branch", name) == name else ""


def _unpack_git(
    parcel: zipfile.ZipFile, info: dict, making: Path, room: Path, base: Path | None
) -> None:
    if base is not None:  # the commits it has: linked, not copied, on the same disk
        _git(base, "clone", "-q", "--local", "--no-checkout", "--no-tags", str(base), str(making),
             seconds=LONG)  # fmt: skip
        _git(making, "remote", "remove", "origin")
        for ref in _git(making, "for-each-ref", "--format=%(refname)").split():
            _git(making, "update-ref", "-d", ref)
    else:
        _git(making.parent, "init", "-q", str(making))
    if info.get("shallow"):  # nobody has what came before: git is told so, as it was there
        (making / ".git" / "shallow").write_text(str(info["shallow"]), "ascii")
    _fetch(making, parcel, info, room)
    head, branch = info.get("head") or "", _branch(making, info)
    if branch:
        _git(making, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
        if head:
            _git(making, "update-ref", f"refs/heads/{branch}", head)
    elif head:
        _git(making, "update-ref", "--no-deref", "HEAD", head)
    _git(making, "read-tree", "--reset", "-u", info["work"], env=NO_LFS, seconds=LONG)
    _git(making, "read-tree", info["staged"])  # staged there: staged here
    _ask(making, "update-index", "-q", "--refresh")
    origin = _safe_origin(str(info.get("origin") or ""))
    if origin:
        _git(making, "remote", "add", "--", "origin", origin)
        follows = info.get("follows") or {}
        name = _branch(making, {"branch": follows.get("branch")})
        commit = str(follows.get("commit") or "")
        if (
            branch
            and name
            and re.fullmatch(r"[0-9a-f]{40,64}", commit)
            and _ask(making, "cat-file", "-t", commit) == "commit"
        ):
            _git(making, "update-ref", f"refs/remotes/origin/{name}", commit)
            _git(making, "config", "--", f"branch.{branch}.remote", "origin")
            _git(making, "config", "--", f"branch.{branch}.merge", f"refs/heads/{name}")
    for key, value in (info.get("user") or {}).items():
        if key in ("name", "email") and value:
            _git(making, "config", "--", f"user.{key}", str(value))
    _drop_refs(making, info)


def _in_the_way(root: Path, old: str, new: str) -> bool:
    """Is there a file here already where the work has a new one? git knows of none, so it's one
    .gitignore names, and git would write over it."""
    added = _git(root, "diff-tree", "-r", "-z", "--name-only", "--no-renames", "--diff-filter=A",
                 old, new)  # fmt: skip
    for name in filter(None, added.split("\0")):
        path = root / name
        if os.path.lexists(path):
            return True
        for parent in path.parents:
            if parent == root or parent.is_dir():
                break
            if os.path.lexists(parent):
                return True
    return False


def bring_home(parcel: zipfile.ZipFile, info: dict, folder: Path, left: dict, room: Path) -> bool:
    """The chat comes back to the folder it left (`left`: what `pack` said then). When nothing
    changed there since, that folder goes on from where the work is now, and what git ignores
    (installed packages, .env) is still there. False, with everything as it was: something did
    change, so the work gets a copy of its own."""
    root = top(folder) if folder.is_dir() else None
    if root is None or not info.get("git") or not left.get("head") or not info.get("head"):
        return False
    same = {k: info.get(k) for k in ("branch", "sub")} == {
        k: left.get(k) for k in ("branch", "sub")
    }
    if not same or not info.get("branch") or _in_progress(root):
        return False
    if _ask(root, "symbolic-ref", "--short", "-q", "HEAD") != left["branch"]:
        return False
    head = left["head"]
    if _ask(root, "rev-parse", "HEAD") != head:
        return False
    if trees(root, head) != (left.get("tree"), left.get("staged_tree")):
        return False
    try:
        _fetch(root, parcel, info, room)
    except ParcelError:
        return False
    try:
        after = _ask(root, "merge-base", head, info["head"])
        if after != head:
            return False
        if _in_the_way(root, str(left["tree"]), str(info["tree"])):
            return False
        before = left["staged_tree"]
        try:
            # two trees and no force: git changes only files that are as they were, or nothing
            _git(root, "read-tree", str(left["tree"]))
            _ask(root, "update-index", "-q", "--refresh")
            _git(root, "read-tree", "-m", "-u", str(left["tree"]), str(info["tree"]),
                 env=NO_LFS, seconds=LONG)  # fmt: skip
        except ParcelError as e:
            log.info("Codoh: the folder a chat comes back to stays as it is: %s", e)
            _git(root, "read-tree", before)
            _ask(root, "update-index", "-q", "--refresh")
            return False
        _git(root, "update-ref", "-m", "Codoh: the chat came back", "HEAD", info["head"], head)
        _git(root, "read-tree", info["staged"])
        _ask(root, "update-index", "-q", "--refresh")
        return True
    finally:
        _drop_refs(root, info)


def put_private(parcel: zipfile.ZipFile, root: Path) -> list[str]:
    """The private files for a folder that has its own: those stay (their names)."""
    return _take_out(parcel, "private/", root, False)
