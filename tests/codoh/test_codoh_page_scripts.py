"""Node.js syntax & smoke checks for standalone Codoh desktop frontend scripts."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from abdoh_core.web import SHARED_WEB_DIR
from abdoh_core.webview_util import LocalAssetServer
from codoh import themes
from codoh.ui.app import WEB_DIR

SCRIPTS = sorted(WEB_DIR.glob("*.js"))


def test_expected_codoh_web_scripts_exist():
    names = {p.name for p in SCRIPTS}
    assert {"shell.js", "codoh.js", "settings.js", "bridge.js"} <= names


def test_index_html_assets_all_resolve_via_local_asset_server():
    """Every local <script src> and <link href> in codoh/ui/web/index.html must resolve."""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="([^"]+)"', html)
    assert refs
    server = LocalAssetServer(WEB_DIR, SHARED_WEB_DIR)
    missing = [ref for ref in refs if server.resolve_asset("/" + ref.lstrip("/")) is None]
    assert missing == [], f"Unresolved assets in codoh index.html: {missing}"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_codoh_desktop_script_parses(script: Path):
    done = subprocess.run(
        ["node", "--check", str(script)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr


def _page_themes() -> dict:
    path = str(SHARED_WEB_DIR / "themes.js").replace("\\", "\\\\")
    script = f"""
global.window = {{}};
eval(require("fs").readFileSync("{path}", "utf8"));
const T = window.CodohThemes;
const set = {{}}, attrs = {{}};
const page = {{
  style: {{ setProperty(k, v) {{ set[k] = v; }}, removeProperty(k) {{ delete set[k]; }} }},
  setAttribute(k, v) {{ attrs[k] = v; }}, removeAttribute(k) {{ delete attrs[k]; }},
}};
const applied = {{}};
for (const id of ["neon", "citrus", "dark", "system", "no-such-theme"]) {{
  const now = T.apply(id, page);
  applied[id] = [now, attrs["data-theme"] || "", set["--bg"] || ""];
}}
const pictures = [...T.list.map((t) => t.id), "system"].map(T.picture);
console.log(JSON.stringify({{ list: T.list, applied, pictures }}));
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _contrast(one: str, two: str) -> float:
    def light(colour: str) -> float:
        parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    low, high = sorted((light(one), light(two)))
    return (high + 0.05) / (low + 0.05)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_themes_are_the_same_in_the_page_and_in_python():
    page = _page_themes()
    assert {t["id"]: (t["dark"], t["bg"]) for t in page["list"]} == themes.THEMES
    assert len({t["name"] for t in page["list"]}) == len(page["list"])
    assert {t["id"]: t["accent"] for t in page["list"]} == themes.ACCENTS
    assert page["applied"]["neon"] == ["neon", "dark", themes.THEMES["neon"][1]]
    assert page["applied"]["citrus"] == ["citrus", "light", themes.THEMES["citrus"][1]]
    # the two in app.css, following Windows, and an unknown name set no colours of their own
    assert page["applied"]["dark"] == ["dark", "dark", ""]
    assert page["applied"]["system"] == ["system", "", ""]
    assert page["applied"]["no-such-theme"] == ["system", "", ""]
    assert all("null" not in p and "undefined" not in p for p in page["pictures"])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_every_theme_can_be_read():
    for t in _page_themes()["list"]:
        pairs = [("text", "bg"), ("text", "panel2"), ("muted", "bg"), ("muted", "panel2"),
                 ("accentText", "panel"), ("onAccent", "accent")]  # fmt: skip
        for front, back in pairs:
            assert _contrast(t[front], t[back]) >= 4.5, f"{t['id']}: {front} on {back}"
        for colour in t["brand"]:  # white words on the buttons and the logo
            assert _contrast("#ffffff", colour) >= 4.5, f"{t['id']}: white on {colour}"
        for colour in t["tokens"]:
            assert _contrast(colour, t["code"]) >= 4.5, f"{t['id']}: code in {colour}"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_codoh_demo_bridge_smoke():
    """Execute bridge.js in Node and verify its demo API returns valid standalone Codoh data."""
    bridge_path = str(WEB_DIR / "bridge.js").replace("\\", "\\\\")
    script = f"""
const fs = require("fs");
global.window = {{ dispatchEvent() {{}} }};
const code = fs.readFileSync("{bridge_path}", "utf8");
global.location = {{ search: "" }};
eval(code);  // the app's window: pywebview isn't there yet, and the demo must stay out
if (window.pywebview) throw new Error("the demo attached without ?demo");
global.location = {{ search: "?demo" }};
eval(code);
(async () => {{
  const api = window.pywebview.api;
  const [info, state, models, settings, voice, phone, link] = await Promise.all([
    api.app_info(),
    api.codoh_state(),
    api.codoh_models(),
    api.get_settings(),
    api.voice_models_status(),
    api.phone_state(),
    api.abdoh_link_state(),
  ]);
  const toggled = await api.phone_toggle(true);
  const pair = await api.phone_pair_code();
  console.log(JSON.stringify({{
    app: info.app,
    chats: state.chats.length,
    models: models.accounts[0].models.length,
    theme: settings.theme,
    piper_shared: voice.piper_shared,
    phone_port: phone.port,
    phone_https_port: phone.https_port,
    phone_running_after_toggle: toggled.phone.running,
    pair_ok: pair.ok,
    bridge_enabled: link.enabled,
  }}));
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["app"] == "Codoh"
    assert out["chats"] >= 1
    assert out["models"] >= 1
    assert out["theme"] == "system"
    assert out["piper_shared"] is True
    assert out["phone_port"] == 47821
    assert out["phone_https_port"] == 8443
    assert out["phone_running_after_toggle"] is True
    assert out["pair_ok"] is True
    assert out["bridge_enabled"] is True


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_the_orchestrators_list_has_the_models_of_every_ready_plan(tmp_path):
    from types import SimpleNamespace

    from codoh.config import CodohConfig
    from codoh.engine.manager import CodohManager

    def setup(state, models):
        return SimpleNamespace(
            exe=lambda: None,
            models=lambda: models,
            refresh=lambda: None,
            status=lambda: {"state": state, "error": "", "progress": 0, "plan": "Plus",
                            "version": "", "note": ""},
        )  # fmt: skip

    manager = CodohManager(
        CodohConfig(app_dir=tmp_path),
        codex=setup("ready", [{"id": "gpt-x", "name": "GPT X", "line": ""}]),
        agy=setup("missing", [{"id": "gem", "name": "Gem", "line": ""}]),
    )
    manager._probe_claude = lambda: None
    try:
        found = manager.models()  # what the page really gets
    finally:
        manager.close_all()
    path = str(WEB_DIR / "settings.js").replace("\\", "\\\\")
    script = f"""
global.window = {{}};
global.Keys = {{ add() {{}} }};
eval(require("fs").readFileSync("{path}", "utf8"));
const groups = window.CodohSettings.modelGroups({json.dumps(found)});
console.log(JSON.stringify([groups, window.CodohSettings.modelGroups(null)]));
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    groups, nothing = json.loads(done.stdout)
    models = [m for g in groups for m in g["models"]]
    assert {"value": "chatgpt::gpt-x", "name": "GPT X"} in models
    assert "gemini::gem" not in [m["value"] for m in models]  # that plan isn't set up
    assert nothing == []


def test_the_agents_button_is_there_only_once_a_subagent_was_called():
    js = (WEB_DIR / "codoh.js").read_text(encoding="utf-8")
    assert 'id: "cx-agents", type: "button", hidden: true' in js  # none yet: no button
    found = js[js.index("function subagents()") :][:300]
    assert 'i.kind === "tool" && i.kind_of === "task"' in found  # each Task (Agent) card
    drawn = js[js.index("function drawAgents()") :][:900]
    assert "btn.hidden = !all.length" in drawn
    applied = js[js.index("function apply(result") :]
    assert "drawAgents();" in applied[: applied.index("\n  }\n")]  # with every update


def test_the_model_menu_shows_a_new_model_without_a_restart():
    """The owner, 2026-12-22: Claude Code updated to know Opus 5.6, and the menu kept the list
    from when the window opened."""
    js = (WEB_DIR / "codoh.js").read_text(encoding="utf-8")
    menu = js[js.index("async function modelMenu(") :][:400]
    assert "const fresh = await askModels();" in menu  # each time it opens
    applied = js[js.index("function apply(result") :]
    assert "noteModels(result.models_key, away());" in applied[: applied.index("\n  }\n")]
    noted = js[js.index("async function noteModels(") :][:400]
    assert "C.models = fresh;" in noted and "fillPills();" in noted
    refreshed = js[js.index("async function refreshState(") :][:300]
    assert "noteModels(state.models_key);" in refreshed
    from codoh.phone.server import WEB_DIR as PHONE_WEB_DIR

    phone = (PHONE_WEB_DIR / "codoh.js").read_text(encoding="utf-8")
    loaded = phone[phone.index("async function loadModels(") :][:300]
    assert "Date.now() - kept.at < 60000" in loaded  # asked again after a minute


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
@pytest.mark.parametrize("page", ["ui/web/codoh.js", "phone/web/codoh.js"])
def test_try_again_sends_the_message_that_failed(page):
    """With another message waiting in the queue, Try again sent that one, a second time."""
    source = (WEB_DIR.parents[1] / page).read_text(encoding="utf-8")
    names = re.search(r"const NOT_ASKED = .*?;", source).group()
    retry = re.search(r"function retry\(\) \{.*?\n  \}", source, re.S).group()
    script = (
        names
        + retry
        + """
      const items = new Map([
        ["1", { kind: "user", text: "Fix the login", attachments: ["a.png"] }],
        ["2", { kind: "error", text: "The connection broke" }],
        ["3", { kind: "user", text: "then run the tests", state: "queued" }],
        ["4", { kind: "user", text: "ok, thanks", state: "noted" }]]);
      const C = { items }, P = { items, order: [...items.keys()] };
      const send = (text, target, quiet, files) => console.log(text, files.join());
      retry();"""
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "Fix the login a.png", done.stderr


def test_markdown_links_wrap_without_horizontal_overflow():
    from codoh.phone.server import WEB_DIR as PHONE_WEB_DIR

    desktop_css = (WEB_DIR / "codoh.css").read_text(encoding="utf-8")
    phone_css = (PHONE_WEB_DIR / "codoh.css").read_text(encoding="utf-8")
    assert ".cx-md a { color: var(--accent-text); overflow-wrap: anywhere;" in desktop_css
    assert ".pc-md a { color: var(--accent-text); overflow-wrap: anywhere;" in phone_css
    assert (
        ".pc-ai { min-width: 0; font-size: 15.5px; line-height: 1.55; overflow-wrap: anywhere;"
        in phone_css
    )


def test_a_wide_table_scrolls_instead_of_breaking_words():
    css = (WEB_DIR / "codoh.css").read_text(encoding="utf-8")
    cells = next(line for line in css.splitlines() if line.startswith(".cx-table th, .cx-table td"))
    assert "overflow-wrap: break-word" in cells  # "anywhere" would squeeze the columns
