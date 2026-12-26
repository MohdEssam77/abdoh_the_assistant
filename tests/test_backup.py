"""Settings in one file, and back again (abdoh_core/backup.py, abdoh/backup.py, codoh/backup.py)."""

import json
import zipfile
from dataclasses import fields
from datetime import datetime, timedelta

import pytest
import yaml

from abdoh import backup as abdohs
from abdoh.config import ClaudeConfig, Config, load_config
from abdoh.routines import RoutinesStore
from abdoh.settings import save_settings
from abdoh.shortcuts import book as abdohs_book
from abdoh_core.backup import BackupDesk, looks_secret
from abdoh_core.layout import LayoutStore
from abdoh_core.undo import Undos
from codoh import backup as codohs
from codoh import custom_themes
from codoh.config import CodohConfig, save_config
from codoh.engine.prompts import SavedPrompts
from codoh.shortcuts import book as codohs_book

KEY = "sk-ant-secret-value-1234567890"
COMMANDS = [
    {"name": "Morning", "triggers": ["good morning"], "actions": [{"say": "Hi"}]},
    {"name": "Desk", "triggers": ["desk"], "actions": [{"open_app": "notepad"}]},
    {"name": "Router", "triggers": ["router"], "actions": [{"say": "password: hunter22"}]},
    {"name": "Key", "triggers": ["my key"], "actions": [{"say": f"It is {KEY}"}]},
]
MODES = [{"name": "Work", "settings": {"dark_mode": True}, "actions": [{"open_app": "code"}]}]
ROLES = [{"name": "Teacher", "instructions": "Explain it."}]


class Abdoh:
    def __init__(self, folder):
        folder.mkdir()
        self.dir, self.time = folder, datetime(2026, 12, 25, 10, 0)
        self.routines = RoutinesStore(folder)
        self.cfg = load_config(folder)
        (folder / "commands.yaml").write_text("[]", encoding="utf-8")  # not the examples
        self.book = abdohs_book(self.cfg)
        self.desk = BackupDesk(
            "Abdoh", "1.0", folder,
            lambda: abdohs.parts(folder, self.book, lambda: self.routines), Undos(),
            now=self.now,
        )  # fmt: skip

    def now(self):
        self.time += timedelta(seconds=1)
        return self.time

    def fill(self):
        (self.dir / ".env").write_text(f"ANTHROPIC_API_KEY={KEY}\n", encoding="utf-8")
        for name, items in (("commands", COMMANDS), ("modes", MODES), ("roles", ROLES)):
            (self.dir / f"{name}.yaml").write_text(yaml.safe_dump(items), encoding="utf-8")
        save_settings(self.dir, {"tts_rate": 200, "allow_run": True, "claude": {
            "folders": ["C:\\Private"], "instructions": "Be brief."}})  # fmt: skip
        LayoutStore.of(self.dir).save("sidebar", {"order": ["home", "modes"]})
        LayoutStore.of(self.dir).save("list.lamps", {"order": ["AA:BB"]})
        self.book.set("customize", "ctrl+j")
        self.book.set("talk", "ctrl+alt+j")
        self.routines.add("look for news", "daily 08:00", name="News")
        self.routines.add("mail my team", "weekdays 09:00", name="Team", kind="task", may=["mail"])
        memory = [{"text": "I like tea", "kind": "fact", "added": "2026-12-01"}]
        (self.dir / "memory.yaml").write_text(yaml.safe_dump(memory), encoding="utf-8")
        return self

    def read(self, part):
        return next(p.read() for p in self.desk.parts() if p.id == part)

    def files(self):
        return {p.name: p.read_bytes() for p in self.dir.iterdir() if p.is_file()}


@pytest.fixture
def full(tmp_path, monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "MUNSIT_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return Abdoh(tmp_path / "full").fill()


@pytest.fixture
def empty(tmp_path, full):
    return Abdoh(tmp_path / "empty")


ALL = ["settings", "trust", "commands", "modes", "roles", "layout", "shortcuts", "routines",
       "memory"]  # fmt: skip


def everything(path):
    with zipfile.ZipFile(path) as box:
        return {n: box.read(n).decode() for n in box.namelist()}


@pytest.mark.parametrize("text", [
    "password: hunter22", "das Passwort ist geheim1", "--token abc123", "sk-proj-abcdefghijklmnop",
    "https://me:geheim@example.com/x", "https://x.org/a?api_key=123abc", "Bearer abcdefghijkl123",
    "aB3dE5fG7hI9jK1lM3nO5pQ7r", {"say": "the PIN is 4711"},
])  # fmt: skip
def test_what_looks_like_a_password(text):
    assert looks_secret(text)


@pytest.mark.parametrize("text", [
    "Open the password manager", "https://youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9",
    "C:\\Users\\me\\Documents\\VeryLongFolderName2026Reports\\file.txt", "good morning", "pin it",
    "a token of love", {"open_url": "https://example.com/monkey=banana"},
])  # fmt: skip
def test_what_doesnt(text):
    assert not looks_secret(text)


def test_no_key_and_no_folder_of_this_pc_is_ever_in_it(full, tmp_path):
    offer = {p["id"]: p for p in full.desk.offer()}
    assert list(offer) == ALL
    assert offer["commands"]["secrets"] == ["Router"]  # Key isn't even offered
    assert not offer["memory"]["ticked"] and offer["memory"]["note"]
    path = tmp_path / "all.zip"
    assert full.desk.save(path, ALL, ["commands/Router", "commands/Key"])["ok"]
    texts = everything(path)
    for value in [KEY, "C:\\\\Private", "AA:BB"]:
        assert not any(value in text for text in texts.values())
    assert "hunter22" in texts["commands.json"]
    assert full.desk.save(path, ALL)["ok"]
    assert "hunter22" not in everything(path)["commands.json"]


def test_every_setting_has_a_place():
    for config, mod in (({f.name for f in fields(Config)} |
                         {f"claude.{f.name}" for f in fields(ClaudeConfig)}, abdohs),
                        ({f.name for f in fields(CodohConfig)}, codohs)):  # fmt: skip
        lists = [*mod.SETTINGS, *mod.TRUST, *mod.STAYS]
        assert len(lists) == len(set(lists))
        assert set(lists) == config  # a new setting: decide whether a backup has it


def test_trust_is_what_abdoh_itself_asks_about():
    from abdoh.self_settings import TRUSTED

    assert not set(abdohs.SETTINGS) & TRUSTED


def test_an_empty_abdoh_becomes_the_same(full, empty, tmp_path):
    path = tmp_path / "b.zip"
    full.desk.save(path, ALL)
    seen = empty.desk.look(path)
    rows = {p["id"]: p for p in seen["parts"]}
    assert not rows["trust"]["ticked"] and "Run programs" in rows["trust"]["warn"]
    assert rows["commands"]["warn"] == "1 command starts programs: Desk."
    assert "Team" in rows["routines"]["warn"] and rows["routines"]["names"] == ["News", "Team"]
    got = empty.desk.load(ALL)
    assert got["ok"] and not got["problems"]
    for part in ("settings", "trust", "modes", "roles", "layout", "shortcuts", "memory"):
        assert empty.read(part) == full.read(part), part
    assert [c["name"] for c in empty.read("commands")] == ["Morning", "Desk"]
    assert empty.cfg.hotkey == "ctrl+alt+j"
    assert load_config(empty.dir).claude.folders == []
    news, team = empty.routines.list_routines()
    assert (news.status, team.status) == ("active", "paused") and team.may == ["mail"]


def test_trust_stays_without_its_own_tick(full, empty, tmp_path):
    full.desk.save(tmp_path / "b.zip", ALL)
    empty.desk.look(tmp_path / "b.zip")
    empty.desk.load(["settings"])
    cfg = load_config(empty.dir)
    assert cfg.tts_rate == 200 and not cfg.allow_run and cfg.claude.instructions == ""


def test_add_keeps_yours_replace_doesnt(full, empty, tmp_path):
    full.desk.save(tmp_path / "b.zip", ALL)
    mine = [{"name": "Morning", "triggers": ["hello"], "actions": [{"say": "Mine"}]},
            {"name": "Only mine", "triggers": ["mine"], "actions": [{"say": "x"}]}]  # fmt: skip
    path = empty.dir / "commands.yaml"
    path.write_text(yaml.safe_dump(mine), encoding="utf-8")
    empty.book.set("customize", "ctrl+u")
    empty.desk.look(tmp_path / "b.zip")
    got = empty.desk.load(["commands", "shortcuts"])
    assert [d["count"] for d in got["done"]] == [1, 1]
    commands = empty.read("commands")
    assert [c["name"] for c in commands] == ["Morning", "Only mine", "Desk"]
    assert commands[0]["actions"] == [{"say": "Mine"}]
    assert empty.book.keys("customize") == ("ctrl+u",)
    empty.desk.load(["commands", "shortcuts"], replace=True)
    assert [c["name"] for c in empty.read("commands")] == ["Morning", "Desk"]
    assert empty.book.keys("customize") == ("ctrl+j",)


def test_undo_puts_everything_back(full, empty, tmp_path):
    full.desk.save(tmp_path / "b.zip", ALL)
    (empty.dir / "commands.yaml").write_text(yaml.safe_dump(COMMANDS[:1]), encoding="utf-8")
    save_settings(empty.dir, {"tts_rate": 150})
    before = empty.files()
    empty.desk.look(tmp_path / "b.zip")
    got = empty.desk.load(ALL, replace=True)
    assert empty.files() != before
    assert empty.desk.undos.undo(got["undo"])["ok"]
    assert empty.files() == before and not empty.routines.list_routines()
    assert len(list((empty.dir / "backups").glob("before-*.zip"))) == 1
    for _ in range(4):
        empty.desk.load(["commands"])
    assert len(list((empty.dir / "backups").glob("*"))) == 3


def test_a_broken_file_of_yours_is_never_written_over(full, empty, tmp_path):
    full.desk.save(tmp_path / "b.zip", ALL)
    (empty.dir / "commands.yaml").write_text("- name: [broken", encoding="utf-8")
    empty.desk.look(tmp_path / "b.zip")
    got = empty.desk.load(["commands", "roles"], replace=True)
    assert got["ok"] and "Commands" in got["problems"][0]
    assert (empty.dir / "commands.yaml").read_text(encoding="utf-8") == "- name: [broken"
    assert empty.read("roles")
    row = next(p for p in empty.desk.offer() if p["id"] == "commands")
    assert row["broken"] and not row["ticked"] and "isn't valid" in row["note"]


def zipped(path, **files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as box:
        for name, data in files.items():
            box.writestr(
                name.replace("__", "/"), data if isinstance(data, str) else json.dumps(data)
            )
    return path


def test_only_our_own_files_are_read(empty, tmp_path):
    path, about = tmp_path / "x.zip", {"format": 1, "app": "Abdoh"}
    look = lambda **files: empty.desk.look(zipped(path, **files))  # noqa: E731
    assert "not a backup" in look(**{"other.json": {}})["error"]
    assert "Codoh" in look(**{"backup.json": {**about, "app": "Codoh"}})["error"]
    assert "newer" in look(**{"backup.json": {**about, "format": 9}})["error"]
    assert "nothing" in look(**{"backup.json": about, "..__evil.json": [1], "x.json": [1]})["error"]
    big = "[" + "0," * 11_000_000 + "0]"
    assert "too big" in look(**{"backup.json": about, "commands.json": big})["error"]
    path.write_bytes(b"no zip")
    assert not empty.desk.look(path)["ok"]
    assert not empty.desk.load(["commands"])["ok"]  # nothing was looked at


def test_a_backup_made_by_hand_goes_through_the_editors_checks(empty, tmp_path):
    path = zipped(tmp_path / "x.zip", **{
        "backup.json": {"format": 1, "app": "Abdoh"},
        "commands.json": [{"name": "Bad", "triggers": ["x"], "actions": [{"format_disk": "c"}]}, 5,
                          COMMANDS[0]],
        "settings.json": {"tts_rate": "fast", "tts_voice": "Eva", "claude.folders": ["C:\\"],
                          "allow_run": True},
        "layout.json": [1], "routines.json": [{"what": "x", "schedule": "nonsense"}, "y"],
        "trust.json": {"claude.actions": 7},
    })  # fmt: skip
    assert empty.desk.look(path)["ok"]
    got = empty.desk.load(ALL)
    cfg = load_config(empty.dir)
    assert [c["name"] for c in empty.read("commands")] == ["Morning"]
    assert (cfg.tts_voice, cfg.tts_rate, cfg.allow_run, cfg.claude.folders) == (
        "Eva",
        175,
        False,
        [],
    )
    assert len(got["problems"]) == 2  # the layout and what Abdoh may do
    assert empty.routines.list_routines()[0].schedule == "every 2h"


# ----- Codoh -----


class Codoh:
    def __init__(self, folder):
        folder.mkdir()
        self.dir, self.cfg = folder, CodohConfig(app_dir=folder)
        self.layout, self.book = LayoutStore.of(folder), codohs_book(folder)
        self.prompts = SavedPrompts(folder / "prompts.json", Undos())

        def save(patch):
            save_config(self.cfg, patch)
            return {"ok": True}

        self.desk = BackupDesk(
            "Codoh", "1.0", folder,
            lambda: codohs.parts(self.cfg, save, self.book, self.layout, self.prompts),
            Undos(),
        )  # fmt: skip


def test_codohs_settings_themes_layout_and_shortcuts(tmp_path):
    a, b = Codoh(tmp_path / "a"), Codoh(tmp_path / "b")
    theme = custom_themes.create(a.dir, "Forest", {"bg": "#0a1f14", "accent": "#66cc88"})["theme"]
    slug = theme["id"].removeprefix(custom_themes.PREFIX)
    (a.dir / custom_themes.FOLDER / slug / "theme.css").write_text(".x { color: red; }")
    save_config(a.cfg, {"theme": theme["id"], "tts_rate": 220, "default_mode": "full",
                        "code_path": "C:\\x\\claude.exe"})  # fmt: skip
    a.layout.save("head", {"hidden": ["run"]})
    a.layout.save("projects", {"order": ["C:\\secret\\project"]})
    a.book.set("terminal", "ctrl+shift+j")
    a.prompts.save({"name": "Review", "text": "Look at {what}."})
    path = tmp_path / "c.zip"
    a.desk.save(path, ["prompts", "themes", "settings", "trust", "layout", "shortcuts"])
    assert not any(w in t for t in everything(path).values() for w in ("project", "claude.exe"))
    rows = {p["id"]: p for p in b.desk.look(path)["parts"]}
    assert "Full access" in rows["trust"]["warn"] and not rows["trust"]["ticked"]
    got = b.desk.load(["prompts", "themes", "settings", "layout", "shortcuts"])
    assert not got["problems"] and [p["name"] for p in b.prompts.all()] == ["Review"]
    assert (b.cfg.theme, b.cfg.tts_rate, b.cfg.default_mode) == (theme["id"], 220, "ask")
    assert custom_themes.load(b.dir, slug)["css"].startswith(".x")
    assert b.layout.place("head") == {"hidden": ["run"]} and b.book.keys("terminal") == (
        "ctrl+shift+j",
    )
    assert b.desk.undos.undo(got["undo"])["ok"]
    assert b.cfg.theme == "system" and not custom_themes.all_themes(b.dir)
    assert b.layout.places() == {} and b.book.store.own() == {} and not b.prompts.all()


def test_a_theme_from_someone_else_fetches_nothing(tmp_path):
    raw = {"slug": "x", "name": "X", "colours": {"name": "X", "bg": "#000000", "accent": "#ffffff"}}
    for css, stays in ((".a { color: red }", True), ("@import 'x'", False),
                       (".a { background: url(https://evil.example/x) }", False),
                       (".a { background: url(data:image/png;base64,AA) }", True)):  # fmt: skip
        assert custom_themes.put(tmp_path, {**raw, "css": css})
        assert bool(custom_themes.load(tmp_path, "x")["css"]) is stays
    assert not custom_themes.put(tmp_path, {**raw, "slug": "../x"})
    assert codohs.right({"tts_rate": "x", "theme": "dark", "nope": 1}, codohs.SETTINGS) == {
        "theme": "dark"
    }
