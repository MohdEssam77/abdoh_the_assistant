"""Corrections to the fixes of 0.27.0, each with what it broke."""

from __future__ import annotations

import urllib.request
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from abdoh import recall
from abdoh.claude import work
from abdoh.routines import RoutinesStore, RoutineState
from abdoh_core.ai.agents import acp, codex
from abdoh_core.mcp import auth
from abdoh_core.webview_util import LocalAssetServer
from codoh.engine import parcel


def test_web_preview_and_pdfs_may_be_framed(tmp_path):
    (tmp_path / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    with LocalAssetServer(tmp_path) as server:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.port}/index.html") as answer:
            policy = answer.headers["Content-Security-Policy"]
    frames = next(p for p in policy.split(";") if p.strip().startswith("frame-src")).split()
    assert {"'self'", "http:", "https:", "data:", "blob:"} <= set(frames)
    assert "object-src 'none'" in policy


def test_codex_change_names_every_file_and_where_one_moves_to():
    changes = [
        {"path": "C:/in/a.py", "kind": {"type": "update", "move_path": "C:/out/a.py"}},
        {"path": "C:/in/b.py", "kind": {"type": "add"}},
    ]
    assert codex.change_paths(changes) == ["C:/in/a.py", "C:/out/a.py", "C:/in/b.py"]


def test_acp_edit_outside_the_folders_is_refused_wherever_it_stands(tmp_path):
    inside, outside = tmp_path / "in", tmp_path / "out"
    inside.mkdir()
    outside.mkdir()
    diff = {"type": "diff", "oldText": "a", "newText": "b"}
    call = {
        "kind": "edit",
        "content": [
            {**diff, "path": str(inside / "a.py")},
            {**diff, "path": str(outside / "b.py")},
        ],
    }
    tool, data = acp.tool_of(call, inside)
    claude = SimpleNamespace(
        allow_web=False, allow_files=True, allow_commands=False, folders=[str(inside)]
    )
    assert data["paths"] == [str(inside / "a.py"), str(outside / "b.py")]
    assert not work.allowed(SimpleNamespace(claude=claude), tool, data, inside)
    call["content"].pop()
    tool, data = acp.tool_of(call, inside)
    assert "paths" not in data
    assert work.allowed(SimpleNamespace(claude=claude), tool, data, inside)


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:org/repo.git",
        "me@gitea.home:org/repo",
        "github-work:org/repo.git",
        "ssh://me@host:2222/repo",
        "https://github.com/org/repo",
    ],
)
def test_every_usual_address_of_a_project_is_kept(url):
    assert parcel._safe_origin(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "ext::sh -c calc",
        "fd::7",
        "file:///C:/x",
        "--upload-pack=x",
        "host:-oProxyCommand=calc",
        "ssh://-oProxyCommand=calc/x",
        "\\\\evil\\share",
        "//evil/share",
        "C:\\not\\there",
    ],
)
def test_an_address_that_could_run_something_is_dropped(url):
    assert parcel._safe_origin(url) == ""


@pytest.mark.parametrize(
    "host", ["nas", "nas.lan", "box.home.arpa", "svc.internal", "100.101.1.2", "192.168.1.5", "::1"]
)
def test_a_computer_at_home_is_local(host):
    assert auth._is_local_host(host)


@pytest.mark.parametrize("host", ["example.com", "100.128.0.1", "8.8.8.8", ""])
def test_the_internet_is_not_local(host):
    assert not auth._is_local_host(host)


def test_a_summary_written_again_is_found(monkeypatch):
    day = date(2026, 12, 1)
    chats = SimpleNamespace()
    kept = [SimpleNamespace(at=datetime(2026, 12, 1, 9), you="hello", abdoh="hi")]
    old = [SimpleNamespace(day=day, headline="Gardening", text="tulips")]
    new = [SimpleNamespace(day=day, headline="Sailing", text="harbour")]
    monkeypatch.setattr(recall, "_of_day", lambda d: [(1, d.text)])
    monkeypatch.setattr(recall, "_of", lambda t: [(1, t.you)])
    monkeypatch.setattr(recall, "_REMINDED_CACHE", {})
    first = recall._reminded_searches(chats, date(2026, 12, 5), kept, old)
    assert recall._reminded_searches(chats, date(2026, 12, 5), kept, old) is first
    assert recall._reminded_searches(chats, date(2026, 12, 5), kept, new) is not first


def test_a_state_written_while_it_was_read_is_read_again(tmp_path, monkeypatch):
    from abdoh import routines

    store = RoutinesStore(tmp_path)
    store.save_state("r1", RoutineState())
    store._state_cache.clear()
    real, path = routines.read_saved, store.state_dir / "r1.json"

    def read(where: Path, *args):
        loaded = real(where, *args)
        path.write_text(path.read_text(encoding="utf-8") + "\n\n", encoding="utf-8")
        return loaded

    monkeypatch.setattr(routines, "read_saved", read)
    store.load_state("r1")
    assert store._state_cache["r1"][0] != store._state_sig(path)
