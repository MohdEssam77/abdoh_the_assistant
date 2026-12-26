"""A chat's own copy of its project (stories 371 and 372), with real git."""

import os
import subprocess
from pathlib import Path

import pytest

from codoh.engine import copies
from codoh.engine.copies import CopyError
from tests.codoh.test_as_it_is import git, project  # noqa: F401  (the fixture)


@pytest.fixture
def room(tmp_path):
    return tmp_path / "copies"


def made(project, room) -> tuple[dict, Path]:  # noqa: F811
    return copies.make(project, room)


def text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


# ----- where, and when it can't -----


def test_the_usual_profile_has_them_in_local_appdata_and_others_in_their_own(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", r"C:\L")
    monkeypatch.setenv("APPDATA", r"C:\R")
    assert copies.room(Path(r"C:\R\Codoh")) == Path(r"C:\L\Codoh\copies")
    assert copies.room(Path.home() / ".codoh") == Path(r"C:\L\Codoh\copies")
    assert copies.room(tmp_path) == tmp_path / "copies"


def test_a_project_that_cant_have_one_says_why(tmp_path, project, room):  # noqa: F811
    plain = tmp_path / "plain"
    assert "doesn't exist" in copies.why_not(plain)
    plain.mkdir()
    assert "isn't a Git repository" in copies.why_not(plain)
    subprocess.run(["git", "init", "-q", str(plain)], check=True)
    assert "no commit yet" in copies.why_not(plain)
    assert copies.why_not(project) == ""
    (project / ".git" / "MERGE_HEAD").write_text(git(project, "rev-parse", "HEAD"))
    assert copies.why_not(project).startswith("Finish a merge")
    (project / ".git" / "MERGE_HEAD").unlink()
    subprocess.run(["git", "init", "-q", str(project / "inner")], check=True)
    assert "several repositories" in copies.why_not(project)
    with pytest.raises(CopyError, match="several"):
        copies.make(project, room)
    assert not room.exists()


# ----- making it -----


def test_it_starts_from_your_folder_as_it_is(project, room):  # noqa: F811
    (project / "app.py").write_bytes(b"unsaved\n")
    (project / "neu ä.py").write_bytes(b"new\n")
    (project / "old.txt").unlink()
    (project / ".env").write_bytes(b"KEY=secret\n")
    before = git(project, "status", "--porcelain")
    copy, folder = made(project, room)
    assert git(project, "status", "--porcelain") == before
    assert folder == Path(copy["path"]) and folder.name == project.name
    assert folder.parent.parent == room and len(folder.parent.name) == 6
    assert sorted(p.name for p in folder.iterdir()) == [".env.example", ".git", "app.py",
                                                        "neu ä.py"]  # fmt: skip
    assert text(folder / "app.py") == "unsaved\n"
    assert git(folder, "status", "--porcelain") == ""
    assert git(folder, "branch", "--show-current") == copy["branch"]
    assert git(project, "branch", "--show-current") == "main"


def test_nothing_unsaved_starts_from_the_last_commit(project, room):  # noqa: F811
    assert made(project, room)[0]["base"] == git(project, "rev-parse", "HEAD")


def test_a_project_in_a_subfolder_works_in_that_subfolder(project, room):  # noqa: F811
    (project / "web").mkdir()
    (project / "web" / "page.html").write_bytes(b"page")
    (project / ".gitignore").write_bytes(b"CLAUDE.md\nAGENTS.md\n")
    (project / "CLAUDE.md").write_bytes(b"top")
    (project / "web" / "AGENTS.md").write_bytes(b"web")
    copy, folder = made(project / "web", room)
    assert folder == Path(copy["path"]) / "web" and (folder / "page.html").exists()
    assert text(Path(copy["path"]) / "CLAUDE.md") == "top"  # ignored: they come by themselves
    assert text(folder / "AGENTS.md") == "web"
    assert copies.look(copy)["files"] == []


def test_the_projects_hooks_dont_run(project, room):  # noqa: F811
    hook = project / ".git" / "hooks" / "post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_bytes(b"#!/bin/sh\necho hi > ran.txt\n")
    hook.chmod(0o755)
    _, folder = made(project, room)
    assert not (folder / "ran.txt").exists() and not (project / "ran.txt").exists()


# ----- what git doesn't have -----


def test_private_files_and_settings_are_named_and_come_when_asked(project, room):  # noqa: F811
    (project / ".gitignore").write_bytes(b"config.yaml\n*.log\nbuild/\n")
    for name in (".env", "config.yaml", "run.log", "server.key"):
        (project / name).write_bytes(b"x")
    (project / "build").mkdir()
    (project / "build" / "out.json").write_bytes(b"x")
    (project / "build" / "cacert.pem").write_bytes(b"x")
    copy, folder = made(project, room)
    assert copies.missing(copy) == [".env", "config.yaml", "server.key"]
    assert copies.take_along(copy, [".env", "config.yaml", "run.log", "../x"]) == 2
    assert (folder / ".env").exists() and not (folder / "run.log").exists()
    assert copies.missing(copy) == ["server.key"]
    assert copies.look(copy)["files"] == []  # they're never part of what's brought


def test_the_command_for_the_packages(tmp_path):
    here, there = tmp_path / "here", tmp_path / "there"
    for folder in (here, there):
        folder.mkdir()
        (folder / "package.json").write_text("{}")
    assert copies.packages(here, there) == ""  # not installed in the project either
    (here / "node_modules").mkdir()
    assert copies.packages(here, there) == "npm install"
    (there / "package-lock.json").write_text("{}")
    assert copies.packages(here, there) == "npm ci"
    (here / ".venv").mkdir()
    (here / ".venv" / "pyvenv.cfg").write_text("")
    (there / "uv.lock").write_text("")
    assert copies.packages(here, there) == "npm ci; uv sync"
    (there / "node_modules").mkdir()
    assert copies.packages(here, there) == "uv sync"


# ----- bringing it back -----


def test_two_chats_at_once_and_nothing_is_lost(project, room):  # noqa: F811
    """What the epic asks for: both are brought in, with unsaved work, new, deleted and renamed
    files, a picture, Windows line endings, and a path with spaces and umlauts."""
    (project / "win.txt").write_bytes(b"a\r\nb\r\nc\r\nd\r\ne\r\nf\r\ng\r\nh\r\n")
    (project / "gone.txt").write_bytes(b"gone")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "second")
    (project / "app.py").write_bytes(b"one\ntwo\nthree\nfour\nfive\nsix\nseven\nMINE\n")  # unsaved
    (project / "mine ü.txt").write_bytes(b"mine")
    one, a = made(project, room)
    two, b = made(project, room)
    (a / "app.py").write_bytes(text(a / "app.py").replace("one", "ONE").encode())
    (a / "Bild ä.png").write_bytes(b"\x89PNG\0\1\2")
    (a / "gone.txt").unlink()
    (a / "win.txt").write_bytes((a / "win.txt").read_bytes().replace(b"a\r\n", b"A\r\n"))
    (b / "old.txt").rename(b / "umbenannt.txt")
    (b / "win.txt").write_bytes((b / "win.txt").read_bytes().replace(b"h\r\n", b"H\r\n"))
    git(b, "add", "-A")
    git(b, "commit", "-q", "-m", "its agent commits")
    (b / "after.txt").write_bytes(b"after")
    head = git(project, "rev-parse", "HEAD")

    first, second = copies.look(one), copies.look(two)
    assert first["files"] == ["Bild ä.png", "app.py", "gone.txt", "win.txt"]
    assert (first["added"], first["removed"]) == (2, 3)
    assert (
        git(a, "diff", "--name-only", f"{first['view']}^", first["view"]).splitlines()
        == (first["files"])
    )
    one.update(copies.bring(one, first["head"]))
    two.update(copies.bring(two, second["head"]))

    assert text(project / "app.py").split() == "ONE two three four five six seven MINE".split()
    assert (project / "Bild ä.png").read_bytes() == b"\x89PNG\0\1\2"
    assert (project / "win.txt").read_bytes() == b"A\r\nb\r\nc\r\nd\r\ne\r\nf\r\ng\r\nH\r\n"
    assert not (project / "gone.txt").exists() and not (project / "old.txt").exists()
    assert (project / "umbenannt.txt").exists() and (project / "after.txt").exists()
    assert (project / "mine ü.txt").exists()
    assert git(project, "rev-parse", "HEAD") == head  # uncommitted
    # the chats go on, and next time only what's new comes
    assert copies.look(one)["files"] == [] and copies.look(two)["files"] == []
    assert git(a, "status", "--porcelain") == ""
    (a / "more.txt").write_bytes(b"more")
    assert copies.look(one)["files"] == ["more.txt"]
    copies.bring(one, copies.look(one)["head"])
    assert (project / "more.txt").exists()


def test_undo_takes_only_its_work_out_again(project, room):  # noqa: F811
    copy, folder = made(project, room)
    (folder / "app.py").write_bytes(text(folder / "app.py").replace("one", "ONE").encode())
    (folder / "new.py").write_bytes(b"new")
    found = copies.look(copy)
    brought = {**copy, **copies.bring(copy, found["head"])}
    (project / "yours.txt").write_bytes(b"written since")
    brought.update(copies.take_back(brought, "", found["head"]))
    assert text(project / "app.py").startswith("one\n") and not (project / "new.py").exists()
    assert (project / "yours.txt").exists()
    again = copies.look(brought)
    assert again["files"] == ["app.py", "new.py"]
    copies.bring(brought, again["head"])
    assert (project / "new.py").exists()
    (project / "new.py").write_bytes(b"changed by you")
    with pytest.raises(CopyError, match="since"):
        copies.take_back({**brought, "brought": again["head"]}, "", again["head"])
    assert text(project / "app.py").startswith("ONE\n")


def test_the_same_places_nothing_is_put_in_and_the_chat_can_sort_it_out(project, room):  # noqa: F811
    copy, folder = made(project, room)
    (folder / "app.py").write_bytes(text(folder / "app.py").replace("two", "ITS").encode())
    (folder / "pic.bin").write_bytes(b"\0its")
    (folder / "new.py").write_bytes(b"new")
    (project / "app.py").write_bytes(text(project / "app.py").replace("two", "YOURS").encode())
    (project / "pic.bin").write_bytes(b"\0yours")
    (project / "yours.txt").write_bytes(b"y")
    with pytest.raises(CopyError) as said:
        copies.bring(copy, copies.look(copy)["head"])
    assert sorted(said.value.files) == ["app.py", "pic.bin"]
    assert "YOURS" in text(project / "app.py") and not (project / "new.py").exists()

    met = copies.meet(copy)
    assert met["open"] == ["app.py", "pic.bin"]
    copy["brought"] = met["brought"]
    both = text(folder / "app.py")
    assert "<<<<<<< " in both and "ITS" in both and "YOURS" in both
    assert (folder / "yours.txt").exists()
    assert copies.still_open(copy, met["open"]) == ["app.py"]
    assert git(folder, "status", "--porcelain") == ""  # no merge its agent could undo
    (folder / "app.py").write_bytes(text(project / "app.py").replace("YOURS", "BOTH").encode())
    assert copies.still_open(copy, met["open"]) == []
    copies.bring(copy, copies.look(copy)["head"])
    assert "BOTH" in text(project / "app.py")
    assert (project / "pic.bin").read_bytes() == b"\0its" and (project / "new.py").exists()
    assert (project / "yours.txt").exists()


def test_changes_that_only_look_alike_are_merged_without_anyone(project, room):  # noqa: F811
    """You did the same yourself meanwhile: a patch doesn't fit, a merge has no open places."""
    copy, folder = made(project, room)
    for place in (folder, project):
        (place / "app.py").write_bytes(text(place / "app.py").replace("two", "SAME").encode())
    (folder / "new.py").write_bytes(b"new")
    with pytest.raises(CopyError):
        copies.bring(copy, copies.look(copy)["head"])
    copy.update(copies.meet(copy))
    assert copy["open"] == []
    assert copies.look(copy)["files"] == ["new.py"]
    copies.bring(copy, copies.look(copy)["head"])
    assert (project / "new.py").exists()


# ----- away with it -----


def test_thrown_away_leaves_nothing_and_a_linked_folder_survives(project, room, tmp_path):  # noqa: F811
    real = tmp_path / "real folder"
    real.mkdir()
    (real / "precious.txt").write_bytes(b"keep me")
    copy, folder = made(project, room)
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / "node_modules"), str(real)],
                       check=True, capture_output=True)  # fmt: skip
    else:
        (folder / "node_modules").symlink_to(real)
    (folder / "locked.txt").write_bytes(b"x" * 1000)
    (folder / "locked.txt").chmod(0o444)
    assert 1000 < copies.size(copy) < 10_000
    assert copies.throw_away(copy)
    assert (real / "precious.txt").read_bytes() == b"keep me"
    assert list(room.iterdir()) == []
    assert git(project, "branch", "--list", "codoh/*") == ""
    assert len(git(project, "worktree", "list").splitlines()) == 1
    assert copies.throw_away(copy)  # nothing there anymore: fine


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds a folder in use")
def test_one_in_use_stays_whole_and_goes_the_next_time(project, room):  # noqa: F811
    copy, folder = made(project, room)
    with open(folder / "app.py", "rb"):
        assert not copies.throw_away(copy)
        assert (folder / "old.txt").exists()
    assert copies.throw_away(copy)
    assert not folder.exists()


def test_only_a_copy_is_ever_removed(project, room):  # noqa: F811
    copy, folder = made(project, room)
    for wrong in ({"path": str(project)}, {"path": str(folder.parent)}, {"id": ""},
                  {"id": "..", "path": str(room / ".." / project.name)}):  # fmt: skip
        assert copies.throw_away({**copy, **wrong})
    assert folder.exists() and (project / "app.py").exists()


def test_a_copy_that_couldnt_be_made_leaves_nothing(project, room, monkeypatch):  # noqa: F811
    whole = copies._out

    def fails(folder, *args, **how):
        if args[0] == "worktree":
            raise CopyError("no space left")
        return whole(folder, *args, **how)

    monkeypatch.setattr(copies, "_out", fails)
    with pytest.raises(CopyError, match="no space"):
        copies.make(project, room)
    assert list(room.iterdir()) == []


def test_its_folder_is_gone(project, room):  # noqa: F811
    copy, folder = made(project, room)
    assert copies.throw_away(copy)
    with pytest.raises(CopyError, match="isn't there"):
        copies.look(copy)
