"""The themes the user makes with their own AI (codoh/custom_themes.py and the API around it)."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from abdoh_core.web import SHARED_WEB_DIR
from codoh import custom_themes, themes
from codoh.config import CodohConfig, load_config, save_config
from codoh.ui.api import CodohApi, CodohUiState
from codoh.voice_service import CodohVoiceService


def _write(folder: Path, data, css: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "theme.json").write_text(
        data if isinstance(data, str) else json.dumps(data), encoding="utf-8"
    )
    (folder / "theme.css").write_text(css, encoding="utf-8")


def test_a_theme_needs_only_its_name_background_and_accent(tmp_path: Path):
    _write(
        tmp_path / "Themes" / "mint",
        {"name": "Mint", "dark": True, "bg": "#0d1514", "accent": "#3ee6b5"},
    )
    theme = custom_themes.load(tmp_path, "custom:mint")
    assert theme == {
        "id": "custom:mint",
        "name": "Mint",
        "dark": True,
        "custom": True,
        "bg": "#0d1514",
        "accent": "#3ee6b5",
        "css": "",
    }


def test_bad_colours_are_left_out_and_a_theme_without_its_needs_is_not_shown(tmp_path: Path):
    root = tmp_path / "Themes"
    _write(
        root / "ok",
        {"name": "Ok", "bg": "#fff", "accent": "#123456", "text": "red", "brand": ["#000", "x"]},
        "body{}",
    )
    _write(root / "no-accent", {"name": "No accent", "bg": "#000000"})
    _write(root / "broken", "{ not json")
    _write(root / "Bad Name", {"bg": "#000", "accent": "#fff"})  # not a theme folder's name

    found = custom_themes.all_themes(tmp_path)
    assert [t["id"] for t in found] == ["custom:ok"]
    assert "text" not in found[0] and "brand" not in found[0]
    assert found[0]["css"] == "body{}"


def test_css_is_kept_to_its_limit(tmp_path: Path):
    _write(tmp_path / "Themes" / "big", {"bg": "#000", "accent": "#fff"}, "a" * 60_000)
    assert len(custom_themes.load(tmp_path, "custom:big")["css"]) == custom_themes.CSS_LIMIT


def test_create_starts_from_the_theme_worn_and_writes_the_guide(tmp_path: Path):
    start = {"id": "neon", "name": "Neon", "dark": True, "bg": "#170f2e", "accent": "#ff6ec7",
             "brand": ["#b3268a", "#c2410c"], "onClick": "alert(1)"}  # fmt: skip
    made = custom_themes.create(tmp_path, "Night Owl", start)
    assert made["theme"]["id"] == "custom:night-owl"
    assert made["theme"]["bg"] == "#170f2e" and made["theme"]["brand"] == ["#b3268a", "#c2410c"]
    raw = json.loads((tmp_path / "Themes" / "night-owl" / "theme.json").read_text("utf-8"))
    assert "onClick" not in raw and "id" not in raw
    for guide in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        assert "theme.json" in (tmp_path / "Themes" / guide).read_text("utf-8")
    # the same name again gets its own folder
    assert custom_themes.create(tmp_path, "Night Owl")["theme"]["id"] == "custom:night-owl-2"


def test_the_stamp_changes_with_the_files_and_delete_removes_them(tmp_path: Path):
    made = custom_themes.create(tmp_path, "Mint")
    before = custom_themes.stamp(tmp_path)
    css = tmp_path / "Themes" / "mint" / "theme.css"
    css.write_text("body { letter-spacing: .01em }", encoding="utf-8")
    os.utime(css, ns=(1, 10**18))
    assert custom_themes.stamp(tmp_path) != before
    assert custom_themes.delete(tmp_path, made["theme"]["id"])["ok"]
    assert custom_themes.all_themes(tmp_path) == []
    assert not custom_themes.delete(tmp_path, "custom:../../etc")["ok"]


def test_the_window_knows_a_custom_themes_colours_and_the_settings_keep_it(tmp_path: Path):
    _write(
        tmp_path / "Themes" / "paper",
        {"name": "Paper", "dark": False, "bg": "#fbf6ec", "accent": "#a11d33"},
    )
    assert themes.is_dark("custom:paper", tmp_path) is False
    assert themes.background("custom:paper", tmp_path) == "#fbf6ec"
    cfg = CodohConfig(app_dir=tmp_path)
    save_config(cfg, {"theme": "custom:paper"})
    assert load_config(app_dir=tmp_path).theme == "custom:paper"


class FakeManager:
    def __init__(self) -> None:
        self.chats: list[str] = []
        self.sent: list[tuple[str, str]] = []
        self.titles: dict[str, str] = {}
        self.cfg = None

    def new_chat(self, folder: str, *args) -> dict:
        self.chats.append(folder)
        return {"ok": True, "chat": {"id": f"c{len(self.chats)}"}}

    def rename(self, chat_id: str, title: str) -> dict:
        self.titles[chat_id] = title
        return {"ok": True}

    def send(self, chat_id: str, text: str, **kw) -> dict:
        self.sent.append((chat_id, text))
        return {"ok": True}

    def ask_ai(self, *a, **k):
        return ""

    def tag_theme(self, chat_id: str, theme_id: str) -> None:
        self.tags = {**getattr(self, "tags", {}), theme_id: chat_id}

    def theme_chat(self, theme_id: str, name: str = ""):
        chat_id = getattr(self, "tags", {}).get(theme_id)
        return {"id": chat_id, "updated": 5} if chat_id else None


class FakeHub:
    def __init__(self) -> None:
        self.themes = None
        self.theme = None

    def set_custom_themes(self, found) -> None:
        self.themes = found

    def set_theme(self, theme) -> None:
        self.theme = theme


class FakePhone:
    def __init__(self) -> None:
        self.hub = FakeHub()


def test_creating_a_theme_wears_it_and_asks_the_ai_in_a_themes_chat(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path)
    manager, phone, state = FakeManager(), FakePhone(), CodohUiState()
    api = CodohApi(cfg, manager, CodohVoiceService(cfg), state=state, phone_server=phone)

    r = api.theme_create(
        "Forest",
        "Dark forest green, cream text",
        {"bg": "#0b1a12", "accent": "#7bd389", "dark": True},
    )
    assert r["ok"] and r["sent"] and r["chat"] == "c1"
    assert cfg.theme == "custom:forest" and phone.hub.theme == "custom:forest"
    assert Path(manager.chats[0]) == tmp_path / "Themes"
    assert manager.titles["c1"] == "Theme: Forest"
    assert "`forest/theme.json`" in manager.sent[0][1] and "Dark forest green" in manager.sent[0][1]

    # the page's next poll sends the themes to the window and the phone
    events = api.poll()
    assert any(kind == "themes" and value[0]["id"] == "custom:forest" for kind, value in events)
    assert phone.hub.themes[0]["name"] == "Forest"

    # deleting the theme worn goes back to following Windows
    assert api.theme_delete("custom:forest")["ok"]
    assert cfg.theme == "system"


def test_editing_a_theme_opens_a_chat_without_sending_anything(tmp_path: Path):
    cfg = CodohConfig(app_dir=tmp_path)
    manager = FakeManager()
    api = CodohApi(cfg, manager, CodohVoiceService(cfg), state=CodohUiState())
    custom_themes.create(tmp_path, "Mint")
    r = api.theme_edit("custom:mint")
    assert r["ok"] and r["slug"] == "mint" and manager.sent == []
    assert cfg.theme == "custom:mint"
    # the second time it opens the same chat, where the user and their AI left off
    again = api.theme_edit("custom:mint")
    assert again["chat"] == r["chat"] and again["reused"] and len(manager.chats) == 1
    assert api.themes_custom()["themes"][0]["chat"] == {"id": r["chat"], "updated": 5}


def test_the_page_works_out_the_colours_a_theme_leaves_out():
    path = str(SHARED_WEB_DIR / "themes.js").replace("\\", "\\\\")
    script = f"""
global.window = {{}};
eval(require("fs").readFileSync("{path}", "utf8"));
const T = window.CodohThemes;
T.register([{{ id: "custom:mint", name: "Mint", dark: true, custom: true,
  bg: "#0d1514", accent: "#3ee6b5", css: "body{{}}" }}]);
const t = T.find("custom:mint");
const picture = T.picture("custom:mint").length;
console.log(JSON.stringify({{ t, vars: T.variables(t), picture }}));
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    for key in ("panel", "panel2", "border", "strong", "text", "muted", "faint", "accent2",
                "accentText", "onAccent", "code"):  # fmt: skip
        assert out["t"][key].startswith("#") and len(out["t"][key]) == 7, key
    assert len(out["t"]["brand"]) == 2 and len(out["t"]["tokens"]) == 3
    assert out["vars"]["--bg"] == "#0d1514" and out["vars"]["--accent"] == "#3ee6b5"
    assert out["t"]["onAccent"] != "#ffffff"  # a light accent gets dark writing on it
    assert out["picture"] > 500


def test_the_title_bar_has_the_colour_of_the_frame(tmp_path):
    css = (Path(themes.__file__).parent / "ui" / "web" / "app.css").read_text(encoding="utf-8")
    dark = "color-mix(in srgb, var(--accent) 18%, color-mix(in srgb, var(--bg) 70%, #000))"
    assert css.count(f"--frame: {dark};") == 2  # by Windows, and chosen
    assert css.count("--frame: color-mix(in srgb, var(--accent) 10%, var(--bg));") == 1
    assert themes.frame("dark") == "#231f3e"
    assert themes.frame("light") == "#e8e4fd"
    for name in themes.NAMES:
        assert re.fullmatch("#[0-9a-f]{6}", themes.frame(name))
