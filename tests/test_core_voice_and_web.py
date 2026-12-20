"""Unit tests for LocalAssetServer, shared voice/STT model reuse, and JS asset resolution."""

from __future__ import annotations

import ast
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from abdoh.config import Config
from abdoh_core.audio import stt
from abdoh_core.paths import shared_models_dir
from abdoh_core.speech import piper_voice
from abdoh_core.speech.tts import FakeSpeaker
from abdoh_core.web import SHARED_SCRIPTS, SHARED_WEB_DIR
from abdoh_core.webview_util import LocalAssetServer


def _get(url: str) -> tuple[int, bytes, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type", "")


def test_local_asset_server_serves_app_and_shared_and_blocks_traversal(tmp_path):
    app_web = tmp_path / "app_web"
    shared_web = tmp_path / "shared_web"
    secret = tmp_path / "secret.txt"
    app_web.mkdir()
    (shared_web / "vendor" / "katex").mkdir(parents=True)
    secret.write_text("top-secret", encoding="utf-8")

    (app_web / "index.html").write_text("<h1>App</h1>", encoding="utf-8")
    (app_web / "override.js").write_text("app-copy", encoding="utf-8")
    (shared_web / "override.js").write_text("shared-copy", encoding="utf-8")
    (shared_web / "markdown.js").write_text("shared-markdown", encoding="utf-8")
    (shared_web / "__init__.py").write_text("SECRET = 1", encoding="utf-8")
    (shared_web / ".hidden.js").write_text("hidden", encoding="utf-8")
    (shared_web / "vendor" / "katex" / "katex.min.css").write_text("body{}", encoding="utf-8")

    with LocalAssetServer(app_web, shared_web) as server:
        # Root maps to index.html from app_web
        status, body, ctype = _get(server.url(""))
        assert status == 200 and body == b"<h1>App</h1>" and "text/html" in ctype

        # App file wins over shared file of the same name
        status, body, _ = _get(server.url("override.js"))
        assert status == 200 and body == b"app-copy"

        # Explicit /shared/* prefix hits shared_web directly
        status, body, _ = _get(server.url("shared/override.js"))
        assert status == 200 and body == b"shared-copy"

        # Fallback serves shared root filenames and nested vendor assets
        status, body, ctype = _get(server.url("markdown.js"))
        assert status == 200 and body == b"shared-markdown" and "javascript" in ctype

        status, body, ctype = _get(server.url("vendor/katex/katex.min.css"))
        assert status == 200 and body == b"body{}" and "text/css" in ctype

        # Disallowed extensions (.py) and hidden files are blocked
        assert _get(server.url("__init__.py"))[0] == 404
        assert _get(server.url(".hidden.js"))[0] == 404

        # Path traversal attempts are blocked cleanly (both raw and URL-encoded)
        for bad in (
            "../secret.txt",
            "%2e%2e/secret.txt",
            "vendor/../../secret.txt",
            "shared/../secret.txt",
            "shared/%2e%2e/secret.txt",
            "..\\secret.txt",
        ):
            assert server.resolve_asset(f"/{bad}") is None, bad
            assert _get(server.url(bad))[0] == 404, bad


def test_real_shared_web_assets_resolve_via_local_asset_server():
    from abdoh.ui.app import WEB_DIR

    server = LocalAssetServer(WEB_DIR, SHARED_WEB_DIR)
    for name in SHARED_SCRIPTS:
        resolved = server.resolve_asset(f"/{name}")
        assert resolved == (SHARED_WEB_DIR / name).resolve(), name
    assert server.resolve_asset("/vendor/katex/katex.min.js") is not None
    assert server.resolve_asset("/vendor/mermaid/mermaid.min.js") is not None
    assert server.resolve_asset("/vendor/viz/viz-global.js") is not None
    assert server.resolve_asset("/__init__.py") is None


def test_piper_voice_and_stt_reuse_models_from_shared_suite_cache(tmp_path, monkeypatch):
    monkeypatch.setattr("abdoh_core.speech.tts.make_speaker", lambda *a, **k: FakeSpeaker())

    # Place a Piper voice and a Parakeet model in the isolated shared suite cache
    shared = shared_models_dir()
    piper_file = shared / "piper" / "en_US-lessac-medium.onnx"
    piper_file.parent.mkdir(parents=True, exist_ok=True)
    piper_file.write_bytes(b"fake-onnx")
    piper_file.with_name(piper_file.name + ".json").write_text("{}", encoding="utf-8")

    parakeet_dir = shared / "parakeet-tdt-0.6b-v3"
    parakeet_dir.mkdir(parents=True, exist_ok=True)
    for fname in stt.PARAKEET_FILES:
        (parakeet_dir / fname).write_bytes(b"weights")

    # An app whose own app_dir has NO models/ finds both immediately in the shared suite cache
    other_app_dir = tmp_path / "fresh_app"
    other_app_dir.mkdir()
    cfg = Config(app_dir=other_app_dir)

    voice = piper_voice.make_voice(cfg)
    assert voice._find("en_US-lessac-medium") == piper_file

    # ensure_piper_voice returns existing shared file without re-downloading
    called = []
    ensured = piper_voice.ensure_piper_voice(
        cfg, "en_US-lessac-medium", fetch=lambda *a, **k: called.append(a)
    )
    assert ensured == piper_file and called == []

    # Parakeet STT finds the shared suite model folder too
    found_parakeet = stt.parakeet_available(cfg)
    assert found_parakeet == parakeet_dir


def test_ensure_piper_voice_downloads_missing_voice_with_progress(tmp_path):
    cfg = Config(app_dir=tmp_path)
    seen_progress = []

    def fake_fetch(url: str, target: Path, progress=None) -> None:
        target.write_bytes(b"data")
        if progress is not None:
            progress(50, 100)
            progress(100, 100)

    got = piper_voice.ensure_piper_voice(
        cfg,
        "de_DE-thorsten-medium",
        progress=lambda done, total: seen_progress.append((done, total)),
        fetch=fake_fetch,
    )
    assert got == tmp_path / "models" / "piper" / "de_DE-thorsten-medium.onnx"
    assert got.is_file() and got.with_name(got.name + ".json").is_file()
    assert seen_progress == [(50, 100), (100, 100)]


def test_abdoh_core_has_zero_imports_from_abdoh_or_codoh():
    core_root = Path(__file__).resolve().parents[1] / "src" / "abdoh_core"
    offenders: list[tuple[str, str]] = []
    for py in sorted(core_root.rglob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in ("abdoh", "codoh"):
                    offenders.append((str(py), node.module))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in ("abdoh", "codoh"):
                        offenders.append((str(py), alias.name))
    assert offenders == [], f"Forbidden imports in abdoh_core: {offenders}"


@pytest.mark.parametrize("name", SHARED_SCRIPTS)
def test_shared_scripts_exist_only_in_abdoh_core_web(name):
    from abdoh.ui.app import WEB_DIR

    assert (SHARED_WEB_DIR / name).is_file()
    assert not (WEB_DIR / name).exists()
    assert not (WEB_DIR / "vendor").exists()
