"""Unit tests for CodohConfig, first-run migration from Abdoh, logo, and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from codoh import __version__
from codoh.config import (
    AI_ORDER,
    CodohConfig,
    ai_order,
    default_app_dir,
    load_config,
    save_config,
)
from codoh.logo import OBSIDIAN, SVG, phone_tile, status_tile, tile
from codoh.migrate import FLAG_FILE, migrate_from_abdoh


def test_load_config_defaults_and_round_trip(tmp_path: Path, monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "MUNSIT_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    cfg = load_config(tmp_path)
    assert cfg.app_dir == tmp_path
    assert cfg.theme == "system"
    assert cfg.tts_engine == "piper"
    assert cfg.phone_port == 47821
    assert cfg.phone_https_port == 8443
    assert cfg.ai_order == list(AI_ORDER)
    assert cfg.fallback is True
    assert cfg.steps_at_once is False
    assert cfg.default_mode == "ask"
    assert cfg.languages == ["en"]
    assert cfg.uses_munsit is False
    assert cfg.local_languages == ["en"]

    save_config(
        cfg,
        {
            "theme": "dark",
            "steps_at_once": True,
            "orchestrator_account": "openrouter",
            "orchestrator_model": "openai/gpt-5",
            "ai_order": ["openrouter", "code"],
            "languages": ["en", "ar"],
            "arabic_speech": "munsit",
            "phone": True,
            "phone_port": 47900,
        },
    )
    assert (tmp_path / "config.yaml").is_file()

    reloaded = load_config(tmp_path)
    assert reloaded.theme == "dark"
    assert reloaded.steps_at_once is True
    assert reloaded.orchestrator_account == "openrouter"
    assert reloaded.orchestrator_model == "openai/gpt-5"
    assert reloaded.ai_order[:2] == ["openrouter", "code"]
    assert set(reloaded.ai_order) == set(AI_ORDER)
    assert reloaded.languages == ["en", "ar"]
    assert reloaded.arabic_speech == "munsit"
    assert reloaded.phone is True
    assert reloaded.phone_port == 47900


def test_load_config_validates_bad_enum_values(tmp_path: Path):
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "theme": "ultraviolet",
                "tts_engine": "carrier_pigeon",
                "speech_engine": "telepathy",
                "arabic_speech": "invalid",
                "default_mode": "chaos",
                "default_effort": "extreme",
                "languages": [],
                "tts_rate": 9999,
                "phone_port": 12,
                "phone_https_port": 0,
                "unknown_key": "ignored",
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg.theme == "system"
    assert cfg.tts_engine == "piper"
    assert cfg.speech_engine == "auto"
    assert cfg.arabic_speech == "whisper"
    assert cfg.default_mode == "ask"
    assert cfg.default_effort == ""
    assert cfg.languages == ["en"]
    assert cfg.tts_rate == 350
    assert cfg.phone_port == 47821
    assert cfg.phone_https_port == 8443


def test_ai_order_deduplicates_and_appends_missing():
    assert ai_order(["gemini", "bogus", "gemini", "code"]) == [
        "gemini",
        "code",
        "chatgpt",
        "api",
        "openrouter",
        "gemini_key",
    ]


def test_config_munsit_and_env_fallback(tmp_path: Path, monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "MUNSIT_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    legacy_dir = tmp_path / "abdoh"
    codoh_dir = tmp_path / "codoh"
    legacy_dir.mkdir()
    codoh_dir.mkdir()
    (legacy_dir / ".env").write_text(
        "OPENROUTER_API_KEY=sk-or-legacy\nMUNSIT_API_KEY=munsit-legacy\n",
        encoding="utf-8",
    )
    (codoh_dir / "config.yaml").write_text(
        yaml.safe_dump({"languages": ["en", "ar"], "arabic_speech": "munsit"}),
        encoding="utf-8",
    )

    cfg = load_config(codoh_dir, legacy_env_dir=legacy_dir)
    assert cfg.openrouter_api_key == "sk-or-legacy"
    assert cfg.munsit_api_key == "munsit-legacy"
    assert cfg.has_openrouter_key is True
    assert cfg.uses_munsit is True
    assert cfg.local_languages == ["en"]

    # Explicit blank entry in Codoh's own .env overrides fallback (user removed key).
    (codoh_dir / ".env").write_text("OPENROUTER_API_KEY=\n", encoding="utf-8")
    cfg2 = load_config(codoh_dir, legacy_env_dir=legacy_dir)
    assert cfg2.openrouter_api_key is None
    assert cfg2.munsit_api_key == "munsit-legacy"


def test_default_app_dir_respects_codoh_home(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CODOH_HOME", str(tmp_path / "custom_codoh"))
    assert default_app_dir() == tmp_path / "custom_codoh"


def test_resolve_model_uses_shared_models_dir(tmp_path: Path, monkeypatch):
    shared = tmp_path / "shared_models"
    piper_dir = shared / "piper"
    piper_dir.mkdir(parents=True)
    voice_file = piper_dir / "en_US-lessac-medium.onnx"
    voice_file.write_bytes(b"fake-onnx")
    monkeypatch.setenv("ABDOH_MODELS_DIR", str(shared))

    cfg = CodohConfig(app_dir=tmp_path / "codoh_app")
    resolved = cfg.resolve("models/piper/en_US-lessac-medium.onnx")
    assert resolved == voice_file


def test_migrate_from_abdoh_is_non_destructive_and_idempotent(tmp_path: Path):
    abdoh_dir = tmp_path / "abdoh"
    codoh_dir = tmp_path / "codoh"

    src_store = abdoh_dir / "codoh"
    (src_store / "chats").mkdir(parents=True)
    (src_store / "attachments" / "c1").mkdir(parents=True)
    (src_store / "folders.json").write_text(
        json.dumps([{"path": "C:/proj/demo", "name": "demo"}]),
        encoding="utf-8",
    )
    (src_store / "index.json").write_text(
        json.dumps([{"id": "c1", "title": "First chat"}]),
        encoding="utf-8",
    )
    (src_store / "chats" / "c1.json").write_text(
        json.dumps({"id": "c1", "title": "First chat", "items": []}),
        encoding="utf-8",
    )
    (src_store / "attachments" / "c1" / "shot.png").write_bytes(b"\x89PNG\r\n")

    (abdoh_dir / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "theme": "dark",
                "codoh_steps_at_once": True,
                "codoh_notify": False,
                "languages": ["en", "de"],
                "piper_voice_en": "en_US-amy-medium",
                "claude": {
                    "order": ["chatgpt", "code"],
                    "fallback": False,
                    "code_path": "C:/tools/claude.exe",
                },
            }
        ),
        encoding="utf-8",
    )
    (abdoh_dir / ".env").write_text(
        "OPENROUTER_API_KEY=sk-or-123\nGEMINI_API_KEY=gem-456\nUNRELATED_KEY=skip\n",
        encoding="utf-8",
    )

    summary = migrate_from_abdoh(codoh_dir, abdoh_app_dir=abdoh_dir)
    assert summary["migrated"] is True
    assert summary["folders"] is True
    assert summary["index"] is True
    assert summary["chats"] == 1
    assert summary["attachments"] == 1
    assert summary["config"] is True
    assert set(summary["env_keys"]) == {"OPENROUTER_API_KEY", "GEMINI_API_KEY"}
    assert (codoh_dir / FLAG_FILE).is_file()

    # Destination has all copied artifacts.
    assert (codoh_dir / "codoh" / "folders.json").is_file()
    assert (codoh_dir / "codoh" / "index.json").is_file()
    assert (codoh_dir / "codoh" / "chats" / "c1.json").is_file()
    assert (codoh_dir / "codoh" / "attachments" / "c1" / "shot.png").read_bytes() == b"\x89PNG\r\n"

    # Legacy source files were NEVER deleted or moved.
    assert (src_store / "folders.json").is_file()
    assert (src_store / "index.json").is_file()
    assert (src_store / "chats" / "c1.json").is_file()
    assert (src_store / "attachments" / "c1" / "shot.png").is_file()
    assert (abdoh_dir / "config.yaml").is_file()
    assert (abdoh_dir / ".env").is_file()

    # Migrated config and .env load cleanly.
    cfg = load_config(codoh_dir)
    assert cfg.theme == "dark"
    assert cfg.steps_at_once is True
    assert cfg.voice_notify is False
    assert cfg.languages == ["en", "de"]
    assert cfg.piper_voice_en == "en_US-amy-medium"
    assert cfg.ai_order[:2] == ["chatgpt", "code"]
    assert cfg.fallback is False
    assert cfg.code_path == "C:/tools/claude.exe"
    assert cfg.openrouter_api_key == "sk-or-123"
    assert cfg.gemini_api_key == "gem-456"

    # Modify Codoh config and add a new source chat; a second run MUST be a strict no-op.
    save_config(cfg, {"theme": "light"})
    (src_store / "chats" / "c2.json").write_text(json.dumps({"id": "c2"}), encoding="utf-8")

    second = migrate_from_abdoh(codoh_dir, abdoh_app_dir=abdoh_dir)
    assert second["migrated"] is False
    assert second["skipped_reason"] == "already_migrated"
    assert not (codoh_dir / "codoh" / "chats" / "c2.json").exists()
    assert load_config(codoh_dir).theme == "light"


def test_migrate_skips_when_codoh_already_has_chats(tmp_path: Path):
    abdoh_dir = tmp_path / "abdoh"
    codoh_dir = tmp_path / "codoh"
    (abdoh_dir / "codoh" / "chats").mkdir(parents=True)
    (abdoh_dir / "codoh" / "chats" / "old.json").write_text('{"id": "old"}', encoding="utf-8")
    (codoh_dir / "codoh" / "chats").mkdir(parents=True)
    (codoh_dir / "codoh" / "chats" / "existing.json").write_text(
        '{"id": "existing"}', encoding="utf-8"
    )

    summary = migrate_from_abdoh(codoh_dir, abdoh_app_dir=abdoh_dir)
    assert summary["migrated"] is False
    assert summary["skipped_reason"] == "existing_chats"
    assert not (codoh_dir / "codoh" / "chats" / "old.json").exists()
    assert (codoh_dir / FLAG_FILE).is_file()


def test_logo_tile_and_svg():
    assert 'viewBox="0 0 24 24"' in SVG
    assert 'class="wave"' in SVG
    assert "#7a66fa" in SVG and "#2ec7f5" in SVG

    # Default desktop/tray tile floats transparently with no background box.
    img = tile(64)
    assert img.size == (64, 64) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] == 0
    assert img.getpixel((32, 32))[3] == 255
    pixels = list(img.get_flattened_data())
    assert any(b > 180 and a == 255 for r, g, b, a in pixels)
    assert any(g > 160 and b > 180 and a == 255 for r, g, b, a in pixels)

    # Phone PWA tile uses an opaque obsidian dark background.
    ph = phone_tile(64)
    assert ph.size == (64, 64) and ph.getpixel((0, 0))[3] == 255
    assert ph.getpixel((0, 0))[:3] == OBSIDIAN[0]

    for name in ("idle", "working", "waiting", "error"):
        st = status_tile(name, size=24)
        assert st.size == (24, 24) and st.mode == "RGBA"
        assert st.getpixel((0, 0))[3] == 0


def test_codoh_web_pages_draw_the_same_logo():
    root = Path(__file__).resolve().parents[1]
    left_d = (
        'd="M6.3 3.6A2.2 2.2 0 0 0 4.1 5.8V9.7A2.3 2.3 0 0 1 1.8 12'
        'a2.3 2.3 0 0 1 2.3 2.3v3.9a2.2 2.2 0 0 0 2.2 2.2"'
    )
    right_d = (
        'd="M17.7 3.6a2.2 2.2 0 0 1 2.2 2.2V9.7a2.3 2.3 0 0 0 2.3 2.3 '
        '2.3 2.3 0 0 0-2.3 2.3v3.9a2.2 2.2 0 0 1-2.2 2.2"'
    )
    wave_d = 'd="M7.4 12q2.3-4.2 4.6 0t4.6 0"'
    for part in (left_d, right_d, wave_d):
        assert part in SVG
    for page in [
        "src/codoh/ui/web/codoh.js",
        "src/codoh/ui/web/call.js",
        "src/codoh/phone/web/codoh.js",
        "src/codoh/phone/web/index.html",
        "docs/codoh/favicon.svg",
        "docs/codoh/index.html",
    ]:
        text = (root / page).read_text(encoding="utf-8")
        for part in (left_d, right_d, wave_d, "#7a66fa", "#2ec7f5"):
            assert part in text, (page, part)
        assert "M9 10.6v2.8" not in text, page
        assert "M6.4 7.2 2.4 12" not in text, page


def test_cli_version_and_help():
    proc = subprocess.run(
        [sys.executable, "-m", "codoh", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert f"codoh {__version__}" in proc.stdout

    help_proc = subprocess.run(
        [sys.executable, "-m", "codoh", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "run" in help_proc.stdout
    assert "say" in help_proc.stdout
    assert "phone-check" in help_proc.stdout


@pytest.mark.parametrize("bad_dir", [Path("nonexistent_abdoh_source_xyz")])
def test_migrate_handles_missing_source_cleanly(tmp_path: Path, bad_dir: Path):
    summary = migrate_from_abdoh(tmp_path / "codoh", abdoh_app_dir=tmp_path / bad_dir)
    assert summary["migrated"] is False
    assert summary["skipped_reason"] == "no_source"
