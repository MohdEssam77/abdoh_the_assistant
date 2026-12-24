"""The commit graph of Codoh's History tab (ABDOH_EPIC_17.md, story 239): the commits (git log),
the lanes to draw them in, and one commit's details. `lanes()` is pure: it gets the commits,
newest first, each with its parents, and says for each row where its dot is and which lines
come in from above, go on below, or pass by."""

from __future__ import annotations

import re
from pathlib import Path

from codoh.engine.gitops import LONG_SECONDS, GitFailed, _out, _rel, _run

PAGE = 200
MAX_ROWS = 5000
COLOURS = 8  # the page has a palette of 8; a lane keeps its colour while it lasts
_SEP = "\x1e"  # between commits
_HASH = re.compile(r"^[0-9a-fA-F]{4,40}$")


def parse_refs(text: str) -> list[dict]:
    """git's %D ("HEAD -> main, origin/main, tag: v1.0") as badges:
    [{"name": "main", "kind": "head"}, {"name": "origin/main", "kind": "remote"}, ...]."""
    found = []
    for part in (p.strip() for p in str(text or "").split(",")):
        if not part:
            continue
        if part.startswith("HEAD -> "):
            found.append({"name": part[8:], "kind": "head"})
        elif part == "HEAD":
            found.append({"name": "HEAD", "kind": "detached"})
        elif part.startswith("tag: "):
            found.append({"name": part[5:], "kind": "tag"})
        elif part.endswith("/HEAD"):
            continue  # origin/HEAD says nothing new
        elif "/" in part and part.split("/", 1)[0] in _REMOTES.get("names", ()):
            found.append({"name": part, "kind": "remote"})
        else:
            found.append({"name": part, "kind": "branch"})
    return found


_REMOTES: dict = {"names": ("origin", "upstream")}


def lanes(commits: list[dict]) -> dict:
    """The drawing of `commits` (newest first, each {"hash", "parents"}): for each row,
    {"lane", "colour", "up": [[lane, colour]] lines from the top into the dot, "down": [[lane,
    colour]] lines from the dot to the bottom, "through": [[lane, colour]] lines that pass},
    and "width" (lanes used). Lanes never move sideways, so lines are straight or one bend."""
    active: list[str | None] = []  # the commit each lane waits for
    colour: list[int] = []
    next_colour = 0
    rows = []
    width = 0

    def free_lane() -> int:
        for i, h in enumerate(active):
            if h is None:
                return i
        active.append(None)
        colour.append(0)
        return len(active) - 1

    for c in commits:
        h = c["hash"]
        mine = [i for i, x in enumerate(active) if x == h]
        if mine:
            lane = mine[0]
        else:  # a branch tip (no child seen): a new lane and colour
            lane = free_lane()
            colour[lane] = next_colour % COLOURS
            next_colour += 1
        col = colour[lane]
        up = [[i, colour[i]] for i in mine]
        through = [[i, colour[i]] for i, x in enumerate(active) if x is not None and x != h]
        for i in mine:
            active[i] = None
        down = []
        parents = list(c.get("parents") or [])
        if parents:
            # the first parent goes on in this lane (two lanes waiting for one commit meet
            # there, at the leftmost)
            active[lane] = parents[0]
            down.append([lane, col])
            for p in parents[1:]:
                waiting = [i for i, x in enumerate(active) if x == p]
                if waiting:
                    down.append([waiting[0], colour[waiting[0]]])
                else:
                    k = free_lane()
                    active[k] = p
                    colour[k] = next_colour % COLOURS
                    next_colour += 1
                    down.append([k, colour[k]])
        while active and active[-1] is None:
            active.pop()
            colour.pop()
        width = max(width, lane + 1, *(x[0] + 1 for x in up + down + through))
        rows.append({"lane": lane, "colour": col, "up": up, "down": down, "through": through})
    return {"rows": rows, "width": width}


def _log(folder: Path, args: list[str]) -> list[dict]:
    fmt = "%H%x00%P%x00%an%x00%ae%x00%at%x00%D%x00%s" + "%x1e"
    text = _out(folder, "log", f"--format={fmt}", *args, check=False)
    commits = []
    for chunk in text.split(_SEP):
        parts = chunk.strip("\n").split("\0")
        if len(parts) < 7:
            continue
        h, parents, name, email, when, refs, subject = parts[:7]
        commits.append({"hash": h, "short": h[:7], "parents": parents.split(),
                        "author": name, "email": email, "time": int(when or 0),
                        "refs": parse_refs(refs), "subject": subject})  # fmt: skip
    return commits


def _set_of(folder: Path, spec: str) -> set[str]:
    done = _run(folder, "rev-list", "--max-count=1000", spec, check=False)
    return set(done.stdout.split()) if done.returncode == 0 else set()


def history(folder: Path, skip: int = 0, limit: int = PAGE, all_branches: bool = True,
            search: str = "") -> dict:  # fmt: skip
    """A page of commits with their drawing; `search` (message, author or hash) gives a flat
    list (no lines: the commits between aren't there)."""
    folder = Path(folder)
    _REMOTES["names"] = tuple(_out(folder, "remote", check=False).split()) or ("origin",)
    skip = max(0, int(skip or 0))
    limit = max(1, min(int(limit or PAGE), 500))
    if not _run(folder, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0:
        return {"ok": True, "commits": [], "width": 0, "more": False, "head": ""}
    head = _out(folder, "rev-parse", "HEAD", check=False).strip()
    # every branch, but not Codoh's own checkpoints (refs/codoh/checkpoints, story 309)
    scope = ["--exclude=refs/codoh/*", "--all"] if all_branches else ["HEAD"]
    search = str(search or "").strip()
    if search:
        found: dict[str, dict] = {}
        for extra in (["-i", "-F", f"--grep={search}"], ["-i", f"--author={re.escape(search)}"]):
            for c in _log(folder, ["--date-order", "-n", "400", *extra, *scope]):
                found[c["hash"]] = c
        if _HASH.match(search):
            done = _run(folder, "rev-parse", "--verify", "-q", f"{search}^{{commit}}", check=False)
            if done.returncode == 0:
                for c in _log(folder, ["-n", "1", done.stdout.strip()]):
                    found[c["hash"]] = c
        commits = sorted(found.values(), key=lambda c: -c["time"])
        page = commits[skip : skip + limit]
        for c in page:
            c["graph"] = {"lane": 0, "colour": 0, "up": [], "down": [], "through": []}
        width = 1 if page else 0
        more = len(commits) > skip + limit
    else:
        want = min(skip + limit + 1, MAX_ROWS + 1)
        commits = _log(folder, ["--topo-order", "-n", str(want), *scope])
        more = len(commits) > skip + limit and skip + limit < MAX_ROWS
        commits = commits[: skip + limit]
        drawn = lanes(commits)
        for c, row in zip(commits, drawn["rows"], strict=True):
            c["graph"] = row
        page = commits[skip:]
        width = drawn["width"]
    up = _out(folder, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", check=False)
    upstream = up.strip() if up.strip() and "@{u}" not in up else ""
    unpushed = _set_of(folder, f"{upstream}..HEAD") if upstream else set()
    unpulled = _set_of(folder, f"HEAD..{upstream}") if upstream else set()
    for c in page:
        c["unpushed"] = c["hash"] in unpushed
        c["unpulled"] = c["hash"] in unpulled
        c["head"] = c["hash"] == head
    return {"ok": True, "commits": page, "width": width, "more": more, "head": head,
            "upstream": upstream}  # fmt: skip


def _hash(folder: Path, ref: str) -> str:
    ref = str(ref or "").strip()
    if not _HASH.match(ref):
        raise GitFailed("That isn't a commit.")
    done = _run(folder, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}", check=False)
    if done.returncode != 0:
        raise GitFailed("That commit isn't in this repository.")
    return done.stdout.strip()


def show(folder: Path, ref: str) -> dict:
    """One commit: its message, author, date, parents and files with +/- (a merge: against its
    first parent)."""
    h = _hash(folder, ref)
    head = _out(folder, "show", "-s", "--format=%H%x00%P%x00%an%x00%ae%x00%at%x00%cn%x00%B", h)
    parts = head.split("\0")
    parents = parts[1].split()
    if parents:
        stat = _out(folder, "diff", "--numstat", "-M", parents[0], h)
        names = _out(folder, "diff", "--name-status", "-M", parents[0], h)
    else:
        stat = _out(folder, "diff-tree", "--root", "--no-commit-id", "-r", "--numstat", "-M", h)
        names = _out(
            folder, "diff-tree", "--root", "--no-commit-id", "-r", "--name-status", "-M", h
        )
    kinds = {}
    for line in names.splitlines():
        bits = line.split("\t")
        if len(bits) >= 2:
            kinds[bits[-1]] = bits[0][:1]
    files = []
    for line in stat.splitlines():
        bits = line.split("\t")
        if len(bits) < 3:
            continue
        path = bits[2]
        if " => " in path:  # a rename: "{a => b}/c" or "a => b"
            m = re.match(r"(.*)\{(.*) => (.*)\}(.*)", path)
            path = m.group(1) + m.group(3) + m.group(4) if m else path.split(" => ")[1]
            path = path.replace("//", "/")
        a, r = (int(x) if x.isdigit() else 0 for x in bits[:2])
        state = {"A": "added", "D": "deleted", "R": "renamed", "M": "changed"}.get(
            kinds.get(path, "M"), "changed"
        )
        files.append({"path": path, "added": a, "removed": r, "state": state})
    return {"ok": True, "hash": h, "short": h[:7], "parents": parents, "author": parts[2],
            "email": parts[3], "time": int(parts[4] or 0), "committer": parts[5],
            "message": "\0".join(parts[6:]).strip(), "files": files[:500]}  # fmt: skip


def commit_diff(folder: Path, ref: str, path: str) -> dict:
    h = _hash(folder, ref)
    name = _rel(folder, path)
    parents = _out(folder, "show", "-s", "--format=%P", h).split()
    if parents:
        text = _out(folder, "diff", "-M", "--no-color", parents[0], h, "--", name)
    else:
        text = _out(folder, "show", "--format=", "--no-color", h, "--", name)
    return {"ok": True, "text": text}


# ----- what's done from a commit (they use gitops' checks) -----


def branch_at(folder: Path, name: str, ref: str) -> dict:
    from codoh.engine.gitops import check_branch

    name = check_branch(folder, name)
    _run(folder, "branch", name, _hash(folder, ref))
    return {"ok": True, "branch": name}


def checkout(folder: Path, ref: str) -> dict:
    _run(folder, "switch", "-q", "--detach", _hash(folder, ref))
    return {"ok": True, "detached": True}


def revert(folder: Path, ref: str) -> dict:
    h = _hash(folder, ref)
    parents = _out(folder, "show", "-s", "--format=%P", h).split()
    main = ["-m", "1"] if len(parents) > 1 else []
    _run(folder, "revert", "--no-edit", *main, h, seconds=LONG_SECONDS)
    return {"ok": True}


def cherry_pick(folder: Path, ref: str) -> dict:
    _run(folder, "cherry-pick", _hash(folder, ref), seconds=LONG_SECONDS)
    return {"ok": True}


def merge(folder: Path, name: str) -> dict:
    from codoh.engine.gitops import check_branch

    name = check_branch(folder, name)
    _run(folder, "merge", "--no-edit", name, seconds=LONG_SECONDS)
    return {"ok": True}
