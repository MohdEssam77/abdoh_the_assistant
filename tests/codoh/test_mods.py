"""Changing Codoh by asking: the user's mods (ABDOH_EPIC_25.md, stories 325 and 326)."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from abdoh_core.web import SHARED_WEB_DIR
from abdoh_core.webview_util import LocalAssetServer
from codoh.config import CodohConfig
from codoh.mods import CALLS, CANT, Mods
from codoh.ui.api import CodohApi, CodohUiState
from codoh.ui.app import WEB_DIR
from codoh.voice_service import CodohVoiceService
from tests.codoh.test_custom_themes import FakeManager, FakePhone


def make_mod(folder: Path, mod_id: str, js: str = "", css: str = "", **info) -> Path:
    path = folder / "mods" / mod_id
    path.mkdir(parents=True)
    (path / "mod.json").write_text(json.dumps({"name": mod_id.title(), **info}), "utf-8")
    if js:
        (path / "mod.js").write_text(js, "utf-8")
    if css:
        (path / "mod.css").write_text(css, "utf-8")
    return path


def test_the_list_on_off_rename_delete(tmp_path: Path):
    make_mod(tmp_path, "hide-run", css="#cx-chip-run{display:none}", about="No Run chip")
    make_mod(tmp_path, "fork", js="CodohMods.toast('x')", on=False)
    make_mod(tmp_path, "empty")  # neither css nor js: not a mod
    (tmp_path / "mods" / ".reference").mkdir()
    mods = Mods(tmp_path)

    listed = {m["id"]: m for m in mods.all()}
    assert set(listed) == {"fork", "hide-run"}
    assert listed["hide-run"]["on"] and listed["hide-run"]["css"] and not listed["hide-run"]["js"]
    assert listed["fork"]["on"] is False and listed["hide-run"]["about"] == "No Run chip"

    assert mods.set_on("fork", True) and {m["id"] for m in mods.all() if m["on"]} == {
        "fork",
        "hide-run",
    }
    assert mods.rename("fork", "  A   Fork button ") and mods.all()[0]["name"] == "A Fork button"
    assert not mods.rename("fork", "   ")
    assert mods.all_off() == 2 and not any(m["on"] for m in mods.all())
    assert mods.delete("fork") and [m["id"] for m in mods.all()] == ["hide-run"]


def test_a_file_that_goes_while_the_mods_are_listed(tmp_path: Path, monkeypatch):
    """An agent writes a mod: its temporary file is there one moment and gone the next. Before:
    the list ended with an error, and every mod was off until the next look."""
    path = make_mod(tmp_path, "fork", js="CodohMods.toast('x')")
    (path / "mod.js.tmp").write_text("x", "utf-8")
    there = Path.is_file

    def is_file(self, **kw) -> bool:
        found = there(self, **kw)
        if self.suffix == ".tmp":
            self.unlink(missing_ok=True)
        return found

    monkeypatch.setattr(Path, "is_file", is_file)
    assert [m["id"] for m in Mods(tmp_path).all()] == ["fork"]
    before = Mods(tmp_path).all()[0]["stamp"]
    os.utime(path / "mod.js", (2_000_000_000, 2_000_000_000))
    assert int(Mods(tmp_path).all()[0]["stamp"]) > int(before) > 0


@pytest.mark.parametrize("bad", ["", "..", "../x", ".reference", "a/b", "a\\b", "nope"])
def test_a_bad_or_missing_id_touches_nothing(tmp_path: Path, bad: str):
    make_mod(tmp_path, "keep", css="a{}")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "mod.json").write_text("{}", "utf-8")
    mods = Mods(tmp_path)
    assert not mods.delete(bad) and not mods.set_on(bad, False)
    assert (tmp_path / "outside").is_dir() and [m["id"] for m in mods.all()] == ["keep"]


def test_prepare_makes_the_folder_ready_for_a_customize_chat(tmp_path: Path):
    mods = Mods(tmp_path)
    folder = mods.prepare("1.0.0", WEB_DIR, SHARED_WEB_DIR)

    readme = (folder / "README.md").read_text("utf-8")
    assert '{"name": "...", "about": "...", "on": true}' in readme
    assert all(name in readme for name in CALLS)
    reference = folder / ".reference"
    assert (reference / "VERSION").read_text("utf-8") == "1.0.0"
    assert (reference / "codoh.js").is_file() and (reference / "features.json").is_file()
    assert (folder / ".gitignore").read_text("utf-8").strip() == ".reference/"
    if shutil.which("git"):
        assert (folder / ".git").is_dir()

    (reference / "codoh.js").write_text("old", "utf-8")
    mods.prepare("1.0.0", WEB_DIR, SHARED_WEB_DIR)  # same version: left alone
    assert (reference / "codoh.js").read_text("utf-8") == "old"
    mods.prepare("1.1.0", WEB_DIR, SHARED_WEB_DIR)  # an update: copied again
    assert (reference / "codoh.js").read_text("utf-8") != "old"


def test_the_brief_says_what_a_mod_cant_do():
    brief = Mods.brief("  hide   the Run chip {please} ")
    assert brief.endswith("What the user wants: hide the Run chip {please}")
    assert CANT in brief and "README.md" in brief


def test_mods_are_served_from_their_folder_and_nothing_else(tmp_path: Path):
    make_mod(tmp_path, "good", js="x", css="y")
    (tmp_path / "secret.txt").write_text("no", "utf-8")
    server = LocalAssetServer(WEB_DIR, SHARED_WEB_DIR, mounts={"mods": tmp_path / "mods"})
    assert server.resolve_asset("/mods/good/mod.js") == tmp_path / "mods" / "good" / "mod.js"
    assert server.resolve_asset("/mods/good/mod.css") is not None
    assert server.resolve_asset("/mods/../secret.txt") is None
    assert server.resolve_asset("/mods/good/../../secret.txt") is None
    assert server.resolve_asset("/mods/") is None
    assert server.resolve_asset("/codoh.js") is not None  # the page itself is unchanged


def api_for(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path)
    manager = FakeManager()
    return CodohApi(cfg, manager, CodohVoiceService(cfg), state=CodohUiState(),
                    phone_server=FakePhone()), manager  # fmt: skip


def test_customize_starts_a_chat_in_the_mods_folder_with_the_brief(tmp_path: Path):
    api, manager = api_for(tmp_path)

    assert api.codoh_customize("   ")["ok"] is False and manager.chats == []
    r = api.codoh_customize("Hide the Run chip")
    assert r["ok"] and r["chat"] == "c1"
    assert Path(manager.chats[0]) == tmp_path / "mods"
    assert manager.titles["c1"] == "Customize: Hide the Run chip"
    assert manager.sent[0][0] == "c1" and CANT in manager.sent[0][1]
    assert manager.sent[0][1].endswith("What the user wants: Hide the Run chip")

    again = api.codoh_customize("now rename Terminal", chat_id="c1")  # the same chat goes on
    assert again["chat"] == "c1" and manager.sent[-1] == ("c1", "now rename Terminal")
    assert len(manager.chats) == 1


def test_the_page_calls_for_the_list(tmp_path: Path):
    api, _ = api_for(tmp_path)
    make_mod(tmp_path, "one", css="a{}")
    listed = api.codoh_mods()
    assert [m["id"] for m in listed["mods"]] == ["one"] and listed["calls"] == list(CALLS)
    assert Path(listed["folder"]) == tmp_path / "mods"
    assert api.codoh_mod_set("one", False)["ok"] and not api.codoh_mods()["mods"][0]["on"]
    assert api.codoh_mod_rename("one", "First")["ok"]
    assert api.codoh_mods_all_off() == {"ok": True, "off": 0}
    assert api.codoh_mod_delete("one")["ok"] and api.codoh_mods()["mods"] == []


def test_every_feature_name_points_at_something_on_the_page():
    features = json.loads((WEB_DIR / "features.json").read_text("utf-8"))
    page = (WEB_DIR / "codoh.js").read_text("utf-8")
    ids = set(re.findall(r'id: "([\w-]+)"', page))
    menus = set(re.findall(r'C\.nextMenu = "(\w+)"', page))
    for name, feature in features.items():
        selector = feature["selector"]
        assert feature["about"], name
        for found in re.findall(r"#([\w-]+)", selector):
            assert found in ids, f"{name}: #{found} isn't on Codoh's page"
        for found in re.findall(r'data-menu="(\w+)"', selector):
            assert found in menus, f"{name}: there's no {found} menu"


def test_mods_never_load_on_the_phone():
    phone = Path(WEB_DIR).parent.parent / "phone" / "web"
    assert not any("mods.js" in p.read_text("utf-8") for p in phone.glob("*.html"))
