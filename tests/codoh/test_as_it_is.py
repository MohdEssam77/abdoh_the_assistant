"""A commit of the folder as it is, and changes put into a folder (stories 371 and 372): shared by
the cloud (test_cloud.py) and by a chat's own copy."""

import subprocess

import pytest

from codoh.engine import gitops
from codoh.engine.gitops import GitFailed


def git(folder, *args) -> str:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args], cwd=folder, capture_output=True, check=True
    )
    return done.stdout.decode("utf-8").strip()


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "Mein Projekt ü"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    for name, value in (("user.name", "T"), ("user.email", "t@example.com")):
        git(folder, "config", name, value)
    git(folder, "config", "core.autocrlf", "false")
    (folder / "app.py").write_bytes(b"one\ntwo\nthree\nfour\nfive\nsix\nseven\neight\n")
    (folder / "old.txt").write_bytes(b"old\n" * 9)
    (folder / ".env.example").write_bytes(b"KEY=\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "first")
    return folder


def names(folder, commit) -> list[str]:
    return sorted(git(folder, "ls-tree", "-r", "--name-only", commit).splitlines())


def test_its_yours_untouched_with_what_you_staged(project):
    (project / "neu ä.py").write_bytes(b"new\n")
    (project / "app.py").write_bytes(b"changed\n")
    git(project, "add", "app.py")
    (project / "app.py").write_bytes(b"changed again\n")
    before = git(project, "status", "--porcelain=v2", "--branch")
    made = gitops.commit_as_is(project, "as it is")
    assert git(project, "status", "--porcelain=v2", "--branch") == before
    assert names(project, made) == [".env.example", "app.py", "neu ä.py", "old.txt"]
    assert git(project, "show", f"{made}:app.py") == "changed again"
    assert git(project, "rev-parse", f"{made}^") == git(project, "rev-parse", "HEAD")
    assert not list((project / ".git").glob("codoh-*"))


def test_private_files_only_when_git_has_them(project):
    (project / ".env").write_bytes(b"KEY=secret\n")
    git(project, "add", "-f", ".env")  # staged by accident
    (project / ".env.example").write_bytes(b"KEY=\nPORT=\n")
    cloud = gitops.commit_as_is(project, "x")
    copy = gitops.commit_as_is(project, "x", private=True)
    assert ".env" not in names(project, cloud) and ".env" not in names(project, copy)
    assert git(project, "show", f"{cloud}:.env.example") == "KEY="
    assert git(project, "show", f"{copy}:.env.example") == "KEY=\nPORT="


def test_no_private_files_at_all_is_fine(project):
    git(project, "rm", "-q", ".env.example")
    git(project, "commit", "-q", "-m", "without")
    made = gitops.commit_as_is(project, "x", private=True)
    assert names(project, made) == ["app.py", "old.txt"]


def test_it_can_have_more_parents_and_another_name(project):
    first = git(project, "rev-parse", "HEAD")
    other = git(project, "commit-tree", f"{first}^{{tree}}", "-m", "elsewhere")
    who = {"GIT_AUTHOR_NAME": "Codoh", "GIT_AUTHOR_EMAIL": "codoh@localhost"}
    made = gitops.commit_as_is(project, "x", parents=[other], env=who)
    assert git(project, "log", "-1", "--format=%P %an", made) == f"{first} {other} Codoh"


def changes(project) -> tuple[str, str]:
    """A commit with a changed, a new, a deleted, a renamed and a binary file; the folder is as
    before again."""
    since = git(project, "rev-parse", "HEAD")
    (project / "app.py").write_bytes(b"ONE\ntwo\nthree\nfour\nfive\nsix\nseven\neight\n")
    (project / "neu ä.bin").write_bytes(b"\0\1\xff\r\n")
    git(project, "mv", "old.txt", "renamed.txt")
    head = gitops.commit_as_is(project, "theirs")
    git(project, "reset", "-q", "--hard")
    (project / "neu ä.bin").unlink()
    return since, head


def test_everything_is_put_in_and_what_you_changed_elsewhere_stays(project):
    since, head = changes(project)
    (project / "app.py").write_bytes(b"one\ntwo\nthree\nfour\nfive\nsix\nseven\nMINE\n")
    (project / "mine.txt").write_bytes(b"mine")
    assert "3 files changed" in gitops.put_in(project, since, head)
    assert (project / "app.py").read_bytes().split() == (
        b"ONE two three four five six seven MINE".split()
    )
    assert (project / "neu ä.bin").read_bytes() == b"\0\1\xff\r\n"
    assert (project / "renamed.txt").exists() and not (project / "old.txt").exists()
    assert (project / "mine.txt").exists()
    assert git(project, "rev-parse", "HEAD") == since


def test_the_same_places_change_nothing_and_name_the_files(project):
    since, head = changes(project)
    (project / "app.py").write_bytes(b"MINE\ntwo\nthree\nfour\nfive\nsix\nseven\neight\n")
    (project / "neu ä.bin").write_bytes(b"mine")
    with pytest.raises(GitFailed) as said:
        gitops.put_in(project, since, head)
    assert said.value.code == "meets"
    assert sorted(said.value.files) == ["app.py", "neu ä.bin"]
    assert (project / "old.txt").exists() and not (project / "renamed.txt").exists()
    assert (project / "neu ä.bin").read_bytes() == b"mine"


def test_nothing_changed_is_nothing_put_in(project):
    here = git(project, "rev-parse", "HEAD")
    assert gitops.put_in(project, here, here) == ""
