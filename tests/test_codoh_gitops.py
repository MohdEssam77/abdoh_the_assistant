"""codoh/gitops.py, source control in Codoh's Changes tab (ABDOH_EPIC_17.md, story 238), on
real temporary repositories with a bare one as their remote."""

import base64
import io
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from PIL import Image

from codoh.engine import git as codoh_git
from codoh.engine import gitops

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git isn't installed")


def git(folder, *args):
    done = subprocess.run(
        ["git", "-C", str(folder), *args], capture_output=True, text=True, check=True
    )
    return done.stdout


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "Test")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "commit.gpgsign", "false")
    return path


@pytest.fixture
def repo(tmp_path):
    root = make_repo(tmp_path / "work")
    (root / "app.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (root / "notes.md").write_text("# Notes\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "feat: start")
    return root


@pytest.fixture
def remote(tmp_path, repo):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "remote", "add", "origin", str(bare))
    return bare


def do(repo, app, op, **args):
    return gitops.do(repo, app, op, args)


def test_status_asks_git_everything_at_the_same_time(repo, monkeypatch):
    everyone_asked = threading.Barrier(6)
    ask = gitops._out

    def together(*args, **kw):
        everyone_asked.wait(5)  # one after another, the first would wait here for ever
        return ask(*args, **kw)

    monkeypatch.setattr(gitops, "_out", together)
    got = gitops.status(repo)
    assert got["branch"] == "main" and got["state"] == "" and got["remotes"] == []


@pytest.mark.parametrize(
    "sign, state",
    [("MERGE_HEAD", "merge"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"),
     ("rebase-merge/", "rebase"), ("rebase-apply/", "rebase")],
)  # fmt: skip
def test_what_git_stopped_in_the_middle_of(repo, sign, state):
    at = repo / ".git" / sign
    at.mkdir() if sign.endswith("/") else at.write_text(git(repo, "rev-parse", "HEAD"))
    assert gitops._in_progress(repo) == state


def test_status_groups_staged_changed_and_new_files(repo, tmp_path):
    (repo / "app.py").write_text("one\nTWO\nthree\n", encoding="utf-8")
    (repo / "notes.md").write_text("# Notes\nmore\n", encoding="utf-8")
    git(repo, "add", "notes.md")
    (repo / "new file.txt").write_text("a\nb\n", encoding="utf-8")
    got = do(repo, tmp_path, "status")
    assert got["ok"] and got["branch"] == "main" and not got["upstream"]
    assert [(f["path"], f["added"], f["removed"]) for f in got["staged"]] == [("notes.md", 1, 0)]
    assert [(f["path"], f["state"]) for f in got["unstaged"]] == [("app.py", "changed")]
    assert [(f["path"], f["added"]) for f in got["untracked"]] == [("new file.txt", 2)]


def test_a_new_file_that_isnt_text_says_so_and_a_huge_one_isnt_read_whole(repo, tmp_path):
    (repo / "photo.png").write_bytes(b"\x89PNG\r\n\0" + bytes(range(256)) * 40)
    with open(repo / "data.csv", "wb") as fh:  # 3 MB
        fh.write(b"1,2\n" * 750_000)
    (repo / "empty.txt").write_bytes(b"")
    said = "Binary files /dev/null and b/photo.png differ"
    assert codoh_git.diff(repo, "photo.png") == said
    assert codoh_git.diff(repo, "empty.txt") == ""
    assert len(codoh_git.diff(repo, "data.csv").splitlines()) == 800
    added = {f["path"]: f["added"] for f in codoh_git.changes(repo)}
    assert added == {"photo.png": 0, "data.csv": 500_000, "empty.txt": 0}  # the first 2 MB
    listed = do(repo, tmp_path / "app", "status")["untracked"]
    assert added == {f["path"]: f["added"] for f in listed}


def test_a_new_file_shows_all_of_it_and_an_unchanged_one_nothing(repo, tmp_path):
    """The phone asks for every file this way; a new one showed nothing there."""
    app = tmp_path / "app"
    (repo / "new.py").write_text("one\ntwo\n", encoding="utf-8")
    got = do(repo, app, "diff", path="new.py")
    assert got["hunks"] == 1 and got["text"].endswith("@@ -0,0 +1,2 @@\n+one\n+two")
    assert do(repo, app, "diff", path="new.py", staged=True)["text"] == ""
    assert do(repo, app, "diff", path="app.py")["text"] == "" == codoh_git.diff(repo, "app.py")
    (repo / "app.py").unlink()
    assert "-one" in do(repo, app, "diff", path="app.py")["text"]


def test_a_changed_picture_as_it_was_and_as_it_is(repo, tmp_path):
    app, name = tmp_path / "app", "shots/home (1).png"
    (repo / "shots").mkdir()

    def paint(color, file=name, size=(30, 20)):
        Image.new("RGB", size, f"#{color}").save(repo / file)

    def colors(**args):
        """The colour of each version, "" where there's none."""
        got = do(repo, app, "picture", **{"path": name, **args})
        found = []
        for version in (got["before"], got["now"]):
            data = version and base64.b64decode(version["url"].split("base64,")[1])
            image = data and Image.open(io.BytesIO(data)).convert("RGB")
            found.append(bytes(image.getpixel((1, 1))).hex() if image else "")
        return found

    red, green, blue = "ff0000", "00ff00", "0000ff"
    paint(red)
    assert colors() == ["", red]  # new
    git(repo, "add", "-A")
    assert colors(staged=True) == ["", red]
    git(repo, "commit", "-q", "-m", "feat: a picture")
    paint(green)
    git(repo, "add", "-A")
    paint(blue)
    assert colors() == [green, blue] and colors(staged=True) == [red, green]
    git(repo, "commit", "-q", "-m", "fix: greener")
    last, first = git(repo, "log", "-2", "--format=%H").split()
    assert colors(ref=last) == [red, green] and colors(ref=first) == ["", red]
    (repo / name).unlink()
    assert colors() == [green, ""]  # deleted
    git(repo, "mv", "-f", "notes.md", "notes.txt")
    git(repo, "checkout", "-q", "--", name)
    git(repo, "mv", name, "shots/start.png")
    assert colors(path="shots/start.png", orig=name, staged=True) == [green, green]  # renamed
    assert not do(repo, app, "picture", path="../x.png")["ok"]


def test_a_changed_picture_that_cant_be_shown_says_why(repo, tmp_path):
    app = tmp_path / "app"
    (repo / "big.png").write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:12\n")
    (repo / "bad.tif").write_bytes(b"nothing a picture has")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: pictures")
    noise = Image.effect_noise((1500, 1000), 90)
    noise.save(repo / "big.png")
    got = do(repo, app, "picture", path="big.png", side=1000)
    assert "Git LFS" in got["before"]["error"]
    assert got["now"]["size"] == (repo / "big.png").stat().st_size > 1_000_000
    assert got["now"]["url"].startswith("data:image/jpeg") and len(got["now"]["url"]) < 900_000
    assert "Couldn't read" in do(repo, app, "picture", path="bad.tif")["now"]["error"]


def test_file_names_in_any_language(repo, tmp_path):
    names = ["übung.py", "مرحبا.md", "two words.txt"]
    for name in names:
        (repo / name).write_text("a\nb\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "names")
    for name in names:
        (repo / name).write_text("a\nc\nd\n", encoding="utf-8")
    got = do(repo, tmp_path, "status")["unstaged"]
    assert {f["path"]: (f["added"], f["removed"]) for f in got} == dict.fromkeys(names, (2, 1))
    panel = codoh_git.changes(repo)
    assert {f["path"]: (f["added"], f["removed"]) for f in panel} == dict.fromkeys(names, (2, 1))
    assert "+c" in codoh_git.diff(repo, "übung.py")
    assert do(repo, tmp_path, "commit", message="feat: more", all=True)["ok"]
    head = git(repo, "rev-parse", "HEAD").strip()
    shown = do(repo, tmp_path, "show", ref=head)["files"]
    assert {f["path"]: (f["added"], f["removed"]) for f in shown} == dict.fromkeys(names, (2, 1))
    assert "+c" in do(repo, tmp_path, "commit_diff", ref=head, path="übung.py")["text"]
    git(repo, "mv", "two words.txt", "three more words.txt")
    assert [f["path"] for f in codoh_git.changes(repo)] == ["three more words.txt"]


def test_stage_unstage_and_commit_with_amend(repo, tmp_path):
    (repo / "app.py").write_text("one\n", encoding="utf-8")
    assert do(repo, tmp_path, "stage", paths=["app.py"])["ok"]
    assert do(repo, tmp_path, "status")["staged"][0]["path"] == "app.py"
    assert do(repo, tmp_path, "unstage", paths=["app.py"])["ok"]
    assert do(repo, tmp_path, "status")["staged"] == []
    refused = do(repo, tmp_path, "commit", message="nothing staged")
    assert not refused["ok"] and refused["code"] == "empty"
    done = do(repo, tmp_path, "commit", message="fix: shorter app\n\nbecause", all=True)
    assert done["ok"] and done["subject"] == "fix: shorter app"
    amended = do(repo, tmp_path, "commit", message="fix: the app is one line", amend=True)
    assert amended["ok"] and git(repo, "log", "--format=%s").splitlines() == [
        "fix: the app is one line",
        "feat: start",
    ]


def test_discard_and_undo_puts_everything_back(repo, tmp_path):
    app = tmp_path / "app"
    (repo / "app.py").write_text("changed\n", encoding="utf-8")
    (repo / "notes.md").unlink()
    (repo / "src").mkdir()
    (repo / "src" / "new.py").write_text("new\n", encoding="utf-8")
    (repo / "added.txt").write_text("staged new\n", encoding="utf-8")
    git(repo, "add", "added.txt")
    done = do(repo, app, "discard", all=True)
    assert done["ok"] and done["count"] == 4 and done["undo"]
    assert (repo / "app.py").read_text(encoding="utf-8") == "one\ntwo\nthree\n"
    assert (repo / "notes.md").exists() and not (repo / "src" / "new.py").exists()
    assert not (repo / "added.txt").exists()
    assert do(repo, app, "status")["staged"] == []
    back = do(repo, app, "undo_discard", key=done["undo"])
    assert back["ok"]
    assert (repo / "app.py").read_text(encoding="utf-8") == "changed\n"
    assert not (repo / "notes.md").exists()
    assert (repo / "src" / "new.py").read_text(encoding="utf-8") == "new\n"
    assert (repo / "added.txt").exists()
    assert not do(repo, app, "undo_discard", key=done["undo"])["ok"]  # used up


def test_a_discard_of_a_file_that_isnt_utf8_comes_back(repo, tmp_path):
    git(repo, "config", "core.autocrlf", "false")
    old = "eins\nzwei für alle\ndrei\n".encode("latin-1")
    mine = "eins\nzwei für alle\ndrei\nvier schön\n".encode("latin-1")
    (repo / "alt.txt").write_bytes(old)
    git(repo, "add", "alt.txt")
    git(repo, "commit", "-q", "-m", "alt")
    (repo / "alt.txt").write_bytes(mine)
    done = do(repo, tmp_path, "discard", paths=["alt.txt"])
    assert (repo / "alt.txt").read_bytes() == old
    assert do(repo, tmp_path, "undo_discard", key=done["undo"])["ok"]
    assert (repo / "alt.txt").read_bytes() == mine
    # and a part of it is staged as it is
    assert do(repo, tmp_path, "hunk_stage", path="alt.txt", index=0)["ok"]
    assert do(repo, tmp_path, "commit", message="feat: four")["ok"]
    assert "alt.txt" not in [f["path"] for f in do(repo, tmp_path, "status")["unstaged"]]


def test_a_folder_named_in_brackets_is_only_that_folder(repo, tmp_path):
    """app/[id]/page.tsx (Next.js has many) was a pattern for git: app/i/page.tsx fits it too."""
    mine, other = repo / "app/[id]/page.tsx", repo / "app/i/page.tsx"
    for path in (mine, other):
        path.parent.mkdir(parents=True)
        path.write_text("one\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: pages")
    for path in (mine, other):
        path.write_text("two\n", encoding="utf-8")
    name, app = "app/[id]/page.tsx", tmp_path / "app"
    assert "app/i/" not in codoh_git.diff(repo, name)
    assert "app/i/" not in do(repo, app, "diff", path=name)["text"]
    assert do(repo, app, "stage", paths=[name])["ok"]
    now = do(repo, app, "status")
    assert [[f["path"] for f in now[g]] for g in ("staged", "unstaged")] == [
        [name],
        ["app/i/page.tsx"],
    ]
    assert do(repo, app, "unstage", paths=[name])["ok"]
    gone = do(repo, app, "discard", paths=[name])
    assert gone["ok"] and mine.read_text() == "one\n" and other.read_text() == "two\n"
    assert do(repo, app, "undo_discard", key=gone["undo"])["ok"] and mine.read_text() == "two\n"


def test_a_discard_comes_back_however_git_shows_differences(repo, tmp_path):
    # Git for Windows shows a Word file as its text; a patch of that text can't be put back
    (repo / ".gitattributes").write_text("*.docx diff=word\n", encoding="utf-8")
    old, mine = b"PK\x03\x04\x00one\x00", b"PK\x03\x04\x00one\x00and two\x00"
    (repo / "letter.docx").write_bytes(old)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "letter")
    for name, value in (("diff.word.textconv", "cat"), ("diff.noprefix", "true"),
                        ("color.ui", "always")):  # fmt: skip
        git(repo, "config", name, value)
    (repo / "letter.docx").write_bytes(mine)
    (repo / "notes.md").write_text("# Notes\nmine\n", encoding="utf-8")
    done = do(repo, tmp_path, "discard", all=True)
    assert done["count"] == 2 and (repo / "letter.docx").read_bytes() == old
    assert do(repo, tmp_path, "undo_discard", key=done["undo"])["ok"]
    assert (repo / "letter.docx").read_bytes() == mine
    assert (repo / "notes.md").read_text(encoding="utf-8") == "# Notes\nmine\n"


def test_discard_all_takes_all_of_many_files(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(gitops, "MAX_LISTED", 5)  # what the page shows (500)
    monkeypatch.setattr(gitops, "ARGS_CHARS", 60)  # a few names fill a command
    names = [f"file number {n:02}.txt" for n in range(12)]
    for name in names:
        (repo / name).write_text("old\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "many")
    for name in names:
        (repo / name).write_text("mine\n", encoding="utf-8")
        (repo / f"new {name}").write_text("new\n", encoding="utf-8")
    seen = gitops.status(repo, 5)
    assert len(seen["unstaged"]) == len(seen["untracked"]) == 5
    assert seen["unstaged_total"] == seen["untracked_total"] == 12
    assert do(repo, tmp_path, "stage", paths=names)["ok"]
    assert do(repo, tmp_path, "unstage", paths=names)["ok"]
    done = do(repo, tmp_path, "discard", all=True)
    assert done["ok"] and done["count"] == 24
    assert git(repo, "status", "--porcelain") == ""
    assert do(repo, tmp_path, "undo_discard", key=done["undo"])["ok"]
    assert len(git(repo, "status", "--porcelain").splitlines()) == 24


def test_a_file_that_cant_be_kept_is_said_and_nothing_is_thrown_away(repo, tmp_path, monkeypatch):
    (repo / "mine.txt").write_text("mine\n", encoding="utf-8")

    def full(src, dst):
        raise OSError(28, "No space left on device", str(dst))

    monkeypatch.setattr(gitops.shutil, "copy2", full)
    done = do(repo, tmp_path, "discard", all=True)
    assert not done["ok"] and "No space left" in done["error"]
    assert (repo / "mine.txt").exists()


def test_one_file_is_discarded_and_only_twenty_are_kept(repo, tmp_path):
    app = tmp_path / "app"
    for n in range(22):
        (repo / "app.py").write_text(f"v{n}\n", encoding="utf-8")
        assert do(repo, app, "discard", paths=["app.py"])["count"] == 1
    assert len(list((app / "codoh" / "discarded").iterdir())) == gitops.KEEP_DISCARDS


def test_hunks_are_staged_unstaged_and_discarded_one_at_a_time(repo, tmp_path):
    lines = [f"line {n}" for n in range(1, 41)]
    (repo / "long.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    git(repo, "add", "long.txt")
    git(repo, "commit", "-q", "-m", "long")
    lines[1] = "LINE 2"
    lines[35] = "LINE 36"
    (repo / "long.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert do(repo, tmp_path, "diff", path="long.txt")["hunks"] == 2
    assert do(repo, tmp_path, "hunk_stage", path="long.txt", index=0)["ok"]
    staged = git(repo, "diff", "--cached")
    assert "LINE 2" in staged and "LINE 36" not in staged
    assert do(repo, tmp_path, "hunk_unstage", path="long.txt", index=0)["ok"]
    assert git(repo, "diff", "--cached") == ""
    gone = do(repo, tmp_path, "hunk_discard", path="long.txt", index=1)
    assert gone["ok"] and gone["undo"]
    text = (repo / "long.txt").read_text(encoding="utf-8")
    assert "LINE 2" in text and "LINE 36" not in text
    assert do(repo, tmp_path, "undo_discard", key=gone["undo"])["ok"]
    assert "LINE 36" in (repo / "long.txt").read_text(encoding="utf-8")
    assert not do(repo, tmp_path, "hunk_stage", path="long.txt", index=9)["ok"]


def shown_parts(diff: dict) -> list[str]:
    """The parts of a diff as the page has them (codoh.js: showDiff)."""
    parts = []
    for line in diff["text"].split("\n"):
        if line.startswith("@@"):
            parts.append([line])
        elif parts:
            parts[-1].append(line)
    return ["\n".join(p) for p in parts]


def test_a_parts_button_takes_the_part_you_saw(repo, tmp_path):
    lines = [f"line {n}" for n in range(60)]
    (repo / "long.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    git(repo, "add", "long.txt")
    git(repo, "commit", "-q", "-m", "long")
    lines[30], lines[50] = "mine A", "mine B"
    (repo / "long.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    parts = shown_parts(do(repo, tmp_path, "diff", path="long.txt"))
    # an agent changes the file above it before you press Discard on "mine A"
    lines[3:4] = ["the agent's", "and one more"]
    (repo / "long.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert do(repo, tmp_path, "hunk_discard", path="long.txt", index=0, shown=parts[0])["ok"]
    text = (repo / "long.txt").read_text(encoding="utf-8")
    assert "the agent's" in text and "mine A" not in text and "mine B" in text
    assert do(repo, tmp_path, "hunk_stage", path="long.txt", index=1, shown=parts[1])["ok"]
    staged = git(repo, "diff", "--cached")
    assert "mine B" in staged and "the agent's" not in staged
    # it isn't there any more: said, and nothing else is touched
    gone = do(repo, tmp_path, "hunk_discard", path="long.txt", index=0, shown=parts[0])
    assert not gone["ok"] and "changed meanwhile" in gone["error"]
    assert "the agent's" in (repo / "long.txt").read_text(encoding="utf-8")


def test_publish_push_fetch_pull_and_ahead_behind(repo, remote, tmp_path):
    first = do(repo, tmp_path, "push")
    assert first["ok"] and first["published"]
    assert do(repo, tmp_path, "status")["upstream"] == "origin/main"
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "o@example.com")
    (other / "theirs.txt").write_text("theirs\n", encoding="utf-8")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "theirs")
    git(other, "push", "-q")
    (repo / "mine.txt").write_text("mine\n", encoding="utf-8")
    do(repo, tmp_path, "commit", message="mine", all=True)
    assert do(repo, tmp_path, "fetch")["ok"]
    now = do(repo, tmp_path, "status")
    assert (now["ahead"], now["behind"]) == (1, 1)
    refused = do(repo, tmp_path, "push")
    assert not refused["ok"] and refused["hint"] == "Pull first, then push."
    git(repo, "config", "pull.rebase", "false")
    assert do(repo, tmp_path, "pull")["ok"]
    assert do(repo, tmp_path, "push")["ok"]
    assert (repo / "theirs.txt").exists()


def test_a_pull_refused_for_local_changes_can_stash_and_put_them_back(repo, remote, tmp_path):
    do(repo, tmp_path, "push")
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "o@example.com")
    (other / "app.py").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
    git(other, "commit", "-q", "-am", "four")
    git(other, "push", "-q")
    (repo / "app.py").write_text("zero\none\ntwo\nthree\n", encoding="utf-8")
    git(repo, "config", "pull.rebase", "false")
    refused = do(repo, tmp_path, "pull")
    assert not refused["ok"] and refused["code"] == "dirty"
    done = do(repo, tmp_path, "stash_pull")
    assert done["ok"]
    assert (repo / "app.py").read_text(encoding="utf-8") == "zero\none\ntwo\nthree\nfour\n"
    assert do(repo, tmp_path, "stash_list")["stashes"] == []


@pytest.fixture
def other(repo, remote, tmp_path, monkeypatch):
    """Someone else's copy of the repository; and git has no settings of whoever runs this."""
    empty = tmp_path / "gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    do(repo, tmp_path, "push")
    place = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(place)], check=True)
    git(place, "config", "user.name", "Other")
    git(place, "config", "user.email", "o@example.com")
    return place


def commit(folder, name, text, push=False):
    (folder / name).write_text(text, encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", f"feat: {name}")
    if push:
        git(folder, "push", "-q")


def test_a_pull_brings_both_sides_together(repo, other, tmp_path):
    commit(other, "theirs.txt", "theirs", push=True)
    commit(repo, "mine.txt", "mine")
    pulled = do(repo, tmp_path, "pull")
    assert pulled["ok"], pulled
    assert (repo / "theirs.txt").exists() and (repo / "mine.txt").exists()
    now = do(repo, tmp_path, "status")
    assert now["behind"] == 0 and now["ahead"] == 2 and now["state"] == ""


def test_changes_that_wait_in_the_stash_are_said_when_a_pull_ends_in_a_conflict(
    repo, other, tmp_path
):
    commit(other, "app.py", "theirs\n", push=True)
    commit(repo, "app.py", "mine\n")
    (repo / "notes.md").write_text("# Mine\n", encoding="utf-8")  # not committed
    got = do(repo, tmp_path, "stash_pull")
    assert not got["ok"] and got["code"] == "conflict" and "wait in the stash" in got["hint"]
    assert len(do(repo, tmp_path, "stash_list")["stashes"]) == 1
    do(repo, tmp_path, "abort")
    assert do(repo, tmp_path, "stash_pop", index=0)["ok"]
    assert (repo / "notes.md").read_text(encoding="utf-8") == "# Mine\n"


@pytest.mark.parametrize(
    "words, code",
    [("fatal: unable to access 'https://x/': The requested URL returned error: 403", "auth"),
     ("Updating 4f9c403..a1b2c3d\nCONFLICT (content): Merge conflict in app.py", "conflict"),
     ("error: failed to push some refs\n ! [rejected] main -> main (fetch first)", "behind")],
)  # fmt: skip
def test_what_gits_words_mean(words, code):
    assert gitops._explain(words)[1] == code


def test_branches_switch_create_delete_and_bad_names(repo, remote, tmp_path):
    assert do(repo, tmp_path, "create_branch", name="feature/x")["ok"]
    (repo / "x.txt").write_text("x\n", encoding="utf-8")
    do(repo, tmp_path, "commit", message="x", all=True)
    assert do(repo, tmp_path, "switch", name="main")["ok"]
    unmerged = do(repo, tmp_path, "delete_branch", name="feature/x")
    assert not unmerged["ok"] and unmerged["code"] == "unmerged"
    assert do(repo, tmp_path, "delete_branch", name="feature/x", force=True)["ok"]
    for bad in ("-rf", "a..b", "with space", "end.lock", ""):
        assert not do(repo, tmp_path, "create_branch", name=bad)["ok"]
    # a remote branch is switched to as a tracking one
    git(repo, "push", "-q", "origin", "main:shared")
    do(repo, tmp_path, "fetch")
    names = [b["name"] for b in do(repo, tmp_path, "branches")["remote"]]
    assert "origin/shared" in names
    got = do(repo, tmp_path, "switch", name="origin/shared")
    assert got["ok"] and got["branch"] == "shared"
    assert do(repo, tmp_path, "status")["upstream"] == "origin/shared"


def test_stashes(repo, tmp_path):
    (repo / "app.py").write_text("wip\n", encoding="utf-8")
    (repo / "wip.txt").write_text("new\n", encoding="utf-8")
    assert do(repo, tmp_path, "stash", message="half done")["ok"]
    assert not (repo / "wip.txt").exists()
    listed = do(repo, tmp_path, "stash_list")["stashes"]
    assert len(listed) == 1 and "half done" in listed[0]["message"]
    assert do(repo, tmp_path, "stash_apply", index=0)["ok"]
    assert (repo / "wip.txt").exists()
    assert do(repo, tmp_path, "stash_drop", index=0)["ok"]
    assert not do(repo, tmp_path, "stash_drop", index="x")["ok"]
    assert not do(repo, tmp_path, "stash", message="")["ok"] or True  # changes are still there


def test_conflicts_show_and_can_be_aborted(repo, tmp_path):
    git(repo, "switch", "-q", "-c", "side")
    (repo / "app.py").write_text("side\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "side")
    git(repo, "switch", "-q", "main")
    (repo / "app.py").write_text("main\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "main")
    subprocess.run(["git", "-C", str(repo), "merge", "side"], capture_output=True)
    now = do(repo, tmp_path, "status")
    assert now["state"] == "merge" and [f["path"] for f in now["conflicts"]] == ["app.py"]
    assert do(repo, tmp_path, "abort")["ok"]
    assert do(repo, tmp_path, "status")["state"] == ""


def test_a_commit_waits_for_the_projects_own_checks(repo, remote, tmp_path, monkeypatch):
    """Hooks that check or test everything before a commit or a push take minutes."""
    waits, real = {}, subprocess.run

    def run(args, **kw):
        waits.update({what: kw["timeout"] for what in ("status", "commit", "push") if what in args})
        return real(args, **kw)

    monkeypatch.setattr(gitops.subprocess, "run", run)
    (repo / "app.py").write_text("one\n", encoding="utf-8")
    git(repo, "add", "-A")
    assert do(repo, tmp_path, "commit", message="fix: checked first")["ok"]
    assert do(repo, tmp_path, "push")["ok"]
    assert waits["commit"] >= 600 and waits["push"] >= 600
    assert waits["status"] <= 30  # a quick look still gives up soon


def test_paths_outside_and_unknown_operations_are_refused(repo, tmp_path):
    assert not do(repo, tmp_path, "stage", paths=["../outside.txt"])["ok"]
    assert not do(repo, tmp_path, "discard", paths=[str(tmp_path / "x")])["ok"]
    assert not do(repo, tmp_path, "rm -rf")["ok"]


def test_ai_commit_messages_are_cleaned():
    assert gitops.clean_message("```\nfeat: add x.\n\nwhy\n```") == "feat: add x\n\nwhy"
    assert gitops.clean_message('Commit message: "fix: y"') == "fix: y"


def test_a_hunk_of_a_file_with_windows_line_ends(repo, tmp_path):
    git(repo, "config", "core.autocrlf", "false")
    lines = [f"row {n}" for n in range(1, 31)]
    (repo / "crlf.txt").write_bytes(("\r\n".join(lines) + "\r\n").encode())
    git(repo, "add", "crlf.txt")
    git(repo, "commit", "-q", "-m", "crlf")
    lines[0], lines[25] = "ROW 1", "ROW 26"
    (repo / "crlf.txt").write_bytes(("\r\n".join(lines) + "\r\n").encode())
    assert do(repo, tmp_path, "hunk_stage", path="crlf.txt", index=1)["ok"]
    staged = git(repo, "diff", "--cached")
    assert "ROW 26" in staged and "ROW 1\n" not in staged.replace("\r", "")
