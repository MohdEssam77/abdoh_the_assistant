"""Sandbox-safe tests for ``codoh.engine.git``, ``gitops``, and ``gitgraph``."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from codoh.engine import git, gitgraph, gitops
from tests.codoh._helpers import codoh_world  # noqa: F401

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git isn't installed")


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return proc.stdout


def _make_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "codoh@example.com")
    _git(path, "config", "user.name", "Codoh Test")
    (path / "README.md").write_text("# Demo\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "initial commit")
    return path


def test_gitgraph_lanes_and_ref_parsing():
    def c(h, *parents):
        return {"hash": h, "parents": list(parents)}

    straight = gitgraph.lanes([c("c", "b"), c("b", "a"), c("a")])
    assert [r["lane"] for r in straight["rows"]] == [0, 0, 0]
    assert straight["width"] == 1

    branched = gitgraph.lanes([c("m", "b", "x"), c("x", "a"), c("b", "a"), c("a")])
    assert branched["width"] == 2
    assert branched["rows"][0]["lane"] == 0
    assert branched["rows"][1]["lane"] == 1

    assert gitgraph.parse_refs("HEAD -> main, origin/main, origin/HEAD, tag: v1.0, feat/x") == [
        {"name": "main", "kind": "head"},
        {"name": "origin/main", "kind": "remote"},
        {"name": "v1.0", "kind": "tag"},
        {"name": "feat/x", "kind": "branch"},
    ]


@needs_git
def test_a_look_never_takes_gits_lock(tmp_path: Path):
    """An agent's own `git commit` at that moment would fail: "index.lock: File exists"."""
    repo = _make_repo(tmp_path / "work")
    index = repo / ".git" / "index"
    before = index.read_bytes()
    looks = (
        lambda: git.info(repo),
        lambda: git.changes(repo),
        lambda: git.diff(repo, "README.md"),
        lambda: gitops.status(repo),
        lambda: gitops.file_diff(repo, "README.md"),
        lambda: gitgraph.history(repo),
    )
    for n, look in enumerate(looks):
        # the same words, a new time: git would note it in the index, under its lock
        os.utime(repo / "README.md", (1_700_000_000 + n, 1_700_000_000 + n))
        look()
        assert index.read_bytes() == before
    assert git.info(repo)["changed"] == 0


@needs_git
def test_git_and_gitops_local_workflow(tmp_path: Path):
    repo = _make_repo(tmp_path / "work")
    app_dir = tmp_path / "app"

    info = git.info(repo)
    assert info is not None and info["branch"] == "main" and info["changed"] == 0

    (repo / "app.py").write_text("print('hi')\n", encoding="utf-8")
    changes = git.changes(repo)
    assert changes and changes[0]["path"] == "app.py"

    st = gitops.do(repo, app_dir, "status")
    assert st["ok"] and st["branch"] == "main"
    assert any(f["path"] == "app.py" for f in st["untracked"])

    assert gitops.do(repo, app_dir, "stage", {"paths": ["app.py"]})["ok"]
    ctx = gitops.commit_context(repo)
    assert "app.py" in ctx["diff"]
    assert "initial commit" in gitops.message_prompt(ctx)
    assert gitops.clean_message("```feat: add app.py```") == "feat: add app.py"

    committed = gitops.do(repo, app_dir, "commit", {"message": "feat: add app.py"})
    assert committed["ok"]

    # Branches & switch
    assert gitops.do(repo, app_dir, "create_branch", {"name": "feature/demo"})["ok"]
    branches = gitops.do(repo, app_dir, "branches")
    assert branches["ok"] and any(
        b["name"] == "feature/demo" and b["current"] for b in branches["local"]
    )

    # Stash push & pop
    (repo / "README.md").write_text("# Demo v2\n", encoding="utf-8")
    assert gitops.do(repo, app_dir, "stash", {"message": "wip"})["ok"]
    stashes = gitops.do(repo, app_dir, "stash_list")
    assert stashes["ok"] and len(stashes["stashes"]) == 1
    assert gitops.do(repo, app_dir, "stash_pop", {"index": 0})["ok"]

    # History log + show
    log_res = gitops.do(repo, app_dir, "log", {"limit": 10})
    assert log_res["ok"] and len(log_res["commits"]) == 2
    top = log_res["commits"][0]
    shown = gitops.do(repo, app_dir, "show", {"ref": top["short"]})
    assert shown["ok"] and shown["message"] == "feat: add app.py"


@needs_git
def test_manager_git_op_blocks_destructive_while_busy_and_generates_commit_message(world):
    repo = _make_repo(world.project / "subrepo")
    (repo / "README.md").write_text("# Demo updated\n", encoding="utf-8")

    world.codoh.ask_ai = lambda p, s=45.0: "feat: add greeting file"
    msg = world.codoh.git_op(str(world.project), "subrepo", "ai_message")
    assert msg == {"ok": True, "message": "feat: add greeting file"}

    # While a chat is actively running in world.project, destructive ops report busy=True.
    cid = world.new_chat()
    world.codoh.send(cid, "refactor subrepo")
    blocked = world.codoh.git_op(str(world.project), "subrepo", "discard", {"paths": ["README.md"]})
    assert blocked["ok"] is False and blocked.get("busy") is True


@needs_git
def test_a_file_moved_to_the_top_folder_has_its_path(tmp_path: Path):
    """Before: "/app.py", and its changes couldn't be opened."""
    repo = _make_repo(tmp_path / "work")
    (repo / "src").mkdir()
    (repo / "src" / "app.py").write_text("one = 1\ntwo = 2\nthree = 3\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "add")
    _git(repo, "mv", "src/app.py", "app.py")
    _git(repo, "commit", "-qm", "move")
    (moved,) = gitgraph.show(repo, _git(repo, "rev-parse", "HEAD").strip())["files"]
    assert moved["path"] == "app.py" and moved["state"] == "renamed"
