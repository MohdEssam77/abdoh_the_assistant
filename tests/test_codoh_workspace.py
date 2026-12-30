"""Tests for Codoh project file tree, file preview, short hyperlinks, and scroll fix
(Stories 220 & 221)."""

import locale
import sys
import time
from pathlib import Path

import pytest

from abdoh_core.ai.agents import cards
from codoh.engine import workspace

SRC = Path(__file__).resolve().parents[1] / "src" / "abdoh"


def test_list_dir_sorts_dirs_first_skips_ignored_and_marks_git_status(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print(1)\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "pkg.js").write_text("x", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / "README.md").write_text("# hi\n", encoding="utf-8")
    (tmp_path / "alpha.txt").write_text("a", encoding="utf-8")

    res = workspace.list_dir(tmp_path, "", statuses={"src/app.py": "changed"})
    assert res["ok"] is True
    names = [e["name"] for e in res["entries"]]
    assert names == ["src", "alpha.txt", "README.md"]
    assert res["entries"][0]["kind"] == "dir"
    assert res["entries"][0]["state"] == "changed"

    sub = workspace.list_dir(tmp_path, "src", statuses={"src/app.py": "changed"})
    assert sub["ok"] is True
    assert sub["entries"][0]["path"] == "src/app.py"
    assert sub["entries"][0]["state"] == "changed"


def test_workspace_rejects_path_traversal(tmp_path):
    outside = tmp_path.parent / "secret.txt"
    outside.write_text("nope", encoding="utf-8")
    proj = tmp_path / "proj"
    proj.mkdir()

    assert workspace.list_dir(proj, "..")["ok"] is False
    assert workspace.read_file_preview(proj, "../secret.txt")["ok"] is False
    assert workspace.read_file_preview(proj, str(outside))["ok"] is False
    assert workspace.open_in_editor(proj, "../secret.txt")["ok"] is False


def test_preview_counts_lines_as_git_does_and_reads_every_texts_letters(tmp_path):
    """file.c:3 in an answer opened line 2 of a file with a form feed (old C code has them)."""
    (tmp_path / "old.c").write_bytes(b"int a;\r\n\x0c\r\nint b;\r\n")
    page = workspace.read_file_preview(tmp_path, "old.c", line=3)
    assert page["lines"] == ["int a;", "\x0c", "int b;"] and page["focus"] == page["total"] == 3

    (tmp_path / "out.txt").write_bytes("Größe\r\n".encode("utf-16"))  # PowerShell's > file
    (tmp_path / "alt.md").write_bytes("Größe: 3 Räder".encode("cp1252"))
    assert workspace.read_file_preview(tmp_path, "out.txt")["lines"] == ["Größe"]
    assert workspace.read_document(tmp_path, "out.txt")["text"] == "Größe\n"
    if locale.getencoding() == "cp1252":
        assert workspace.read_file_preview(tmp_path, "alt.md")["lines"] == ["Größe: 3 Räder"]

    (tmp_path / "app.bin").write_bytes(b"MZ\0\0")
    (tmp_path / "empty.txt").write_bytes(b"")
    assert workspace.read_file_preview(tmp_path, "app.bin")["binary"]
    assert workspace.read_file_preview(tmp_path, "empty.txt")["total"] == 0


@pytest.mark.skipif(sys.platform != "win32", reason="VS Code's `code` is a batch file there")
def test_the_editor_opens_a_file_whatever_its_folder_is_called(tmp_path, monkeypatch):
    """cmd ends a command at an &: "C:\\R&D\\plan.txt" opened "C:\\R", and ran "D"."""
    apps, project, notes = (tmp_path / n for n in ("my apps", "R&D", "notes & more"))
    for folder in (apps, project, notes):
        folder.mkdir()
    (apps / "code.cmd").write_text('@>>"%~dp0said.txt" echo %*\n', encoding="ascii")
    monkeypatch.setenv("PATH", str(apps), prepend=";")
    (project / "plan.txt").write_text("x\n", encoding="utf-8")
    (notes / "idea.txt").write_text("x\n", encoding="utf-8")

    def said(*args, **kw) -> str:
        (apps / "said.txt").unlink(missing_ok=True)
        assert workspace.open_in_editor(project, *args, **kw) == {"ok": True, "editor": "VS Code"}
        for _ in range(200):
            if (apps / "said.txt").exists() and (text := (apps / "said.txt").read_text().strip()):
                return text
            time.sleep(0.05)
        return ""

    assert said("plan.txt", 3) == f'"--goto" "{project / "plan.txt"}:3"'
    assert said() == f'"{project}"'
    other = str(notes / "idea.txt")  # Preview shows it too (an agent's note in its own folder)
    assert said(other, outside=True) == f'"{other}"'
    assert not workspace.open_in_editor(project, other)["ok"]


def test_find_files_matches_case_insensitively_and_skips_ignored(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "Daemon.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_daemon.py").write_text("pass\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "daemon_ignored.py").write_text("pass\n", encoding="utf-8")

    found = workspace.find_files(tmp_path, "daemon")
    assert found["ok"] is True
    paths = [f["path"] for f in found["files"]]
    assert "src/Daemon.py" in paths
    assert "tests/test_daemon.py" in paths
    assert not any(".venv" in p for p in paths)


def test_read_file_preview_gives_the_whole_file_and_detects_binary(tmp_path, monkeypatch):
    """Preview shows the whole file, `focus` the line asked for (story 302)."""
    big = tmp_path / "big.py"
    big.write_text("\n".join(f"line_{i} = {i}" for i in range(1, 2001)), encoding="utf-8")

    preview = workspace.read_file_preview(tmp_path, "big.py", line=250)
    assert preview["ok"] is True
    assert preview["binary"] is False
    assert preview["lang"] == "py"
    assert preview["focus"] == 250
    assert (preview["start"], preview["end"], preview["total"]) == (1, 2000, 2000)
    assert len(preview["lines"]) == 2000
    assert preview["lines"][-1] == "line_2000 = 2000"
    assert preview["truncated"] is False

    # Only a file over the byte limit is cut
    monkeypatch.setattr(workspace, "MAX_PREVIEW_BYTES", 1000)
    cut = workspace.read_file_preview(tmp_path, "big.py")
    assert cut["truncated"] is True and 0 < len(cut["lines"]) < 2000

    binary = tmp_path / "img.bin"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
    bin_prev = workspace.read_file_preview(tmp_path, "img.bin")
    assert bin_prev["ok"] is True and bin_prev["binary"] is True


def test_cards_store_relative_path_and_line_number(tmp_path):
    target = tmp_path / "src" / "app.py"
    target.parent.mkdir(parents=True)
    target.write_text("a = 1\nb = 2\n", encoding="utf-8")

    read_card = cards.card("Read", {"file_path": str(target), "offset": 42}, tmp_path)
    assert read_card["path"] == "src/app.py"
    assert read_card["title"] == "src/app.py"
    assert read_card["line"] == 42

    edit_card = cards.card(
        "Edit", {"file_path": str(target), "old_string": "a", "new_string": "b"}, tmp_path
    )
    hunk = {
        "oldStart": 10,
        "oldLines": 1,
        "newStart": 12,
        "newLines": 1,
        "lines": ["-a", "+b"],
    }
    cards.finish(edit_card, True, result={"structuredPatch": [hunk]}, folder=tmp_path)
    assert edit_card["path"] == "src/app.py"
    assert edit_card["line"] == 12


def test_codoh_scroll_is_not_smooth_animated():
    css = (SRC.parent / "codoh" / "ui" / "web" / "codoh.css").read_text(encoding="utf-8")
    assert "scroll-behavior: smooth" not in css


def test_find_repos_and_subfolder_changes_in_non_git_parent(tmp_path):
    import shutil
    import subprocess

    import pytest

    from abdoh.config import Config
    from codoh.engine import git as codoh_git
    from codoh.engine.manager import Codoh

    if shutil.which("git") is None:
        pytest.skip("git not installed")

    def git_cmd(cwd, *args):
        subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
        )

    workspace_root = tmp_path / "multi-workspace"
    repo_a = workspace_root / "frontend"
    repo_b = workspace_root / "services" / "backend"
    non_git = workspace_root / "notes"
    repo_a.mkdir(parents=True)
    repo_b.mkdir(parents=True)
    non_git.mkdir(parents=True)
    (non_git / "todo.txt").write_text("hi\n", encoding="utf-8")

    for repo in (repo_a, repo_b):
        git_cmd(repo, "init")
        git_cmd(repo, "config", "user.email", "test@example.com")
        git_cmd(repo, "config", "user.name", "Test")

    (repo_a / "index.ts").write_text("console.log('a');\n", encoding="utf-8")
    git_cmd(repo_a, "add", ".")
    git_cmd(repo_a, "commit", "-m", "init a")

    (repo_b / "server.py").write_text("print('v1')\n", encoding="utf-8")
    git_cmd(repo_b, "add", ".")
    git_cmd(repo_b, "commit", "-m", "init b")
    (repo_b / "server.py").write_text("print('v2')\n", encoding="utf-8")

    repos = codoh_git.find_repos(workspace_root)
    assert [r["rel"] for r in repos] == ["frontend", "services/backend"]
    assert repos[0]["changed"] == 0
    assert repos[1]["changed"] == 1

    cfg = Config(app_dir=tmp_path / "app")
    codoh = Codoh(cfg)
    info = codoh.folder_info(str(workspace_root))
    assert info["ok"] is True
    assert info["git"]["repos"] == 2
    assert info["git"]["changed"] == 1
    # Each one's own number, for the page's list of them
    each = {r["rel"]: r["changed"] for r in info["git"]["each"]}
    assert each == {"frontend": 0, "services/backend": 1}

    # Default changes() auto-selects the subfolder repo with pending changes
    ch = codoh.changes(str(workspace_root))
    assert ch["ok"] is True
    assert ch["active_repo"] == "services/backend"
    assert len(ch["repos"]) == 2
    status = codoh.git_op(str(workspace_root), ch["active_repo"], "status")
    assert [f["path"] for f in status["unstaged"]] == ["server.py"]

    d = codoh.diff(str(workspace_root), "server.py", repo="services/backend")
    assert d["ok"] is True and "+print('v2')" in d["diff"]

    # Explicit clean sub-repo selection works too
    ch_a = codoh.changes(str(workspace_root), repo="frontend")
    assert ch_a["ok"] is True and ch_a["active_repo"] == "frontend"
    assert not codoh.git_op(str(workspace_root), "frontend", "status")["unstaged"]

    # Path traversal in repo parameter is strictly rejected
    bad = codoh.changes(str(workspace_root), repo="../outside")
    assert bad["ok"] is False
    bad_diff = codoh.diff(str(workspace_root), "server.py", repo="../outside")
    assert bad_diff["ok"] is False


def test_settings_cards_have_icons():
    import re

    app_js = (SRC / "ui" / "web" / "app.js").read_text(encoding="utf-8")
    settings_js = (SRC / "ui" / "web" / "settings.js").read_text(encoding="utf-8")
    paths_block = app_js.split("const PATHS = {", 1)[1].split("};", 1)[0]
    defined_icons = set(re.findall(r"^\s*([a-z0-9_]+)\s*:", paths_block, re.M))
    card_icons_block = settings_js.split("const CARD_ICONS = {", 1)[1].split("};", 1)[0]
    used_icons = set(re.findall(r":\s*\"([a-z0-9_]+)\"", card_icons_block))
    used_icons.add("wrench")
    assert used_icons <= defined_icons
