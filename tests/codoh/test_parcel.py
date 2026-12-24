"""A project packed for another computer and unpacked there (codoh/engine/parcel.py)."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from codoh.engine import parcel

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def git(folder: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@t", "-c", "core.autocrlf=false",
         "-C", str(folder), *args], capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout


def make(folder: Path) -> Path:
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    (folder / "app.py").write_text("one\n")
    (folder / "gone.py").write_text("old\n")
    (folder / ".gitignore").write_text(".env\nbuild/\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "first")
    return folder


def edit(folder: Path) -> None:
    """Unsaved work of every kind."""
    (folder / "staged.py").write_text("staged\n")
    git(folder, "add", "staged.py")
    (folder / "app.py").write_text("two\n")
    (folder / "gone.py").unlink()
    (folder / "sub").mkdir(exist_ok=True)
    (folder / "sub" / "new file.py").write_text("new\n")
    (folder / ".env").write_text("KEY=1\n")
    (folder / "build").mkdir(exist_ok=True)
    (folder / "build" / "out.bin").write_text("big")


def status(folder: Path) -> list[str]:
    return sorted(git(folder, "status", "--porcelain", "-uall").splitlines())


def send(source: Path, tmp: Path, have=(), yes=()) -> tuple[Path, dict]:
    room = tmp / "room"
    room.mkdir(exist_ok=True)
    path = room / "parcel.zip"
    with zipfile.ZipFile(path, "w", strict_timestamps=False) as out:
        info = parcel.pack(source, out, room, list(have), list(yes))
    return path, info


def receive(path: Path, info: dict, tmp: Path, base=None) -> Path:
    with zipfile.ZipFile(path) as z:
        return parcel.unpack(z, info, tmp / "there", tmp / "room", base)


def test_unsaved_work_arrives_as_it_was_and_nothing_changes_here(tmp_path):
    here = make(tmp_path / "project")
    git(here, "checkout", "-qb", "feature/x")
    git(here, "remote", "add", "origin", "https://me:secret@example.com/a/b.git")
    edit(here)
    before, refs, head = status(here), git(here, "for-each-ref"), git(here, "rev-parse", "HEAD")
    path, info = send(here, tmp_path)
    assert (status(here), git(here, "for-each-ref")) == (before, refs)
    assert not list((here / ".git").glob("codoh-*"))

    there = receive(path, info, tmp_path)
    assert there == tmp_path / "there" / "project"
    assert status(there) == before  # changed, deleted, new and staged, each as it was
    assert git(there, "rev-parse", "HEAD") == head
    assert git(there, "branch", "--show-current").strip() == "feature/x"
    assert (there / "app.py").read_text() == "two\n" and not (there / "gone.py").exists()
    assert (there / "sub" / "new file.py").read_text() == "new\n"
    assert git(there, "remote", "get-url", "origin").strip() == "https://example.com/a/b.git"
    assert not (there / ".env").exists() and not (there / "build").exists()
    assert "refs/codoh" not in git(there, "for-each-ref")
    git(there, "fsck", "--connectivity-only")


def test_private_files_only_go_when_you_say_so(tmp_path):
    here = make(tmp_path / "project")
    edit(here)
    (here / "node_modules").mkdir()
    (here / "node_modules" / "x.pem").write_text("not yours")
    (here / "server.key").write_text("k")  # not ignored: still never by itself
    git(here, "add", "server.key")
    assert parcel.look(here)["private"] == [".env", "server.key"]
    path, info = send(here, tmp_path)
    with zipfile.ZipFile(path) as z:
        assert not [n for n in z.namelist() if n.startswith("private/")]
        assert not [n for n in receive(path, info, tmp_path).rglob("*") if n.suffix == ".key"]
    path, info = send(here, tmp_path, yes=[".env", "../outside", "app.py"])
    there = receive(path, info, tmp_path)
    assert there.name == "project-2"  # the first copy stays as it is
    assert (there / ".env").read_text() == "KEY=1\n" and not (there / "server.key").exists()


def test_only_what_the_other_computer_lacks_is_sent(tmp_path):
    here = make(tmp_path / "project")
    (here / "data.bin").write_bytes(__import__("os").urandom(400_000))
    git(here, "add", "-A")
    git(here, "commit", "-qm", "big")
    theirs = tmp_path / "theirs"
    shutil.copytree(here, theirs)
    (theirs / "app.py").write_text("their own unsaved work\n")
    (here / "app.py").write_text("mine\n")
    git(here, "commit", "-qam", "newer")
    (here / "more.py").write_text("more\n")
    base, have = parcel.having([tmp_path, theirs], parcel.commits(here))
    assert base.resolve() == theirs.resolve() and len(have) == 2
    path, info = send(here, tmp_path, have)
    assert path.stat().st_size < 10_000
    there = receive(path, info, tmp_path, base)
    assert status(there) == ["?? more.py"] and (there / "app.py").read_text() == "mine\n"
    assert git(there, "for-each-ref", "--format=%(refname)").split() == ["refs/heads/main"]
    assert (theirs / "app.py").read_text() == "their own unsaved work\n"  # nobody touched it
    git(there, "fsck", "--connectivity-only")


def test_a_branch_goes_on_following_the_one_on_github(tmp_path):
    here = make(tmp_path / "project")
    away = tmp_path / "github.git"
    git(tmp_path, "init", "-q", "--bare", str(away))
    git(here, "remote", "add", "origin", str(away))
    git(here, "push", "-qu", "origin", "main")
    (here / "app.py").write_text("ahead\n")
    git(here, "commit", "-qam", "ahead")
    path, info = send(here, tmp_path)
    there = receive(path, info, tmp_path)
    assert "[ahead 1]" in git(there, "status", "-sb")


def test_a_repository_without_a_commit_and_one_on_no_branch(tmp_path):
    here = tmp_path / "fresh"
    here.mkdir()
    git(here, "init", "-q", "-b", "main")
    (here / "a.py").write_text("a\n")
    path, info = send(here, tmp_path)
    assert status(receive(path, info, tmp_path)) == ["?? a.py"]

    here = make(tmp_path / "loose")
    git(here, "checkout", "-q", "--detach")
    path, info = send(here, tmp_path)
    there = receive(path, info, tmp_path)
    assert git(there, "rev-parse", "HEAD") == git(here, "rev-parse", "HEAD")
    assert status(there) == [] and not git(there, "branch", "--show-current").strip()


def test_a_shallow_clone_and_a_project_inside_a_repository(tmp_path):
    full = make(tmp_path / "full")
    (full / "app.py").write_text("2\n")
    git(full, "commit", "-qam", "second")
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth", "1", full.as_uri(), str(shallow))
    assert parcel.commits(shallow) == []
    path, info = send(shallow, tmp_path)
    there = receive(path, info, tmp_path)
    assert git(there, "log", "--oneline").count("\n") == 1 and status(there) == []

    (full / "web").mkdir()
    (full / "web" / "i.html").write_text("x")
    path, info = send(full / "web", tmp_path)
    assert info["sub"] == "web" and (receive(path, info, tmp_path) / "web" / "i.html").is_file()


def test_a_folder_without_git(tmp_path):
    here = tmp_path / "notes"
    (here / "deep").mkdir(parents=True)
    (here / "deep" / "über uns.txt").write_text("hi")
    (here / ".env").write_text("K=1")
    (here / "node_modules").mkdir()
    (here / "node_modules" / "m.js").write_text("x")
    if parcel.top(here) is not None:
        pytest.skip("the test folder is in a repository")
    assert parcel.look(here) == {"git": False, "private": [".env"], "why_not": ""}
    path, info = send(here, tmp_path)
    there = receive(path, info, tmp_path)
    assert [p.name for p in there.rglob("*") if p.is_file()] == ["über uns.txt"]


def test_not_in_the_middle_of_a_merge(tmp_path):
    here = make(tmp_path / "project")
    git(here, "checkout", "-qb", "other")
    (here / "app.py").write_text("a\n")
    git(here, "commit", "-qam", "a")
    git(here, "checkout", "-q", "main")
    (here / "app.py").write_text("b\n")
    git(here, "commit", "-qam", "b")
    with pytest.raises(AssertionError):  # it stops at the conflict
        git(here, "merge", "other")
    assert (here / ".git" / "MERGE_HEAD").exists()
    assert "a merge" in parcel.look(here)["why_not"]
    with pytest.raises(parcel.ParcelError):
        send(here, tmp_path)


def test_a_file_name_cant_leave_the_project(tmp_path):
    path = tmp_path / "bad.zip"
    for name in ("files/../../out.txt", "files//abs.txt", "files/C:/x.txt", "files/a\\..\\..\\b"):
        with zipfile.ZipFile(path, "w") as z:
            info = zipfile.ZipInfo("x")
            info.filename = name
            z.writestr(info, "bad")
        with zipfile.ZipFile(path) as z:
            try:
                parcel.unpack(z, {"git": False, "name": "p"}, tmp_path / "there", tmp_path, None)
            except parcel.ParcelError:
                pass
        outside = [p for p in tmp_path.rglob("*") if p.is_file() and p != path]
        assert all((tmp_path / "there") in p.parents for p in outside), name
        assert not (tmp_path / "out.txt").exists()
        shutil.rmtree(tmp_path / "there", ignore_errors=True)


# ----- it comes back -----


def moved_and_worked_on(tmp_path) -> tuple[Path, dict, Path, dict]:
    here = make(tmp_path / "project")
    edit(here)
    path, left = send(here, tmp_path)
    there = receive(path, left, tmp_path)
    git(there, "add", "-A")
    git(there, "commit", "-qm", "done there")
    (there / "app.py").write_text("three\n")
    path, info = send(there, tmp_path, parcel.having([here], parcel.commits(there))[1])
    return here, left, path, info


def home(path: Path, info: dict, here: Path, left: dict, tmp_path: Path) -> bool:
    with zipfile.ZipFile(path) as z:
        return parcel.bring_home(z, info, here, left, tmp_path / "room")


def test_back_home_the_folder_goes_on_when_nothing_changed(tmp_path):
    here, left, path, info = moved_and_worked_on(tmp_path)
    assert home(path, info, here, left, tmp_path)
    assert status(here) == [" M app.py"] and (here / "app.py").read_text() == "three\n"
    assert "done there" in git(here, "log", "--oneline")
    assert (here / ".env").read_text() == "KEY=1\n" and (here / "build" / "out.bin").is_file()
    assert "refs/codoh" not in git(here, "for-each-ref")


@pytest.mark.parametrize("change", ["file", "commit", "branch", "ignored"])
def test_back_home_work_done_meanwhile_is_never_touched(tmp_path, change):
    here, left, path, info = moved_and_worked_on(tmp_path)
    if change == "file":
        (here / "app.py").write_text("mine meanwhile\n")
    elif change == "commit":
        git(here, "commit", "-qam", "meanwhile")
    elif change == "branch":
        git(here, "checkout", "-qb", "else")
    else:  # a file git doesn't show, where the other computer's commit has one now
        git(here.parent / "there" / "project", "add", "-f", ".")
        there = here.parent / "there" / "project"
        (there / "build").mkdir()
        (there / "build" / "out.bin").write_text("theirs")
        git(there, "add", "-f", "build/out.bin")
        git(there, "commit", "-qm", "with build")
        path, info = send(there, tmp_path, parcel.having([here], parcel.commits(there))[1])
    seen = (status(here), git(here, "rev-parse", "HEAD"), (here / "app.py").read_text(),
            git(here, "write-tree"))  # fmt: skip
    assert not home(path, info, here, left, tmp_path)
    assert seen == (status(here), git(here, "rev-parse", "HEAD"), (here / "app.py").read_text(),
                    git(here, "write-tree"))  # fmt: skip
    assert (here / "build" / "out.bin").read_text() == "big"
    assert "refs/codoh" not in git(here, "for-each-ref")
