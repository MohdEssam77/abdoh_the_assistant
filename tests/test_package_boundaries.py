"""Strict 3-package AST import boundary enforcement and decoupled Abdoh verification (Story 287)."""

from __future__ import annotations

import ast
import json
import logging
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
CORE_DIR = SRC_DIR / "abdoh_core"
ABDOH_DIR = SRC_DIR / "abdoh"
CODOH_DIR = SRC_DIR / "codoh"


def _imported_roots(py_file: Path) -> list[tuple[int, str]]:
    """Return ``(lineno, top_level_package)`` for every import statement in ``py_file``."""
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                found.append((node.lineno, root))
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            root = node.module.split(".", 1)[0]
            found.append((node.lineno, root))
    return found


def _scan_forbidden(package_dir: Path, forbidden: set[str]) -> list[str]:
    files = sorted(package_dir.rglob("*.py"))
    assert files, f"Expected Python files under {package_dir}"
    violations: list[str] = []
    for path in files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        for lineno, root in _imported_roots(path):
            if root in forbidden:
                violations.append(f"{rel}:{lineno} imports forbidden package '{root}'")
    return violations


# ----- 1. Strict AST package boundaries -----


def test_abdoh_core_never_imports_abdoh_or_codoh():
    violations = _scan_forbidden(CORE_DIR, {"abdoh", "codoh"})
    assert violations == [], "abdoh_core must not import abdoh or codoh:\n" + "\n".join(violations)


def test_codoh_never_imports_abdoh():
    violations = _scan_forbidden(CODOH_DIR, {"abdoh"})
    assert violations == [], "codoh must not import abdoh:\n" + "\n".join(violations)


def test_abdoh_never_imports_codoh():
    violations = _scan_forbidden(ABDOH_DIR, {"codoh"})
    assert violations == [], "abdoh must not import codoh:\n" + "\n".join(violations)


def test_legacy_embedded_codoh_files_are_removed():
    assert not (ABDOH_DIR / "codoh").exists()
    assert not (ABDOH_DIR / "phone" / "codoh.py").exists()
    assert not (ABDOH_DIR / "ui" / "web" / "codoh.js").exists()
    assert not (ABDOH_DIR / "ui" / "web" / "codoh.css").exists()
    assert not (ABDOH_DIR / "phone" / "web" / "codoh.js").exists()
    assert not (ABDOH_DIR / "phone" / "web" / "codoh.css").exists()


# ----- 2. AppApi Codoh connector & removed embedded methods -----


def test_app_api_codoh_connector_methods_and_removed_legacy_surface(tmp_path: Path):
    from abdoh.config import Config
    from abdoh.events import Bus
    from abdoh.ui.api import AppApi, UiState

    class FakeBridge:
        def __init__(self, status_data: dict, open_result: bool):
            self._status = status_data
            self._open_result = open_result
            self.opened: list[str] = []

        def status(self) -> dict:
            return dict(self._status)

        def open_app(self, chat: str = "") -> bool:
            self.opened.append(chat)
            return self._open_result

    connected = FakeBridge(
        {
            "installed": True,
            "running": True,
            "connected": True,
            "version": "0.22.0",
            "running_chats": 2,
            "waiting_chats": 1,
            "exe": "C:/Programs/Codoh/Codoh.exe",
        },
        open_result=True,
    )
    api = AppApi(Bus(), UiState(), Config(app_dir=tmp_path), codoh_bridge=connected)
    state = api.codoh_link_state()
    assert state["connected"] is True
    assert state["running"] is True
    assert state["version"] == "0.22.0"
    assert state["running_chats"] == 2
    assert state["waiting_chats"] == 1
    assert api.open_codoh("chat-7") == {"ok": True}
    assert connected.opened == ["chat-7"]

    missing = FakeBridge(
        {
            "installed": False,
            "running": False,
            "connected": False,
            "version": "",
            "running_chats": 0,
            "waiting_chats": 0,
            "exe": "",
        },
        open_result=False,
    )
    api_missing = AppApi(Bus(), UiState(), Config(app_dir=tmp_path), codoh_bridge=missing)
    assert api_missing.codoh_link_state()["installed"] is False
    opened_missing = api_missing.open_codoh()
    assert opened_missing["ok"] is False
    assert "not installed" in opened_missing["error"].lower() or "isn't installed" in (
        opened_missing["error"].lower()
    )

    # Embedded desktop Codoh API methods are completely gone from Abdoh's AppApi.
    for removed in (
        "_codoh_manager",
        "codoh_state",
        "codoh_models",
        "codoh_new_chat",
        "codoh_chat",
        "codoh_send",
        "codoh_stop",
        "codoh_answer",
        "codoh_steps_at_once",
        "codoh_git",
        "codoh_term_list",
        "page_shown",
    ):
        assert not hasattr(AppApi, removed), f"Legacy method {removed} still on AppApi"


# ----- 3. Legacy config REMOVED_KEYS handling -----


def test_legacy_codoh_steps_at_once_is_ignored_without_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    from abdoh.config import REMOVED_KEYS, load_config

    assert "codoh_steps_at_once" in REMOVED_KEYS
    assert "codoh_notify" in REMOVED_KEYS  # Codoh says its own notices now (story 301)
    (tmp_path / "config.yaml").write_text(
        "config_version: 9\ncodoh_steps_at_once: true\ncodoh_notify: false\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.WARNING, logger="abdoh.config"):
        cfg = load_config(tmp_path)
    assert not hasattr(cfg, "codoh_steps_at_once")
    assert not hasattr(cfg, "codoh_notify")
    unknown_warnings = [
        r.getMessage() for r in caplog.records if "Unknown config key" in r.getMessage()
    ]
    assert unknown_warnings == []


# ----- 4. Abdoh desktop & phone HTML/SW/server decoupling -----


def test_abdoh_desktop_and_phone_shells_have_no_embedded_codoh(tmp_path: Path):
    desktop_html = (ABDOH_DIR / "ui" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'data-page="codoh"' not in desktop_html
    assert 'id="page-codoh"' not in desktop_html
    assert "codoh.js" not in desktop_html
    assert "codoh.css" not in desktop_html

    phone_html = (ABDOH_DIR / "phone" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="codoh-button"' not in phone_html
    assert 'id="codoh-view"' not in phone_html
    assert 'id="open-codoh"' not in phone_html
    assert "codoh.js" not in phone_html
    assert "codoh.css" not in phone_html

    sw = (ABDOH_DIR / "phone" / "web" / "sw.js").read_text(encoding="utf-8")
    assert "CACHE = `abdoh-phone-${VERSION}`" in sw
    assert "codoh.js" not in sw
    assert "codoh.css" not in sw

    # Abdoh phone HTTP app returns 404 for removed /api/codoh routes.
    from test_phone import call, make_app, paired

    _, _, phones, app = make_app(tmp_path)
    key = paired(app, phones)
    response, _ = call(app, "GET", "/api/codoh", key=key)
    assert response.status == 404


# ----- 5. Node JS verification on Abdoh's updated desktop & phone scripts -----


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
@pytest.mark.parametrize(
    "rel_path",
    [
        "src/abdoh/ui/web/app.js",
        "src/abdoh/ui/web/bridge.js",
        "src/abdoh/ui/web/claude.js",
        "src/abdoh/ui/web/settings.js",
        "src/abdoh/phone/web/phone.js",
        "src/abdoh/phone/web/demo.js",
        "src/abdoh/phone/web/sw.js",
    ],
)
def test_updated_abdoh_js_files_parse_cleanly(rel_path: str):
    done = subprocess.run(
        ["node", "--check", str(REPO_ROOT / rel_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_abdoh_bridge_demo_codoh_connector_modes():
    bridge_path = (ABDOH_DIR / "ui" / "web" / "bridge.js").as_posix()
    script = f"""
const fs = require("fs");
const vm = require("vm");
const src = fs.readFileSync({json.dumps(bridge_path)}, "utf8");
async function runMode(search) {{
  const ctx = {{
    location: {{ search }},
    window: {{}},
    document: {{}},
    localStorage: {{ getItem: () => null, setItem: () => {{}} }},
    URLSearchParams,
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    console,
    Date,
    Math,
    Object,
    Array,
    Set,
    Map,
    Promise,
    JSON,
    Number,
    String,
    Boolean,
    RegExp,
    encodeURIComponent,
  }};
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext(src + "\\nthis.__Bridge = Bridge;", ctx);
  const api = await ctx.__Bridge.ready;
  return {{
    state: await api.codoh_link_state(),
    opened: await api.open_codoh(),
  }};
}}
(async () => {{
  const out = {{
    connected: await runMode("?demo"),
    stopped: await runMode("?demo&codoh=stopped"),
    missing: await runMode("?demo&codoh=missing"),
  }};
  console.log(JSON.stringify(out));
  process.exit(0);
}})();
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["connected"]["state"]["connected"] is True
    assert out["connected"]["opened"] == {"ok": True}
    assert out["stopped"]["state"]["installed"] is True
    assert out["stopped"]["state"]["running"] is False
    assert out["stopped"]["opened"] == {"ok": True}
    assert out["missing"]["state"]["installed"] is False
    assert out["missing"]["opened"] == {"ok": False}


def test_no_two_test_files_share_a_name():
    """All tests in one run (GitHub's) then can't tell them apart; in parts nobody notices."""
    names = [p.name for p in (REPO_ROOT / "tests").rglob("test_*.py")]
    assert sorted(n for n in set(names) if names.count(n) > 1) == []
