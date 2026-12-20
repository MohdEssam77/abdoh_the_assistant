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
