"""The files panel follows the disk: cheap stamps say when a folder in the tree or the
previewed file changed outside Codoh (a file deleted in Explorer, one saved in an editor)."""

from __future__ import annotations

import os
from pathlib import Path

from codoh.engine import workspace
from tests.codoh._helpers import World, codoh_world  # noqa: F401

CODOH_JS = Path(__file__).resolve().parents[2] / "src" / "codoh" / "ui" / "web" / "codoh.js"


def _stamp(folder: Path, rel: str = "") -> str:
    return workspace.stamps(folder, [rel])["dirs"][rel]


def test_a_folders_stamp_changes_when_a_file_is_added_deleted_renamed_or_saved(tmp_path: Path):
    (tmp_path / "a.txt").write_text("one", encoding="utf-8")
    (tmp_path / "b.txt").write_text("two", encoding="utf-8")
    first = _stamp(tmp_path)
    assert first and _stamp(tmp_path) == first  # nothing changed: the same

    (tmp_path / "b.txt").unlink()  # deleted in Explorer
    deleted = _stamp(tmp_path)
    assert deleted != first

    (tmp_path / "a.txt").rename(tmp_path / "c.txt")
    renamed = _stamp(tmp_path)
    assert renamed != deleted

    (tmp_path / "c.txt").write_text("one, longer", encoding="utf-8")  # saved in an editor
    assert _stamp(tmp_path) != renamed


def test_a_save_with_the_same_size_still_changes_the_stamp(tmp_path: Path):
    f = tmp_path / "a.txt"
    f.write_text("one", encoding="utf-8")
    before = _stamp(tmp_path)
    f.write_text("two", encoding="utf-8")
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert _stamp(tmp_path) != before


def test_ignored_folders_and_whats_inside_subfolders_leave_the_stamp(tmp_path: Path):
    (tmp_path / "src").mkdir()
    before = _stamp(tmp_path)
    (tmp_path / "node_modules").mkdir()  # not in the tree
    (tmp_path / "src" / "app.py").write_text("x", encoding="utf-8")  # the src folder's own stamp
    assert _stamp(tmp_path) == before
    assert _stamp(tmp_path, "src") != ""


def test_a_folder_that_is_gone_or_outside_has_no_stamp(tmp_path: Path):
    proj = tmp_path / "proj"
    (proj / "src").mkdir(parents=True)
    found = workspace.stamps(proj, ["", "src", "gone", ".."])
    assert found["ok"] is True
    assert found["dirs"][""] and found["dirs"]["src"]
    assert found["dirs"]["gone"] == "" and found["dirs"][".."] == ""
    assert workspace.stamps(tmp_path / "nope", [""])["ok"] is False


def test_the_previewed_files_stamp_follows_saves_and_deletes(tmp_path: Path):
    f = tmp_path / "notes.md"
    f.write_text("# hi", encoding="utf-8")
    first = workspace.stamps(tmp_path, [], "notes.md")["file"]
    assert first
    f.write_text("# hi there", encoding="utf-8")
    saved = workspace.stamps(tmp_path, [], "notes.md")["file"]
    assert saved and saved != first
    f.unlink()
    assert workspace.stamps(tmp_path, [], "notes.md")["file"] == ""
    assert workspace.stamps(tmp_path, [], "../outside.txt")["file"] == ""


def test_the_tree_reloads_several_folders_at_once(world: World):
    (world.project / "src").mkdir(exist_ok=True)
    (world.project / "src" / "app.py").write_text("x", encoding="utf-8")
    (world.project / "old.txt").write_text("x", encoding="utf-8")
    folder = str(world.project)

    found = world.codoh.tree_many(folder, ["", "src", "gone"])
    assert found["ok"] is True
    top = [e["name"] for e in found["dirs"][""]["entries"]]
    assert "src" in top and "old.txt" in top
    assert [e["name"] for e in found["dirs"]["src"]["entries"]] == ["app.py"]
    assert found["dirs"]["gone"]["ok"] is False  # an open folder deleted outside: it closes

    (world.project / "old.txt").unlink()
    again = world.codoh.tree_many(folder, [""])
    assert "old.txt" not in [e["name"] for e in again["dirs"][""]["entries"]]
    assert world.codoh.tree_stamps(folder, [""])["ok"] is True


def test_the_page_checks_the_disk_while_the_files_panel_shows():
    js = CODOH_JS.read_text(encoding="utf-8")
    assert 'call("codoh_tree_stamps"' in js and 'call("codoh_tree_many"' in js
    assert 'window.addEventListener("focus"' in js  # back from Explorer: at once
    # a refresh keeps the open folders (it used to reload only the top), and every tab has one
    files = 'if (tab === "files") await (C.treeFilter.trim() ? loadTreeSearch() : reloadTree());'
    assert files in js
    assert 'else if (tab === "history") await reloadHistory();' in js


def test_the_computers_preview_opens_a_file_outside_the_project_marked_as_outside(world: World):
    note = world.project.parent / "elsewhere" / "plan.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("# The plan\nstep one\n", encoding="utf-8")
    folder = str(world.project)

    shown = world.codoh.read_file(folder, str(note), outside=True)
    assert shown["ok"] and shown["external"] is True and shown["path"] == str(note.resolve())
    assert shown["lines"][0] == "# The plan"
    assert world.codoh.read_document(folder, str(note), outside=True)["external"] is True
    assert world.codoh.tree_stamps(folder, [], str(note), outside=True)["file"]

    # the phone (and anything without `outside`) still stays in the project; nor a relative escape
    assert world.codoh.read_file(folder, str(note))["ok"] is False
    assert world.codoh.read_file(folder, "../elsewhere/plan.md", outside=True)["ok"] is False
    inside = (
        world.codoh.read_file(folder, "README.md", outside=True)
        if (world.project / "README.md").exists()
        else {"external": False}
    )
    assert inside.get("external") is not True
