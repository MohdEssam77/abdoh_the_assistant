"""Source control for Codoh's Changes tab (ABDOH_EPIC_17.md, story 238): what git.py only
reads, changed here. Stage and unstage, discard (with undo), single hunks, commit, push, pull,
fetch, branches, stashes, and a merge or cherry-pick in progress.

git runs without a shell, with no terminal prompt (Git Credential Manager's own window still
works); paths stay inside the repository and branch names go through `git check-ref-format`.
Each operation returns {"ok": True, ...} or {"ok": False, "error": git's own words, "hint": the
next step}."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from abdoh_core.proc import NO_WINDOW
from abdoh_core.text import utf8
from codoh.engine.git import (
    NAMES,
    SETTINGS,
    files_stamp,
    inside,
    lines_in,
    new_file,
    quiet_env,
    together,
    top,
)

log = logging.getLogger(__name__)

SECONDS = 20  # local operations
# Push, pull, fetch, and what runs the project's own hooks (a commit that first checks and tests
# everything): minutes are normal, and so is a sign-in window waiting for you.
LONG_SECONDS = 900
# Private files: never in a commit of ours, also when .gitignore forgot them.
SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
           "credentials.json", "secrets.json", ".npmrc", ".pypirc", ".netrc")  # fmt: skip
LAUNCH_FOLDER = ".codoh-cloud-"  # a chat's, while it starts in the cloud (see cloud.py)
KEEP_DISCARDS = 20
MAX_LISTED = 500
ARGS_CHARS = 24_000  # file names in one command: Windows takes a line of 32,767 characters
# A diff that can be put back exactly, whatever the user's git says about showing one: no
# colours, a/ and b/ before the names, and a Word file or a PDF as itself, not as its text (Git
# for Windows shows those that way).
EXACT = ("--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")


class GitFailed(Exception):
    def __init__(self, error: str, hint: str = "", code: str = ""):
        super().__init__(error)
        self.error, self.hint, self.code = error, hint, code
        self.files: list[str] = []  # the ones it's about


# git's words -> what to do next (and a code the page acts on)
_HINTS = [
    (
        r"fetch first|non-fast-forward|\[rejected\]|updates were rejected",
        "Pull first, then push.",
        "behind",
    ),
    (
        r"would be overwritten|commit your changes or stash them|local changes",
        "Stash your changes, pull, then put them back.",
        "dirty",
    ),
    (
        r"authentication failed|could not read username|permission denied \(publickey\)|\b403\b",
        "Sign in to the remote (Git Credential Manager asks), then try again.",
        "auth",
    ),
    (
        r"could not resolve host|unable to access|network is unreachable|timed out",
        "Check the internet connection, then try again.",
        "offline",
    ),
    (
        r"please tell me who you are|empty ident|user\.email",
        'Tell git who you are: git config --global user.name "Your Name" and user.email.',
        "identity",
    ),
    (
        r"nothing to commit|no changes added to commit",
        "Stage a change first.",
        "empty",
    ),
    (
        r"conflict",
        "Resolve the conflicts, then continue (or abort).",
        "conflict",
    ),
    (
        r"no upstream|has no upstream branch",
        "Push once to publish the branch.",
        "upstream",
    ),
    (
        r"not fully merged",
        "It has commits no other branch has: delete it anyway only if you're sure.",
        "unmerged",
    ),
    (
        r"does not appear to be a git repository|no such remote|no configured push destination",
        "Add a remote first (git remote add origin <url>).",
        "remote",
    ),
]


def _explain(text: str) -> tuple[str, str]:
    low = text.lower()
    for pattern, hint, code in _HINTS:
        if re.search(pattern, low):
            return hint, code
    return "", ""


def _env() -> dict:
    env = quiet_env()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_EDITOR"] = "true"  # continue a merge/cherry-pick without an editor
    env["GIT_MERGE_AUTOEDIT"] = "no"
    env.setdefault("LC_ALL", "C")  # git's words in English (the hints read them)
    return env


def _run(
    folder: Path,
    *args: str,
    stdin: str | bytes | None = None,
    seconds: float = SECONDS,
    check=True,
    exact=False,
    env: dict | None = None,
    names: bool = True,
) -> subprocess.CompletedProcess:
    """git with these arguments. `exact`: what it says keeps bytes that aren't UTF-8 (`_bytes`
    gives them back), for a patch. `env`: more of its environment (an index of its own).
    `names` False: what follows -- are patterns, not names."""
    exe = shutil.which("git")
    if exe is None:
        raise GitFailed("git isn't installed.", "Install Git for Windows, then open Codoh again.")
    try:
        # bytes in and out: text mode would turn a patch's \n into \r\n on Windows
        raw = subprocess.run(
            [
                exe,
                *SETTINGS,
                *([NAMES] if names and "--" in args else []),
                "-C",
                str(folder),
                *args,
            ],
            input=utf8(stdin) if isinstance(stdin, str) else stdin,
            capture_output=True,
            timeout=seconds,
            env={**_env(), **(env or {})},
            creationflags=NO_WINDOW,
        )
        done = subprocess.CompletedProcess(
            raw.args,
            raw.returncode,
            raw.stdout.decode("utf-8", errors="surrogateescape" if exact else "replace"),
            raw.stderr.decode("utf-8", errors="replace"),
        )
    except subprocess.TimeoutExpired as e:
        raise GitFailed(
            f"git {args[0]} took over {int(seconds)} s.", "Try again.", "timeout"
        ) from e
    except OSError as e:
        raise GitFailed(f"Couldn't run git: {e}") from e
    if check and done.returncode != 0:
        words = (done.stderr or done.stdout or "").strip()
        hint, code = _explain(words)
        raise GitFailed(words or f"git {args[0]} failed.", hint, code)
    return done


def _out(folder: Path, *args: str, **kw) -> str:
    return _run(folder, *args, **kw).stdout


def _patch(folder: Path, *args: str) -> str:
    """A diff to keep or to apply, with every byte of the files as it is (an old file is often in
    Latin-1, not UTF-8)."""
    return _run(folder, "diff", *EXACT, *args, exact=True).stdout


def _bytes(patch: str) -> bytes:
    return patch.encode("utf-8", "surrogateescape")


def _rel(folder: Path, path: str) -> str:
    """A path inside the repository, as git wants it (relative, with /), or GitFailed."""
    target = inside(folder, str(path or "").replace("\\", "/"))
    root = Path(folder).resolve()
    if target is None or target == root:
        raise GitFailed(f"{path} isn't inside this repository.")
    return target.relative_to(root).as_posix()


def _rels(folder: Path, paths) -> list[str]:
    if isinstance(paths, str):
        paths = [paths]
    found = [_rel(folder, p) for p in (paths or [])]
    if not found:
        raise GitFailed("No files were named.")
    return found


def _batches(names: list[str]):
    """These file names in groups that each fit in one command."""
    some, size = [], 0
    for name in names:
        if some and size + len(name) + 3 > ARGS_CHARS:
            yield some
            some, size = [], 0
        some.append(name)
        size += len(name) + 3
    if some:
        yield some


def check_branch(folder: Path, name: str) -> str:
    name = str(name or "").strip()
    if not name or name.startswith("-"):
        raise GitFailed("That isn't a branch name.", "Use letters, digits, / - _ and dots.")
    done = _run(folder, "check-ref-format", "--branch", name, check=False)
    if done.returncode != 0:
        raise GitFailed(
            f"“{name}” isn't a valid branch name.", "Use letters, digits, / - _ and dots."
        )
    return done.stdout.strip() or name


def _has_head(folder: Path) -> bool:
    return _run(folder, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0


# ----- the folder as it is, and changes put in -----


def commit_as_is(
    folder: Path, message: str, *, private: bool = False, parents=(), env: dict | None = None
) -> str:
    """A commit of the whole repository as it is now (new and changed files; not what .gitignore
    names), on top of HEAD. Your branch, index and files stay as they are.

    SECRETS never come along; one that git has stays as it was committed, or with `private` as it
    is now. `parents`: more of them. `env`: whose commit it is, for one that stays here."""
    root = Path(_out(folder, "rev-parse", "--show-toplevel").strip())
    kept = root / _out(root, "rev-parse", "--git-path", "index").strip()
    index = kept.with_name(f"codoh-{uuid.uuid4().hex[:8]}.index")
    mine = {"GIT_INDEX_FILE": str(index)}
    secret = [f":(top,glob,icase)**/{name}" for name in SECRETS]
    others = f":(top,exclude,glob){LAUNCH_FOLDER}*"  # another chat's, starting right now
    try:
        try:  # your index knows which files didn't change: git reads only the others
            shutil.copy2(kept, index)
        except OSError:  # none yet
            index.unlink(missing_ok=True)
            _run(root, "read-tree", "HEAD", env=mine)
        _run(root, "add", "--all", "--", ":/", others, env=mine, names=False, seconds=300)
        _run(root, "reset", "-q", "HEAD", "--", *secret, env=mine, names=False)
        has = private and _out(root, "ls-files", "-z", "--", *secret, env=mine, names=False)
        if has:
            _run(root, "add", "--update", "--", *has.split("\0")[:-1], env=mine)
        tree = _out(root, "write-tree", env=mine).strip()
    finally:
        index.unlink(missing_ok=True)
        Path(f"{index}.lock").unlink(missing_ok=True)
    more = [word for parent in parents for word in ("-p", parent)]
    return _out(root, "commit-tree", tree, "-p", "HEAD", *more, "-m", message, env=env).strip()


def put_in(root: Path, since: str, head: str) -> str:
    """Put what changed between two commits into the folder, uncommitted; "3 files changed, ...".
    All of it or none: where the folder has something else in the same places it's a GitFailed
    with the code "meets" and those files in `files`."""
    with tempfile.TemporaryDirectory(prefix="codoh-") as temp:
        patch = Path(temp) / "changes.patch"
        _run(root, "diff", "--binary", *EXACT, f"--output={patch}", since, head, seconds=120)
        if patch.stat().st_size:
            fits = _run(root, "apply", "--check", str(patch), check=False, seconds=120)
            if fits.returncode != 0:
                log.info("Codoh: the changes don't fit: %s", fits.stderr.strip())
                error = GitFailed("The same places changed in both.", code="meets")
                error.files = _unfit(fits.stderr)
                raise error
            _run(root, "apply", "--whitespace=nowarn", str(patch), seconds=120)
    return _out(root, "diff", "--shortstat", since, head).strip()


def _unfit(said: str) -> list[str]:
    """The files `git apply --check` named: "error: patch failed: app.py:3", "error: app.py:
    already exists in working directory"."""
    names = []
    for line in said.splitlines():
        if line.startswith("error: patch failed: "):
            names.append(line[len("error: patch failed: ") :].rpartition(":")[0])
        elif line.startswith("error: "):
            names.append(line[len("error: ") :].rpartition(": ")[0])
    return [name for name in dict.fromkeys(names) if name]


# ----- status -----


def _numstat(folder: Path, cached: bool) -> dict[str, tuple[int, int]]:
    args = ["diff", "--numstat", "--no-renames"] + (["--cached"] if cached else [])
    found = {}
    for line in _out(folder, *args, check=False).splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            a, r = (int(x) if x.isdigit() else 0 for x in parts[:2])
            found[parts[2]] = (a, r)
    return found


_KIND = {
    "M": "changed",
    "A": "added",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "T": "changed",
}


def _in_progress(folder: Path) -> str:
    """A merge, cherry-pick, revert or rebase that stopped (conflicts): which, or ""."""
    signs = {"MERGE_HEAD": "merge", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert",
             "rebase-merge": "rebase", "rebase-apply": "rebase"}  # fmt: skip
    asked = [part for name in signs for part in ("--git-path", name)]
    places = _out(folder, "rev-parse", *asked, check=False).splitlines()
    for place, what in zip(places, signs.values(), strict=False):
        if place and (Path(folder) / place).exists():
            return what
    return ""


def status(folder: Path, limit: int | None = MAX_LISTED) -> dict:
    """The repository now: branch, upstream, ahead/behind, and its files in four groups (at most
    `limit` of each, with how many there are; None: all of them)."""
    text, staged_n, unstaged_n, state, stashes, remotes = together(
        (_out, folder, "status", "--porcelain=v2", "--branch", "-z", "-uall"),
        (_numstat, folder, True),
        (_numstat, folder, False),
        (_in_progress, folder),
        (stash_list, folder),
        (_remotes, folder),
    )
    out = {"ok": True, "branch": "", "detached": False, "upstream": "", "ahead": 0, "behind": 0,
           "staged": [], "unstaged": [], "untracked": [], "conflicts": [],
           "has_commits": True}  # fmt: skip
    fields = text.split("\0")
    i = 0
    while i < len(fields):
        line = fields[i]
        i += 1
        if not line:
            continue
        if line.startswith("# branch.oid"):
            out["has_commits"] = not line.endswith("(initial)")
        elif line.startswith("# branch.head "):
            head = line[len("# branch.head ") :]
            out["detached"] = head == "(detached)"
            out["branch"] = head
        elif line.startswith("# branch.upstream "):
            out["upstream"] = line[len("# branch.upstream ") :]
        elif line.startswith("# branch.ab "):
            m = re.match(r"# branch\.ab \+(\d+) -(\d+)", line)
            if m:
                out["ahead"], out["behind"] = int(m.group(1)), int(m.group(2))
        elif line[:2] in ("1 ", "2 "):
            parts = line.split(" ", 9 if line[0] == "2" else 8)
            xy, path = parts[1], parts[-1]
            orig = ""
            if line[0] == "2":
                orig = fields[i] if i < len(fields) else ""
                i += 1
            x, y = xy[0], xy[1]
            if x != ".":
                a, r = staged_n.get(path, (0, 0))
                out["staged"].append({"path": path, "orig": orig, "state": _KIND.get(x, "changed"),
                                      "code": x, "added": a, "removed": r})  # fmt: skip
            if y != ".":
                a, r = unstaged_n.get(path, (0, 0))
                out["unstaged"].append({"path": path, "orig": "", "state": _KIND.get(y, "changed"),
                                        "code": y, "added": a, "removed": r})  # fmt: skip
        elif line.startswith("u "):
            path = line.split(" ", 10)[-1]
            out["conflicts"].append({"path": path, "state": "conflict", "code": "U",
                                     "added": 0, "removed": 0})  # fmt: skip
        elif line.startswith("? "):
            out["untracked"].append(
                {"path": line[2:], "state": "new", "code": "U", "added": 0, "removed": 0}
            )
    if out["detached"]:
        out["branch"] = _out(folder, "rev-parse", "--short", "HEAD", check=False).strip() or "HEAD"
    groups = ("staged", "unstaged", "untracked", "conflicts")
    out["changed"] = len({f["path"] for key in groups for f in out[key]})
    for key in groups:
        out[f"{key}_total"] = len(out[key])
        out[key] = out[key][:limit]
    if limit is not None:  # only for the ones that are shown: it reads the file
        for f in out["untracked"]:
            f["added"] = lines_in(Path(folder) / f["path"])
        out["seen"] = files_stamp(folder, [f["path"] for key in groups for f in out[key]])
    out["state"], out["stashes"], out["remotes"] = state, stashes["stashes"], remotes
    return out


def _remotes(folder: Path) -> list[str]:
    return _out(folder, "remote", check=False).split()


# ----- stage, unstage -----


def stage(folder: Path, paths=None, all: bool = False) -> dict:
    if all:
        _run(folder, "add", "-A")
    else:
        for some in _batches(_rels(folder, paths)):
            _run(folder, "add", "-A", "--", *some)
    return {"ok": True}


def unstage(folder: Path, paths=None, all: bool = False) -> dict:
    has_head = _has_head(folder)
    for some in _batches(["."] if all else _rels(folder, paths)):
        if has_head:
            _run(folder, "reset", "-q", "HEAD", "--", *some)
        else:  # before the first commit there's no HEAD to go back to
            _run(folder, "rm", "--cached", "-r", "-q", "--", *some)
    return {"ok": True}


# ----- discard, with undo -----


def _discard_root(app_dir: Path) -> Path:
    return Path(app_dir) / "codoh" / "discarded"


def _keep_last(root: Path) -> None:
    kept = sorted((d for d in root.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime)
    for old in kept[:-KEEP_DISCARDS]:
        shutil.rmtree(old, ignore_errors=True)


def discard(folder: Path, app_dir: Path, paths=None, all: bool = False) -> dict:
    """Throw away the changes of these files (or all): tracked files go back to HEAD, new files
    are deleted. What was thrown away is kept first (a patch and copies of the new files) so
    `undo_discard` can put it back."""
    folder = Path(folder).resolve()
    now = status(folder, limit=None)
    states: dict[str, str] = {}
    for f in now["unstaged"] + now["staged"]:
        states.setdefault(f["path"], "tracked")
        if f["code"] in ("A", "R", "C"):  # not in HEAD (a rename's old name is)
            states[f["path"]] = "added"
        if f.get("orig"):
            states.setdefault(f["orig"], "tracked")
    for f in now["untracked"]:
        states[f["path"]] = "new"
    for f in now["conflicts"]:
        states[f["path"]] = "tracked"
    if all:
        names = list(states)
    else:
        wanted = _rels(folder, paths)
        names = [
            n for n in states if any(n == w or n.startswith(w.rstrip("/") + "/") for w in wanted)
        ]
    if not names:
        return {"ok": True, "count": 0, "undo": ""}
    tracked = [n for n in names if states[n] == "tracked"]
    fresh = [n for n in names if states[n] in ("new", "added")]
    key = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    keep = _discard_root(app_dir) / key
    (keep / "files").mkdir(parents=True, exist_ok=True)
    has_head = _has_head(folder)
    with open(keep / "patch.diff", "wb") as patch:
        for some in _batches(tracked) if has_head else ():
            patch.write(_bytes(_patch(folder, "HEAD", "--binary", "--", *some)))
    for name in fresh:
        src = folder / name
        if src.is_file():
            dst = keep / "files" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    (keep / "meta.json").write_text(json.dumps({"folder": str(folder), "tracked": tracked,
                                                "new": fresh, "time": time.time()}),
                                    encoding="utf-8")  # fmt: skip
    for some in _batches(tracked):
        _run(folder, "checkout", "-q", *(["HEAD"] if has_head else []), "--", *some)
    for some in _batches([n for n in fresh if states[n] == "added"]):
        _run(folder, "rm", "--cached", "-q", "-f", "--", *some)
    for name in fresh:
        try:
            (folder / name).unlink()
        except OSError:
            pass
    _keep_last(_discard_root(app_dir))
    log.info("Codoh: discarded %d files (kept as %s)", len(names), key)
    return {"ok": True, "count": len(names), "undo": key}


def undo_discard(folder: Path, app_dir: Path, key: str) -> dict:
    if not re.fullmatch(r"[\w-]{6,64}", str(key or "")):
        return {"ok": False, "error": "That discard isn't kept."}
    keep = _discard_root(app_dir) / key
    try:
        meta = json.loads((keep / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "error": "That discard isn't kept any more."}
    folder = Path(folder).resolve()
    if os.path.normcase(meta.get("folder", "")) != os.path.normcase(str(folder)):
        return {"ok": False, "error": "That discard was in another repository."}
    patch = keep / "patch.diff"
    if patch.exists() and patch.stat().st_size:
        _run(folder, "apply", "--binary", "--whitespace=nowarn", str(patch))
    for name in meta.get("new", []):
        src = keep / "files" / name
        dst = folder / name
        if src.is_file() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    shutil.rmtree(keep, ignore_errors=True)
    return {"ok": True, "count": len(meta.get("tracked", [])) + len(meta.get("new", []))}


# ----- hunks -----


def file_diff(folder: Path, path: str, staged: bool = False) -> dict:
    """One file's staged or unstaged diff (a new file: all of it), with its hunks numbered (for
    the hunk buttons)."""
    name = _rel(folder, path)
    text = _out(folder, "diff", *EXACT, *(["--cached"] if staged else []), "--", name)
    if not text and not staged:
        text = new_file(folder, name)
    head, hunks = split_hunks(text)
    return {"ok": True, "path": name, "staged": staged, "text": text, "hunks": len(hunks)}


def picture(folder: Path, path: str, a: dict) -> dict:
    """A changed picture, to look at side by side: {before, now}, each {url, size} or {error},
    or None where there's none (it's new, or deleted). As with `file_diff`: what's staged against
    the last commit, or the file against what's staged; with `ref`, that commit against the one
    before it. `orig`: the name it had before."""
    from codoh.engine.gitgraph import _hash
    from codoh.engine.workspace import seen

    name, side = _rel(folder, path), int(a.get("side") or 1400)
    was = _rel(folder, a["orig"]) if a.get("orig") else name

    def kept(commit: str, name: str) -> bytes | None:
        done = _run(folder, "cat-file", "blob", f"{commit}:./{name}", check=False, exact=True)
        return _bytes(done.stdout) if done.returncode == 0 else None

    def here() -> bytes | None:
        file = Path(folder) / name
        return file.read_bytes() if file.is_file() else None

    if a.get("ref"):
        ref = _hash(folder, a["ref"])
        before, now = (kept, f"{ref}^", was), (kept, ref, name)
    elif a.get("staged"):
        before, now = (kept, "HEAD", was), (kept, "", name)
    else:
        before, now = (lambda: kept("", was) or kept("HEAD", was),), (here,)
    old, new = together(before, now)
    return {"ok": True, "before": seen(old, was, side), "now": seen(new, name, side)}


def split_hunks(text: str) -> tuple[str, list[str]]:
    """A one-file diff -> (its header, its hunks, each from its @@ line)."""
    head: list[str] = []
    hunks: list[list[str]] = []
    for line in text.splitlines(keepends=True):
        if line.startswith("@@"):
            hunks.append([line])
        elif hunks:
            hunks[-1].append(line)
        else:
            head.append(line)
    return "".join(head), ["".join(h) for h in hunks]


def _same_hunk(hunks: list[str], index: int, shown: str) -> int | None:
    """Where the part the page showed is now: the one with the same lines, the nearest to
    `index` (an agent may have changed the file above it since, so its number and its line
    numbers moved)."""
    if not shown:  # an older page says only which one it was
        return index if 0 <= index < len(hunks) else None

    def body(text: str) -> str:
        return text.partition("\n")[2].rstrip("\n")

    same = [i for i, one in enumerate(hunks)
            if body(_bytes(one).decode("utf-8", "replace")) == body(shown)]  # fmt: skip
    return min(same, key=lambda i: abs(i - index)) if same else None


def hunk(folder: Path, app_dir: Path, path: str, index: int, action: str, shown: str = "") -> dict:
    """Stage, unstage or discard one hunk of a file's diff: the one the page showed (`shown`:
    its text; `index`: which one it was, from 0, in the unstaged diff, or the staged one to
    unstage)."""
    if action not in ("stage", "unstage", "discard"):
        raise GitFailed("That isn't something to do with a hunk.")
    staged = action == "unstage"
    name = _rel(folder, path)
    head, hunks = split_hunks(_patch(folder, *(["--cached"] if staged else []), "--", name))
    at = _same_hunk(hunks, int(index), str(shown or ""))
    if not head or at is None:
        raise GitFailed("That part of the file changed meanwhile.", "Look at it again and retry.")
    patch = head + hunks[at]
    if not patch.endswith("\n"):
        patch += "\n"
    args = {"stage": ["--cached"], "unstage": ["--cached", "--reverse"], "discard": ["--reverse"]}[
        action
    ]
    undo = ""
    if action == "discard":  # kept, like a discard: undo applies it again
        undo = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        keep = _discard_root(app_dir) / undo
        keep.mkdir(parents=True, exist_ok=True)
        (keep / "patch.diff").write_bytes(_bytes(patch))
        meta = {"folder": str(Path(folder).resolve()), "tracked": [name], "new": []}
        meta["time"] = time.time()
        (keep / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        _keep_last(_discard_root(app_dir))
    _run(folder, "apply", *args, "--whitespace=nowarn", "--recount", "-", stdin=_bytes(patch))
    return {"ok": True, "undo": undo}


# ----- commit -----


def commit(folder: Path, message: str, amend: bool = False, all: bool = False) -> dict:
    message = str(message or "").strip()
    if not message and not amend:
        raise GitFailed("Write a commit message first.")
    if all:
        _run(folder, "add", "-A")
    args = ["commit", "-q"]
    if amend:
        args.append("--amend")
    if message:
        args += ["-F", "-"]
    else:
        args.append("--no-edit")
    _run(folder, *args, stdin=message or None, seconds=LONG_SECONDS)
    done = _out(folder, "log", "-1", "--format=%h%x00%s").strip().split("\0")
    return {"ok": True, "commit": done[0], "subject": done[1] if len(done) > 1 else ""}


def commit_context(folder: Path, limit: int = 12000) -> dict:
    """What Abdoh's AI needs to write a commit message: the staged diff (or all changes when
    nothing is staged) and the repo's recent subjects (its style)."""
    diff = _out(folder, "diff", "--cached", "--no-color", "--stat", "-p", check=False)
    staged = bool(diff.strip())
    if not staged:
        diff = _out(folder, "diff", "--no-color", "--stat", "-p", check=False)
    recent = _out(folder, "log", "-n", "15", "--format=%s", check=False).strip().splitlines()
    return {"diff": diff[:limit], "cut": len(diff) > limit, "recent": recent, "staged": staged}


CONVENTIONAL = (
    "It must be a Conventional Commit: the first line starts with feat, fix, chore, docs, "
    "refactor, test, perf, ci, build, style or revert, an optional (scope) and a colon. "
)


def message_prompt(ctx: dict, convention: str = "") -> str:
    style = "\n".join(f"- {s}" for s in ctx["recent"][:15]) or "(no commits yet)"
    must = CONVENTIONAL if convention == "conventional" else ""
    return (
        "Write a git commit message for these changes. Follow the style of the repository's "
        "recent commits (for example Conventional Commits like 'feat: ...' or 'fix(ui): ...' "
        f"when they use it). {must}First line: at most 72 characters, imperative mood, no final "
        "period. Then, only if it helps, a blank line and a short body that says why. Reply with "
        "the message only, no quotes or code fences.\n\n"
        f"Recent commit subjects:\n{style}\n\n"
        f"The {'staged ' if ctx['staged'] else ''}changes"
        f"{' (cut short)' if ctx['cut'] else ''}:\n{ctx['diff']}"
    )


def clean_message(raw: str) -> str:
    text = str(raw or "").strip()
    text = re.sub(r"^```[\w-]*\n|\n?```$", "", text).strip()
    lines = text.splitlines()
    if lines and re.match(r"(?i)^(commit message|message)\s*:\s*", lines[0]):
        lines[0] = re.sub(r"(?i)^(commit message|message)\s*:\s*", "", lines[0])
    if lines:
        lines[0] = lines[0].strip().strip("\"'`").rstrip(".")[:100]
    return "\n".join(lines).strip()


# ----- remotes -----


def _remote(folder: Path) -> str:
    remotes = _out(folder, "remote", check=False).split()
    if not remotes:
        raise GitFailed(
            "This repository has no remote.", "Add one: git remote add origin <url>.", "remote"
        )
    return "origin" if "origin" in remotes else remotes[0]


def push(folder: Path, force: bool = False) -> dict:
    now = status(folder)
    if now["detached"]:
        raise GitFailed("You're not on a branch (a detached HEAD).", "Switch to a branch first.")
    args = ["push"]
    if force:
        args.append("--force-with-lease")
    published = False
    if not now["upstream"]:
        args += ["-u", _remote(folder), now["branch"]]
        published = True
    _run(folder, *args, seconds=LONG_SECONDS)
    return {"ok": True, "published": published, "branch": now["branch"]}


def pull(folder: Path) -> dict:
    """git pull as the repository says (merge or rebase; it says nothing: a merge). Conflicts:
    reported, not undone."""
    done = _run(folder, "pull", seconds=LONG_SECONDS, check=False)
    if done.returncode != 0 and "reconcile divergent" in done.stderr:
        # new commits on both sides, and no setting how to bring them together: git only asks
        done = _run(folder, "pull", "--no-rebase", seconds=LONG_SECONDS, check=False)
    words = (done.stderr + "\n" + done.stdout).strip()
    if done.returncode != 0:
        hint, code = _explain(words)
        if "CONFLICT" in words:
            hint, code = "Resolve the conflicts, then continue (or abort).", "conflict"
        raise GitFailed(words or "git pull failed.", hint, code)
    return {"ok": True, "summary": done.stdout.strip().splitlines()[-1:] or [""]}


def stash_pull_pop(folder: Path) -> dict:
    """A pull refused for local changes: stash them, pull, put them back."""
    stash_push(folder, "Codoh: before pulling")
    try:
        pulled = pull(folder)
    except GitFailed as e:
        if _run(folder, "stash", "pop", check=False).returncode != 0:  # not in a conflict
            e.hint += " Your own changes wait in the stash: put them back after that."
        raise
    popped = _run(folder, "stash", "pop", check=False)
    if popped.returncode != 0:
        raise GitFailed(
            (popped.stderr or popped.stdout).strip(),
            "Your changes are still in the stash: resolve the conflicts, then drop it.",
            "conflict",
        )
    return {**pulled, "restashed": True}


def fetch(folder: Path) -> dict:
    _run(folder, "fetch", "--all", "--prune", seconds=LONG_SECONDS)
    return {"ok": True}


# ----- branches -----


def branches(folder: Path) -> dict:
    fmt = "%00".join(
        ["%(refname)", "%(refname:short)", "%(upstream:short)", "%(HEAD)",
         "%(committerdate:unix)", "%(objectname:short)", "%(subject)"]
    )  # fmt: skip
    text = _out(folder, "for-each-ref", f"--format={fmt}", "refs/heads", "refs/remotes")
    local, remote = [], []
    for line in text.splitlines():
        parts = line.split("\0")
        if len(parts) < 7:
            continue
        ref, short, upstream, head, when, sha, subject = parts[:7]
        item = {"name": short, "upstream": upstream, "current": head == "*",
                "time": int(when or 0), "commit": sha, "subject": subject}  # fmt: skip
        if ref.startswith("refs/heads/"):
            local.append(item)
        elif not ref.endswith("/HEAD"):
            remote.append(item)
    local.sort(key=lambda b: (not b["current"], -b["time"]))
    remote.sort(key=lambda b: -b["time"])
    names = {b["name"] for b in local}
    for r in remote:  # a remote branch that has a local one isn't offered twice
        r["tracked"] = r["name"].split("/", 1)[-1] in names
    return {"ok": True, "local": local, "remote": remote}


def switch(folder: Path, name: str) -> dict:
    name = check_branch(folder, name)
    have = _run(folder, "show-ref", "--verify", "-q", f"refs/heads/{name}", check=False)
    if have.returncode == 0:
        _run(folder, "switch", "-q", name)
        return {"ok": True, "branch": name}
    remote = _run(folder, "show-ref", "--verify", "-q", f"refs/remotes/{name}", check=False)
    if remote.returncode == 0 and "/" in name:
        _run(folder, "switch", "-q", "--track", name)
        return {"ok": True, "branch": name.split("/", 1)[1]}
    raise GitFailed(f"There's no branch called {name}.")


def create_branch(folder: Path, name: str) -> dict:
    name = check_branch(folder, name)
    _run(folder, "switch", "-q", "-c", name)
    return {"ok": True, "branch": name}


def delete_branch(folder: Path, name: str, force: bool = False) -> dict:
    name = check_branch(folder, name)
    _run(folder, "branch", "-D" if force else "-d", name)
    return {"ok": True}


# ----- stashes -----


def stash_list(folder: Path) -> dict:
    text = _out(folder, "stash", "list", "--format=%gd%x00%gs%x00%ct", check=False)
    found = []
    for line in text.splitlines():
        parts = line.split("\0")
        if len(parts) == 3:
            found.append({"ref": parts[0], "message": parts[1], "time": int(parts[2] or 0)})
    return {"ok": True, "stashes": found}


def stash_push(folder: Path, message: str = "") -> dict:
    args = ["stash", "push", "-u"]
    if message.strip():
        args += ["-m", message.strip()[:200]]
    done = _run(folder, *args)
    if "No local changes" in done.stdout:
        raise GitFailed("There's nothing to stash.")
    return {"ok": True}


def _stash_ref(index) -> str:
    try:
        n = int(index)
    except (TypeError, ValueError):
        raise GitFailed("That stash isn't there.") from None
    if n < 0:
        raise GitFailed("That stash isn't there.")
    return f"stash@{{{n}}}"


def stash_apply(folder: Path, index, pop: bool = False) -> dict:
    _run(folder, "stash", "pop" if pop else "apply", "-q", _stash_ref(index))
    return {"ok": True}


def stash_drop(folder: Path, index) -> dict:
    _run(folder, "stash", "drop", "-q", _stash_ref(index))
    return {"ok": True}


# ----- a merge or cherry-pick that stopped -----


def go_on(folder: Path) -> dict:
    what = _in_progress(folder)
    if what == "merge":
        _run(folder, "commit", "-q", "--no-edit", seconds=LONG_SECONDS)
    elif what in ("cherry-pick", "revert", "rebase"):
        _run(folder, what, "--continue", seconds=LONG_SECONDS)
    else:
        raise GitFailed("Nothing is in progress.")
    return {"ok": True}


def abort(folder: Path) -> dict:
    what = _in_progress(folder)
    if not what:
        raise GitFailed("Nothing is in progress.")
    _run(folder, what, "--abort")
    return {"ok": True}


# ----- the page's one entry -----

DESTRUCTIVE = {
    "discard", "hunk_discard", "switch", "delete_branch", "stash_drop", "pull", "stash_pull",
    "abort", "stash_pop", "checkout_commit", "revert", "cherry_pick", "merge",
}  # fmt: skip  # fmt: skip


def do(folder: Path, app_dir: Path, op: str, args: dict | None = None) -> dict:
    """One operation the page asked for (an allowlist), its result or git's error. A folder
    inside a repository: the whole repository is meant, and `top` says where its files' names
    begin."""
    from codoh.engine import gitgraph

    a = dict(args or {})
    asked = Path(folder)
    folder = top(asked)
    path, index, shown = a.get("path", ""), a.get("index", -1), a.get("shown", "")
    ops = {
        "status": lambda: status(folder),
        "stage": lambda: stage(folder, a.get("paths"), bool(a.get("all"))),
        "unstage": lambda: unstage(folder, a.get("paths"), bool(a.get("all"))),
        "discard": lambda: discard(folder, app_dir, a.get("paths"), bool(a.get("all"))),
        "undo_discard": lambda: undo_discard(folder, app_dir, a.get("key", "")),
        "diff": lambda: file_diff(folder, a.get("path", ""), bool(a.get("staged"))),
        "picture": lambda: picture(folder, path, a),
        "hunk_stage": lambda: hunk(folder, app_dir, path, index, "stage", shown),
        "hunk_unstage": lambda: hunk(folder, app_dir, path, index, "unstage", shown),
        "hunk_discard": lambda: hunk(folder, app_dir, path, index, "discard", shown),
        "commit": lambda: commit(
            folder, a.get("message", ""), bool(a.get("amend")), bool(a.get("all"))
        ),
        "push": lambda: push(folder, bool(a.get("force"))),
        "pull": lambda: pull(folder),
        "stash_pull": lambda: stash_pull_pop(folder),
        "fetch": lambda: fetch(folder),
        "branches": lambda: branches(folder),
        "switch": lambda: switch(folder, a.get("name", "")),
        "create_branch": lambda: create_branch(folder, a.get("name", "")),
        "delete_branch": lambda: delete_branch(folder, a.get("name", ""), bool(a.get("force"))),
        "stash": lambda: stash_push(folder, a.get("message", "")),
        "stash_list": lambda: stash_list(folder),
        "stash_apply": lambda: stash_apply(folder, a.get("index"), False),
        "stash_pop": lambda: stash_apply(folder, a.get("index"), True),
        "stash_drop": lambda: stash_drop(folder, a.get("index")),
        "continue": lambda: go_on(folder),
        # the History tab (story 239)
        "log": lambda: gitgraph.history(
            folder, a.get("skip", 0), a.get("limit", gitgraph.PAGE),
            a.get("all", True) is not False, a.get("search", ""),
        ),
        "show": lambda: gitgraph.show(folder, a.get("ref", "")),
        "commit_diff": lambda: gitgraph.commit_diff(folder, a.get("ref", ""), path),
        "branch_at": lambda: gitgraph.branch_at(folder, a.get("name", ""), a.get("ref", "")),
        "checkout_commit": lambda: gitgraph.checkout(folder, a.get("ref", "")),
        "revert": lambda: gitgraph.revert(folder, a.get("ref", "")),
        "cherry_pick": lambda: gitgraph.cherry_pick(folder, a.get("ref", "")),
        "merge": lambda: gitgraph.merge(folder, a.get("name", "")),
        "abort": lambda: abort(folder),
    }  # fmt: skip
    if op not in ops:
        return {"ok": False, "error": f"Codoh doesn't do “{op}” with git."}
    if not asked.is_dir():
        return {"ok": False, "error": "That folder doesn't exist."}
    try:
        done = ops[op]()
        return done if folder == asked else {**done, "top": folder.as_posix()}
    except GitFailed as e:
        return {"ok": False, "error": e.error, "hint": e.hint, "code": e.code}
    except OSError as e:  # a full disk, or a file another program holds
        log.warning("Codoh: git %s in %s didn't work: %s", op, folder.name, e)
        why = f"{e.strerror or e}{f': {e.filename}' if e.filename else ''}"
        return {"ok": False, "error": f"That didn't work: {why}", "hint": "", "code": ""}
