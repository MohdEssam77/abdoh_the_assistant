"""A chat in one folder of a repository (web/ of a project): git names files from the
repository's top folder, so Changes, the files tree and a call look from there."""

import shutil
import subprocess
from pathlib import Path

import pytest

from codoh.engine import call_context, git, gitops
from tests.codoh._helpers import codoh_world  # noqa: F401

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git isn't installed")


def run(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)
    return done.stdout.decode()


@pytest.fixture
def web(world):
    """web/ of a repository, with changes in it and above it."""
    repo, web = world.project, world.project / "web"
    (web / "src").mkdir(parents=True)
    run(repo, "init", "-q", "-b", "main")
    run(repo, "config", "user.email", "t@example.com")
    run(repo, "config", "user.name", "T")
    for name in ("top.txt", "web/a.txt", "web/src/b.txt"):
        (repo / name).write_text("one\n", encoding="utf-8")
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", "first")
    for name in ("top.txt", "web/a.txt", "web/new.txt"):
        (repo / name).write_text("two\n", encoding="utf-8")
    return web


def test_changes_show_and_can_be_staged_and_discarded(world, web):
    do = lambda op, **args: world.codoh.git_op(str(web), "", op, args)  # noqa: E731
    now = do("status")
    assert now["top"] == world.project.as_posix()
    assert [f["path"] for f in now["unstaged"]] == ["top.txt", "web/a.txt"]
    assert [(f["path"], f["added"]) for f in now["untracked"]] == [("web/new.txt", 1)]

    for name in ("top.txt", "web/a.txt", "web/new.txt"):
        assert "+two" in do("diff", path=name)["text"]
        assert "+two" in world.codoh.diff(str(web), name)["diff"]
    panel = world.codoh.changes(str(web))["files"]
    assert [(f["path"], f["added"]) for f in panel] == [
        ("top.txt", 1),
        ("web/a.txt", 1),
        ("web/new.txt", 1),
    ]

    assert do("stage", paths=["web/a.txt"])["ok"]
    assert run(web, "diff", "--cached", "--name-only").split() == ["web/a.txt"]
    gone = do("discard", paths=["top.txt", "web/new.txt"])
    assert gone["count"] == 2 and not (web / "new.txt").exists()
    assert do("undo_discard", key=gone["undo"])["ok"] and (web / "new.txt").exists()

    done = do("commit", message="web: two")
    assert "+two" in do("commit_diff", ref=done["commit"], path="web/a.txt")["text"]


def test_the_tree_marks_its_own_files(world, web):
    files = world.codoh.tree(str(web))["entries"]
    assert {f["name"]: f["state"] for f in files} == {
        "src": "",
        "a.txt": "changed",
        "new.txt": "new",
    }


def test_a_commit_made_elsewhere_is_noticed(world, web):
    before = world.codoh.git_stamp(str(web))["stamp"]
    run(web, "commit", "-qam", "second")
    assert before and world.codoh.git_stamp(str(web))["stamp"] != before


def test_a_call_knows_the_changes_and_reads_their_files(web):
    assert "web/a.txt" in "\n".join(call_context._code(web, []))
    assert "two" in call_context.read(web, "a.txt")
    assert "two" in call_context.read(web, "web/a.txt")  # as git names it
    assert "no file" in call_context.read(web, "../../outside.txt")


def test_the_top_of_a_repository(web, tmp_path):
    (tmp_path / "alone").mkdir()
    assert git.top(web / "src") == git.top(web.parent) == web.parent
    assert git.top(tmp_path / "alone") == tmp_path / "alone"
    assert "top" not in gitops.do(web.parent, tmp_path, "status")


def test_git_asks_first_while_a_chat_works_in_another_folder_of_it(world, web):
    world.codoh.send(world.new_chat(), "change the texts")  # in the repository's top folder
    said = world.codoh.git_op(str(web), "", "discard", {"all": True})
    assert said.get("busy") and (web / "a.txt").read_text() == "two\n"
    assert world.codoh.git_op(str(web), "", "discard", {"all": True, "force_busy": True})["ok"]
