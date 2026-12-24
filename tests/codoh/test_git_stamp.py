"""The folder's git state as a fingerprint (ABDOH_EPIC_25.md, story 318A): a commit made in a
terminal shows in Codoh's chip and History without reopening the chat."""

import shutil
import subprocess

import pytest

from codoh.engine import git, gitops
from tests.codoh._helpers import codoh_world  # noqa: F401

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git isn't installed")


def run(folder, *args):
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "app"
    folder.mkdir()
    run(folder, "init", "-q", "-b", "main")
    run(folder, "config", "user.email", "t@example.com")
    run(folder, "config", "user.name", "T")
    (folder / "a.txt").write_text("one\n", encoding="utf-8")
    run(folder, "add", "a.txt")
    run(folder, "commit", "-q", "-m", "first")
    return folder


def test_the_stamp_moves_with_commits_checkouts_stashes_and_staging(repo):
    first = git.stamp(repo)
    assert first and git.stamp(repo) == first  # nothing changed: the same

    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    run(repo, "add", "a.txt")  # staging
    staged = git.stamp(repo)
    assert staged != first

    run(repo, "commit", "-q", "-m", "second")  # what the owner did in a terminal
    committed = git.stamp(repo)
    assert committed != staged

    run(repo, "checkout", "-q", "-b", "other")
    switched = git.stamp(repo)
    assert switched != committed

    (repo / "a.txt").write_text("three\n", encoding="utf-8")
    run(repo, "stash", "-q")
    assert git.stamp(repo) != switched


def test_a_worktree_and_a_folder_of_repositories(repo, tmp_path):
    tree = tmp_path / "tree"
    run(repo, "worktree", "add", "-q", str(tree), "-b", "side")
    assert git.git_dir(tree) is not None and git.stamp(tree)
    before = git.stamp(tree)
    (tree / "b.txt").write_text("b\n", encoding="utf-8")
    run(tree, "add", "b.txt")
    run(tree, "commit", "-q", "-m", "side work")
    assert git.stamp(tree) != before

    holder = tmp_path / "holder"
    holder.mkdir()
    assert git.stamp(holder) == ""  # not a repository
    assert git.stamp(holder, [repo]) == git.stamp(repo)


def test_each_look_asks_git_once(repo, tmp_path):
    """Every git that starts takes 30 ms or more, however little it's asked."""
    asked: list[tuple] = []

    def ask(folder, *args):
        asked.append(args)
        return git._git(folder, *args)

    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    assert git.info(repo, git=ask) == {"branch": "main", "changed": 2}
    assert git.states(repo, git=ask) == {"a.txt": "changed", "b.txt": "new"}
    assert len(asked) == 2

    asked.clear()
    assert [(r["rel"], r["changed"]) for r in git.find_repos(tmp_path, git=ask)] == [("app", 2)]
    assert len(asked) == 2  # the folder itself and the one in it, at the same time

    run(repo, "checkout", "-q", "--detach")
    commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()  # fmt: skip
    assert git.info(repo)["branch"] == commit


def test_the_header_counts_the_files_changes_lists(repo, tmp_path):
    (repo / "new").mkdir()
    for name in ("new/a.txt", "new/b.txt"):  # git's short answer is only "new/"
        (repo / name).write_text("x\n", encoding="utf-8")
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    run(repo, "add", "a.txt")
    (repo / "a.txt").write_text("three\n", encoding="utf-8")  # staged, and changed again
    status = gitops.do(repo, tmp_path, "status")
    assert len(status["staged"]) == len(status["unstaged"]) == 1 and len(status["untracked"]) == 2
    assert git.info(repo)["changed"] == status["changed"] == 3


def test_an_edit_of_a_file_changes_shows_is_noticed(world):
    """git's own files don't move when an editor saves a file that was changed before."""
    repo = world.project
    run(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    (repo / "b.txt").write_text("one\n", encoding="utf-8")
    listed = world.codoh.git_op(str(repo), "", "status")
    names = [f["path"] for f in listed["untracked"]]
    look = lambda: world.codoh.git_stamp(str(repo), "", names)  # noqa: E731
    assert names == ["a.txt", "b.txt"] and look()["seen"] == listed["seen"]

    (repo / "b.txt").write_text("one\ntwo\n", encoding="utf-8")
    assert look()["stamp"] == look()["stamp"] and look()["seen"] != listed["seen"]
    assert look()["seen"] == world.codoh.git_op(str(repo), "", "status")["seen"]
    assert world.codoh.git_stamp(str(repo))["seen"] == ""  # Changes isn't open
    assert git.files_stamp(repo, ["//far/share/x.txt"]) == git.files_stamp(repo, ["gone.txt"])
